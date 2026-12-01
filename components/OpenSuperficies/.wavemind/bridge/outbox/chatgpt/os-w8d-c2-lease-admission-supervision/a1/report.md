# C2 collection report — os-w8d-c2-lease-admission-supervision / a1

Status: design and executable reference contract prepared for collection. This report does not certify orchestrator acceptance or authorize a runtime launch.

Numeric provenance: source requirements are **[CITED]**; proposed settings and every synthetic fixture are **[TARGET]**. Counts and return codes in the validation record are **[MEASURED: local model/check results]**, not host qualification. Durations copied from runner output are **[VM] diagnostics**, never W8 performance measurements. Identifiers, versions, hashes, command flags and citation line numbers are identifiers rather than measured quantities. No W8 host measurements are claimed.

## Source evidence

Repository: `oguirado/OpenSuperficies`. Requested source ref: `bridge/integration`. The GitHub connector resolved that ref to `c8cb7dc8c0946be08edcb2a419629b6debd33c96` before the required content reads; the same resolved commit was observed after those reads. Each file request specified the ref explicitly. The task card and metadata were read before the required design sources. Complete base64 payloads were decoded locally, and each source payload was checked against the returned Git blob identity. No source content was inferred from the default branch.

All source citations in this report and the design bind to `c8cb7dc8c0946be08edcb2a419629b6debd33c96`. A pack's references to earlier host work are reported evidence from that pack, not an assertion that those implementations were independently read.

The task card and metadata were fetched at explicit `bridge/integration`: `.wavemind/bridge/inbox/chatgpt/os-w8d-c2-lease-admission-supervision/a1/task.md:1-49` and `.wavemind/bridge/inbox/chatgpt/os-w8d-c2-lease-admission-supervision/a1/task.json:1`. They record the earlier dispatch anchor `4036f560630c557906ff8e0dc253e4b8cb4f5fe9`. The attached user instruction requires resolving the live ref and branching from the commit actually observed, so the source binding and branch base use `c8cb7dc8c0946be08edcb2a419629b6debd33c96`. The historical dispatch anchor was not substituted for the resolved source.

The following complete required files were read at explicit `bridge/integration`. The line ranges identify their complete bound contents; the blob identifiers are connector observations.

| Bound file and source range | Observed Git blob |
|---|---|
| `AGENTS.md:1-17` | `b416c92077c17aaa6e4da18daa19d03108071093` |
| `docs/design/W8_WORKER_BANK.md:1-353` | `ed9455235e013f5e7ae8436a5a695d4c3208b2f1` |
| `contracts/worker/os.cu.worker-task.v1.schema.json:1-3841` | `10e420ff6b94a70b85bb24dbf82f0c13816eb364` |
| `docs/design/w8d/README.md:1-25` | `10ff1a3da36f2f1edeb81096252a07ba946b223e` |
| `docs/design/w8d/W8_AMENDMENTS.md:1-27` | `79bd05feeab2d178b52531d7cb16524e16acba11` |
| `docs/design/w8d/synth/S3_FOLDIN.md:1-46` | `ef2bf5f0d20aae153d0bb8c6878d3b9ea398053e` |
| `docs/design/w8d/router.json:1-315` | `d6c1c8fa23f51b25f5ee464677c80d21de932b10` |
| `docs/design/w8d/packs/D2.md:1-60` | `8e2ec667fe69bb82e07a2c50d518537a390094f6` |
| `docs/design/w8d/packs/D3.md:1-54` | `f21b413c49c939b28f23cdf4890699d52d455a25` |
| `docs/design/w8d/packs/D8.md:1-57` | `8b767514f162c8cd4d97d54b99acac422517e709` |
| `docs/design/w8d/research/R3.md:1-155` | `02b404aa1116479eebd6f3c735880dbf6004d912` |
| `docs/design/w8d/research/R4.md:1-246` | `9a0335428100598068948ac91b3c4ec0a80c0738` |
| `docs/design/w8d/math/M1.md:1-39` | `87c17e67b3b9c1cefa106ff3aee14ee335761305` |
| `docs/design/w8d/math/M2.md:1-47` | `acb5d1c0f0860ed9c56a4ad65cf21423fdd7df38` |
| `docs/design/w8d/math/M3.md:1-49` | `5e0569e6c40ffae403edb3b7ee081a15c91b0b87` |
| `docs/design/w8d/math/M4.md:1-43` | `75ea06b28ec388b63bb1b7914d6a37b40ae2edd6` |
| `docs/design/w8d/math/M5.md:1-49` | `69c2956b4344fd79330fa8195844df65b641d6ed` |

Additional read-only validation inputs were fetched at explicit commit `c8cb7dc8c0946be08edcb2a419629b6debd33c96`: `contracts/worker/tests/test_worker_task_schema.py:1-1888`, plus the empty package markers `contracts/__init__.py`, `contracts/worker/__init__.py` and `contracts/worker/tests/__init__.py`. Their original bytes and the bound worker schema were preserved in the local validation subset.

