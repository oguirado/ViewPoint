# jq2a-m6-c2-budget-governor / a1 — builder report

## Source evidence

- Repository: oguirado/wender-agent via the installed GitHub connector in this chat.
- Explicitly resolved refs/heads/bridge/integration through the GitHub Git-ref endpoint to commit 21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b; the branch was created from that exact SHA. The task metadata cited 870b324da99518c0c6c82725e501c3b331cf99f3, an older snapshot. The actual observed ref controls this result.
- Read the exact task card and metadata under .wavemind/bridge/inbox/chatgpt/jq2a-m6-c2-budget-governor/a1/ using fetch_file(ref='bridge/integration').
- Read all nine bound source files at that explicit ref: docs/spec/jq1_a6_multiwindow_harvest.md, docs/spec/jq1_a7_actor_safety_contract.md, wender/act/actor.py, wender/act/cdp_executor.py, tests/test_jq1_a6_multiwindow_harvest.py, tests/test_fx2_f1_j3_stopstate_wall_matrix.py, tests/test_jq1_a6_stop_signals.py, tests/test_jq1_a6_wait_profile_budget.py, wender/perceive/cdp_pipe.py. Also inspected tools/layer_check.py for layer constraints.
- wender/perceive/session_registry.py was requested explicitly at bridge/integration and returned GitHub 404. The source is not silently substituted by a test implementation; the permitted frozen Handle fallback lives in the owned production module.
- SHA-256 evidence was computed on the UTF-8-decoded bytes returned by fetch_file (the SHA-256 implementation was checked against the standard abc test vector). Original Git blob IDs: harvest doc 93110d167902c59c9026f5e23d9fc50af98723d4; actor 18162d8073338ed1ecebc84c0baad1b865b29763.

## Evidence answers

- **E0 / request_index 0:** 44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2
- **E1 / request_index 1:** # JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)
- **E2 / request_index 2:** 44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e

## Changes

1. wender/act/budget_governor.py — atomically reserves both accounts, enforces a configured feasible service deadline and incarnation monotonicity, issues frozen single-use reservations, commits irreversible consumption, safely cancels provably unsent holds, and shares canonical capsule/child-screen credit. Commit e248de9aa80a1e464152e35ff36f72ca4b694efd.
2. tests/test_jq2a_m6_c2_budget_governor_implementation.py — 12 ordinary offline production-API tests: last-credit positive controls, cross-target global-exhaustion mutant, double-refund mutant, global and per-target contention barriers, duplicate cancellation, retries, deadlines, aliases and forbidden I/O. Commit 002b96857a5671486785bb6bca022fabc5f5d854.
3. docs/spec/jq2a_m6_c2_budget_governor.md — API rationale, conservation invariant, source coordinates, host composition prerequisites and explicitly blocked integration gates. Commit cc7a7818ef50eaf915e3e80a520c4189f7638e06.
4. .wavemind/bridge/outbox/chatgpt/jq2a-m6-c2-budget-governor/a1/report.md — this actual source, changes, tests and limitations log.
5. .wavemind/bridge/outbox/chatgpt/jq2a-m6-c2-budget-governor/a1/result.json — requested one-line collection metadata and three evidence answers.

All three implementation artifacts were read back from the task branch with GitHub's explicit-ref file reader. Their returned Git blob IDs matched git hash-object of the exact locally tested text: eebc945352da0a3377841ebd7aed15c40fa444e7, 585a9007af2448c632b7a567b7d9bd27cc6553c2, and 16eb449f05e2c41c0801a21adbf5586e14b8a509, respectively. No non-owned repository path was written.

## Test output observed

- **Sparse VM**, Python 3.13, command python3 -m unittest tests.test_jq2a_m6_c2_budget_governor_implementation: **Ran 12 tests in 0.007s — OK**. This uses the byte-identical production and test modules verified in the GitHub branch; it is not claimed to be an in-repository CI or host-system run. No live browser, Godot or process was launched. No frame was saved.
- An earlier **unpublished** draft test run had one fixture error (negative injected now_ns in a deadline case), corrected locally. A subsequent 15-test draft passed. The 12-test published version was run again, successfully. A first GitHub test publication attempt was not confirmed because a platform safety check rejected that call; the later authorized 12-test file creation succeeded and was verified, without changing write scope.
- Command attempted in sparse VM: python3 -m unittest tests.test_jq1_a6_multiwindow_harvest tests.test_fx2_f1_j3_stopstate_wall_matrix tests.test_jq1_a6_stop_signals tests.test_jq1_a6_wait_profile_budget. Result: **FAILED (errors=4)**, all four ModuleNotFoundError for the missing test modules in the sparse local checkout. These are environment/unavailable-module errors, **not** passing regression evidence or observed behavioral failures. The original modules were read from GitHub at the explicit integration ref, but no complete runnable checkout was available in this VM.
- No expectedFailure, wall-clock speed figure, fake test, or no-op was represented as an integration pass. The orchestrator must run the gate on its actual repository checkout.

## Limitations

Budget accounting is in-process; the host must supply authenticated canonical handles, verified identity/epoch/frame sequence, STOP-fenced claim/dispatch, per-send commitment before I/O, quarantine on UNKNOWN, and caller-owned original deadline/service coverage. The standalone reservation API does not implement scheduling fairness (unit DRR quantum, urgent EDF cap, submission ties), STOP transport fencing, Godot, or distributed recovery. No file outside the task's five allowed paths was edited. This pull request is collection, not acceptance.

## ABSENT

**AUSENTE:** canonical wender.perceive.session_registry provider at the observed ref; verified full prerequisite gate chain (identity and streams → ownership and perception → readiness → scheduling and Godot → scorecard); integrated scheduler/writer STOP fence; live transport and actor-lease reconciliation; complete runnable checkout of the four legacy offline regression modules in this VM. These missing integrations block production dispatch rather than being replaced by no-op success.
