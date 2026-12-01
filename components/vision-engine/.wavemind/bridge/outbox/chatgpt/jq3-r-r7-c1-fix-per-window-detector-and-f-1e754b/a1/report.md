# R7 detector/FL fixture repair — collection report

Task `jq3-r-r7-c1-fix-per-window-detector-and-f-1e754b`, attempt `a1`, role `builder`, worker `chatgpt-f`.

The implementation and exact focused gate are complete in the VM. The gate reports **13 outer tests OK**, **43 original methods clean**, and **two named behavioral mutation kills after passing real assertions**. All **106 original assertion calls** are preserved; 16 additional legacy assertions strengthen fixture evidence. This report supplies collection evidence and does not certify orchestrator acceptance.

## Source evidence

Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`. Observed commit: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`. The ref was resolved before reading the task and resolved again before final verification; it remained unchanged. The writer branch is `bridge/jq3-r-r7-c1-fix-per-window-detector-and-f-1e754b/a1`, based on that observed commit.

The GitHub connector exposed explicit-ref file reads, branch creation from an observed commit, per-file writes with an explicit branch, and pull-request creation. Source was retrieved through `github_fetch_file` with `ref=bridge/integration`; base64 retrieval preserved exact source bytes for hashing and VM reconstruction. Both task files were read before the bound production/tests. The task JSON's historical commit `133f41d8df7cc0d173f2e2a1f3118b2686cfef2c` was recorded as dispatch metadata, not substituted for the current ref.

PROMPT-ID jq3-r-r7-c1-fix-per-window-detector-and-f-1e754b a1 888ca2ca2d9ebccf

Read sources include `eval/v2x/per_window_detector.py`, `eval/v2x/fl_v3.py`, all five owned legacy tests, `tests/test_jq2a_m5_c1_detector_contexts_implementation.py`, `eval/v2x/fl_blinkprior.py`, `eval/v2x/gm_bands_hv.py`, `eval/v2eval/postpass.py`, `eval/v2eval/chain.py`, the real `visioncore` descriptor/grid/change dependencies and the chain's import dependencies, all at the explicit requested ref. An explicit read of `eval/v2eval/multiwin_chain.py` returned GitHub 404; the requested structural composition seam is used instead.

Protected production sources are unchanged, as verified byte-for-byte and by Git blob SHA. No inbox, protocol, state, other-worker output or unrelated source path is changed. The uploaded instruction and task files have no substantive objective conflict; the historical source commit is simply distinguished from the current observed ref.

## Evidence answers

E0 (request_index 0), exact SHA-256 of `eval/v2x/per_window_detector.py` at the requested ref:

```text
34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e
```

E1 (request_index 1), exact line 260 without its line terminator:

```python
                            ops = None if ops is None or second is None else ops + second
```

## Changes

| Changed path | Purpose |
|---|---|
| `tests/test_jq2a_m5_j1_per_window_gm_fl_state_isolation.py` | Construct actual S2 descriptors, preserve interleaved GM/FL assertions, use canonical records, and remove only individually demonstrated stale owner/export pins. |
| `tests/test_jq2a_m5_j2_fl_v3_contextvar_op_accounting.py` | Use actual descriptors and canonical records; compare the same FL history phase in solo/interleaved runs; retain the exact originally dynamic test ID. |
| `tests/test_jq2a_m5_j3_interleaved_window_flicker_veto.py` | Use actual descriptor fixtures and real ABA preservation; replace absent-chain constructor guesses with a real detector/composition consumer seam. |
| `tests/test_jq2a_m5_j4_def_a2_02_03_04_shadow_guards.py` | Repair descriptor fixture and canonical record use; retain all original shadow-guard assertions. |
| `tests/test_jq2a_m5_j5_multiwin_chain_settle_oracle.py` | Return actual detector results through the existing chain composition; provide sufficient real settle evidence, real motion evidence and explicitly scoped fake-clock consumer checks. |
| `tests/test_jq3_r_r7_c1_fix_per_window_detector_and_f_1e754b.py` | Embed the standalone AST mutation harness, exact pre-edit inventory, all 43 original-method reruns, production guard-reachability, counter/FL/shadow/settle checks, deterministic replay and strict teardown. |
| `docs/spec/jq3_r_r7_c1_fix_per_window_detector_and_f_1e754b.md` | Record concrete defects, repair boundaries, every original method ID/digest/decorator/outcome, assertion-retention audit and final before/after verification. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-per-window-detector-and-f-1e754b/a1/report.md` | This source, change, test and limitation report. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-per-window-detector-and-f-1e754b/a1/result.json` | One-line bridge result with exact identifiers, nonce, source binding, evidence answers and all changed artifacts; written last. |

Each file is published as its own commit on the explicit writer branch. `result.json` is the final file commit. The pull request targets `bridge/integration` and is collection only.

### Repair boundaries

Real descriptor fixtures now satisfy the actual dtype, exact grid shape and Morton order. Canonical `Handle` and `ChangeResult` are imported from their actual module; zero generation/epoch/sequence remain valid. Thirteen nonowner J1 export pins were individually verified absent before removal, with each probe recorded in the design note. No production constructor or validation was weakened.

The J2 first-update-versus-held-update comparison was a separate stale fixture assumption: unchanged FL measured 9 versus 14 operations for one tile. Matching replay positions now preserve both original equality assertions. All 43 original IDs and all 106 original assertion-call ASTs remain, including the former J2 dynamic method. Their per-method source digests, baseline outcomes and class/inherited decorator inventory were captured before edits and appear in the design note.

