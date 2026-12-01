# Report: Global Motion Estimation Prototype (vqa-w2-global-motion)

## Source evidence
- Repository ref: `bridge/integration`
- Cloned commit: `a7a3cf99b06a73f453557d0342c972391d74017e`
- Evidence nonce / PROMPT-ID: `PROMPT-ID vqa-w2-global-motion a1 b4f4f9d73e050f83`

## Evidence answers
- E0 (request_index 0): `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`
- E1 (request_index 1): `C_UNCHANGED, C_JITTER, C_CHANGED, C_MOVED, C_FLICKER, C_FROZEN, C_DRIFT = range(7)`

## Changes
- `eval/v2proto_global_motion.py`: Added research prototype implementation for vision v2 global motion estimation containing `estimate_global_motion(prev_luma, cur_luma, max_d)` and `consensus_tiles(prev, cur, s, dx, dy)`. Implements coarse-to-fine top-K pyramid SAD translation search using integer arithmetic and deterministic rules.
- `tests/test_v2proto_global_motion.py`: Added test suite covering vertical scrolls (8, 64, 200, 500 px at 1280x800), horizontal scroll (150 px), scroll with a fixed header band (80 px), flat frame returning `None`, periodic stripes returning `None`, and `consensus_tiles` tile mask matching.

## Test output observed
1. VM Command: `python3 -m unittest tests.test_v2proto_global_motion`
- Exit Code: 0
- Output:
```
......
----------------------------------------------------------------------
Ran 6 tests in 45.574s

OK
```

2. VM Command: `python3 -m unittest discover -s tests -p 'test_gui_synth_scenes*.py'`
- Exit Code: 5
- Output:
```
----------------------------------------------------------------------
Ran 0 tests in 0.000s

NO TESTS RAN
```

## Limitations
- Search radius `max_d` must fit within pyramid levels down to minimum resolution (32x32).
- Pure python/numpy integer SAD pyramid computation without hardware acceleration or C extension.

## ABSENT
- No missing items or unestablished evidence.
