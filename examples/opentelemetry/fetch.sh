#!/bin/sh
set -eu
[ "$#" -eq 1 ] || { echo 'usage: ./fetch.sh /absolute/path/to/new-runtime' >&2; exit 2; }
case "$1" in /*) ;; *) echo 'absolute path required' >&2; exit 2;; esac
case "$(uname -s):$(uname -m)" in Linux:x86_64) ;; *) echo 'This fixture pins Linux x86-64 artifacts.' >&2; exit 2;; esac
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
[ "$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" = 3.12 ] || { echo 'Python 3.12 is required by the wheel lock.' >&2; exit 2; }
mkdir -m 700 "$1"; cd "$1"
curl -fsSL --max-time 180 -o otelcol.tar.gz https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v0.167.0/otelcol_0.167.0_linux_amd64.tar.gz
echo 'e8a6ff7207221f7db70772c3eb9fdacee8d90153c8809fb34cfc2bf3037b02b2  otelcol.tar.gz' | sha256sum -c -
tar -xzf otelcol.tar.gz --no-same-owner --no-same-permissions
curl -fsSL --max-time 180 -o antares-core.tar.gz https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0/antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz
echo '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25  antares-core.tar.gz' | sha256sum -c -
mkdir core; tar -xzf antares-core.tar.gz --no-same-owner --no-same-permissions -C core
cp core/antares-core-v0.1.0-x86_64-unknown-linux-gnu/antares-core ./antares-core
echo '7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf  antares-core' | sha256sum -c -
chmod 700 otelcol antares-core
python3 -m venv venv
venv/bin/pip --disable-pip-version-check install --only-binary=:all: --require-hashes -r "$here/requirements.txt"
venv/bin/pip check
./otelcol --version
