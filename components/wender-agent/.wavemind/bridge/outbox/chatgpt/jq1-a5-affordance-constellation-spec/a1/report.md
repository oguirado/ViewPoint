# JQ1 A5 affordance constellation reference — collection report

## Source evidence

- PROMPT-ID jq1-a5-affordance-constellation-spec a1 aab62ac753cdd49b
- Repository: `oguirado/wender-agent`.
- Requested and explicitly read ref: `bridge/integration`.
- Observed source commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`. The GitHub connector resolved this ref before reads and returned the same commit after retrieval.
- Read `.wavemind/bridge/inbox/chatgpt/jq1-a5-affordance-constellation-spec/a1/task.md` and `task.json` first, then all eight bound source paths. Every GitHub file read supplied the ref explicitly.
- Metadata discrepancy: the task card/metadata record `3d9a4da823936d96588cf15a7e94bf9250fc2ed5`. The attached instruction requires the current explicit ref, so the actual observed commit above governs this change. No source claim is taken from the default branch.
- `vision_adapter.py` was fetched as both UTF-8 and base64. E0 was computed from the decoded exact bytes. The Git object SHA-1 of every materialized source file was verified against the connector's blob SHA before VM use.
- One local source snapshot at `/workspace/scratch/97b0b0b89356/wender-agent` supplied the repository root for offline tests. It contains the eight unmodified bound files and five unmodified package initializers read through the connector (`wender/__init__.py`, `wender/perceive/__init__.py`, `wender/state/__init__.py`, `wender/act/__init__.py`, `tests/__init__.py`). It is a minimal MCP-materialized snapshot, not a full repository clone. No second repository checkout or external vision-engine checkout was used.
- Before any repository write, this session verified connector capabilities for explicit-ref file reads, branch creation from a commit, explicit-branch per-file creation/update, and opening a pull request. `github_create_branch` confirmed creation of `bridge/jq1-a5-affordance-constellation-spec/a1` from the observed commit.

Bound source blob identifiers, as returned by the connector:

| Source path | Git blob SHA-1 |
|---|---|
| `wender/perceive/vision_adapter.py` | `b9f0ec10e4a9238663d16730d8cf610ca765d170` |
| `wender/perceive/vision_bridge.py` | `a34a83a6be2bec0832a8b78966a3996ef3d56a40` |
| `wender/perceive/vision_engine_real.py` | `bbd07d2e68e65fa24019bb4287091496cb74aa99` |
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `wender/state/schema.py` | `810bd9821ee1a0c02a511d710b15a547e4def340` |
| `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md` | `277e1c504846dfd9b1c3f66a433e3572a4e379f5` |
| `tests/test_vision_adapter.py` | `1a31059c21265d77ca615d82450d5ccbf3ae77d7` |

The spec cites concrete current code, not the older document's stale executor statement. Current `cdp_executor.py:229–250` checks ties and initial/fresh L0/L1. The unresolved issue is missing-fingerprint established L0 at `ax.py:268–272`, combined with a gate that does not independently check that proof. `vision_bridge.py:12–18` remains a stub; the separate `vision_engine_real.py` adapter exists and was read but not invoked.

## Evidence answers

- E0, request_index 0, exact-byte SHA-256 of `wender/perceive/vision_adapter.py`:

```text
b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c
```

- E1, request_index 1, verbatim line 12 of `wender/perceive/vision_bridge.py`, without its line terminator:

```text
def screen_identity(frame_rgb):
```

- E2, request_index 2, verbatim line 298 of `wender/perceive/ax.py`, without its line terminator:

```text
def level_allows_irreversible(level):
```

## Changes

| Allowed path | Purpose |
|---|---|
| `tests/test_jq1_a5_affordance_constellation_spec.py` | Complete proposed test-local integer reference and adversarial RAM fixtures: luma/Sobel, original contour support, contextual hints, explicit d48 and hash bytes, five-node ordering, bounded/de-aliased votes, endpoint normalization, calibration, selective metrics, serialization, safety, and narrow live-gap probes. |
| `docs/spec/jq1_a5_affordance_constellation_spec.md` | Source-grounded status and complete proposed contract, all five required AUSENTE entries, limitations, and eighteen claim rows mapping all twenty-nine test methods to future vision_adapter, vision_bridge, and affordance_adversarial consumers. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a5-affordance-constellation-spec/a1/report.md` | This source/evidence/change/test/limitation record. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a5-affordance-constellation-spec/a1/result.json` | Exact bridge-result-v1 identifiers, nonce, observed commit, evidence answers, and all four artifact paths; hash fields remain null. |

No production module is changed. The authorized change is a reference specification and executable harness. Each of the four files is to be collected from one explicit-branch per-file commit in the single task pull request.

Review found and corrected two reference edge cases before collection: outward scaling now preserves empty axes, and pooled calibration retains populated score membership so an unobserved internal score remains unavailable. The integrated positive checkbox fixture demonstrates that safety is exercised after actual pixel proposal/matching/selection, in addition to the structured positive control.

## Test output observed

Environment: Python `3.12.14`, NumPy `2.3.5`, CPU VM. All test frames and crops stayed in RAM. Bytecode writes were disabled via `PYTHONDONTWRITEBYTECODE=1` (or `-B` for an independent review probe). Times below are **VM** unittest runtimes, not detector benchmarks and never MEASURED production performance.

### Required command

From the repository root `/workspace/scratch/97b0b0b89356/wender-agent`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq1_a5_affordance_constellation_spec
```

