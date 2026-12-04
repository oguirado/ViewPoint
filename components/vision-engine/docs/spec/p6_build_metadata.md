# P6 Trusted Build Metadata and Tree-Digest Specification

Status: **NORMATIVE** for P6 packaged-installation identity (`vqa.measurer-identity/v1`).
Candidate surface: `eval/identity_probe.py`. Judge surface: `eval/identity_fixtures.py` and `tests/test_eval_identity_probe.py`.

## 1. Purpose and Scope

In a Git checkout, `eval/identity_probe.py` resolves `ve_commit` and `ve_worktree_state` from Git (`HEAD^{commit}` and `git status --porcelain --untracked-files=normal`). A packaged `vision-engine` installation (such as an unpacked wheel or `site-packages` directory) contains no `.git` metadata.

This specification defines `<install_root>/ve_build_metadata.json` and the `vqa.tree-digest/v1` algorithm that cryptographically binds build provenance (`ve_commit`, `ve_worktree_state`) to the exact installed `vision-engine` runtime file bytes under `<install_root>`.

## 2. Install Root, Precedence, Startup Boundary, and Metadata Path

- **`<install_root>`**: The directory containing the installed `vision-engine` top-level packages (`visioncore/`, `vmem/`, `vadapt/`, `vnative/`).
  - In a source checkout, `<install_root>` is the repository root.
  - In a packaged install, `<install_root>` is the target `site-packages` (or unpacked wheel) root containing `visioncore/`, `vmem/`, `vadapt/`, `vnative/`, optional native artefacts (such as `build/native/visioncore_native.abi3.so`), optional top-level `*.dist-info/` wheel metadata directories, and (when running the standalone CLI probe) `eval/__init__.py` and `eval/identity_probe.py`.
  - Packaged evaluation runs `PYTHONPATH=<install_root> python3 -B -P -m eval.identity_probe ...` with `PYTHONDONTWRITEBYTECODE=1` so no bytecode caches are written. Therefore `eval/identity_probe.py` MUST import only the Python standard library, `visioncore`, and `vnative`.
  - **Lexical `<install_root>` derivation (no symlink dereferencing)**: Because `Path.resolve()` follows symbolic links and would silently mask a symlinked `<install_root>`, the probe MUST derive `<install_root>` lexically without resolving symlinks — for example `Path(os.path.abspath(__file__)).parents[1]` (from `<install_root>/eval/identity_probe.py`) or `Path(os.path.abspath(params.__file__)).parents[1]`, NOT `Path(__file__).resolve().parents[1]`. If `<install_root>` does not exist, is a symbolic link (`install_root.is_symlink()`), or is not a directory (`not install_root.is_dir()`), the probe MUST fail closed and emit `"ve_commit": "absent"` and `"ve_worktree_state": "absent"`.
- **Checkout precedence (fail-closed)**:
  1. After verifying `not install_root.is_symlink() and install_root.is_dir()`, if `(<install_root> / ".git").exists()` is `True`, the probe MUST run Git checkout verification only (comparing `Path(toplevel).resolve() == install_root.resolve()` on `git rev-parse --show-toplevel --verify HEAD^{commit}`, then checking `git status --porcelain --untracked-files=normal` with `GIT_*` environment variables scrubbed) and MUST NOT inspect or fall back to `<install_root>/ve_build_metadata.json` even if Git verification fails or a valid `ve_build_metadata.json` is present.
  2. Only when `(<install_root> / ".git").exists()` is `False` may the probe inspect `<install_root>/ve_build_metadata.json`.
- **Metadata file location**: `<install_root>/ve_build_metadata.json`. It MUST be a regular file and MUST NOT be a symbolic link (`not path.is_symlink() and path.is_file()`).
- **Startup trust boundary**: Because the Python interpreter executes startup hooks and imported package initialisers (such as `sitecustomize.py`, `.pth` files when `<install_root>` is an active `site-packages` directory, `eval/__init__.py`, `visioncore`, and `vnative`) before `compute_tree_sha256` runs, a verified receipt binds **only the bytes present on disk under `<install_root>` when the probe runs** and is NOT preventive evidence that no unverified code executed during interpreter start-up.

## 3. Metadata File Format (`vqa.build-metadata/v1`)

`<install_root>/ve_build_metadata.json` MUST be valid UTF-8 text in strict `visioncore.canon` canonical JSON form (`canon.is_canonical(text) == True`: sorted keys, compact `,` and `:` separators, `ensure_ascii=False`, integer-only numeric rules rejecting floats/`NaN`/`Infinity`, no duplicate keys, and a single trailing `\n`).

The root JSON value MUST be a flat JSON object with the exact 4 keys below (no missing keys, no additional keys):

