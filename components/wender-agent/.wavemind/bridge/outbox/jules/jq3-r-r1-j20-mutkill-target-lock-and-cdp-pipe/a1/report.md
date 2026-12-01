# Report: jq3-r-r1-j20-mutkill-target-lock-and-cdp-pipe (Attempt a1)

## Source evidence
Read files at ref `bridge/integration` (commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`):
- `wender/act/target_lock_registry.py`
- `wender/perceive/cdp_pipe.py`

## Evidence answers
- **E0 (request_index 0)**: `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`
- **E1 (request_index 1)**: `    if type(value) is not int or value < 0:`

## Changes
- Created `tests/test_jq3_r_r1_j20_mutkill_target_lock_and_cdp_pipe.py`:
  - Standard unittests for TargetLockRegistry and CdpPipe covering integer validation, nonce generation/widths (24 bytes), active record lookup, quarantine reconciliation, invalid nonce types, deframing, CDP reply errors, pipe closure, and navigation error handling.
  - Test for malformed grant isolation ensuring malformed releases do not unlock canonical sibling resources.
  - Local mocking of `secrets.token_bytes` collision loops and `preexec_fn` descriptor duping (`_child_fds`) without starting live processes.
  - Property-based seeded random test loop (64 valid cases).
  - Multi-threaded concurrency tests using barriers, events, and bounded joins (4 threads, 2s wait).
  - Complete in-memory AST prove harness targeting all 13 catalogue mutation obligations (M-wender-act-target-lock-registry-1..7 and M-wender-perceive-cdp-pipe-1..6), confirming baseline controls pass on unmutated code and fail with AssertionError on mutated code.

## Test output observed
- Command: `python3 -m unittest tests.test_jq3_r_r1_j20_mutkill_target_lock_and_cdp_pipe`
- Outcome: `Ran 26 tests in 16.209s - OK`

## Limitations
None.

## ABSENT
None.
