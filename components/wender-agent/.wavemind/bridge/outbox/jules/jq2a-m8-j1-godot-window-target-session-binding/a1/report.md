# Task Report: jq2a-m8-j1-godot-window-target-session-binding / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Evidence: `PROMPT-ID jq2a-m8-j1-godot-window-target-session-binding a1 7c50364cd8057ee6`

## Evidence answers
- E0: `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- E1: `# @module {"id":"wa.perceive.godot","layer":1,"owner":"PERCEIVE","deps":["wa.state.schema"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq2a_m8_j1_godot_window_target_session_binding.py`: Implemented contract tests for `GodotWindowTarget`, `GodotWindowDriver`, and `godot_adapter`. Included fallback frozen dataclasses, dynamic expected failure wrapper when owner modules/symbols are absent, negative mutant check for legacy slash paths, positive control for dotted control paths, and checks for invariants INV-M8-1, INV-M8-2, and INV-M8-3.
- `.wavemind/bridge/outbox/jules/jq2a-m8-j1-godot-window-target-session-binding/a1/result.json`: Deliverable task result record.
- `.wavemind/bridge/outbox/jules/jq2a-m8-j1-godot-window-target-session-binding/a1/report.md`: Deliverable task report.

## Test output observed
```
.xxxxxx
----------------------------------------------------------------------
Ran 7 tests in 0.006s

OK (expected failures=6)
```

## Limitations
- Owner implementation module `wender.perceive.godot_window_target` and `wender.perceive.godot_adapter` are absent prior to owner task landing; tests probe for them and dynamically apply expected failures until they exist.

## ABSENT
- None.
