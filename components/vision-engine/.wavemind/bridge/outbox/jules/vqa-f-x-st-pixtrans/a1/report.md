# Report for task vqa-f-x-st-pixtrans / attempt a1

## Source evidence
Cloned repository `oguirado/vision-engine` at ref `bridge/integration`, commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`.
Read bound files at ref `bridge/integration`:
- `eval/v2proto_subtile.py`
- `tests/test_v2proto_subtile.py`
- `eval/v2eval/postpass.py`
- `eval/v2eval/run.py`
- `visioncore/layout.py`
- `eval/gui_synth/scenes.py`

## Evidence answers
- E0 (request_index 0): `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- E1 (request_index 1): `            if by + 8 > H or bx + 8 > W:`
- E2 (request_index 2): `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_pixtrans.py`: Implemented sub-tile motion algorithm variant `st_pixtrans` with exact pixel translation matching changed pixels, candidate vector generation from bounding box offsets and raster-ordered changed pixel pairings (up to 16), candidate vector testing, hard edge/tile equality rule enforcement, `OPS` counter, and `reset_ops()`.
- `tests/test_v2x_st_pixtrans.py`: Implemented 11 unit tests covering carets moving right, crossing tile borders, text carriers, window-drag boxes, scroll exposed bottom tiles returning None, typing steps with new glyphs returning None, flat/unchanged tiles returning None, non-multiple-of-8 frame heights, max_d boundary checks, ambiguous flat-background cases, and OPS counter resets.

## Test output observed
1. `python3 -m unittest tests.test_v2x_st_pixtrans`:
```
...........
----------------------------------------------------------------------
Ran 11 tests in 1.337s

OK
```
Return code: 0.

2. `python3 -m unittest tests.test_v2proto_subtile`:
```
.....
----------------------------------------------------------------------
Ran 5 tests in 0.026s

OK
```
Return code: 0.

3. Harness evaluation run: `python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_pixtrans --quick 24`:
Leaderboard output (labelled VM):
- Variant `st=eval.v2x.st_pixtrans`: Status `FAILED`, Error `per-frame budget exceeded (includes startup for initialization)` (VM).
- Variant `st=eval.v2proto_subtile`: Status `FAILED`, Error `per-frame budget exceeded (includes startup for initialization)` (VM).
- Variant `gm=eval.v2proto_global_motion`: Status `OK`, MOVED recall/precision `93938/96893 / 187876/188673` (VM).
- Variant `fl=eval.v2proto_flicker`: Status `OK`, MOVED recall/precision `61686/96893 / 123372/124169` (VM).

## Limitations
- On scenes with large numbers of changed tiles under harness Python opcode tracing (`sys.settrace`), pure Python subtile motion searches exceed the 1000 ms per-frame budget limit unless accelerated with C/native extensions.

## ABSENT
- No missing inputs or unestablished dependencies.