Before the first remote write, the installed GitHub connector's callable metadata was checked for explicit-ref file reads, branch creation from an existing commit, file creation/update on an explicit branch, and PR creation with explicit head/base. The authorized branch `bridge/os-w8d-c2-lease-admission-supervision/a1` was then created from `c8cb7dc8c0946be08edcb2a419629b6debd33c96`. Only per-file contents writes are used; the user-authorized target branch is passed explicitly.

### Precedence and conflicts resolved

- The user-specified `bridge/...` branch and exclusive paths take precedence over the generic external-agent `web/...` branch rule in `AGENTS.md:8`. The broader read/test suggestions in `AGENTS.md:9-10` were treated as repository data; this task's explicit source set and collection command govern this work.
- A4 takes precedence over the router and earlier per-commit image premises: one approved hardened base, verified task checkout in tmpfs, read-only dependency cache, host inference, bounded text-only tar-over-exec extraction, and the stated containment restrictions. The design follows `docs/design/w8d/README.md:7-13`, `docs/design/w8d/W8_AMENDMENTS.md:22-27` and `docs/design/W8_WORKER_BANK.md:56-78`.
- The D8 capsule-wide STOP suggestion is narrowed to a destination-scoped fence so siblings keep their leases (`docs/design/w8d/packs/D8.md:13-15`, `docs/design/w8d/packs/D8.md:51`).
- The D3 return-code/restart suggestions are interpreted through the unchanged W8 outcome contract and its `restart: no` rule, rather than casting the motor enum or restarting uncertain execution (`docs/design/w8d/packs/D3.md:7-9`, `docs/design/w8d/packs/D3.md:32`; `contracts/worker/os.cu.worker-task.v1.schema.json:3773-3775`).
- The unchanged local receipt schema cannot represent rc **[CITED] 6** together with verified cleanup. Unknown execution after proved physical cleanup therefore retains `INDETERMINATE` with a null public receipt and truthful host evidence; no cleanup observation is falsified (`contracts/worker/os.cu.worker-task.v1.schema.json:2087-2144`, `contracts/worker/os.cu.worker-task.v1.schema.json:2317-2340`, `contracts/worker/os.cu.worker-task.v1.schema.json:2976-2991`).

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact decoded bytes of `docs/design/w8d/W8_AMENDMENTS.md` at the observed `bridge/integration` source:

`6e1522cbdb6fc0f765cb0b8ad29f898ec37e8d45a914dee2226386f1ea9c0127`

### E1 — request_index 1

Verbatim first line of `docs/design/w8d/synth/S3_FOLDIN.md:1`, excluding its line terminator:

```text
# S3 FOLD-IN: questions the C1-C3 ChatGPT tasks must settle
```

## Changes

Exactly the following authorized paths belong to this change:

| Path | Purpose |
|---|---|
| `docs/design/w8d/C2_LEASE_ADMISSION.md` | Specifies the shared Go control facade and unchanged public lease projection; destination fencing; atomic admission/launch intent; crash replay; owner-scoped release; CPU, ancestor-memory and startup admission; receipts and independent STOP; one expiry; supervision; finite liability; cache publication; qualified backend/window contracts; and the measured-knee protocol. |
| `contracts/worker/tests/test_w8d_c2_lease.py` | Adds stdlib-only inline good and must-FAIL fixtures with a serializable reference model, fake browser/clock, injected crashes, accounting invariants, and synthetic knee observations. No live daemon, CDP client, provider, VM or frame capture is invoked. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c2-lease-admission-supervision/a1/report.md` | Preserves source binding, exact evidence answers, changes, observed validation including failures/skips, and implementation limitations. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c2-lease-admission-supervision/a1/result.json` | Supplies the exact requested one-line result envelope, identifiers, nonce, source evidence, evidence answers and the complete artifact list, with every `sha256` value null. |

The design's **[MEASURED: document check] 14** C2-tagged S3 subsections each contain a question, decision, named test and bound citations. The citation audit checked **[MEASURED: document check] 197** path/line occurrences against **[MEASURED: document check] 16** source files and found no out-of-range citations. Every named test resolves to one of the **[MEASURED: model inventory] 24** test methods. The imports are exclusively Python standard library modules. No edits to the W8 v3 document, worker schema, original test suite or package markers are included.

Review corrections retained in the final model include full runtime identity preservation during recovery; refusal before mutation for stale/malformed tab STOP; durable identical STOP replay; immutable shared-outer overhead; attempt identity scoped by chain; admission-time reservation of all allowed request liability within the same transaction; immutable per-attempt capability/rate policy; no refund on cancellation or unknown bill; original deadline recovery; authenticated ACK after send; persistent round-robin owner order; and absorbing chain halts.

