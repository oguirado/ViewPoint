# Report: Godot Perceive Visual Sidecar Corroboration (jq2a-m8-j5-godot-perceive-v-sidecar-corroboration)

## Source evidence
- Observed source commit: `a5ae7b8e72461a4ce9d56b7dc8a8bec856231b45` on branch `bridge/integration`
- Read bound files directly from repository working copy at ref `bridge/integration`
- PROMPT-ID: `PROMPT-ID jq2a-m8-j5-godot-perceive-v-sidecar-corroboration a1 4978e54e7f6afa29`

## Evidence answers
- E0 (request_index 0): `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- E1 (request_index 1): `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`

## Changes
- Created `tests/test_jq2a_m8_j5_godot_perceive_v_sidecar_corroboration.py`:
  - Implements contract test cases for Gate G M8 5: Visual corroboration requires same-target basis/tick.
  - Verifies positive control: synthetic same-target frame with matching tick, basis, and sidecar corroborates perception.
  - Verifies negative mutants: handle mismatch, epoch mismatch, digest mismatch, or tick mismatch abstains from visual corroboration.
  - Verifies absent native frame integration (frame=None) remains AUSENTE and cannot manufacture corroboration.
  - Enforces INV-M8-3 tick-trail queue backpressure cap (24 records max) and oversized batch protocol error handling.
  - Includes local frozen dataclasses as fallbacks when `wender.perceive.session_registry` is absent.
  - Probes owner module `wender.perceive.godot_window_target` and class `GodotWindowTarget` dynamically, applying `@unittest.expectedFailure` until owner build task `jq2a-m8-c1-godot-target` lands.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m8_j5_godot_perceive_v_sidecar_corroboration
xxxxxxxx..
----------------------------------------------------------------------
Ran 10 tests in 0.004s

OK (expected failures=8)
```
- Ordinary passing controls: 2 (`test_record_types_structure_control`, `test_schema_no_float_dict_keys_control`).
- Expected failures: 8 (testing pending owner module build task `jq2a-m8-c1-godot-target`).
- Unexpected successes: 0.

## Limitations
- Build task `jq2a-m8-c1-godot-target` (implementing `GodotWindowTarget` in `wender.perceive.godot_window_target`) is unmerged in this workspace; corresponding behavioral tests are decorated with `@unittest.expectedFailure` until the implementation lands.

## ABSENT
- `wender.perceive.session_registry` (using structural frozen dataclass fallbacks).
- `wender.perceive.godot_window_target` (probed inside test bodies with expectedFailure wrapper).
- `wender.perceive.godot_adapter` (probed inside test bodies with expectedFailure wrapper).
