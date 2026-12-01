# Report: jq1-a2-fl-v3-adversarial-scenes-s1-s2-s3 / attempt a1

## Source evidence
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc` (ref `bridge/integration`).
- PROMPT-ID nonce: `b941c31c2a2fe0c7`.

## Evidence answers
- E0 (request_index 0): `6f72937854f5c492fc5724855dd42df253efc1bcd288b5d4cccbaf25d46c47e8`
- E1 (request_index 1): `        emit_flicker = changed & self.in_flicker`

## Changes
- Created `tests/test_jq1_a2_fl_v3_adversarial_scenes.py`:
  - Implemented `TestFLV3AdversarialScenes` with three test cases (`test_scene_s1_horizontal_translation`, `test_scene_s2_canvas_redraws`, and `test_scene_s3_genuine_blinking_and_unsafe_lag_two_filter`).
  - Scene S1 constructs a 64x64 vertical period-2 stripe image translated left 1px per frame for 10 frames (0..9) with deterministic right columns exposed; computes eager S1 hashes via `describe_padded` (`lazy_xh=False`), feeds them to `FlickerTracker(n_tiles=1, max_half=64)`, requiring 0 `FLICKER` emissions and verifying hash variation.
  - Scene S2 constructs ten 16x16 canvas-style RGB redraws with integer noise using fixed seeds 1000..1009 and channels `g`, `g + 12`, `g + 24`; feeds eager S1 tile hashes into `FlickerTracker`, requiring 0 `FLICKER` emissions and verifying that all 10 hashes differ.
  - Scene S3 constructs 32 frames (0..31) alternating held runs of 8 (A zeros, B with 2x8 bar of RGB 250); feeds eager S1 hashes into `FlickerTracker(n_tiles=1, max_half=64)`, verifying `FLICKER` emission at frame 24 with half-period 8 and zero emissions on held frames; asserts `hash[24] == hash[8]`, `hash[24] != hash[22]`, `hash[24] != hash[0]`; demonstrates that a literal emission-time current-equals-lag-two hash filter (`hash[24] == hash[22]`) rejects the genuine frame 24 emission.

## Test output observed
```
...
----------------------------------------------------------------------
Ran 3 tests in 0.035s

OK
```
Command executed in VM: `python3 -m unittest tests.test_jq1_a2_fl_v3_adversarial_scenes` (timings labeled VM).

## Limitations
- None.

## ABSENT
- None.
