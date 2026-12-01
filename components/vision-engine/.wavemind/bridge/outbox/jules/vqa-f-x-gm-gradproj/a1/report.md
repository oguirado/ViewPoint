# Report: Global Motion Variant (`eval/v2x/gm_gradproj.py`)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- PROMPT-ID nonce: `b8122a8c7319b641`

## Evidence answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): `` (empty line without line terminator)
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_gradproj.py`:
  - Implemented competing global motion estimation variant using gradient projections.
  - Computes integer gradient magnitude (`|dx| + |dy|`) and projects along row and column axes.
  - Subtracts integer mean and performs coarse-to-fine decimation search (decimation factors 8, 4, 2, 1) using SAD on zero-mean projections.
  - Verifies candidate 3x3 (dx, dy) pairs with full-resolution integer SAD.
  - Rejects alias / ambiguous / periodic frames by returning `None`.
  - Implemented vectorized `consensus_tiles(prev_luma, cur_luma, s, dx, dy)` returning boolean tile mask following `EDGE_RULE`.
  - Exposed module-level `OPS` counter and `reset_ops()`.
  - Stated performance target in docstring: `TARGET: At most 16.7 ms per 1920x1088 frame.`

- `tests/test_v2x_gm_gradproj.py`:
  - Unit tests covering textured vertical/horizontal scrolls, 1088p 300px scroll, static header/footer with scrolling middle, diagonal window drag, flat frames returning `None`, periodic stripe patterns, `consensus_tiles` edge rule masks, `OPS` counting and reset, and `max_d` search bounds.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_gradproj`:
  ```
  Ran 9 tests in 0.852s
  OK
  ```
- `python3 -m unittest tests.test_v2proto_global_motion`:
  ```
  Ran 10 tests in 20.386s
  OK
  ```

- Harness execution (`taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_gradproj --quick 24`):
  - `gm=eval.v2x.gm_gradproj`:
    - Status: `OK`
    - MOVED recall / precision: `0/1 / AUSENTE` (VM)
    - FLICKER recall / precision: `0/1 / 0/1` (VM)
    - mv_exact: `0/1` (VM)
    - False relabel ppm: `0` (VM)
    - Silent miss ppm: `434725` (VM)
    - Python ops: `17373199` (VM)

## Limitations
- On sparse text or low-gradient scenes, gradient projections reduce signal power compared to raw luma projections.
- Decimation factor 8 might skip small isolated features if gradient energy is concentrated in sub-pixel or narrow regions.

## ABSENT
- None.
