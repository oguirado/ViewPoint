# Report for task jq2a-m3-j4-per-window-dpr-and-affordance-align (attempt a1)

## Source evidence
- Read source code and tasks at ref `bridge/integration` (commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`).
- Bound sources read:
  - `wender/perceive/vision_bridge.py`
  - `wender/perceive/vision_adapter.py`
  - `wender/perceive/vision_engine_real.py`
  - `wender/perceive.affordance.py`
  - `tests/test_vision_adapter.py`
  - `tests/test_fx2_f10_j1_affordance_constellation_and_safety.py`
  - `tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py`
  - `tests/test_jq1_a5_adapter_validation_and_boundary_fusion.py`
  - `tests/test_jq1_a5_cross_dpi_rerasterization_c.py`
  - `tests/test_jq1_a5_real_bridge_audit_and_guards.py`
  - `tests/test_jq1_a5_vision_bridge_ram_contract.py`

## Evidence answers
- **E0 (request_index 0)**: `5dbf6ca65613ff42fe1096101603f217d0688c2636fdcc5330ff3764fb143869`
- **E1 (request_index 1)**: `# @module {"id":"wa.perceive.vision_bridge","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_adapter"],"book":"HB-WA-s1-perceive"}`
- **E2 (request_index 2)**: `534ad548e1ceee8f062117f0b7386a5ed6066af907dd7e13e784487fa598118a`

## Changes
- Created `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py`:
  - Defined fallback frozen dataclasses matching the `session_registry` target record contract if `session_registry` is unmerged.
  - Added positive controls for multi-target DPR coordinate alignment (Window A at 1.0x DPR vs Window B at 2.0x DPR with overlapping AX IDs).
  - Added negative mutant control proving global DPR usage causes misalignment (Gate G M3 4).
  - Added positive-DPR validation controls ensuring non-positive or non-integer DPR values are rejected.
  - Added resize/geometry transition tests ensuring viewport geometry updates alter fusion coordinates appropriately per target.
  - Added proposed API contract tests for `perceive_many`, `screen_identities`, `fuse_regions` (`handle`/`epoch`), and `RealVisionEngine.describe_many` with dynamically scoped `@expectedFailure` wrappers while owner symbols remain unmerged.

## Test output observed
```
test_contract_fuse_regions_handle_epoch_and_stale_refusal (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_fuse_regions_handle_epoch_and_stale_refusal)
Contract: fuse_regions accepts handle and epoch keyword args and refuses stale epochs. ... expected failure
test_contract_perceive_many_per_target_dpr_and_affordance_alignment (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_perceive_many_per_target_dpr_and_affordance_alignment)
Contract: perceive_many executes multi-window perception using each target's DPR and AX namespace. ... expected failure
test_contract_real_vision_engine_describe_many_invariants (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_real_vision_engine_describe_many_invariants)
Contract: RealVisionEngine.describe_many enforces per-target DPR and window frames invariants. ... expected failure
test_contract_vision_bridge_screen_identities_delegation (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_contract_vision_bridge_screen_identities_delegation)
Contract: vision_bridge.screen_identities delegates to perceive_many for multi-window observation sequences. ... expected failure
test_healthy_control_negative_mutant_global_dpr_misalignment (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_healthy_control_negative_mutant_global_dpr_misalignment)
Negative mutant control: using global DPR (e.g. Window A's DPR for Window B) causes misalignment. ... ok
test_healthy_control_per_target_dpr_fusion_coordinate_alignment (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_healthy_control_per_target_dpr_fusion_coordinate_alignment)
Positive control: different DPR fixtures align coordinates correctly to their target AX namespace. ... ok
test_healthy_control_positive_dpr_validation (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_healthy_control_positive_dpr_validation)
Positive-DPR validation: non-positive or non-integer DPR values must be rejected. ... ok
test_healthy_control_resize_and_geometry_epoch_transition (tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align.TestPerWindowDprAndAffordanceAlign.test_healthy_control_resize_and_geometry_epoch_transition)
Resize between admission and fusion: state updated to new epoch/geometry. ... ok

----------------------------------------------------------------------
Ran 8 tests in 0.011s

OK (expected failures=4)
```

## Limitations
- Owning implementation task `jq2a-m3-c2-parallel-perceive` (`wender.perceive.parallel_perceive`, `session_registry`) is unmerged on `bridge/integration`, so tests covering those proposed components properly register as expected failures until landed.

## ABSENT
- None.
