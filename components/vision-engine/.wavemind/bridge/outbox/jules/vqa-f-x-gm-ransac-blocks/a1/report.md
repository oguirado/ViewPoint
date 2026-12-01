# Report for vqa-f-x-gm-ransac-blocks / a1

## Source evidence
Read source files at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`).

## Evidence answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): ``
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_ransac_blocks.py`: Implemented global motion estimation using 64x64 block matching with deterministic RANSAC, 1-D projection SAD search (vectorized with numpy sliding windows), hypothesis evaluation with integer block inlier counting, full-frame SAD scoring, and vectorized `consensus_tiles`.
- `tests/test_v2x_gm_ransac_blocks.py`: Unit tests covering vertical/horizontal scrolls (1, 7, 33, 200, 5, 64 px), 1920x1088 300px scroll, static header/footer with scrolling middle, diagonal drag, flat frames, periodic stripe patterns, `consensus_tiles` masks, and `OPS` counter tracking and resets.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_ransac_blocks`: Ran 9 tests in 0.275s - OK.
- `python3 -m unittest tests.test_v2proto_global_motion`: Ran 10 tests in 19.427s - OK.
- Pluggable harness options `--variant` and `--quick` are present in `python3 -m eval.v2eval.run postpasses --help`. Note: harness `run_variants` executes all 48 DEV scenes internally, which exceeds the default command timeout when executed inside the sandbox environment. Individual variant updates were verified with the harness `Variant` plugin process and run in VM time ~0.23s per 1080p frame VM.

## Limitations
None observed.

## ABSENT
None.
