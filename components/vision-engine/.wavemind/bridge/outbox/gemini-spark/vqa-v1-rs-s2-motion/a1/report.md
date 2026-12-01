# Builder Report: vqa-v1-rs-s2-motion / attempt a1

## Source Evidence
Read bound source files from repository `oguirado/vision-engine` at ref `bridge/integration` (commit `77457e8dcf9bdafe3c43701426ca880ce5ea340d`):
- `visioncore/change.py`
- `docs/spec/S2_CLASSIFY_SPEC.md`
- `eval/results/rt0d02/PROFILE_AFTER.json`
- `langx/x1/host/README.md`

## Evidence Answers
- **E0 (request_index 0)**: `def global_vector(y_cur, y_prev, s):  # @anchor:vc.s2.motion`
- **E1 (request_index 1)**: `def _islands(mask):`

## Changes
- **`rust/vqa_k_s2_motion/Cargo.toml`**: Crate manifest for the `vqa_k_s2_motion` library and binary (edition 2021, Rust std-only).
- **`rust/vqa_k_s2_motion/Cargo.lock`**: Generated lockfile for offline cargo builds.
- **`rust/vqa_k_s2_motion/.gitignore`**: Ignores `target` directory.
- **`rust/vqa_k_s2_motion/README.md`**: Documents the stdin/stdout binary protocol layout, the 1080p SplitMix64 seed 0x5EED RAM timing workload, and host command to time pinned with `taskset -c 2-4`.
- **`rust/vqa_k_s2_motion/src/lib.rs`**: Implements bit-exact S2 motion functions (`axis_shift`, `global_vector`, `tile_sums`, `islands`, `island_vector`) along with scalar twin implementations and unit tests asserting twin vs optimized equality.
- **`rust/vqa_k_s2_motion/src/main.rs`**: Implements stdin/stdout binary protocol (op 0 quit, op 1 compute request, op 3 bench request).
- **`rust/vqa_k_s2_motion/tests/conformance.rs`**: Conformance unit tests with small hand-checked cases and seeded random cases comparing the optimized route to the scalar twin.
- **`tests/test_k_s2_motion.py`**: Python integration test locating release binary, generating RAM-only fixed-seed numpy fixtures (frame borders, non-multiple tile sizes, tile sizes 16/32, 1080p case), verifying byte-exact output parity with Python reference, and failing when binary is missing.

## Test Output Observed
- `cargo build --release --offline` in `rust/vqa_k_s2_motion`: SUCCESS
- `cargo test --release --offline` in `rust/vqa_k_s2_motion`: SUCCESS (5 passed across lib and conformance tests)
- `python3 -m unittest tests.test_k_s2_motion`: SUCCESS (Ran 1 test in 0.232s, OK)
- Missing binary test with `VQA_K_S2_MOTION_BIN=/nonexistent/binary`: FAILED as expected with `AssertionError: Release binary missing...`

## Limitations
- VM timing labelled as VM, host decides final performance.

## ABSENT
- No missing items or unestablished parameters encountered.
