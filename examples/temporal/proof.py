import asyncio
import hashlib
import html
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote
from temporalio import activity, workflow
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.worker import Worker, UnsandboxedWorkflowRunner
from temporalio.api.enums.v1 import EventType
from google.protobuf import json_format

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "artifacts" / uuid.uuid4().hex[:12]
PROCS = []
PORTS = []

def check(c, label):
    if not c:
        raise AssertionError(label)
    print("PASS",label,flush=True)

def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]

def request(url, data=None, method=None):
    headers = {"Content-Type":"application/json"}
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            raw=r.read()
            return r.status,json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw=e.read()
        return e.code,json.loads(raw) if raw else None

def start(args,name,env=None):
    log=(RUN/f"{name}.log").open("w")
    p=subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=RUN, env=env)
    PROCS.append((p,log))
    return p

def stop(p):
    if p.poll() is None:
        p.terminate()
        try: p.wait(timeout=15)
        except subprocess.TimeoutExpired: p.kill(); p.wait()

def wait_health(base,p):
    for _ in range(100):
        if p.poll() is not None: raise RuntimeError("broker terminated")
        try:
            st,d=request(base+"/health")
            if st==200: return d
        except (OSError,urllib.error.URLError): pass
        time.sleep(.1)
    raise RuntimeError("broker unavailable")

def dump(name,data):
    (RUN/name).write_text(json.dumps(data,sort_keys=True,indent=2,default=str)+"\n")

@activity.defn(name="ReviewDecision")
async def review(case: str) -> str:
    return "approved" if case=="approved" else "declined"

@activity.defn(name="RecordSyntheticEffect")
async def effect(case: str) -> str:
    # Synthetic side effect: local file receipt, no external system.
    payload=b"synthetic-effect-completed\n"
    (RUN/"effect.txt").write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()

@activity.defn(name="Notification.ok")
async def notify_ok() -> str:
    return "synthetic notification acknowledgement"

@activity.defn(name="Notification.fail")
async def notify_fail() -> str:
    raise ApplicationError("synthetic unavailable notification",non_retryable=True)

@workflow.defn
class CaseWorkflow:
    @workflow.run
    async def run(self,case: str) -> str:
        kw=dict(start_to_close_timeout=timedelta(seconds=10),retry_policy=RetryPolicy(maximum_attempts=1))
        decision=await workflow.execute_activity("ReviewDecision",case,**kw)
        if decision=="approved":
            await workflow.execute_activity("RecordSyntheticEffect",case,**kw)
        await workflow.execute_activity("Notification.ok",**kw)
        try:
            await workflow.execute_activity("Notification.fail",**kw)
        except ActivityError:
            # Show auxiliary terminal failure even when workflow handles it.
            pass
        return decision

async def wait_temporal(address,p):
    for _ in range(80):
        if p.poll() is not None: raise RuntimeError("Temporal dev server terminated")
        try:
            return await asyncio.wait_for(Client.connect(address), timeout=2)
        except Exception:
            await asyncio.sleep(.25)
    raise RuntimeError("Temporal dev server unavailable")

def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def payload_value(result):
    if not result: return None
    return json.loads(result.payloads[0].data) if result.payloads else None

def collect(h,case):
    rows=[]
    scheduled={}
    for e in h.events:
        typ=EventType.Name(e.event_type)
        d=json_format.MessageToDict(e,preserving_proto_field_name=True)
        if typ=="EVENT_TYPE_ACTIVITY_TASK_SCHEDULED":
            a=e.activity_task_scheduled_event_attributes
            scheduled[e.event_id]={"activityID":a.activity_id,"activityType":a.activity_type.name,"scheduledEventID":e.event_id}
        elif typ in ("EVENT_TYPE_ACTIVITY_TASK_COMPLETED","EVENT_TYPE_ACTIVITY_TASK_FAILED","EVENT_TYPE_ACTIVITY_TASK_TIMED_OUT","EVENT_TYPE_ACTIVITY_TASK_CANCELED"):
            key=typ.removeprefix("EVENT_TYPE_").lower()+"_event_attributes"
            a=getattr(e,key)
            row=scheduled[a.scheduled_event_id].copy()
            row.update(workflowID=h.workflow_id,runID=h.run_id,namespace="default",terminalEventID=e.event_id,outcome=typ.removeprefix("EVENT_TYPE_ACTIVITY_TASK_").lower(),eventDigest=sha(d),case=case)
            row["defaultVisible"]=(row["outcome"]!="completed" or not row["activityType"].startswith("Notification."))
            if typ=="EVENT_TYPE_ACTIVITY_TASK_COMPLETED": row["result"]=payload_value(a.result)
            else: row["result"]=None
            rows.append(row)
    return rows

