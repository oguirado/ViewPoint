# FX2 F4 LEARN / REMEMBER builder report — attempt a2

## Result and delivery identity

**The exact acceptance gate passed in the VM: 225 tests, 0 failures, 2 expected failures, exit code 0.** This is builder evidence for collection. The orchestrator independently determines acceptance.

- Repository: `oguirado/wender-agent`.
- Attempt: `a2`; worker: `chatgpt-f`; role: `builder`; surface: `chatgpt-mcp`.
- Branch: `bridge/fx2-f4-learn-remember-canonical-skills/a2`.
- PR target: `bridge/integration`; resolved branch starting commit: `820b9810cb986e037f7330f5e6c80a6d6ce4e517`.
- Lease: `lease-60054bdca5be04d3`; key: `fx2-f4-learn-remember-canonical-skills.a2.chatgpt-f`; base sequence: `0`.
- Deliverables: this report and `result.json` in the a2 outbox only.
- Publication contract: 23 changed files, one contents-API commit per file, one PR, and explicit-branch readback. No a1 file is included in the artifact list.

## Source evidence

```text
PROMPT-ID fx2-f4-learn-remember-canonical-skills a2 30caef3e80fe88db
```

Nonce: `30caef3e80fe88db`.

The installed GitHub connector was inspected in this session and exposes explicit-ref file reads, branch creation from a SHA, per-file create/update on an explicit branch, and PR creation. The live `bridge/integration` ref resolved to `820b9810cb986e037f7330f5e6c80a6d6ce4e517`. The a2 task card and metadata were read first at that explicit ref. All 31 bound files were then fetched with the same explicit ref and base64 encoding. Each fetched blob ID and the Git blob hash recomputed from its decoded bytes matched the resolved commit tree. Local gate dependencies were also checked against that tree, with no mismatches or missing wender/JavaScript/tool/HyperBook files.

The a2 metadata names earlier commit `97a66e90c7b7886fefb9a969189363274b8f1213`. The explicit-ref source actually observed in this attempt governs branch creation and evidence. All 31 bound source contents are unchanged between that earlier commit and the observed a2 commit; the twelve answers below were nevertheless recomputed from the newly fetched bytes.

The source tree has no `wender/perceive/stopstate.py`. The conductor note and the user's follow-up authorize optional F1 behavior and the narrowly scoped Store read integration for a2. These specific instructions supersede the inherited general objective's read-only Store and mandatory-real-F1 wording for this attempt. Store writes remain limited to its map-key import and `_maps`; its append merge and reserved tests remain unchanged.

Bound files read:

- `wender/learn/explore.py`
- `wender/learn/replay.py`
- `wender/learn/segmenter.py`
- `wender/learn/demonstrations.py`
- `wender/remember/program_map.py`
- `wender/remember/skills.py`
- `wender/remember/store.py`
- `tests/test_jq1_a6_stop_explore.py`
- `tests/test_jq1_a8_c11_workflow_unit_promotion_and_md.py`
- `tests/test_jq1_a8_edge_canonical_dedup_and_sort.py`
- `tests/test_jq1_a8_explore_drift_reset_and_stopstate.py`
- `tests/test_jq1_a8_program_map_aliasing_and_bounds.py`
- `tests/test_jq1_a8_replay_predicates_and_min_runs.py`
- `tests/test_jq1_a8_replay_store_version_roundtrip.py`
- `tests/test_jq1_a8_segmenter_replayer_and_skill_handoff.py`
- `tests/test_jq1_a8_skills_admit_precedence_and_types.py`
- `tests/test_jq1_a8_state_key_injectivity.py`
- `docs/spec/jq1_a8_c11_skill_units_and_canonical_map_spec.md`
- `docs/spec/WA_S3_REMEMBER_CONTRACTS.md`
- `docs/spec/WA_S4_LEARN_CONTRACTS.md`
- `tests/test_explore.py`
- `tests/test_skill_replay.py`
- `tests/test_segmenter.py`
- `tests/test_remember_store.py`
- `tests/test_wa1_segmenter_pins.py`
- `tests/test_wa1_store_pins.py`
- `tests/test_layers.py`
- `tests/test_repo_conventions.py`
- `tests/test_jq1_a8_demonstrations_stubs_and_ppm_laws.py`
- `tests/test_jq1_a8_store_read_and_merge_adversarial.py`
- `tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py`

