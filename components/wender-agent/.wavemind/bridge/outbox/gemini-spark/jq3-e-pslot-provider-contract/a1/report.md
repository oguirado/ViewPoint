# Report: jq3-e-pslot-provider-contract (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed head commit `5a2644e752ebf5551705ab8205bef4f6eecd2a11`, task card base commit `a053826a21ce526921ad862e48ccf0245d27b60e`) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/jq3-e-pslot-provider-contract/a1/task.md` (blob SHA `40d7ef66a7ec8d4eb73e88df700c886cdb24b374`)
- `.wavemind/bridge/inbox/gemini-spark/jq3-e-pslot-provider-contract/a1/task.json` (blob SHA `cc157fb837794b6d54fcd3e6fc36348a263f9d87`)
- `wender/state/schema.py` (blob SHA `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, 16792 bytes)
- `wender/perceive/session_registry.py` (blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`, 23858 bytes)

PROMPT-ID: `PROMPT-ID jq3-e-pslot-provider-contract a1 641d31ec0cf16287`

## Evidence answers
- **E0 (`request_index: 0`)**: `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`
- **E1 (`request_index: 1`)**: `# @module {"id":"wa.state.schema","layer":0,"owner":"STATE","deps":[],"book":"HB-WA-a0-arch"}`

## Changes
- `wender/perceive/pslot_adapter.py`:
  - Implemented `wa.perceive.pslot_adapter` (layer 1, owner `PERCEIVE`, deps `["wa.state.schema", "wa.perceive.session_registry"]`, book `HB-WA-s1-perceive`) converting validated perception-provider elements into closed `wender.state/v1` nodes with `source.kind == "vision"` via `wender.state.schema.build_state`.
  - Preserved closed `TOP_KEYS` and `NODE_KEYS` without adding `confidence` or `frame_sha256` keys to STATE or nodes, binding all per-node confidence (`confidence_ppm`), device/CSS bounding boxes, provider identity/version, and frame SHA-256 to the exact `FrameRef` digest, `Handle`, `epoch`, `frame_seq`, and `dpr_ppm` in an immutable `EvidenceSidecar` (including `struct` + `zlib` + CRC32 binary packing/unpacking via `pack_sidecar_binary` / `unpack_sidecar_binary`) and returning an `AdaptedVisionBundle` with a verified `session_registry.Observation`.
  - Enforced strict refusals (`PslotAdapterError`, `ProviderContractRefusalError`, `ProviderIdentityError`, `ProviderCapabilityRefusalError`, `QuotaFloorRefusalError`, `FrameBindingRefusalError`, `GeometryRefusalError`, `ElementValidationRefusalError`, `AmbiguousElementRefusalError`, `PrimaryEvidenceOverrideRefusalError`) for wrong frame digests, handle/epoch/sequence/DPR mismatches, out-of-bounds geometry, `bool` or `float` coordinates/confidence, invalid roles/text/states, ambiguous element identities, and attempts to override primary structured evidence (`cdp`, `atspi`, `godot`, `bpy`).
  - Defined network-first role bindings (`Meta Muse Spark 1.3` default perceiver, `Gemini 3.8 Flash` alternative perceiver, `Gemini 4 Argon` out-of-loop judge with quota-floor refusal before transport, and `DeepSeek V4.1 Flash` not configured in `CAPABILITY_MATRIX`), `AUSENTE` sentinel for unknown capabilities/limits/tariffs requiring explicit operator configuration, `LocalHttpSeamConfig` for capped-unit hooks without evaluation dependency, and `DeterministicFakeProvider` / `DeterministicFakeTransport` in RAM.
- `tests/test_jq3_e_pslot_adapter.py`:
  - Added focused unit, seeded synthetic property (`seed=20261020` with minimal counterexample shrinking), and controlled concurrency (`threading.Barrier`, `threading.Event`, bounded waits/joins, exception propagation, and thread-leak verification) tests using lazy imports and covering passing real-module controls and single-condition negatives for every invariant.
- `.wavemind/bridge/outbox/gemini-spark/jq3-e-pslot-provider-contract/a1/result.json`: Task result record.
- `.wavemind/bridge/outbox/gemini-spark/jq3-e-pslot-provider-contract/a1/report.md`: Task report.

## Test output observed
```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests.test_jq3_e_pslot_adapter
test_ambiguous_element_identities_single_condition_negatives (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_ambiguous_element_identities_single_condition_negatives) ... ok
test_control_valid_adaptation_and_closed_state_sidecar_binding (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_control_valid_adaptation_and_closed_state_sidecar_binding) ... ok
test_controlled_concurrency_isolation_and_no_thread_leaks (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_controlled_concurrency_isolation_and_no_thread_leaks) ... ok
test_element_role_text_confidence_and_states_single_condition_negatives (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_element_role_text_confidence_and_states_single_condition_negatives) ... ok
test_frame_digest_handle_epoch_seq_and_dpr_single_condition_negatives (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_frame_digest_handle_epoch_seq_and_dpr_single_condition_negatives) ... ok
test_geometry_single_condition_negatives (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_geometry_single_condition_negatives) ... ok
test_module_exports_and_Planned_pslot_ausente_contract (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_module_exports_and_Planned_pslot_ausente_contract) ... ok
test_network_first_roles_capability_matrix_and_judge_quota_floor_refusal (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_network_first_roles_capability_matrix_and_judge_quota_floor_refusal) ... ok
test_primary_structured_evidence_precedence_and_contract_refusals (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_primary_structured_evidence_precedence_and_contract_refusals) ... ok
test_seeded_bounded_synthetic_property_cases_and_minimal_counterexample (tests.test_jq3_e_pslot_adapter.TestJq3EPslotAdapter.test_seeded_bounded_synthetic_property_cases_and_minimal_counterexample) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.921s [VM]

OK
```

## Limitations
- Runtime test timings reported above (`0.921s [VM]`) were measured inside the sandbox VM environment; physical host hardware measurements are `AUSENTE`.
- Registry, PERCEIVE-V sidecar/AX fusion (`wender/perceive/pslot_fusion.py`), and the per-flow switch (`wender/perceive/pslot_switch.py`) are outside this module scope and are not implemented here.

## ABSENT
- Host hardware runtime measurements: `AUSENTE`.
- Unmerged Wave 2 PSLOT modules (`wender/perceive/pslot_fusion.py`, `wender/perceive/pslot_switch.py`) and live provider operational capabilities, rate limits, and tariffs without explicit operator configuration: `AUSENTE`.
