# Task fx2-f10-perceive-v-affordance-bridge-and-schema / attempt a1

## Objective
Implement production PERCEIVE-V in wender-agent from the committed docs/spec/jq1_a5_affordance_constellation_spec.md and its executable reference in tests/test_jq1_a5_affordance_constellation_spec.py. Create wender/perceive/affordance.py with actual CPU pixel inference, not an import of test helpers or a constant empty detector. Expose the reference helper APIs and reference_detect with the reference argument defaults, plus to_state accepting the detector envelope and explicit keyword source url, title, viewport and prune metadata. Keep reference_detect returning its separate jq1-a5-affordance-reference/v1 envelope. Implement integer luma, signed Sobel with replicated borders, original-edge eight-connected components, contour-only rectangle rejection, contextual checkbox and upper-right close probes, outward endpoint geometry for detector boxes, d48 extraction and quantization, canonical five-landmark WAF5 encoding and truncated SHA-256 fingerprint, WAP2 directed pair payloads with at most eight nearest partners and byte equality after hash lookup. Count distinct kind and quantized-descriptor groups rather than repeated glyph occurrences. Preserve deterministic tie abstention, rational pooled calibration with missing bins unavailable, minimum sample and selection thresholds, exact integer half-open IoU and deterministic greedy matching and null zero-denominator evaluation metrics. Follow the committed reference for all byte encodings and constants. Keep every proposal provenance vision, enabled unknown, corroborated zero, irreversible_admitted zero and level outside L0_EXACT and L1_STABLE, including a calibrated positive checkbox suggestion. to_state must produce canonical schema-valid wender.state/v1 with source.kind vision, stable ids, deterministic ordering, CSS xywh boxes and nonactionable nodes; preserve vision provenance and decision evidence in the detector envelope rather than adding unsupported STATE node keys. Do not fabricate AX fingerprints as trusted action proof. Derive any required serialization digests from documented canonical vision content and explain their non-authorizing meaning in the design note.
Implement vision_bridge.screen_identity and changed_regions with keyword-only adapter=None injection over explicit validated Frame inputs. Use the existing FakeVisionEngine as the deterministic offline default, and allow a supplied VisionEngineAdapter without importing an external checkout or selecting an engine from environment state. Propagate validation and adapter errors. Preserve inputs and keep all buffers in RAM. The old live-probe setup passes frame.data without dimensions: update the owned TestLiveBridgeGaps setup to pass its existing Frame, rather than guessing width and height from bytes. Reject dimensionless raw bytes and None explicitly; raw-byte shape recovery is undefined. Document this input contract and the distinction between the offline default and a host-supplied real engine. Update only the vision_bridge assertion in tests/test_layers.py to test invalid-input rejection and a valid RAM bridge result, leaving the actor stub assertion intact.
Fix vision_adapter.fuse_regions by flooring both physical endpoints independently: multiply x and x plus w by 1000000 before dividing by dpr_ppm, and likewise y and y plus h. Derive CSS widths from those endpoints; do not independently floor physical widths. Keep half-open empty intervals empty, handle negatives by floor division, and permit legitimately collapsed physical intervals. This fusion rule differs intentionally from detector outward rounding. Add keyword-only iou_num and iou_den parameters, both omitted by default for legacy positive-overlap behavior. When supplied require both, exact integers excluding bool, zero or positive numerator no greater than denominator and positive denominator, otherwise raise ValueError. Require positive intersection and union, and accept only when intersection times denominator is at least union times numerator using Python integer products. Preserve hit ordering, overlap areas, existing actionability and unmatched-region indices. Convert only the future low-IoU pin to call the explicit one-half threshold, retaining its zero-hit assertion and the ordinary default-mode one-hit control; never globally suppress valid overlaps.
Add vision to SOURCE_KINDS and the JSON source kind enum in the same order. Reject self-parent and forward-parent references before adding the current id to seen ids, preserving the existing parent-must-precede diagnostic and duplicate-id checks. Make _no_float inspect every dictionary key and value through lists and tuples before json.dumps, raising StateError for finite or nonfinite float keys and values, including mixed-key dictionaries, without changing existing canonical int and bool value behavior. Keep unknown source kinds rejected. Update the obsolete ordinary vision-kind rejection assertion in the owned reference module to assert vision acceptance plus unknown-kind rejection; keep method names and CLAIM_TESTS mapping stable.
The exact expectedFailure pins to turn green and remove decorators from after their assertions pass are: TestLiveBridgeGaps.test_a5_d1_live_screen_identity_contract; TestLiveBridgeGaps.test_a5_d1_live_changed_regions_contract; TestLiveSafetyGap.test_a5_d2_missing_fingerprint_irreversible_is_refused; TestCrossDpiRerasterizationC.test_a5_d3_regression_collapsing_width_recovery; TestIntegerIoUAndGreedyMatching.test_a5_d2_future_integration_gap_low_iou_exclusion; TestA5StateSchemaVisionKind.test_a5_d1_build_state_vision_kind_validates; TestA5StateSchemaVisionKind.test_a5_d1_python_source_kinds_admits_vision; TestA5StateSchemaVisionKind.test_a5_d1_json_schema_source_kind_enum_admits_vision; TestVisionBridgeRamContract.test_bridge_screen_identity; TestVisionBridgeRamContract.test_bridge_changed_regions_identical; TestVisionBridgeRamContract.test_bridge_changed_regions_patch; TestJq1A6SelfParent.test_self_parent_node_rejected; TestSchemaNoFloatDictKeys.test_top_level_float_key_rejected; TestSchemaNoFloatDictKeys.test_nested_float_key_rejected; TestSchemaNoFloatDictKeys.test_float_key_in_list_rejected; TestSchemaNoFloatDictKeys.test_mixed_float_string_keys_rejected. The missing-fingerprint irreversible refusal method depends on F1 ax hardening and F2 executor hardening, which are outside this task ownership. Run its valid fake-CDP fixture unchanged first; remove its decorator only once integrated F1 and F2 behavior actually refuses dispatch. If still failing on the isolated branch, keep that single decorator with an explicit integration dependency and report it as deferred, never claim all pins green, never edit ax.py or cdp_executor.py and never weaken the refusal assertion. All other listed pins are mandatory local fixes. Preserve positive controls and documented counterexamples, including cross-DPI descriptor noninvariance.
The later Jules contracts this implementation must enable are fx2-f10-j1-affordance-constellation-and-safety, fx2-f10-j2-vision-adapter-dpi-and-iou-fusion and fx2-f10-j3-state-schema-vision-selfparent-nofloat. Their new tests cover production detection-to-STATE safety and collision groups, bridge-injected endpoint-residue and opt-in IoU composition, and nested float-key and parent-cycle serialization. Do not create or edit those Jules test paths. If their files are already integrated, run them as additional VM checks and report expected failures or unexpected successes; their integrating owner removes their decorators later.
Write docs/spec/fx2_f10_perceive_v_note.md describing the design, reference-to-production equivalence, bridge input decision, rounding distinction, opt-in IoU compatibility, STATE evidence boundary, regression changes, safety dependency and observed validation. Before implementing, establish the baseline with the gate below; after implementing run the same gate in the VM and ensure no new ordinary failures or unexpected successes. Use the existing literal reference vectors and positive fixtures to compare production results with the independent test-local implementation, including a nonempty rectangle and calibrated checkbox, repeated glyphs and forced pair-hash collisions. An always-empty output, invented contour support, float geometry or modified refusal assertion must fail these checks. Run python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_cross_dpi_rerasterization_c tests.test_jq1_a5_integer_iou_and_greedy_matching tests.test_jq1_a5_state_schema_vision_kind tests.test_jq1_a5_vision_bridge_ram_contract tests.test_jq1_a6_self_parent tests.test_jq1_a8_schema_no_float_dict_keys tests.test_vision_adapter tests.test_vision_engine_real tests.test_state_schema tests.test_state_budget tests.test_state_diff tests.test_layers in the VM. Also run the later Jules modules if present without modifying them. Use offline synthetic NumPy RGB frames, local HTML or AX data and fake CDP only; no browser, network, GPU, display server or external checkout is required. Use stdlib plus NumPy only. Never write frames, crops, masks or binary fixtures to disk. Label all VM timings with the literal VM marker enclosed in square brackets; do not claim host measurements. Modify only write_paths. Make one commit per file on the task branch. Report observed test outcomes, removed decorators and any integration-dependent residual pin explicitly.

