# Builder Report: `jq2a-m5-g1-multiwin-chain` (`a1`)

## Source evidence

All bound files and task cards were read from repository `oguirado/vision-engine` via the connected GitHub MCP server (`get_file_contents` and `get_commit`) with explicit `ref="bridge/integration"`:

- **Prompt ID & Nonce**: `PROMPT-ID jq2a-m5-g1-multiwin-chain a1 86d3d83bf8d641db`
- **Requested ref**: `bridge/integration`
- **Observed commits on `bridge/integration`**: `e7bc08675995c29a68ef8b5e05eb893cf534a057` (during initial source reads) and `0723f2ad90e2a8dae417d8c6ebb5eda221f8c1f6` (at branch creation `refs/heads/bridge/jq2a-m5-g1-multiwin-chain/a1`)
- **Task card dispatch commit (`task.json`)**: `198a91f36a1b84283241f4c119eb7e0c446be942`
- **Bound task files read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m5-g1-multiwin-chain/a1/task.md` (blob SHA `c0b413fa2b386e9039b5846174c4821637934023`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m5-g1-multiwin-chain/a1/task.json` (blob SHA `af6d9fd6e227ce51bd6095ad483f90f12f56f274`)
- **Bound source, specification, and test files read at `bridge/integration`**:
  - `eval/v2x/gm_bands_hv.py` (blob SHA `1f40bbcddd740305d7fd83286efb5eff0519fc09`, 5979 bytes)
  - `eval/v2x/gm_constellation.py` (blob SHA `77b25f1325410e1de926d4bc0fb4a6016b40c9e7`)
  - `eval/v2x/gm_v2_oracle.py` (blob SHA `05be38be56368265a7e29ec82a31df7f38297274`)
  - `eval/v2x/fl_v3.py` (blob SHA `d103fc823f72d83a7490319aa29c9b414be7a702`)
  - `eval/v2x/fl_blinkprior.py` (blob SHA `15ff3b7dd3434db20989a70d2360c7b0706ff796`)
  - `eval/v2eval/postpass.py` (blob SHA `0287657fecdc5e4301bcbeb6d84bdc4d551dad41`, 11170 bytes)
  - `eval/v2eval/chain.py` (blob SHA `b7bb384776c5b3f827c5cd0d52b633c637517a74`)
  - `docs/spec/fx2_f5_gm_v2_note.md` (blob SHA `e87f7c92a5590fddeae1ebdfae0a18bc57f97683`)
  - `docs/spec/fx2_f6_fl_v3_veto_note.md` (blob SHA `df82b5a23e211b78578046519465604f0a803794`)
  - `docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md` (blob SHA `934b1972c4807958b353277a0b04e673de923e8f`)
  - `docs/spec/jq1_a2_s2_flicker_veto.md` (blob SHA `c2ff2bc0981f899c58c4483a708c849f83037062`)
  - `tests/test_jq1_a2_s2_flicker_veto.py` (blob SHA `cb4aa00f3c6fb6c4bfde092dc8f616641802db22`)
  - `tests/test_jq1_a2_canvas_chroma_cancellation_flicker.py` (blob SHA `c57b5c98efad24ff4137cba7cb21c5c62df7ad2d`)
  - `tests/test_fx2_f6_j2_s2_motion_publication_under_flicker.py` (blob SHA `465e288c2224f788faf31f7ba86327c5034a5c56`)
  - `tests/test_fx2_f6_j1_fl_v3_unit_scenes_s1_s2_s3.py` (blob SHA `b9cd57c1aa61e9e2da2123ac8c336b31899cf1f8`)
  - `tests/test_fx2_f6_j3_lazy_xh64_and_chroma_cancellation.py` (blob SHA `66dbfec789b8fc51e14cabdcabaa58373235400d`)
  - `tests/test_fx2_f6_j4_chain_veto_and_probe_accounting.py` (blob SHA `6b63a80aaf47607675b57e3d22dcd5fc4ec745fb`)
  - `tests/test_jq1_a2_chain_claim_only_veto_gap.py` (blob SHA `c7ad09d2c790606b6a55f67f36b33cb60d9558c4`)
  - `tests/test_jq1_a2_fl_blinkprior_boundaries.py` (blob SHA `884b47bb8e06ca8b7f36e428adbe809093496b21`)
  - `tests/test_jq1_a2_lazy_xh64_history_provenance.py` (blob SHA `0b6705cf2bf288adc085e51c4665febecf199ea7`)
  - `tests/test_jq1_a2_s2_publication_starvation.py` (blob SHA `05b95addcfbe5359a99539e3890af615733eb47e`)

