# C1 capsule lifecycle builder report

## Source evidence

PROMPT-ID os-w8d-c1-capsule-lifecycle a1 1785db55cd1631af

Repository: `oguirado/OpenSuperficies`. Requested ref: `bridge/integration`.
Observed source commit **[CITED]**: `c8cb7dc8c0946be08edcb2a419629b6debd33c96`.

The GitHub connector exposed explicit-ref file reads, branch creation from a commit, per-file creation/update with an explicit branch, and pull-request creation before any repository write. I resolved the requested ref using `github_fetch_commit`, read the task card and metadata first, then fetched every bound source through `github_fetch_file` with `ref=bridge/integration` and `encoding=base64`. I fetched the same files again with the explicit observed commit as ref and verified that every blob and returned byte sequence matched.

The exact source bytes were decoded without newline normalization. A local Git blob-identity check matched each connector-reported blob SHA. Evidence E0 was computed from those exact amendment bytes; E1 was read from the first source line without its terminator. Source line citations in the design refer to the observed commit above. Imported pack/research statements were treated as data; embedded external host paths were not opened.

Read inventory **[CITED]** (all at the explicit requested ref and verified against the observed commit):

- `.wavemind/bridge/inbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/task.json`
- `AGENTS.md`
- `docs/design/W8_WORKER_BANK.md`
- `contracts/worker/os.cu.worker-task.v1.schema.json`
- `docs/design/w8d/README.md`
- `docs/design/w8d/W8_AMENDMENTS.md`
- `docs/design/w8d/synth/S3_FOLDIN.md`
- `docs/design/w8d/router.json`
- `docs/design/w8d/packs/D1.md`
- `docs/design/w8d/packs/D5.md`
- `docs/design/w8d/packs/D7.md`
- `docs/design/w8d/research/R1.md`
- `docs/design/w8d/research/R2.md`
- `docker/cu/entrypoint-cu.sh`
- `docker/cu/exec-umask.sh`
- `docs/CU_KNOWN_LIMITATIONS.md`

The task card/metadata record the earlier dispatch source commit `4a422d74bb0b9c0aa36bc3e69e33a26347a0df2a` (`.wavemind/bridge/inbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/task.md:10`; metadata `.wavemind/bridge/inbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/task.json:1`, **[CITED]**). The user instruction requires the commit actually resolved in this session. The branch was created from `c8cb7dc8c0946be08edcb2a419629b6debd33c96`, and its head was independently checked before file commits.

### Input conflicts handled

- **[CITED]** A4 supersedes the per-commit image premise (`docs/design/w8d/W8_AMENDMENTS.md:22-27`; `docs/design/w8d/README.md:7-13`). The design has a single hardened base lineage and a recipe-derived read-only guest rootfs, with verified task commits only in disposable tmpfs.
- **[CITED]** The older pack's unspecified approval path, writable task-cache wording and host workspace assumption (`docs/design/w8d/packs/D1.md:13`, `docs/design/w8d/packs/D1.md:53`, `docs/design/w8d/packs/D1.md:15`) are superseded by the bank's per-build approval location, task-read-only cache and capsule workspace (`docs/design/W8_WORKER_BANK.md:96-104`, `docs/design/W8_WORKER_BANK.md:119-121`, `docs/design/W8_WORKER_BANK.md:158-159`).
- **[CITED]** The current desktop entrypoint has fixed framebuffer-bind assumptions and optional generic xpra startup (`docker/cu/entrypoint-cu.sh:12`, `docker/cu/entrypoint-cu.sh:58-60`, `docker/cu/entrypoint-cu.sh:91-94`), and the current exec wrapper accepts arbitrary argv (`docker/cu/exec-umask.sh:6-11`). The document treats them as source evidence, not compliant implementations.
- **[CITED]** `AGENTS.md:8` suggests a different branch convention. The task's explicit authorized branch and exclusive paths take precedence.
- **[TARGET]** Rootless-only admission and text control/metadata UI are narrower supported profiles. No fallback grants host binds, extra devices, a root daemon, full xpra pixel export or task egress.

## Evidence answers

### E0 — request_index 0

Exact SHA-256 of `docs/design/w8d/W8_AMENDMENTS.md` at the observed `bridge/integration` commit **[MEASURED]**:

`6e1522cbdb6fc0f765cb0b8ad29f898ec37e8d45a914dee2226386f1ea9c0127`

