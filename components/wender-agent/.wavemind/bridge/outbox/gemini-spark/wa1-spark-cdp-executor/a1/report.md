# Builder Report: wa1-spark-cdp-executor (attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed head commit on `bridge/integration`: `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9` (`task.json` records `observed_source_commit` `9c463a15ed08a9a1c23752ea70d43caa0be95afa`; none of the 14 bound files changed between those commits).
- Prompt nonce binding: `PROMPT-ID wa1-spark-cdp-executor a1 1922817544ce7bdd`
- Bound files read and byte-verified at ref `bridge/integration` via GitHub MCP (`get_file_contents` blob SHAs and `get_commit` patches):
  - `.wavemind/bridge/inbox/gemini-spark/wa1-spark-cdp-executor/a1/task.md` (`ae61629a125049e8c81bd0d524bfb2b84f4ece9e`)
  - `.wavemind/bridge/inbox/gemini-spark/wa1-spark-cdp-executor/a1/task.json` (`f9f157fcea3fe679f43eaf6f9f2d94a38a5c23cc`)
  - `llms.txt` (`544c1174230a627f204c2aa8772afbd8cbe03ba1`)
  - `AGENTS.md` (`58379f6aa4545cf3281e7bd8896105b35229f968`)
  - `docs/STATE.md` (`b3fef5fc8824c19a049a28db02dfb6b9d6963968`)
  - `hyperbooks/HB-WA-a0-arch/book.md` (`1b76f95fa5d63f72b5ae35fa2972a5ce2d38e63b`)
  - `wender/state/schema.py` (`29811dd9c5c4bcd64a68a54c177edb3c485a5e00`)
  - `tests/test_repo_conventions.py` (`a74b31d94dce838ddb83d852a3da169e16d8217b`)
  - `tests/test_layers.py` (`941dfce19d8750bb31c9eb9f2f182c201b7242e5`)
  - `tools/anchors.py` (`6ff5646b5a6544cd29b2f06aea9f15113485383a`)
  - `wender/act/actor.py` (`4ec08cb190668a9b3da00b4bad6953d2ccd0e966`)
  - `wender/perceive/ax.py` (`5242a502ef59ec154b780aded124fcb5732d361d`)
  - `wender/perceive/cdp_pipe.py` (`642ce9bef372026826636697b67ca7304f690b77`)
  - `wender/perceive/browser.py` (`bb17bba78a788417ac17347f08b3e7ab3c14ab19`)
  - `tests/test_ax.py` (`8ed6c48ecb3d1184e107759d4cc50bbce7f20a46`)
  - `hyperbooks/HB-WA-s2-act/book.md` (`ee806108098313b42b182253c1870d9feba69d20`)
- Conflict note: The generic objective text mentions branch pattern `web/TOOL/TASK-ID`, whereas the explicit `WRITE RULE` in the prompt and `writer_branch` in `task.json` require branch `bridge/wa1-spark-cdp-executor/a1` targeting `bridge/integration`. Followed the explicit `WRITE RULE` (`bridge/wa1-spark-cdp-executor/a1`).

## Evidence answers
- **E0 (`request_index: 0`, `wender/act/actor.py` line 54 at `bridge/integration`)**:
  `def execute(path, action):`
- **E1 (`request_index: 1`, `wender/perceive/ax.py` line 298 at `bridge/integration`)**:
  `def level_allows_irreversible(level):`

## Changes
- `wender/act/cdp_executor.py`: Created Layer 2 `ACT` module (`id`: `wa.act.cdp_executor`, `deps`: `["wa.perceive.ax","wa.state.schema"]`, `book`: `HB-WA-s2-act`) with anchored public symbols `OPS`, `JS_BY_OP`, `ActionError`, and `run_ax_action`. Resolves target node IDs from pruned AX nodes, enforces the `wender.perceive.ax.match` + `wender.perceive.ax.level_allows_irreversible` gate on irreversible actions, executes `DOM.scrollIntoViewIfNeeded`, `DOM.resolveNode`, and `Runtime.callFunctionOn` with fixed per-op JavaScript functions (`click`, `focus`, `type`, `select`), waits `wait_ms` via `sleep`, verifies `expect` (`target_states` and `target_name`) on fresh `read_nodes()` output with bounded retries up to `retries`, optionally falls back to `Input.dispatchMouseEvent` (`mouseMoved`, `mousePressed`, `mouseReleased`) at the integer box centre when `allow_coordinates=True`, `op == "click"`, and `not irreversible`, and returns canonical integer/string receipts validated via `wender.state.schema.dumps`.
- `tests/test_cdp_executor.py`: Added unit tests using `FakeCdp` and `ScriptedReadNodes` covering `click`, `focus`, `type`, and `select`, retry after a transient `CdpError`, verification failure exhausting `retries` without raising, refusal of an irreversible action matched only at `L2_NAME`, coordinates fallback disabled by default and enabled when `allow_coordinates=True` (and never used for irreversible actions), `ActionError` on bad inputs, and canonical JSON serialization via `wender.state.schema.dumps`.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-cdp-executor/a1/result.json`: Single-line bridge result JSON payload.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-cdp-executor/a1/report.md`: This builder report.

