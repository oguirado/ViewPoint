# Task Report: jq1-a1-adv-gm-real-module-zero-wrong / attempt a1

## Source evidence
Read source files at ref `bridge/integration`, commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.
Files inspected:
- `eval/v2x/gm_bands_hv.py`
- `eval/v2x/adv_gm.py`
- `tests/test_v2x_adv_gm.py`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_adv_gm_real_module_zero_wrong.py`: Created new test module that calls `adv_gm.score("eval.v2x.gm_bands_hv", seed=0x5EED)` for both `include_1080p=False` and `include_1080p=True`. Validates that status is `OK`, total `wrong_vectors` and `static_relabels` are zero, and per-kind counts match generated cases with zero wrong vectors and zero static relabels.
- `.wavemind/bridge/outbox/jules/jq1-a1-adv-gm-real-module-zero-wrong/a1/result.json`: Machine-readable bridge result file.
- `.wavemind/bridge/outbox/jules/jq1-a1-adv-gm-real-module-zero-wrong/a1/report.md`: Deliverable report file.

## Test output observed
VM test execution output:
```
python3 -m unittest tests.test_jq1_a1_adv_gm_real_module_zero_wrong
..
----------------------------------------------------------------------
Ran 2 tests in 0.898s (VM)

OK
```

Existing test suite execution:
```
python3 -m unittest tests.test_v2x_adv_gm
......
----------------------------------------------------------------------
Ran 6 tests in 0.288s (VM)

OK
```

## Limitations
None.

## ABSENT
Nothing absent.
