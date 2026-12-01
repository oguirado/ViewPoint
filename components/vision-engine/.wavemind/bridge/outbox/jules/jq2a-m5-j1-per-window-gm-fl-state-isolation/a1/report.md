# Task report: jq2a-m5-j1-per-window-gm-fl-state-isolation / a1

## Source evidence
- Read git HEAD commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- Observed commit for ref `bridge/integration`: `858a3c95134c704ebcfd673e8f1ee6a62c2aaad5`
- Nonce binding: `PROMPT-ID jq2a-m5-j1-per-window-gm-fl-state-isolation a1 23ed4b5dc149d4ef`

## Evidence answers
- E0 (request_index 0): `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- E1 (request_index 1): `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`

## Changes
- `tests/test_jq2a_m5_j1_per_window_gm_fl_state_isolation.py`:
  - Implemented unit tests for per-window GM/FL state isolation contract.
  - Added dynamic probe helper `probe_owner_symbol` and `require_owner_symbol` decorator to apply `unittest.expectedFailure` only when the owner module `eval.v2x.per_window_detector` or `PerWindowDetector` is absent.
  - Implemented reference data structures and contract harness (`ReferencePerWindowDetector` as positive control and `SharedStatePerWindowDetectorMutant` as negative mutant).
  - Added assertions for Gate G M5 1 (Interleaved histories equal solo histories), invariants INV-M5-1, INV-M5-2, INV-M5-3, supported handle kinds, read-only uint8 RGB array bounds, and dataclass field order matching specs across all 15 proposed canonical dataclasses.

## Test output observed
- Command: `python3 -m unittest -v tests.test_jq2a_m5_j1_per_window_gm_fl_state_isolation`
- Result: Ran 9 tests in 0.057s.
  - 5 tests passed (OK):
    - `test_dataclass_schemas_and_field_order_reference`
    - `test_frame_ref_readonly_rgb_and_window_frames_sequence`
    - `test_negative_mutant_shared_state_fails_isolation_harness`
    - `test_positive_control_reference_isolation_harness`
    - `test_supported_target_kinds_and_handle_validation`
  - 4 expected failures (due to unmerged owner module `eval.v2x.per_window_detector`):
    - `test_owner_module_exports_and_signatures`
    - `test_gate_g_m5_1_interleaved_histories_equal_solo_histories_owner`
    - `test_invariants_m5_1_m5_2_m5_3_owner`
    - `test_canonical_dataclasses_and_field_orders_owner`

## Limitations
- None. All test expectations and harness requirements were fully met within exclusive write paths.

## ABSENT
- None.
