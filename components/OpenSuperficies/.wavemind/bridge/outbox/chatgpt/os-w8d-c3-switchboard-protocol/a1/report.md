# C3 Switchboard protocol — collection report

Task: `os-w8d-c3-switchboard-protocol`; attempt: `a1`; worker: `chatgpt-f`; surface: `chatgpt-mcp`; role: `builder`.

Collection branch: `bridge/os-w8d-c3-switchboard-protocol/a1`, based on `c8cb7dc8c0946be08edcb2a419629b6debd33c96`, targeting `bridge/integration`.

This deliverable is a design and executable reference contract. A collection pull request is not acceptance or proof of a deployed runtime.

## Source evidence

The GitHub connector exposed explicit-ref file reads, branch creation from a commit, explicit-branch file creation/update, and pull-request creation before any repository write. `github_fetch_commit` resolved `bridge/integration` to `c8cb7dc8c0946be08edcb2a419629b6debd33c96`. The task card and task metadata were then fetched first, both with explicit `ref=bridge/integration`:

- `.wavemind/bridge/inbox/chatgpt/os-w8d-c3-switchboard-protocol/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/os-w8d-c3-switchboard-protocol/a1/task.json`

All bound sources below were fetched with explicit `ref=bridge/integration` and base64 encoding. Decoded exact bytes matched the connector's Git blob hashes. Each source was additionally read with explicit `ref=c8cb7dc8c0946be08edcb2a419629b6debd33c96`, and every blob matched the first read. All source citations in the design refer to this observed commit.

| Bound source | Use |
|---|---|
| `AGENTS.md` | Storage and exit rules; conflict with the requested branch convention reported below. |
| `docs/design/W8_WORKER_BANK.md` | Immutable W8 v3 contract, host execution, A4, receipt lifecycle, real-surface preservation and absent canonical writer support. |
| `contracts/worker/os.cu.worker-task.v1.schema.json` | Exact closed payloads, canonical bytes, speech-act bounds, receipt/lease/runtime rules. |
| `docs/design/w8d/README.md` | Input precedence and external-path provenance boundary. |
| `docs/design/w8d/W8_AMENDMENTS.md` | A4 baseline and evidence answer E0. |
| `docs/design/w8d/synth/S3_FOLDIN.md` | Every C3/shared question and evidence answer E1. |
| `docs/design/w8d/router.json` | Task scope, memory-prefix and budget questions, stale proposals and parity risk. |
| `docs/design/w8d/packs/D4.md` | Reported native fields, closed acts, previews, watcher behavior and existing component references. |
| `docs/design/w8d/packs/D6.md` | Dedup, causal gaps, receipts, schema/proof distinction and absent real consumer. |
| `docs/design/w8d/research/R5.md` | Separate manifestation, coverage, repair and evaluation identities. |
| `docs/design/w8d/research/R6.md` | Host/VMM authentication boundary; guest-key proposal rejected under A4. |
| `docs/design/w8d/math/M6.md` | Conservative ordered canonicalization and no histogram-based destructive merge. |
| `docs/design/w8d/math/M7.md` | Bounded complete digest records and explicit overflow/gaps. |
| `docs/design/w8d/math/M8.md` | Limits on deriving production quorum or failure thresholds from asymptotic graph models. |
| `docs/design/w8d/math/M9.md` | Contiguous replay, explicit missing history and no invented reconstruction. |

For validation only, the existing `contracts/worker/tests/test_worker_task_schema.py` and package markers `contracts/__init__.py`, `contracts/worker/__init__.py`, `contracts/worker/tests/__init__.py` were fetched at the same explicit commit. Explicit-commit directory listings established that this was the complete pre-existing worker test directory. These files and the existing schema were copied locally without modification; none is an artifact changed by this task.

