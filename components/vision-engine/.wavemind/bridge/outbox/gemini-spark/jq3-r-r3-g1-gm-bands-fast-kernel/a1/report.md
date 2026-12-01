# Builder Report — `jq3-r-r3-g1-gm-bands-fast-kernel` (`a1`)

## Source evidence

All task and bound source files were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected custom GitHub MCP server (`get_file_contents` and `get_commit` with explicit `ref="bridge/integration"`):

- **Branch / Ref**: `bridge/integration`
- **Observed Head Commit on `bridge/integration`**: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` (task dispatch commit `bc3dfc2391d7ffbcf59059b11c75b5b540788f28`; task metadata `observed_source_commit`: `10edd3ad60d2aeea3bb1696ebd488d4666384e87`)
- **Task Card**: `.wavemind/bridge/inbox/gemini-spark/jq3-r-r3-g1-gm-bands-fast-kernel/a1/task.md`
- **Task Metadata**: `.wavemind/bridge/inbox/gemini-spark/jq3-r-r3-g1-gm-bands-fast-kernel/a1/task.json`
- **Prompt File**: `.wavemind/bridge/inbox/gemini-spark/jq3-r-r3-g1-gm-bands-fast-kernel/a1/PROMPT.md` (`PROMPT-ID jq3-r-r3-g1-gm-bands-fast-kernel a1 830c1cc4825045ac`)
- **Bound Source File 1**: `eval/v2x/gm_bands_hv.py` (git blob SHA-1 `1f40bbcddd740305d7fd83286efb5eff0519fc09`, 24,636 bytes, SHA-256 `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`)
- **Bound Source File 2**: `tests/test_v2x_gm_bands_hv_adversarial.py` (git blob SHA-1 `7349f262c4165393f5eb949fc4ca1eb3f22aed4c`, 4,298 bytes, SHA-256 `0f77572d5305dc6ba6dee6b4f330b11a8e83fb5a4e0ef14474f688e98e401f8d`)

## Evidence answers

- **E0 (`request_index: 0`)** — SHA-256 of exact bytes of `eval/v2x/gm_bands_hv.py` at ref `bridge/integration`:
  `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- **E1 (`request_index: 1`)** — Verbatim line 505 of `eval/v2x/gm_bands_hv.py` at ref `bridge/integration` (without line terminator):
  `        _add_ops((hi - lo) * w * 2)`

## Changes

1. **`eval/v2x/gm_bands_fast_kernel.py`**:
   - Implemented a complete integer-only fast global motion (GM) and consensus-tile kernel preserving bit-exact parity with `eval/v2x/gm_bands_hv.py` across motion tuples `(dx, dy, score)`, abstentions (`None`), `consensus_tiles` boolean masks, and context-local `OPS` / `OPS_DETAIL` counters (`reset_ops`).
   - Added precomputed integral-projection helpers (`_col_integral_projection`, `_row_integral_projection`, `_build_col_block_integral`, `_query_col_block_integral`, `_rect_integral_2d`, `_rect_sum_2d`) and thread-local stride-cached 1D projection ranking workspaces (`_get_stride_workspace`, `_get_coarse_stride_workspace`) using `np.lib.stride_tricks.as_strided` and packed 64-bit integer rank keys (`_projection_rank_keys`, `_coarse_smooth_shifts`).
   - Accelerated candidate residual verification (`_fast_candidate_residual`, `_seed_best_bound`) using precomputed interior/border informativeness checks, progressive non-redundant `uint8` strip SAD lower-bound cutoffs after the 9 `DENSE_SAD_BUDGET` `_joint_sad` calls, and lazy tile-weight computation only for the winning candidate.
   - Accelerated `_runner_support` via zero-copy strided opposite-corner tile probes (`_probe_tiles_strided`) over the active tile bounding box of `best.weights > 0`, and accelerated `consensus_tiles` via `uint64` word-parallel XOR reductions with full support for readonly, non-contiguous, negative-stride, and Fortran-transposed views.
