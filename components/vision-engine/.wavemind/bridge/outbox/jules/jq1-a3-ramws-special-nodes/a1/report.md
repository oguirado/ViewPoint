# Source evidence
Cloned commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc` at ref `bridge/integration`.
PROMPT-ID: PROMPT-ID jq1-a3-ramws-special-nodes a1 d03207c8cb26772e

# Evidence answers
- E0 (request_index 0): `46d8e3060b0414f31aad06ce39d922c64f3f7f0f19d9a4b651b2d8fe5db59a17`
- E1 (request_index 1): `    def release(self, p):`

# Changes
- `tests/test_jq1_a3_ramws_special_nodes.py`: Created unit tests for `RamWorkspace.release` defect on FIFO special node removal, `keep_frames` handling of special nodes, and `run_id` escape checks.
- `.wavemind/bridge/outbox/jules/jq1-a3-ramws-special-nodes/a1/result.json`: Bridge result deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a3-ramws-special-nodes/a1/report.md`: Task report deliverable.

# Test output observed
```
..x
----------------------------------------------------------------------
Ran 3 tests in 0.030s

OK (expected failures=1)
```

# Limitations
- None.

# ABSENT
- None.
