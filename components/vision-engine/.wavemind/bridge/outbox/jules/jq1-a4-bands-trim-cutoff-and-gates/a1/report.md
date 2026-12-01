# Report for Task jq1-a4-bands-trim-cutoff-and-gates / Attempt a1

## Source evidence
- PROMPT-ID: `PROMPT-ID jq1-a4-bands-trim-cutoff-and-gates a1 688cfe462ff10d7f`
- Cloned commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc` at ref `bridge/integration`
- Bound source files read:
  - `eval/v2x/gm_bands_hv.py`
  - `tests/test_v2x_gm_bands_hv.py`
  - `tests/test_v2x_gm_bands_hv_adversarial.py`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `def _joint_sad(cur, prev, cutoff):`

## Changes
- Created `tests/test_jq1_a4_bands_trim_cutoff_and_gates.py` containing:
  1. `test_left_right_chrome_trim`: Verifies left/right static chrome trimming using `default_rng(407)` for 480x640 frame with static columns 0..47 and 592..639 and scrolling middle columns (shifted down by 12 with top 12 rows filled with noise), asserting displacement `(0, 12, 0)`.
  2. `test_joint_sad_cutoff_and_ops_accounting`: Verifies `_joint_sad` early exit behavior (`cutoff=100` yielding SAD 409600 and OPS 4096 vs `cutoff=None` yielding SAD 1638400 and OPS 16384) and the strictly greater boundary condition (`cutoff=409600` yielding SAD 819200 and OPS 8192).
  3. `test_alias_margin_perturbed_near_tie_rejection`: Verifies alias margin rejection (`None` at `max_d=16`) for a 64x64 period-8 vertical stripe image rolled by 8 with a deterministic single-pixel perturbation, contrasting with the unperturbed case `(0, 0, 0)`.
  4. `test_changed_tile_support_rejection_gate`: Verifies changed-tile support rejection (`None` at `max_d=32`) for a 160x160 flat background frame with a 64x64 translated textured region and a disjoint 96x64 independent noise region, measuring 44 changed 16x16 tiles and 20 matched 16x16 tiles (ratio 454 per 1000 < 600 per 1000).

## Test output observed
Command executed in VM:
`python3 -m unittest tests.test_jq1_a4_bands_trim_cutoff_and_gates`
Output observed:
```
....
----------------------------------------------------------------------
Ran 4 tests in 0.076s

OK
```

Full test suite execution:
`python3 -m unittest tests.test_v2x_gm_bands_hv tests.test_v2x_gm_bands_hv_adversarial tests.test_jq1_a4_bands_trim_cutoff_and_gates`
Output observed:
```
.....................
----------------------------------------------------------------------
Ran 21 tests in 1.282s

OK
```

Timing: All test execution times are VM timings.

## Limitations
None. All objectives and contract constraints were fully satisfied and verified.

## ABSENT
None.
