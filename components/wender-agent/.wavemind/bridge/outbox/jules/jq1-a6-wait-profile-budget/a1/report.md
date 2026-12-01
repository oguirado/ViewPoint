# Report: Task jq1-a6-wait-profile-budget (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- PROMPT-ID: `PROMPT-ID jq1-a6-wait-profile-budget a1 93f30bf503c302e1`

## Evidence answers
- E0 (request_index 0): `ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7`
- E1 (request_index 1): `# @module {"id":"wa.perceive.ax","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq1_a6_wait_profile_budget.py`:
  Created claim-pinning unit tests for `wender.perceive.wait.wait_done`. Includes:
  - Healthy control test cases (`test_healthy_control_fixture_recipe_sha_sequence`, `test_healthy_control_profile_rules_contract`) verifying in-memory AX snapshot fixtures and proposed rule schema offline without `unittest.expectedFailure`.
  - Defect-pinning test cases (`test_profile_a_completes_on_poll_3`, `test_profile_b_blocks_when_stop_button_present`, `test_profile_b_completes_on_poll_4_when_stop_button_absent`, `test_never_settling_sequence_terminates_at_max_polls_4`) decorated with `@unittest.expectedFailure` due to defect WP1-02 (`wender/perceive/wait.py` is AUSENTE).
- `.wavemind/bridge/outbox/jules/jq1-a6-wait-profile-budget/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/jq1-a6-wait-profile-budget/a1/report.md`: Task execution report.

## Test output observed
```
test_healthy_control_fixture_recipe_sha_sequence (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_healthy_control_fixture_recipe_sha_sequence)
Healthy control: Verifies fixture recipe sha relationships offline. ... ok
test_healthy_control_profile_rules_contract (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_healthy_control_profile_rules_contract)
Healthy control: Verifies profile rule structure and fake clock recording. ... ok
test_never_settling_sequence_terminates_at_max_polls_4 (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_never_settling_sequence_terminates_at_max_polls_4)
Defect WP1-02: Never-settling sequence terminates after max_polls=4 returning False. ... expected failure
test_profile_a_completes_on_poll_3 (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_profile_a_completes_on_poll_3)
Defect WP1-02: wait_done completes on poll 3 under Profile A. ... expected failure
test_profile_b_blocks_when_stop_button_present (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_profile_b_blocks_when_stop_button_present)
Defect WP1-02: wait_done blocks under Profile B when 'Stop' button is present. ... expected failure
test_profile_b_completes_on_poll_4_when_stop_button_absent (tests.test_jq1_a6_wait_profile_budget.TestWaitProfileBudget.test_profile_b_completes_on_poll_4_when_stop_button_absent)
Defect WP1-02: wait_done completes on poll 4 under Profile B when 'Stop' button is absent. ... expected failure

----------------------------------------------------------------------
Ran 6 tests in 0.002s (VM)

OK (expected failures=4)
```

## Limitations
- Production module `wender/perceive/wait.py` is absent (AUSENTE); production implementation is deferred until defect WP1-02 is resolved.
- VM timing: all test executions performed with fake clock mocks, recording zero wall-clock delay (labeled as VM timing).

## ABSENT
- None.
