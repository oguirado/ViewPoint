# R7 C1 parallel-perception and vision fixture repair (attempt a2)

## Decision and source binding

The repair is based on `oguirado/wender-agent` at `bridge/integration`, resolved through the GitHub connector to `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. The six bound files were read with that explicit ref and verified byte-for-byte against explicit reads at the resolved commit. Runtime dependencies and all four later protected suites were also read at an explicit ref/commit. No source from the a1 branch was used.

The submission wrapper links OpenSuperficies, but the complete attached task, its card, and its metadata consistently name wender-agent and the branch `bridge/jq3-r-r7-c1-fix-parallel-perceive-and-vis-a50174/a2`; the task-specific repository is the execution target. The card's recorded source commit `bd67d26f0495c19e326f2eb4defbb53f758e3cc2` is older than the current ref. The attachment explicitly requires the current integration source, so the observed commit above is authoritative. Its early protected-implementation wording is superseded by its a2 conductor note and exclusive write list authorizing the three production files below.

## Reproduction and repair boundaries

The untouched eight-module baseline ran 97 tests: 81 passed, 14 errored, and two were expected failures (`Ran 97 tests in 1.861s`, VM). Original fixtures used raw bytes or Frame objects where strict ndarray records were required, invented digests, constructor-invalid DPR, an incomplete fusion envelope, obsolete APIs, and an uninjected external-engine constructor. The original 37-method inventory and every pre-repair outcome are retained in the appendix; report.md preserves every non-passing traceback.

Three independent production reproductions on the untouched source also established actual defects:

| In-memory reproduction | Observed baseline outcome | Repaired outcome |
| --- | --- | --- |
| Valid observation, injected `map` returns an empty iterator | `[None]` | Bound `RUNNER_ERROR:RuntimeError:runner omitted completed result` |
| Runner returns index 0 with another target's valid PerceptionResult | Foreign target accepted with `error=None` | Bound RUNNER_ERROR for the admitted target |
| `perceive_many([object()], ...)` | RegistryError escapes while constructing the rejection | `PerceptionResult(None, None, "VALIDATION_ERROR:ObservationError:observation fields missing")` |

The authorized production repair keeps strict input constructors and existing mutation anchors. `_prepare` remains unchanged at `parallel_perceive.py:90-145`, including the exact catalogue predicates at lines 110 and 140. `_error` at line 158 delegates to a canonical error helper. `perceive_many` at line 205 binds completed results and detects omitted deliveries. `PerceptionResult` remains at `session_registry.py:289`; its narrow unbound-error validation is implemented by a helper appended after the original source. `RealVisionEngine.describe_many` at `vision_engine_real.py:432` now uses full content digests and validates typed returned bindings. All 18 source lines used by the protected mutation suites remain identical at their original coordinates.

Legacy fixture edits preserve every original assertion-call AST except three demonstrated stale pins: `fr.digest == "digest123"` becomes the actual RGB SHA-256, and two result `.epoch` reads become `.observation.epoch` for the landed PerceptionResult API. The original invalid-DPR `assertRaises(ValueError)` is retained on the strict constructor; an additional structural-input check verifies batch VALIDATION_ERROR receipts. The c2 snapshot fixture deliberately exposes the caller's mutable array at the external boundary, then proves both that the runner changed it and that the owned snapshot stayed unchanged. J1 descriptor comparisons now contain actual fingerprint bytes and changed-frame regions.

No later test file, `vision_adapter.py`, or other protected source was edited. `FakePersistentRunner` remains an inline test collaborator; no production pool, cancellation, or drain API is invented. Missing merged dependencies now fail imports instead of being concealed by fallback dataclasses or expected failures. No unresolved external-owner production blocker or SPEC_BUG was observed in the required gate.

## Gate, deterministic properties, and mutation evidence

The exact required command is:

```sh
python3 -m unittest tests.test_jq3_r_r7_c1_fix_parallel_perceive_and_vis_a50174 tests.test_jq2a_m3_c2_parallel_perceive_implementation tests.test_jq2a_m3_j1_describe_many_windows_batch tests.test_jq2a_m3_j3_inprocess_vision_worker_pool tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align tests.test_jq3_r_r1_j06_mutkill_parallel_perceive tests.test_jq3_r_r1_j11_mutkill_session_registry tests.test_jq3_r_r4_j03_session_registry_concurrent_f1945f tests.test_jq3_r_r5_g1_multiwin_perception_audit
```

Observed final output (VM):

```text
..............................................................................................................
----------------------------------------------------------------------
Ran 110 tests in 2.215s

