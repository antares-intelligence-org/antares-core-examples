# OpenRig to Antares Core evidence example

## Walkthrough

[![OpenRig evidence walkthrough](https://antares-intelligence.org/examples/media/openrig-poster.jpg)](https://antares-intelligence.org/examples/media/openrig.mp4)

[Watch the 48-second recorded proof](https://antares-intelligence.org/examples/media/openrig.mp4) · [Video catalog](https://antares-intelligence.org/examples/).


The integration adapters are released as part of this example under Apache License 2.0.

## Purpose

Third-party example maintained by Scientix.AI. For questions or reproducibility problems, use this repository's issue tracker. It is not maintained by OpenRig.

This example shows a synthetic OpenRig rig whose queue transitions are recorded as create-only receipts in Antares Core, projected into the TOP shape, and read back through a read-only Studio evidence interface. It uses synthetic data only.

## Pinned versions

| Component | Pin | Status |
|---|---|---|
| `@openrig/cli` | 0.8.4, lockfile integrity `sha512-EFf1SEnwVFOoXX/X2s9U9jXcgn7Lgfa3U56QZCvGDl8zC2K3ICYnIJQQ+GoWueCJ5gG+7RxIAAx/cZenmDB9ew==` | tested |
| `@openrig/cli` 0.8.6 | none | unproven; not tested by this example |
| Antares Core | v0.1.0, commit `4ef982cbc23c7b08ae8821f4c8f8c4db831044de`, archive `antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz` | tested |
| Antares Core archive | SHA-256 `8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25` | verified by `scripts/setup.sh` |
| Antares Core binary | SHA-256 `7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf` | recorded |
| TOP shape | `vendor/core-journal/top/shapes.ttl`, SHA-256 `7b9b894b1b94e7535f2778b9b7cb2eed3f5aebcc0f07507f81b1a670b7d120a0` | tested |
| Python requirements | `vendor/requirements.txt`, hash-pinned (rdflib 7.6.0, pyshacl 0.40.2 and dependencies) | tested |

The file vendor/core-journal/top/shapes.ttl is an unmodified copy of core/v1/shapes.ttl from The Ontology Project (TOP), https://github.com/scientixai/the-ontology-project, commit 7d8a005b97b535a7c6fd826802b86c57f270279f. SHA-256: 7b9b894b1b94e7535f2778b9b7cb2eed3f5aebcc0f07507f81b1a670b7d120a0. Licensed under the Apache License, Version 2.0. See vendor/core-journal/top/LICENSE.top. If this file is ever modified, the modified file must carry a prominent change note and stay separate from TOP Core.

## Seats

Two terminal seats, `demo.producer` and `demo.consumer`, in pod `demo`. Both use `builtin:terminal`, run no model, hold no credentials and take no action. The queue commands in the demo are issued by the demo script on behalf of each seat. `agents/producer/agent.yaml` and `agents/consumer/agent.yaml` describe the roles; OpenRig 0.8.4 requires `agent_ref: "builtin:terminal"` for terminal seats, so `rig.yaml` does not reference those files.

## Prerequisites

- Linux x86-64 with Node.js 22 or newer (tested with 24.21.0), npm, Python 3.12 or newer, tmux, curl, tar and sha256sum.
- Network access to registry.npmjs.org, PyPI and the public Antares Core v0.1.0 release, unless `ANTARES_CORE_ARCHIVE` points at a local copy of the archive.
- Keep the checkout path short enough for the Linux tmux socket, or set `DEMO_RUN_DIR` to a short, dedicated absolute directory for the generated state.
- Free loopback ports 29190, 21026, 21027 and 21028, or other ports set with `DEMO_RIG_PORT`, `DEMO_CORE_PORT`, `DEMO_ADMISSION_PORT` and `DEMO_STUDIO_PORT`.

This local candidate pins tar 8.2.3 and ws 8.23.4 while keeping OpenRig 0.8.4; the remaining @hono/node-server advisory requires separate upstream compatibility review. Do not expose the example to untrusted clients. No secrets are needed or read. The OpenRig CLI runs through `vendor/rig-pilot`, which starts it from an empty environment with an isolated home under `.run/`.

## Running

From `examples/openrig`, use the full test runner to reproduce the example and the restart-gap proof in order:

```sh
scripts/setup.sh                 # install pins and verify digests
tests/run-tests.sh               # static checks, full demo and restart-gap proof
scripts/stop.sh --clean          # optional cleanup, only after reviewing the evidence
```

For a step-by-step run instead:

```sh
scripts/setup.sh
scripts/demo.sh evidence.txt     # starts and stops the demo, but retains .run/
scripts/gap-proof.sh             # uses a copy of the retained stopped demo state
scripts/stop.sh --clean          # optional cleanup, only after the gap proof
```

The gap proof deliberately ends at an observed restart boundary where continuity cannot be established. It does not demonstrate recovery of missing history or continued execution after that gap. For manual exploration, `scripts/start.sh` starts the stack and `scripts/stop.sh` stops it without deleting state. `scripts/verify-artifact-digest.sh [archive]` provides an optional artifact-digest witness.

The .rigbundle is the portable rig topology, not the entire evidence application. It contains README.md, bundle.yaml and rig.yaml. Clone the source folder at the reviewed commit to run the evidence scripts and use the pinned adapters. An install plan alone never executes the evidence demo.

## What the demo shows

1. The two stub seats running.
2. One synthetic queue item: created by the producer (pending), claimed by the consumer (in-progress), closed by the consumer (done, no-follow-on).
3. The three transitions mirrored into Antares Core through the create-only admission boundary, projected to TOP and stored with SHACL readback.
4. Retained OpenRig telemetry metadata exported to Antares Core, projected to TOP, and read through the Studio evidence provider. A drain step repeats the export until a pass records nothing new, because live seats can emit metadata after the first export.
5. Write methods refused with HTTP 405 by the Studio provider and by the admission boundary.
6. A replay of the mirror, telemetry export and TOP stores, with a canonical snapshot of all Antares Core entities identical before and after.
7. Stop, with every demo port free afterwards.

## Acceptance

This example is accepted only against these four points, and it claims nothing beyond them.

| Point | Statement | Status | Demonstrated by |
|---|---|---|---|
| (a) | It uses OpenRig's supported telemetry. | demonstrated | `tests/check_acceptance.py` checks that `vendor/core-journal/telemetry_export.py` reads the `rig telemetry events` and `rig telemetry transitions` commands of @openrig/cli 0.8.4, and that the demo exported both streams. See `evidence/acceptance-run.txt`. |
| (b) | Transition receipts are separate and replay-safe. | demonstrated | `tests/check_acceptance.py` checks that `mirror.py` records queue transitions from `rig queue transitions` as `JournalEvent` receipts, apart from the telemetry receipts (`OpenRigTelemetryV2`), and that the replay left the canonical Antares Core snapshot unchanged. See `evidence/acceptance-run.txt` and `evidence/demo-run.txt`. |
| (c) | It keeps three things distinct: declared close, the observed transition, and whether the work succeeded. | demonstrated, with a limit | `tests/check_acceptance.py` checks that the closing receipt keeps the declared closure reason (`closureReason` `no-follow-on`) as a separate field from the observed transition state (`done`), and that no projected field records whether the work succeeded. Limit: whether the work succeeded is kept distinct by not being recorded at all. The example does not record or evaluate it. |
| (d) | It reports "unknown" when evidence is missing. | demonstrated by separate restart control | After a normal stopped demo, scripts/gap-proof.sh restarts the actual daemon with the previous checkpoint and a copy of the synthetic Antares Core database. The unavailable boot-boundary read fails closed, retains the cursor, records a gap receipt, and Studio reports history unknown with a nonzero gap count. The original database remains unchanged. This does not count missing actions or establish continuous history. |

## Permissions and writes

- All listeners bind to 127.0.0.1 only.
- Writes go only to `.run/` inside this folder: the OpenRig home and database, the Antares Core SQLite file, the Python venv, the downloaded archive, logs and generated TOP projections.
- `rig bundle install --plan` records a planned run in the OpenRig home; the bundle evidence runs it with an isolated home under this folder.
- The admission boundary permits GET, HEAD and POST create, and refuses PUT, PATCH and DELETE with HTTP 405.

## Example vocabulary

OpenRig-specific properties use https://example.org/openrig-pilot#. This is a non-normative identifier for this example only. It does not resolve to a vocabulary document and is not part of TOP Core.

The series nodes are typed `ex:VersionSeries`, and journal outcomes link to their activity with `prov:wasGeneratedBy`. Every `top:` term the projections emit is checked against the pinned TOP file by `tests/check_top_terms.py`. Field definitions, time field meanings and the NGSI-LD default-context note are in `VOCABULARY.md`.

## Timestamps

OpenRig records queue transitions with millisecond precision. OpenRig telemetry converts source timestamps to UTC with millisecond precision and retains the original value in originalTimestamp. A telemetry timestamp without a timezone is treated as UTC.

Typed TOP timestamps (top:observedAt, top:validFrom, top:startTime, and top:recordedAt) are written with microsecond precision. Digits beyond six fractional digits are discarded. The output uses +00:00 for UTC and may add or remove trailing fractional zeros, so its formatting does not indicate the precision of the source.

top:observedAt and top:validFrom represent the time reported for the source event. top:recordedAt is the time Antares Core created the source receipt. Each projected record preserves the original source and recording timestamps as strings in ex:originalSourceTimestamp and ex:originalRecordedAt, together with precision and truncation fields. Use those original values when exact timestamps are required. Ordering uses the original source timestamps with nanosecond precision.

## Limits and non-claims

- Create-only receipts are enforced by the loopback admission boundary, not by Antares Core storage. On a shared host, a local process can still reach raw Antares Core directly; writer isolation needs the separate network scope in `vendor/core-journal/agent_scope.py`, which this demo does not set up.
- Seat actor labels are declared metadata, not authenticated principals.
- Telemetry is bounded retained metadata: payloads are not read and full history is unknown.
- The Studio evidence provider reads telemetry receipts. The queue-transition JournalEvent receipts are read back by `mirror.py` and the TOP journal projection, not listed by the Studio provider.
- The zero-writes proof compares canonical Antares Core entity content, including system attributes, before and after replay. It does not inspect Antares Core's write-ahead log at the byte level.
- The replay's plain `mirror.py` run sends POST requests that Antares Core answers with 409 for existing ids; `--verify-only` sends no POST. Both leave the snapshot unchanged.
- The vendored adapters were changed locally for the TOP review: undefined TOP terms moved to the example namespace or PROV, and original timestamp fields were added. `PROVENANCE.md` lists each change.
- Only Linux x86-64 and OpenRig 0.8.4 were tested. OpenRig 0.8.6 is unproven.
- Nothing here is a production, cutover or compliance claim.

## Stopping and cleanup

`scripts/stop.sh` stops only the processes this example started and checks that the demo ports are free. `scripts/stop.sh --clean` also removes `.run/`.

## Provenance

See `PROVENANCE.md` in this folder and `../../PROVENANCE.md`.
