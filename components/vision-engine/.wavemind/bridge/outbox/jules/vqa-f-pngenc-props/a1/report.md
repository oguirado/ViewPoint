# Report for vqa-f-pngenc-props / attempt a1

## Source evidence
- Read files at ref `bridge/integration` (commit `1e01dda7138c8be236d1b72ea62f262ab98a6a34`):
  - `vadapt/synth/pngenc.py` (SHA-256: `06944882e92016dff45c9b5658d57a301cfc3e4b153bec06c1766b42e953f1a4`)
  - `visioncore/decode.py`
  - `tests/test_synth_gen.py`
- Prompt nonce: `PROMPT-ID vqa-f-pngenc-props a1 7f86405f1bd4fa39`

## Evidence answers
- E0: `06944882e92016dff45c9b5658d57a301cfc3e4b153bec06c1766b42e953f1a4`
- E1: `def _chunk(tag, data):`

## Changes
- Created `tests/test_pngenc_props.py`:
  - Added property tests for `_chunk`: verified returned chunk header, tag, body, and CRC against `zlib.crc32(tag + data)`; added negative test for non-bytes input raising `TypeError`.
  - Added property tests for `_paeth`: verified against the PNG spec predictor implementation across 16^3 = 4096 reduced grid values; added negative test for invalid type input raising `TypeError`.
  - Added property tests for `_filter_row`: verified filter types 0..4 followed by unfiltering in test reconstructs original uint8 row identically; added negative test for filter type outside range raising `IndexError`.
  - Added property tests for `encode_png`: across fixed seeds 0 to 9, for RGB `(H, W, 3)` and RGBA (`alpha` shape `(H, W)`) arrays from 1x1 to 17x9 pixels, verified decoding `encode_png` bytes with `visioncore.decode.png` produces exact match for filters 0 to 4 and cycle mode -1. Added negative tests for filter outside range raising `IndexError`, non-uint8 float array raising `VqaError("E_VC_PNG")` on decode, and mismatching alpha shape raising `ValueError`.
- Created `.wavemind/bridge/outbox/jules/vqa-f-pngenc-props/a1/result.json` and `.wavemind/bridge/outbox/jules/vqa-f-pngenc-props/a1/report.md`.

## Test output observed
- Command: `python3 -m unittest tests.test_pngenc_props`
  - Output:
    ```
    ..........
    ----------------------------------------------------------------------
    Ran 10 tests in 11.339s

    OK
    ```
  - Exit code: 0 (VM timing: 11.339s)

- Command: `python3 -m unittest tests.test_synth_gen tests.test_decode`
  - Output:
    ```
    ...........
    ----------------------------------------------------------------------
    Ran 11 tests in 0.061s

    OK
    ```
  - Exit code: 0 (VM timing: 0.061s)

## Limitations
None.

## ABSENT
None.
