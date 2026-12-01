# Report jq1-a2-global-vector-out-of-range-alias / attempt a1

## Source evidence
Read files `visioncore/change.py` and `docs/spec/FLICKER_MOTION_DISCRIMINANT.md` at ref `bridge/integration` (commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`).

## Evidence answers
- E0: 2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec
- E1: def global_vector(y_cur, y_prev, s):  # @anchor:vc.s2.motion

## Changes
- `tests/test_jq1_a2_global_vector_range_alias.py`: Implemented characterization tests for `global_vector` search-range bounds and periodic-alias risk.
  - `test_periodic_alias_in_range`: Tests a 64x64 int16 luma plane with a period-16 square pattern translated by +20 pixels. Verifies that `global_vector` returns the in-range alias (4, 0) rather than (20, 0) or (0, 0), with zero shifted SAD and positive unshifted SAD satisfying the 3x cost improvement gate.
  - `test_nonperiodic_step_edge_out_of_range`: Tests a nonperiodic step edge translated 24 pixels. Verifies the returned vector cannot be (24, 0) because search is bounded by dmax = min(s, 64) = 16, and confirms the cost gate evaluates to (0, 0).
  - `test_sign_reflected_periodic_alias`: Tests translation by -20 pixels returning (-4, 0) to pin vector direction.
  - `test_tie_break_ordering`: Verifies tie-breaking order by cost, absolute displacement, and signed displacement.

## Test output observed
Executed in repository VM:
`python3 -m unittest tests.test_jq1_a2_global_vector_range_alias`

```
....
----------------------------------------------------------------------
Ran 4 tests in 0.003s

OK
```

## Limitations
- Timings measured in VM are VM benchmarks only, not MEASURED production figures.

## ABSENT
- No code modifications were made to sealed motion estimators or files outside the allowed write paths.
