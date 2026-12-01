# F6 eval implementation — collection report

## Source evidence

**Implementation prepared for collection; the complete VM gate is blocked by an unavailable binary repository dependency.** `BLOCKED: REPOSITORY_ACCESS` applies to retrieval of `eval/results/gui_synth/v1_baseline.json.gz` through this connector, not to the 36 bound source files, all of which were read successfully. The required command ran and exited 1; this report does not certify acceptance.

- Repository: `oguirado/vision-engine`.
- Requested ref: `bridge/integration`.
- Observed commit, resolved before reads and rechecked afterward: `f4cf3965493a052afbb7b704f94e531c98b84d30`.
- Writer branch: `bridge/fx2-f6-s2-flicker-veto-and-fl-v3/a1`; target: `bridge/integration`.
- Task: `fx2-f6-s2-flicker-veto-and-fl-v3`, attempt `a1`, worker `chatgpt-f`, lease `lease-5677e98425806dc7`.
- Prompt binding: `PROMPT-ID fx2-f6-s2-flicker-veto-and-fl-v3 a1 6eb54f6bf22daf55`.

The attachment was read from its provided local path. The task card and metadata were then read first through `github_fetch_file` with explicit ref `bridge/integration`. All bound files below were read at that same explicit ref with base64 output; decoded bytes were verified against each returned Git blob SHA before use. SHA-256 answers and exact lines were computed from immutable baseline copies, not from the edited files. Source retrieval used the GitHub connector. Offline tests used the VM Python runtime, stdlib and installed NumPy.

The task card records the older dispatch commit `38672a73f5d2821a3972605b776a45398d61fe5f`. The user instruction to resolve the live named ref governs; the observed commit above is the source binding. Older commits and measurements in historical specifications were treated as data, not as current evidence. No other instruction conflict was identified.

### Bound files actually read

- `visioncore/change.py`
- `visioncore/desc.py`
- `eval/v2eval/chain.py`
- `eval/v2eval/postpass.py`
- `eval/v2eval/false_flicker_probe.py`
- `eval/v2x/fl_blinkprior.py`
- `eval/v2x/README.md`
- `eval/v2eval/plugins.py`
- `visioncore/pipeline.py`
- `docs/spec/jq1_a2_s2_flicker_veto.md`
- `docs/spec/FLICKER_MOTION_DISCRIMINANT.md`
- `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`
- `tests/test_jq1_a2_canvas_chroma_cancellation_flicker.py`
- `tests/test_jq1_a2_chain_claim_only_veto_gap.py`
- `tests/test_jq1_a2_false_flicker_probe_buckets.py`
- `tests/test_jq1_a2_lazy_xh64_history_provenance.py`
- `tests/test_jq1_a2_s2_publication_starvation.py`
- `tests/test_change.py`
- `tests/test_change_cf2.py`
- `tests/test_change_fix.py`
- `tests/test_change_g1.py`
- `tests/test_change_tiles_props.py`
- `tests/test_desc.py`
- `tests/test_desc_classes.py`
- `tests/test_e1_change_conformance.py`
- `tests/test_e1_change_pipeline.py`
- `tests/test_e1_desc_equiv.py`
- `tests/test_v2eval_chain.py`
- `tests/test_false_flicker_probe.py`
- `tests/test_v2x_fl_blinkprior.py`
- `tests/test_jq1_a2_fl_blinkprior_boundaries.py`
- `tests/test_jq1_a2_fl_v3_adversarial_scenes.py`
- `tests/test_jq1_a2_global_vector_range_alias.py`
- `tests/test_jq1_a2_s2_flicker_veto.py`
- `tests/test_jq1_a2_s2_island_and_resid_units.py`
- `tests/test_jq1_a2_s2_mexp_and_withdrawal.py`

### Read-only support dependencies

These Python sources, preregistration metadata and golden JSON expectations were also fetched at explicit ref `bridge/integration`; no support source was edited or committed. Golden files here are JSON metadata, not frame files.