Observed output:

```text
..................xxx........
----------------------------------------------------------------------
Ran 29 tests in 0.465s

OK (expected failures=3)
```

Exit code: 0. Twenty-six ordinary tests passed; three narrow expected failures are retained:

1. A5-D1 `test_a5_d1_live_screen_identity_contract`: the live bridge reports the exact documented v0 stub.
2. A5-D1 `test_a5_d1_live_changed_regions_contract`: the live bridge reports the exact documented v0 stub.
3. A5-D2 `test_a5_d2_missing_fingerprint_irreversible_is_refused`: valid AX-shaped, null-fingerprint vision evidence reaches the fake irreversible `Runtime.callFunctionOn` dispatch. No real browser/action is involved.

Imports, valid frame/node setup, and live probe execution occur outside the expected-failure test bodies. Unexpected setup errors remain ordinary errors. The ordinary reference safety harness records zero false irreversible admissions; that is a reference-fixture result and does not hide or repair A5-D2.

### Earlier targeted VM runs retained

The first run excluded only the documentation class while the spec was being written. The complete class output is preserved:

```text
test_checkbox_requires_pixel_label_context (tests.test_jq1_a5_affordance_constellation_spec.TestPixels.test_checkbox_requires_pixel_label_context) ... ok
test_close_requires_enclosing_upper_right_context (tests.test_jq1_a5_affordance_constellation_spec.TestPixels.test_close_requires_enclosing_upper_right_context) ... ok
test_input_validation_and_original_contour_counterexamples (tests.test_jq1_a5_affordance_constellation_spec.TestPixels.test_input_validation_and_original_contour_counterexamples) ... ok
test_luma_literal_vectors_and_sobel_signed_step (tests.test_jq1_a5_affordance_constellation_spec.TestPixels.test_luma_literal_vectors_and_sobel_signed_step) ... ok
test_pixel_identical_enabled_disabled_controls (tests.test_jq1_a5_affordance_constellation_spec.TestPixels.test_pixel_identical_enabled_disabled_controls) ... ok
test_d48_literal_layout_ranges_and_quantizer_boundaries (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_d48_literal_layout_ranges_and_quantizer_boundaries) ... ok
test_endpoint_normalization_and_width_counterexample (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_endpoint_normalization_and_width_counterexample) ... ok
test_five_landmarks_from_pixels_and_all_permutations (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_five_landmarks_from_pixels_and_all_permutations) ... ok
test_rerasterized_boxes_three_dpis_one_css_edge_tolerance (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_rerasterized_boxes_three_dpis_one_css_edge_tolerance) ... ok
test_eight_by_eight_pixel_grid_vs_distinct_anchors (tests.test_jq1_a5_affordance_constellation_spec.TestHashVoting.test_eight_by_eight_pixel_grid_vs_distinct_anchors) ... ok
test_hash64_and_pair_literal_byte_vectors (tests.test_jq1_a5_affordance_constellation_spec.TestHashVoting.test_hash64_and_pair_literal_byte_vectors) ... ok
test_hash_collision_is_not_a_payload_match (tests.test_jq1_a5_affordance_constellation_spec.TestHashVoting.test_hash_collision_is_not_a_payload_match) ... ok
test_pair_changes_every_input_negative_rounding_and_reversal (tests.test_jq1_a5_affordance_constellation_spec.TestHashVoting.test_pair_changes_every_input_negative_rounding_and_reversal) ... ok
test_vote_permutations_duplicates_ties_and_eight_cap (tests.test_jq1_a5_affordance_constellation_spec.TestHashVoting.test_vote_permutations_duplicates_ties_and_eight_cap) ... ok
test_abstain_unknown_role_policy_boundaries (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_abstain_unknown_role_policy_boundaries) ... ok
test_calibration_units_and_split_leakage (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_calibration_units_and_split_leakage) ... ok
test_half_open_iou_exact_boundary_and_large_integers (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_half_open_iou_exact_boundary_and_large_integers) ... ok
test_one_to_one_permutations_duplicates_and_greedy_counterexample (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_one_to_one_permutations_duplicates_and_greedy_counterexample) ... ok
test_recall_precision_unknown_abstain_and_disabled_truth (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_recall_precision_unknown_abstain_and_disabled_truth) ... ok
test_smoothed_literal_scores_count_pooling_and_cascade (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_smoothed_literal_scores_count_pooling_and_cascade) ... ok
test_zero_denominators_are_unavailable (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_zero_denominators_are_unavailable) ... ok
test_serialization_full_outputs_no_floats_and_no_vision_state_kind (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_serialization_full_outputs_no_floats_and_no_vision_state_kind) ... ok
test_valid_live_probe_setup_and_structured_control (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_valid_live_probe_setup_and_structured_control) ... ok
test_zero_false_irreversible_admissions_with_positive_control (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_zero_false_irreversible_admissions_with_positive_control) ... ok
test_a5_d1_live_changed_regions_contract (tests.test_jq1_a5_affordance_constellation_spec.TestLiveBridgeGaps.test_a5_d1_live_changed_regions_contract) ... expected failure
test_a5_d1_live_screen_identity_contract (tests.test_jq1_a5_affordance_constellation_spec.TestLiveBridgeGaps.test_a5_d1_live_screen_identity_contract) ... expected failure
test_a5_d2_missing_fingerprint_irreversible_is_refused (tests.test_jq1_a5_affordance_constellation_spec.TestLiveSafetyGap.test_a5_d2_missing_fingerprint_irreversible_is_refused) ... expected failure

----------------------------------------------------------------------
Ran 27 tests in 0.376s

OK (expected failures=3)
```

