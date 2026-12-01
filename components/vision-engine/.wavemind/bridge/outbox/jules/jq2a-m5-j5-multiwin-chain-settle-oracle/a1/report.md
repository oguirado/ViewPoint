# Report: jq2a-m5-j5-multiwin-chain-settle-oracle (a1)

## Source evidence
- Read git ref `bridge/integration` at commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`.
- Verified prompt nonce: `2e2b9fff8d60354d`.

## Evidence answers
- E0 (request_index 0): `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- E1 (request_index 1): `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`
- E2 (request_index 2): `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805`
- E3 (request_index 3): `class BaselineFlickerVeto:`

## Changes
- `tests/test_jq2a_m5_j5_multiwin_chain_settle_oracle.py`:
  - Implemented Gate G M5 5 contract harness and negative mutant / positive control unit tests.
  - Implemented owner production conformance tests with dynamic owner symbol probing and scoped `unittest.expectedFailure` when owner module/symbols (`eval.v2eval.multiwin_chain.MultiWindowChain` and `eval.v2x.per_window_detector.PerWindowDetector`) are absent.
  - Tested configured quiet run settlement, missing evidence UNSETTLED return, frame sequence gap reset, unresolved motion claims reset, stale frame age limit rejection, regressing time rejection, handle/epoch isolation (INV-M5-1), informational settled state non-granting of action permissions, supported target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`), and capsule / child screen canonical destination handling.

## Test output observed
```
test_capsule_and_child_screen_canonical_destination (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_capsule_and_child_screen_canonical_destination)
Capsule and child screen addressing the same canonical destination share canonical resource addressing. ... expected failure
test_gate_m5_5_missing_evidence_unsettled (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_missing_evidence_unsettled)
Gate G M5 5: Missing evidence returns UNSETTLED (False), never True or numeric success. ... expected failure
test_gate_m5_5_regressing_time_or_none_time_fails_settle (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_regressing_time_or_none_time_fails_settle)
Regressing now_ns time or missing now_ns time never consults wall clock or yields settled. ... expected failure
test_gate_m5_5_settle_fails_after_motion (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_settle_fails_after_motion)
Gate G M5 5: Settle fails when unresolved motion is present. ... expected failure
test_gate_m5_5_settle_fails_after_sequence_gap (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_settle_fails_after_sequence_gap)
Gate G M5 5: Settle fails after a frame sequence gap. ... expected failure
test_gate_m5_5_settle_fails_after_stale_frame (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_settle_fails_after_stale_frame)
Gate G M5 5: Settle fails when now_ns exceeds last valid frame timestamp plus max_age_ns. ... expected failure
test_gate_m5_5_valid_configured_quiet_run_settles (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_gate_m5_5_valid_configured_quiet_run_settles)
Gate G M5 5 positive control: Configured quiet run settles on MultiWindowChain. ... expected failure
test_inv_m5_1_handle_isolation_and_epoch_reset (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_inv_m5_1_handle_isolation_and_epoch_reset)
INV-M5-1: State belongs to a handle/epoch; gaps or motion in one handle leave others unaffected, and epoch changes reset state. ... expected failure
test_settled_never_grants_action_permission (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOracleOwner.test_settled_never_grants_action_permission)
Settled state is purely an information oracle and never grants action permission or lease. ... expected failure
test_supported_target_kinds (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestMultiWindowChainSettleOracleOwner.test_supported_target_kinds)
Supported target kinds: cdp_tab, x11_window, xvfb_screen, capsule, godot_window. ... expected failure
test_negative_mutant_settled_after_gap_rejected (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestSettleContractHarness.test_negative_mutant_settled_after_gap_rejected)
Negative mutant: Settled after sequence gap is caught and rejected by harness. ... ok
test_negative_mutant_settled_on_missing_evidence_rejected (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestSettleContractHarness.test_negative_mutant_settled_on_missing_evidence_rejected)
Negative mutant: Settled on missing evidence is caught and rejected by harness. ... ok
test_negative_mutant_settled_on_motion_rejected (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestSettleContractHarness.test_negative_mutant_settled_on_motion_rejected)
Negative mutant: Settled on motion claims is caught and rejected by harness. ... ok
test_negative_mutant_settled_when_stale_rejected (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestSettleContractHarness.test_negative_mutant_settled_when_stale_rejected)
Negative mutant: Settled when frame is stale is caught and rejected by harness. ... ok
test_positive_control_valid_quiet_run_settles (tests.test_jq2a_m5_j5_multiwin_chain_settle_oracle.TestSettleContractHarness.test_positive_control_valid_quiet_run_settles)
Positive control: Reference quiet run satisfies all contract rules. ... ok

Ran 15 tests in 0.006s
OK (expected failures=10)
```

## Limitations
- Owner implementation task `jq2a-m5-g1-multiwin-chain` has not landed yet in `eval.v2eval.multiwin_chain`. Production owner conformance tests are currently wrapped with `unittest.expectedFailure` until the owner module lands.

## ABSENT
- None.