The absent `MultiWindowChain` is represented only by a documented structural consumer seam. Its update returns the exact real detector `ChangeResult`, with actual `compose_chain` cross-checks. Age checks consume real settlement evidence using a fake clock; they do not establish a production wall-clock oracle or grant permissions. Settle positives include the initial frame plus the real three clean transitions. Gap/motion negatives first establish real settlement; motion supplies and verifies actual class 3.

## Test output observed

### Before repair

The pre-edit inventory executed every original method: **43 total; 25 PASS, 6 ERROR, 12 EXPECTED_FAILURE; zero skips and unexpected successes**. Six methods raised the exact production input error:

```text
eval.v2x.per_window_detector.DetectorInputError: tiles must match the exact S2 grid, dtype and Morton order
```

Twelve methods had their absent-chain imports converted to expected failures:

```text
ModuleNotFoundError: No module named 'eval.v2eval.multiwin_chain'
```

The identical final new-gate source was run against the unrepaired originals; this is the failing-before-repair regression evidence:

```text
R7 inner outcomes: {"errors": 6, "expectedFailures": 12, "failures": 0, "run": 43, "skipped": 0, "unexpectedSuccesses": 0}
Ran 13 tests in 0.463s
FAILED (failures=1)
```

The gate fails at the inner-result `errors == []` assertion and retains all six original errors. The first is J1's interleaved owner method, original test line 339, production guard line 156. Full per-method IDs, source digests, caller lines and decorators are retained in the design note. Positive-source and mutation controls still pass on this baseline; no failed legacy positive is counted as a mutant kill.

### After repair — exact required command

```sh
python3 -m unittest tests.test_jq3_r_r7_c1_fix_per_window_detector_and_f_1e754b
```

VM environment: stdlib and NumPy, RAM arrays, `PYTHONDONTWRITEBYTECODE=1`. Observed final stdout/stderr:

```text
R7 catalogue M-eval-v2x-per-window-detector-1: positive=PASS mutant=KILLED line=260 replay={"consensus_ops": 11, "estimator_ops": 7, "height": 16, "seed": 730711, "values": [20, 21], "width": 16}
R7 catalogue M-eval-v2x-per-window-detector-2: positive=PASS mutant=KILLED line=154 replay={"height": 16, "invalid_condition": "Morton order only", "morton": [1, 0], "seed": 730711, "width": 32}
R7 mutation teardown: source/module/package/context/bytecode state restored
R7 inner outcomes: {"errors": 0, "expectedFailures": 0, "failures": 0, "run": 43, "skipped": 0, "unexpectedSuccesses": 0}
R7 original-method replay: 43 passed; failures/errors/skips/xfails/xpasses=0
.............
----------------------------------------------------------------------
Ran 13 tests in 0.574s

OK
```

Earlier scoped repair checks observed 15 J1/J4 tests OK in 0.068s, 4 J2 tests OK in 0.043s, and 24 J3/J5 tests OK in 0.090s, all VM timings and without skips/expected failures. The first integrated gate run also reported 13 tests OK in 0.662s; the final run above includes the stricter separation of production execution from mutant behavioral assertions.

### Mutation and teardown evidence

- `M-eval-v2x-per-window-detector-1`: unique qualified nested `gm_call` assignment; only `Add` becomes `Sub`. Actual estimator/consensus charges 7 and 11 must total 18. The private mutant instead produces -4, causing the identical behavioral assertion to fail.
- `M-eval-v2x-per-window-detector-2`: unique complete `update` input guard; only `Or` becomes `And`. Exact dtype/shape with a single Morton-order defect must be refused by the named input guard before plugin construction. The private mutant reaches a different downstream evidence error, and the pure exact-type/message assertion fails.
- Real assertions run first. Construction and production execution are outside the behavioral assertion phase, so their exceptions cannot count as kills. Negative controls keep setup errors, import errors, unrelated exceptions, timeouts, missing/nonunique anchors, survivors, equivalents and positive failures separate.
- The gate verifies restored module/package/context/bytecode state, unchanged source and no private mutated source/bytecode artifacts. Mutation code exists only in RAM. No sibling mutation harness is imported.
- Seed `730711`, minimal named witness metadata and the smallest observed failing replay case are retained. Counter threads use barriers, bounded joins, propagated exceptions and leak detection.

## Limitations

The exact focused gate is the task's verification scope; the complete repository suite was not run. No live binary, network/model call, frame file or host benchmark was used. Both protected production modules remain unchanged. No unresolved protected-source defect was observed by these checks; a later protected defect remains the responsibility of its external owner.

Actual `MultiWindowChain` and production time freshness remain outside implemented production coverage. The structural seams are explicitly marked and depend only on merged detector/composition APIs. The external orchestrator checks acceptance; neither this report nor the pull request certifies it.

## ABSENT

- Production `eval.v2eval.multiwin_chain.MultiWindowChain`: ABSENT (explicit file read returned 404); task-authorized structural seams cover later consumers.
- Production wall-clock settlement oracle: ABSENT; fake-time checks are fixture-level consumer coverage.
- Host measurements: **AUSENTE**. All timings above are VM observations.
- Full repository-suite and external orchestrator acceptance results: ABSENT; not claimed.
