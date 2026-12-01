# Task Report: os-f-w8-3-10-switchboard-vectors (Attempt a1)

## Source evidence
All task and bound source files were read via the connected GitHub MCP server (`gemini-spark-mcp`) from repository `oguirado/OpenSuperficies` with explicit ref `bridge/integration` (observed branch base commit `8784670c024e9869242ceb7503a02ecf221adb9e` and initial read commit `1372a80c59c8d3384c64adac49a735f6eb4bffc4`; task card dispatch base commit `0f7bd8c86f6d170f3450bef3030bfd8fbe87bb8d`):
- `PROMPT-ID os-f-w8-3-10-switchboard-vectors a1 81535874855fe03b`
- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-3-10-switchboard-vectors/a1/task.md` (git blob SHA `952b4581d0201327c387ed2a0c1fcde408b7eaef`)
- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-3-10-switchboard-vectors/a1/task.json` (git blob SHA `397dbdbc4797d3f5885d0c31cb424c7f1651653a`)
- `contracts/worker/os.cu.worker-task.v1.schema.json` (git blob SHA `10e420ff6b94a70b85bb24dbf82f0c13816eb364`, SHA-256 `8fff6785748d226c1651212da2e891a71ab29b9101d098f9050e98c23ad35e3d`)
- `src/workerbridge/json.go` (git blob SHA `d03b729e4f537f2931c23252125334f7bc27f53e`, SHA-256 `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`)
- `docs/design/W8_WORKER_BANK.md` (git blob SHA `ed9455235e013f5e7ae8436a5a695d4c3208b2f1`, SHA-256 `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5`)
- `docs/design/w8d/W8_AMENDMENTS.md` (git blob SHA `79bd05feeab2d178b52531d7cb16524e16acba11`, SHA-256 `6e1522cbdb6fc0f765cb0b8ad29f898ec37e8d45a914dee2226386f1ea9c0127`)

## Evidence answers
- E0 (`request_index: 0`, SHA-256 of `contracts/worker/os.cu.worker-task.v1.schema.json` at ref `bridge/integration`): `8fff6785748d226c1651212da2e891a71ab29b9101d098f9050e98c23ad35e3d`
- E1 (`request_index: 1`, SHA-256 of `src/workerbridge/json.go` at ref `bridge/integration`): `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`

## Changes
1. `contracts/w8evidence/busvectors/__init__.py`:
   - Added package initialization with lazy attribute delegation to `validator.py` for clean module and CLI execution.
2. `contracts/w8evidence/busvectors/validator.py`:
   - Implemented strict Python stdlib JSON parser and canonical integer-JSON encoder matching `src/workerbridge/json.go` (rejecting UTF-8 BOM, invalid UTF-8, lone UTF-16 surrogates, duplicate keys, floats, `-0`, non-finite constants, nesting depth > 128 CITED, and bool-as-integer sequences).
   - Implemented strict frozen `os.cu.speech-act/v1` payload validator enforcing the exact 11 fields (`schema`, `act`, `wave_id`, `task_id`, `attempt_id`, `lease_id`, `seq`, `repro_sha256`, `affected`, `status`, `body`), types, lengths, path safety (`$defs/path`), and act-dependent constraints from `contracts/worker/os.cu.worker-task.v1.schema.json#/$defs/speech_act`, while keeping sidecar transport identity separate.
   - Implemented `AuthenticatedVerifierPort`, `HostSenderBinding`, `InMemoryBodyStore`, `FakeMonotonicClock`, and `HostStreamBoundaryPort` enforcing:
     - Host-only mapping of authenticated sender extension to current `(wave_id, task_id, attempt_id, lease_id, epoch)`; refusal of guest/capsule direct switchboard connections or self-named extensions.
     - Speech-act semantic mapping: `finding` -> `claim` and `repro` -> `evidence` only when an injected authenticated verifier qualifies `repro`; `affected` -> `query`; `working`/`done` status -> `commit`; `blocked`/`stuck` status -> `yield`.
     - Full-body capability requirement (missing native full-body capability returns `4` CITED `unavailable`, never a file-bus fallback) and body ref binding by exact SHA-256 and byte length (previews refused as non-authoritative).
     - Detection and refusal/quarantine of stale epoch, future epoch, forged sender, sequence gap, changed replay, path traversal, and truncated body.
     - Independent bounded `STOP` control lane that remains deliverable within `max_stop_delay_ms` (2000 ms TARGET) even when the data lane is saturated by a flood.
     - CLI entry point documenting and testing exit codes `0` CITED (verified success), `2` CITED (input), `3` CITED (execution/setup), `4` CITED (unavailable prerequisite), `5` CITED (gate/containment), `6` CITED (indeterminate quarantine), `7` CITED (operator), and never returning `1` CITED.
