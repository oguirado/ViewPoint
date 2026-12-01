# Report for vqa-f-x-gm-rowhash a1

## Source evidence
Read source from clone of ref `bridge/integration` at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`.
Nonce evidence: `PROMPT-ID vqa-f-x-gm-rowhash a1 21320f18801b5e81`.

## Evidence answers
E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
E1 (request_index 1): ``
E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_rowhash.py`: Implemented global motion estimation using 64-bit polynomial row and column hashing, mode vote counting with uniqueness and margin criteria, column-overlap restricted row hashing for combined moves, exact pixel SAD overlap verification, vectorized `consensus_tiles`, module-level `OPS` tracking with `reset_ops()`, and docstring with TARGET frame time.
- `tests/test_v2x_gm_rowhash.py`: Added comprehensive unit tests in memory with fixed seeds covering vertical and horizontal scrolls, 1080p frame scroll, static header/footer with scrolling middle (marked expectedFailure), diagonal window drag move, flat frames, periodic stripe pattern, consensus tiles mask rules, OPS operations counter, and max_d constraint behavior.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_rowhash`:
  `Ran 10 tests in 0.456s - OK (expected failures=1)`
- `python3 -m unittest tests.test_v2proto_global_motion`:
  `Ran 10 tests in 17.678s - OK`
- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_rowhash --quick 5`:
  `VM: recall_MOVED 646/661 (97.7%), precision_MOVED 1/1 (100.0%), false_relabels 0`

## Limitations
- Static header/footer with middle scroll (`test_static_header_footer_scrolling_middle`): A global motion estimator evaluates whole-frame / full-overlap motion. Static top and bottom bands mean global `(0, 0)` vector matches a large fraction of pixels, causing global estimation to fail to pick a sub-region scrolling vector `(0, 20)`. This test is marked with `@unittest.expectedFailure`.

## ABSENT
None.
