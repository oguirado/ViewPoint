# Report for Task jq2a-m3-j2-perceive-v-multiwindow-fusion / Attempt a1

## Source evidence
- Observed clone commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Prompt nonce: `69dcb7feeb6797c4`
- Bound source paths checked at `bridge/integration`:
  - `wender/perceive/vision_bridge.py`
  - `wender/perceive/vision_adapter.py`
  - `wender/perceive/vision_engine_real.py`
  - `wender/perceive/affordance.py`
  - `docs/spec/fx2_f10_perceive_v_note.md`
  - `tests/test_vision_adapter.py`
  - `tests/test_fx2_f10_j1_affordance_constellation_and_safety.py`
  - `tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py`
  - `tests/test_jq1_a5_adapter_validation_and_boundary_fusion.py`
  - `tests/test_jq1_a5_cross_dpi_rerasterization_c.py`
  - `tests/test_jq1_a5_real_bridge_audit_and_guards.py`
  - `tests/test_jq1_a5_vision_bridge_ram_contract.py`

## Evidence answers
- **E0** (request_index 0): `5dbf6ca65613ff42fe1096101603f217d0688c2636fdcc5330ff3764fb143869`
- **E1** (request_index 1): `# @module {"id":"wa.perceive.vision_bridge","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_adapter"],"book":"HB-WA-s1-perceive"}`
- **E2** (request_index 2): `534ad548e1ceee8f062117f0b7386a5ed6066af907dd7e13e784487fa598118a`

## Changes
- Created `tests/test_jq2a_m3_j2_perceive_v_multiwindow_fusion.py`:
  - Implemented multiwindow fusion contract tests targeting Gate G M3 2: multiwindow AX evidence fusion isolation across handles and epochs.
  - Sibling windows with identical AX node IDs (`0000000000000001`) and overlapping visual boxes are scoped strictly to their own Handle and Epoch. Mismatched handles or epochs refuse fusion evidence.
  - Added fallback structural dataclasses for proposed shared records (`Handle`, `Observation`, `FrameRef`, `PerceptionResult`, `WindowFrames`, `WindowDescription`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`) if `wender.perceive.session_registry` is absent.
  - Applied individually scoped `@unittest.expectedFailure` when owner module or target keyword parameters/symbols are absent.
  - Included baseline passing controls for dataclass field ordering and single-target region fusion.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m3_j2_perceive_v_multiwindow_fusion
x..xx
----------------------------------------------------------------------
Ran 5 tests in 0.003s

OK (expected failures=3)
```
- Ordinary Pass: 2 tests (healthy baseline controls)
- Expected Failure: 3 tests (unmerged owner contracts for `fuse_regions(handle=..., epoch=...)`, `vision_bridge.screen_identities`, and `parallel_perceive.perceive_many`)
- Unexpected Success: 0

## Limitations
- Owning implementation task `jq2a-m3-c2-parallel-perceive` is not yet merged, so owner modules/methods remain absent or lack new keyword arguments. Individually scoped `@unittest.expectedFailure` decorators allow test contract validation prior to owner landing.

## ABSENT
- None.
