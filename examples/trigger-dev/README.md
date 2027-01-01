# Trigger.dev SDK receipt witness x Antares Core

[![55-second captioned evidence walkthrough](media/walkthrough-poster.jpg)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/trigger-dev/media/walkthrough.mp4)

[Watch the 55-second walkthrough](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/trigger-dev/media/walkthrough.mp4).

This experimental example is a synthetic, independent reference for [Trigger.dev RFC #3329](https://github.com/triggerdotdev/trigger.dev/issues/3329). It shows why executing a callback successfully and applying a state mutation are different facts. It uses the SDK's real repeat logic, a released context broker, and local durable business state; it does not require a cloud account, credentials, models, or paid services.

## Run (Linux x86_64, Node 24.24.0 / npm 11.21.3)

From the example directory:

    bash run.sh

The wrapper checks the source manifest, copies only the necessary source into a new ignored `.run/` directory, verifies the public Antares Core release archive, installs the pinned npm dependencies there, runs the witness and five negative controls. Runtime preparation requires public release and npm registry access. The test itself does not require external services.

The fixture bounds each local HTTP request to two seconds, rejects redirects, and checks that its listener refuses TCP connections after shutdown. Source and test output are synthetic. Raw local runtime data and mutation logs are not part of the published example; the local `.run/` directory retains them for review and can be removed after use. [Recorded sanitized result](evidence/result.json).

The witness asserts Antares Core version 0.1.0 and commit 4ef982cbc23c7b08ae8821f4c8f8c4db831044de, both at startup and after restart, including effective SQLite FULL fsync from runtime health. Trigger SDK and its runtime test-helper dependency are locked to 4.9.0. SDK tarball npm integrity: sha512-a7YFC/MXqx5DTNMF60KaBtnzeOshUjWKl37LD5gWz3WoE6TIJVUJj6ZNTr0AyU0NnBC1KJTpKiBiWrIz6KCHzw==.

## What happens

- The actual SDK retry helper, inside the SDK's native mock task context, invokes attempt 1. A local SQLite unique-operation insert applies one mutation, and its observed-effect receipt is written. Injected response loss throws before a terminal receipt.
- The SDK automatically invokes callback attempt 2. The same operation's unique key causes a no-op. A replay-effect receipt and terminal receipt are written.
- The fixture separately injects a lost terminal after a real local state change without an observed-effect receipt. The absence of terminal evidence remains unknown rather than implying either success or failure.
- Exact duplicate delivery encounters an existing entity and validates the stored fields; conflicting same-identity delivery is rejected. The single business effect per operation is separately enforced by the local database, not asserted by Antares Core.
- All six exact receipts survive broker restart. A missing terminal remains unknown after restart.

Receipts identify SDK version, synthetic run and task ID derived from the actual SDK mock context, task attempt and callback retry attempt, operation payload hash, phase, and observed outcome. IDs are derived from fixture run, retry attempt, and phase. These are ordinary application-generated metadata receipts, not a claim that a cryptographically signed, tamper-proof, or independently authenticated execution took place. There is no cross-store atomicity/transaction; the intentionally missing receipt demonstrates this boundary. No real Trigger.dev scheduler, platform retries, trigger idempotency, dashboard, authenticated run IDs, authorization/admission proof, or exactly-once execution is tested. The official dev mode requires a running Trigger server, which this fixture does not use. See https://trigger.dev/docs/how-it-works and https://trigger.dev/docs/errors-retrying. The SDK's test runtime itself is in the installed package, at @trigger.dev/core/v3/test.

This fixture is deliberately single-threaded. General production idempotency, concurrent delivery, completeness, signed provenance and retention policies need independent work. The broker and local mutation DB do not guarantee evidence completeness when either is down. The SDK may emit a generic short-wait usage warning. This fixture uses the native mock task runtime, which does not require a Trigger deployment or paid Trigger compute. The test does not establish OS-level network isolation.

## Attribution

Independent Scientix.ai example, Apache-2.0 under the repository license. Uses the [Trigger.dev SDK](https://github.com/triggerdotdev/trigger.dev) and its test runtime, both MIT-licensed packages, fetched from npm without vendoring their source. Uses the released [Antares Core v0.1.0](https://github.com/antares-intelligence-org/antares-core/releases/tag/v0.1.0). No affiliation, endorsement or native integration is claimed.
