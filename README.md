# Antares examples

A collection of self-contained examples for Antares Core.

Copyright 2026 Scientix.ai Inc. Licensed under the Apache License, Version 2.0 (see `LICENSE`, the unmodified license text). `NOTICE` carries the copyright statement and the OpenRig and TOP attributions. Verbatim third-party license and notice files are under `third-party/`.

## Catalog

| Example | Path | Version | Status | Test scope |
|---|---|---|---|---|
| OpenRig to Antares Core evidence | `examples/openrig` | 0.1.0-preview | experimental | static pin and digest checks, TOP term check, `rig bundle check`, full synthetic demo with replay zero-writes proof |
| Caveman context compression evidence | `examples/caveman` | 0.1.0-preview | experimental | actual compression, exact recovery, deletion, replay, and strict synthetic delivery controls |
| Kanban rewind | not included | none | planned | none yet |
| OHDSI Synthea | not included | none | planned | none yet |

The machine-readable catalog is `catalog.yaml` and `manifest.json`.

## Layout

- `examples/openrig/`: the OpenRig example. It is self-contained: README, AGENTS.md, pins, setup, start and stop scripts, tests, evidence, the synthetic two-seat rig, the Antares Core and Studio demo, and an optional artifact-digest witness.
- `examples/caveman/`: synthetic context compression, receiving-boundary observations and metadata receipts.
- `registry/openrig-bundle-entry.yaml`: a sample registry bundle entry that points at `examples/openrig`.
- `third-party/`: verbatim OpenRig license and notices, and the TOP license.
- `PROVENANCE.md`: sources, commits, checksums and local changes.

## Rules for this repository

- No shared secrets and no credentials.
- No assumptions about a specific host, user or absolute path. Scripts resolve paths relative to their own folder and keep state under the example's ignored `.run/` directory.
- No fork of product code. Antares Core and OpenRig are consumed as pinned, checksum-verified release artifacts and packages. The OpenRig integration adapters under `examples/openrig/vendor/` are released with the example. Their checksums and local change notes are in `PROVENANCE.md`.
