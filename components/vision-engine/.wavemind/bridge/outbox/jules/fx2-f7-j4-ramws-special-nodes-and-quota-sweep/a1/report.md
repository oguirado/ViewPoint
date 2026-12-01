# Report for fx2-f7-j4-ramws-special-nodes-and-quota-sweep / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- Prompt ID nonce: `5f2f78de447deaa6`

## Evidence answers
- E0 (request_index 0): `46d8e3060b0414f31aad06ce39d922c64f3f7f0f19d9a4b651b2d8fe5db59a17`
- E1 (request_index 1): `"""vadapt.ramws - STORAGE LAW v1 RAM workspace: frames live on tmpfs, disk keeps evidence. Stdlib only.`

## Changes
- `tests/test_fx2_f7_j4_ramws_special_nodes_and_quota_sweep.py`:
  Created test suite verifying RamWorkspace special nodes (bound sockets and mixed socket/FIFO directories with external-sentinel symlinks), quota refusal-release-retry composition, keep_frames capped sorted-prefix accounting, and sweep_kept TTL boundary conditions.
  The bound socket release defect is attributed to special-node owner `fx2-f7-rtring-ramws-retry-and-release` with `@unittest.expectedFailure`.

## Test output observed
- Command: `python3 -m unittest tests.test_fx2_f7_j4_ramws_special_nodes_and_quota_sweep`
- Environment: VM
- Timing: 0.017s
- Result: 5 tests executed (4 passed, 1 expected failure)
  ```
  ..x..
  ----------------------------------------------------------------------
  Ran 5 tests in 0.017s

  OK (expected failures=1)
  ```

## Limitations
- None.

## ABSENT
- None.
