# Worker Report: fx2-f3-tab-manager-harvest-and-cdp-isolation (a1)

## Source evidence

All bound files and task metadata were read directly from `oguirado/wender-agent` at explicit ref `bridge/integration` via the connected GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit`):
- **PROMPT-ID**: `PROMPT-ID fx2-f3-tab-manager-harvest-and-cdp-isolation a1 9a387caaa8918d9d`
- **Requested ref**: `bridge/integration`
- **Observed commit on `bridge/integration`**: `820b9810cb986e037f7330f5e6c80a6d6ce4e517` (branch base commit; initial read at `97a66e90c7b7886fefb9a969189363274b8f1213`; `task.json` `observed_source_commit`: `f83db2883027f482f0f2fa1191e10ea9cc836a0c`; `dispatch_commit`: `541b787c78b0682fbc25dd5e659bb1fe2d802002`)
- **Task card & metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f3-tab-manager-harvest-and-cdp-isolation/a1/task.md` (blob `a1241a932cf0bc23ce5b656e720be5d7ff71cf4e`, 10726 bytes)
  - `.wavemind/bridge/inbox/gemini-spark/fx2-f3-tab-manager-harvest-and-cdp-isolation/a1/task.json` (blob `8f0f9d1305c025d36f1492f0eb99e2876fa6c7a1`, 3802 bytes)
- **Bound source files read and byte-verified against Git blob SHAs at `bridge/integration`**:
  - `wender/perceive/cdp_port.py` (blob `1876ed753adfa8a5d75a72b105a3af3b8dff8535`, 5198 bytes, SHA-256 `8039995a9a91a8f0d91226b05408473059cfbdd0e7c4a65f0e23dd72a9077b46`)
  - `wender/perceive/cdp_pipe.py` (blob `642ce9bef372026826636697b67ca7304f690b77`, 9328 bytes, SHA-256 `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`)
  - `docs/spec/jq1_a6_multiwindow_harvest.md` (blob `93110d167902c59c9026f5e23d9fc50af98723d4`, 43041 bytes, SHA-256 `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`)
  - `docs/spec/KNOWN_ISSUES_P1_WEB.md` (blob `dcbb2fcd2ab06b258c8397765ded0854ddefcbc8`, 2590 bytes)
  - `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md` (blob `277e1c504846dfd9b1c3f66a433e3572a4e379f5`, 58289 bytes)
  - `tests/test_jq1_a6_multiwindow_harvest.py` (blob `954839681c1c9db12cf86081302c64a77a6dcc48`, 63777 bytes)
  - `tests/test_jq1_a6_navigate_isolation.py` (blob `49d4ffbae606cc5b6256719908b4e435d11ce363`, 1913 bytes)
  - `tests/test_jq1_a6_reply_retention.py` (blob `1a914e806923188ccc59a5d14c1a55780f948fb7`, 7157 bytes)
  - `tests/test_jq1_a6_startup_cleanup.py` (blob `0f9f478e68bfbfa6e111b49f58672876a6466fec`, 5123 bytes)
  - `tests/test_cdp_pipe.py` (blob `fcd4ef21c589f6ff53a705bf0dc7d2dfd8f78f15`, 2859 bytes)
  - `tests/test_known_issues_p1_web.py` (blob `08a1b70196e0923f2585336ecf70d2699843f5b5`, 2097 bytes)

## Evidence answers

