# Task Report: jq1-a6-escaped-byte-limit (attempt a1)

## Source evidence
- Read files directly from local VM clone of `oguirado/wender-agent` at ref `bridge/integration` (commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).
- Bound source files read:
  - `wender/perceive/ax.py`
  - `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`
  - `tests/test_ax.py`
- Prompt ID verbatim: `PROMPT-ID jq1-a6-escaped-byte-limit a1 98e4b84a8fbf8c93`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `wender/perceive/ax.py`: `ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7`
- **E1 (request_index 1)**: Verbatim line 59 of `wender/perceive/ax.py`: `def normalize_name(raw):`

## Changes
- `tests/test_jq1_a6_escaped_byte_limit.py`: Created adversarial claim-pinning unit tests for `wender.perceive.ax.normalize_name`.
  - Added healthy control test methods (`test_healthy_control_short_string`, `test_healthy_control_escaped_short_string`).
  - Added test methods decorated with `@unittest.expectedFailure` for defect `defect normalize_name cut-before-escape` (`test_defect_normalize_name_cut_before_escape_64_pipes`, `test_defect_normalize_name_cut_before_escape_multibyte_and_pipes`, `test_defect_normalize_name_cut_before_escape_64_backslashes`).
- `.wavemind/bridge/outbox/jules/jq1-a6-escaped-byte-limit/a1/result.json`: Bridge result metadata deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a6-escaped-byte-limit/a1/report.md`: Task report deliverable.

## Test output observed
```
python3 -m unittest tests.test_jq1_a6_escaped_byte_limit
xxx..
----------------------------------------------------------------------
Ran 5 tests in 0.012s

OK (expected failures=3)
```

Full test suite execution:
```
python3 -m unittest discover -s tests -t .
Ran 188 tests in 1.405s
OK (skipped=10, expected failures=7)
```

## Limitations
- Did not modify `wender/perceive/ax.py` as per exclusive write paths instructions; tests mark known defect under `@unittest.expectedFailure`.

## ABSENT
- No missing information or unestablished requirements.
