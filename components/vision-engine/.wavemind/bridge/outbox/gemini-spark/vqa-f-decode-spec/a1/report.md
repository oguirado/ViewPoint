# Builder Report: `vqa-f-decode-spec` (attempt `a1`)

## Source evidence

All task files and bound source files were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected `gemini-spark-mcp` GitHub MCP server:

- **PROMPT-ID**: `PROMPT-ID vqa-f-decode-spec a1 ad2be1f3beab28c3`
- **Requested ref**: `bridge/integration`
- **Observed commits on `bridge/integration`**:
  - Branch base commit at `create_branch`: `707779a2a58c23e0168ad33250db9c10ea18f14f`
  - Head commit at initial read time: `af479f741c52132449ad4ae67488d05db2c8fca4`
  - Task dispatch commit: `ec302e1951d8c1f29e896e1d844d7a47682ccf34`
  - `task.json` `observed_source_commit`: `1214db604104cc1532e3d8476ca106a361b47c99`
  - None of the bound source files (`visioncore/decode.py`, `vadapt/synth/pngenc.py`, `tests/test_decode.py`) changed between `1214db604104cc1532e3d8476ca106a361b47c99` and `707779a2a58c23e0168ad33250db9c10ea18f14f`.
- **Task card and metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-decode-spec/a1/task.md` (git blob SHA `37b86e45464c0ffe592d522fa7b82ad31225590f`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-decode-spec/a1/task.json` (git blob SHA `f126057a21a9f2c058325b90d794f06e17d8f057`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-decode-spec/a1/PROMPT.md` (in commit `ec302e1951d8c1f29e896e1d844d7a47682ccf34`)
- **Bound source files read at `bridge/integration`** (blob SHAs obtained via `get_file_contents(..., ref="bridge/integration")`, full contents reconstructed from `list_commits(..., sha="bridge/integration")` and `get_commit(..., detail="full_patch")` and verified to match the exact git blob SHAs):
  - `visioncore/decode.py` — git blob SHA `502264b491fcff16ef9cdf825d0b8c75c91dfbeb`, SHA-256 `e111c12d9cd300758e578b217030c9d532e2b1393bbec703110e64e578d679d5` (247 lines, 9,604 bytes)
  - `vadapt/synth/pngenc.py` — git blob SHA `173942189c821fd1fe978cfcad84b8383d4d3319` (44 lines)
  - `tests/test_decode.py` — git blob SHA `e796840af61b28154018cfb4a082f6f571e03839` (186 lines)
  - Additional test and runtime support files read at `bridge/integration` to run `python3 -m unittest tests.test_decode tests.test_decode_fast` in the VM: `tests/test_decode_fast.py` (git blob SHA `0e8c55fa0cc75fba3a89326ff8539d676a6ae144`), `visioncore/__init__.py` (`84c539f406344a39655b26e5a1132900596a3619`), `visioncore/errors.py` (`5ee4220e50400b376c497ff05ddaa830a2716d63`), `visioncore/canon.py` (`f1b9785e6f141514284c954e4ee6a02da035601f`), `visioncore/frame.py` (`4447aefe4245c03a6c94062395fe346ca96b3d0b`), `visioncore/layout.py`, `visioncore/params.py`, `visioncore/ids.py`, and `visioncore/schemas/*.json`.

## Evidence answers

- **E0 (`request_index: 0`)**: `e111c12d9cd300758e578b217030c9d532e2b1393bbec703110e64e578d679d5`
- **E1 (`request_index: 1`)**: `def unfilter(raw, H, stride, bpp):  # @anchor:vc.decode.unfilter`

## Changes

- `docs/spec/DECODE_SPEC.md`: Wrote the complete implementation specification of PNG and `rgb24_raw` frame decoding derived strictly from `visioncore/decode.py`, `vadapt/synth/pngenc.py`, and `tests/test_decode.py` at ref `bridge/integration`, with exact `path:line` citations, all code blocks `<= 10` lines, and `ABSENT` markers where behaviour is undefined in the bound source files.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-decode-spec/a1/report.md`: Created this builder report.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-decode-spec/a1/result.json`: Created single-line canonical JSON result envelope with `PROMPT-ID` nonce binding, evidence answers E0 and E1, and artifact manifest.

## Test output observed

1. **Unit test suite (`python3 -m unittest tests.test_decode tests.test_decode_fast`) [VM]**:
   - Command: `python3 -m unittest tests.test_decode tests.test_decode_fast`
   - Exit code: `0` [VM]
   - Output [VM]:
     ```
     .....................
     ----------------------------------------------------------------------
     Ran 21 tests in 2.107s

     OK
     decode 720p ms: png=293.8 png_fast=64.9
     ```
   - Note: All timings above (`2.107s`, `png=293.8` ms, `png_fast=64.9` ms) are labeled `VM` (observed inside the sandbox VM), never `MEASURED`.

2. **Non-empty gate and citation check (`test -s docs/spec/DECODE_SPEC.md` and `check_spec_citations`) [VM]**:
   - `test -s docs/spec/DECODE_SPEC.md` -> exit code `0` [VM]
   - Citation and identifier verification across all 195 `path:line` and `path:line-line` citations in `docs/spec/DECODE_SPEC.md` -> `errors: 0, warnings: 0` [VM]
   - Code block length check -> 11 code blocks, maximum length 10 lines (`<= 10` lines) [VM]

## Limitations

- The `gemini-spark-mcp` bridge strips `EmbeddedResource` content blocks from `get_file_contents` responses, returning only the first `TextContent` block (`successfully downloaded text file (SHA: <git_blob_sha>)`). Full file bytes were reconstructed from `list_commits` and `get_commit(..., detail="full_patch")` at ref `bridge/integration` and verified to match the exact git blob SHAs returned by `get_file_contents(..., ref="bridge/integration")`.
- All benchmark/test timings were executed in the sandbox VM and are therefore labeled `VM`.

## ABSENT

The following items are not defined in the three bound source files (`visioncore/decode.py`, `vadapt/synth/pngenc.py`, `tests/test_decode.py`) and are marked `ABSENT`:

1. **Decoding support for PNG bit depths other than 8 (`1`, `2`, `4`, `16`) and colour types other than `2` and `6` (`0`, `3`, `4`)**: `ABSENT` (rejected with `"E_VC_PNG"` at `visioncore/decode.py:118-119`).
2. **Adam7 de-interlacing (`interlace != 0`)**: `ABSENT` (rejected with `"E_VC_PNG"` at `visioncore/decode.py:118-119`).
3. **Ancillary chunk interpretation (`gAMA`, `iCCP`, `sRGB`, `cHRM`, `tRNS`, `PLTE`)**: `ABSENT` (ignored by `png` at `visioncore/decode.py:106-112` and bypassed to `png` by `_simple_png` at `visioncore/decode.py:197-198`).
4. **Chunk ordering and duplicate `IHDR` validation**: `ABSENT` in `visioncore/decode.py:105-116`.
5. **Inspection of trailing bytes after `IEND` or post-EOF `d.unused_data`**: `ABSENT` in `visioncore/decode.py:28-29` and `visioncore/decode.py:126-131`.
6. **Thread synchronization on `_GUARD` and `_CV2`**: `ABSENT` in `visioncore/decode.py:160-247`.
7. **`VqaError` class implementation (`visioncore/errors.py`)**: `ABSENT` from the three bound source files (imported via `from .errors import VqaError` at `visioncore/decode.py:9`).
