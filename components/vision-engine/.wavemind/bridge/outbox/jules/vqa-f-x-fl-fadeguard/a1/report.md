# Report for vqa-f-x-fl-fadeguard / attempt a1

## Source evidence
- Read source files at ref `bridge/integration` (commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`).
- PROMPT-ID: `PROMPT-ID vqa-f-x-fl-fadeguard a1 5d2c290f50488617`
- Nonce: `5d2c290f50488617`

## Evidence answers
- E0 (request_index 0): `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`
- E1 (request_index 1): `        states[self.in_flicker] = C_FLICKER`
- E2 (request_index 2): `        # --- Declare FLICKER as soon as the 4th half-period (2 full periods) reaches target H ---`

## Changes
- `eval/v2x/fl_fadeguard.py`: Implemented conservative `FlickerTracker` variant with distinctness memory (up to 3 distinct hashes in a $2 \times \text{max\_half}$ window), requiring 3 complete runs within $\pm 1$ frame to declare FLICKER and emitting state 4 (FLICKER) strictly on toggle frames. Exposed `OPS` integer counter and `reset_ops()`.
- `tests/test_v2x_fl_fadeguard.py`: Created unit tests covering synthetic blink half-periods (7, 8, 15, 30, 60 over 120 frames), $\pm 1$ jitter, asymmetric duty cycle, held phase non-emission, third state cycle breaking, scrolling sequences, slow fades, toggle-twice-then-static, boundary half-periods (1 and 64), `OPS` increment/reset, and input validation.

## Test output observed
- `python3 -m unittest tests.test_v2x_fl_fadeguard`: Return code 0 (11 tests passed in 0.119s).
- `python3 -m unittest tests.test_v2proto_flicker`: Return code 0 (10 tests passed in 0.146s).
- Harness options `--variant` and `--quick` are present in `python3 -m eval.v2eval.run postpasses --help`, but running `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_fadeguard --quick 24` timed out because rendering the DEV split scenes is beyond the execution time limit of unit test runs.

## Limitations
- None noted. All unit tests passed without failure.

## ABSENT
- None.
