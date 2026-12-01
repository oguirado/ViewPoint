# Report for Task jq1-a8-replay-predicates-and-min-runs (Attempt a1)

## Source evidence
- Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).
- Inspected bound source files:
  - `wender/learn/replay.py`
  - `wender/remember/skills.py`
  - `wender/state/schema.py`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `wender/learn/replay.py`:
  `971b388126a4f188c292e8173e7863abea17029b5839faf021b9cce9f57573e6`
- **E1 (request_index 1)**: Line 35 of `wender/learn/replay.py`:
  `def _eval_expect(expect, post_state):`

## Changes
- `tests/test_jq1_a8_replay_predicates_and_min_runs.py`:
  Created test suite for D-A8-08 predicate evaluations in `replay._eval_expect` and minimum-run requirements in `replay_and_admit`.
  - Added fixtures built via `schema.build_state` for states with/without heading "Done" and button, wrong role ("button" named "Done"), and missing text ("heading" named "Welcome").
  - Added tests for `_eval_expect`: `node_absent` dictionary and list forms, `text_contains` string `"Done"`, role heading with text `"Done"`, role heading with contains `"Done"`, role heading with name `"Done"`, role-only predicate `{"role": "heading"}`, wrong-role negative, missing-text negative, and non-dict predicate handling.
  - Added tests for `replay_and_admit`: checkpoint `after: 0` with a driver returning a bare state dictionary, valid 2-run replay admission, failed predicate rejection raising `SkillRejected`.
  - Added `@unittest.expectedFailure` methods for `runs=0` (raw `IndexError`), `runs=-1` (raw `IndexError`), and `runs=1` (single-run stability hole for driver diverging on run 2) asserting `SkillRejected` before driver actions.
- `.wavemind/bridge/outbox/jules/jq1-a8-replay-predicates-and-min-runs/a1/result.json`: Deliverable task result record.
- `.wavemind/bridge/outbox/jules/jq1-a8-replay-predicates-and-min-runs/a1/report.md`: Deliverable summary report.

## Test output observed
VM timing: 0.007s (VM)
Running `python3 -m unittest -v tests.test_jq1_a8_replay_predicates_and_min_runs`:
```
test_checkpoint_after_zero_and_bare_state_dict (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_checkpoint_after_zero_and_bare_state_dict) ... ok
test_failed_checkpoint_predicate_raises_skill_rejected (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_failed_checkpoint_predicate_raises_skill_rejected) ... ok
test_min_runs_negative_one_rejected (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_min_runs_negative_one_rejected) ... expected failure
test_min_runs_one_rejected_single_run_stability_hole (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_min_runs_one_rejected_single_run_stability_hole) ... expected failure
test_min_runs_zero_rejected (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_min_runs_zero_rejected) ... expected failure
test_node_absent_dict_matching_and_absent (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_node_absent_dict_matching_and_absent) ... ok
test_node_absent_list_matching_and_absent (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_node_absent_list_matching_and_absent) ... ok
test_non_dict_predicate (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_non_dict_predicate) ... ok
test_text_contains_missing_text_negative (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_missing_text_negative) ... ok
test_text_contains_role_heading_with_contains_done (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_role_heading_with_contains_done) ... ok
test_text_contains_role_heading_with_name_done (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_role_heading_with_name_done) ... ok
test_text_contains_role_heading_with_text_done (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_role_heading_with_text_done) ... ok
test_text_contains_role_only_predicate (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_role_only_predicate) ... ok
test_text_contains_string_done (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_string_done) ... ok
test_text_contains_wrong_role_negative (tests.test_jq1_a8_replay_predicates_and_min_runs.TestReplayPredicatesAndMinRuns.test_text_contains_wrong_role_negative) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.007s

OK (expected failures=3)
```

Running full suite `python3 -m unittest discover -s tests -t .`:
Ran 198 tests in 1.416s, OK (skipped=10, expected failures=7).

## Limitations
- None.

## ABSENT
- Nothing could not be established.
