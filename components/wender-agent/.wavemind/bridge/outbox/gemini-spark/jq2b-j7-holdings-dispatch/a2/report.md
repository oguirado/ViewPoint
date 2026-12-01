# jq2b-j7-holdings-dispatch a2 — builder report

## Source evidence

Read repository `oguirado/wender-agent` at explicit ref `bridge/integration` via the connected GitHub MCP server (`gemini-spark-mcp`). Before branching, `refs/heads/bridge/integration` resolved to commit `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c`; the task card (`task.md`) and `task.json` record the earlier dispatch-base commit `648af0742ca367b5681037d05d8b2b443cf88319`. Per the safety instruction, the live `bridge/integration` ref head was used and the discrepancy is reported here. Also note a minor wording conflict between the Conductor Note in `task.md` (`result.json last (sha256 values matching the pushed bytes)`) and the explicit `RESULT FORMAT` specification in the prompt (`keep every sha256 null, and list every file you changed in artifacts as path plus sha256 null`); per the SAFETY rule, `RESULT FORMAT` is followed in `result.json` (`sha256: null` on `content` and all `artifacts`), while the exact SHA-256 digests of the pushed files are reported in this report.

- Prompt binding: `PROMPT-ID jq2b-j7-holdings-dispatch a2 d1c65bcef9251ef4`
- Task card: `.wavemind/bridge/inbox/gemini-spark/jq2b-j7-holdings-dispatch/a2/task.md` (blob `e7acf5407e43724369017a96197f0d27a81af379`)
- Task metadata: `.wavemind/bridge/inbox/gemini-spark/jq2b-j7-holdings-dispatch/a2/task.json` (blob `e0a0064e1f4592b9c7f81e6e50e515ed1bd83eef`)
- Bound source files read at explicit ref `bridge/integration`:
  - `wender/act/target_lock_registry.py` (blob `dade166ba1440d57f99fc0ceaf98fd6cf112eda6`, SHA-256 `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`): public registry-scoped alias slots (`:62-68`, `:111-168`), `release`, `mark_inflight`, `reconcile_quarantine` (`:191-225`).
  - `wender/perceive/parallel_perceive.py` (blob `e9ae3893e1b6bb6c9a8b69f69fcbcfbdca48d779`, SHA-256 `181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6`): RAM-bound observation validation (`:90-145`), target-scoped execution and indexed results (`:162-252`).
  - `wender/state/schema.py` (blob `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, SHA-256 `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`): canonical handle kinds and lock order (`:21-33`), canonical record shapes (`:44-224`), target descriptor validation and resource caveat (`:358-455`).
  - `tests/test_jq2a_m2_c1_target_locks_implementation.py` (blob `15fae893222a49a46e474a5edbc687b2080328fa`, SHA-256 `6467ae73d7765760bbb08163dace13abaa37ed4e9323fe0998e7b2e8e63bbdf0`): alias exclusion, live/quarantined lease and independent-target controls.
  - `tests/test_jq2a_m3_c2_parallel_perceive_implementation.py` (blob `e73d7c3479aba3192ff11093d30809e2fa2621df`, SHA-256 `89e6b1caeccf551d5df6b2c61fae88c1f7418421063d0b82b711bb041c8216bd`): reversed completion, source identity, partial runner failure and memory-only pixel controls.
- Named prerequisite inspected at `bridge/integration` per Conductor Note (not a bound source citation): `wender/perceive/session_registry.py` (blob `142c03c4f5d14b90d119489a43673ff8a086f93f`), plus previous attempt branch `bridge/jq2b-j7-holdings-dispatch/a1`.

## Evidence answers

- **E0 (request_index 0)**, SHA-256 of `wender/act/target_lock_registry.py`: `a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`
- **E1 (request_index 1)**, verbatim line 35 of `wender/act/target_lock_registry.py`: `class TargetBusy(RuntimeError):`

## Changes

- `wender/act/holdings_dispatch.py` (SHA-256 `3d9fcfffa48de3380558e5f3a68589bbdca336f0f1087bfc5aa8d5488b31074c`, blob `4021f679b57cdeaadb2ee518233fb6ac47c3456f`):
  - Enforced `generation >= 1` (`positive=True`) and canonical non-empty/trimmed identifier checks in `_handle` matching `SessionRegistry`.
  - Validated `dpr_ppm >= 1`, positive frame `width`/`height`, SHA-256 frame digest, and mapped `FrameValidationError` from `observe` into `DispatchRefused("STALE:frame_binding")` at the pre-send and final fences.
  - Added lease handle, generation, owner, nonce, and expiration verification at the final pre-send transport fence and validated `Receipt.reason` (`str | None`).
- `tests/test_jq2b_j7_holdings_dispatch_implementation.py` (SHA-256 `20b1ccc38b9086c2843ef8d511deef1b772eb89dada83891cb8b9cb48f955d70`, blob `490ae782e3b270f19c54571bfde55abfbb8e33cf`):
  - Replaced synthetic `SimpleNamespace` registry fixtures with `FakeRegistry` backed by the real `wender.perceive.session_registry.SessionRegistry`, registering canonical kinds (`cdp_tab`, `godot_window`, `capsule`) with integer generations `>= 1` and admitting frames/observations through `SessionRegistry.admit_frame` and `SessionRegistry.admit_observation` with strictly increasing `frame_seq`.
  - Fixed `FakeCDP.send` and `FakeBrokeredIPC.send` to pass all 4 required positional arguments to `Receipt(action_id, handle, status, None)`.
  - Exercised both `FrameValidationError` and structural frame-sequence mismatch in `test_invalid_frame_binding_and_authorization_fence`, plus separate `StreamSpec`, `StreamToken`, and `Ticket` fixtures and `generation=0` refusal in `test_offline_fixture_metadata_not_host_measurement`.
- `docs/spec/jq2b_j7_holdings_dispatch.md` (SHA-256 `600c54fd9a243d9948c91a87618f8a616b29d849050491d3f9072fe5859294d3`, blob `3f320289f4f021aa3a080d687db4a7a09cbe839f`):
  - Updated design note with observed `bridge/integration` commit `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c`, `generation >= 1` and frame-validation invariants, and dependency/admission limits.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j7-holdings-dispatch/a2/report.md`: this builder report.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j7-holdings-dispatch/a2/result.json`: single-line machine result descriptor.

## Test output observed

### Reproduction of `a1` failure against `wender/perceive/session_registry.py` (before fix)

Running `python3 -m unittest tests.test_jq2b_j7_holdings_dispatch_implementation` with the `a1` implementation and test fixtures against the merged `wender/perceive/session_registry.py` reproduced the exact host failure (`FAILED (failures=3, errors=12)`): `Receipt(request.action_id, request.handle, "accepted")` raised `TypeError: Receipt.__init__() missing 1 required positional argument: 'reason'`, causing `dispatch_guarded` to quarantine every send (`QUARANTINED` instead of `DISPATCHED`) and subsequent `acknowledge_outcome` calls to raise `DispatchRefused("AUSENTE:dispatch_receipt")`, while `replace(obs, frame=frame)` in `test_invalid_frame_binding_and_authorization_fence` raised `FrameValidationError` inside `Observation.__post_init__`.

### Final gate run (`a2`, VM timing)

Command: `python3 -m unittest -v tests.test_jq2b_j7_holdings_dispatch_implementation`

```text
test_alias_collision_across_window_and_capsule_and_positive_sibling (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_alias_collision_across_window_and_capsule_and_positive_sibling) ... ok
test_batch_backpressure_and_runner_crash_isolate_only_affected_lane (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_batch_backpressure_and_runner_crash_isolate_only_affected_lane) ... ok
test_batch_reverse_compute_completion_preserves_canonical_order (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_batch_reverse_compute_completion_preserves_canonical_order) ... ok
test_callback_denial_just_before_send_quarantines (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_callback_denial_just_before_send_quarantines) ... ok
test_conductor_admission_missing_or_unverified_blocks_send (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_conductor_admission_missing_or_unverified_blocks_send) ... ok
test_explicit_fresh_observation_and_truthful_provenance (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_explicit_fresh_observation_and_truthful_provenance) ... ok
test_explicit_scheduler_denial_and_missing_focus_do_not_default_to_send (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_explicit_scheduler_denial_and_missing_focus_do_not_default_to_send) ... ok
test_focus_scheduler_and_background_capabilities_are_required (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_focus_scheduler_and_background_capabilities_are_required) ... ok
test_healthy_cdp_and_brokered_ipc_with_separate_source_provenance (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_healthy_cdp_and_brokered_ipc_with_separate_source_provenance) ... ok
test_invalid_frame_binding_and_authorization_fence (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_invalid_frame_binding_and_authorization_fence) ... ok
test_matched_outcomes_and_positive_quiescence_are_both_mandatory (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_matched_outcomes_and_positive_quiescence_are_both_mandatory) ... ok
test_no_disk_io_or_pixel_receipt_leakage (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_no_disk_io_or_pixel_receipt_leakage) ... ok
test_offline_fixture_metadata_not_host_measurement (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_offline_fixture_metadata_not_host_measurement) ... ok
test_sent_lease_is_not_reaped_by_clock_expiry_without_ack (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_sent_lease_is_not_reaped_by_clock_expiry_without_ack) ... ok
test_stale_generation_and_epoch_refuse_during_final_fence (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_stale_generation_and_epoch_refuse_during_final_fence) ... ok
test_stop_before_acquire_and_during_final_fence_prevents_send (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_stop_before_acquire_and_during_final_fence_prevents_send) ... ok
test_stop_just_before_mark_releases_live_unsent_lease (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_stop_just_before_mark_releases_live_unsent_lease) ... ok
test_throwing_transport_is_quarantined_without_leaking_exception (tests.test_jq2b_j7_holdings_dispatch_implementation.TestHoldingsDispatch.test_throwing_transport_is_quarantined_without_leaking_exception) ... ok

----------------------------------------------------------------------
Ran 18 tests in 0.038s

OK
```

All 18 tests pass in the VM (0 skipped, 0 expectedFailures, 0 unexpectedSuccesses). Named mutations (`alias_sends_twice`, `missing_focus_bypass`, `send_after_stop`, `absent_scheduler_defaults`, `acknowledge_without_matched_outcome`, `batch_unordered_completion`) were each verified in the VM and each exited with code `1`.

### Offline source regression modules (observed separately in VM)

- `python3 -m unittest tests.test_jq2a_m2_c1_target_locks_implementation`: `Ran 12 tests in 0.198s — FAILED (errors=2)` (`test_nonce_generation_and_replay_cannot_release_active_lease` and `test_stale_invalid_and_missing_registry_inputs_refuse` raise `wender.perceive.session_registry.RegistryError` inside `dataclasses.replace` before reaching `TargetLockRegistry`).
- `python3 -m unittest tests.test_jq2a_m3_c2_parallel_perceive_implementation`: `Ran 9 tests in 0.178s — FAILED (errors=2)` (`test_invalid_pixels_dpr_digest_and_sequences_are_typed_partial_errors` raises `RegistryError: dpr_ppm must be an integer >= 1` on `dpr=0`, and `test_pixels_are_owned_before_runner_executes` fails to mutate the read-only `FrameRef.rgb` buffer inside `MutatingRunner`).

## Limitations

- All test runs and timings are **VM** measurements using offline RAM-only numpy arrays, fake CDP/brokered IPC transports, fake monotonic clocks, and synthetic procfs/cgroup text fixtures.
- No live browser, X server, Godot binary, network call, or external process was launched.
- A concurrently toggled external STOP after the final pre-send check still requires backend/scheduler transport fencing for a live atomic guarantee.
- Pull request submission is for collection, not acceptance.

## ABSENT

- **AUSENTE:** Conductor admission binding and revision-bound earlier-wave owner gate receipts (`admit` is mandatory; positive test callback is synthetic VM fixture evidence only).
- **AUSENTE:** Host execution measurements and live CDP/Godot/scheduler/focus runtime integration.
- **AUSENTE:** Host filesystem specification files (`/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md`, `COMMANDS.md`, `CONTRACTS.md`); cited only as contract anchors from the prompt.
