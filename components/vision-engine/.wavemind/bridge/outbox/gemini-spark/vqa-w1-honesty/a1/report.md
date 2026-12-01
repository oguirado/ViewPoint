# Task Report: vqa-w1-honesty / a1

## Source evidence
- Repository: `oguirado/vision-engine`
- Requested ref: `bridge/integration`
- Observed head commit on `bridge/integration`: `f234840b6609c3fa066733394e6034d2fa91478f` (parent dispatch commit `8d7e07da3f2ddb23b8668b1515a6547ac39b2ea3`, base source commit `ddb138bc381b1c77d20b7d9908910768ef72c424`)
- Prompt nonce verified: `PROMPT-ID vqa-w1-honesty a1 6b01b9bea00b7c6a`
- Bound files read via GitHub MCP at ref `bridge/integration`:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w1-honesty/a1/PROMPT.md` (blob SHA-1 `0e0c4222a3505d8722f585795e27274c8f1c2c60`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w1-honesty/a1/task.md` (blob SHA-1 `5632bf9408219abe7a3257700047e03798b8b8ce`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w1-honesty/a1/task.json` (blob SHA-1 `cc9ace85b9b7d74b5036bf7137733de025b9b836`)
  - `eval/gui_synth/score.py` (blob SHA-1 `6d59236d7087ee91006309bceff2868231af9c16`, 14,324 bytes)
  - `AGENTS.md` (blob SHA-1 `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825`, 4,121 bytes)

## Evidence answers
- **E0 (`request_index: 0`) — SHA-256 of `eval/gui_synth/score.py` at ref `bridge/integration`**:
  `49c4183d14e63b2f48bcf65da5ce1ba519368eac0878be8384c802816235f267`
- **E1 (`request_index: 1`) — Line 1 of `AGENTS.md` at ref `bridge/integration`**:
  `# AGENTS.md - vision-engine 1.1.0`

## Changes
- `eval/honesty/__init__.py`: Created package initializer exporting canonical class constants (`UNCHANGED`, `JITTER`, `CHANGED`, `MOVED`, `FLICKER`, `FROZEN`, `DRIFT`, `CLASSES`, `NAMES`), scale/threshold constants, `silent_miss_ppm`, and `class_honesty`.
- `eval/honesty/metrics.py`: Implemented pure-Python integer-only confusion matrix honesty metrics over a 7x7 integer matrix (rows = ideal class, cols = predicted class):
  - `silent_miss_ppm(confusion)`: Computes parts-per-million (`(silent_misses * 1_000_000) // real_change_total`) of real-change tile-frames (`CHANGED`, `MOVED`, `FLICKER`) predicted as `UNCHANGED` or `JITTER`, returning `0` when total real-change support is `0`.
  - `class_honesty(confusion)`: Computes per-class `predicted`, `support`, `tp`, exact fraction string `precision` (`"num/den"`, or `"0/0"` when unemitted), floor `permille` (`(tp * 1000) // predicted`, or `0` when unemitted), and flags classes emitted (`predicted > 0`) with zero support (`support == 0`) or precision below 900 permille (`permille < 900`).
- `tests/test_honesty_metrics.py`: Added stdlib `unittest` suite covering hand-computed cases: all-diagonal matrix, real changes predicted as `JITTER`/`UNCHANGED` (exact ppm and floor truncation), zero-support emitted class flagging, empty matrix defined behaviour without `ZeroDivisionError`, 900-permille precision threshold boundary, and input validation.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w1-honesty/a1/result.json`: Recorded single-line JSON result deliverable with source binding and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w1-honesty/a1/report.md`: Recorded builder task report.

## Test output observed
Command run in sandbox (`[VM]`):
```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_honesty_metrics
test_all_diagonal_matrix (tests.test_honesty_metrics.TestHonestyMetrics.test_all_diagonal_matrix)
Hand-computed all-diagonal matrix: 0 ppm silent miss, 1000 permille precision, no flags. ... ok
test_empty_matrix_defined_behaviour (tests.test_honesty_metrics.TestHonestyMetrics.test_empty_matrix_defined_behaviour)
Empty (all-zero) 7x7 matrix has defined behaviour and raises no ZeroDivisionError. ... ok
test_precision_threshold_boundary_900_permille (tests.test_honesty_metrics.TestHonestyMetrics.test_precision_threshold_boundary_900_permille)
Precision of 900 permille is not flagged; 899 permille is flagged. ... ok
test_real_changes_predicted_as_jitter_exact_ppm (tests.test_honesty_metrics.TestHonestyMetrics.test_real_changes_predicted_as_jitter_exact_ppm)
Hand-computed real changes (CHANGED, MOVED, FLICKER) predicted as JITTER or UNCHANGED. ... ok
test_validation_rejects_invalid_inputs (tests.test_honesty_metrics.TestHonestyMetrics.test_validation_rejects_invalid_inputs)
Non-7x7 shapes, negative counts, and non-integers are rejected. ... ok
test_zero_support_emitted_class (tests.test_honesty_metrics.TestHonestyMetrics.test_zero_support_emitted_class)
Hand-computed zero-support emitted class is flagged. ... ok

----------------------------------------------------------------------
Ran 6 tests in 0.003s [VM]

OK (rc=0)
```

## Limitations
- Unit test execution timings were observed inside the builder sandbox (`[VM]`) on the isolated module and test suite; full repository acceptance gates are executed by the orchestrator upon collection.

## ABSENT
- None. All bound source files (`eval/gui_synth/score.py` and `AGENTS.md`) and task specifications (`PROMPT.md`, `task.md`, `task.json`) were read and verified against their Git blob digests at ref `bridge/integration`.
