# Report: vqa-w2-global-motion (attempt a2)

## Source evidence
- Observed commit: `e8ad46ddf464a93506e6c86567476c859e3bb7d0` at ref `bridge/integration`
- Bound source files read:
  - `eval/v2proto_global_motion.py`
  - `tests/test_v2proto_global_motion.py`
  - `visioncore/change.py`
  - `visioncore/layout.py`
- PROMPT-ID nonce: `aebdb1441acb157a`

## Evidence answers
- E0 (request_index 0): `03b5e0ab8e96d016a0728c1312067ec7ba54e8afaefce01f93c7514b8ec4d585`
- E1 (request_index 1): `    # Final scoring and local neighborhood evaluation at Level 0`

## Changes
- `eval/v2proto_global_motion.py`: Redesigned global motion estimation using 1D row and column luma projection SAD search over range `[-max_d, max_d]`, followed by sparse 2D SAD verification on a fixed 8x8 block sample grid and Level-0 local neighborhood refinement. Added SAD evaluation counting (`reset_sad_eval_count` and `get_sad_eval_count`) and alias rejection logic for 1D projection duplicates.
- `tests/test_v2proto_global_motion.py`: Added synthetic tests for large vertical and horizontal scrolls up to half frame size on 1080p frames, fixed header and footer scroll, repeated-text periodic content, and cost regression bounds checking on total SAD evaluations.

## Test output observed
- Command: `python3 -m unittest tests.test_v2proto_global_motion tests.test_v2proto_flicker tests.test_v2proto_subtile`
- Exit Code: 0
- Output:
```
.........................
----------------------------------------------------------------------
Ran 25 tests in 19.786s

OK
```
- Timing note: VM timings labeled as VM.

## Limitations
- None.

## ABSENT
- None.