## Evidence answers

| Request | Exact answer |
| --- | --- |
| E0 — `sha256:wender/learn/explore.py` | `5cf2eea5292bd37ab6c1c104ee2288a5898235d9314199e61da87e56e1a3b8e2` |
| E1 — `sha256:wender/learn/replay.py` | `971b388126a4f188c292e8173e7863abea17029b5839faf021b9cce9f57573e6` |
| E2 — `sha256:wender/learn/segmenter.py` | `ad72dd83be8ab5a4c1ef14e9912b177d91a59ce9683e7a6060f52a26be39127d` |
| E3 — `sha256:wender/learn/demonstrations.py` | `865f8bd2add10be129c0b5bd735a8c5acd3b22ee9cc92e0a0516547a65faca1d` |
| E4 — `sha256:wender/remember/program_map.py` | `50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e` |
| E5 — `sha256:wender/remember/skills.py` | `8ceed31ad25d9bb16c5fa27bdb932ff455f139c5a1a1bd2b5b967158012c1535` |
| E6 — `sha256:wender/remember/store.py` | `87f79290276f9eaf9c516635b69c6a86d022cbc6cb80274a246884357815fa6c` |

### E7 — `line:wender/remember/program_map.py:11`

```text
def state_key(screen_fp, ax_stable_sha):
```

### E8 — `line:wender/remember/skills.py:17`

```text
def admit(skill):
```

### E9 — `line:wender/learn/replay.py:71`

```text
# @anchor:wa.learn.replay.replay_and_admit
```

### E10 — `line:wender/learn/explore.py:31`

```text
def explore(driver, program, max_steps=32, reset=None):
```

### E11 — `line:wender/learn/segmenter.py:203`

```text
def run_pipeline(frames, engine, labeler=demonstrations.label_intent,
```

## Changes

| Changed file | Purpose |
| --- | --- |
| `.wavemind/bridge/outbox/chatgpt/fx2-f4-learn-remember-canonical-skills/a2/report.md` | Provide the a2 source evidence, exact answers, per-file changes, zero-failure final gate, historical failures, retained pins, scope verification, and limitations. |
| `.wavemind/bridge/outbox/chatgpt/fx2-f4-learn-remember-canonical-skills/a2/result.json` | Provide the exact a2 one-line result schema with its nonce, lease, key, current source binding, all changed artifacts, and null digest fields. |
| `docs/spec/fx2_f4_learn_remember_note.md` | Record the applied a2 read integration, optional F1 behavior, zero-failure gate, source binding, retained pins, and the unmodified True/1 append issue. |
| `docs/spec/jq1_a8_c11_skill_units_and_canonical_map_spec.md` | Maintain historical/reference/current contracts, update a2 source binding, and document the applied legacy reader, optional F1, strict C-11 interchange, and known limits. |
| `tests/test_explore.py` | Only add the state_key import and replace the obsolete concatenated-key assertion using the same fingerprint and stable AX identity. |
| `tests/test_jq1_a6_stop_explore.py` | Retain the original real STOP expected-failure pin and name fx2-f1-perceive-wait-text-stopstate in its comment; update its stale explanatory docstring. |
| `tests/test_jq1_a8_c11_skill_units_and_canonical_map_spec.py` | Maintain 30 exact live source pins and historical coordinates alongside the document; independent reference algorithms and semantic tests stay unchanged. |
| `tests/test_jq1_a8_c11_workflow_unit_promotion_and_md.py` | Promote three passing C-11 pins; test structured admission, strict promotion/version lineage, Unicode Markdown, and malformed/canonical-envelope negatives. |
| `tests/test_jq1_a8_edge_canonical_dedup_and_sort.py` | Promote two passing complete-edge pins; add typed changed-value ordering and invalid-metadata atomicity checks. |
| `tests/test_jq1_a8_explore_drift_reset_and_stopstate.py` | Canonical key assertions, meaningful wall heading, seven ordinary receipt tests including absent-F1 behavior, and the retained real STOP pin with the named F1 comment. |
| `tests/test_jq1_a8_program_map_aliasing_and_bounds.py` | Promote four passing ownership pins; update the obsolete first-return alias characterization and cover detached duplicates/snapshots. |
| `tests/test_jq1_a8_replay_predicates_and_min_runs.py` | Promote three passing exact-run pins; test early rejection, supported expectations, and action/STATE ownership. |
| `tests/test_jq1_a8_replay_store_version_roundtrip.py` | Promote two passing version pins; test invalid prior versions and evidence preservation through unchanged Store. |
| `tests/test_jq1_a8_segmenter_replayer_and_skill_handoff.py` | Promote the verified handoff pin; test verifier lineage, contradictory evidence, copied receipts, and binary metadata rejection. |
| `tests/test_jq1_a8_skills_admit_precedence_and_types.py` | Promote four passing malformed-container pins; retain rejection precedence and explicit legacy source/verifier/version behavior. |
| `tests/test_jq1_a8_state_key_injectivity.py` | Promote two passing injectivity pins; test exact typed keys and explicit legacy normalization; retain rejection of a conflicting legacy identity at the second record. |
| `tests/test_remember_store.py` | Only add the state_key import and replace the screen:ax lookup for the same identity; retain seen == 4. |
| `wender/learn/explore.py` | Optional F1 import preserves exploration and records stopstate unavailable; installed detectors enforce initial, post-action, route-replay, and post-reset STOP boundaries, with copied metadata. |
| `wender/learn/replay.py` | Validate exact replay counts and executable checkpoints before driver calls, retain verifier evidence, allocate exact revision versions, and isolate drafts/actions/observations. |
| `wender/learn/segmenter.py` | Create complete verified legacy skill handoffs with deterministic metadata identities, real verifier lineage, strict receipts, and copied nonpixel metadata. |
| `wender/remember/program_map.py` | Typed state keys, explicit legacy spelling normalization with raw identity, complete canonical edge identity/order, strict metadata serialization, nested ownership, and snapshots. |
| `wender/remember/skills.py` | Repair admission types and precedence while preserving specified legacy behavior; add C-11 forms, promotion/version APIs, and strict canonical Markdown interchange. No map-key fields exist here to rewrite. |
| `wender/remember/store.py` | Only replace the map-key import and normalize legacy/typed node spellings and edge endpoints in _maps; preserve every other Store method and reject ambiguous identities. |

