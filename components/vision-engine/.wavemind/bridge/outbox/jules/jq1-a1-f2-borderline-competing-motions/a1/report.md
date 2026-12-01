# Report for jq1-a1-f2-borderline-competing-motions (attempt a1)

## Source evidence
- Cloned commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc` at ref `bridge/integration`
- Target bound source file: `eval/v2x/gm_bands_hv.py`
- Reference test file: `tests/test_v2x_gm_bands_hv_adversarial.py`
- Nonce: `e26ca1c93c0ce8ed`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_f2_borderline_competing_motions.py`: Created test module containing `TestBorderlineCompetingMotions` with test `test_borderline_competing_motions` decorated with `@unittest.expectedFailure` and commented `D-A1-F2-BORDERLINE`. It allocates uint8 arrays (480, 640) in RAM filled with 40, generates independent (100, 150) and (100, 80) blocks using `np.random.default_rng(912)`, pastes block 1 at (64, 64)->(64, 76) and block 2 at (280, 380)->(270, 380), and asserts that `gm.estimate_global_motion(prev, cur, 100)` returns `None`.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a1_f2_borderline_competing_motions`
- Results:
```
x
----------------------------------------------------------------------
Ran 1 test in 0.035s

OK (expected failures=1)
```

## Limitations
- Execution timed on VM environment (VM timing).
- Offline execution without GPU, network, or display; frames were never written to disk.

## ABSENT
- None.