- **E0 (`request_index: 0`)**: `8039995a9a91a8f0d91226b05408473059cfbdd0e7c4a65f0e23dd72a9077b46`
- **E1 (`request_index: 1`)**: `180b687fb6baa4d94954c3a4e14159b30e34bf81a4c967b3e8d93a47b4e1b433`
- **E2 (`request_index: 2`)**: `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2`
- **E3 (`request_index: 3`)**: `| WP1-06 | One tab per tool, attach-only | The tools attach to an already-open tab; a missing tab returns rc 2 (MESH JQ1 S1 lost one attempt). Sites cannot run in parallel tabs. | A tab manager in `cdp_port`: `ensure_tab(url_prefix, open_url)` opens or reuses one tab per site through `Target.createTarget`, then navigates straight to the site route. Workers then use several tabs in parallel (one per site, one question per tab at a time) under a per-site lease. Operator idea, 2026-10-19. |`
- **E4 (`request_index: 4`)**: `    def start(self):`
- **E5 (`request_index: 5`)**: `    def _read_loop(self):`
- **E6 (`request_index: 6`)**: `    def navigate(self, session_id, url, timeout=None):`
- **E7 (`request_index: 7`)**: `    def test_wp1_06_production_ensure_tab_open_or_reuse_is_absent(self):`
- **E8 (`request_index: 8`)**: `    def test_navigate_preserves_concurrent_session_load_events(self):`
- **E9 (`request_index: 9`)**: `    def test_cdp_pipe_unsolicited_reply_retention_bounded(self):`
- **E10 (`request_index: 10`)**: `    def test_cdp_pipe_start_cleanup_on_popen_failure(self):`

## Changes

1. **`wender/perceive/cdp_pipe.py`**:
   - **Startup Guard & Full Fault Rollback (`S1-F2`)**: `CdpPipe.start()` rejects a running repeat (`self.proc is not None and self.proc.poll() is None`) with `CdpError("CdpPipe is already running")` before allocating a profile directory, pipes, or subprocess. Any partial failure across `tempfile.mkdtemp`, first `os.pipe()`, second `os.pipe()`, `subprocess.Popen`, or reader-thread `start()` terminates/reaps only the local child if spawned, closes each owned file descriptor in `{cmd_r, cmd_w, rep_r, rep_w}` at most once, removes the temporary profile directory via `_rmtree_profile`, clears stale instance attributes, and re-raises the original exception. `CdpPipe.close()` is safe after partial starts and repeated invocations, clearing state before closing descriptors once, catching `Browser.close` send failures and wait timeouts, killing on wait timeout, and removing the temporary profile directory while preserving the pipe-owned `Browser.close` lifecycle.
   - **Bounded Reply Retention & Active Waiter Protection (`S1-F3`)**: Added `_pending` and `_store_reply_locked(msg)` synchronized under `self._cv`. `send()` checks active waiter capacity (`len(pending) >= EVENT_BUFFER`) and refuses admission before allocating a command ID or writing to the transport if capacity is exhausted; it purges any stale pre-existing reply with the same ID, registers `mid` in `_pending` before writing, and cleans up `_pending` on write failure or timeout. `_store_reply_locked(msg)` (shared by `CdpPipe._read_loop` and `CdpPort._read_loop`) delivers first completions for active waiter IDs without eviction or duplicate overwrites, and bounds unsolicited/timed-out replies in FIFO order so `len(self._replies) <= EVENT_BUFFER` (1024) at all times.
   - **Session-Scoped Load Purge (`S1-F4`)**: `CdpPipe.navigate(session_id, url, timeout=None)` acquires `self._cv` and removes only buffered `Page.loadEventFired` events matching `e.get("sessionId") == session_id` prior to sending `Page.navigate`, preserving sibling sessions' buffered load events and relative ordering.

2. **`wender/perceive/cdp_port.py`**:
   - **Tab Handle & Production Tab Manager (`WP1-06`)**: Added `TabHandle` dataclass (`target_id`, `session_id`, `target_owned`, `session_owned`, `tab_owned`, `target_ownership`, `session_ownership`, `close()`, and dict-like accessors) and `CdpPort.ensure_tab(url_prefix, open_url, selected_target=None, timeout=None)`. Validates explicit `https://` scheme, non-empty lowercase hostname, effective port (`443`), absence of URL credentials, and same-origin `open_url` before issuing any CDP command. Filters `Target.getTargets` to `type == "page"` targets on the exact normalized origin and prefix. Reuses a single matching page target without `Target.createTarget`; rejects `>1` matches without a valid `selected_target` (`AMBIGUOUS_TARGET: explicit selection required`) without guessing by arrival order; rejects an invalid `selected_target` hint (`explicit target is not a matching page`) without fallback creation; creates exactly once at `open_url` via `Target.createTarget` on a true miss (`0` matches). Attaches with `flatten: True`, immediately records acknowledged session and created-target ownership so partial failures clean up only owned resources, enables `Page.enable`, purges only that session's stale `Page.loadEventFired` events, dispatches `Page.navigate(url=open_url)`, and awaits correlated `Page.loadEventFired` on that session.
   - **Reader Reply Bound & Safe `close()`**: Updated `CdpPort._read_loop()` to route replies with `"id"` through `self._store_reply_locked(msg)` under `self._cv`. Preserved legacy `attach_url()` first-match behavior and made `CdpPort.close()` detach only acknowledged owned sessions idempotently, preserving caller pages and never sending `Browser.close`.

