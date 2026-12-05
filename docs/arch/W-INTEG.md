# Architecture integration record

## Revision history

| Revision | Role |
|---|---|
| `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` | Integrated base and candidate evidence pin in `docs/arch/citations.json`. |
| `d2b8190a28f74bf3b228b9d75b7ffdbde9b313da` | Historical documentation candidate [CITED]. Git confirmed that it is outside the integrated base's ancestry [MEASURED]. |
| `fc1d4842c61fceffed4f44ab8ce735a55887b34b` | Inventory evidence pin. |
| `05ade5478ed2c415d2e468e8fc086c5afbc8cf4b` | Initial architecture integration. |
| `dcd7ccc11a5159bc289fbe4e594a625e0d42b4a9` | Initial review fixes. |
| `0e4d8e47cf912e7f70f99ea7978e3d3c7bf86f30` | Earlier reviewed tip preserved at `refs/backup/docs-arch-r2/0e4d8e47cf912e7f70f99ea7978e3d3c7bf86f30`. |
| `f24ce0b38ef72b077eeb213bb26bd6eae33f25a7` | Immediate parent of the corrected tip. |
| `a8893696f030d3948d6c334c299ea942381c55e5` | Round-two reviewed tip preserved at `refs/backup/docs-arch-r3/a8893696f030d3948d6c334c299ea942381c55e5`. |

Use `git log -1 --format=%H -- docs/arch/W-INTEG.md` to resolve the signed commit that updated this record. At that commit, `git notes --ref=docs-arch-integration show HEAD` gives the local receipt bound to the exact commit and tree.

## Verification