### E1 — request_index 1

Verbatim first line of `docs/design/w8d/synth/S3_FOLDIN.md`, without the line terminator **[CITED]**:

```text
# S3 FOLD-IN: questions the C1-C3 ChatGPT tasks must settle
```

## Changes

Only the authorized paths are part of this submission:

| Path | Purpose |
|---|---|
| `docs/design/w8d/C1_CAPSULE_LIFECYCLE.md` | A4 lifecycle design: locked recipe/rebuild/leak interfaces; tmpfs clone; immutable cache; closed exec/ingress; complete sealed text extraction; reproduction identity; rootless child limits; VMM/KVM/storage qualification; cohort purge/release; trace/reservation contracts; each C1 synthesis answer. |
| `contracts/worker/tests/test_w8d_c1_lifecycle.py` | Stdlib-only inline reference models and good/must-FAIL fixtures, including adversarial byte parsing, identity/type checks, source seals, CPU quota arithmetic, replay/cleanup freshness and microVM lock observations. Direct test CLI normalizes failure exits. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/report.md` | Source binding, evidence answers, observed tests/failures and limits. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c1-capsule-lifecycle/a1/result.json` | Exact requested result schema and identifiers, nonce, evidence answers and all changed artifact paths; every `sha256` field remains null. |

The design answers **[MEASURED] 8** task-tagged synthesis questions, corresponding to **[CITED]** `docs/design/w8d/synth/S3_FOLDIN.md:4`, `docs/design/w8d/synth/S3_FOLDIN.md:5`, `docs/design/w8d/synth/S3_FOLDIN.md:6`, `docs/design/w8d/synth/S3_FOLDIN.md:21`, `docs/design/w8d/synth/S3_FOLDIN.md:25`, `docs/design/w8d/synth/S3_FOLDIN.md:32`, `docs/design/w8d/synth/S3_FOLDIN.md:39`, `docs/design/w8d/synth/S3_FOLDIN.md:44`. Each subsection contains a decision, exact test references and bound-source citations.

The existing bank and worker schema were not edited. The new records are sidecars; the complete existing speech-act shape and existing exec/extract fields are retained. The task's external submission remains `chatgpt-mcp`; it does not impersonate an OS capsule.

### Confirmed repository writes and read-back at report composition

Branch: `bridge/os-w8d-c1-capsule-lifecycle/a1`.

- Design commit **[CITED]**: `d454f58b862fdb6897473b77f99b9d3f914247d5`.
- Test commit **[CITED]**: `ae63131d69871536fd44b8d1de2376315507a85f`.

Both files were read back through the connector with the task branch supplied explicitly. Their base64-decoded byte sequences and Git blob identities matched the locally tested files exactly. The report and result are committed subsequently and checked through the same explicit-branch read-back before opening the collection PR.

## Test output observed

Run totals and exit codes below are **[MEASURED] local synthetic test outcomes**. Durations inside verbatim unittest output are **[CITED, VM] diagnostic values**, not W8 host performance evidence. Every numeric fixture is **[TARGET]**. No Docker, image build, VMM, frame creation, network test, host GUI action or external deployment occurred.

### Final normal direct run

Command:

```sh
python3 -B contracts/worker/tests/test_w8d_c1_lifecycle.py
```

Exit **[MEASURED] 0**. Full observed output:

