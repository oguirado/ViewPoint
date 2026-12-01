# Report for vqa-f-langx-x1-py-w2 attempt a1

## Source evidence
- Read `vadapt/rtring.py` at ref `bridge/integration` (commit `6818b1d3ebab3c5eea43072109dfa943e8a51021` / `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
- Read `visioncore/layout.py` at ref `bridge/integration`.
- Copy nonce: `PROMPT-ID vqa-f-langx-x1-py-w2 a1 9853d06da5c3ae7a`

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def grid_params(W, H):`

## Changes
- `langx/x1/py_w2/x1.py`: Implemented Kernel K1 (`repack_bgrx_to_rgb`) using numpy strided views without per-pixel loops, Kernel K2 (`damage_tiles`) with both vectorised numpy path and plain loop path, `X1Error` custom exception, and `splitmix64` / `fnv1a_64` algorithms.
- `langx/x1/py_w2/test_x1.py`: Implemented comprehensive unit tests covering 2x2 repack with strides, error conditions (`E_DIM`, `E_STRIDE`, `E_SHORT`, `E_GRID`, `E_RECT`), worked check (1920x1080 s=32), partial bottom edge tiles, pinned SplitMix64/FNV-1a tests, 200 random comparison runs between numpy and plain loops, and fixture loader with graceful skip when absent.
- `langx/x1/py_w2/README.md`: Documented build/test results, fix iteration count, test metrics, line counts, and execution commands.

## Test output observed
```
python3 -m unittest discover -s langx/x1/py_w2 -p test_x1.py
s.........
----------------------------------------------------------------------
Ran 10 tests in 0.176s

OK (skipped=1)
```

## Limitations
- None.

## ABSENT
- None.
