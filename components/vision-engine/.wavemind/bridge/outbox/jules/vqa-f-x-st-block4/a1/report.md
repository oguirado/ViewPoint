# Report for vqa-f-x-st-block4 / attempt a1

## Source evidence
Read source from clone of repository `oguirado/vision-engine` at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
PROMPT-ID: `PROMPT-ID vqa-f-x-st-block4 a1 a2d43b7fa5696a06`
Nonce: `a2d43b7fa5696a06`

## Evidence answers
- **E0 (request_index 0)**: `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- **E1 (request_index 1)**: `            if by + 8 > H or bx + 8 > W:`
- **E2 (request_index 2)**: `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_block4.py`: Implemented 4x4 sub-tile block motion search algorithm that does not skip partial 4x4 blocks at frame edges. Enforces the Hard Edge Rule (`EDGE_RULE`) on candidate vectors. Implemented module-level `OPS` counter and `reset_ops()` function.
- `tests/test_v2x_st_block4.py`: Implemented comprehensive unit tests for `st_block4.py` covering caret moves, tile border crossings, text carriers, window-drag boxes, scrolls, typing, flat/unchanged tiles, non-multiple-of-8 frame heights, `max_d` limits, ambiguous flat background tie-breaking, and `OPS` counting/resetting.

## Test output observed
- `python3 -m unittest tests.test_v2x_st_block4`:
  ```
  ...........
  ----------------------------------------------------------------------
  Ran 11 tests in 0.125s

  OK
  ```
- `python3 -m unittest tests.test_v2proto_subtile`:
  ```
  .....
  ----------------------------------------------------------------------
  Ran 5 tests in 0.024s

  OK
  ```

- Harness options check:
  `python3 -m eval.v2eval.run postpasses --help` lists `--variant` and `--quick` options.
  Note on harness benchmark execution: Executing `eval.v2eval.run` requires multi-CPU core process pinning (`os.sched_setaffinity`), which is unavailable in the single-core VM sandbox container (`OSError: [Errno 22] Invalid argument`). The harness options `--variant` and `--quick` are present in the clone.

## Limitations
None.

## ABSENT
None.
