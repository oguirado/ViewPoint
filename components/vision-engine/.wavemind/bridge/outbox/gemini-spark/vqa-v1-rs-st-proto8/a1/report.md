# Task Report: vqa-v1-rs-st-proto8 / attempt a1

## Source evidence
Read source files from repository `oguirado/vision-engine` at reference `bridge/integration`:
- `eval/v2proto_subtile.py`
- `eval/v2x/README.md`
- `visioncore/layout.py`
- `tests/test_v2proto_subtile.py`
- `eval/v2eval/run.py`
- `langx/x1/host/README.md`

Source Binding Evidence:
`PROMPT-ID vqa-v1-rs-st-proto8 a1 e9e44f2e242fb2fe`

## Evidence answers
- E0 (request_index 0): `def subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d):`
- E1 (request_index 1): `f8e993937ceb4c4df3c06d8863662dd6ca4e04826aa0138a53387acd36400805`

## Changes
- `rust/vqa_k_st_proto8/Cargo.toml`: Standalone Rust crate configuration using standard library only (`edition = "2021"`), no external dependencies.
- `rust/vqa_k_st_proto8/Cargo.lock`: Generated lockfile for offline build verification.
- `rust/vqa_k_st_proto8/.gitignore`: Git ignore rule for build artifacts in `/target`.
- `rust/vqa_k_st_proto8/README.md`: Protocol specification, 1080p SplitMix64 PRNG timing workload documentation, and host timing execution command with CPU pinning.
- `rust/vqa_k_st_proto8/src/lib.rs`: Bit-exact subtile motion search algorithm (`subtile_motion`), scalar twin (`subtile_motion_scalar`), grid parameter calculations (`grid_params`), and lib equivalence unit tests.
- `rust/vqa_k_st_proto8/src/main.rs`: Persistent CLI server binary implementing stdin/stdout little-endian protocol for opcode 0 (quit), opcode 1 (compute request), and opcode 3 (benchmark request).
- `rust/vqa_k_st_proto8/tests/conformance.rs`: Conformance integration test suite containing hand-checked motion cases and seeded SplitMix64 PRNG random test cases asserting scalar twin equivalence.
- `eval/v2x/st_proto8_rs.py`: V2EVAL2 variant module adapter calling `vqa_k_st_proto8` through a persistent process pipe, raising `ImportError` if binary is missing.
- `tests/test_k_st_proto8.py`: Python integration test suite verifying binary execution, adapter conformance against `eval/v2proto_subtile.py`, missing binary failure behavior, and RAM-only fixed seed test cases.

## Test output observed
1. Rust build & test:
```text
running 1 test
test tests::test_lib_scalar_vs_opt_equivalence ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

running 6 tests
test test_conformance_noise_free_bg ... ok
test test_conformance_caret_moving_right ... ok
test test_conformance_move_crossing_tile_boundary ... ok
test test_conformance_shape_change ... ok
test test_conformance_word_moving_down ... ok
test test_conformance_seeded_random_twin_verification ... ok

test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s
```

2. Python integration test:
```text
python3 -m unittest tests.test_k_st_proto8
...
----------------------------------------------------------------------
Ran 3 tests in 0.414s

OK
```

3. Python subtile reference test:
```text
python3 -m unittest tests.test_v2proto_subtile
.........
----------------------------------------------------------------------
Ran 9 tests in 0.041s

OK
```

## Limitations
None. All requested native kernel operations, scalar twin equivalence tests, protocol handling, and adapter requirements were implemented and verified.

## ABSENT
None.
