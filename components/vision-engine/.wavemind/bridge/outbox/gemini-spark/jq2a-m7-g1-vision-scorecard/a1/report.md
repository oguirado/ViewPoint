# Task Report: jq2a-m7-g1-vision-scorecard / a1

## Source evidence
- Repository: `oguirado/vision-engine`
- Requested ref: `bridge/integration`
- Observed head commit at ref `bridge/integration`: `e7bc08675995c29a68ef8b5e05eb893cf534a057` (dispatch commit `44d023cdb4960e13254dfb0eb9beea4b64993d9c`, task `observed_source_commit` `16b79dd517676eb4a9b979ce5ddfc52958b78c6a`)
- Prompt nonce: `PROMPT-ID jq2a-m7-g1-vision-scorecard a1 4cba879b64f4c518`
- Task and bound source files read at ref `bridge/integration` via GitHub MCP:
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m7-g1-vision-scorecard/a1/task.md` (blob SHA-1 `4afb7220d9bbaee9832680c6a462e6057e2d6766`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m7-g1-vision-scorecard/a1/task.json` (blob SHA-1 `50df3610946e75f9555a6f9765f1ff42f013df20`)
  - `eval/v2eval/run.py` (blob SHA-1 `e0a426c835051957719eef5cf2ee521ca2d6cad6`, SHA-256 `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d`)
  - `eval/v2eval/chain.py` (blob SHA-1 `e9fc732bd5149d60bb937157ae1e624057f41708`, SHA-256 `a87420864c97d8144a165cb6eb04dc69a7df5c3bb6b66ff7a5ee0f6e33ef5bf9`)
  - `eval/v2eval/diagnostic.py` (blob SHA-1 `e867407090c24d5a3742f70c2753b55d8bc76371`, SHA-256 `ca2f1a150120cd7373ac6b36e48353e97d567b1e70afdc7cff27231d8506b3b6`)
  - `eval/v2eval/postpass.py` (blob SHA-1 `0287657fecdc5e4301bcbeb6d84bdc4d551dad41`, SHA-256 `5c5b86411f167c5c935b656eb6e62ff7f2c27636c31c55d0ff64c005b5d83b5d`)
  - `eval/gui_synth/score.py` (blob SHA-1 `6d59236d7087ee91006309bceff2868231af9c16`, SHA-256 `49c4183d14e63b2f48bcf65da5ce1ba519368eac0878be8384c802816235f267`)
  - `eval/honesty/metrics.py` (blob SHA-1 `90346ef3288613f90453595769962577ccc6cd01`, SHA-256 `40bf8aa364df9eb2c2792074ef3df10665ff8b74540f51332bb81ca30a32cc07`)

## Evidence answers
- **E0 (`request_index: 0`) — SHA-256 of `eval/v2eval/run.py` at ref `bridge/integration`**:
  `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d`
- **E1 (`request_index: 1`) — Line 1 of `eval/v2eval/run.py` at ref `bridge/integration`**:
  `"""Reproduce sealed DEV, then score RAM-only prototype claims; never unseal TEST.`
- **E2 (`request_index: 2`) — SHA-256 of `eval/gui_synth/score.py` at ref `bridge/integration`**:
  `49c4183d14e63b2f48bcf65da5ce1ba519368eac0878be8384c802816235f267`
- **E3 (`request_index: 3`) — Line 228 of `eval/gui_synth/score.py` at ref `bridge/integration`**:
  `def aggregate(results):`

## Changes
- `eval/v2eval/multiwin_scorecard.py`: Implemented the offline multi-window vision evaluator (`score_windows`, `canonical_bytes`, `run_trial`, `validate_scorecard`), mutable `FakeClock` fixture, canonical frozen records (`Scenario`, `WindowEvidence`, `TrialReport`, `Scorecard`, `Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`), and typed `ValueError` validation subclasses (`ScorecardValidationError`, `WindowIdentityError`, `FrameSequenceError`, `SealMismatchError`, `TerminalValidationError`, `PrerequisiteAbsentError`). Enforces `INV-M7-1` (offline execution, independent target RNG and reducer reset, separate Godot/CDP keys and cursors, shared actuation resource for capsule and child screen), `INV-M7-2` (window identity `(handle, scene, epoch, frame_seq)`, rejection of duplicate/foreign rows, missing terminals, and missing/mixed seals, explicit elementwise integer confusion pooling without renaming scenes or abusing duplicate-scene aggregation), and `INV-M7-3` (deterministic canonical JSON bytes excluding diagnostic wall-clock timing and host fields, `None`/`AUSENTE` for absent denominators failing mandatory gates, and explicit fault outcome comparison where `UNKNOWN` never counts as complete).
- `tests/test_jq2a_m7_g1_vision_scorecard_implementation.py`: Implemented `unittest` suite exercising production public paths across healthy controls and named mutant distinctions for gates `G-M7-1` through `G-M7-5` and `G-M8-2`, with a live I/O guard forbidding disk writes, process launches, and network sockets.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m7-g1-vision-scorecard/a1/result.json`: Recorded single-line JSON result deliverable.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m7-g1-vision-scorecard/a1/report.md`: Recorded builder task report.

