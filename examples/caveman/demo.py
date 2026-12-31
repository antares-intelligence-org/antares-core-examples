"""Synthetic local wire-level Caveman + Core evidence witness, no model calls."""
import os,json,urllib.request,urllib.error,subprocess,socket,hashlib,time,secrets,pathlib,threading,datetime
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
if not __debug__: raise SystemExit('Run without Python optimization: this witness requires assertions.')
D=pathlib.Path(os.environ['EVIDENCE_RUN_DIR']).resolve()
D.mkdir(parents=True,exist_ok=False)
CAVEMAN_BIN=str(pathlib.Path(os.environ['CAVEMAN_BIN']).resolve())
CORE_BIN=str(pathlib.Path(os.environ['CORE_BIN']).resolve())
def sha(x):return hashlib.sha256(x.encode() if isinstance(x,str) else x).hexdigest()
def enc(x):return json.dumps(x,separators=(',',':'),ensure_ascii=False,sort_keys=True).encode()
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def port():
 with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
cp,kp=port(),port()
token=secrets.token_hex(32)
baseenv={'PATH':'/usr/bin:/bin','HOME':'/tmp','DO_NOT_TRACK':'1'}
cenv={**baseenv,'CAVEMAN_TELEMETRY':'0','CAVEMAN_CACHE_WARM':'off','CAVEMAN_HOME':str(D.resolve()/'cave'),'CAVEMAN_LISTEN':f'127.0.0.1:{cp}','CAVEMAN_AUTH_TOKEN':token,'CAVEMAN_MODE':'record','CAVEMAN_MIDDLEWARE_MODE':'compress'}
kenv={**baseenv,'ANTARES_BIND':f'127.0.0.1:{kp}','ANTARES_STORE':'sqlite','ANTARES_DATA_FILE':str(D.resolve()/'core.db'),'ANTARES_REMOTE_CONTEXTS':'false'}
procs=[]
def launch(cmd,env,log):
 with open(D/log,'a') as f:p=subprocess.Popen(cmd,env=env,stdout=f,stderr=subprocess.STDOUT)
 procs.append(p);return p
def stop(p):
 p.terminate()
 try:p.wait(timeout=4)
 except subprocess.TimeoutExpired:p.kill();p.wait();raise RuntimeError('forced teardown')
 assert p.returncode==0,p.returncode
def req(base,path,body=None,headers=None,method=None):
 data=None if body is None else enc(body)
 rq=urllib.request.Request(base+path,data=data,headers={'Content-Type':'application/json',**(headers or {})},method=method)
 try:
  with urllib.request.urlopen(rq,timeout=3) as r:return r.status,json.loads(r.read() or b'null')
 except urllib.error.HTTPError as e:
  raw=e.read()
  try:p=json.loads(raw)
  except:p=raw.decode(errors='replace')
  return e.code,p
def await_health(base,p,route):
 for _ in range(100):
  if p.poll() is not None:raise RuntimeError(f'process exited {p.returncode}')
  try:
   status,payload=req(base,route)
   if status==200:return payload
  except OSError:pass
  time.sleep(.05)
 raise RuntimeError('health timed out')
cb=f'http://127.0.0.1:{cp}';kb=f'http://127.0.0.1:{kp}';api='/caveman/v1/middleware/'
H={'Authorization':'Bearer '+token,'Caveman-Middleware-Features':'http_status_v2, revision_tolerant'}
def cv(route,body=None):return req(cb,api+route,body,H)
def kget(path):return req(kb,path)
def prop(v):return {'type':'Property','value':v}
def attr(k,v):
 return {'type':'Relationship','object':v} if k in {'planReceipt','recoveryReceipt'} else prop(v)
