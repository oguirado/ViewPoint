# Builder Report: `vqa-f-s0-grid-spec` (`a1`)

## Source evidence

All repository reads were performed via the connected GitHub MCP server (`gemini-spark-mcp`) against `oguirado/vision-engine` with explicit `ref="bridge/integration"`:

- **Observed `bridge/integration` commits**: `af479f741c52132449ad4ae67488d05db2c8fca4` (initial read HEAD) and `e8ad46ddf464a93506e6c86567476c859e3bb7d0` (branch base HEAD)
- **Task dispatch commit**: `e2f825d2cd15da2e5c64c62f2fed2ab4256f94a1`
- **Task card `observed_source_commit`**: `9b8643c79b067f343761a2ad6469408534fe1dc7`
- **Task inbox files read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-s0-grid-spec/a1/task.md` (git blob `225b34d58c5ee49dac932abcb0988177eb71e461`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-f-s0-grid-spec/a1/task.json` (git blob `b0b8ca58f619564bf273eab47489c8241ec77a47`)
- **Bound source files read and verified at `bridge/integration`**:
  - `visioncore/grid.py` (git blob `e754ed3462ec980e41c419db0e8e06f576ba6cdd`, 2,202 bytes, SHA-256 `7baebc9ad1247be0f8af98d5351bddd6ac679f495ccdcdef39c5d4de9dc33e04`)
  - `visioncore/layout.py` (git blob `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf`, 4,714 bytes, SHA-256 `dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe`)
  - `visioncore/params.py` (git blob `377487af75d2b29be65b28b4b7417628590adcc8`, 5,042 bytes, SHA-256 `0d01d9528eb1e53696f758c0c739898bbb0b40b547a692ab5de122fd4408cd9a`)
  - `tests/test_grid.py` (git blob `da6410f6d277aaf3b8ab180eb19bd1aee458aba2`, 3,742 bytes, SHA-256 `db9fad787018f05820a3d0a82e89bd02df444fc0e56440fa32517c858d57ae6a`)
- **Supporting files read at `bridge/integration` to execute the unit test gate in the VM**:
  - `tests/test_e1_synth_grid.py` (git blob `10fc3102756765144a306ea2d8701f202c29a3e2`, 3,642 bytes)
  - `visioncore/__init__.py` (git blob `84c539f406344a39655b26e5a1132900596a3619`, 105 bytes)
  - `visioncore/canon.py` (git blob `f1b9785e6f141514284c954e4ee6a02da035601f`, 2,242 bytes)
  - `visioncore/errors.py` (git blob `5ee4220e50400b376c497ff05ddaa830a2716d63`, 2,128 bytes)
  - `visioncore/ids.py` (git blob `1e063d8906a214cad11f6a544f8d5dd3f58b4db8`, 6,187 bytes)

## Evidence answers

- **E0 (`request_index: 0`)**: `dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe`
- **E1 (`request_index: 1`)**: `def grid_params(W, H):`

## Changes

