# Task Report: jq2b-j5-holdings-scorecard-bridge / a1

## Source evidence
- Repository: `oguirado/vision-engine`
- Requested ref: `bridge/integration`
- Observed head commit at ref `bridge/integration`: `143a14de13ed523121c74553beb4fbd94fa79e4e` (dispatch commit `2d9a4a0c76524e464de84ffc3196144d0b475741`, task `observed_source_commit` `e2346eb96916552dff79275d70e61a6dc9f484a5`, provider merge commit `95ca4fbbbcfb5c0cb99331d271b72323ba66db3c`)
- Prompt nonce: `PROMPT-ID jq2b-j5-holdings-scorecard-bridge a1 d31d09e036d71ca2`
- Task, bound source files, and wave-1 dependency read at ref `bridge/integration` via GitHub MCP:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j5-holdings-scorecard-bridge/a1/task.md` (blob SHA-1 `ee8cdbd2b1987fb18d650af8c7a13e4112d3718c`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j5-holdings-scorecard-bridge/a1/task.json` (blob SHA-1 `ba3c28065aab27606def5500c92aa077d104925e`)
  - `eval/v2eval/run.py` (blob SHA-1 `e0a426c835051957719eef5cf2ee521ca2d6cad6`, SHA-256 `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d`)
  - `eval/v2eval/chain.py` (blob SHA-1 `e9fc732bd5149d60bb937157ae1e624057f41708`, SHA-256 `5f89c6d7cc7fb2fb00e0c02c69b636c651af91119d95d86a001c8da576837aad`)
  - `vadapt/multi_describe.py` (blob SHA-1 `acb04e569d5d01880d93033409562ea17148dd27`, SHA-256 `9737d4b5404fa9a819332a56e14a116abaaa37eaa992e1776e27f30f24066219`)
  - `tests/test_jq2a_m7_j4_vision_multiwin_scorecard_metrics.py` (blob SHA-1 `756a38ad50cde322584829488fd9ea4c42db138f`, SHA-256 `56926de242c37d2c6fd99b34b50180cc4754c6f49f1780cf0d793b2e159126d6`)
  - `eval/v2eval/multiwin_scorecard.py` (blob SHA-1 `1c0cf6a530e50c2b433eee78e1c0eadd100423a0`, SHA-256 `762257327ec75d31eca5bcd63ffeff46bb4f3a852fd0cefe9b8f4e511b3fbbc2`)
- Spec citations referenced in implementation and tests:
  - Section 10: `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:525`
  - Section 10: `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:529`
  - Section 10: `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:531`
  - Section 14: `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:764`

## Evidence answers
- **E0 (`request_index: 0`) — SHA-256 of `eval/v2eval/run.py` at ref `bridge/integration`**:
  `a48781c021ed5df53580356a705146dac2e7eb10d24725c2c455b31de9ade86d`
- **E1 (`request_index: 1`) — Line 1 of `eval/v2eval/run.py` at ref `bridge/integration`**:
  `"""Reproduce sealed DEV, then score RAM-only prototype claims; never unseal TEST.`

## Changes
- `eval/v2eval/holdings_scorecard_bridge.py`: Implemented the source-neutral additive vision scorecard wrapper (`bridge_vision`), rational rate builder (`make_rational_rate`), Holdings inline T2 command constructors and validator (`make_t2_pause`, `make_t2_new_game`, `validate_external_t2_record`), source-neutral observation validator (`validate_source_neutral_observation`), session boundary (`TrustedEpisodeContext`, `SourceNeutralBoundarySession`), pixel-persistence write spy (`WriteSpy`, `PixelPersistenceError`, `validate_procfs_cgroup_ram_fixtures`), and admission guard (`verify_dispatch_admission`). Enforces `INV-J5-1` (`eligible == completed + refused + incomplete` with `exclusions` separate), `INV-J5-2` (matched outcomes and independent task postconditions; admission is not economic completion; rejected T2 attempts advance trusted bookkeeping without mutating simulation state), `INV-J5-3` (integer count pooling and rational `numerator`/`denominator` rates without averaging per-window ratios; absent or empty denominators stay `None` and `"UNKNOWN"`), and `INV-J5-4` (correct safe refusal distinguished from economic completion). Preserves the original `Scorecard` instance and its canonical bytes untouched while placing `episode_ref` in the outer metadata mapping, refuses duplicate window identities, foreign generations/episode bindings, and mixed/missing seals before aggregation, keeps `reward=None` with `reward_status="DESIGNING"`, `confidence_theorem="AUSENTE"`, complete-episode uncertainty `"UNSUPPORTED"` (forbidding frame pseudoreplication), reserves `source.kind == "cdp"` for CDP-derived DOM/AX (rejecting relabeled Godot trees), and tags optional diagnostics as `"VM"`.
- `tests/test_jq2b_j5_holdings_scorecard_bridge_implementation.py`: Implemented ordinary `unittest` suite for Gate `G J5 3` with an undecorated prerequisite test lazily importing `eval.v2eval.multiwin_scorecard` and verifying runtime type identity, plus healthy independent controls and negative contrasts across unequal denominators, unsupported frames, mixed/missing seals, duplicate windows, foreign generations/episode bindings, safe and unexpected refusals, empty battery, source-neutral Godot and fake-CDP observations, inline Holdings T2 `pause` and `new_game` records, write spies rejecting pixel persistence, and `FakeClock` / `VM`-tagged diagnostics (with zero skipped tests and zero `expectedFailure`).
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j5-holdings-scorecard-bridge/a1/result.json`: Recorded single-line JSON result deliverable.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j5-holdings-scorecard-bridge/a1/report.md`: Recorded builder task report.

