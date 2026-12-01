# Builder Report: jq2a-m8-g2-browser-handles (Attempt a1)

## Source evidence

Read repository `oguirado/wender-agent` at explicit ref `bridge/integration` (observed commit `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`).
- Prompt binding: `PROMPT-ID jq2a-m8-g2-browser-handles a1 737420c7e13ed253`
- Nonce: `737420c7e13ed253`
- Task card: `.wavemind/bridge/inbox/gemini-spark/jq2a-m8-g2-browser-handles/a1/task.md`
- Task metadata: `.wavemind/bridge/inbox/gemini-spark/jq2a-m8-g2-browser-handles/a1/task.json`
- Bound source files read at ref `bridge/integration`:
  - `wender/perceive/browser.py`
  - `wender/perceive/godot.py`
  - `wender/act/godot_executor.py`
  - `wender/state/schema.py`
  - `wender/state/wender.state.v1.schema.json`
  - `tests/test_godot_t2_adapter.py`
  - `tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py`
  - `tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py`
  - `tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py`
  - `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`
  - `tests/test_jq1_a6_multiwindow_harvest.py`
  - `tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py`
  - `tests/test_fx2_f1_j5_browser_atspi_cleanup_contracts.py`
  - `tests/test_jq1_a5_state_schema_vision_kind.py`
  - `tests/test_jq1_a6_ax_release.py`
  - `tests/test_jq1_a8_schema_no_float_dict_keys.py`
  - `tests/test_jq1_a8_state_key_injectivity.py`
  - `wender/act/actor.py`
  - `wender/perceive/ax.py`
  - `wender/perceive/cdp_pipe.py`
  - `wender/perceive/cdp_port.py`

## Evidence answers

- **E0 (request_index 0)**: `243ea839adde1ba0ae42f558b00fc9fee0c4fd98c8398a7647d2f6c83e4d1410`
- **E1 (request_index 1)**: `def page_state(cdp, session_id, with_boxes=True):`

## Changes