def receipt(r):
    rid="urn:ngsi-ld:WorkflowReceipt:"+sha([r["namespace"],r["workflowID"],r["runID"],r["terminalEventID"]])
    return {"id":rid,"type":"WorkflowReceipt",**{k:{"type":"Property","value":v} for k,v in r.items() if v is not None}}

def publish(base,r):
    obj=receipt(r)
    s,_=request(base+"/ngsi-ld/v1/entities",obj,"POST")
    if s==409:
        st,old=request(base+"/ngsi-ld/v1/entities/"+quote(obj["id"],safe=":"))
        if st!=200: raise RuntimeError("duplicate unreadable")
        if not all(old.get(k)==v for k,v in obj.items()): raise RuntimeError("conflicting receipt")
    elif s!=201: raise RuntimeError(f"receipt failed status {s}")
    return obj["id"],s

def generate_overview(histories,rows,receipts):
    e=html.escape
    css="""*{box-sizing:border-box}body{font:15px/1.55 system-ui,sans-serif;color:#163048;background:#f1f5f7;margin:0}
    header{background:#123047;color:#f4f8fb;padding:44px max(5vw,calc((100vw - 1200px)/2)) 40px}
    h1{font-size:clamp(30px,4vw,46px);line-height:1.14;margin:.35em 0}.eyebrow{text-transform:uppercase;letter-spacing:.18em;color:#afd7dc;font-size:12px;font-weight:700}
    header p{max-width:58rem;color:#d2dfe9;font-size:16px;margin:0}main{max-width:1200px;margin:auto;padding:24px}
    .summary{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:22px}.metric{background:white;border:1px solid #d7e1e6;padding:18px;border-radius:12px}
    .metric b{display:block;font-size:28px;line-height:1.1}.metric span{color:#52687a;font-size:13px}article,.evidence-section{border:1px solid #d7e1e6;border-radius:15px;background:white;padding:24px;margin:16px 0;box-shadow:0 2px 6px #1630480b}
    h2{margin:0}p{margin:.5em 0}.casehead{display:flex;justify-content:space-between;align-items:center;gap:12px}.pill{padding:5px 12px;border-radius:999px;background:#dceee8;color:#185746;font-size:13px;font-weight:700}
    .ids{font-size:12px;color:#52687a;overflow-wrap:anywhere;margin-bottom:16px}a{color:#136c87;text-decoration:none;font-weight:600}a:hover{text-decoration:underline}a:focus-visible{outline:3px solid #126e82;outline-offset:2px}
    .activity{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 14px;border-top:1px solid #e1e7e9;padding:16px 0}.activity h3{margin:0;font-size:17px}.activity .state{font-size:12px;color:#17684b;background:#e2f3eb;padding:4px 10px;border-radius:999px;align-self:start;font-weight:700}
    .activity.failed .state{background:#fbe9e7;color:#922c2c}.activity.failed h3{color:#922c2c}.sub{color:#52687a;font-size:13px;overflow-wrap:anywhere}.links{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:7px 18px;font-size:13px}
    details{border-top:1px solid #e1e7e9;padding:13px 0}summary{cursor:pointer;font-weight:650;color:#315268}.event{border-left:3px solid #d8e4e8;padding:8px 12px;margin:12px 0;scroll-margin-top:16px}
    .event:target{border-left-color:#0d8593;background:#e8f7f8}.event h3{margin:0;font-size:15px;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f6f7;border-radius:8px;padding:14px;font-size:11px}
    footer{color:#52687a;font-size:13px;padding:18px 0}.notice{border-left:4px solid #88bacc;padding:12px 16px;background:#eaf2f6;margin:12px 0 24px}
    @media(max-width:650px){main{padding:12px}.summary{grid-template-columns:1fr 1fr}article,.evidence-section{padding:16px}.activity{grid-template-columns:minmax(0,1fr)}}
    """
    parts=["<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Temporal workflow evidence</title><style>",css,"</style><header><div class='eyebrow'>Independent reference witness • Synthetic data</div><h1>From workflow history to business evidence.</h1><p>Understand what happened at a glance. Open any activity to examine its exact native Temporal event or its selected Antares Core evidence receipt.</p></header><main>"]
    visible=[r for r in rows if r['defaultVisible']];hidden=[r for r in rows if not r['defaultVisible']]
    parts.append("<section class='summary' aria-label='Run summary'>")
    for n,label in [(len(histories),'Completed workflow cases'),(len(visible),'Visible business and failure steps'),(len(hidden),'Collapsed successful notifications'),(len(receipts),'Persisted evidence receipts')]:
        parts.append(f"<div class='metric'><b>{n}</b><span>{e(label)}</span></div>")
    parts.append("</section><div class='notice'>The default view collapses successful auxiliary activities only. Failure events remain visible. Native Temporal Event History is unchanged; the broker retains a selected, separate evidence projection.</div>")
    for case,h in histories.items():
        cid=e(case)
        all_rows=[r for r in rows if r["case"]==case]
        parts.append(f"<article><div class='casehead'><h2>Case: {cid.capitalize()}</h2><span class='pill'>Workflow completed</span></div><div class='ids'>Namespace: default • Workflow: {e(h.workflow_id)}<br>Run ID: {e(h.run_id)} • <a href='{cid}-history.json'>Full native history JSON</a></div>")
        for r in [r for r in all_rows if r["defaultVisible"]]:
            label=e(r["activityType"]); outcome=e(r["outcome"]); link=f'{cid}-event-{r["terminalEventID"]}'
            rid=receipt(r)['id']
            description=({'ReviewDecision':"Decision recorded: "+str(r['result']),'RecordSyntheticEffect':"Local synthetic effect recorded; SHA-256 matches observed file",'Notification.fail':"Auxiliary activity failed; workflow continued"}).get(r['activityType'],str(r['result']))
            parts.append(f"<div class='activity {outcome}'><div><h3>{label}</h3><div class='sub'>{e(description)} • Activity ID {e(r['activityID'])}</div></div><span class='state'>{outcome}</span><div class='links'><a class='scheduled' href='#{cid}-event-{r['scheduledEventID']}'>Scheduled event {r['scheduledEventID']}</a><a href='#{link}' class='terminal'>Terminal event {r['terminalEventID']}</a><a class='evidence' href='#receipt-{rid.split(':')[-1]}'>Evidence receipt</a></div></div>")
        parts.append("<details class='aux'><summary>Reveal successful low-importance notifications</summary>")
        for r in [r for r in all_rows if not r["defaultVisible"]]:
            parts.append(f"<p><b>{e(r['activityType'])}</b> — completed • activity ID {e(r['activityID'])} • <a href='#{cid}-event-{r['scheduledEventID']}'>Scheduled event {r['scheduledEventID']}</a> • <a href='#{cid}-event-{r['terminalEventID']}'>Terminal event {r['terminalEventID']}</a></p>")
        parts.append("</details><details class='native'><summary>Inspect all native events ({})</summary>".format(len(h.events)))
        for event in h.events:
            data=e(json.dumps(json_format.MessageToDict(event,preserving_proto_field_name=True),indent=2))
            parts.append(f"<div class='event' id='{cid}-event-{event.event_id}'><h3>Event {event.event_id}: {EventType.Name(event.event_type)}</h3><pre>{data}</pre></div>")
        parts.append("</details></article>")
    parts.append("<section class='evidence-section'><h2>Antares Core evidence receipts</h2><p>Actual post-restart broker readback. Selected receipts are tied to source namespace, workflow, run, activity and native terminal event. <a href='receipts.json'>Download receipt readback</a>.</p><details class='all-receipts'><summary>Inspect all persisted receipts</summary>")
    for rid,obj in receipts.items():
        parts.append(f"<div class='event' id='receipt-{rid.split(':')[-1]}'><h3>{e(rid)}</h3><pre>{e(json.dumps(obj,indent=2))}</pre></div>")
    parts.append("</details></section><footer>Temporal CLI 1.4.1 • Server 1.28.0 • Python SDK 1.13.0 • Antares Core 0.1.0 preview. Offline synthetic witness; no production or compliance claim.</footer></main>")
    parts.append("""<script>
    function showNativeEvent() {
      const node = document.getElementById(location.hash.slice(1));
      if (!node) return;
      const details = node.closest('details');
      if (details) details.open = true;
      node.scrollIntoView({block:'start'});
    }
    window.addEventListener('hashchange', showNativeEvent);
    showNativeEvent();
    </script>""")
    (RUN/"overview.html").write_text("".join(parts)+"</html>")

