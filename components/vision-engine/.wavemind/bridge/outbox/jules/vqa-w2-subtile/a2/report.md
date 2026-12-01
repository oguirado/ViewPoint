# Report for Task vqa-w2-subtile / attempt a2

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e8ad46ddf464a93506e6c86567476c859e3bb7d0`
- Evidence binding: `PROMPT-ID vqa-w2-subtile a2 f13335378216afac; commit e8ad46ddf464a93506e6c86567476c859e3bb7d0`

## Evidence answers
- E0 (request_index 0): `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- E1 (request_index 1): `            if by + 8 > H or bx + 8 > W:`

## Changes
- `eval/v2proto_subtile.py`:
  - Updated 8x8 block iteration to explicitly process partial blocks at image right and bottom edges instead of skipping them when `bx + 8 > W` or `by + 8 > H`.
  - Added an uncovered background check so target tiles containing only uncovered background in `cur_luma` are not claimed as MOVED.
  - Added a minimum-evidence rule requiring at least 8 changed foreground pixels in the neighborhood for thin structures.
  - Enforced that every changed pixel in the target tile is explained by the translation `(dx, dy)`.
- `tests/test_v2proto_subtile.py`:
  - Added regression test cases reproducing false-positive patterns: exposed bottom tile after a move, uncovered background behind a moved element, 1-2 px wide caret next to text, and glyph change of similar shape.
  - Kept all existing tests green.
- `.wavemind/bridge/outbox/jules/vqa-w2-subtile/a2/result.json`: Canonical result metadata for task `vqa-w2-subtile` / attempt `a2`.
- `.wavemind/bridge/outbox/jules/vqa-w2-subtile/a2/report.md`: Deliverable report detailing evidence answers, changes, and test results.

## Test output observed
- Command: `python3 -m unittest tests/test_v2proto_subtile.py`
  - Exit code: 0
  - Output:
    ```
    .........
    ----------------------------------------------------------------------
    Ran 9 tests in 0.074s

    OK
    ```
  - Execution timing: 0.074s (VM timing)
- Command: `python3 -m unittest discover -s tests -p 'test_v2proto*.py'`
  - Exit code: 0
  - Output:
    ```
    ...................
    ----------------------------------------------------------------------
    Ran 25 tests in 45.687s

    OK
    ```
  - Execution timing: 45.687s (VM timing)

## Limitations
- Measured on host by conductor on sealed gui_synth DEV split; synthetic reproductions built locally in unit tests.

## ABSENT
- None.