## Test output observed
Command executed in VM (`[VM]`):
```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_cdp_executor tests.test_ax tests.test_layers tests.test_repo_conventions -v
```
Output (`31` tests run in `1.452s [VM]`, `OK`):
```
test_bad_inputs_raise_action_error (tests.test_cdp_executor.TestCdpExecutor.test_bad_inputs_raise_action_error) ... ok
test_coordinates_fallback_off_by_default_and_on_when_allowed (tests.test_cdp_executor.TestCdpExecutor.test_coordinates_fallback_off_by_default_and_on_when_allowed) ... ok
test_each_op_dispatches_fixed_js_and_verifies (tests.test_cdp_executor.TestCdpExecutor.test_each_op_dispatches_fixed_js_and_verifies) ... ok
test_irreversible_allowed_at_l0_and_never_uses_coordinates (tests.test_cdp_executor.TestCdpExecutor.test_irreversible_allowed_at_l0_and_never_uses_coordinates) ... ok
test_irreversible_refused_when_matched_only_at_l2_name (tests.test_cdp_executor.TestCdpExecutor.test_irreversible_refused_when_matched_only_at_l2_name) ... ok
test_retry_after_transient_cdp_error (tests.test_cdp_executor.TestCdpExecutor.test_retry_after_transient_cdp_error) ... ok
test_verification_failure_exhausts_retries_without_raising (tests.test_cdp_executor.TestCdpExecutor.test_verification_failure_exhausts_retries_without_raising) ... ok
test_canon_format (tests.test_ax.TestAx.test_canon_format) ... ok
test_cycle_does_not_hang (tests.test_ax.TestAx.test_cycle_does_not_hang) ... ok
test_match_ladder (tests.test_ax.TestAx.test_match_ladder) ... ok
test_normalize_name (tests.test_ax.TestAx.test_normalize_name) ... ok
test_prune_rules (tests.test_ax.TestAx.test_prune_rules) ... ok
test_raw_tree_retries_then_raises (tests.test_ax.TestAx.test_raw_tree_retries_then_raises) ... ok
test_sha_independent_of_ids_and_list_order (tests.test_ax.TestAx.test_sha_independent_of_ids_and_list_order) ... ok
test_stable_sha_ignores_state (tests.test_ax.TestAx.test_stable_sha_ignores_state) ... ok
test_index_and_summary (tests.test_layers.TestAtspi.test_index_and_summary) ... ok
test_no_bus (tests.test_layers.TestAtspi.test_no_bus) ... ok
test_choose_path (tests.test_layers.TestLadderAct.test_choose_path) ... ok
test_choose_rung (tests.test_layers.TestLadderAct.test_choose_rung) ... ok
test_single_actor (tests.test_layers.TestLadderAct.test_single_actor) ... ok
test_stubs_raise (tests.test_layers.TestLadderAct.test_stubs_raise) ... ok
test_reproduced_share_counts_only_verified (tests.test_layers.TestLearn.test_reproduced_share_counts_only_verified) ... ok
test_program_map (tests.test_layers.TestRemember.test_program_map) ... ok
test_skill_admission (tests.test_layers.TestRemember.test_skill_admission) ... ok
test_anchors_unique (tests.test_repo_conventions.TestConventions.test_anchors_unique) ... ok
test_llms_and_agents_size (tests.test_repo_conventions.TestConventions.test_llms_and_agents_size) ... ok
test_module_headers (tests.test_repo_conventions.TestConventions.test_module_headers) ... ok
test_no_image_files (tests.test_repo_conventions.TestConventions.test_no_image_files) ... ok
test_books_admitted (tests.test_repo_conventions.TestHyperbooks.test_books_admitted) ... ok
test_manifests_fresh (tests.test_repo_conventions.TestHyperbooks.test_manifests_fresh) ... ok
test_node_tests_pass (tests.test_repo_conventions.TestJs.test_node_tests_pass) ... ok

----------------------------------------------------------------------
Ran 31 tests in 1.452s

OK
```

## Limitations
- All unit tests use `FakeCdp` and `ScriptedReadNodes` in-memory fakes per repository test rules (no live Chromium process in unit tests).
- `wender/act/actor.py` (`execute`) remains a v0 stub raising `NotImplementedError` as required by the task contract and `tests/test_layers.py`.

## ABSENT
- Live headless Chromium execution latency and real-page action verification rates: AUSENTE (unit tests run against deterministic fakes in `[VM]`).
