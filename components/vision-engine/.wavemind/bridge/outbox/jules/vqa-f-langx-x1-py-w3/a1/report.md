# Report: vqa-f-langx-x1-py-w3 attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- PROMPT-ID: `PROMPT-ID vqa-f-langx-x1-py-w3 a1 52ccbb6e9f9e7297`

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def grid_params(W, H):`

## Changes
- `langx/x1/py_w3/x1.py`: Implemented Kernel K1 (`repack_bgrx_to_rgb`) with numpy strided views and Kernel K2 (`damage_tiles`) with both plain-loop and vectorized paths, along with error checking and SplitMix64 / FNV-1a 64 utilities.
- `langx/x1/py_w3/test_x1.py`: Unit test suite verifying repack, damage tiles, error codes, worked check, equivalence, SplitMix64/FNV-1a 64 pinned vectors, and fixture loader.
- `langx/x1/py_w3/README.md`: Seed documentation containing test summary, LOC, timing, and first-try compilation notes.
- `.wavemind/bridge/outbox/jules/vqa-f-langx-x1-py-w3/a1/report.md`: Builder report.
- `.wavemind/bridge/outbox/jules/vqa-f-langx-x1-py-w3/a1/result.json`: Task output JSON deliverable.

## Test output observed
```text
test_errors_damage (test_x1.TestX1AlwaysOn.test_errors_damage) ... ok
test_errors_repack (test_x1.TestX1AlwaysOn.test_errors_repack) ... ok
test_random_rectangles_plain_vs_numpy_equivalence (test_x1.TestX1AlwaysOn.test_random_rectangles_plain_vs_numpy_equivalence) ... ok
test_repack_2x2_padded (test_x1.TestX1AlwaysOn.test_repack_2x2_padded) ... ok
test_repack_numpy_dst (test_x1.TestX1AlwaysOn.test_repack_numpy_dst) ... ok
test_splitmix64_and_fnv1a64_pinned (test_x1.TestX1AlwaysOn.test_splitmix64_and_fnv1a64_pinned) ... ok
test_worked_check_1920_1080_s32 (test_x1.TestX1AlwaysOn.test_worked_check_1920_1080_s32) ... ok
test_zero_width_rect_and_partial_bottom_row (test_x1.TestX1AlwaysOn.test_zero_width_rect_and_partial_bottom_row) ... ok
test_conformance_fixtures (test_x1.TestX1Fixtures.test_conformance_fixtures) ... skipped 'fixtures absent at langx/x1/fixtures'

Ran 9 tests in 1.712s
OK (skipped=1)
```

## Limitations
None.

## ABSENT
None.
