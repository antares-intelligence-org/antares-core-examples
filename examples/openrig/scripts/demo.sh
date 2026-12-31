#!/usr/bin/env bash
# Synthetic demo: queue transition into Antares Core, then Studio; replay with
# zero writes; read-only interface checks. Writes a transcript to the path given
# as $1 (default: stdout only). Starts and stops the stack itself.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

LOG="${1:-/dev/null}"
: > "$LOG"
step() { printf '\n=== %s  [%s]\n' "$1" "$(date '+%Y-%m-%dT%H:%M:%S%z')"; }
run() { # print command, run it, print exit code; fail the demo on nonzero
  printf '$ %s\n' "$*"
  local rc=0
  "$@" 2>&1 || rc=$?
  printf '[exit %s]\n' "$rc"
  return "$rc"
}

exec > >(tee -a "$LOG") 2>&1

cleanup() { "$EX/scripts/stop.sh" || true; }
trap cleanup EXIT

snapshot() {
  # Canonical digest of every demo entity in raw Core, including system attributes,
  # plus per-type counts.
  local t
  for t in JournalEvent OpenRigTelemetryV2 OpenRigCoverage; do
    curl -s "http://127.0.0.1:$CORE_PORT/ngsi-ld/v1/entities?type=$t&limit=1000&options=sysAttrs" \
      | "$PY" -c 'import json,sys; d=json.load(sys.stdin); d.sort(key=lambda e: e["id"]); print(json.dumps(d, sort_keys=True, separators=(",", ":")))'
  done | sha256sum | cut -d' ' -f1
}
counts() {
  local t
  for t in JournalEvent OpenRigTelemetryV2 OpenRigCoverage; do
    printf '%s=%s ' "$t" "$(curl -s "http://127.0.0.1:$CORE_PORT/ngsi-ld/v1/entities?type=$t&limit=1000" | "$PY" -c 'import json,sys; print(len(json.load(sys.stdin)))')"
  done
  echo
}

step "0. clean state"
"$EX/scripts/stop.sh" --clean
run "$EX/scripts/setup.sh"
run "$EX/scripts/start.sh"

step "1. two harmless stub seats"
run rig_cli ps --nodes --rig "$RIG_NAME"

step "2. queue transition: producer creates, consumer claims, consumer closes"
printf '$ rig queue create --source %s --destination %s ...\n' "$PRODUCER" "$CONSUMER"
QID="$(rig_cli queue create --source "$PRODUCER" --destination "$CONSUMER" \
  --body "synthetic demo item: record one harmless queue transition" \
  --summary "synthetic demo item" --no-nudge --json | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["qitemId"])')"
echo "qitem: $QID"
DEMO_SEAT="$CONSUMER" run rig_cli queue claim "$QID" --json
DEMO_SEAT="$CONSUMER" run rig_cli queue update "$QID" --state done --closure-reason no-follow-on --note "synthetic demo closure" --json
run rig_cli queue transitions "$QID" --json

step "3. queue transitions into Antares Core (create-only admission boundary)"
export_pilot_env
cd "$CJ"
run "$PY" mirror.py --qitem "$QID"
run "$PY" top_project.py
run "$PY" top_store.py journal-projection.ttl
run "$PY" telemetry_export.py
run "$PY" top_telemetry_project.py
run "$PY" top_store.py telemetry-projection.ttl

step "3b. drain: export until OpenRig has no new retained metadata, then project and store"
# Live seats can emit metadata (for example seat activity changes) after the first
# export. Replay is measured only after a drain pass records nothing new.
drained=0
for i in 1 2 3 4 5 6 7 8 9 10; do
  sleep 3
  printf '$ telemetry_export.py (drain pass %s)
' "$i"
  out="$("$PY" telemetry_export.py 2>&1)"; rc=$?
  printf '%s
[exit %s]
' "$out" "$rc"
  [ "$rc" -eq 0 ] || exit "$rc"
  new="$(printf '%s
' "$out" | "$PY" -c 'import json,sys; print(sum(json.loads(l).get("created",0)+json.loads(l).get("coverageReceipts",0) for l in sys.stdin if l.startswith("{")))')"
  if [ "$new" = "0" ]; then drained=1; break; fi
  run "$PY" top_telemetry_project.py
  run "$PY" top_store.py telemetry-projection.ttl
done
[ "$drained" = "1" ] || { echo "drain: telemetry did not settle after 10 passes"; exit 7; }
echo "drain: settled"
echo "Core entity counts after drain: $(counts)"

step "4. Studio read-only evidence interface"
run "$PY" studio_evidence.py --summary
printf '$ curl -s http://127.0.0.1:%s/api/antares-evidence\n' "$STUDIO_PORT"
curl -s -w '\n[HTTP %{http_code}]\n' "http://127.0.0.1:$STUDIO_PORT/api/antares-evidence" \
  | "$PY" -c 'import sys,json; raw=sys.stdin.read(); body,_,code=raw.rpartition("\n[HTTP "); d=json.loads(body); print(json.dumps({k: d.get(k) for k in ("ok","schema","eventCount","verifiedReceipts","coverageReceiptCount","coverageGaps","fullHistory","payloads")}, sort_keys=True)); print("[HTTP "+code.strip())'

step "5. read-only checks: writes refused at the boundaries"
for m in POST PUT PATCH DELETE; do
  printf 'Studio %s /api/antares-evidence: HTTP %s\n' "$m" "$(curl -s -o /dev/null -w '%{http_code}' -X "$m" "http://127.0.0.1:$STUDIO_PORT/api/antares-evidence")"
done
for m in PUT PATCH DELETE; do
  printf 'Admission %s /ngsi-ld/v1/entities/<id>: HTTP %s\n' "$m" "$(curl -s -o /dev/null -w '%{http_code}' -X "$m" "http://127.0.0.1:$ADMISSION_PORT/ngsi-ld/v1/entities/urn:ngsi-ld:JournalEvent:probe")"
done

step "6. replay with zero writes"
before="$(snapshot)"; echo "snapshot before replay (sha256 of canonical Core entities): $before"; echo "counts before: $(counts)"
run "$PY" mirror.py --qitem "$QID" --verify-only
run "$PY" mirror.py --qitem "$QID"
run "$PY" telemetry_export.py
run "$PY" top_store.py journal-projection.ttl
run "$PY" top_store.py telemetry-projection.ttl
curl -s -o /dev/null "http://127.0.0.1:$STUDIO_PORT/api/antares-evidence"
after="$(snapshot)"; echo "snapshot after replay (sha256 of canonical Core entities): $after"; echo "counts after: $(counts)"
if [ "$before" = "$after" ]; then echo "REPLAY ZERO WRITES: PASS (Core entity snapshot unchanged)"; else echo "REPLAY ZERO WRITES: FAIL"; exit 6; fi

step "7. stop"
trap - EXIT
run "$EX/scripts/stop.sh"
echo "demo: done"
