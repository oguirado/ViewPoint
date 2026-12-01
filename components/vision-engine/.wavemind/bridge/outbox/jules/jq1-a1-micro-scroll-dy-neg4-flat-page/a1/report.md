# Task Report: jq1-a1-micro-scroll-dy-neg4-flat-page / attempt a1

## Source evidence
Read source at ref `bridge/integration` at observed commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.

## Evidence answers
- E0: `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1: `@_per_call`

## Changes
- Created `tests/test_jq1_a1_micro_scroll_dy_neg4_flat_page.py`:
  - Pins defect `D-A1-MICRO4-JUMP960` for sparse -4-row micro-scrolls under `@unittest.expectedFailure`.
  - Verifies `consensus_tiles` at `s=16` against an independent pixel oracle using changed-in-place and valid exact translated correspondence, requiring all static background tiles to evaluate to `False`.

## Test output observed
```
$ python3 -m unittest tests.test_jq1_a1_micro_scroll_dy_neg4_flat_page
.x
----------------------------------------------------------------------
Ran 2 tests in 0.415s

OK (expected failures=1)
```
VM timing: 0.415s (VM).

## Limitations
This is a synthetic repro and pinning test for `D-A1-MICRO4-JUMP960`, not proof of live episode recovery.

## ABSENT
None.
