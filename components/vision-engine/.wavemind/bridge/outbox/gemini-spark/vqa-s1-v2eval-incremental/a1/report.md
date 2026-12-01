# Builder Report: `vqa-s1-v2eval-incremental` (`a1`)

## Source evidence

All task files and bound source files were read via the connected GitHub MCP server (`get_file_contents` and `list_commits`) from repository `oguirado/vision-engine` passing `ref="bridge/integration"` explicitly on every read:

- **Requested ref**: `bridge/integration`
- **Observed branch head commit on `bridge/integration`**: `9637587da02809d2600a8cef0dc99b596e36a046` (task dispatch commit `0db05fcd4d0e1c0a748483e75726928e6f43ec7d`; `task.json` `observed_source_commit`: `f49b83de61edc8affc0131585c43715e620e571e`)
- **Prompt binding**: `PROMPT-ID vqa-s1-v2eval-incremental a1 c5ad671c8d468cfc`
- **Task card and metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-s1-v2eval-incremental/a1/task.md` (git blob SHA-1: `59c1ce3d981edaf3d26c7731401b3e63b5b212e4`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-s1-v2eval-incremental/a1/task.json` (git blob SHA-1: `427a1306db68a550c44b582bc301f986584eb456`)
- **Bound source files read at `bridge/integration`**:
  - `eval/v2eval/exploration.py` (git blob SHA-1: `f39a2f7f3c9b4417e328ba66c8d611ba7698ee16`, SHA-256: `803119b807d0c0c91e73dd70b5d1bd348301b342b7f04710e326e198b8022331`)
  - `eval/v2eval/run.py` (git blob SHA-1: `e0a426c835051957719eef5cf2ee521ca2d6cad6`, SHA-256: `a80a9470d3e8f1bf9f9045ffbd60a80dd6b6f61f618908e16466d6f67ff558a5`)
  - `eval/v2eval/plugins.py` (git blob SHA-1: `72c16a204080a06731a9ccd3aec7d17c5219de4d`, SHA-256: `7e7b89c19893d7e4a7c2463d58e2f56dc72fbff2f219428c0bd7c8ccba663532`)
  - `tests/test_v2eval/toy_variants.py` (git blob SHA-1: `01dc57748b41a61578d9a8eb1681b88248e0a6f7`, SHA-256: `8f204e2a62091b4c24d38da6679d2fb077dfdb798bbffaa3bd65bcde23a92760`)
  - `tests/test_v2eval/test_plugins.py` (git blob SHA-1: `b9ab95c9fbd7d11478450e3fcd1e986fd5f26f68`, SHA-256: `9e07ba5e9ab1ed4e095b1cf977f0be5b42e127b85bfae9a3b9730261986694be`)

## Evidence answers

- **E0 (`request_index: 0`)**: `803119b807d0c0c91e73dd70b5d1bd348301b342b7f04710e326e198b8022331`
- **E1 (`request_index: 1`)**: `def run_variants(scenes, specs, budget_ms):`
- **E2 (`request_index: 2`)**: `def write_leaderboard(data, out=OUT):`
- **E3 (`request_index: 3`)**: `def main():`

## Changes

- `eval/v2eval/incremental.py`: Implements crash-safe, resumable DEV variant evaluation (`run_variants_incremental`) without modifying existing files:
  - Loops variants outermost (`baseline` first, then each sorted variant including `REFERENCES`) across the chosen DEV scenes.
  - Computes baseline engine tiles once per scene and caches them in the `SCRATCH` `.tiles` and `.baseline.json` format used by `eval/v2eval/run.py:baseline_scene`, reusing the cached tiles whenever `engine_tiles_sha256` and `scene_id` match.
  - After each finished scene of a variant, appends one JSON line to `DIR/rows.jsonl` (`schema="vqa.v2eval-row/v1"`) with keys `variant`, `scene_id`, `status`, `error`, `row`, `false_relabels`, `static_jitter_tile_frames`, `python_opcodes`, `calls`, `module_sha256`, and `harness_sha256`, flushed and `os.fsync`ed.
  - Stops consuming scenes immediately when a variant `FAILS` and records that variant complete with status `FAILED`.
  - Writes `DIR/variant_<SAFE_NAME>.json` when a variant completes and atomically rewrites `DIR/LEADERBOARD.partial.json` and `DIR/LEADERBOARD.partial.md` (via temp file + flush + `os.fsync` + `os.replace`) from complete variants only, adding `complete_variants`, `pending_variants`, and `scenes_done` per pending variant.
  - Supports `--resume` by reading `DIR/rows.jsonl`, ignoring a truncated last line, refusing rows/partials whose `harness_sha256`, `prereg` hash, or scene list differ, skipping finished `(variant, scene)` pairs, and writing byte-identical final `LEADERBOARD.json` / `LEADERBOARD.md` / `variant_results.json` via `write_leaderboard`.
