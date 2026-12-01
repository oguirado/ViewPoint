# Builder Report: jq2b-j0-adapter-protocol / attempt a2

## Source evidence
- **PROMPT-ID**: `PROMPT-ID jq2b-j0-adapter-protocol a2 7cfcd1af7743281b`
- **Repository**: `oguirado/wender-agent` at explicit ref `bridge/integration`
- **Observed commits on `bridge/integration`**:
  - Branch HEAD at initial MCP read: `063a62f385c4a2894dd840c8da8bb9f9b95bc24c` (at branch creation: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`)
  - Task dispatch commit: `5fb54fb92c9322a85c8d0ed4673b554102b88a8a`
  - Task `observed_source_commit` in `task.json`: `5e97e71abd20f902288197b59c3436a358f8d2f3`
- **Files read at `bridge/integration` via GitHub MCP (`get_file_contents`, `list_commits`, `get_commit`)**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-adapter-protocol/a2/task.md` (blob `d621a83a1bcdb24750383b0d651fc9ecbe4d8704`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-adapter-protocol/a2/task.json` (blob `fea453b6ae1334687d58dad24ac946bd99a2b49b`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-adapter-protocol/a2/PROMPT.md`
  - `wender/state/schema.py` (blob `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, SHA-256 `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`)
  - `wender/perceive/browser.py` (blob `ee46971e3c994e9c11b8c0637961844ea3d01cf3`)
  - `wender/perceive/ax.py` (blob `c6a654f31ae493a5342b4f08b5f1d7c6c149ddb9`)
  - `tests/test_state_schema.py` (blob `acdb6895e355c6d5ec41c2a945486c035936135c`)
  - `tests/test_ax.py` (blob `8ed6c48ecb3d1184e107759d4cc50bbce7f20a46`)
  - `wender/perceive/session_registry.py` (blob `142c03c4f5d14b90d119489a43673ff8a086f93f`, commit `1aa93094bd4126d8134d2ecfb630a9594a77b703`)
  - Previous attempt branch `bridge/jq2b-j0-adapter-protocol/a1` (commit `f50e20d270bb49ba709c90d3f88df5a2602836a9`)

## Evidence answers
- **E0 (`request_index: 0`)**: `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`
  (SHA-256 of the exact bytes of `wender/state/schema.py` at ref `bridge/integration`)
- **E1 (`request_index: 1`)**: `class StateError(ValueError):`
  (Verbatim line 36 of `wender/state/schema.py` at ref `bridge/integration`, without line terminator)

## Changes
- `wender/learn/adapter_protocol.py`:
  - Fixed all four contract violations identified on the host against strict `wender/perceive/session_registry.py`:
    1. **Handle generations start at `1`**: `NeutralEpisodeAdapter` initializes `self._generation = 1` (never `0`), validates `initial_handle.generation >= 1`, and advances monotonically (`2`, `3`, `4`, ...) on each `reset()`, fencing all prior generations with `FencedGenerationError(ValueError)`.
    2. **Supported handle kinds only**: Added `SUPPORTED_HANDLE_KINDS = frozenset(schema.TARGET_KINDS)` (`{"cdp_tab", "x11_window", "xvfb_screen", "capsule", "godot_window"}`) and `default_handle_kind(source_kind)` mapping `"cdp" -> "cdp_tab"`, `"godot" -> "godot_window"`, `"atspi"/"x11" -> "x11_window"`, `"xvfb" -> "xvfb_screen"`, `"capsule" -> "capsule"`, and rejecting invented kinds such as `"cdp_window"`.
    3. **StreamSpec quota sizing**: Added `min_stream_quota_bytes(width, height, slots)` and `make_stream_spec(width, height, slots, quota_bytes)` enforcing `quota_bytes >= width * height * 3 * slots`.
    4. **Explicit `Receipt.reason`**: Added `make_receipt(action_id, handle, status, reason)` and updated `submit_t2_batch` so every `Receipt` construction explicitly passes `reason` (`None` or string).
  - **Pre-I/O capability enforcement**: Placed `self._require_capability(...)` as the very first statement in all five protocol operations (`observe_tree` -> `"tree"`, `observe_frame_digest` -> `"frame"`, `submit_t2_batch` -> `"t2"`, `read_outcomes` -> `"observer"`, `reset` -> `"reset"`) so missing capabilities raise `CapabilityError(ValueError)` before any validation or injected I/O.
  - **Lazy prerequisite provider verification**: Implemented `require_prerequisite_provider` and `verify_prerequisite_contracts` to lazily import `wender.perceive.session_registry` (and `wender.perceive.window_stream_bank` when requested), verifying identity of `Handle`, `Observation`, `FrameRef`, `Receipt`, `StreamSpec`, `StreamToken`, and raising `AusenteError("AUSENTE: ...")` when a required prerequisite provider is absent.
  - **Gate G-J0-1 AST verifier**: Implemented `verify_neutral_import_graph` to inspect module AST imports and reject any backend (`cdp`, `cdp_port`, `godot`, etc.) or sibling JQ2-B imports.

- `tests/test_jq2b_j0_adapter_protocol_implementation.py`:
  - Rebuilt and ran against the complete repository tree including `wender/perceive/session_registry.py` (first reproducing the exact 13 host `RegistryError` failures from `a1`, then verifying all 20 tests pass).
  - Updated all fixture `Handle` instances to start at `generation=1` (advancing to `2`, `3`, `4` across resets) and use supported kinds (`cdp_tab`, `godot_window`, `x11_window`).
  - Updated `StreamSpec` test fixtures to size `quota_bytes = 640 * 480 * 3 * 4 = 3686400`.
  - Added `test_all_capabilities_checked_before_injected_io` verifying with an I/O call spy (`io_log == []`) that zero injected callables execute when `tree`, `frame`, `t2`, `observer`, or `reset` is `False`.
  - Replaced the fake missing-module check in `TestPrerequisitesAndWaveContracts` with lazy imports of the real prerequisite providers (`wender.perceive.session_registry` and `wender.perceive.window_stream_bank`) that fail loudly with `AusenteError` (`AUSENTE`) when absent.
  - Added `TestNamedMutantDisagreements` verifying both the 4 contract-violation mutants and runner-executed mutations on `NeutralEpisodeAdapter` (`_check_generation_fence` and `_require_capability`).

## Test output observed
1. Reproduction of previous attempt (`a1`) against strict `wender/perceive/session_registry.py` before fix (`[VM]`):
```text
$ python3 -m unittest tests.test_jq2b_j0_adapter_protocol_implementation
..EEEEEEEEE..EE.EE
----------------------------------------------------------------------
Ran 18 tests in 0.051s [VM]

FAILED (errors=13)
```

2. Full acceptance gate after fix in the complete tree (`[VM]`):
```text
$ python3 -m unittest -v tests.test_jq2b_j0_adapter_protocol_implementation
test_negative_contrast_core_imports_cdp_port_rejected (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ01NeutralImportGraph.test_negative_contrast_core_imports_cdp_port_rejected) ... ok
test_positive_control_dependency_free_protocol_import (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ01NeutralImportGraph.test_positive_control_dependency_free_protocol_import) ... ok
test_monotonic_generation_fencing_across_multiple_resets (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ02ResetFencesOldGeneration.test_monotonic_generation_fencing_across_multiple_resets) ... ok
test_negative_contrast_same_handle_reused_after_reset_fails (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ02ResetFencesOldGeneration.test_negative_contrast_same_handle_reused_after_reset_fails) ... ok
test_positive_control_fresh_handle_plus_verified_initial_digest (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ02ResetFencesOldGeneration.test_positive_control_fresh_handle_plus_verified_initial_digest) ... ok
test_all_capabilities_checked_before_injected_io (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ04CapabilityTruthPreserved.test_all_capabilities_checked_before_injected_io) ... ok
test_negative_contrast_unavailable_capture_rejects_spurious_success (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ04CapabilityTruthPreserved.test_negative_contrast_unavailable_capture_rejects_spurious_success) ... ok
test_positive_control_unavailable_capture_yields_explicit_unsupported (tests.test_jq2b_j0_adapter_protocol_implementation.TestGateGJ04CapabilityTruthPreserved.test_positive_control_unavailable_capture_yields_explicit_unsupported) ... ok
test_holdings_outcomes_records_contract (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_holdings_outcomes_records_contract) ... ok
test_holdings_pause_command_and_closed_t2_submission (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_holdings_pause_command_and_closed_t2_submission) ... ok
test_inv_j0_1_backend_free_protocol_conformance (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_inv_j0_1_backend_free_protocol_conformance) ... ok
test_inv_j0_3_write_spy_rejects_pixel_and_receipt_leakage (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_inv_j0_3_write_spy_rejects_pixel_and_receipt_leakage) ... ok
test_inv_j0_4_launcher_evidence_establishes_capabilities_rejects_self_assertion (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_inv_j0_4_launcher_evidence_establishes_capabilities_rejects_self_assertion) ... ok
test_observe_frame_digest_approved_metadata (tests.test_jq2b_j0_adapter_protocol_implementation.TestInvariantsAndHoldingsContracts.test_observe_frame_digest_approved_metadata) ... ok
test_contract_violation_mutants_disagree (tests.test_jq2b_j0_adapter_protocol_implementation.TestNamedMutantDisagreements.test_contract_violation_mutants_disagree) ... ok
test_gate_and_invariant_mutants_disagree_via_runner (tests.test_jq2b_j0_adapter_protocol_implementation.TestNamedMutantDisagreements.test_gate_and_invariant_mutants_disagree_via_runner) ... ok
test_canonical_contracts_unchanged (tests.test_jq2b_j0_adapter_protocol_implementation.TestPrerequisitesAndWaveContracts.test_canonical_contracts_unchanged) ... ok
test_missing_prerequisite_fails_loudly_ausente (tests.test_jq2b_j0_adapter_protocol_implementation.TestPrerequisitesAndWaveContracts.test_missing_prerequisite_fails_loudly_ausente) ... ok
test_cdp_source_policy_fixture (tests.test_jq2b_j0_adapter_protocol_implementation.TestSourcePolicyFixtures.test_cdp_source_policy_fixture) ... ok
test_godot_source_policy_fixture (tests.test_jq2b_j0_adapter_protocol_implementation.TestSourcePolicyFixtures.test_godot_source_policy_fixture) ... ok

----------------------------------------------------------------------
Ran 20 tests in 0.080s [VM]

OK
```
(0 failures, 0 errors, 0 skipped, 0 expectedFailure, 0 unexpectedSuccess.)

3. Observed mutant disagreements (`[VM]`):
- **Mutant G-J0-1 (`core_imports_cdp_port` / `core_imports_godot`)**: `verify_neutral_import_graph` raised `ValueError: Gate G J0 1 / INV J0 1 violation: forbidden backend import 'wender.perceive.cdp_port'`.
- **Mutant G-J0-2 (`reset_omits_generation_fence`)**: Replacing `NeutralEpisodeAdapter._check_generation_fence` with a no-op caused `TestGateGJ02ResetFencesOldGeneration` to fail (`wasSuccessful() == False`, 2 failures on stale handle reuse).
- **Mutant G-J0-4 (`capability_check_skipped_before_io`)**: Replacing `NeutralEpisodeAdapter._require_capability` with a no-op caused `TestGateGJ04CapabilityTruthPreserved` to fail (`wasSuccessful() == False`, 3 failures/errors as injected I/O ran when capabilities were `False`).
- **Mutant INV-J0-3 (`pixel_or_receipt_leakage`)**: `WriteSpy.inspect_and_record` raised `ValueError` on `np.ndarray` pixel buffers, raw bytes > 64B, and forbidden keys (`rgb`, `raw_pixels`, `hook_receipt`, `capture_receipt`, `tree_dump`, `checkpoint_bytes`).
- **Contract Mutant A (`handle_generation_0`)**: `Handle(kind="cdp_tab", canonical_id="tab-1", generation=0)` raised `RegistryError: generation must be an integer >= 1`.
- **Contract Mutant B (`invented_kind_cdp_window`)**: `Handle(kind="cdp_window", canonical_id="tab-1", generation=1)` and `default_handle_kind("cdp_window")` raised `RegistryError` / `ValueError`.
- **Contract Mutant C (`undersized_stream_quota_1m`)**: `StreamSpec(width=640, height=480, slots=4, quota_bytes=1000000)` raised `RegistryError: stream quota insufficient for owned RGB slots`.
- **Contract Mutant D (`receipt_missing_reason`)**: `Receipt(action_id="cmd-1", handle=h, status="applied")` raised `TypeError: Receipt.__init__() missing 1 required positional argument: 'reason'`.

4. Offline source regression tests in the complete tree (`[VM]`):
```text
$ python3 -m unittest tests.test_state_schema tests.test_ax tests.test_layers tests.test_repo_conventions tests.test_jq2b_j0_episode_records_implementation
......................................................
----------------------------------------------------------------------
Ran 54 tests in 1.103s [VM]

OK
```

## Limitations
- All tests and fixtures execute offline in RAM inside the VM using Python stdlib and `numpy`; no live browser, X server, or Godot engine binary was launched.
- Timings are labeled `[VM]` and are never reported as host measurements.

## ABSENT
- Conductor admission binding: `AUSENTE` (held dispatch until proven by orchestrator).
- Separate `wender/perceive/window_stream_bank.py` module on `bridge/integration`: `AUSENTE` (`StreamSpec` and `StreamToken` are canonically provided by `wender/perceive/session_registry.py`, and missing `window_stream_bank` fails loudly as `AUSENTE` when explicitly required).