- `docs/spec/S0_GRID_LAYOUT_SPEC.md`: Wrote the complete Stage S0 grid, padding, Morton order, enum, binary tile header/record layout, and error code implementation specification derived strictly from the bound source files at `bridge/integration`, with every statement cited as `path:line`, all code blocks `<= 10` lines, and undefined behaviours explicitly marked `ABSENT`.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-s0-grid-spec/a1/report.md`: Recorded source evidence, evidence answers, changes, test output observed, limitations, and `ABSENT` items.
- `.wavemind/bridge/outbox/gemini-spark/vqa-f-s0-grid-spec/a1/result.json`: Recorded single-line canonical bridge result payload with `source_binding`, `evidence_answers`, and `artifacts`.

## Test output observed

Command run in VM:
```
python3 -m unittest -v tests.test_grid tests.test_e1_synth_grid
```

Observed output (`VM` timing):
```
test_aligned_block (tests.test_grid.TestGrid.test_aligned_block) ... ok
test_bad_size (tests.test_grid.TestGrid.test_bad_size) ... ok
test_block_contiguity (tests.test_grid.TestGrid.test_block_contiguity) ... ok
test_field_ids_of_rect (tests.test_grid.TestGrid.test_field_ids_of_rect) ... ok
test_morton_order_and_roundtrip (tests.test_grid.TestGrid.test_morton_order_and_roundtrip) ... ok
test_pad_edge_replication (tests.test_grid.TestGrid.test_pad_edge_replication) ... ok
test_table (tests.test_grid.TestGrid.test_table) ... ok
test_aligned_block_contains_bbox (tests.test_e1_synth_grid.TestGridIds.test_aligned_block_contains_bbox) ... ok
test_grid_refusals (tests.test_e1_synth_grid.TestGridIds.test_grid_refusals) ... ok
test_last_cell_id_valid_and_one_past_rejected (tests.test_e1_synth_grid.TestGridIds.test_last_cell_id_valid_and_one_past_rejected) ... ok
test_mortons_ascending_and_rank_ids_roundtrip (tests.test_e1_synth_grid.TestGridIds.test_mortons_ascending_and_rank_ids_roundtrip) ... ok
test_pad_shape_and_edge_replication (tests.test_e1_synth_grid.TestGridIds.test_pad_shape_and_edge_replication) ... ok
test_rect_ids_cover_exactly_the_tiles (tests.test_e1_synth_grid.TestGridIds.test_rect_ids_cover_exactly_the_tiles) ... ok
test_syntax_negatives (tests.test_e1_synth_grid.TestGridIds.test_syntax_negatives) ... ok

----------------------------------------------------------------------
Ran 14 tests in 0.804s

OK
```

Gate check:
- `test -s docs/spec/S0_GRID_LAYOUT_SPEC.md` -> exit code `0` (25,799 bytes, 412 `path:line` citations across 195 unique lines in the 4 bound files, 16 code blocks with max length 10 lines).

## Limitations

- All test execution timings (`1.594s` and `0.804s`) were observed inside the sandbox VM (`VM`), not on target hardware.
- The GitHub MCP `get_file_contents` tool on single files returns only the blob SHA in the text block on this surface; exact file bytes were reconstructed from the commit patches returned by `list_commits` and `get_commit(detail="full_patch")` on `bridge/integration` and verified against the exact Git blob SHAs reported by `get_file_contents(..., ref="bridge/integration")`.

## ABSENT

The following behaviours are undefined by the bound source files at `bridge/integration` and are documented as `ABSENT` in `docs/spec/S0_GRID_LAYOUT_SPEC.md`:
- `DIM_MAX` unit and owner entries in `visioncore/params.py:11` (`_ROWS`) (`DIM_MAX = 8192` is a module constant at `visioncore/layout.py:12`).
- Explicit `isinstance(..., bool)` rejection in `grid_params` (`visioncore/layout.py:17`), `morton` (`visioncore/layout.py:51`), `unmorton` (`visioncore/layout.py:57`), and `cls_name` (`visioncore/layout.py:75`).
- Explicit `isinstance(..., int)` guards before range comparisons in `morton` (`visioncore/layout.py:51`) and `unmorton` (`visioncore/layout.py:57`).
- Input array shape (`(H, W, 3)`) and `dtype` (`uint8`) validation inside `Grid.pad` (`visioncore/grid.py:30`).
- Bounding-box coordinate ordering (`tx0 <= tx1`, `ty0 <= ty1`) and upper-bound (`tx1 < gw`, `ty1 < gh`) validation inside `aligned_block` (`visioncore/grid.py:46`).
- Internal implementation lines of `ids.field_ids_of_rect` (`visioncore/grid.py:43`) and `VqaError` (`visioncore/layout.py:5`, `visioncore/params.py:6`) within the four bound source files.
- Cross-field consistency checks (`(s, gw, gh) == grid_params(W, H)`, `N == gw * gh`, `zero8 == b"\0" * 8`) in `parse_tile_header` (`visioncore/layout.py:119`).
- A single-record `pack_tile` helper in `visioncore/layout.py` and wrapping `struct.error` into `VqaError` in `unpack_tile` (`visioncore/layout.py:130`).
- Validation of fields other than `cls` (`b[off + 2]`, `visioncore/layout.py:139`) in `check_tile_records` (`visioncore/layout.py:134`).
- Field names and pack/unpack helper functions for `GLOBAL_MOTION_FMT` (`visioncore/layout.py:108`) in `visioncore/layout.py`.
