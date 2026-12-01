# Report for fx2-f9-j1-godot-uitree-base-and-sidecar-validator / a1

## Source evidence
- Repository: `oguirado/wender-agent`
- Ref: `bridge/integration`
- Observed Commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Prompt evidence line: `PROMPT-ID fx2-f9-j1-godot-uitree-base-and-sidecar-validator a1 3800cda61405a298`

## Evidence answers
- E0 (request_index 0): `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
- E1 (request_index 1): `def validate_state(s):`
- E2 (request_index 2): `81d110832efa3fc357c4ab50ff4cd1a988e612fba4f7452d7fab759823bece01`
- E3 (request_index 3): `def frame(msg):`
- E4 (request_index 4): `def run_api_action(adapter: AppApiAdapter, spec: ApiCallSpec, confirm_irreversible: bool = False) -> dict:`

## Changes
- `tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py`: Contract tests for `wender.perceive.godot` APIs (`node_id_for_control_path` and `validate_uitree`). Contains positive controls (nonempty table and empty table) and negative controls (mutants covering box, boolean states, path-as-id, extra base field, malformed paths, duplicate IDs, digest mismatches, unknown sidecar fields, orphan/missing keys, wrong path hash, missing screen_id, malformed visible_range, sort direction, filter spec, zero page_size, boolean page index/tick, missing cadence, misplaced summaries, and inconsistent linkage). All new-behaviour test methods carry `@unittest.expectedFailure` with comment referencing build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter`.
- `.wavemind/bridge/outbox/jules/fx2-f9-j1-godot-uitree-base-and-sidecar-validator/a1/result.json`: Bridge result deliverable.
- `.wavemind/bridge/outbox/jules/fx2-f9-j1-godot-uitree-base-and-sidecar-validator/a1/report.md`: Bridge report deliverable.

## Test output observed
```
python3 -m unittest tests.test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator
xxxxxxxxxxxxxxxxxxxxxxxxxxxx
----------------------------------------------------------------------
Ran 28 tests in 0.007s

OK (expected failures=28)

python3 -m unittest tests.test_repo_conventions
.......
----------------------------------------------------------------------
Ran 7 tests in 0.319s

OK
```

## Limitations
None.

## ABSENT
None.
