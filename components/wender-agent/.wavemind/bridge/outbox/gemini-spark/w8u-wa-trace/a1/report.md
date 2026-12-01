# Bridge Builder Report: w8u-wa-trace (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed branch head commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`; task card `observed_source_commit` `96bcde632f9fea0e0d228b7fb02e74b5d4a98ebb`) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/w8u-wa-trace/a1/task.md` (blob SHA `c6e8281fc1b6029e7391427eca7e6f4342fac9f8`, commit `5c89167c3455dd8e9717a49004b31375afbb497f`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-wa-trace/a1/task.json` (blob SHA `4370e8aef80296aec753d66485a5a513e56e3b44`, commit `5c89167c3455dd8e9717a49004b31375afbb497f`)
- `wender/perceive/godot.py` (blob SHA `d1ccbf9633728b5769e2d19877298865cb83f017`, 50,488 bytes, SHA-256 `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`)
- `wender/state/schema.py` (blob SHA `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, 16,792 bytes, SHA-256 `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`)
- `wender/perceive/session_registry.py` (blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`, commit `1aa93094bd4126d8134d2ecfb630a9594a77b703`)
- `tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py` (blob SHA `15aae5c5010efda215f0c69ab0649b5dfa731c08`, commit `abb20a166d110c716eee182dd2afb3c1d0c67033`)

Prompt binding line: `PROMPT-ID w8u-wa-trace a1 c5e30e48321f8d89`.

## Evidence answers
- **E0 (`request_index: 0`)**: `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`
- **E1 (`request_index: 1`)**: `class GodotError(ValueError):`

## Changes
- `wender/learn/w8u_trace.py`: Implemented the complete Wave-1 metadata-only W8U trace recorder (`W8UTraceRecorder`), independent trace/receipt verifier (`verify_w8u_trace`), OS-CU frame credit controller (`FrameCreditController`), XWD common-subset and same-grab canonical pair validators (`validate_xwd_common_subset`, `verify_same_grab_pair`, `validate_injected_os_contract`), action gate dispatcher (`ActionGateDispatcher`, `validate_action_request`, `validate_action_response`), T2 command/outcome and LF-inclusive stream digest validators (`validate_t2_command`, `validate_t2_outcome`, `compute_t2_trace_sha256`, `compute_t2_terminal_sha256`), target-frozen genesis (`w8u.genesis/v1`) and transition (`w8u.transition/v1`) hash chain builders, recursive metadata allowlist and pixel-leak detector (`assert_metadata_only`), approved sink guard (`ApprovedMetadataSink`, `verify_approved_sink`), and filesystem write interceptor (`DiskSinkSpy`).
- `tests/test_w8u_wa_trace_unit.py`: Added comprehensive unit and adversarial contract tests covering all positive and must-FAIL controls in a single unittest invocation with zero skips and zero expectedFailures.
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-trace/a1/report.md`: Recorded source evidence, evidence answers, change summary, test execution output, limitations, and ABSENT items.
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-trace/a1/result.json`: Recorded single-line canonical bridge result payload with `PROMPT-ID w8u-wa-trace a1 c5e30e48321f8d89`.

## Test output observed
Command executed from repository root in the VM (`TIMING_DOMAIN = "VM"`):
```text
$ python3 -m unittest -v tests.test_w8u_wa_trace_unit
test_all_valid_action_verbs_positive (tests.test_w8u_wa_trace_unit.TestW8UActionContractAndDispatcher.test_all_valid_action_verbs_positive) ... ok
test_focus_deadline_stale_frame_replay_and_quarantine (tests.test_w8u_wa_trace_unit.TestW8UActionContractAndDispatcher.test_focus_deadline_stale_frame_replay_and_quarantine) ... ok
test_pre_actuator_rejections_zero_actuator_calls (tests.test_w8u_wa_trace_unit.TestW8UActionContractAndDispatcher.test_pre_actuator_rejections_zero_actuator_calls) ... ok
test_frozen_constants_and_domains (tests.test_w8u_wa_trace_unit.TestW8UContractAndConstants.test_frozen_constants_and_domains) ... ok
test_credit_controller_capacity_one_exhaustion_duplicate_and_inflation (tests.test_w8u_wa_trace_unit.TestW8UFrameEvidenceAndCreditControl.test_credit_controller_capacity_one_exhaustion_duplicate_and_inflation) ... ok
test_revision_pinned_os_contract_positive_and_negative (tests.test_w8u_wa_trace_unit.TestW8UFrameEvidenceAndCreditControl.test_revision_pinned_os_contract_positive_and_negative) ... ok
test_xwd_common_subset_and_grab_pair_equality (tests.test_w8u_wa_trace_unit.TestW8UFrameEvidenceAndCreditControl.test_xwd_common_subset_and_grab_pair_equality) ... ok
test_state_and_observation_envelope_validation (tests.test_w8u_wa_trace_unit.TestW8UStateAndObservationEnvelope.test_state_and_observation_envelope_validation) ... ok
test_must_fail_missing_reordered_conflicting_rows_and_pre_mutation_limits (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_must_fail_missing_reordered_conflicting_rows_and_pre_mutation_limits) ... ok
test_must_fail_nested_encoded_compressed_pixels_sinks_and_disk_spy (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_must_fail_nested_encoded_compressed_pixels_sinks_and_disk_spy) ... ok
test_must_fail_newline_domain_confusion_simulation_hash_as_ui_and_admitted_only_econ (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_must_fail_newline_domain_confusion_simulation_hash_as_ui_and_admitted_only_econ) ... ok
test_must_fail_wrong_session_wrong_tick_stale_basis_and_chain_tamper (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_must_fail_wrong_session_wrong_tick_stale_basis_and_chain_tamper) ... ok
test_positive_non_t2_policy_retains_null_and_zero_frame_indeterminate (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_positive_non_t2_policy_retains_null_and_zero_frame_indeterminate) ... ok
test_positive_t2_trace_and_independent_recomputation (tests.test_w8u_wa_trace_unit.TestW8UTraceRecorderAndVerifier.test_positive_t2_trace_and_independent_recomputation) ... ok

----------------------------------------------------------------------
Ran 14 tests in 0.200s

OK
```
And exact gate invocation:
```text
$ python3 -m unittest tests.test_w8u_wa_trace_unit
..............
----------------------------------------------------------------------
Ran 14 tests in 0.150s

OK
```

## Limitations
- Wave 1 execution is strictly offline and metadata-only; external capabilities (such as native OS-CU Xvfb grab processes, live actuators, and closed producer schemas) are injected rather than imported from unmerged sibling modules.
- All timings are recorded in the `VM` domain with deterministic fake clocks; numeric widths, limits, waves, and fixture parameters are `TARGET` specifications rather than host measurements.

## ABSENT
- Host hardware measurements and native live Xvfb/OS-CU process execution are `AUSENTE` in this offline Wave-1 environment.
- None of the required bound source files or evidence answers (E0, E1) were absent.
