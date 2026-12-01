# Report for Task fx2-f5-j5-gm-v2-differential-fuzz (attempt a1)

## Source evidence
- PROMPT-ID: PROMPT-ID fx2-f5-j5-gm-v2-differential-fuzz a1 c61a786bcf9acdb2
- Bound git ref: `bridge/integration`
- Observed git commit: `9d4187d27a28cc9ffef279c7aa2cf274fb53889e`

## Evidence answers
- **E0 (request_index 0)**: `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
- **E1 (request_index 1)**: `def expected(module_name, case: dict) -> tuple:`

## Changes
- `tests/test_fx2_f5_j5_gm_v2_differential_fuzz.py`:
  - Created post-fix sparse-scene differential fuzz test suite.
  - Defined 50 fresh deterministic frame pairs derived from master seed `0xF5F52026` across 6 categories: sparse quadrant page translations, sub-tile shifts, identical/flat frames, top/bottom clock distractors, competing moving blocks, and odd dimensions with partial tiles.
  - Implemented independent whole-real-tile pixel-loop consensus mask generator `compute_consensus_mask_pixel_loop` for explicit Op 2 vector verification.
  - Implemented unit tests asserting exact translation vectors/zero scores, competing scene refusal, and independent pixel loop agreement against `eval.v2x.gm_bands_hv`.
  - Implemented native differential fuzzing class `TestNativeDifferentialFuzz` decorated with `@unittest.expectedFailure` citing dependent task ID `# fx2-f5-rust-vqa-k-gm-v2-conformance` as the native Rust binary is currently absent in the workspace.

## Test output observed
```
MASTER_SEED: 0xF5F52026 (4126482470)
 ....x
----------------------------------------------------------------------
Ran 5 tests in 10.578s

OK (expected failures=1)
```

## Limitations
- The native binary `rust/vqa_k_gm_v2/target/release/vqa_k_gm_v2` is absent until task `fx2-f5-rust-vqa-k-gm-v2-conformance` is delivered. `TestNativeDifferentialFuzz` is decorated with `@unittest.expectedFailure` citing that task ID.

## ABSENT
- None.