- `eval/v2eval/run_incremental.py`: CLI entrypoint (`python3 -m eval.v2eval.run_incremental --variant API=MODULE ... --quick N --frame-budget-ms MS --out DIR --resume`) enforcing DEV-only selection, `os.sched_getaffinity(0) <= {2, 3, 4}`, and sealed-source checks via `verify_source_seal` and `prereg.source_hashes()` at start and end.
- `tests/test_v2eval_incremental.py`: Unit test suite using fake DEV scenes, a stubbed `analyze` engine, and `tests.test_v2eval.toy_variants` / `bad_variants` covering:
  - Killing the run after `k` rows by raising in the loop and verifying valid partial files (`rows.jsonl`, `variant_baseline.json`, `LEADERBOARD.partial.json`, `LEADERBOARD.partial.md`).
  - Resuming with `--resume` to produce byte-identical `LEADERBOARD.json`, `LEADERBOARD.md`, and `variant_results.json` compared to both an uninterrupted incremental run and a one-shot `exploration.run_variants` + `write_leaderboard` run.
  - Verifying done `(variant, scene)` pairs and cached baseline engine tiles are not re-executed on `--resume` (and recomputed if the `.baseline.json` tile SHA mismatches).
  - Verifying failed variants stop consuming remaining scenes.
  - Tolerating a truncated last line in `rows.jsonl` on `--resume`.
  - Refusing `--resume` when `harness_sha256`, `prereg` SHA, or the scene list changes.
  - Verifying CLI taskset and source-seal enforcement.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-v2eval-incremental/a1/result.json`: Single-line JSON result envelope for this attempt.
- `.wavemind/bridge/outbox/gemini-spark/vqa-s1-v2eval-incremental/a1/report.md`: This builder report.

## Test output observed

All test timings below were taken in the sandbox VM and are labeled `VM`:

1. `python3 -m unittest tests.test_v2eval_incremental` (in VM):
```text
....
----------------------------------------------------------------------
Ran 4 tests in 28.137s (VM)

OK
```

2. `python3 -m unittest -v tests.test_v2eval_incremental tests.test_v2eval.test_plugins` (in VM):
```text
test_cli_run_incremental_checks_taskset_and_seals (tests.test_v2eval_incremental.IncrementalEvalTests.test_cli_run_incremental_checks_taskset_and_seals) ... ok
test_failed_variant_stops_consuming_scenes_and_caches_tiles_sha_verified (tests.test_v2eval_incremental.IncrementalEvalTests.test_failed_variant_stops_consuming_scenes_and_caches_tiles_sha_verified) ... ok
test_kill_after_k_rows_and_resume_matches_uninterrupted_and_oneshot (tests.test_v2eval_incremental.IncrementalEvalTests.test_kill_after_k_rows_and_resume_matches_uninterrupted_and_oneshot) ... ok
test_resume_tolerates_truncated_last_line_and_refuses_mismatched_seals (tests.test_v2eval_incremental.IncrementalEvalTests.test_resume_tolerates_truncated_last_line_and_refuses_mismatched_seals) ... ok
test_bad_consensus_import_and_constructor_are_contained (tests.test_v2eval.test_plugins.PluginContract.test_bad_consensus_import_and_constructor_are_contained) ... ok
test_each_api_loads_and_claims_without_touching_input (tests.test_v2eval.test_plugins.PluginContract.test_each_api_loads_and_claims_without_touching_input) ... ok
test_raise_malformed_and_frame_timeout_report_failed (tests.test_v2eval.test_plugins.PluginContract.test_raise_malformed_and_frame_timeout_report_failed) ... ok
test_run_records_reference_rows_and_failed_variant_without_crashing (tests.test_v2eval.test_plugins.PluginContract.test_run_records_reference_rows_and_failed_variant_without_crashing) ... ok
test_subtile_only_claims_baseline_changed (tests.test_v2eval.test_plugins.PluginContract.test_subtile_only_claims_baseline_changed) ... ok
test_vector_rejects_malformed_values (tests.test_v2eval.test_plugins.PluginContract.test_vector_rejects_malformed_values) ... ok
test_leaderboard_byte_determinism_and_failed_no_partial_score (tests.test_v2eval.test_plugins.SelectionAndBoard.test_leaderboard_byte_determinism_and_failed_no_partial_score) ... ok
test_legacy_postpasses_without_options_keeps_report_cache_path (tests.test_v2eval.test_plugins.SelectionAndBoard.test_legacy_postpasses_without_options_keeps_report_cache_path) ... ok
test_stratified_stable_exact_dev_selection_and_negative (tests.test_v2eval.test_plugins.SelectionAndBoard.test_stratified_stable_exact_dev_selection_and_negative) ... ok

----------------------------------------------------------------------
Ran 13 tests in 60.751s (VM)

OK
```

3. `python3 -m eval.gui_synth.prereg verify` (in VM):
```text
{"ok": true, "prereg_sha256": "bd3896cd5cf5379ae7230ceaba30e6f9f945a0fb6980b1a83cb8df29b179e089", "sources_tree_sha256": "ae82373118d3c3a52dda91b1ff42588bf4f8977094f8617bc47699d6e7741d5a"}
```

## Limitations

- All test executions and wall-clock durations (`28.137s (VM)` and `60.751s (VM)`) were observed in the builder's sandbox VM environment rather than on the target host hardware.
- In `result.json`, `content.sha256` and each artifact's `sha256` are set to `null` as required by the result skeleton instructions.

## ABSENT

- None. All requested evidence items (`E0`–`E3`) and bound source files at ref `bridge/integration` were established directly from the repository via the GitHub MCP server.
