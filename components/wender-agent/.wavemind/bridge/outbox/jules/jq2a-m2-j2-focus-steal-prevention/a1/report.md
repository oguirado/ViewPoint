# Report: jq2a-m2-j2-focus-steal-prevention (a1)

## Source evidence
- Repository ref: `bridge/integration`
- Cloned commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Bound source files read:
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
- E0 (request_index 0): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e` (SHA-256 of `wender/act/actor.py`)
- E1 (request_index 1): `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}` (Line 1 of `wender/act/actor.py`)
- E2 (request_index 2): `cbe70dd2a7ab9028b5de525b6587a973c5fd74a6faaa9a022386f573c8e29e33` (SHA-256 of `wender/act/cdp_executor.py`)

## Changes
- Created `tests/test_jq2a_m2_j2_focus_steal_prevention.py`:
  - Defined fallback frozen dataclasses matching the canonical schema in `wender.perceive.session_registry`.
  - Implemented `ProposedFocusPolicy` contract harness to test Gate G M2 2: sibling target focus grant rejection, expired focus lease rejection, modal-blocked focus grant rejection, positive control with matching explicit grant, background-safe API independence, and negative mutant catching (`ignore_focus_token_mutant`).
  - Added production conformance tests probing `wender.act.focus_policy`, `wender.act.target_lock_registry`, and `run_ax_action` in `wender.act.cdp_executor` with individually scoped `@unittest.expectedFailure` when owner modules are absent.

## Test output observed
Execution of `python3 -m unittest tests.test_jq2a_m2_j2_focus_steal_prevention`:
```
......xx
----------------------------------------------------------------------
Ran 8 tests in 0.011s

OK (expected failures=2)
```
- Ordinary pass: 6 contract harness tests.
- Expected failures: 2 production conformance tests (due to absent owner modules `wender.act.focus_policy` and `wender.act.target_lock_registry`).
- Unexpected successes: 0.

## Limitations
- Owning implementation task_id `jq2a-m2-c2-focus-executor` (`wender.act.focus_policy` and `wender.act.target_lock_registry`) has not landed in this branch yet. Production tests are decorated with `@unittest.expectedFailure` via `_is_owner_present()` probing and will automatically run undecorated once landed.

## ABSENT
- `wender.act.focus_policy` (absent)
- `wender.act.target_lock_registry` (absent)
- `wender.perceive.session_registry` (absent)
