# Task Report: vqa-v1-rs-gm-proto / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `d20324f24d9c345d694769556d58a3b74b0b4560`
- Evidence string: `PROMPT-ID vqa-v1-rs-gm-proto a1 79ba7b4fe123f363; read bound files at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `def estimate_global_motion(prev_luma, cur_luma, max_d, k_top=16):`
- E1 (request_index 1): `8f9f86fb8fea4ffb5b2a25b26d84aaa4a8e7ea63f506bb464a5d516da84cd506`

## Changes
- `rust/vqa_k_gm_proto/Cargo.toml`: Created standalone Rust package `vqa_k_gm_proto` with library and binary target, using std Rust only.
- `rust/vqa_k_gm_proto/Cargo.lock`: Generated Cargo lock file.
- `rust/vqa_k_gm_proto/.gitignore`: Ignored `target/` build directory.
- `rust/vqa_k_gm_proto/src/lib.rs`: Implemented bit-exact global motion estimation algorithm (`estimate_global_motion`) and tile consensus (`consensus_tiles`) along with scalar twin functions matching `eval/v2proto_global_motion.py`.
- `rust/vqa_k_gm_proto/src/main.rs`: Implemented binary stdin/stdout little-endian IPC protocol supporting Op 0 (quit), Op 1 (compute), Op 2 (explicit consensus), and Op 3 (bench workload timing).
- `rust/vqa_k_gm_proto/tests/conformance.rs`: Implemented Rust unit tests with small hand-checked cases and SplitMix64 seeded random cases comparing optimized kernel to scalar twin.
- `eval/v2x/gm_proto_rs.py`: Implemented V2EVAL2 variant adapter connecting to persistent Rust binary over pipe with frame caching and clear `ImportError` on missing binary.
- `tests/test_k_gm_proto.py`: Implemented Python unit test suite verifying byte-exact output equivalence between Python reference and Rust binary/adapter across frame borders, non-multiple tile sizes, tile sizes 16/32, flat frames, and a 1080p workload generated in RAM.
- `rust/vqa_k_gm_proto/README.md`: Documented protocol byte layout, SplitMix64 seed `0x5EED` 1080p timing workload, and host pinned `taskset -c 2-4` timing command.

## Test output observed
- `cargo build --release --offline --manifest-path rust/vqa_k_gm_proto/Cargo.toml`: Finished successfully.
- `cargo test --release --offline --manifest-path rust/vqa_k_gm_proto/Cargo.toml`: 4 unit tests passed cleanly (`test_grid_params`, `test_scalar_equals_fast`, `test_hand_checked_small_cases`, `test_seeded_random_cases_scalar_equals_fast`).
- `python3 -m unittest tests.test_k_gm_proto`: 6 unit tests passed cleanly (`test_1080p_case`, `test_flat_frames`, `test_frame_borders`, `test_missing_binary_raises_import_error`, `test_small_non_multiple_tile_size`, `test_tile_sizes_16_and_32`).
- `python3 -m unittest tests.test_v2proto_global_motion`: 10 unit tests passed cleanly.
- Diagnostic 1080p timing workload in VM: median ~1.86 s (VM).

## Limitations
None.

## ABSENT
Nothing.
