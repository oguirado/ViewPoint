# Builder Report: w8u-wa-desktop (Attempt a1)

## Source evidence

Read repository `oguirado/wender-agent` at explicit ref `bridge/integration` (observed source commit `ad1f6525e29d1d2b22ec49948d9d3f467d0aeead`, branch head commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`) via the custom GitHub MCP server (`gemini-spark-mcp`).
- Prompt binding: `PROMPT-ID w8u-wa-desktop a1 9dffcda48c1e0d66`
- Nonce: `9dffcda48c1e0d66`
- Task card: `.wavemind/bridge/inbox/gemini-spark/w8u-wa-desktop/a1/task.md` (blob SHA `5bcdd47df62d211c76cb051e1851ce7202d2cb46`)
- Task metadata: `.wavemind/bridge/inbox/gemini-spark/w8u-wa-desktop/a1/task.json` (blob SHA `5fbaf51d3cf85812072c0468e110b5d011bafcdb`)
- Bound source files read at ref `bridge/integration`:
  - `wender/perceive/session_registry.py` (blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`, commit `1aa93094bd4126d8134d2ecfb630a9594a77b703`)
  - `wender/state/schema.py` (blob SHA `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, commit `84830402adfdd072fd2c5cf7209b0c9fd439ee61`)
  - `wender/act/focus_policy.py` (blob SHA `c8b375e33f9c660c0fb3c616359c3646fb2d1c03`, commit `dec7b3970522a6777b8f454949ffa8a13fedf859`)
  - `tests/test_jq2a_m1_c1_session_registry_implementation.py` (blob SHA `05300ee05a65d0124875fb3db41b3d2f235508c6`, commit `ead2874e12cc82616840d6672d3e31e6110309c5`)
  - `wender/perceive/atspi_tree.py` (blob SHA `0e1c67026a02f731d6c6f499695ad6a2cbafb4e9`, commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`)

## Evidence answers

- **E0 (request_index 0)**: `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d`
- **E1 (request_index 1)**: `class RegistryError(ValueError):`

## Changes

- `wender/perceive/w8u_desktop.py`:
  - Implemented the target-bound W8U desktop observation adapter (`W8UDesktopAdapter`) using real `SessionRegistry`, `Handle`, `TargetRecord`, `FrameRef`, `Observation`, and `wender.state.schema` contracts without duplicating canonical handles.
  - Enforced admitted private X identity (`PrivateXIdentity`), rejecting host display `:0`, non-zero TCP/abstract listeners, foreign window/display bindings, and stale handle generations/epochs (`E_FOREIGN_TARGET`, `E_STALE_GENERATION`, `E_EPOCH`, `E_DPR`).
  - Implemented AT-SPI completeness verification (`AuthenticatedAtspiCapability`) wrapping `atspi_tree.walk` and `schema.build_state` with `source.kind == "atspi"`, rejecting missing converters, discovery-only capabilities, live D-Bus default calls, empty semantics sold as complete, truncated traversals, partial box coverage, and forbidden fallback options (`xdotool`, `global_focus`, `host_clipboard`, `active_window_discovery`, `display_discovery_fallback`) with `E_MODALITY`.
  - Implemented explicit `vision_only` modality policy (`build_vision_only_state`), producing `source.kind == "vision"` with empty semantic nodes, `semantic_modality == "AUSENTE"` in `w8u.result/v1`, and retaining `null` T2 fields (`t2_trace_sha256`, `t2_terminal_sha256`, `t2_ticks`) in `w8u.receipt/v1`.
  - Frozen `w8u-os-contract` binding/result schemas (`w8u.binding/v1`, `w8u.result/v1`), control magics/kinds/bodies (`HELLO`, `ACK`, `FRAME_PAIR`, `STOP`, `END`, `EOF`), complete `END` numeric error codes, and digest domains (`canonical_digest`, `state_digest`).
  - Implemented common XWD v7 ZPixmap parser/builder (`parse_xwd_common_subset`, `build_xwd_bytes`) and same-grab canonical RGB24 held-pair equality verifier (`verify_same_grab_pair`, `E_PAIR_MISMATCH`).
  - Implemented `CreditController` and `InMemoryExecPipe` enforcing initial `ACK(seq=0)` grant `min(2, reserved_capacity)`, `cumulative_credits <= acknowledged_frames + reserved_capacity`, duplicate ACK and credit inflation rejection (`E_CREDIT`), single-open stream invariant (`E_REOPEN`), and mandatory `STOP`/`END`/`EOF` + joined exit.
  - Implemented `W8UActionGate` for `w8u.action/v1` and `w8u.action.response/v1`, enforcing 64 KiB UTF-8 cap, duplicate/unknown key rejection, float/NaN and bool-as-int rejection, trailing data rejection, pointer/key/text/wait verb validation, external authority verification, idempotent identical replay, changed-payload replay refusal, and lost-ack quarantine (`E_UNCERTAIN`, `rc=6`) blocking new-ID retries.
  - Implemented `w8u.receipt/v1` and 10-field frame metadata builder and validators (`validate_frame_metadata`, `validate_receipt`), enforcing null tick when `tick_valid` is false, rejecting timestamps invented as ticks (`E_TICK_INVENTED`), marking zero-frame runs `INDETERMINATE` with `first_frame`/`last_frame` null, and providing `DiskSinkSpy` to enforce the zero-disk-write storage law (`E_STORAGE_LAW`).
