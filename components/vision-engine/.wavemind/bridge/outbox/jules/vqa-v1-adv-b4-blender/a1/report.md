# Task Report: vqa-v1-adv-b4-blender / attempt a1

## Source evidence
Read repository `oguirado/vision-engine` at requested ref `bridge/integration`, commit `e17229746fee536408a92a8d04af1c94dd3fe5a0`.
Bound files read:
- `vadapt/blender/from_render_dir.py`
- `tests/test_vadapt_blender.py`
- `tests/test_vadapt_capture_render_helpers.py`
- `visioncore/errors.py`

## Evidence answers
- **E0 (request_index 0)**: `def _list_pngs(d):`
- **E1 (request_index 1)**: `ca3c7f218e36940b5c7b0c7a2abf8758ef4249ad8f1c1cf30b05ff6a17e964c1`

## Changes
1. `tests/test_adv_b4_blender_dir.py`: Created adversarial test suite for B4 path traversal family in `vadapt/blender/from_render_dir.py`.
   - Tests `_list_pngs`, `_scene_meta`, `_hint_rows`, `still_probe`, and `adapt`.
   - Covered attack list:
     - Symlinked PNG in render directory pointing outside run (expected failure, sentinel file verification).
     - Symlinked `still` directory pointing outside run (expected failure).
     - Symlinked `scene.json` and `bounds.jsonl` pointing outside run (expected failure).
     - Subdirectory named like a `.png` file (expected failure).
     - Case variants of `.png` extension (expected failure).
     - Non-ASCII unicode digits in trailing frame numbers (expected failure).
     - Duplicate frame numbers differing by unicode normalisation (plain passing test guarantee).
   - Generates all fixtures dynamically in RAM under temporary directories per STORAGE LAW.
2. `.wavemind/bridge/outbox/jules/vqa-v1-adv-b4-blender/a1/result.json`: Deliverable JSON file.
3. `.wavemind/bridge/outbox/jules/vqa-v1-adv-b4-blender/a1/report.md`: Deliverable task report.

## Test output observed
Executed acceptance gate:
`python3 -m unittest tests.test_adv_b4_blender_dir tests.test_vadapt_blender tests.test_vadapt_capture_render_helpers`

```
xx.xxxxx...................................x........
----------------------------------------------------------------------
Ran 52 tests in 0.095s

OK (expected failures=8)
```

## Limitations
- Timings reported above are VM execution timings only (VM).
- Performance decisions and true benchmarks are determined by host evaluation.

## ABSENT
- None. All files, evidence requests, and tests were fully established.
