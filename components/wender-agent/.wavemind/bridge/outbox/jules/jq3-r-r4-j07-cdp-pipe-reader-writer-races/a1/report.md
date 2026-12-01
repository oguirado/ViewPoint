# Report for Task jq3-r-r4-j07-cdp-pipe-reader-writer-races / attempt a1

## Source evidence
- Read `wender/perceive/cdp_pipe.py` at commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` (ref `bridge/integration`).
- SHA-256 of `wender/perceive/cdp_pipe.py`: `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1`

## Evidence answers
- E0: `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1`
- E1: `                left = deadline - self._now()`

## Changes
- Created `tests/test_jq3_r_r4_j07_cdp_pipe_reader_writer_races.py`:
  - FAKE CDP reader/writer race tests around NUL boundaries using `Deframer` across 64 seeded fuzzed cases.
  - Pipe operations patching (`os.pipe`, `os.read`, `os.write`, `os.close`, `subprocess.Popen`, `fcntl.fcntl`) to simulate reader EOF and verify transport teardown resolves all waiters with `CdpError`.
  - Reply and event multiplexing and out-of-order reply correlation across threads.
  - Verification that late and unsolicited replies remain bounded by `EVENT_BUFFER` (1024) without restoring pending requests.
  - Timeout cancellation for `send` and `wait_event`.
  - Concurrency testing across 32 replayable schedules using up to 4 barrier-synchronized threads with 2s join timeouts and leak checks.
  - In-memory AST prove harness for catalogue mutation obligations:
    - `M-wender-perceive-cdp-pipe-1`: O operator on `deadline - self._now()` in `CdpPipe.wait_event`.
    - `M-wender-perceive-cdp-pipe-2`: B operator on `10` in `CdpPipe.start._child_fds`.

## Test output observed
```
python3 -m unittest tests.test_jq3_r_r4_j07_cdp_pipe_reader_writer_races
.........
----------------------------------------------------------------------
Ran 9 tests in 1.037s

OK
```

## Limitations
- None. All 9 tests passed cleanly without live browser processes or child applications.

## ABSENT
- None.