### Confirmed primary-file writes

Before preparing this report, both primary files were fetched back from the explicit task branch and their complete base64-decoded content matched the local bytes. Returned Git blob identities also matched.

| Path | Confirmed commit | Confirmed blob |
|---|---|
| `docs/design/w8d/C2_LEASE_ADMISSION.md` | `3606be2aa0f6d35d4e80ad84612703e28f691cc0` | `90d949673351fa8444beecd23a4bbf2f31125fc0` |
| `contracts/worker/tests/test_w8d_c2_lease.py` | `dcaa326db10337b873484bd02dd4e493f3a40420` | `99f5a412af8fe80a6e9579069eade796db4cee27` |

The report and result envelope are written next through the same explicit-branch contents API, then read back and compared before opening the single collection PR. Their own commit identities are not self-embedded.

## Test output observed

### Scope and interpretation

Validation ran in a connector-fetched subset containing the unchanged worker schema, the known original worker test file, its package markers, and the new C2 test/design. A complete repository checkout and enumeration of every test file were not performed. The collection command below is therefore an observed local subset run; the orchestrator must run its gate on the complete PR checkout.

The final direct C2 run completed **[MEASURED: model tests] 24 tests**, rc **[MEASURED] 0**. The collection command completed **[MEASURED: subset tests] 102 tests**, rc **[MEASURED] 0**, with **[MEASURED] 1 skip**. The baseline already had that skip: `test_adv03_mirror_matches_canon_when_present`, because `canon WEB_BRIDGE schemas not present on this host`. Its conditional skip is in `contracts/worker/tests/test_worker_task_schema.py:1496-1500`.

The deliberate direct-runner failure returned **[MEASURED] 5** and printed its expected assertion failure. This verifies the new executable's failure mapping. A separate earlier read-only inspection helper returned **[MEASURED] 1** from an out-of-range line-print loop; its error is preserved below. No unexpected product-test failures were observed. Good/must-FAIL fixture rejections caught by unittest assertions are passing negative checks.

### Unchanged baseline — exact captured output

