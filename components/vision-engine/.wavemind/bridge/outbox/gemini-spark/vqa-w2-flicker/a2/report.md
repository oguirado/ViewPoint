# Task Report: vqa-w2-flicker (Attempt a2)

## Source evidence

All bound source files and task metadata were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected GitHub MCP server (`gemini-spark-mcp`):

- **Prompt binding**: `PROMPT-ID vqa-w2-flicker a2 af2f8848645ecb6a`
- **Requested ref**: `bridge/integration`
- **Observed head commit on `bridge/integration`**: `707779a2a58c23e0168ad33250db9c10ea18f14f` (dispatch commit `59f51c1c63750aea811a252335e2a6f5469cbc28`, task card `observed_source_commit` `8f61ef3f0427cbd112365a44a3efecd61704d9a0`)
- **Task card**: `.wavemind/bridge/inbox/gemini-spark/vqa-w2-flicker/a2/task.md` (git blob SHA `6d8a92560389c44809f129a0f96120edf1c1699e`)
- **Task metadata**: `.wavemind/bridge/inbox/gemini-spark/vqa-w2-flicker/a2/task.json` (git blob SHA `245f0e7a3384f9d58961a594c78690096bf0a027`)
- **Bound source files read at `bridge/integration`**:
  - `eval/v2proto_flicker.py` (git blob SHA `8b20382194e85d7a308668b0edc74de729748448`, SHA-256 `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`, 10,238 bytes, 242 lines)
  - `tests/test_v2proto_flicker.py` (git blob SHA `2af3a806ce8eb39df4cf5f44ad9973cfbea305d9`, 13,592 bytes, 302 lines)
  - `visioncore/change.py` (git blob SHA `3f3572d91f06b59ab5744a47c37f3c0acd62c4e0`, SHA-256 `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`, 23,772 bytes, 503 lines)

## Evidence answers

- **E0 (`request_index: 0`)**: `a92a5d2c4836c7a29644f1cec353a8b04fbff85ff24945e325996014baeb29d6`
- **E1 (`request_index: 1`)**: `        # --- Declare FLICKER as soon as the 4th half-period (2 full periods) reaches target H ---`

## Changes

1. `eval/v2proto_flicker.py`:
   - **Fixed warm-up and half-period compatibility logic**:
     - Replaced the `rmax - rmin == 2` midpoint override in `_estimate_half_period` with the integer rounded mean `(r0 + r1 + r2 + r3 + 2) // 4`, and added `_compatible3` and `_compatible4` helpers requiring each run to lie within `+/- 1` of the nominal half-period $H$, at least one run to match $H$ when `rmax - rmin == 2`, and every consecutive pair of half-periods (each full period $r_k + r_{k+1}$) to lie within $2H \pm 1$. This prevents startup/warm-up sequences such as `[1, 3, 3, 3]` or asymmetric duty cycles such as `[2, 4, 2, 4]` from being misclassified as `FLICKER`.
     - Restricted in-flight 4th-phase promotion (`cand4`) to clean startup runs (`self.clean_start` with no prior incompatible gap, stall, or third-state reset) where `self.cur_len == h3`, `hp_est == h3`, and `(self.r2 + self.r1 + self.r0 + self.cur_len) >= 4 * hp_est` (at least 2 full periods actually observed). Whenever prior history was broken by an irregular gap or stall, `FLICKER` is declared only after 4 complete compatible half-periods (`new_n >= 4`) have completed.
   - **Fixed held-phase and stall handling**:
     - Added `_clear_runs` and `stalled_hold` tracking so that when an active `FLICKER` tile exceeds `half_period + 1` (or `cur_len - rmin3 > 2` or `(cur_len + r0) > 2 * half_period + 1`), or when a warm-up tile holds a phase beyond compatibility with prior runs (`warm_stalled`), run history is immediately cleared and stalled holds are not counted as valid half-periods on a subsequent transition.
     - Updated third-state handling (`third`) to record `(prev_hash, h)` as the new two-state pair while clearing all run history and `clean_start`, so multi-state transitions during scrolls or fades never accumulate warm-up runs.

2. `tests/test_v2proto_flicker.py`:
   - Kept all 10 existing unit tests green and strengthened `test_jittered_period_plus_minus_one` and `test_many_tiles_at_once` to verify no `FLICKER` is emitted during warm-up (frames `0 .. first_four - 2`).
   - Added 5 synthetic in-memory regression tests covering each diagnosed false-positive pattern:
     - `test_fp_tile_changes_once_and_holds`: a tile that changes once after holding an initial state (`1, 10, 30` frames) and then holds the second state.
     - `test_fp_slow_fade_between_two_states`: a slow multi-step fade stepping between two endpoint states.
     - `test_fp_scroll_passing_over_tile`: a scrolled band passing over a tile producing transient hashes before returning to background.
     - `test_fp_caret_stops_blinking`: a caret that stops blinking during warm-up or after 2 full periods (verifying immediate drop to `UNCHANGED` with `half_period == 0` at `half_period + 2` and no false resumption on a single post-stall toggle).
     - `test_fp_two_state_toggle_with_irregular_gaps`: two-state toggles with irregular gaps (`[5, 18, 6, 25, ...]`), ping-pong turnaround gaps (`[1, 3, 15, 3, 3, 3, 15, ...]`), and asymmetric two-state cycles (`[2, 4, 2, 4, ...]`).

3. `.wavemind/bridge/outbox/gemini-spark/vqa-w2-flicker/a2/result.json`:
   - Single-line canonical result JSON with identifiers, source binding evidence, evidence answers E0/E1, and artifact list.

