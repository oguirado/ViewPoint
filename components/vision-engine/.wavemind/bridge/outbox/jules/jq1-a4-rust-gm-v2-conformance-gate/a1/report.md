# Report: jq1-a4-rust-gm-v2-conformance-gate / a1

## Source evidence
- PROMPT-ID line: `PROMPT-ID jq1-a4-rust-gm-v2-conformance-gate a1 015c6409b2879b05`
- Cloned observed commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc` at ref `bridge/integration`.

## Evidence answers
- E0 (request_index 0): `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
- E1 (request_index 1): `def check_binary(path, module_name) -> dict:`

## Changes
- `tests/test_jq1_a4_rust_gm_v2_conformance_gate.py`:
  - Implemented executable path resolution for repo-relative `rust/vqa_k_gm_v2/target/release/vqa_k_gm_v2` with `VQA_K_GM_V2_BIN` override.
  - Added undecorated reference fixture sanity tests verifying background-40 explicit consensus tile mask properties and `large_dy_1088_1920` grid geometry (68x120 tile grid rather than prototype 34x60).
  - Added an undecorated fake binary server pipe conformance test validating the pipe protocol sequence (op 1, op 2 explicit consensus, op 2 large_dy, op 1, op 0) and response mask assertions.
  - Added `@unittest.expectedFailure` test method `test_d1_rust_gm_v2_oracle_conformance` (commented `# D1`) calling `oracle.check_binary` against `eval.v2x.gm_bands_hv`.
  - Added `@unittest.expectedFailure` test method `test_d1_rust_gm_v2_pipe_conformance` (commented `# D1`) executing bare little-endian op code pipe protocol and asserting mask equality, background tiles false, 68x120 grid dimensions, and byte-identical before/after op 1 responses.

## Test output observed
Command: `python3 -m unittest -v tests.test_jq1_a4_rust_gm_v2_conformance_gate`
Output (VM timing):
```
test_explicit_consensus_fixture_properties (tests.test_jq1_a4_rust_gm_v2_conformance_gate.TestFixtureSanityAndReference.test_explicit_consensus_fixture_properties)
Verify explicit consensus fixture with background 40 and textured block against gm_bands_hv. ... ok
test_fake_binary_pipe_conformance (tests.test_jq1_a4_rust_gm_v2_conformance_gate.TestFixtureSanityAndReference.test_fake_binary_pipe_conformance)
Verify pipe protocol sequence (op 1, op 2, op 1, op 0) against fake Python server. ... ok
test_large_dy_explicit_consensus_grid_dimensions (tests.test_jq1_a4_rust_gm_v2_conformance_gate.TestFixtureSanityAndReference.test_large_dy_explicit_consensus_grid_dimensions)
Verify 1088x1920 with s=16 produces 68x120 tile grid rather than prototype 34x60. ... ok
test_d1_rust_gm_v2_oracle_conformance (tests.test_jq1_a4_rust_gm_v2_conformance_gate.TestRustGMV2ConformanceGate.test_d1_rust_gm_v2_oracle_conformance) ... expected failure
test_d1_rust_gm_v2_pipe_conformance (tests.test_jq1_a4_rust_gm_v2_conformance_gate.TestRustGMV2ConformanceGate.test_d1_rust_gm_v2_pipe_conformance) ... expected failure

----------------------------------------------------------------------
Ran 5 tests in 1.287s (VM time)

OK (expected failures=2)
```

## Limitations
- Native `rust/vqa_k_gm_v2` implementation is currently absent in the repository corpus (Defect D1), so native binary conformance tests are marked with `@unittest.expectedFailure`.

## ABSENT
- `rust/vqa_k_gm_v2` directory and release binary `rust/vqa_k_gm_v2/target/release/vqa_k_gm_v2` are AUSENTE.
