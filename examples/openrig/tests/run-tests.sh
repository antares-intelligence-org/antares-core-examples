#!/usr/bin/env bash
# Test scope for examples/openrig:
#   static: pins, vendored file digests, license and notice digests, script syntax,
#           retired-term and dash checks on authored files.
#   bundle: rig bundle check on a clean copy.
#   demo:   the full synthetic demo, including replay with zero writes and stop.
# Set OPENRIG_TEST_SKIP_DEMO=1 to run only the static and bundle checks.
# Resolve a relative denylist path against the directory the caller started in.
if [[ -n "${ANTARES_EXAMPLES_DENYLIST:-}" && "$ANTARES_EXAMPLES_DENYLIST" != /* ]]; then
  ANTARES_EXAMPLES_DENYLIST="$PWD/$ANTARES_EXAMPLES_DENYLIST"
  export ANTARES_EXAMPLES_DENYLIST
fi
. "$(dirname "${BASH_SOURCE[0]}")/../scripts/common.sh"
cd "$EX"
fails=0
ok() { echo "ok: $*"; }
bad() { echo "FAIL: $*"; fails=$((fails + 1)); }

echo "tests: static [$([ -n "${X:-}" ] && echo x)$(date '+%Y-%m-%dT%H:%M:%S%z')]"
(cd "$EX" && sha256sum -c --quiet tests/vendored-sha256sums.txt) && ok "vendored files match recorded SHA-256" || bad "vendored file digest mismatch"
grep -q '"@openrig/cli": "0.8.4"' runtime/package.json && ok "runtime pins @openrig/cli 0.8.4" || bad "runtime pin"
grep -q 'OPENRIG_VERSION="0.8.4"' scripts/common.sh && ok "scripts pin OpenRig 0.8.4" || bad "script pin"
grep -q '8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25' scripts/common.sh && ok "Core archive digest pinned" || bad "Core digest pin"
grep -q '4ef982cbc23c7b08ae8821f4c8f8c4db831044de' scripts/common.sh && ok "Core commit pinned" || bad "Core commit pin"
[ "$(sha256sum vendor/core-journal/top/shapes.ttl | cut -d' ' -f1)" = "7b9b894b1b94e7535f2778b9b7cb2eed3f5aebcc0f07507f81b1a670b7d120a0" ] && ok "TOP shapes digest" || bad "TOP shapes digest"
for f in scripts/*.sh tests/*.sh; do bash -n "$f" && ok "syntax $f" || bad "syntax $f"; done
if grep -rlE '\bPNE\b|Provenance Neural Engine|substrate' --exclude-dir=.run --exclude-dir=node_modules --exclude-dir=venv --exclude=vendored-sha256sums.txt --exclude=run-tests.sh . ../../README.md ../../catalog.yaml 2>/dev/null | grep -q .; then bad "retired term present"; else ok "no retired terms"; fi
if grep -rlP '\x{2014}|\x{2013}' --exclude-dir=.run --exclude-dir=node_modules --exclude-dir=venv --exclude=shapes.ttl . ../../README.md ../../catalog.yaml ../../PROVENANCE.md 2>/dev/null | grep -q .; then bad "em-dash or en-dash in authored file"; else ok "no em-dashes or en-dashes in authored files"; fi
if grep -rniE 'price|pricing|\$[0-9]' --include=*.md . ../.. 2>/dev/null | grep -v '/.run/' | grep -v node_modules | grep -q .; then bad "pricing language"; else ok "no pricing language"; fi

[ "$(sha256sum ../../LICENSE | cut -d' ' -f1)" = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30" ] && ok "root LICENSE is the unmodified Apache-2.0 text" || bad "root LICENSE differs from the Apache-2.0 text"
cmp -s vendor/core-journal/top/LICENSE.top ../../third-party/top/LICENSE && ok "TOP license copies are identical" || bad "TOP license copies differ"
python3 tests/check_top_terms.py > "${TMPDIR:-/tmp}/openrig-top-terms.log" 2>&1 && ok "every top: term in the projection code is declared in the pinned TOP file" || { bad "undeclared top: term"; cat "${TMPDIR:-/tmp}/openrig-top-terms.log"; }
if grep -rnE 'TOP\.(VersionSeries|producedBy)|T\.supersededAt' vendor/core-journal/*.py | grep -q .; then bad "undefined TOP term still emitted"; else ok "no undefined TOP terms in projection code"; fi
if [[ -v ANTARES_EXAMPLES_DENYLIST ]]; then
  scan_rc=0
  python3 tests/scan_denylist.py || scan_rc=$?
  if [ "$scan_rc" -eq 0 ]; then ok "no denylisted content"; else bad "denylist scan (exit $scan_rc)"; fi
else
  echo "skip: denylist scan not run (ANTARES_EXAMPLES_DENYLIST is unset); set it to a denylist file outside the examples tree to run the scan"
fi

python3 tests/test_owned_stop.py && ok "owned PID shutdown controls" || bad "owned PID shutdown controls"

echo "tests: bundle check on a clean copy"
tmp="$(mktemp -d)"
mkdir -p "$tmp/openrig"
tar cf - --exclude=./.run --exclude=./runtime/node_modules . | tar xf - -C "$tmp/openrig"
if [ -x runtime/node_modules/.bin/rig ]; then
  if (cd "$tmp/openrig" && "$EX/runtime/node_modules/.bin/rig" bundle check . >/dev/null); then ok "rig bundle check exit 0"; else bad "rig bundle check"; fi
else
  echo "skip: rig bundle check (run scripts/setup.sh first)"
fi
rm -rf "$tmp"

if [ "${OPENRIG_TEST_SKIP_DEMO:-0}" = "1" ]; then
  echo "skip: demo (OPENRIG_TEST_SKIP_DEMO=1)"
else
  echo "tests: full demo"
  if scripts/demo.sh > "${TMPDIR:-/tmp}/openrig-demo-test.log" 2>&1 && grep -q 'REPLAY ZERO WRITES: PASS' "${TMPDIR:-/tmp}/openrig-demo-test.log"; then ok "demo and replay zero writes"; else bad "demo"; fi
  G="$RUN/top"
  if [ -x "$PY" ] && [ -f "$G/journal-projection.ttl" ]; then
    "$PY" tests/check_top_terms.py --graph "$G/journal-projection.ttl" --graph "$G/telemetry-projection.ttl" > "${TMPDIR:-/tmp}/openrig-top-graph.log" 2>&1 && ok "every top: term in the generated projections is declared" || { bad "undeclared top: term in projection"; cat "${TMPDIR:-/tmp}/openrig-top-graph.log"; }
    "$PY" - "$G/journal-projection.ttl" "$G/telemetry-projection.ttl" <<'PYEOF' && ok "original timestamp fields present on projected records" || bad "original timestamp fields missing"
import sys
from rdflib import Graph, Namespace, RDF
EX = Namespace('https://example.org/openrig-pilot#')
TOP = Namespace('https://top.scientix.ai/v1#')
j = Graph().parse(sys.argv[1], format='turtle')
t = Graph().parse(sys.argv[2], format='turtle')
bad = 0
for g, cls in ((j, TOP.Activity), (j, TOP.Log), (t, TOP.Observation), (t, TOP.Log)):
    nodes = list(g.subjects(RDF.type, cls))
    missing = [n for n in nodes if (n, EX.originalSourceTimestamp, None) not in g or (n, EX.originalRecordedAt, None) not in g]
    print(f"{cls}: {len(nodes)} node(s), {len(missing)} missing original timestamp fields")
    bad += len(missing) + (0 if nodes else 1)
for g in (j, t):
    if (None, RDF.type, EX.VersionSeries) not in g:
        print("missing ex:VersionSeries"); bad += 1
    for pred in (TOP.VersionSeries, TOP.producedBy):
        if (None, pred, None) in g or (None, RDF.type, pred) in g:
            print(f"undefined term present: {pred}"); bad += 1
sys.exit(1 if bad else 0)
PYEOF
  else
    bad "projection files not found after demo"
  fi
  if [ -x "$PY" ] && [ -f "$G/journal-projection.ttl" ]; then
    "$PY" tests/check_acceptance.py "${TMPDIR:-/tmp}/openrig-demo-test.log" "$RUN" > "${TMPDIR:-/tmp}/openrig-acceptance.log" 2>&1 && ok "acceptance points (a), (b) and (c); (d) reported as a gap" || { bad "acceptance check"; }
    cat "${TMPDIR:-/tmp}/openrig-acceptance.log"
    if scripts/gap-proof.sh > "${TMPDIR:-/tmp}/openrig-gap-proof.log" 2>&1 && grep -q "GAP PROOF: PASS" "${TMPDIR:-/tmp}/openrig-gap-proof.log"; then ok "actual restart gap, unknown history and preserved cursor"; else bad "restart gap proof"; fi
    cat "${TMPDIR:-/tmp}/openrig-gap-proof.log"
  fi
fi
echo "tests: $fails failure(s)"
[ "$fails" -eq 0 ]