```text
test_cache_refuses_bind_driver_options_and_prompt_paths (__main__.C1LifecycleTests.test_cache_refuses_bind_driver_options_and_prompt_paths) ... ok
test_canonical_integer_json_and_duplicate_refusal (__main__.C1LifecycleTests.test_canonical_integer_json_and_duplicate_refusal) ... ok
test_child_ancestor_memory_pids_and_cpuset_budgets (__main__.C1LifecycleTests.test_child_ancestor_memory_pids_and_cpuset_budgets) ... ok
test_child_cpu_quota_effective_match_and_rational_ancestor_bound (__main__.C1LifecycleTests.test_child_cpu_quota_effective_match_and_rational_ancestor_bound) ... ok
test_child_limits_before_exec_and_effective_values (__main__.C1LifecycleTests.test_child_limits_before_exec_and_effective_values) ... ok
test_child_pid_reuse_attach_race_and_host_bind_refused (__main__.C1LifecycleTests.test_child_pid_reuse_attach_race_and_host_bind_refused) ... ok
test_child_stop_does_not_release_shared_outer_cohort (__main__.C1LifecycleTests.test_child_stop_does_not_release_shared_outer_cohort) ... ok
test_docker_and_microvm_good_launch (__main__.C1LifecycleTests.test_docker_and_microvm_good_launch) ... ok
test_docker_null_guest_pins_and_partial_null_refusal (__main__.C1LifecycleTests.test_docker_null_guest_pins_and_partial_null_refusal) ... ok
test_exec_actual_control_bytes_and_authority_types (__main__.C1LifecycleTests.test_exec_actual_control_bytes_and_authority_types) ... ok
test_exec_expiry_epoch_and_sibling_fencing (__main__.C1LifecycleTests.test_exec_expiry_epoch_and_sibling_fencing) ... ok
test_exec_five_verbs_and_typed_ingest_objects (__main__.C1LifecycleTests.test_exec_five_verbs_and_typed_ingest_objects) ... ok
test_exec_refuses_shell_paths_envfiles_and_ungranted_object (__main__.C1LifecycleTests.test_exec_refuses_shell_paths_envfiles_and_ungranted_object) ... ok
test_extract_binary_nul_empty_and_raw_kinds (__main__.C1LifecycleTests.test_extract_binary_nul_empty_and_raw_kinds) ... ok
test_extract_duplicate_extra_and_traversal_members (__main__.C1LifecycleTests.test_extract_duplicate_extra_and_traversal_members) ... ok
test_extract_full_message_evidence_and_existing_record (__main__.C1LifecycleTests.test_extract_full_message_evidence_and_existing_record) ... ok
test_extract_full_tail_digest_not_preview_prefix (__main__.C1LifecycleTests.test_extract_full_tail_digest_not_preview_prefix) ... ok
test_extract_missing_message_field_fails_even_with_new_hash (__main__.C1LifecycleTests.test_extract_missing_message_field_fails_even_with_new_hash) ... ok
test_extract_omitted_evidence_self_consistent_guest_manifest_fails (__main__.C1LifecycleTests.test_extract_omitted_evidence_self_consistent_guest_manifest_fails) ... ok
test_extract_receipt_budget_and_wire_budget_never_truncate (__main__.C1LifecycleTests.test_extract_receipt_budget_and_wire_budget_never_truncate) ... ok
test_extract_rehashed_preview_fails_independent_source_seal (__main__.C1LifecycleTests.test_extract_rehashed_preview_fails_independent_source_seal) ... ok
test_extract_symlink_hardlink_device_pax_gnu_are_refused (__main__.C1LifecycleTests.test_extract_symlink_hardlink_device_pax_gnu_are_refused) ... ok
test_extract_truncated_tail_and_noncanonical_padding (__main__.C1LifecycleTests.test_extract_truncated_tail_and_noncanonical_padding) ... ok
test_extract_wave_and_bool_epoch_are_bound (__main__.C1LifecycleTests.test_extract_wave_and_bool_epoch_are_bound) ... ok
test_extract_wrong_attempt_epoch_pins_and_commit (__main__.C1LifecycleTests.test_extract_wrong_attempt_epoch_pins_and_commit) ... ok
test_ingress_exact_length_and_digest_before_object_use (__main__.C1LifecycleTests.test_ingress_exact_length_and_digest_before_object_use) ... ok
test_ingress_header_and_object_share_one_budget (__main__.C1LifecycleTests.test_ingress_header_and_object_share_one_budget) ... ok
test_launch_bind_envfile_docker_socket_must_fail (__main__.C1LifecycleTests.test_launch_bind_envfile_docker_socket_must_fail) ... ok
test_launch_phase_devices_and_kvm_qualification (__main__.C1LifecycleTests.test_launch_phase_devices_and_kvm_qualification) ... ok
test_launch_rootless_delegation_and_effective_limits (__main__.C1LifecycleTests.test_launch_rootless_delegation_and_effective_limits) ... ok
test_launch_safe_probes_inspect_and_host_cache_mount (__main__.C1LifecycleTests.test_launch_safe_probes_inspect_and_host_cache_mount) ... ok
test_launch_storage_law_requires_real_tmpfs_no_symlink_swap_or_core (__main__.C1LifecycleTests.test_launch_storage_law_requires_real_tmpfs_no_symlink_swap_or_core) ... ok
test_microvm_no_extra_device_network_disk_or_unqualified_pages (__main__.C1LifecycleTests.test_microvm_no_extra_device_network_disk_or_unqualified_pages) ... ok
test_microvm_pinned_lock_and_readonly_guest (__main__.C1LifecycleTests.test_microvm_pinned_lock_and_readonly_guest) ... ok
test_microvm_private_channel_and_guest_shm_only (__main__.C1LifecycleTests.test_microvm_private_channel_and_guest_shm_only) ... ok
test_microvm_requires_qualified_lineage_and_actual_artifact_pins (__main__.C1LifecycleTests.test_microvm_requires_qualified_lineage_and_actual_artifact_pins) ... ok
test_normalized_exit_set_never_exposes_one (__main__.C1LifecycleTests.test_normalized_exit_set_never_exposes_one) ... ok
test_offline_cache_miss_still_extracts_and_purges (__main__.C1LifecycleTests.test_offline_cache_miss_still_extracts_and_purges) ... ok
test_purge_crash_replay_retains_then_releases_once (__main__.C1LifecycleTests.test_purge_crash_replay_retains_then_releases_once) ... ok
test_purge_failed_refresh_invalidates_previously_good_proof (__main__.C1LifecycleTests.test_purge_failed_refresh_invalidates_previously_good_proof) ... ok
test_purge_missing_physical_proof_holds_reservation (__main__.C1LifecycleTests.test_purge_missing_physical_proof_holds_reservation) ... ok
test_purge_owner_epoch_process_and_late_collection_fences (__main__.C1LifecycleTests.test_purge_owner_epoch_process_and_late_collection_fences) ... ok
test_purge_verified_commit_and_exactly_once_release (__main__.C1LifecycleTests.test_purge_verified_commit_and_exactly_once_release) ... ok
test_readonly_cache_manifest_and_mutation_refusal (__main__.C1LifecycleTests.test_readonly_cache_manifest_and_mutation_refusal) ... ok
test_recipe_independent_rebuild_matches_both_outputs (__main__.C1LifecycleTests.test_recipe_independent_rebuild_matches_both_outputs) ... ok
test_recipe_rebuilds_bind_complete_input_graph (__main__.C1LifecycleTests.test_recipe_rebuilds_bind_complete_input_graph) ... ok
test_recipe_rejects_per_commit_images_and_code_output (__main__.C1LifecycleTests.test_recipe_rejects_per_commit_images_and_code_output) ... ok
test_recipe_rejects_shared_builder_cache_and_wrong_approval (__main__.C1LifecycleTests.test_recipe_rejects_shared_builder_cache_and_wrong_approval) ... ok
test_recipe_secret_config_symlink_and_absolute_negatives (__main__.C1LifecycleTests.test_recipe_secret_config_symlink_and_absolute_negatives) ... ok
test_repro_excludes_attempt_tuple_but_transport_binds_it (__main__.C1LifecycleTests.test_repro_excludes_attempt_tuple_but_transport_binds_it) ... ok
test_repro_identity_all_semantic_pins_and_complete_evidence (__main__.C1LifecycleTests.test_repro_identity_all_semantic_pins_and_complete_evidence) ... ok
test_trace_caps_and_integer_only_samples (__main__.C1LifecycleTests.test_trace_caps_and_integer_only_samples) ... ok
test_trace_refuses_per_commit_build_and_unreserved_ram (__main__.C1LifecycleTests.test_trace_refuses_per_commit_build_and_unreserved_ram) ... ok
test_trace_reserves_setup_extract_and_purge (__main__.C1LifecycleTests.test_trace_reserves_setup_extract_and_purge) ... ok
test_ui_consumption_crash_or_mutated_action_is_not_replayed (__main__.C1LifecycleTests.test_ui_consumption_crash_or_mutated_action_is_not_replayed) ... ok
test_ui_one_shot_replay_returns_ack_without_second_effect (__main__.C1LifecycleTests.test_ui_one_shot_replay_returns_ack_without_second_effect) ... ok
test_ui_text_control_bounds_and_pixel_relay_refused (__main__.C1LifecycleTests.test_ui_text_control_bounds_and_pixel_relay_refused) ... ok

----------------------------------------------------------------------
Ran 57 tests in 0.036s

OK
```

