# Task jq1-a5-integer-iou-and-greedy-matching Report (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- VM clone mode: `vm_clone`
- Prompt evidence line: `PROMPT-ID jq1-a5-integer-iou-and-greedy-matching a1 731e4e5ef2f3e7e1`

## Evidence answers
- E0 (request_index 0): `b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c`
- E1 (request_index 1): `            if ix1 > ix0 and iy1 > iy0:`
- E2 (request_index 2): `                    "overlap": (ix1 - ix0) * (iy1 - iy0),`

## Changes
- `tests/test_jq1_a5_integer_iou_and_greedy_matching.py`: Created test file implementing test-local pure integer IoU evaluation helpers, threshold checks via cross-multiplication, greedy prediction-ground truth matching with tie-breaking, JSON canonical serialization via `schema.dumps`, distinction from `fuse_regions` raw overlap, and an `@unittest.expectedFailure` integration gap test.
- `.wavemind/bridge/outbox/jules/jq1-a5-integer-iou-and-greedy-matching/a1/result.json`: Bridge result deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a5-integer-iou-and-greedy-matching/a1/report.md`: Bridge report deliverable.

## Test output observed
```
python3 -m unittest tests.test_jq1_a5_integer_iou_and_greedy_matching
x...
----------------------------------------------------------------------
Ran 4 tests in 0.002s

OK (expected failures=1)
```

## Limitations
- None.

## ABSENT
- None.
