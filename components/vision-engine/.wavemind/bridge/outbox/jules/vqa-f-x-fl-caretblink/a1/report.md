# Source evidence
- `eval/v2proto_flicker.py` was read at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141` (ref `bridge/integration`).
- `tests/test_v2proto_flicker.py`, `eval/v2eval/postpass.py`, `eval/v2eval/run.py`, and `eval/gui_synth/scenes.py` were also read at ref `bridge/integration`.

# Evidence answers
E0: `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`
E1: `        states[self.in_flicker] = C_FLICKER`

# Changes
- `eval/v2x/fl_caretblink.py`: Implemented competing FLICKER tracker variant `FlickerTracker` targeting caret blink using a phase-coherent cohort detector. Tracks per-tile toggle timestamps, groups co-toggling tiles into cohorts, declares FLICKER (4) only on toggle frames where the hash equals two runs earlier, requiring 2 complete runs for cohorts of size <= 4 and 4 complete runs for cohorts of size > 4. Exposes module-level `OPS` counter and `reset_ops()`.
- `tests/test_v2x_fl_caretblink.py`: Added comprehensive unit tests covering synthetic blink half-periods (7, 8, 15, 30, 60), jitter, asymmetric duty cycle, held phase non-emission, third state reset, scrolling sequences, slow fades, static phase, max_half boundaries, OPS increment/reset, ValueError input validation, 2-tile cohort (emitting at 3rd toggle), and 9-tile cohort (requiring 5th toggle).

# Test output observed
- `python3 -m unittest tests.test_v2x_fl_caretblink` returned code 0 (Ran 13 tests in 0.108s, OK).
- `python3 -m unittest tests.test_v2proto_flicker` returned code 0 (Ran 10 tests in 0.145s, OK).
- Harness evaluation `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_caretblink --quick 24`:
  - `fl=eval.v2x.fl_caretblink` VM results:
    - Status: OK
    - MOVED recall / precision: 61686/96893 / 123372/124169
    - FLICKER recall / precision: 7/8 / 3/112
    - mv exact: 61686/96893
    - False relabel ppm: 0
    - Silent miss ppm: 40697
    - Python ops: 5599819
  - Prototype `fl=eval.v2proto_flicker` VM results:
    - Status: OK
    - MOVED recall / precision: 61686/96893 / 123372/124169
    - FLICKER recall / precision: 3/4 / 36/1807
    - mv exact: 61686/96893
    - False relabel ppm: 0
    - Silent miss ppm: 40697
    - Python ops: 3264359

# Limitations
None. All expected test cases pass cleanly without limitations or expected failures.

# ABSENT
None.
