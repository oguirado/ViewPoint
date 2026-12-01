# Report: jq3-r-r5-g1-multiwin-perception-audit (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed head commit `5a2644e752ebf5551705ab8205bef4f6eecd2a11`, task card base commit `083d9d81468d1a281463c00ddb13b05af330cb2f`, identical bound file blobs at both commits) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r5-g1-multiwin-perception-audit/a1/task.md` (blob SHA `ed8b463982599b009d58d3245b9ebe62ba5bc376`)
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r5-g1-multiwin-perception-audit/a1/task.json` (blob SHA `7448dcdbbd9a72fb3eb5541349ad1677890c7ccf`)
- `wender/perceive/parallel_perceive.py` (blob SHA `e9ae3893e1b6bb6c9a8b69f69fcbcfbdca48d779`, 11255 bytes, SHA-256 `181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6`)
- `wender/perceive/vision_adapter.py` (blob SHA `b9f72e0446b1289c722fe0df96d7f540a4c9266d`, 12037 bytes)
- `wender/perceive/session_registry.py` (blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`, 23858 bytes)
- `wender/perceive/vision_bridge.py` (blob SHA `1d36f75e0e11d823b41613f857c78cab9e305b61`, 2491 bytes)
- `wender/state/schema.py` (blob SHA `84830402adfdd072fd2c5cf7209b0c9fd439ee61` commit patch)
- `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` (blob SHA `e73d7c3479aba3192ff11093d30809e2fa2621df`)
- `tests/test_vision_adapter.py` (blob SHA `1a31059c21265d77ca615d82450d5ccbf3ae77d7`)

PROMPT-ID: `PROMPT-ID jq3-r-r5-g1-multiwin-perception-audit a1 f46b79f8ce93b0ae`

Conflict note: `task.md` / `task.json` record `observed_source_commit` as `083d9d81468d1a281463c00ddb13b05af330cb2f` (the commit immediately prior to dispatch), while ref `bridge/integration` at read time pointed to `5a2644e752ebf5551705ab8205bef4f6eecd2a11` (subsequent bridge dispatches); all bound source files (`wender/perceive/parallel_perceive.py` and `wender/perceive/vision_adapter.py`) are byte-identical at both commits.

## Evidence answers
- **E0 (`request_index: 0`)**: `181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6`
- **E1 (`request_index: 1`)**: `    if (not isinstance(digest, str) or len(digest) != 64`

## Changes
- `wender/perceive/multiwin_perception_audit.py`:
  - Added module `wa.perceive.multiwin_perception_audit` (layer 2, owner `PERCEIVE`, deps `["wa.perceive.parallel_perceive", "wa.perceive.session_registry", "wa.perceive.vision_adapter", "wa.state.schema"]`, book `HB-WA-s1-perceive`) with unique `@anchor` tags.
  - Implemented `canonical_window_identity(handle)` enforcing canonical `_TARGET_KINDS`, stripped non-empty `canonical_id` without NUL bytes, and exact positive integer `generation >= 1`.
  - Implemented `verify_immutable_digest(frame, *, require_readonly_array=False)` verifying positive integer dimensions, C-contiguous `uint8` `RGB[H,W,3]` ownership (`rgb.flags.writeable is False` on perceived outputs), and 64-hex SHA-256 content digests in RAM.
  - Implemented `audit_multiwin_perception`, `perceive_and_audit`, `MultiWindowPerceptionAuditor`, `BatchAuditReport`, `TargetAuditDiagnostic`, and `EvidenceIssue` returning deterministic per-target diagnostics across `stale`, `foreign`, `missing`, and `disagreeing` categories without floating-point values.
  - Enforced strict isolation: sibling target success never corroborates a failed, stale, foreign, or missing target, and structural validity alone (raw `Observation` or `PerceptionResult` lacking verified `_perception` metadata, read-only `rgb` ownership, matching adapter `screen_identity`/`changed_regions`/`fuse_regions`, or `SessionRegistry` provenance when supplied) is never treated as authenticity.
  - Implemented `require_collaborator(module_name, symbol_name=None)` blocking with `AuditConfigError` (`AUSENTE`) when an unmerged sibling deliverable or symbol is absent rather than fabricating its API.
