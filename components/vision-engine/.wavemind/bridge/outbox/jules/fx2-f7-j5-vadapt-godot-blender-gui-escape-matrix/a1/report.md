# Report for fx2-f7-j5-vadapt-godot-blender-gui-escape-matrix (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID: `fx2-f7-j5-vadapt-godot-blender-gui-escape-matrix a1 222951ba177ba197`
- Mode: `vm_clone`

## Evidence answers
- E0 (request_index 0): `8a3d826241ae11c2ead68da96ee7d5cbe373498b7fc553df70d194abec9d13e7`
- E1 (request_index 1): `# @module {"id":"va.godot","layer":4,"stage":"ADAPT","owner":"ARCH","deps":["vc.canon","vc.decode","vc.errors"],"book":"HB-VC-a0-arch"}`

## Changes
- `tests/test_fx2_f7_j5_vadapt_godot_blender_gui_escape_matrix.py`: Created test module containing the escape matrix and safe controls for Blender, GUI, and Godot adapters. Tested symlinked ancestors, symlinked leaf files/directories, FIFOs in isolated child processes, in-root hardlinks, and malformed metadata diagnostics. Missing path containment contracts for Blender and GUI are decorated with `@unittest.expectedFailure` naming `vqa-g1-b4-blender-gui-fix`.

## Test output observed
- Gate: `python3 -m unittest tests.test_fx2_f7_j5_vadapt_godot_blender_gui_escape_matrix`
  - Ran 16 tests in VM (timing ~2.05s VM).
  - Outcome: OK (8 expected failures, 8 passing tests).

## Limitations
- Blender and GUI path-containment contracts are missing in the current implementation; those fixes are owned by external task `vqa-g1-b4-blender-gui-fix`.

## ABSENT
- None.
