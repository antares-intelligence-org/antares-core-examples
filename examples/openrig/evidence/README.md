# Evidence

Fresh qualification on Linux x86-64, Node.js 24.21.0, on 2026-12-30 UTC. The pinned OpenRig 0.8.4 runtime uses tar 8.2.3 and ws 8.23.4. The earlier run using ws 8.23.0 is historical and not evidence for this pin. The earlier audit did not cover two subsequently published high ws advisories.

| File | Scope | Result |
|---|---|---|
| `setup-run.txt` | Fresh pinned toolchain and Core archive verification | exit 0 |
| `tests-run.txt` | Static checks, owned-process controls, local clean-copy bundle, full demo and separate restart-gap proof | exit 0, 0 failures; optional denylist skipped |
| `demo-run.txt` | Two terminal stub seats, queue transition, receipts, TOP projection and readback, Studio, write refusals, replay, stop | exit 0, replay zero writes |
| `acceptance-run.txt` | Initial demo acceptance | (a), (b), (c) pass; (d) gap in initial demo |
| `restart-gap-run.txt` | Separate copy-based proof of (d), preserving original Core and checkpoint | pass; 24 retained telemetry receipts unchanged, coverage 2 to 3, one gap, full history unknown |
| `bundle-run.txt` | Local bundle check, create, inspect and install --plan, and stop | all nine commands exit 0; empty plan target |
| `artifact-digest-witness.txt` | Published Antares Core v0.1.0 artifact and binary | pass |
| `runtime-audit.json` | Fresh installed dependency audit | 0 high, critical and low; three moderate entries from the existing Hono advisory and indirect dependencies |

Fresh source archive SHA-256 before adding these transcripts: `4cf8f73c06eca07f44d8e99a562cdba690719826fd0f5325133b22a818ef08a2`. Runtime manifest SHA-256 `3709e7ff31ea5ea32d769e6d79bb99fe5b33f68b5fed296fb114e2baa0eaa0b9`; lock SHA-256 `7a2e76d5c7fe79fafd6f422c31bf129396614f296fd57a0afa24f2e1971cea9f`. The final evidence text and logs are added after the run; the tested executable, configuration and pinned dependency inputs are unchanged.

Sanitization: host-specific paths are replaced with `<example>`, `<run>` and `<sandbox>`; OpenRig printed dashes are replaced by hyphens and trailing spaces are removed. The npm audit JSON is unmodified. Both old and new isolated port groups were independently confirmed free after final teardown, with no remaining processes from the tested runtime. No payloads, secrets, client information or actual workforce actions were included.

Limits: no Docker run or production deployment. The demo uses loopback local processes and two synthetic terminal seats, not model calls or two authenticated live teammates. The create-only boundary is a loopback admission proxy, not the Core storage engine. Retained metadata is incomplete by design; history remains unknown. Bundle validation does not establish README completeness or absence of embedded secrets. The optional private denylist was not part of this run. No publication or registry submission.
