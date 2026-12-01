# JQ2A M1 C1 — SessionRegistry identity and value contracts

## Source and scope

Implementation: `wender/perceive/session_registry.py` (new); tests:
`tests/test_jq2a_m1_c1_session_registry_implementation.py`. Read task card and
metadata plus all 14 bound sources through the GitHub connector with explicit
`ref=bridge/integration`. The ref resolved during this task to commit
`21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`, **not** the
`041a4156133babdace1dab1622edbb270c4faa45` pinned in task metadata.
The latter is provenance, not a claim that the moving ref is unchanged.

Coordinates inspected on current ref:
`wender/perceive/cdp_port.py:26-62` (`normalize_https_origin`), `:80-168`
(`TabHandle` separate target/session ownership), `:170-281` (connection/event
handling), `:281-378` (`ensure_tab`, detach), `:379-399` (port close);
`wender/perceive/cdp_pipe.py:86-150` (reply and event state), `:309-369`
(`send` and deterministic any-session `wait_event`), `:385-415` (navigate);
`wender/perceive/browser.py:45-65` (session-qualified AX/state reads);
`docs/spec/jq1_a6_multiwindow_harvest.md:70-170,189-242,290-323`
(proposed aliases, ownership, provenance and STOP), and
`docs/spec/KNOWN_ISSUES_P1_WEB.md:9-17` (WP1-01 through WP1-06).
Read the corresponding bound regression modules without changing them.

## Canonical values

All 15 records are canonical `@dataclass(frozen=True)` exports in
`wender.perceive.session_registry`: `Handle`, `TargetRecord`, `FrameRef`,
`Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`,
`StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`,
`WindowFrames`, `WindowDescription`. Their fields follow the task's exact
positional order without extra required fields. `Handle` has a supported kind,
opaque canonical target ID and positive Python-int generation. Structural
handles with the same three attributes are accepted; no class-identity or
cross-repository import requirement is imposed. Dict inputs are snapshots at
construction; the frozen record shell is not a deeply immutable arbitrary AX
state tree. NumPy `claims` and admitted RGB use owned immutable bytes-backed
views, so caller writes or `setflags(write=True)` cannot change frame evidence.
RGB requires `uint8[height,width,3]`, an exact SHA-256 digest and matching
positive dimensions. `Observation` requires matching handle/epoch/sequence and
positive DPR in parts per million. `WindowFrames` checks equal tuple lengths,
strictly increasing local frame sequence, target/epoch affinity for FrameRefs,
and takes immutable ownership of raw RGB arrays. `WindowDescription` requires
strictly increasing frame sequence. `ActionRequest` carries absolute ns deadline.

## Registry APIs and invariants

- `SessionRegistry(clock=None)` uses a callable monotonic-ns clock (default
  `time.monotonic_ns`). The clock executes outside the registry mutex.
- `register(kind, canonical_id, transport, *, owned)` produces an opaque live
  `Handle`. Each new incarnation increments an unbounded Python integer.
  Duplicate same-transport registration is idempotent only when ownership
  matches; cross-kind `capsule` and `xvfb_screen` with the same trusted
  destination ID alias automatically. `bind_alias(kind, id, handle)` is an
  explicit, collision-checked way to bind differently named trusted surfaces;
  `handle_for` resolves aliases without inventing a new resource.
- `resolve(handle)` requires exact handle, including generation, and raises
  `StaleHandleError` for a closed, replaced or unknown incarnation. `advance_epoch`
  requires a live handle, increments only navigation/geometry epoch and returns
  it; callers invoke it **after** externally validated navigation. Generations
  do not change during navigation (INV-M1-1).
- `bind_attachment(handle, session_id, *, owned)` records an acknowledged
  attachment separately from target ownership, refusing cross-target session
  theft. `close(handle)` atomically creates a local tombstone, retires all
  aliases, then invokes only target-scoped cleanup *outside* the mutex. An owned
  attachment can be detached without owning the tab; a caller-owned tab is
  never closed; a CDP connection-wide `.close()` is never used if `.send()` is
  available. Closing twice yields `already_closed` and never repeats effects.
  Cleanup failures yield `cleanup_pending` and quarantine the destination.
- `stop(handle)` fences locally, creates a tombstone, returns `stopped`, and
  performs **no transport cleanup**. The destination stays quarantined until an
  explicit, externally justified `acknowledge_cleanup(handle)`. A tombstone
  exposes record, clock timestamp and pending status. This does not claim that
  the remote target is reconciled (INV-M1-3).
- `admit_frame` verifies active generation/epoch and strictly increasing local
  sequence, copies RGB outside metadata lock, then rechecks generation/epoch
  before committing. `admit_observation` requires the latest admitted frame's
  exact digest, handle, epoch and sequence. A stale/foreign/fabricated frame
  is rejected via `FrameValidationError` rather than empty success.

Lock order: this module takes **only** its registry-level metadata mutex.
Transport I/O, user-supplied clocks, large NumPy copies and external callbacks
happen outside it; future consumers must preserve scheduler/fence -> registry ->
budget -> target actor metadata -> focus -> stream bank -> per-stream order, with
canonical sorting among same-rank targets and reverse release.

## Prerequisites and integration gates

The explicit order remains **identity + streams**, then **ownership +
perception**, then **readiness**, then **scheduling + Godot**, finally
**scorecard**. This PR supplies only the first registry identity/value surface
and offline pins. It does **not** wire `CdpPipe.send`, `CdpPort.ensure_tab`, AX
capture or task submission into a new integration dispatcher. The current
`cdp_pipe.py`/`cdp_port.py` own request IDs, waiter/tombstone handling, bounded
session events and `wait_event` signatures (INV-M1-2); none is modified here.
Actual discovery-origin validation and unambiguous creation remain in
`CdpPort.ensure_tab`; do not treat a locally registered target as proof that
an external target was safely discovered or navigated. Admission must be held
until prerequisite gates are reviewed; never install a no-op success adapter.

## Offline verification and blocked limits

Command: `python3 -m unittest tests.test_jq2a_m1_c1_session_registry_implementation`.
In the isolated VM workspace 20 ordinary tests passed. Tests use fake
transports, fake clock, in-memory NumPy arrays and guards that raise on file,
network and process I/O. They include G M1 1 stale-generation mutant and healthy
fresh-generation controls, ownership/alias/epoch adversarial cases and immutable
value identity checks. These are local VM observations, **not** the orchestrator
acceptance gate, and not real browser/host performance evidence.

**AUSENTE / blocked integration:** actual connected CDP and Godot delivery,
reviewed actuator/fence scheduling, bounded streaming backpressure, distributed
lease/nonce arbitration, source-stable current frame/loader correlation,
remote STOP acknowledgement, cross-repository producer integration and scorecard
measurements. The older offline regression files were connector-readable but
not mounted into the VM workspace; attempted imports of
`tests.test_cdp_pipe` and `tests.test_jq1_a6_multiwindow_harvest` failed with
`ModuleNotFoundError`, so their gates are **not** claimed passing. No real
Chrome, X server, Godot, network or process was started. `acknowledge_cleanup`
is a bookkeeping-only operator assertion, not a remote cleanup operation.