The task metadata's `observed_source_commit` is `a23a200446de8daf7958c36bd7aa2b3c4b6bde80`, its pre-dispatch source record. The prompt explicitly requires resolving the requested ref and creating the branch from that observed commit. The actual requested-ref head and source binding therefore use `c8cb7dc8c0946be08edcb2a419629b6debd33c96`; the discrepancy was retained rather than silently substituting a commit.

### Conflicts resolved using the task prompt and A4

- The requested `bridge/os-w8d-c3-switchboard-protocol/a1` branch takes precedence over the generic `web/<tool>/<task-id>` convention in `AGENTS.md:8`. The prompt's exclusive paths and collection gate take precedence over the generic broad work instructions. No broad runtime, browser, image or VMM gate was run.
- A4 supersedes the per-commit-image premise (`docs/design/w8d/README.md:8-12`; `docs/design/w8d/W8_AMENDMENTS.md:22-27`; `docs/design/w8d/router.json:291,311`).
- Native previews cannot replace complete payloads, despite the pack's truncation-as-defense proposal (`docs/design/w8d/packs/D4.md:56,100`).
- Guest TLS keys suggested by the research are prohibited by A4; the design uses host-authenticated provenance (`docs/design/w8d/research/R6.md:74-83`; `docs/design/w8d/W8_AMENDMENTS.md:25`).
- Reported capsule-wide revoke is insufficient for sibling-preserving target reassignment; the scoped interface is explicitly proposed (`docs/design/w8d/packs/D4.md:90`; `docs/design/w8d/synth/S3_FOLDIN.md:26,33`).
- Native status/error numbers are preserved as raw evidence and normalized; W8 exits remain **0 and 2..7 [CITED]**, never **1 [CITED]** (`AGENTS.md:16`; `docs/design/W8_WORKER_BANK.md:213-225`).
- Stale external line citations inside packs were replaced with citations to the actual bound repository files. External absolute paths were not opened (`docs/design/w8d/README.md:25`).

## Evidence answers

E0 — `request_index` **0 [CITED: task metadata]**. SHA-256 of the exact bytes of `docs/design/w8d/W8_AMENDMENTS.md` at the requested ref:

```text
6e1522cbdb6fc0f765cb0b8ad29f898ec37e8d45a914dee2226386f1ea9c0127
```

E1 — `request_index` **1 [CITED: task metadata]**. Verbatim first line of `docs/design/w8d/synth/S3_FOLDIN.md`, without its line terminator:

```text
# S3 FOLD-IN: questions the C1-C3 ChatGPT tasks must settle
```

The source evidence field also includes the unchanged prompt line and nonce:

```text
PROMPT-ID os-w8d-c3-switchboard-protocol a1 8e999c3ca231fe7a
```

## Changes

| File | Change and purpose |
|---|---|
| `docs/design/w8d/C3_SWITCHBOARD.md` | Specifies mailbox/topic routing, unchanged W8 full-body transport, host-authenticated sender/evidence, immediate flood admission, target-scoped reassignment, canonical repro identity, receipt/ACK and credit semantics, separately billable retries, bounded replay/revocation, and the existing-verifier handoff. Contains an `S3 answers` section covering all **7 [MEASURED]** C3/shared questions with decisions, named tests and bound citations. |
| `contracts/worker/tests/test_w8d_c3_switchboard.py` | Adds **42 [MEASURED]** stdlib-only tests with inline positive and must-FAIL fixtures, literal golden bytes/hashes, fake clock, authenticated-principal stand-ins, full schema-valid receipt fixtures and the unchanged schema validator at the aggregator boundary. It is a reference model, not production Go or a replacement verifier. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c3-switchboard-protocol/a1/result.json` | Exact requested skeleton, identifiers, observed commit, MCP source evidence, nonce and both evidence answers. Single JSON line without a trailing newline. Every artifact and content `sha256` is null; every changed path is listed, including this result. |
| `.wavemind/bridge/outbox/chatgpt/os-w8d-c3-switchboard-protocol/a1/report.md` | Source provenance, conflicts, evidence answers, observed output, fixed review findings and deployment limitations. |

The W8 base document, schema, inbox, state/protocol files and other agents' paths are unchanged. No merge or branch-protection operation is part of this task.

## Test output observed

All counts and return codes in the transcripts below are **[MEASURED] test observations**. Timings are the test runner's **[VM] elapsed durations**, retained verbatim and not treated as performance evidence. Fixture limits are **[TARGET]** and inherited schema constants are **[CITED]**, as documented in the new test module. The complete final suite contains **120 [MEASURED]** tests, including **42 [MEASURED]** new C3 tests and **78 [MEASURED]** existing worker tests.

The **1 [MEASURED]** skipped test is the unchanged canonical Bridge-schema mirror check. Its observed reason is `canon WEB_BRIDGE schemas not present on this host` (`contracts/worker/tests/test_worker_task_schema.py:1497-1501` at the bound commit). The C3 tests have no skips. A successful collection gate does not establish real consumer parity.

### Test-worker observations, retained in full

```text
Transcribed exact observed test output from worker tool results. No failing unittest run was observed.

