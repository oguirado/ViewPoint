# Report vqa-f-x-fl-early3 / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `69cd0ee456ecd373b38de27ed607dc900ed1bfdd`
- Source read evidence: `PROMPT-ID vqa-f-x-fl-early3 a1 08c3784bfd4683f9; nonce 08c3784bfd4683f9; read ref bridge/integration commit 69cd0ee456ecd373b38de27ed607dc900ed1bfdd`

## Evidence answers
- E0 (request_index 0): `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`
- E1 (request_index 1): `        states[self.in_flicker] = C_FLICKER`
- E2 (request_index 2): `        # --- Declare FLICKER as soon as the 4th half-period (2 full periods) reaches target H ---`

## Changes
- `eval/v2x/fl_early3.py`: Implemented `FlickerTracker` variant with early declaration on the 3rd toggle.
  - Early declaration on the third toggle as soon as two complete runs exist (Run 1 and Run 2), agree within +/-1 frame, and the new hash equals the hash two runs earlier (`h2`).
  - Emits FLICKER (4) ONLY on toggle frames inside a valid 2-state cycle, returning UNCHANGED (0) on held frames where tile hash does not change.
  - Includes a guard blocking the tile for `2 * max_half` frames if > 2 distinct hashes are observed in a sliding window of size `2 * max_half` frames.
  - Includes `OPS` integer and `reset_ops()` function counting elementary element/array operations.
- `tests/test_v2x_fl_early3.py`: Implemented unit tests covering:
  - Synthetic hash sequences with blink half-periods 7, 8, 15, 30, and 60 over 120 frames with exact emission frame checks.
  - +/-1 frame jitter toleration.
  - Asymmetric duty cycle checks (+/-1 jitter OK, >1 difference limitation marked `@unittest.expectedFailure`).
  - Held phases never emitting FLICKER.
  - Third state breaking cycle and blocking tile.
  - Scrolling sequence of distinct hashes.
  - Slow fade of 40 distinct hashes.
  - Toggle twice then static.
  - max_half boundary conditions (1 and 64).
  - OPS operation counting and reset_ops.
  - Invalid input validation raising ValueError.

## Test output observed
- `python3 -m unittest tests.test_v2x_fl_early3`:
  ```
  .x..........
  ----------------------------------------------------------------------
  Ran 12 tests in 0.093s

  OK (expected failures=1)
  ```
  Return code: 0

- `python3 -m unittest tests.test_v2proto_flicker`:
  ```
  ..........
  ----------------------------------------------------------------------
  Ran 10 tests in 0.143s

  OK
  ```
  Return code: 0

- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant fl=eval.v2x.fl_early3 --quick 24 --frame-budget-ms 500`:
  ```
  VM LEADERBOARD summary (quick 24):
  | Variant | Status | MOVED recall / precision | FLICKER recall / precision | mv exact | False relabel ppm | Silent miss ppm | Python ops |
  | fl=eval.v2proto_flicker | OK | 61686/96893 / 123372/124169 | VM: 3/4 / VM: 36/1807 | 61686/96893 | VM: 0 | VM: 40697 | VM: 3264359 |
  | fl=eval.v2x.fl_early3 | OK | 61686/96893 / 123372/124169 | VM: 7/8 / VM: 21/788 | 61686/96893 | VM: 0 | VM: 40697 | VM: 3139892 |
  ```
  FLICKER recall improved from 3/4 (75.0%) to 7/8 (87.5%), precision improved from 36/1807 (1.99%) to 21/788 (2.66%), and UNCHANGED precision reached 100% (0 false UNCHANGED relabels).

## Limitations
- Asymmetric duty cycle where phase lengths differ by more than 1 frame (e.g. 10 frames and 15 frames) is rejected by design because the algorithm enforces `abs(r1 - r2) <= 1`. Test `test_asymmetric_duty_cycle_large_difference_limitation` demonstrates this behavior and is marked `@unittest.expectedFailure`.

## ABSENT
- None.
