# Builder Report: jq2a-m3-g1-persistent-runner (a1)

## Source evidence

All bound files and task metadata were read directly from `oguirado/wender-agent` at explicit ref `bridge/integration` via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit`):
- **PROMPT-ID**: `PROMPT-ID jq2a-m3-g1-persistent-runner a1 37d5e1c0ca6bbcfe`
- **Requested ref**: `bridge/integration`
- **Observed HEAD commit on `bridge/integration`**: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` (dispatch commit `e2e3d8d6e43ae4ce740e4f4856a504238da58e6d`; `task.json` `observed_source_commit`: `506354b08dad8676fcaa36fd4cbe5da82cb65541`)
- **Task card and metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m3-g1-persistent-runner/a1/task.md`
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m3-g1-persistent-runner/a1/task.json`
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m3-g1-persistent-runner/a1/PROMPT.md`
- **Bound source files read at `bridge/integration`**:
  - `wender/perceive/vision_engine_real.py` (blob `bbd07d2e68e65fa24019bb4287091496cb74aa99`, 6,721 bytes, SHA-256 `adbb78a6765c8f05067fe0891599895d15fe5336636e6db66c92674e53d54440`)
  - `wender/perceive/vision_adapter.py` (blob `255e285a014f405e6fb3ded9b42a6e8572e1eff9`, 9,284 bytes)
  - `wender/perceive/vision_bridge.py` (blob `05cefc2e7d764332b511c1246765eee13e7f9501`, 1,952 bytes)
  - `wender/perceive/affordance.py` (blob `4f7f939c94c69cd208c497febd0cca88e579f241`, 32,304 bytes)
  - `docs/spec/fx2_f10_perceive_v_note.md`
  - `tests/test_vision_adapter.py`
  - `tests/test_fx2_f10_j1_affordance_constellation_and_safety.py`
  - `tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py`
  - `tests/test_jq1_a5_adapter_validation_and_boundary_fusion.py`
  - `tests/test_jq1_a5_cross_dpi_rerasterization_c.py`
  - `tests/test_jq1_a5_real_bridge_audit_and_guards.py`
  - `tests/test_jq1_a5_vision_bridge_ram_contract.py`

## Evidence answers

- **E0 (request_index 0)**: `adbb78a6765c8f05067fe0891599895d15fe5336636e6db66c92674e53d54440` (SHA-256 of `wender/perceive/vision_engine_real.py` at `bridge/integration`)
- **E1 (request_index 1)**: `    def _run(self, operation, *frames):` (Verbatim line 108 of `wender/perceive/vision_engine_real.py` at `bridge/integration`)

## Changes

1. **`wender/perceive/vision_engine_real.py`**:
   - **Canonical Frozen Records**: Defined and exported all 15 canonical frozen dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`) matching the exact required field order, supporting import from `wender.perceive.session_registry` with defensive fallback when unmerged.
   - **Supported Target Kinds & Validation (`INV-M3-1, INV-M3-2`)**: Added `SUPPORTED_TARGET_KINDS` (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`) and typed `ValueError` subclasses (`FrameValidationError`, `InvalidDprError`, `InvalidFrameSequenceError`, `InvalidTargetError`, `FrameDtypeError`, `RunnerDeathError`). Implemented `validate_window_frames` to enforce valid target kind, strictly positive `dpr_ppm`, equal-length and strictly increasing `frame_seqs`, contiguous uint8 RGB arrays of matching geometry, and copying into owned RAM with `writeable = False` before dispatch.
   - **Persistent `describe_many` Runner Path**: Implemented `RealVisionEngine.__init__(*, runner=None)` and `RealVisionEngine.describe_many(items, *, runner=None)`. Injected runner overrides the instance runner for that call only; the instance runner is reused across batches without respawning.
   - **Failure Isolation and Runner Death Handling (`Gate G M3 3`)**: Implemented two-phase execution: input validation isolates per-item admission errors into typed `PerceptionResult` objects without failing healthy siblings; runner dispatch executes independent window sequences separately; runner crashes/terminations mark the failing item and subsequent unfinished items with `RunnerDeathError` without replaying or re-dispatching already completed items; output list is strictly indexed by original input identity.
   - **Legacy Single-Frame Methods**: Preserved all existing methods (`screen_identity`, `screen_fingerprint`, `same_screen`, `fingerprint_distance`, `changed_regions`, `_buffer`, `_run`) and RAM audit hook guard in child process intact.

2. **`tests/test_jq2a_m3_g1_persistent_runner_implementation.py`**:
   - Implemented 14 offline unit tests exercising production public paths:
     - `TestPersistentRunnerPositiveControls`: healthy multi-target control batch, instance runner reuse across repeated batches, single-call injected runner override, and read-only owned frame admission.
     - `TestItemFailureIsolation`: isolated per-item rejection for non-uint8 float frames, non-positive DPR, non-monotonic frame sequences, and runner item-level exceptions.
     - `TestRunnerDeathAndUnfinishedMarking`: runner death isolates completed items, marks crash item and remaining unfinished items with `RunnerDeathError`, and never replays completed items.
     - `TestMutantDistinctions`: explicitly rejects mutant spawn per frame and mutant retry completed item.
     - `TestCanonicalDataclassesAndContracts`: verifies frozen immutability and exact field ordering across all 15 dataclasses, and supported target kind allowlist.
     - `TestLegacySingleFrameMethods`: verifies legacy single-frame methods remain available.

3. Deliverables:
   - `.wavemind/bridge/outbox/gemini-spark/jq2a-m3-g1-persistent-runner/a1/result.json`
   - `.wavemind/bridge/outbox/gemini-spark/jq2a-m3-g1-persistent-runner/a1/report.md`

## Test output observed

1. Acceptance gate command executed in VM (`[VM]`):
```text
python3 -m unittest tests.test_jq2a_m3_g1_persistent_runner_implementation
```
Observed output (`[VM]`):
```text
..............
----------------------------------------------------------------------
Ran 14 tests in 0.012s

OK
```

2. Existing offline regression modules executed in VM (`[VM]`):
```text
python3 -m unittest tests.test_jq2a_m3_g1_persistent_runner_implementation tests.test_jq1_a5_real_bridge_audit_and_guards tests.test_repo_conventions
```
Observed output (`[VM]`):
```text
............................
----------------------------------------------------------------------
Ran 28 tests in 6.012s

OK
```

3. Repository convention and seal validator (`[VM]`):
```text
python3 tools/reseal.py --check
```
Observed output (`[VM]`):
```text
{"stale":[],"check":true}
```

## Limitations

- Tests run entirely offline in RAM with fake runners and synthetic numpy frames; no Godot engine binary, live X server, display hardware, network transport, or live subprocess spawn is invoked in offline testing.
- `wender.perceive.session_registry` is not yet merged into `bridge/integration`; `vision_engine_real.py` provides the canonical frozen dataclass fallback records.

## ABSENT

- Unmerged `wender/perceive/session_registry.py` module on `bridge/integration` is **ABSENT**; handled via defensive fallback.
- Live system fixtures and live Chromium / Godot processes are **ABSENT** (offline VM environment).
