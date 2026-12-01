# Report for vqa-f-langx-x1-rust-w5 / attempt a1

## Source evidence
Read repository at ref `bridge/integration` at observed commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`.
Evidence prompt line: `PROMPT-ID vqa-f-langx-x1-rust-w5 a1 e4125057f6bc1130`.

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def grid_params(W, H):`

## Changes
- `langx/x1/rust_w5/Cargo.toml`: Package configuration for library crate `langx_x1_rust_w5` with `rlib` and `cdylib` crate types and edition 2021.
- `langx/x1/rust_w5/Cargo.lock`: Generated lock file pinning dependencies.
- `langx/x1/rust_w5/.gitignore`: Excludes `target` directory from git tracking.
- `langx/x1/rust_w5/src/lib.rs`: Implementation of Kernel K1 (`repack_bgrx_to_rgb`), Kernel K2 (`damage_tiles`), SplitMix64, FNV-1a 64, and C ABI wrapper functions (`x1_repack`, `x1_damage`).
- `langx/x1/rust_w5/src/x1.h`: C header declaring C ABI signatures and return codes.
- `langx/x1/rust_w5/tests/conformance.rs`: Unit and integration tests for kernels, C ABI exports, edge cases, error codes, worked check, and fixture check handling.
- `langx/x1/rust_w5/README.md`: Documentation detailing compile/test status, LOC, test results, and VM command timings.
- `.wavemind/bridge/outbox/jules/vqa-f-langx-x1-rust-w5/a1/report.md`: Deliverable summary report.
- `.wavemind/bridge/outbox/jules/vqa-f-langx-x1-rust-w5/a1/result.json`: Deliverable JSON result object.

## Test output observed
- `cargo build`:
  ```
  Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.36s
  ```
- `cargo test`:
  ```
  running 8 tests
  test test_c_abi ... ok
  test test_rect_partial_bottom_row ... ok
  test test_errors ... ok
  test test_fixtures ... ok
  test test_repack_2x2_padded_and_untouched_padding ... ok
  test test_rect_x33_w0 ... ok
  test test_splitmix64_and_fnv1a64_pinned ... ok
  test test_worked_check_1920x1080_s32 ... ok

  test result: ok. 8 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
  ```

## Limitations
- Conformance fixtures in `langx/x1/fixtures` were absent, so the fixture conformance test printed `fixtures absent at langx/x1/fixtures` and skipped as required.

## ABSENT
- None.