```text
COMMAND: python3 -B contracts/worker/tests/test_worker_task_schema.py
SCOPE: unchanged baseline test plus unchanged bound schema
RAW_RC: 0
STDOUT:

STDERR:
test_admission_by_budget_and_free_ram_floor (__main__.AmendA2Orchestrator.test_admission_by_budget_and_free_ram_floor) ... ok
test_findings_deduplicated_by_repro_hash (__main__.AmendA2Orchestrator.test_findings_deduplicated_by_repro_hash) ... ok
test_must_fail_flooding_worker_is_throttled_and_stuck_flagged (__main__.AmendA2Orchestrator.test_must_fail_flooding_worker_is_throttled_and_stuck_flagged) ... ok
test_speech_acts_are_structured (__main__.AmendA2Orchestrator.test_speech_acts_are_structured) ... ok
test_supervision_restarts_then_gives_up (__main__.AmendA2Orchestrator.test_supervision_restarts_then_gives_up) ... ok
test_guest_network_escape_is_reported_as_containment (__main__.AmendA3Nesting.test_guest_network_escape_is_reported_as_containment) ... ok
test_microvm_nested_in_docker_with_kvm_only (__main__.AmendA3Nesting.test_microvm_nested_in_docker_with_kvm_only) ... ok
test_shared_lease_contract_with_wender_targets (__main__.AmendA3Nesting.test_shared_lease_contract_with_wender_targets) ... ok
test_base_image_record_and_keep_current_plus_rollback (__main__.AmendA4BaseImage.test_base_image_record_and_keep_current_plus_rollback) ... ok
test_must_fail_secret_leaking_recipe_is_refused (__main__.AmendA4BaseImage.test_must_fail_secret_leaking_recipe_is_refused) ... ok
test_recipe_change_without_operator_approval_is_rc7 (__main__.AmendA4BaseImage.test_recipe_change_without_operator_approval_is_rc7) ... ok
test_reproducible_digest_and_change_sensitivity (__main__.AmendA4BaseImage.test_reproducible_digest_and_change_sensitivity) ... ok
test_extract_is_tar_exec_text_only (__main__.AmendA4Security.test_extract_is_tar_exec_text_only) ... ok
test_grant_bindings_commit_cpuset_egress_and_outer_image (__main__.AmendA4Security.test_grant_bindings_commit_cpuset_egress_and_outer_image) ... ok
test_grant_hardening_constants_and_kvm_only_in_microvm_phase (__main__.AmendA4Security.test_grant_hardening_constants_and_kvm_only_in_microvm_phase) ... ok
test_hardening_observation_must_match_grant (__main__.AmendA4Security.test_hardening_observation_must_match_grant) ... ok
test_inference_never_inside_capsule_and_exec_allowlist_is_narrow (__main__.AmendA4Security.test_inference_never_inside_capsule_and_exec_allowlist_is_narrow) ... ok
test_launch_spec_baseline_is_admitted (__main__.AmendA4Security.test_launch_spec_baseline_is_admitted) ... ok
test_measured_probe_failures_must_be_containment (__main__.AmendA4Security.test_measured_probe_failures_must_be_containment) ... ok
test_must_fail_bind_mount_env_file_and_docker_sock_are_refused (__main__.AmendA4Security.test_must_fail_bind_mount_env_file_and_docker_sock_are_refused) ... ok
test_workspace_is_capsule_tmpfs_never_host_path (__main__.AmendA4Security.test_workspace_is_capsule_tmpfs_never_host_path) ... ok
test_zero_orphans_after_task_unless_indeterminate (__main__.AmendA4Security.test_zero_orphans_after_task_unless_indeterminate) ... ok
test_a4_runtime_is_base_image_digest_plus_commit (__main__.AmendFindings.test_a4_runtime_is_base_image_digest_plus_commit) ... ok
test_adv01_schema_found_in_both_layouts_and_markers_documented (__main__.AmendFindings.test_adv01_schema_found_in_both_layouts_and_markers_documented) ... ok
test_adv02_failed_receipt_cannot_hide_storage_or_isolation_breach (__main__.AmendFindings.test_adv02_failed_receipt_cannot_hide_storage_or_isolation_breach) ... ok
test_adv02_nested_git_refused_by_schema_alone (__main__.AmendFindings.test_adv02_nested_git_refused_by_schema_alone) ... ok
test_adv02_observed_capsule_needs_verified_cleanup_unless_rc6 (__main__.AmendFindings.test_adv02_observed_capsule_needs_verified_cleanup_unless_rc6) ... ok
test_adv03_bridge_task_round_trips_and_validates (__main__.AmendFindings.test_adv03_bridge_task_round_trips_and_validates) ... ok
test_adv03_failed_receipt_maps_to_blocked_receipt (__main__.AmendFindings.test_adv03_failed_receipt_maps_to_blocked_receipt) ... ok
test_adv03_mirror_matches_canon_when_present (__main__.AmendFindings.test_adv03_mirror_matches_canon_when_present) ... skipped 'canon WEB_BRIDGE schemas not present on this host'
test_adv03_projection_drift_is_refused (__main__.AmendFindings.test_adv03_projection_drift_is_refused) ... ok
test_adv03_result_cannot_declare_artifact_outside_bridge_surface (__main__.AmendFindings.test_adv03_result_cannot_declare_artifact_outside_bridge_surface) ... ok
test_adv03_unmappable_bridge_tasks_are_refused (__main__.AmendFindings.test_adv03_unmappable_bridge_tasks_are_refused) ... ok
test_adv08_operator_reason_is_split (__main__.AmendFindings.test_adv08_operator_reason_is_split) ... ok
test_jw801_live_encode_of_non_os_surface_is_refused_rc4 (__main__.AmendFindings.test_jw801_live_encode_of_non_os_surface_is_refused_rc4) ... ok
test_authorized_seat_may_narrow_allowlist_or_deny_all (__main__.GoodExamples.test_authorized_seat_may_narrow_allowlist_or_deny_all) ... ok
test_child_exit_one_is_preserved_and_normalized_to_five (__main__.GoodExamples.test_child_exit_one_is_preserved_and_normalized_to_five) ... ok
test_cleanup_and_storage_violations_can_be_reported_as_failure (__main__.GoodExamples.test_cleanup_and_storage_violations_can_be_reported_as_failure) ... ok
test_empty_policy_is_deny_network_and_not_mutated (__main__.GoodExamples.test_empty_policy_is_deny_network_and_not_mutated) ... ok
test_explicit_allowlist_requires_matching_seat_and_observation (__main__.GoodExamples.test_explicit_allowlist_requires_matching_seat_and_observation) ... ok
test_failed_gate_signal_timeout_cancel_oom_keep_raw_status (__main__.GoodExamples.test_failed_gate_signal_timeout_cancel_oom_keep_raw_status) ... ok
test_no_change_result_and_empty_write_surface (__main__.GoodExamples.test_no_change_result_and_empty_write_surface) ... ok
test_patch_and_delete_manifest (__main__.GoodExamples.test_patch_and_delete_manifest) ... ok
test_prelaunch_refusal_has_null_partial_observations (__main__.GoodExamples.test_prelaunch_refusal_has_null_partial_observations) ... ok
test_same_task_unchanged_on_web_headless_ui_and_both_vmms (__main__.GoodExamples.test_same_task_unchanged_on_web_headless_ui_and_both_vmms) ... ok
test_source_sha_line_request_and_available_host_metric (__main__.GoodExamples.test_source_sha_line_request_and_available_host_metric) ... ok
test_unknown_child_and_cleanup_require_indeterminate_receipt (__main__.GoodExamples.test_unknown_child_and_cleanup_require_indeterminate_receipt) ... ok
test_changed_manifest_cannot_claim_base_commit_or_duplicate_path (__main__.MustFailBindings.test_changed_manifest_cannot_claim_base_commit_or_duplicate_path) ... ok
test_duplicate_semantic_paths_and_request_ids (__main__.MustFailBindings.test_duplicate_semantic_paths_and_request_ids) ... ok
test_evidence_and_code_caps_are_separate_and_bounded (__main__.MustFailBindings.test_evidence_and_code_caps_are_separate_and_bounded) ... ok
test_false_gate_normalization_is_refused_but_raw_one_is_not_lost (__main__.MustFailBindings.test_false_gate_normalization_is_refused_but_raw_one_is_not_lost) ... ok
test_future_stale_unordered_expired_and_replayed_receipts (__main__.MustFailBindings.test_future_stale_unordered_expired_and_replayed_receipts) ... ok
test_gate_ttl_and_nested_git_write_paths_are_refused (__main__.MustFailBindings.test_gate_ttl_and_nested_git_write_paths_are_refused) ... ok
test_invalid_lease_interval_and_resource_grant (__main__.MustFailBindings.test_invalid_lease_interval_and_resource_grant) ... ok
test_log_count_digest_and_truncation_must_agree (__main__.MustFailBindings.test_log_count_digest_and_truncation_must_agree) ... ok
test_missing_metrics_over_target_and_wrong_provenance (__main__.MustFailBindings.test_missing_metrics_over_target_and_wrong_provenance) ... ok
test_network_grant_and_observation_cannot_escalate (__main__.MustFailBindings.test_network_grant_and_observation_cannot_escalate) ... ok
test_resource_and_headless_observation_mismatches (__main__.MustFailBindings.test_resource_and_headless_observation_mismatches) ... ok
test_sha_answer_must_match_observed_source_on_success (__main__.MustFailBindings.test_sha_answer_must_match_observed_source_on_success) ... ok
test_source_observation_and_evidence_completeness (__main__.MustFailBindings.test_source_observation_and_evidence_completeness) ... ok
test_stale_digest_identity_repo_and_backend_mutants (__main__.MustFailBindings.test_stale_digest_identity_repo_and_backend_mutants) ... ok
test_failure_cannot_advertise_success_output (__main__.MustFailStructural.test_failure_cannot_advertise_success_output) ... ok
test_network_endpoint_mutants (__main__.MustFailStructural.test_network_endpoint_mutants) ... ok
test_receipt_mutants (__main__.MustFailStructural.test_receipt_mutants) ... ok
test_receipt_required_fields_and_no_extra_success_flag (__main__.MustFailStructural.test_receipt_required_fields_and_no_extra_success_flag) ... ok
test_required_fields_and_unknown_keys_at_each_level (__main__.MustFailStructural.test_required_fields_and_unknown_keys_at_each_level) ... ok
test_seat_is_not_a_portable_task_or_root_receipt (__main__.MustFailStructural.test_seat_is_not_a_portable_task_or_root_receipt) ... ok
test_task_mutants (__main__.MustFailStructural.test_task_mutants) ... ok
test_unknown_cleanup_cannot_be_a_known_failure_or_operator_decision (__main__.MustFailStructural.test_unknown_cleanup_cannot_be_a_known_failure_or_operator_decision) ... ok
test_unsafe_path_mutants (__main__.MustFailStructural.test_unsafe_path_mutants) ... ok
test_bool_integer_const_enum_and_unique_items (__main__.ValidatorBehavior.test_bool_integer_const_enum_and_unique_items) ... ok
test_canonical_binding_is_order_independent_and_content_sensitive (__main__.ValidatorBehavior.test_canonical_binding_is_order_independent_and_content_sensitive) ... ok
test_draft_and_closed_objects (__main__.ValidatorBehavior.test_draft_and_closed_objects) ... ok
test_duplicate_keys_floats_nan_and_non_json_are_refused (__main__.ValidatorBehavior.test_duplicate_keys_floats_nan_and_non_json_are_refused) ... ok
test_if_else_and_ref_siblings_are_enforced (__main__.ValidatorBehavior.test_if_else_and_ref_siblings_are_enforced) ... ok
test_oneof_requires_exactly_one_and_allof_applies_all (__main__.ValidatorBehavior.test_oneof_requires_exactly_one_and_allof_applies_all) ... ok
test_unsupported_keyword_and_reference_are_refused (__main__.ValidatorBehavior.test_unsupported_keyword_and_reference_are_refused) ... ok
test_validator_reads_actual_required_and_minimum (__main__.ValidatorBehavior.test_validator_reads_actual_required_and_minimum) ... ok

----------------------------------------------------------------------
Ran 78 tests in 0.448s

OK (skipped=1)
```

