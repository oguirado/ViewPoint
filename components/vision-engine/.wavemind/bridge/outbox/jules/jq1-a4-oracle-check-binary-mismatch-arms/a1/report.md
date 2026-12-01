# Report: jq1-a4-oracle-check-binary-mismatch-arms (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Method: cloned fresh repository in VM at ref `bridge/integration`.

## Evidence answers
- **E0 (request_index 0)**: `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
- **E1 (request_index 1)**: `def check_binary(path, module_name) -> dict:`

## Changes
- `tests/test_jq1_a4_oracle_check_binary_mismatch_arms.py`:
  - Created adversarial test module with synthetic binary helper script launched via `sys.executable`.
  - Helper reads op 1 framing (h, w, max_d, k_top, s header + prev/cur bytes), computes expected using `eval.v2x.gm_bands_hv`, emits 29-byte response header + mask, and exits on op 0.
  - Implemented single-field mutants on first conformance case (`case_count == 0`): `status`, `has_gm`, `dx`, `dy`, `score`, `gh`, `gw`.
  - Ensured dimension mutants (`gh`, `gw`) emit exactly `gh * gw` bytes so that stream alignment and framing are preserved for subsequent cases.
  - Implemented `dx_and_score` mutant testing precedence order (`dx` wins over `score`).
  - Added assertions for `all_pass=False`, `total_cases=71`, `passed_cases=70`, case 0 mismatch details (`first_mismatch`, `expected`, `actual`), and cases 1..70 passing.
  - Added test verifying clean helper passes all 71 cases.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a4_oracle_check_binary_mismatch_arms`
- Result:
```
.........
----------------------------------------------------------------------
Ran 9 tests in 27.951s

OK
```
- Timing context: Executed in VM environment (VM timing).

## Limitations
- None.

## ABSENT
- None.
