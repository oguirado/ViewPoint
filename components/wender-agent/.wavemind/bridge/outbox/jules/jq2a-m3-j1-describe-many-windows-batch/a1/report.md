# Report: jq2a-m3-j1-describe-many-windows-batch

## Source evidence
- Bound source read at commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` (ref `bridge/integration`).
- `wender/perceive/vision_bridge.py`: SHA-256 `5dbf6ca65613ff42fe1096101603f217d0688c2636fdcc5330ff3764fb143869`
- Line 1 of `wender/perceive/vision_bridge.py`: `# @module {"id":"wa.perceive.vision_bridge","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_adapter"],"book":"HB-WA-s1-perceive"}`

## Evidence answers
- E0 (request_index 0): `5dbf6ca65613ff42fe1096101603f217d0688c2636fdcc5330ff3764fb143869`
- E1 (request_index 1): `# @module {"id":"wa.perceive.vision_bridge","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_adapter"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq2a_m3_j1_describe_many_windows_batch.py`: Created contract tests for batch window perception and description (`perceive_many`, `describe_windows`, `RealVisionEngine.describe_many`, `vision_bridge.screen_identities`), reverse completion ordering, error isolation, gate G M3 1, and invariants INV-M3-1, INV-M3-2, and INV-M3-3.

## Test output observed
- Command: `python3 -m unittest tests.test_jq2a_m3_j1_describe_many_windows_batch`
- Outcome: Ran 10 tests in 0.006s. OK (3 passes, 7 expected failures).
  - `test_healthy_control_dataclass_field_order_and_immutability`: PASS
  - `test_healthy_control_reverse_runner_mechanics`: PASS
  - `test_healthy_control_negative_mutant_vs_positive_control`: PASS
  - `test_describe_windows_batch_identities_and_serial_bytes_agree`: EXPECTED FAILURE
  - `test_inv_m3_1_validate_contiguous_uint8_rgb_and_positive_dpr`: EXPECTED FAILURE
  - `test_inv_m3_2_temporal_sequence_target_isolation`: EXPECTED FAILURE
  - `test_inv_m3_3_worker_count_variation_preserves_descriptors`: EXPECTED FAILURE
  - `test_perceive_many_reverse_completion_mixed_success`: EXPECTED FAILURE
  - `test_real_vision_engine_describe_many`: EXPECTED FAILURE
  - `test_vision_bridge_screen_identities_delegates`: EXPECTED FAILURE

## Limitations
None.

## ABSENT
None.
