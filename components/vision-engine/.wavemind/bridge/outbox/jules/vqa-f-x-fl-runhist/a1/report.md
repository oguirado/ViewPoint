# Report for task vqa-f-x-fl-runhist (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- Mode: `vm_clone`
- Prompt ID nonce: `cc8fd14973cff012`
- Files read at ref `bridge/integration`:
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
- `eval/v2x/fl_runhist.py`:
  - Implemented `FlickerTracker(n_tiles, max_half=64)` for the V2 claim-only post-pass using run-length histogram consistency.
  - Keeps track of run lengths for states A and B separately per tile.
  - Emits FLICKER (state 4) only on transition frames where the hash changes and the last 2 complete A runs agree within +/- 1 frame and the last 2 complete B runs agree within +/- 1 frame.
  - Held frames where hash does not change are never emitted as FLICKER.
  - Exposes module-level integer `OPS` and `reset_ops()` function.
  - Validates inputs and raises `ValueError` on invalid inputs like prototype.
- `tests/test_v2x_fl_runhist.py`:
  - Implemented unit tests covering synthetic blink half-periods (7, 8, 15, 30, 60 over 120 frames with exact emission frames), +/-1 frame jitter, asymmetric duty cycle, held phase non-emission, third state breaking two-state cycle, scrolling sequences, slow fades, toggle twice then static, max_half boundaries (1 and 64), OPS counting and resetting, and ValueError input validation.

## Test output observed
- Unit tests:
  - `python3 -m unittest tests.test_v2x_fl_runhist`:
    `Ran 11 tests in 0.043s` -> `OK` (return code 0)
  - `python3 -m unittest tests.test_v2proto_flicker`:
    `Ran 10 tests in 0.163s` -> `OK` (return code 0)
- Pluggable harness evaluation:
  - Command: `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_runhist --quick 24`
  - VM Numbers from LEADERBOARD.md:
    - Variant: `fl=eval.v2x.fl_runhist`
    - Status: `OK`
    - MOVED recall / precision: `1938/3343 / 1/1` (VM)
    - FLICKER recall / precision: `6/7 / 18/247` (VM)
    - mv exact: `1938/3343` (VM)
    - False relabel ppm: `0` (VM)
    - Silent miss ppm: `60511` (VM)
    - Python ops: `773674` (VM)

## Limitations
- The tracker requires 2 complete A runs and 2 complete B runs before emitting FLICKER on the frame transition entering the 3rd A run. Sequences shorter than 4 complete half-periods do not emit FLICKER claims.

## ABSENT
- None.
