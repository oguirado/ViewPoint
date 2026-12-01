## Source evidence
Read bound source files at ref `bridge/integration` (commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`):
- `docs/spec/jq1_a6_multiwindow_harvest.md`
- `docs/spec/jq1_a7_actor_safety_contract.md`
- `wender/act/actor.py`
- `wender/act/cdp_executor.py`
- `tests/test_jq1_a6_multiwindow_harvest.py`
- `tests/test_fx2_f1_j3_stopstate_wall_matrix.py`
- `tests/test_jq1_a6_stop_signals.py`
- `tests/test_jq1_a6_wait_profile_budget.py`
- `wender/perceive/cdp_pipe.py`

PROMPT-ID: `PROMPT-ID jq2a-m6-j3-deadline-edf-and-timeout-cancellation a1 016323f8ebe9b1c1`

## Evidence answers
- E0 (request_index 0): `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`
- E1 (request_index 1): `# JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)`
- E2 (request_index 2): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`

## Changes
- `tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py`:
  Created contract test suite for JQ2A M6 J3 testing deadline EDF scheduling, timeout cancellation, and quarantine rules. Implemented fallback frozen record definitions for cross-repository compatibility when `wender.perceive.session_registry` is absent, positive controls advancing fake absolute deadlines across lifecycle phases without reset, positive controls for unsent expiry emitting terminal refusal and refunding once, negative mutant controls forbidding reservation refunds on timeout post-send, and contract tests probing `WindowScheduler` and `BudgetGovernor` using individually scoped `expectedFailure` wrappers.

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation`
Output:
```
 xx......xxxxxxx
----------------------------------------------------------------------
Ran 15 tests in 0.003s

OK (expected failures=9)
```
6 tests passed (healthy controls, record structures, target kinds, sequence validation, fake absolute deadline progression, unsent expiry refusal/refund, negative mutant refund assertion).
9 tests were expected failures corresponding to unbuilt owner module/symbols (`WindowScheduler`, `BudgetGovernor`).
0 unexpected successes, 0 failures, 0 errors.

## Limitations
None.

## ABSENT
Nothing. All required sources and values were established.