- `eval/gui_synth/PREREG.json`
- `eval/gui_synth/font.py`
- `eval/gui_synth/gen.py`
- `eval/gui_synth/labels.py`
- `eval/gui_synth/prereg.py`
- `eval/gui_synth/raster.py`
- `eval/gui_synth/rng.py`
- `eval/gui_synth/scenes.py`
- `eval/gui_synth/score.py`
- `eval/gui_synth/splits.py`
- `eval/honesty/metrics.py`
- `eval/v2eval/baseline.py`
- `eval/v2eval/exploration.py`
- `eval/v2eval/native.py`
- `eval/v2eval/run.py`
- `eval/v2proto_flicker.py`
- `eval/v2proto_global_motion.py`
- `eval/v2proto_subtile.py`
- `tests/golden/clean_static/expect/classes.json`
- `tests/golden/clean_static/expect/synth.json`
- `tests/golden/flicker/expect/classes.json`
- `tests/golden/flicker/expect/synth.json`
- `tests/golden/frozen_subregion/expect/classes.json`
- `tests/golden/frozen_subregion/expect/synth.json`
- `tests/golden/gpu_jitter/expect/classes.json`
- `tests/golden/gpu_jitter/expect/synth.json`
- `tests/golden/scroll/expect/classes.json`
- `tests/golden/scroll/expect/synth.json`
- `tests/golden/slow_drift/expect/classes.json`
- `tests/golden/slow_drift/expect/synth.json`
- `tests/golden/small_overlap/expect/classes.json`
- `tests/golden/small_overlap/expect/synth.json`
- `tests/test_pyramid.py`
- `tests/test_v2eval/bad_variants.py`
- `tests/test_v2eval/toy_variants.py`
- `vadapt/synth/synthetic.py`
- `visioncore/__init__.py`
- `visioncore/canon.py`
- `visioncore/decode.py`
- `visioncore/errors.py`
- `visioncore/frame.py`
- `visioncore/gop.py`
- `visioncore/grid.py`
- `visioncore/ids.py`
- `visioncore/layout.py`
- `visioncore/parallel.py`
- `visioncore/params.py`
- `visioncore/pyramid.py`
- `visioncore/regions.py`

The compressed baseline fixture was resolved at the named ref to Git blob `d7b22d044a10fc03f7d196fb17152bef3f6acfaa`, size 3397684 bytes. `github_fetch_file(encoding="base64")` returned an empty content field. The supported blob/text readers then returned these exact errors:

```text
HTTPError: 400: GitHub Fetch only accepts UTF-8 text. (Response: None)
UnicodeDecodeError: 'utf-8' codec can't decode byte 0x8b in position 1: invalid start byte
```

No fixture bytes were fabricated, no replacement fixture was generated, and no unowned test was changed to bypass that dependency.

## Evidence answers

All answers refer to original source bytes at the observed `bridge/integration` commit. Leading spaces in the quoted lines are significant.

| Request | Source | SHA-256 |
|---|---|---|
| E0 | `visioncore/change.py` | `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec` |
| E1 | `visioncore/desc.py` | `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88` |
| E2 | `eval/v2eval/chain.py` | `d836d52c117b7700bfe0e10a2f3259e5a5c093815df25d494a511174941c891c` |
| E3 | `eval/v2eval/postpass.py` | `448e05cb5f8f2885453db05285f19bee076ed5ecfe83c1642807a63657601ec3` |
| E4 | `eval/v2eval/false_flicker_probe.py` | `7db98742bd38972e1a6fa3955019a529746c514a75ffe7fefe96b23671263094` |

### E5: `visioncore/change.py`, line 345

```text
    flicker = active & (r2 <= t_exit) & (r1 > t_enter)
```

### E6: `visioncore/change.py`, line 378

```text
        cand_base = active & ~flicker
```

### E7: `visioncore/desc.py`, line 113

```text
def fill_xh64(out, padded, grid, prev_xh64=None, hash_all=False):  # @anchor:vc.s1.fill_xh64
```

### E8: `eval/v2eval/chain.py`, line 139

```text
                if order == "gm_then_fl":
```

### E9: `eval/v2eval/false_flicker_probe.py`, line 78

```text
            flicker_indices = np.flatnonzero(cls_array == C_FLICKER)
```

## Changes