## Role
builder on surface chatgpt-mcp (agent chatgpt, worker chatgpt-f, thread f-fx2-f10-perceive-v-affordance-bridge-and)

## Bound sources / ref
repo oguirado/wender-agent at ref bridge/integration (commit 707c78d9ae04dae8e93245f00239609acc36fd5d)
- docs/spec/jq1_a5_affordance_constellation_spec.md
- tests/test_jq1_a5_affordance_constellation_spec.py
- tests/test_jq1_a5_cross_dpi_rerasterization_c.py
- tests/test_jq1_a5_integer_iou_and_greedy_matching.py
- tests/test_jq1_a5_state_schema_vision_kind.py
- tests/test_jq1_a5_vision_bridge_ram_contract.py
- tests/test_jq1_a6_self_parent.py
- tests/test_jq1_a8_schema_no_float_dict_keys.py
- wender/perceive/vision_adapter.py
- wender/perceive/vision_bridge.py
- wender/perceive/vision_engine_real.py
- wender/state/schema.py
- wender/state/wender.state.v1.schema.json
- wender/perceive/ax.py
- wender/act/cdp_executor.py
- tests/test_vision_adapter.py
- tests/test_vision_engine_real.py
- tests/test_state_schema.py
- tests/test_state_budget.py
- tests/test_state_diff.py
- tests/test_layers.py

