# Report: vqa-w1-audit-s2-change / a1

## Source evidence

`PROMPT-ID vqa-w1-audit-s2-change a1 f6557f7a0244cc5c`

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`. Observed source commit: `9637587da02809d2600a8cef0dc99b596e36a046`. Source-binding mode: `mcp`. Worker: `chatgpt-f`; thread: `f-vqa-w1-audit-s2-change`; lease: `lease-1e3ae8fc3af6d615`; key: `vqa-w1-audit-s2-change.a1.chatgpt-f`; base sequence: 0.

The installed GitHub connector exposed all required operations before any repository write: explicit-ref file reads (`github_fetch_file`), branch creation from an explicit SHA (`github_create_branch`), per-file creation/update with an explicit branch (`github_create_file` / `github_update_file`), and pull-request creation with explicit head/base (`github_create_pull_request`). The ref was resolved by a read of `refs/heads/bridge/integration` before source-file reads.

The task card and task metadata were the first files read, both with `ref=bridge/integration`. The listed bound files and the objective's additional `symbols.jsonl` were then read at that ref. Every one was also fetched as Base64 at the observed commit, and its blob SHA matched the branch read. Supplemental source files were likewise read at the explicit branch ref and checked again at the same commit. Exact decoded bytes were validated against Git's blob SHA-1 before analysis or VM use; E0 and E1 were computed with SHA-256 over those exact bytes.

**Instruction/data discrepancy:** `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s2-change/a1/task.md:10` and `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s2-change/a1/task.json:1` record source commit `d57171d52b7cd39671fd60694347f10cbe791447`. The actual branch resolved to `9637587da02809d2600a8cef0dc99b596e36a046`. The direct user instruction to resolve and use the current requested ref controlled this task; the older metadata commit was not substituted for the observed commit.

The following 28 source files were actually retrieved. All entries refer to `bridge/integration` as observed at `9637587da02809d2600a8cef0dc99b596e36a046`:

| Source file | Verified Git blob SHA-1 |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s2-change/a1/task.json` | `fc24966d35a7bb3db63fdea9ce64854e6460e46f` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s2-change/a1/task.md` | `d461ec448e71f15000d4cc22de1603cd57b9cb80` |
| `docs/spec/S2_CLASSIFY_SPEC.md` | `0d9818bd8cd0150314a197e654e28de5af82f495` |
| `eval/results/rt0d02/EQUIV_RECEIPT.json` | `0e2f9808241f67f4bb9e1d5d1f9f7fba6bfd15da` |
| `hyperbooks/HB-VC-s2-change/anchors.jsonl` | `84b9b5cf1a54b121539b32daca756e0aeda3fe6e` |
| `hyperbooks/HB-VC-s2-change/book.md` | `642e32649e154ede7b623f50aded594bc0951843` |
| `hyperbooks/HB-VC-s2-change/claims.jsonl` | `3e8ccf93cdbdd55e7cd292442bc914128998c99d` |
| `hyperbooks/HB-VC-s2-change/manifest.json` | `d1d11a8e69614e60d15bb642af67bf6e1afceda0` |
| `hyperbooks/HB-VC-s2-change/receipts/R-s2-change-unittest.json` | `cdf8282c3d41d9977600f88c759af584a3390802` |
| `hyperbooks/HB-VC-s2-change/symbols.jsonl` | `4a424309719837eb3d940576eb242b385ad8d9a0` |
| `tests/__init__.py` | `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391` |
| `tests/golden/nr_sigdead_fit.json` | `f22ea2d82c5c80995fb09a90dc009721548c7a50` |
| `tests/test_change_fix.py` | `13b94dda5dd31defc7031bdb3dfc176096b88881` |
| `tests/test_change.py` | `b654449c935f2b014212f0f60d6e81daf512edc8` |
| `tests/test_e10_aperture_adv.py` | `3ccccc6e9e8a18e6ed1a6a840e5f86b213d0d790` |
| `tests/test_e12_sig_dead.py` | `38429573a48a992c04be9340ec69dca45588ab17` |
| `tests/test_e13_docs_s2_book.py` | `2940e5d4687c4cf4c0eb2b9ed47a9a6b955aaf8f` |
| `tests/test_e6_x4_scroll_aperture.py` | `03ca81cd845bc491bc486bc1d596496571aef8ae` |
| `tests/test_hb_s2_s3_hybrid.py` | `5d4fbd497a3774532bfac2a17899766c4a6ffc4d` |
| `tests/test_rt0_d02.py` | `99d6d534611b4ee7b6d4ababef0ab0749cd411e7` |
| `visioncore/__init__.py` | `84c539f406344a39655b26e5a1132900596a3619` |
| `visioncore/canon.py` | `f1b9785e6f141514284c954e4ee6a02da035601f` |
| `visioncore/change.py` | `3f3572d91f06b59ab5744a47c37f3c0acd62c4e0` |
| `visioncore/desc.py` | `2287e5da447e227e0a6c298b60ea9008fead5d1e` |
| `visioncore/errors.py` | `5ee4220e50400b376c497ff05ddaa830a2716d63` |
| `visioncore/layout.py` | `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf` |
| `visioncore/params.py` | `377487af75d2b29be65b28b4b7417628590adcc8` |
| `visioncore/pipeline.py` | `0931cbae2ed3cb67ea3b58f8e518eb0a8bae0190` |

Read-only directory checks confirmed that the audit path and this task's outbox directory were absent at the source commit. The authorized destination is `bridge/vqa-w1-audit-s2-change/a1`, based on the observed source commit, with a single collection pull request targeting `bridge/integration`.

## Evidence answers

| request_index | Request | Answer |
|---:|---|---|
| 0 | SHA-256 of exact bytes of `hyperbooks/HB-VC-s2-change/book.md` at the requested ref | `39d16af5062fe6f289e98c082689aefc539505e7bc610630c9d322f5d0a5ac9b` |
| 1 | SHA-256 of exact bytes of `hyperbooks/HB-VC-s2-change/manifest.json` at the requested ref | `0c5939e80950197099eb27c3b8413fda153eb939e41f59aa26b9a53c786108a3` |

## Changes

| Authorized file | Purpose |
|---|---|
| `docs/audit/HB-VC-s2-change.md` | Documents 79 mismatch rows with checked source coordinates, bounded quotes, severity totals, observed VM witnesses, and 97 scoped consistent-claim entries. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-audit-s2-change/a1/report.md` | Records source binding, evidence answers, changes, observed tests and preparation failures, and limitations. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-audit-s2-change/a1/result.json` | Carries the exact bridge-result-v1 identifiers, MCP source binding, two evidence answers, and all three artifact paths with null sha256 fields. |

The audit contains **0 blocker, 17 major, and 62 minor** rows. It distinguishes 38 behavioral/contract/evidence/inventory findings from 41 standalone-index or generated-edge omissions; the latter do not assert that an implementation is missing or that a particular extractor completeness policy was violated.

The major findings include reversed confidence-mask monotonicity, the hysteresis exit boundary and overstated final-class stability, clipped-edge class and history behavior, missing overlap predicates, incorrect pool membership and DRIFT ambiguity wording, luma retention, the static-HUD narrative, grid-validation limitations, empty-input handling, overstated independent-oracle evidence, and the manifest's wrong book identity. The manifest says `HB-ROUTER-002` at `hyperbooks/HB-VC-s2-change/manifest.json:1`, while the directory/title and implementation identify `HB-VC-s2-change` (`hyperbooks/HB-VC-s2-change/book.md:1`, `visioncore/change.py:1`).

All 113 existing anchors, all 113 existing symbols, and all 50 generated tool-symbol rows match the current source spans and raw source-byte hashes. These correct bindings are explicitly preserved as verified findings, alongside the separately listed index omissions.

## Test output observed

### Required file-presence check — VM

Command:

```sh
test -s docs/audit/HB-VC-s2-change.md
```

Observed stdout/stderr: empty. Observed exit code: **0**.

### Required S2 suite — VM

Command:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_change
```