| Path | Change and purpose |
|---|---|
| `.wavemind/bridge/outbox/chatgpt/fx2-f6-s2-flicker-veto-and-fl-v3/a1/report.md` | This source/evidence/change/test/limitation report, including observed failures. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f6-s2-flicker-veto-and-fl-v3/a1/result.json` | Exact one-line bridge-result-v1 identifiers, nonce/source binding, ten evidence answers, and all nine artifact paths with null sha256 fields. |
| `docs/spec/fx2_f6_fl_v3_veto_note.md` | Implementation contract, exact unapplied core diffs, source-matching/syntax checks, deferred pin inventory, observed VM limits and separate host acceptance. |
| `eval/v2eval/chain.py` | Capture actual worker claim masks, retain baseline-equal genuine claims, compose the named first-wins orders, enable fresh evidence automatically for fl_v3, and disclose uncounted parent adapter work with null affected opcode totals. |
| `eval/v2eval/false_flicker_probe.py` | Exclude truth FLICKER in the common selection before records or any per-kind/summary false-positive aggregate. |
| `eval/v2eval/postpass.py` | Explicit baseline-only flicker_veto before positive claims; eager owned RGB/descriptor/luma history; gap/reset handling; invalid-mask validation before state advancement; opt-in production tracker and GM > subtile > FL priority while retaining default legacy overlays. |
| `eval/v2x/fl_v3.py` | Production P1 exact-return preservation, strengthened P2 and exposed-window F6 veto with explicit provenance and stable reason codes; reuses the existing blinkprior tracker and live operation counter. |
| `tests/test_jq1_a2_chain_claim_only_veto_gap.py` | Promote only the desired explicit-veto defect pin, retain legacy characterization, and add production integration, provenance, immutable-buffer, reset, priority and real-claim regressions. |
| `tests/test_jq1_a2_false_flicker_probe_buckets.py` | Promote only the overcount defect pin and correct its obsolete true-FLICKER characterization; assert exclusion in every existing aggregate and records. |

Only the seven owned implementation/test/note paths above changed, plus the two outbox deliverables. `visioncore/change.py`, `visioncore/desc.py`, and all three deferred native pin files remain byte-identical to the fetched source. There are no changes to other repository paths. No inbox, protocol, state, protection, merge, delete, rename or symlink action was performed. One per-file commit on the named branch is used for each deliverable. The collection PR does not certify acceptance.

### Composition and compatibility decisions

Tracker abstention is not a veto. An explicit Boolean mask demotes only original baseline FLICKER to CHANGED, before positive claims. Genuine later tracker claims can reassert FLICKER; the chain retains actual masks from the worker protocol instead of reconstructing them from changed classes. `gm_then_fl` gives GM first priority; `fl_then_gm` retains FL-first semantics. Opt-in production PostPass uses GM > subtile > FL; default PostPass preserves its prior last-overlay behavior, including when only an explicit veto is passed.

The production adapter hashes current RGB before retaining owned snapshots, independently of S2 emitted hashes. It does not repair ClassState or the native lazy path. It freezes buffers, retains two prior descriptor/luma snapshots, resets on frame gaps, and accepts an explicit reset for a new stream. It evaluates P2 without asserting GM, then adds only separately verified F6 bits from an internal canonical proposal. Explicit inconsistent-GM calls to the pure helper still abstain.

### Exactly two promoted pins

- `tests.test_jq1_a2_chain_claim_only_veto_gap.TestJQ1A2ChainClaimOnlyVetoGap.test_def_a2_01_desired_veto_contract` now passes through the real explicit-veto composition API. Its fixture now supplies independent rejection evidence; a separate retained characterization proves that missing positive claims alone preserve the baseline.
- `tests.test_jq1_a2_false_flicker_probe_buckets.TestFalseFlickerProbeBuckets.test_true_positive_flicker_overcount_defect` now passes and checks records plus all existing per-kind and summary aggregates. The old fixture expecting true FLICKER in a false-positive population was corrected.

### Deferred expected failures — retained, not repaired

| Defect | Exact remaining expected-failure pin |
|---|---|
| DEF-A2-03 | `tests.test_jq1_a2_canvas_chroma_cancellation_flicker.TestCanvasChromaCancellationFlicker.test_def_a2_03_canvas_flicker_regression` |
| DEF-A2-04 | `tests.test_jq1_a2_lazy_xh64_history_provenance.TestLazyXh64HistoryProvenance.test_def_a2_04_lazy_xh64_history_provenance_contract` |
| DEF-A2-02 | `tests.test_jq1_a2_s2_publication_starvation.TestS2PublicationStarvation.test_desired_publication_and_flicker_resolution` |

The note contains exact proposed unified diffs for the two native files. All five change.py hunks and three desc.py hunks match the fetched bytes when applied only to in-memory copies; the resulting source compiles. No native file was modified or behaviorally certified. These pins and the later Jules publication/provenance contracts stay pending until the host applies and verifies those proposals.

## Test output observed

### Required explicit gate — final run, exit 1

The following command was executed verbatim in the VM repository root, with stdout/stderr captured. No whole-repository discovery was run. All frame fixtures constructed by the exercised tests stayed in RAM. Durations below are VM diagnostic timings.

```sh
python3 -m unittest tests.test_jq1_a2_canvas_chroma_cancellation_flicker tests.test_jq1_a2_chain_claim_only_veto_gap tests.test_jq1_a2_false_flicker_probe_buckets tests.test_jq1_a2_lazy_xh64_history_provenance tests.test_jq1_a2_s2_publication_starvation tests.test_change tests.test_change_cf2 tests.test_change_fix tests.test_change_g1 tests.test_change_tiles_props tests.test_desc tests.test_desc_classes tests.test_e1_change_conformance tests.test_e1_change_pipeline tests.test_e1_desc_equiv tests.test_v2eval_chain tests.test_false_flicker_probe tests.test_v2x_fl_blinkprior tests.test_jq1_a2_fl_blinkprior_boundaries tests.test_jq1_a2_fl_v3_adversarial_scenes tests.test_jq1_a2_global_vector_range_alias tests.test_jq1_a2_s2_flicker_veto tests.test_jq1_a2_s2_island_and_resid_units tests.test_jq1_a2_s2_mexp_and_withdrawal
```

```text
.x..............x....x....................................................................................................s......EE...................................................
======================================================================
ERROR: test_bucket_logic_and_determinism (tests.test_false_flicker_probe.TestFalseFlickerProbe.test_bucket_logic_and_determinism)
Test bucket classification logic using a monkeypatched analyze_fn.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/vision-engine/tests/test_false_flicker_probe.py", line 26, in test_bucket_logic_and_determinism
    dev = load_dev()
          ^^^^^^^^^^
  File "/workspace/scratch/bae413ad850c/vision-engine/eval/v2eval/baseline.py", line 12, in load_dev
    with gzip.open(path, "rt", encoding="utf-8") as source:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 65, in open
    binary_file = GzipFile(filename, gz_mode, compresslevel)
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 201, in __init__
    fileobj = self.myfileobj = builtins.open(filename, mode or 'rb')
                               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/bae413ad850c/vision-engine/eval/results/gui_synth/v1_baseline.json.gz'

