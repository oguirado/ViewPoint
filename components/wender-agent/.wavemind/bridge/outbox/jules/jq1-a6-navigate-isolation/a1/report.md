# Report for jq1-a6-navigate-isolation (attempt a1)

## Source evidence
- Observed git commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` at ref `bridge/integration`.
- Bound source files read:
  - `wender/perceive/cdp_pipe.py`
  - `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`
  - `tests/test_cdp_pipe.py`

## Evidence answers
- E0 (request_index 0): `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
- E1 (request_index 1): `    def navigate(self, session_id, url, timeout=None):`

## Changes
- `tests/test_jq1_a6_navigate_isolation.py`: Created unit tests for CdpPipe navigation isolation.
  - `test_navigate_preserves_concurrent_session_load_events`: Asserts claim that `navigate(session_id, url)` should preserve `Page.loadEventFired` events for other sessions (session B) while purging only session A's stale load events. Decorated with `@unittest.expectedFailure` due to known defect S1-F4 (`wender/perceive/cdp_pipe.py:231` purges all `Page.loadEventFired` events regardless of `sessionId`).
  - `test_navigate_healthy_control_single_session`: Healthy control test demonstrating normal navigation in a single session.

## Test output observed
```
python3 -m unittest tests.test_jq1_a6_navigate_isolation
 .x
----------------------------------------------------------------------
Ran 2 tests in 0.385s

OK (expected failures=1)
```

## Limitations
- VM timing labeled as VM.
- Offline tests using in-memory mock transports/fakes; no browser process, network, display, or GPU.

## ABSENT
- None.