### C2 development and final runs — all observed outputs

#### 01-initial-observed

Command:

```bash
python3 -B /workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

Capture qualification: Initial direct invocation tool output was observed before capture was installed: 21 tests in 0.009s, OK, rc 0. Its complete output was identical to the subsequently captured 02-envelope run; this is a transcription of that earlier observed output.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 21 tests in 0.009s

OK
```

#### 02-envelope

Command:

```bash
python3 -B /workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 21 tests in 0.009s

OK
```

#### 03-qualified-recovery

Command:

```bash
python3 -B /workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_child_controller_qualification_and_closed_relay (__main__.C2LeaseContractTests.test_child_controller_qualification_and_closed_relay) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_parent_owner_cut_does_not_count_descendants_twice (__main__.C2LeaseContractTests.test_parent_owner_cut_does_not_count_descendants_twice) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 23 tests in 0.009s

OK
```

#### 04-lease-receipt-cdp

Command:

```bash
python3 -B /workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_child_controller_qualification_and_closed_relay (__main__.C2LeaseContractTests.test_child_controller_qualification_and_closed_relay) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_headless_readiness_and_startup_replay (__main__.C2LeaseContractTests.test_headless_readiness_and_startup_replay) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_parent_owner_cut_does_not_count_descendants_twice (__main__.C2LeaseContractTests.test_parent_owner_cut_does_not_count_descendants_twice) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 24 tests in 0.013s

OK
```

