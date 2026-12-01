# Report: jq3-r-r1-j12-mutkill-harvest-broker / a1

## Source evidence
- Observed commit: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` (cloned on ref `bridge/integration`)
- Bound file: `wender/perceive/harvest_broker.py`

## Evidence answers
- E0: `5badfab6055cd3075a6a2ad31a1a370acbd5c9b8903821823c9753a84e590818`
- E1: `            if len(state.ingress_events) >= state.lane_limit:`

## Changes
- `tests/test_jq3_r_r1_j12_mutkill_harvest_broker.py`:
  - Implemented domain tests for `HarvestBroker` covering ingress lane saturation, origin normalization with random loops, initial generation values, explicit request timeout marking, missing transport factories in discovery, close command arguments with colon-bearing canonical IDs, and sibling failure isolation.
  - Included 64-case random loops with 32 shrink attempts and 4-thread multithreaded schedules across 32 replayable iterations.
  - Embedded AST mutation proof harness targeting all 8 catalogue mutations (M1-M8), verifying that unmutated code passes positive controls and every mutation is killed with `AssertionError`.
- `.wavemind/bridge/outbox/jules/jq3-r-r1-j12-mutkill-harvest-broker/a1/result.json`: Deliverable JSON output.
- `.wavemind/bridge/outbox/jules/jq3-r-r1-j12-mutkill-harvest-broker/a1/report.md`: Summary report deliverable.

## Test output observed
```
Ran 16 tests in 0.405s

OK
```

## Limitations
None.

## ABSENT
None.
