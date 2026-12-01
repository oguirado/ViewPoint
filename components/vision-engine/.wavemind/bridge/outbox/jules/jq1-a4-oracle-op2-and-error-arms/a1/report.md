# Task Report: jq1-a4-oracle-op2-and-error-arms / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Source read mode: `vm_clone`
- Evidence: `PROMPT-ID jq1-a4-oracle-op2-and-error-arms a1 2ab567f149ae0584`

## Evidence answers
- **E0 (request_index 0)**: `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
- **E1 (request_index 1)**: `def encode_request(case: dict, op: int = 1) -> bytes:`

## Changes
- `tests/test_jq1_a4_oracle_op2_and_error_arms.py`: Added unit test module for the A4 oracle wire contract, including op 2 request framing (explicit and default dx/dy), op 0 request encoding, op 2 response decoding across multiple input types (`bytes`, `bytearray`, and a limited chunk stream reader), truncation `RuntimeError` arms for op 1 and op 2, and unsupported op `ValueError` arms (ops 3, 7, -1).

## Test output observed
```
$ python3 -m unittest tests.test_jq1_a4_oracle_op2_and_error_arms
.....
----------------------------------------------------------------------
Ran 5 tests in 0.058s

OK
```

## Limitations
None.

## ABSENT
Nothing.