### Applied behavior

State identity uses an injective versioned encoding of exact null, Boolean, integer, and UTF-8 string components. Complete canonical edge identity and ordering include pre-state, action, post-state, and changed metadata. Method inputs and returned graph records use nested copies. The explicit legacy read helper validates a stored spelling against recorded raw fields and returns a plain typed key; it never guesses raw identity by splitting delimiters.

`Store._maps` now calls that helper and retains a temporary spelling-to-typed-key table per program. Reusing a recorded spelling for different typed identities is rejected. Edges resolve previously recorded spellings to typed endpoints. The reconstructed graph contains typed nodes and edges, without alias nodes. Loading does not rewrite the journal. The existing append/compaction implementations serialize their typed input or reconstructed map through their unchanged paths. Ambiguous or incomplete histories still require Store-owner policy.

Skill admission retains its six established rejection stages and specified legacy metadata behavior while rejecting malformed container/types cleanly. C-11 promotion validates exact support/error counters, reproduced verification and lineage, and positive version progression. Canonical Markdown interchange refuses duplicate keys, floating/nonfinite numbers, noncanonical JSON, alternate wrappers, and trailing content. Replay checks exact run counts and executable checkpoint predicates before calling a driver, preserves evidence, and allocates an exact next local version. Verified segment handoff creates complete admitted metadata with the actual verifier lineage; demonstration stubs remain unchanged.

The F1 import is optional while fx2-f1-perceive-wait-text-stopstate is absent. Normal exploration proceeds and records `"stopstate": "unavailable"`. An installed detector is checked at initial, post-action, route-replay, and post-reset observations. A true STOP is latched before later candidates, actions, observations, or resets. Errors within a present detector or its dependencies are not treated as optional absence.

### Scope verification

The read-only audit found 21 changed implementation/document/test files, all in the authorized 22 paths, plus the two a2 outbox deliverables. The Store diff changes only its program_map import and `_maps`. `append_map` and every other Store function remain byte-identical to the bound source. The demonstrations module, reserved adversarial Store suite, and both WA1 pin files are unchanged. No other outbox, inbox, protocol, state, or ledger is part of the change set.

The baseline exploration test contains only the state_key import and authorized key assertion. The baseline Store test contains only the state_key import and lookup replacement, and retains its `seen == 4` assertion. The owned legacy-collision control rejects the conflicting second record after accepting the valid first legacy record. No reserved test assertion was weakened.

