# Task Report: fx2-f1-j3-stopstate-wall-matrix / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- PROMPT-ID line: `PROMPT-ID fx2-f1-j3-stopstate-wall-matrix a1 2a7959025682d263`
- Bound source files read at ref `bridge/integration`:
  - `docs/spec/jq1_a6_perceive_primitives.md`
  - `tests/test_jq1_a6_perceive_primitives.py`
  - `tests/test_jq1_a6_stop_signals.py`

## Evidence answers
- E0 (request_index 0): `96a1d6732ab7207d84d345134fef2834acccd18e3a23a4818a32c8be0c7a7db5`
- E1 (request_index 1): `# JQ1 A6: proposed perception primitives`

## Changes
- `tests/test_fx2_f1_j3_stopstate_wall_matrix.py`: Created test suite covering:
  - Malformed AX tree combined independently with Google sorry URLs, Cloudflare HTML challenge headers, and HTTP 429 alone.
  - Visible, hidden-parent, and absent AX cues crossed with genuine challenge frame URLs, scripts, invisible widgets, and deceptive hosts.
  - Documented precedence order, evidence locality, URL sanitization (stripping userinfo, query, fragment), and unchanged input objects.
  - Retained login, cookie consent, and generic verify near-miss negative controls.
  - Rejection of script/frame conflation and malformed-AX suppression mutants.
  - Collection-safe method-local imports of `from wender.perceive.stopstate import detect` decorated with `@unittest.expectedFailure` naming fix `fx2-f1-perceive-wait-text-stopstate`.
  - Healthy control tests for fixture structures and helpers without expected failure decorators.

## Test output observed (VM)
Ran acceptance gate in VM:
```text
$ python3 -m unittest tests.test_fx2_f1_j3_stopstate_wall_matrix
......xxxxxxxxxxxxxxxxxxx
----------------------------------------------------------------------
Ran 25 tests in 0.005s

OK (expected failures=19)
```

Timing: VM time 0.005s.

## Limitations
- Synthetic offline test fixtures used; no live browsers, frame files, network connections, or external services were used.

## ABSENT
- Production implementation of `wender.perceive.stopstate.detect` is absent from the repository in this task batch (pinned as expected failures for fix `fx2-f1-perceive-wait-text-stopstate`).
