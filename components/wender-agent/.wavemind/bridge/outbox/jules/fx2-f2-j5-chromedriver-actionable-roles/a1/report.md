# Task Report: fx2-f2-j5-chromedriver-actionable-roles (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Evidence binding string: `PROMPT-ID fx2-f2-j5-chromedriver-actionable-roles a1 ef7ce7ad4a65f81e; read ref bridge/integration at commit 97a66e90c7b7886fefb9a969189363274b8f1213`
- Bound source files read:
  - `wender/learn/chrome_driver.py`
  - `wender/act/cdp_executor.py`
  - `tests/test_jq1_a9_chatgpt_candidate_actions_roles.py`
  - `tests/test_jq1_a9_google_ai_mode_combobox_enter.py`
  - `docs/spec/jq1_a9_offline_replicas_blueprint.md`

## Evidence answers
- **E0 (request_index 0)**: `de1c2d20f217f585f4647ec1a4e0c5a123e1fe9a8ae558f349cd6cdaffcc767f` (SHA-256 of `wender/learn/chrome_driver.py` at `bridge/integration`).
- **E1 (request_index 1)**: `    def candidate_actions(self, state):` (verbatim line 108 of `wender/learn/chrome_driver.py` at `bridge/integration`).

## Changes
- `tests/test_fx2_f2_j5_chromedriver_actionable_roles.py`:
  - Created new test module testing `ChromeDriver.candidate_actions` and `ChromeDriver.act` execution seams using offline RAM fixtures.
  - Tested exact candidate target sets across all `ax.ACTIONABLE_ROLES`, disabled states, duplicate names, and irreversible name classifications using role permutations and non-actionable node interleaving.
  - Decorated role coverage starvation in `candidate_actions` with `@unittest.expectedFailure` naming fix `fx2-f2-executor-actor-chromedriver`.
  - Tested `ChromeDriver.act` via `FakeCDP` adapter to verify backend IDs passed to DOM CDP methods, cleanup (`ax.release` / `Accessibility.disable`) on error, `ActionError` propagation, and `None` return on verified success.
- `.wavemind/bridge/outbox/jules/fx2-f2-j5-chromedriver-actionable-roles/a1/result.json`: Deliverable result JSON file.
- `.wavemind/bridge/outbox/jules/fx2-f2-j5-chromedriver-actionable-roles/a1/report.md`: Deliverable report Markdown file.

## Test output observed
Timing label: **VM**

Command executed:
`python3 -m unittest tests.test_fx2_f2_j5_chromedriver_actionable_roles`

Output:
```text
...x....
----------------------------------------------------------------------
Ran 8 tests in 0.255s

OK (expected failures=1)
```

## Limitations
- Candidate action role coverage starvation is decorated with `@unittest.expectedFailure` per task instructions as fix `fx2-f2-executor-actor-chromedriver` belongs to a separate fix task in this batch.
- Tests use offline RAM fixtures and simulated `FakeCDP` adapters rather than running external Chrome services or screenshot rendering.

## ABSENT
- None. All requested information and bound files were successfully accessed and verified.
