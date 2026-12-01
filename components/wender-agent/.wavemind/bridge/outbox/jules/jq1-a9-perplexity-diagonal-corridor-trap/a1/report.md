# Report: jq1-a9-perplexity-diagonal-corridor-trap (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- PROMPT-ID line: `PROMPT-ID jq1-a9-perplexity-diagonal-corridor-trap a1 e1eef9921b26f299`
- Read bound sources:
  - `wender/act/cdp_executor.py`
  - `wender/perceive/ax.py`
  - `tests/test_cdp_executor.py`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `def run_ax_action(cdp, session_id, nodes, action, read_nodes,`

## Changes
- `tests/fixtures/sites/jq1_a9_perplexity_diagonal_corridor_trap.html`: Created a self-contained HTML and inline JS fixture replicating Perplexity menu items ("Focus", "Attach", "Writing" in child panel, inert challenge iframe with `srcdoc`).
- `tests/test_jq1_a9_perplexity_diagonal_corridor_trap.py`: Created test suite using stdlib `HTMLParser` to assert fixture role/name contracts, a stateful fake CDP adapter and read_nodes sequence modeling the diagonal corridor trap transition passing through waypoint (180, 250), asserting `run_ax_action` fails with `receipt["ok"] == 0`, `receipt["verified"] == 0`, `receipt["error"] == "expectation not satisfied"`, plus `unittest.expectedFailure` methods for absent modules (WP1-02, WP1-04, WP1-05).

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a9_perplexity_diagonal_corridor_trap`
- Output:
```
 xxx..
----------------------------------------------------------------------
Ran 5 tests in 0.004s (VM time)

OK (expected failures=3)
```
- Command: `python3 -m unittest discover -s tests -t .`
- Output:
```
 ..............................................sxxx.....xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 188 tests in 3.937s (VM time)

OK (skipped=10, expected failures=7)
```

## Limitations
- Timings reported above were measured in the VM and are VM timings, not MEASURED benchmark times.

## ABSENT
- Absent modules tested via `@unittest.expectedFailure` per WP1-02 (`wender.perceive.wait.wait_done`), WP1-04 (`wender.perceive.text.extract`), and WP1-05 (`wender.perceive.stopstate.detect`).