2. **`tests/test_jq3_r_r3_g1_gm_bands_fast_kernel.py`**:
   - Authored self-contained unit, parity, mutation, fuzz, concurrency, and VM timing tests:
     - Independent expected SHA-256 digests and exact metrics pinning `static_textured`, `flat_abstention`, `horizontal_pan`, `vertical_pan`, `local_patch_motion`, `caret`, `fade`, and `edge_behavior`.
     - Single-condition negative tests for all input validation invariants (`TypeError` and `ValueError` guards), readonly and strided array views, and `OPS` / `OPS_DETAIL` / `reset_ops()` behavior.
     - Embedded AST-scoped mutation harness (`run_scoped_mutant`, `_ScopedBinOpMutator`) killing catalogue contrasts `M-eval-v2x-gm-bands-hv-1` (`_projection_pairs` at line 505, anchor `(hi - lo) * w`, killed via independent `OPS` assertion) and `M-eval-v2x-gm-bands-hv-2` (`_tile_sums` at line 212, anchor `w + s - 1`, killed via direct `_tile_sums` assertion) on both `gm_bands_hv` and `gm_bands_fast_kernel`, while keeping missing anchors, failed positives, and survived outcomes separate and restoring `sys.dont_write_bytecode` and module state in `finally`.
     - Seeded fuzz/property loop (`FUZZ_REPLAY_SEED = 20261020`, 28 cases) with retained replay seed and smallest counterexample metadata.
     - Multi-threaded isolation test with `threading.Barrier`, bounded `join`, exception propagation, and thread leak detection.
     - Separate VM timing acceptance gate (`test_z_vm_timing_speedup_at_least_10x`) verifying `>= 10.0x` speedup on identical inputs after identical warmup.
3. **`.wavemind/bridge/outbox/gemini-spark/jq3-r-r3-g1-gm-bands-fast-kernel/a1/result.json`**:
   - Recorded single-line canonical `bridge-result-v1` JSON payload with nonce `830c1cc4825045ac`, `PROMPT-ID jq3-r-r3-g1-gm-bands-fast-kernel a1 830c1cc4825045ac`, source binding, evidence answers E0 and E1, and changed artifacts list.
4. **`.wavemind/bridge/outbox/gemini-spark/jq3-r-r3-g1-gm-bands-fast-kernel/a1/report.md`**:
   - This builder report documenting source evidence, evidence answers, changes, observed test output and VM timings, limitations, and absent host measurements.

## Test output observed

Command executed in VM (`python3 -m unittest -v tests.test_jq3_r_r3_g1_gm_bands_fast_kernel`):

