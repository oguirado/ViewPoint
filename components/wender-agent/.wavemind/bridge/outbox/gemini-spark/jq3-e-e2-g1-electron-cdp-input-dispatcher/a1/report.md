# Builder Report: jq3-e-e2-g1-electron-cdp-input-dispatcher (a1)

## Source evidence
- **Repository**: `oguirado/wender-agent`
- **Requested ref**: `bridge/integration`
- **Observed commit**: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` (task metadata dispatch base `454b82a221e720caf3b9dd8a268b037db3558b1d`; inbox dispatch commit `581a85cb292ec2e75796a4d59f4a400c2229e665`)
- **Nonce / Prompt Binding**: `PROMPT-ID jq3-e-e2-g1-electron-cdp-input-dispatcher a1 50b9fbb4a28f3f2e`
- **Files read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/jq3-e-e2-g1-electron-cdp-input-dispatcher/a1/task.md` (blob SHA `be5fd7415a922bee77bad6dcf388dc79cd84d167`)
  - `.wavemind/bridge/inbox/gemini-spark/jq3-e-e2-g1-electron-cdp-input-dispatcher/a1/task.json` (blob SHA `38f138acadf24e801df5d657bd3f4f49114cfbd6`)
  - `wender/act/cdp_executor.py` (blob SHA `f24fc01d93dd1585f11ff3be8a234897296ae1c5`, 35,769 bytes, SHA-256 `eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc`)
  - `wender/act/coordinates.py` (blob SHA `e9f0d13cc61f50b10f8078b030bce6ba225630fc`, 5,542 bytes)
  - `wender/act/target_lock_registry.py` (blob SHA `dade166ba1440d57f99fc0ceaf98fd6cf112eda6`, 9,392 bytes)
  - `tests/test_cdp_executor.py` (blob SHA `38e04980328e3b04bfb3af3cd5131fef34c10cb8`, 19,150 bytes)

## Evidence answers
- **E0 (`request_index: 0`)**: `eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc`
- **E1 (`request_index: 1`)**: `class ActionError(ValueError):`

## Changes
- `wender/act/jq3_t2_broker_client.py`: Implemented the closed brokered IPC T2 batch client (`T2BrokerClient`, `ClosedCommandRegistry`, `CommandSpec`, `FakeT2Broker`, `BrokerReceipt`, and module-level `submit_batch(records, *, port_epoch, producer_done)` / `reconcile(attempt_seq, *, port_epoch)`):
  - **INV-E2-1**: Enforces `producer_done` membership completion before admission.
  - **INV-E2-2**: Validates the entire batch structure (exact keys `tick`, `seq`, `cmd`, `args`, integer-only canonical JSON args, closed command registry membership, and per-producer sequence continuity in input order before deterministic sorting) before any effect is emitted; a malformed final record leaves zero effects.
  - **INV-E2-3**: Preserves accepted predecessor effects on structurally valid domain rejection while advancing only trusted attempt bookkeeping and accepted predecessor sequence counters.
  - **INV-E2-4**: Fences stale or mismatched `port_epoch` values on both `submit_batch` and `reconcile`.
  - **Uncertain commit reconciliation**: Handles commit followed by lost acknowledgment as `"uncertain"`, fences new batches while uncertain, and reconciles the original `attempt_seq` via `reconcile(attempt_seq, *, port_epoch)` without minting a new sequence or duplicating effects.
- `tests/test_jq3_e_e2_g1_electron_cdp_input_dispatcher.py`: Implemented acceptance gate `G-E2-1` covering positive and negative controls, `INV-E2-1` through `INV-E2-4`, lost-ack reconciliation, authority prerequisite checks (`cdp_executor`, `TargetLockRegistry`, `FocusPolicy`), in-memory AST mutant kills for `M-wender-act-cdp-executor-1` and `M-wender-act-cdp-executor-2` with positive control and `finally` cleanup, 64-case seeded `random.Random` property loops with an independent oracle, and 32 recorded concurrency schedules (`<= 4` threads, 2.0s barrier/join timeout, barrier abort cleanup, zero leaked threads).
- `.wavemind/bridge/outbox/gemini-spark/jq3-e-e2-g1-electron-cdp-input-dispatcher/a1/result.json`: Recorded single-line canonical result payload.
- `.wavemind/bridge/outbox/gemini-spark/jq3-e-e2-g1-electron-cdp-input-dispatcher/a1/report.md`: Recorded builder report.

## Test output observed
Command executed in VM:
```
python3 -m unittest -v tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher
```
Output observed (VM timing):
```
test_commit_followed_by_lost_ack_is_uncertain_and_reconciles_original_attempt (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_commit_followed_by_lost_ack_is_uncertain_and_reconciles_original_attempt) ... ok
test_concurrency_32_recorded_schedules_bounded_barriers_and_joins (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_concurrency_32_recorded_schedules_bounded_barriers_and_joins) ... ok
test_inv_e2_1_closes_batch_membership_before_admission (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_inv_e2_1_closes_batch_membership_before_admission) ... ok
test_inv_e2_2_malformed_final_record_and_pre_sort_seq_leave_no_effects (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_inv_e2_2_malformed_final_record_and_pre_sort_seq_leave_no_effects) ... ok
test_inv_e2_3_domain_rejection_preserves_valid_predecessors_and_advances_trusted_attempt (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_inv_e2_3_domain_rejection_preserves_valid_predecessors_and_advances_trusted_attempt) ... ok
test_inv_e2_4_fences_stale_and_retired_port_epochs (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_inv_e2_4_fences_stale_and_retired_port_epochs) ... ok
test_kill_mutant_m_wender_act_cdp_executor_1 (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_kill_mutant_m_wender_act_cdp_executor_1)
Kill M-wender-act-cdp-executor-1 via _run_authorized_ax_action real path. ... ok
test_kill_mutant_m_wender_act_cdp_executor_2 (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_kill_mutant_m_wender_act_cdp_executor_2)
Kill M-wender-act-cdp-executor-2 via _authorized_input_events real path. ... ok
test_positive_control_completed_valid_current_port_batch_and_sorting (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_positive_control_completed_valid_current_port_batch_and_sorting) ... ok
test_seeded_random_property_loops_target_64_cases_with_oracle (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_seeded_random_property_loops_target_64_cases_with_oracle) ... ok
test_snapshot_boundary_and_authority_prerequisites_fail_closed (tests.test_jq3_e_e2_g1_electron_cdp_input_dispatcher.TestJq3E2G1ElectronCdpInputDispatcher.test_snapshot_boundary_and_authority_prerequisites_fail_closed) ... ok

----------------------------------------------------------------------
Ran 11 tests in 0.266s VM

OK
```

## Limitations
- All tests run offline in RAM using fake CDP transport, fake T2 broker, deterministic fake clocks, and in-RAM numpy frames in accordance with wave-1 snapshot boundaries.

## ABSENT
- None. All requested evidence values (`E0`, `E1`) and acceptance gates were established and verified.
