#!/usr/bin/env python3
"""Synthetic OpenTelemetry collector -> Antares Core metadata receipt witness.
No provider/model/patient data. Local observer's claims, not attestation.
"""
import datetime as dt, hashlib, json, os, pathlib, secrets, socket, subprocess, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON, ALWAYS_OFF
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.trace import Status, StatusCode

D=pathlib.Path(os.environ['EVIDENCE_RUN_DIR']).resolve(); D.mkdir(mode=0o700,parents=False,exist_ok=False)
CORE=pathlib.Path(os.environ['ANTARES_CORE_BIN']).resolve(); OTEL=pathlib.Path(os.environ['OTELCOL_BIN']).resolve()
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0)); return s.getsockname()[1]
def now_ns():return time.time_ns()
def tstamp(ns):return dt.datetime.fromtimestamp(int(ns)/1e9,dt.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def http(url,obj=None):
    data=None if obj is None else json.dumps(obj,separators=(',',':')).encode()
    req=urllib.request.Request(url,data=data,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=8) as r:return r.status,json.loads(r.read() or b'null')
    except urllib.error.HTTPError as e:
        raw=e.read();
        try:return e.code,json.loads(raw or b'null')
        except ValueError:return e.code,raw.decode(errors='replace')
def prop(v,**extra):return {'type':'Property','value':v,**extra}
ports=set()
while len(ports)<3:ports.add(port())
cp,op,ap=sorted(ports); broker=f'http://127.0.0.1:{cp}'; collector=f'http://127.0.0.1:{op}'; store=broker+'/ngsi-ld/v1/entities'
procs=[]; streams=[]; trace_spans=[]; write_counts={'created':0,'replay':0,'conflict':0}; lock=threading.Lock()
keys={'event_id','run_id','step_id','phase','effect','tool','before_digest','after_digest','args_digest','result_digest'}
class Conflict(Exception):pass
class Adapter(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def response(self,status,body):
        b=json.dumps(body).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def do_POST(self):
        try:
            length=int(self.headers.get('Content-Length','0')); assert 0<length<250_000
            x=json.loads(self.rfile.read(length)); assert self.path in ('/v1/traces','/v1/logs')
            with lock:
                if self.path=='/v1/traces':
                    for resource in x['resourceSpans']:
                        for scope in resource['scopeSpans']:
                            for s in scope['spans']:
                                a={a['key']: a['value'].get('stringValue') for a in s.get('attributes',[])}
                                trace_spans.append({'traceId':s['traceId'],'spanId':s['spanId'],'status':s['status'].get('code'),'name':s['name'],'run':a['example.run_id'],'tool':a['gen_ai.tool.name']})
                else:
                    for resource in x['resourceLogs']:
                        for scope in resource['scopeLogs']:
                            for log in scope['logRecords']:
                                assert log['body']['stringValue']=='synthetic.evidence.observation'
                                a={a['key']: a['value']['stringValue'] for a in log['attributes']}
                                wanted={'example.evidence.'+k for k in keys}; assert set(a)==wanted
                                md={k:a['example.evidence.'+k] for k in keys}; md.update(trace_id=log['traceId'],span_id=log['spanId'],source_time=log['timeUnixNano'],source_observed_time=log['observedTimeUnixNano'])
                                assert len(md['trace_id'])==32 and len(md['span_id'])==16
                                h=digest(md); eid='urn:ngsi-ld:OtelEvidenceReceipt:'+md['event_id']; existing,old=http(store+'/'+eid)
                                if existing==200:
                                    if old['receiptDigest']['value']!=h:write_counts['conflict']+=1;raise Conflict()
                                    write_counts['replay']+=1;continue
                                assert existing==404,(existing,old)
                                ent={'id':eid,'type':'OtelEvidenceReceipt','receiptDigest':prop(h,observedAt=tstamp(md['source_time'])),'collectorReceivedAt':prop(tstamp(now_ns())),**{k:prop(v) for k,v in md.items()}}
                                code,body=http(store,ent);assert code==201,(code,body);write_counts['created']+=1
            self.response(200,{})
        except Conflict:self.response(400,{'code':3,'message':'conflicting evidence identity'})
        except Exception as e:self.response(503,{'code':14,'message':str(e)[:200]})
def launch(cmd,env=None,name='proc'):
    f=open(D/(name+'.log'),'wb');streams.append(f);p=subprocess.Popen(cmd,env=env,stdout=f,stderr=subprocess.STDOUT);procs.append(p);return p
def ready(url,p):
    for _ in range(100):
        if p.poll() is not None:raise RuntimeError(f'process exited {p.returncode}: {url}')
        try:
            code,data=http(url);return code,data
        except (OSError,ValueError):time.sleep(.1)
    raise RuntimeError('not ready '+url)
def launch_core():
    p=launch([str(CORE)],{'PATH':'/usr/bin:/bin','HOME':str(D),'ANTARES_BIND':f'127.0.0.1:{cp}','ANTARES_STORE':'sqlite','ANTARES_DATA_FILE':str(D/'core.sqlite'),'ANTARES_REMOTE_CONTEXTS':'false'},'core-'+str(len(procs)));code,h=ready(broker+'/health',p);assert code==200 and h['commit']=='4ef982cbc23c7b08ae8821f4c8f8c4db831044de';return p
def stop(p):
    p.terminate();p.wait(timeout=16);assert p.returncode==0,p.returncode

def log_envelope(run,phase,effect,before,after,ctx,arg_hash,result_hash):
    eid=run+'-'+phase; ts=now_ns(); meta={'event_id':eid,'run_id':run,'step_id':'policy-step','phase':phase,'effect':effect,'tool':'synthetic_policy_update','before_digest':before,'after_digest':after,'args_digest':arg_hash,'result_digest':result_hash}
    return {'resourceLogs':[{'resource':{'attributes':[{'key':'service.name','value':{'stringValue':'synthetic-evidence-demo'}}]},'scopeLogs':[{'scope':{'name':'example.evidence'},'logRecords':[{'timeUnixNano':str(ts),'observedTimeUnixNano':str(now_ns()),'traceId':f'{ctx.trace_id:032x}','spanId':f'{ctx.span_id:016x}','flags':int(ctx.trace_flags),'body':{'stringValue':'synthetic.evidence.observation'},'attributes':[{'key':'example.evidence.'+k,'value':{'stringValue':v}} for k,v in sorted(meta.items())]}]}]}]}
def records():
    status,rows=http(store+'?type=OtelEvidenceReceipt&limit=1000&options=sysAttrs');assert status==200,(status,rows);return rows

def summarize(rows):
    return {r['run_id']['value']+':'+r['phase']['value']:{'effect':r['effect']['value'],'before':r['before_digest']['value'],'after':r['after_digest']['value'],'trace':r['trace_id']['value'],'span':r['span_id']['value'],'sourceTime':r['source_time']['value'],'brokerCreatedAt':r['createdAt'],'receiptDigest':r['receiptDigest']['value'],'collectorReceivedAt':r['collectorReceivedAt']['value']} for r in rows}
# Core receives metadata only from the separate app-defined logs channel; trace sink only retains minimal span identifiers.
config=f'''receivers:
  otlp:
    protocols:
      http:
        endpoint: 127.0.0.1:{op}
exporters:
  otlp_http/evidence:
    endpoint: http://127.0.0.1:{ap}
    encoding: json
    compression: none
    sending_queue:
      enabled: false
    retry_on_failure:
      enabled: false
service:
  telemetry:
    metrics:
      level: none
  pipelines:
    traces:
      receivers: [otlp]
      exporters: [otlp_http/evidence]
    logs:
      receivers: [otlp]
      exporters: [otlp_http/evidence]
'''
(D/'collector.yaml').write_text(config); server=ThreadingHTTPServer(('127.0.0.1',ap),Adapter);th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
originals={}; outcomes={}; providers=[]
try:
    core=launch_core(); subprocess.run([str(OTEL),'validate','--config',str(D/'collector.yaml')],check=True)
    otel=launch([str(OTEL),'--config',str(D/'collector.yaml')],name='collector')
    # Bind probe only; collector receives SDK spans and direct OTLP log JSON through its actual HTTP receiver.
    for _ in range(100):
        if otel.poll() is not None:raise RuntimeError('Collector exited')
        try:
            with socket.create_connection(('127.0.0.1',op),timeout=.1):break
        except OSError:time.sleep(.1)
    else:raise RuntimeError('Collector not ready')
    for sampler in (ALWAYS_ON,ALWAYS_OFF):
        provider=TracerProvider(sampler=sampler); provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=collector+'/v1/traces',timeout=8)));providers.append(provider)
    state=D/'synthetic-state.json';state.write_text(json.dumps({'value':'synthetic-approved','revision':0}))
    def perform(run,execute,target,sampled=True,omit_terminal=False):
        provider=providers[0 if sampled else 1]; tracer=provider.get_tracer('example.evidence');before=json.loads(state.read_text());bh=digest(before);arg=digest({'target':target})
        with tracer.start_as_current_span('execute_tool synthetic_policy_update',attributes={'gen_ai.operation.name':'execute_tool','gen_ai.tool.name':'synthetic_policy_update','example.run_id':run}) as span:
            ctx=span.get_span_context();assert ctx.trace_flags.sampled==sampled
            e=log_envelope(run,'start','intent',bh,bh,ctx,arg,digest({'phase':'start'}));assert http(collector+'/v1/logs',e)[0]==200
            if execute:state.write_text(json.dumps({'value':target,'revision':before['revision']+1}))
            after=json.loads(state.read_text());ah=digest(after);effect='executed' if ah!=bh else 'proposed';assert (ah!=bh)==execute
            terminal=log_envelope(run,'terminal',effect,bh,ah,ctx,arg,digest({'effect':effect,'state_digest':ah}))
            if not omit_terminal:assert http(collector+'/v1/logs',terminal)[0]==200;originals[run]=terminal
            span.set_status(Status(StatusCode.OK)); outcomes[run]={'effect':effect,'sampled':sampled,'trace':f'{ctx.trace_id:032x}','span':f'{ctx.span_id:016x}'}
    perform('r1',False,'synthetic-revoked');perform('r2',True,'synthetic-revoked');perform('r3',True,'synthetic-approved',sampled=False);perform('r4',False,'synthetic-revoked',omit_terminal=True)
    for p in providers:assert p.force_flush(timeout_millis=5000)
    spans={s['run']:s for s in trace_spans};assert set(spans)=={'r1','r2','r4'},spans
    assert {s['status'] for s in spans.values()} in ({1},{'STATUS_CODE_OK'}) and len({s['name'] for s in spans.values()})==1
    rows=records(); before=summarize(rows);assert len(rows)==7
    assert before['r1:terminal']['effect']=='proposed' and before['r1:terminal']['before']==before['r1:terminal']['after']
    assert before['r2:terminal']['effect']=='executed' and before['r2:terminal']['before']!=before['r2:terminal']['after']
    assert before['r3:terminal']['effect']=='executed' and 'r3' not in spans
    assert 'r4:start' in before and 'r4:terminal' not in before
    for run in ('r1','r2','r3'):
        assert before[run+':terminal']['trace']==outcomes[run]['trace'];assert before[run+':terminal']['span']==outcomes[run]['span']
    assert http(collector+'/v1/logs',originals['r2'])[0]==200;assert len(records())==7 and write_counts['replay']==1
    conflict=json.loads(json.dumps(originals['r2']));attrs=conflict['resourceLogs'][0]['scopeLogs'][0]['logRecords'][0]['attributes'];next(x for x in attrs if x['key']=='example.evidence.effect')['value']['stringValue']='proposed'; cstatus,cbody=http(collector+'/v1/logs',conflict);assert cstatus!=200 and write_counts['conflict']==1,(cstatus,cbody)
    assert summarize(records())==before
    stop(core); core=launch_core();after=summarize(records());assert after==before
    # An unavailable context broker produces a synchronous exporter failure. No claim of durable
    # Collector buffering. Resubmission is explicit and uses the same event ID and bytes.
    state_hash=digest(json.loads(state.read_text())); provider=providers[1]
    with provider.get_tracer('example.evidence').start_as_current_span('synthetic_readback') as span:
        unavailable_log=log_envelope('r5','terminal','read_only',state_hash,state_hash,span.get_span_context(),digest({'operation':'read_state'}),digest({'state_digest':state_hash}))
    stop(core); unavailable_status,_=http(collector+'/v1/logs',unavailable_log);assert unavailable_status!=200,unavailable_status
    core=launch_core();assert summarize(records())==before
    assert http(collector+'/v1/logs',unavailable_log)[0]==200
    final=summarize(records());assert len(final)==8 and final['r5:terminal']['effect']=='read_only'
    assert {k:v for k,v in final.items() if k!='r5:terminal'}==before
    assert http(collector+'/v1/logs',unavailable_log)[0]==200 and summarize(records())==final
    raw=json.dumps(records());assert 'synthetic-approved' not in raw and 'synthetic-revoked' not in raw
    result={'otelcol':'0.167.0','sdk':'1.46.2','antares_core':'0.1.0','actual_exported_spans':spans,'source_run_outcomes':outcomes,'receipt_count_after_first_restart':len(after),'receipt_count_final':len(final),'receipts':final,'counts':write_counts,'r4_evidence_status':'unknown_missing_terminal','r3_trace_absent_but_terminal_receipt_retained':True,'replay_unchanged':True,'conflict_http_status':cstatus,'restart_identical':True,'unavailable_broker_http_status':unavailable_status,'explicit_resubmit_after_restart_verified':True,'raw_payloads_stored':False,'model_calls':0,'scope':'synthetic application-declared observer; no cryptographic attestation, source completeness, cross-system atomicity, or compliance claims'}
    (D/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k not in ('receipts','actual_exported_spans','source_run_outcomes')},indent=2))
finally:
    for p in providers:p.shutdown()
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=16)
            except subprocess.TimeoutExpired:p.kill();p.wait()
    server.shutdown();server.server_close();th.join(timeout=3)
    for f in streams:f.close()
    for p in (cp,op,ap):
        with socket.socket() as s:s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('127.0.0.1',p))
    print('owned listeners released; process exit codes:',[p.returncode for p in procs])
