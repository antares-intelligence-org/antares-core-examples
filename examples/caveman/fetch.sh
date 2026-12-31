#!/bin/sh
set -eu
[ "$#" -eq 1 ] || { echo "usage: fetch.sh /absolute/path/to/new-runtime" >&2; exit 2; }
case "$1" in /*) ;; *) echo "absolute path required" >&2; exit 2;; esac
mkdir -m 700 "$1"
cd "$1"
curl --fail --silent --show-error --location --max-time 180 -o caveman-proxy https://github.com/JuliusBrussee/caveman/releases/download/bin-v5.1.0/caveman-proxy_linux_amd64
echo '8176ea35e26813eb6aa5c4aa3e1dc7c0e1f408da68db937ea48a09bb33b43b53  caveman-proxy' | sha256sum -c -
curl --fail --silent --show-error --location --max-time 180 -o core.tar.gz https://github.com/antares-intelligence-org/antares-core/releases/download/v0.1.0/antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz
echo '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25  core.tar.gz' | sha256sum -c -
tar -xzf core.tar.gz --no-same-owner --no-same-permissions
cp antares-core-v0.1.0-x86_64-unknown-linux-gnu/antares-core ./antares-core
echo '7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf  antares-core' | sha256sum -c -
chmod 700 caveman-proxy antares-core
