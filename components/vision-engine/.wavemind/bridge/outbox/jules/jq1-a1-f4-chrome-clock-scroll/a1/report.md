# Task Report: jq1-a1-f4-chrome-clock-scroll (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Evidence binding: `PROMPT-ID jq1-a1-f4-chrome-clock-scroll a1 07aeef77d592b1dc; cloned ref bridge/integration at commit 9ad5c5181fdd1d013eac069631d5db0e1557aedc`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_f4_chrome_clock_scroll.py`: Created test suite to pin defect `D-A1-F4-CLOCK` on all `chrome_clock` cases from `adv_gm.cases(seed=0x5EED, include_1080p=False)`.
  - Added one `@unittest.expectedFailure` test per case verifying `gm_bands_hv.estimate_global_motion` against `(0, -24)` and Python `int` score.
  - Added safety test methods outside `expectedFailure` verifying `gm_bands_hv.consensus_tiles` against the valid-source changed-in-place pixel rule and asserting 0 byte-identical (static) tile relabels.
- `.wavemind/bridge/outbox/jules/jq1-a1-f4-chrome-clock-scroll/a1/result.json`: Bridge result descriptor.
- `.wavemind/bridge/outbox/jules/jq1-a1-f4-chrome-clock-scroll/a1/report.md`: Task report deliverable.

## Test output observed
VM execution of `python3 -m unittest -v tests.test_jq1_a1_f4_chrome_clock_scroll`:
```text
test_consensus_tiles_safety_chrome_clock_0 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_consensus_tiles_safety_chrome_clock_0)
Safety assertion: consensus_tiles must match changed-in-place pixel rule and no byte-identical tile relabelled. ... ok
test_consensus_tiles_safety_chrome_clock_1 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_consensus_tiles_safety_chrome_clock_1)
Safety assertion: consensus_tiles must match changed-in-place pixel rule and no byte-identical tile relabelled. ... ok
test_consensus_tiles_safety_chrome_clock_2 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_consensus_tiles_safety_chrome_clock_2)
Safety assertion: consensus_tiles must match changed-in-place pixel rule and no byte-identical tile relabelled. ... ok
test_estimate_global_motion_chrome_clock_0 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_estimate_global_motion_chrome_clock_0)
D-A1-F4-CLOCK: Header clock changing in place causes gm_bands_hv to fail on scrolling body. ... expected failure
test_estimate_global_motion_chrome_clock_1 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_estimate_global_motion_chrome_clock_1)
D-A1-F4-CLOCK: Header clock changing in place causes gm_bands_hv to fail on scrolling body. ... expected failure
test_estimate_global_motion_chrome_clock_2 (tests.test_jq1_a1_f4_chrome_clock_scroll._make_test_case_class.<locals>.TestChromeClockScroll.test_estimate_global_motion_chrome_clock_2)
D-A1-F4-CLOCK: Header clock changing in place causes gm_bands_hv to fail on scrolling body. ... expected failure

----------------------------------------------------------------------
Ran 6 tests in 0.033s

OK (expected failures=3)
```

## Limitations
None.

## ABSENT
Nothing absent.
