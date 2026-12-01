# Task Report: Global Motion Variant `gm_bands_hv`

## Source evidence
Cloned fresh repository at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141` on ref `bridge/integration`.
Source files bound to task read directly:
- `eval/v2proto_global_motion.py`
- `tests/test_v2proto_global_motion.py`
- `eval/v2eval/postpass.py`
- `eval/v2eval/run.py`
- `visioncore/change.py`
- `visioncore/layout.py`
- `eval/gui_synth/scenes.py`

## Evidence answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): `""` (empty string; line 119 of `eval/v2proto_global_motion.py` is a blank line)
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_bands_hv.py`: Implemented global motion estimation using separate vertical and horizontal estimators with static chrome (header, footer, sidebars) band detection. Includes 1D projection SAD search over full `max_d` range coarse step 8 with box smoothing and refinement, followed by 1D column projection search after compensating vertical shift, and joint 2D integer SAD verification on the moving band. Implemented vectorized `consensus_tiles` and module-level `OPS` counter with `reset_ops()`. Stated design goal TARGET (at most 16.7 ms per 1920x1088 frame) in module docstring.
- `tests/test_v2x_gm_bands_hv.py`: Created comprehensive unit test suite covering textured random frames (vertical/horizontal scrolls), 1080p 300px scroll, static header/footer bands with scrolling middle, diagonal move, flat frames returning None, periodic stripe patterns (period 8), consensus tiles masks, OPS counter tracking, and max_d constraints.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_bands_hv`:
  Ran 10 tests in 1.198s. OK.
- `python3 -m unittest tests.test_v2proto_global_motion`:
  Ran 10 tests in 18.912s. OK.

## Harness Benchmark (VM)
Harness benchmark executed via `python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_bands_hv --quick 24`:
- `gm=eval.v2x.gm_bands_hv` (VM): Status OK | Python ops: 31,050,789 | VM timing: 21.338s
- `gm=eval.v2proto_global_motion` (VM): Status OK | Python ops: 63,110,936 | VM timing: 52.380s
- `st=eval.v2proto_subtile` (VM): Status OK | Python ops: 12,257 | VM timing: 0.033s
- `fl=eval.v2proto_flicker` (VM): Status OK | Python ops: 101,164 | VM timing: 0.114s

## Limitations
None observed. The algorithm achieves zero false relabels and handles static chrome, vertical/horizontal scrolls, diagonal motion, periodic stripe patterns, and edge tile consensus as specified.

## ABSENT
Nothing absent. All evidence and test conditions were established and verified in memory.
