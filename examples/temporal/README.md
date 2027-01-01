# Temporal progressive disclosure + Antares Core: independent synthetic reference witness

[![51-second captioned evidence walkthrough](media/walkthrough-poster.jpg)](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/temporal/media/walkthrough.mp4)

[Watch the 51-second walkthrough](https://raw.githubusercontent.com/antares-intelligence-org/antares-core-examples/main/examples/temporal/media/walkthrough.mp4).

This isolated experiment responds to [temporalio/ui #3506](https://github.com/temporalio/ui/issues/3506), which requests a less noisy business view backed by the authoritative Event History, including failures that must not be hidden. This is **not a Temporal UI patch or integration**. No changes to Temporal, its runtime model, or its history are required. The local HTML is a separate offline projection; it does not hide/change events in native history.

## Run

Linux x86-64 with glibc >=2.35, Python 3.12 used. The official Temporal CLI 1.4.1 embeds server 1.28.0 and UI 2.39.0 (disabled in this experiment). Antares Core 0.1.0 is the official preview executable at release commit 4ef982c. Python SDK pinned 1.13.0. Download URLs and release SHA256 hashes are in bootstrap.sh. Synthetic data only, no model calls, no API keys, and no externally reachable listeners.

Run from the example directory:

```sh
bash run.sh
```

The wrapper verifies the source manifest, stages source files in a fresh ignored `.run/` directory, downloads checksum-verified release assets, installs pinned Python dependencies, and runs the actual proof, static artifact verifier and tamper controls. The script prints the generated local artifacts path.

The proof starts isolated child processes on dynamically selected loopback ports, creates separate local databases, then terminates its owned processes. Normal successful completion verifies the two main ports are closed. Open the locally generated overview.html to explore the default view; links lead to exact scheduled and terminal activity event IDs in the locally generated native SDK history exports.

Optional browser validation uses Playwright 1.62.0 and Chromium (the recorded check used Chromium 143.0.7499.0). With Playwright and Chromium installed in a disposable validation environment, set `PROOF_CHROMIUM` to an executable path if needed and run `python3 browser_check.py <local artifacts directory>/overview.html`. No browser is required for the native proof or static verification.

The published [sanitized recorded result](evidence/result.json) intentionally excludes native histories, raw event and receipt records, rendered screenshots, logs, environment identities, and generated run IDs. The locally generated artifacts contain those details; use only synthetic data, inspect them locally, and do not share them without review.

## Measured result

Recorded native run: 30 explicit runtime/cleanup assertions passed. Actual child service: Temporal Server 1.28.0 with SQLite dev-server persistence; real Antares Core v0.1.0 SQLite flush mode. Both workflows completed, one approved a synthetic file effect and one declined (no effect Activity). Both had an intentional successful and an intentional failed auxiliary Activity. Default overview has five selected business/failure rows, with two successful auxiliary activities revealed separately. Failed auxiliary events are visible even though the workflow handles their errors. Real SDK full history exports are unchanged when fetched again after projection.

Independent verification compared the rendered detail JSON for all 52 native events (29 approved, 23 declined) and all five receipts directly against the SDK history exports and broker readback. It rejected a fabricated event link and a changed source digest in two mutants.

Five selected evidence receipts persisted through broker restart, with exact readback. Event identity uses namespace/workflow/run/terminal event ID; conflict-safe replay verifies the stored fields against original payload, not just a returned conflict code. A changed result for the same key is rejected by the projection wrapper. The synthetic effect is an actual local file, and SHA256 is verified against the activity result. The two native history exports remain the authoritative execution records; evidence projection stores selected event digests and identifiers with decision/effect/failure outcomes. The separate SQLite broker is a context broker, not an execution engine.

## Limits

The demo snapshots completed histories after execution. It does not implement live business-state monitoring or blocked/running cases, retry attempt views (maximum attempts set to one), native Temporal UI integration, cross-store atomicity, exactly-once task effects, signed evidence, authentication/authorization, audit compliance, or production readiness. The decision is a synthetic workflow input; it does not establish actual human approval. The side effect is a local file, not an external notification or regulated business action. Unsandboxed workflow runner used only for this bounded synthetic local test; not a suggested change to production workflow execution. Antares Core v0.1.0 must remain isolated because its preview has no own auth/authz. The selected receipt set is intentionally partial and is not a replacement for Temporal's complete native Event History or retention policies.

## Attribution

Independent Scientix.ai example, Apache-2.0 under the repository license. Uses MIT-licensed [Temporal CLI v1.4.1](https://github.com/temporalio/cli/releases/tag/v1.4.1) and the MIT-licensed [Temporal Python SDK v1.13.0](https://github.com/temporalio/sdk-python/releases/tag/v1.13.0), and the released [Antares Core v0.1.0](https://github.com/antares-intelligence-org/antares-core/releases/tag/v0.1.0). No upstream runtime bytes are vendored. No affiliation, endorsement or native integration is claimed.
