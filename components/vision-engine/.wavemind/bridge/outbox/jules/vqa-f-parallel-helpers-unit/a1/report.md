# Report: Task vqa-f-parallel-helpers-unit / Attempt a1

## Source evidence
- Bound source ref: `bridge/integration`
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`
- Bound source files read:
  - `visioncore/parallel.py`
  - `visioncore/topology.py`
  - `tests/test_parallel.py`
  - `tests/test_rt0_d01.py`

## Evidence answers
- E0 (request_index 0): `56e9e2b281d4aa208b80b18d7d979da6cae049628f099bf7ab9553c4fa25a4c2`
- E1 (request_index 1): `def frames_array(source):`

## Changes
- `tests/test_parallel_helpers_unit.py`: Added unit tests for D01 parallel descriptor fan-out in `visioncore/parallel.py`:
  - `frames_array`: verifies memmap return for sources carrying `raw_array`, stacked uint8 array otherwise, and `AttributeError` negative case.
  - `default_cpus`: verifies big-core IDs from patched topology, empty list when topology is None, and graceful empty list return on topology exceptions.
  - `_shared_array`: verifies shape, uint8/specified dtype, zero-fill, and mmap base backing; negative case for invalid dtypes.
  - `_with_s0`: verifies sharing of identical immutable plane objects for repeated frame indices; negative case for out-of-bounds frame index.
  - `describe_many`: verifies byte-identical `TILE_DTYPE` descriptors between workers=1 and workers=2 on a 4-frame synthetic 64x48 source; negative case for wrong shape returning `VqaError("E_VC_FRAME_SHAPE")`; negative cases for wrong dtype and workers=0 marked with `@unittest.expectedFailure` due to exposing `describe_many` implementation bugs (missing VqaError validation).
- `.wavemind/bridge/outbox/jules/vqa-f-parallel-helpers-unit/a1/report.md`: Report deliverable documenting task execution, evidence, test outputs, and limitations.
- `.wavemind/bridge/outbox/jules/vqa-f-parallel-helpers-unit/a1/result.json`: Canonical task result JSON deliverable.

## Test output observed
1. VM execution of `python3 -m unittest tests.test_parallel_helpers_unit`:
   - Return code: 0
   - Output:
     ```
     ...xx.........
     ----------------------------------------------------------------------
     Ran 14 tests in 0.082s

     OK (expected failures=2)
     ```
   - VM execution timing: VM 0.082s.

2. VM execution of `python3 -m unittest tests.test_parallel tests.test_rt0_d01`:
   - Return code: 0
   - Output:
     ```
     .......................
     ----------------------------------------------------------------------
     Ran 23 tests in 2.563s

     OK
     ```
   - VM execution timing: VM 2.563s.

## Limitations
- Negative cases for `describe_many` with wrong dtype and `workers=0` were marked with `unittest.expectedFailure` as `describe_many` in `visioncore/parallel.py` currently raises `UFuncTypeError` for non-uint8 dtypes and clamps `workers=0` to `1` via `max(1, min(...))` rather than raising a structured `VqaError`.

## ABSENT
- None.