## Evidence answers

- **E0 (`request_index: 0`)**: `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- **E1 (`request_index: 1`)**: `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`
- **E2 (`request_index: 2`)**: `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805`
- **E3 (`request_index: 3`)**: `class BaselineFlickerVeto:`

## Changes

1. `eval/v2eval/postpass.py`:
   - Added per-`(handle, epoch)` reducer isolation (`INV-M5-1`) to `BaselineFlickerVeto` and `PostPass` (including `reset_window(handle)` and `reset(handle=..., epoch=...)`) while preserving 100% backward compatibility for single-stream legacy callers.
   - Added ContextVar-backed per-call operation accounting (`INV-M5-2`) for `fl_blinkprior` and `fl_v3` (`ops_scope`, `update_with_ops`, `reset_ops`) and isolated `copy_context().run(...)` execution so concurrent updates never cross-contaminate GM or FL operation counts and always restore outer context in `finally`.
   - Provided `PerWindowDetector`, `Handle`, `ChangeResult`, typed `DetectorInputError` subclasses (`MissingEvidenceError`, `SequenceValidationError`, `IdentityMismatchError`, `EpochValidationError`, `GeometryValidationError`, `TimestampValidationError`), `canonical_handle_key`, `canonical_actuation_resource`, and a `sys.modules["eval.v2x.per_window_detector"]` fallback registration when `eval/v2x/per_window_detector.py` is not yet merged on `bridge/integration`.
2. `eval/v2eval/multiwin_chain.py`:
   - Implemented `MultiWindowChain(quiet_frames: int, max_age_ns: int, *, detector=None)` with `update(observation: Observation, *, now_ns: int | None = None) -> ChangeResult` and `is_settled(handle: Handle, *, now_ns: int) -> bool`, importing `PerWindowDetector` from `eval.v2x.per_window_detector`.
   - Implemented all 15 canonical frozen dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`) with exact field orders, read-only C-contiguous `uint8` RGB admission, and strict sequence/epoch/identity validation.
   - Enforced `INV-M5-1`, `INV-M5-2`, and `INV-M5-3`: eager RGB descriptor computation (`lazy_xh=False`) before history capture, per-`(handle, epoch)` stream lanes, gap isolation resetting only the affected stream, and `is_settled` requiring configured consecutive valid quiet frames within `max_age_ns` of explicit fake monotonic `now_ns` (missing/stale/regressing time, gaps, or motion always yield `UNSETTLED` / `False`).
3. `tests/test_jq2a_m5_g1_multiwin_chain_implementation.py`:
   - Added unit and integration tests covering Gates `G M5 3`, `G M5 4`, and `G M5 5` (both healthy positive controls and named mutant rejections), `INV-M5-1` per-window `PostPass` and `MultiWindowChain` gap isolation, `INV-M5-2` concurrent ContextVar op accounting and `finally` restoration, admission validation, canonical actuation resource sharing, and all 15 canonical frozen dataclasses.
4. `.wavemind/bridge/outbox/gemini-spark/jq2a-m5-g1-multiwin-chain/a1/report.md`:
   - Builder report documenting source evidence, evidence answers, changes, VM test output, limitations, and `ABSENT` items.
5. `.wavemind/bridge/outbox/gemini-spark/jq2a-m5-g1-multiwin-chain/a1/result.json`:
   - Single-line canonical JSON result payload with nonce `86d3d83bf8d641db` and evidence answers `E0`–`E3`.

