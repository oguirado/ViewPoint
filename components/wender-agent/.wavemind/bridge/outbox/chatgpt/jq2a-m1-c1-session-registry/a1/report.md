# JQ2A M1 C1 — SessionRegistry (a1)

## Source evidence

- Instruction: `PROMPT-ID jq2a-m1-c1-session-registry a1 fe758c85507d3b7a` (nonce `fe758c85507d3b7a`).
- GitHub connector read `task.md`, `task.json` and all 14 bound production/spec/test files using explicit `ref=bridge/integration` in `oguirado/wender-agent`. The branch `bridge/integration` was resolved with the GitHub ref endpoint to `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b` and the task branch was created from that commit. The task metadata's historical source commit is `041a4156133babdace1dab1622edbb270c4faa45`; the ref moved since dispatch. Source coordinates and contract boundaries are in `docs/spec/jq2a_m1_c1_session_registry.md`.
- `wender/perceive/cdp_port.py` at explicit `ref=bridge/integration` returned Git blob SHA `60bce00a68ff659c1c5b9496d690313056ab0de9`; source SHA-256 below was calculated over UTF-8 content returned by the connector, not guessed or confused with Git's SHA-1.

## Evidence answers

- **E0 / request_index 0 / SHA-256:** `f43a0ed9126cfb5a31e03be9aa408625949af18694db501c19aafe69584a60f9`
- **E1 / request_index 1 / verbatim first line (without terminator):**

```text
# @module {"id":"wa.perceive.cdp_port","layer":1,"owner":"PERCEIVE","deps":["wa.perceive.cdp_pipe"],"book":"HB-WA-s1-perceive"}
```

## Changes

- `wender/perceive/session_registry.py`: new canonical frozen identity/perception/receipt records; generation-safe `register`/`resolve`/`close`/`advance_epoch`, cross-surface alias mapping, acknowledged target vs attachment ownership, STOP quarantine/tombstones, owned immutable RGB frames and provenance-aware observations.
- `tests/test_jq2a_m1_c1_session_registry_implementation.py`: 20 ordinary offline tests of production public APIs including the mutant distinction (stale generation ignored after respawn) and healthy fresh-handle controls, two-way ownership, bounds, provenance and STOP.
- `docs/spec/jq2a_m1_c1_session_registry.md`: chosen API and invariants, relevant source coordinates, prerequisites and incomplete integration gates.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m1-c1-session-registry/a1/report.md`: observed evidence, results and limits.
- `.wavemind/bridge/outbox/chatgpt/jq2a-m1-c1-session-registry/a1/result.json`: machine-readable bridge-result-v1 with requested identifiers/answers, unchanged null artifact/content hashes, and collection signal.

## Test output observed

Local isolated VM (Python 3.13, NumPy), working directory `/mnt/data/jq2a_local`; no browser/display/Godot/network process launched and frames remained in RAM:

```text
$ python3 -m unittest -v tests.test_jq2a_m1_c1_session_registry_implementation
Ran 20 tests in 0.006s
OK
```

Existing offline regression modules were attempted in this separate VM directory and could not be imported, because their source modules are readable in GitHub through the connector but are **not present in the VM working tree**. These outcomes are failures to execute, not passed gates:

```text
$ python3 -m unittest tests.test_cdp_pipe tests.test_jq1_a6_multiwindow_harvest
ImportError: Failed to import test module: test_cdp_pipe
ModuleNotFoundError: No module named 'tests.test_cdp_pipe'
ImportError: Failed to import test module: test_jq1_a6_multiwindow_harvest
ModuleNotFoundError: No module named 'tests.test_jq1_a6_multiwindow_harvest'
Ran 2 tests in 0.000s
FAILED (errors=2)
```

No `expectedFailure`, simulated pass, performance benchmark or host timing is counted as acceptance.

## Limitations

- The registry does not run CDP discovery/navigation, command ID/waiter routing, global cancellation, actor/executor scheduling, Godot integration, or stream backpressure. Existing `CdpPort.ensure_tab` is the owner of origin validation, matching, ambiguity and create-on-miss; existing `CdpPipe`/`CdpPort` own their connection-wide request/event mechanisms; neither was edited. No new integration dispatcher was installed, and prerequisite gates must be verified before dispatch.
- Tombstones and `acknowledge_cleanup` are local metadata: an operator must externally verify deferred cleanup/reconciliation. STOP defers transport effects and returns `stopped`; ordinary cleanup failures return `cleanup_pending` and quarantine the destination. A collection PR does not establish integrated acceptance.

## ABSENT

- Complete host repository checkout in this VM and runnable offline regression import paths; prerequisite identity-stream, ownership-perception, readiness, scheduling/Godot and scorecard integration gate evidence; live browser, X11, Godot and network test evidence; distributed leases; tested transport-wide ingress bounds; live-source frame freshness; empirical performance/host speed results. These are **AUSENTE**, not no-op successes.
