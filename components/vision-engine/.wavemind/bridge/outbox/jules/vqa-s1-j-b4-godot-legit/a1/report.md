# Task Report: vqa-s1-j-b4-godot-legit (attempt a1)

## Source evidence
- PROMPT-ID: `PROMPT-ID vqa-s1-j-b4-godot-legit a1 66d58b8183fd40d4`
- Cloned Repository Commit: `9637587da02809d2600a8cef0dc99b596e36a046` on ref `bridge/integration`
- Task Card Path: `.wavemind/bridge/inbox/jules/vqa-s1-j-b4-godot-legit/a1/task.md`
- Bound source files examined at ref `bridge/integration`:
  - `vadapt/godot/from_capture_dir.py`
  - `tests/test_adv_b4_godot_resolve.py`
  - `tests/test_vadapt_godot.py`
  - `vadapt/synth/pngenc.py`

## Evidence answers
- E0 (request_index 0): `c726ed3b3fb599e9a25348a4f5e737ab9ed545123e28fb339b69875cc6740c39`
  (SHA-256 hex digest of `vadapt/godot/from_capture_dir.py` exact bytes)
- E1 (request_index 1): `def _resolve(root, manifest_path, rel):`
  (Verbatim text of line 52 of `vadapt/godot/from_capture_dir.py`)

## Changes
- `tests/test_b4_godot_legit_paths.py`: Created new test suite pinning all legitimate path layout behaviors for `GodotAdapter` in `vadapt/godot/from_capture_dir.py` prior to the B4 path traversal fix.
  - Generates tiny PNG frame fixtures in memory using `vadapt.synth.pngenc` inside temporary directories.
  - Asserts that `GodotAdapter` accepts, with identical outputs:
    1. Manifests at `capture/manifest.json` and direct `manifest.json`.
    2. Frames in nested subdirectories.
    3. File names with single and double dots inside the name (e.g., `a..b.png`).
    4. Unicode frame file names.
    5. Capture roots accessed through a symlinked parent directory.
    6. Repeated slashes in relative paths.
  - Asserts exact current error code (`E_IO`, rc=2) for missing frame.
  - Explicitly labeled VM timings as `VM never MEASURED`.

## Test output observed
- Command: `python3 -m unittest tests.test_b4_godot_legit_paths tests.test_vadapt_godot`
- Result:
  ```
  ............................
  ----------------------------------------------------------------------
  Ran 28 tests in 0.174s

  OK
  ```

## Limitations
- VM timings: VM never MEASURED.
- Tests rely solely on Python standard library and NumPy for in-memory frame array operations.

## ABSENT
- No items could not be established; all evidence requests and requirements were fulfilled.