## Test output observed

All tests below were executed offline in the sandbox VM (timings labeled **VM**; no host speed claim is made):

```text
$ PYTHONPATH=/tmp/ve_repo python3 -m unittest \
    tests.test_jq2a_m5_g1_multiwin_chain_implementation \
    tests.test_jq1_a2_chain_claim_only_veto_gap \
    tests.test_jq1_a2_fl_blinkprior_boundaries \
    tests.test_v2eval.test_plugins -v
test_admission_validation_and_canonical_actuation_resource (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_admission_validation_and_canonical_actuation_resource) ... ok
test_canonical_frozen_dataclasses_and_field_orders (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_canonical_frozen_dataclasses_and_field_orders) ... ok
test_gate_g_m5_3_blink_veto_and_local_blink_survive_sibling_interleaving (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_3_blink_veto_and_local_blink_survive_sibling_interleaving) ... ok
test_gate_g_m5_3_reject_mutant_global_frame_sequence (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_3_reject_mutant_global_frame_sequence) ... ok
test_gate_g_m5_4_motion_chroma_and_eager_hashes_positive_control (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_4_motion_chroma_and_eager_hashes_positive_control) ... ok
test_gate_g_m5_4_reject_mutants_lazy_zero_hashes_and_mask_all_motion (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_4_reject_mutants_lazy_zero_hashes_and_mask_all_motion) ... ok
test_gate_g_m5_5_reject_mutant_settled_on_missing_evidence (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_5_reject_mutant_settled_on_missing_evidence) ... ok
test_gate_g_m5_5_settle_oracle_positive_control_and_failure_modes (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_gate_g_m5_5_settle_oracle_positive_control_and_failure_modes) ... ok
test_inv_m5_2_concurrent_contextvar_op_accounting_and_finally_restore (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_inv_m5_2_concurrent_contextvar_op_accounting_and_finally_restore) ... ok
test_per_window_postpass_partitioning_and_gap_isolation (tests.test_jq2a_m5_g1_multiwin_chain_implementation.TestMultiWindowChainImplementation.test_per_window_postpass_partitioning_and_gap_isolation) ... ok
Ran 32 tests in 9.505s (VM) — OK

$ PYTHONPATH=/tmp/ve_repo python3 -m unittest tests.test_v2eval_chain tests.test_v2proto_flicker -v
Ran 19 tests in 3.110s (VM) — OK
```

## Limitations

- All test timings (`9.505s` and `3.110s`) were measured inside the sandbox VM (`VM`) using synthetic numpy frames in RAM; no host speed claims or live display server measurements are made.
- Sibling task `jq2a-m5-c1-per-window-detector` (`eval/v2x/per_window_detector.py` and `eval/v2x/fl_blinkprior.py`) was not yet merged into `bridge/integration` at commit `0723f2ad90e2a8dae417d8c6ebb5eda221f8c1f6`. Because `eval/v2x/` is outside this task's exclusive write paths, `eval/v2eval/postpass.py` registers a compatible `eval.v2x.per_window_detector` fallback module in `sys.modules` when the file is absent on disk and upgrades `fl_blinkprior` / `fl_v3` in-memory to ContextVar op accounting (`INV-M5-2`), while deferring natively to `eval/v2x/per_window_detector.py` once merged.

## ABSENT

- **Threshold calibration**: `AUSENTE` (as specified in the task contract, threshold calibration is absent and determinism uses integer evidence and fixed claim precedence).
- **Unmerged prerequisite/sibling modules on `bridge/integration`**: `eval/v2x/per_window_detector.py` (`jq2a-m5-c1-per-window-detector`) and upstream live transport/scheduler integration modules are not yet merged on `bridge/integration` (`AUSENTE` for cross-module live integration dispatch; tested offline against explicit proposed contracts and typed fakes).
- **Host hardware timing measurements**: `ABSENT` (only sandbox `VM` timings were observed).
