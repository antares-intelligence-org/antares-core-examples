"""Independent external snapshot receipt store and bounded consumer read projection."""
from __future__ import annotations
import argparse, copy, hashlib, json, os, pathlib, socket, subprocess, tempfile, time, urllib.request, urllib.parse, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
PIN="a9b55733c866f018143a4b4269d02f971cb7927dafada7731eef1788560dc395"
BROKER="4ef982cbc23c7b08ae8821f4c8f8c4db831044de"
TYPE="OsbConsumerSnapshot"
ROUTE="/v1/library/ct/codelist-terms"
LISTROUTE="/v1/library/ct/codelists"
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(x):return hashlib.sha256(canon(x)).hexdigest()
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def request(base,path,body=None):
    req=urllib.request.Request(base+path,data=None if body is None else canon(body),headers={"Content-Type":"application/json"})
    try:
        with opener.open(req,timeout=5) as r:
            b=r.read();return r.status,json.loads(b) if b else None
    except urllib.error.HTTPError as e:return e.code,None
def get(base,path):
    status,value=request(base,path);assert status==200,(status,path);return value
def free():
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));return sock.getsockname()[1]
def schema_validate(o,s):
    assert isinstance(o,dict)
    assert all(k in o for k in s["required"])
    for k,v in o.items():
        typ=s["properties"][k].get("type")
        if typ=="string":assert isinstance(v,str) or v is None and s["properties"][k].get("nullable")
        elif typ=="array":assert isinstance(v,list)
def identity(revision):return "urn:ngsi-ld:OsbConsumerSnapshot:"+revision
def path(revision):return "/ngsi-ld/v1/entities/"+urllib.parse.quote(identity(revision),safe="")
def record(base,snapshot):
    revision=snapshot["revision"]; data={"snapshotJson":canon(snapshot).decode(),"digest":sha(snapshot)}
    status,old=request(base,path(revision))
    if status==200:
        if old["snapshotState"]["value"]!=data:raise ValueError("conflicting revision")
        return False
    assert status==404
    status,_=request(base,"/ngsi-ld/v1/entities",{"id":identity(revision),"type":TYPE,"snapshotState":{"type":"Property","value":data}})
    assert status==201,status
    return True
def read(base,rev):
    r=get(base,path(rev))["snapshotState"]["value"]
    snapshot=json.loads(r["snapshotJson"])
    assert r["digest"]==sha(snapshot)
    assert snapshot["revision"]==rev
    return snapshot
def keys(t):return t["codelist_uid"],t["term_uid"]
def validate_snapshot(s,schemas):
    assert s["contract_sha256"]==PIN
    ids=set()
    for cl in s["codelists"]:
        schema_validate(cl,schemas["Codelist"]);assert set(cl)==set(schemas["Codelist"]["properties"]);assert cl["uid"] not in ids;ids.add(cl["uid"])
    seen=set()
    for t in s["terms"]:
        schema_validate(t,schemas["CodelistTerm"]);assert set(t)==set(schemas["CodelistTerm"]["properties"]);assert t["codelist_uid"] in ids and keys(t) not in seen;seen.add(keys(t))
def serve(base,rev,schemas):
    # Export current selected snapshot via subset of public consumer GET contract;
    # revision selection is local configuration, NOT an OSB endpoint parameter.
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            try:
                u=urllib.parse.urlsplit(self.path);q=urllib.parse.parse_qs(u.query)
                assert u.path in (ROUTE,LISTROUTE)
                allowed={"page_size","page_number","name_status","attributes_status","sort_by","sort_order"}|({"codelist_uid","codelist_submission_value"} if u.path==ROUTE else set())
                assert set(q)<=allowed and all(len(v)==1 for v in q.values())
                s=read(base,rev)
                opts={k:v[0] for k,v in q.items()}
                assert all(opts.get(k,"None")=="None" for k in ("sort_by","sort_order"))
                assert all(opts.get(k,"Final") in ("Final","Draft","Retired") for k in ("name_status","attributes_status"))
                rows=sorted(s["terms"],key=keys) if u.path==ROUTE else sorted(s["codelists"],key=lambda r:r["name"])
                rows=[r for r in rows if r["name_status"]==opts.get("name_status","Final") and r["attributes_status"]==opts.get("attributes_status","Final")]
                if u.path==ROUTE:
                    if "codelist_uid" in opts:rows=[r for r in rows if r["codelist_uid"]==opts["codelist_uid"]]
                    if "codelist_submission_value" in opts:
                        cids={c["uid"] for c in s["codelists"] if c["submission_value"]==opts["codelist_submission_value"]};rows=[r for r in rows if r["codelist_uid"] in cids]
                p,n=int(opts.get("page_number","1")),int(opts.get("page_size","100"));assert p>=1 and 1<=n<=100
                def link(j):return u.path+"?"+urllib.parse.urlencode({**opts,"sort_by":"None","sort_order":"None","page_number":j,"page_size":n})
                body=dict(self=link(p),prev=link(max(1,p-1)),next=link(p+1),items=rows[(p-1)*n:p*n])
                schema_validate(body,schemas["PaginatedResponse_CodelistTerm_" if u.path==ROUTE else "PaginatedResponse_Codelist_"])
                self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(canon(body))
            except Exception:
                self.send_response(400);self.end_headers()
    s=ThreadingHTTPServer(("127.0.0.1",0),Handler);t=Thread(target=s.serve_forever,daemon=True);t.start();return s,"http://127.0.0.1:"+str(s.server_port)
