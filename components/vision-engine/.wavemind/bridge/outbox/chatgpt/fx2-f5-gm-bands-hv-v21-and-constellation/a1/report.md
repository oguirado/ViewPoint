# Collection report: fx2-f5-gm-bands-hv-v21-and-constellation / a1

**Collection status: both host-reported defects are fixed; the complete required VM gate passes 75 tests with zero failures.** The final unchanged 17-module command exited 0 in VM 66.178 seconds, with no errors, skips, expected failures, or unexpected successes. This includes all 66 original tests and nine new regression methods. Both original failing assertions remain unchanged and now pass. The earlier failures and their independent derivations are retained as history below. Delivery uses new commits on the same branch and the existing [PR #228](https://github.com/oguirado/vision-engine/pull/228). This report records VM evidence and does not certify orchestrator acceptance.

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested source ref, supplied explicitly on every bound read: `bridge/integration`.
- Commit resolved through `github_fetch_commit` in this session: `f4cf3965493a052afbb7b704f94e531c98b84d30`.
- Created task branch through `github_create_branch` from that exact commit: `bridge/fx2-f5-gm-bands-hv-v21-and-constellation/a1`.
- Task metadata records `observed_source_commit=ffe1dd12eefbfbd4b9f6df816e806de7ff6c1872`. That dispatch value was not substituted for the resolved commit.
- First read both task files through the GitHub connector at the explicit source ref:
  - `.wavemind/bridge/inbox/chatgpt/fx2-f5-gm-bands-hv-v21-and-constellation/a1/task.md`
  - `.wavemind/bridge/inbox/chatgpt/fx2-f5-gm-bands-hv-v21-and-constellation/a1/task.json`
- Read all 20 bound sources below using `github_fetch_file`, explicit `ref=bridge/integration`, and `encoding=base64`. Decoded exact bytes into VM working copies and independently checked every Git blob SHA-1 against the returned blob identity.
- Before content writes, reread every bound source at the newly created task branch. All 20 blob identities and base64 contents matched the source reads.
- Additionally read `eval/v2x/gm_v2_oracle.py` at explicit `bridge/integration` to inspect its actual fixtures and run the required oracle regression. Its exact bytes matched returned blob SHA `bae6b775b62658e129909b80434f9f109f7e05e1`; it remains unchanged.
- Verified the connector exposes explicit-ref reads, branch creation from a commit, explicit-branch per-file create/update, and pull-request creation before creating the branch.
- Prompt binding: `PROMPT-ID fx2-f5-gm-bands-hv-v21-and-constellation a1 afedc17308769a72`.
- For the host follow-up, `github_fetch_commit` resolved the existing task branch to the reported head `c9ee25bbb9354f5c0ec954b29b261d0e0cb5263b`. Explicit task-branch reads of both estimators, the design note, report, result, reference spec, alias pin, single-pixel-clock pin, and protected header/footer regression matched the local bytes before editing. The original source-binding commit and evidence answers below remain bound to the original `bridge/integration` read.
- Reproduced both host failures from that head, then corrected the estimators and added nine regression methods. No new branch or PR was created for the follow-up.

### Bound sources actually read

- `eval/v2x/gm_bands_hv.py`
- `docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md`
- `eval/v2x/adv_gm.py`
- `tests/test_jq1_a1_f2_borderline_competing_motions.py`
- `tests/test_jq1_a1_f4_chrome_clock_scroll.py`
- `tests/test_jq1_a1_flat_exact_alias_bypass.py`
- `tests/test_jq1_a1_micro_scroll_dy_neg4_flat_page.py`
- `tests/test_jq1_a1_page_jump_960px_overlap_floor.py`
- `tests/test_jq1_a1_single_pixel_clock_chrome_trim.py`
- `tests/test_v2x_gm_bands_hv.py`
- `tests/test_v2x_gm_bands_hv_adversarial.py`
- `tests/test_jq1_a1_changed_tile_600ppt_boundary.py`
- `tests/test_jq1_a1_bare_caret_abstention.py`
- `tests/test_jq1_a1_f2_equal_motions_under_exact_bypass.py`
- `tests/test_jq1_a1_joint_sad_cutoff_exactness.py`
- `tests/test_jq1_a1_flat_exact_tie_refusal.py`
- `tests/test_jq1_a1_repeat_thread_determinism_and_types.py`
- `tests/test_jq1_a1_gm_v2_dynamic_band_and_constellation_spec.py`
- `tests/test_jq1_a1_gm_constellation_voter_prototype.py`
- `tests/test_jq1_a4_oracle_digest_and_card_vectors.py`

Repository statements that these proposals change no production code, and the prototype header saying that `gm_constellation` must not be created, describe the older task. They conflict with this prompt's explicit implementation request and were treated as obsolete repository data. The referenced source documents and prototype tests remain unchanged.

## Evidence answers

The hashes below were computed with Python `hashlib.sha256` over the exact decoded source bytes. The line quotes exclude their terminators and retain their original content.

**E0 / request_index 0:** SHA-256 of source `eval/v2x/gm_bands_hv.py`:

```text
40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de
```

**E1 / request_index 1:** Exact source line 295 of that file:

```text
    # Non-adjacent alias check for uniqueness
```

**E2 / request_index 2:** SHA-256 of source `docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md`:

```text
99717b023ae9ac178a3d98c148cca9e636219367576d9939575462ad8bcdf0d5
```

**E3 / request_index 3:** Exact source line 226 of that file:

```text
### 4.2 Informative support and stationary counterevidence
```

## Changes

| File | Change and purpose |
|---|---|
| `eval/v2x/gm_bands_hv.py` | Implement the common-band integer verifier and motion proposals, plus the host-follow-up exact sparse-outline certificate and independently exact fixed-chrome viewport score. Preserve stationary decision evidence, primary/runner weights, whole-real-tile consensus, and operation isolation. |
| `eval/v2x/gm_constellation.py` | Add exact 256-byte luma features, deterministic feature/vote budgets, tied-mode retention and saturation refusal, and the shared verifier/consensus. The follow-up inherits both shared corrections and updates its public score documentation. |
| `docs/spec/fx2_f5_gm_v2_note.md` | Document the integer contract, budgets and accounting, both compatibility refinements with exact spec-line references, preserved assertions, passing gate, counterexamples, and remaining host checks. |
| `tests/test_jq1_a1_f2_borderline_competing_motions.py` | Remove only the expectedFailure decorator from test_borderline_competing_motions. |
| `tests/test_jq1_a1_f4_chrome_clock_scroll.py` | Remove only the decorator site generating the three test_estimate_global_motion case methods. |
| `tests/test_jq1_a1_flat_exact_alias_bypass.py` | Activate the unchanged alias assertion and add six regression methods for other directions, glyph/grid variation, corruption, stationary texture, sparse adjacent ties, and localized-patch abstention. |
| `tests/test_jq1_a1_micro_scroll_dy_neg4_flat_page.py` | Remove only the expectedFailure decorator from test_estimate_global_motion_micro_scroll_dy_neg4. |
| `tests/test_jq1_a1_page_jump_960px_overlap_floor.py` | Remove only the expectedFailure decorator from test_page_jump_960px_overlap_floor. |
| `tests/test_jq1_a1_single_pixel_clock_chrome_trim.py` | Activate the unchanged flat-clock pin and add three regression methods for exact signed/horizontal viewports, body-byte disagreement, and a changing textured header. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f5-gm-bands-hv-v21-and-constellation/a1/report.md` | Record the new zero-failure output and correction evidence, retaining the earlier observed failure output and limitations. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f5-gm-bands-hv-v21-and-constellation/a1/result.json` | Preserve the exact bridge schema, identifiers, original source binding, nonce, evidence answers, and artifact inventory; append the follow-up source head and new passing VM output. |

An AST comparison against the bound snapshots established that the six pin files remove exactly six decorator sites, activating eight methods because the clock site generates three methods. After excluding only those removals and the nine new methods, the complete original fixture, assertion, and safety-method ASTs are identical. The protected header/footer regression, oracle test, oracle fixtures, and source specification also remain byte-identical to the bound source.

### Oracle assertions were inspected and remain unchanged

No obsolete named-card assertion was established after the fix, so `tests/test_jq1_a4_oracle_digest_and_card_vectors.py` remains byte-identical. Its seven card expectations and two custom translated fixtures pass. The complete gate also passes its independent 71-record digest and both score/mask mutant checks.

The oracle's `flat_window_drag` contains independent random backgrounds and one copied rectangle. At its copied vector `(16,24)`, independent arithmetic gives capped exact support `P=6,144` and `N_changed=144,746`; it fails the 600-ppt requirement. Its refusal assertion is justified by those pixels. The `static_chrome_clock` and `bare_caret` cards retain stationary random texture and lack exact changed supporting tiles. Their refusal assertions remain valid. The two byte-identical textured cards preserve the production `(0,0,0)` special case and empty consensus.

### Host follow-up: both failures corrected

The host rejected the first delivery's two failures and explicitly required both original scenes to keep their asserted behavior. The correction implements two narrow production compatibility rules. It does not describe the unchanged literal reference as already permitting those outcomes. The full rationale and precise evidence definitions are in `docs/spec/fx2_f5_gm_v2_note.md`.

**D-A1-ALIAS now returns `(0,-24,0)`.** Its four compact edge-anchor changes are still masked by the unchanged rules. In band `(155,198,255,385)`, the true candidate retains `S=0`, `N_dyn=1,158`, and `P=N_changed=384` over 16 exact supporting tiles, two tile rows, and eight tile columns. [Spec section 6.1, line 380](https://github.com/oguirado/vision-engine/blob/f4cf3965493a052afbb7b704f94e531c98b84d30/docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md#L380) requires `P(best)>=512`; line 577 records that constant. The original scene has only `3*128=384` changed glyph pixels, so an unchanged absolute changed-weight qualification would keep refusing it.

The ordinary `P>=512` route remains. A lower-weight candidate must instead prove exact correspondence at every eligible raw byte, `S=0`, `P=N_changed>0`, no other retained zero-residual candidate even at adjacent displacement, and at least 512 separate capped unchanged informative boundary correspondences. Boundary pixels must be immediate four-neighbors of changed information, must stay inside allowed overlap, and must belong to already exact tiles with positive changed support. The glyph scene has boundary weight **768**. This evidence is never added to `P`, `N_changed`, or any runner denominator. All original spatial, 600-ppt, and 250-ppt/three-times runner gates remain. The original alias assertion is unchanged and passes.

**The protected header/footer scene now returns `(0,30,0)`.** All stationary texture remains in motion selection, as required by [spec section 4.2, line 244](https://github.com/oguirado/vision-engine/blob/f4cf3965493a052afbb7b704f94e531c98b84d30/docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md#L244). Its full-band decision still has `S=4,891,176`, `N_dyn=288,000`, and score `17`, with `P=112,640`, `N_changed=127,983`, and 880 exact supporting tiles. [Section 4.3, line 264](https://github.com/oguirado/vision-engine/blob/f4cf3965493a052afbb7b704f94e531c98b84d30/docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md#L264) defines the full-band ceiling score; line 267 gives its positive-residual interpretation. The follow-up preserves that decision evidence and introduces an explicit public-score compatibility domain.

Only after the vector passes every gate, a pure-axis candidate may receive zero if raw temporal differences independently delimit an interior viewport between byte-identical strips at both ends and every observable translated viewport byte matches. The viewport preserves the full perpendicular image dimension, uses the original minimum-overlap floors, and applies no compact mask or informative filter. Here the viewport is rows `[50,440)`; destinations `[80,440)` equal sources `[50,410)` over all **230,400 bytes**. The public score is zero for that proven exact scrolling body, while diagnostics preserve the full decision score 17. This score certificate cannot emit a vector that motion selection refused. The protected regression file and its assertion remain byte-identical.

One body-byte corruption and an animated textured header retain positive score 17. The retained clock cases of widths 256/300/320 retain scores 14/11/12. Small local motion over stationary random texture remains refused. Both plugins share the corrections; neither the reference spec nor reference test implementation is edited.

The earlier independent header/footer and oracle arithmetic reconstructed the fixtures from their specified seeds, used direct pixel comparisons and fixed-grid reductions, and called neither motion verifier. Its full-band values remain correct; the follow-up adds separately verified boundary and viewport evidence instead of changing those values.

## Test output observed

All runs used offline CPU fixtures in the VM with Python 3.12.14 and NumPy 2.3.5. Frames were built and held in RAM. No frame files, network, browser, GPU or display were used for validation. VM timings below are diagnostic; they are not host performance measurements.

### Complete required command

```sh
python3 -m unittest tests.test_jq1_a1_f2_borderline_competing_motions tests.test_jq1_a1_f4_chrome_clock_scroll tests.test_jq1_a1_flat_exact_alias_bypass tests.test_jq1_a1_micro_scroll_dy_neg4_flat_page tests.test_jq1_a1_page_jump_960px_overlap_floor tests.test_jq1_a1_single_pixel_clock_chrome_trim tests.test_v2x_gm_bands_hv tests.test_v2x_gm_bands_hv_adversarial tests.test_jq1_a1_changed_tile_600ppt_boundary tests.test_jq1_a1_bare_caret_abstention tests.test_jq1_a1_f2_equal_motions_under_exact_bypass tests.test_jq1_a1_joint_sad_cutoff_exactness tests.test_jq1_a1_flat_exact_tie_refusal tests.test_jq1_a1_repeat_thread_determinism_and_types tests.test_jq1_a1_gm_v2_dynamic_band_and_constellation_spec tests.test_jq1_a1_gm_constellation_voter_prototype tests.test_jq1_a4_oracle_digest_and_card_vectors
```

### Final host-follow-up VM output: zero failures

Exit status: **0**. VM elapsed test time: **66.178 seconds**. The command above is unchanged; the count is now 75 because nine regression methods were added within the two permitted existing pin files. All 66 original tests and all nine new methods passed, with zero failures, errors, skips, expected failures, or unexpected successes.

```text
...........................................................................
----------------------------------------------------------------------
Ran 75 tests in 66.178s

OK
REFERENCE_SYNTHETIC estimate_dynamic_band_v21 {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
REFERENCE_SYNTHETIC estimate_constellation {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
```

The immediately preceding complete command also exited 0: 74 tests in VM 63.028 seconds. The final run above includes the subsequently added sparse adjacent-tie regression. The two originally failing methods passed together after the estimator correction in VM 0.508 seconds; the final complete run verifies them again.

### Baseline VM output from the unchanged bound source

Exit status: 0. VM elapsed test time: 29.220 seconds.

```text
x...xxx.x.xx.x....................................................
----------------------------------------------------------------------
Ran 66 tests in 29.220s

OK (expected failures=8)
REFERENCE_SYNTHETIC estimate_dynamic_band_v21 {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
REFERENCE_SYNTHETIC estimate_constellation {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
```

### Historical VM output from initial published head c9ee25bbb935

Exit status: 1. VM elapsed test time: 65.705 seconds. This is the complete observed failure output; it is not reported as a passing gate.

```text
........F.............F...........................................
======================================================================
FAIL: test_estimate_global_motion_alias (tests.test_jq1_a1_flat_exact_alias_bypass.TestFlatExactAliasBypass.test_estimate_global_motion_alias)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/e1ad5c99781f/vision-engine/tests/test_jq1_a1_flat_exact_alias_bypass.py", line 33, in test_estimate_global_motion_alias
    self.assertIsNotNone(result)
AssertionError: unexpectedly None

======================================================================
FAIL: test_static_header_footer_with_scrolling_middle (tests.test_v2x_gm_bands_hv.TestV2XGMBandsHV.test_static_header_footer_with_scrolling_middle)
Test a frame with static header (50px) and footer (40px) bands and scrolling middle.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/e1ad5c99781f/vision-engine/tests/test_v2x_gm_bands_hv.py", line 127, in test_static_header_footer_with_scrolling_middle
    self.assertEqual(res[2], 0)
AssertionError: 17 != 0

----------------------------------------------------------------------
Ran 66 tests in 65.705s

FAILED (failures=2)
REFERENCE_SYNTHETIC estimate_dynamic_band_v21 {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
REFERENCE_SYNTHETIC estimate_constellation {'exact': 18, 'pairs': 21, 'silent': 3, 'static_relabels': 0, 'wrong_vectors': 0}
```

The `REFERENCE_SYNTHETIC` lines above belong to the independent test-local references. They are distinct from the direct production-plugin scorer runs below.

### Follow-up reproduction before the corrections

At the reported head, the two exact host methods were rerun without changing their assertions:

```sh
python3 -m unittest tests.test_v2x_gm_bands_hv.TestV2XGMBandsHV.test_static_header_footer_with_scrolling_middle tests.test_jq1_a1_flat_exact_alias_bypass.TestFlatExactAliasBypass.test_estimate_global_motion_alias
```

Exit status: 1. VM elapsed test time: 0.547 seconds. Complete observed output:

```text
FF
======================================================================
FAIL: test_static_header_footer_with_scrolling_middle (tests.test_v2x_gm_bands_hv.TestV2XGMBandsHV.test_static_header_footer_with_scrolling_middle)
Test a frame with static header (50px) and footer (40px) bands and scrolling middle.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/e1ad5c99781f/vision-engine/tests/test_v2x_gm_bands_hv.py", line 127, in test_static_header_footer_with_scrolling_middle
    self.assertEqual(res[2], 0)
AssertionError: 17 != 0

======================================================================
FAIL: test_estimate_global_motion_alias (tests.test_jq1_a1_flat_exact_alias_bypass.TestFlatExactAliasBypass.test_estimate_global_motion_alias)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/e1ad5c99781f/vision-engine/tests/test_jq1_a1_flat_exact_alias_bypass.py", line 33, in test_estimate_global_motion_alias
    self.assertIsNotNone(result)
AssertionError: unexpectedly None

----------------------------------------------------------------------
Ran 2 tests in 0.547s

FAILED (failures=2)
```

### Direct production adversarial scorer

Each call used `adv_gm.score(module, seed=0x5EED, include_1080p=True)` over the same unchanged 21 frame pairs. Both production scorer commands were rerun after the host corrections and exited 0:

```sh
python -m eval.v2x.adv_gm --variant eval.v2x.gm_bands_hv --seed 24301
python -m eval.v2x.adv_gm --variant eval.v2x.gm_constellation --seed 24301
```

| Implementation | Pairs | Exact | Silent | Wrong vectors | Static relabels |
|---|---:|---:|---:|---:|---:|
| Bound original `gm_bands_hv` | 21 | 14 | 7 | 0 | 0 |
| Corrected production `gm_bands_hv`, follow-up rerun | 21 | 18 | 3 | 0 | 0 |
| Production `gm_constellation` with shared corrections, follow-up rerun | 21 | 18 | 3 | 0 | 0 |

For each revised production plugin, all four flat-window drags, all three competing-motion refusals, all three clock scrolls, all four periodic cases and all four large scrolls were exact under the unchanged scorer. The three silent cases are its bare-caret vector-truth cases. The distributed-support policy refuses them; they were not relabeled as successes.

### Additional implementation checks

- Optimized bands verification matched the untouched reference on 20 prepared states, all 120 candidate evidence records and 120 runner-support recounts. Comparisons included exact scalar fields and every `weights`, `matched`, `valid` and `changed_info` array, with 112 positive-residual records and four irregular allowed masks.
- Constellation feature selection matched the reference on ten shape/mask combinations, with exact 256-byte signatures. Independent scalar summation checked all 480 internal patch edges.
- Duplicate feature correspondences could not add a second vote for the same destination tile and mode. Equal-vote mode counts 1, 32, 33 and 256 retained all cutoff ties; 257 triggered zero-only saturation refusal.
- Production constellation returned `(0,-960,0)` for the independent 1080-by-1920 page jump, `(0,-24,0)` for the 96-by-128 sparse texture, `(0,-4,0)` for the micro-scroll, and `None` for the unequal competing blocks.
- Its independent partial-edge pixel-consensus check passed. Read-only and strided inputs, eight concurrent/repeated calls, integer results/counters and preservation of both bands accounting contexts across normal calls and an invalid-radius exception passed.
- Both production sources passed the no-float-literal/no-true-division AST check.
- The untouched bounded-joint-SAD, cutoff-decision equality, 600-ppt, bare-caret, equal-motion, exact-tie, determinism, consensus and digest/mutant regressions all passed in the complete command.

### Independent checks of the follow-up corrections

The following additional RAM checks exercised both production modules, separately from the reference unittest process. Review found no functional defect in either certificate or their ordering within the shared decision path.

- **86 sparse and safety fixture checks passed**, followed by **two additional sparse adjacent-tie checks**. Per estimator, these covered six exact sparse scenes; one-byte corruption; an added stationary 32-by-32 texture; 16-by-16 and 22-by-22 localized patches at all 16 combinations of grid origins 48, 52, 56, and 60; a periodic exact alias; adjacent independent motions `(12,0)` and `(13,0)`; and unequal competing motions. Exact sparse variants included reversed/transposed original frames and `(seed, column, glyph width)` values `(0,254,128)`, `(22,263,112)`, and `(118,260,96)`.
- The compact sparse adjacent-tie scene uses a flat `(288,160)` canvas with luma-80 and luma-140 marks at columns 60 and 92 every three rows, then a one-row roll. At radius 2, vectors `(0,-2)` and `(0,1)` are both exact with changed weights 380 and 382. The first has boundary weight 570 and qualifies alone, but its exact competitor disables the sparse path; both public estimators return `None`. The final 75-test gate includes this scene as a new pin method.
- **22 viewport and counterexample public calls passed**, eleven per estimator. Original, reverse, transpose, and reverse-transpose RNG-4000 scenes returned zero at their signed axis vectors while retaining diagnostic decision score 17 and 230,400 compared viewport bytes. Corrupting an observable body byte, including the transposed case, retained 17. Changing a textured header byte retained 17. The width-256/300/320 clock scenes retained 14/11/12. A local eight-pixel drag on stationary random texture remained `None` before viewport scoring.
- A separate sparse helper measurement kept `S=0`, `N_dyn=1158`, `P=N_changed=384`, and recorded boundary weight 768 without changing the primary weights. It examined 2,470 valid raw bytes with helper `OPS=54,450`. Direct positive-residual, incomplete-primary-support, and adjacent-zero-competitor controls refused.
- An independent `(240,320)` exact viewport compared 54,080 bytes and counted helper `OPS=207,680`, exactly `2*76800+54080`. An observable one-byte corruption changed full-band SAD from 1,500,781 to 1,500,782; the public result changed from `(0,16,0)` to `(0,16,21)` while diagnostic decision score remained 21.
- **Eight repeated/threaded jobs** across four threads matched serial result, OPS, and complete OPS_DETAIL dictionaries exactly for the independent exact/corrupted viewport in both plugins. The caller's bands and constellation contexts were preserved, including the wrapper's shared diagnostics. Read-only and strided inputs were exercised; returned tuple and diagnostic values were nonnegative Python integers where applicable.
- Source review and the final AST check confirmed no float constants or true division in either production module. The original pin AST preservation and protected-file byte comparisons also passed.

### Operation accounting, including the bounded regression

The unchanged 120-by-160 RNG-11 roll-by-13 fixture returned `(0,13,0)` with:

```json
{"OPS":23976015,"candidate_hypotheses":102,"verified_candidates":103,"dense_sad_calls":9,"dense_sad_pixels":46426,"packed_informative_comparisons":753625,"runner_candidates":100,"runner_comparisons":650437}
```

`verified_candidates` includes the primary's pixel-mask rebuild. Every retained candidate received exact evidence; every distinct eligible nonzero runner remained available to the veto. Nine is a bound on the dense rectangle SAD kernel, not on all v2.1 verification work. Additional informative residuals use fully counted packed integer reductions. `OPS_DETAIL` exposes that extra work.

Production rational ranking requests exact `cutoff=None` values. The existing normal/forced-full equality test therefore shows identical decisions and non-increasing, potentially equal, OPS; it does not establish a speedup. Separately, direct `_joint_sad` evaluation preserved a real early exit: full SAD 5,222,400 with OPS 40,960 versus a strict lower bound of 1,305,600 with OPS 10,240 at cutoff 100.

## Limitations

- **The requested VM regression gate is green; host execution and orchestrator acceptance remain separate.** The original reported failures are fixed without changing either assertion. A collection PR and READY_FOR_COLLECTION signal do not certify external acceptance.
- The exact sparse certificate explicitly extends the literal absolute changed-weight qualification at spec line 380. The fixed-chrome certificate explicitly refines the public score domain at spec line 264 while preserving full-band decision evidence. The design note documents both differences; final-decision parity with the unchanged literal reference is not claimed for these compatibility cases.
- Proposal budgets establish uniqueness only among retained hypotheses. They are deterministic bounds, not proof of exhaustive displacement coverage.
- The old dense-kernel regression does not establish a total v2.1 work or host latency bound. No host performance target was measured.
- Exact luma signatures and exact tile matching remain conservative under capture resampling, fades, antialiasing changes, occlusion, rotation and scale change.
- The new production modules share one verifier; their agreement is not independent evidence of live accuracy.
- The task-local reference returns `None` for identical textured inputs; the explicit current task requires preserving production `(0,0,0)`. Both production plugins preserve that special case.
- Production-plugin validation ran separately from the prescribed reference unittest process because its unchanged integer-source test asserts that no `gm_constellation` module is loaded in `sys.modules`.
- The Rust crate, `gm_v2_oracle.py`, all future consumer test files and their decorators remain unchanged. Their owners must handle native conformance and consumer activation.
- Remote delivery continues on the authorized existing task branch through per-file update operations and branch readback, in the single existing PR #228. This report does not self-certify acceptance.

## ABSENT

- Host live corpus, 24-episode replay manifest and measured 21-of-24 recovery result: **ABSENT / UNVERIFIED**.
- Rust v2.1 implementation changes, repository Rust conformance execution and native parity result: **ABSENT / UNVERIFIED**, outside this worker's write scope.
- Results from `fx2-f5-j1-gm-bands-hv-flat-and-micro-scroll`, `fx2-f5-j2-gm-chrome-clock-and-competing-motions`, `fx2-f5-j3-gm-constellation-voter-adversarial`, `fx2-f5-j5-gm-v2-differential-fuzz` and `fx2-f5-rust-vqa-k-gm-v2-conformance`: **ABSENT / UNVERIFIED** in this task.
- Orchestrator acceptance: **ABSENT**. The orchestrator makes that decision after collection.

