#!/usr/bin/env bash
# Exercise a real restart gap against a copy of the synthetic Core database.
# Run after scripts/demo.sh has stopped the isolated rig.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"
test -x "$CORE_BIN"
test -f "$RUN/core-data/core.sqlite"
test -f "$RUN/state/telemetry-cursors.json"
for port in "$RIG_PORT" "$CORE_PORT" "$ADMISSION_PORT" "$STUDIO_PORT"; do
  if port_busy "$port"; then echo "gap-proof: port $port already in use" >&2; exit 4; fi
done
G=$(mktemp -d "$RUN/gap-proof.XXXXXX")
chmod 0700 "$G"
"$PY" - "$RUN/core-data/core.sqlite" "$G/core.sqlite" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as source, sqlite3.connect(sys.argv[2]) as target:
    source.backup(target)
PY
cp "$RUN/state/telemetry-cursors.json" "$G/cursor.json"
original_cursor=$(sha256sum "$G/cursor.json" | cut -d' ' -f1)
original_db=$(sha256sum "$RUN/core-data/core.sqlite" | cut -d' ' -f1)
daemon_started=0
cleanup() {
  local rc=0
  for n in studio admission core; do stop_pidfile "$G/$n.pid" "$n" || rc=1; done
  if [ "$daemon_started" = 1 ]; then rig_cli daemon stop || rc=1; fi
  for port in "$RIG_PORT" "$CORE_PORT" "$ADMISSION_PORT" "$STUDIO_PORT"; do
    if port_busy "$port"; then rc=1; fi
  done
  return "$rc"
}
trap 'cleanup || true' EXIT
rig_cli daemon start --no-kernel --host 127.0.0.1 --port "$RIG_PORT" >"$G/daemon.log" 2>&1
daemon_started=1
env -i PATH=/usr/bin:/bin HOME="$G" ANTARES_BIND="127.0.0.1:$CORE_PORT" ANTARES_STORE=sqlite ANTARES_DATA_FILE="$G/core.sqlite" ANTARES_REMOTE_CONTEXTS=false "$CORE_BIN" >"$G/core.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$G/core.pid" "$!"
"$PY" "$CJ/admission_proxy.py" --host 127.0.0.1 --port "$ADMISSION_PORT" --upstream "http://127.0.0.1:$CORE_PORT" >"$G/admission.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$G/admission.pid" "$!"
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$CORE_PORT/health" >"$G/health.json" 2>/dev/null; then break; fi
  sleep 1
done
"$PY" - "$G/health.json" "$CORE_COMMIT" <<'PY'
import json,sys
assert json.load(open(sys.argv[1]))['commit'] == sys.argv[2]
PY
export_pilot_env
export PILOT_CURSOR_FILE="$G/cursor.json" PILOT_TELEMETRY_LOCK="$G/lock"
cd "$CJ"
"$PY" - "$G/before.json" <<'PY'
import json,mirror,sys
m={t:{r['id']:r['receiptDigest']['value'] for r in mirror.fetch_all_entities(t,options=None)} for t in ('OpenRigTelemetryV2','OpenRigCoverage')}
json.dump(m,open(sys.argv[1],'w'),sort_keys=True)
PY
rc=0
"$PY" telemetry_export.py >"$G/export-gap.log" 2>&1 || rc=$?
test "$rc" = 1
"$PY" - "$G/export-gap.log" <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
assert len(rows)==1
x=rows[0]
assert x['gap']['status']=='unavailable' and x['gap']['historyCompleteness']=='unknown' and x['cursorPreserved'] is True
assert 'boot_boundary_history_unverified' in [g['code'] for g in x['gap']['gaps']]
print(json.dumps({'gapStatus':'unavailable','historyCompleteness':'unknown','cursorPreserved':True,'gapReceipt':x['gapReceipt']}))
PY
test "$original_cursor" = "$(sha256sum "$G/cursor.json" | cut -d' ' -f1)"
"$PY" - "$G/before.json" <<'PY'
import json,mirror,sys
b=json.load(open(sys.argv[1]))
a={t:{r['id']:r['receiptDigest']['value'] for r in mirror.fetch_all_entities(t,options=None)} for t in b}
assert a['OpenRigTelemetryV2']==b['OpenRigTelemetryV2']
assert len(a['OpenRigCoverage'])==len(b['OpenRigCoverage'])+1
assert all(a['OpenRigCoverage'].get(k)==v for k,v in b['OpenRigCoverage'].items())
print('retained receipts unchanged; one new coverage gap receipt')
PY
node "$VENDOR/studio-evidence-provider/server.mjs" --port "$STUDIO_PORT" >"$G/studio.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$G/studio.pid" "$!"
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$STUDIO_PORT/api/antares-evidence" >"$G/studio.json" 2>/dev/null; then break; fi
  sleep 1
done
"$PY" - "$G/studio.json" <<'PY'
import json,sys
x=json.load(open(sys.argv[1]))
assert x['ok'] is True and x['fullHistory']=='unknown' and x['coverageGaps']>=1
print({k:x.get(k) for k in ('ok','verifiedReceipts','coverageReceiptCount','coverageGaps','fullHistory','payloads')})
PY
test "$original_db" = "$(sha256sum "$RUN/core-data/core.sqlite" | cut -d' ' -f1)"
cleanup
trap - EXIT
echo "GAP PROOF: PASS; original Core unchanged, copied checkpoint retained, all demo ports free"
