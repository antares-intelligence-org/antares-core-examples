"""Compare actual exported OSB source query rows to the standalone broker projection."""
import argparse, copy, hashlib, json, os, pathlib, subprocess, sys, tempfile, time
P=pathlib.Path(__file__).resolve().parent
import projection as w
parser=argparse.ArgumentParser()
parser.add_argument('--broker',required=True,type=pathlib.Path)
parser.add_argument('--contract',required=True,type=pathlib.Path)
args=parser.parse_args()
native=(P/'evidence/native-query-capture.json').read_bytes()
assert hashlib.sha256(native).hexdigest()=='a2c724ec46602ee5a4990209d3d4e65599f5c5afaf47ed1dd0af0d27a3c4bf8d'
n=json.loads(native);contract=args.contract.read_bytes()
assert hashlib.sha256(contract).hexdigest()==w.PIN
schemas=json.loads(contract)['components']['schemas']
binary=args.broker.resolve()
assert hashlib.sha256(binary.read_bytes()).hexdigest()=='7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf', 'expected pinned Linux x86-64 Antares Core release binary'
def rows(key,kind):
    schema=schemas['Codelist' if kind=='codelists' else 'CodelistTerm']['properties']
    return [{k:v for k,v in r.items() if k in schema} for r in n[key][kind]]
def snap(key,revision,supersedes=None):
    return dict(revision=revision,supersedes=supersedes,source='OSB 2.13.0 exact extracted consumer query functions on Neo4j Community synthetic graph; not full OSB runtime',
        source_commit=n['source_commit'],source_hashes=n['source_hashes'],native_result_sha256=hashlib.sha256(native).hexdigest(),
        raw_query_rows=n[key],contract_sha256=w.PIN,codelists=rows(key,'codelists'),terms=rows(key,'terms'))
old=snap('old','native-r1');new=snap('new','native-r2',w.sha(old))
for s in (old,new):w.validate_snapshot(s,schemas)
checks=[]
def ck(k,v):
    assert v,k
    checks.append(k)
started=time.monotonic()
with tempfile.TemporaryDirectory(prefix='native-osb-proj-') as d:
    port=w.free();base=f'http://127.0.0.1:{port}';db=pathlib.Path(d)/'receipts.sqlite'
    log=open(pathlib.Path(d)/'broker.log','ab')
    def boot():
        p=subprocess.Popen([str(binary)],env={'HOME':d,'PATH':'/usr/bin:/bin','ANTARES_BIND':f'127.0.0.1:{port}','ANTARES_STORE':'sqlite','ANTARES_DATA_FILE':str(db),'ANTARES_REMOTE_CONTEXTS':'false'},stdout=log,stderr=log)
        for _ in range(100):
            assert p.poll() is None
            try:
                h=w.get(base,'/health')
                assert h['commit'].startswith(w.BROKER[:12]) and h['durability']=='sqlite-flush';return p
            except OSError:time.sleep(.05)
        p.terminate();p.wait();raise RuntimeError('readiness')
    proc=boot();s=None
    try:
        ck('actual old and new raw query rows stored',w.record(base,old) and w.record(base,new))
        ck('identical replay no duplicate',not w.record(base,new))
        bad=copy.deepcopy(new);bad['raw_query_rows']['terms'][0]['sponsor_preferred_name']='conflicting'
        try:w.record(base,bad);raise AssertionError('conflict accepted')
        except ValueError:checks.append('conflicting raw version rejected')
        proc.terminate();proc.wait(timeout=5);proc=boot()
        ck('exact raw snapshots and null fields survive restart',w.read(base,'native-r1')==old and w.read(base,'native-r2')==new)
        ck('link preserves prior revision',w.read(base,'native-r2')['supersedes']==w.sha(w.read(base,'native-r1')))
        s,http=w.serve(base,'native-r2',schemas)
        final=[{k:v for k,v in r.items() if k in schemas['CodelistTerm']['properties']} for r in n['final']]
        ck('native Final term response rows identical',w.get(http,w.ROUTE)['items']==final)
        ck('native codelist response rows identical',w.get(http,w.LISTROUTE)['items']==new['codelists'])
        ck('native Draft term result identical',w.get(http,w.ROUTE+'?name_status=Draft')['items']==[r for r in new['terms'] if r['name_status']=='Draft'])
        ck('native UID and submission filters match',w.get(http,w.ROUTE+'?codelist_uid=LIST-A')['items']==w.get(http,w.ROUTE+'?codelist_submission_value=LIST-A')['items']==[r for r in final if r['codelist_uid']=='LIST-A'])
        ck('native conflicting filters empty',w.get(http,w.ROUTE+'?codelist_uid=LIST-B&codelist_submission_value=LIST-A')['items']==[])
        p=w.get(http,w.ROUTE+'?page_size=2');q=w.get(http,p['next'])
        ck('native order and pagination identical',p['items']+q['items']==final and w.get(http,q['next'])['items']==[])
        ck('only two durable receipt entities',len(w.get(base,'/ngsi-ld/v1/entities?type='+w.TYPE))==2)
    finally:
        if s:s.shutdown();s.server_close()
        proc.terminate();proc.wait(timeout=5);log.close()
out=dict(checks=checks,passed=len(checks),prior_native_checks=len(n['checks']),elapsed_seconds=round(time.monotonic()-started,3),native_capture_sha256=hashlib.sha256(native).hexdigest(),broker_binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),broker_commit=w.BROKER,limitations='This run replays a previously recorded synthetic native-query capture. It does not re-run Neo4j or the OSB query functions. Public response fields projected using pinned schema. Not actual OSB HTTP API, full database, write compatibility, or Enterprise replacement.')
print(json.dumps(out,indent=2))
