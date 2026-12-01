# Task Report: jq1-a1-f2-equal-motions-under-exact-bypass / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit observed: `9ad5c5181fdd1d013eac069631d5db0e1557aedc` (observed in `git rev-parse HEAD`)
- Task bound files read: `eval/v2x/gm_bands_hv.py` and `eval/v2x/adv_gm.py`
- Prompt ID: `PROMPT-ID jq1-a1-f2-equal-motions-under-exact-bypass a1 2e2cc5dd8b5d376a`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_f2_equal_motions_under_exact_bypass.py`:
  Added safety test suite `TestEqualMotionsUnderExactBypass` that:
  1. Tests all `two_motions` cases from `adv_gm.cases(seed=0x5EED, include_1080p=False)` (dimensions 160x200 with two independent 48x48 textured blocks over luma 128 background) and requires `estimate_global_motion` to return `None` at both `max_d=100` and `max_d=199` without using `expectedFailure`.
  2. For `two_motions_0`, independently computes joint pixel SAD within valid overlap for candidate vectors `(12, 0)` and `(0, -10)` using signed wide integer subtraction (`astype(np.int64)` / `np.int64` diff) and requires strictly positive residual (`SAD > 0`) for both candidate vectors.

## Test output observed
```
..
----------------------------------------------------------------------
Ran 2 tests in 0.089s

OK
```
VM timing observed: 0.089s (VM).

## Limitations
- None.

## ABSENT
- None.
