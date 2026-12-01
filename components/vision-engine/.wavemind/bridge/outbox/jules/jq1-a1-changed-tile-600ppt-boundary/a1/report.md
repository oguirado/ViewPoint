# Report for task jq1-a1-changed-tile-600ppt-boundary / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Cloned HEAD commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files read:
  - `eval/v2x/gm_bands_hv.py`
  - `tests/test_v2x_gm_bands_hv.py`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- Created `tests/test_jq1_a1_changed_tile_600ppt_boundary.py`:
  - Implemented boundary test pinning the nonzero-SAD 600-ppt changed-tile consensus gate in `estimate_global_motion`.
  - Used `np.random.default_rng(1515)` to generate 160x160 uint8 frames `prev` and `cur` (shifted down 16 rows with independently generated exposed top rows).
  - Constructed acceptance case (800 ppt support) by flipping 1 pixel (`xor 1`) in each of 18 distinct overlap tiles in row-major order.
  - Constructed rejection case (400 ppt support) by flipping 1 pixel (`xor 1`) in each of 54 distinct overlap tiles in row-major order.
  - Added independent tile support counter `count_tile_support` confirming 72/90 matched tiles (800 ppt) and 36/90 matched tiles (400 ppt).
  - Verified `estimate_global_motion(prev, cur_acc, max_d=48)` returns `(0, 16, positive integer score)` and `estimate_global_motion(prev, cur_rej, max_d=48)` returns `None`.
  - Added docstrings stating these test cases straddle the 600-ppt threshold rather than measuring exact equality at 600 ppt.
- Created deliverables `.wavemind/bridge/outbox/jules/jq1-a1-changed-tile-600ppt-boundary/a1/result.json` and `.wavemind/bridge/outbox/jules/jq1-a1-changed-tile-600ppt-boundary/a1/report.md`.

## Test output observed
VM test execution:
```
python3 -m unittest tests.test_jq1_a1_changed_tile_600ppt_boundary
.
----------------------------------------------------------------------
Ran 1 test in 0.044s

OK
```

All 11 tests in `tests.test_v2x_gm_bands_hv` and `tests.test_jq1_a1_changed_tile_600ppt_boundary` pass in 0.441s in VM.

## Limitations
- None.

## ABSENT
- None.
