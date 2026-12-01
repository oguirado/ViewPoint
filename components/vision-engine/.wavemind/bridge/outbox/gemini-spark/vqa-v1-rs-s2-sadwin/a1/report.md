# Task vqa-v1-rs-s2-sadwin Attempt a1 Report

## Source evidence
- `requested_ref`: `bridge/integration`
- `observed_commit`: `3832225fbbf78fba66f8493343705c7312ffac86`
- Read directly via git / filesystem at ref `bridge/integration`.

## Evidence answers
- E0 (request_index 0): `def _tile_sad_windows(y_cur, y_prev, c, s, tx, ty):`
- E1 (request_index 1): `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`

## Changes
- `rust/vqa_k_s2_sadwin/Cargo.toml`: Declared `vqa_k_s2_sadwin` package with `lib` and `bin` using edition 2021 and std only.
- `rust/vqa_k_s2_sadwin/Cargo.lock`: Generated cargo lockfile for reproducible offline build.
- `rust/vqa_k_s2_sadwin/.gitignore`: Ignored build output directory `target/`.
- `rust/vqa_k_s2_sadwin/src/lib.rs`: Implemented `_tile_sad_windows` bit-exact scalar reference twin and optimised kernel along with wrappers `tile_sad` and `tile_sad_clip`.
- `rust/vqa_k_s2_sadwin/src/main.rs`: Implemented binary process driver speaking little-endian protocol over stdin/stdout for op 0 (quit), op 1 (compute), and op 3 (bench).
- `rust/vqa_k_s2_sadwin/tests/conformance.rs`: Added hand-checked, empty-request, int16 extreme, and seeded SplitMix64 conformance tests.
- `tests/test_k_s2_sadwin.py`: Added Python integration tests checking binary execution against `visioncore/change._tile_sad_windows` for 16x16, 32x32, 1920x1080 frames, and border/non-multiple cases.
- `rust/vqa_k_s2_sadwin/README.md`: Documented protocol byte layout, 1080p SplitMix64 benchmark workload, and taskset pinning commands.

## Test output observed
```
running 6 tests
test test_empty_requests ... ok
test test_int16_extremes ... ok
test test_out_of_bounds_and_negative_tile_indices ... ok
test test_small_hand_checked_cases ... ok
test test_vectors_larger_than_tile_size ... ok
test test_seeded_random_conformance ... ok

test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

python3 -m unittest tests.test_k_s2_sadwin
..
----------------------------------------------------------------------
Ran 2 tests in 3.488s

OK
```

## Limitations
- None.

## ABSENT
- No missing specifications or required files.
