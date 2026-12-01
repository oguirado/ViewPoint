# Task Report: jq2a-m8-j4-godot-confirm-save-guards-in-multiwindow (attempt a1)

## Source evidence
Read files at ref `bridge/integration` (commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`):
- `wender/perceive/godot.py`
- `wender/act/godot_executor.py`

## Evidence answers
- E0 (request_index 0): `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- E1 (request_index 1): `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`
- E2 (request_index 2): `2dc917d17c36cce1f339031045ef460861e34835edfe541834f2f05b4740d127`
- E3 (request_index 3): `        is_irreversible = self._is_irreversible_cmd(cmd, schema_def)`

## Changes
- `tests/test_jq2a_m8_j4_godot_confirm_save_guards_in_multiwindow.py`: Created contract test suite for Gate G M8 4: Replayed confirm and automated main save refuse.
  - Defined canonical frozen dataclasses (`Handle`, `ActionRequest`, `ActorLease`, `FocusLease`, `Receipt`, etc.) with fallback definitions.
  - Added positive control for authorized test-slot proposal confirmation through public `GodotExecutor` admission API.
  - Implemented tests verifying that replayed confirmation on same handle returns `USED_CONFIRM` with zero unauthorized sends.
  - Implemented tests verifying cross-sibling handle confirmation replay and stale generation/basis confirmation replay are refused with zero unauthorized sends.
  - Implemented tests verifying automated main save on `slot_kind='main'` is refused with `CONSENT_MAIN_SAVE` with zero unauthorized sends.
  - Implemented negative mutant tests for forged consent fields.
  - Added dynamic `@expected_failure_if_absent` decorator probing `GodotWindowDriver` from `wender.act.godot_window_driver`.

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m8_j4_godot_confirm_save_guards_in_multiwindow`
Output:
```
 ...x...
----------------------------------------------------------------------
Ran 7 tests in 0.014s

OK (expected failures=1)
```

## Limitations
- Owner module `wender.act.godot_window_driver` is currently absent (pending build task `jq2a-m8-c2-godot-driver`), so test method `test_godot_window_driver_owner_conformance` carries expected failure status (`x`).

## ABSENT
- `wender.act.godot_window_driver` (unbuilt owner module).
