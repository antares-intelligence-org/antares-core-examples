#!/usr/bin/env bash
# Local registry-bundle evidence: rig bundle check, create, inspect and
# install --plan with the pinned @openrig/cli 0.8.4. Nothing is published or
# submitted. bundle check reads the folder on disk, and generated state under
# .run/ produces findings, so run this from a clean checkout, or point
# DEMO_RUN_DIR at a directory outside the example folder.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

LOG="${1:-/dev/null}"
: > "$LOG"
exec > >(tee -a "$LOG") 2>&1
rc_all=0
run() {
  printf '\n$ %s\n[%s]\n' "$*" "$(date '+%Y-%m-%dT%H:%M:%S%z')"
  local rc=0
  "$@" 2>&1 || rc=$?
  printf '[exit %s]\n' "$rc"
  [ "$rc" -eq 0 ] || rc_all=$rc
  return 0
}

[ -x "$EX/runtime/node_modules/.bin/rig" ] || { echo "bundle-evidence: run scripts/setup.sh first" >&2; exit 2; }
if [ -e "$EX/.run" ]; then
  echo "note: .run exists inside the example folder; bundle check reads it and may report findings."
fi
cd "$EX"
run rig_cli --version
run rig_cli bundle check .
run rig_cli bundle check . --json

B="$RUN/bundle"
rm -rf "$B"; mkdir -p "$B/target"
run rig_cli daemon start --no-kernel --port "$RIG_PORT" --host 127.0.0.1
run rig_cli bundle configurations ./rig.yaml
run rig_cli bundle create ./rig.yaml -o "$B/openrig-example.rigbundle" --name openrig-example
run rig_cli bundle inspect "$B/openrig-example.rigbundle"
run rig_cli bundle install "$B/openrig-example.rigbundle" --plan --target "$B/target"
printf '\ntarget directory after --plan:\n'
find "$B/target" -mindepth 1 | sed "s#^$B/target#<target>#" || true
[ -z "$(find "$B/target" -mindepth 1)" ] && echo "install --plan wrote nothing to the target"
printf 'archive sha256: %s
' "$(sha256sum "$B/openrig-example.rigbundle" | cut -d' ' -f1)"
tar tzf "$B/openrig-example.rigbundle" | sed 's/^/archive member: /'
printf 'bundle source folder: examples/openrig
'
printf 'source commit: %s
' "$(git -C "$EX" rev-parse HEAD 2>/dev/null || echo 'not committed yet')"
run rig_cli daemon stop
exit "$rc_all"