#### 05-integrated-observed

Command:

```bash
python3 -B contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

Working directory: `/workspace/scratch/7496393919fd/c2-work`.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_child_controller_qualification_and_closed_relay (__main__.C2LeaseContractTests.test_child_controller_qualification_and_closed_relay) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_headless_readiness_and_startup_replay (__main__.C2LeaseContractTests.test_headless_readiness_and_startup_replay) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_parent_owner_cut_does_not_count_descendants_twice (__main__.C2LeaseContractTests.test_parent_owner_cut_does_not_count_descendants_twice) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 24 tests in 0.037s

OK
```

#### 06-final-model

Command:

```bash
python3 -B contracts/worker/tests/test_w8d_c2_lease.py
```

Observed return code: **[MEASURED] 0**.

Working directory: `/workspace/scratch/7496393919fd/c2-work`.

stdout: empty.

stderr:

```text
test_a4_profile_good_and_must_fail_variants (__main__.C2LeaseContractTests.test_a4_profile_good_and_must_fail_variants) ... ok
test_ancestor_governor_avoids_double_count_and_checks_every_limit (__main__.C2LeaseContractTests.test_ancestor_governor_avoids_double_count_and_checks_every_limit) ... ok
test_atomic_admission_crash_replay_and_payload_conflict (__main__.C2LeaseContractTests.test_atomic_admission_crash_replay_and_payload_conflict) ... ok
test_child_controller_qualification_and_closed_relay (__main__.C2LeaseContractTests.test_child_controller_qualification_and_closed_relay) ... ok
test_cost_liability_paid_retry_and_settlement_idempotency (__main__.C2LeaseContractTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok
test_destination_revoke_preserves_siblings_and_stale_actions_fail (__main__.C2LeaseContractTests.test_destination_revoke_preserves_siblings_and_stale_actions_fail) ... ok
test_durable_chain_cap_survives_supervisor_death (__main__.C2LeaseContractTests.test_durable_chain_cap_survives_supervisor_death) ... ok
test_ensure_tab_identity_stop_and_late_harvest (__main__.C2LeaseContractTests.test_ensure_tab_identity_stop_and_late_harvest) ... ok
test_headless_readiness_and_startup_replay (__main__.C2LeaseContractTests.test_headless_readiness_and_startup_replay) ... ok
test_identity_is_canonical_and_not_a_capability (__main__.C2LeaseContractTests.test_identity_is_canonical_and_not_a_capability) ... ok
test_knee_fixture_is_simulation_not_a_host_measurement (__main__.C2LeaseContractTests.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok
test_memory_publication_fenced_and_pins_released_once (__main__.C2LeaseContractTests.test_memory_publication_fenced_and_pins_released_once) ... ok
test_parent_owner_cut_does_not_count_descendants_twice (__main__.C2LeaseContractTests.test_parent_owner_cut_does_not_count_descendants_twice) ... ok
test_pressure_hysteresis_requires_clear_samples (__main__.C2LeaseContractTests.test_pressure_hysteresis_requires_clear_samples) ... ok
test_public_lease_matches_unchanged_schema (__main__.C2LeaseContractTests.test_public_lease_matches_unchanged_schema) ... ok
test_reassignment_keeps_failed_attempt_and_new_epoch (__main__.C2LeaseContractTests.test_reassignment_keeps_failed_attempt_and_new_epoch) ... ok
test_receipt_credits_ack_fairness_and_independent_stop (__main__.C2LeaseContractTests.test_receipt_credits_ack_fairness_and_independent_stop) ... ok
test_release_survives_crash_pid_reuse_and_janitor_reentry (__main__.C2LeaseContractTests.test_release_survives_crash_pid_reuse_and_janitor_reentry) ... ok
test_sent_action_is_not_replayed_and_quarantine_holds_pins (__main__.C2LeaseContractTests.test_sent_action_is_not_replayed_and_quarantine_holds_pins) ... ok
test_shared_outer_ownership_prevents_early_or_double_release (__main__.C2LeaseContractTests.test_shared_outer_ownership_prevents_early_or_double_release) ... ok
test_single_expiry_bounds_collect_stop_ack_and_restart (__main__.C2LeaseContractTests.test_single_expiry_bounds_collect_stop_ack_and_restart) ... ok
test_unknown_execution_clean_observation_has_no_invalid_local_receipt (__main__.C2LeaseContractTests.test_unknown_execution_clean_observation_has_no_invalid_local_receipt) ... ok
test_unknown_launch_holds_and_matching_launch_is_adopted (__main__.C2LeaseContractTests.test_unknown_launch_holds_and_matching_launch_is_adopted) ... ok
test_w8_outcome_adapter_never_casts_motor_enum (__main__.C2LeaseContractTests.test_w8_outcome_adapter_never_casts_motor_enum) ... ok

----------------------------------------------------------------------
Ran 24 tests in 0.036s

OK
```

