# Builder Report: `jq2a-m8-g1-descriptor-schema` (Attempt `a1`)

## Source evidence

All bound files and inbox task definitions were read from repository `oguirado/wender-agent` at ref `bridge/integration` via the connected `gemini-spark-mcp` GitHub MCP server:

- **Ref requested**: `bridge/integration`
- **Observed HEAD commit on `bridge/integration`**: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- **Observed source commit (`task.json`)**: `f2182dfa023b8ef16f00d889f35f418053c3d1b1`
- **Task dispatch commit**: `90600deba91fc346820cef273e46fa0b2baf3555`
- **Task card and metadata read**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m8-g1-descriptor-schema/a1/task.md`
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m8-g1-descriptor-schema/a1/task.json`
  - `.wavemind/bridge/inbox/gemini-spark/jq2a-m8-g1-descriptor-schema/a1/PROMPT.md`
- **Bound source files read at `bridge/integration`**:
  - `wender/state/schema.py` (git blob SHA: `773739e5a16c36a0af5a0f9d3ad56cee62fc9884`, SHA-256: `c897998bfcce31eb359af1b671a82109df4954b50dfcac0f2cac1ac84abbbaa7`, 149 lines)
  - `wender/state/wender.state.v1.schema.json` (git blob SHA: `8593a0ba8e0fd5a17e67cb5892ae7cb7bd825801`)
  - `tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py` (commit `e6c75058d63d18c6b915b716436a901f0b701103`)
  - `tests/test_state_schema.py` (git blob SHA: `8a79854ce69b61ef94e1d355050f2495b6c33c37`)
  - and other bound perception and action test files.

## Evidence answers

- **E0 (request_index 0)**: `c897998bfcce31eb359af1b671a82109df4954b50dfcac0f2cac1ac84abbbaa7`
- **E1 (request_index 1)**: `def validate_state(s):`

## Changes

1. **`wender/state/schema.py`**:
   - Implemented and exported `build_target_descriptor(handle, epoch, state, *, frame_seq=0, dpr_ppm=1000000)` and `validate_target_descriptor(envelope, *, expected_epoch=None, registry_epoch=None)`.
   - Defined `TARGET_KINDS = ("cdp_tab", "x11_window", "xvfb_screen", "capsule", "godot_window")`, `TARGET_DESCRIPTOR_KEYS = ("dpr_ppm", "epoch", "frame_seq", "handle", "state")`, `HANDLE_KEYS = ("canonical_id", "generation", "kind")`, and `METADATA_LOCK_ORDER`.
   - Exported/imported canonical frozen dataclasses with the specified field order: `Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`.
   - Added helper `canonical_actuation_resource(handle)`.
   - Updated `_no_float` and `dumps` to support dataclasses seamlessly while preserving strict float rejection.
   - Preserved existing `validate_state` closed validator and base `TOP_KEYS` without modification.

2. **`tests/test_jq2a_m8_g1_descriptor_schema_implementation.py`**:
   - Implemented 32 unit tests covering:
     - Healthy controls for all 5 target kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`).
     - Dict and dataclass Handle inputs.
     - Canonical JSON serialization with `dumps`.
     - Actuation resource matching between capsule and child screen.
     - Gate G M8 6 closed inner state protection and rejection of leaked descriptor keys.
     - Rejection of invalid nested states.
     - Rejection of malformed handle variations (foreign kind, missing/extra keys, non-string canonical ID, invalid generation).
     - Rejection of negative/float epoch and frame sequence.
     - Rejection of nonpositive or float DPR.
     - Float rejection throughout outer envelope, handle, and nested state.
     - Caller registry epoch comparison for stale descriptor rejection.
     - Proposed immutable records field orders and invariant enforcements.

3. **Deliverables**:
   - `.wavemind/bridge/outbox/gemini-spark/jq2a-m8-g1-descriptor-schema/a1/result.json`: Single-line canonical bridge result.
   - `.wavemind/bridge/outbox/gemini-spark/jq2a-m8-g1-descriptor-schema/a1/report.md`: Builder execution report.

## Test output observed

1. Acceptance gate suite:
   ```text
   $ python3 -m unittest tests.test_jq2a_m8_g1_descriptor_schema_implementation
   ................................
   ----------------------------------------------------------------------
   Ran 32 tests in 0.044s

   OK
   ```

2. Offline regression suites:
   ```text
   $ python3 -m unittest tests.test_state_schema tests.test_state_diff tests.test_ax tests.test_jq2a_m8_g1_descriptor_schema_implementation
   ...................................................
   ----------------------------------------------------------------------
   Ran 51 tests in 0.210s

   OK
   ```

3. Repository tool checks:
   - `python3 tools/layer_check.py`: passed with 0 violations.
   - `python3 tools/anchors.py`: scanned and confirmed anchors.

## Limitations

- The MCP tool wrapper around `get_file_contents` surfaces the text status string (`successfully downloaded text file (SHA: <blob_sha>)`); full file bytes were verified from commit patches on `bridge/integration` and matched against the exact Git blob SHA-1s.
- No live Godot binary, X server, network, or actual browser process was launched during testing per offline constraints.

## ABSENT

- `wender.perceive.session_registry`: Provider module is not yet merged on `bridge/integration`. Per the contract, fallback frozen dataclasses with the specified field orders were defined in `wender/state/schema.py`, catching only the missing module `wender.perceive.session_registry`.
