# Builder Report: jq2a-m1-g1-harvest-broker (attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Requested ref: `bridge/integration`
- Observed commit on `bridge/integration`: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Task identifiers:
  - `task_id`: `jq2a-m1-g1-harvest-broker`
  - `thread`: `f-jq2a-m1-g1-harvest-broker`
  - `agent`: `gemini-spark`
  - `worker_id`: `gemini-spark-f`
  - `attempt_id`: `a1`
  - `lease_id`: `lease-08c4124295320534`
  - `key`: `jq2a-m1-g1-harvest-broker.a1.gemini-spark-f`
  - `base_seq`: `0`
  - `surface`: `gemini-spark-mcp`
  - `role`: `builder`
  - Nonce binding: `PROMPT-ID jq2a-m1-g1-harvest-broker a1 79b7b46cc1b62ec1`
- Bound source files read at ref `bridge/integration` via GitHub MCP:
  - `wender/perceive/cdp_port.py` (blob `60bce00a68ff659c1c5b9496d690313056ab0de9`, SHA-256 `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`)
  - `wender/perceive/cdp_pipe.py`
  - `wender/perceive/browser.py`
  - `docs/spec/jq1_a6_multiwindow_harvest.md`
  - `docs/spec/KNOWN_ISSUES_P1_WEB.md`
  - `tests/test_cdp_pipe.py`
  - `tests/test_fx2_f3_j3_cdp_session_event_and_reply_bounds.py`
  - `tests/test_jq1_a6_multiwindow_harvest.py`
  - `tests/test_fx2_f3_j4_cdp_pipe_startup_and_teardown_faults.py`
  - `tests/test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity.py`
  - `tests/test_jq1_a6_navigate_isolation.py`
  - `tests/test_jq1_a6_reply_retention.py`
  - `tests/test_jq1_a6_startup_cleanup.py`
  - `tests/test_jq1_a6_stop_signals.py`

## Evidence answers
- **E0 (request_index 0)**: `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9` (SHA-256 of `wender/perceive/cdp_port.py` at `bridge/integration`)
- **E1 (request_index 1)**: `# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}` (Verbatim line 1 of `wender/perceive/cdp_port.py` at `bridge/integration`)

## Changes
- `wender/perceive/harvest_broker.py`:
  - Implemented the complete `HarvestBroker` lifecycle coordinator over `SessionRegistry` and `TabManager` with injected transports, capsule aliases, bounded per-target command lanes, ownership-aware teardown, crash fencing, and STOP tombstones.
  - Defined and exported canonical frozen dataclasses with exact positional fields and types: `Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`.
  - Implemented `HarvestBroker(registry, tab_manager, *, writer_fence=None)` constructor.
  - Implemented `register(kind, canonical_id, transport, *, owned=True)` returning immutable `Handle`. Enforced supported kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`, `godot_window`) and canonical aliasing where a capsule and child screen/godot window resolve to the same canonical actuation resource (INV-M1-1). Generation numbers never repeat; navigation increments separate epoch.
  - Implemented `command(handle, method, params)` enforcing invariant INV-M1-2 (replies match connection-wide request IDs and issuing incarnation; timed-out IDs tombstoned and late replies discarded; overflow fences affected lane). Enforced metadata lock ordering: NO metadata mutex spans transport I/O, waits, callbacks, or executor admission.
  - Implemented `stop(handle=None)` retaining STOP tombstones, deferring cleanup transport, and rejecting subsequent sends (Gate G M1 5).
  - Implemented `close(handle)` with ownership-aware teardown (Gate G M1 5, INV-M1-3): tracks target and attachment separately; close is idempotent; never closes caller-owned targets (`owned=False`); returns `Receipt`.
  - Implemented `discover_or_create` with normalized origin validation, refusal of ambiguous matches, and creation only on miss (INV-M1-3).
- `tests/test_jq2a_m1_g1_harvest_broker_implementation.py`:
  - 27 unit tests exercising production public paths, Gate G M1 5 mutant distinctions (reject mutant close caller tab, reject mutant send after STOP, positive control owned healthy close is idempotent), invariants INV-M1-1, INV-M1-2, INV-M1-3, metadata lock ordering verification, and canonical record contracts.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m1-g1-harvest-broker/a1/report.md`:
  - Worker report.
- `.wavemind/bridge/outbox/gemini-spark/jq2a-m1-g1-harvest-broker/a1/result.json`:
  - Canonical result deliverable.

## Test output observed
- Command executed in VM:
  `python3 -m unittest tests.test_jq2a_m1_g1_harvest_broker_implementation`
- Output:
  ```
  Ran 27 tests in 0.069s
  OK
  ```
- Regression suites executed in VM:
  `python3 -m unittest tests.test_cdp_pipe tests.test_jq1_a6_multiwindow_harvest tests.test_jq1_a6_navigate_isolation tests.test_jq1_a6_reply_retention tests.test_jq1_a6_startup_cleanup tests.test_fx2_f3_harvest_production`
- Output:
  ```
  Ran 89 tests in 4.088s
  OK
  ```

## Limitations
- In-memory offline unit tests only; no actual browser processes, Godot binaries, or X servers launched. All VM timings are labeled VM.
- Upstream `wender/perceive/session_registry.py` and `wender/perceive/tab_manager.py` are not yet merged on `bridge/integration`; fallback local frozen definitions and protocols with exact specified contracts were used per instructions.

## ABSENT
- No live browser/network or display server was invoked (offline VM only).
- Cross-repository vision-engine imports were absent per instructions.
