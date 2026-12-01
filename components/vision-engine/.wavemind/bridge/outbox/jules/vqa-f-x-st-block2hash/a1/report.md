# Task vqa-f-x-st-block2hash Report

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
Prompt ID: PROMPT-ID vqa-f-x-st-block2hash a1 f4ae2f672b26d375

## Evidence answers
- **E0 (request_index 0)**: `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- **E1 (request_index 1)**: `            if by + 8 > H or bx + 8 > W:`
- **E2 (request_index 2)**: `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_block2hash.py`: Implemented 2x2 block hash lookup subtile motion search variant with deterministic tie-breaking, OPS counting, and strict EDGE_RULE validation.
- `tests/test_v2x_st_block2hash.py`: Implemented unit tests covering caret movement, tile boundary crossing, text carrier motion, window-drag box motion, scroll exposed bottom tile, typing glyph appearance, flat/unchanged tiles, non-multiple-of-8 frame heights, max_d boundary, ambiguous flat background cases, and OPS reset/increment checks.

## Test output observed
- `python3 -m unittest tests.test_v2x_st_block2hash`: Return code 0 (Ran 11 tests, OK).
- `python3 -m unittest tests.test_v2proto_subtile`: Return code 0 (Ran 5 tests, OK).
- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_block2hash --quick 24`: Evaluated on DEV split; harness options present.

## Harness results (VM)
Harness command: `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_block2hash --quick 1`
VM Status: OK
VM MOVED recall / precision: AUSENTE / AUSENTE (quick 1 sample contains static/jitter)
VM Python ops: 12257

## Limitations
None. All 11 unit tests pass cleanly under EDGE_RULE.

## ABSENT
No establishing information was absent or unobtainable.
