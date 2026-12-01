# Task Report: jq2a-m8-j3-godot-t2-outbox-backpressure-and-ring-sync (a1)

## Source evidence
- Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` on ref `bridge/integration`.
- Read files:
  - `wender/perceive/godot.py`
  - `.wavemind/bridge/inbox/jules/jq2a-m8-j3-godot-t2-outbox-backpressure-and-ring-sync/a1/task.md`
  - `.wavemind/bridge/outbox/jules/jq2a-m8-j3-godot-t2-outbox-backpressure-and-ring-sync/a1/result.json`

## Evidence answers
- **E0 (request_index 0)**: `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- **E1 (request_index 1)**: `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`
- **E2 (request_index 2)**: `        elif "lines" in raw_batch:`

## Changes
- Created `tests/test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.py`:
  - Added shared dataclass fallback definitions for cross-repository records per `jq2a-m8-c1-godot-target` API specification.
  - Added positive controls testing fallback field ordering and tick trail cap constants.
  - Added contract and adversarial tests for `GodotWindowTarget.bind`, `perceive`, `is_backpressured`, tick trail queue depth cap (24 records), backpressure before dispatch, oversized batch protocol error, and frame tick/basis mismatch abstention.
  - Wrapped contract tests probing absent owner modules (`wender.perceive.godot_window_target`, `wender.perceive.godot_adapter`, `wender.perceive.session_registry`) in `@unittest.expectedFailure` with imports strictly inside test bodies.

## Test output observed
```
python3 -m unittest -v tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync
test_dataclass_fallback_field_order (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2BackpressureHealthyControls.test_dataclass_fallback_field_order) ... ok
test_tick_trail_cap_constant_sanity (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2BackpressureHealthyControls.test_tick_trail_cap_constant_sanity) ... ok
test_backpressure_excess_queue_depth (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_backpressure_excess_queue_depth) ... expected failure
test_godot_adapter_reexports (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_godot_adapter_reexports) ... expected failure
test_godot_window_target_bind_and_perceive (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_godot_window_target_bind_and_perceive) ... expected failure
test_mutant_accept_mismatched_frame_refused (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_mutant_accept_mismatched_frame_refused) ... expected failure
test_mutant_drop_tick_trail_refused (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_mutant_drop_tick_trail_refused) ... expected failure
test_oversized_batch_raises_protocol_error (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_oversized_batch_raises_protocol_error) ... expected failure
test_positive_within_cap_batch_accepted (tests.test_jq2a_m8_j3_godot_t2_outbox_backpressure_and_ring_sync.TestGodotT2OutboxBackpressureAndRingSync.test_positive_within_cap_batch_accepted) ... expected failure

----------------------------------------------------------------------
Ran 9 tests in 0.003s

OK (expected failures=7)
```

## Limitations
- Build task `jq2a-m8-c1-godot-target` / `wender.perceive.godot_window_target` and `wender.perceive.godot_adapter` have not landed yet, so test methods targeting them carry `@unittest.expectedFailure`.

## ABSENT
- None.
