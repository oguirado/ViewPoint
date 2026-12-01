# Report: os-f-w8-3-15-training-validator (attempt a1)

## Source evidence
- Repository: `oguirado/OpenSuperficies`
- Requested ref: `bridge/integration`
- Observed commit on `bridge/integration`: `8784670c024e9869242ceb7503a02ecf221adb9e` when branching (initial read at `1372a80c59c8d3384c64adac49a735f6eb4bffc4`; `task.md` and `task.json` recorded earlier dispatch base commit `173a45cbe7a3054868817885d708a96ea43c35f9`; all bound source files and Git blob SHA-1 digests are identical across those commits).
- Files read via GitHub MCP server at ref `bridge/integration` and verified against their Git blob SHA-1 digests:
  - `.wavemind/bridge/inbox/gemini-spark/os-f-w8-3-15-training-validator/a1/task.md` (blob `7ce30d370e007294b5502930ff54cd3f75fed07c`)
  - `.wavemind/bridge/inbox/gemini-spark/os-f-w8-3-15-training-validator/a1/task.json` (blob `f917cd5e560348376acdc5f574029e3b7331de8b`)
  - `src/workerbridge/json.go` (blob `d03b729e4f537f2931c23252125334f7bc27f53e`, 8867 bytes)
  - `docs/design/W8_WORKER_BANK.md` (blob `ed9455235e013f5e7ae8436a5a695d4c3208b2f1`, 41972 bytes)
  - `src/ramcap/README.md` (blob `16462214bd21ac511b6f0cd12171f14ab2b12b9f`, 2977 bytes)

## Evidence answers
- E0 (`request_index` 0, SHA-256 of `src/workerbridge/json.go` at `bridge/integration`): `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`
- E1 (`request_index` 1, SHA-256 of `docs/design/W8_WORKER_BANK.md` at `bridge/integration`): `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5`

## Changes
1. `contracts/w8evidence/training/__init__.py`:
   - Package entry point exporting the proposed local training-signal carrier validator types, constants, and functions using lazy attribute loading.
2. `contracts/w8evidence/training/README.md`:
   - Documents `w8-training-signal-v1` as a proposed local text-only training-signal carrier contract under `contracts/w8evidence/training/` (not a JSON Schema file, not modifying `contracts/worker`, and not claiming any absent `wender` API, real capture, or model learning success).
   - Documents the restated bindings, `AUSENTE` promotion blocking, dummy renderer `GRAB_UNAVAILABLE` rule, and CITED CLI exit codes (`0, 2, 3, 4, 5, 6, 7`; never `1`) vs `TARGET` quantitative thresholds.
3. `contracts/w8evidence/training/validator.py`:
   - Implements strict canonical integer-JSON parsing and encoding (`strict_json_parse`, `canonical_encode`) aligned with `src/workerbridge/json.go` (rejecting floats, `-0`, `NaN`, `Infinity`, lone UTF-16 surrogates, UTF-8 BOM, NUL bytes, duplicate keys, and nesting > `128` CITED).
   - Validates frozen repository commit and engine/source/tool versions, seed, requested/actual ticks, target, tab, session, segment, and acquisition provenance.
   - Enforces canonical integer-JSON `state`, explicit mapping `gameplay_state_hash == state_sha256`, distinct `ax_sha256` and `ax_stable_sha256`, distinct gameplay vs AX hashes, `ui_tree_diff` bound by `diff_sha256`, and `t2_trace` bound by `t2_trace_sha256` with monotonic `tick`, strictly monotonic `seq`, and explicit `admission_verdict` and `executor_verdict`.
   - Enforces SHA-only `frame_metadata` (`ram_only=True`) and requires dummy renderers (`renderer_mode="dummy"`) to report `GRAB_UNAVAILABLE` and never claim a frame.
   - Verifies supplied bytes against refs, session/segment/tab/target joins, and replay state via the local fakeable `SupplyPort` / `InMemorySupplyPort` with `FakeClock`.
   - Marks missing/`AUSENTE` `capture_retention`, `byte_bounds`, or `source_qualification` as `AUSENTE` and blocks promotion.
   - Rejects raw pixels, base64 image blobs, HTML or raw AX trees destined for a model, unproven `reproduced` or `verified` labels, and secret/credential/environment/cmdline or orchestration payloads.
   - Implements the CLI entry point (`main`) mapping all outcomes to CITED exit codes `0, 2, 3, 4, 5, 6, 7` and never `1`.
