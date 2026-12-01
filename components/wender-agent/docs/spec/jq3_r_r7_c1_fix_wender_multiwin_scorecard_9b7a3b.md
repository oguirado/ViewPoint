# JQ3 R7 C1 — landed multi-window scorecard fixture repair

## Source binding

Source repository: oguirado/wender-agent, GitHub connector, every source read with explicit ref bridge/integration. Its observed live commit for attempt a2 was 9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7 (the task metadata records 79a78b6a311ec9f5c7e9fd37c12a7fd1f1ece2c5). The multiwin_scorecard.py blob remains a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f, matching the earlier worker snapshot. The worker branch was made from the live resolved commit, not main.

Bound files read at bridge/integration: wender/learn/multiwin_scorecard.py, wender/learn/replay.py, wender/remember/skills.py, tests/test_jq2a_m7_c1_replay_scorecard_implementation.py, tests/test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.py, tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py. Also read wender/perceive/session_registry.py for strict source constructors.

E0 byte-exact SHA-256 for wender/learn/multiwin_scorecard.py:
23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef

E1 verbatim line 1109:
    successful = sum(r.ops.get("admitted") is True and _terminal(r.terminal) in _SUCCESS

## Reproduction and exact repair boundary

- wender/learn/multiwin_scorecard.py:144-168 and 385-460: Scenario has four positional fields: name, targets, events, expected_outcomes. Events must be mappings carrying handle, scene, epoch, frame_seq, uint8 HxWx3 RGB and boolean HxW truth; adapters are keyed by the canonical (kind, canonical_id, generation) triple. The old J2 owner trial used type/target events, no frame truth, and string-keyed inert adapters. A real offline structural adapter and typed events replace this fixture. Production runner remains authoritative.
- wender/learn/multiwin_scorecard.py:285-319, 920-934 and 974-1003: a real scorecard requires a common trial manifest in each ops["_trial"] plus the full trial SHA-256 seal over all canonical rows. J2's seal_valid literals were not positive controls. Its positive owner control now uses genuine full-trial sealing; injected cross-window evidence is re-sealed so rejection is for contamination rather than a missing hash.
- wender/learn/multiwin_scorecard.py:994: Counter identity membership does not create an independent order invariant. Reordering otherwise intact rows and binding the revised row order with a fresh seal is a valid control; an unrecomputed old seal is not.
- wender/learn/multiwin_scorecard.py:1109-1110, 1140-1179: metrics are mappings, not integers. The O catalogue mutation changes And to Or in the successful-action generator, tested through simulated throughput, not through a fake integer bleed metric.
- wender/learn/multiwin_scorecard.py:433-435: the B catalogue mutation increments the exact integer shape subscript from 1 to 2. A shape (H, 0, 3) with matching boolean truth is rejected by the real validation; the mutated width guard admits it.
- wender/perceive/session_registry.py:63-67, 120-148, 160-168, 238-248 and 279-285: generation must be a positive exact integer, a FrameRef must own a matching RGB digest, stream quota must cover byte capacity and ChangeResult claims must be a numpy ndarray. C1/J2 fixture values were repaired without weakening these constructors.
- wender/learn/multiwin_scorecard.py:623-630: a reset exception creates an ERROR fault; it is not silently ignored.

Production files wender/learn/multiwin_scorecard.py, wender/learn/replay.py and wender/remember/skills.py remain untouched. No pending sibling imports or substitute production verification APIs were introduced. J2's historical local integer-metric contract harness remains local only; production-path tests now assert mapping-shaped metrics and authentic evidence.

## Mutation proof design

A complete standalone, RAM-only AST harness is in tests/test_jq3_r_r7_c1_fix_wender_multiwin_scorecard_9b7a3b.py. Catalogue O has ID M-wender-learn-multiwin-scorecard-1, qualified function score_windows, line 1109, exact anchored source text, unique BoolOp. Catalogue B has ID M-wender-learn-multiwin-scorecard-2, qualified function _validate_scenario, line 434, unique structural path body[13].body[17].test.values[5].operand.slice and exact source text "1". Missing or ambiguous anchors are errors, never kills.

Generic operation O exchanges all ten required comparison pairs, BoolOp And/Or, BinOp Add/Sub and Mult/FloorDiv. B exchanges Lt/LtE and Gt/GtE on an exact selected Compare and independently increments an exact-int selected Constant. D disables a raising If or Assert predicate. S swaps two distinct non-starred positional arguments. Synthetic operator controls prove transformation selection. Both catalogue mutations compile only in RAM under a private module registered in sys.modules so dataclass annotations can resolve; sys.modules and dont_write_bytecode are restored in finally. Compilation/import errors, timeouts, failed controls and survivors are separate dispositions and are not counted as semantic kills. No shared test harness or I/O/network/live application is used; numpy frames remain in memory.

64 seeded stdlib random cases are targets in each relevant domain, not measured completions. O seed 0xb150c4 has case 0 kind xvfb_screen, initial generation 3136 and elapsed_ns 15919; it uses one SUCCESS and one expected TIMEOUT row. B seed 0xb40017 has case 0 kind godot_window and shape (1,0,3). Both mutation domains use at most 32 validity-preserving shrink attempts; a candidate minimal B fixture has tag f, generation 1, positive height 1 and width 0. No concurrency API is invented for the pure functions. Any timings in unittest output will be VM timings, not product latency.

## Original-method verification

Before editing, all 24 methods of the C1 class TestMultiwinScorecard and all 12 J2 class test methods were inventoried. C1 has no class-level or inherited failure decorator. J2 has no class-level or inherited failure decorator; individual @expected_failure_if_absent decorators exist on its two score_windows owner methods and both TestMultiwinScorecardOwnerAPIs methods. They are inactive when the landed source is importable. C1 FixtureStream.deliver also repairs the torn-frame helper: a valid FrameRef copy is constructed first, then its digest is deliberately corrupted with object.__setattr__ to simulate a hostile transport. The pristine input frame remains intact; the production constructor is unchanged. The original four-mode method is included by exact ID in the new gate. J2 setUp and other legacy test assertions remain.

Pre-edit file SHA-256:
- C1 tests/test_jq2a_m7_c1_replay_scorecard_implementation.py = 63ac569ede6732187481f48f45d4d1443c633f824bf5f68b5a42c27063c67de4
- J2 tests/test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.py = 4c805e7c095ee2603d64701951fd6c3b8aeeeacbf1f0f9d7a063c79d08ca0bfa

Post-edit file SHA-256:
- C1 = 51eba7b194292043063f1454b9ee3cec24e5bb42b535f1c1c14f92fbbc500fc0
- J2 = b7487d4fa905c15f40ec704030fa10f2b81ace7974d187876ccef909c8682448

Exactly 4 C1 method bodies and 4 J2 method bodies changed. An additional unchanged C1 method is affected by the modified foreign/torn stream helper. The new focused gate pins pre/post SHA-256 digests for the eight edited original methods, validates the complete two legacy-file digests, and uses unittest.TestLoader plus inner TestResult to execute all 9 affected original methods by exact ID, rejecting failures, errors, skips, expected failures and unexpected successes. No surrogate assertion replaces their original methods.

## Observed test output and limitations

Attempt a2 receives an external conductor report: a1's host gate failed its torn-frame expectation because replace(frame, digest=\"0\" * 64) is rejected by FrameRef.__post_init__ at session_registry.py:130-139, yielding component_stream_FrameValidationError rather than torn_frame. The repaired fixture constructs a valid copy and corrupts it only after construction; multiwin_scorecard.py:502-516 should then raise EvidenceError(\"torn_frame\") before actor dispatch. The new focused regression checks the pristine digest, tampered digest, false scorecard and absence of execute calls; its exact-ID runner still executes the original legacy assertions. This is a source-grounded proposed repair, not a measured post-repair host pass. Pre-repair method results were not measurable here: the private GitHub checkout is not mounted in this ChatGPT VM. The exact command python3 -m unittest tests.test_jq3_r_r7_c1_fix_wender_multiwin_scorecard_9b7a3b was attempted from /mnt/data in a2 and returned ModuleNotFoundError: No module named 'tests'; the loader reported Ran 1 test, FAILED (errors=1). This is a VM availability problem before project test execution, NOT a measured failure or pass of the repaired code. Therefore 64-case kill counts, pre-repair outcomes, actual survivor counts, and a green acceptance gate are ABSENT. All 64 counts and shrink bounds remain targets, not measured results. Do not certify this branch as tested.

wender/learn/replay.py:116-122, 150-164, 182-184, 219-227 returns canonical JSON text from skills.admit, increments local versions without Store migration, does not deduplicate checkpoints, does not impose a special unknown-positive-version refusal and treats driver.reset as optional. New verifier requirements must be implemented by the external owner rather than simulated as existing replay behavior. wender/remember/skills.py:23, 54, 170-197, 234 has strict SkillRejected/skill boundaries and no invented enums. No actual replay/skills implementation defect was established in this unavailable VM. The optional owned J4 test path was absent at the bound ref and is not fabricated.

## Pre-edit method inventory (source SHA-256 and pre-repair observation)

All entries below have pre-repair VM outcome UNMEASURED, not a purported PASS or FAIL. Original method-body digests include decorators.

| Original exact unittest method ID | Pre-edit method SHA-256 | Status |
|---|---|---|
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_record_order_frozen_values_and_integer_fake_clock | 49dc74af584d1f09a3a6833d4987886c3a3b1e745cd9cdc0494e504405bfa8a1 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_all_five_kinds_independent_cursors_and_full_gate_vector | 9c17dc07f1d547694c647a2bce1549d08e0ecc57fee33849245fad600bcc87b6 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_same_seed_replay_and_diagnostic_wall_clock_exclusion | c87686800dd183c238513b7c804e45cc507ddb94c33796102cf6d97ed6017764 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_shared_reducer_bleed_cannot_hide_behind_perfect_pooled_counts | c9b7ded88641b70830a1f583576e0fdf451344a239d0530fc9438ae60cdbcea3 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_missing_duplicate_foreign_rows_and_seal_mutants | c0a6b69fa1e67227173a2938eea0e17e867d10baf43611be7f4b283ce1a83e39 | Edited; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_integer_pool_and_isolated_operation_totals_no_scene_renaming | fd45f9a3fae91cb761b8299e5d84b0ed2a074772983a0c108dbcbb7eb2b3ec87 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_missing_denominators_and_no_operation_support_fail | 9c604133409ee2c82e95a927dfbb7e0aa28ff8018afc8e7d1d8c1dabeba6315e | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_frame_identity_torn_pixels_and_false_negative_controls | ad5a2f170352073ed6de4e62f35a94d3e3fc7e6506c9930b8ffe0bd3ffa32d2b | Affected by helper; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_expected_drops_preserved_and_all_drop_support_is_absent | df1d137ac50b5825932372aca1638db474afedd74ccd9c6d450456614a50e9ea | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_expected_faults_unknown_and_local_refusal_are_not_success | f0a74bd02ed4805a13e6a537da1bab389f2e48330c24156a56f1791a141e1447 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_fault_exception_quarantine_and_acknowledged_new_generation_recovery | a2956a8b9bd16e083a69a2c7cce98fa1cb735dc44f7f245fb54a25aa078774da | Edited; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_unsafe_scheduler_telemetry_refuses_before_actor | 16c8ead37152d11beccd343962066acdbb9af9c251ffe2ff6adda553e10283a8 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_eligibility_stalls_and_fair_opportunity_bound_preserved | adfd35afbeeac19151ef6c4b0386ac338d51298e6dd3799ca41f44613b81a6ae | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_prerequisites_absent_or_expected_failure_block_before_any_callback | 0374f791066d4d494098383fa5dfb9efe8d89baaea8bac0ab014578fd19d1838 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_structural_handles_and_invalid_sequences_refuse_before_callbacks | bc3c98d3a88f72a2c3efb62f1dd2319cd6877544b6dfc6dad94257dcee35f181 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_unsettled_change_deadline_and_cross_target_receipts_fail | 5753e9ef6dd192a02156eef0046d6928541c59c7d52e60654f1570ca08dfcb28 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_readonly_borrow_and_mutated_observation_do_not_reach_actor | d63c6de1d065b01694fc03362515d81998ec11ab2656ea0fa841517389755f5b | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_capsule_child_share_resource_and_timeout_fences_destination | 6e9849033e233c29b72e956cf9077d54ac8fccecd291cf122dc75ff30a18d145 | Edited; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_real_godot_executor_and_complete_outbox_with_independent_tab | 69312f44c231ccf0bcab0d51530f30445b5c9be7114178eb7e6aba5ff9af3eb2 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_forbidden_io_raises_and_trial_stays_entirely_in_ram | 6fe434205316bd833ac444aa707d8b029c8451983a4c7beb532a6db9e436e93e | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_callbacks_cannot_rewrite_future_scenario_truth_or_expectations | 919306c86708533e590a4d8e87e25228af2f78ee98f0267c8ddcf62d69f80c1f | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_semantic_timestamp_is_not_erased_by_diagnostic_projection | 191a62bb0bd473c76d050b3239907030b9c6fe63c6e727938a34fc0c3c59ad49 | Unchanged; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_replayed_or_stale_recovery_cannot_clear_a_newer_fence | 33a4cb07efa2f4afc640d139371ba9724d84819a87c84d8964d048db1abbe966 | Edited; not measured |
| tests.test_jq2a_m7_c1_replay_scorecard_implementation.TestMultiwinScorecard.test_charged_ledgers_reject_underreported_global_and_shared_resource_totals | bc1e6e06294502939cf510a7e61930fe568d4dcd0d1e98b27372bd88002f67b3 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestSharedRecordSchemasAndContracts.test_record_schemas_and_field_order | 1751f2ff591a5f3791bd42b2faee6a80a159d31567fe9e844a974c5da491f19b | Edited; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestFakeClockFixture.test_fake_clock_advance_and_refuse_negative | 1a511b0608d19a4ef648863bd4e6e09061a6f5ef7f2bd8fbb75978935f575500 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_positive_control_isolated_reducers_pass_local_contract | 008704e829988cd67bfd840d1366df43ded6dcf722efcbf91daf69ab4efb8e04 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_injected_sibling_frame_bleed_fails_local_contract | 46878777bf4099a6924f2ad8025a72fec53356e62424e79d43cc84301886ce67 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_injected_stale_epoch_bleed_fails_local_contract | dc6b4cb815d08bf8c8e6a1d0f0b721fab97bdac961ee6faf728cd9431311c65f | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_injected_focus_bypass_fails_local_contract | 0146b0fe820939e739feb898170b85d19b385cd60f2c90614e751881f5e5c761 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_injected_foreign_ax_state_fails_local_contract | 9268825ad9ec3113a7d5b2fe4f3c2e5dc5701787b4c2cc0c0f7eae2ac179e0c9 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_negative_mutant_pooled_only_hides_bleed_local_contract | 7dbf8f859b4760a44d24379da3be5a0ac731a05fc5546b3b1a436238219c9d22 | Unchanged; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_gate_g_m7_2_score_windows_positive_control | d674e77c57eba165e075fbcbadd84c1214b0441370fab4cdf5cd89786c74bb64 | Edited; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestGateGM72CrossWindowBleedAndSafetyAudit.test_gate_g_m7_2_score_windows_injected_bleed_fails | eb7d47c2fa968fef6aa8617b256e667c220dd13728c4b097f857862c38d21a92 | Edited; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestMultiwinScorecardOwnerAPIs.test_run_trial_heterogeneous_targets_contract | 81d6fdd2c9eb79645e3ad39d5ebe83aab63d8b0a90031d82ccac1d67b57b5fb0 | Edited; not measured |
| tests.test_jq2a_m7_j2_cross_window_bleed_and_safety_audit.TestMultiwinScorecardOwnerAPIs.test_canonical_bytes_determinism_contract | 0d9955c59661451e13229aead31874dcb2770669b1a7e59586c8144554e57578 | Unchanged; not measured |
