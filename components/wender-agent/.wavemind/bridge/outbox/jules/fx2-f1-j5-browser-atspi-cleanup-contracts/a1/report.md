# Report for fx2-f1-j5-browser-atspi-cleanup-contracts (attempt a1)

## Source evidence
Read source bound files at ref `bridge/integration` (observed commit `fa39d0605125690567277e7b01a6e0310dfdb94b`):
- `wender/perceive/browser.py`
- `wender/perceive/atspi.py`
- `wender/perceive/ax.py`
- `tests/test_jq1_a6_atspi_unknown.py`
- `tests/test_jq1_a6_ax_release.py`
- `tests/test_layers.py`

PROMPT-ID line copied verbatim: `PROMPT-ID fx2-f1-j5-browser-atspi-cleanup-contracts a1 31384d4caef9101c`.

## Evidence answers
- **E0 (request_index 0)**: `6fa06a7dceda7889b5a19211c2d7d80bc4f7b6bfa6c4d5d7054e495ac43b2342`
- **E1 (request_index 1)**: `# @module {"id":"wa.perceive.browser","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.ax","wa.state.schema","wa.js.inpage.viewport"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_fx2_f1_j5_browser_atspi_cleanup_contracts.py`: Created test suite containing claim-pinning unit tests covering browser `page_state` cleanup contracts and AT-SPI family-PID fallback and tree/rung semantics.
  - Test suite includes 12 unit tests:
    - 5 healthy control tests passing on unhardened code (testing successful execution with `with_boxes=True` and `with_boxes=False`, `no_pid`, `no_match`, and valid `by_family_pid` resolution).
    - 7 failing contract tests decorated with `@unittest.expectedFailure` naming fix `fx2-f1-ax-browser-atspi-hardening` (covering pruning failure cleanup, URL decoding failure cleanup, viewport decoding failure cleanup, `build_state` try..finally scope boundary, preservation of primary exception identity when cleanup fails, `n_children=None` unknown tree semantics, and negative `n_children` semantics).
- Deliverable files:
  - `.wavemind/bridge/outbox/jules/fx2-f1-j5-browser-atspi-cleanup-contracts/a1/result.json`: Formatted result JSON object.
  - `.wavemind/bridge/outbox/jules/fx2-f1-j5-browser-atspi-cleanup-contracts/a1/report.md`: Summary report.

## Test output observed
VM test run command:
`python3 -m unittest tests.test_fx2_f1_j5_browser_atspi_cleanup_contracts`

Output:
```
..x.x..xxxxx
----------------------------------------------------------------------
Ran 12 tests in 0.005s

OK (expected failures=7)
```
VM Timings: `real 0m0.441s`, `user 0m0.331s`, `sys 0m0.128s`.

## Limitations
None. All offline fake CDP and mocked AT-SPI tests ran cleanly in the VM environment without external services or frame files.

## ABSENT
None.
