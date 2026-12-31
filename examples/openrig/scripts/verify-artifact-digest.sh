#!/usr/bin/env bash
# Optional artifact-digest witness. Verifies the Antares Core v0.1.0 release
# archive against its pinned SHA-256 and checks that the extracted antares-core
# binary matches the digest recorded by this example. Read-only.
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

CORE_BINARY_SHA256="7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf"
archive="${1:-${ANTARES_CORE_ARCHIVE:-$RUN/core/$CORE_ARCHIVE_NAME}}"
[ -f "$archive" ] || { echo "witness: archive not found: $archive (run scripts/setup.sh or pass a path)" >&2; exit 2; }
printf 'witness: %s [%s]\n' "$archive" "$(date '+%Y-%m-%dT%H:%M:%S%z')"
echo "$CORE_ARCHIVE_SHA256  $archive" | sha256sum -c - || { echo "witness: ARCHIVE DIGEST MISMATCH" >&2; exit 3; }
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
tar xzf "$archive" -C "$tmp"
bin="$tmp/${CORE_ARCHIVE_NAME%.tar.gz}/antares-core"
got="$(sha256sum "$bin" | cut -d' ' -f1)"
echo "witness: binary sha256 $got"
[ "$got" = "$CORE_BINARY_SHA256" ] || { echo "witness: BINARY DIGEST MISMATCH, expected $CORE_BINARY_SHA256" >&2; exit 4; }
echo "witness: PASS (Antares Core v$CORE_VERSION, commit $CORE_COMMIT)"