3. `contracts/w8evidence/busvectors/vectors.json`:
   - Added 31 synthetic contract vectors (10 positive controls and 21 must-FAIL controls) covering all speech-act mappings, idempotent replay, passive body handling, data-flood transcript with independent `STOP` delivery, stale/future epoch, forged sender, guest direct connect, self-named extension, sequence gap, changed replay, path traversal, `.git` path rejection, truncated body, preview rejection, missing native full-body capability, file-bus fallback rejection, unqualified `repro`, duplicate keys, floats, bool-as-integer sequences, unknown keys, and flood-starved `STOP`.
4. `contracts/w8evidence/busvectors/test_switchboard_vectors.py`:
   - Added test suite compatible with both `pytest` and `unittest` covering all 31 contract vectors, schema alignment, strict JSON rejection, act-dependent constraints, verifier qualification, stream boundary anomalies, data-flood `STOP` delivery, CLI exit codes `0, 2, 3, 4, 5, 6, 7` (never `1`), and an `AF_UNIX` socket test under `/tmp` with prefix `w8` asserting socket path length `<= 100` TARGET bytes and cleanup removal.
5. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-3-10-switchboard-vectors/a1/report.md`:
   - Task report documenting source evidence, evidence answers, changes, observed test output, limitations, and ABSENT items.
6. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-3-10-switchboard-vectors/a1/result.json`:
   - Single-line canonical bridge result payload.

## Test output observed
Executed in the local sandbox environment:
```text
$ env -u OS_CU_TEST env PYTHONPATH=. python3 -B contracts/w8evidence/busvectors/test_switchboard_vectors.py
test_01_all_vectors_in_vectors_json_pass_contract (__main__.TestSwitchboardVectors.test_01_all_vectors_in_vectors_json_pass_contract) ... ok
test_02_frozen_schema_alignment_and_ausente_marker (__main__.TestSwitchboardVectors.test_02_frozen_schema_alignment_and_ausente_marker) ... ok
test_03_frozen_speech_payload_exact_keys_and_sidecar_separation (__main__.TestSwitchboardVectors.test_03_frozen_speech_payload_exact_keys_and_sidecar_separation) ... ok
test_04_strict_json_rejects_duplicates_floats_bool_seq_bom_and_surrogates (__main__.TestSwitchboardVectors.test_04_strict_json_rejects_duplicates_floats_bool_seq_bom_and_surrogates) ... ok
test_05_act_dependent_constraints_and_field_bounds (__main__.TestSwitchboardVectors.test_05_act_dependent_constraints_and_field_bounds) ... ok
test_06_speech_act_mapping_and_verifier_qualification (__main__.TestSwitchboardVectors.test_06_speech_act_mapping_and_verifier_qualification) ... ok
test_07_must_fail_stale_epoch_future_epoch_and_forged_sender (__main__.TestSwitchboardVectors.test_07_must_fail_stale_epoch_future_epoch_and_forged_sender) ... ok
test_08_must_fail_gap_changed_replay_traversal_and_truncated_body (__main__.TestSwitchboardVectors.test_08_must_fail_gap_changed_replay_traversal_and_truncated_body) ... ok
test_09_missing_native_full_body_and_preview_refusal (__main__.TestSwitchboardVectors.test_09_missing_native_full_body_and_preview_refusal) ... ok
test_10_data_flood_transcript_stop_remains_independently_deliverable (__main__.TestSwitchboardVectors.test_10_data_flood_transcript_stop_remains_independently_deliverable) ... ok
test_11_cli_exit_codes_0_2_3_4_5_6_7_and_never_1 (__main__.TestSwitchboardVectors.test_11_cli_exit_codes_0_2_3_4_5_6_7_and_never_1) ... ok
test_12_af_unix_socket_short_tmp_w8_path_bound (__main__.TestSwitchboardVectors.test_12_af_unix_socket_short_tmp_w8_path_bound) ... ok
test_13_fixtures_contain_synthetic_identities_only_no_credentials (__main__.TestSwitchboardVectors.test_13_fixtures_contain_synthetic_identities_only_no_credentials) ... ok

----------------------------------------------------------------------
Ran 13 tests in 0.280s

OK

$ env -u OS_CU_TEST env PYTHONPATH=. python3 -B -m contracts.w8evidence.busvectors.validator --vectors contracts/w8evidence/busvectors/vectors.json
Validator CLI exit code: 0
```

