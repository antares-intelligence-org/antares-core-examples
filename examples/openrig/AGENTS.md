# AGENTS.md for examples/openrig

Keep this example folder self-contained.

- Run `tests/run-tests.sh` before proposing any change. Use `OPENRIG_TEST_SKIP_DEMO=1` for the static and bundle checks only.
- Keep `@openrig/cli` pinned to 0.8.4, which is the tested version. Do not claim 0.8.6 until it is proven by a recorded run.
- Keep Antares Core pinned to v0.1.0, commit `4ef982cbc23c7b08ae8821f4c8f8c4db831044de`, and verify the archive SHA-256 `8d7c43fa94f7a9b986a0bda6f6746ce5866aef89c61818cb5bc9f93b7a055b25`.
- Do not edit files under `vendor/`. They are released with the example; the source checksums and change notes are in `../../PROVENANCE.md`. Do not edit `vendor/core-journal/top/shapes.ttl`; it is an unmodified TOP file. Refresh `vendor/` from its source and update `PROVENANCE.md` and `tests/vendored-sha256sums.txt`.
- Do not add secrets, credentials or absolute host paths. Keep generated state under `.run/` or a `DEMO_RUN_DIR` outside the folder.
- Bind only to 127.0.0.1. Stop only processes this example started.
- Run `rig bundle check`, `rig bundle create` and `rig bundle install --plan` locally only. Never publish, submit to a registry or post anywhere.
- Do not use the retired terms for earlier product names. Use the full name "Antares Core" in prose. Use sentence-case headings and no em-dashes or en-dashes in authored files.