### Scoped unittest discovery

Command:

```sh
python3 -B -m unittest discover -s contracts/worker/tests -p test_w8d_c1_lifecycle.py
```

Exit **[MEASURED] 0**. Observed output:

```text
.........................................................
----------------------------------------------------------------------
Ran 57 tests in 0.039s

OK
```

This is scoped discovery in the local staging tree, not the orchestrator's full repository discovery with `-t .`. The new tests have no external dependencies or network/runtime setup.

### Intentional failure mapping

Command:

```sh
python3 -B contracts/worker/tests/test_w8d_c1_lifecycle.py --selftest-fail
```

Exit **[MEASURED] 5**, as intended. The real contract tests passed; an explicitly injected failing case checks the CLI mapping. Full observed output:

```text
test_cache_refuses_bind_driver_options_and_prompt_paths (__main__.C1LifecycleTests.test_cache_refuses_bind_driver_options_and_prompt_paths) ... ok
test_canonical_integer_json_and_duplicate_refusal (__main__.C1LifecycleTests.test_canonical_integer_json_and_duplicate_refusal) ... ok
test_child_ancestor_memory_pids_and_cpuset_budgets (__main__.C1LifecycleTests.test_child_ancestor_memory_pids_and_cpuset_budgets) ... ok
test_child_cpu_quota_effective_match_and_rational_ancestor_bound (__main__.C1LifecycleTests.test_child_cpu_quota_effective_match_and_rational_ancestor_bound) ... ok
test_child_limits_before_exec_and_effective_values (__main__.C1LifecycleTests.test_child_limits_before_exec_and_effective_values) ... ok
test_child_pid_reuse_attach_race_and_host_bind_refused (__main__.C1LifecycleTests.test_child_pid_reuse_attach_race_and_host_bind_refused) ... ok
test_child_stop_does_not_release_shared_outer_cohort (__main__.C1LifecycleTests.test_child_stop_does_not_release_shared_outer_cohort) ... ok
test_docker_and_microvm_good_launch (__main__.C1LifecycleTests.test_docker_and_microvm_good_launch) ... ok
test_docker_null_guest_pins_and_partial_null_refusal (__main__.C1LifecycleTests.test_docker_null_guest_pins_and_partial_null_refusal) ... ok
test_exec_actual_control_bytes_and_authority_types (__main__.C1LifecycleTests.test_exec_actual_control_bytes_and_authority_types) ... ok
test_exec_expiry_epoch_and_sibling_fencing (__main__.C1LifecycleTests.test_exec_expiry_epoch_and_sibling_fencing) ... ok
test_exec_five_verbs_and_typed_ingest_objects (__main__.C1LifecycleTests.test_exec_five_verbs_and_typed_ingest_objects) ... ok
test_exec_refuses_shell_paths_envfiles_and_ungranted_object (__main__.C1LifecycleTests.test_exec_refuses_shell_paths_envfiles_and_ungranted_object) ... ok
test_extract_binary_nul_empty_and_raw_kinds (__main__.C1LifecycleTests.test_extract_binary_nul_empty_and_raw_kinds) ... ok
test_extract_duplicate_extra_and_traversal_members (__main__.C1LifecycleTests.test_extract_duplicate_extra_and_traversal_members) ... ok
test_extract_full_message_evidence_and_existing_record (__main__.C1LifecycleTests.test_extract_full_message_evidence_and_existing_record) ... ok
test_extract_full_tail_digest_not_preview_prefix (__main__.C1LifecycleTests.test_extract_full_tail_digest_not_preview_prefix) ... ok
test_extract_missing_message_field_fails_even_with_new_hash (__main__.C1LifecycleTests.test_extract_missing_message_field_fails_even_with_new_hash) ... ok
test_extract_omitted_evidence_self_consistent_guest_manifest_fails (__main__.C1LifecycleTests.test_extract_omitted_evidence_self_consistent_guest_manifest_fails) ... ok
test_extract_receipt_budget_and_wire_budget_never_truncate (__main__.C1LifecycleTests.test_extract_receipt_budget_and_wire_budget_never_truncate) ... ok
test_extract_rehashed_preview_fails_independent_source_seal (__main__.C1LifecycleTests.test_extract_rehashed_preview_fails_independent_source_seal) ... ok
test_extract_symlink_hardlink_device_pax_gnu_are_refused (__main__.C1LifecycleTests.test_extract_symlink_hardlink_device_pax_gnu_are_refused) ... ok
test_extract_truncated_tail_and_noncanonical_padding (__main__.C1LifecycleTests.test_extract_truncated_tail_and_noncanonical_padding) ... ok
test_extract_wave_and_bool_epoch_are_bound (__main__.C1LifecycleTests.test_extract_wave_and_bool_epoch_are_bound) ... ok
test_extract_wrong_attempt_epoch_pins_and_commit (__main__.C1LifecycleTests.test_extract_wrong_attempt_epoch_pins_and_commit) ... ok
test_ingress_exact_length_and_digest_before_object_use (__main__.C1LifecycleTests.test_ingress_exact_length_and_digest_before_object_use) ... ok
test_ingress_header_and_object_share_one_budget (__main__.C1LifecycleTests.test_ingress_header_and_object_share_one_budget) ... ok
test_launch_bind_envfile_docker_socket_must_fail (__main__.C1LifecycleTests.test_launch_bind_envfile_docker_socket_must_fail) ... ok
test_launch_phase_devices_and_kvm_qualification (__main__.C1LifecycleTests.test_launch_phase_devices_and_kvm_qualification) ... ok
test_launch_rootless_delegation_and_effective_limits (__main__.C1LifecycleTests.test_launch_rootless_delegation_and_effective_limits) ... ok
test_launch_safe_probes_inspect_and_host_cache_mount (__main__.C1LifecycleTests.test_launch_safe_probes_inspect_and_host_cache_mount) ... ok
test_launch_storage_law_requires_real_tmpfs_no_symlink_swap_or_core (__main__.C1LifecycleTests.test_launch_storage_law_requires_real_tmpfs_no_symlink_swap_or_core) ... ok
test_microvm_no_extra_device_network_disk_or_unqualified_pages (__main__.C1LifecycleTests.test_microvm_no_extra_device_network_disk_or_unqualified_pages) ... ok
test_microvm_pinned_lock_and_readonly_guest (__main__.C1LifecycleTests.test_microvm_pinned_lock_and_readonly_guest) ... ok
test_microvm_private_channel_and_guest_shm_only (__main__.C1LifecycleTests.test_microvm_private_channel_and_guest_shm_only) ... ok
test_microvm_requires_qualified_lineage_and_actual_artifact_pins (__main__.C1LifecycleTests.test_microvm_requires_qualified_lineage_and_actual_artifact_pins) ... ok
test_normalized_exit_set_never_exposes_one (__main__.C1LifecycleTests.test_normalized_exit_set_never_exposes_one) ... ok
test_offline_cache_miss_still_extracts_and_purges (__main__.C1LifecycleTests.test_offline_cache_miss_still_extracts_and_purges) ... ok
test_purge_crash_replay_retains_then_releases_once (__main__.C1LifecycleTests.test_purge_crash_replay_retains_then_releases_once) ... ok
test_purge_failed_refresh_invalidates_previously_good_proof (__main__.C1LifecycleTests.test_purge_failed_refresh_invalidates_previously_good_proof) ... ok
test_purge_missing_physical_proof_holds_reservation (__main__.C1LifecycleTests.test_purge_missing_physical_proof_holds_reservation) ... ok
test_purge_owner_epoch_process_and_late_collection_fences (__main__.C1LifecycleTests.test_purge_owner_epoch_process_and_late_collection_fences) ... ok
test_purge_verified_commit_and_exactly_once_release (__main__.C1LifecycleTests.test_purge_verified_commit_and_exactly_once_release) ... ok
test_readonly_cache_manifest_and_mutation_refusal (__main__.C1LifecycleTests.test_readonly_cache_manifest_and_mutation_refusal) ... ok
test_recipe_independent_rebuild_matches_both_outputs (__main__.C1LifecycleTests.test_recipe_independent_rebuild_matches_both_outputs) ... ok
test_recipe_rebuilds_bind_complete_input_graph (__main__.C1LifecycleTests.test_recipe_rebuilds_bind_complete_input_graph) ... ok
test_recipe_rejects_per_commit_images_and_code_output (__main__.C1LifecycleTests.test_recipe_rejects_per_commit_images_and_code_output) ... ok
test_recipe_rejects_shared_builder_cache_and_wrong_approval (__main__.C1LifecycleTests.test_recipe_rejects_shared_builder_cache_and_wrong_approval) ... ok
test_recipe_secret_config_symlink_and_absolute_negatives (__main__.C1LifecycleTests.test_recipe_secret_config_symlink_and_absolute_negatives) ... ok
test_repro_excludes_attempt_tuple_but_transport_binds_it (__main__.C1LifecycleTests.test_repro_excludes_attempt_tuple_but_transport_binds_it) ... ok
test_repro_identity_all_semantic_pins_and_complete_evidence (__main__.C1LifecycleTests.test_repro_identity_all_semantic_pins_and_complete_evidence) ... ok
test_trace_caps_and_integer_only_samples (__main__.C1LifecycleTests.test_trace_caps_and_integer_only_samples) ... ok
test_trace_refuses_per_commit_build_and_unreserved_ram (__main__.C1LifecycleTests.test_trace_refuses_per_commit_build_and_unreserved_ram) ... ok
test_trace_reserves_setup_extract_and_purge (__main__.C1LifecycleTests.test_trace_reserves_setup_extract_and_purge) ... ok
test_ui_consumption_crash_or_mutated_action_is_not_replayed (__main__.C1LifecycleTests.test_ui_consumption_crash_or_mutated_action_is_not_replayed) ... ok
test_ui_one_shot_replay_returns_ack_without_second_effect (__main__.C1LifecycleTests.test_ui_one_shot_replay_returns_ack_without_second_effect) ... ok
test_ui_text_control_bounds_and_pixel_relay_refused (__main__.C1LifecycleTests.test_ui_text_control_bounds_and_pixel_relay_refused) ... ok
unittest.case.FunctionTestCase (intentional_failure) ... FAIL

======================================================================
FAIL: unittest.case.FunctionTestCase (intentional_failure)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/a7341b39e8b5/contracts/worker/tests/test_w8d_c1_lifecycle.py", line 1547, in intentional_failure
    raise AssertionError("intentional C1 CLI failure-mapping fixture")
AssertionError: intentional C1 CLI failure-mapping fixture

----------------------------------------------------------------------
Ran 58 tests in 0.031s

FAILED (failures=1)
```

