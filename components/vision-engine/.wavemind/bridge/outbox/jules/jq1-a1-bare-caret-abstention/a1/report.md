# Task Report: jq1-a1-bare-caret-abstention / attempt a1

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration`, commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.

Bound files inspected:
- `eval/v2x/gm_bands_hv.py`
- `eval/v2x/adv_gm.py`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_bare_caret_abstention.py`: Implemented unit test suite `TestBareCaretAbstention` which selects all bare_caret cases from `adv_gm.cases(seed=0x5EED, include_1080p=False)` and asserts that at `max_d=64`, `estimate_global_motion` returns `None` or `(0, 0, score)` with nonnegative Python int `score`, and never `(8, 0)`. Added explanatory comments detailing the invariant requirement without using `expectedFailure`.
- `.wavemind/bridge/outbox/jules/jq1-a1-bare-caret-abstention/a1/result.json`: Created result metadata deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a1-bare-caret-abstention/a1/report.md`: Created task execution report deliverable.

## Test output observed
VM execution of `python3 -m unittest tests.test_jq1_a1_bare_caret_abstention`:
```
.
----------------------------------------------------------------------
Ran 1 test in 0.003s

OK
```

## Limitations
None.

## ABSENT
Nothing absent.