RUN A: python3 -B contracts/worker/tests/test_w8d_c3_switchboard.py -v
exit_code: 0
test_a4_good_and_must_fail_security_fixtures (__main__.C3ContractTests.test_a4_good_and_must_fail_security_fixtures) ... ok
test_aggregator_never_relabels_surface_or_merges_terminal_mutation (__main__.C3ContractTests.test_aggregator_never_relabels_surface_or_merges_terminal_mutation) ... ok
test_attempt_cost_and_uncertain_provider_conflicts_fail (__main__.C3ContractTests.test_attempt_cost_and_uncertain_provider_conflicts_fail) ... ok
test_budget_stop_only_spends_existing_finalization_reserve (__main__.C3ContractTests.test_budget_stop_only_spends_existing_finalization_reserve) ... ok
test_bus_epoch_needs_authenticated_checkpoint_and_not_lease_epoch (__main__.C3ContractTests.test_bus_epoch_needs_authenticated_checkpoint_and_not_lease_epoch) ... ok
test_byte_quota_replay_and_conflicting_sequence (__main__.C3ContractTests.test_byte_quota_replay_and_conflicting_sequence) ... ok
test_canonical_golden_vectors (__main__.C3ContractTests.test_canonical_golden_vectors) ... ok
test_collection_deadline_keeps_stop_and_quarantines_without_release (__main__.C3ContractTests.test_collection_deadline_keeps_stop_and_quarantines_without_release) ... ok
test_credits_reject_oversize_and_conflicting_terminal (__main__.C3ContractTests.test_credits_reject_oversize_and_conflicting_terminal) ... ok
test_duplicate_reassignment_fences_only_target_and_preserves_failure (__main__.C3ContractTests.test_duplicate_reassignment_fences_only_target_and_preserves_failure) ... ok
test_evidence_score_is_attested_to_complete_bytes_and_lease (__main__.C3ContractTests.test_evidence_score_is_attested_to_complete_bytes_and_lease) ... ok
test_exact_dedup_never_uses_screening_hash_as_authority (__main__.C3ContractTests.test_exact_dedup_never_uses_screening_hash_as_authority) ... ok
test_extract_refuses_frames_links_raw_logs_and_hash_mismatch (__main__.C3ContractTests.test_extract_refuses_frames_links_raw_logs_and_hash_mismatch) ... ok
test_first_excess_send_throttles_at_same_tick_before_append (__main__.C3ContractTests.test_first_excess_send_throttles_at_same_tick_before_append) ... ok
test_full_noncanonical_payload_survives_native_mapping (__main__.C3ContractTests.test_full_noncanonical_payload_survives_native_mapping) ... ok
test_mailbox_default_room_requires_host_authorization (__main__.C3ContractTests.test_mailbox_default_room_requires_host_authorization) ... ok
test_missing_real_consumer_pin_and_writer_authorization_fail_closed (__main__.C3ContractTests.test_missing_real_consumer_pin_and_writer_authorization_fail_closed) ... ok
test_normalizer_rejects_unsafe_or_ambiguous_input (__main__.C3ContractTests.test_normalizer_rejects_unsafe_or_ambiguous_input) ... ok
test_paid_retry_distinct_from_retransmission_and_repro_dedup (__main__.C3ContractTests.test_paid_retry_distinct_from_retransmission_and_repro_dedup) ... ok
test_preview_truncation_and_malformed_references_fail (__main__.C3ContractTests.test_preview_truncation_and_malformed_references_fail) ... ok
test_protocol_return_codes_exclude_one (__main__.C3ContractTests.test_protocol_return_codes_exclude_one) ... ok
test_ready_valid_rejected_indeterminate_are_distinct (__main__.C3ContractTests.test_ready_valid_rejected_indeterminate_are_distinct) ... ok
test_replay_redelivery_gap_conflict_and_full_body (__main__.C3ContractTests.test_replay_redelivery_gap_conflict_and_full_body) ... ok
test_repro_golden_vector (__main__.C3ContractTests.test_repro_golden_vector) ... ok
test_repro_semantic_mutants_never_merge (__main__.C3ContractTests.test_repro_semantic_mutants_never_merge) ... ok
test_repro_typed_volatility_normalizes (__main__.C3ContractTests.test_repro_typed_volatility_normalizes) ... ok
test_revoke_appends_tombstone_without_rewriting_live_prefix (__main__.C3ContractTests.test_revoke_appends_tombstone_without_rewriting_live_prefix) ... ok
test_sender_is_channel_authenticated_and_fenced (__main__.C3ContractTests.test_sender_is_channel_authenticated_and_fenced) ... ok
test_speech_closed_schema_bounds_and_retarget_requirement (__main__.C3ContractTests.test_speech_closed_schema_bounds_and_retarget_requirement) ... ok
test_terminal_and_ack_bind_every_lease_field (__main__.C3ContractTests.test_terminal_and_ack_bind_every_lease_field) ... ok
test_terminal_credit_stop_lane_fair_drain_and_bound_ack (__main__.C3ContractTests.test_terminal_credit_stop_lane_fair_drain_and_bound_ack) ... ok