OK
```

This is 13 new outer tests plus the 97 existing tests. The new original-method gate additionally executes all 37 original methods internally by exact loader ID. It separately asserts empty failures, errors, skips, expected failures, and unexpected successes, compares changed/added/removed helpers against the pre-edit digest inventory, and conservatively reruns every consumer of changed shared fixtures.

| Domain | Seed | Measured cases / schedules in the successful VM gate |
| --- | ---: | ---: |
| Issued immutable RGB, content digest and owned state snapshot | 10813812 (`0xA50174`) | 64 |
| Changed frames, per-window DPR, ordering and temporal isolation | 10813813 | 64 |
| Malformed external inputs, typed receipts and healthy sibling preservation | 10813814 | 64 |
| Controlled completion order and partial delivery failure | 10813815 plus schedule index | 32 |
| Symmetric pixel-argument swap | 10813816 | 64 distinct frame pairs |

The 32 delivery schedules use two worker threads and one controller, a barrier, controlled Events, two-second waits, bounded joins, and leaked-thread failure. Worker release and completion order are deliberately controlled; this is a delivery-order/failure-isolation test, not a claim of exhaustive overlapping race exploration. The later protected suites retain their existing registry/concurrency coverage.

Each random domain generates exactly 64 valid base fixtures with seeded stdlib random. On an assertion failure, shrinking repeats a declared validity-preserving reduction set to a fixed point, with at most 32 attempts; exhaustion is reported as incomplete. Failure output includes seed, case, and minimized fixture. No domain case failed, so no domain shrinking was needed. Separate synthetic controls verify a three-attempt interacting reduction and explicit one-attempt budget exhaustion.

| Mutation | Exact selected source / selector | Control | Observed disposition |
| --- | --- | --- | --- |
| M-wender-perceive-parallel-perceive-1 | `_prepare` digest BoolOp, exact original multiline source, selector `op`, O: Or to And | Same rejection assertion passes on real source | KILLED by semantic AssertionError |
| M-wender-perceive-parallel-perceive-2 | `_prepare` state-handle Compare, exact original source, selector `ops[0]`, O: NotEq to Eq | Same rejection assertion passes on real source | KILLED by semantic AssertionError |
| Non-catalogue S-symmetric-pixel-pair | `FakeVisionEngine.changed_regions`, exact `zip(prev_data[start:end], cur_data[start:end])`, first two distinct non-starred positional arguments | 64 deterministic pairs pass | EQUIVALENT; never counted as a kill |

The equivalence argument is algebraic: `abs(a-b) == abs(b-a)` for every channel. Swapping only the two zip inputs preserves each tile total, threshold decision, connected component and region. For both catalogue obligations, the minimal declared RGB fixture is 1 x 1 x 3 uint8, fill 7, epoch 0, sequence 0, DPR 1000000; the negative probe substitutes either a 64-character incorrect digest or a different issued state handle. Seed 10813812, case 0 is recorded in subtest metadata.

The in-memory harness implements all requested O/B/D/S mappings, exact qualified scopes and structural selectors, unique-source-anchor checks, control-first execution, private-module registration before dataclass execution, module restoration in finally, and suppression of mutant bytecode. Compile/import/runtime errors, missing/ambiguous anchors, failed controls, timeouts, survivors and proved equivalents remain distinct non-kill dispositions. Synthetic harness controls deliberately exercise these statuses separately from the two catalogue results.

Independent review found and corrected two false-kill hazards before the final gate: an AssertionError raised in mutated production source is now RUNTIME_ERROR, and a BaseException-derived timeout cannot be swallowed by production `except Exception`. The exact reviewed reproductions now return RUNTIME_ERROR and TIMEOUT respectively. Neither is included in the catalogue kill count.

## Limitations and collection boundary

All tests are offline VM executions using stdlib and numpy, RAM-only frames, and injected local collaborators. No live applications, network perception, installed external vision-engine pipeline, or host-side acceptance were exercised. Timings above are VM timings, not host performance claims. The pull request is a collection artifact; only the orchestrator can accept the work. No protected external-owner blocker remains in the observed required gate.

## Pre-edit inventory and original-method execution

The inventory was captured before any source edits. Every original test class directly inherits `unittest.TestCase`; there are no class-level or inherited failure/skip decorators. Conditional method wrappers were present on seven J1 methods, two J3 methods, and four J4 methods. Two J1 wrappers actually produced expected failures in the baseline. The repaired gate executes all 37 exact original IDs through `unittest.TestLoader` and an inner `TestResult`, including every method affected by a shared helper or `setUp` change.

SHA-256 below is computed from the exact original file bytes or the original decorated function span, including its indentation and final line terminator. Each table supplies the full module prefix; append the qualified method name to form the exact loader ID.

| Original file | Exact-byte SHA-256 |
| --- | --- |
| `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` | `89e6b1caeccf551d5df6b2c61fae88c1f7418421063d0b82b711bb041c8216bd` |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `53918538266eb700bb4abcd4298a0561e4726b71a1d25ebe2e2884673ef6f0d3` |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `862f2cc37dbf8000ac3ab1ce1a72a490f39ab0a003385279873dcfe5fd05aba1` |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `4f802b4ff0e6db5c5ffbba252e692e3bc854e8920c02eab50ef9cfa805ee5577` |

### `tests.test_jq2a_m3_c2_parallel_perceive_implementation`

| Qualified method (append to module above) | Original SHA-256 | Pre-repair outcome | Conditional wrapper |
| --- | --- | --- | --- |
| `TestParallelPerceive.test_completion_reversal_preserves_input_order_and_serial_bytes` | `7e45d83ee4ac3eada1a2766efa472ef3fcb075c1c25130813076df49fd659f15` | PASS | none |
| `TestParallelPerceive.test_sibling_window_cannot_supply_predecessor` | `32f5d83c3aa0f53786242fed8d2fbdb9ef0b52fdbaa683b1f32cb3be852f3847` | PASS | none |
| `TestParallelPerceive.test_epoch_and_generation_split_temporal_sequences` | `3e980f6c8ea3687286f88b455a06fa7e8bacd1afc58b6a0513966db7966588c0` | PASS | none |
| `TestParallelPerceive.test_partial_runner_failure_keeps_completed_indices` | `ab37e9a4a616d05430b3c48f5a6d4d17b983c27f7ca9a4f9974e2595944f6f93` | PASS | none |
| `TestParallelPerceive.test_invalid_pixels_dpr_digest_and_sequences_are_typed_partial_errors` | `d90bd309780bd388bf3875004cca09e83a24c28569c8a6c94b2c99be8cc5c8c1` | ERROR | none |
| `TestParallelPerceive.test_pixels_are_owned_before_runner_executes` | `470b31f1486ce757f0fec69d7977d3c042328b8761adb19a2bc02f0d159f3292` | ERROR | none |
| `TestParallelPerceive.test_same_target_fusion_and_sibling_ax_namespace` | `27e4438780c9f37353a7c473adbd59e7484058cb6bc9a449a333da512bc54754` | PASS | none |
| `TestParallelPerceive.test_direct_fusion_fails_closed_on_target_epoch_and_dpr_mismatch` | `22ef0dbd8b90e7ad3b15ba2a123d0c32c9e1b65ca9f46db8fb5193c504a7dcba` | PASS | none |
| `TestParallelPerceive.test_runner_and_adapter_errors_are_per_item_without_disk_io` | `f0e6d30a14d00cf42978528d7c3d15459c944d53b0a3adc24e86d9d8b4ed3342` | PASS | none |

### `tests.test_jq2a_m3_j1_describe_many_windows_batch`

| Qualified method (append to module above) | Original SHA-256 | Pre-repair outcome | Conditional wrapper |
| --- | --- | --- | --- |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_healthy_control_dataclass_field_order_and_immutability` | `4d7472e30db888d9c6b13f495758c27b3dabca5d314e633e8658e865626a72d9` | ERROR | none |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_healthy_control_reverse_runner_mechanics` | `0fb3cc814d04538e8883b20976208b60329bd94b5724686be18cbf4ff3fa91ab` | PASS | none |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_healthy_control_negative_mutant_vs_positive_control` | `61cfbc962aa40b9391c0ecf1c4b0a06a83f42f6809e6054bf9893f9d800a9894` | PASS | none |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_perceive_many_reverse_completion_mixed_success` | `cae793b52388cfbd94c41ca798b2cffc382a8438fcca03a8c038a7246923f6c7` | ERROR | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'perceive_many')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_describe_windows_batch_identities_and_serial_bytes_agree` | `5bbed2f72dd3e51405e023568785e4024969684e06fd07d0cb9a099c59bed921` | EXPECTED_FAILURE | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'describe_windows')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_real_vision_engine_describe_many` | `27318080e1e42de9bbd196b8639b240469fc2694953185de9fb423997a22f078` | ERROR | `expected_failure_if_absent('wender.perceive.vision_engine_real', 'RealVisionEngine.describe_many')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_vision_bridge_screen_identities_delegates` | `e18eeea04f247d61fdb978d5be91c5dbe85d5dfcd327147d8206cf6c9580df3d` | ERROR | `expected_failure_if_absent('wender.perceive.vision_bridge', 'screen_identities')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_1_validate_contiguous_uint8_rgb_and_positive_dpr` | `522ff166aa2105c26d49a5be3c581cde1a00ec49fbc57f34c7b50a8e1ad43c95` | ERROR | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'perceive_many')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_2_temporal_sequence_target_isolation` | `b0c431c36409ce39745cf3beeee3bd73d2ad7a08b1a0eadd8ebbe78909349842` | ERROR | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'perceive_many')` |
| `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_3_worker_count_variation_preserves_descriptors` | `73ddcd79a5b45bd367e9157e76f3c2f1d0956a34ab5440f3326b6a3f4549de6c` | EXPECTED_FAILURE | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'describe_windows')` |

