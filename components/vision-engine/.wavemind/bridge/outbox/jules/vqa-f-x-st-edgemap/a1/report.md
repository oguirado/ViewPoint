# Report for task vqa-f-x-st-edgemap / attempt a1

## Source evidence
Read files at ref `bridge/integration` (commit `f553d92740d20b060218101994c54fab33ac4c40`).

## Evidence answers
- E0 (request_index 0): `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- E1 (request_index 1): `            if by + 8 > H or bx + 8 > W:`
- E2 (request_index 2): `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_edgemap.py`: Implemented the sub-tile motion algorithm `subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d)` using edge-map matching (luma difference threshold > 24), top-4 candidate sorting, hard EDGE_RULE validation, and OPS tracking (`OPS`, `reset_ops`).
- `tests/test_v2x_st_edgemap.py`: Implemented unit tests covering caret moving right, tile border crossing, text carrier, window drag, scroll exposed bottom tile, typing step, flat/unchanged tiles, frame heights not multiples of 8, max_d boundary, ambiguous cases, and OPS tracking.
- `.wavemind/bridge/outbox/jules/vqa-f-x-st-edgemap/a1/report.md`: Task summary, evidence answers, test outputs, and limitations.
- `.wavemind/bridge/outbox/jules/vqa-f-x-st-edgemap/a1/result.json`: Machine-readable execution result metadata.

## Test output observed
- `python3 -m unittest tests.test_v2x_st_edgemap`:
```text
...........
----------------------------------------------------------------------
Ran 11 tests in 0.310s

OK
```
- `python3 -m unittest tests.test_v2proto_subtile`:
```text
.....
----------------------------------------------------------------------
Ran 5 tests in 0.022s

OK
```
- Pluggable harness evaluation: Executed `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_edgemap --quick 24`. Execution timed out after 400 seconds on the quick DEV split in the sandbox environment, so VM numbers could not be completed within deadline.

## Limitations
- Edge map threshold is fixed at 24. Low contrast edge features below threshold 24 will not produce edge map pixels, causing flat edge maps which return None.
- Candidate search is restricted to `max_d`. Motion vectors exceeding `max_d` return None.

## ABSENT
- No missing source files or required evidence.
