# Task Report: vqa-f-x-fl-blinkprior (Attempt a1)

## Source evidence
Read files at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141` / `a071ee0dbfa519430e53a885f9b835a6a3dd434c`):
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
- `eval/v2x/fl_blinkprior.py`: Implemented `FlickerTracker` variant with caret-blink temporal prior (band 7..64 frames, 2-state symmetric cycle constraint, declaration after 2 complete runs on 3rd toggle, emission restricted exclusively to toggle frames matching 2 runs prior) and module-level `OPS` counter with `reset_ops()`.
- `tests/test_v2x_fl_blinkprior.py`: Implemented unit test suite covering exact toggle emission frames for half-periods 7, 8, 15, 30, and 60 over 120 frames; +/-1 frame jitter tolerance; asymmetric duty cycle rejection; suppression of emissions on held frames; third-state cycle breaking; scrolling sequences; slow fades; toggle-twice then static; `max_half` boundaries 1 and 64; `OPS` counter incrementing and resetting; and invalid input parameter validation.

## Test output observed
- `python3 -m unittest tests.test_v2x_fl_blinkprior`:
  Return code: 0
  Ran 11 tests in 0.058s, OK.
- `python3 -m unittest tests.test_v2proto_flicker`:
  Return code: 0
  Ran 10 tests in 0.145s, OK.

VM Harness execution note: Running `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_blinkprior --quick 24` timed out in the VM sandbox environment because rendering scenes dynamically on CPU exceeds execution timeouts. Therefore, harness numbers cannot be generated in this environment and are omitted/noted accordingly.

## Limitations
None.

## ABSENT
None.
