# Report: jq3-r-r4-g1-wender-pct-interleaving-explorer (attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration` (observed head commit `5a2644e752ebf5551705ab8205bef4f6eecd2a11`; task dispatch source snapshot commit `100cd3f50e06370a407cba2ff2974eef345af7ce`)
- Prompt binding: `PROMPT-ID jq3-r-r4-g1-wender-pct-interleaving-explorer a1 cf7a964ffa9bcca5`
- Files read at ref `bridge/integration` via GitHub MCP (`get_file_contents` and `get_commit`):
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r4-g1-wender-pct-interleaving-explorer/a1/task.md` (git blob SHA `79fb719e6d22b6b64db81a8a3680c89b83389896`)
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r4-g1-wender-pct-interleaving-explorer/a1/task.json` (git blob SHA `e720a2a2d3ac8a590983848fffa88296562e8ea6`)
  - `wender/act/target_lock_registry.py` (git blob SHA `dade166ba1440d57f99fc0ceaf98fd6cf112eda6`, SHA-256 `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`)
  - `wender/perceive/parallel_perceive.py` (git blob SHA `e9ae3893e1b6bb6c9a8b69f69fcbcfbdca48d779`, SHA-256 `181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6`)
  - `wender/perceive/session_registry.py` (git blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`)
  - `tests/test_jq2a_m2_c1_target_locks_implementation.py` (git blob SHA `15fae893222a49a46e474a5edbc687b2080328fa`)
  - `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` (git blob SHA `138db8d9f6346441daba2b63b192acd92feb7ed8`)

## Evidence answers
- **E0 (`request_index: 0`)**: `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`
- **E1 (`request_index: 1`)**: `    if type(value) is not int or value < 0:`

## Changes
- `wender/learn/interleaving_explorer.py`: Implemented the deterministic priority-concurrency (PCT) and Kahn dependency explorer with:
  - Strict step and DAG validation (`validate_step_dag`) rejecting duplicate step IDs (`DuplicateStepError`), missing predecessors (`MissingPredecessorError`), and dependency cycles (`CyclicDependencyError`).
  - Lazy dependency guard (`require_merged_dependency`) raising `PendingDependencyAbsentError` (`AUSENTE`) when an unmerged sibling module or symbol is requested.
  - Canonical priority-ordered Kahn schedule computation (`kahn_topological_schedule`), bounded topological schedule enumeration (`enumerate_kahn_schedules`, bounded to at most 32 schedules), and deterministic seeded PCT schedule generation (`pct_schedule`, `explore_pct_schedules`).
  - Controlled yield coordinator (`ControlledYieldBarrier`) and replay engine (`replay_schedule`) supporting both inline deterministic replay and multi-threaded replay (`<= 4` threads, `threading.Barrier`, per-step `threading.Event` release, `2.0s` bounded joins, and leaked-thread verification).
  - Inline collaborators (`InlineSessionRegistryCollaborator`, `DeterministicVisionAdapter`, `ControlledOrderRunner`, `build_valid_observation`, `explore_target_lock_interleavings`, `explore_perceive_many_interleavings`) exercising real `TargetLockRegistry`, `SessionRegistry`, and `perceive_many` APIs.
- `tests/test_jq3_r_r4_g1_wender_pct_interleaving_explorer.py`: Added the test suite including:
  - Embedded in-memory AST mutation prove harness supporting operators `O` (Compare, BoolOp, BinOp), `B` (Compare boundary toggle vs exact int Constant increment), `D` (raising If test -> False, Assert test -> True), and `S` (Call first two non-starred positional args swap), with isolated dispositions (`KILLED`, `SURVIVED`, `EQUIVALENT`, `FAILED_CONTROL`, `MISSING_ANCHOR`, `AMBIGUOUS_ANCHOR`, `COMPILE_IMPORT_ERROR`, `TIMEOUT`, `RUNTIME_ERROR`) and full `sys.modules` restoration.
  - Semantic kills for catalogue obligations `M-wender-act-target-lock-registry-1` (`wender/act/target_lock_registry.py:71`, `_integer`, `value is less than 0`, `ops element 0`) and `M-wender-act-target-lock-registry-2` (`wender/act/target_lock_registry.py:163`, `TargetLockRegistry.acquire`, `24`, `body element 9.body element 2.body element 0.value.args element 0`).
  - Seeded stdlib random property loops (64 valid cases per domain across 4 domains) with bounded validity-preserving shrinking (`<= 32` shrink attempts).
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r4-g1-wender-pct-interleaving-explorer/a1/result.json`: Recorded single-line JSON result payload.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r4-g1-wender-pct-interleaving-explorer/a1/report.md`: Recorded this builder report.

## Test output observed
Executed in VM against `bridge/integration` bound modules:
```text
$ python3 -m unittest -v tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer
test_ast_prove_harness_operators_o_b_d_s_and_separate_dispositions (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestCatalogueMutationsAndAstProveHarness.test_ast_prove_harness_operators_o_b_d_s_and_separate_dispositions)
Verify O (Compare/BoolOp/BinOp), B (Compare/Constant), D (If/Assert), S (Call), and all dispositions. ... ok
test_kill_catalogue_m1_target_lock_registry_integer_zero_boundary (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestCatalogueMutationsAndAstProveHarness.test_kill_catalogue_m1_target_lock_registry_integer_zero_boundary)
Kill M-wender-act-target-lock-registry-1 (B at target_lock_registry.py:71, _integer). ... ok
test_kill_catalogue_m2_target_lock_registry_acquire_retry_nonce_length (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestCatalogueMutationsAndAstProveHarness.test_kill_catalogue_m2_target_lock_registry_acquire_retry_nonce_length)
Kill M-wender-act-target-lock-registry-2 (B at target_lock_registry.py:163, Constant 24). ... ok
test_kahn_and_pct_schedule_enumeration_and_multithreaded_replay (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestExplorerValidationAndSchedules.test_kahn_and_pct_schedule_enumeration_and_multithreaded_replay) ... ok
test_lazy_import_guard_blocks_on_absent_sibling (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestExplorerValidationAndSchedules.test_lazy_import_guard_blocks_on_absent_sibling) ... ok
test_validate_dag_rejects_duplicate_missing_and_cycles (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestExplorerValidationAndSchedules.test_validate_dag_rejects_duplicate_missing_and_cycles) ... ok
test_domain_1_64_valid_kahn_dag_schedules_and_replay (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestSeededRandomPropertyLoopsAndShrinker.test_domain_1_64_valid_kahn_dag_schedules_and_replay) ... ok
test_domain_2_64_valid_pct_schedules_determinism (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestSeededRandomPropertyLoopsAndShrinker.test_domain_2_64_valid_pct_schedules_determinism) ... ok
test_domain_3_64_valid_target_lock_lifecycle_cases (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestSeededRandomPropertyLoopsAndShrinker.test_domain_3_64_valid_target_lock_lifecycle_cases) ... ok
test_domain_4_64_valid_perceive_many_batches (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestSeededRandomPropertyLoopsAndShrinker.test_domain_4_64_valid_perceive_many_batches) ... ok
test_validity_preserving_shrinker_reports_minimal_fixture_and_budget_exhaustion (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestSeededRandomPropertyLoopsAndShrinker.test_validity_preserving_shrinker_reports_minimal_fixture_and_budget_exhaustion) ... ok
test_explorer_target_lock_interleavings_single_winner_per_schedule (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestTargetLockAndPerceiveManyCollaborators.test_explorer_target_lock_interleavings_single_winner_per_schedule) ... ok
test_perceive_many_strict_fixtures_validation_and_runner_error_receipts (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestTargetLockAndPerceiveManyCollaborators.test_perceive_many_strict_fixtures_validation_and_runner_error_receipts) ... ok
test_target_lock_registry_real_session_registry_and_quarantine_semantics (tests.test_jq3_r_r4_g1_wender_pct_interleaving_explorer.TestTargetLockAndPerceiveManyCollaborators.test_target_lock_registry_real_session_registry_and_quarantine_semantics) ... ok

----------------------------------------------------------------------
Ran 14 tests in 0.882s (VM)

OK
```

## Limitations
- Timings (`0.882s` / `1.008s`) are measured in the sandbox VM (`VM`).
- As specified in Dependency wave 1, only merged source APIs (`wender.act.target_lock_registry`, `wender.perceive.parallel_perceive`, `wender.perceive.session_registry`) and inline structural collaborators are used; any unmerged sibling deliverables remain gated behind `require_merged_dependency` (`AUSENTE`).

## ABSENT
- None. All bound source files, evidence values E0 and E1, and acceptance gate verifications were established directly from ref `bridge/integration`.
