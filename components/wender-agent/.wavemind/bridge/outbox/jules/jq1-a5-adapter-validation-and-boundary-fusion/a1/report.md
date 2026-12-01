# Report: jq1-a5-adapter-validation-and-boundary-fusion (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- PROMPT-ID: `PROMPT-ID jq1-a5-adapter-validation-and-boundary-fusion a1 a2e60e0d8cd49111`
- Nonce: `a2e60e0d8cd49111`

## Evidence answers
- **E0 (request_index 0)**: `b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c`
- **E1 (request_index 1)**: `    def __init__(self, tile=16, threshold=8):`
- **E2 (request_index 2)**: `    if not _is_int(dpr_ppm) or dpr_ppm <= 0:`

## Changes
- Created `tests/test_jq1_a5_adapter_validation_and_boundary_fusion.py`:
  - `test_fake_vision_engine_param_validation`: Validates `tile` (0, -4, True) and `threshold` (-1, False) parameter checks raise `ValueError`.
  - `test_fake_vision_engine_non_frame_inputs`: Validates `screen_identity` and `changed_regions` raise `ValueError` on non-`Frame` inputs (including `None`).
  - `test_threshold_zero_guard_total_diff`: Validates `FakeVisionEngine(tile=16, threshold=0)` on identical frames (returns empty `[]`) vs tile with RGB diff (returns changed region), guarding the `total_diff > 0` check.
  - `test_fuse_regions_validation_attacks`: Tests `fuse_regions` input validation for `dpr_ppm` (0, True), state without `nodes` list, schema-keyed invalid state (raising `schema.StateError`), non-dict region, bool/float coordinates, and negative width/height (raising `ValueError`).
  - `test_zero_area_boundary_fusion_and_touching_nodes`: Tests zero-area regions, touching node boundary at x=10 (0 hits, unmatched region 0), 1px inward shift (positive overlap hit), zero-width regions, and zero-height regions.

## Test output observed
```
python3 -m unittest tests.test_jq1_a5_adapter_validation_and_boundary_fusion
.....
----------------------------------------------------------------------
Ran 5 tests in 0.003s

OK
```

All repository tests (`python3 -m unittest discover -s tests -t .`) also passed (188 tests, OK).

## Limitations
- None.

## ABSENT
- None.