Exact observed stdout/stderr:

```text
.......................
----------------------------------------------------------------------
Ran 23 tests in 0.182s

OK
```

Observed exit code: **0**. The reported 0.182-second duration is **VM** timing, not a host performance result. Static inspection also finds 23 test methods. No broader suite result is claimed.

### Targeted behavioral observations — VM, RAM only

The following probes resolved disputed claims using the existing deterministic fixtures; exception outputs were caught and recorded as behavioral witnesses rather than hidden:

```text
VM behavioral counterexamples; no timing measurements
band lower boundary: [(0, 0), (2, 50), (1, 7)]
constant residual 30 strictly inside band: [(0, 0), (1, 7), (6, 15), (6, 22)]
words_eq after drift: [(0, 0), (1, 5), (6, 10), (6, 10)]
small/larger mask residual: 0 8
classify_first cls/flags: 0 68
missing field: ValueError no field of name xh64
state bytes/tile excluding luma: 131
y_prev retained when y_cur None: True
empty matching arrays: ZeroDivisionError integer division or modulo by zero
```

The three class/residual sequences use `y_q4` values `[1000,1200,1228]`, `[1000,1030,1060,1090]`, and `[1000,1020,1040,1040]` with `tests.test_change.mk` and `run`.

```text
VM exact RAM edge suppression counterexample
global_mv [4, 0]
initial flicker at clipped left edge tile indices [0, 8, 24]
class [2, 2, 2] mv [0, 0, 0] motion-history bit [1, 1, 1]
edge source counts [192, 192, 192]
```

