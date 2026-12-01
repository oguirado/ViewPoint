# Report for vqa-f-x-st-projlocal / attempt a1

## Source evidence
Read source from clone of repository `oguirado/vision-engine` on branch `bridge/integration` at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141` (`3fd3d461ec75dc1055db79f7a1eb8f37a81e80ff` observed in task JSON metadata).
`PROMPT-ID vqa-f-x-st-projlocal a1 4d8b5fd9813d9111`

## Evidence answers
- **E0 (request_index 0)**: `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- **E1 (request_index 1)**: `            if by + 8 > H or bx + 8 > W:`
- **E2 (request_index 2)**: `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_projlocal.py`: Implemented the local separable projections sub-tile motion variant algorithm `subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d)` following the API, exact EDGE_RULE hard rule, OPS counter (`OPS`), `reset_ops()` function, and module docstring documenting algorithm and OPS units.
- `tests/test_v2x_st_projlocal.py`: Implemented comprehensive unit tests built in memory covering:
  - 2x16 caret moving 12 px right inside a 32 px tile
  - Caret crossing a tile border
  - 3-tile wide text carrier moving 5 px
  - Window-drag box moving 4 and 2 px
  - Scroll whose exposed bottom tile contains new content returning None
  - Typing step returning None
  - Flat tiles and unchanged tiles returning None
  - Frames whose height is not a multiple of 8
  - `max_d` boundary checks
  - Ambiguous flat-background cases
  - OPS counter behavior (increasing and resetting)

## Test output observed
- `python3 -m unittest tests.test_v2x_st_projlocal`: Returned code 0 (11 tests passed in 0.031s).
- `python3 -m unittest tests.test_v2proto_subtile`: Returned code 0 (5 tests passed in 0.024s).

Harness evaluation run:
`taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_projlocal --quick 24`
Harness output numbers (labelled VM):
- Status VM: FAILED
- Error VM: `per-frame budget exceeded (includes startup for initialization)`
- Frame calls VM: 152
- Module SHA256 VM: `d6d0094807efc8b62fc90239dc11d6fb4ef8768ee912019454737d35c731257d`

## Limitations
- Python 1D projection searching over all 2D pixel slices per displacement candidate can exceed strict per-frame initialization time budgets on large scenes when implemented purely in uncompiled Python without native acceleration.

## ABSENT
- None.
