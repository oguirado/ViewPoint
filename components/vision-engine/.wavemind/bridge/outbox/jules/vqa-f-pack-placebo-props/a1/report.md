# Report: vqa-f-pack-placebo-props / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`
- PROMPT-ID: `PROMPT-ID vqa-f-pack-placebo-props a1 5069fb7a392092c0`
- SHA-256 of `visioncore/pack.py`: `8512d337dab2c41725000add5f669c715c2bf23fabcaba7c3c979ffa544ac2c9`
- Line 458 of `visioncore/pack.py`: `def _shift_tile(m, sx, sy, gw, gh):`

## Evidence answers
- E0 (request_index 0): `8512d337dab2c41725000add5f669c715c2bf23fabcaba7c3c979ffa544ac2c9`
- E1 (request_index 1): `def _shift_tile(m, sx, sy, gw, gh):`

## Changes
- `tests/test_pack_placebo_props.py`: Created property-based unit tests for toroidal placebo shift functions (`_shift_tile`, `_shift_id`, `_shift_box`, `_placebo`, `_roll_tiles`, `_regions_map`) in `visioncore/pack.py`. Tests use fixed random seeds 0 to 9, assert exact roundtrip identity properties, zero-shift identities, preservation of box dimensions, frame numbers, and ID kinds, region back-map inversion, and exact exception handling on negative edge cases.

## Test output observed
- `python3 -m unittest tests.test_pack_placebo_props`
```
............
----------------------------------------------------------------------
Ran 12 tests in 0.049s

OK
```
Return code: 0

- `python3 -m unittest tests.test_pack`
```
..............................
----------------------------------------------------------------------
Ran 30 tests in 7.341s

OK
```
Return code: 0

## Limitations
- None.

## ABSENT
- None.