Run the same command at the integrated base and the corrected commit.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- env -u GITLEAKS_BIN -u PYTHONPATH python3 -B -m unittest discover -s tests -p test_architecture_docs.py -v
```

The base produced `NO TESTS RAN` and exited `5` [MEASURED]. The round-two tip failed `3` of `10` tests and exited `1` [MEASURED]. The corrected suite exercises the exact `65,536`-byte boundary [TARGET], refuses invalid or missing fixture shared-memory samples before dispatch, and verifies the reviewed citations. The exact-commit receipt records the result for all `10` cases [TARGET] and the scope invocation. The offline qualification exercises `G02_PRIVATE_PACKAGE_UNAVAILABLE` before importing `rfc8785`. The release preflight checks the missing-`GITLEAKS_BIN` diagnostic and uses the existing scanner subprocess fixture.

`test_recover_private_run` uses the real admission predicate with controlled host inputs. The ledger-inode contrast returns `G02_RECOVERY_EVIDENCE_INCONSISTENT` before service launch. The shared-memory contrast returns `G02_HOST_LIMIT` at `61%` [MEASURED]. At `60%` [MEASURED], executing the original status command's recovery recommendation adopts the original invocation, closes its ledger and releases the claim. A repeat starts no additional service.

The round-two tip exited `1` [MEASURED] under `python3 tools/check_laws.py --range 5a1e9b271265ff207ee3601c6547a4ec20a6af3e..HEAD` for an unsupported imperative and a missing fragment. The corrected commit uses an approved imperative and adds the bullet-only `changes/unreleased/architecture-index.md`. The receipt records the full-range laws result.

The round-two tip returned `E_STUDY_SPAN` and `ARCH_EVIDENCE_FAIL SHIFT`. The refreshed runbook and manifest relocate unchanged witnesses and use reviewed replacement spans for changed code. Documentation-only checkouts create the refresh-lock directory before building. `ctl/router_refresh.sh` runs `tools/rebuild_monorepo_indexes.py`, which produced `ROUTE_OK` and `METAVIEWER_ROUTER_COVERAGE 100% 4145 files` [MEASURED]. The evidence check produced `ARCH_EVIDENCE_OK 20 findings, 660 witnesses` [MEASURED]. The receipt records the exact-commit results and the offline source-drift and unsupported-query controls.

Hosted CI for the local fix, an installed `LIVE_LINES` `START`/`END` pair, and an installed signed release receipt are **ABSENT — do not invent**. The release gate remains `NO-GO` without its required evidence.

## Witness coordinates

Each citation in `docs/arch/citations.json` keeps the reviewed historical pin (`line` and `end_line`, plus `revision` and `original_start`/`original_end`/`original_sha256`). The checkout bytes are verified against `span_end_line`, `start`, `end` and `sha256`, where `span_end_line` is the last line of the verified span in the checkout. When integrated source shifts a witness, the manifest may carry `checkout_line` naming the checkout span start; `line` stays at the historical pin. An unpinned shift (coordinates that do not match the `start:end` slice) is `SHIFT` and fails `--check`. Re-pinning updates `checkout_line`, `span_end_line`, `start` and `end` together and is recorded as a reviewed replacement span, not as a silent retarget of `line`.

## Retrieval

`N` is `npy find`. `D`, `A` and `P` are product `docs`, `ask` and `pack`. Each uses `--k 3` [TARGET]. `npy route` returned `ABSTAIN` for all `10` product questions [MEASURED]. Every row below passed the top-three criterion with `FRESH` product results and verified source bytes [MEASURED].

| Row | Expected page | N | D | A | P | Source witness and SHA-256 |
|---|---|---:|---:|---:|---:|---|
| 1 | `docs/runbooks/recover-private-run.md` | 1 | 1 | 1 | 1 | `docs/b5/g02_private_runtime.py:2310` · `bcf05985c82ac8fb576411fefd66716bdfe8a2f17908eb59591e9b2068a394f0` |
| 2 | `docs/adr/0001-agent-attachment.md` | 1 | 1 | 1 | 1 | `docs/b5/g02_private_runtime.py:947` · `1c58573120d067421c9525c03271c19e4d62d58e02c65904870f829df8604774` |
| 3 | `docs/adr/0004-human-takeover.md` | 1 | 1 | 2 | 2 | `ui/electron/hostBindings.js:986` · `78b5c5e7d537ff01f2d7134b3cd0e20f8edef8b0d918fc066f78a0adf9e3e74f` |
| 4 | `docs/adr/0006-admission-floor.md` | 1 | 1 | 2 | 1 | `docs/b5/g02_private_runtime.py:283` · `bec5750ca851f23933eba2ae01ee9693de8612226da390e938c684ae42b02fd4` |
| 5 | `docs/adr/0005-verified-frames.md` | 1 | 1 | 1 | 1 | `docs/b5/G02_RUN.sh:495` · `dd0fcf3cfe8f31959f2990ac39d93008d743d74ec09adb047954e17f2686d2ea` |
| 6 | `docs/runbooks/qualify-private-desk.md` | 1 | 1 | 1 | 1 | `docs/b5/G02_LIVE_SCRIPT.md:171` · `23d42f4c08cbd82418423e86156022bdcd2962dbe0bbf487301e6ccb6409dcde` |
| 7 | `docs/adr/0008-versioned-capabilities.md` | 1 | 1 | 1 | 1 | `components/vp-direct/control/adapters_core/__init__.py:727` · `231517d96a1e466be2aede6d2672ccc9cdabbe8403bb43a6bef2a3e09d70922d` |
| 8 | `docs/runbooks/validate-measurement.md` | 1 | 1 | 1 | 1 | `components/measurement-engine/tools/sink_check.py:234` · `3806ed8fd63527c52b137a3b2cf20a1c5037cda9224833c5998170f229e60a19` |
| 9 | `docs/arch/c4-containers.md` | 1 | 1 | 2 | 2 | `core/src/bin/metaviewer-core.rs:19` · `c7aafc9e4138860347e8a8d16ebfa37dbf944c7356e8e5b412bcdf1998148593` and `docs/ARCHITECTURE.md:75` · `ab7059469a5a6adf09befe6c86ee06583ca433d669ef7d4d0fe6a4c39a5b8a70` |
| 10 | `docs/runbooks/rc3-release-preflight.md` | 3 | 1 | 1 | 1 | `LAWS.md:22` · `14b134d9f3d28b5cf5fe74ba3f279d750fcc9d51249c49f492a464bda34369b8` and `.github/workflows/secrets.yml:42` · `03741fe50c649d0998c3f1d2a8c70a1302d8b33ee43283f0c7df4f29dba94422` |
