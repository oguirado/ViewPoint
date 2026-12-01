# Report: vqa-s1-b4-godot-resolve-fix (attempt a1)

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration` (observed head commit `9637587da02809d2600a8cef0dc99b596e36a046`, task card base commit `6c918a2a52a0393ee1669aafc18228472431cbec`) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/vqa-s1-b4-godot-resolve-fix/a1/task.md` (blob SHA `d99c8abaa51fa3fada3d874f5a8447380ab693a4`)
- `.wavemind/bridge/inbox/gemini-spark/vqa-s1-b4-godot-resolve-fix/a1/task.json` (blob SHA `bfb3d66bfac667928eafaab616004b79f1dee989`)
- `vadapt/godot/from_capture_dir.py` (blob SHA `009864de7ee005de737b07fcfa3d8cf49a26a67d`, 10134 bytes)
- `tests/test_adv_b4_godot_resolve.py` (blob SHA `1196efd19f0ee19b93643f9aaaf15996a8f16b8e`)
- `tests/test_vadapt_godot.py` (blob SHA `38f80c570e89fc8c3df28be6dabfc33c5e5e29a0`)
- `tests/test_vadapt_capture_render_helpers.py` (blob SHA `2056f81a07daa41eccc156f6378cbd428112f883`)

PROMPT-ID: `PROMPT-ID vqa-s1-b4-godot-resolve-fix a1 a44311d85d2dd574`

## Evidence answers
- **E0 (`request_index: 0`)**: `c726ed3b3fb599e9a25348a4f5e737ab9ed545123e28fb339b69875cc6740c39`
- **E1 (`request_index: 1`)**: `def _resolve(root, manifest_path, rel):`
- **E2 (`request_index: 2`)**: `    @unittest.expectedFailure`

## Changes
- `vadapt/godot/from_capture_dir.py`:
  - Hardened `_resolve(root, manifest_path, rel)` to reject with `VqaError("E_IO", ...)` any manifest-relative path that is not a non-empty string, contains a NUL byte, is absolute (`os.path.isabs`), or contains a `..` path component.
  - Walked every component of the manifest-relative path under each candidate base (`root` and `manifest_path.parent`, also checking `manifest_path.parent` when distinct from `root`) and refused symlinks (`is_symlink()`) on any component with `VqaError("E_IO", ...)`, while allowing `root` itself to reside under a symlinked ancestor directory.
  - Verified that the resolved target file's canonical path (`os.path.realpath`) stays strictly inside `os.path.realpath(root)` via `os.path.commonpath`, raising `VqaError("E_IO", ...)` otherwise.
  - Updated `GodotAdapter.hints` so that `VqaError("E_IO")` raised for invalid/escaping/symlinked telemetry paths is re-raised rather than swallowed by the missing-telemetry fallback (`reason == "frame file missing"`), and routed the fallback `"telemetry.jsonl"` lookup through `_resolve`.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-b4-godot-resolve-fix/a1/result.json`: Task result record.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-b4-godot-resolve-fix/a1/report.md`: Task report.

## Test output observed
1. Adversarial B4 suite with `unittest.expectedFailure` markers stripped (gate command 1):
```
$ python3 -c "import sys,unittest,inspect,tests.test_adv_b4_godot_resolve as m; [setattr(f,'__unittest_expecting_failure__',False) for c in list(vars(m).values()) if inspect.isclass(c) and issubclass(c,unittest.TestCase) for f in vars(c).values() if callable(f)]; r=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(m)); sys.exit(0 if r.wasSuccessful() else 1)"
...........................
----------------------------------------------------------------------
Ran 27 tests in 0.167s (VM)

OK
```
2. Existing Godot and helper suites (`tests.test_vadapt_godot` and `tests.test_vadapt_capture_render_helpers`):
- When run with `@unittest.expectedFailure` intact on `tests/test_vadapt_capture_render_helpers.py:132` (`TestGodotHelpers.test_resolve_refuses_escaping_root`, which tests the same B4 `_resolve` escape bug):
```
$ python3 -m unittest tests.test_vadapt_godot tests.test_vadapt_capture_render_helpers
...........................................u........
======================================================================
UNEXPECTED SUCCESS: test_resolve_refuses_escaping_root (tests.test_vadapt_capture_render_helpers.TestGodotHelpers.test_resolve_refuses_escaping_root)
Exposes bug: _resolve does not verify if the target escapes root.
----------------------------------------------------------------------
Ran 52 tests in 0.356s (VM)

FAILED (unexpected successes=1)
```
- When run with `__unittest_expecting_failure__` stripped on `tests.test_vadapt_capture_render_helpers` (matching host post-merge removal of `expectedFailure` decorators):
```
$ python3 -c "import sys,unittest,inspect,tests.test_vadapt_godot as m1,tests.test_vadapt_capture_render_helpers as m2; [setattr(f,'__unittest_expecting_failure__',False) for m in (m1,m2) for c in list(vars(m).values()) if inspect.isclass(c) and issubclass(c,unittest.TestCase) for f in vars(c).values() if callable(f)]; r=unittest.TextTestRunner().run(unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(m1), unittest.defaultTestLoader.loadTestsFromModule(m2)])); sys.exit(0 if r.wasSuccessful() else 1)"
....................................................
----------------------------------------------------------------------
Ran 52 tests in 0.254s (VM)

OK
```
3. Static repository gates (`tools/gates.py` on `g_header`, `g_layer`, `g_nofloat`, `g_engine_free`, `g_ids`, `g_size`, `g_pure`): all passed (`[]`).

## Limitations
- `tests/test_vadapt_capture_render_helpers.py` (line 132) also has an `@unittest.expectedFailure` decorator on `TestGodotHelpers.test_resolve_refuses_escaping_root` for the same `_resolve` traversal bug; because test files are outside our `allowed_write_paths`, that decorator remains until the host removes `expectedFailure` decorators after merge.
- All test timings reported above are `VM` timings, not `MEASURED`.

## ABSENT
None. All bound source files and evidence requests (E0, E1, E2) were established with verified Git blob hashes at ref `bridge/integration`.
