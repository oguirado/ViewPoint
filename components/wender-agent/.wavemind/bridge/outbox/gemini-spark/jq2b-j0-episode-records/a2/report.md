# Builder Report: jq2b-j0-episode-records (a2)

## Source evidence

All bound files and task metadata were read directly from repository `oguirado/wender-agent` at explicit ref `bridge/integration` using the connected GitHub MCP server (`get_file_contents`, `get_commit`, `list_commits`):
- **PROMPT-ID**: `PROMPT-ID jq2b-j0-episode-records a2 068c298cba105f99`
- **Requested ref**: `bridge/integration`
- **Observed HEAD commit on `bridge/integration`**: `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c` (dispatch commit `e57743f26d0af9c1eb9bf908659c86385e1ba37f`; task metadata `observed_source_commit`: `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`)
- **Task card and metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-episode-records/a2/task.md` (blob `9404a758573c40120882c312782199b1c5d40e11`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-episode-records/a2/task.json` (blob `98730ea96fe5a713293165b0888ed1402be19b41`)
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j0-episode-records/a2/PROMPT.md`
- **Prerequisite module read at `bridge/integration`**:
  - `wender/perceive/session_registry.py` (blob `142c03c4f5d14b90d119489a43673ff8a086f93f`, commit `1aa93094bd4126d8134d2ecfb630a9594a77b703`)
- **Bound source files read at `bridge/integration`**:
  - `wender/state/schema.py` (blob `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6`, 16,792 bytes, SHA-256 `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`)
  - `wender/perceive/browser.py` (blob `ee46971e3c994e9c11b8c0637961844ea3d01cf3`, 13,662 bytes)
  - `wender/perceive/ax.py` (blob `c6a654f31ae493a5342b4f08b5f1d7c6c149ddb9`, 12,670 bytes)
  - `tests/test_state_schema.py` (blob `acdb6895e355c6d5ec41c2a945486c035936135c`, 2,561 bytes)
  - `tests/test_ax.py` (blob `8ed6c48ecb3d1184e107759d4cc50bbce7f20a46`, 4,013 bytes)
- **Prior attempt branch read**:
  - `bridge/jq2b-j0-episode-records/a1` (`wender/learn/episode_records.py` blob `b4bebb979efd3b5eed0115f7d8a164b06bc04cfe`, `tests/test_jq2b_j0_episode_records_implementation.py` blob `cadebf79c3011f3e514a59ddd9bd194f2baba0b4`)

## Evidence answers

- **E0 (request_index 0)**: `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b` (SHA-256 of exact bytes of `wender/state/schema.py` at `bridge/integration`)
- **E1 (request_index 1)**: `class StateError(ValueError):` (Verbatim line 36 of `wender/state/schema.py` at `bridge/integration`, without line terminator)

## Changes

1. **`wender/learn/episode_records.py`** (exclusive production owner for `jq2b-j0-episode-records`, updated from `a1` to align with `wender/perceive/session_registry.py` at `bridge/integration`):
   - **Real `session_registry` Contract Alignment**: Uses `wender.perceive.session_registry` canonical `Handle`, `Observation`, `FrameRef`, `Receipt`, `StreamSpec`, `StreamToken`, and `SUPPORTED_KINDS` (`{"cdp_tab", "x11_window", "xvfb_screen", "capsule", "godot_window"}`).
   - **`project_handle` & `Handle` Generation >= 1**: Enforces `generation >= 1` (`int` and not `bool`), non-empty canonical `canonical_id`, and target `kind` in `SUPPORTED_TARGET_KINDS`, delegating final validation to `session_registry.Handle`.
   - **`EpisodeAdapter` Initial Generation & `FrameRef.from_rgb`**: Starts `self._generation = 1` (so initial handles and `submit_t2_batch` receipts have `generation = 1`, advancing to `2` on first `reset` and fencing `generation < self._generation`). Uses in-RAM `np.zeros((16, 16, 3), dtype=np.uint8)` with `FrameRef.from_rgb(...)` and valid `wender.state/v1` state dicts in `observe_tree`.
   - **Canonical Encoding & Decoding**: `encode_record(record, max_bytes)` and `decode_record(raw_bytes, max_bytes)` enforce positive configured byte ceilings (`ConfigRequiredError` if missing/non-positive, `RecordLimitError` if exceeded), closed metadata allowlist, duplicate raw JSON key rejection at all nesting levels via `object_pairs_hook` before mapping construction, float/nonfinite/bool-int rejection, hidden base64/pixel/authority key rejection (`INV J0 2`), diagnostic row seal (`compute_diagnostic_seal`), and canonical SHA-256 digest (`compute_record_digest`).
   - **Module Header**: Added `# @module {"id":"wa.learn.episode_records","layer":2,"owner":"LEARN","deps":["wa.perceive.session_registry","wa.state.schema"],"book":"HB-WA-s4-learn"}`.