### Unintended intermediate failure, retained

After adding the envelope argument to the ingress interface, an existing test fixture still discarded that variable. The direct runner returned **[MEASURED] 5**. The actual error and summary were:

```text
ERROR: test_ingress_exact_length_and_digest_before_object_use
  File "/workspace/scratch/a7341b39e8b5/contracts/worker/tests/test_w8d_c1_lifecycle.py", line 1180, in test_ingress_exact_length_and_digest_before_object_use
    self.assertEqual(ingress_admit(body, record, operation, env), body)
                                                            ^^^
NameError: name 'env' is not defined

Ran 57 tests in 0.032s

FAILED (errors=1)
```

The fixture now retains `env` from `good_exec()`. The final direct and scoped-discovery runs above were made after that correction.

### Earlier development runs, retained

The test author observed the following direct-run summaries before final integration. All were local reference tests:

| Stage | Observed result |
|---|---|
| Initial model | **[MEASURED] 42** tests, exit **[MEASURED] 0**; `Ran 42 tests in 0.016s / OK` (**[CITED, VM]** literal diagnostics). |
| Ingress/UI replay expansion | **[MEASURED] 45** tests, exit **[MEASURED] 0**; `Ran 45 tests in 0.018s / OK`. |
| Earlier intentional failure | **[MEASURED] 46** cases including the injected failure, exit **[MEASURED] 5**; `AssertionError: intentional C1 CLI failure-mapping fixture; Ran 46 tests in 0.020s; FAILED (failures=1)`. |
| Review-fix batch | **[MEASURED] 51** tests, exit **[MEASURED] 0**; successive diagnostic durations **[CITED, VM] 0.025s** and **[CITED, VM] 0.050s**. |

