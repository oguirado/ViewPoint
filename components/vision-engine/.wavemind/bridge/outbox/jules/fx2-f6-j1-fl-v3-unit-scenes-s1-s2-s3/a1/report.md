# Task Report: fx2-f6-j1-fl-v3-unit-scenes-s1-s2-s3 (Attempt a1)

## Source evidence
- Read requested ref `bridge/integration` at observed commit `f4cf3965493a052afbb7b704f94e531c98b84d30`.
- Bound source files examined:
  - `eval/v2x/fl_blinkprior.py`
  - `eval/v2x/README.md`
  - `tests/test_jq1_a2_fl_v3_adversarial_scenes.py`
  - `tests/test_jq1_a2_fl_blinkprior_boundaries.py`
  - `visioncore/desc.py`

## Evidence answers
- **E0 (request_index 0)**: `6f72937854f5c492fc5724855dd42df253efc1bcd288b5d4cccbaf25d46c47e8`
- **E1 (request_index 1)**: `from eval.v2x.fl_blinkprior import FlickerTracker`

## Changes
- Created `tests/test_fx2_f6_j1_fl_v3_unit_scenes_s1_s2_s3.py`:
  - Implemented in-RAM frame generator functions for S1 (translated vertical period-2 stripes), S2 (canvas redraws with integer noise and fixed RGB offsets), S3 (two-state caret with 8-frame runs), and a static control frame.
  - Calculated eager per-tile `xh64` content hashes for all frames via `describe_padded(grid.pad(frame), grid, lazy_xh=False)`.
  - Added ordinary test method `test_fixture_preconditions_and_eager_hashes` verifying frame dimensions, dtypes, byte properties, and eager hash distinctness without importing `fl_v3`.
  - Added four contract test methods decorated with `# fx2-f6-s2-flicker-veto-and-fl-v3` and `@unittest.expectedFailure`:
    1. `test_fl_v3_simultaneous_multi_stream_vector_tracking`: Verifies no FLICKER from S1, S2, or Static control; S3 declares FLICKER at frame 24 with half-period 8 and emits only on departures.
    2. `test_fl_v3_independent_tracker_slot_equivalence`: Verifies single 4-tile tracker matches 4 fresh independent 1-tile trackers across all slots and frames.
    3. `test_fl_v3_slot_permutation_invariance`: Verifies permuting input slots in the 4-tile vector merely permutes output states and half-periods.
    4. `test_fl_v3_reset_isolation_on_slot_replacement`: Verifies extending beyond declaration and replacing a slot with a third hash resets the replaced slot while the unaffected S3 caret continues without resetting.
  - Checked module presence via `importlib.util.find_spec("eval.v2x.fl_v3")` inside each `@unittest.expectedFailure` test body before importing.

## Test output observed
VM execution command:
`python3 -m unittest tests.test_fx2_f6_j1_fl_v3_unit_scenes_s1_s2_s3`

Observed VM output:
```
.xxxx
----------------------------------------------------------------------
Ran 5 tests in 0.426s

OK (expected failures=4)
```

## Limitations
- VM wall timings are labeled as VM diagnostic timings, never MEASURED performance.
- Production implementation of `eval.v2x.fl_v3` is pending; the four future-behaviour contract tests remain under `expectedFailure` until the implementation lands.

## ABSENT
- None.
