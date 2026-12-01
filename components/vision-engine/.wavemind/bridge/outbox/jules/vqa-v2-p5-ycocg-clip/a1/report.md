# Task Report: vqa-v2-p5-ycocg-clip / a1

## Source evidence
- PROMPT-ID line: `PROMPT-ID vqa-v2-p5-ycocg-clip a1 c27f58cc43709e25`
- Nonce: `c27f58cc43709e25`
- Requested ref: `bridge/integration`
- Observed commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`
- Bound source files read:
  - `docs/spec/S1_DESCRIPTOR_SPEC.md`
  - `docs/spec/S2_CLASSIFY_SPEC.md`

## Evidence answers
- **E0 (request_index 0)**: `597e8dad1a2326be64d2cf3b950cbeff28871f41511a857cc5c5fe95acbce7a8` (SHA-256 of `docs/spec/S2_CLASSIFY_SPEC.md` at ref `bridge/integration`).
- **E1 (request_index 1)**: `# Stage S1 Tile Descriptor Specification (\`visioncore/desc.py\`)` (Verbatim line 1 of `docs/spec/S1_DESCRIPTOR_SPEC.md` at ref `bridge/integration`).

## Changes
- `eval/p5_ycocg_clip.py`: Implemented research prototype for problem P5 integer statistical history clipping using lossless YCoCg lifting, 3x3 neighbourhood statistics, vectorised frame clipping for RGB and Luma, and `clipped_residual` function.
- `tests/test_p5_ycocg_clip.py`: Added unit test suite pinning lossless round trip on sampled RGB values and edges, interior point retention, exterior point clipping to box bounds, idempotence, and noise reduction / moved edge residual dynamics on RAM frames.

## Test output observed
- Command executed in VM: `python3 -m unittest tests.test_p5_ycocg_clip`
- Observed output:
```
.....
----------------------------------------------------------------------
Ran 5 tests in 0.233s

OK
```

## Limitations
- Research prototype implementation for evaluation purposes in `eval/p5_ycocg_clip.py`. All frames and buffers are held in RAM per storage law.

## ABSENT
- None.
