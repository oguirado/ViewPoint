# Report for vqa-w1-p1-region-nodes (attempt a1)

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration` (commit `c87b59fb632a2bca4c2d1f15e77a13a23fda862c`).
`PROMPT-ID vqa-w1-p1-region-nodes a1 1ce0aa13084b1deb`

## Evidence answers
- E0 (request_index 0): `            bbox_px = [x, y, min(W, (tx1 + 1) * s) - x, min(H, (ty1 + 1) * s) - y]`
- E1 (request_index 1): `c7b1d0c9a4c61e75433a8785386ab63492295579fe4517c1099010caae232c6f`

## Changes
- `eval/p1_region_nodes.py`:
  Implemented `fuse(regions, nodes, k=5, dom_changed_nodes=None)` for P1 Computer Use region-to-node fusion.
  - Converted region exclusive bounding boxes `bbox_px` `[x, y, w, h]` to closed boxes `[x, y, x + w - 1, y + h - 1]` using Python integers.
  - Implemented Rule R10 closed-set integer predicate (`ax0 <= bx1 and bx0 <= ax1 and ay0 <= by1 and by0 <= ay1`) and integer overlap area math.
  - Filtered changed region classes (`CHANGED`, `MOVED`, `FLICKER`).
  - Ranked overlapping browser nodes per region by `overlap_area` descending, `node_box_area` ascending, and index `i` ascending, keeping top `k` (default 5).
  - Identified smallest actionable node among overlapping actionable nodes (`act == True`) and set `smallest_actionable` flag on node items and `smallest_actionable_node_i` on region records.
  - Categorized changed regions without node overlap into `visual_only`.
  - Categorized DOM-changed node indices without changed region overlap into `dom_only`.
  - Guaranteed output dictionary determinism and JSON-serializability (`json.dumps` with `sort_keys=True`).
- `tests/test_p1_region_nodes.py`:
  Added unit tests using `unittest`:
  - Covered touching boxes sharing one pixel edge (overlap) vs. one pixel apart (no overlap).
  - Covered exclusive-end `bbox_px` conversion.
  - Covered ranking of button vs. parent div and smallest actionable node flagging.
  - Covered `visual_only` and `dom_only` lists.
  - Covered tie-breaking by node index `i`.
  - Covered coordinates near $2^{20}$ ensuring no precision loss or integer overflow.

## Test output observed
```
.......................................
----------------------------------------------------------------------
Ran 39 tests in 0.073s

OK
```
Tests executed in VM: `python3 -m unittest tests.test_p1_region_nodes tests.test_regions` (VM execution time 0.073s).

## Limitations
None.

## ABSENT
Nothing absent.