- `wender/perceive/browser.py`:
  - Retained `page_state(cdp, session_id=None, with_boxes=True, *, handle=None, registry=None)` and `boxes(cdp, session_id=None, nodes=(), *, handle=None, registry=None)`.
  - Implemented `_resolve_session` and `_check_epoch_and_generation`: resolves explicit `Handle` via injected `SessionRegistry` and `TabManager` session mapping, corroborating session agreements.
  - Added strict validation: rejects disagreement with explicit `session_id` (`SessionDisagreementError`), rejects stale generations (`StaleGenerationError`), rejects changed epochs before returning (`EpochChangedError`), rejects closed target records, and rejects ambiguous discovery (`AmbiguousDiscoveryError`).
  - Preserved legacy single-target callers (`(cdp, session_id)` and `(cdp, session_id, nodes)`) with identical behavior.
  - Guaranteed per-tab AX cleanup (`ax.release(cdp, resolved_session)`) in `finally:` block across normal completion, construction failure, and validation failure.
  - Ensured perception takes no actor lease or focus lease and never issues focus or input commands.
  - Exported canonical frozen dataclass definitions (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`) with exact field order and immutability fallback.
- `tests/test_jq2a_m8_g2_browser_handles_implementation.py`:
  - Gate G M8 7 tests: verified two explicit handles isolate DOM, AX queries, evaluation, and finally AX cleanup with zero cross-session bleed under `FakeMultiSessionCdp`.
  - Failure cleanup: per-tab AX release verified in `finally:` on evaluation or construction exception.
  - Interleaved / concurrent execution: verified sibling isolation under concurrent execution.
  - Negative mutants: rejected shared session cursor mutant and rejected claimed focus mutant.
  - Contract and edge case tests: validated stale generation refusal, epoch changed before return refusal, explicit session_id disagreement refusal, agreeing session_id success, non-`cdp_tab` kind refusal, closed record refusal, and ambiguous discovery refusal.
  - Positive controls: validated legacy `page_state` and `boxes` callers.
  - Contract validation: verified 15 canonical records field order and immutability.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m8-g2-browser-handles/a1/result.json`: Bridge result descriptor.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m8-g2-browser-handles/a1/report.md`: Builder execution report.

## Test output observed

Acceptance gate:
`python3 -m unittest -v tests.test_jq2a_m8_g2_browser_handles_implementation`
```text
test_boxes_helper_explicit_handle_isolation (tests.test_jq2a_m8_g2_browser_handles_implementation.TestBrowserHandlesGateGM87.test_boxes_helper_explicit_handle_isolation) ... ok
test_finally_cleanup_on_construction_failure (tests.test_jq2a_m8_g2_browser_handles_implementation.TestBrowserHandlesGateGM87.test_finally_cleanup_on_construction_failure) ... ok
test_interleaved_sibling_isolation_concurrent (tests.test_jq2a_m8_g2_browser_handles_implementation.TestBrowserHandlesGateGM87.test_interleaved_sibling_isolation_concurrent) ... ok
test_two_explicit_handles_isolate_dom_ax_and_finally_cleanup (tests.test_jq2a_m8_g2_browser_handles_implementation.TestBrowserHandlesGateGM87.test_two_explicit_handles_isolate_dom_ax_and_finally_cleanup) ... ok
test_canonical_record_types_and_fields (tests.test_jq2a_m8_g2_browser_handles_implementation.TestCanonicalRecordsContract.test_canonical_record_types_and_fields) ... ok
test_agreement_with_explicit_session_id_succeeds (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_agreement_with_explicit_session_id_succeeds) ... ok
test_refuse_ambiguous_discovery (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_ambiguous_discovery) ... ok
test_refuse_changed_epoch_before_returning (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_changed_epoch_before_returning) ... ok
test_refuse_closed_target_record (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_closed_target_record) ... ok
test_refuse_disagreement_with_explicit_session_id (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_disagreement_with_explicit_session_id) ... ok
test_refuse_stale_generation (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_stale_generation) ... ok
test_refuse_unsupported_handle_kind (tests.test_jq2a_m8_g2_browser_handles_implementation.TestHandleValidationAndContractEdgeCases.test_refuse_unsupported_handle_kind) ... ok
test_reject_claimed_focus_mutant (tests.test_jq2a_m8_g2_browser_handles_implementation.TestNamedMutantDistinctions.test_reject_claimed_focus_mutant) ... ok
test_reject_shared_session_cursor_mutant (tests.test_jq2a_m8_g2_browser_handles_implementation.TestNamedMutantDistinctions.test_reject_shared_session_cursor_mutant) ... ok
test_legacy_boxes_without_handle (tests.test_jq2a_m8_g2_browser_handles_implementation.TestPositiveControlsLegacyCallers.test_legacy_boxes_without_handle) ... ok
test_legacy_page_state_without_handle (tests.test_jq2a_m8_g2_browser_handles_implementation.TestPositiveControlsLegacyCallers.test_legacy_page_state_without_handle) ... ok

----------------------------------------------------------------------
Ran 16 tests in 0.036s (VM)

OK
```

Regression gate:
`python3 -m unittest tests.test_jq1_a6_ax_release tests.test_ax tests.test_layers tests.test_jq2a_m8_g2_browser_handles_implementation`
```text
Ran 43 tests in 0.056s (VM) — OK
```

Tooling checks:
`python3 tools/layer_check.py` -> exit code 0
`python3 tools/reseal.py --check` -> `{"stale":[],"check":true}`

## Limitations

- Offline testing only using synthetic AX fixtures, `FakeMultiSessionCdp`, in-memory fake registries, and numpy arrays in RAM.
- No live browser binaries, X server, Godot binaries, or network operations were performed.
- All timings are VM timings.

## ABSENT

- Canonical provider module `wender.perceive.session_registry` is not yet merged on `bridge/integration`; local frozen fallback dataclasses were used per instructions.
- Real Godot executor and live Chromium connections are absent (offline sandbox execution only).
