# Report: jq2a-m7-j3-heterogeneous-tabs-and-godot-replay (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit observed: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Evidence binding string: `PROMPT-ID jq2a-m7-j3-heterogeneous-tabs-and-godot-replay a1 8f576e8086623d69; cloned commit 21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`

## Evidence answers
- E0: `5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2`
- E1: `# @module {"id":"tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation","layer":3,"owner":"TESTS","deps":["wa.state.schema"]}`

## Changes
- Created `tests/test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.py`:
  - Added header line `@module` with layer 3 and owner `TESTS`.
  - Added fallback frozen dataclasses with canonical field orders for shared perception/actuation records and scorecard records.
  - Implemented `FakeClock` with nanosecond precision and advance check.
  - Implemented `FakeTargetAdapter` generating RAM numpy frames without external I/O.
  - Implemented dynamic expected failure decorator probing owner module `wender.learn.multiwin_scorecard`.
  - Implemented unit tests for Gate G M7 3 covering all 5 target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`), negative controls for omitting Godot and corrupting tab identity, deterministic canonical bytes reproducibility, and capsule/screen resource sharing.
- Created outbox deliverables:
  - `.wavemind/bridge/outbox/jules/jq2a-m7-j3-heterogeneous-tabs-and-godot-replay/a1/result.json`
  - `.wavemind/bridge/outbox/jules/jq2a-m7-j3-heterogeneous-tabs-and-godot-replay/a1/report.md`

## Test output observed
```
python3 -m unittest -v tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay

test_canonical_bytes_deterministic_reproducibility (tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.TestHeterogeneousTabsAndGodotReplay.test_canonical_bytes_deterministic_reproducibility)
INV-M7-3: Canonical bytes exclude wall clock timing and match exactly across identical runs. ... expected failure
test_capsule_and_child_screen_shared_actuation_resource (tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.TestHeterogeneousTabsAndGodotReplay.test_capsule_and_child_screen_shared_actuation_resource)
INV-M7-1: Capsule and its child screen share actuation resource when addressing same destination. ... expected failure
test_g_m7_3_heterogeneous_trial_negative_mutant_omit_godot (tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.TestHeterogeneousTabsAndGodotReplay.test_g_m7_3_heterogeneous_trial_negative_mutant_omit_godot)
Negative mutant: omitting godot_window from heterogeneous trial fails Gate G M7 3. ... expected failure
test_g_m7_3_heterogeneous_trial_negative_mutant_overwrite_tab_identity (tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.TestHeterogeneousTabsAndGodotReplay.test_g_m7_3_heterogeneous_trial_negative_mutant_overwrite_tab_identity)
Negative mutant: overwriting tab identity produces validation failure. ... expected failure
test_g_m7_3_heterogeneous_trial_reports_every_target_kind_positive (tests.test_jq2a_m7_j3_heterogeneous_tabs_and_godot_replay.TestHeterogeneousTabsAndGodotReplay.test_g_m7_3_heterogeneous_trial_reports_every_target_kind_positive)
Positive control: trial containing all 5 target kinds reports evidence for every target kind. ... expected failure

----------------------------------------------------------------------
Ran 5 tests in 0.002s

OK (expected failures=5)
```

## Limitations
- Owning implementation task `jq2a-m7-c1-replay-scorecard` (`wender.learn.multiwin_scorecard`) has not landed yet, so all new contract tests correctly report `expected failure`.

## ABSENT
- `wender.learn.multiwin_scorecard` module is currently absent from codebase.
