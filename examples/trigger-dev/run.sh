#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
mkdir -p .run
run="$(mktemp -d .run/trigger.XXXXXXXX)"
cp witness.mjs package.json package-lock.json negative-controls.mjs "$run/"
cd "$run"
curl -fL -o antares.tar.gz https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0/antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz
echo '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25  antares.tar.gz' | sha256sum -c -
tar xzf antares.tar.gz
npm ci --ignore-scripts --no-audit --no-fund
node witness.mjs
node negative-controls.mjs
