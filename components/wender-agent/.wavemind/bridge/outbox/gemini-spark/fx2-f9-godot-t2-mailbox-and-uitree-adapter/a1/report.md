# Report: fx2-f9-godot-t2-mailbox-and-uitree-adapter / attempt a1

## Source evidence
- PROMPT-ID line: `PROMPT-ID fx2-f9-godot-t2-mailbox-and-uitree-adapter a1 9b4dcce46dae764c`
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed source commit (from `task.json` / `task.md`): `d204b08bc54b46dafd6fdd3d34423e5ce1ebdae1` (branch head at read time: `97a66e90c7b7886fefb9a969189363274b8f1213`, task dispatch commit: `12619386d43802c436e67fb7e969dc0f84b9527b`)
- Read via GitHub MCP (`get_file_contents`, `list_commits`, `get_commit` at ref `bridge/integration`):
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f9-godot-t2-mailbox-and-uitree-adapter/a1/task.md` (blob SHA `c0379c183daa68e1f677e604e74fa2b9ae819b86`)
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f9-godot-t2-mailbox-and-uitree-adapter/a1/task.json` (blob SHA `0001fa50feeceef5fd1b8e5ad4e7d64a51a059b8`)
  - `wender/state/schema.py` (blob SHA `810bd9821ee1a0c02a511d710b15a547e4def340`)
  - `wender/state/wender.state.v1.schema.json` (blob SHA `205ef4fbc342434d1b151e1a958a94e14952a5e3`)
  - `docs/STATE.md` (blob SHA `59e94f86a6da044e1b7695fe71e97ab1afd22913`)
  - `wender/perceive/cdp_pipe.py` (blob SHA `642ce9bef372026826636697b67ca7304f690b77`)
  - `wender/act/api_path.py` (blob SHA `f60db42b998a58dbf210fb5e5c50fd2c2ba040f7`)
  - `tests/test_state_schema.py` (blob SHA `acdb6895e355c6d5ec41c2a945486c035936135c`)
  - `tests/test_cdp_pipe.py` (blob SHA `fcd4ef21c589f6ff53a705bf0dc7d2dfd8f78f15`)
  - `tests/test_api_path.py` (blob SHA `f30f1eb235144451e5b4535e2d284039df59ac63`)
  - `tests/test_layer_check.py` (blob SHA `1b7b8476d7cc67ad2330aa0a0f9aaac99315f0fd`)
  - `tests/test_layers.py` (blob SHA `941dfce19d8750bb31c9eb9f2f182c201b7242e5`)
  - `tests/test_repo_conventions.py` (blob SHA `a74b31d94dce838ddb83d852a3da169e16d8217b`)

