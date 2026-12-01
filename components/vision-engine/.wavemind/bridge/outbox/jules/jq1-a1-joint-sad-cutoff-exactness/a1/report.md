# Task Report: jq1-a1-joint-sad-cutoff-exactness / a1

## Source evidence
Read source files in VM clone at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc` on branch `bridge/integration`.
Prompt evidence string: `PROMPT-ID jq1-a1-joint-sad-cutoff-exactness a1 238770c2fc4519dc; read source in VM clone at commit 9ad5c5181fdd1d013eac069631d5db0e1557aedc`.

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_joint_sad_cutoff_exactness.py`: Added unit test suite pinning decision preservation of `_joint_sad` cutoff optimization in `eval.v2x.gm_bands_hv`. Built 10 RAM frame pairs (3 `two_motions` cases, 4 `periodic_text` cases from `adv_gm`, plus 3 custom seeded fixtures: vertical shift 13 + noise [-3,3] clipped uint8, horizontal shift 17 + noise [-3,3] clipped uint8, and 64-square block dragged diagonally (8,8) on (240,320) canvas).
- `.wavemind/bridge/outbox/jules/jq1-a1-joint-sad-cutoff-exactness/a1/result.json`: Bridge result descriptor.
- `.wavemind/bridge/outbox/jules/jq1-a1-joint-sad-cutoff-exactness/a1/report.md`: Task completion report.

## Test output observed
Executed in VM: `python3 -m unittest tests.test_jq1_a1_joint_sad_cutoff_exactness`
```
..
----------------------------------------------------------------------
Ran 2 tests in 0.162s

OK
```
All 2 test methods and 10 subtests completed in VM timings of 0.162s (VM).

## Limitations
None.

## ABSENT
None.
