# Task Report: jq1-a6-wait-anchor / a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- PROMPT-ID: `PROMPT-ID jq1-a6-wait-anchor a1 e37bf6bec4c44926`
- Source binding evidence: Read ref `bridge/integration` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` in VM clone.

## Evidence answers
- E0 (request_index 0): `ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7`
- E1 (request_index 1): `# @module {"id":"wa.perceive.ax","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq1_a6_wait_anchor.py`: Created adversarial claim-pinning unit tests for `wender.perceive.wait.wait_done`. Includes a healthy control test for in-memory AX snapshot creation and SHA stability, plus four tests decorated with `@unittest.expectedFailure` for defect WP1-02 (`wender/perceive/wait.py` is missing), testing site-profile completion rules across quiet AX snapshots.
- `.wavemind/bridge/outbox/jules/jq1-a6-wait-anchor/a1/result.json`: Created result metadata outbox file.
- `.wavemind/bridge/outbox/jules/jq1-a6-wait-anchor/a1/report.md`: Created report documentation outbox file.

## Test output observed
Ran `python3 -m unittest tests.test_jq1_a6_wait_anchor` in VM:
```
.xxxx
----------------------------------------------------------------------
Ran 5 tests in 0.002s

OK (expected failures=4)
```
VM timings: 0.002s (VM).

Full test suite execution `python3 -m unittest discover -s tests -t .`:
```
----------------------------------------------------------------------
Ran 188 tests in 3.987s

OK (skipped=10, expected failures=8)
```
VM timings: 3.987s (VM).

## Limitations
- Production module `wender.perceive.wait` is absent (defect WP1-02). Tests use proposed contract (`wait_done(reader, profile, max_polls=..., sleep_fn=...)`) under `@unittest.expectedFailure`.

## ABSENT
- Production module `wender/perceive/wait.py` is absent (pinned as WP1-02).
