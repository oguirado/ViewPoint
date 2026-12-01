# Report for task vqa-f-vnative-dual-unit / attempt a1

## Source evidence
- Read source files `vnative/backend.py` and `vnative/dual.py` at ref `bridge/integration`, observed commit `af479f741c52132449ad4ae67488d05db2c8fca4`.
- Read prompt instructions with PROMPT-ID `PROMPT-ID vqa-f-vnative-dual-unit a1 d306b9542e6ebe0a`.

## Evidence answers
- E0 (request_index 0): SHA-256 of `vnative/dual.py` at ref `bridge/integration`: `db4baf2a74fad1765decced4e8ab09ee52780301c675c334cd72fcfd8e028ddc`
- E1 (request_index 1): Line 40 of `vnative/dual.py` at ref `bridge/integration`: `def assert_seq_same(name, a, b):`

## Changes
- `tests/test_vnative_dual_unit.py`: Added unit tests for Python-side vnative backend resolution and divergence functions (`resolve`, `check_available`, `originals`, `installed`, `reference` in `vnative/backend.py` and `assert_same`, `assert_seq_same` in `vnative/dual.py`), including positive and negative test cases.
- `.wavemind/bridge/outbox/jules/vqa-f-vnative-dual-unit/a1/result.json`: Bridge result metadata file.
- `.wavemind/bridge/outbox/jules/vqa-f-vnative-dual-unit/a1/report.md`: Task execution report file.

## Test output observed
- Execution of `python3 -m unittest tests.test_vnative_dual_unit`:
  Ran 7 tests in 0.003s - OK.
- Execution of `python3 -m unittest tests.test_rt1_backend tests.test_rt1_dual`:
  Ran 26 tests in 7.130s - OK (timing in VM sandbox).

## Limitations
- Native C shared library is not loaded or built; tests check file availability on disk without native binary loading.

## ABSENT
- None.
