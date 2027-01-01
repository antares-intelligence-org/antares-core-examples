#!/bin/sh
set -eu
[ "$#" -eq 1 ] || { echo 'usage: ./fetch.sh /absolute/path/to/new-runtime' >&2; exit 2; }
case "$1" in /*) ;; *) echo 'absolute path required' >&2; exit 2;; esac
case "$(uname -s):$(uname -m)" in Linux:x86_64) ;; *) echo 'This fixture pins Linux x86-64 artifacts.' >&2; exit 2;; esac
mkdir -m 700 "$1"; cd "$1"
curl -fsSL --max-time 180 -o antares-core.tar.gz https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0/antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz
echo '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25  antares-core.tar.gz' | sha256sum -c -
mkdir core
tar -xzf antares-core.tar.gz --no-same-owner --no-same-permissions -C core
cp core/antares-core-v0.1.0-x86_64-unknown-linux-gnu/antares-core ./antares-core
echo '7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf  antares-core' | sha256sum -c -
chmod 700 antares-core
curl -fsSL --max-time 60 -o osb-consumer-openapi.json https://raw.githubusercontent.com/NovoNordisk-OpenSource/openstudybuilder-solution/5a8a8035353feb02b870c1b615776ee113dbf557/api/consumer_api/openapi.json
echo 'a9b55733c866f018143a4b4269d02f971cb7927dafada7731eef1788560dc395  osb-consumer-openapi.json' | sha256sum -c -
