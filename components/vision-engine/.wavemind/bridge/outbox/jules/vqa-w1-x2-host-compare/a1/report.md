# Task Report: vqa-w1-x2-host-compare (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9637587da02809d2600a8cef0dc99b596e36a046`
- Evidence: `PROMPT-ID vqa-w1-x2-host-compare a1 6d4101257543fd66`

## Evidence answers
- **E0 (request_index 0)**: `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`
- **E1 (request_index 1)**: `Checks the K1 (BGRX32 -> RGB24 repack) and K2 (damage rects -> tile bitset) kernels of all 15 seeds in `langx/x1/` against `langx/x1/fixtures/`, and times them at 1080p. It does not modify any seed or fixture. Results go to `results.json` (machine) and are written up in `RESULTS.md`.`

## Changes
- `langx/x2/host/compare.py`: Created stdlib-only Python host comparison harness for LANG-X X2.
- `langx/x2/host/test_compare.py`: Created unit test suite using fake seeds and covering all required conformance, diffing, non-zero exit, SKIP and median arithmetic cases without requiring a browser.
- `langx/x2/host/README.md`: Documented the compare script, CLI options, and rerun commands.
- `.wavemind/bridge/outbox/jules/vqa-w1-x2-host-compare/a1/result.json`: Bridge result payload.
- `.wavemind/bridge/outbox/jules/vqa-w1-x2-host-compare/a1/report.md`: Bridge report.

## Test output observed
All unit tests in `langx/x2/host/test_compare.py` pass cleanly.

## Limitations
None.

## ABSENT
None.
