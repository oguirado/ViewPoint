# Report: jq2a-m7-j5-fault-injection-and-recovery-scorecard

## Source evidence
Read source at ref `bridge/integration`, observed commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`.

## Evidence answers
- E0 (request_index 0): `5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2`
- E1 (request_index 1): `# @module {"id":"tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation","layer":3,"owner":"TESTS","deps":["wa.state.schema"]}`
- E2 (request_index 2): `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`

## Changes
- Created `tests/test_jq2a_m7_j5_fault_injection_and_recovery_scorecard.py`:
  - Implemented contract tests for Gate G M7 5 (Crash/timeout counted without false success).
  - Added negative mutant tests verifying UNKNOWN terminal status never counts as complete.
  - Added negative mutant tests verifying stale generation evidence cannot repair missing new evidence.
  - Added explicit fault counting, quarantine, frame drop tracking, canonical replay bytes verification, and offline target invariants across all supported target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`).
  - Probed `wender.learn.multiwin_scorecard` with `@expected_failure_if_absent` wrapper.

## Test output observed
`python3 -m unittest tests.test_jq2a_m7_j5_fault_injection_and_recovery_scorecard`
Ran 8 tests in 0.003s
OK (expected failures=6)

## Limitations
- Target owner implementation `wender.learn.multiwin_scorecard` is absent in current commit; tests carry expected failure wrappers until merged.

## ABSENT
- `wender.learn.multiwin_scorecard` module is absent in source ref `bridge/integration`.
- `wender.perceive.session_registry` module is absent in source ref `bridge/integration` (fallback record definitions used).