- `tests/test_jq3_r_r5_g1_multiwin_perception_audit.py`:
  - Embedded a complete self-contained in-memory AST prove harness (`MutationSpec`, `MutationProofResult`, `prove_mutation`) supporting `O` (Compare, BoolOp, BinOp), `B` (Compare `Lt<->LtE`/`Gt<->GtE` and separately exact integer `Constant + 1`, never substituting a constant increment for a comparison selector), `D` (raising `If -> False`, `Assert -> True`), and `S` (swapping first two distinct non-starred positional `Call` arguments), preserving `sys.modules` and private-module dataclass registration without writing mutated code or bytecode to disk, and keeping `KILLED`, `SURVIVED`, `EQUIVALENT`, `FAILED_CONTROL`, `MISSING_ANCHOR`, `AMBIGUOUS_ANCHOR`, `COMPILE_IMPORT_ERROR`, and `TIMEOUT` dispositions separate.
  - Killed both catalogue mutation obligations (`M-wender-perceive-parallel-perceive-1` at `wender/perceive/parallel_perceive.py:140` and `M-wender-perceive-parallel-perceive-2` at `wender/perceive/parallel_perceive.py:110`) as well as mutations on `multiwin_perception_audit.py` and `parallel_perceive.py`, and proved equivalence for symmetric pixel difference `zip(prev_data[start:end], cur_data[start:end])` at `wender/perceive/vision_adapter.py:122`.
  - Added 3 seeded stdlib random property domains (64 valid cases each, `<= 32` validity-preserving shrink attempts) and a shrinker verification test reporting `seed`, `case`, and `minimal_fixture`.
  - Added 32 replayable concurrent schedules using at most 4 worker threads, `threading.Barrier`, `threading.Event`, and 2-second bounded joins verifying zero leaked threads.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r5-g1-multiwin-perception-audit/a1/result.json`: Single-line task result record.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r5-g1-multiwin-perception-audit/a1/report.md`: Task report.

