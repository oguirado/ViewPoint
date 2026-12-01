# Task Report: fx2-f3-j4-cdp-pipe-startup-and-teardown-faults (Attempt a1)

## Source evidence
- Observed Commit: `97a66e90c7b7886fefb9a969189363274b8f1213` (cloned on surface jules)
- Requested Ref: `bridge/integration`
- Prompt ID: `PROMPT-ID fx2-f3-j4-cdp-pipe-startup-and-teardown-faults a1 ee568dcb2326680f`

## Evidence answers
- E0 (request_index 0): `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
- E1 (request_index 1): `    def start(self):`
- E2 (request_index 2): `    def close(self):`
- E3 (request_index 3): `    def test_cdp_pipe_start_cleanup_on_popen_failure(self):`
- E4 (request_index 4): `    def test_cdp_pipe_repeat_start_guarded(self):`

## Changes
- Created `tests/test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults.py`:
  - Added test suite with synthetic offline controls testing startup fault injections at profile creation (`tempfile.mkdtemp`), 1st pipe allocation (`os.pipe`), 2nd pipe allocation (`os.pipe`), child process launch (`subprocess.Popen`), and reader thread creation (`threading.Thread`).
  - Verified resource tracking and exactly-once cleanup, child process reaping, and primary error propagation.
  - Verified repeated `start()` call rejection before new allocations, repeated and unallocated `close()` FD safety, send error propagation, and wait-timeout teardown behavior.
  - Decorated missing behaviors with `@unittest.expectedFailure` while keeping healthy controls ordinary.

## Test output observed
- Command executed (verbatim VM gate): `python3 -m unittest tests.test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults`
- Outcome: Ran 10 tests in 0.040s (labeled timing VM). Result: `OK (expected failures=5)`.

## Limitations
- None.

## ABSENT
- None.