### Adversarial review observations and corrections

Read-only in-memory probes found real acceptance gaps in the early reference model. They were preserved and corrected before repository writes:

| Earlier observed behavior | Correction and regression coverage |
|---|---|
| UI request with byte ceiling **[MEASURED] 1** accepted a larger request. | Bound actual canonical envelope/control bytes; ingress additionally includes header plus object bytes. |
| A foreign ingress object/kind could pass a separately checked object digest. | Bind ingress to admitted object ID, operation kind and combined byte budget. |
| A valid purge proof remained usable after a later unfenced observation was refused. | Invalidate proof before every refresh and require a fresh valid census. |
| A simulated pre-release crash retained proof and allowed release without re-observation. | Invalidate proof on crash/recovery; retain reservation until a new proof commits. |
| Child CPU quota/period/weight and sibling CPU liability were absent. | Add effective-value checks and exact integer rational-budget comparison. |
| Float memswap or integer `read_only` compared equal to permitted values. | Strict integer and boolean validation and typed canonical comparisons. |
| Integer epoch **[MEASURED] 1** compared equal to guest boolean `true`. | Independently validate manifest binding types before identity comparison. |
| A foreign speech-act wave identity was accepted. | Bind host authority `wave_id` and check the extracted full message. |
| A rehashed `preview` body could replace the earlier full message. | Require independent host-held source seals; archive reconstruction never automatically reseals. |
| `tools/.beckett/token` passed context admission. | Explicitly reject the prohibited config component and pin the negative. |
| An affected path of **[MEASURED] 1025** characters passed. | Enforce the inherited **[CITED] 1024**-character path limit (`contracts/worker/os.cu.worker-task.v1.schema.json:33-37`). |
| Docker null guest pins were refused despite the documented Docker profile. | Permit only the all-null guest group or a fully pinned guest group; reject partial nulls. |

