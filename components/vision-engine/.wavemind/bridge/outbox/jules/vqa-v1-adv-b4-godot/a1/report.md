# Report for task vqa-v1-adv-b4-godot / attempt a1

## Source evidence
Read source files at ref `bridge/integration`, commit `e17229746fee536408a92a8d04af1c94dd3fe5a0`:
- `vadapt/godot/from_capture_dir.py`
- `tests/test_vadapt_capture_render_helpers.py`
- `tests/test_vadapt_godot.py`
- `visioncore/errors.py`

PROMPT-ID: `PROMPT-ID vqa-v1-adv-b4-godot a1 7118bf0c903b4134`

## Evidence answers
- E0 (request_index 0): `def _resolve(root, manifest_path, rel):`
- E1 (request_index 1): `    def test_resolve_refuses_escaping_root(self):`

## Changes
- Created `tests/test_adv_b4_godot_resolve.py`:
  - Implemented comprehensive adversarial path traversal tests for the B4 HIGH bug family in `vadapt/godot/from_capture_dir.py` (`_resolve`, `_roots`, `GodotAdapter.frames`, `GodotAdapter.hints`).
  - Tested each attack type against both resolution bases (`root` and `manifest_path.parent`):
    - Dot dot sequences of depth 1 to 4 (resolving to sentinel files outside run root).
    - Absolute paths outside run root.
    - Symlinked frame files pointing outside run root.
    - Symlinked frames directory pointing outside run root.
    - NUL byte in path.
    - Unicode normalization variants (fullwidth dot, NFD forms).
    - Upper and lower case variants of run directory name.
    - Backslash separators.
    - Percent-encoded dot dot sequences.
    - Telemetry path in hints that escapes.
  - Recorded currently unmitigated path traversal bugs as `unittest.expectedFailure` with descriptive docstrings naming the bug family.
  - Verified guarantees that hold (e.g. NUL byte, unicode variants, backslashes, percent-encoded dot dot) as plain passing tests.
  - Ensured STORAGE LAW compliance (all test fixtures created in RAM/temp dirs, no binary fixtures committed).
- Created `.wavemind/bridge/outbox/jules/vqa-v1-adv-b4-godot/a1/result.json` and `.wavemind/bridge/outbox/jules/vqa-v1-adv-b4-godot/a1/report.md`.

## Test output observed
Command: `python3 -m unittest tests.test_adv_b4_godot_resolve tests.test_vadapt_capture_render_helpers tests.test_vadapt_godot`
Output:
```
. xx..xxxxxxxxxxxx....xxxxx.......................x...........................
----------------------------------------------------------------------
Ran 79 tests in 0.222s

OK (expected failures=20)
```

## Limitations
None.

## ABSENT
Nothing absent.