| Key | Type | Constraint |
| --- | --- | --- |
| `schema` | `str` | Exact literal `"vqa.build-metadata/v1"` |
| `tree_sha256` | `str` | 64 lowercase ASCII hex characters matching `^[0-9a-f]{64}$` |
| `ve_commit` | `str` | 40 or 64 lowercase ASCII hex characters matching `^[0-9a-f]{40}(?:[0-9a-f]{24})?$` |
| `ve_worktree_state` | `str` | Exact literal `"clean"` or `"dirty"` (`"absent"` is forbidden) |

Canonical wire example:

```json
{"schema":"vqa.build-metadata/v1","tree_sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","ve_commit":"b601f0c4a9e3d2b1087654321fedcba987654321","ve_worktree_state":"clean"}
```

## 4. Tree-Digest Algorithm (`vqa.tree-digest/v1`)

`compute_tree_sha256(install_root)` hashes every regular file under `<install_root>` except an explicit relative-path denylist, failing closed (`return None`) on any structural, symlink, or bytecode violation:

1. **Root validation and required packages**:
   - `<install_root>` itself MUST exist, MUST NOT be a symbolic link, and MUST be a directory (`not install_root.is_symlink() and install_root.is_dir()`); otherwise fail closed (`return None`).
   - Required package directories at the top level of `<install_root>`: `visioncore`, `vmem`, `vadapt`, `vnative`. Every required directory MUST exist, MUST NOT be a symbolic link, and MUST be a directory (`not d.is_symlink() and d.is_dir()`); otherwise fail closed (`return None`).

2. **Full-tree scan and explicit relative-path denylist**:
   - Scan `<install_root>` recursively from `<install_root>` itself, hashing every regular file under `<install_root>` EXCEPT the following explicit denylist of runner and installer paths:
     - `<install_root>/ve_build_metadata.json` (`entry.parent == <install_root>` and `entry.name == "ve_build_metadata.json"`): excluded only when it is a non-symlink regular file (`not entry.is_symlink() and entry.is_file()`); if it is a symbolic link, directory, or other non-regular entry, fail closed (`return None`).
     - `<install_root>/eval/identity_probe.py` (`entry.parent == <install_root> / "eval"` and `entry.name == "identity_probe.py"`):
       - If `<install_root>/eval` exists, it MUST be a non-symlink directory (`not d.is_symlink() and d.is_dir()`); if `<install_root>/eval` is a symbolic link or non-directory, fail closed (`return None`).
       - Traversal MUST descend into `<install_root>/eval`. Inside `<install_root>/eval`, ONLY the single file `identity_probe.py` (`<install_root>/eval/identity_probe.py`) is excluded, and ONLY when it is a non-symlink regular file (`not entry.is_symlink() and entry.is_file()`); if `<install_root>/eval/identity_probe.py` is a symbolic link, directory, or other non-regular entry, fail closed (`return None`).
       - Every other entry under `<install_root>/eval/` (including `eval/__init__.py`, which Python imports at `python3 -m eval.identity_probe` startup) MUST be scanned and subject to rule 3 below: regular files are hashed, subdirectories are traversed recursively, and any symlink, `__pycache__`/`.pyc`/`.pyo`, or non-regular entry fails closed (`return None`).
     - `<install_root>/<top>.dist-info/{RECORD,INSTALLER,direct_url.json}` (`entry.parent.parent == <install_root>`, `entry.parent.name.endswith(".dist-info")`, and `entry.name in {"RECORD", "INSTALLER", "direct_url.json"}`):
       - Any top-level entry under `<install_root>` whose name ends with `".dist-info"` MUST be a non-symlink directory (`not d.is_symlink() and d.is_dir()`); if it is a symbolic link or non-directory, fail closed (`return None`).
       - **Design choice for `*.dist-info/`**: PEP 427 / PEP 610 wheel installers rewrite `RECORD` (which would otherwise circularly depend on `ve_build_metadata.json`), write `INSTALLER`, and write `direct_url.json` at install time, whereas all other `*.dist-info/` contents (`METADATA`, `WHEEL`, `entry_points.txt`, `top_level.txt`, licenses, or post-install additions) ship inside the wheel or reflect post-build tampering visible to `importlib.metadata` consumers. Therefore traversal MUST descend into `<install_root>/<top>.dist-info/` and hash every regular file inside it EXCEPT the three direct children `RECORD`, `INSTALLER`, and `direct_url.json`.
       - Each of `RECORD`, `INSTALLER`, and `direct_url.json` directly inside `<install_root>/<top>.dist-info/` is excluded ONLY when it is a non-symlink regular file (`not entry.is_symlink() and entry.is_file()`); if any of those three names is a symbolic link, directory, or other non-regular entry, fail closed (`return None`).
       - Every other entry inside `<install_root>/<top>.dist-info/` (including `METADATA`, `WHEEL`, `entry_points.txt`, subdirectories such as `licenses/...`, or extra files) MUST be scanned and subject to rule 3 below, so post-build edits or injected files inside `<install_root>/<top>.dist-info/` invalidate `tree_sha256`.
   - **Scope of exclusions**: The denylist applies exclusively at the exact relative paths above (`ve_build_metadata.json`, `eval/identity_probe.py`, and `<top>.dist-info/{RECORD,INSTALLER,direct_url.json}`). Any entry with those names at any other depth — for example `visioncore/eval/identity_probe.py`, `vadapt/nested-0.1.0.dist-info/RECORD`, `<top>.dist-info/sub/RECORD`, or `vmem/ve_build_metadata.json` — and every other file or directory under `<install_root>` (including top-level `.so` or `.py` files, `build/native/...`, `build/lib/...`, and extra package directories) MUST be scanned and subject to rule 3 below.

