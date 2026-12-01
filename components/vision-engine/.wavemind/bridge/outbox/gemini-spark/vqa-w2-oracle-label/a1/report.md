# Builder Report: `vqa-w2-oracle-label` (attempt `a1`)

## Source evidence

All bound files and task metadata were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit` with `detail="full_patch"`):

- `.wavemind/bridge/inbox/gemini-spark/vqa-w2-oracle-label/a1/task.md` (git blob SHA `a20ff03cf57b86d61eac4784b4a0b7a158179e71`) and `.wavemind/bridge/inbox/gemini-spark/vqa-w2-oracle-label/a1/task.json` (git blob SHA `e6b37c0819b4b5111d92e5a6c21b8a035408b228`), introduced in dispatch commit `4f0a193b6643189eb6afd96a118d2519f07f34c9` with `observed_source_commit` `f234840b6609c3fa066733394e6034d2fa91478f` (and `bridge/integration` head observed at `a7a3cf99b06a73f453557d0342c972391d74017e` / `c7039925c8aa4007605758078105359d71e910fa`).
- `visioncore/change.py` at ref `bridge/integration`: git blob SHA `5434abe9d29c50b0602e789383c9dc5c900b8333` (21,442 bytes, 455 lines, reconstructed across all 9 commits touching `visioncore/change.py` from `dd59992bed564ecfe54f0bf4a2a2ebba8b4c1da8` through `d282242c533cc95d45d9f5a662fc07ea435366da` and verified against the git blob SHA returned by `get_file_contents`).
- `eval/gui_synth/labels.py` at ref `bridge/integration`: git blob SHA `468301e77fa5278e56b1d35f432b1d7bba9c7cea` (11,605 bytes, 244 lines, SHA-256 `42807e8145c8c26fbffc2a53968e0e87eef734851561ed5d0044beea8af93089`, reconstructed from commits `e73818116755495ff389e9ca4d5cb997e68b44bd` and `9fd38e835c2c52431df233540ba1916885c1b860` and verified against the git blob SHA returned by `get_file_contents`).
- `AGENTS.md` at ref `bridge/integration`: git blob SHA `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825` (4,121 bytes, 58 lines, reconstructed from commits `dd59992bed564ecfe54f0bf4a2a2ebba8b4c1da8`, `8f6a6ef99a60bd277569e1123415463a2a190c66`, and `b50bdcf06247396cfde87d45f2694aa1e037660e` and verified against the git blob SHA returned by `get_file_contents`).

## Evidence answers

- **E0 (`request_index: 0`)**: `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`
- **E1 (`request_index: 1`)**: `C_UNCHANGED, C_JITTER, C_CHANGED, C_MOVED, C_FLICKER, C_FROZEN, C_DRIFT = range(7)`

## Changes

- `eval/oracle_label.py`: Added validator module for `vqa.oracle.label/v1` records used by the read-only Chromium oracle. Provides `validate_record(obj)` (raising `ValueError` via `OracleLabelError` with stable `E_ORACLE_*` error code strings), `iter_records(lines)` (for integer-only JSONL text/lines), and `gate_claim_set(records)` (keeping only validated records with `confidence == "exact"`). Uses only Python stdlib and `numpy`.
- `docs/spec/oracle_label_v1.md`: Added specification for `vqa.oracle.label/v1`, documenting its relationship as a superset of `vqa.gui_synth.label/v1` (`eval/gui_synth/labels.py`), the `0..6` class taxonomy in `visioncore/change.py` order, field invariants, error codes, and validator API.
- `tests/test_oracle_label.py`: Added unit tests covering one valid record per class (`0..6`), in-memory synthetic frame rectangle extraction and JSONL streaming/gating (`iter_records`, `gate_claim_set`), and one rejection test per validation rule.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w2-oracle-label/a1/result.json`: Recorded single-line JSON task result with source binding, evidence answers, and artifact list.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w2-oracle-label/a1/report.md`: Recorded builder report with source evidence, evidence answers, changes, VM test output, limitations, and ABSENT section.

## Test output observed

Both required commands were executed in the local VM workspace (`/working_dir/c_5206ba269c0d3eb7/repo`). All timings below are labeled `[VM]` (never `MEASURED`):

1. Command: `python3 -m unittest tests.test_oracle_label`
   - Exit code: `0`
   - Output (`[VM]` timing `0.038s`):
     ```text
     .........................
     ----------------------------------------------------------------------
     Ran 25 tests in 0.038s

     OK
     ```

2. Command: `python3 -m unittest discover -s tests -p 'test_gui_synth_scenes*.py'`
   - Exit code: `0`
   - Output (`[VM]` timing `0.000s`; note that `tests/` on `bridge/integration` has `test_gui_synth_*.py` files but none matching the glob `test_gui_synth_scenes*.py`):
     ```text
     ----------------------------------------------------------------------
     Ran 0 tests in 0.000s

     OK
     ```

## Limitations

- All test timings (`0.038s` `[VM]`, `0.000s` `[VM]`) were observed inside the builder sandbox VM and are tagged `[VM]`, not `MEASURED`.
- The MCP `get_file_contents` tool on this surface strips embedded resource text bodies and returns only the git blob SHA; bound file contents were therefore reconstructed from the commit patch history via `get_commit(detail="full_patch")` and verified byte-for-byte against the exact git blob SHAs at `bridge/integration`.

## ABSENT

- None. All bound source files (`visioncore/change.py`, `eval/gui_synth/labels.py`, `AGENTS.md`), task files (`task.md`, `task.json`), and evidence requests (`E0`, `E1`) were established and verified against their git blob SHAs at `bridge/integration`.
