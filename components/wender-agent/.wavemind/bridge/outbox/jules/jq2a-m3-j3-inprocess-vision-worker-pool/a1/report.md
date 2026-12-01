# Report for jq2a-m3-j3-inprocess-vision-worker-pool (attempt a1)

## Source evidence
Read source files at commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` on branch `bridge/jq2a-m3-j3-inprocess-vision-worker-pool/a1` (cloned from `bridge/integration`).
Files inspected:
- `wender/perceive/vision_engine_real.py`
- `wender/perceive/vision_bridge.py`
- `wender/perceive/vision_adapter.py`
- `wender/perceive/affordance.py`
- `.wavemind/bridge/inbox/jules/jq2a-m3-j3-inprocess-vision-worker-pool/a1/task.md`

## Evidence answers
- **E0 (request_index 0)**: `adbb78a6765c8f05067fe0891599895d15fe5336636e6db66c92674e53d54440`
- **E1 (request_index 1)**: `    def _run(self, operation, *frames):`

## Changes
- Created `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py`:
  - Implemented unit and contract tests for in-process vision worker pool, injected persistent runner, and item failure isolation (Gate G M3 3).
  - Defined fallback frozen dataclasses matching the canonical proposed value contracts for cross-repository compatibility when `wender.perceive.session_registry` is absent.
  - Handled conditional `@unittest.expectedFailure` on probing absent owner modules/methods (`session_registry` and `RealVisionEngine.describe_many`).
  - Added test coverage for INV-M3-1, INV-M3-2, and INV-M3-3 invariants, supported target kinds, runner death handling, negative mutants (spawn-per-frame and retry-completed), and positive controls.

## Test output observed
Running `python3 -m unittest tests.test_jq2a_m3_j3_inprocess_vision_worker_pool`:
```text
.....xx...
----------------------------------------------------------------------
Ran 10 tests in 0.002s

OK (expected failures=2)
```

10 tests total: 8 ordinary passes, 2 expected failures for unmerged owner modules (`session_registry` and `RealVisionEngine.describe_many`).

## Limitations
None.

## ABSENT
- Module `wender.perceive.session_registry` is absent (unmerged pending build task jq2a-m3-g1-persistent-runner).
- Method `describe_many` on `RealVisionEngine` is absent (unmerged pending build task jq2a-m3-g1-persistent-runner).