events={}
def event(kind,key,fields):
 ident='urn:ngsi-ld:ContextReceipt:'+sha(('demo:'+key))[:32]
 expected={'id':ident,'type':'ContextReceipt','eventKind':prop(kind),'eventKey':prop(key),'metadataDigest':prop(sha(enc(fields))),**{k:attr(k,v) for k,v in fields.items()}}
 status,got=kget('/ngsi-ld/v1/entities/'+ident)
 if status==200:
  for k,v in expected.items():
   assert got.get(k)==v,('conflicting evidence',k,key)
  return ident,False
 assert status==404,(status,got)
 event_time=utc()
 expected['eventAt']={'type':'Property','value':event_time,'observedAt':event_time}
 status,body=req(kb,'/ngsi-ld/v1/entities',expected)
 assert status==201,(status,body)
 events[key]=ident
 return ident,True
def state(value,obs):
 ident='urn:ngsi-ld:ContextAvailability:demo'
 attr={'type':'Property','value':value,'observedAt':obs}
 if value=='recoverable':
  result=req(kb,'/ngsi-ld/v1/entities',{'id':ident,'type':'ContextAvailability','availability':attr})
  assert result[0]==201,result
 else:
  result=req(kb,'/ngsi-ld/v1/entities/'+ident+'/attrs',{'availability':attr},method='PATCH')
  assert result[0]==204,result
 return ident
# A deterministic local consumer, not a real model or provider. Capture actual bytes at the receiving boundary.
received=[]
class Sink(BaseHTTPRequestHandler):
 def do_POST(self):
  raw=self.rfile.read(int(self.headers['Content-Length']))
  body=json.loads(raw)
  result={'requestDigest':sha(raw),'contentDigest':sha(body['context']),'consumer':'synthetic-local-capture','policyId':'synthetic-hold-on-visible-failure-v1','decisionOutcome':'hold' if 'SYNTHETIC FAILURE' in body['context'] else 'unknown'}
  received.append(result)
  out=enc(result);self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(out)
 def log_message(self,*args):pass
