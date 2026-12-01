# Report for task vqa-f-langx-x1-py-w1 / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- Read evidence: `PROMPT-ID vqa-f-langx-x1-py-w1 a1 5b131078e1e0bd6a; git clone commit ce5232659a8b4bc7330a4d7033553a97a8b17141 at ref bridge/integration`

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def grid_params(W, H):`

## Changes
- `langx/x1/py_w1/x1.py`: Implementation of `repack_bgrx_to_rgb` (Kernel K1) using NumPy strided views and `damage_tiles` (Kernel K2) with vectorized NumPy and plain loop paths.
- `langx/x1/py_w1/test_x1.py`: Comprehensive test suite including hand-computed unit tests, SplitMix64/FNV-1a 64 test cases, random NumPy vs plain loop comparison test, and optional conformance fixture loader.
- `langx/x1/py_w1/README.md`: Summary of test execution results, LOC, compilation/import fix iterations, and timing.

## Test output observed
```
s..........
----------------------------------------------------------------------
Ran 11 tests in 2.163s

OK (skipped=1)
```

## Limitations
- None.

## ABSENT
- None.