### `tests.test_jq2a_m3_j3_inprocess_vision_worker_pool`

| Qualified method (append to module above) | Original SHA-256 | Pre-repair outcome | Conditional wrapper |
| --- | --- | --- | --- |
| `TestInprocessVisionWorkerPool.test_record_classes_and_field_signatures` | `9be709fad58f5ace37d09c96d2d117ddf93a27080aae58470f744bc41d85976c` | PASS | none |
| `TestInprocessVisionWorkerPool.test_supported_target_kinds_validation` | `1bd0213e888ec4d92d99ca4bfd2191f3372c32fb3ee144fa9400b285b9624ac0` | PASS | none |
| `TestInprocessVisionWorkerPool.test_gate_g_m3_3_runner_reused_and_item_failure_isolated` | `599c8576838b8e7031b71b40b619cf9458e7266350d4e3d66055ab22e6fbc9e2` | PASS | none |
| `TestInprocessVisionWorkerPool.test_runner_death_marks_unfinished_items_as_errors` | `1e2deb1372e6ee39136c9d45f9f5ec5f96b28113dfbe41a7cbe8d1c8b73d0f44` | PASS | none |
| `TestInprocessVisionWorkerPool.test_negative_mutant_spawn_per_frame` | `cfcd88b773a89e42cbfdb93a05bb0c786c7a223494bbaf9470189048b5471d8d` | PASS | none |
| `TestInprocessVisionWorkerPool.test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr` | `96e66d0d3ce822af0eab600a40f2250a5b2c48989ab1b57c4c449ef7435f0eb2` | ERROR | none |
| `TestInprocessVisionWorkerPool.test_inv_m3_2_temporal_sequence_epoch_isolation` | `d55f3ad398a2473b7b45948089820e7082fb8e1d4594b4a6e30929d2a54a1c41` | PASS | none |
| `TestInprocessVisionWorkerPool.test_inv_m3_3_worker_count_variation_preserves_output_identity` | `60421f10a53be1e9b3c0b36b931044cb5e1ce6a0a5655dd2edd8b18e701d8e53` | PASS | none |
| `TestInprocessVisionWorkerPool.test_production_session_registry_export` | `9c50702d2537d6d17fcab091aee1082261fcf6c88b9ab66cd6c1a154c867f4bd` | PASS | `expected_if_no_session_registry` |
| `TestInprocessVisionWorkerPool.test_production_real_vision_engine_describe_many` | `be45c8e7b2ed16b3b706995fe9d9e41a28bcd889921e687179a892f1c4b096eb` | ERROR | `expected_if_no_describe_many` |

