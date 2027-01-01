# Provenance

The integration adapters are authored by Scientix.AI and released as part of this example under Apache License 2.0. The published file checksums identify the released source. The private development history is not included.

## Sources

| Item | Source | Identity |
|---|---|---|
| OpenRig CLI | npm `@openrig/cli@0.8.4` | tarball SHA-256 `62ef92e102430e6552b3213466445a42b71ffd6dad917b273ba9297c556514dc`; integrity `sha512-EFf1SEnwVFOoXX/X2s9U9jXcgn7Lgfa3U56QZCvGDl8zC2K3ICYnIJQQ+GoWueCJ5gG+7RxIAAx/cZenmDB9ew==`; shasum `91e9b01463ec1a4a413a81f36ad34d369b49f4ef`; version string `0.8.4 (4df4f284)` |
| LICENSE (root) | https://www.apache.org/licenses/LICENSE-2.0.txt, unmodified Apache License 2.0 text | SHA-256 `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| NOTICE (root) | authored for this repository; includes "Copyright 2026 Scientix.ai Inc." and the OpenRig and TOP attributions | SHA-256 `6be0302c2af1dbfe9fa9954ea5c4a515a12d2fcc692dccc0d1cc618478b694e0` |
| third-party/openrig/LICENSE | `package/LICENSE` in the OpenRig tarball, verbatim; an altered Apache-2.0 text ending with "Copyright 2026 Mike Schwarz" | SHA-256 `c92a33920bf0cd3aa07ca2c479932ec900931ca1449948a4dc01d3bf979f45e3` |
| third-party/openrig/NOTICE | `package/daemon/assets/studio/sdk/NOTICE` in that tarball, verbatim | SHA-256 `3677a6edbda4f5975585559c995f22a30d300561b603408ea8b758237f5c50f3` |
| third-party/openrig/NOTICE.studio-ui | `package/studio/NOTICE`, verbatim | SHA-256 `10e6ed0a63f9e7a384d48ac032a0a2bff11985c761a179b9f29f40b5bcd94918` |
| third-party/openrig/NOTICE.studio-kit | `package/studio/web/kit/NOTICE`, verbatim | SHA-256 `77dc406b3e4e32073b1cea42cd9c45e8b7618b0a37f051bc2d82fa4c6196aae4` |
| third-party/top/LICENSE and examples/openrig/vendor/core-journal/top/LICENSE.top | LICENSE of https://github.com/scientixai/the-ontology-project at commit `7d8a005b97b535a7c6fd826802b86c57f270279f`, verbatim | SHA-256 `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |
| Antares Core v0.1.0 | public release asset `antares-core-v0.1.0-x86_64-unknown-linux-gnu.tar.gz` of antares-intelligence-org/antares-core, tag v0.1.0 | tag commit `4ef982cbc23c7b08ae8821f4c8f8c4db831044de`; archive SHA-256 `8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25`, equal to the published `.sha256` file and to the GitHub asset digest; extracted binary SHA-256 `7e8c5c717f010b53059a463e72dd9fe3e26e320d295d18bcf7a7b964fbaececf` |
| TOP shape | `core/v1/shapes.ttl` of https://github.com/scientixai/the-ontology-project, commit `7d8a005b97b535a7c6fd826802b86c57f270279f`, unmodified | SHA-256 `7b9b894b1b94e7535f2778b9b7cb2eed3f5aebcc0f07507f81b1a670b7d120a0` |

The `@openrig/cli` 0.8.4 tarball has no NOTICE at the package root. Its three NOTICE files are kept verbatim under `third-party/openrig/`.

TOP: "TOP" here means TOP Core, the OWL classes and SHACL contract in `shapes.ttl` (namespace `https://top.scientix.ai/v1#`), which the projectors use.

## Vendored integration files

Current SHA-256 values are in `examples/openrig/tests/vendored-sha256sums.txt`. Internal source references have been omitted from this clean public snapshot. Public upstream attributions and exact pinned artifacts are retained.

| Path under examples/openrig | Change note |
|---|---|
| vendor/core-journal/admission_proxy.py | none |
| vendor/core-journal/agent_scope.py | none |
| vendor/core-journal/mirror.py | one comment: reviewer name removed |
| vendor/core-journal/socket_directory.py | none |
| vendor/core-journal/studio_evidence.py | two comments: reviewer names removed |
| vendor/core-journal/sync_pilot.py | none |
| vendor/core-journal/telemetry_export.py | none |
| vendor/core-journal/top/shapes.ttl | none; identical to public TOP core/v1/shapes.ttl |
| vendor/core-journal/top_project.py | `top:VersionSeries` moved to `ex:VersionSeries`; `top:producedBy` replaced by `prov:wasGeneratedBy`; original timestamp fields added |
| vendor/core-journal/top_store.py | unused `top:supersededAt` removed from the readback datatype list; `xsd:boolean` restored on readback for `ex:sourceTimeTruncated` and `ex:sourceTimezoneAssumed` |
| vendor/core-journal/top_telemetry_project.py | `top:VersionSeries` moved to `ex:VersionSeries`; original timestamp fields added |
| vendor/core-journal/example_timestamps.py | new file: original timestamp fields |
| vendor/requirements.txt | none |
| vendor/rig-pilot | none |
| vendor/studio-evidence-app/app.json | none |
| vendor/studio-evidence-app/app/evidence.html | none |
| vendor/studio-evidence-provider/provider.json | none |
| vendor/studio-evidence-provider/server.mjs | eight comments: reviewer names removed |
| runtime/package.json | verified security overrides: tar 8.2.3, ws 8.23.4 |
| runtime/package-lock.json | updated to match the verified runtime overrides; current SHA-256 in the digest manifest |

