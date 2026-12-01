# Task Report: jq2a-m1-j5-harvest-broker-lifecycle (attempt a1)

## Source evidence
- Repository: oguirado/wender-agent
- Ref: bridge/integration
- Cloned commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Bound source files read:
  - `wender/perceive/cdp_port.py`
  - `wender/perceive/cdp_pipe.py`
  - `wender/perceive/browser.py`
  - `docs/spec/jq1_a6_multiwindow_harvest.md`
  - `docs/spec/KNOWN_ISSUES_P1_WEB.md`
  - `tests/test_cdp_pipe.py`
  - `tests/test_fx2_f3_j3_cdp_session_event_and_reply_bounds.py`
  - `tests/test_jq1_a6_multiwindow_harvest.py`
  - `tests/test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults.py`
  - `tests/test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity.py`
  - `tests/test_jq1_a6_navigate_isolation.py`
  - `tests/test_jq1_a6_reply_retention.py`
  - `tests/test_jq1_a6_startup_cleanup.py`
  - `tests/test_jq1_a6_stop_signals.py`
- Prompt ID: `PROMPT-ID jq2a-m1-j5-harvest-broker-lifecycle a1 9eeb22750665ec90`
- Nonce: `9eeb22750665ec90`

## Evidence answers
- E0 (request_index 0): `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`
- E1 (request_index 1): `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py`: Created contract test suite covering:
  - Canonical dataclass fallback definitions (frozen, exact field ordering matching specification for Handle, TargetRecord, FrameRef, Observation, Receipt, ActionRequest, ActorLease, FocusLease, StreamSpec, StreamToken, Ticket, ChangeResult, PerceptionResult, WindowFrames, WindowDescription).
  - Explicit probing mechanism (`expect_failure_if_owner_absent`) for proposed modules `wender.perceive.harvest_broker` (`HarvestBroker`), `wender.perceive.session_registry` (`SessionRegistry`), and `wender.perceive.tab_manager` (`TabManager`).
  - Healthy control test cases passing unconditionally (dataclass immutability, fake clock fixture, forbidden transport fixture).
  - Contract test cases for Gate G M1 5 (STOP between ownership registration and transport cleanup, tombstones retention, forbidding cleanup sends beyond writer_fence).
  - Matrix comparing caller-owned vs broker-owned target and attachment combinations.
  - Verification that healthy owned close is idempotent and sibling targets continue.
  - Negative mutants (close caller tab, send command after STOP).
  - Verification of contract invariants INV-M1-1, INV-M1-2, INV-M1-3, and supported target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`).
- `.wavemind/bridge/outbox/jules/jq2a-m1-j5-harvest-broker-lifecycle/a1/result.json`: Bridge result payload.
- `.wavemind/bridge/outbox/jules/jq2a-m1-j5-harvest-broker-lifecycle/a1/report.md`: Task summary report.

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m1_j5_harvest_broker_lifecycle -v`
Summary:
- Total tests: 9
- Ordinary passes: 2 (`test_canonical_dataclasses_field_ordering_and_immutability`, `test_offline_fake_fixtures_validation`)
- Expected failures: 7 (`test_inv_m1_1_generation_and_epoch_non_repetition`, `test_inv_m1_2_reply_matching_and_tombstones`, `test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence`, `test_negative_mutant_close_caller_tab_or_send_after_stop_raises`, `test_ownership_matrix_caller_and_broker_combinations`, `test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues`, `test_stop_between_ownership_registration_and_cleanup_retains_tombstones`)
- Unexpected successes: 0
- Errors/failures: 0

## Limitations
- None. Offline fixtures simulate CDP and timing in-RAM without disk or network operations.

## ABSENT
- Unlanded owner implementation modules (`wender.perceive.harvest_broker`, `wender.perceive.session_registry`, `wender.perceive.tab_manager`) were absent as expected, correctly triggering `unittest.expectedFailure` on contract test methods.