#### 07-deliberate-runner-failure

Command:

```bash
python3 -B contracts/worker/tests/test_w8d_c2_lease.py --selftest-fail
```

Observed return code: **[MEASURED] 5**.

Working directory: `/workspace/scratch/7496393919fd/c2-work`.

This is the intentionally failing runner check; the expected mapped exit is **[TARGET] 5**.

stdout: empty.

stderr:

```text
runTest (__main__.DeliberateFailure.runTest) ... FAIL

======================================================================
FAIL: runTest (__main__.DeliberateFailure.runTest)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py", line 1654, in runTest
    self.fail("deliberate failure: direct runner must return rc 5")
AssertionError: deliberate failure: direct runner must return rc 5

----------------------------------------------------------------------
Ran 1 test in 0.001s

FAILED (failures=1)
```

#### 08-collection-gate-subset

Command:

```bash
bash -c 'python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/w8d/C2_LEASE_ADMISSION.md'
```

Observed return code: **[MEASURED] 0**.

Working directory: `/workspace/scratch/7496393919fd/c2-work`.

stdout: empty.

stderr:

```text
.....................................................s................................................
----------------------------------------------------------------------
Ran 102 tests in 0.491s

OK (skipped=1)
```

### Independent proposal checks — observed combined output

The cost and knee proposals were exercised in temporary scratch modules before integration. These are prior review observations, not additional repository artifacts. The execution tool exposed combined stdout/stderr for these checks, so the streams are not separately attributed. All **[MEASURED] 4** proposal runs returned rc **[MEASURED] 0**. Their complete captured test output and exact commands follow.

#### Cost proposal A

```bash
python3 -B - <<'PY'
import runpy, pathlib, unittest
ns = runpy.run_path('/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py')
p = pathlib.Path('/workspace/scratch/7496393919fd/c2-cost-proposal.py')
exec(compile(p.read_text(), str(p), 'exec'), ns)
suite = unittest.defaultTestLoader.loadTestsFromTestCase(ns['ProposedCostTests'])
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 5)
PY
```

```text
test_cost_liability_paid_retry_and_settlement_idempotency (<run_path>.ProposedCostTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.001s

OK
```

#### Cost proposal B

```bash
python3 -B - <<'PY'
import runpy, pathlib, unittest
ns = runpy.run_path('/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py')
p = pathlib.Path('/workspace/scratch/7496393919fd/c2-cost-proposal.py')
exec(compile(p.read_text(), str(p), 'exec'), ns)
result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ns['ProposedCostTests']))
raise SystemExit(0 if result.wasSuccessful() else 5)
PY
```

```text
test_cost_liability_paid_retry_and_settlement_idempotency (<run_path>.ProposedCostTests.test_cost_liability_paid_retry_and_settlement_idempotency) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.001s

OK
```

#### Knee proposal A

```bash
python3 -B - <<'PY'
import pathlib,runpy,unittest
ns=runpy.run_path('/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py')
p='/workspace/scratch/7496393919fd/c2-knee-proposal.py'
exec(compile(pathlib.Path(p).read_text(),p,'exec'),ns)
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ns['KneeProbeSnippet']))
raise SystemExit(0 if r.wasSuccessful() else 5)
PY
```

```text
test_knee_fixture_is_simulation_not_a_host_measurement (<run_path>.KneeProbeSnippet.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.010s

OK
```

#### Knee proposal B

