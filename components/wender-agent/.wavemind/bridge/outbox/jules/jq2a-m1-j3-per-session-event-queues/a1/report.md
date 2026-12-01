# Task Report: jq2a-m1-j3-per-session-event-queues (Attempt a1)

## Source evidence
- Bound repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Evidence binding: `PROMPT-ID jq2a-m1-j3-per-session-event-queues a1 53476d9193b7825b`

## Evidence answers
- **E0 (request_index 0)**: `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`
- **E1 (request_index 1)**: `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`
- **E2 (request_index 2)**: `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1`
- **E3 (request_index 3)**: `        try:`

## Changes
- `tests/test_jq2a_m1_j3_per_session_event_queues.py`: Created contract test file for per-session CDP event queues and tab isolation under task `jq2a-m1-j3-per-session-event-queues` (owning build task `jq2a-m1-c2-cdp-lanes-tabs`).
  - Implemented Gate G M1 3 test: `Navigate preserves sibling events ordered`, testing that navigating session A consumes session A's own load event while preserving session B's buffered events in exact order, and rejecting global load purge negative mutants.
  - Implemented multi-lane scenario test: Navigating two incarnations (sessions A & B) while a third lane (session C) overflows, proving that session C's overflow fences only session C's lane without dropping or corrupting sibling events, and active waiters on session B receive their target events.
  - Implemented target respawn isolation test: Respawning target A (incrementing generation) and proving that delayed old-generation events cannot enter the new lane.
  - Implemented canonical dataclass export contract test verifying the 15 required frozen dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`).
  - Added dynamic probing decorator `expected_if_missing` applying `@unittest.expectedFailure` only when owner modules or symbols (`wender.perceive.session_registry`, `wender.perceive.tab_manager`, `Handle`, `TabManager`) are absent.
  - Included an offline in-memory reference harness `_SessionEventQueueHarness` with ordinary passing tests for positive controls and mutant rejection before the owner implementation lands.

## Test output observed
Command executed in VM: `python3 -m unittest tests.test_jq2a_m1_j3_per_session_event_queues -v`

Output:
```text
test_gate_g_m1_3_navigate_preserves_sibling_events_ordered (tests.test_jq2a_m1_j3_per_session_event_queues.TestGateGM13AndScenarioContract.test_gate_g_m1_3_navigate_preserves_sibling_events_ordered)
Gate G M1 3: Navigate preserves sibling events ordered. ... expected failure
test_multi_incarnation_lane_overflow_and_respawn_isolation (tests.test_jq2a_m1_j3_per_session_event_queues.TestGateGM13AndScenarioContract.test_multi_incarnation_lane_overflow_and_respawn_isolation)
Production owner contract: Navigate 2 incarnations while 3rd lane overflows. ... expected failure
test_canonical_dataclasses_export_contract (tests.test_jq2a_m1_j3_per_session_event_queues.TestOwnerModuleDiscoveryAndDataclasses.test_canonical_dataclasses_export_contract)
Verify that wender.perceive.session_registry exports all 15 canonical dataclasses. ... expected failure
test_tab_manager_export_contract (tests.test_jq2a_m1_j3_per_session_event_queues.TestOwnerModuleDiscoveryAndDataclasses.test_tab_manager_export_contract)
Verify wender.perceive.tab_manager exports TabManager with ensure_tab and close. ... expected failure
test_gate_g_m1_3_positive_control_and_negative_mutant_rejection (tests.test_jq2a_m1_j3_per_session_event_queues.TestReferenceHarnessAndMutants.test_gate_g_m1_3_positive_control_and_negative_mutant_rejection)
Verify Gate G M1 3 using reference harness: positive control vs global purge mutant. ... ok
test_respawn_target_delayed_old_generation_event_isolation (tests.test_jq2a_m1_j3_per_session_event_queues.TestReferenceHarnessAndMutants.test_respawn_target_delayed_old_generation_event_isolation)
Scenario: Respawn target A and prove delayed old-generation events cannot enter new lane. ... ok
test_three_lanes_navigation_overflow_and_active_waiters (tests.test_jq2a_m1_j3_per_session_event_queues.TestReferenceHarnessAndMutants.test_three_lanes_navigation_overflow_and_active_waiters)
Scenario: Navigate two incarnations (A & B) while 3rd lane (C) overflows. ... ok

----------------------------------------------------------------------
Ran 7 tests in 0.003s

OK (expected failures=4)
```

## Limitations
- Tests are executed offline in RAM using fake clocks, mock objects, and in-memory reference structures. No real browser or Chrome process was launched.

## ABSENT
- Production implementation modules `wender.perceive.session_registry` and `wender.perceive.tab_manager` (to be provided by build task `jq2a-m1-c2-cdp-lanes-tabs`).
