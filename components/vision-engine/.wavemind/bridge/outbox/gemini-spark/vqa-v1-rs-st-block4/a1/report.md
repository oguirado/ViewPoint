# Report vqa-v1-rs-st-block4 / attempt a1

## Source evidence
Read files at ref `bridge/integration` (`commit 2817d0bf3147a54da94c605b4753b8badb179ed8`):
- `eval/v2x/st_block4.py`
- `eval/v2x/README.md`
- `tests/test_v2x_st_block4.py`
- `visioncore/layout.py`
- `langx/x1/host/README.md`

## Evidence answers
- E0: `"""Sub-tile motion search variant using 4x4 block search for V2 claim-only post-pass.`
- E1: `6792a12f88368956ad62ace50444abfaf2fa214c91463176efec606818ff60ce`

## Changes
- `rust/vqa_k_st_block4/Cargo.toml`: Created Cargo.toml for standalone Rust crate `vqa_k_st_block4` (std-only).
- `rust/vqa_k_st_block4/.gitignore`: Ignore build target directory.
- `rust/vqa_k_st_block4/src/lib.rs`: Implemented grid_params calculation, scalar twin `subtile_motion_scalar`, optimized kernel `subtile_motion_opt`, and batch evaluator `subtile_motion_batch`.
- `rust/vqa_k_st_block4/src/main.rs`: Implemented binary stdin/stdout IPC protocol CLI (ops 0, 1, 3).
- `rust/vqa_k_st_block4/tests/conformance.rs`: Added unit tests and seeded random conformance checks between scalar twin and optimized route.
- `eval/v2x/st_block4_rs.py`: Added V2EVAL2 variant adapter module speaking to `vqa_k_st_block4` binary via subprocess pipe.
- `tests/test_k_st_block4.py`: Added Python test suite verifying binary protocol, missing binary ImportError handling, and bit-exact outputs on RAM generated fixtures.
- `rust/vqa_k_st_block4/README.md`: Documented binary protocol byte layout, SplitMix64 0x5EED benchmark workload, and taskset pinning command.

## Test output observed
- `cargo build --release --offline --manifest-path rust/vqa_k_st_block4/Cargo.toml && cargo test --release --offline --manifest-path rust/vqa_k_st_block4/Cargo.toml` -> Passed 4 tests.
- `python3 -m unittest tests.test_k_st_block4` -> Passed 4 tests.

## Limitations
None.

## ABSENT
None.
