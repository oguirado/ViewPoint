# Task fx2-f9-j4-godot-scorecard-e2e-simulation Report (a1)

## Source evidence
- Repository ref: `bridge/integration`
- Cloned commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Nonce: `77cacf32d72d602b`
- Bound source files read:
  - `wender/state/schema.py`
  - `wender/state/wender.state.v1.schema.json`
  - `docs/STATE.md`
  - `wender/perceive/cdp_pipe.py`
  - `wender/act/api_path.py`
  - `tests/test_state_schema.py`
  - `tests/test_cdp_pipe.py`
  - `tests/test_api_path.py`
  - `tests/test_layer_check.py`
  - `tests/test_layers.py`
  - `tests/test_repo_conventions.py`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `wender/state/schema.py`: `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
- **E1 (request_index 1)**: Verbatim line 92 of `wender/state/schema.py`: `def validate_state(s):`
- **E2 (request_index 2)**: SHA-256 of `docs/STATE.md`: `81d110832efa3fc357c4ab50ff4cd1a988e612fba4f7452d7fab759823bece01`
- **E3 (request_index 3)**: Verbatim line 27 of `wender/perceive/cdp_pipe.py`: `def frame(msg):`
- **E4 (request_index 4)**: Verbatim line 162 of `wender/act/api_path.py`: `def run_api_action(adapter: AppApiAdapter, spec: ApiCallSpec, confirm_irreversible: bool = False) -> dict:`

## Changes
- `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`:
  - Implemented offline contract test suite for Godot perception & executor adapters (`node_id_for_control_path`, `parse_ui_state`, `validate_uitree`, `read_outbox_batches`, `write_inbox_batch`, `GodotExecutor`).
  - Added `make_canonical_godot_base` producing valid `source.kind`='godot' base states passing `schema.validate_state`.
  - Added offline `FixtureCodec`, deterministic `FakeGodotEngine`, and independent `ExpectedSimulator` for Holdings scorecard 8-step simulation and replay.
  - Added positive contract test methods and separate negative control methods (wrong action, stale hash, missing chart cadence, truncated batch, duplicated applied outcome, reordered outcome).
  - Applied `@unittest.expectedFailure` to all contract methods targeting pending build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter`, importing absent target modules inside test method bodies.

## Test output observed
- Command: `python3 -m unittest tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation`
- Result:
```
xxxxxxxxxxxxx
----------------------------------------------------------------------
Ran 13 tests in 0.008s

OK (expected failures=13)
```
- Command: `python3 -m unittest tests.test_repo_conventions tests.test_layer_check`
- Result:
```
.........
----------------------------------------------------------------------
Ran 9 tests in 0.553s

OK
```

## Limitations
- This task provides contract test scaffolding for offline T2 rung simulation only; live Godot engine binaries, UI-tree vision rendering, and live network transports are outside scope.

## ABSENT
- None.
