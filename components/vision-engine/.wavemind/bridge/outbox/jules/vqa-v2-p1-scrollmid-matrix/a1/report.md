# Report for vqa-v2-p1-scrollmid-matrix / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`
- PROMPT-ID: `PROMPT-ID vqa-v2-p1-scrollmid-matrix a1 fbccfcc19947d0d7`

## Evidence answers
- E0: `f8e993937ceb4c4df3c06d8863662dd6ca4e04826aa0138a53387acd36400805`
- E1: `"""eval/v2x/gm_rowhash.py - Row-hash matching global motion estimator.`

## Changes
- `tests/test_p1_scrollmid_matrix.py`: Created task-specific acceptance matrix test for Problem P1. Generates 640x360 luma scenes in RAM with seed `0x5EED` (12 scrolling middle scenes with static header/footer heights 32, 64, 96 and dy 1, 5, -9, 16, plus 5 control scenes). Evaluates all discovered `gm_*` variant modules in `eval/v2x`, validates API contract (`estimate_global_motion` and `consensus_tiles`), records detect/miss outcomes and middle-band tile claim shares, asserts exact match with explicit table `KNOWN_P1`, and prints one JSON line to stdout.

## Test output observed
```
Ran 2 tests in 7.513s

OK
```

## Limitations
- Performance VM timings are labeled as VM, never MEASURED; host determines final performance.
- The `KNOWN_P1` table documents known limitations of pure global motion estimators when faced with scrolling middle regions on static headers/footers.

## ABSENT
- None.
