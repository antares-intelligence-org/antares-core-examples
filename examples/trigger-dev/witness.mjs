import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {spawn} from "node:child_process";
import net from "node:net";
import {once} from "node:events";
import {DatabaseSync} from "node:sqlite";
import {retry, metadata} from "@trigger.dev/sdk";
import {runInMockTaskContext} from "@trigger.dev/core/v3/test";
import {taskContext} from "@trigger.dev/core/v3";

const started = Date.now();
const dir = fs.mkdtempSync(path.join(process.cwd(), "run-"));
const bin = path.resolve("antares-core-v0.1.0-x86_64-unknown-linux-gnu/antares-core");
const port = await new Promise((resolve,reject) => {
  const server = net.createServer(); server.on("error", reject);
  server.listen(0,"127.0.0.1",()=>{ const port = server.address().port; server.close(()=>resolve(port)); });
});
const base = "http://127.0.0.1:"+port;
const localFetch = (url, options={}) => fetch(base+url, {
  ...options, redirect:"error", signal:AbortSignal.timeout(2000)
});
const logfile = fs.openSync(path.join(dir,"broker.log"),"a");
let broker, db;
let passed = 0;
function check(value, message) { assert.ok(value,message); passed++; console.log("PASS",message); }
const digest = str => createHash("sha256").update(str).digest("hex");
const sleep = ms => new Promise(r=>setTimeout(r,ms));
async function start() {
  broker = spawn(bin,[],{cwd:dir,env:{...process.env,ANTARES_BIND:"127.0.0.1:"+port,ANTARES_STORE:"sqlite",ANTARES_DATA_FILE:path.join(dir,"broker.sqlite"),ANTARES_FSYNC:"1"},stdio:["ignore",logfile,logfile]});
  for(let i=0; i<100; i++) {
    if(broker.exitCode!==null) throw Error("broker exited; see broker.log");
    try { const res=await localFetch("/health"); if(res.ok) return await res.json(); } catch {}
    await sleep(50);
  }
  throw Error("Broker not ready");
}
function validateHealth(health, label) {
  check(health.status==="UP" && health.broker==="antares-core" &&
    health.version==="0.1.0" &&
    health.commit==="4ef982cbc23c7b08ae8821f4c8f8c4db831044de" &&
    health.durability==="sqlite-fsync" && health.store?.kind==="sqlite" &&
    health.store?.effective?.synchronous==="FULL" &&
    health.store?.effective?.fullfsync===true,
    label+" verifies the pinned release and effective SQLite FULL fsync");
}
async function stop() {
  if(broker && broker.exitCode===null && broker.signalCode===null) {
    const done=once(broker,"exit"); broker.kill("SIGTERM");
    const timeout=setTimeout(()=>broker.kill("SIGKILL"),2000); await done; clearTimeout(timeout);
  }
}
const payload={action:"update-synthetic-record",item:"demo-record-001",value:"revised"};
const hash=digest(JSON.stringify(payload));
const expected = new Map();
const property=value=>({type:"Property",value});
const receiptId=(run,attempt,phase)=>"urn:ngsi-ld:TriggerEvidenceReceipt:"+digest([run,attempt,phase].join("\0"));
async function read(id) {
  const res=await localFetch("/ngsi-ld/v1/entities/"+encodeURIComponent(id));
  if(res.status===404)return null;
  if(!res.ok)throw Error("read "+res.status+" "+await res.text());
  return await res.json();
}
async function write(run,attempt,phase,outcome){
  const id=receiptId(run,attempt,phase);
  const ctx=taskContext.ctx; assert.equal(ctx?.run.id,run,"receipt requires matching synthetic SDK task context");
  const fields={sourceSystem:"Trigger.dev SDK retry.onThrow",sourceVersion:"4.9.0",sourceMode:"local-sdk-fixture-not-platform-run",fixtureRunId:ctx.run.id,sdkTaskId:ctx.task.id,sdkRunIsTest:ctx.run.isTest,sdkTaskAttempt:ctx.attempt.number,sdkRetryAttempt:attempt,phase,outcome,payloadSha256:hash};
  const entity={id,type:"TriggerEvidenceReceipt",...Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,property(v)]))};
  const res=await localFetch("/ngsi-ld/v1/entities",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(entity)});
  if(res.status!==201 && res.status!==409) throw Error("write "+res.status+" "+await res.text());
  const actual=await read(id); assert.ok(actual);
  for(const [k,v] of Object.entries(fields)) assert.deepEqual(actual[k].value,v,"conflicting replay "+k);
  expected.set(id,fields);
  return res.status;
}
function mutate(run){
  // Separate side-effect system. Unique operation key deduplicates repeated execution.
  return db.prepare("INSERT OR IGNORE INTO effects VALUES (?,?,?)").run(run,hash,JSON.stringify(payload)).changes===1;
}
async function retrying() {
  const attempts=[];
  const result=await retry.onThrow(async({attempt})=>{
    attempts.push(attempt);
    await write("fixture-retry",attempt,"intent","requested");
    const changed=mutate(taskContext.ctx.run.id);
    if(attempt===1) {
      check(changed,"first SDK callback applies actual SQLite side effect");
      await write("fixture-retry",attempt,"effect","observed-new-effect");
      // Simulated lost response after commit and effect receipt, before terminal evidence.
      throw Error("injected lost response after committed effect");
    }
    check(!changed,"second SDK callback performs no additional effect");
    await write("fixture-retry",attempt,"effect","replayed-no-new-effect");
    await write("fixture-retry",attempt,"terminal","completed");
    return "replayed-no-new-effect";
  },{maxAttempts:2,minTimeoutInMs:1,maxTimeoutInMs:1,factor:1,randomize:false});
  check(JSON.stringify(attempts)==="[1,2]" && result==="replayed-no-new-effect","native SDK retry.onThrow automatically invokes callback twice");
}
try {
  const health=await start(); console.log("BROKER",JSON.stringify(health)); validateHealth(health,"initial health");
  db=new DatabaseSync(path.join(dir,"effects.sqlite"));
  db.exec("CREATE TABLE effects (operation TEXT PRIMARY KEY, hash TEXT NOT NULL, payload TEXT NOT NULL)");
  await runInMockTaskContext(async ({ctx})=>{
    check(ctx.run.id==="fixture-retry" && taskContext.ctx.run.id===ctx.run.id,"actual SDK test harness exposes synthetic run context");
    metadata.set("witness","retry-vs-effect");
    check(metadata.get("witness")==="retry-vs-effect","native SDK metadata manager stores witness label in mock task context");
    await retrying();
  },{ctx:{run:{id:"fixture-retry",isTest:true},task:{id:"receipt-witness"}}});
  check(db.prepare("SELECT count(*) AS n FROM effects WHERE operation=?").get("fixture-retry").n===1,"retry control has exactly one local state mutation");
  check(await read(receiptId("fixture-retry",1,"terminal"))===null,"first attempt has no terminal receipt; absence not failure proof");
  check((await read(receiptId("fixture-retry",1,"effect"))).outcome.value==="observed-new-effect" && (await read(receiptId("fixture-retry",2,"effect"))).outcome.value==="replayed-no-new-effect","evidence independently distinguishes observed mutation from no-op replay");
  await runInMockTaskContext(async()=>{
    check((await write("fixture-retry",2,"terminal","completed"))===409,"exact duplicate delivery conflicts and verifies the existing matching receipt");
    await assert.rejects(()=>write("fixture-retry",2,"terminal","fabricated"),/conflicting replay/);
  },{ctx:{run:{id:"fixture-retry",isTest:true},task:{id:"receipt-witness"}}});
  check(true,"conflicting replay rejected by comparing original receipt");
  await assert.rejects(()=>runInMockTaskContext(()=>retry.onThrow(async({attempt})=>{
    await write("fixture-unknown",attempt,"intent","requested");
    assert.ok(mutate("fixture-unknown"));
    throw Error("missing terminal injection");
  },{maxAttempts:1,minTimeoutInMs:1,maxTimeoutInMs:1,randomize:false}),{ctx:{run:{id:"fixture-unknown",isTest:true},task:{id:"receipt-witness"}}}),/missing terminal injection/);
  check(await read(receiptId("fixture-unknown",1,"terminal"))===null,"intent-only fixture has UNKNOWN terminal outcome despite independent side effect");
  check(db.prepare("SELECT count(*) AS n FROM effects").get().n===2,"independent database exposes two actual mutations, but receipt absence must remain unknown");
  await stop();
  const secondHealth=await start(); console.log("RESTART",JSON.stringify(secondHealth)); validateHealth(secondHealth,"restart health");
  for(const [id,fields] of expected){ const actual=await read(id); assert.ok(actual); for(const [k,v] of Object.entries(fields))assert.deepEqual(actual[k].value,v); }
  const actualEntities=await (await localFetch("/ngsi-ld/v1/entities?type=TriggerEvidenceReceipt&limit=50")).json();
  check(expected.size===6 && Array.isArray(actualEntities) && actualEntities.length===6,"all six exact receipts survived broker restart; no duplicate entity");
  check(await read(receiptId("fixture-unknown",1,"terminal"))===null,"missing terminal remains unknown after restart");
  const summary={passed,receipts:expected.size,expectedReceiptIds:[...expected.keys()],source:"@trigger.dev/sdk@4.9.0 retry.onThrow (actual SDK helper, not hosted/self-hosted scheduler)",effectRows:db.prepare("SELECT operation,hash FROM effects ORDER BY operation").all(),fixtureRunIds:true,unknownTerminal:true,elapsedMs:Date.now()-started};
  fs.writeFileSync(path.join(dir,"summary.json"),JSON.stringify(summary,null,2)+"\n"); console.log(JSON.stringify(summary,null,2));
} finally {
  db?.close(); await stop(); fs.closeSync(logfile);
  await new Promise((resolve,reject)=>{
    const socket=net.connect({host:"127.0.0.1",port});
    socket.setTimeout(2000);
    socket.once("connect",()=>{ socket.destroy(); reject(Error("unexpected listener after stop")); });
    socket.once("timeout",()=>{ socket.destroy(); reject(Error("cannot verify listener closure: timed out")); });
    socket.once("error",error=>{ socket.destroy(); if(error.code==="ECONNREFUSED")resolve(); else reject(error); });
  });
  console.log("CLEANUP: owned broker exits and listener unreachable");
}