3. **Directory traversal, symlink rejection, and bytecode fail-closed rule**:
   - For every non-excluded entry encountered during traversal:
     - If `entry.is_symlink()` is `True` (including symlinks named `__pycache__`, `.pyc`, or `.pyo`, and including dangling symlinks): **fail closed immediately** (`return None`).
     - If `entry.name == "__pycache__"` or `entry.name.endswith((".pyc", ".pyo"))`: **fail closed immediately** (`return None`). Bytecode files (including sourceless `.pyc` and `.pyo` files) and `__pycache__` directories MUST NOT be skipped or hashed; their presence anywhere inside scanned `<install_root>` paths fails closed.
     - Else if `entry.is_dir()` is `True`: recurse into `entry`.
     - Else if `entry.is_file()` is `True`: include `entry`.
     - Else (FIFO, socket, device, or unreadable entry): **fail closed immediately** (`return None`).
   - If the resulting set of included regular files is empty, fail closed (`return None`).

4. **Path normalisation**:
   - Normalise each included regular file path relative to `<install_root>` using forward-slash POSIX separators (`entry.relative_to(install_root).as_posix()`), with no leading `./` or `/`, for example `"_native_extra.abi3.so"`, `"build/native/visioncore_native.abi3.so"`, `"vadapt/vserve.py"`, `"visioncore/params.py"`.
   - File modification times (`mtime`), inode numbers, and permission bits are NOT hashed.

5. **File hashing, ordering, and digest encoding**:
   - Hash every included regular file's raw bytes (including zero-byte regular files) with SHA-256 as 64 lowercase ASCII hex characters: `sha256_hex = hashlib.sha256(raw_bytes).hexdigest()`.
   - Construct `files_map = {normalised_posix_path: sha256_hex, ...}`.
   - Serialize the canonical JSON envelope:
     ```python
     envelope_bytes = canon.dumps({
         "files": files_map,
         "schema": "vqa.tree-digest/v1",
     }).encode("utf-8")
     ```
     `canon.dumps` orders keys by ascending Unicode codepoint order (`"files"` then `"schema"`, and all normalised POSIX paths inside `"files"` sorted lexicographically by codepoint), using compact separators `","` and `":"`, `ensure_ascii=False`, and one trailing `"\n"`.
   - Encode `tree_sha256 = hashlib.sha256(envelope_bytes).hexdigest()` (64 lowercase ASCII hex characters).

## 5. Verification and Failure Semantics

When `not install_root.is_symlink() and install_root.is_dir()` holds and `(<install_root> / ".git").exists()` is `False`:

1. Read and validate `<install_root>/ve_build_metadata.json` against Section 2 and Section 3.
2. Compute `actual_tree_sha256 = compute_tree_sha256(install_root)` per Section 4.
3. Accept the build metadata if and only if validation succeeds, `actual_tree_sha256` is not `None`, and `actual_tree_sha256 == metadata["tree_sha256"]`.
   - On **accept**: report `"ve_commit": metadata["ve_commit"]` and `"ve_worktree_state": metadata["ve_worktree_state"]`. Per Section 2, this receipt attests that the on-disk bytes present under `<install_root>` when the probe executes match `metadata["tree_sha256"]`; it does NOT prove that no unverified code ran during interpreter start-up before `compute_tree_sha256` was called.
   - On **reject** (missing file, `OSError`, symlinked `<install_root>` or in-tree symlink, non-regular entry under `<install_root>`/`eval/`/`*.dist-info/`, presence of `.pyc`/`.pyo`/`__pycache__`, non-canonical JSON, missing/extra/duplicate keys, float token, schema/field mismatch, missing required package root, or `actual_tree_sha256 != metadata["tree_sha256"]`): report `"ve_commit": "absent"` and `"ve_worktree_state": "absent"`. Never trust `ve_commit` or report `"clean"` when validation fails or the tree digest fails to match.
4. Regardless of metadata acceptance or rejection (or checkout failure), `params_sha256`, `native_lib_sha256`, `ocr_binary_path`, `ocr_binary_sha256`, `tessdata_eng_sha256`, and `python_version` MUST always be computed from the live installed modules and configured OCR assets.
