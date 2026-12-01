# Task Report: jq1-a8-c11-workflow-unit-promotion-and-md (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Prompt ID / Nonce: `PROMPT-ID jq1-a8-c11-workflow-unit-promotion-and-md a1 20f617151932431b`
- Bound source files read:
  - `wender/remember/skills.py`
  - `wender/remember/store.py`
  - `docs/spec/WA_S3_REMEMBER_CONTRACTS.md`

## Evidence answers
- **E0 (request_index 0)**: `8ceed31ad25d9bb16c5fa27bdb932ff455f139c5a1a1bd2b5b967158012c1535`
- **E1 (request_index 1)**: `def admit(skill):`

## Changes
- `tests/test_jq1_a8_c11_workflow_unit_promotion_and_md.py`: Created future-contract regression tests for C-11 workflow unit promotion target thresholds and Markdown rendering/parsing features under defect D-A8-13.
  - Contains a passing positive control test (`support_n=3`, `min_err=0`) verifying current `admit` behavior.
  - Contains separate expected-failure test methods (`@unittest.expectedFailure` with defect comments) for C-11 target rejection thresholds (`support_n=2, min_err=0` and `support_n=3, min_err=-1`).
  - Contains an expected-failure test method (`@unittest.expectedFailure` with defect comments) for Markdown roundtrip features (`render_skill_md` and `parse_skill_md` on `wender.remember.skills`) asserting non-pixel, deterministic, field- and Unicode-preserving behavior.
- `.wavemind/bridge/outbox/jules/jq1-a8-c11-workflow-unit-promotion-and-md/a1/result.json`: Bridge result payload.
- `.wavemind/bridge/outbox/jules/jq1-a8-c11-workflow-unit-promotion-and-md/a1/report.md`: Task report deliverable.

## Test output observed
Command: `python3 -m unittest tests.test_jq1_a8_c11_workflow_unit_promotion_and_md`
Output:
```
x.xx
----------------------------------------------------------------------
Ran 4 tests in 0.002s

OK (expected failures=3)
```

VM timing: VM 0.002s execution time.

Command: `python3 -m unittest discover -s tests -t .`
Output:
```
..............................................sx.xx...xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 187 tests in 3.992s

OK (skipped=10, expected failures=7)
```

## Limitations
- Proposed C-11 promotion thresholds (`support_n >= 3`, `min_err >= 0`) and Markdown functions (`render_skill_md`, `parse_skill_md`) are missing in production code (`wender/remember/skills.py`). Test regressions are marked as expected failures for defect D-A8-13 per specification.

## ABSENT
- Production implementation of `render_skill_md` and `parse_skill_md` on `wender.remember.skills`.
- Production enforcement of C-11 promotion thresholds in `admit`.
