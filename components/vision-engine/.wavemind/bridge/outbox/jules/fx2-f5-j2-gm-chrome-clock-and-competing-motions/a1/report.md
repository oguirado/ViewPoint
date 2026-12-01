# Task Report: fx2-f5-j2-gm-chrome-clock-and-competing-motions / attempt a1

## Source evidence
- Bound source ref: `bridge/integration`
- Cloned commit observed: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID nonce: `645c85a4e38e250d`

## Evidence answers
- **E0**: `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- **E1**: `    # Detect static chrome: leading and trailing rows/cols identical in both frames`

## Changes
- Created `tests/test_fx2_f5_j2_gm_chrome_clock_and_competing_motions.py` to cover:
  1. Top vs bottom chrome clock symmetry and vertical reflection recovery (`dy = -16` vs `dy = +16`), confirming `consensus_tiles` leaves header and footer tile rows unmasked (`False`).
  2. Sequential state-leak independence, verifying that intervening evaluation of a refused two-motion scene leaves subsequent calls on top and bottom clock scenes unchanged.
  3. Clock span sweep (below $W/8=40$ at 38, at 40, and above 40 at 42) and edge-interior separation boundaries (row 63 vs row 64), verifying support calculations and masked vs unmasked behavior.
  4. Competing motion runner vetoes ($8 \text{ vs } 3 \implies 727 \text{ vs } 272 \text{ ppt}$, $9 \text{ vs } 3 \implies 750 \text{ vs } 250 \text{ ppt}$, $10 \text{ vs } 2 \implies 833 \text{ vs } 166 \text{ ppt}$), asserting refusal in both original and vertically reflected layouts, plus recovery of the primary vector on the passing fixture.
  5. Applied `@unittest.expectedFailure` and adjacent `# fx2-f5-gm-bands-hv-v21-and-constellation` comments for methods testing new behavior still absent in `eval/v2x/gm_bands_hv.py`.

## Test output observed
```
python3 -m unittest tests.test_fx2_f5_j2_gm_chrome_clock_and_competing_motions
 x.xx
----------------------------------------------------------------------
Ran 4 tests in 0.084s

OK (expected failures=3)
```

## Limitations
None.

## ABSENT
None.
