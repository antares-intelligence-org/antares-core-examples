#!/usr/bin/env bash
# Shared settings for the synthetic OpenRig demo. Every path is relative to this
# example folder unless overridden. All state lives under .run/ inside it.
set -euo pipefail

EX="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="${DEMO_RUN_DIR:-$EX/.run}"
VENDOR="$EX/vendor"
CJ="$VENDOR/core-journal"

OPENRIG_VERSION="0.8.4"
CORE_VERSION="0.1.0"
CORE_COMMIT="4ef982cbc23c7b08ae8821f4c8f8c4db831044de"
CORE_ARCHIVE_NAME="antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz"
CORE_ARCHIVE_SHA256="8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25"
CORE_RELEASE_URL="https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0"

RIG_PORT="${DEMO_RIG_PORT:-29190}"
CORE_PORT="${DEMO_CORE_PORT:-21026}"
ADMISSION_PORT="${DEMO_ADMISSION_PORT:-21027}"
STUDIO_PORT="${DEMO_STUDIO_PORT:-21028}"

RIG_NAME="synthetic-two-seat"
PRODUCER="demo-producer@synthetic-two-seat"
CONSUMER="demo-consumer@synthetic-two-seat"
SOURCE_INSTANCE="openrig-examples-demo"

PY="$RUN/venv/bin/python"
CORE_BIN="$RUN/core/${CORE_ARCHIVE_NAME%.tar.gz}/antares-core"

rig_cli() {
  PILOT_OPENRIG_BIN="$EX/runtime/node_modules/.bin/rig" \
  PILOT_RIG_HOME="$RUN/openrig-home" \
  PILOT_OPENRIG_PORT="$RIG_PORT" \
  PILOT_SEAT="${DEMO_SEAT:-}" \
    "$VENDOR/rig-pilot" "$@"
}

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

wait_http() { # url, seconds
  local i
  for i in $(seq 1 "$(( $2 * 4 ))"); do
    if curl -s -o /dev/null "$1"; then return 0; fi
    sleep 0.25
  done
  return 1
}

stop_pidfile() { # receipt, name
  local f="$1"
  [ -f "$f" ] || return 0
  python3 "$EX/scripts/process_identity.py" stop "$f" || return $?
  echo "stopped $2 (verified process identity)"
}

export_pilot_env() {
  export PILOT_OPENRIG_BIN="$EX/runtime/node_modules/.bin/rig"
  export PILOT_RIG_HOME="$RUN/openrig-home"
  export PILOT_OPENRIG_PORT="$RIG_PORT"
  export PILOT_RIG_BIN="$VENDOR/rig-pilot"
  export PILOT_CORE_URL="http://127.0.0.1:$ADMISSION_PORT/ngsi-ld/v1/entities"
  export PILOT_SOURCE_INSTANCE="$SOURCE_INSTANCE"
  export PILOT_TOP_DIR="$RUN/top"
  export PILOT_CURSOR_FILE="$RUN/state/telemetry-cursors.json"
  export PILOT_TELEMETRY_LOCK="$RUN/state/telemetry.lock"
}
