#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p bin artifacts
curl -fL https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0/antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz -o antares.tar.gz
echo '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25  antares.tar.gz' | sha256sum -c -
tar -xzf antares.tar.gz -C bin
curl -fL https://github.com/temporalio/cli/releases/download/v1.4.1/temporal_cli_1.4.1_linux_amd64.tar.gz -o temporal.tar.gz
echo 'e2063feade24d90cec1590dd9a46b0ccf838433b013738a348af1c01a9cb3874  temporal.tar.gz' | sha256sum -c -
tar -xzf temporal.tar.gz -C bin
python3 -m venv .venv
.venv/bin/pip install --no-cache-dir -r requirements.txt
.venv/bin/pip check
bin/temporal --version
