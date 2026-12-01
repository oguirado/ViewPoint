# Task Report: vqa-v1-adv-png-chunks (attempt a1)

## Source evidence
- Read files at ref `bridge/integration` (commit `e17229746fee536408a92a8d04af1c94dd3fe5a0`):
  - `.wavemind/bridge/inbox/jules/vqa-v1-adv-png-chunks/a1/task.md`
  - `.wavemind/bridge/inbox/jules/vqa-v1-adv-png-chunks/a1/task.json`
  - `visioncore/decode.py`
  - `tests/test_decode_malformed_fuzz.py`
  - `tests/test_decode.py`
  - `docs/spec/DECODE_SPEC.md`
- PROMPT-ID: `PROMPT-ID vqa-v1-adv-png-chunks a1 d475103454d03528`

## Evidence answers
- **E0** (request_index 0): `def png(src):  # @anchor:vc.decode.png`
- **E1** (request_index 1): `def _chunks(data):`

## Changes
- `tests/test_adv_png_chunk_families.py`: Created new adversarial test suite in RAM with zlib and struct covering all 17 PNG chunk families:
  - **Bug family B3** (marked as `@unittest.expectedFailure`):
    - `test_ihdr_not_first`: IHDR chunk preceded by `gAMA` chunk is accepted by `png()`.
    - `test_chunks_after_iend`: Trailing `tEXt` chunk after `IEND` is ignored and accepted by `png()`.
    - `test_duplicate_iend`: Duplicate `IEND` chunk is ignored and accepted by `png()`.
    - `test_non_contiguous_idat_runs`: Non-contiguous `IDAT` chunks separated by `gAMA` are concatenated and accepted by `png()`.
    - `test_unknown_critical_chunk_type`: Unknown critical chunk type (`CXXX`) is ignored and accepted by `png()`.
    - `test_zlib_trailing_garbage`: Extra garbage bytes in `IDAT` after zlib stream end are ignored and accepted by `png()`.
  - **Guarantees** (plain passing tests expecting `VqaError("E_VC_PNG")`):
    - `test_iend_missing`: Missing `IEND` chunk.
    - `test_zero_length_idat_only`: IDAT chunk with zero length.
    - `test_crc_mismatch_critical_and_ancillary`: Bad CRC in `IHDR` or `gAMA`.
    - `test_length_field_larger_than_remaining_bytes`: Chunk length 1000 in short buffer.
    - `test_length_2_to_31`: Chunk length 2^31 (2147483648).
    - `test_invalid_bit_depth_and_colour_type_pairs`: Unsupported or invalid bit depth and colour type pairs.
    - `test_interlace_1`: Interlaced PNG (interlace method 1).
    - `test_filter_type_5_in_scanline`: Invalid scanline filter type 5.
    - `test_zlib_stream_truncated`: Truncated zlib compressed payload in `IDAT`.
    - `test_width_or_height_zero`: Width or height zero.
    - `test_width_times_height_overflow`: Width or height exceeding 8192 / overflowing.
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-png-chunks/a1/result.json`: Deliverable result JSON with evidence quotes and metadata.
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-png-chunks/a1/report.md`: Deliverable report Markdown file.

## Test output observed
- Command executed in VM:
  `python3 -m unittest -v tests.test_adv_png_chunk_families tests.test_decode_malformed_fuzz tests.test_decode`
- Summary output:
  `Ran 34 tests in 0.068s`
  `OK (expected failures=7)`
- All 34 unit tests executed successfully across the three modules, with 7 expected failures (6 in `TestAdvPngChunkFamilies` under bug family B3 and 1 in `TestDecodeMalformedFuzz`).

## Limitations
- Timings taken in the VM environment are VM performance measurements only.
- The tests do not fix the bugs in `visioncore/decode.py` (which are outside exclusive write paths); accepted malformed inputs are recorded as expected failures so future fixes turn them into unexpected passes.

## ABSENT
- No files outside exclusive write paths (`tests/test_adv_png_chunk_families.py`, `.wavemind/bridge/outbox/jules/vqa-v1-adv-png-chunks/a1/result.json`, `.wavemind/bridge/outbox/jules/vqa-v1-adv-png-chunks/a1/report.md`) were modified.
- No network, Blender, Godot, X11, or global `sys.modules` mocking was used.
- No frames or pixel buffers were written to disk; all fixtures are generated in RAM.