## Change note for local changes

The local changes listed above were made for this example. They align the projected terms with TOP, preserve original timestamp strings, restore literal datatypes on readback, and remove personal names from comments. The comment-only changes do not change behavior.

Not vendored: the pilot relay adapter, the provenance archive, the review pack and the pilot tests, because the demo does not use them.

`shapes.ttl` is kept byte for byte, so it keeps the em-dashes in its own comments. Authored files in this repository use none.

## Excluded

Kanban rewind and OHDSI Synthea are listed in the catalog only as planned tracks, each gated on its own clean source review. No Synthea commit and no OHDSI material is included.

## OpenTelemetry reference

The example downloads the [OpenTelemetry Collector v0.167.0](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.167.0) Linux x86-64 release archive (SHA-256 `e8a6ff7207221f7db70772c3eb9fdacee8d90153c8809fb34cfc2bf3037b02b2`), uses the [OpenTelemetry Python SDK 1.46.2](https://github.com/open-telemetry/opentelemetry-python/releases/tag/v1.46.2) with 16 pinned wheel digests, and the released Antares Core v0.1.0 above. No upstream runtime bytes are vendored. The example file manifest is `examples/opentelemetry/SHA256SUMS`. The fixture uses a custom application evidence namespace, not standardized provenance attributes or a signing implementation.

## OpenStudyBuilder metadata portability reference

Independent code and synthetic rows only. The public consumer API schema is fetched under its upstream MIT license, SHA-256 `a9b55733c866f018143a4b4269d02f971cb7927dafada7731eef1788560dc395`, exact [OSB v2.13.0 source commit](https://github.com/NovoNordisk-OpenSource/openstudybuilder-solution/tree/5a8a8035353feb02b870c1b615776ee113dbf557). The separately recorded query baseline ran on Neo4j 2026.11.0 Community image digest `cc4a557fe6ca37e102b27f2955cacc761d5eb7429d1c7d44da85f3cf28f80fea` with bundled APOC, using generated Cypher from extracted upstream query functions and a minimal authored synthetic graph. Source file checksums and captured rows are in `examples/osb-metadata/evidence/native-query-capture.json`, SHA-256 `a2c724ec46602ee5a4990209d3d4e65599f5c5afaf47ed1dd0af0d27a3c4bf8d`. No GPL application source or Neo4j runtime is vendored, and the runnable public replay does not run them. The released Linux Antares Core binary is pinned as above. Prior native query checks: 10; live Linux replay checks: 12. Neither is full OSB API or write parity.

## Trigger.dev SDK evidence reference

Independent Apache-2.0 example code; no Trigger.dev runtime bytes are vendored. The npm package lockfile pins the MIT-licensed [Trigger.dev SDK and test runtime](https://github.com/triggerdotdev/trigger.dev) to version 4.9.0 with package integrity hashes. The released Antares Core asset and binary are pinned as above. This example tests the native callback retry helper in the native mock task context, not its hosted or self-hosted scheduler. The source checksum manifest is `examples/trigger-dev/SHA256SUMS`; sanitized results are in `examples/trigger-dev/evidence/result.json`. No raw runtime data or private review history is included.

## Temporal progressive disclosure reference

Independent Apache-2.0 example code; no Temporal runtime bytes are vendored. Uses the MIT-licensed [Temporal CLI v1.4.1 Linux x86-64 release asset](https://github.com/temporalio/cli/releases/tag/v1.4.1) (SHA-256 `e2063feade24d90cec1590dd9a46b0ccf838433b013738a348af1c01a9cb3874`), embedding Server 1.28.0, and the MIT-licensed Temporal Python SDK 1.13.0. Dependency versions are pinned in `requirements.txt`; Python wheel hashes are not pinned. Uses the released Antares Core v0.1.0 as above. The source checksum manifest is `examples/temporal/SHA256SUMS`; sanitized results are in `examples/temporal/evidence/result.json`. Native history, raw receipts, renderer snapshots, and local runtime logs are generated locally and intentionally omitted from public source. The renderer is a separate completed-history projection, not an upstream UI integration.
