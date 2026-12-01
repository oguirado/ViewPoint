# Report for Task vqa-f-vadapt-gui-helpers (Attempt a1)

## Source evidence
Read source from ref `bridge/integration` at observed commit `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`.

## Evidence answers
- **E0 (request_index 0)**: `a61dcfaae85151ec8fd82eaff4f38b408b627abedce723083ad241716013cd69`
- **E1 (request_index 1)**: `def _natural(p):`

## Changes
- `tests/test_vadapt_gui_helpers.py`: Implemented unit tests for private helpers of `vadapt/gui/from_screens.py`:
  - `_natural`: verified natural sorting (`frame2` before `frame10`), digit and letter split parsing.
  - `_read_jsonl`: verified jsonl loading, skipping blank lines, rejection of nonexistent files (`E_IO`), rejection of bad JSON or non-dict rows (`E_VC_FRAME_SCHEMA` with line numbers).
  - `_u`: verified integer bounds checking, rejection of booleans, non-ints, underflow/overflow (`E_VC_FRAME_SCHEMA`).
  - `_list_pngs`: verified globbing pngs in natural order with placeholder files in temporary directory.
  - `_raw_meta`: verified parsing `raw.json` defaults, custom strides, single vs multi file, rejection of missing raw file, non-dicts, bad dims, absolute/escaping path names (`E_VC_FRAME_SCHEMA`).
  - `_load_raw`: verified mmap-based reading of RGB24 raw data (frames kept in memory in temp dir), per-frame and custom stride handling, rejection of missing files (`E_IO`), size mismatch and frame length mismatch (`E_VC_FRAME_SIZE`).
  - `_slug`: verified mapping arbitrary names to safe slug forms and fallback to `node`.
- `.wavemind/bridge/outbox/jules/vqa-f-vadapt-gui-helpers/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/vqa-f-vadapt-gui-helpers/a1/report.md`: Bridge report.

## Test output observed
- `python3 -m unittest tests.test_vadapt_gui_helpers`: Return code 0 (Ran 16 tests in 0.013s, OK, VM timing).
- `python3 -m unittest tests.test_vadapt_gui`: Return code 0 (Ran 29 tests in 5.144s, OK, VM timing).

## Limitations
None.

## ABSENT
Nothing absent.
