# Report: jq3-r-r1-j13-mutkill-per-window-detector (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`
- Bound source files read:
  - `eval/v2x/per_window_detector.py`
  - `tests/test_v2x_gm_bands_hv.py`
- Source evidence token: `PROMPT-ID jq3-r-r1-j13-mutkill-per-window-detector a1 c19372af16c46f7b`

## Evidence answers
- E0 (request_index 0): SHA-256 of `eval/v2x/per_window_detector.py`: `34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e`
- E1 (request_index 1): Verbatim line 260 of `eval/v2x/per_window_detector.py`:
  `                            ops = None if ops is None or second is None else ops + second`

## Changes
- `tests/test_jq3_r_r1_j13_mutkill_per_window_detector.py`: Created a new test file containing:
  - Unit tests for `PerWindowDetector` real behavior covering operation counts, tile and consensus shape validation, veto factory validation, motion-zero projection on positive flicker, clean-run reset/settle, interleaved identity stream isolation, and concurrent multi-target thread isolation.
  - An embedded AST mutation harness and AST transformers for all 7 named catalogue sites (M1 through M7) verifying that every real assertion passes on unmodified code and every mutant assertion fails with an `AssertionError`.

## Test output observed
Ran 14 tests in 0.332s:
```
python3 -m unittest tests.test_jq3_r_r1_j13_mutkill_per_window_detector
..............
----------------------------------------------------------------------
Ran 14 tests in 0.332s

OK
```

Also verified alongside existing detector context tests:
```
python3 -m unittest tests.test_jq3_r_r1_j13_mutkill_per_window_detector tests.test_jq2a_m5_c1_detector_contexts_implementation
.......................
----------------------------------------------------------------------
Ran 23 tests in 0.555s

OK
```

VM timing: VM execution time ~0.35s per test run.

## Limitations
None. All 7 named mutation sites are killed with `AssertionError` and all real assertions pass.

## ABSENT
Nothing absent.
