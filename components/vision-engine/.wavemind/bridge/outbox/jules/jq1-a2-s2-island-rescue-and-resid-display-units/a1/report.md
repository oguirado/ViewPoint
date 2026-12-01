# Report: jq1-a2-s2-island-rescue-and-resid-display-units / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed source commit: `592097151f319690d29ac516bf7cfe29d39f7146`
- Evidence token: `PROMPT-ID jq1-a2-s2-island-rescue-and-resid-display-units a1 8fe3742965c7deb2`
- Files read:
  - `visioncore/change.py`
  - `visioncore/desc.py`
  - `visioncore/grid.py`
  - `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`

## Evidence answers
- E0 (request_index 0): `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- E1 (request_index 1): `        amask = np.zeros((gh, gw), bool)`

## Changes
- `tests/test_jq1_a2_s2_island_and_resid_units.py`:
  - Created unit tests pinning local-island motion rescue and the q4 versus display-residual contract.
  - Implemented `test_local_island_motion_rescue_and_candidate_pool`:
    - Built a 64x64 RAM scene with tile size 16 (4x4 tiles).
    - Configured a central 2x2 pane (tiles (1,1), (2,1), (1,2), (2,2)) shifted by 4 pixels (`dx=4, dy=0`), an eligible outside shifted tile (1,0), a provisional flicker tile (2,0), 5 other active non-translating noise tiles, and inactive tiles.
    - Verified actual global explanation share is below 500,000 ppm (`summary["global_mv"] is None`).
    - Verified active and provisional-flicker masks explicitly.
    - Verified the 8-connected central island produces vector (4, 0) and explained tiles become `MOVED` with no `FLAG_GLOBAL_MV`.
    - Verified an eligible `cand_base` tile outside the central island is explained by the island offer and becomes `MOVED` with no `FLAG_GLOBAL_MV`.
    - Verified provisional-flicker tiles are excluded from `cand_base` / island candidate pool and retain `FLICKER` classification.
  - Implemented `test_q4_vs_display_residual_contract`:
    - Constructed `TILE_DT` records with isolated `y_q4` differences 35, 28, and 1040, verifying `residual()` returns exact integer q4 distances.
    - Executed `classify_tiles` with histories avoiding lag-two return, verifying displayed `resid` values 8 (`35 >> 2`), 7 (`28 >> 2`), and saturated 255 (`min(255, 1040 >> 2)`).
    - Verified that for a cold tile (`hot=False`), residual 35 equals `t_enter` (35) and is NOT active (`35 > 35` is False), producing `C_JITTER`.
    - Included `words_eq=True` verifying `C_UNCHANGED` classification and displayed `resid` of 0.

## Test output observed
VM execution timing and output:
```
..
----------------------------------------------------------------------
Ran 2 tests in 0.020s (VM)

OK
```

## Limitations
- Timings are VM virtual machine measurements.
- Tests use stdlib and numpy only, with no network, GPU, display, or disk frame writes.

## ABSENT
- No external frame output or rendering binaries were used.
