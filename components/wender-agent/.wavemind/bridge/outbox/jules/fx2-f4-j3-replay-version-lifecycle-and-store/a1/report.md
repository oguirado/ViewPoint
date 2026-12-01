# Report for Task fx2-f4-j3-replay-version-lifecycle-and-store (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Mode: `vm_clone`
- Evidence binding: `PROMPT-ID fx2-f4-j3-replay-version-lifecycle-and-store a1 bedb7e5c6ad67e77`

## Evidence answers
- E0 (request_index 0): SHA-256 of `wender/learn/replay.py` at ref `bridge/integration`:
  `971b388126a4f188c292e8173e7863abea17029b5839faf021b9cce9f57573e6`
- E1 (request_index 1): Line 23 of `wender/learn/replay.py` at ref `bridge/integration`:
  `def _match_node(node, predicate):`

## Changes
- `tests/test_fx2_f4_j3_replay_version_lifecycle_and_store.py`:
  Created test suite composing production `replay_and_admit` with `Store` append, reopen, and compact across revised metadata records. It verifies:
  1. Store baseline controls operating independently (identical revision retries leave journal bytes unchanged, stale changed revisions raise `StoreRefused`, corrupt journals raise `StoreCorrupt`, non-consecutive strictly-newer version updates work, reopen and compact lifecycle preserves latest valid record).
  2. Tracking driver reset, observe, and act baseline controls.
  3. `replay_and_admit` version lifecycle defects (initial version 1 allocation, evidence version incrementing on revised draft, and Store append/reopen/compact composition), decorated with `@unittest.expectedFailure`.
  4. Invalid run counts (`runs=0`, `runs=-1`, `runs=1`, non-integer) rejection before driver contact (`act_count == 0` and `observe_count == 0`), decorated with `@unittest.expectedFailure`.

## Test output observed
- Command executed: `python3 -m unittest tests.test_fx2_f4_j3_replay_version_lifecycle_and_store`
- Timing: 0.031s (VM)
- Output:
```
xxxxxx......
----------------------------------------------------------------------
Ran 12 tests in 0.031s

OK (expected failures=6)
```

## Limitations
- Only test file `tests/test_fx2_f4_j3_replay_version_lifecycle_and_store.py` was written, as dictated by the write surface restrictions. Production code in `wender/learn/replay.py` was not modified in this task.

## ABSENT
- Production fixes for `replay_and_admit` initial version allocation, version incrementing, and minimum runs pre-check before driver contact.