2. **`tests/test_jq2b_j0_episode_records_implementation.py`** (public-path test suite updated for `a2`):
   - Updated all `Handle` fixtures and raw JSON test fixtures to use `generation >= 1` (`generation=1`, advancing to `generation=2` after `reset`) and valid target kinds (`cdp_tab`, `godot_window`) declared by `wender/perceive/session_registry.py`.
   - Updated `FrameRef` and `Observation` fixtures to use in-RAM `uint8` `H x W x 3` numpy arrays via `FrameRef.from_rgb(...)` matching `wender/perceive/session_registry.py`.
   - Added lazy-import prerequisite verification (`test_prerequisite_session_registry_canonical_types_lazy_import`) confirming identity of `Handle`, `FrameRef`, `Observation`, `Receipt`, `StreamSpec`, and `StreamToken` with `wender.perceive.session_registry`.
   - Added canonical UTF-8 formatting test (`test_canonical_utf8_sorted_keys_compact_separators_unescaped_unicode`) and `wender.state/v1` schema validation on `observe_tree`.

3. **Deliverables**:
   - `.wavemind/bridge/outbox/gemini-spark/jq2b-j0-episode-records/a2/report.md`
   - `.wavemind/bridge/outbox/gemini-spark/jq2b-j0-episode-records/a2/result.json` (Note: following the top-level prompt `RESULT FORMAT` and `SAFETY` precedence rules, `sha256` fields in `result.json` are kept `null`; the exact SHA-256 digests of the pushed files are `6e92bdbfa61327d23c28819d4e2708c14c8bd9476fcf8efee81314c2cf841017` for `wender/learn/episode_records.py` and `49abb0da4113582cb81043e33e8dbabaa34e739d8d4a62bd4432e9c1a7edeb27` for `tests/test_jq2b_j0_episode_records_implementation.py`).

## Test output observed

1. Acceptance gate command executed in VM (`[VM]`) against the real `wender/perceive/session_registry.py` from `bridge/integration`:
```text
python3 -m unittest tests.test_jq2b_j0_episode_records_implementation
```
Observed output (`[VM]`):
```text
.........................
----------------------------------------------------------------------
Ran 25 tests in 0.020s

OK
```

2. Offline regression tests executed in VM (`[VM]`):
```text
python3 -m unittest tests.test_state_schema tests.test_ax
```
Observed output (`[VM]`):
```text
............
----------------------------------------------------------------------
Ran 12 tests in 0.083s

OK
```

## Limitations

- `wender/perceive/window_stream_bank.py` is not yet present on `bridge/integration`; `StreamSpec` and `StreamToken` are imported directly from `wender/perceive/session_registry.py`.
- All timings and test runs reported above are VM measurements (`[VM]`), not host measurements.

## ABSENT

- `wender/perceive/window_stream_bank.py` at ref `bridge/integration`: AUSENTE (canonical `StreamSpec` and `StreamToken` are provided by `wender/perceive/session_registry.py`).
- Conductor admission binding and host execution receipts: AUSENTE (offline wave 1 builder execution only).