async def main():
    RUN.mkdir(parents=True)
    tp, bp = port(),port()
    PORTS.extend([tp,bp])
    address=f"127.0.0.1:{tp}"
    base=f"http://127.0.0.1:{bp}"
    temporal=ROOT/"bin/temporal"
    ant=next(ROOT.glob("bin/antares-core-*/antares-core"))
    env={**os.environ,"ANTARES_BIND":f"127.0.0.1:{bp}","ANTARES_STORE":"sqlite","ANTARES_DATA_FILE":str(RUN/"receipts.db"),"ANTARES_REMOTE_CONTEXTS":"false"}
    server=start([str(temporal),"server","start-dev","--ip","127.0.0.1","--port",str(tp),"--headless","--db-filename",str(RUN/"history.db")],"temporal")
    broker=start([str(ant)],"antares-1",env)
    health=wait_health(base,broker); dump("antares-health.json",health)
    check(health.get("broker")=="antares-core","native Antares Core health")
    client=await wait_temporal(address,server)
    histories={}; rows=[]
    queue="proof-"+RUN.name
    async with Worker(client,task_queue=queue,workflows=[CaseWorkflow],activities=[review,effect,notify_ok,notify_fail],workflow_runner=UnsandboxedWorkflowRunner()):
        for case in ("approved","declined"):
            handle=await client.start_workflow(CaseWorkflow.run,case,id=f"proof-{RUN.name}-{case}",task_queue=queue)
            result=await asyncio.wait_for(handle.result(),timeout=40)
            check(result==case,f"native workflow outcome {case}")
            h=await handle.fetch_history()
            histories[case]=h
            # SDK history export, not reconstructed fixture.
            (RUN/f"{case}-history.json").write_text(h.to_json())
            rows.extend(collect(h,case))
    check(len(rows)==7,"seven linked native terminal activities from two runs")
    check(all(r["terminalEventID"]>r["scheduledEventID"] for r in rows),"exact scheduled-to-terminal linkage")
    check(len([r for r in rows if not r["defaultVisible"]])==2,"only two successful auxiliary activities hidden")
    check(len([r for r in rows if r["outcome"]=="failed" and r["defaultVisible"]])==2,"both failed auxiliary activities retained in overview")
    effects=[r for r in rows if r["activityType"]=="RecordSyntheticEffect"]
    check(len(effects)==1 and effects[0]["case"]=="approved" and effects[0]["result"]==hashlib.sha256((RUN/"effect.txt").read_bytes()).hexdigest(),"actual synthetic effect artifact hash verified; declined case has no actual effect")
    selected=[r for r in rows if r["defaultVisible"]]
    before={}
    for r in selected:
        rid,s=publish(base,r); check(s==201,"create selected receipt "+rid[-12:])
        st,obj=request(base+"/ngsi-ld/v1/entities/"+quote(rid,safe=":")); check(st==200,"read receipt "+rid[-12:]); before[rid]=obj
    check(all(publish(base,r)[1]==409 for r in selected),"idempotent replay yields five duplicates")
    bad={**selected[0],"result":"tamper"}
    try: publish(base,bad)
    except RuntimeError as e: check(str(e)=="conflicting receipt","conflicting event-key replay rejected")
    else: raise AssertionError("conflict accepted")
    stop(broker)
    broker=start([str(ant)],"antares-2",env)
    wait_health(base,broker)
    for rid,obj in before.items():
        st,after=request(base+"/ngsi-ld/v1/entities/"+quote(rid,safe=":"))
        check(st==200 and after==obj,"restart receipt exact readback "+rid[-12:])
    # Verify native history remains exactly identical after projection.
    for case,h in histories.items():
        reread=await client.get_workflow_handle(h.workflow_id,run_id=h.run_id).fetch_history()
        check(reread.to_json()==h.to_json(),f"native Event History unchanged {case}")
    dump("overview.json",rows);dump("receipts.json",before)
    generate_overview(histories,rows,before)
    print("ARTIFACTS",RUN,flush=True)
    return tp,bp

if __name__=="__main__":
    ports=()
    try:
        ports=asyncio.run(main())
    finally:
        for p,log in reversed(PROCS):
            stop(p);log.close()
        check(all(p.poll() is not None for p,_ in PROCS),"all owned processes terminated")
        for p in PORTS:
            with socket.socket() as s:
                check(s.connect_ex(("127.0.0.1",p))!=0,f"port closed {p}")