4. `contracts/w8evidence/training/test_training_validator.py`:
   - Offline unit test suite covering 5 positive controls (synthetic fixture + supply port, dummy renderer `GRAB_UNAVAILABLE`, canonical key reordering invariance, idempotent redelivery when enabled, and `AF_UNIX` socket bind under `/tmp/w8*` <= `100` TARGET bytes with cleanup verification) and 15 must-FAIL / CLI exit-code controls.
5. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-3-15-training-validator/a1/report.md`:
   - Task execution report.
6. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-3-15-training-validator/a1/result.json`:
   - Single-line canonical bridge result record.

## Test output observed
Executed in the offline local sandbox:
```text
$ env -u OS_CU_TEST env PYTHONPATH=. python3 -m unittest discover -s contracts/w8evidence/training -v
test_all_pytest_functions (test_training_validator.TestTrainingValidatorUnittestBridge.test_all_pytest_functions) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.350s

OK

$ env -u OS_CU_TEST env PYTHONPATH=. python3 -m contracts.w8evidence.training.validator --selftest
(exit code 0)
```
All 20 `test_*` functions (5 positive controls + 15 must-FAIL and CLI exit-code controls) executed and passed:
- Positive PASS:
  - `test_positive_synthetic_fixture_and_supply_port`
  - `test_positive_dummy_renderer_grab_unavailable`
  - `test_positive_canonical_integer_json_key_reordering_invariance`
  - `test_positive_idempotent_redelivery_when_enabled`
  - `test_positive_af_unix_socket_short_tmpdir_under_100_bytes`
- Must-FAIL PASS (correctly rejected with expected code and class):
  - `test_must_fail_raw_pixels_rejected` (`RAW_PIXELS_OR_BINARY`, code 5)
  - `test_must_fail_base64_image_blobs_rejected` (`BASE64_IMAGE_BLOB`, code 5)
  - `test_must_fail_html_or_raw_ax_trees_destined_for_model_rejected` (`HTML_OR_RAW_AX_FOR_MODEL`, code 5)
  - `test_must_fail_floats_and_noncanonical_numbers_rejected` (`NONCANONICAL_NUMBER` / `MALFORMED`, code 5)
  - `test_must_fail_duplicate_keys_rejected` (`DUPLICATE_KEY`, code 5)
  - `test_must_fail_distinct_ax_and_gameplay_hashes_enforced` (`AX_HASH_COLLISION` / `GAMEPLAY_AX_HASH_COLLISION` / `STATE_HASH_MISMATCH`, code 5)
  - `test_must_fail_wrong_session_joins_rejected` (`WRONG_SESSION_JOIN`, code 5)
  - `test_must_fail_non_monotonic_trace_and_invalid_verdicts_rejected` (`NON_MONOTONIC_TRACE` / `INVALID_TRACE_VERDICT`, code 5)
  - `test_must_fail_replay_and_mutated_replay_rejected` (`REPLAY_DETECTED` code 5; `QUARANTINE_MUTATED_REPLAY` code 6)
  - `test_must_fail_missing_bounds_and_exceeded_bounds_rejected` (`MISSING_BOUNDS` / `TICK_BOUND_EXCEEDED` / `BYTE_BOUND_EXCEEDED`, code 5)
  - `test_must_fail_ausente_capture_retention_byte_bounds_or_qualification_blocks_promotion` (`AUSENTE_BLOCKS_PROMOTION`, code 5)
  - `test_must_fail_dummy_renderer_claiming_frame_rejected` (`DUMMY_CLAIMED_FRAME`, code 5)
  - `test_must_fail_unproven_reproduced_or_verified_labels_and_claims_rejected` (`UNPROVEN_LABEL` / `UNPROVEN_CLAIM`, code 5)
  - `test_must_fail_secrets_credentials_env_cmdline_and_orchestration_rejected` (`SECRET_OR_ENV_LEAK` / `PASSIVE_DATA_VIOLATION`, code 5)
  - `test_cli_exit_codes_0_2_3_4_5_6_7_and_never_1` (verified codes `0, 2, 3, 4, 5, 6, 7` CITED and confirmed `1` is never returned)

## Limitations
- The sandbox VM does not have the third-party `pytest` wheel installed in `/usr/bin/python3`; `test_training_validator.py` includes a conditional stdlib fallback shim and `unittest` discovery bridge so all 20 `test_*` functions were verified under `python3 -m unittest` locally while remaining native `pytest` functions for the orchestrator's `pytest` gate.
- All fixtures and supply bundles are synthetic offline text data; no live renderer, framebuffer capture, or model training was executed.

## ABSENT
- Orchestrator-side acceptance gate execution (`taskset -c 10-14 ... python3 -m pytest -q contracts/w8evidence/training` on the target host): `AUSENTE`.
- Live capture retention, live source qualification, and production `wender` API integration: `AUSENTE`.
