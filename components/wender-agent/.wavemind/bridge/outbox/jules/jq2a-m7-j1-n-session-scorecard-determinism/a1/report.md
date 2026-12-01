# Session Scorecard Determinism Report (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Cloned observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` (merge commit) / `2fe6becf61d74ea4d5e89b9ec74abd29c12369be`
- Read files:
  - `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`
  - `tests/test_jq1_a9_five_replicas_e2e_harness.py`
  - `docs/spec/jq1_a9_offline_replicas_blueprint.md`
  - `wender/learn/replay.py`
  - `wender/state/schema.py`

## Evidence answers
- E0 (request_index 0): `5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2`
- E1 (request_index 1): `# @module {"id":"tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation","layer":3,"owner":"TESTS","deps":["wa.state.schema"]}`
- E2 (request_index 2): `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`

## Changes
- Created `tests/test_jq2a_m7_j1_n_session_scorecard_determinism.py`:
  - Implemented `@module` header and `@anchor` comments for all public symbols.
  - Defined fallback frozen canonical dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`).
  - Defined proposed frozen scorecard dataclasses (`Scenario`, `WindowEvidence`, `TrialReport`, `Scorecard`) and mutable `FakeClock` fixture.
  - Implemented `expected_failure_if_absent` decorator for probing the unmerged `wender.learn.multiwin_scorecard` owner module.
  - Implemented local deterministic contract reference simulator (`LocalScorecardSimulator`) for offline contract validation (RAM-only numpy arrays, no disk I/O, no network or X server).
  - Implemented test cases for Gates G M7 1 through G M7 5: determinism under same seed/trace, reversed completion order, exclusion of wall-clock time in canonical bytes, cross-target state bleed refusal, heterogeneous target kind coverage, pooled confusion calculation, invalid seal rejection, and crash/timeout handling without false successes.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m7_j1_n_session_scorecard_determinism
..........xxx
----------------------------------------------------------------------
Ran 13 tests in 0.003s

OK (expected failures=3)
```

## Limitations
- Owner implementation module `wender.learn.multiwin_scorecard` is unmerged on `bridge/integration`; owner contract tests fail expectedly with `expectedFailure` until landed.

## ABSENT
- `wender.perceive.session_registry` and `wender.learn.multiwin_scorecard` modules are absent in current `bridge/integration` tree; fallback frozen record structures and dynamic expectedFailure decorator are used to preserve discovery health.