- `tests/test_w8u_wa_desktop_unit.py`:
  - Added 14 unit tests covering positive AT-SPI complete conversion and receipt T2 evidence, positive `vision_only` policy with semantic absence and null T2, must-FAIL modality controls (`E_MODALITY`), foreign window/display/stale generation/bad DPR/invented tick controls, post-observation producer mutation immunity, XWD held-pair vectors (`E_PAIR_MISMATCH`), credit controller capacity-1/exhaustion/duplicate-ACK/inflation (`E_CREDIT`), pipe lifecycle (`E_REOPEN`, `STOP`/`END`/`EOF`/join), `w8u.action/v1` positive verbs/idempotent replay/schema refusals/verification refusals/lost-ack quarantine, zero-frame `INDETERMINATE` receipt, `DiskSinkSpy` enforcement (`E_STORAGE_LAW`), and `FocusPolicy` integration via `RegistryFocusAdapter`.
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-desktop/a1/result.json`: Single-line canonical bridge result JSON.
- `.wavemind/bridge/outbox/gemini-spark/w8u-wa-desktop/a1/report.md`: Builder execution report.

## Test output observed

Acceptance gate command run from repository root in VM:
`python3 -m unittest -v tests.test_w8u_wa_desktop_unit`
```text
test_focus_policy_bridge_with_real_session_registry (tests.test_w8u_wa_desktop_unit.W8UActionGateContractTests.test_focus_policy_bridge_with_real_session_registry) ... ok
test_schema_and_payload_refusals_before_actuator (tests.test_w8u_wa_desktop_unit.W8UActionGateContractTests.test_schema_and_payload_refusals_before_actuator) ... ok
test_valid_verbs_pointer_key_text_wait_and_idempotent_replay (tests.test_w8u_wa_desktop_unit.W8UActionGateContractTests.test_valid_verbs_pointer_key_text_wait_and_idempotent_replay) ... ok
test_verification_refusals_budget_unavailable_and_lost_ack_quarantine (tests.test_w8u_wa_desktop_unit.W8UActionGateContractTests.test_verification_refusals_budget_unavailable_and_lost_ack_quarantine) ... ok
test_zero_frame_receipt_indeterminate_and_disk_sink_spy_enforcement (tests.test_w8u_wa_desktop_unit.W8UActionGateContractTests.test_zero_frame_receipt_indeterminate_and_disk_sink_spy_enforcement) ... ok
test_frozen_schemas_magic_end_errors_and_digest_domains (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_frozen_schemas_magic_end_errors_and_digest_domains) ... ok
test_must_fail_foreign_target_stale_generation_bad_dpr_and_invented_tick (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_must_fail_foreign_target_stale_generation_bad_dpr_and_invented_tick) ... ok
test_must_fail_modality_controls_empty_semantics_discovery_only_and_truncation (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_must_fail_modality_controls_empty_semantics_discovery_only_and_truncation) ... ok
test_positive_complete_atspi_converter_and_receipt_t2_evidence (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_positive_complete_atspi_converter_and_receipt_t2_evidence) ... ok
test_positive_explicit_vision_only_policy_retains_semantic_absence_and_null_t2 (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_positive_explicit_vision_only_policy_retains_semantic_absence_and_null_t2) ... ok
test_post_observation_producer_mutation_cannot_alter_owned_data (tests.test_w8u_wa_desktop_unit.W8UDesktopAdapterAndModalityTests.test_post_observation_producer_mutation_cannot_alter_owned_data) ... ok
test_credit_controller_capacity_one_exhaustion_duplicate_ack_and_inflation (tests.test_w8u_wa_desktop_unit.XwdPairAndCreditControllerTests.test_credit_controller_capacity_one_exhaustion_duplicate_ack_and_inflation) ... ok
test_pipe_no_reopen_per_frame_and_mandatory_stop_end_eof_join (tests.test_w8u_wa_desktop_unit.XwdPairAndCreditControllerTests.test_pipe_no_reopen_per_frame_and_mandatory_stop_end_eof_join) ... ok
test_xwd_common_subset_and_same_grab_pair_vectors (tests.test_w8u_wa_desktop_unit.XwdPairAndCreditControllerTests.test_xwd_common_subset_and_same_grab_pair_vectors) ... ok

----------------------------------------------------------------------
Ran 14 tests in 0.119s (VM)

OK
```

Bound regression suites:
`python3 -m unittest tests.test_w8u_wa_desktop_unit tests.test_jq2a_m1_c1_session_registry_implementation tests.test_atspi_tree`
```text
Ran 41 tests in 0.165s (VM) — OK
```

## Limitations

- All tests and adapter verification run offline in RAM using stdlib and installed NumPy (`2.1.3`), deterministic fake monotonic clocks, in-memory pipes, and synthetic TARGET XWD/AT-SPI fixtures.
- No live X server, Xvfb daemon, D-Bus daemon, host browser, or external binary is launched; all timings reported are VM timings and all widths/limits/waves are TARGET fixtures.

## ABSENT

- Live OS/Xvfb daemon producer and external sibling wave-2 modules not yet merged into `bridge/integration` are `AUSENTE` and represented via revision-pinned `w8u-os-contract/v1` injected capabilities.