======================================================================
ERROR: test_smoke_real_pipeline_schema (tests.test_false_flicker_probe.TestFalseFlickerProbe.test_smoke_real_pipeline_schema)
Smoke test running the real pipeline on the smallest DEV scene.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/vision-engine/tests/test_false_flicker_probe.py", line 88, in test_smoke_real_pipeline_schema
    dev = load_dev()
          ^^^^^^^^^^
  File "/workspace/scratch/bae413ad850c/vision-engine/eval/v2eval/baseline.py", line 12, in load_dev
    with gzip.open(path, "rt", encoding="utf-8") as source:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 65, in open
    binary_file = GzipFile(filename, gz_mode, compresslevel)
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 201, in __init__
    fileobj = self.myfileobj = builtins.open(filename, mode or 'rb')
                               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/bae413ad850c/vision-engine/eval/results/gui_synth/v1_baseline.json.gz'

----------------------------------------------------------------------
Ran 182 tests in 7.992s

FAILED (errors=2, skipped=1, expected failures=3)
```

The final run attempted 182 tests: 176 normal passes, 2 dependency errors, 1 existing optional performance-log skip, and the 3 explicitly retained expected failures above. There were no assertion failures or unexpected successes. The existing skip is `tests.test_e1_desc_equiv.DescEquivTest.test_perf_log` (`VQA_PERF_LOG=1 to log`). It was not added or substituted for a failing assertion. The two dependency errors are `TestFalseFlickerProbe.test_bucket_logic_and_determinism` and `TestFalseFlickerProbe.test_smoke_real_pipeline_schema`; both need the original compressed fixture.

### Focused integration and owned probe regressions

```sh
python3 -m unittest tests.test_jq1_a2_chain_claim_only_veto_gap tests.test_v2eval_chain
```

```text
Ran 14 tests in 1.611s

