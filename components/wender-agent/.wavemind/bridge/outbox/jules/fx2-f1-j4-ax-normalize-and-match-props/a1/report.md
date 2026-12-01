# Task fx2-f1-j4-ax-normalize-and-match-props Report (Attempt a1)

## Source evidence
- Bound ref: `bridge/integration`
- Cloned commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Bound source files read:
  - `wender/perceive/ax.py`
  - `tests/test_jq1_a6_escaped_byte_limit.py`
  - `tests/test_jq1_a6_match_telemetry.py`
  - `tests/test_ax.py`
  - `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`

## Evidence answers
- E0 (request_index 0): `ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7`
- E1 (request_index 1): `# @module {"id":"wa.perceive.ax","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`

## Changes
- Created `tests/test_fx2_f1_j4_ax_normalize_and_match_props.py`:
  - Tested `normalize_name` healthy control cases (whitespace collapsing, NFC normalization, pipe and backslash escaping for short strings).
  - Decorated cut-before-escape defects with `@unittest.expectedFailure` across pipe-only, backslash-only, multibyte, and decomposed combining mark inputs where escaping pushes UTF-8 bytes over `MAX_NAME_BYTES` (64).
  - Tested `_attrs_txt` healthy controls and declared undefined delimiter escaping as AUSENTE (S1-F12 review finding).
  - Tested `match` ladder levels L0 through L4 and tie flag logic.
  - Decorated defect S1-F8 with `@unittest.expectedFailure`, pinning the telemetry defect where `ladder_tried` candidate count (0) disagrees with receipt `candidates` count (1) during L2 fallback to `at_ord`.

## Test output observed
- Command executed in VM: `python3 -m unittest tests.test_fx2_f1_j4_ax_normalize_and_match_props`
- Timing (VM): `0.325s` real, `0.253s` user, `0.088s` sys
- Outcome: `Ran 9 tests in 0.003s OK (expected failures=5)`

## Limitations
- None.

## ABSENT
- Undefined attribute delimiter escaping in `_attrs_txt` (commas and equals inside attribute values are not escaped).