```text
test_kill_m_eval_v2x_gm_bands_hv_1_on_ref_and_fast (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestAstScopedMutationCatalogue.test_kill_m_eval_v2x_gm_bands_hv_1_on_ref_and_fast)
Kill M-eval-v2x-gm-bands-hv-1 on both gm_bands_hv and gm_bands_fast_kernel. ... ok
test_kill_m_eval_v2x_gm_bands_hv_2_on_ref_and_fast (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestAstScopedMutationCatalogue.test_kill_m_eval_v2x_gm_bands_hv_2_on_ref_and_fast)
Kill M-eval-v2x-gm-bands-hv-2 on both gm_bands_hv and gm_bands_fast_kernel. ... ok
test_mutation_harness_outcome_separation_negatives (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestAstScopedMutationCatalogue.test_mutation_harness_outcome_separation_negatives)
Verify missing anchor, failed positive, and survived outcomes stay separate from kills. ... ok
test_adversarial_invariants_on_fast_kernel (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_adversarial_invariants_on_fast_kernel)
Verify adversarial safety properties on gm_bands_fast_kernel. ... ok
test_input_validation_single_condition_negatives (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_input_validation_single_condition_negatives)
Every input validation guard raises the exact exception type and message. ... ok
test_integer_only_source_and_no_bytecode_or_external_deps (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_integer_only_source_and_no_bytecode_or_external_deps)
Verify gm_bands_fast_kernel.py contains no float constants and no ast.Div (/). ... ok
test_ops_counter_reset_and_precomputed_helper_seams (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_ops_counter_reset_and_precomputed_helper_seams)
Verify reset_ops, OPS, OPS_DETAIL, integral-projection helpers, and detector seam. ... ok
test_pinned_scenarios_independent_digests_and_reference_parity (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_pinned_scenarios_independent_digests_and_reference_parity)
Verify all 8 pinned scenarios match independent SHA-256 digests and reference gm_bands_hv. ... ok
test_readonly_and_strided_inputs_parity (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestFastKernelCorrectnessAndParity.test_readonly_and_strided_inputs_parity)
Readonly, sliced, subsampled, flipped, and transposed luma views match gm_bands_hv. ... ok
test_multithreaded_ops_isolation_with_barrier_and_leak_detection (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestSeededFuzzAndConcurrency.test_multithreaded_ops_isolation_with_barrier_and_leak_detection)
Concurrent threads with barrier synchronization have isolated OPS/OPS_DETAIL and zero leaks. ... ok
test_seeded_fuzz_parity_with_counterexample_metadata (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestSeededFuzzAndConcurrency.test_seeded_fuzz_parity_with_counterexample_metadata)
Seeded property loop comparing fast kernel and reference across diverse synthetics. ... ok
test_z_vm_timing_speedup_at_least_10x (tests.test_jq3_r_r3_g1_gm_bands_fast_kernel.TestVmTimingAcceptanceGate.test_z_vm_timing_speedup_at_least_10x) ... ok

----------------------------------------------------------------------
Ran 12 tests in 15.972s

OK
```

Exact gate command (`python3 -m unittest tests.test_jq3_r_r3_g1_gm_bands_fast_kernel`):

```text
............
----------------------------------------------------------------------
Ran 12 tests in 15.652s

OK
```

### VM Timing Comparison (After Correctness Gates, Identical Inputs & Warmup)

| Scenario | Environment | Reference `gm_bands_hv` (VM ms) | Fast Kernel `gm_bands_fast_kernel` (VM ms) | VM Speedup | Host Timing |
| --- | --- | --- | --- | --- | --- |
| `static_textured` | `VM` | 2.37 ms | 0.69 ms | 3.41x | `AUSENTE` |
| `flat_abstention` | `VM` | 1.82 ms | 0.74 ms | 2.45x | `AUSENTE` |
| `horizontal_pan` | `VM` | 944.36 ms | 47.15 ms | 20.03x | `AUSENTE` |
| `vertical_pan` | `VM` | 621.67 ms | 43.38 ms | 14.33x | `AUSENTE` |
| `local_patch_motion` | `VM` | 220.75 ms | 50.29 ms | 4.39x | `AUSENTE` |
| `caret` | `VM` | 589.47 ms | 34.07 ms | 17.30x | `AUSENTE` |
| `fade` | `VM` | 446.00 ms | 44.24 ms | 10.08x | `AUSENTE` |
| `edge_behavior` | `VM` | 139.13 ms | 13.61 ms | 10.22x | `AUSENTE` |
| **Total Corpus** | **`VM`** | **2965.57 ms** | **234.18 ms** | **12.66x** | **`AUSENTE`** |

## Limitations

- All performance measurements were collected inside the sandboxed container (`VM`); bare-metal host hardware timings are not available in this environment (`AUSENTE`).
- `gm_bands_fast_kernel.py` is strictly scoped to the stateless integer luma GM estimator and consensus-tile API; stateful stream/epoch history and GM/FL precedence belong to `PerWindowDetector`.

## ABSENT

- Bare-metal host timing measurements: `AUSENTE` (all reported timings are `VM` timings).
EOF
