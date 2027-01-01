#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
mkdir -p .run
run="$(mktemp -d .run/temporal.XXXXXXXX)"
cp bootstrap.sh requirements.txt proof.py verify_artifacts.py tamper_check.py browser_check.py "$run/"
cd "$run"
bash bootstrap.sh
.venv/bin/python proof.py
# The proof creates exactly one new artifacts directory per fresh runtime.
artifacts=(artifacts/*/)
test "${#artifacts[@]}" -eq 1
.venv/bin/python verify_artifacts.py "${artifacts[0]}"
.venv/bin/python tamper_check.py "${artifacts[0]}"
printf 'Local native history and overview: %s/%s\n' "$PWD" "${artifacts[0]}"
