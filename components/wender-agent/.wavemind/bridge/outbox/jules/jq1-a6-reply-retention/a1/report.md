# Task Report: jq1-a6-reply-retention / attempt a1

## Source evidence
Source files were read from local git clone in VM at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` (ref `bridge/integration`).
PROMPT-ID line: `PROMPT-ID jq1-a6-reply-retention a1 65503c91f408729f`.

Bound source files inspected:
- `wender/perceive/cdp_pipe.py`
- `wender/perceive/cdp_port.py`
- `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md`
- `tests/test_cdp_pipe.py`

## Evidence answers
- **E0 (request_index 0)**: `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
  - Computed SHA-256 of exact bytes of `wender/perceive/cdp_pipe.py` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.
- **E1 (request_index 1)**: `        self._replies = {}`
  - Quoted verbatim line 89 of file `wender/perceive/cdp_pipe.py` without line terminator.

## Changes
- Created `tests/test_jq1_a6_reply_retention.py`:
  - Contains healthy controls (`test_normal_reply_consumed_and_cleared`, `test_event_buffer_bounded_for_unsolicited_events`) verifying proper reply removal and event buffer bounding.
  - Contains adversarial claim-pinning tests (`test_cdp_pipe_unsolicited_reply_retention_bounded`, `test_cdp_port_unsolicited_reply_retention_bounded`) decorated with `@unittest.expectedFailure` for Defect S1-F3 (unbounded growth of `self._replies` when 2,000 stale/unsolicited reply messages arrive).
- Created `.wavemind/bridge/outbox/jules/jq1-a6-reply-retention/a1/result.json`:
  - Outbox result deliverable formatted as canonical JSON enforcing integer-only values and exact skeleton schema.
- Created `.wavemind/bridge/outbox/jules/jq1-a6-reply-retention/a1/report.md`:
  - Task report deliverable.

## Test output observed
VM Timing Label: VM

`python3 -m unittest -v tests.test_jq1_a6_reply_retention`:
```text
test_cdp_pipe_unsolicited_reply_retention_bounded (tests.test_jq1_a6_reply_retention.TestReplyRetentionAdversarial.test_cdp_pipe_unsolicited_reply_retention_bounded)
Defect S1-F3: CdpPipe stores every unsolicited/timed-out reply in self._replies indefinitely. ... expected failure
test_cdp_port_unsolicited_reply_retention_bounded (tests.test_jq1_a6_reply_retention.TestReplyRetentionAdversarial.test_cdp_port_unsolicited_reply_retention_bounded)
Defect S1-F3: CdpPort stores every unsolicited/timed-out reply in self._replies indefinitely. ... expected failure
test_event_buffer_bounded_for_unsolicited_events (tests.test_jq1_a6_reply_retention.TestReplyRetentionHealthyControls.test_event_buffer_bounded_for_unsolicited_events)
Verify that events without 'id' are bounded by EVENT_BUFFER = 1024. ... ok
test_normal_reply_consumed_and_cleared (tests.test_jq1_a6_reply_retention.TestReplyRetentionHealthyControls.test_normal_reply_consumed_and_cleared)
Verify that normal send-reply lifecycle pops the reply from self._replies. ... ok

----------------------------------------------------------------------
Ran 4 tests in 0.240s

OK (expected failures=2)
```

`python3 -m unittest discover -s tests -t .`:
```text
Ran 185 tests in 4.512s
OK (skipped=10, expected failures=6)
```

## Limitations
None.

## ABSENT
No expected files or values were absent during this task.
