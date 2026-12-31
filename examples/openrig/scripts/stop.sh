#!/usr/bin/env bash
# Stop everything scripts/start.sh started. Only processes recorded by this
# example are stopped. Pass --clean to also delete .run/ state.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

failed=0
stop_pidfile "$RUN/state/studio.pid" "Studio evidence provider" || failed=1
stop_pidfile "$RUN/state/admission.pid" "admission boundary" || failed=1
stop_pidfile "$RUN/state/core.pid" "Antares Core" || failed=1
if [ -x "$EX/runtime/node_modules/.bin/rig" ] && [ -d "$RUN/openrig-home" ]; then
  rig_cli down "$RIG_NAME" >"$RUN/logs/rig-down.log" 2>&1 && echo "stopped rig $RIG_NAME" || echo "rig $RIG_NAME was not running"
  rig_cli daemon stop >"$RUN/logs/daemon-stop.log" 2>&1 && echo "stopped OpenRig daemon" || echo "OpenRig daemon was not running"
fi
for p in "$RIG_PORT" "$CORE_PORT" "$ADMISSION_PORT" "$STUDIO_PORT"; do
  if port_busy "$p"; then echo "stop: port $p still listening" >&2; exit 5; fi
done
[ "$failed" -eq 0 ] || { echo "stop: process identity refusal; state retained" >&2; exit 6; }
echo "stop: all demo ports are free"
if [ "${1:-}" = "--clean" ]; then rm -rf "$RUN"; echo "stop: removed $RUN"; fi