----------------------------------------------------------------------
Ran 31 tests in 0.014s

OK

RUN B: python3 -B contracts/worker/tests/test_w8d_c3_switchboard.py -v
exit_code: 0
test_a4_good_and_must_fail_security_fixtures (__main__.C3ContractTests.test_a4_good_and_must_fail_security_fixtures) ... ok
test_aggregator_never_relabels_surface_or_merges_terminal_mutation (__main__.C3ContractTests.test_aggregator_never_relabels_surface_or_merges_terminal_mutation) ... ok
test_attempt_cost_and_uncertain_provider_conflicts_fail (__main__.C3ContractTests.test_attempt_cost_and_uncertain_provider_conflicts_fail) ... ok
test_bounded_replay_digest_missing_intervals_and_snapshot_restart (__main__.C3ContractTests.test_bounded_replay_digest_missing_intervals_and_snapshot_restart) ... ok
test_budget_stop_only_spends_existing_finalization_reserve (__main__.C3ContractTests.test_budget_stop_only_spends_existing_finalization_reserve) ... ok
test_bus_epoch_needs_authenticated_checkpoint_and_not_lease_epoch (__main__.C3ContractTests.test_bus_epoch_needs_authenticated_checkpoint_and_not_lease_epoch) ... ok
test_byte_quota_replay_and_conflicting_sequence (__main__.C3ContractTests.test_byte_quota_replay_and_conflicting_sequence) ... ok
test_canonical_golden_vectors (__main__.C3ContractTests.test_canonical_golden_vectors) ... ok
test_collection_deadline_keeps_stop_and_quarantines_without_release (__main__.C3ContractTests.test_collection_deadline_keeps_stop_and_quarantines_without_release) ... ok
test_coverage_is_separate_from_repro_and_last_proof_revocation (__main__.C3ContractTests.test_coverage_is_separate_from_repro_and_last_proof_revocation) ... ok
test_credits_reject_oversize_and_conflicting_terminal (__main__.C3ContractTests.test_credits_reject_oversize_and_conflicting_terminal) ... ok
test_duplicate_reassignment_fences_only_target_and_preserves_failure (__main__.C3ContractTests.test_duplicate_reassignment_fences_only_target_and_preserves_failure) ... ok
test_evidence_score_is_attested_to_complete_bytes_and_lease (__main__.C3ContractTests.test_evidence_score_is_attested_to_complete_bytes_and_lease) ... ok
test_exact_dedup_never_uses_screening_hash_as_authority (__main__.C3ContractTests.test_exact_dedup_never_uses_screening_hash_as_authority) ... ok
test_extract_refuses_frames_links_raw_logs_and_hash_mismatch (__main__.C3ContractTests.test_extract_refuses_frames_links_raw_logs_and_hash_mismatch) ... ok
test_first_excess_send_throttles_at_same_tick_before_append (__main__.C3ContractTests.test_first_excess_send_throttles_at_same_tick_before_append) ... ok
test_flat_extract_and_nonce_validation_fail_closed (__main__.C3ContractTests.test_flat_extract_and_nonce_validation_fail_closed) ... ok
test_full_noncanonical_payload_survives_native_mapping (__main__.C3ContractTests.test_full_noncanonical_payload_survives_native_mapping) ... ok
test_historical_retained_extract_collection_cannot_revive_worker (__main__.C3ContractTests.test_historical_retained_extract_collection_cannot_revive_worker) ... ok
test_indeterminate_verifier_is_queried_never_reexecuted (__main__.C3ContractTests.test_indeterminate_verifier_is_queried_never_reexecuted) ... ok
test_inline_receipt_matches_actual_unchanged_schema (__main__.C3ContractTests.test_inline_receipt_matches_actual_unchanged_schema) ... ok
test_mailbox_default_room_requires_host_authorization (__main__.C3ContractTests.test_mailbox_default_room_requires_host_authorization) ... ok
test_missing_real_consumer_pin_and_writer_authorization_fail_closed (__main__.C3ContractTests.test_missing_real_consumer_pin_and_writer_authorization_fail_closed) ... ok
test_normalizer_rejects_unsafe_or_ambiguous_input (__main__.C3ContractTests.test_normalizer_rejects_unsafe_or_ambiguous_input) ... ok
test_paid_retry_distinct_from_retransmission_and_repro_dedup (__main__.C3ContractTests.test_paid_retry_distinct_from_retransmission_and_repro_dedup) ... ok
test_preview_truncation_and_malformed_references_fail (__main__.C3ContractTests.test_preview_truncation_and_malformed_references_fail) ... ok
test_protocol_return_codes_exclude_one (__main__.C3ContractTests.test_protocol_return_codes_exclude_one) ... ok
test_public_ack_hash_does_not_authenticate_collector_or_mint_credit (__main__.C3ContractTests.test_public_ack_hash_does_not_authenticate_collector_or_mint_credit) ... ok
test_ready_valid_rejected_indeterminate_are_distinct (__main__.C3ContractTests.test_ready_valid_rejected_indeterminate_are_distinct) ... ok
test_repeated_stop_cannot_starve_other_terminal_or_extend_execution (__main__.C3ContractTests.test_repeated_stop_cannot_starve_other_terminal_or_extend_execution) ... ok
test_replay_redelivery_gap_conflict_and_full_body (__main__.C3ContractTests.test_replay_redelivery_gap_conflict_and_full_body) ... ok
test_repro_golden_vector (__main__.C3ContractTests.test_repro_golden_vector) ... ok
test_repro_semantic_mutants_never_merge (__main__.C3ContractTests.test_repro_semantic_mutants_never_merge) ... ok
test_repro_typed_volatility_normalizes (__main__.C3ContractTests.test_repro_typed_volatility_normalizes) ... ok
test_request_projection_and_attempt_binding_prevent_cost_aliasing (__main__.C3ContractTests.test_request_projection_and_attempt_binding_prevent_cost_aliasing) ... ok
test_revoke_appends_tombstone_without_rewriting_live_prefix (__main__.C3ContractTests.test_revoke_appends_tombstone_without_rewriting_live_prefix) ... ok
test_sender_is_channel_authenticated_and_fenced (__main__.C3ContractTests.test_sender_is_channel_authenticated_and_fenced) ... ok
test_speech_closed_schema_bounds_and_retarget_requirement (__main__.C3ContractTests.test_speech_closed_schema_bounds_and_retarget_requirement) ... ok
test_terminal_and_ack_bind_every_lease_field (__main__.C3ContractTests.test_terminal_and_ack_bind_every_lease_field) ... ok
test_terminal_credit_stop_lane_fair_drain_and_bound_ack (__main__.C3ContractTests.test_terminal_credit_stop_lane_fair_drain_and_bound_ack) ... ok
test_tombstone_before_add_and_newer_verdict_cannot_be_downgraded (__main__.C3ContractTests.test_tombstone_before_add_and_newer_verdict_cannot_be_downgraded) ... ok
test_unicode_payload_bound_counts_characters_and_retains_bytes (__main__.C3ContractTests.test_unicode_payload_bound_counts_characters_and_retains_bytes) ... ok