## Test output observed

Tests ran offline in the VM on source materialized through the connector. Frames remained in RAM; Store diagnostics used metadata-only temporary journals. No service or frame file was used. Reported elapsed times are unittest VM observations, not production benchmarks.

### Exact prescribed command

```text
python3 -m unittest tests.test_jq1_a6_stop_explore tests.test_jq1_a8_c11_workflow_unit_promotion_and_md tests.test_jq1_a8_edge_canonical_dedup_and_sort tests.test_jq1_a8_explore_drift_reset_and_stopstate tests.test_jq1_a8_program_map_aliasing_and_bounds tests.test_jq1_a8_replay_predicates_and_min_runs tests.test_jq1_a8_replay_store_version_roundtrip tests.test_jq1_a8_segmenter_replayer_and_skill_handoff tests.test_jq1_a8_skills_admit_precedence_and_types tests.test_jq1_a8_state_key_injectivity tests.test_explore tests.test_skill_replay tests.test_segmenter tests.test_remember_store tests.test_wa1_segmenter_pins tests.test_wa1_store_pins tests.test_layers tests.test_repo_conventions tests.test_jq1_a8_demonstrations_stubs_and_ppm_laws tests.test_jq1_a8_store_read_and_merge_adversarial tests.test_jq1_a8_c11_skill_units_and_canonical_map_spec
```

### Final a2 gate — exit code 0

```text
x.....................x..........................................................................................................................................................................................................
----------------------------------------------------------------------
Ran 225 tests in 0.329s

OK (expected failures=2)
```

The final gate includes the applied Store read integration and final a2 document bindings. It has 223 ordinary passes and two expected failures, with no errors, failures, skipped tests, or unexpected successes. The three former legacy-journal validation failures now pass unchanged. `tests/test_remember_store.py` also passes.

### Remaining real F1 pins

- `tests.test_jq1_a6_stop_explore.TestJQ1A6StopExplore.test_explore_halts_on_stop_state`.
- `tests.test_jq1_a8_explore_drift_reset_and_stopstate.TestExploreDriftResetAndStopstate.test_stopstate_gating_unusual_traffic`.

Both retain `expectedFailure` with comments naming `fx2-f1-perceive-wait-text-stopstate`. The seven added receipt/observation tests are ordinary passing tests. They cover four STOP boundaries, actual optional module absence, detector failure, and malformed verdicts. They establish orchestration, not the absent real detector's accuracy. Twenty-one other original pins were promoted only after their semantic assertions passed.

### Historical runs retained for audit

| Stage | Tests | Failures | Expected failures | Status |
| --- | ---: | ---: | ---: | --- |
| Original bound snapshot | 189 | 0 | 23 | Baseline with unimplemented pins |
| a1 before optional F1 correction | 221 | 10 | 2 | Seven F1 and three Store failures |
| a1 authorized paths after optional F1/helper | 225 | 3 | 2 | Store caller still excluded |
| a1 isolated Store proposal | 225 | 0 | 2 | Proposal only at that time |
| a2 applied final change set | 225 | 0 | 2 | Current final VM gate |

Those earlier failures were kept and resolved through the authorized behavior changes. They were not hidden by skips or extra expectedFailure decorators. The earlier branch-create attempt received a transient tool-catalog refresh error; no a1 publication was confirmed. That historical error is not evidence of denied repository permission and is not the a2 result.

The earlier eight-case legacy-reader diagnostic passed against the same read implementation subsequently adopted here. It covered read-without-rewrite, typed append and compaction, mixed spellings/counts, sentinel/colon collisions, canonical-key shadowing, per-program separation, rejection precedence, and integrity checking before normalization. Its observed output is retained:

