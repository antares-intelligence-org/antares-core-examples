# Caveman context compression with Antares Core evidence

## Walkthrough

[![Caveman evidence walkthrough](https://antares-intelligence.org/examples/media/caveman-poster.jpg)](https://antares-intelligence.org/examples/media/caveman.mp4)

[Watch the 56-second recorded proof](https://antares-intelligence.org/examples/media/caveman.mp4) · [Video catalog](https://antares-intelligence.org/examples/).


A synthetic, standalone, wire-level reference. Caveman remains responsible for
compression, exact recovery and its session lifecycle. Antares Core records
a **separate** minimal receipt trail through the NGSI-LD API.

The scenario uses a repetitive synthetic quality gate log, no private or
clinical data. A deterministic HTTP recipient records the exact request bytes
it received and applies a synthetic hold-on-visible-failure policy; it is **not a model provider**. The witness does not evaluate
model quality or measure billed tokens.

## Run on Linux x86-64

Requirements: Python 3 standard library, curl, SHA-256 utilities, tar, and
optionally bubblewrap. Use a fresh, isolated test environment. No provider
credentials, cloud account, global Caveman install, agent hooks, or model calls.
No service is exposed beyond loopback.

1. Run `./fetch.sh /absolute/path/to/new-runtime` to download the two public releases
   and verify their pinned GitHub release digests.
2. Create an empty parent directory for disposable synthetic run state.
3. Run `CAVEMAN_BIN=/absolute/path/to/new-runtime/caveman-proxy CORE_BIN=/absolute/path/to/new-runtime/antares-core EVIDENCE_RUN_DIR=/absolute/path/to/new-run python3 demo.py`.
   The run directory must not exist. It retains local logs, DBs and result.json;
   review/remove synthetic state yourself when finished. No auto-deletion of
   existing directories.
4. Inspect result.json and temporal output; both services stop at the end and all three listeners are verified closed.

The published Caveman runtime reports bin-v5.1.0; both binaries are independently
pinned by their actual GitHub release asset digests. Tested Caveman bin-v5.1.0
and Antares Core v0.1.0 on Linux x86-64. The initial test ran inside
a filesystem/PID/user-isolated bubblewrap process in the Dot's sandbox with
the runtime directory read-only and only fresh run-state writable. Network
namespace creation was unavailable, so this is not a claim of complete network
isolation. The native Caveman Unix sidecar was unavailable in this environment;
the HTTP middleware API remained operational.

## What the test observes

- Actual middleware optimize and retrieve requests; verifies the original and
  replacement digest and the full recovered bytes.
- Antares Core records plan metadata, dispatch intent, actual synthetic consumer
  observation and deterministic policy outcome, successful exact recovery, a second synthetic consumer
  observation, and the later unavailable recovery.
- A successful native session deletion followed by 410 for recovery and native
  receipt submission. Antares Core retains allowed metadata and the two availability
  states, including observedAt and broker timestamps, after restart. It does
  not retain original log content, projection text, or a recovery handle.
- Same-key replay stays one receipt, conflicting metadata is refused. An
  unavailable Antares Core blocks a strict synthetic delivery before the local sink.

The receipt links are NGSI-LD Relationships, checked after restart. This is a
minimal illustrative vocabulary; an independently reviewed T.O.P. mapping is
not yet included. These are application-side receipts, not proof of causality inside a model.
Caveman's native receipt endpoint and scoped recovery are complementary, not
replaced. The application uses single-writer replay checking; no multi-writer,
distributed atomicity or exactly-once guarantee. Antares Core does not implement
authentication itself or cryptographic immutability. Do not store production
digests/metadata without a lawful retention and access-control policy: hashes
and identifiers may themselves be sensitive. Never defeat source deletion by
copying payloads or handles into the evidence store. Missing capture or
unavailable recovery is not proof of successful ingestion or model exposure.
The synthetic compression count is inferred, not a production cost forecast.

## Optional issue reproduction

[Changed-sibling duplicate classification witness](issue-1743/README.md) is a separate released-source gateway experiment, with a context-broker receipt check. It does not patch Caveman.

## Upstream contracts

- [Caveman middleware protocol at the tested release](https://github.com/JuliusBrussee/caveman/blob/bin-v5.1.0/docs/technical/middleware-protocol.md)
- [Caveman runtime release](https://github.com/JuliusBrussee/caveman/releases/tag/bin-v5.1.0)
- [Antares Core release](https://github.com/antares-intelligence-org/antares-core/releases/tag/v0.1.0)

No endorsement is implied. The example does not include either upstream binary.
