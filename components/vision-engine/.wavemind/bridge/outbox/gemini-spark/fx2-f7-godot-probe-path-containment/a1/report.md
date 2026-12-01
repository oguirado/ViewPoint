# Builder Report: `fx2-f7-godot-probe-path-containment` (`a1`)

## Source evidence

All bound files and task inbox files were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit` with `ref="bridge/integration"`).

- **Requested ref**: `bridge/integration`
- **Observed branch HEAD commit**: `f4cf3965493a052afbb7b704f94e531c98b84d30` (task dispatch commit `7d5269766ad59d171ea0e9fbc0d528a1f9e25b1a`; task metadata `observed_source_commit`: `334c297028a6eb2e340cfaa7b46ca44464b2d45c`)
- **PROMPT-ID**: `PROMPT-ID fx2-f7-godot-probe-path-containment a1 a9fdaca73eaccc56`
- **Files read and verified at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f7-godot-probe-path-containment/a1/task.md` (Git blob SHA-1: `81aaca139cfdb6615dcb3099a80c3470a011f29b`)
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f7-godot-probe-path-containment/a1/task.json` (Git blob SHA-1: `b2ad7738eb8fe81d59c0ceedf2a9381a0ccf1381`)
  - `vadapt/godot/from_capture_dir.py` (Git blob SHA-1: `2cbf2531f8b89058fb890ab7fcec894445782953`, SHA-256: `8a3d826241ae11c2ead68da96ee7d5cbe373498b7fc553df70d194abec9d13e7`)
  - `tests/test_jq1_a3_godot_still_probe_escape.py` (Git blob SHA-1: `b489242e4fa185607a54c5afe626b7b98a16737f`, SHA-256: `f2051ac0df5c828f96649749b01189872b85de9282e961653c485f6beab3d52a`)
  - `tests/test_vadapt_godot.py` (Git blob SHA-1: `38f80c570e89fc8c3df28be6dabfc33c5e5e29a0`, SHA-256: `4ba41bf5c28e50455a18731fc29b2520efca2f64c452ab7790fb28320d1743fb`)
  - `tests/test_vadapt_capture_render_helpers.py` (Git blob SHA-1: `bf24e4355c81703d17e8bf551317a422395cc045`, SHA-256: `6cb6647709ccfc66c1a25e4ec32cfefee66be0183a0011066524db3977234d92`)
  - `tests/test_adv_b4_godot_resolve.py` (Git blob SHA-1: `8e6bd2d07654bb7b4bda1e5b8207d1e7e4a3fc2f`, SHA-256: `e3529880c749e4714c22e848d94d70987ac93055da586a2f6e1c6b75e78459e1`)
  - `tests/test_b4_godot_legit_paths.py` (Git blob SHA-1: `6be3a0108fc9321fd2a13ee424529750cb6de64b`, SHA-256: `07d1649354531dc45b8f7a61b69dd346c98987faebccde70a32042cd76ed97bf`)
  - `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md` (Git blob SHA-1: `9be91946f6f20537cb8f5d80691d0757302232ae`, SHA-256: `2d81bd64b7ba8da9de17e64568d12894b83bd46dc647d58de1f710364c4692c8`)

## Evidence answers

- **E0 (`request_index: 0`)**: `8a3d826241ae11c2ead68da96ee7d5cbe373498b7fc553df70d194abec9d13e7`
- **E1 (`request_index: 1`)**: `def _resolve(root, manifest_path, rel):`
- **E2 (`request_index: 2`)**: `    def still_probe(self, run_dir):`

## Changes

1. **`vadapt/godot/from_capture_dir.py`**
   - Implemented B4 path containment across `_check_root`, `_check_manifest_base`, `_roots`, `_resolve`, `_collect_probe_pngs`, `_resolve_probe_spec`, `GodotAdapter.frames`, and `GodotAdapter.still_probe`.
   - Enforced `os.lstat`-based ancestor, directory, and leaf checks before any directory iteration, file reading, SHA-256 hashing, or PNG decoding:
     - Refuses symlinked probe directories (`still_probe`, `probe`), symlinked ancestor components, symlinked manifest files, and symlinked frame leaves with `VqaError("E_IO", ...)`.
     - Refuses `..` traversal components and escaping ancestor paths outside the resolved run root (`os.path.commonpath([root_real, target_real]) == root_real and target_real != root_real`).
     - Refuses nonregular selected frame leaves and probe entries (FIFOs, directories named `*.png`, sockets, device nodes) and non-directory probe nodes (`still_probe` or `probe` as a regular file or FIFO) with `VqaError("E_IO", ...)`.
     - Eliminated silent fallback after an unsafe candidate: if `still_probe` is a symlink, non-directory, or contains an unsafe entry, or if a candidate at `root / rel` in `_resolve` has a symlinked/non-directory ancestor or a symlinked/nonregular leaf, `E_IO` is raised immediately without falling back to `probe` or `manifest_path.parent / rel`.
     - Pre-validates and resolves all frame paths in `frames()` and `still_probe()` before reading, hashing, or decoding any frame.
     - Preserves safe lexical ordering (`sorted(..., key=lambda p: p.name)`), `MemoryFrameSource` metadata (`vqa.frame/v1`, `width`, `height`, `channels`, `pixel_format`, `storage`, `count`), and accepted in-root regular hardlinks (`S_ISREG` with realpath inside `root_real`).

2. **`tests/test_jq1_a3_godot_still_probe_escape.py`**
   - Refactored fixture setup to use verified `/dev/shm` RAM storage (`tmpfs`/`ramfs`), empty filesystem nodes (`Path.touch()`), an inert 0-byte outside sentinel (`outside/0001.png` verified to remain 0 bytes in `tearDown`), and a tracked in-RAM `read_png` seam returning deterministic `16x16x3` NumPy arrays without writing any frame bytes to disk.
   - Preserved and promoted the 4 exact exploit pin tests (`test_b4_godot_probe_still_probe_dir_symlink`, `test_b4_godot_probe_still_probe_file_symlink`, `test_b4_godot_probe_probe_dir_symlink`, `test_b4_godot_probe_probe_file_symlink`) by removing `@unittest.expectedFailure` after confirming real `E_IO` refusal and zero `read_png` calls.
   - Added independent controls for:
     - Escaping/symlinked ancestors (`test_b4_godot_probe_escaping_ancestor_controls`) for both `still_probe` and `_resolve`.
     - Special leaves and non-directory probe nodes (`test_b4_godot_probe_special_leaf_controls`).
     - Bounded FIFO rejection (`test_b4_godot_probe_bounded_fifo_controls`) using a 1.0s daemon thread timeout wrapper to prove nonblocking `E_IO` refusal.
     - Pre-read rejection and no-fallback controls (`test_b4_godot_probe_pre_read_rejection_and_no_fallback_controls`) verifying zero `read_png` and `_sha_file` calls when a later frame is unsafe and verifying no fallback from an unsafe `still_probe` to `probe`.
     - Safe ordering, metadata, and accepted in-root regular hardlink behavior (`test_still_probe_ordering_metadata_and_accepted_in_root_hardlink`).

3. **`.wavemind/bridge/outbox/gemini-spark/fx2-f7-godot-probe-path-containment/a1/result.json`**
   - Recorded single-line JSON result metadata, source binding with `PROMPT-ID fx2-f7-godot-probe-path-containment a1 a9fdaca73eaccc56`, evidence answers E0-E2, and changed artifact list.

4. **`.wavemind/bridge/outbox/gemini-spark/fx2-f7-godot-probe-path-containment/a1/report.md`**
   - Recorded builder report with source evidence, evidence answers, changes, VM test output observed, limitations, and ABSENT section.

## Test output observed

All test timings below are **VM** timings (`VM`).

1. **Baseline before fix (VM)**:
   Command:
   ```
   python3 -m unittest tests.test_jq1_a3_godot_still_probe_escape tests.test_vadapt_capture_render_helpers.TestGodotHelpers
   ```
   Output (VM):
   ```
   .xxxx.................
   ----------------------------------------------------------------------
   Ran 22 tests in 0.098s

   OK (expected failures=4)
   ```

2. **After B4 containment implementation and pin promotion/expansion (VM)**:
   Command:
   ```
   python3 -m unittest tests.test_jq1_a3_godot_still_probe_escape tests.test_vadapt_capture_render_helpers.TestGodotHelpers
   ```
   Output (VM):
   ```
   ...........................
   ----------------------------------------------------------------------
   Ran 27 tests in 0.087s

   OK
   ```

## Limitations

- Per task instructions, `tests.test_vadapt_godot`, `tests.test_adv_b4_godot_resolve`, and `tests.test_b4_godot_legit_paths` were not executed in the VM because their existing fixtures write frame files and lie outside write ownership.
- Only Godot (`vadapt/godot/from_capture_dir.py` and `tests/test_jq1_a3_godot_still_probe_escape.py`) was modified; Blender and GUI adapters remain untouched under their external owner.

## ABSENT

- None. All requested bound files and evidence items (E0, E1, E2) were established from `bridge/integration`.