Positive results verified (all returned `rc=0`):
- `pos_finding_maps_to_claim` (`claim`)
- `pos_repro_maps_to_evidence` (`evidence`)
- `pos_affected_maps_to_query` (`query`)
- `pos_status_working_maps_to_commit` (`commit`)
- `pos_status_done_maps_to_commit` (`commit`)
- `pos_status_blocked_maps_to_yield` (`yield`)
- `pos_status_stuck_maps_to_yield` (`yield`)
- `pos_idempotent_same_sequence_replay` (`IDEMPOTENT_REPLAY`)
- `pos_passive_body_orchestration_string_inert` (`commit`, passive text only)
- `pos_data_flood_stop_independently_deliverable` (`STOP` delivered in 5 ms under flooded data lane)

Must-FAIL results verified:
- `must_fail_stale_epoch` -> `rc=5` (`STALE_EPOCH`)
- `must_fail_future_epoch` -> `rc=5` (`FUTURE_EPOCH`)
- `must_fail_forged_sender_unknown_extension` -> `rc=5` (`FORGED_SENDER`)
- `must_fail_forged_sender_mismatched_lease` -> `rc=5` (`FORGED_SENDER`)
- `must_fail_guest_direct_switchboard_connect` -> `rc=5` (`CONTAINMENT_GUEST_SWITCHBOARD_CONNECT`)
- `must_fail_capsule_self_named_extension` -> `rc=5` (`CONTAINMENT_SELF_NAMED_EXTENSION`)
- `must_fail_sequence_gap` -> `rc=5` (`SEQUENCE_GAP`)
- `must_fail_changed_replay` -> `rc=6` (`CHANGED_REPLAY`)
- `must_fail_path_traversal_dotdot` -> `rc=5` (`PATH_TRAVERSAL`)
- `must_fail_path_traversal_git_dir` -> `rc=5` (`PATH_TRAVERSAL`)
- `must_fail_truncated_body` -> `rc=6` (`TRUNCATED_BODY`)
- `must_fail_preview_not_authoritative` -> `rc=5` (`PREVIEW_NOT_AUTHORITATIVE`)
- `must_fail_missing_native_full_body_unavailable` -> `rc=4` (`UNAVAILABLE_NATIVE_FULL_BODY`)
- `must_fail_file_bus_fallback_forbidden` -> `rc=4` (`FILE_BUS_FALLBACK_FORBIDDEN`)
- `must_fail_unqualified_repro_on_finding` -> `rc=5` (`UNQUALIFIED_REPRO`)
- `must_fail_unqualified_repro_on_repro_act` -> `rc=5` (`UNQUALIFIED_REPRO`)
- `must_fail_duplicate_json_key` -> `rc=2` (`DUPLICATE_KEY`)
- `must_fail_float_in_json` -> `rc=2` (`NONCANONICAL_NUMBER`)
- `must_fail_bool_as_integer_seq` -> `rc=2` (`BOOL_AS_INTEGER`)
- `must_fail_unknown_key_in_speech_payload` -> `rc=2` (`UNKNOWN_KEY`)
- `must_fail_flood_starving_stop` -> `rc=5` (`STOP_STARVED_BY_DATA_FLOOD`)

## Limitations
- Unit-level offline contract validation only; no live `OpenSwitchboard` daemon, Docker container, or microVM was started.
- In this 2-vCPU sandbox VM without the third-party `pytest` wheel installed, `taskset -c 10-14` and `python3 -m pytest` are host-orchestrator gate commands; the suite uses pure Python stdlib `unittest.TestCase` methods so `pytest` collects and runs all tests on the orchestrator host without external dependencies.

## ABSENT
- Live `src/w8wave/switchboard` (`OpenSwitchboard`) merged runtime package and host `taskset -c 10-14` `pytest` execution: `AUSENTE`.
