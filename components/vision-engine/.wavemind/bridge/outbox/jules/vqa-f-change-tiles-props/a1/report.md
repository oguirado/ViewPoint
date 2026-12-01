# Task Report: vqa-f-change-tiles-props (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`
- Reading mode: `vm_clone`
- Evidence binding: `PROMPT-ID vqa-f-change-tiles-props a1 a2b29d4f85a4176a; read commit 39e5427d60e86aa86a58fcb3f373e7e027f72ccb on branch jules-11754864025253126935-13704e0b at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- E1 (request_index 1): `def _popcount(a):`

## Changes
- `tests/test_change_tiles_props.py`: Written property test suite with fixed `np.random.default_rng` seeds 0..7 testing vectorized S2 change kernels (`_popcount`, `_as_tiles`, `_axis_shift`, `_tile_sums`, `_morton_xy`, `_tile_sad_windows`, `_tile_sad`, `_tile_sad_clip`, `_islands`) against pure-Python reference loop implementations. Includes explicit edge/negative cases per function.

## Test output observed
- Command 1: `python3 -m unittest tests.test_change_tiles_props`
  - Return code: 0
  - Output: Ran 9 tests in 0.127s (OK)
- Command 2: `python3 -m unittest tests.test_change tests.test_change_fix tests.test_rt0_d02`
  - Return code: 0
  - Output: Ran 60 tests in 74.289s (OK)
- Timings measured in VM environment.

## Limitations
- None.

## ABSENT
- No establish failures. All evidence requests and bound files were successfully inspected.
