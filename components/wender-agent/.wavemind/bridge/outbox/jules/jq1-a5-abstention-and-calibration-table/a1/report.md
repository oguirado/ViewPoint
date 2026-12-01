# Task Report: jq1-a5-abstention-and-calibration-table (attempt a1)

## Source evidence
Read source files from repository `oguirado/wender-agent` at ref `bridge/integration` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`:
- `wender/perceive/vision_adapter.py`
- `wender/state/schema.py`
- `tests/test_vision_adapter.py`

PROMPT-ID: `PROMPT-ID jq1-a5-abstention-and-calibration-table a1 b1da129514d809d3`

## Evidence answers
- **E0 (request_index 0)**: `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f` (SHA-256 of `wender/state/schema.py` at ref `bridge/integration`)
- **E1 (request_index 1)**: `def dumps(obj):` (Line 25 of `wender/state/schema.py` at ref `bridge/integration`)
- **E2 (request_index 2)**: `def fuse_regions(state, regions, dpr_ppm=1000000):` (Line 161 of `wender/perceive/vision_adapter.py` at ref `bridge/integration`)

## Changes
- `tests/test_jq1_a5_abstention_and_calibration_table.py`: Created test-local, explicitly proposed integer calibration and abstention reference module and test suite for A5-D2 selective risk.
  - Implemented Laplace-smoothed bin confidence: `1000 * (TP + 1) // (TP + FP + 2)`. Verified TP 90 / FP 10 produces 892 and empty bin produces 500.
  - Implemented monotonic bin calibration using Pool Adjacent Violators (PAV) with integer cross-multiplication comparison: `(TP_a + 1) * (TP_b + FP_b + 2) > (TP_b + 1) * (TP_a + FP_a + 2)`. Tested reversed-evidence bins, equal-confidence bins, and deterministic repeated pooling.
  - Defined test-local policy parameters: actionability threshold 900 and role-margin threshold 50. Tested confidence 920 with margin 15 (`INTERACTIVE_UNKNOWN`), confidence 200 (`ABSTAIN`), and confidence 920 with margin 60 (permits specific role).
  - Implemented selective risk metrics in ppm (parts per million). Verified 10 localized predictions with 5 wrong roles yield class-agnostic recall 1,000,000 ppm and role-conditioned precision 500,000 ppm. Verified zero-denominator metrics return `"UNAVAILABLE"`.
  - Verified `schema.dumps` accepts all reference outputs and rejects float payloads.

## Test output observed
Execution of test suite in VM:
```
python3 -m unittest tests.test_jq1_a5_abstention_and_calibration_table
........
----------------------------------------------------------------------
Ran 8 tests in 0.001s (VM)

OK
```

Full repository test suite execution:
```
python3 -m unittest discover -s tests -t .
Ran 191 tests in 4.017s (VM)
OK (skipped=10, expected failures=4)
```

## Limitations
- Explicit policy parameters and thresholds (900 actionability threshold, 50 role-margin threshold) are test-local fixture policy, not established production constants.

## ABSENT
- None.