4. `.wavemind/bridge/outbox/gemini-spark/vqa-w2-flicker/a2/report.md`:
   - Task report documenting source evidence, evidence answers, changes, test output observed, limitations, and ABSENT items.

## Test output observed

Both required test commands were executed in a single process inside the sandbox VM (all timings below are **VM** timings, never `MEASURED`):

Command executed in one process:
```bash
python3 -m unittest tests.test_v2proto_flicker -v; echo "EXIT_1=$?"; python3 -m unittest discover -s tests -p 'test_v2proto*.py' -v; echo "EXIT_2=$?"
```

- `python3 -m unittest tests.test_v2proto_flicker -v`:
  - Exit code: `0`
  - VM timing: `Ran 15 tests in 0.254s` (**VM**)
- `python3 -m unittest discover -s tests -p 'test_v2proto*.py' -v`:
  - Exit code: `0`
  - VM timing: `Ran 26 tests in 118.416s` (**VM**)

Observed output:
```text
test_abbc_is_not_flicker (tests.test_v2proto_flicker.TestFlickerTracker.test_abbc_is_not_flicker)
A-B-B-C pattern (single or repeated) is never classified as FLICKER. ... ok
test_boundary_half_periods_1_and_64 (tests.test_v2proto_flicker.TestFlickerTracker.test_boundary_half_periods_1_and_64)
Half-period boundaries 1 and 64 are recognised. ... ok
test_caret_blink_15_frames_per_phase_30fps (tests.test_v2proto_flicker.TestFlickerTracker.test_caret_blink_15_frames_per_phase_30fps)
500 ms caret blink at 30 fps (15 frames per phase) declares FLICKER after 2 full periods. ... ok
test_caret_blink_30_frames_per_phase_60fps (tests.test_v2proto_flicker.TestFlickerTracker.test_caret_blink_30_frames_per_phase_60fps)
500 ms caret blink at 60 fps (30 frames per phase) declares FLICKER after 2 full periods. ... ok
test_fp_caret_stops_blinking (tests.test_v2proto_flicker.TestFlickerTracker.test_fp_caret_stops_blinking)
Regression: a caret that stops blinking drops FLICKER immediately after half_period + 1 and stays UNCHANGED. ... ok
test_fp_scroll_passing_over_tile (tests.test_v2proto_flicker.TestFlickerTracker.test_fp_scroll_passing_over_tile)
Regression: a scroll passing over a tile (producing transient hashes then background) is never FLICKER. ... ok
test_fp_slow_fade_between_two_states (tests.test_v2proto_flicker.TestFlickerTracker.test_fp_slow_fade_between_two_states)
Regression: a slow fade stepping between two endpoint states is never FLICKER. ... ok
test_fp_tile_changes_once_and_holds (tests.test_v2proto_flicker.TestFlickerTracker.test_fp_tile_changes_once_and_holds)
Regression: a tile that changes once and holds is never classified as FLICKER. ... ok
test_fp_two_state_toggle_with_irregular_gaps (tests.test_v2proto_flicker.TestFlickerTracker.test_fp_two_state_toggle_with_irregular_gaps)
Regression: two-state toggles with irregular gaps or ping-pong turnaround pauses never emit FLICKER. ... ok
test_in_memory_synthetic_caret_blink_frames_15_and_30 (tests.test_v2proto_flicker.TestFlickerTracker.test_in_memory_synthetic_caret_blink_frames_15_and_30)
In-memory synthetic GUI caret blink frames (30 fps and 60 fps) without touching disk. ... ok
test_jittered_period_plus_minus_one (tests.test_v2proto_flicker.TestFlickerTracker.test_jittered_period_plus_minus_one)
Tolerates +/-1 frame half-period jitter and returns the measured nominal half-period. ... ok
test_many_tiles_at_once (tests.test_v2proto_flicker.TestFlickerTracker.test_many_tiles_at_once)
Vectorised tracking across many tiles with distinct simultaneous behaviours. ... ok
test_slow_two_state_toggle_above_max_half_is_not_flicker (tests.test_v2proto_flicker.TestFlickerTracker.test_slow_two_state_toggle_above_max_half_is_not_flicker)
Two-state toggling with half-period > max_half is never classified as FLICKER. ... ok
test_stall_drops_back_from_flicker (tests.test_v2proto_flicker.TestFlickerTracker.test_stall_drops_back_from_flicker)
If a flickering tile stops toggling and holds a state past half_period + 1, it drops back. ... ok
test_third_state_breaks_flicker (tests.test_v2proto_flicker.TestFlickerTracker.test_third_state_breaks_flicker)
Any third state immediately drops FLICKER back to CHANGED and clears half-period to 0. ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.254s

OK
EXIT_1=0
...
----------------------------------------------------------------------
Ran 26 tests in 118.416s

OK
EXIT_2=0
```

## Limitations

- All test executions and timings (`0.254s` and `118.416s`) were observed in the sandbox **VM**, not on the sealed host benchmark hardware (`VM`, never `MEASURED`).
- Host evaluation on the sealed `gui_synth` DEV split is performed by the conductor on the host after collection.
- `FlickerTracker` operates on exact 64-bit integer tile hashes (`xh64`); when used as a post-pass over engine tiles (`engine.tiles`), callers that score against transition-only event labels should apply `FLICKER` only on changed frames or while `states == C_FLICKER`.

## ABSENT

- Host `MEASURED` benchmark figures on the sealed `gui_synth` DEV split are `ABSENT` from this VM environment and must be measured by the conductor on the host.
