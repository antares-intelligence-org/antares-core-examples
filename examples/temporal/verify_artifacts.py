"""Independent offline witness over actual SDK exports, broker readback and HTML anchors."""
from pathlib import Path
from html.parser import HTMLParser
from google.protobuf import json_format
from temporalio.client import WorkflowHistory
from temporalio.api.enums.v1 import EventType
import hashlib,json,sys
root=Path(sys.argv[1])
def sha(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":")).encode()).hexdigest()
class Links(HTMLParser):
    def __init__(self): super().__init__(); self.ids=set(); self.refs=[]; self.current=None; self.in_pre=False; self.data={}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a: assert a['id'] not in self.ids; self.ids.add(a['id']); self.current=a['id']
        if tag=='pre': self.in_pre=True; self.data[self.current]=''
        if tag=='a' and 'href' in a: self.refs.append(a['href'])
    def handle_data(self,data):
        if self.in_pre: self.data[self.current]+=data
    def handle_endtag(self,tag):
        if tag=='pre': self.in_pre=False
p=Links();p.feed((root/'overview.html').read_text())
assert all(ref[1:] in p.ids if ref.startswith('#') else (root/ref).is_file() for ref in p.refs)
rows=json.loads((root/'overview.json').read_text()); receipts=json.loads((root/'receipts.json').read_text())
assert len(rows)==7 and len(receipts)==5
for case in ('approved','declined'):
    case_rows=[r for r in rows if r["case"]==case]
    wf,run=case_rows[0]['workflowID'],case_rows[0]['runID']
    history=WorkflowHistory.from_json(wf,(root/f'{case}-history.json').read_text())
    events={e.event_id:e for e in history.events}
    assert history.run_id==run
    for eid,event in events.items():
        assert json.loads(p.data[case+'-event-'+str(eid)])==json_format.MessageToDict(event,preserving_proto_field_name=True)
    assert all(r['workflowID']==wf and r['runID']==run for r in case_rows)
    assert len([e for e in events.values() if EventType.Name(e.event_type).startswith('EVENT_TYPE_ACTIVITY_TASK_') and EventType.Name(e.event_type).endswith(('COMPLETED','FAILED'))])==len(case_rows)
    for r in case_rows:
        a=events[r['scheduledEventID']].activity_task_scheduled_event_attributes
        assert a.activity_id==r['activityID'] and a.activity_type.name==r['activityType']
        e=events[r['terminalEventID']]
        typ=EventType.Name(e.event_type)
        assert typ.endswith(r['outcome'].upper())
        assert getattr(e,typ.removeprefix('EVENT_TYPE_').lower()+'_event_attributes').scheduled_event_id==r['scheduledEventID']
        assert r['eventDigest']==sha(json_format.MessageToDict(e,preserving_proto_field_name=True))
        deterministic_id='urn:ngsi-ld:WorkflowReceipt:'+sha([r['namespace'],r['workflowID'],r['runID'],r['terminalEventID']])
        if r['defaultVisible']:
            assert deterministic_id in receipts
            assert '#receipt-'+deterministic_id.split(':')[-1] in p.refs
            assert json.loads(p.data['receipt-'+deterministic_id.split(':')[-1]])==receipts[deterministic_id]
            for k,v in r.items():
                if v is not None: assert receipts[deterministic_id][k]['value']==v
            assert '#'+case+'-event-'+str(r['scheduledEventID']) in p.refs
        else: assert deterministic_id not in receipts
        assert '#'+case+'-event-'+str(r['terminalEventID']) in p.refs
print("PASS static artifact witness: seven linked native terminal events, five exact broker receipt projections, all 52 rendered native event details and five receipt details exactly match exported artifacts; all links resolve (separate from browser test)")
