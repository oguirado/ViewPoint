# Task Report: jq1-a8-state-key-injectivity (a1)

## Source evidence
- Read `wender/remember/program_map.py`, `wender/remember/store.py`, and `docs/spec/WA_S3_REMEMBER_CONTRACTS.md` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` (cloned from ref `bridge/integration`).
- Verified prompt instruction evidence line: `PROMPT-ID jq1-a8-state-key-injectivity a1 558aec18c26fedd0`.

## Evidence answers
- E0 (request_index 0): `50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e`
- E1 (request_index 1): `def state_key(screen_fp, ax_stable_sha):`

## Changes
- `tests/test_jq1_a8_state_key_injectivity.py`:
  Created adversarial test suite covering D-A8-01 (falsey/hyphen state component key collapse) and D-A8-02 (embedded colon key collapse) marked with `@unittest.expectedFailure`, alongside a passing negative control test asserting `StoreCorrupt` with `"node identity conflict"` when duplicate keys contain conflicting raw identity fields.
- `.wavemind/bridge/outbox/jules/jq1-a8-state-key-injectivity/a1/result.json`:
  Created structured deliverable json adhering to bridge-result-v1 schema.
- `.wavemind/bridge/outbox/jules/jq1-a8-state-key-injectivity/a1/report.md`:
  Created task report deliverable detailing evidence, changes, and test output.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a8_state_key_injectivity`
  Result: `Ran 3 tests in 0.005s; OK (expected failures=2)`
- Command: `python3 -m unittest discover -s tests -t .`
  Result: `Ran 186 tests in 1.612s; OK (skipped=10, expected failures=6)`
- VM timing: Completed in VM environment.

## Limitations
- No limitations encountered.

## ABSENT
- None.
