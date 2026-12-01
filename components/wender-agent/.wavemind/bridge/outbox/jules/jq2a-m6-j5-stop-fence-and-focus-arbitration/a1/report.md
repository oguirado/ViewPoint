# Report for task jq2a-m6-j5-stop-fence-and-focus-arbitration / attempt a1

## Source evidence
- Clone observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Requested ref: `bridge/integration`
- Prompt ID nonce: `dca919d0ff4c3466`

## Evidence answers
- E0 (request_index 0): `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`
- E1 (request_index 1): `# JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)`
- E2 (request_index 2): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- E3 (request_index 3): `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1`

## Changes
- `tests/test_jq2a_m6_j5_stop_fence_and_focus_arbitration.py`: Added contract tests for Gate G M6 5 (STOP fences next send and focus serializes domains), including positive controls and expected failures for unmerged owner module `wender.act.window_scheduler.WindowScheduler`.

## Test output observed
- Command: `python3 -m unittest -v tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration`
- Output:
  ```
  test_fake_writer_fence_stops_sends (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestContractHarnessFixtures.test_fake_writer_fence_stops_sends) ... ok
  test_lock_order_rank_rejection_harness (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestContractHarnessFixtures.test_lock_order_rank_rejection_harness) ... ok
  test_record_dataclasses_frozen_and_fields (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestContractHarnessFixtures.test_record_dataclasses_frozen_and_fields) ... ok
  test_check_lock_order_rejects_reverse_ranks_without_hanging (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestStopFenceAndFocusArbitrationContract.test_check_lock_order_rejects_reverse_ranks_without_hanging) ... expected failure
  test_focus_policy_serializes_conflicting_domains_distinct_progress (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestStopFenceAndFocusArbitrationContract.test_focus_policy_serializes_conflicting_domains_distinct_progress) ... expected failure
  test_sent_work_retains_claim_across_stop (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestStopFenceAndFocusArbitrationContract.test_sent_work_retains_claim_across_stop) ... expected failure
  test_stop_fences_next_send_and_cleanup_attempts (tests.test_jq2a_m6_j5_stop_fence_and_focus_arbitration.TestStopFenceAndFocusArbitrationContract.test_stop_fences_next_send_and_cleanup_attempts) ... expected failure

  ----------------------------------------------------------------------
  Ran 7 tests in 0.002s

  OK (expected failures=4)
  ```
- Summary: 3 ordinary passes, 4 expected failures, 0 unexpected successes.

## Limitations
- Owning implementation task `jq2a-m6-c1-window-scheduler` (`wender.act.window_scheduler`) is not yet landed on `bridge/integration`.

## ABSENT
- `wender.act.window_scheduler` (owning implementation module)