OK
```

This is the final agent-observed VM integration run. It includes actual process-adapter execution: a 12-frame 160x96 canvas fixture had 5 baseline FLICKER false positives and 0 under both FL v3 and gm_then_fl. This is synthetic fixture evidence, not host corpus performance. An earlier 13-test integration run passed in VM 0.985 seconds before adding the final regression.

```sh
python3 -m unittest tests.test_jq1_a2_false_flicker_probe_buckets
```

```text
Ran 3 tests in 0.002s

OK
```

### Supplementary direct production validation

The required historical S2 reference tests contain a test-local helper, while the historical tracker tests import fl_blinkprior. An explicit supplementary runner rebound those existing test globals in memory to production fl_v3 so the implementation, not merely the reference, was exercised. No unowned test file was edited. Actual command: `python3 /workspace/scratch/bae413ad850c/validate_fl_v3.py`, with captured output below.

```text
VM production validation: rebind the existing explicit S2 and tracker suites
to eval.v2x.fl_v3 in memory; no unowned tests are edited.
test_absent_history_and_unattested_arrays_abstain (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_absent_history_and_unattested_arrays_abstain) ... ok
test_all_caret_tracker_emissions_survive_arbitration (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_all_caret_tracker_emissions_survive_arbitration) ... ok
test_all_integer_luma_dtypes_match_without_mutation (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_all_integer_luma_dtypes_match_without_mutation) ... ok
test_apply_claims_order_proof_with_overlap (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_apply_claims_order_proof_with_overlap) ... ok
test_canvas_baseline_distinct_hashes_and_exact_counts (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_canvas_baseline_distinct_hashes_and_exact_counts) ... ok
test_current_contract_rejects_bad_types_and_float_thresholds (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_current_contract_rejects_bad_types_and_float_thresholds) ... ok
test_defaults_and_real_dtype (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_defaults_and_real_dtype) ... ok
test_exact_aba_remains_flicker (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_exact_aba_remains_flicker) ... ok
test_f6_independent_of_p2_and_requires_inward_support (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_f6_independent_of_p2_and_requires_inward_support) ... ok
test_hash_inequality_alone_does_not_authorize_veto (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_hash_inequality_alone_does_not_authorize_veto) ... ok
test_history_gaps_grid_mismatch_and_per_tile_invalidity (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_history_gaps_grid_mismatch_and_per_tile_invalidity) ... ok
test_inconsistent_gm_abstains_even_when_p2_would_fire (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_inconsistent_gm_abstains_even_when_p2_would_fire) ... ok
test_lazy_classstate_and_stale_jitter_hash_defect_witness (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_lazy_classstate_and_stale_jitter_hash_defect_witness) ... ok
test_missing_and_malformed_luma (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_missing_and_malformed_luma) ... ok
test_no_mutation_readonly_views_and_repeatability (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_no_mutation_readonly_views_and_repeatability) ... ok
test_padded_tiles_abstain (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_padded_tiles_abstain) ... ok
test_partial_windows_have_real_counts_and_no_wrapping (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_partial_windows_have_real_counts_and_no_wrapping) ... ok
test_placeholder_zero_and_nonzero_hashes_need_validity (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_placeholder_zero_and_nonzero_hashes_need_validity) ... ok
test_real_partial_window_below_half_abstains (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_real_partial_window_below_half_abstains) ... ok
test_scroll_baseline_defect_and_f6_preconditions (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_scroll_baseline_defect_and_f6_preconditions) ... ok
test_scroll_exact_counts_and_protected_returns (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_scroll_exact_counts_and_protected_returns) ... ok
test_selection_mask_never_changes_other_classes_or_words_equal (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_selection_mask_never_changes_other_classes_or_words_equal) ... ok
test_specification_exists_and_is_nonempty (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_specification_exists_and_is_nonempty) ... ok
test_too_few_trusted_gm_supporters_abstain (tests.test_jq1_a2_s2_flicker_veto.S2VetoReferenceTests.test_too_few_trusted_gm_supporters_abstain) ... ok
test_asymmetric_duty_cycle_rejection (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_asymmetric_duty_cycle_rejection)
Asymmetric duty cycle (difference in run lengths > 1) is rejected. ... ok
test_blink_half_periods_7_8_15_30_60_exact_emission_frames (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_blink_half_periods_7_8_15_30_60_exact_emission_frames)
Blink half-periods 7, 8, 15, 30, and 60 over 120 frames emit state 4 ONLY on toggle frames after 2 complete runs. ... ok
test_held_phases_never_emitted (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_held_phases_never_emitted)
Held frames where tile hash did not change are NEVER emitted as C_FLICKER. ... ok
test_invalid_inputs_raise_value_error (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_invalid_inputs_raise_value_error)
Invalid tracker parameters or hashes raise ValueError matching prototype. ... ok
test_max_half_boundaries_1_and_64 (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_max_half_boundaries_1_and_64)
Half-period boundaries max_half=1 and max_half=64 are correctly handled. ... ok
test_ops_increases_and_resets (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_ops_increases_and_resets)
OPS increases on tracker updates and resets to zero with reset_ops(). ... ok
test_plus_minus_one_frame_jitter (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_plus_minus_one_frame_jitter)
Tolerates +/-1 frame half-period jitter and emits only on toggle frames. ... ok
test_scrolling_sequence_of_distinct_hashes (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_scrolling_sequence_of_distinct_hashes)
Scrolling sequence of distinct hashes is never classified as FLICKER. ... ok
test_slow_fade_of_40_distinct_hashes (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_slow_fade_of_40_distinct_hashes)
Slow fade producing a new hash every few frames is never classified as FLICKER. ... ok
test_third_state_breaks_cycle (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_third_state_breaks_cycle)
A third state breaking the cycle immediately resets tracking. ... ok
test_toggle_twice_then_static (tests.test_v2x_fl_blinkprior.TestFlickerTrackerBlinkPrior.test_toggle_twice_then_static)
A tile that toggles twice and then stays static never emits FLICKER. ... ok
test_held_run_continuation_and_overmax_reset (tests.test_jq1_a2_fl_blinkprior_boundaries.TestFLBlinkpriorBoundaries.test_held_run_continuation_and_overmax_reset)
Test continuation at length 9 vs overmax reset at length 10 and 3-toggle reentry. ... ok
test_min_half_boundary_contrast (tests.test_jq1_a2_fl_blinkprior_boundaries.TestFLBlinkpriorBoundaries.test_min_half_boundary_contrast)
max_half=6 (min_half=1) emits FLICKER on 3rd toggle at frame 18; max_half=7 (min_half=7) rejects run lengths 6. ... ok
test_symmetry_diff_boundary (tests.test_jq1_a2_fl_blinkprior_boundaries.TestFLBlinkpriorBoundaries.test_symmetry_diff_boundary)
Alternating lengths 14 and 16 (diff 2) declare FLICKER; lengths 14 and 17 (diff 3) reject. ... ok
test_scene_s1_horizontal_translation (tests.test_jq1_a2_fl_v3_adversarial_scenes.TestFLV3AdversarialScenes.test_scene_s1_horizontal_translation)
Scene S1: 64x64 vertical period-2 stripe image translated left 1px per frame for 10 frames. ... ok
test_scene_s2_canvas_redraws (tests.test_jq1_a2_fl_v3_adversarial_scenes.TestFLV3AdversarialScenes.test_scene_s2_canvas_redraws)
Scene S2: ten 16x16 canvas-style RGB redraws with integer noise and fixed seeds 1000..1009. ... ok
test_scene_s3_genuine_blinking_and_unsafe_lag_two_filter (tests.test_jq1_a2_fl_v3_adversarial_scenes.TestFLV3AdversarialScenes.test_scene_s3_genuine_blinking_and_unsafe_lag_two_filter)
Scene S3: 32 frames (0..31) alternating held runs of 8 (A zeros, B with 2x8 bar of RGB 250). ... ok