3. **`wender/perceive/harvest.py`**:
   - Implemented the offline multi-window harvest broker (`HarvestBroker`) and injectable W8-style shared lease authority (`SharedLeaseAuthority`) with documented public docstrings and receipt schemas (`HarvestSite`/`SiteConfig`, `CallerTab`/`ExplicitSelection`, `LeaseToken`, `LeaseError`/`LeaseCredentialError`, `LeaseBusy`/`LeaseContentionError`, `FencedError`/`FencedDispatchError`, `TransientReadError`/`TransientObservationError`, `SessionQueues`/`SessionEventBuffers`, `HarvestJob`, `make_event`).
   - Enforces normalized per-origin leases (`(scheme, host, port)`) across broker instances, monotonic non-wrapping per-site generations, separate `navigation` epoch, atomic credential validation (`holder`, `epoch`, `token`, `site`, `question_id`, `generation`) before every effective operation and on release, bounded per-session queues with isolated overflow failure, bounded pre-`Page.enable` early event buffer, caller-session collision rejection, strict 6-field provenance verification at ingress and consumption, independent `completion_status` and `extraction_status`, immediate STOP fencing (prioritized over completion and retries with persistent site tombstones and zero post-STOP dispatch), local and global cancellation with late create/attach acknowledgement accounting, whole-job injected-clock deadlines, and unfenced cleanup isolation (`Target.detachFromTarget` on owned sessions, `Target.closeTarget` only on broker-created targets, never connection-wide `close()` or `Browser.close`).

4. **`tests/test_jq1_a6_multiwindow_harvest.py`**:
   - Removed `@unittest.expectedFailure` from `test_wp1_06_production_ensure_tab_open_or_reuse_is_absent` and `test_s1_f4_production_navigate_must_preserve_other_session_load`.
   - Updated the owned `ProductionPins.test_wp1_06_production_ensure_tab_open_or_reuse_is_absent` fake fixture so `Page.navigate` queues deterministic immediate `Page.loadEventFired` evidence for the navigated session.

5. **`tests/test_jq1_a6_navigate_isolation.py`**:
   - Removed `@unittest.expectedFailure` from `test_navigate_preserves_concurrent_session_load_events`.

6. **`tests/test_jq1_a6_reply_retention.py`**:
   - Removed `@unittest.expectedFailure` from `test_cdp_pipe_unsolicited_reply_retention_bounded` and `test_cdp_port_unsolicited_reply_retention_bounded`.

7. **`tests/test_jq1_a6_startup_cleanup.py`**:
   - Removed `@unittest.expectedFailure` from `test_cdp_pipe_start_cleanup_on_popen_failure` and `test_cdp_pipe_repeat_start_guarded`.

8. **`tests/test_fx2_f3_harvest_production.py`**:
   - Added 17 production gate tests across `TestProductionEnsureTabAndPortIsolation`, `TestProductionReplyRetentionAndCapacityBounds`, `TestProductionPipeStartupAndTeardownFaults`, and `TestProductionHarvestBrokerAndSharedLeases`, covering all required positive behaviors and negative controls (including 5,000 deterministically scheduled timed-out commands verifying `len(pipe._replies) <= EVENT_BUFFER` after every message).

## Test output observed

Command executed in VM:
```
python3 -m unittest -v tests.test_jq1_a6_multiwindow_harvest tests.test_jq1_a6_navigate_isolation tests.test_jq1_a6_reply_retention tests.test_jq1_a6_startup_cleanup tests.test_cdp_pipe tests.test_known_issues_p1_web.CdpPortSafety tests.test_fx2_f3_harvest_production
```

