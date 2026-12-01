# JQ2-A M1 C2 / a2 — collection report

## Source evidence

- Identity: `PROMPT-ID jq2a-m1-c2-cdp-lanes-tabs a2 924cb294f276009a`.
- GitHub connector, repository `oguirado/wender-agent`, explicit read ref `bridge/integration`.
- Resolved live ref `refs/heads/bridge/integration` to commit `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944` before branch creation; branch `bridge/jq2a-m1-c2-cdp-lanes-tabs/a2` was created from that exact commit.
- Read `.wavemind/bridge/inbox/chatgpt/jq2a-m1-c2-cdp-lanes-tabs/a2/task.md` and `task.json` explicitly at that ref before starting. The task card mentions older source commit `4a53db07d61a92eb276065b23669c73ff58c9775`; the live ref was newer. Source evidence below comes from the live ref, **not** the older embedded SHA.
- Also fetched every bound source at explicit `bridge/integration`: `wender/perceive/cdp_port.py`, `cdp_pipe.py`, `browser.py`; `docs/spec/jq1_a6_multiwindow_harvest.md`, `docs/spec/KNOWN_ISSUES_P1_WEB.md`; `tests/test_cdp_pipe.py`, `test_fx2_f3_j3_cdp_session_event_and_reply_bounds.py`, `test_jq1_a6_multiwindow_harvest.py`, `test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults.py`, `test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity.py`, `test_jq1_a6_navigate_isolation.py`, `test_jq1_a6_reply_retention.py`, `test_jq1_a6_startup_cleanup.py`, `test_jq1_a6_stop_signals.py`. Read `wender/perceive/session_registry.py` at that ref as an additional prerequisite. This provider exposes canonical `Handle`, `Receipt` and `SessionRegistry`.
- Verified read-back of all five implementation source/test/spec files from the task branch after their initial writes. Each write used an explicit branch. No write to `main`, `bridge/integration`, task inbox, or any other worker's outbox.

## Evidence answers

- E0 (request_index 0): `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9` (SHA-256 of original `wender/perceive/cdp_port.py` UTF-8 bytes at `bridge/integration`, 15,511 bytes).
- E1 (request_index 1), verbatim line 1: `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}`
- E2 (request_index 2): `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1` (SHA-256 of original `wender/perceive/cdp_pipe.py` UTF-8 bytes at `bridge/integration`, 16,033 bytes).
- E3 (request_index 3), verbatim line 89: ``    Use as a context manager. `send` is thread-safe; replies are routed by id.`` (four leading spaces).
- Hash function was checked against the canonical SHA-256 of the ASCII string `abc`; hashes are for the **original** source files, not the changed branch files.

## Changes

1. `wender/perceive/cdp_pipe.py`: shared atomic `WriterFence`, monotonic-nanosecond absolute deadlines, connection-wide monotone command IDs, per-session incarnation metadata, bounded request reply diagnostics, timeout tombstones and late-reply rejection, bounded ingress session lanes, deterministic legacy any-session consumption, lane-only crash fencing, sibling-safe navigation purge and single-window navigation deadline. Existing send/wait/evaluate signatures remain.
2. `wender/perceive/cdp_port.py`: WebSocket uses the same request/lane engine by inheriting `CdpPipe.send`, with a guarded transport write; constructor clock and writer-fence injection, startup reset, and fence-aware session detach/socket cleanup without `Browser.close`. Legacy tab API remains available.
3. `wender/perceive/tab_manager.py`: canonical `Handle` and `Receipt` via actual merged `SessionRegistry`; normalized-origin discovery, ambiguity rejection, one creation on a miss, acknowledged target/attachment ownership, scoped cleanup, separate navigation epoch, idempotent close, STOP tombstones and quarantine. Admission metadata mutex is not held across I/O.
4. `tests/test_jq2a_m1_c2_cdp_lanes_tabs_implementation.py`: 16 ordinary offline `unittest` cases covering ambiguous selection and its positive controls, create-on-miss, caller-owned preservation, tombstone/STOP, request identity, late replies, event lane overflow/crash isolation, sibling navigation order, deterministic any-session scans, and WebSocket writer fencing. Only in-memory fakes; dangerous external I/O is patched to raise.
5. `docs/spec/jq2a_m1_c2_cdp_lanes_tabs.md`: APIs, lock order, source coordinates, invariant reasoning, prerequisites, and blocked/unsupported limits.

## Test output observed

**BLOCKED: VM_GATE_UNVERIFIED (no local repository checkout).** In this ChatGPT container, only the attached prompt file is mounted under `/mnt/data`. GitHub source files were read and edited via the connector; the connector did not materialize a runnable repository checkout into this VM.

- Attempted `python3 -m unittest tests.test_jq2a_m1_c2_cdp_lanes_tabs_implementation` in `/mnt/data`: **FAILED at test discovery** with `ModuleNotFoundError: No module named 'tests'`; `Ran 1 test in 0.000s`, `FAILED (errors=1)`. This **does not** measure implementation correctness.
- Attempted `python3 -m unittest` with nine legacy offline module names (`test_cdp_pipe`, `test_fx2_f3_j3_cdp_session_event_and_reply_bounds`, `test_jq1_a6_navigate_isolation`, `test_jq1_a6_reply_retention`, `test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults`, `test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity`, `test_jq1_a6_multiwindow_harvest`, `test_jq1_a6_startup_cleanup`, `test_jq1_a6_stop_signals`): **FAILED at test discovery**, 9 errors of the same `ModuleNotFoundError: No module named 'tests'`; no production tests executed.
- No VM timing, throughput, test pass, host verification, CI or acceptance claim is made. In a checkout of the PR head, rerun the named acceptance command and relevant offline legacy modules, inspect their actual output, and reject regressions and unexpected successes from historical `expectedFailure` pins rather than treating them as passing evidence.

## Limitations

- CDP `Page.loadEventFired` without loader provenance cannot always distinguish a delayed pre-navigation load from a genuinely new one. Generation/epoch rules prevent registry alias reuse but do not manufacture missing browser provenance.
- A command that was already transmitted when a remote crash occurred has an uncertain remote outcome; local fencing prevents re-admission but cannot prove remote rollback. Cross-process scheduler fences, cleanup reconciliation, and real Chrome/Godot behavior remain separate integration responsibilities.
- A legacy `CdpPort.ensure_tab` returns its historical `TabHandle`; `TabManager.ensure_tab` is the canonical scheduler API.
- The optional bare-callable fence is not an atomic concurrent STOP boundary; a shared `WriterFence` is required for synchronized dispatch.
- The changed implementation has **not been runtime-verified** in a working repository environment. The collection PR is not acceptance or permission to dispatch unverified integration jobs.

## ABSENT

- Runnable checkout and passing VM acceptance/regression gates: **AUSENTE**.
- Independently verified prerequisite identity/stream, perception/ownership, readiness, scheduler/Godot and scorecard gates: **AUSENTE**.
- Live browser/system runs, cross-process safety, provider completion/extraction contracts, real error handling validation, and host performance measurements: **AUSENTE**.
