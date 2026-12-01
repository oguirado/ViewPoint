# Report: Unit Tests for S0-S5 Pipeline Helpers

## Source evidence
Read files at ref `bridge/integration` (commit `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`):
- `visioncore/pipeline.py`
- `visioncore/layout.py`
- `tests/test_pipeline.py`
- `tests/test_pipeline_shm.py`

## Evidence answers
- E0 (request_index 0): `dc111f07338bfd901c7750d8d9945a53f0f9cd463fb71b0a89c50f55c90deea1`
- E1 (request_index 1): `def frame_number(f):`

## Changes
- `tests/test_pipeline_helpers_unit.py`: Created unit tests for pipeline helpers in `visioncore/pipeline.py`:
  - `frame_number`: Verified preference for `f.render_index` and fallback to dense index `f.i`, with negative assertions.
  - `shm_run_dir`: Verified exact directory path construction under custom root and default `/dev/shm`, and error handling/refusal for unsafe or malformed run IDs (`E_VC_FRAME_SCHEMA`).
  - `ManifestSource`: Verified error raising for missing manifest (`E_IO`), unknown storage type (`E_VC_FRAME_SCHEMA`), and frame count mismatch (`E_VC_FRAME_SCHEMA`). Tested successful length and frame iteration over `rgb24_raw` storage.
  - `_output_occupied`: Verified non-existent paths and empty caller-created directories are considered free (`False`), while non-empty directories, files, and symlinks are considered occupied (`True`).
  - `_apply_hints`: Verified setting of `UI_OCC` (`0x10`) and `ACTOR_OCC` (`0x20`) bits on tile flags under hint bboxes, ensuring all other tile array fields and non-overlapping tiles remain strictly byte-identical. Included negative test cases for unknown roles and non-positive bbox dimensions.

## Test output observed
- `python3 -m unittest tests.test_pipeline_helpers_unit`
  - Exit code: 0
  - Ran 15 tests in VM (timing ~0.060s, VM)
- `python3 -m unittest tests.test_pipeline tests.test_pipeline_shm`
  - Exit code: 0
  - Ran 23 tests in VM (timing ~2.411s, VM)

## Limitations
None.

## ABSENT
Nothing to report.
