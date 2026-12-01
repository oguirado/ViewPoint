# Builder Report: `w8u-ve-memory` (`a1`)

## Source evidence
Read repository `oguirado/vision-engine` at ref `bridge/integration` (observed branch head commit `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`, task dispatch commit `fc29f06551e21f77b6b01c979cb9759e35a6545d`, bound source commit `13766e11b4302d3a5ad60b5eecddbcfbd4220a13`) via the connected GitHub MCP server:
- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-memory/a1/task.md` (blob SHA `e063f6cdf6e8b88697b31f562080db59a528af32`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-memory/a1/task.json` (blob SHA `ed673c7eeaf88f78c4743906cc5fca18c6c3a4ec`)
- `vadapt/rtring.py` (blob SHA `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`, 297 lines, 10847 bytes)
- `vadapt/ramws.py` (blob SHA `fc04e3a94a2e1666766b813db50e0d26304bd48c`, 549 lines)
- `vadapt/window_stream_bank.py` (blob SHA `2e7f7f06264c57480605041c93c9a562fefd2734`, 490 lines)

## Evidence answers
- **E0 (`request_index: 0`, `sha256:vadapt/rtring.py`)**: `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- **E1 (`request_index: 1`, `line:vadapt/rtring.py:55`)**: `def ring_bytes(slots, w, h):`

## Changes
- `vadapt/w8u_memory.py`: Implemented production owner `w8u-ve-memory` using Python stdlib and landed `vadapt` modules (`ramws`, `rtring`, `window_stream_bank`). Includes `HostAdmissionAccountant` using actual `rtring.ring_bytes` (with 4096-byte alignment and headers), separate ownership reservations (`ring_storage`, `pending_raw_pair`, `canonical_decoding_copies`, `held_consumer_views`, `control_buffers`), separate physical shared mapping tracking without double counting, telemetry injection (`cgroup_current_bytes`, `cgroup_peak_bytes`, `cgroup_ceiling_bytes`, `host_mem_available_bytes`, `tmpfs_allocated_bytes`, `swap_used_bytes`) enforcing the tighter proven host/slice limit and refusing absent/unknown telemetry with `E_RAM_QUOTA`, overflow/bool guards, cleanup holds across failed unmap / reader survival / outstanding leases / cancelled-but-unjoined channels, single-settlement `retry_cleanup()` preserving the ledger when `ring.close()` raises, multi-capsule claims, failed staging rollback, epoch resize retention, revision-bound `w8u-os-contract` evidence checking (`AUSENTE` / `PREPARED` vs `ACCEPT`), `W8UF` frame and XWD subset validators, `W8UC`/`W8UH`/`W8UE` control & credit state machine, canonical binding validator with `/dev/shm/vqa-ramws/opensuperficies/os-cu-0/run` confinement, and `w8u.receipt/v1` projection.
- `tests/test_w8u_ve_memory_unit.py`: Implemented unit test suite with `MANDATORY_CASES` covering all 15 mandatory positive and rejecting behaviors, including the required must-FAIL fixture (`_FaultyUnmapDropsChargeLedger`) and independent positive control (`ring+pending+view budget with cleanup hold`).
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-memory/a1/result.json`: Recorded single-line JSON result deliverable.
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-memory/a1/report.md`: Recorded builder report deliverable.

## Test output observed
Ran the exact acceptance gate in the VM (`VM` timing):
```text
...............
----------------------------------------------------------------------
Ran 15 tests in 0.107s

OK
test_actual_rtring_bytes_and_separate_reservations (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_actual_rtring_bytes_and_separate_reservations) ... ok
test_binding_canonical_json_grant_auth_and_confined_root (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_binding_canonical_json_grant_auth_and_confined_root) ... ok
test_cleanup_holds_failed_unmap_reader_lease_unjoined_channel (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_cleanup_holds_failed_unmap_reader_lease_unjoined_channel) ... ok
test_contract_evidence_ausente_and_prepared_vs_accept (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_contract_evidence_ausente_and_prepared_vs_accept) ... ok
test_controls_credit_flow_single_frame_duplicate_ack_and_stop_bypass (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_controls_credit_flow_single_frame_duplicate_ack_and_stop_bypass) ... ok
test_frame_wire_caps_canonical_rgb24_hashes_and_no_stale_success (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_frame_wire_caps_canonical_rgb24_hashes_and_no_stale_success) ... ok
test_must_fail_unmap_drops_charge_and_positive_control_budget_hold (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_must_fail_unmap_drops_charge_and_positive_control_budget_hold) ... ok
test_offline_stdlib_and_storage_law_compliance (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_offline_stdlib_and_storage_law_compliance) ... ok
test_overflow_bool_and_insufficient_headroom_fail_e_ram_quota (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_overflow_bool_and_insufficient_headroom_fail_e_ram_quota) ... ok
test_physical_shared_mappings_no_double_counting (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_physical_shared_mappings_no_double_counting) ... ok
test_receipt_projection_domains_metadata_only_and_no_input_authority (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_receipt_projection_domains_metadata_only_and_no_input_authority) ... ok
test_ring_close_raising_preserves_ledger_and_settles_once (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_ring_close_raising_preserves_ledger_and_settles_once) ... ok
test_simultaneous_capsules_failed_staging_rollback_and_epoch_retention (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_simultaneous_capsules_failed_staging_rollback_and_epoch_retention) ... ok
test_telemetry_injection_absent_unknown_and_tighter_limit (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_telemetry_injection_absent_unknown_and_tighter_limit) ... ok
test_xwd_subset_wrapper_checks_and_cross_language_vectors (tests.test_w8u_ve_memory_unit.TestW8UVeMemoryUnit.test_xwd_subset_wrapper_checks_and_cross_language_vectors) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.117s

OK
```

## Limitations
- Timings reported above (`0.107s` / `0.117s`) are `VM` timings only; host metrics require conductor reruns on the target host.
- Execution wave 1 imports no unmerged W8U siblings; external contract authority, grant authentication, and native XWD validators are injected capabilities.

## ABSENT
- Merged `w8u-os-contract` sibling module on `bridge/integration`: `AUSENTE` (injected via `ContractEvidence`; omitted or unaccepted contract values report `AUSENTE` and remain `PREPARED` with no local defaults).
