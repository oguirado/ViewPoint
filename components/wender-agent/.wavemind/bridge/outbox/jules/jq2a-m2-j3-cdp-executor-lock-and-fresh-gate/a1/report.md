# Report: CDP Executor Lock and Fresh Gate Contract Tests

## Source evidence
Cloned ref: `bridge/integration`
Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
Evidence string: `PROMPT-ID jq2a-m2-j3-cdp-executor-lock-and-fresh-gate a1 1e527128540bc453`

Bound files read:
- `wender/act/actor.py`
- `wender/act/cdp_executor.py`
- `wender/act/coordinates.py`
- `wender/act/api_path.py`
- `docs/spec/jq1_a7_actor_safety_contract.md`
- `docs/spec/jq1_a7_keyboard_pointer_contract.md`
- `tests/test_cdp_executor.py`
- `tests/test_jq1_a7_actor_safety_contract.py`
- `tests/test_fx2_f2_j3_actor_lock_concurrency.py`
- `tests/test_fx2_f2_j1_press_and_insert_text_matrix.py`
- `tests/test_fx2_f2_j2_lpath_and_pointer_fallback.py`
- `tests/test_fx2_f2_j4_fresh_snapshot_and_tie_refusal.py`
- `tests/test_jq1_a7_bare_lock.py`
- `tests/test_jq1_a7_fallback_failures.py`
- `tests/test_jq1_a7_fingerprint_gate.py`
- `tests/test_jq1_a7_fresh_geometry.py`
- `tests/test_jq1_a7_holder_order.py`
- `tests/test_jq1_a7_keyboard_pointer_contract.py`
- `tests/test_jq1_a7_path_shape.py`

## Evidence answers
E0: `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
E1: `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`
E2: `cbe70dd2a7ab9028b5de525b6587a973c5fd74a6faaa9a022386f573c8e29e33`
E3: `    if "object" in res and res["object"] is None:`

## Changes
- Created `tests/test_jq2a_m2_j3_cdp_executor_lock_and_fresh_gate.py`
  - Added unit test suite probing target lock registry, focus policy, and fresh gate contracts under task `jq2a-m2-c2-focus-executor`.
  - Defined fallback canonical records for proposed schemas when provider modules are absent.
  - Added tests for missing fresh observation, tied fresh observation, unreadable fresh gate (`StopIteration`), and irreversible coordinate retry refusal.
  - Added positive controls for fresh unique backend dispatching.
  - Applied `@unittest.expectedFailure` individually to tests dependent on unmerged modules/symbols.

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m2_j3_cdp_executor_lock_and_fresh_gate`
Result:
```text
Ran 9 tests in 0.007s

OK (expected failures=4)
```

## Limitations
The proposed production modules `wender.act.target_lock_registry`, `wender.act.focus_policy`, and `wender.perceive.session_registry` are owned by build task `jq2a-m2-c2-focus-executor` and remain absent in this branch. Tests expecting these symbols are decorated with `@unittest.expectedFailure`.

## ABSENT
No required evidence or files were absent.
