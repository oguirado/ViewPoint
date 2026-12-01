# Report: Single Pixel Clock Chrome Trim Test Pinning

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Evidence binding: `PROMPT-ID jq1-a1-single-pixel-clock-chrome-trim a1 efe44fa4068f709f`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_single_pixel_clock_chrome_trim.py`:
  - Created unit test file pinning single-pixel clock variations in static header/footer chrome (`D-A1-F4-CLOCK`).
  - Added helper `_build_frame_pair(textured=True)` generating RAM uint8 (480, 640) frame pairs with `np.random.default_rng(404)`:
    - Header rows 0..49 (seeded textured or flat luma-60), header pixel (5,5) XORed by 255 in `cur`.
    - Footer rows 440..479 (seeded textured or flat luma-60).
    - Random body rows 50..439 translated up 24 rows (`cur[50:416] = prev[74:440]`), with rows 416..439 filled with fresh random bytes.
  - Implemented `test_textured_chrome_single_pixel_clock`: asserts `estimate_global_motion(prev, cur, max_d=200)` returns `(0, -24, score)` with integer score on textured chrome.
  - Implemented `@unittest.expectedFailure` test `test_flat_chrome_single_pixel_clock_d_a1_f4_clock`: tests flat luma-60 chrome variant and documents the defect where `estimate_global_motion` currently returns `None`.
  - Implemented `test_consensus_tiles_chrome_and_footer`: asserts `consensus_tiles(prev, cur, s=16, dx=0, dy=-24)` leaves the first three tile rows (0, 1, 2) and all fully footer-contained tile rows (28, 29) as `False`.

## Test output observed
```
python3 -m unittest -v tests.test_jq1_a1_single_pixel_clock_chrome_trim
test_consensus_tiles_chrome_and_footer (tests.test_jq1_a1_single_pixel_clock_chrome_trim.TestSinglePixelClockChromeTrim.test_consensus_tiles_chrome_and_footer)
Require consensus_tiles at the truth vector (0,-24) and s=16 to leave ... ok
test_flat_chrome_single_pixel_clock_d_a1_f4_clock (tests.test_jq1_a1_single_pixel_clock_chrome_trim.TestSinglePixelClockChromeTrim.test_flat_chrome_single_pixel_clock_d_a1_f4_clock)
D-A1-F4-CLOCK: Flat luma-60 chrome with a single-pixel header clock change ... expected failure
test_textured_chrome_single_pixel_clock (tests.test_jq1_a1_single_pixel_clock_chrome_trim.TestSinglePixelClockChromeTrim.test_textured_chrome_single_pixel_clock)
Require estimate_global_motion at max_d=200 to emit (0,-24) with integer score ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.119s

OK (expected failures=1)
```

Timing classification: VM timing observed in environment.

## Limitations
- None.

## ABSENT
- None.
