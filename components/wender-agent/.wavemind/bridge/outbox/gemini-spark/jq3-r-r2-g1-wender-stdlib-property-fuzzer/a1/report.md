# Builder Report: jq3-r-r2-g1-wender-stdlib-property-fuzzer (a1)

## Source evidence
- **Repository**: `oguirado/wender-agent`
- **Requested ref**: `bridge/integration`
- **Observed HEAD commit at ref `bridge/integration`**: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` (branch creation commit `5a2644e752ebf5551705ab8205bef4f6eecd2a11`; dispatch commit `594ab01aabfaccedd4c24dc31da9df611be05f07`; `task.json` `observed_source_commit`: `45fe7d59cf05a87ff0f2684c1b8383286b492cbd`)
- **Prompt binding**: `PROMPT-ID jq3-r-r2-g1-wender-stdlib-property-fuzzer a1 2e963354fa4305ea`
- **Files read at `bridge/integration` via GitHub MCP (`get_file_contents`, `list_commits`, `get_commit`)**:
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r2-g1-wender-stdlib-property-fuzzer/a1/task.md` (blob `ad5b59c55c4b85b9e26a654ffce5551cb66670a3`)
  - `.wavemind/bridge/inbox/gemini-spark/jq3-r-r2-g1-wender-stdlib-property-fuzzer/a1/task.json` (blob `3c64fd14c7ce74ee8ae911adc06025c6ef9ae66d`)
  - `wender/state/schema.py` (blob `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, 16792 bytes)
  - `wender/act/coordinates.py` (blob `e9f0d13cc61f50b10f8078b030bce6ba225630fc`, 5542 bytes)
  - `wender/state/diff.py` (blob `a00606760d6679bf89e03dbaeb307130e1aa5503`, 3577 bytes)
  - `tests/test_state_schema.py` (blob `acdb6895e355c6d5ec41c2a945486c035936135c`)
  - `tests/test_jq2a_m8_g1_descriptor_schema_implementation.py` (blob `9c794243a41a295307a6e00ed177f81f7e6e4aab`)

## Evidence answers
- **E0 (`request_index: 0`)** — SHA-256 of `wender/state/schema.py` at ref `bridge/integration`:
  `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`
- **E1 (`request_index: 1`)** — Verbatim line 335 of `wender/state/schema.py` at ref `bridge/integration`:
  `        if not isinstance(n["role"], str) or not isinstance(n["name"], str):`

## Changes
1. **`wender/learn/property_fuzzer.py`**:
   - Implemented a zero-dependency 64-bit `SplitMix64` generator (`mix64`, `splitmix64_next`) and `SeedTree` providing deterministic domain labels (`DOMAINS = ("ui_tree", "bbox", "dpr_scale", "action_sequence")`) and order-independent stable child seeds (`child`, `domain`, `case`).
   - Added stdlib seeded domain generators (`generate_ui_tree`, `generate_bbox`, `generate_dpr_scale`, `generate_action_sequence`), strict domain validators (`is_valid_ui_tree`, `is_valid_bbox`, `is_valid_dpr_scale`, `is_valid_action_sequence`), and `run_domain_campaign` targeting 64 valid cases per domain (`FuzzerBudgetExhausted` on budget exhaustion).
   - Implemented `hierarchical_shrink` bounded to at most 32 validity-preserving shrink attempts, shrinking sequence length, subtree size, and coordinate/DPR/string magnitudes while preserving the original validity class and failing predicate and returning reproducible `CounterexampleMetadata`.
   - Added `require_future_collaborator` to block lazily with `AUSENTE` when any unmerged sibling module is requested.
2. **`wender/state/schema_metamorphic_fuzzer.py`**:
   - Implemented self-contained schema and diff metamorphic checks across 64 seeded valid cases per invariant (`node_permutation`, `dpr_scaling`, `subtree_pruning`, `canonical_dumps_sha256`).
   - Implemented `permute_nodes_preserving_order`, `scale_state_dpr`, `prune_state_subtree`, `shuffle_dict_key_order`, and independent canonical JSON / caller SHA-256 verification (`independent_canonical_json`, `independent_sha256`, `caller_sha256`).
   - Implemented `shrink_metamorphic_counterexample` and `run_metamorphic_campaign` bounded to at most 32 validity-preserving shrink attempts, reporting reproducible `seed`, `invariant`, and `minimal_fixture`.
3. **`tests/test_jq3_r_r2_g1_wender_stdlib_property_fuzzer.py`**:
   - Embedded the complete in-memory AST prove harness (`MutationSpec`, `MutationProofResult`, `build_mutated_ast`, `prove_mutation`) supporting operators `O`, `B` (comparison toggle vs exact integer constant increment without cross-substitution), `D`, and `S`, with isolated in-memory module execution, `sys.modules` restoration in `finally`, no persisted mutated source or bytecode, and separate dispositions (`KILL`, `SURVIVOR`, `FAILED_CONTROL`, `MISSING_ANCHOR`, `COMPILE_OR_IMPORT_ERROR`, `TIMEOUT`, `PROVEN_EQUIVALENT`).
   - Killed catalogue mutation obligations `M-wender-state-schema-1` (`O` at `wender/state/schema.py:335` in `validate_state`) and `M-wender-state-schema-2` (`B` at `wender/state/schema.py:388` in `validate_target_descriptor`), plus additional mutations across `wender/act/coordinates.py` and `wender/state/schema.py`.
   - Added 64-case seeded property campaigns, 32-attempt hierarchical shrinking tests across all 4 domains, budget exhaustion and lazy collaborator checks, and a 4-thread / 32-schedule concurrent replay test using `Barrier`, `Event`, and 2-second bounded joins with zero leaked threads.
4. **`tests/test_jq3_r_r2_g1_schema_metamorphic.py`**:
   - Added 64-case seeded metamorphic campaigns and fault-injected shrinking tests (within 32 validity-preserving attempts) across all 4 metamorphic invariants (`node_permutation`, `dpr_scaling`, `subtree_pruning`, `canonical_dumps_sha256`).
5. **`.wavemind/bridge/outbox/gemini-spark/jq3-r-r2-g1-wender-stdlib-property-fuzzer/a1/result.json`** & **`.wavemind/bridge/outbox/gemini-spark/jq3-r-r2-g1-wender-stdlib-property-fuzzer/a1/report.md`**:
   - Outbox result and builder report deliverables.

## Test output observed
Executed in VM against reconstructed `bridge/integration`:
```text
$ python3 -m unittest tests.test_jq3_r_r2_g1_wender_stdlib_property_fuzzer
..........
----------------------------------------------------------------------
Ran 10 tests in 1.015s

OK

$ python3 -m unittest tests.test_jq3_r_r2_g1_schema_metamorphic
.....
----------------------------------------------------------------------
Ran 5 tests in 1.382s

OK

$ python3 -m unittest tests.test_jq3_r_r2_g1_wender_stdlib_property_fuzzer tests.test_jq3_r_r2_g1_schema_metamorphic
...............
----------------------------------------------------------------------
Ran 15 tests in 2.318s

OK
```
(All timings labeled VM; 0 skipped tests, 0 `expectedFailure`.)

## Limitations
- Timings (`1.015s`, `1.382s`, `2.318s`) are VM measurements on offline in-RAM fixtures using Python stdlib and `numpy`.
- Dormant fallback guard classes in `wender/state/schema.py` (lines 65-224) are shadowed at runtime when `wender.perceive.session_registry` is present and are therefore excluded from live-code mutation kills per scope instructions.

## ABSENT
- None. All bound source files, task metadata, and evidence values were read and verified at ref `bridge/integration`.
