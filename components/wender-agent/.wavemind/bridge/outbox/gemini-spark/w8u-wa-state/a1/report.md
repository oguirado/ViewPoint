# Report: w8u-wa-state (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit` with `detail="full_patch"`):
- Observed `bridge/integration` HEAD commit: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`
- Task dispatch commit: `3c50adbb7020051755585e733636e67c01c44ed3` (`observed_source_commit` in `task.json`: `9b0852d307557c9c52d14d2c279d553f418723b7`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-wa-state/a1/task.md` (git blob SHA `660bd543a02f9d300510a9162b5d16e8827b7030`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-wa-state/a1/task.json` (git blob SHA `c64cfb366e9a8052355c921736135e02ad3716fc`)
- `wender/state/schema.py` (git blob SHA `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, SHA-256 `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`)
- `tests/test_state_schema.py` (git blob SHA `acdb6895e355c6d5ec41c2a945486c035936135c`)
- `wender/perceive/session_registry.py` (git blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`)

## Evidence answers
- **E0 (`request_index: 0`)**: `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`
- **E1 (`request_index: 1`)**: `class StateError(ValueError):`

## Changes
- `wender/state/w8u_digest.py`: Implemented pure wave-1 helpers for closed `wender.state/v1` validation and canonical UTF-8 `schema.dumps` SHA-256 digest computation without LF (`validate_closed_state`, `validate_and_dump_state`, `canonical_state_bytes`, `compute_state_digest`, `state_digest`, `verify_state_digest`, `permute_state_mapping_order`), separate observation identity and target descriptor validation (`validate_observation_identity`), sidecar basis validation (`SidecarBasis`, `validate_sidecar_basis`), injected structural frame evidence with revision-pinned `w8u-os-contract/v1` and trust-check vectors (`StructuralFrameEvidence`, `validate_structural_frame_evidence`), domain-separated bound digests keeping STATE, UI, simulation, frame, sidecar, and binding domains distinct (`BoundStateDigest`, `bind_observation_digest`, `compute_simulation_state_digest`, `domain_sha256`), `w8u.receipt/v1` T2 STATE and training evidence builders/validators (`build_frame_metadata`, `validate_frame_metadata`, `build_receipt_t2_state_evidence`, `validate_receipt_t2_state_evidence`, `build_training_state_evidence`, `validate_training_state_evidence`), `DiskSinkSpy` enforcing the STORAGE LAW, and `benchmark_state_digest_vm` with `[VM]` timing label and `AUSENTE` host measurement.
- `tests/test_w8u_wa_state_unit.py`: Added unit and acceptance-gate test suite exercising positive controls (real `ax.prune(fixture())` + `schema.build_state` fixtures across all `SOURCE_KINDS`, independent `hashlib.sha256` of `schema.dumps` UTF-8 without LF, mapping insertion-order permutation invariance, genuine node mutation sensitivity) and must-FAIL controls (float in any nesting, `NaN`, `Infinity`, bool box/viewport/int fields, unknown base/node keys, `_perception` wrapper, envelope key leakage, invalid `source.kind`, non-empty validator error list, stale sidecar epoch/seq/digest/source_kind, another target's frame/sidecar, stale registry epoch, unpinned contract revision, rejected frame trust vectors, invalid `tick_valid=False` non-null tick, pixel-required zero-frame indeterminate receipt, and `DiskSinkSpy` disk-write interception).
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-state/a1/result.json`: Recorded single-line `bridge-result-v1` JSON deliverable with source binding evidence, evidence answers, and artifact list.
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-state/a1/report.md`: Recorded builder report.

## Test output observed
Executed in VM at repository root:
```text
$ python3 -m unittest -v tests.test_w8u_wa_state_unit
test_bound_observation_digest_sidecar_and_domain_separation (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_bound_observation_digest_sidecar_and_domain_separation) ... ok
test_injected_structural_frame_evidence_and_trust_vectors (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_injected_structural_frame_evidence_and_trust_vectors) ... ok
test_mapping_insertion_order_permutation_preserves_digest_and_mutation_changes_it (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_mapping_insertion_order_permutation_preserves_digest_and_mutation_changes_it) ... ok
test_must_fail_bool_box_and_bool_coordinates (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_bool_box_and_bool_coordinates) ... ok
test_must_fail_float_in_any_nesting_nan_and_infinity (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_float_in_any_nesting_nan_and_infinity) ... ok
test_must_fail_invalid_source_kind_and_nonempty_validator_errors (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_invalid_source_kind_and_nonempty_validator_errors) ... ok
test_must_fail_perception_wrapper_and_envelope_leakage (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_perception_wrapper_and_envelope_leakage) ... ok
test_must_fail_stale_sidecar_and_another_targets_frame (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_stale_sidecar_and_another_targets_frame) ... ok
test_must_fail_unknown_base_key_and_unknown_node_key (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_must_fail_unknown_base_key_and_unknown_node_key) ... ok
test_positive_control_real_state_and_independent_sha256_without_lf (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_positive_control_real_state_and_independent_sha256_without_lf) ... ok
test_receipt_t2_state_training_evidence_and_disk_sink_spy (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_receipt_t2_state_training_evidence_and_disk_sink_spy) ... ok
test_vm_digest_benchmark_labels_and_ausente_host_metric (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_vm_digest_benchmark_labels_and_ausente_host_metric) ... ok
test_wave1_core_imports_no_unmerged_sibling_w8u_modules (tests.test_w8u_wa_state_unit.TestW8uWaStateUnit.test_wave1_core_imports_no_unmerged_sibling_w8u_modules) ... ok

----------------------------------------------------------------------
Ran 13 tests in 0.145s

OK
```

```text
$ python3 -m unittest tests.test_w8u_wa_state_unit
.............
----------------------------------------------------------------------
Ran 13 tests in 0.131s

OK
```

## Limitations
- All timings and test executions were performed in the sandbox VM (`[VM]`); host `state_digest_ns` is not measured here (`AUSENTE`).
- Sibling W8U wire, reader, and actuator modules are not yet merged on `bridge/integration` in Wave 1; structural frame evidence and trust checks are injected through pure interfaces without sibling W8U imports.

## ABSENT
- `host_state_digest_ns`: `AUSENTE` (requires later measurement on the target host).
- Per-STATE byte/token ceiling on production pages: `AUSENTE` (`TARGET`).
