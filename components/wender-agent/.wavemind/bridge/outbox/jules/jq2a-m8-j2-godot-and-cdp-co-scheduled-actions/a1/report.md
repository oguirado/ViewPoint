# Task Report: jq2a-m8-j2-godot-and-cdp-co-scheduled-actions

## Source evidence
Read files at ref `bridge/integration` (commit `d448dbcf82472774d192927403e5926b20e8ceff` / `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`):
- `wender/perceive/godot.py`
- `wender/act/godot_executor.py`
- `wender/state/schema.py`
- `wender/state/wender.state.v1.schema.json`
- `tests/test_godot_t2_adapter.py`
- `tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py`
- `tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py`
- `tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py`
- `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`
- `wender/perceive/browser.py`
- `tests/test_jq1_a6_multiwindow_harvest.py`
- `tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py`
- `tests/test_fx2_f1_j5_browser_atspi_cleanup_contracts.py`
- `tests/test_jq1_a5_state_schema_vision_kind.py`
- `tests/test_jq1_a6_ax_release.py`
- `tests/test_jq1_a8_schema_no_float_dict_keys.py`
- `tests/test_jq1_a8_state_key_injectivity.py`
- `wender/act/actor.py`
- `wender/perceive/ax.py`
- `wender/perceive/cdp_pipe.py`
- `wender/perceive/cdp_port.py`

## Evidence answers
- **E0 (request_index 0):** `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- **E1 (request_index 1):** `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`
- **E2 (request_index 2):** `2dc917d17c36cce1f339031045ef460861e34835edfe541834f2f05b4740d127`
- **E3 (request_index 3):** `    def dispatch_batch(`

## Changes
Created `tests/test_jq2a_m8_j2_godot_and_cdp_co_scheduled_actions.py`:
- Implemented test contract co-scheduling actions across Godot window and CDP tab under canonical ownership.
- Enforced Gate G M8 2 check requiring independent command sequences across distinct target kinds.
- Included positive control test verifying co-scheduling with mixed fake transports.
- Included negative mutant test verifying that shared command sequence across distinct target kinds raises Gate G M8 2 violation.
- Verified isolation: a blocked Godot transport outbox does not stall CDP tab scheduling.
- Verified exclusion: duplicate canonical destination claims are rejected.
- Implemented probe test checking `wender.act.godot_window_driver.GodotWindowDriver` and `wender.perceive.godot_window_target.GodotWindowTarget` with conditional `@unittest.expectedFailure` when owner modules are absent.

## Test output observed
Execution of `python3 -m unittest tests.test_jq2a_m8_j2_godot_and_cdp_co_scheduled_actions`:
```
Ran 5 tests in 0.001s
OK (expected failures=1)
```
Passes: 4 (controls and contract assertions)
Expected failure: 1 (probe test while `wender.act.godot_window_driver` and `wender.perceive.godot_window_target` remain unmerged)
Unexpected successes: 0

## Limitations
- Production modules `wender.act.godot_window_driver` and `wender.perceive.godot_window_target` are owned by task `jq2a-m8-c2-godot-driver` and remain unmerged on this branch.

## ABSENT
- None.
