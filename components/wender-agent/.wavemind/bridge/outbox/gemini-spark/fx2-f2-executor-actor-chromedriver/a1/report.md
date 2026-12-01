# Builder Report: fx2-f2-executor-actor-chromedriver (attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commits on `bridge/integration`:
  - `task.json` `observed_source_commit`: `1c95c8be2e15557b7b8901c0b542b0a2cf33e791`
  - Observed live `bridge/integration` head commits during MCP reads and branch creation: `97a66e90c7b7886fefb9a969189363274b8f1213` and `820b9810cb986e037f7330f5e6c80a6d6ce4e517` (only `.wavemind/bridge/` dispatch metadata changed between these commits; all 39 bound source files had identical Git blob SHAs).
- Prompt nonce binding: `PROMPT-ID fx2-f2-executor-actor-chromedriver a1 3bac9eed14819408`
- Bound files read and byte-verified at ref `bridge/integration` via GitHub MCP (`get_file_contents(..., ref="bridge/integration")`):
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f2-executor-actor-chromedriver/a1/task.md` (`4a2f7213e8c873bb49029cab068d6638c30d0c37`)
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f2-executor-actor-chromedriver/a1/task.json` (`27eb379184369cf9342d81e8703923e8f619773f`)
  - `wender/act/cdp_executor.py` (`62763ad9a3a768a01a1b2225cb3b43c821f1036d`, SHA-256 `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`)
  - `wender/act/actor.py` (`4ec08cb190668a9b3da00b4bad6953d2ccd0e966`, SHA-256 `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3`)
  - `wender/act/coordinates.py` (`4d6759f1776a2af933b204a03b514bc83b7f6c1a`, SHA-256 `28c965ce1a496ed34126086a8b0d9ae8346acb70e0628a0b6fc4a806ef0776e9`)
  - `wender/learn/chrome_driver.py` (`0024828ee6f97345714ccdda3e2a1233ae3cb864`, SHA-256 `de1c2d20f217f585f4647ec1a4e0c5a123e1fe9a8ae558f349cd6cdaffcc767f`)
  - All 35 bound test and specification files (`tests/test_jq1_a7_*.py`, `tests/test_jq1_a9_*.py`, `tests/test_known_issues_p1_web.py`, `tests/test_cdp_executor.py`, `tests/test_coordinates.py`, `tests/test_layers.py`, `tests/test_wa1_executor_pins.py`, `tests/test_layer_check.py`, `tests/test_repo_conventions.py`, `tests/test_p1_demo_chrome.py`, and `docs/spec/{KNOWN_ISSUES_P1_WEB,jq1_a7_keyboard_pointer_contract,jq1_a7_actor_safety_contract,jq1_a9_offline_replicas_blueprint}.md`).