### `tests.test_jq2a_m3_j4_per_window_dpr_and_affordance_align`

| Qualified method (append to module above) | Original SHA-256 | Pre-repair outcome | Conditional wrapper |
| --- | --- | --- | --- |
| `TestPerWindowDprAndAffordanceAlign.test_healthy_control_per_target_dpr_fusion_coordinate_alignment` | `311b24d1e83067fb071861b155610ad2b345eddf2b4fbb5381eb92a93e364fe8` | PASS | none |
| `TestPerWindowDprAndAffordanceAlign.test_healthy_control_negative_mutant_global_dpr_misalignment` | `57b1fdb4ac5d7858ef719853ad576edd37a53ebdbe20f18f929e363e69732623` | PASS | none |
| `TestPerWindowDprAndAffordanceAlign.test_healthy_control_positive_dpr_validation` | `59c98a6ebc386f15ceed94ac2fe1ff375bcf6b2b6c30382c4414d92cacb04bfb` | PASS | none |
| `TestPerWindowDprAndAffordanceAlign.test_healthy_control_resize_and_geometry_epoch_transition` | `51e43e4d253a3b74c332e279d987def9973604646d16ce1b7859dd848dee7f1b` | PASS | none |
| `TestPerWindowDprAndAffordanceAlign.test_contract_perceive_many_per_target_dpr_and_affordance_alignment` | `804893572e781aa137d50d990e738d54245e819ebad56e8957ee6f714b4dcf44` | ERROR | `expected_failure_if_absent('wender.perceive.parallel_perceive', 'perceive_many')` |
| `TestPerWindowDprAndAffordanceAlign.test_contract_vision_bridge_screen_identities_delegation` | `178fdbd61d3ac40e78a5d4ed67e6181e3f35bf240a200eaa85e2083bc0cc0464` | ERROR | `expected_failure_if_absent('wender.perceive.vision_bridge', 'screen_identities')` |
| `TestPerWindowDprAndAffordanceAlign.test_contract_fuse_regions_handle_epoch_and_stale_refusal` | `3fdc144b64c7a95c6717732cbc4c717c5fe51953eb6778deee0ee112d8848e42` | ERROR | `expected_failure_if_absent('wender.perceive.vision_adapter', 'fuse_regions_handle_epoch')` |
| `TestPerWindowDprAndAffordanceAlign.test_contract_real_vision_engine_describe_many_invariants` | `2a91f8c902b8ea1ee0c433549a83fa63ece494c6d67bec8d9924ee3cbc9da756` | ERROR | `expected_failure_if_absent('wender.perceive.vision_engine_real', 'RealVisionEngine.describe_many')` |

