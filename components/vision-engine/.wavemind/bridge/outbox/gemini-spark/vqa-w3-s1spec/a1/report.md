# Builder Report: `vqa-w3-s1spec` (attempt `a1`)

## Source evidence

All bound files and task metadata were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected `gemini-spark-mcp` GitHub MCP server:

- **Ref requested and read**: `bridge/integration`
- **Observed HEAD commit at `bridge/integration`**: `9dddbc6213ea9516632c3f874c7fe9453ece5286` (and `2e6a2ccaa193bf1f4b1d4a7968c3d08c9e3b10e5` at branch creation, with task dispatch commit `bc19e326913b6e9d3919bd13b960cffc7eb83bf9` and `task.json` `observed_source_commit` `a9e116f4fb9e87c845a77bc3524c8ad19b405675`; none of the four bound source files changed across these commits).
- **Task card and metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w3-s1spec/a1/task.md` (git blob SHA `ea83d7e8c90a09e4e09f756f4fb7bad88f555f5a`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w3-s1spec/a1/task.json` (git blob SHA `d3e16e259a6adfbb5a2e55b698a4d458c7117cb8`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w3-s1spec/a1/PROMPT.md` (in commit `bc19e326913b6e9d3919bd13b960cffc7eb83bf9`)
- **Bound source files read at `bridge/integration`** (blob SHAs from `get_file_contents(..., ref="bridge/integration")`, full file contents reconstructed from `list_commits(..., sha="bridge/integration")` and `get_commit(..., detail="full_patch")` and verified to match the exact git blob SHAs):
  - `visioncore/desc.py` — git blob SHA `2287e5da447e227e0a6c298b60ea9008fead5d1e`, SHA-256 `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88` (200 lines)
  - `visioncore/layout.py` — git blob SHA `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf`, SHA-256 `dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe` (139 lines)
  - `visioncore/params.py` — git blob SHA `377487af75d2b29be65b28b4b7417628590adcc8`, SHA-256 `0d01d9528eb1e53696f758c0c739898bbb0b40b547a692ab5de122fd4408cd9a` (86 lines)
  - `AGENTS.md` — git blob SHA `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825`, SHA-256 `2a340761268320a0df8f2625d6ca7ed9ca6f4a2261fd97e1b57dc11717317d8a` (57 lines)
- **Conflicts noted and resolved in favor of the prompt message**:
  - `AGENTS.md:51` states `Work only on a branch web/<tool>/<task-id>`, whereas the prompt message (and `task.json`) explicitly specifies branch `bridge/vqa-w3-s1spec/a1` opened into `bridge/integration`. Followed the prompt message.
  - `task.md:9` lists `commit a9e116f4fb9e87c845a77bc3524c8ad19b405675` (the commit prior to the dispatch commits `bc19e326...`, `9989dc1e...`, `9dddbc62...`, and `2e6a2cca...` on `bridge/integration`). The bound source files are byte-identical at all of these commits.

## Evidence answers

- **E0 (`request_index: 0`)**: `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88`
- **E1 (`request_index: 1`)**: `def describe_padded(padded, grid, words_prev=None, prev_xh64=None, p=None, prev_tiles=None, y_plane=None, lazy_xh=False):  # @anchor:vc.s1.describe_padded`

## Changes

- `docs/spec/S1_DESCRIPTOR_SPEC.md`: Created the Stage S1 tile descriptor specification derived exclusively from `visioncore/desc.py`, `visioncore/layout.py`, `visioncore/params.py`, and `AGENTS.md` at ref `bridge/integration`, with exact `file:line` citations for the YCoCg-R transform and integer rounding, `luma_of_padded`, `isqrt`, every descriptor field (`y_q4`, `co_h`, `cg_h`, `sig_q4`, `grad_q6`, `edge`, `sig64`, `xh64`, `flags`) with formula, scale, clamp, and dtype, the word-equality (`words_eq`) and `prev_tiles` reuse rule (`_COPY_FIELDS`, `_DESC_FLAGS`), `sig64` sub-block bit packing, eager and lazy `xh64` hashing (`xh64_of`, `_hash_tiles`, `fill_xh64`), `visioncore/layout.py` field offset cross-references, and `ABSENT` markers.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w3-s1spec/a1/report.md`: Created this builder report.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w3-s1spec/a1/result.json`: Created single-line canonical result JSON with `PROMPT-ID` binding, evidence answers E0/E1, and artifact list.

## Test output observed

- `[VM]` Local gate check on staged specification file:
  - Command: `test -s docs/spec/S1_DESCRIPTOR_SPEC.md` -> exit code `0` (file size: 32,877 bytes).
- `[VM]` Local verification of reconstructed `visioncore/desc.py` against `get_file_contents` git blob SHA `2287e5da447e227e0a6c298b60ea9008fead5d1e` -> `match=True`.

## Limitations

- The `gemini-spark-mcp` bridge strips `EmbeddedResource` blocks from `get_file_contents` responses, returning only the first `TextContent` block (`successfully downloaded text file (SHA: <git_blob_sha>)`). Full file contents were obtained via `list_commits` and `get_commit(..., detail="full_patch")` on `bridge/integration` and verified to match the exact git blob SHAs returned by `get_file_contents(..., ref="bridge/integration")`.
- In accordance with the task instructions (`Use the GitHub MCP tools only for: reading files at a ref, creating the branch above, writing the allowed files, and opening the pull request`), only the bound source files were read for the specification.

## ABSENT

The following items are not defined in the four bound source files (`visioncore/desc.py`, `visioncore/layout.py`, `visioncore/params.py`, `AGENTS.md`) and are marked `ABSENT`:

1. **`Grid` class implementation (`visioncore/grid.py`)**: `ABSENT` from the bound source files (`visioncore/desc.py` accesses `grid.s`, `grid.gw`, `grid.gh`, `grid.N`, `grid.H`, `grid.W`, `grid.ident`, `grid.pad(frame)`, `grid.mortons`, `grid.flat`, `grid.ty`, `grid.tx`, and `grid.pad_flags()`).
2. **`VqaError` class implementation (`visioncore/errors.py`)**: `ABSENT` from the bound source files (imported in `visioncore/desc.py:8`, `visioncore/layout.py:5`, `visioncore/params.py:6`).
3. **`canon` module implementation (`visioncore/canon.py`)**: `ABSENT` from the bound source files (imported in `visioncore/params.py:5`).
4. **Rules for setting non-S1 tile flags (`F_SHADE_ONLY`, `F_UI_OCC`, `F_ACTOR_OCC`, `F_GLOBAL_MV`) and Stage S2 fields (`cls`, `resid`, `mv_dx`, `mv_dy`)**: `ABSENT` from the bound source files (Stage S1 leaves `cls`, `resid`, `mv_dx`, `mv_dy` at `0` and masks out non-S1 flags on reuse via `_DESC_FLAGS`).
5. **Explicit clamp operations on `y_q4`, `sig_q4`, `grad_q6`, and `edge`**: `ABSENT` in `visioncore/desc.py:193, 197-199` (only `co_h` and `cg_h` apply `np.clip(..., -128, 127)` at `visioncore/desc.py:194-195`).
6. **External specification chapters (`SPEC_CORE §2`, `SPEC_INT I2`, `VG-0040`)**: `ABSENT` from the bound source files.