## Evidence answers
- **E0 (`request_index: 0`)**: `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- **E1 (`request_index: 1`)**: `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3`
- **E2 (`request_index: 2`)**: `28c965ce1a496ed34126086a8b0d9ae8346acb70e0628a0b6fc4a806ef0776e9`
- **E3 (`request_index: 3`)**: `de1c2d20f217f585f4647ec1a4e0c5a123e1fe9a8ae558f349cd6cdaffcc767f`
- **E4 (`request_index: 4`)**: `OPS = ("click", "focus", "type", "select")`
- **E5 (`request_index: 5`)**: `    def acquire(self, who):`
- **E6 (`request_index: 6`)**: `        nodes = state.get("nodes", []) if isinstance(state, dict) else []`
- **E7 (`request_index: 7`)**: `    def test_bare_context_does_not_replace_body_exception(self):`
- **E8 (`request_index: 8`)**: `        self.assertEqual(`

## Changes
- `wender/act/cdp_executor.py`:
  - Extended `OPS` to `("click", "focus", "type", "select", "press", "insert_text", "hover", "lpath_click")`, added `KEYS` (`Enter`, `Escape`, `Tab`, `Backspace`, `ArrowLeft`, `ArrowUp`, `ArrowRight`, `ArrowDown`) and `EDITABLE_ROLES` (`textbox`, `searchbox`, `combobox`).
  - Implemented `press` validation (key allowlist, integer modifiers in `[0, 15]`, `nontext`/`enter_text` profile rules, rejection of caller-supplied text) and `Input.dispatchKeyEvent` down/up dispatch.
  - Implemented `insert_text` preconditions (editable target role in `EDITABLE_ROLES`, non-disabled state `disabled != "true"`, string `text`), DOM focus via `Runtime.callFunctionOn`, and literal `Input.insertText` dispatch.
  - Implemented `hover` (single `mouseMoved` to integer box centre `(x + w // 2, y + h // 2)`) and `lpath_click` (orthogonal elbow movement `(cx, oy)` by default or `(ox, cy)` when `waypoint_policy == "vertical_first"`, followed by `mouseMoved`, `mousePressed`, and `mouseReleased` at `(cx, cy)`), refusing `irreversible=True` on pointer operations.
  - Repaired unchanged-snapshot verification for `click` with `expect=None` on stateful/menu controls so unchanged JS clicks fail AX verification and route to reversible coordinate fallback when `allow_coordinates=True`.
  - Repaired F-ACT-05 and fresh-snapshot gates: required recorded non-empty `fp_exact`, rejected `established=True` matches, enforced fail-closed fresh-snapshot gate (`G1`) on initial and retry attempts before any transport call, required fresh non-disabled `backend_id`, and removed reuse of saved gate snapshots as post-dispatch verification.
- `wender/act/actor.py`:
  - Repaired `choose_path` (F-ACT-06) to reject bare `str`, `bytes`, and `bytearray` inputs with `ValueError` and non-string elements with `TypeError`.
  - Repaired `ActorLock` (F-ACT-01, F-ACT-02, F-ACT-04): validated non-empty string actor identity in `acquire(who)` before touching the primitive lock, published `holder` before primitive acquisition and retained `holder` until primitive release completes, validated optional `who` ownership in `release(who=None)`, and rejected bare or nested unacquired `__enter__` with `ActorBusy` without calling `release()` on unentered context exit.
- `wender/act/coordinates.py`:
  - Added strict non-boolean integer validation (`_is_int`) across `box_center`, `css_to_device`, `plan_click`, `plan_hover`, `plan_lpath_click`, and `plan_type`.
- `wender/learn/chrome_driver.py`:
  - Updated `ChromeDriver.candidate_actions` to filter `role in ax.ACTIONABLE_ROLES` instead of `role in ("link", "button")`.
- `tests/test_jq1_a7_actor_safety_contract.py`, `tests/test_jq1_a7_bare_lock.py`, `tests/test_jq1_a7_holder_order.py`, `tests/test_jq1_a7_hover_centre.py`, `tests/test_jq1_a7_insert_preconditions.py`, `tests/test_jq1_a7_insert_unicode.py`, `tests/test_jq1_a7_lpath_corridor.py`, `tests/test_jq1_a7_path_shape.py`, `tests/test_jq1_a7_press_enter.py`, `tests/test_jq1_a7_press_guards.py`, `tests/test_jq1_a7_unchanged_fallback.py`, `tests/test_jq1_a9_chatgpt_candidate_actions_roles.py`, `tests/test_jq1_a9_google_ai_mode_combobox_enter.py`, `tests/test_known_issues_p1_web.py`, `tests/test_p1_demo_chrome.py`, `tests/test_cdp_executor.py`:
  - Promoted all owned F2 `@unittest.expectedFailure` pins to ordinary passing tests and applied the justified bare-lock (`test_bare_context_does_not_replace_body_exception`), ChromeDriver candidate (`test_candidate_actions_and_irreversible_marking`), and fresh-reader/unsupported-op (`test_cdp_executor.py`) fixture updates, plus focused regression tests for wrong-owner `release` and retry fresh-gate drift refusal.
- `tests/test_jq1_a9_offline_replicas_blueprint.py`:
  - Promoted `KnownExecutorGap.test_wp1_03_unchanged_js_click_should_open_pointer_submenu` to an ordinary pass and replaced `ProposedProductionAdapter` and `MissingProductionOperations` with explicit fixture adapters and canonical assertions for the F1 interfaces (`wait_done` callable snapshot reader + integer-ms clock/sleep + `done/polls/completion_status` receipt, `extract` `text/extraction_status` envelope, and `detect` `is_stop/reason/confidence/evidence` envelope), preserving the user-copy, footer, and wall witnesses and keeping `ProposedProfileAdapter` reference tests intact.

## Test output observed
1. Acceptance gate command executed in VM (`[VM]`):
```
python3 -m unittest tests.test_jq1_a7_actor_safety_contract tests.test_jq1_a7_bare_lock tests.test_jq1_a7_holder_order tests.test_jq1_a7_hover_centre tests.test_jq1_a7_insert_preconditions tests.test_jq1_a7_insert_unicode tests.test_jq1_a7_lpath_corridor tests.test_jq1_a7_path_shape tests.test_jq1_a7_press_enter tests.test_jq1_a7_press_guards tests.test_jq1_a7_unchanged_fallback tests.test_jq1_a9_chatgpt_candidate_actions_roles tests.test_jq1_a9_five_replicas_e2e_harness tests.test_jq1_a9_google_ai_mode_combobox_enter tests.test_jq1_a9_offline_replicas_blueprint tests.test_known_issues_p1_web tests.test_cdp_executor tests.test_coordinates tests.test_layers tests.test_wa1_executor_pins tests.test_layer_check tests.test_repo_conventions tests.test_jq1_a7_keyboard_pointer_contract tests.test_jq1_a7_box_replies tests.test_jq1_a7_fallback_failures tests.test_jq1_a7_fresh_geometry tests.test_jq1_a7_rename_recovery tests.test_jq1_a7_resolve_shapes tests.test_jq1_a9_gemini_model_menuitemradio tests.test_jq1_a9_perplexity_diagonal_corridor_trap tests.test_p1_demo_chrome.TestChromeDriverUnit
```
Observed output (`[VM]`):
```
....................................................................x...........xx.xx.................xxx........x.xx........................................................................................................xxx....xxx...
----------------------------------------------------------------------
Ran 234 tests in 9.106s

OK (expected failures=17)
```
- Failures: `0`
- Errors: `0`
- Unexpected successes: `0`
- Promoted F2 pins now passing as ordinary tests: `25` (`test_jq1_a7_actor_safety_contract`, `test_jq1_a7_bare_lock` x2, `test_jq1_a7_holder_order` x2, `test_jq1_a7_hover_centre`, `test_jq1_a7_insert_preconditions`, `test_jq1_a7_insert_unicode` x2, `test_jq1_a7_lpath_corridor` x3, `test_jq1_a7_path_shape` x2, `test_jq1_a7_press_enter` x2, `test_jq1_a7_press_guards` x4, `test_jq1_a7_unchanged_fallback` x2, `test_jq1_a9_chatgpt_candidate_actions_roles`, `test_jq1_a9_google_ai_mode_combobox_enter`, `test_jq1_a9_offline_replicas_blueprint.KnownExecutorGap`, `test_known_issues_p1_web.test_wp1_03_executor_has_keyboard_ops`).
- Residual expected failures (`17`): All `17` remaining `expected failures` in the gate are WP1-02 / WP1-04 / WP1-05 pins awaiting `fx2-f1-perceive-wait-text-stopstate` (`wender/perceive/wait.py`, `wender/perceive/text.py`, `wender/perceive/stopstate.py`) to be merged into `bridge/integration`.

2. Integrated F-ACT-05 verification (`tests.test_jq1_a7_fingerprint_gate`, `[VM]`):
```
python3 -m unittest -v tests.test_jq1_a7_fingerprint_gate
```
Observed output (`[VM]`):
- `test_irreversible_action_refused_when_fp_exact_is_none_override`: `unexpected success`
- `test_irreversible_action_refused_when_target_fp_exact_is_null`: `unexpected success`
- `test_irreversible_action_succeeds_with_valid_exact_fingerprint`: `ok`
Both F-ACT-05 refusal pins pass their substantive assertions; decorator removal on `tests/test_jq1_a7_fingerprint_gate.py` remains with its owner (`fx2-f1-ax-browser-atspi-hardening`) outside our `write_paths`.

3. Canonical F1 adapter verification (`ProposedProductionAdapter` in `tests/test_jq1_a9_offline_replicas_blueprint.py` against `tests.test_jq1_a6_perceive_primitives.{wait_done,extract,detect}`, `[VM]`):
- `wait_done` on idle user-copy witness: `{'done': False, 'polls': 4, 'completion_status': 'timeout'}` (`OK`)
- `wait_done` on done assistant turn: `{'done': True, 'polls': 2, 'completion_status': 'confirmed_by_adapter'}` (`OK`)
- `extract` on done assistant turn removing footer/trailers: `{'text': "Resumen\nUna respuesta determinista conserva todo el texto original, incluidos acentos, listas y código, aunque supere sesenta y cuatro bytes.\nPrimer punto\nclave valor\nprint('hola')", 'extraction_status': 'clean'}` (`OK`)
- `detect` on Google `/sorry/index` wall: `{'is_stop': True, 'reason': 'google_sorry', 'confidence': 100, 'evidence': [{'kind': 'url', 'value': 'https://www.google.com/sorry/index'}]}` (`OK`)

## Limitations
- All test executions and timings are `[VM]` using offline `FakeCdp` and in-memory AX fixtures; no live browser, network, display, or D-Bus service was invoked.
- Prerequisite `fx2-f1-perceive-wait-text-stopstate` (`wender/perceive/{wait,text,stopstate}.py`) and the later F2 Jules test modules (`fx2-f2-j1` through `fx2-f2-j5`) have not yet been merged into `bridge/integration` at the time of branch creation, so the 17 WP1-02/04/05 pins remain marked `@unittest.expectedFailure` until F1 is integrated.

## ABSENT
- Live Chromium / host-level end-to-end execution (`CHROME_BIN` unset in offline VM).
- Merged `wender/perceive/wait.py`, `wender/perceive/text.py`, and `wender/perceive/stopstate.py` on `bridge/integration` (owned by `fx2-f1-perceive-wait-text-stopstate`).
- Merged `tests/test_fx2_f2_j*.py` modules on `bridge/integration` (owned by `fx2-f2-j1..j5`).
