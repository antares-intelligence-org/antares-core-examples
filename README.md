# Antares examples

A collection of self-contained examples for Antares Core.

Copyright 2026 Scientix.ai Inc. Licensed under the Apache License, Version 2.0 (see `LICENSE`, the unmodified license text). `NOTICE` carries the copyright statement and the OpenRig and TOP attributions. Verbatim third-party license and notice files are under `third-party/`.

## Catalog

| Example | Path | Version | Status | Test scope |
|---|---|---|---|---|
| OpenRig to Antares Core evidence | `examples/openrig` | 0.1.0-preview | experimental | static pin and digest checks, TOP term check, `rig bundle check`, full synthetic demo with replay zero-writes proof |
| Caveman context compression evidence | `examples/caveman` | 0.1.0-preview | experimental | actual compression, exact recovery, deletion, replay, and strict synthetic delivery controls |
| OpenTelemetry evidence store | `examples/opentelemetry` | 0.1.0-preview | experimental | real SDK and Collector, trace-vs-receipt, explicit sampling, absence, replay, conflict, restart and unavailable store controls |
| OpenStudyBuilder metadata portability | `examples/osb-metadata` | 0.1.0-preview | experimental | recorded OSB source-query capture; live broker replay, prior/current rows, filters, pagination, conflict and restart |
| Trigger.dev SDK evidence receipts | `examples/trigger-dev` | 0.1.0-preview | experimental | native retry helper within mock task context, observed effect, replay, missing terminal, conflict, restart and negative controls |
| Temporal history progressive disclosure | `examples/temporal` | 0.1.0-preview | experimental | real local Temporal server and SDK, selected history projection, failures visible, exact links and durable receipts |
| Kanban rewind | not included | none | planned | none yet |
| OHDSI Synthea | not included | none | planned | none yet |

The machine-readable catalog is `catalog.yaml` and `manifest.json`.

## Walkthroughs

[OpenRig (48 seconds)](https://antares-intelligence.org/examples/media/openrig.mp4) · [Caveman (56 seconds)](https://antares-intelligence.org/examples/media/caveman.mp4) · [OpenTelemetry (52 seconds)](https://antares-intelligence.org/examples/media/opentelemetry.mp4) · [OpenStudyBuilder (48 seconds)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/osb-metadata/media/walkthrough.mp4) · [Trigger.dev (55 seconds)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/trigger-dev/media/walkthrough.mp4) · [Temporal (51 seconds)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/temporal/media/walkthrough.mp4)

[Watch the reference examples](https://antares-intelligence.org/examples/). The captioned walkthroughs above accompany the linked examples. Every example README includes runnable instructions and a video preview; the examples generate synthetic evidence locally.

## Layout

- `examples/openrig/`: the OpenRig example. It is self-contained: README, AGENTS.md, pins, setup, start and stop scripts, tests, evidence, the synthetic two-seat rig, the Antares Core and Studio demo, and an optional artifact-digest witness.
- `examples/caveman/`: synthetic context compression, receiving-boundary observations and metadata receipts.
- `examples/opentelemetry/`: selected tool-state evidence receipts, correlation, sampling and explicit unavailable-store behavior.
- `examples/osb-metadata/`: recorded synthetic controlled terminology query rows, durable snapshots and a narrow downstream read projection.
- `examples/trigger-dev/`: native SDK retry helper and selected local effect receipts, with explicit unknown outcomes.
- `examples/temporal/`: business-level progressive disclosure of completed native histories and selected context-broker evidence.
- `registry/openrig-bundle-entry.yaml`: a sample registry bundle entry that points at `examples/openrig`.
- `third-party/`: verbatim OpenRig license and notices, and the TOP license.
- `PROVENANCE.md`: sources, commits, checksums and local changes.

## Rules for this repository

- No shared secrets and no credentials.
- No assumptions about a specific host, user or absolute path. Scripts resolve paths relative to their own folder and keep state under the example's ignored `.run/` directory.
- No fork of product code. Antares Core and OpenRig are consumed as pinned, checksum-verified release artifacts and packages. The OpenRig integration adapters under `examples/openrig/vendor/` are released with the example. Their checksums and local change notes are in `PROVENANCE.md`.
