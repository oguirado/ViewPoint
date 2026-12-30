# LAND-CIGREEN

The changes are in `/home/OPERATOR/Documentos/publish/wt-studio-pipeline-r2` on `feat/studio-pipeline-r2`. HEAD and `origin/main` both resolve to `4ebcabab490c345a1ad725fc34ce86164c4635a9` [MEASURED]. The landing and hardening edits are uncommitted.

`OWNERSHIP.json` now declares `components/studio/`. The scratch router built `3,969` entries at `100%` coverage [MEASURED]. Removing only that declaration reproduced `Router error: undeclared component path: components/studio/look/USAGE.md`. The fragment `changes/unreleased/studio-pipeline.md` passed validation with `5` bullets [MEASURED]. [Positive receipt](evidence/check-positive.log) · [Negative receipt](evidence/check-negative.log)

| Studio suite | Hosted selection, outside scope [MEASURED] | Full suite, inside scope [MEASURED] |
| --- | ---: | ---: |
| look | 6 passed | 7 passed |
| rig | 15 passed | 17 passed |
| motion_scene | 9 passed | 9 passed |
| production | 18 passed | 19 passed |
| Total | 48 passed | 52 passed |

The hosted selection logged the existing `4` host-only cases [MEASURED], all of which passed in the scoped run. The scope readback confirmed `6 GiB` MemoryHigh, `8 GiB` MemoryMax, `0` swap, CPUs `0–15`, and inherited nice `0` [MEASURED]. Projected headroom was `35.19 GiB` for the scratch router and `20.88 GiB` for the full suites [MEASURED]. [Scoped receipt](evidence/check-scoped.log)

On local Ubuntu arm64 Blender `4.0.2` [MEASURED], the original startup fixture passed before the edit. A scene set to BMP reproduced the missing PNG handoff with Blender rc `2` [MEASURED]. The encoder now temporarily selects PNG on the legacy path, restores the scene format, and bounds FFmpeg filter threads. `test_clay_movie_encoder_preserves_small_fixture_clock` verified H.264 at `24` fps with `3` frames for both fixtures [MEASURED]. The startup fixture produced byte-identical MP4s before and after the edit. [Reproduction](evidence/encoder-before-bmp.log) · [Parity receipt](evidence/encoder-parity.log)

`check.sh` returned `0` positive, `1` negative, `0` scoped, and `2` for invalid input [MEASURED]. The owned-history laws, version, contracts, and ownership tests passed. [Manifest and command receipts](MANIFEST.json)

AUSENTE — hosted rerun and the original hosted exception. The orchestrator owns the router refresh and commit, after which `tests.test_hygiene` can run against the refreshed worktree. Contract stubs used — none.
