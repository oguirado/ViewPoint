# Report for jq1-a1-page-jump-960px-overlap-floor / attempt a1

## Source evidence
Read source at ref `bridge/integration` (observed commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`).
Prompt ID line: `PROMPT-ID jq1-a1-page-jump-960px-overlap-floor a1 92becae981997157`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_page_jump_960px_overlap_floor.py`: Added test pinning defect D-A1-MICRO4-JUMP960. Generates random uint8 frames prev and cur (shape 1080x1920) with seed 960, copies prev rows 960:1080 into cur rows 0:120, verifies surviving overlap is 120 rows (< band_H // 4 = 270 rows), and checks that `estimate_global_motion` fails to detect the motion `(0, -960, 0)` under `@unittest.expectedFailure`.
- `.wavemind/bridge/outbox/jules/jq1-a1-page-jump-960px-overlap-floor/a1/result.json`: Deliverable result file.
- `.wavemind/bridge/outbox/jules/jq1-a1-page-jump-960px-overlap-floor/a1/report.md`: Deliverable report file.

## Test output observed
VM execution:
```
python3 -m unittest tests.test_jq1_a1_page_jump_960px_overlap_floor
x
----------------------------------------------------------------------
Ran 1 test in 0.046s

OK (expected failures=1)
```

## Limitations
None.

## ABSENT
None.
