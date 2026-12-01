## Source evidence

Read from ref `bridge/integration` at commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`:
- `docs/spec/jq1_a6_multiwindow_harvest.md`
- `docs/spec/jq1_a7_actor_safety_contract.md`
- `wender/act/actor.py`
- `wender/act/cdp_executor.py`
- `tests/test_jq1_a6_multiwindow_harvest.py`
- `tests/test_fx2_f1_j3_stopstate_wall_matrix.py`
- `tests/test_jq1_a6_stop_signals.py`
- `tests/test_jq1_a6_wait_profile_budget.py`
- `wender/perceive/cdp_pipe.py`

PROMPT-ID: PROMPT-ID jq2a-m6-j4-global-and-per-target-budget-governor a1 579b13b4631f8cc5

## Evidence answers

- **E0 (request_index 0)**: `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`
- **E1 (request_index 1)**: `# JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)`
- **E2 (request_index 2)**: `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`

## Changes

- `tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py`:
  Created test file with reference contract harness and production conformance tests for `wender.act.budget_governor.BudgetGovernor` and `Reservation`.
  - Implemented reference controls and mutant test suite verifying atomic global/per-target budget admission, race conditions on last available credit, duplicate cancellation non-double-refund rules, retry credit consumption, and uncertain sent attempt non-refund guarantees.
  - Implemented production conformance tests probing `wender.act.budget_governor` with dynamic `owner_expected_failure` decorator to automatically transition from expectedFailure when the owning task implementation lands.

## Test output observed

Command:
`python3 -m unittest tests.test_jq2a_m6_j4_global_and_per_target_budget_governor`

Output:
```
xxxx........
----------------------------------------------------------------------
Ran 12 tests in 0.003s

OK (expected failures=4)
```

Summary:
- 8 ordinary contract harness and mutant tests PASSED natively.
- 4 production conformance tests carried expectedFailure because `wender.act.budget_governor` is absent prior to owning task `jq2a-m6-c2-budget-governor`.
- 0 unexpected successes (XPASS).
- 0 failures.

## Limitations

- The production implementation `wender.act.budget_governor` is unmerged on branch `bridge/integration` and owned by task `jq2a-m6-c2-budget-governor`. Production conformance tests dynamically carry `expectedFailure` until the owner lands.

## ABSENT

- `wender.act.budget_governor` module was absent on checkout.
