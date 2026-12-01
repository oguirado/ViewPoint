# Report jq1-a2-canvas-chroma-cancellation-flicker / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Cloned / observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files read:
  - `visioncore/change.py`
  - `visioncore/desc.py`
  - `visioncore/grid.py`
  - `eval/gui_synth/raster.py`
  - `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`

## Evidence answers
- E0 (request_index 0): `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- E1 (request_index 1): `    r2 = residual(t, state.prev2, p["H_DEAD"], cf | state.cf2)`

## Changes
- `tests/test_jq1_a2_canvas_chroma_cancellation_flicker.py`:
  - Implemented exact canvas texture raster expression from `eval/gui_synth/raster.py`.
  - Added unit test `test_chroma_cancellation_precondition` verifying `describe_padded` yields `co_h == -12` and `cg_h == 0` for independent fixed-seed noise fields.
  - Added unit test `test_three_frame_witness_preconditions` pinning 3-frame witness (seeds 0, 1, 2) pairwise distinct RGB, pairwise distinct eager `xh64` hashes, `r2 <= 28` and `r1 > 35` with `sig_conf` confidence masks.
  - Added `@unittest.expectedFailure` test `test_def_a2_03_canvas_flicker_regression` asserting frame-two class `C_CHANGED` (2) instead of false `C_FLICKER` (4) for DEF-A2-03.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a2_canvas_chroma_cancellation_flicker`
- Output:
```
.x.
----------------------------------------------------------------------
Ran 3 tests in 0.008s

OK (expected failures=1)
```
- Timing: VM timing ~0.008s (VM environment).

## Limitations
- Focused regression test highlights DEF-A2-03 by marking the classification assertion as an expected failure until the perceptual lag-two return rule is fixed in S2.
- Hash inequality is maintained as witness evidence rather than a universal classifier rule.

## ABSENT
- No files or evidence were absent.