## Test output observed
Commands executed in the VM sandbox (`[VM]` — VM timings only; no host speed claim follows):
```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_jq2a_m7_g1_vision_scorecard_implementation
test_duplicate_and_foreign_rows_and_frame_admission_validation (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_duplicate_and_foreign_rows_and_frame_admission_validation)
INV-M7-2: Duplicate/foreign rows fail validation; WindowFrames & FrameRef enforce sequence and owned RGB. ... ok
test_fake_clock_monotonic_and_refuses_negative_increments (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_fake_clock_monotonic_and_refuses_negative_increments) ... ok
test_frozen_record_field_orders_and_immutability (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_frozen_record_field_orders_and_immutability) ... ok
test_gate_g_m7_1_canonical_bytes_determinism_and_wall_time_exclusion (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_1_canonical_bytes_determinism_and_wall_time_exclusion)
G-M7-1 & INV-M7-3: Same seed and trace give identical canonical bytes; wall-clock timing excluded. ... ok
test_gate_g_m7_2_injected_cross_target_state_bleed_fails_scorecard (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_2_injected_cross_target_state_bleed_fails_scorecard)
G-M7-2: Injected cross-target state bleed fails scorecard. ... ok
test_gate_g_m7_3_heterogeneous_trial_covers_every_target_kind_and_isolates_cursors (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_3_heterogeneous_trial_covers_every_target_kind_and_isolates_cursors)
G-M7-3 & G-M8-2: Heterogeneous trial reports all 5 target kinds; Godot and CDP keep separate cursors. ... ok
test_gate_g_m7_4_absent_denominators_are_none_and_fail_mandatory_gates (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_4_absent_denominators_are_none_and_fail_mandatory_gates)
G-M7-4 & INV-M7-3: Absent denominator is None (never 0) and fails mandatory metric & scorecard. ... ok
test_gate_g_m7_4_positive_control_pooled_confusion_and_ratio_mutants (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_4_positive_control_pooled_confusion_and_ratio_mutants)
G-M7-4: Pooled confusion equals sum, rejects mutant average ratios, allows same scene across windows. ... ok
test_gate_g_m7_4_rejects_missing_and_mixed_seals (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_4_rejects_missing_and_mixed_seals)
G-M7-4 & INV-M7-2: Missing or mixed seals fail validation. ... ok
test_gate_g_m7_5_crash_timeout_and_unknown_terminals_without_false_success (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_gate_g_m7_5_crash_timeout_and_unknown_terminals_without_false_success)
G-M7-5 & INV-M7-3: Crash/timeout counted without false success; UNKNOWN never counts as complete. ... ok
test_safety_stalls_starvation_lock_order_and_absent_prerequisites (tests.test_jq2a_m7_g1_vision_scorecard_implementation.TestMultiwinScorecardImplementation.test_safety_stalls_starvation_lock_order_and_absent_prerequisites)
Scorecard pass contract: safety, budget caps, fairness bound 2*N, lock order, and AUSENTE prerequisites. ... ok

----------------------------------------------------------------------
Ran 11 tests in 0.051s [VM]

OK

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_honesty_metrics tests.test_gui_synth_score tests.test_v2eval_chain tests.test_v2eval.test_plugins
----------------------------------------------------------------------
Ran 32 tests in 11.702s [VM]

OK
```

## Limitations
- All unit and regression test timings were observed inside the offline VM sandbox (`[VM]`); no host performance claim is made.
- Prerequisite cross-milestone live integration modules not yet merged on `bridge/integration` are exercised via typed offline fakes per the component contract.

## ABSENT
- Measured host speed: `AUSENTE`
- Native live display/X11/Godot capture in VM: `AUSENTE`
- Live `G-T4` and `G-T5` integration gates: `AUSENTE`