```text
test_ambiguous_sentinel_and_colon_spellings_reject_at_second_record (__main__.StoreReadCompatibility.test_ambiguous_sentinel_and_colon_spellings_reject_at_second_record) ... ok
test_field_key_count_and_endpoint_rejection_precedence (__main__.StoreReadCompatibility.test_field_key_count_and_endpoint_rejection_precedence) ... ok
test_integrity_is_checked_before_legacy_normalization (__main__.StoreReadCompatibility.test_integrity_is_checked_before_legacy_normalization) ... ok
test_legacy_load_append_and_compaction_emit_only_typed_keys (__main__.StoreReadCompatibility.test_legacy_load_append_and_compaction_emit_only_typed_keys) ... ok
test_legacy_spelling_cannot_shadow_another_canonical_identity (__main__.StoreReadCompatibility.test_legacy_spelling_cannot_shadow_another_canonical_identity) ... ok
test_mixed_record_spellings_merge_counts_and_resolve_endpoints (__main__.StoreReadCompatibility.test_mixed_record_spellings_merge_counts_and_resolve_endpoints) ... ok
test_spelling_tables_are_scoped_per_program (__main__.StoreReadCompatibility.test_spelling_tables_are_scoped_per_program) ... ok
test_typed_collisions_do_not_invent_legacy_aliases (__main__.StoreReadCompatibility.test_typed_collisions_do_not_invent_legacy_aliases) ... ok

----------------------------------------------------------------------
Ran 8 tests in 0.011s

OK
```

### Known Store True/1 append issue

The separate metadata-only probe below is outside this prescribed gate and remains a known Store-owner issue. Two append batches with identical endpoints/changes and actions containing `true` versus integer `1` retain one edge. `Store.append_map` uses Python membership equality before canonical map replay. The authorized read-path integration does not alter that predicate. This issue is documented in the implementation note and C-11 document and is deliberately not fixed.

```text
Separate metadata-only batches retained edges: 1
Retained flag types: ['bool']
Traceback (most recent call last):
  File "<stdin>", line 14, in <module>
AssertionError: Store collapsed canonically distinct bool/int edges across batches
```

### Preserved earlier failure output

The following logs describe a1 before its corrections/scope expansion, not the current a2 result.

#### a1 initial prepared gate

```text
xF.................FFFx.....................................................................F.FF....................................................................FFF......................................................
======================================================================
FAIL: test_healthy_control_explore_runs (tests.test_jq1_a6_stop_explore.TestJQ1A6StopExplore.test_healthy_control_explore_runs)
Healthy control: normal page exploration completes without triggering stopstate.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a6_stop_explore.py", line 81, in test_healthy_control_explore_runs
    self.assertTrue(driver.act_called)
AssertionError: False is not true

======================================================================
FAIL: test_candidate_actions_none_exhausts_without_dispatch (tests.test_jq1_a8_explore_drift_reset_and_stopstate.TestExploreDriftResetAndStopstate.test_candidate_actions_none_exhausts_without_dispatch)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_explore_drift_reset_and_stopstate.py", line 148, in test_candidate_actions_none_exhausts_without_dispatch
    self.assertEqual(res["stopped"], "exhausted")
AssertionError: 'dependency_blocked' != 'exhausted'
- dependency_blocked
+ exhausted


======================================================================
FAIL: test_consecutive_dead_end_resets_exactly_once (tests.test_jq1_a8_explore_drift_reset_and_stopstate.TestExploreDriftResetAndStopstate.test_consecutive_dead_end_resets_exactly_once)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_explore_drift_reset_and_stopstate.py", line 184, in test_consecutive_dead_end_resets_exactly_once
    self.assertEqual(res["stopped"], "exhausted")
AssertionError: 'dependency_blocked' != 'exhausted'
- dependency_blocked
+ exhausted


======================================================================
FAIL: test_route_replay_drift_bypasses_expected_hop_from_drifted_state (tests.test_jq1_a8_explore_drift_reset_and_stopstate.TestExploreDriftResetAndStopstate.test_route_replay_drift_bypasses_expected_hop_from_drifted_state)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_explore_drift_reset_and_stopstate.py", line 158, in test_route_replay_drift_bypasses_expected_hop_from_drifted_state
    self.assertGreaterEqual(len(steps), 4)
AssertionError: 0 not greater than or equal to 4

======================================================================
FAIL: test_budget_stop (tests.test_explore.TestExplore.test_budget_stop)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_explore.py", line 135, in test_budget_stop
    self.assertEqual(res["stopped"], "budget")
AssertionError: 'dependency_blocked' != 'budget'
- dependency_blocked
+ budget


======================================================================
FAIL: test_error_stop (tests.test_explore.TestExplore.test_error_stop)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_explore.py", line 141, in test_error_stop
    self.assertEqual(res["stopped"], "error")
AssertionError: 'dependency_blocked' != 'error'
- dependency_blocked
+ error


======================================================================
FAIL: test_full_exploration (tests.test_explore.TestExplore.test_full_exploration)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_explore.py", line 112, in test_full_exploration
    self.assertEqual(res["stopped"], "exhausted")
AssertionError: 'dependency_blocked' != 'exhausted'
- dependency_blocked
+ exhausted


======================================================================
FAIL: test_maps_edge_missing_changed_key_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_edge_missing_changed_key_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 114, in test_maps_edge_missing_changed_key_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: edge fields"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: edge fields" does not match "program_map.jsonl line 1: node key"

======================================================================
FAIL: test_maps_edge_unknown_endpoint_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_edge_unknown_endpoint_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 125, in test_maps_edge_unknown_endpoint_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: 'unknown state z:z'"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: 'unknown state z:z'" does not match "program_map.jsonl line 1: node key"

======================================================================
FAIL: test_maps_node_negative_seen_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_node_negative_seen_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 95, in test_maps_node_negative_seen_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: seen must be a non-negative integer"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: seen must be a non-negative integer" does not match "program_map.jsonl line 1: node key"

----------------------------------------------------------------------
Ran 221 tests in 0.404s

FAILED (failures=10, expected failures=2)
```

