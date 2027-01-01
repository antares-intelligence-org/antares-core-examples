import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";

const source=fs.readFileSync("witness.mjs","utf8");
const suite=fs.mkdtempSync(path.join(process.cwd(),"controls-"));
const brokerDir="antares-core-v0.1.0-x86_64-unknown-linux-gnu";
function replaceExactly(s, before, after) {
  assert.equal(s.split(before).length,2,"mutation target must occur exactly once");
  return s.replace(before,after);
}
const controls=[
  {name:"dedup-disabled", before:"INSERT OR IGNORE INTO effects", after:"INSERT INTO effects", error:"UNIQUE constraint failed: effects.operation"},
  {name:"conflict-compare-disabled", before:'for(const [k,v] of Object.entries(fields)) assert.deepEqual(actual[k].value,v,"conflicting replay "+k);', after:"/* comparison disabled */", error:"Missing expected rejection"},
  {name:"unexpected-terminal", before:'assert.ok(mutate("fixture-unknown"));', after:'assert.ok(mutate("fixture-unknown")); await write("fixture-unknown",attempt,"terminal","fabricated");', error:"intent-only fixture has UNKNOWN terminal outcome"},
  {name:"wrong-start-backend", before:'ANTARES_STORE:"sqlite"', after:'ANTARES_STORE:"memory"', error:"initial health verifies the pinned release", healthLine:"BROKER"},
  {name:"wrong-restart-backend", before:'ANTARES_STORE:"sqlite"', after:'ANTARES_STORE:broker?"memory":"sqlite"', secondBefore:'ANTARES_DATA_FILE:path.join(dir,"broker.sqlite")', secondAfter:'ANTARES_DATA_FILE:path.join(dir,broker?"other-store":"broker.sqlite")', error:"restart health verifies the pinned release", healthLine:"RESTART"}
];
const results=[];
for(const control of controls) {
  const dir=path.join(suite,control.name);
  fs.mkdirSync(dir);
  fs.symlinkSync(path.resolve(brokerDir),path.join(dir,brokerDir),"dir");
  let mutant=replaceExactly(source,control.before,control.after);
  if(control.secondBefore) mutant=replaceExactly(mutant,control.secondBefore,control.secondAfter);
  fs.writeFileSync(path.join(dir,"witness.mjs"),mutant);
  const result=spawnSync(process.execPath,["witness.mjs"],{cwd:dir,encoding:"utf8",timeout:30000,maxBuffer:1024*1024});
  assert.ifError(result.error);
  const log=result.stdout+result.stderr;
  fs.writeFileSync(path.join(dir,"probe.log"),log);
  assert.equal(result.status,1,control.name+" must exit 1");
  assert.ok(log.includes(control.error),control.name+" must fail for expected reason");
  assert.ok(log.includes("CLEANUP: owned broker exits and listener unreachable"),control.name+" must clean up");
  let actualStore=null;
  if(control.healthLine) {
    const line=log.split("\n").find(s=>s.startsWith(control.healthLine+" "));
    assert.ok(line,"mutant must report actual health");
    actualStore=JSON.parse(line.slice(control.healthLine.length+1)).store.kind;
    assert.notEqual(actualStore,"sqlite","mutant must change effective store");
  }
  const entry={name:control.name,exit:result.status,expectedFailure:control.error,actualStore,cleanupVerified:true,logSha256:createHash("sha256").update(log).digest("hex")};
  results.push(entry);
  console.log("KILLED",control.name,actualStore||"");
}
const summary={passed:results.length,results};
fs.writeFileSync(path.join(suite,"summary.json"),JSON.stringify(summary,null,2)+"\n");
console.log(JSON.stringify(summary,null,2));