```bash
python3 -B - <<'PY'
import pathlib,runpy,unittest
ns=runpy.run_path('/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py')
p='/workspace/scratch/7496393919fd/c2-knee-proposal.py'
exec(compile(pathlib.Path(p).read_text(),p,'exec'),ns)
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ns['KneeProbeSnippet']))
print('proposal_lines',len(pathlib.Path(p).read_text().splitlines()))
raise SystemExit(0 if r.wasSuccessful() else 5)
PY
```

```text
test_knee_fixture_is_simulation_not_a_host_measurement (<run_path>.KneeProbeSnippet.test_knee_fixture_is_simulation_not_a_host_measurement) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.013s

OK
proposal_lines 177
```

### Earlier inspection helper failure — retained

The following read-only inspection command attempted to print through a line beyond the then-current source length. It did not execute a product test, change a file, invoke a runtime or hide a test failure. The tool returned rc **[MEASURED] 1**. The source-text dump is inspection output; the complete failure traceback is retained here.

```bash
python3 - <<'PY'
from pathlib import Path
p=Path('/workspace/scratch/7496393919fd/c2-work/contracts/worker/tests/test_w8d_c2_lease.py')
a=p.read_text().splitlines()
for lo,hi in [(1,80),(628,661),(708,744),(1030,1110)]:
 for n in range(lo,hi+1):print(f'{n}: {a[n-1]}')
PY
```

```text
Traceback (most recent call last):
  File "<stdin>", line 5, in <module>
IndexError: list index out of range
```

An early multi-file inspection also exceeded the tool's display budget; focused reads supplied the relevant sections. This was output truncation, not a failing command. The final citation/source-immutability/import audit returned rc **[MEASURED] 0** with no reported errors.

## Limitations

This is a design plus an executable reference model. The Python transaction model copies state at explicit commit points; it cannot establish the atomicity, durability or recovery behavior of the eventual Go WAL, daemon, cgroup controller, host broker or provider adapter. Those integrations still require independent crash/fault testing. It does not implement cryptographic authentication, deploy a lessor, enforce a real cgroup, open a browser, consume a provider seat, start a VM, build an image or capture a frame.

The governor, startup, receipt and cost fixtures cover the specified arithmetic and identity decisions, but do not prove a real host's complete ancestor topology, delegated child control, memory attribution, telemetry delay, pressure thresholds or wall-clock teardown bound. The fixed-outer scheme is a design choice; production qualification must prove its overhead and per-child limits before enabling multiple inner guests. No performance or rootless-delegation inference is made from this VM.

The knee helper checks synthetic observations only. It distinguishes a repeated low-gain candidate, a safety cap, continued growth and insufficient evidence, preserves failed/duplicate paid work, and refuses drift in mixture/pins/topology. It does not provide the required actual measured task mixture or a certified operating point. The model's `certified` output remains false.

The fake window adapter defines the proposed identity and fencing surface; actual native WP1-06 parity remains absent in the bound evidence (`docs/design/W8_WORKER_BANK.md:237`). A proposed existing Firecracker/vsock profile is conditional on approved pins and A4-compliant channel qualification. No new VMM or fallback privilege is introduced (`contracts/worker/os.cu.worker-task.v1.schema.json:581-602`; `docs/design/W8_WORKER_BANK.md:233-237`).

Provider rate/context/cancellation capabilities must be proved by each host adapter. The bound research is not treated as current pricing or a verified service guarantee (`docs/design/w8d/research/R4.md:119-136`, `docs/design/w8d/research/R4.md:148-176`, `docs/design/w8d/research/R4.md:224-246`). Unknown accepted requests retain liability; capsule cleanup is not evidence of a refund.

The canonical bridge schemas were unavailable locally, producing the preserved baseline skip. The complete repository test inventory, broader host gates and orchestrator acceptance were not established. A PR is collection, not acceptance, merge authorization or permission to launch.

## ABSENT

- Actual measured W8 task-mixture manifest, repeated host probe receipts, concurrency knee, topology operating point, throughput and tail results.
- Approved concrete base/cache/VMM/kernel/rootfs/exec/relay pins and a measured A4-compatible rootless or dedicated-user backend qualification.
- Actual delegated child-cgroup enforcement, parent ownership attribution, complete ancestor snapshots, host reserves, interactive-core discovery and teardown/orphan evidence.
- Implemented Go admission/WAL integration, crash-durable authentication recovery, physical cleanup proof adapter and authenticated C3 receipt consumer.
- Native `ensure_tab`/WP1-06 parity evidence and qualified closed status/control/UI relay transport.
- Per-seat finite capability/rate/context records, verified cancellation tails, provider request reconciliation and bill settlement evidence.
- Local canonical WEB_BRIDGE schema files, complete-repository gate results and any orchestrator acceptance decision.

The evidence answers and requested source files are present; the absent items above are implementation/qualification evidence, not fabricated measurements.