After the review corrections and added cross-DPI/integrated-safety cases, the affected classes were run again:

```text
test_cross_dpi_box_agreement_is_not_hash_or_match_invariance (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_cross_dpi_box_agreement_is_not_hash_or_match_invariance) ... ok
test_d48_literal_layout_ranges_and_quantizer_boundaries (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_d48_literal_layout_ranges_and_quantizer_boundaries) ... ok
test_endpoint_normalization_and_width_counterexample (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_endpoint_normalization_and_width_counterexample) ... ok
test_five_landmarks_from_pixels_and_all_permutations (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_five_landmarks_from_pixels_and_all_permutations) ... ok
test_rerasterized_boxes_three_dpis_one_css_edge_tolerance (tests.test_jq1_a5_affordance_constellation_spec.TestDpiDescriptor.test_rerasterized_boxes_three_dpis_one_css_edge_tolerance) ... ok
test_abstain_unknown_role_policy_boundaries (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_abstain_unknown_role_policy_boundaries) ... ok
test_calibration_units_and_split_leakage (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_calibration_units_and_split_leakage) ... ok
test_half_open_iou_exact_boundary_and_large_integers (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_half_open_iou_exact_boundary_and_large_integers) ... ok
test_one_to_one_permutations_duplicates_and_greedy_counterexample (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_one_to_one_permutations_duplicates_and_greedy_counterexample) ... ok
test_recall_precision_unknown_abstain_and_disabled_truth (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_recall_precision_unknown_abstain_and_disabled_truth) ... ok
test_smoothed_literal_scores_count_pooling_and_cascade (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_smoothed_literal_scores_count_pooling_and_cascade) ... ok
test_zero_denominators_are_unavailable (tests.test_jq1_a5_affordance_constellation_spec.TestCalibrationMetrics.test_zero_denominators_are_unavailable) ... ok
test_serialization_full_outputs_no_floats_and_no_vision_state_kind (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_serialization_full_outputs_no_floats_and_no_vision_state_kind) ... ok
test_valid_live_probe_setup_and_structured_control (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_valid_live_probe_setup_and_structured_control) ... ok
test_zero_false_irreversible_admissions_with_positive_control (tests.test_jq1_a5_affordance_constellation_spec.TestReferenceSafety.test_zero_false_irreversible_admissions_with_positive_control) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.149s

OK
```