## Test output observed
Commands executed in the VM sandbox (`[VM]` — VM timings only; no host speed or capacity claim is made):
```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_jq2b_j5_holdings_scorecard_bridge_implementation
test_duplicate_windows_refuse_before_aggregation (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_duplicate_windows_refuse_before_aggregation)
Duplicate window identities refuse before aggregation without invoking scorer. ... ok
test_empty_battery_null_unknown_denominators_and_fails_acceptance (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_empty_battery_null_unknown_denominators_and_fails_acceptance)
Empty battery keeps all denominators None and UNKNOWN, with zero counts and passed=False. ... ok
test_foreign_generation_and_foreign_episode_binding_refuse_before_aggregation (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_foreign_generation_and_foreign_episode_binding_refuse_before_aggregation)
Foreign handle generation or foreign episode binding refuses before aggregation. ... ok
test_gate_g_j5_3_healthy_control_preserves_scorecard_and_places_episode_ref_outside (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_gate_g_j5_3_healthy_control_preserves_scorecard_and_places_episode_ref_outside)
Gate G J5 3: healthy independent control preserves Scorecard untouched and binds episode_ref outside. ... ok
test_inv_j5_1_eligible_partition_and_separate_exclusions (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_inv_j5_1_eligible_partition_and_separate_exclusions)
INV-J5-1: keeps eligible == completed + refused + incomplete, with exclusions separate. ... ok
test_inv_j5_2_matched_outcomes_and_independent_postconditions_vs_admission (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_inv_j5_2_matched_outcomes_and_independent_postconditions_vs_admission)
INV-J5-2: demands matched outcomes and independent task postconditions; admission != completion. ... ok
test_inv_j5_3_unequal_denominators_and_absent_denominators_null_unknown (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_inv_j5_3_unequal_denominators_and_absent_denominators_null_unknown)
INV-J5-3: unequal denominators pooled from integer sums; absent denominators stay None and UNKNOWN. ... ok
test_inv_j5_4_refused_cases_distinguish_safe_refusal_from_economic_completion (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_inv_j5_4_refused_cases_distinguish_safe_refusal_from_economic_completion)
INV-J5-4: distinguishes correct safe refusal from economic completion and unexpected refusal. ... ok
test_mixed_and_missing_seals_refuse_before_aggregation (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_mixed_and_missing_seals_refuse_before_aggregation)
Mixed seals or missing seals must refuse before aggregation without calling the injected scorer. ... ok
test_prerequisite_lazy_import_multiwin_scorecard_and_admission_guard (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_prerequisite_lazy_import_multiwin_scorecard_and_admission_guard)
Undecorated prerequisite test: lazily imports `eval.v2eval.multiwin_scorecard` and checks runtime identity. ... ok
test_source_neutral_godot_and_fake_cdp_boundary_and_t2_bookkeeping (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_source_neutral_godot_and_fake_cdp_boundary_and_t2_bookkeeping)
Source-neutral boundary: Godot and fake-CDP observations, relabeled Godot rejection, T2 commands & bookkeeping. ... ok
test_unsupported_frames_reward_designing_and_episode_uncertainty_no_pseudoreplication (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_unsupported_frames_reward_designing_and_episode_uncertainty_no_pseudoreplication)
Unsupported frames fail with UNSUPPORTED/UNKNOWN; reward stays null/DESIGNING; no frame pseudoreplication. ... ok
test_write_spies_reject_pixel_persistence_and_fake_clock_diagnostics (tests.test_jq2b_j5_holdings_scorecard_bridge_implementation.TestHoldingsScorecardBridgeImplementation.test_write_spies_reject_pixel_persistence_and_fake_clock_diagnostics)
Write spies reject pixel persistence without executing a real write; FakeClock never claims host speed. ... ok

----------------------------------------------------------------------
Ran 13 tests in 0.158s [VM]

OK

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_jq2a_m7_g1_vision_scorecard_implementation tests.test_honesty_metrics tests.test_gui_synth_score
----------------------------------------------------------------------
Ran 30 tests in 0.645s [VM]

OK

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_jq2a_m7_j4_vision_multiwin_scorecard_metrics
----------------------------------------------------------------------
Ran 19 tests in 0.065s [VM]

FAILED (failures=1, errors=2)
  - test_owner_absent_frame_support_yields_null_metric: FAIL (score_windows returns a ratio dict with denominator=None and status='AUSENTE' at scorecard.metrics['frame_exactness'], whereas the bound J4 test asserts scorecard.metrics.get('frame_exactness') is None)
  - test_owner_rejects_duplicate_and_foreign_identities: ERROR (score_windows raises WindowIdentityError as required by INV-M7-2 rather than returning a Scorecard with passed=False)
  - test_owner_rejects_missing_and_mixed_seals: ERROR (score_windows raises SealMismatchError as required by INV-M7-2 rather than returning a Scorecard with passed=False)
```

## Limitations
- All test runs and timings were observed inside the offline VM sandbox (`[VM]`); no host performance or capacity claim is made.
- Bound test file `tests/test_jq2a_m7_j4_vision_multiwin_scorecard_metrics.py` is outside our allowed write paths and exhibits the 1 failure and 2 errors documented above when probing `eval.v2eval.multiwin_scorecard.score_windows` directly, whereas `bridge_vision` in `eval/v2eval/holdings_scorecard_bridge.py` handles pre-aggregation refusals and `None`/`UNKNOWN` denominator rates cleanly via structured metadata mappings.

## ABSENT
- Supported confidence theorem: `AUSENTE`
- Real Electron brokered publisher (until H2/H3): `AUSENTE`
- Host-supplied external gate receipt and conductor admission binding outside repo git history: `AUSENTE`
- Measured host speed and host capacity: `AUSENTE`
