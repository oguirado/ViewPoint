# Task Report: jq1-a6-startup-cleanup / a1

## Source evidence
Read source from repository `oguirado/wender-agent` at observed commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` (ref `bridge/integration`).
Files read:
- `wender/perceive/cdp_pipe.py`
- `wender/perceive/cdp_port.py`
- `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`
- `tests/test_cdp_pipe.py`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `wender/perceive/cdp_pipe.py` at `bridge/integration`: `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
- **E1 (request_index 1)**: Verbatim line 97 of `wender/perceive/cdp_pipe.py` at `bridge/integration`: `    def start(self):`

## Changes
- `tests/test_jq1_a6_startup_cleanup.py`: Created adversarial claim-pinning tests covering:
  1. `test_cdp_pipe_start_cleanup_on_popen_failure`: Decorated with `@unittest.expectedFailure` for defect S1-F2. Asserts cleanup of temporary `user_data_dir` and pipe file descriptors when `subprocess.Popen` raises `OSError` during `CdpPipe.start()`.
  2. `test_cdp_pipe_repeat_start_guarded`: Decorated with `@unittest.expectedFailure` for defect S1-F2. Asserts that repeat calls to `start()` on an already running `CdpPipe` raise an error.
  3. `test_cdp_port_attach_url_matching_target`: Passing test verifying that `CdpPort.attach_url(url_prefix)` attaches to the first matching page target, enables Page, records sessionId in `_attached`, and returns sessionId.
  4. `test_cdp_port_attach_url_no_matching_target`: Passing test verifying that `CdpPort.attach_url(url_prefix)` raises `CdpError` when no open page starts with `url_prefix`.

## Test output observed
Command executed: `python3 -m unittest tests.test_jq1_a6_startup_cleanup`
Output:
```
xx..
----------------------------------------------------------------------
Ran 4 tests in 0.394s

OK (expected failures=2)
```

## Limitations
- Tests use complete offline mocks for process creation and socket transports using `unittest.mock`. No real browser process or network socket was launched.

## ABSENT
- No implementation fixes were made to `wender/perceive/cdp_pipe.py` or `wender/perceive/cdp_port.py`, as per task scope rules (only `tests/test_jq1_a6_startup_cleanup.py` and deliverable files may be modified). Defect S1-F2 remains unpatched until its corresponding fix lands.