An independent documentation-only review also ran `python3 -B -m unittest tests.test_jq1_a5_affordance_constellation_spec.TestDocumentation` and observed `Ran 1 test`, `OK`. The required full-module run above then included that UTF-8/AST mapping gate.

### Other observed failures and counterexamples

An initial attempt to transfer all read-only source copies into the VM in one shell argument failed before process creation with:

```text
exec_command failed: CreateProcess { message: "Rejected(\"Failed to create unified exec process: exec-server rejected request (-32603): Argument list too long (os error 7)\")" }
```

The source copies were then materialized in smaller groups and all blob checks passed. This was a command-size/setup transport failure, not a test failure, authorization decline, repository access failure, or failed GitHub write.

Cross-DPI review exposed a real limitation retained as an ordinary counterexample: a DPR-1 rectangle template receives five votes at DPR 1 but no pair hypothesis at DPR 1.25 or 2 for the specified rerasterized fixture, although each normalized box endpoint agrees within one CSS pixel. Half-open landmark endpoints and nominal eight-CSS-pixel patch extents are explicit; this reference does not assert descriptor/template invariance.

## Limitations

- The new detector, d48 layout, encodings, score pooling, and policy are proposed test-local reference behavior. They are not installed production APIs.
- The geometry fixtures cover DPR 1, 1.25, and 2 with one-CSS-pixel endpoint tolerance. Exact descriptor/hash equality and general cross-DPI template reuse are not established; the explicit counterexample prevents such a claim.
- Calibration counts in positive-path fixtures are fabricated contract inputs, not fitted production data. Smoothed estimates and proposed thresholds are not confidence bounds or measured accuracy. Dataset independence, held-out families, and general visual recall remain future requirements.
- Conservative proposals cover closed contours and contextual checkbox/close appearances. General borderless links, text fields without borders, scrollbars, arbitrary antialiasing, themes, occlusion, and complex overlapping controls are outside proven coverage.
- Pixel-identical enabled and disabled controls remain indistinguishable. The integrated high-confidence checkbox suggestion still has unknown enabled state and no L0/L1 provenance.
- A5-D1 and A5-D2 remain unresolved production gaps. No production safety guarantee or orchestrator acceptance is certified.
- The VM command ran against the exact imported bound sources in the single minimal snapshot, not the entire repository test suite or an external engine/browser deployment.
- No frames or crops were written to disk; no browser/network/GPU was used by the harness. GitHub interaction is solely the authorized task transport.
- The pull request is collection, not acceptance; the orchestrator runs its gate independently.

## ABSENT

**AUSENTE in the bound production sources:** production detector; d48 layout; fp_struct/hash encoding; calibration API; vision state kind. Also not established here: production affordance accuracy, deployment integration, cross-DPI descriptor invariance, live engine validation, broad visual-class coverage, calibrated operating-point guarantees, and acceptance by the orchestrator.

Evidence E0, E1, and E2 were all established from the bound bytes; none required an ABSENT answer.

