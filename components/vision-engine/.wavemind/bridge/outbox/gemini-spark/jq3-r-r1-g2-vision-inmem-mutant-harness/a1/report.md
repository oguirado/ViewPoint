# Builder Report: jq3-r-r1-g2-vision-inmem-mutant-harness (a1)

## Source evidence
Read from repository `oguirado/vision-engine` at ref `bridge/integration` (observed branch head commit `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`, source commit `3b88fa2ecc8a9a60a404d5be3fc8cddec473a51b`, dispatch commit `190d48da6974b30ca68d328a985f2baaf3888058`) via GitHub MCP `get_file_contents` and `get_commit`:
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r1-g2-vision-inmem-mutant-harness/a1/task.md` (git blob SHA `7dc4f3b1efccf289fe1c887ae449a883cae7006c`)
- `.wavemind/bridge/inbox/gemini-spark/jq3-r-r1-g2-vision-inmem-mutant-harness/a1/task.json` (git blob SHA `5f773d9fa16420d17410f3c6a734f68bd5fd4b34`)
- `eval/v2eval/postpass.py` (git blob SHA `0287657fecdc5e4301bcbeb6d84bdc4d551dad41`, SHA-256 `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805`)
- `eval/v2x/per_window_detector.py` (git blob SHA `4872165afdb5c3aeeb6dd4112c97eaf45071caf5`, SHA-256 `34a526659b19e10dd41c5d6390b1b6d3c6744bf7880fc2779a26c62e84cb7939`)
- `tests/test_v2x_gm_bands_hv.py` (git blob SHA `41442d5ac5d9f1cb34c39725273dd04fa7689191`)

Prompt binding: `PROMPT-ID jq3-r-r1-g2-vision-inmem-mutant-harness a1 e58c6b855a8e12e5`

## Evidence answers
- **E0 (`request_index: 0`)**: `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805`
- **E1 (`request_index: 1`)**: `        if (isinstance(frame_id, (bool, np.bool_))`

## Changes
- `eval/v2eval/jq3_mutation_receipts.py`: Implemented immutable, validated `VisionMutationReceipt` and `AstSiteKey` records, digest helpers (`source_digest_for_path`, `synthetic_rgb_digest`, `validate_sha256_hex`), outcome classifier (`classify_trial_outcome`), and pure receipt reducer (`reduce_vision_receipts`) enforcing `G-R1-2`, `INV-R1-1`, `INV-R1-2`, and `INV-R1-3` without any shared mutation executor or test-helper imports.
- `eval/v2eval/ast_mutation_adequacy_gate.py`: Implemented `reduce_adequacy_receipts` / `evaluate_ast_mutation_adequacy`, `AdequacyBucket`, `AdequacyGateReport`, and `ForeignSchedulerReceipt` to reduce validated receipts deterministically by module and category, reject duplicate anchors, changed digests, unknown exclusions, and failed positive controls, preserve measured denominators, and isolate foreign scheduler provenance fixtures from `vision-engine` local source kills.
- `tests/test_jq3_r_r1_g2_vision_inmem_mutant_harness.py`: Implemented the self-contained in-memory AST mutation harness (`_PrivateInMemoryHarness`) with qualified AST scope, unique containing expression, and structural selector resolution, bytecode suppression (`sys.dont_write_bytecode`), private module compilation and cleanup in `finally`, catalogue contrasts `M-eval-v2eval-postpass-1` (`eval/v2eval/postpass.py:87`) and `M-eval-v2eval-postpass-2` (`eval/v2eval/postpass.py:121`), chain/veto and detector controls, single-condition negative tests, seeded fuzz/counterexample-shrinking tests, and multithreaded barrier isolation tests.
- `tests/test_jq3_r_r1_g2_vision_adequacy.py`: Implemented focused unit tests for `eval/v2eval/ast_mutation_adequacy_gate.py` covering module/category reductions, measured denominator preservation, duplicate-anchor/changed-digest/unknown-exclusion/failed-positive rejections, foreign scheduler provenance isolation, and multithreaded input-order independence.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r1-g2-vision-inmem-mutant-harness/a1/result.json`: Recorded structured task result and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/jq3-r-r1-g2-vision-inmem-mutant-harness/a1/report.md`: Recorded builder report.

## Test output observed
Executed in VM (`VM`):
```
$ python3 -m unittest tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness tests.test_jq3_r_r1_g2_vision_adequacy -v
test_api_contracts_and_class_four_gm_target_specificity (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_api_contracts_and_class_four_gm_target_specificity) ... ok
test_catalogue_contrasts_m1_and_m2_are_killed_with_exact_bindings (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_catalogue_contrasts_m1_and_m2_are_killed_with_exact_bindings) ... ok
test_failed_positive_control_never_raises_killed_numerator (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_failed_positive_control_never_raises_killed_numerator) ... ok
test_multithreaded_harness_isolation_with_barrier_and_leak_detection (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_multithreaded_harness_isolation_with_barrier_and_leak_detection) ... ok
test_seeded_property_fuzz_loop_and_counterexample_shrinking (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_seeded_property_fuzz_loop_and_counterexample_shrinking) ... ok
test_single_condition_negatives_for_receipt_schema_and_reducer (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_single_condition_negatives_for_receipt_schema_and_reducer) ... ok
test_valid_postpass_and_detector_controls_and_distinct_outcomes (tests.test_jq3_r_r1_g2_vision_inmem_mutant_harness.TestJQ3VisionInMemMutantHarness.test_valid_postpass_and_detector_controls_and_distinct_outcomes) ... ok
test_deterministic_input_order_independence_and_multithreaded_reduction (tests.test_jq3_r_r1_g2_vision_adequacy.TestJQ3VisionAdequacyGate.test_deterministic_input_order_independence_and_multithreaded_reduction) ... ok
test_foreign_scheduler_receipts_are_provenance_fixtures_only (tests.test_jq3_r_r1_g2_vision_adequacy.TestJQ3VisionAdequacyGate.test_foreign_scheduler_receipts_are_provenance_fixtures_only) ... ok
test_module_and_category_reduction_preserves_measured_denominators (tests.test_jq3_r_r1_g2_vision_adequacy.TestJQ3VisionAdequacyGate.test_module_and_category_reduction_preserves_measured_denominators) ... ok
test_reject_duplicate_anchors_changed_digests_unknown_exclusions_and_failed_positives (tests.test_jq3_r_r1_g2_vision_adequacy.TestJQ3VisionAdequacyGate.test_reject_duplicate_anchors_changed_digests_unknown_exclusions_and_failed_positives) ... ok

----------------------------------------------------------------------
Ran 11 tests in 2.114s

OK
```

## Limitations
- Timings above were measured in the sandbox VM (`VM`); bare-metal host hardware timings are `AUSENTE`.
- Foreign scheduler receipts are validated as provenance fixtures only and excluded from local `vision-engine` mutation adequacy numerators and denominators.

## ABSENT
- Bare-metal host hardware timings: `AUSENTE`.