## Evidence answers
- E0 (`request_index: 0`, SHA-256 of `wender/state/schema.py` at ref `bridge/integration`):
  `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
- E1 (`request_index: 1`, line 92 of `wender/state/schema.py` at ref `bridge/integration`):
  `def validate_state(s):`
- E2 (`request_index: 2`, SHA-256 of `docs/STATE.md` at ref `bridge/integration`):
  `81d110832efa3fc357c4ab50ff4cd1a988e612fba4f7452d7fab759823bece01`
- E3 (`request_index: 3`, line 27 of `wender/perceive/cdp_pipe.py` at ref `bridge/integration`):
  `def frame(msg):`
- E4 (`request_index: 4`, line 162 of `wender/act/api_path.py` at ref `bridge/integration`):
  `def run_api_action(adapter: AppApiAdapter, spec: ApiCallSpec, confirm_irreversible: bool = False) -> dict:`

## Changes
- `wender/perceive/godot.py`: Implemented `wa.perceive.godot` (Layer 1, owner `PERCEIVE`, deps `["wa.state.schema"]`, book `HB-WA-s1-perceive`). Added `node_id_for_control_path(path)`, `is_valid_control_path(path)`, `parse_ui_state(token, registries)`, `validate_uitree(base, sidecar, ...)`, `read_outbox_batches(data, decode_batches)`, `write_inbox_batch(records, encode_batch, sink)`, and `GodotT2Client`. Enforced unchanged `wender.state.schema.validate_state` on base records with `source.kind == "godot"`, closed `holdings.godot.uitree/v1` sidecar validation, role-and-linkage summary classification for tables and charts, stable scoped path grammar, strict LF-only JSON-L framing (without splitting on Unicode line separators), duplicate-key/float/boolean-in-int-domain rejection, and session-owned `t2-inbox`/`t2-outbox` endpoint validation.
- `wender/act/godot_executor.py`: Implemented `wa.act.godot_executor` (Layer 1, owner `ACT`, deps `["wa.state.schema", "wa.perceive.godot"]`, book `HB-WA-s2-act`). Added `IRREVERSIBLE_COMMANDS`, `map_ui_action`, and `GodotExecutor(trusted_context, action_schemas, encode_batch, sink)` with `dispatch(record, committed_tick, basis_sha256)` and `dispatch_batch(records, committed_tick, basis_sha256)`. Enforced closed action schema resolution (`ACTION_UNAVAILABLE` vs `SCHEMA`), economic (`committed_tick + 1`) vs current-boundary (`new_game`, view commands, at-rest `save`) tick windows (`TICK_WINDOW`), contiguous per-stream sequence progression (`SEQUENCE`, `DUPLICATE_SEQ`, duplicate batch identity rejection before effects, and predecessor preservation on later rejection), single-use confirmation proposals for all 12 irreversible commands (`NEEDS_CONFIRM`, `STALE_CONFIRM`, `TARGET_MISMATCH`, `TERMS_MISMATCH`, `USED_CONFIRM`, and changed-command refusal), automated main-slot refusal (`CONSENT_MAIN_SAVE`), trusted owner-mandate enforcement, and UI action mapping (`buy_compute` -> `buy_asset` with `asset_type`, `start_training` -> `start_process` with `recipe_id`).
- `tests/test_godot_t2_adapter.py`: Added offline acceptance smoke tests covering enabled and OFF transport, partial/coincident/missing-publisher/missing-codec initialization refusals, all 6 B3 UI state families and invalid tokens, valid and invalid base/sidecar linkage, split/truncated/malformed outbox batches, `write_inbox_batch` pre-encoding validation and single sink call, tick/sequence rejection, UI action mapping, all 12 irreversible commands, confirmation binding mismatches, owner mandates, and `CONSENT_MAIN_SAVE` refusal.
- `.wavemind/bridge/outbox/gemini-spark/fx2-f9-godot-t2-mailbox-and-uitree-adapter/a1/result.json`: Recorded single-line bridge result JSON with source binding evidence and evidence answers E0..E4.
- `.wavemind/bridge/outbox/gemini-spark/fx2-f9-godot-t2-mailbox-and-uitree-adapter/a1/report.md`: Recorded builder task report.

## Test output observed
Command executed in VM:
```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_godot_t2_adapter tests.test_state_schema tests.test_cdp_pipe tests.test_api_path tests.test_layer_check tests.test_layers tests.test_repo_conventions
```
Observed output (VM timing omitted per instructions):
```
............................................
----------------------------------------------------------------------
Ran 44 tests

OK
```
Additional checks executed:
- `python3 tools/layer_check.py`: exit code 0 (0 violations).
- `python3 tools/anchors.py --q godot`: all `@anchor` IDs resolved and unique.

## Limitations
- Tests use an explicit offline test-only fixture codec (`_OFFLINE_FIXTURE_END_MARKER`) and in-memory / temporary session-owned JSON-L files; they do not prove runtime scene inventory, native batch durability, or live Holdings engine acceptance.
- Local admission results returned by `GodotExecutor.dispatch` reflect local adapter validation and proposal state, not authoritative engine outcomes or committed state hashes.

## ABSENT
- Native Holdings wire envelope format, completion-field spelling, and absolute transport budgets: AUSENTE.
- Runtime scene inventory and runtime cadence registry values: AUSENTE (injected by caller).
- External consent issuer, binding, expiry, and verifier for automated main-save irreversible commands: AUSENTE.
- Live Holdings runtime acceptance and native batch durability measurements: AUSENTE.
