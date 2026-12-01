# Report for Task vqa-w2-subtile / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed source commit: `c5a4cda456eb5801cb078208e82797766293abd9`
- Mode: `vm_clone`
- Evidence binding: `PROMPT-ID vqa-w2-subtile a1 f7d59b7936bc5acb; commit c5a4cda456eb5801cb078208e82797766293abd9`

## Evidence answers
- E0 (request_index 0): `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`
- E1 (request_index 1): `C_UNCHANGED, C_JITTER, C_CHANGED, C_MOVED, C_FLICKER, C_FROZEN, C_DRIFT = range(7)`

## Changes
- `eval/v2proto_subtile.py`: Implemented research prototype function `subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d)` for sub-tile motion estimation. Uses `visioncore.layout.grid_params` to determine grid parameters and processes 8x8 blocks in the 3x3 tile neighborhood.
- `tests/test_v2proto_subtile.py`: Added unit tests for sub-tile motion estimation covering synthetic caret movement, word translation down, shape changes, boundary crossing, and noise-free background.
- `.wavemind/bridge/outbox/jules/vqa-w2-subtile/a1/result.json`: Canonical task result descriptor.
- `.wavemind/bridge/outbox/jules/vqa-w2-subtile/a1/report.md`: Deliverable report detailing evidence answers, changes, and test results.

## Test output observed
- Command: `python3 -m unittest tests.test_v2proto_subtile`
  - Exit code: `0`
  - Output: `Ran 5 tests in 0.023s; OK` (VM timing: VM)
- Command: `python3 -m unittest discover -s tests -p 'test_gui_synth_scenes*.py'`
  - Exit code: `5`
  - Output: `Ran 0 tests in 0.000s; NO TESTS RAN` (VM timing: VM)

## Limitations
- None.

## ABSENT
- None.
