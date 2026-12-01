# Task Report: jq1-a7-hover-centre / attempt a1

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit**: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- **Source reading mode**: `vm_clone`
- **Evidence prompt line**: `PROMPT-ID jq1-a7-hover-centre a1 70fda1dfbbc12f69`

## Evidence answers
- **E0 (request_index 0)**: `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- **E1 (request_index 1)**: `OPS = ("click", "focus", "type", "select")`

## Changes
- **`tests/test_jq1_a7_hover_centre.py`**: Created test module specifying the absent WP1-03 hover operation as a test-first contract through `run_ax_action` using `op: hover` and target node box `[10, 20, 100, 40]`. Includes `FakeCdp` recording transport double, `FakeReader` state toggling on mouseMoved to (60, 40), a test marked `@unittest.expectedFailure` asserting hover behavior and constraints (single move, no clicks, correct session, state verification), and a nominal control test outside expected failure verifying unchanged expanded state failure.
- **`.wavemind/bridge/outbox/jules/jq1-a7-hover-centre/a1/result.json`**: Created task result JSON deliverable following `bridge-result-v1` schema and canonical formatting.
- **`.wavemind/bridge/outbox/jules/jq1-a7-hover-centre/a1/report.md`**: Created task report deliverable detailing execution, evidence, and test output.

## Test output observed
```
python3 -m unittest tests.test_jq1_a7_hover_centre
.x
----------------------------------------------------------------------
Ran 2 tests in 0.001s

OK (expected failures=1)
```

Full repository test runner output:
```
python3 -m unittest discover -s tests -t .
..............................................s.x...xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 185 tests in 1.560s

OK (skipped=10, expected failures=5)
```

## Limitations
- Timings measured in VM sandbox environment (VM).
- WP1-03 hover functionality is asserted via `@unittest.expectedFailure` as a test-first contract prior to implementation landing in `wender/act/cdp_executor.py`.

## ABSENT
- None.
