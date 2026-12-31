#!/usr/bin/env bash
# Start the isolated OpenRig daemon, the two-seat rig, Antares Core, the
# create-only admission boundary and the read-only Studio evidence provider.
# Loopback only. Refuses to start if any chosen port is already in use.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ -x "$EX/runtime/node_modules/.bin/rig" ] || { echo "start: run scripts/setup.sh first" >&2; exit 2; }
[ -x "$CORE_BIN" ] || { echo "start: run scripts/setup.sh first" >&2; exit 2; }
mkdir -p "$RUN/state" "$RUN/logs" "$RUN/top" "$RUN/core-data"
cp "$CJ/top/shapes.ttl" "$RUN/top/shapes.ttl"

for p in "$RIG_PORT" "$CORE_PORT" "$ADMISSION_PORT" "$STUDIO_PORT"; do
  if port_busy "$p"; then echo "start: port $p is already in use; set DEMO_*_PORT to a free port" >&2; exit 4; fi
done

echo "start: OpenRig daemon on 127.0.0.1:$RIG_PORT"
rig_cli daemon start --no-kernel --port "$RIG_PORT" --host 127.0.0.1 >"$RUN/logs/daemon-start.log" 2>&1
rig_cli up "$EX/rig.yaml" --yes >"$RUN/logs/rig-up.log" 2>&1
rig_cli ps --nodes --rig "$RIG_NAME"

echo "start: Antares Core v$CORE_VERSION on 127.0.0.1:$CORE_PORT (sqlite)"
ANTARES_BIND="127.0.0.1:$CORE_PORT" ANTARES_STORE=sqlite \
  ANTARES_DATA_FILE="$RUN/core-data/core.sqlite" ANTARES_REMOTE_CONTEXTS=false \
  nohup "$CORE_BIN" >"$RUN/logs/core.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$RUN/state/core.pid" "$!"
wait_http "http://127.0.0.1:$CORE_PORT/ngsi-ld/v1/entities?type=JournalEvent" 15

echo "start: create-only admission boundary on 127.0.0.1:$ADMISSION_PORT"
nohup python3 "$CJ/admission_proxy.py" --host 127.0.0.1 --port "$ADMISSION_PORT" \
  --upstream "http://127.0.0.1:$CORE_PORT" >"$RUN/logs/admission.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$RUN/state/admission.pid" "$!"
wait_http "http://127.0.0.1:$ADMISSION_PORT/ngsi-ld/v1/entities?type=JournalEvent" 15

echo "start: read-only Studio evidence provider on 127.0.0.1:$STUDIO_PORT"
PILOT_CORE_URL="http://127.0.0.1:$ADMISSION_PORT/ngsi-ld/v1/entities" \
  nohup node "$VENDOR/studio-evidence-provider/server.mjs" --port "$STUDIO_PORT" >"$RUN/logs/studio.log" 2>&1 &
python3 "$EX/scripts/process_identity.py" record "$RUN/state/studio.pid" "$!"
wait_http "http://127.0.0.1:$STUDIO_PORT/api/antares-evidence" 15
echo "start: done"
