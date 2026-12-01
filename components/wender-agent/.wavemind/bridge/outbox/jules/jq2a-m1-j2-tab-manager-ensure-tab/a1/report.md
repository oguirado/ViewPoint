# Task Report: jq2a-m1-j2-tab-manager-ensure-tab (a1)

## Source evidence
- Read source code and test files at ref `bridge/integration` (commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`).
- PROMPT-ID: `jq2a-m1-j2-tab-manager-ensure-tab a1 f85eec5c8f129e7e`

## Evidence answers
- E0 (request_index 0): `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`
- E1 (request_index 1): `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`

## Changes
- `tests/test_jq2a_m1_j2_tab_manager_ensure_tab.py`:
  - Created test suite probing `wender.perceive.session_registry` and `wender.perceive.tab_manager.TabManager`.
  - Defined fallback frozen dataclasses conforming to the proposed contract (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`).
  - Added 2 healthy control tests running normally.
  - Added 5 owner contract test methods wrapped with dynamic `@unittest.expectedFailure` when owner module is absent, removing wrapper automatically when present:
    1. `test_ensure_tab_duplicate_normalized_origins_and_deceptive_host`: Normalizes duplicate default ports/credentials and rejects deceptive hosts.
    2. `test_ensure_tab_ambiguity_refuses_without_cdp`: Asserts zero `Target.createTarget` or `Target.attachToTarget` CDP calls when ambiguous targets match.
    3. `test_ensure_tab_explicit_selected_target_binds`: Resolves ambiguity when `selected_target` is explicitly supplied (positive control).
    4. `test_ensure_tab_true_miss_creates_scoped_tab`: Creates scoped tab only on a true miss.
    5. `test_ensure_tab_close_distinguishes_attachment_ownership_from_target_ownership`: Idempotently detaches helper sessions and closes only created targets.

## Test output observed
Command: `python3 -m unittest tests.test_jq2a_m1_j2_tab_manager_ensure_tab`
Result:
```text
..xxxxx
----------------------------------------------------------------------
Ran 7 tests in 0.002s

OK (expected failures=5)
```
- Ordinary pass: 2 tests
- Expected failure: 5 tests
- Unexpected success: 0 tests

## Limitations
- Owning implementation `jq2a-m1-c2-cdp-lanes-tabs` (`wender.perceive.session_registry` and `wender.perceive.tab_manager`) is not yet merged; test methods check for its absence and dynamically apply `@unittest.expectedFailure`.

## ABSENT
- None.
