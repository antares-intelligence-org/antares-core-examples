#!/usr/bin/env python3
"""Acceptance checks for examples/openrig, one per acceptance point in README.md.

Reads the demo transcript, the generated TOP projections and the vendored
adapter sources left by the demo run. Prints one line per point and exits
nonzero if a demonstrated point fails. Point (d) is reported as a gap.
"""
import json, pathlib, re, sys
from rdflib import Graph, Literal, Namespace, RDF

EXNS = Namespace('https://example.org/openrig-pilot#')
TOP = Namespace('https://top.scientix.ai/v1#')
HERE = pathlib.Path(__file__).resolve().parent.parent
demo_log = pathlib.Path(sys.argv[1])
run_dir = pathlib.Path(sys.argv[2])
log = demo_log.read_text()
fails = 0


def report(point, status, detail):
    global fails
    print(f"acceptance ({point}): {status}: {detail}")
    if status == 'FAIL':
        fails += 1


# (a) uses OpenRig's supported telemetry
src = (HERE / 'vendor/core-journal/telemetry_export.py').read_text()
uses_cli = "rig_bin, 'telemetry', stream" in src and "'events'" in src and "'transitions'" in src
streams = set(re.findall(r'^\{"stream": "(events|transitions)"', log, re.M))
if uses_cli and streams == {'events', 'transitions'}:
    report('a', 'PASS', "telemetry_export.py reads 'rig telemetry events' and 'rig telemetry transitions'; the demo exported both streams")
else:
    report('a', 'FAIL', f"supported telemetry not shown (source uses rig telemetry: {uses_cli}, streams exported: {sorted(streams)})")

# (b) transition receipts are separate and replay-safe
mirror = (HERE / 'vendor/core-journal/mirror.py').read_text()
reads_transitions = "'queue', 'transitions'" in mirror
m = re.search(r'counts after: JournalEvent=(\d+) OpenRigTelemetryV2=(\d+) OpenRigCoverage=(\d+)', log)
replay = 'REPLAY ZERO WRITES: PASS' in log
journal = Graph().parse(run_dir / 'top/journal-projection.ttl', format='turtle')
telemetry = Graph().parse(run_dir / 'top/telemetry-projection.ttl', format='turtle')
journal_ids = {str(o) for o in journal.objects(None, EXNS.sourceCanonicalJSON)}
separate = bool(journal_ids) and not any('JournalEvent' in str(s) for s in telemetry.subjects())
if reads_transitions and m and int(m.group(1)) > 0 and int(m.group(2)) > 0 and replay and separate:
    report('b', 'PASS', f"mirror.py records queue transitions as JournalEvent receipts ({m.group(1)}), apart from telemetry receipts (OpenRigTelemetryV2={m.group(2)}); replay left the Core snapshot unchanged")
else:
    report('b', 'FAIL', f"separate replay-safe transition receipts not shown (reads transitions: {reads_transitions}, counts: {m.groups() if m else None}, replay pass: {replay}, separate graphs: {separate})")

# (c) declared close, observed transition, and whether the work succeeded stay distinct
closes = []
for o in journal.objects(None, EXNS.sourceCanonicalJSON):
    rec = json.loads(str(o))
    if rec.get('state') == 'done':
        closes.append(rec)
declared = len(closes) == 1 and closes[0].get('closureReason') == 'no-follow-on'
observed_states = sorted(str(o) for s in journal.subjects(RDF.type, TOP.StatusChange) for o in journal.objects(s, TOP.status))
observed = observed_states == ['done', 'in-progress', 'pending']
success_words = re.compile(r'succe|fail', re.I)
success_claimed = any(success_words.search(str(p)) or (isinstance(o, Literal) and success_words.search(str(o)) and p != EXNS.sourceCanonicalJSON)
                      for g in (journal, telemetry) for _, p, o in g)
if declared and observed and not success_claimed:
    report('c', 'PASS', "the closing receipt keeps the declared closure reason (closureReason no-follow-on) apart from the observed transition state (done); no field records whether the work succeeded, so that stays unstated")
else:
    report('c', 'FAIL', f"declared close kept: {declared}, observed states: {observed_states}, success claimed: {success_claimed}")

# (d) reports "unknown" when evidence is missing
unknown_history = '"fullHistory": "unknown"' in log or '"fullHistory":"unknown"' in log
gaps = re.search(r'"coverageGaps":\s*(\d+)', log)
report('d', 'GAP', f"not demonstrated: the demo reports fullHistory unknown ({unknown_history}) with coverageGaps {gaps.group(1) if gaps else 'n/a'}, but no run removes evidence, so reporting unknown when evidence is missing is not shown")

sys.exit(1 if fails else 0)