#### a1 gate with optional F1 and helper, before Store authorization

```text
x.....................x.................................................................................................................................................FFF......................................................
======================================================================
FAIL: test_maps_edge_missing_changed_key_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_edge_missing_changed_key_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 114, in test_maps_edge_missing_changed_key_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: edge fields"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: edge fields" does not match "program_map.jsonl line 1: node key"

======================================================================
FAIL: test_maps_edge_unknown_endpoint_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_edge_unknown_endpoint_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 125, in test_maps_edge_unknown_endpoint_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: 'unknown state z:z'"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: 'unknown state z:z'" does not match "program_map.jsonl line 1: node key"

======================================================================
FAIL: test_maps_node_negative_seen_rejected (tests.test_jq1_a8_store_read_and_merge_adversarial.TestStoreReadAndMergeAdversarial.test_maps_node_negative_seen_rejected)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/wender/remember/store.py", line 129, in _maps
    raise ValueError("node key")
ValueError: node key

The above exception was the direct cause of the following exception:

wender.remember.store.StoreCorrupt: program_map.jsonl line 1: node key

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/dbfbe0bb5205/wender-agent/tests/test_jq1_a8_store_read_and_merge_adversarial.py", line 95, in test_maps_node_negative_seen_rejected
    with self.assertRaisesRegex(StoreCorrupt, r"program_map\.jsonl line 2: seen must be a non-negative integer"):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: "program_map\.jsonl line 2: seen must be a non-negative integer" does not match "program_map.jsonl line 1: node key"

----------------------------------------------------------------------
Ran 225 tests in 0.332s

FAILED (failures=3, expected failures=2)
```

## Limitations

- The real F1 module is absent at the bound commit. Optional exploration behavior is authorized; injected receipts do not certify production detection. The two original STOP pins remain expected failures.
- Legacy normalization relies on raw identities recorded in node records. Only recorded old spellings and their canonical equivalents are resolved; arbitrary or ambiguous history is not reconstructed by guessing. Broader durable migration and versionless-skill policy remain with the Store owner.
- Store's cross-batch True/1 edge merge remains a known issue. A zero-failure prescribed gate does not establish that this separate append behavior is repaired.
- Public ProgramMap containers remain deliberate mutation interfaces. Nested ownership guarantees apply to method inputs and returned records/snapshots.
- Legacy skill metadata remains intentionally compatible within its specified contract; strict C-11 promotion/interchange add stronger rules. Replay requires supported executable expectations and does not treat arbitrary declarative metadata as successful predicates.
- Verifier lineage identifies the executed verifier; it cannot independently establish external verifier correctness. Evidence version allocation is local rather than concurrent.
- Metadata guards cannot identify every encoded image concealed in arbitrary strings; producers remain responsible for metadata-only output and RAM-only frames.

## ABSENT

- The real F1 detector in the resolved source tree and independent validation of its detection accuracy.
- A fix for the deliberately excluded Store True/1 append merge.
- A general migration/recovery policy for ambiguous or incomplete old journals.
- Orchestrator acceptance, live-service execution, or production timing/cost measurements.

READY_FOR_COLLECTION fx2-f4-learn-remember-canonical-skills a2
