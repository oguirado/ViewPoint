# Task Report: jq2a-m7-j2-cross-window-bleed-and-safety-audit (Attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commit: `e6e2cc5bad40971728e44104b6649bd745e6f2eb`
- Read prompt & task specification: `PROMPT-ID jq2a-m7-j2-cross-window-bleed-and-safety-audit a1 42c62bbff9897949`

## Evidence answers
- E0 (request_index 0): `5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2`
- E1 (request_index 1): `# @module {"id":"tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation","layer":3,"owner":"TESTS","deps":["wa.state.schema"]}`
- E2 (request_index 2): `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`

## Changes
- `tests/test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.py`: Created unit test suite for Gate G M7 2 ("Injected cross-target state bleed fails scorecard").
  - Defined shared proposal record classes (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`) and scorecard records (`Scenario`, `WindowEvidence`, `TrialReport`, `Scorecard`, `FakeClock`) with fallback imports.
  - Implemented `@expected_failure_if_absent` owner probe decorator for owner module `wender.learn.multiwin_scorecard`.
  - Implemented `ContractBleedAuditHarness` local simulator validating positive controls (isolated reducers pass) and negative mutants (pooled-only checks hide bleed).
  - Implemented contract tests for all 4 injected state bleed / safety violations: sibling frame bleed, stale epoch bleed, focus bypass, and foreign AX state bleed across all 5 target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`).
  - Added unit tests for owner APIs (`score_windows`, `run_trial`, `canonical_bytes`) and `FakeClock`.

## Test output observed
```
.xx......xx.
----------------------------------------------------------------------
Ran 12 tests in 0.003s

OK (expected failures=4)
```
- 8 tests passed (local contract harness, positive control, 4 injected state bleed cases, negative mutant, record schemas, FakeClock).
- 4 tests targeting the absent owner module `wender.learn.multiwin_scorecard` were marked as expected failures (`x`).
- Layer checks (`tests.test_layer_check`) and repo conventions (`tests.test_repo_conventions`) passed (9/9 OK).

## Limitations
- None.

## ABSENT
- None.
