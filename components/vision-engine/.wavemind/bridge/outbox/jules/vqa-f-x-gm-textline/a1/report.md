# Task Report: `vqa-f-x-gm-textline` (Attempt `a1`)

## Source Evidence

- Clone observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141` at ref `bridge/integration`.
- Prompt ID: `PROMPT-ID vqa-f-x-gm-textline a1 c6403c631bb34e29`
- Nonce: `c6403c631bb34e29`
- Bound source files read:
  - `eval/v2proto_global_motion.py`
  - `tests/test_v2proto_global_motion.py`
  - `eval/v2eval/postpass.py`
  - `eval/v2eval/run.py`
  - `visioncore/change.py`
  - `visioncore/layout.py`
  - `eval/gui_synth/scenes.py`

## Evidence Answers

- **E0 (request_index 0)**: `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- **E1 (request_index 1)**: `""`
- **E2 (request_index 2)**: `"    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)"`

## Changes

1. `eval/v2x/gm_textline.py`:
   - Implemented competing global-motion variant using two-stage text-line alignment:
     - Stage 1: Segment frames into horizontal text lines using row edge profiles and compute a 64-bit deterministic hash of relative 1D edge distributions per line. Align text lines across frames to determine primary vertical displacement `dy` supported by $\ge 3$ matching lines, followed by local integer SAD refinement ($\pm 2$ px).
     - Stage 2: Perform 1D column profile alignment over vertically-aligned overlapping rows to estimate horizontal displacement `dx` using coarse-to-fine search.
     - Full 2D integer SAD scoring and alias/ambiguity rejection (returning `None` for flat, periodic, or ambiguous frames).
   - Implemented `consensus_tiles(prev, cur, s, dx, dy)` fully vectorized with NumPy using grid dimensions `gh = ceil(H / s)` and `gw = ceil(W / s)`.
   - Exposed module-level `OPS` counter and `reset_ops()` function for elementary operation tracking.
   - Included docstring declaring `TARGET: At most 16.7 ms per 1920x1088 frame`.

2. `tests/test_v2x_gm_textline.py`:
   - Created test suite with fixed `np.random.default_rng` seeds covering:
     - Vertical scrolls (1, 7, 33, 200 px) and horizontal scrolls (5, 64 px) with exposed bands.
     - 1920x1088 frame scrolled by 300 px.
     - Static header & footer bands with scrolling middle section.
     - Diagonal window-drag move.
     - Flat frames returning `None`.
     - Periodic stripe pattern of period 8 returning `None` or true vector, never an alias.
     - `consensus_tiles` verifying exposed and partial tiles are `False`.
     - `OPS` counter tracking and `reset_ops()` behavior.
     - `max_d` constraint enforcement when smaller than true shift.

3. `.wavemind/bridge/outbox/jules/vqa-f-x-gm-textline/a1/result.json`:
   - Task result payload formatted according to bridge schema v1.

4. `.wavemind/bridge/outbox/jules/vqa-f-x-gm-textline/a1/report.md`:
   - Detailed task report and evidence summary.

## Test Output Observed

### Unit Tests
```
$ python3 -m unittest tests.test_v2x_gm_textline
.........
----------------------------------------------------------------------
Ran 9 tests in 1.372s

OK (Return code: 0)

$ python3 -m unittest tests.test_v2proto_global_motion
..........
----------------------------------------------------------------------
Ran 10 tests in 18.820s

OK (Return code: 0)
```

### Harness Postpasses Execution (VM Metrics)
Command: `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_textline --quick 24`

Leaderboard Output:
- Variant: `gm=eval.v2x.gm_textline`
- Status: `OK` [VM]
- Python ops: `3283059` [VM]
- MOVED recall / precision: `0/1 / AUSENTE` [VM]
- FLICKER recall / precision: `0/1 / 0/1` [VM]
- mv exact: `0/1` [VM]
- False relabel static jitter ppm: `0` [VM]
- Silent miss ppm: `434725` [VM]

## Limitations

- Text-line alignment requires at least 3 matching lines; scenes with fewer than 3 text lines or uniform non-text textures fall back to returning `None`.

## ABSENT

- None. All establishment items and evidence requests were satisfied.
