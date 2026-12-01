# Report for task vqa-v2-fl-deadband (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`
- Reading method: Git repository direct file access in local VM clone at `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`.

## Evidence answers
- E0 (request_index 0): `7556c6d411268eebe7ff56c3748c8698c330036e0391c270d75ed22479b190af`
- E1 (request_index 1): `| `gm` | `estimate_global_motion(prev_luma, cur_luma, max_d)` and `consensus_tiles(prev_luma, cur_luma, s, dx, dy)` | `(dx, dy, score)` or `None`; consensus returns a boolean NumPy mask of shape `(gh, gw)` in row-major order |`

## Changes
- `eval/v2x/fl_deadband.py`:
  - Implemented `deadband_step(state, d, R, M)` pure function operating in 64-bit integers ($inside' = d \le (R + M)$ if $inside$ else $d \le R$).
  - Implemented `FlickerTracker(n_tiles, max_half=64)` class following `eval/v2x/README.md` API specification.
  - Per tile: tracks same-phase run lengths and applies deadband hysteresis with $R=1, M=1$.
  - Emits `FLICKER` (4) on toggle frames in a two-hash cycle while inside periodic state; half-period is latest run length clipped to `1..max_half`.
  - Resets state on third hash or invalid state transitions.
  - Exposes module-level integer `OPS` counter and `reset_ops()`.
- `tests/test_v2x_fl_deadband.py`:
  - Added unit test suite for `deadband_step` pinning Dead Band Theorem (1000 events at $M=0$, 1 event at $M=5$).
  - Added unit test suite for `FlickerTracker` covering 30-frame half period, $\pm 1$ jitter handling, one-off changes, three-hash cycling resets, held frames behavior, and `OPS` counter functionality.

## Test output observed
```
python3 -m unittest tests.test_v2x_fl_deadband tests.test_v2x_fl_hyst2
...................
----------------------------------------------------------------------
Ran 19 tests in 0.087s

OK
```

## Limitations
- None. All requirements and constraints were fully met.

## ABSENT
- None.
