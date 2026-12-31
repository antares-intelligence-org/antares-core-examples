# OpenTelemetry and Antares Core evidence store

## Walkthrough

[![OpenTelemetry evidence-store walkthrough](https://antares-intelligence.org/examples/media/opentelemetry-poster.jpg)](https://antares-intelligence.org/examples/media/opentelemetry.mp4)

[Watch the 52-second recorded proof](https://antares-intelligence.org/examples/media/opentelemetry.mp4) · [Video catalog](https://antares-intelligence.org/examples/).


OpenTelemetry provides instrumentation, correlation, and collection. Trace sampling is useful for operational visibility, but a successful span by itself does not establish which application state changed. A selected evidence stream can complement traces without retaining raw tool arguments or results.

This synthetic reference uses the actual OpenTelemetry Python SDK 1.46.2, OpenTelemetry Collector 0.167.0, and the released Antares Core v0.1.0 context broker. The application's observable boundary emits a minimal OTLP log record with a stable event ID, run/step identity, trace/span IDs, before/after digests, and source times. The Collector forwards ordinary spans to a minimal trace sink and selected logs to a separate metadata receipt adapter; the adapter records those receipts in Antares Core. The example uses a local illustrative `example.evidence.*` namespace, not a proposal to standardize new OpenTelemetry attributes. The source event is application-declared, not third-party attestation.

## Reproduce on Linux x86-64

Requires Python 3.12, `curl`, `tar`, SHA-256 utilities, and access to GitHub release assets and the pinned Python wheels. Use synthetic content only in a disposable test environment. This starts three services on loopback, with no cloud or model credentials. No global installation.

```sh
./fetch.sh /absolute/path/to/new-runtime
EVIDENCE_RUN_DIR=/absolute/path/to/new-run \
  ANTARES_CORE_BIN=/absolute/path/to/new-runtime/antares-core \
  OTELCOL_BIN=/absolute/path/to/new-runtime/otelcol \
  /absolute/path/to/new-runtime/venv/bin/python demo.py
```

The run directory must not exist. The runtime pins are verified against public asset digests; Python wheel hashes are pinned for Linux x86-64 and Python 3.12. Inspect `result.json`, Collector and context broker logs, and the synthetic state file. Each child process and listener is stopped when the test finishes. The checked-in evidence is one actual run, not a fixture substituted for live service results.

## What the experiment demonstrates

| Run | Ordinary trace | Selected metadata receipt |
|---|---|---|
| r1 | successful tool span | proposed, before/after state digest equal |
| r2 | successful tool span | executed, before/after state digest different |
| r3 | deliberately not sampled by the SDK | executed, actual traced context IDs retained in selected OTLP log |
| r4 | successful tool span | start only; terminal evidence missing, outcome unknown |
| r5 | unsampled readback | context broker unavailable: synchronous log export returns 503; explicit resubmission after restart records the receipt |

The synthetic tool mutates a local state file only on the executed path; readback determines the before and after digests. The receipt adapter compares stable event IDs and canonical metadata digests for replay. Same-ID conflicting metadata returns HTTP 400 through the Collector. Explicit resubmission after broker recovery succeeds; identical replay does not create a second receipt. All seven initial receipts survived broker restart and a final explicit resubmission yields eight. The adapter preserves exact source timestamp strings, a separate receive timestamp, and broker-created time. No raw state values, raw arguments or results are stored in broker readback.

This is a complement to [OpenTelemetry’s sampling model](https://opentelemetry.io/docs/concepts/sampling/) and its [telemetry completeness guidance](https://opentelemetry.io/docs/concepts/instrumentation/telemetry-completeness/), and relates to the open [multi-step correlation and side effect discussion](https://github.com/open-telemetry/semantic-conventions-genai/issues/402). It does not implement the proposed attributes, replace an observability backend, or modify the Collector. The Collector's existing signing/verification work is complementary, not replicated here.

## Limits

These are synthetic observations, not independently attested identity, complete history, a guarantee of durable Collector buffering, an exactly-once cross-system transaction, cryptographic immutability, or regulatory compliance. The example disables Collector exporter queues and retries so an unavailable store is visible in this fixture. It tests explicit resubmission, not resilience under network partition or production load; production deployment must define failure handling. Source-side telemetry that was never emitted cannot be reconstructed by a context broker. Digests and correlation metadata can be sensitive and require authorization and retention controls. Do not use real personal, clinical, or proprietary data. No inference or billed token claims.

- [OpenTelemetry Collector v0.167.0](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.167.0)
- [OpenTelemetry Python v1.46.2](https://github.com/open-telemetry/opentelemetry-python/releases/tag/v1.46.2)
- [Antares Core v0.1.0](https://github.com/antares-intelligence-org/antares-core/releases/tag/v0.1.0)