----------------------------------------------------------------------
Ran 41 tests in 0.751s

OK
```

The tracker-only preliminary run also passed 14 tests in VM 0.057 seconds. The production export reuses the established timing/reset implementation; helper and integration behavior are checked separately. Equivalent replay from the repository root:

```python
"""Explicit VM production-path validation; no repository test files changed."""
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

from eval.v2x import fl_v3
from tests import test_jq1_a2_s2_flicker_veto as s2
from tests import test_v2x_fl_blinkprior as tracker
from tests import test_jq1_a2_fl_blinkprior_boundaries as boundaries
from tests import test_jq1_a2_fl_v3_adversarial_scenes as adversarial

print('VM production validation: rebind the existing explicit S2 and tracker suites')
print('to eval.v2x.fl_v3 in memory; no unowned tests are edited.', flush=True)
with ExitStack() as stack:
    stack.enter_context(patch.object(s2, 'veto_flicker', fl_v3.veto_flicker))
    stack.enter_context(patch.object(s2, '_window_sads', fl_v3._window_sads))
    stack.enter_context(patch.object(s2, 'FlickerTracker', fl_v3.FlickerTracker))
    stack.enter_context(patch.object(tracker, 'fl_blinkprior', fl_v3))
    for module in (tracker, boundaries, adversarial):
        stack.enter_context(patch.object(module, 'FlickerTracker', fl_v3.FlickerTracker))
        if hasattr(module, 'reset_ops'):
            stack.enter_context(patch.object(module, 'reset_ops', fl_v3.reset_ops))
    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromModule(module)
        for module in (s2, tracker, boundaries, adversarial)
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
```

### Earlier setup failures retained

The first baseline gate ran before all read-only support fixtures had been fetched. Its missing golden JSON metadata and missing toy variant module caused one error and one assertion failure respectively; those dependencies were then fetched, and a focused baseline dependency check passed 11 tests in VM 1.653 seconds. The compressed baseline errors remain unresolved. Full initial gate output:

```text
.x..x..x.x....x..............................................................................E.....................s..F...EE...................................................
======================================================================
ERROR: test_golden_descs_and_histograms (tests.test_desc_classes.TestGoldenFiles.test_golden_descs_and_histograms)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/base/tests/test_desc_classes.py", line 63, in test_golden_descs_and_histograms
    seed = canon.loads((exp / "synth.json").read_text())["seed"]
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/pathlib.py", line 1027, in read_text
    with self.open(mode='r', encoding=encoding, errors=errors) as f:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/pathlib.py", line 1013, in open
    return io.open(self, mode, buffering, encoding, errors, newline)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/bae413ad850c/base/tests/golden/clean_static/expect/synth.json'

