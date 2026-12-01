# Task Report: vqa-f-vadapt-capture-render-helpers / attempt a1

## Source evidence
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb` at ref `bridge/integration`
- Read bound sources: `vadapt/godot/from_capture_dir.py`, `vadapt/blender/from_render_dir.py`, `tests/test_vadapt_godot.py`, `tests/test_vadapt_blender.py`.

## Evidence answers
- E0 (request_index 0): `c726ed3b3fb599e9a25348a4f5e737ab9ed545123e28fb339b69875cc6740c39`
- E1 (request_index 1): `def _load_json(path):`

## Changes
- `tests/test_vadapt_capture_render_helpers.py`: Implemented unit tests for private helper functions in `vadapt/godot/from_capture_dir.py` (`_load_json`, `_slug`, `_roots`, `_resolve`, `_rect_px`, `_rows_for`) and `vadapt/blender/from_render_dir.py` (`_slug`, `_read_json`, `_list_pngs`, `_scene_meta`, `_hint_rows`).

## Test output observed
- Command: `python3 -m unittest tests.test_vadapt_capture_render_helpers`
  - Exit code: `0`
  - Output: `Ran 33 tests in 0.021s - OK (expected failures=1)`
- Command: `python3 -m unittest tests.test_vadapt_godot tests.test_vadapt_blender`
  - Exit code: `0`
  - Output: `Ran 30 tests in 0.161s - OK`

## Bug Exposed and Marked with expectedFailure
- **Bug in `vadapt/godot/from_capture_dir.py: _resolve`**:
  `_resolve(root, manifest_path, rel)` checks if `(root / rel)` or `(manifest_path.parent / rel)` exists without verifying if the resolved path stays within `root` or `manifest_path.parent`. Relative paths containing directory traversal segments (e.g. `../../outside.txt`) escape the root directory and resolve to files outside the capture run folder.
  - Test `test_resolve_refuses_escaping_root` asserts that an escaping relative path raises `VqaError("E_IO", ...)` and is marked with `@unittest.expectedFailure`.

## Limitations
- None.