The edge witness uses the fixed-seed `TestMotion._setup((4,0))` fixture and seeds previous-two-frame descriptors at the left boundary to the current descriptors. All frames, luma planes, pixels, and fixture arrays remained in RAM. Bytecode writes were disabled for execution. Only the three authorized text files form this change.

### Preparation failures and corrections retained

The first bulk local source-materialization command exceeded the VM process argument limit before it ran:

```text
exec_command failed: CreateProcess { message: "Rejected(\"Failed to create unified exec process: exec-server rejected request (-32603): Argument list too long (os error 7)\")" }
```

The same connector-fetched source bytes were then materialized in smaller per-file commands and verified against Git blob hashes. This was a local preparation failure, not a GitHub write rejection.

The draft quote validator initially identified two inaccurate snippets: S2-053 used `def n_moved(den):` where the source reads `def n_moved(params):`, and S2-056 had the imported names in the wrong order. Both were corrected before repository writes. The subsequent full coordinate/quote validation reported zero errors for the 79 mismatch rows and 97 consistent-claim entries. Final read-only review also clarified the memory upper-bound wording and strengthened evidence coordinates; none of those edits changed implementation or test source.

## Limitations

The primary requested checks passed in the VM, and the pull request is a collection artifact. These observations do not certify orchestrator acceptance or host performance.

The companion specification has supplementary provenance discrepancies, distinct from the HyperBook findings counted in the audit:

| Supporting specification coordinate | Observed discrepancy |
|---|---|
| `docs/spec/S2_CLASSIFY_SPEC.md:9` | Describes the pre-RT0D02 `change.py` as 455 lines and 21442 bytes with SHA-256 `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`; the retrieved source has 502 lines, 23772 bytes, and SHA-256 `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`. |
| `docs/spec/S2_CLASSIFY_SPEC.md:10` | Its declared `params.py` SHA-256 is `4c9956f74e8be6634ca15dc2d87f9f9bc7677fb24722854dc4b78c7305689378`; the exact retrieved bytes hash to `0d01d9528eb1e53696f758c0c739898bbb0b40b547a692ab5de122fd4408cd9a`. |
| `docs/spec/S2_CLASSIFY_SPEC.md:11` | Its declared `layout.py` SHA-256 is `0750a6dc4eb84b4be018bd41e3302ab244df3ec2bb4ab5b6eb3c49729db0de02`; the exact retrieved bytes hash to `dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe`. |
| `docs/spec/S2_CLASSIFY_SPEC.md:258` | Its old `classify_first` coordinates are 443–455; the actual definition starts at `visioncore/change.py:490` and ends at `visioncore/change.py:502`. |
| `docs/spec/S2_CLASSIFY_SPEC.md:328` | Its old `_tile_sad` coordinates are 204–219; the actual wrapper starts at `visioncore/change.py:262` and ends at `visioncore/change.py:265`. |

The current source files, rather than those embedded old coordinates, supplied all audit line numbers. The existing S2 receipt's four source hashes match current bytes despite its historical commit field; no stale-receipt or failing-test claim is inferred from that commit alone.

The selected calibration record at `tests/golden/nr_sigdead_fit.json:125`, `tests/golden/nr_sigdead_fit.json:127`, `tests/golden/nr_sigdead_fit.json:134`, and `tests/golden/nr_sigdead_fit.json:136` supports its recorded parameters, zero false-positive runs, and 1020-run count. This audit did not rerun those calibration trials.

Only directly resolvable in-source-set imports and named calls are counted as generated-edge omissions. The table's omitted external-module edges and historical runtime-trace completeness are not guessed. Index omissions are separated from the correct existing source-span bindings.

## ABSENT

- Specified safe empty-input handling and same-count grid-geometry validation: **ABSENT**; the actual observed exception and implemented length checks are recorded.
- Independent classifier inside `tests.test_change.run`: **ABSENT**.
- New RT0D02 equivalence execution against the sealed baseline and proof table: **ABSENT**; the matching test source and current receipt binding were read.
- Complete historical runtime evidence for the reported 417 edges and 126 graph nodes: **ABSENT** from the inspected source set.
- Newly executed calibration trials, host performance measurements, or a demonstrated 3 ms latency guarantee: **ABSENT**.
- Independent verification of external campaign specifications, literature/excerpts, or real-world motion recall: **ABSENT**.

