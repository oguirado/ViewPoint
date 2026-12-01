# Builder Report: `jq2b-j7-window-loop-recovery` (Attempt `a1`)

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit on `bridge/integration`**: `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c`
- **Task card and metadata read**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j7-window-loop-recovery/a1/task.md`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j7-window-loop-recovery/a1/task.json`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j7-window-loop-recovery/a1/PROMPT.md`
- **Bound source files read at `bridge/integration`**:
  - `wender/act/target_lock_registry.py` (blob SHA `dade166ba1440d57f99fc0ceaf98fd6cf112eda6`, commit `0e670bf1b18a5009d931aa36300ccfe3bd4a83e2`)
  - `wender/perceive/parallel_perceive.py` (blob SHA `e9ae3893e1b6bb6c9a8b69f69fcbcfbdca48d779`, commit `455131118379d65a9c9c0fead2ffdab400d2253a`)
  - `wender/state/schema.py` (blob SHA `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, commit `84830402adfdd072fd2c5cf7209b0c9fd439ee61`)
  - `tests/test_jq2a_m2_c1_target_locks_implementation.py` (commit `a828364079172dd9b00ddb5f4decb769941eba8c`)
  - `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` (commit `01f742497870aa360c0098311e2bd9b1aa6c8ab2`)

## Evidence answers
- **E0 (request_index 0)**: `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`
- **E1 (request_index 1)**: `class TargetBusy(RuntimeError):`

## Changes
1. **`wender/perceive/window_loop_recovery.py`**:
   - Implemented as exclusive production owner for `jq2b-j7-window-loop-recovery`.
   - Implemented pure `plan_recovery` with event and identity mappings distinguishing `close`, `crash`, `timeout`, `sent_cancellation`, `acknowledged_quiescence`, and `respawn`.
   - Enforced that late old-generation receipts never unlock replacement targets (`REJECT_STALE`).
   - Enforced explicit acknowledgment before recovery respawn while keeping unaffected lanes eligible.
   - Implemented `run_windows` following invariants INV J7 1 through INV J7 4:
     - INV J7 1: Canonical actuation resources aliasing (window/capsule aliases) permitting at most one inflight request per canonical resource; boundary re-resolution of generation, epoch, observation, lease, focus, and authorization; STOP prevents send.
     - INV J7 2: Sent work remains quarantined until acknowledged quiescence; expiry is not cancellation; missing scheduling or focus capabilities refuse rather than defaulting.
     - INV J7 3: Complete batches drain without loss; local admission recorded immediately; acceptance requires matched outcomes; crash or backpressure isolates only the affected lane while siblings continue.
     - INV J7 4: Canonical row order follows submission sequence and handle order under reversed/reordered compute completion. Event record fields strictly defined (`action_id`, `event`, `submission_seq`, `reason`, `receipt_ref`, `generation`, `epoch`, `frame_seq`) across closed set of 7 events (`OBSERVED`, `ELIGIBLE`, `DISPATCHED`, `ACKNOWLEDGED`, `DROPPED`, `QUARANTINED`, `STOPPED`).
   - Implemented `evaluate_gate_g_j7_4` and `WriteSpy` to prevent pixel/receipt disk leakage.

2. **`tests/test_jq2b_j7_window_loop_recovery_implementation.py`**:
   - Substantive public-path unit test suite exercising all functions, invariants, triggers, and gate G J7 4 (positive control + negative contrast).

## Test output observed
- Gate suite: `python3 -m unittest tests.test_jq2b_j7_window_loop_recovery_implementation`
  ```text
  .............
  ----------------------------------------------------------------------
  Ran 13 tests in 0.021s

  OK
  ```
- Full offline regression suites: `tests.test_jq2a_m2_c1_target_locks_implementation tests.test_jq2a_m3_c2_parallel_perceive_implementation tests.test_state_schema tests.test_state_diff tests.test_ax tests.test_jq2b_j7_window_loop_recovery_implementation`
  ```text
  .....................................................
  ----------------------------------------------------------------------
  Ran 53 tests in 0.154s

  OK
  ```
- Layer checks & anchors: `python3 tools/layer_check.py` passed with 0 violations.

## Limitations
None. Pure RAM-only fixtures without live process or disk writes.

## ABSENT
No missing prerequisites or unestablished requirements.