sink=ThreadingHTTPServer(('127.0.0.1',0),Sink)
th=threading.Thread(target=sink.serve_forever,daemon=True);th.start()
sb=f'http://127.0.0.1:{sink.server_port}'
try:
 cave=launch([CAVEMAN_BIN,'serve'],cenv,'cave.log')
 core=launch([CORE_BIN],kenv,'core.log')
 cavehealth=await_health(cb,cave,'/health/live');corehealth=await_health(kb,core,'/health')
 assert corehealth['version']=='0.1.0' and corehealth['durability']=='sqlite-flush'
 status,cap=cv('capabilities');assert status==200
 tr='caveman.engine.log.v1'
 original='[INFO] test check completed successfully\n'*2000+'[ERROR] SYNTHETIC FAILURE: missing approval evidence\n'+'[INFO] test check completed successfully\n'*2000
 orig=sha(original)
 scope={'namespace':'example','session_id':'synthetic','branch_id':'main','cache_epoch':'0'}
 r={'schema_version':1,'request_id':'demo-request','logical_call_id':'demo-call','attempt_id':'try-1','idempotency_key':'demo-request','scope':scope,'sequence':1,'adapter':{'id':'example','version':'1','framework_version':'1','serialization_revision':'demo-v1'},'model':None,'mode':'compress','policy':{'revision':cap['policy_revision'],'transforms':[tr]},'segments':[{'id':'tool-1','source_id':'synthetic-log','kind':'tool_result','cache_region':'live_zone','content':original,'sha256':orig,'protected':False,'opaque':False}],'context_manifest':[{'id':'message-0','sha256':orig}],'recovery_binding':{'id':'demo-binding','kind':'host_tool','tool_name':'caveman_retrieve','overhead_text':'registered executor'}}
 status,plan=cv('optimize',r);assert status==200 and plan['status']=='optimized',plan.get('reason')
 assert len(plan['replacements'])==1
 x=plan['replacements'][0];proj=x['text'];handle=x['recovery_handle'];measure=plan['measurement']
 assert x['original_sha256']==orig and x['sha256']==sha(proj) and len(proj.encode())<len(original.encode())
 fields={'originalDigest':orig,'projectionDigest':sha(proj),'planDigest':sha(enc(plan)),'transformId':tr,'sourceBytes':len(original.encode()),'projectionBytes':len(proj.encode()),'inferredTokensBefore':measure['tokens_before'],'inferredTokensAfter':measure['tokens_after'],'measurementBasis':measure['basis'],'providerObservation':'unobserved'}
 planid,created=event('optimizationPlan','plan',fields);assert created
 assert event('optimizationPlan','plan',fields)==(planid,False)
 try:event('optimizationPlan','plan',{**fields,'projectionDigest':'0'*64})
 except AssertionError as e:assert 'conflicting evidence' in str(e)
 else:raise AssertionError('conflict accepted')
 sid=state('recoverable',utc())
 # Native receipt records intent. Our separate receipt records what the local receiving endpoint actually saw.
 payload={'context':proj,'run':'synthetic-local-1'}
 receipt={'schema_version':1,'scope':scope,'logical_call_id':'demo-call','attempt_id':'try-1','event_kind':'dispatch_intent','plan_id':plan['replacement_set_id'],'usage':None,'provider_request_sha256':sha(enc(payload))}
 status,native=cv('receipts',receipt);assert status==200 and native['basis']=='client_observed'
 event('dispatchIntent','intent',{'planReceipt':planid,'requestDigest':sha(enc(payload)),'consumerKind':'synthetic-local'})
 status,seen=req(sb,'/',payload);assert status==200 and seen['contentDigest']==sha(proj) and seen['requestDigest']==sha(enc(payload))
 seenid,_=event('consumerObserved','observed',{'planReceipt':planid,'requestDigest':seen['requestDigest'],'contentDigest':seen['contentDigest'],'consumerKind':seen['consumer'],'policyId':seen['policyId'],'decisionOutcome':seen['decisionOutcome']})
 # A deliberate unavailable Core blocks the strict synthetic delivery before its sink call.
 def strict_dispatch(key,payload):
  event('dispatchIntent',key,{'requestDigest':sha(enc(payload)),'consumerKind':'synthetic-local'})
  return req(sb,'/',payload)
 stop(core)
 try:strict_dispatch('unavailable-intent',{'context':proj,'run':'negative-control'})
 except OSError:pass
 else:raise AssertionError('Core unavailability failed open')
 assert len(received)==1
 core=launch([CORE_BIN],kenv,'core.log')
 await_health(kb,core,'/health')
 status,page=cv('retrieve',{'schema_version':1,'scope':scope,'handle':handle,'offset':0,'limit':262144,'query':''})
 assert status==200 and page['complete'] and page['text']==original and sha(page['text'])==orig
 recoverid,_=event('recoveryObserved','recovery',{'planReceipt':planid,'originalDigest':orig,'bytesVerified':len(original.encode()),'outcome':'exact'})
 # Explicitly record this second delivery, not merely a retrieval returned to an adapter.
 status,seen2=req(sb,'/',{'context':page['text'],'run':'synthetic-local-2'})
 assert status==200 and seen2['contentDigest']==orig and len(received)==2
 event('consumerObserved','observed-recovered',{'recoveryReceipt':recoverid,'requestDigest':seen2['requestDigest'],'contentDigest':seen2['contentDigest'],'consumerKind':seen2['consumer'],'policyId':seen2['policyId'],'decisionOutcome':seen2['decisionOutcome']})
 # Native deletion contract revokes the session; no raw source, compressed text or live recovery handle ever written to Core.
 status,delete=cv('sessions/delete',{'schema_version':1,'scope':scope})
 assert status==200 and delete['originals_deleted'] is True,delete
 status,missing=cv('retrieve',{'schema_version':1,'scope':scope,'handle':handle,'offset':0,'limit':262144,'query':''})
 assert status==410,(status,missing)
 status,denied=cv('receipts',receipt);assert status==410,(status,denied)
 event('recoveryUnavailable','deleted',{'planReceipt':planid,'outcome':'deleted','httpStatus':410,'originalsDeleted':True})
 state('deleted',utc())
 # Temporal and current state persist across actual broker restart.
 stop(cave);stop(core)
 core=launch([CORE_BIN],kenv,'core.log')
 await_health(kb,core,'/health')
 status,all_receipts=kget('/ngsi-ld/v1/entities?type=ContextReceipt&limit=100')
 assert status==200 and len(all_receipts)==6,(status,len(all_receipts))
 by_id={x['id']:x for x in all_receipts}
 assert by_id[seenid]['planReceipt']=={'type':'Relationship','object':planid}
 assert by_id[seenid]['decisionOutcome']['value']==seen['decisionOutcome']
 assert seen2['decisionOutcome']=='hold'
 assert by_id[recoverid]['planReceipt']=={'type':'Relationship','object':planid}
 rels=[a['object'] for x in all_receipts for a in x.values() if isinstance(a,dict) and a.get('type')=='Relationship']
 assert len(rels)==5 and all(t in by_id for t in rels),rels
 status,temporal=kget('/ngsi-ld/v1/temporal/entities/'+sid+'?options=temporalValues')
 print('temporal',status,temporal)
 assert status==200
 # The exact shape is independently inspected; test uses full temporal representation for both observedAt and broker times.
 status,history=kget('/ngsi-ld/v1/temporal/entities/'+sid+'?options=sysAttrs')
 assert status==200,(status,history)
 print('history',history)
 states=history['availability']
 assert [i['value'] for i in states]==['recoverable','deleted'],states
 assert all(i.get('observedAt') and i.get('createdAt') for i in states),states
 status,current=kget('/ngsi-ld/v1/entities/'+sid);assert status==200 and current['availability']['value']=='deleted'
 # Exclusion checks cover the entire data readback and actual writes constructed above, not arbitrary filesystem content.
 evidence=enc({'receipts':all_receipts,'current':current,'history':history})
 assert original.encode() not in evidence and proj.encode() not in evidence and handle.encode() not in evidence
 assert b'SYNTHETIC FAILURE' not in evidence
 assert event('optimizationPlan','plan',fields)==(planid,False)
 res={'core':corehealth['commit'],'runtime_release':'bin-v5.1.0','runtime_build_reported':cap['runtime_build'],'compression':{'original_bytes':len(original.encode()),'projection_bytes':len(proj.encode()),'inferred_tokens_before':measure['tokens_before'],'inferred_tokens_after':measure['tokens_after'],'provider_billing':'not_measured'},'native_receipts':'client_observed; post-deletion denied 410','observed_digests_distinct':sha(proj)!=orig,'synthetic_decisions':[seen['decisionOutcome'],seen2['decisionOutcome']],'retrieved_exact':True,'native_delete_410':True,'core_receipts_after_restart':len(all_receipts),'verified_relationship_edges':len(rels),'core_availability_history':[i['value'] for i in states],'replay_dedup':True,'conflicting_payload_refused':True,'text_or_handle_in_core_readback':False,'core_unavailable_blocks_strict_synthetic_delivery':True,'model_calls':0}
 (D/'result.json').write_bytes(enc(res)+b'\n')
 print(json.dumps(res,indent=2))
finally:
 sink.shutdown();sink.server_close();th.join(timeout=2)
 for p in reversed(procs):
  if p.poll() is None:stop(p)
 assert all(p.poll() is not None for p in procs)
 for endpoint in (cp,kp,sink.server_port):
  with socket.socket() as sock:
   sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
   sock.bind(('127.0.0.1',endpoint))
 print('cleanup',[(p.pid,p.returncode) for p in procs], 'all three ports free')
