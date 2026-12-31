# Changed sibling evidence witness

This is a separate synthetic reproduction of Caveman [issue #1743](https://github.com/JuliusBrussee/caveman/issues/1743), not a Caveman patch. It uses the actual released-source gateway handler, with a local fake upstream transport. No provider requests or real credentials are needed.

The fixture changes a small review result from approved to revoked while a larger result remains unchanged. The source digests differ but the native duplicate key matches. In the tested gateway request the changed sibling was absent and the identical-content stub was present. A separate application-side comparison of every JSON result, removing only the two known volatile fields, distinguishes a changed sibling from a chunk-ID-only change. Antares Core, a context broker, records the two metadata observations and the application-side decision as linked entities. The guard is not integrated into Caveman's native proxy.

## Reproduce

Use Go 1.26.11, a fresh local checkout, and the released source commit `35c0b3066f039a5e49f07faec2585270da15e37f` (tag `bin-v5.1.0`). The test deliberately recognizes a reproduced bug as a successful **witness**; it does not assert that the bug is fixed.

From a new directory, clone the public repository and check out that commit:
```sh
git clone https://github.com/JuliusBrussee/caveman.git caveman-source
git -C caveman-source checkout --detach 35c0b3066f039a5e49f07faec2585270da15e37f
cp radar_1743_witness_test.go caveman-source/proxy/internal/gateway/
(cd caveman-source && go test -p 2 -run '^TestRadar1743Witness$' -count=1 -v ./proxy/internal/gateway) > gateway-witness.log 2>&1
cat gateway-witness.log
```

Verify that the result says CONFIRMED, then use the parent example's pinned fetch script to obtain the Antares Core binary. Run the second witness, with a new destination directory:
```sh
WITNESS_DIR="$PWD" STATE_DIR=/absolute/path/to/new-state CORE_BIN=/absolute/path/to/antares-core python3 core_digest_witness.py
```

The second step reconciles the recorded source SHA-256 digests against its independently reconstructed fixture, checks a volatile-only control, and verifies readback from the actual Antares Core API. It does not modify or patch Caveman. It uses a single local loopback context broker and cleans up its own listener.

The checked-in logs are actual synthetic witnesses at the pinned version. Go module downloads are needed for a fresh source build. There is no claim about the current upstream main branch, other envelope formats, model quality, billed tokens, audit acceptance, or production readiness. Retention and authorization policies still matter.
