# Report jq1-a2-false-flicker-probe-bucket-boundaries / a1

## Source evidence
Read files at ref `bridge/integration` (commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`):
- `eval/v2eval/false_flicker_probe.py`
- `eval/gui_synth/scenes.py`
- `eval/gui_synth/labels.py`
- `visioncore/grid.py`
- `tests/test_false_flicker_probe.py`

## Evidence answers
- **E0** (request_index 0): `7db98742bd38972e1a6fa3955019a529746c514a75ffe7fefe96b23671263094`
- **E1** (request_index 1): `                kind_data["total_false_flicker_tile_frames"] += 1`

## Changes
- `tests/test_jq1_a2_false_flicker_probe_buckets.py`: Created exact diagnostic attribution unit tests for `analyze_false_flicker` on a $64 \times 64$ grid with tile size 16 ($4 \times 4$ tile layout).
  - Tested displacement vector magnitude threshold ($s=16$): vectors with max component $< 16$ (e.g. 15, including negative and diagonal vectors) map to `moved_small`, while vectors with max component $\ge 16$ (e.g. 16, 17, including negative and diagonal vectors) map to `moved_large_displacement`.
  - Tested edge flag classification (`is_edge`): verified first row ($ty=0$), last row ($ty=3$), first column ($tx=0$), and last column ($tx=3$) tiles are flagged as edges, versus interior tiles ($tx, ty \in \{1, 2\}$).
  - Tested truth class attributions: verified `CHANGED` maps to `changed_texture`, while non-MOVED classes (`UNCHANGED`, `JITTER`, `FLICKER`, `FROZEN`, `DRIFT`) map to `other`. Pinned exact bucket and truth class counts.
  - Added an expected failure test (`@unittest.expectedFailure`) setting up 1 true FLICKER prediction and 1 truth CHANGED false FLICKER prediction, asserting `total_false_flicker_tile_frames == 1` with a docstring comment naming the `false_flicker_probe` true-positive overcount defect.
- `.wavemind/bridge/outbox/jules/jq1-a2-false-flicker-probe-bucket-boundaries/a1/result.json`: Bridge task metadata and evidence deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a2-false-flicker-probe-bucket-boundaries/a1/report.md`: Summary report deliverable.

## Test output observed
```
test_moved_displacement_bucket_boundaries_and_edge_flags (tests.test_jq1_a2_false_flicker_probe_buckets.TestFalseFlickerProbeBuckets)
Test displacement threshold s=16 boundary and edge flag classification. ... ok
test_true_positive_flicker_overcount_defect (tests.test_jq1_a2_false_flicker_probe_buckets.TestFalseFlickerProbeBuckets)
Repro for false_flicker_probe true-positive overcount defect. ... expected failure
test_truth_class_cause_bucket_attributions (tests.test_jq1_a2_false_flicker_probe_buckets.TestFalseFlickerProbeBuckets)
Test attribution of truth classes to cause buckets under attribution contract. ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.004s

OK (expected failures=1)
```

## Limitations
None.

## ABSENT
None.
