# OpenStudyBuilder metadata and Antares Core

[![48-second recorded evidence walkthrough](media/walkthrough-poster.jpg)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/osb-metadata/media/walkthrough.mp4)

[Watch the recorded 48-second walkthrough](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/osb-metadata/media/walkthrough.mp4).

Controlled vocabulary changes over time. A downstream study tool may need the exact terminology it relied on before a correction, not merely the current label. OpenStudyBuilder (OSB) already has versioned metadata, controlled terminology and a consumer API. This independent experiment asks whether a downstream context broker can preserve selected versions and expose the expected read shape after the source is unavailable.

## What was tested

We exercised the actual pinned OSB v2.13.0 `get_codelists` and `get_codelist_terms` Python query functions and their sort/pagination/validation helpers against a minimal, explicitly synthetic graph in Neo4j 2026.11.0 Community with its bundled APOC. The query execution seam used HTTP instead of the production OSB database wrapper. This was not the complete OSB application, its native HTTP API, or a licensed data import. The graph had two synthetic codelists and three memberships, then a label revision and a fourth, draft membership. Ten baseline checks passed. The captured raw source rows (including the internal sort field) and source file digests are in [evidence/native-query-capture.json](evidence/native-query-capture.json).

This runnable example uses that recorded capture rather than starting Neo4j or OSB. It stores two snapshots (raw rows, digest, source commit, query schema and supersession link) in released Antares Core v0.1.0 with SQLite persistence, restarts the broker, and serves a narrow local HTTP projection of the consumer API's public response fields. Antares Core is the context broker for this independent read path; OSB remains the source of the metadata. No source GPL code is copied or distributed here.

## Reproduce on Linux x86-64

Requires Python 3.12 or later, curl, tar, SHA-256 utilities and access to public GitHub release assets. No Python packages, Neo4j license, cloud credentials, models or paid services are required for the replay.

```sh
sha256sum -c SHA256SUMS
runtime="$(mktemp -d)/runtime"
./fetch.sh "$runtime"
python3 demo.py --broker "$runtime/antares-core" --contract "$runtime/osb-consumer-openapi.json"
rm -rf "$runtime"
```

The download verifies the released broker archive and binary and the exact MIT-licensed consumer OpenAPI contract. The demo verifies the native capture digest and actual broker health, starts only loopback listeners with disposable storage, then stops owned processes and removes its temporary database.

The replay tests exact prior/current raw rows including nullable fields, linked revision, duplicate replay, conflicting replay, Final/Draft status, codelist UID/submission-value filters, intersection, order, page traversal until empty, and two durable snapshot entities. The [fresh Linux replay evidence](evidence/result.json) records 12/12 passing in 0.637 seconds, excluding preparation/download time. The 10 previously recorded baseline checks are reported separately from the live replay's 12 checks.

## Why this matters

- In version 1.0, the synthetic term has the original label; version 2.0 has a revised label. The same term is a member of two different lists. A draft term appears only in the appropriate filter.
- Original source rows and explicit null fields survive restarts with a canonical payload digest. Historical capture selection is local adapter configuration, not a new OSB query parameter.
- Recurring consumers can retrieve the selected captured meaning without needing the graph engine on this read path.

## Scope and limits

No claim to replace Neo4j for OSB, reproduce the full clinical metadata model, support writes or authoring, guarantee completeness, provide a production connector, implement a new terminology standard, or meet regulatory requirements. This is not parallel database atomicity or tamper-proof storage. OSB itself retains native versions; the example makes a selected downstream capture portable. Data absent from the source capture cannot be recovered. The fixture's version labels are capture identities, not native query-as-of semantics. Never use real patient, sponsor, private or licensed terminology data in this example.

OSB's [community guidance](https://www.openstudybuilder.com/info_osb_hub/#neo4j-community-edition) already describes a Community Edition option for limited-scale testing; this example is separate and does not supersede that work. References: [OSB v2.13.0 source](https://github.com/NovoNordisk-OpenSource/openstudybuilder-solution/tree/5a8a8035353feb02b870c1b615776ee113dbf557/api/consumer_api), [component licenses](https://github.com/NovoNordisk-OpenSource/openstudybuilder-solution/blob/5a8a8035353feb02b870c1b615776ee113dbf557/LICENSE.md), [Antares Core v0.1.0](https://github.com/antares-intelligence-org/antares-core/releases/tag/v0.1.0). Independent reference, not endorsed by OSB or Neo4j.
