# Report: fx2-f5-j4-gm-v2-oracle-protocol-and-framing (attempt a1)

## Source evidence
- Repository `oguirado/vision-engine` at ref `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- Bound files read:
  - `eval/v2x/gm_v2_oracle.py`
  - `tests/test_jq1_a4_rust_gm_v2_conformance_gate.py`
  - `tests/test_jq1_a4_oracle_op2_and_error_arms.py`
  - `tests/test_jq1_a4_oracle_check_binary_mismatch_arms.py`
  - `rust/vqa_k_gm_proto/Cargo.toml`
  - `rust/vqa_k_gm_proto/src/lib.rs`
  - `rust/vqa_k_gm_proto/src/main.rs`
  - `rust/vqa_k_gm_proto/README.md`

## Evidence answers
- **E0 (request_index 0)**: `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
  - SHA-256 of `eval/v2x/gm_v2_oracle.py`.
- **E1 (request_index 1)**: `def encode_request(case: dict, op: int = 1) -> bytes:`
  - Verbatim line 232 of `eval/v2x/gm_v2_oracle.py`.

## Changes
- `tests/test_fx2_f5_j4_gm_v2_oracle_protocol_and_framing.py`: Created new test suite exercising native stdin framing rejection gaps (unknown and byte-swapped opcodes, partial op words, strict prefixes of op 1 and op 2 headers, complete prev frame but truncated cur frame, zero dimensions or tile size) and a negative contrast test with a valid small interleaved op sequence. Applied `@unittest.expectedFailure` naming owning fix `# fx2-f5-rust-vqa-k-gm-v2-conformance` in adjacent comments.

## Test output observed
- Command: `python3 -m unittest tests.test_fx2_f5_j4_gm_v2_oracle_protocol_and_framing`
  - Output: `Ran 6 tests in 0.023s; OK (expected failures=6)` (VM timing context).
- Command: `python3 -m unittest tests.test_jq1_a4_rust_gm_v2_conformance_gate`
  - Output: `Ran 5 tests in 1.419s; OK (expected failures=2)` (VM timing context).
- Command: `python3 -m unittest tests.test_jq1_a4_oracle_op2_and_error_arms tests.test_jq1_a4_oracle_check_binary_mismatch_arms`
  - Output: `Ran 14 tests in 29.450s; OK` (VM timing context).

## Limitations
- Native Rust binary `rust/vqa_k_gm_v2` is absent until implemented by task `fx2-f5-rust-vqa-k-gm-v2-conformance`. All 6 tests in the new test suite are decorated with `@unittest.expectedFailure` as required.

## ABSENT
- Native binary executable at `rust/vqa_k_gm_v2/target/release/vqa_k_gm_v2` is AUSENTE until task `fx2-f5-rust-vqa-k-gm-v2-conformance` lands.
