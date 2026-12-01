# Task vqa-w2-oracle-score / attempt a2 Report

## Source evidence
- Observed git commit cloned on VM: `9dddbc6213ea9516632c3f874c7fe9453ece5286` (ref `bridge/integration`).
- Task instructions read from `.wavemind/bridge/inbox/jules/vqa-w2-oracle-score/a2/PROMPT.md` and `.wavemind/bridge/inbox/jules/vqa-w2-oracle-score/a2/task.md`.
- Code sources restored from branch `origin/bridge/vqa-w2-oracle-score/a1-13668194560902167250`.

## Evidence answers
- **E0 (request_index 0)**: `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251` (SHA-256 of `visioncore/change.py` at ref `bridge/integration`).
- **E1 (request_index 1)**: `C_UNCHANGED, C_JITTER, C_CHANGED, C_MOVED, C_FLICKER, C_FROZEN, C_DRIFT = range(7)` (verbatim line 39 of `visioncore/change.py` at ref `bridge/integration`).

## Changes
- `eval/oracle_score.py`: Recreated verbatim from attempt a1 branch (`origin/bridge/vqa-w2-oracle-score/a1-13668194560902167250`) to provide `vqa.oracle.label/v1` scoring functions.
- `tests/test_oracle_score.py`: Recreated verbatim from attempt a1 branch (`origin/bridge/vqa-w2-oracle-score/a1-13668194560902167250`) containing 6 unit tests covering scoring functionality and error modes.
- `.wavemind/bridge/outbox/jules/vqa-w2-oracle-score/a2/report.md`: Deliverable report explaining evidence, changes, and test results.
- `.wavemind/bridge/outbox/jules/vqa-w2-oracle-score/a2/result.json`: Deliverable result file following the exact skeleton format with no extra keys.

## Test output observed
- Command: `python3 -m unittest tests.test_oracle_score`
- Output [VM]:
```
......
----------------------------------------------------------------------
Ran 6 tests in 0.001s

OK
```

## Limitations
- None. All 6 tests passed [VM].

## ABSENT
- None.
