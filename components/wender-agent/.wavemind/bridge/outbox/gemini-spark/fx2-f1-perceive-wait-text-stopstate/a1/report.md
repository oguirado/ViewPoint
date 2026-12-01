# Builder Report: fx2-f1-perceive-wait-text-stopstate (a1)

## Source evidence

Read from `oguirado/wender-agent` via `gemini-spark-mcp` (`get_file_contents`) with explicit `ref="bridge/integration"`:
- Prompt binding: `PROMPT-ID fx2-f1-perceive-wait-text-stopstate a1 8d7fce4b8adce4d7`
- Ref: `bridge/integration` (observed ref commit `820b9810cb986e037f7330f5e6c80a6d6ce4e517`; prior head `97a66e90c7b7886fefb9a969189363274b8f1213`; task card `observed_source_commit`: `2d4927d74ea7ad5b6e5b1dd30e0da759b316d917`).
- Task files: `.wavemind/bridge/inbox/gemini-spark/fx2-f1-perceive-wait-text-stopstate/a1/task.md` (`5f47104e8e13a9b3556d3d6bcde6460b0f1b61d1`), `task.json` (`b897cd268c85250a493fb39aa4b6b8d03b7f480e`).
- Bound files read at `ref="bridge/integration"`: `docs/spec/jq1_a6_perceive_primitives.md` (47,122 bytes, SHA-256 `96a1d6732ab7207d84d345134fef2834acccd18e3a23a4818a32c8be0c7a7db5`), `docs/spec/KNOWN_ISSUES_P1_WEB.md`, `wender/perceive/ax.py`, and all 26 bound `tests/test_*.py` modules.

## Evidence answers

- **E0 (`request_index: 0`)**: `96a1d6732ab7207d84d345134fef2834acccd18e3a23a4818a32c8be0c7a7db5`
- **E1 (`request_index: 1`)**: `Signature: `wait_done(snapshot_reader, rules, *, clock, sleep, max_polls, poll_interval_ms=100, timeout_ms=None)`. Executable reference: `tests/test_jq1_a6_perceive_primitives.py:126`; declarative ChatGPT profile: `tests/test_jq1_a6_perceive_primitives.py:480`.`

## Changes

- `wender/perceive/wait.py`: Implemented `wait_done` and `IncompleteTree` (WP1-02) per `docs/spec/jq1_a6_perceive_primitives.md` and `tests/test_jq1_a6_perceive_primitives.py:126` with pre-observation rule/budget validation, raw document-order reconstruction, full-payload equality, malformed-snapshot quiet reset, latest-turn positive scoping, global stop vetoes, integer-ms clock/sleep, `stable_unconfirmed` for empty positive selectors, and compatibility adapters for tuple/dict selectors, pruned nodes, unique group turns, `panel_collapsed`, `sleep_fn`, and legacy `quiet_snapshots=1` clamped to 2.
- `wender/perceive/text.py`: Implemented `extract` and `IncompleteTree` (WP1-04) per `tests/test_jq1_a6_perceive_primitives.py:226` with full-forest validation (including disconnected components), opaque wrapper traversal, boundary/target-article/whole-tree modes, identity-based `InlineTextBox` deduplication, code whitespace preservation, `excluded_roles_names` subtree omission, and terminal `trailers` stripping.
- `wender/perceive/stopstate.py`: Implemented pure `detect` and `IncompleteTree` (WP1-05) per `tests/test_jq1_a6_perceive_primitives.py:333` supporting raw AX lists, `STATE` dicts, and single-fixture mappings, fixed wall precedence/confidence, URL sanitization, frame-document vs script `src` discrimination, and required visible interactive AX cues for reCAPTCHA v2 and Turnstile.
- `tests/test_jq1_a6_*.py` (7 files) and `tests/test_jq1_a9_*.py` (6 files): Removed `@unittest.expectedFailure` from all 41 listed test methods, resolved stale pin contracts (`text`/`extraction_status` dict checks, `evidence` list checks, canonical `wender.perceive.wait.wait_done`, `wender.perceive.text.extract`, and `wender.perceive.stopstate.detect` imports, positive evidence in `wait_profile_budget` plus `stable_unconfirmed` control, valid `quiet_snapshots=2` in `wait_user_copy`, scripted `FakeCDP` reader and collapsed-panel/absent-progress checks in `gemini_deep_research_collapse_wait`, and minimal valid offline fixtures with exact receipt assertions).
- `.wavemind/bridge/outbox/gemini-spark/fx2-f1-perceive-wait-text-stopstate/a1/report.md` and `result.json`: Task deliverables.

## Test output observed

Gate command (VM):
`python3 -m unittest tests.test_jq1_a6_perceive_primitives tests.test_jq1_a6_stop_signals tests.test_jq1_a6_text_boundary tests.test_jq1_a6_text_subtree tests.test_jq1_a6_wait_anchor tests.test_jq1_a6_wait_profile_budget tests.test_jq1_a6_wait_user_copy tests.test_jq1_a9_chatgpt_effort_slider_switch tests.test_jq1_a9_gemini_deep_research_collapse_wait tests.test_jq1_a9_gemini_model_menuitemradio tests.test_jq1_a9_gemini_opaque_article_extract tests.test_jq1_a9_google_cookie_modal_modo_ia tests.test_jq1_a9_perplexity_diagonal_corridor_trap tests.test_ax tests.test_atspi_tree tests.test_layers tests.test_state_budget tests.test_state_schema tests.test_cdp_executor tests.test_coordinates tests.test_cdp_pipe tests.test_wa1_atspi_pins tests.test_wa1_executor_pins tests.test_vision_adapter tests.test_vision_engine_real tests.test_repo_conventions`
- Baseline (VM): `Ran 227 tests in 5.205s (VM) — OK (skipped=7, expected failures=41)` (`failures=0`, `errors=0`, `unexpected successes=0`, `expected failures=41`).
- Post-fix (VM): `Ran 232 tests in 6.102s (VM) — OK (skipped=7)` (`failures=0`, `errors=0`, `unexpected successes=0`, `expected failures=0`, `skipped=7`).
- `python3 tools/layer_check.py` (VM): exit code `0`.
- `python3 tools/reseal.py --check` (VM): `{"stale":[],"check":true}` (exit code `0`).

## Limitations

- All tests ran offline in the VM using synthetic AX graphs, local HTML fixtures, fake integer-ms clocks, `FakeCDP`, and mocked AT-SPI; timings (`5.205s` and `6.102s`) are VM timings.
- Separate Jules contract files (`fx2-f1-j1-wait-done-adversarial`, `fx2-f1-j2-text-extract-hierarchy`, `fx2-f1-j3-stopstate-wall-matrix`) were not modified per instructions.

## ABSENT

- Live browser/network measurements are **ABSENT** (offline VM only).
- End-to-end driver/explore/replay coordinator wiring outside allowed paths is **ABSENT**.
- Acceptance certification is **ABSENT** (collection evidence only).