### Changed original methods and helpers

This comparison uses the pre-edit inventory. Removed obsolete fixture/failure-wrapper helpers are recorded explicitly. All methods in each affected module are rerun, so changes in shared helpers cannot exclude an original method from verification.

| File | Qualified function | Original SHA-256 | Current status |
| --- | --- | --- | --- |
| `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` | `observation` | `98ea224bb92cd371e397529550033f6580c07c5b3d97dbc17945aee4e6194f97` | changed |
| `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` | `TestParallelPerceive.test_invalid_pixels_dpr_digest_and_sequences_are_typed_partial_errors` | `d90bd309780bd388bf3875004cca09e83a24c28569c8a6c94b2c99be8cc5c8c1` | changed |
| `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` | `TestParallelPerceive.test_pixels_are_owned_before_runner_executes` | `470b31f1486ce757f0fec69d7977d3c042328b8761adb19a2bc02f0d159f3292` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `expected_failure_if_absent` | `278d595a8f9d33c1c8dd65f7793a35b86f2ef0d15b597bdad0b0669a5625c03b` | removed obsolete helper |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `expected_failure_if_absent.decorator` | `343488b2f18a3220dfd27765d883406b008a893089470244ca5bd18552eb6a26` | removed obsolete helper |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `create_valid_rgb` | `a2b906ccf3d1b3f70f56194c519905a88292a777403ee1d1bcfb8254fb5589e3` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_healthy_control_dataclass_field_order_and_immutability` | `4d7472e30db888d9c6b13f495758c27b3dabca5d314e633e8658e865626a72d9` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_perceive_many_reverse_completion_mixed_success` | `cae793b52388cfbd94c41ca798b2cffc382a8438fcca03a8c038a7246923f6c7` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_perceive_many_reverse_completion_mixed_success.mock_perceive` | `2b1776414622c25ae48b4ed175e8e265abf1550f0ec885efb49eddb1d4a22ca4` | removed obsolete helper |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_describe_windows_batch_identities_and_serial_bytes_agree` | `5bbed2f72dd3e51405e023568785e4024969684e06fd07d0cb9a099c59bed921` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_real_vision_engine_describe_many` | `27318080e1e42de9bbd196b8639b240469fc2694953185de9fb423997a22f078` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_vision_bridge_screen_identities_delegates` | `e18eeea04f247d61fdb978d5be91c5dbe85d5dfcd327147d8206cf6c9580df3d` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_1_validate_contiguous_uint8_rgb_and_positive_dpr` | `522ff166aa2105c26d49a5be3c581cde1a00ec49fbc57f34c7b50a8e1ad43c95` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_2_temporal_sequence_target_isolation` | `b0c431c36409ce39745cf3beeee3bd73d2ad7a08b1a0eadd8ebbe78909349842` | changed |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_2_temporal_sequence_target_isolation.side_effect` | `fd868476a32570ee5a72f8a55f385e0e5acadb697f801809cf98e177fab990c3` | removed obsolete helper |
| `tests/test_jq2a_m3_j1_describe_many_windows_batch.py` | `TestJq2aM3J1DescribeManyWindowsBatch.test_inv_m3_3_worker_count_variation_preserves_descriptors` | `73ddcd79a5b45bd367e9157e76f3c2f1d0956a34ab5440f3326b6a3f4549de6c` | changed |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `expected_if_no_session_registry` | `f5fff9f01827f916098044d97a32c79048dd14832a6a8272fcba631b1f50719b` | removed obsolete helper |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `expected_if_no_describe_many` | `8f5ebe77268444517b9482f6ca81f738dba1fc97a7967d8e1ab17299cb6e7c60` | removed obsolete helper |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `make_valid_rgb` | `a2e4966b3763638268914ab29f22c1d31218ef94cc5b5fe96acef32018e81ec8` | changed |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `TestInprocessVisionWorkerPool.test_inv_m3_1_validation_contiguous_uint8_rgb_and_dpr` | `96e66d0d3ce822af0eab600a40f2250a5b2c48989ab1b57c4c449ef7435f0eb2` | changed |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `TestInprocessVisionWorkerPool.test_production_session_registry_export` | `9c50702d2537d6d17fcab091aee1082261fcf6c88b9ab66cd6c1a154c867f4bd` | changed |
| `tests/test_jq2a_m3_j3_inprocess_vision_worker_pool.py` | `TestInprocessVisionWorkerPool.test_production_real_vision_engine_describe_many` | `be45c8e7b2ed16b3b706995fe9d9e41a28bcd889921e687179a892f1c4b096eb` | changed |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `expected_failure_if_absent` | `5d0c6f65b3d50656a6647ec9cf5d891770d43ea1785d1219b650cfca0c895f52` | removed obsolete helper |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `TestPerWindowDprAndAffordanceAlign.setUp` | `17c0dea98777622ca119a1f883904bc27fd8f08a414bacb96d36aa66d0ae1cba` | changed |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `TestPerWindowDprAndAffordanceAlign.test_contract_perceive_many_per_target_dpr_and_affordance_alignment` | `804893572e781aa137d50d990e738d54245e819ebad56e8957ee6f714b4dcf44` | changed |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `TestPerWindowDprAndAffordanceAlign.test_contract_vision_bridge_screen_identities_delegation` | `178fdbd61d3ac40e78a5d4ed67e6181e3f35bf240a200eaa85e2083bc0cc0464` | changed |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `TestPerWindowDprAndAffordanceAlign.test_contract_fuse_regions_handle_epoch_and_stale_refusal` | `3fdc144b64c7a95c6717732cbc4c717c5fe51953eb6778deee0ee112d8848e42` | changed |
| `tests/test_jq2a_m3_j4_per_window_dpr_and_affordance_align.py` | `TestPerWindowDprAndAffordanceAlign.test_contract_real_vision_engine_describe_many_invariants` | `2a91f8c902b8ea1ee0c433549a83fa63ece494c6d67bec8d9924ee3cbc9da756` | changed |