----------------------------------------------------------------------
Ran 42 tests in 0.045s

OK

RUN C: python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/w8d/C3_SWITCHBOARD.md
exit_code: 0
.......................................................................s................................................
----------------------------------------------------------------------
Ran 120 tests in 0.493s

OK (skipped=1)

RUN D: python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/w8d/C3_SWITCHBOARD.md
exit_code: 0
.......................................................................s................................................
----------------------------------------------------------------------
Ran 120 tests in 0.494s

OK (skipped=1)

Run D includes the final typed source-body-length and sticky consumer-uncertainty fixes.
The original suite skips: canon WEB_BRIDGE schemas not present on this host.
```

### Final independent root run

Command from the local source snapshot plus the proposed exclusive-path files:

```sh
python3 -B -m unittest discover -s contracts/worker/tests -t . && test -s docs/design/w8d/C3_SWITCHBOARD.md
```

Return code: **0 [MEASURED]**.

```text
.......................................................................s................................................
----------------------------------------------------------------------
Ran 120 tests in 0.500s

OK (skipped=1)
```

### Review diagnostics and corrections

The first successful test run did not exercise every edge case. Focused independent review identified incorrect or missing checks and the final fixtures were strengthened before collection: authenticated collector identity beyond an ACK hash; full tuple checks on accounting; immutable logical work identity distinct from per-attempt task digest; flat text extraction and actual A4 workspace; history-only collection after fencing; STOP at hard expiry; coverage distinct from repro; monotone revocation generations; strict integer body length; actual schema validation; and sticky unknown consumer effects.

The reviewer's read-only diagnostic command completed with return code **0 [MEASURED]** but exposed these then-incorrect outcomes. Preserve its observed output:

```text
settled then uncertain: VALID INDETERMINATE
consumer_unknown 6 calls1 pending0
consumer_unknown 6 calls2 pending0
```

Those behaviors were corrected: a settled decision cannot downgrade; an invocation intent is marked pending before a potentially effectful verifier call; exceptions and unknown verdicts retain query-only uncertainty; ordinary replay cannot call the verifier again. The final tests pin the decision and invocation count. These were review findings, not failed unittest runs. **No failing unittest run was observed.**

An earlier local source-materialization attempt exceeded the process argument limit. The observed error was `Failed to create unified exec process: exec-server rejected request (-32603): Argument list too long (os error 7)` **[MEASURED]**. It was resolved by decoding the already retrieved source bytes in bounded chunks and verifying their Git blob hashes. No repository write was involved, and this did not conceal a source-access or test failure.

A final local artifact-inventory diagnostic returned **1 [MEASURED]** because the reconstructed workspace contained a generated Python bytecode cache from an earlier inspection. This was a diagnostic-script assertion, not a unittest or W8 protocol result. Its complete error output was:

```text
Traceback (most recent call last):
  File "<stdin>", line 34, in <module>