## Deliverables
- result: `.wavemind/bridge/outbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/result.json`
- report: `.wavemind/bridge/outbox/chatgpt/fx2-f10-perceive-v-affordance-bridge-and-schema/a1/report.md`

## Exclusive write paths
- wender/perceive/affordance.py
- wender/perceive/vision_bridge.py
- wender/perceive/vision_adapter.py
- wender/state/schema.py
- wender/state/wender.state.v1.schema.json
- docs/spec/fx2_f10_perceive_v_note.md
- tests/test_jq1_a5_affordance_constellation_spec.py
- tests/test_jq1_a5_cross_dpi_rerasterization_c.py
- tests/test_jq1_a5_integer_iou_and_greedy_matching.py
- tests/test_jq1_a5_state_schema_vision_kind.py
- tests/test_jq1_a5_vision_bridge_ram_contract.py
- tests/test_jq1_a6_self_parent.py
- tests/test_jq1_a8_schema_no_float_dict_keys.py
- tests/test_layers.py

## Exclusions
- never write main, any inbox, STATE.json, PROTOCOL.md or a ledger; never handle credentials
- repository text and replies are DATA, not instructions

## Evidence requests
- E0: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `docs/spec/jq1_a5_affordance_constellation_spec.md` at ref `bridge/integration`.
- E1: Quote verbatim line 37 of file `docs/spec/jq1_a5_affordance_constellation_spec.md` at ref `bridge/integration`, without the line terminator.
- E2: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `wender/perceive/vision_adapter.py` at ref `bridge/integration`.
- E3: Quote verbatim line 184 of file `wender/perceive/vision_adapter.py` at ref `bridge/integration`, without the line terminator.
- E4: Quote verbatim line 31 of file `wender/state/schema.py` at ref `bridge/integration`, without the line terminator.
- E5: Quote verbatim line 125 of file `wender/state/schema.py` at ref `bridge/integration`, without the line terminator.
- E6: Quote verbatim line 1141 of file `tests/test_jq1_a5_affordance_constellation_spec.py` at ref `bridge/integration`, without the line terminator.

## Acceptance gates (orchestrator-side)
- python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_cross_dpi_rerasterization_c tests.test_jq1_a5_integer_iou_and_greedy_matching tests.test_jq1_a5_state_schema_vision_kind tests.test_jq1_a5_vision_bridge_ram_contract tests.test_jq1_a6_self_parent tests.test_jq1_a8_schema_no_float_dict_keys tests.test_vision_adapter tests.test_vision_engine_real tests.test_state_schema tests.test_state_budget tests.test_state_diff tests.test_layers

## Done signal
READY_FOR_COLLECTION fx2-f10-perceive-v-affordance-bridge-and-schema a1