======================================================================
ERROR: test_bucket_logic_and_determinism (tests.test_false_flicker_probe.TestFalseFlickerProbe.test_bucket_logic_and_determinism)
Test bucket classification logic using a monkeypatched analyze_fn.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/base/tests/test_false_flicker_probe.py", line 26, in test_bucket_logic_and_determinism
    dev = load_dev()
          ^^^^^^^^^^
  File "/workspace/scratch/bae413ad850c/base/eval/v2eval/baseline.py", line 12, in load_dev
    with gzip.open(path, "rt", encoding="utf-8") as source:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 65, in open
    binary_file = GzipFile(filename, gz_mode, compresslevel)
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 201, in __init__
    fileobj = self.myfileobj = builtins.open(filename, mode or 'rb')
                               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/bae413ad850c/base/eval/results/gui_synth/v1_baseline.json.gz'

======================================================================
ERROR: test_smoke_real_pipeline_schema (tests.test_false_flicker_probe.TestFalseFlickerProbe.test_smoke_real_pipeline_schema)
Smoke test running the real pipeline on the smallest DEV scene.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/base/tests/test_false_flicker_probe.py", line 88, in test_smoke_real_pipeline_schema
    dev = load_dev()
          ^^^^^^^^^^
  File "/workspace/scratch/bae413ad850c/base/eval/v2eval/baseline.py", line 12, in load_dev
    with gzip.open(path, "rt", encoding="utf-8") as source:
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 65, in open
    binary_file = GzipFile(filename, gz_mode, compresslevel)
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/gzip.py", line 201, in __init__
    fileobj = self.myfileobj = builtins.open(filename, mode or 'rb')
                               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
FileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/bae413ad850c/base/eval/results/gui_synth/v1_baseline.json.gz'

======================================================================
FAIL: test_determinism_and_flicker_false_positives (tests.test_v2eval_chain.TestV2EvalChain.test_determinism_and_flicker_false_positives)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/base/tests/test_v2eval_chain.py", line 74, in test_determinism_and_flicker_false_positives
    self.assertIsNotNone(metrics_fl)
AssertionError: unexpectedly None

----------------------------------------------------------------------
Ran 175 tests in 8.594s

FAILED (failures=1, errors=3, skipped=1, expected failures=5)
```

The initial owned integration run observed `Ran 13 tests in 1.117s` (VM), `FAILED (failures=1)`, with `metrics_fl unexpectedly None` before the toy variant dependency was fetched. This was a setup failure; the final integration run above passed. The initial direct-production runner also stopped on a missing GUI font module; that source was fetched without modification. Its captured output is retained here:

```text
Traceback (most recent call last):
  File "/workspace/scratch/bae413ad850c/validate_fl_v3.py", line 12, in <module>
    from tests import test_jq1_a2_s2_flicker_veto as s2
  File "/workspace/scratch/bae413ad850c/vision-engine/tests/test_jq1_a2_s2_flicker_veto.py", line 16, in <module>
    from eval.gui_synth import raster, scenes
  File "/workspace/scratch/bae413ad850c/vision-engine/eval/gui_synth/raster.py", line 4, in <module>
    from .font import draw
ModuleNotFoundError: No module named 'eval.gui_synth.font'
```

A first documentation-generation attempt stopped at an exact source-text assertion before writing any file; correcting the quoted source match allowed generation and independent hunk/compile verification. The code review also found and fixed invalid explicit masks advancing evidence before rejection; the regression now verifies neither tracker nor veto history advances on that error.

## Limitations

- The complete required gate is not green: two tests cannot obtain the original compressed repository fixture through the available connector. Rerun the exact gate with that dependency present.
- Native DEF-A2-02 publication, DEF-A2-03 exact content return and DEF-A2-04 true content-history provenance are proposed only. Their decorators and later Jules contracts remain pending host integration.
- The eager evidence adapter runs in the parent process, outside the existing worker opcode instrumentation and worker deadline. Enabled FL/combined rows therefore report null opcode totals and an explicit scope limitation. Host latency and memory acceptance were not measured.
- Proposed native eager hashing can duplicate work and can change semantic-blink recall on noisy/background-changing tiles. Matching hunks and syntax compilation do not establish native behavior or performance.
- P1 can retain periodic-scroll aliases; P2 can reject semantic blink over changing background; F6 needs trusted history and sufficient motion evidence. Rates are unmeasured.
- The bound specification states host targets of at least 4225 removals from 5281 residual tile-frames, canvas residual at most 100, and preservation of the identities of the previously correct 81/90 caret detections. These are inherited targets, not observations from this patch.
- No service, browser, GPU, display, frame-file generation, or whole-repository discovery was used for tests.

## ABSENT

- Exact bytes of `eval/results/gui_synth/v1_baseline.json.gz`; only its source-ref-bound Git blob identity and size were readable.
- Passing results for the two tests that require that fixture, and therefore a passing complete explicit gate.
- Host corpus manifest, original scene/frame/tile detection identities, host performance and host acceptance results.
- Applied or verified native repair and activation of later Jules publication/provenance contracts.
- No required E0-E9 source answer is absent; all ten were computed from the fetched bound files.

Collection readiness is not acceptance.