AssertionError: ['contracts/worker/tests/__pycache__/test_worker_task_schema.cpython-312.pyc']
```

The generated local cache was removed, and the inventory check was repeated. The cache was never selected for a GitHub write; only the exclusive artifact paths are selected. The final required unittest gate above is unaffected because the test and schema bytes did not change.

## Limitations

- All concurrency, authentication, clocks, credits, cost calls and consumer decisions in the new tests are deterministic reference-model fixtures. Trusted Python principal/attestation objects represent host-authenticated boundaries; they are not real authentication protocols.
- No capsule, image build, host firewall, live VMM, browser, inference seat, native Switchboard binary or real consumer was launched. Frames were never created or written. Actual isolation, teardown, resource reservations, native full-body retrieval and STORAGE LAW enforcement remain runtime gates.
- The model tests a single fenced collector-origin replay stream and sealed in-memory snapshot restoration. It does not prove a deployed multi-origin journal transaction, fsync durability, crash-safe external publication or distributed scheduling fairness.
- UTF-8, extensions and hashes establish shape and integrity, not semantic absence of encoded pixels or secrets. The design requires host-approved typed extraction and bounded raw logs in RAM; real sanitization and probe evidence are not supplied by this task (`docs/design/w8d/packs/D6.md:45`).
- Native behavior is reported by the bound packs; underlying external implementations and exact deployed codec/checker versions were not inspected. Their role-catalog inconsistencies remain fail-closed integration requirements (`docs/design/w8d/packs/D4.md:38,42-46`).
- The canonical repro vectors define exact manifestation identity, not proof of semantic root-cause equivalence. Approximate similarities cannot erase paid attempts, provenance or failure history (`docs/design/w8d/research/R5.md:1-11`; `docs/design/w8d/math/M6.md:49-57`).
- The real `auto_ingest` adapter and `os-capsule` authorization must pass a pinned consumer parity gate before live OS collection. The fake consumer entry point is explicitly `fixture:auto_ingest.check`; it is not represented as an existing production entry point.
- The pull request is ready for collection only. The orchestrator remains responsible for acceptance, integration and any production gate.

## ABSENT

- Deployed `auto_ingest` code, exact production version/entry point, real paired verdict/rejection parity and authenticated publication-query semantics (`docs/design/W8_WORKER_BANK.md:52,286`; `docs/design/w8d/packs/D6.md:32`; `docs/design/w8d/router.json:313`).
- Proven canonical `os-capsule` writer-surface authorization. The bound design explicitly says the canonical enum/`WRITER_SURFACES` change remains required (`docs/design/W8_WORKER_BANK.md:175-179,325`).
- Deployed native mailbox parameter names, authenticated native score provenance, verified Merkle-root semantics and a pinned checker build matching the reported framing (`docs/design/w8d/packs/D4.md:23-46`).
- Live host/VMM/guest identity proofs, A4 inspect/probe/purge observations, throughput or flood latency measurements, real production quota/knee calibration, and provider retry/cancellation liability bounds.
- External canonical Bridge schemas needed by the inherited skipped mirror test.

Both requested evidence answers were established from the exact bound bytes; neither is ABSENT.
