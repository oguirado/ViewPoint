# Bridge Task Report: fx2-f9-j2-godot-t2-mailbox-framing-and-ordering / attempt a1

## Source evidence
Repository oguirado/wender-agent at ref `bridge/integration` (commit `97a66e90c7b7886fefb9a969189363274b8f1213`).
Read source files directly via standard file read tools and verified using sha256 checksums in Python.
Prompt nonce: `30ad32a9b57d2faa`.

## Evidence answers
- **E0 (request_index 0)**: `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
  (SHA-256 of `wender/state/schema.py` at ref `bridge/integration`).
- **E1 (request_index 1)**: `def validate_state(s):`
  (Line 92 of `wender/state/schema.py` verbatim without line terminator).
- **E2 (request_index 2)**: `81d110832efa3fc357c4ab50ff4cd1a988e612fba4f7452d7fab759823bece01`
  (SHA-256 of `docs/STATE.md` at ref `bridge/integration`).
- **E3 (request_index 3)**: `def frame(msg):`
  (Line 27 of `wender/perceive/cdp_pipe.py` verbatim without line terminator).
- **E4 (request_index 4)**: `def run_api_action(adapter: AppApiAdapter, spec: ApiCallSpec, confirm_irreversible: bool = False) -> dict:`
  (Line 162 of `wender/act/api_path.py` verbatim without line terminator).

## Changes
- `tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py`: Created contract test suite for new Godot T2 mailbox framing, sequence admission, and uitree adapter APIs (`node_id_for_control_path`, `parse_ui_state`, `validate_uitree`, `read_outbox_batches`, `write_inbox_batch`, `GodotExecutor`). Included healthy controls and offline fixture codec. All contract methods for pending APIs carry `@unittest.expectedFailure` naming build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter`. Imports of absent target modules are deferred inside the decorated test methods.
- `.wavemind/bridge/outbox/jules/fx2-f9-godot-t2-mailbox-framing-and-ordering/a1/report.md`: Created bridge report document.
- `.wavemind/bridge/outbox/jules/fx2-f9-godot-t2-mailbox-framing-and-ordering/a1/result.json`: Created bridge result document in canonical single-line JSON format.

## Test output observed
```
....xxxxxxxxxxxxxxxxxxxxxxxxxxxx
----------------------------------------------------------------------
Ran 32 tests in 0.010s

OK (expected failures=28)
```

## Limitations
The production adapter implementation modules (`wender.perceive.godot` and `wender.act.godot_executor`) do not exist yet on this branch. As specified by the contract, all new-behavior test methods carry `@unittest.expectedFailure` until build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter` lands.

## ABSENT
None. All required files and evidence requests were verified on the local VM clone at commit `97a66e90c7b7886fefb9a969189363274b8f1213`.