## Test output observed
Acceptance gate command (`python3 -m unittest tests.test_jq3_r_r5_g1_multiwin_perception_audit`):
```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq3_r_r5_g1_multiwin_perception_audit
...................
----------------------------------------------------------------------
Ran 19 tests in 2.317s [VM]

OK
```
Verbose run (`python3 -m unittest -v tests.test_jq3_r_r5_g1_multiwin_perception_audit`):
```
test_ast_operator_mapping_tables_complete (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestAstProveHarnessAndCatalogueObligations.test_ast_operator_mapping_tables_complete)
Verify all O, B, D, and S AST transformations directly in memory. ... ok
test_ast_prove_operators_o_b_d_s_and_separate_dispositions (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestAstProveHarnessAndCatalogueObligations.test_ast_prove_operators_o_b_d_s_and_separate_dispositions)
Verify O, B (Compare & Constant), D (If & Assert), S, and all non-kill dispositions. ... ok
test_catalogue_m_wender_perceive_parallel_perceive_1_killed (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestAstProveHarnessAndCatalogueObligations.test_catalogue_m_wender_perceive_parallel_perceive_1_killed)
Kill M-wender-perceive-parallel-perceive-1 (O on BoolOp at parallel_perceive.py:140 in _prepare). ... ok
test_catalogue_m_wender_perceive_parallel_perceive_2_killed (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestAstProveHarnessAndCatalogueObligations.test_catalogue_m_wender_perceive_parallel_perceive_2_killed)
Kill M-wender-perceive-parallel-perceive-2 (O on Compare at parallel_perceive.py:110 in _prepare). ... ok
test_multiwin_auditor_mutations_killed (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestAstProveHarnessAndCatalogueObligations.test_multiwin_auditor_mutations_killed)
Kill AST mutations on wender/perceive/multiwin_perception_audit.py. ... ok
test_32_replayable_concurrent_multiwindow_schedules_no_leaked_threads (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestBoundedConcurrencySchedules.test_32_replayable_concurrent_multiwindow_schedules_no_leaked_threads)
Run 32 deterministic schedules across 4 worker threads with barriers and controlled Events. ... ok
test_authentic_multiwindow_batch_and_reverse_delivery (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_authentic_multiwindow_batch_and_reverse_delivery)
Multi-window batch with distinct DPRs, epochs, and changed regions audits as AUTHENTIC. ... ok
test_corrected_parallel_perceive_controls_with_strict_constructors (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_corrected_parallel_perceive_controls_with_strict_constructors)
Exercise RAM copy ownership before runner.map and typed partial error receipts without weakening constructors. ... ok
test_disagreeing_evidence_dpr_digest_and_fusion_misalignment (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_disagreeing_evidence_dpr_digest_and_fusion_misalignment)
Detect DPR disagreement, forged fusion hits, and frame content SHA-256 digest mismatch. ... ok
test_foreign_evidence_diagnostics_across_handles_nodes_and_temporal_bleed (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_foreign_evidence_diagnostics_across_handles_nodes_and_temporal_bleed)
Detect foreign handle swap, foreign AX node bleed, foreign perception handle, and temporal bleed. ... ok
test_lazy_collaborator_blocks_on_absence (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_lazy_collaborator_blocks_on_absence)
Unmerged future sibling modules block on lazy import rather than fabricating APIs. ... ok
test_no_disk_io_during_perceive_and_audit (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_no_disk_io_during_perceive_and_audit)
Verify frames remain strictly in RAM and open() is never invoked. ... ok
test_sibling_success_never_corroborates_failed_or_unverified_target (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_sibling_success_never_corroborates_failed_or_unverified_target)
A valid sibling window never corroborates a failed, missing, or unperceived sibling. ... ok
test_stale_evidence_diagnostics_across_generation_epoch_and_sequence (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_stale_evidence_diagnostics_across_generation_epoch_and_sequence)
Detect stale handle generation, tombstoned handle, stale epoch, and regressed sequence. ... ok
test_structural_validity_is_never_treated_as_authenticity (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestMultiWindowPerceptionAuditor.test_structural_validity_is_never_treated_as_authenticity)
Structurally valid Observation and PerceptionResult without _perception or readonly rgb are rejected. ... ok
test_domain_1_parallel_perceive_64_valid_cases (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestSeededPropertyLoopsAndShrinking.test_domain_1_parallel_perceive_64_valid_cases)
64 seeded multi-window batches verify order preservation, isolation, and RAM immutability. ... ok
test_domain_2_vision_adapter_fusion_64_valid_cases (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestSeededPropertyLoopsAndShrinking.test_domain_2_vision_adapter_fusion_64_valid_cases)
64 seeded cases for FakeVisionEngine and target-bound fuse_regions DPR/IoU invariants. ... ok
test_domain_3_multiwin_auditor_fault_classification_64_valid_cases (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestSeededPropertyLoopsAndShrinking.test_domain_3_multiwin_auditor_fault_classification_64_valid_cases)
64 seeded fault-injection cases verify deterministic per-target diagnostics. ... ok
test_validity_preserving_shrinker_reports_seed_case_and_minimal_fixture (tests.test_jq3_r_r5_g1_multiwin_perception_audit.TestSeededPropertyLoopsAndShrinking.test_validity_preserving_shrinker_reports_seed_case_and_minimal_fixture)
Verify shrinker preserves validity, respects <=32 shrink budget, and reports minimal fixture. ... ok

----------------------------------------------------------------------
Ran 19 tests in 2.297s [VM]

OK
```

## Limitations
- All timings and iteration counts reported above are `[VM]` measurements inside the sandbox VM, not `[MEASURED]` host hardware timings.
- Existing `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` (outside our allowed `write_paths`) contains two pre-existing fixtures written before `session_registry.py` enforced `dpr_ppm >= 1` and matching SHA-256 digests in `Observation.__post_init__` / `FrameRef.__post_init__`; we reproduced and corrected those exact fixture scenarios inside `tests/test_jq3_r_r5_g1_multiwin_perception_audit.py` using structural envelopes without weakening `session_registry` constructors.

## ABSENT
- Unmerged future sibling deliverables outside merged wave-1 `PERCEIVE` / `STATE` modules remain `AUSENTE` in this snapshot (`require_collaborator` blocks on absence rather than fabricating APIs).
