#!/usr/bin/env bash
# Install the pinned toolchain into .run/ and verify every pinned digest.
# Network use: npm ci from registry.npmjs.org, pip from PyPI, and the public
# Antares Core v0.1.0 release archive unless ANTARES_CORE_ARCHIVE points at a local copy.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

for tool in node npm python3 tmux curl sha256sum tar; do
  command -v "$tool" >/dev/null || { echo "setup: missing required tool: $tool" >&2; exit 2; }
done
mkdir -p "$RUN/core" "$RUN/state" "$RUN/logs"

echo "setup: installing @openrig/cli $OPENRIG_VERSION from the committed lockfile"
(cd "$EX/runtime" && npm ci --ignore-scripts --no-audit --no-fund >/dev/null)
got="$(rig_cli --version)"
case "$got" in
  "$OPENRIG_VERSION "*) echo "setup: rig --version: $got" ;;
  *) echo "setup: expected @openrig/cli $OPENRIG_VERSION, got: $got" >&2; exit 3 ;;
esac

echo "setup: creating Python venv with hash-pinned requirements"
[ -x "$PY" ] || python3 -m venv "$RUN/venv"
"$RUN/venv/bin/pip" install -q --require-hashes --only-binary=:all: -r "$VENDOR/requirements.txt"

archive="$RUN/core/$CORE_ARCHIVE_NAME"
if [ -n "${ANTARES_CORE_ARCHIVE:-}" ]; then
  cp "$ANTARES_CORE_ARCHIVE" "$archive"
elif [ ! -f "$archive" ]; then
  echo "setup: downloading $CORE_ARCHIVE_NAME"
  curl -fsSL -o "$archive" "$CORE_RELEASE_URL/$CORE_ARCHIVE_NAME"
fi
echo "$CORE_ARCHIVE_SHA256  $archive" | sha256sum -c -
tar xzf "$archive" -C "$RUN/core"
[ -x "$CORE_BIN" ] || { echo "setup: antares-core binary missing after extract" >&2; exit 3; }
echo "setup: antares-core binary sha256 $(sha256sum "$CORE_BIN" | cut -d' ' -f1)"
echo "setup: TOP shapes sha256 $(sha256sum "$CJ/top/shapes.ttl" | cut -d' ' -f1)"
echo "setup: done"
