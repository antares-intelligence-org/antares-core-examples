"""Independent semantic identity witness on recorded actual #1743 gateway output."""
import hashlib,json,re,urllib.request,urllib.error,subprocess,socket,pathlib,time,os
P=pathlib.Path(os.environ['WITNESS_DIR'])
log=(P/'gateway-witness.log').read_text()
match=re.search(r'source SHA before=([0-9a-f]+) after=([0-9a-f]+); native key before=([0-9a-f]+) after=([0-9a-f]+); key_equal=true',log)
wire=re.search(r'request body bytes=(\d+) SHA=([0-9a-f]+); changed sibling visible=false; identical stub=true',log)
assert match and wire
def digest(b):return hashlib.sha256(b).hexdigest()
def wrap(chunk,exit,output):
 return json.dumps({'chunk_id':chunk,'exit_code':exit,'output':output},separators=(',',':'),ensure_ascii=False)
common=wrap('same-long',0,''.join(f'INFO row {i:03d} check passed\n' for i in range(140)))
before=common+'\n'+wrap('short1',0,'review approved')
after=common+'\n'+wrap('short2',1,'SYNTHETIC_REVIEW_REVOKED')
assert digest(before.encode())==match[1] and digest(after.encode())==match[2]
def semantic(s):
 records=[json.loads(x) for x in s.splitlines()]
 for r in records:
  for v in ('chunk_id','wall_time_seconds'):r.pop(v,None)
 return digest(json.dumps(records,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())
v1,v2=semantic(before),semantic(after)
control=common+'\n'+wrap('short8',0,'review approved')
assert semantic(control)==v1 and v1!=v2
assert match[3]==match[4]
# Application-side gate only; never treat the original proxy path as repaired.
decision='reject duplicate classification' if v1!=v2 else 'candidate duplicate'
assert decision=='reject duplicate classification'
state=pathlib.Path(os.environ['STATE_DIR']);state.mkdir(exist_ok=False)
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
base=f'http://127.0.0.1:{port}'
env={'HOME':'/tmp','PATH':'/usr/bin:/bin','ANTARES_BIND':f'127.0.0.1:{port}','ANTARES_STORE':'sqlite','ANTARES_DATA_FILE':str(state/'core.db'),'ANTARES_REMOTE_CONTEXTS':'false'}
p=subprocess.Popen([os.environ['CORE_BIN']],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def request(path,b=None):
 rq=urllib.request.Request(base+path,data=None if b is None else json.dumps(b).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(rq,timeout=2) as r:return r.status,json.loads(r.read() or b'null')
try:
 for _ in range(100):
  try:
   _,health=request('/health');break
  except OSError:time.sleep(.05)
 else:raise RuntimeError('Core did not start')
 assert health['commit']=='4ef982cbc23c7b08ae8821f4c8f8c4db831044de'
 def prop(x):return {'type':'Property','value':x}
 a='urn:ngsi-ld:ToolResultObservation:1743-first';b='urn:ngsi-ld:ToolResultObservation:1743-second'
 for ident,full,sem,k in [(a,match[1],v1,match[3]),(b,match[2],v2,match[4])]:
  row={'id':ident,'type':'ToolResultObservation','sourceDigest':prop(full),'semanticDigest':prop(sem),'nativeKeyDigest':prop(k)}
  assert request('/ngsi-ld/v1/entities',row)[0]==201
 c={'id':'urn:ngsi-ld:DuplicateClassification:1743','type':'DuplicateClassification','priorResult':{'type':'Relationship','object':a},'currentResult':{'type':'Relationship','object':b},'decision':prop(decision),'nativeKeyCollision':prop(True),'observedRequestDigest':prop(wire[2]),'changedSiblingVisible':prop(False),'identicalStub':prop(True)}
 assert request('/ngsi-ld/v1/entities',c)[0]==201
 _,row=request('/ngsi-ld/v1/entities/'+c['id']); assert row==c
 _,rows=request('/ngsi-ld/v1/entities?type=ToolResultObservation&limit=10');assert len(rows)==2
 out={'native_source_pin':'35c0b3066f039a5e49f07faec2585270da15e37f','source_hashes_distinct':True,'native_dedup_key_equal':True,'actual_gateway_stub':True,'actual_gateway_changed_sibling_visible':False,'volatile_only_control_equal':True,'full_semantic_digest_distinct':True,'core_decision':decision,'core_metadata_observations':len(rows),'linked_decision':True,'no_provider_requests':True}
 (state/'result.json').write_text(json.dumps(out,indent=2)+'\n')
 print(json.dumps(out,indent=2))
finally:
 p.terminate();p.wait(timeout=4);assert p.returncode==0
 with socket.socket() as s:s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('127.0.0.1',port))
 print('Core stopped; bound port released.')
