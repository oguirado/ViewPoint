# Report: jq1-a1-flat-exact-alias-bypass (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files read:
  - `eval/v2x/gm_bands_hv.py`
  - `tests/test_v2x_gm_bands_hv_adversarial.py`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `eval/v2x/gm_bands_hv.py`: `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- **E1 (request_index 1)**: Line 51 of `eval/v2x/gm_bands_hv.py`: `@_per_call`

## Changes
- `tests/test_jq1_a1_flat_exact_alias_bypass.py`:
  - Created test module pinning D-A1-ALIAS behavior in `gm_bands_hv.py`.
  - Constructed exact sparse-block translation test scene with uint8 arrays (480, 640) filled with 250, three 1x128 glyph lines (values 0..149) generated via `default_rng(101)` and pasted into `prev` at rows 180, 188, 196 (cols 256..383) and `cur` at rows 156, 164, 172 (cols 256..383), plus 1-pixel translating edge anchors of luma 80 at `prev[32, 8]` -> `cur[8, 8]` and `prev[460, 630]` -> `cur[436, 630]`.
  - Asserted `gm_bands_hv.estimate_global_motion(prev, cur, max_d=200)` returns `(0, -24, 0)` with strict Python ints under `@unittest.expectedFailure` tagged with `D-A1-ALIAS`.
  - Asserted `gm_bands_hv.consensus_tiles(prev, cur, s=16, dx=0, dy=-24)` matches an independent pixel-loop oracle verifying that tile is True iff some in-bounds pixel changed in place and every in-bounds destination pixel has a valid translated source with identical luma.

## Test output observed
Execution timing in sandbox: VM timing.
Command: `python3 -m unittest tests.test_jq1_a1_flat_exact_alias_bypass`
Output:
```
.x
----------------------------------------------------------------------
Ran 2 tests in 0.164s

OK (expected failures=1)
```

## Limitations
- None noted.

## ABSENT
- None.
