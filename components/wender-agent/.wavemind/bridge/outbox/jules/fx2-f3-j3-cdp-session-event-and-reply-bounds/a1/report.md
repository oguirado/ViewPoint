# Report for Task fx2-f3-j3-cdp-session-event-and-reply-bounds (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Mode: `vm_clone`
- Evidence: `PROMPT-ID fx2-f3-j3-cdp-session-event-and-reply-bounds a1 4f0da2b79083bb23; ref bridge/integration commit 97a66e90c7b7886fefb9a969189363274b8f1213`

## Evidence answers
- E0 (request_index 0): `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
- E1 (request_index 1): `    def _read_loop(self):`
- E2 (request_index 2): `    def _read_loop(self):`
- E3 (request_index 3): `    def navigate(self, session_id, url, timeout=None):`
- E4 (request_index 4): `    def test_cdp_pipe_unsolicited_reply_retention_bounded(self):`

## Changes
- Created `tests/test_fx2_f3_j3_cdp_session_event_and_reply_bounds.py`:
  - Added unit tests exercising `CdpPipe` and `CdpPort` readers and senders with deterministic fake streams and synchronization.
  - Interleaved timed-out command replies, duplicate message IDs, active waiters, and session events.
  - Tested multi-session navigation with `navigate()` preserving sibling load events and payloads while purging stale own loads.
  - Added test cases rejecting mutants: unbounded retention, global event purge, wrong-ID delivery, and live-reply eviction.
  - Decorated un-fixed defect assertions with `@unittest.expectedFailure` while keeping healthy controls ordinary.

## Test output observed
- Gate execution timing: VM timing ~0.2s.
- `python3 -m unittest tests.test_fx2_f3_j3_cdp_session_event_and_reply_bounds`:
  ```
  Ran 12 tests in 0.191s
  OK (expected failures=6)
  ```

## Limitations
None.

## ABSENT
None.