Summary of results (`3.296s [VM]`):
- **Total**: `Ran 91 tests in 3.296s [VM] — OK` (0 failures, 0 errors, 0 expected failures, 0 unexpected successes).
- **7 target pins turned green (with `@unittest.expectedFailure` removed)**:
  1. `tests.test_jq1_a6_multiwindow_harvest.ProductionPins.test_wp1_06_production_ensure_tab_open_or_reuse_is_absent` ... `ok`
  2. `tests.test_jq1_a6_multiwindow_harvest.ProductionPins.test_s1_f4_production_navigate_must_preserve_other_session_load` ... `ok`
  3. `tests.test_jq1_a6_navigate_isolation.TestNavigateIsolation.test_navigate_preserves_concurrent_session_load_events` ... `ok`
  4. `tests.test_jq1_a6_reply_retention.TestReplyRetentionAdversarial.test_cdp_pipe_unsolicited_reply_retention_bounded` ... `ok`
  5. `tests.test_jq1_a6_reply_retention.TestReplyRetentionAdversarial.test_cdp_port_unsolicited_reply_retention_bounded` ... `ok`
  6. `tests.test_jq1_a6_startup_cleanup.TestStartupCleanupAndAttachUrl.test_cdp_pipe_start_cleanup_on_popen_failure` ... `ok`
  7. `tests.test_jq1_a6_startup_cleanup.TestStartupCleanupAndAttachUrl.test_cdp_pipe_repeat_start_guarded` ... `ok`
- **67 normally passing healthy controls & reference contract tests**:
  - `tests.test_jq1_a6_multiwindow_harvest.ProductionPins` (6 healthy controls) ... all `ok`
  - `tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests` (49 multi-window contract tests) ... all `ok`
  - `tests.test_jq1_a6_navigate_isolation.TestNavigateIsolation.test_navigate_healthy_control_single_session` ... `ok`
  - `tests.test_jq1_a6_reply_retention.TestReplyRetentionHealthyControls` (2 tests) ... all `ok`
  - `tests.test_jq1_a6_startup_cleanup.TestStartupCleanupAndAttachUrl` (2 attach_url healthy controls) ... all `ok`
  - `tests.test_cdp_pipe.TestFraming` (5 tests) ... all `ok`
  - `tests.test_known_issues_p1_web.CdpPortSafety` (2 tests) ... all `ok`
- **17 new direct production gate tests (`tests.test_fx2_f3_harvest_production`)**:
  - `TestProductionEnsureTabAndPortIsolation` (6 tests) ... all `ok`
  - `TestProductionReplyRetentionAndCapacityBounds` (3 tests) ... all `ok`
  - `TestProductionPipeStartupAndTeardownFaults` (2 tests) ... all `ok`
  - `TestProductionHarvestBrokerAndSharedLeases` (6 tests) ... all `ok`
- **Additional repository convention and architecture layer checks (`0.757s [VM]`)**:
  - `python3 -m unittest tests.test_repo_conventions tests.test_layers` — `Ran 16 tests in 0.757s [VM] — OK`.

## Limitations

- All broker, lease authority, and tab management tests execute offline against deterministic fake CDP/pipe transports and injected clocks in the VM (`[VM]`); no live browser, network socket to external hosts, live W8 service, GPU, or display server is exercised.
- Provider-specific completion selectors, live loader correlation heuristics, distributed crash recovery, W8 wire protocol serialization, and MemoryWeb persistence are outside the offline contract scope established by the source corpus and are not claimed.

## ABSENT

- **Downstream Jules test modules at ref `bridge/integration`**:
  - `tests/test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity.py`: `ABSENT` on `bridge/integration`
  - `tests/test_fx2_f3_j2_multiwindow_harvest_broker_and_leases.py`: `ABSENT` on `bridge/integration`
  - `tests/test_fx2_f3_j3_cdp_session_event_and_reply_bounds.py`: `ABSENT` on `bridge/integration`
  - `tests/test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults.py`: `ABSENT` on `bridge/integration`
- **W8 network wire protocol / MemoryWeb live API**: `ABSENT` from the repository source corpus; per instructions, an injectable in-memory `SharedLeaseAuthority` is provided without fabricating network endpoints or wire schemas.
