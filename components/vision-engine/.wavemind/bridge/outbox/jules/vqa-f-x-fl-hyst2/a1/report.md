# Task Report: vqa-f-x-fl-hyst2 / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- Read files:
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
- `eval/v2x/fl_hyst2.py`: Implemented the `fl_hyst2` FLICKER tracker variant, featuring an explicit two-state automaton with hysteresis (states IDLE, CANDIDATE, LOCKED). Emits FLICKER (state 4) only on toggle frames where the tile hash changed and matches the hash from two runs earlier inside an established two-state cycle. Included vectorised per-tile tracking, integer-only states, input validation, and `OPS` work counter with `reset_ops()`.
- `tests/test_v2x_fl_hyst2.py`: Created unit tests covering blink half-periods 7, 8, 15, 30, and 60 over 120 frames; +/-1 frame jitter; asymmetric duty cycle; held phase non-emission; third state reset; scrolling sequences; slow fades; toggle twice then static; max_half boundaries 1 and 64; OPS counter behavior; input validation error handling; and multi-tile vectorised tracking.

## Test output observed
- `python3 -m unittest tests.test_v2x_fl_hyst2`: Ran 12 tests in 0.069s, OK (exit code 0).
- `python3 -m unittest tests.test_v2proto_flicker`: Ran 10 tests in 0.151s, OK (exit code 0).
- Harness benchmark VM numbers (`python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_hyst2 --quick 24`):
  - `fl=eval.v2x.fl_hyst2`: Status OK (VM), Calls: 2880 (VM), Python opcodes: 105950 (VM), False relabels static jitter: 0 ppm (VM).

## Limitations
- Asymmetric duty cycles where alternating phases differ in length by more than 1 frame (e.g. 10 frames on state A and 20 frames on state B) do not satisfy the +/-1 frame run length agreement criteria and are not locked by `fl_hyst2`.

## ABSENT
- None.
