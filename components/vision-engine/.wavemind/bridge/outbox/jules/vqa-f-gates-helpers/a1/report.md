# Report: vqa-f-gates-helpers (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `af479f741c52132449ad4ae67488d05db2c8fca4`
- Read source via VM clone of `oguirado/vision-engine` at branch `bridge/integration`.
- Prompt ID nonce: `616594e2fb3ea352`

## Evidence answers
- **E0 (request_index 0):** `a1d877939af7e1637e71b617862e24f1d709d4672676cd4df20a0c72691ce521`
- **E1 (request_index 1):** `def exempt_ranges(text, tree):`

## Changes
- `tests/test_gates_helpers.py`: Created unit tests for all 11 pure helper functions of `tools/gates.py` (`pyfiles`, `stem_of`, `imports_of`, `is_stdlib`, `anchors_in`, `header_of`, `exempt_ranges`, `load_params`, `run_gates`, `receipt`) as well as `canon`, `rel`, and `load_py`. Built fake directory trees inside temporary directories for isolated testing. Included both positive assertion cases and negative failure cases for each function.

## Test output observed
- `python3 -m unittest tests.test_gates_helpers`:
```
.............
----------------------------------------------------------------------
Ran 13 tests in 0.015s

OK
```

- `python3 -m unittest tests.test_gates`:
```
.....
----------------------------------------------------------------------
Ran 5 tests in 15.881s

OK
```

- Note on `tests/test_gates_fix.py`: Observed 2 failures due to missing `numpy` module in the VM environment (`ModuleNotFoundError: No module named 'numpy'`), which caused `g_golden` and `g_disk_frames` to fail.

## Limitations
- None. All requested pure helper tests were implemented and verified.

## ABSENT
- None.
