# Task Report: jq1-a1-repeat-thread-determinism-and-types

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- PROMPT-ID: `PROMPT-ID jq1-a1-repeat-thread-determinism-and-types a1 ca5fbf06e2e0fa6c`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_repeat_thread_determinism_and_types.py`: Created unit tests pinning immutable inputs, deterministic multi-threaded outputs, strict Python integer tuple types, and boolean mask dimensions/bytes under `ThreadPoolExecutor` with 4 workers and 8 repetitions per scene across shapes (180, 320) and (135, 240).
- `.wavemind/bridge/outbox/jules/jq1-a1-repeat-thread-determinism-and-types/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/jq1-a1-repeat-thread-determinism-and-types/a1/report.md`: Task execution report.

## Test output observed
```
.
----------------------------------------------------------------------
Ran 1 test in 0.649s

OK
```
VM timing: 0.649s (VM).

## Limitations
None.

## ABSENT
None.
