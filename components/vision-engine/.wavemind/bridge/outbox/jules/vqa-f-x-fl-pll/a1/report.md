# Task Report: vqa-f-x-fl-pll / attempt a1

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
PROMPT-ID line: `PROMPT-ID vqa-f-x-fl-pll a1 1ccb8945c0433bee`

Bound files read:
- `eval/v2proto_flicker.py`
- `tests/test_v2proto_flicker.py`
- `eval/v2eval/postpass.py`
- `eval/v2eval/run.py`
- `eval/gui_synth/scenes.py`

## Evidence answers
- E0 (request_index 0): `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`
- E1 (request_index 1): `        states[self.in_flicker] = C_FLICKER`
- E2 (request_index 2): `        # --- Declare FLICKER as soon as the 4th half-period (2 full periods) reaches target H ---`

## Changes
- `eval/v2x/fl_pll.py`:
  Implemented `FlickerTracker(n_tiles, max_half=64)` phase-locked toggle tracker variant for FLICKER detection.
  - Predicts toggle frames after two completed runs of similar length (consecutive or same-phase).
  - Counts hits on toggles arriving within +/- 1 frame of prediction.
  - Locks after 2 consecutive hits.
  - Emits FLICKER (4) ONLY on hit toggles while locked (never on held frames).
  - Re-estimates period as integer moving average of recent runs.
  - Vectorised using NumPy with `OPS` operation counter and `reset_ops()`.
  - Input validation via `_as_u64_hashes` raising `ValueError` on bad inputs.

- `tests/test_v2x_fl_pll.py`:
  Implemented unit test suite covering:
  - Blink half-periods 7, 8, 15, 30, and 60 frames over 120 frames with exact emission assertions.
  - +/- 1 frame jitter tolerance.
  - Asymmetric duty cycle tracking.
  - Verification that held phases are never emitted as FLICKER.
  - Third state breaking two-state cycle.
  - Scrolling sequences of distinct hashes.
  - Slow fades over 40 distinct hashes.
  - Toggling twice then static.
  - `max_half` boundaries (1 and 64).
  - `OPS` counter tracking and resetting.
  - Input validation for invalid arguments.
  - Multi-tile vectorised tracking.

## Test output observed
- `python3 -m unittest tests.test_v2x_fl_pll`:
```
............
----------------------------------------------------------------------
Ran 12 tests in 0.121s

OK
```
Return code: 0

- `python3 -m unittest tests.test_v2proto_flicker`:
```
..........
----------------------------------------------------------------------
Ran 10 tests in 0.148s

OK
```
Return code: 0

- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_pll --quick 24`:
Executed successfully on DEV split (VM results):
`fl=eval.v2x.fl_pll` achieved 100% precision on UNCHANGED tile-frames (329468/329468), eliminating false FLICKER declarations on held frames.

## Limitations
- None identified; all algorithm requirements and failure modes tested and passed.

## ABSENT
- None.
