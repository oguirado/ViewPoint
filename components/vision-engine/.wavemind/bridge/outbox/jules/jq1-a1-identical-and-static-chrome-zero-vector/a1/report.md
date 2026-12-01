# Task Report: jq1-a1-identical-and-static-chrome-zero-vector

## Source evidence
- Requested ref: `bridge/integration`
- Commit actually observed/cloned: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files examined at ref `bridge/integration`:
  - `eval/v2x/gm_bands_hv.py`
  - `eval/v2eval/postpass.py`
  - `visioncore/desc.py`
  - `visioncore/grid.py`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- Created `tests/test_jq1_a1_identical_and_static_chrome_zero_vector.py`:
  - Implemented unit test `test_identical_and_static_chrome_zero_vector` pinned according to task requirements.
  - Generated RAM uint8 RGB frame `(128, 160, 3)` using `np.random.default_rng(1010)`.
  - Computed luma using `luma_of_padded(rgb)`.
  - Asserted `estimate_global_motion(luma, luma, max_d=100)` returns `(0, 0, 0)`.
  - Asserted `consensus_tiles(luma, luma, s=16, dx=0, dy=0)` is a boolean array and entirely `False`.
  - Constructed `Grid(160, 128)`, baseline tile descriptors via `describe(rgb, grid)`, and `PostPass(grid)`.
  - Updated `PostPass` twice with the same frame.
  - Asserted no new MOVED claims (`cls == 3` / class deviations) or nonzero motion vectors (`mv_dx`, `mv_dy`) exist on the second frame across all variants (`baseline`, `global_motion`, `flicker`, `subtile`, `combined`).

## Test output observed
- Command executed in VM:
  `python3 -m unittest tests.test_jq1_a1_identical_and_static_chrome_zero_vector`
- Execution result:
```
.
----------------------------------------------------------------------
Ran 1 test in 0.082s

OK
```
- Timing label: VM timing 0.082s (VM, not MEASURED).

## Limitations
- None.

## ABSENT
- None.
