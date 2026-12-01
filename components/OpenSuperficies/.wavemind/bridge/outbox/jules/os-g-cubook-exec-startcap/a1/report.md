# Report: os-g-cubook-exec-startcap / a1

## Source evidence
- Read `cmd/srf-cu-exec/wl.go` at commit `c903311459dbefd32790f262377408ad4ea326b4` (ref `bridge/integration`).
- Read `contracts/cubook/README.md` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/tests/test_conformance.py` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/argv.json` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/env.json` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/files/pre.json` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/files/START` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/expected_rc` at commit `c903311459dbefd32790f262377408ad4ea326b4`.
- Read `contracts/cubook/fixtures/exec/wl_v3_hscroll_ok/expected_stdout` at commit `c903311459dbefd32790f262377408ad4ea326b4`.

## Evidence answers
- E0: `7b8484f6cd94499dc8b56556746bbc2d8eef0dccf43a1dfd1dd2b23aa136fcdb`
- E1: `\tstartMax       = 4096 // START is one small JSON line (W4 marker contract)`

## Changes
- Created `contracts/cubook/tests/test_exec_start_cap.py`:
  Standard library unittest test suite verifying srf-cu-exec START file cap and validation rules:
  1. START file padded to exactly 4096 bytes passes with rc 0, expected stdout (`ok item=WL-1h events=1 t0_ns=1\n`), and writes `act.jsonl`.
  2. START file padded to 4097 bytes fails with rc 5 E_GATE (`start_unsafe`) on stderr and writes no `act.jsonl`.
  3. START file padded to 65536 bytes fails with rc 5 E_GATE (`start_unsafe`) on stderr and writes no `act.jsonl`.
  4. Empty START file (0 bytes) fails with rc 5 E_GATE (`start_unsafe`) on stderr and writes no `act.jsonl`.
  5. Symlinked START file fails with rc 5 E_GATE (`start_unsafe`) on stderr and writes no `act.jsonl`.
  6. FIFO START file fails with rc 5 E_GATE (`start_unsafe`) on stderr within timeout and writes no `act.jsonl`.
  7. Hard-linked START file (st.Nlink > 1) fails with rc 5 E_GATE (`start_unsafe`) on stderr and writes no `act.jsonl`.
  8. Asserts that no case returns exit code 1.

## Test output observed
- Command: `python3 -B -m unittest discover -s contracts/cubook/tests -t . -p test_exec_start_cap.py`
  - Result: `rc 0`, 7 tests ran, 7 passed in 0.725s.
- Command: `python3 -B -m unittest discover -s contracts/cubook/tests -t .`
  - Result: `rc 1` (26 tests ran; 7 passed from `test_exec_start_cap.py`; existing `test_conformance.py` tests failed because VM lacks `taskset` affinity CPU range 10-14 and `jsonschema` python package in test runner environment).

## Limitations
- None for the required changes in `contracts/cubook/tests/test_exec_start_cap.py`.

## ABSENT
- None.