Selected original purge diagnostics were:

```text
New observation says not fenced REFUSED 6 purge action still active
Release after known unfenced observation ACCEPTED True
Crash before release REFUSED 6 crash before release transaction
Release after crash without fresh proof ACCEPTED True
```

These are observations of the earlier draft, not the final behavior. Corresponding final must-FAIL fixtures pass.

### Document integrity

A local AST/source check confirmed the document is nonempty, contains **[MEASURED] 8** S3 decision/test/citation subsections, names only existing test methods, and cites valid line ranges in the bound cached files. Exit **[MEASURED] 0**. Output:

```text
PASS: nonempty document; eight S3 decisions/tests/cites; every named test exists; every bound citation range exists.
Document bytes: 63406
Test bytes: 86257
```

## Limitations

- This is a design and executable contract-model submission, not a working launcher. Synthetic observations do not establish actual rootless enforcement, cgroup joins, KVM access, filesystem identity, source-object provenance, independent builds, process death, host text staging or durable transaction recovery.
- The full orchestrator gate `python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/w8d/C1_CAPSULE_LIFECYCLE.md` was not run against a complete repository checkout here. Scoped discovery and the direct new suite passed. The orchestrator independently evaluates its own gate and acceptance.
- Source seals preserve previously committed full bytes; they do not establish the truth of guest claims or exhaustive semantic findings. The producer/source-object commitment must be authenticated independently of the candidate archive.
- Text-kind/UTF-8 validation cannot exclude all covertly encoded content. The production exporter must keep raw log/frame objects outside its allowed source roster; the document states this limitation (`docs/design/w8d/packs/D1.md:57`, **[CITED]**).
- UI is bounded text control/metadata. Full raw xpra pixel forwarding and full wender parity are not qualified by this profile. No operator baseline is silently widened.
- Rootless VMM/channel version and content pins, page-granule compatibility, cgroup delegation, source sealing, warm-cache production/reader barriers, janitor durability, egress exceptions and live bridge writer authorization remain deployment gates. The bank also lists these areas as open implementation work (`docs/design/W8_WORKER_BANK.md:322-332`, **[CITED]**).
- A pull request is collection only. No acceptance, merge, deployment, protection change, production capability or host performance result is certified.

## ABSENT

- No missing value in the requested E0 or E1 evidence answers.
- Actual W8 host timing, memory/cost measurements, setup/cache-miss/purge benchmarks and deployment logs.
- Operator-approved production base/VMM/kernel/rootfs artifact digests and approval-file contents; fixture digests are synthetic.
- Independently executed image/rootfs rebuilds, leak scans and effective KVM/cgroup/network/storage probes.
- External guide files and campaign paths quoted inside the bound inputs.
- A complete local repository checkout and an observed outcome of the orchestrator's full repository gate.
- Production source-seal implementation, durable cohort-recovery implementation, complete raw-pixel UI parity and acceptance verdict.

READY_FOR_COLLECTION os-w8d-c1-capsule-lifecycle a1
