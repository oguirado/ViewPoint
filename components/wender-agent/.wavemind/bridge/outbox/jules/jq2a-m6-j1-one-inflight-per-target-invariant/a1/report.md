# Task Report: jq2a-m6-j1-one-inflight-per-target-invariant (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Mode: `vm_clone`
- Evidence token: `PROMPT-ID jq2a-m6-j1-one-inflight-per-target-invariant a1 0e58ec28476a111e`

## Evidence answers
- E0 (request_index 0): `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`
- E1 (request_index 1): `# JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)`
- E2 (request_index 2): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- E3 (request_index 3): `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`

## Changes
- `tests/test_jq2a_m6_j1_one_inflight_per_target_invariant.py`: Created test module implementing Gate G M6 1 (one-inflight-per-target invariant / INV-M6-2). Contains contract test harness, positive control for independent target dispatches and alias serialization, negative mutant for non-atomic check then claim, state history attempt identity checks, and owner probes with individually scoped `@expected_failure_if_owner_absent`.

## Test output observed
```
python3 -m unittest -v tests.test_jq2a_m6_j1_one_inflight_per_target_invariant

test_attempt_identity_counted_exactly_once_no_mutex_in_callbacks (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestGateGM61OneInflightPerTargetInvariant.test_attempt_identity_counted_exactly_once_no_mutex_in_callbacks)
Count each admitted attempt identity exactly once and verify no mutex held across callbacks. ... ok
test_negative_mutant_non_atomic_check_then_claim_violates_invariant (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestGateGM61OneInflightPerTargetInvariant.test_negative_mutant_non_atomic_check_then_claim_violates_invariant)
Negative mutant: non-atomic check then claim allows multiple inflight claims for same target. ... ok
test_positive_control_aliases_serialized_one_inflight (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestGateGM61OneInflightPerTargetInvariant.test_positive_control_aliases_serialized_one_inflight)
Gate G M6 1: Aliases of one canonical destination serialize to at most one inflight claim. ... ok
test_positive_control_independent_targets_dispatch_concurrently (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestGateGM61OneInflightPerTargetInvariant.test_positive_control_independent_targets_dispatch_concurrently)
Positive control: independent target destinations dispatch concurrently. ... ok
test_window_scheduler_export_and_symbol (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestWindowSchedulerOwnerContract.test_window_scheduler_export_and_symbol)
Owner contract probe: Export WindowScheduler from wender.act.window_scheduler. ... expected failure
test_window_scheduler_one_inflight_per_canonical_target_invariant (tests.test_jq2a_m6_j1_one_inflight_per_target_invariant.TestWindowSchedulerOwnerContract.test_window_scheduler_one_inflight_per_canonical_target_invariant)
Owner contract: Contended claims dispatch only once per canonical target destination. ... expected failure

----------------------------------------------------------------------
Ran 6 tests in 0.003s

OK (expected failures=2)
```

## Limitations
- The production owner module `wender.act.window_scheduler` (owning task `jq2a-m6-c1-window-scheduler`) and `wender.perceive.session_registry` have not yet landed in the repository. Owner tests are currently marked as expected failures and will pass once `WindowScheduler` lands.

## ABSENT
- `wender.act.window_scheduler` module is absent in the current repository ref `bridge/integration`.
