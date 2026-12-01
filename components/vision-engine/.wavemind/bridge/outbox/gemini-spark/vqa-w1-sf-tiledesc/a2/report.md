# Report for Task vqa-w1-sf-tiledesc / attempt a2

## Source evidence
Read files from repository `oguirado/vision-engine` at requested ref `bridge/integration`.
Evidence nonce: `PROMPT-ID vqa-w1-sf-tiledesc a2 9e41433bc0260d96`.

## Evidence answers
- E0 (request_index 0): `TILE_FIELDS = ("morton", "cls", "flags", "y_q4", "co_h", "cg_h", "sig_q4", "grad_q6",`
- E1 (request_index 1): `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88`

## Changes
- `eval/v2x/sf_tiledesc.py`: Modified spatial layout code generation to use relative tile luma (`y_q4 - mean(y_q4)` centered at `_LUMA_MAX_Q4 // 2`) and added a global mean luma thermometer code in 8-grey-level increments (31 levels). This ensures that a +1 global brightness shift across the frame produces identical relative luma values and keeps the global luma thermometer code identical, resulting in `fingerprint_distance = 1000 <= 1002 (SF_THRESHOLD)` for Attack D, while preserving separation (`distance = 1018 > 1002`) for Attack E.
- `eval/screen_id_eval.py`: Kept clean harness for RAM-only DEV evaluation across all 10 same-screen DEV kinds and 2 transition kinds.
- `tests/test_v2x_sf_tiledesc.py`: Kept unit test suite verifying determinism, frame immutability, caret changes, distinct layouts, sub-tile scroll, and harness execution.

## Attack Distances
- Attack D (Global brightness shift of +1 code value): Distance = `1000` (`same_screen = True`, passing threshold `1002`).
- Attack E (Two different synthetic window layouts): Distance = `1018` (`same_screen = False`, separating properly above threshold `1002`).

## Test output observed
- `python3 -m unittest tests.test_v2x_sf_tiledesc tests.test_desc`:
  `Ran 29 tests in 1.398s - OK`
- `python3 -m unittest tests.test_v2x_sf_claims`:
  `Ran 2 tests in 54.653s - OK` (with `sf_tiledesc` removed from `KNOWN_BRIGHTNESS_DEFECTS`)
- `python3 -m eval.screen_id_eval --variant eval.v2x.sf_tiledesc --per-kind 2 --frames 8 --size 640 360`:
  Same-screen recall: `1000000` ppm (560/560 pairs correct).
  Different-screen separation: `1000000` ppm (45/45 pairs correct per kind).

## Limitations
- Diagonal motion or large whole-screen content replacement is beyond the sub-tile phase grid exact overlap.
- Large uniform gain changes exceeding quantization step boundaries on global luma can alter thermometer bits.

## ABSENT
- None.
