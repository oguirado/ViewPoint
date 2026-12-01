# JQ3-E vision action gate, contract v1

## Scope and status

`wender.act.pslot_action_gate` gates one vision-selected target action through
the real `cdp_executor.run_ax_action`. It accepts the executor's existing
coordinate `click`, `hover`, and `lpath_click` operations, requires explicit
authority and an expected visible effect, and returns success only after both
the gate and executor verify post-action evidence. It owns no provider client,
flow switch, lease issuer, focus event source, encoder, or production adapter.

This dependency-wave implementation proves local composition with declared
structural collaborators. Direct compatibility with the concrete
`SessionRegistry` and `TargetLockRegistry` is **AUSENTE** at the inspected
snapshot. The gate does not fill their missing methods with permissive aliases.
Planned PSLOT producer exports also remain **AUSENTE** until their actual merged
implementations and documented contracts can be inspected.

The selected target must already have an authenticated executor-compatible
backend binding. Even the real executor's coordinate path requires a positive
`backend_id` and a unique AX fingerprint match. A detector ID or bounding box
alone cannot satisfy this contract; the gate refuses it and never invents a
backend ID. Selection and effect evidence have `state.source.kind == "vision"`;
this marker does not authenticate the producer by itself.

## Source evidence

Sources were read through the GitHub connector with explicit ref
`bridge/integration`, resolved in this session to
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. Task metadata records the older
snapshot `1428d4a0930d7238e4bdd9df2f6d15349c3f75d0`; that value is not presented as
the current source commit.

| Verified source coordinate | Contract relevant to this gate |
| --- | --- |
| `wender/act/cdp_executor.py:371-383` | Public `run_ax_action` signature and selection of the authorized route when authority arguments are supplied. |
| `wender/act/cdp_executor.py:571-607` | Registry `get(handle)` and `validate_observation(observation) is True`, canonical target/session binding, frame/observation consistency. |
| `wender/act/cdp_executor.py:610-640` | Fresh unique L0/L1 target matching and positive backend binding, including on the coordinate route. |
| `wender/act/cdp_executor.py:648-679` | Pointer plans derive from observed node geometry and viewport. |
| `wender/act/cdp_executor.py:694-751` | Required collaborators, one writer acquisition, validation after the fresh read, focus consumption before mutation, existing coordinate operations. |
| `wender/act/cdp_executor.py:753-794` | Post-node verification, receipts, quarantine, and fence release. Node lists alone do not establish a fresh authenticated frame. |
| `wender/act/focus_policy.py:111-129` | Required structural registry and `locks.owns(lease, now_ns=...)` authority. |
| `wender/act/focus_policy.py:147-163,209-238` | Actor ownership, expiry, target/epoch/domain matching, exact issued focus grant, modal restrictions, one-use consumption. |
| `wender/perceive/session_registry.py:86-95,120-148` | Immutable bytes-backed RGB copies, dimensions, `uint8` shape, content digest verification. |
| `wender/perceive/session_registry.py:152-169` | Real `Observation` fields, matching frame identity/epoch/sequence, positive DPR, deep-copied state. The resulting state dictionary is still mutable. |
| `wender/perceive/session_registry.py:366-509` | Concrete metadata registry, `resolve`, attachment binding, frame admission, and observation admission; no public `get` or `validate_observation` methods. |
| `wender/act/target_lock_registry.py:89-130,146-225` | Concrete lock registry lookup, acquire/release/inflight/reconciliation APIs; no public `owns` method. Its API is not the injected writer-fence protocol either. |

The SHA-256 of exact connector-read `wender/act/cdp_executor.py` bytes is
`eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc`.

## Public API

The owned module freezes `CONTRACT_VERSION = 1` and exports `Refusal`,
`GateRefused`, `VisionTarget`, `GateReceipt`, `ObservationAuthority`,
`WriterFence`, `PerceptionReader`, and `run_vision_action`.

```python
VisionTarget(handle, epoch, frame_seq, digest, node_id)

run_vision_action(
    cdp, session_id, action, *,
    target, observation, read_observation, registry,
    lease, focus, focus_policy, writer_fence,
    clock=None, wait_ms=0, sleep=time.sleep,
) -> GateReceipt
```

`VisionTarget` is frozen selection provenance. Its `handle` is a real
`session_registry.Handle` of kind `cdp_tab`. Epoch and sequence are nonnegative
integers, the digest is 64 lowercase hexadecimal characters, and `node_id` is a
nonempty string. Its identity, epoch, sequence, and digest must match the
authenticated pre-action `Observation` and `FrameRef` exactly. The action's
target must equal `node_id`. Authority is passed through keyword arguments,
outside the action dictionary.

`observation` and every reader result use the real `Observation` and `FrameRef`
types. The gate recomputes the SHA-256 of RGB bytes instead of trusting a
nonempty claimed digest. The required state includes vision source provenance,
executor-compatible nodes, and a valid same-target viewport. Nodes expose the
real executor's `id`, `role`, `name`, `depth`, `ordinal`, `cardinality`,
`ancestors`, `attrs`, observed backend binding, and coordinate geometry. The
gate rejects duplicate target IDs, duplicate backend bindings, ambiguous
fingerprint matches, and duplicate attribute evidence.

### Geometry v1

The gate accepts CSS-pixel boxes within a complete, unscrolled viewport capture.
Viewport width and height are positive integers, both scroll offsets are exactly
zero, and the pixel mapping must satisfy the integer equalities:

```text
viewport.w * observation.dpr_ppm == frame.width  * 1000000
viewport.h * observation.dpr_ppm == frame.height * 1000000
```

The selected box is four integers `[x, y, width, height]`, has nonnegative
origins and positive dimensions, and lies wholly within the viewport. Testing
only the box center is insufficient. The verified snapshot exposes no crop or
scroll transformation contract; unsupported cropping, nonzero scrolling,
inexact CSS/DPR mapping, and out-of-frame boxes refuse with `EVIDENCE_ABSENT`.
After dispatch, a changed DPR, frame size, or viewport first refuses with
`STALE_FRAME`; the post box is then checked against the same geometry contract.

### Closed action subset

| Key | Contract |
| --- | --- |
| `op` | Exactly `click`, `hover`, or `lpath_click`. |
| `target` | Exactly the selected `VisionTarget.node_id`. |
| `path` | Exactly `coordinates`, an existing executor route. |
| `expect` | Nonempty dictionary containing only `target_states` and/or `target_name`. `target_states` is a nonempty mapping of nonempty string keys to string values; `target_name` is a string. |
| `irreversible` | Optional; if present, exactly `False`. |
| `origin` | Required only for `lpath_click`; two integers. |
| `waypoint_policy` | Optional only for `lpath_click`; existing `horizontal_first` or `vertical_first` value. |

Unknown keys refuse, including caller geometry overrides and authority fields.
No new closed-payload field or operation is added. The gate copies the request
before using it. Coordinate irreversibility, keyboard/edit operations,
navigation inference, and expectation-free success are outside v1.

### Explicit collaborators

| Collaborator | Required responsibility |
| --- | --- |
| `registry` | `get(handle)` returns a live record with exact handle, epoch, `closed is False`, session ID, and the same transport object as `cdp`. `validate_observation(observation)` returns exactly `True` only for authenticated, issued, current, unmutated state and frame provenance. Truthy alternatives do not authorize. |
| `lease` | Real `ActorLease` for the selected target, with externally issued owner/nonce and unexpired monotonic deadline. The gate never mints one. |
| `focus_policy` / `focus` | Real `FocusPolicy` bound to that same injected registry, a real externally established focus grant, and a lock authority exposing `owns(lease, *, now_ns)`. The gate never asserts focus on behalf of the caller. |
| `writer_fence` | `acquire(lease) is True` grants exclusive writer ownership. Target, focus, and modal changes must be serialized with that ownership by the external collaborators. `release(lease)` ends a completed/unsent writer. `quarantine(lease)` prevents reuse until external reconciliation. This protocol is not claimed to be the concrete lock registry's API. |
| `read_observation` | Deterministic in tests. On the first call, reconfirms the selected current snapshot; after the complete action, obtains and admits a fresh post-action observation. It may not supply a cached frame captured before the action as post-action evidence. |
| `cdp` | Bound transport exposing `send`; the gate forwards only `Input.dispatchMouseEvent` to the explicit session. |
| `clock`, `sleep` | Injected monotonic nanosecond clock and bounded wait behavior for tests; defaults are the standard library functions. |

The structural fake authority authenticates test issuance and content; it is not
a production implementation of either concrete registry. A future adapter must
be independently implemented and verified against actual merged producer
exports. Missing producers or missing evidence block dispatch.

## Admission, execution, and verification

1. Validate the closed request, explicit collaborators, exact transport/session
   record, target generation and epoch, current observation sequence, RGB
   digest, and unique target. Require the expected effect to be false before
   action; an already true expectation is not evidence that this action worked.
2. Validate the real focus policy. Invoke the real executor with `retries=1`,
   the existing coordinate route, explicit observation/authority, and a fence
   wrapper. The first perception read reconfirms the exact selected metadata.
   The executor revalidates authority after that read and consumes the actual
   one-use focus grant before entering its mutation boundary.
3. Before each forwarded event, recheck current selected evidence, RGB digest,
   actor ownership, and lease lifetime. Mark `dispatched=True` before forwarding
   the first event, so a timeout or exception cannot be interpreted as proof of
   no effect. Never replay a partial action.
4. After the full event sequence, read a real authenticated observation with a
   strictly greater frame sequence, the same target and epoch, unchanged DPR,
   frame dimensions, and viewport, and a recomputed digest. Require changed RGB
   and actual node evidence satisfying every explicit expectation. Different
   pixels alone, a different unrelated node, or transport acknowledgement alone
   cannot establish the effect.
5. Require a unique resulting target. A name-derived node ID may change only
   when the same observed backend and role uniquely identify the result. Both
   the gate checks and the real executor's own verified one-attempt coordinate
   receipt must succeed. Keep the writer fence until this final decision.

The visible-effect restriction is intentional: a fresh but identical RGB frame
does not qualify even if a producer claims changed semantic state. Navigation,
epoch transitions, geometry changes, invisible effects, and unsupported target
rebinding require another explicit contract and currently refuse.

On success, frozen `GateReceipt` contains only `handle`, `epoch`, `target_id`,
`pre_frame_seq`, `post_frame_seq`, `pre_digest`, `post_digest`, and the fixed
success fields `ok=1`, `verified=1`, `attempts=1`, `path="coordinates"`. It
contains no frames, clips, state/node payloads, action text, nonce, or provider
output. Frames remain in RAM; the gate writes no media files or receipts with
media. It performs no encoding or provider transport.

## Refusal semantics

`GateRefused` is a `ValueError` with the stable `Refusal` enum in `.reason` and a
boolean `.dispatched`. Error text is explanatory, not the machine contract.

| Enum value | Meaning |
| --- | --- |
| `invalid_request` | Malformed binding/action or a key, route, operation, expectation, or parameter outside the closed contract. |
| `authority_absent` | Required actor, focus, registry, transport, or writer-fence interface is missing. |
| `authority_refused` | Issuance/currentness, ownership, focus, expiry, or fence finalization could not be established. |
| `target_mismatch` | Target, generation, session, transport, authority association, or node provenance differs. |
| `stale_frame` | Selected/current/post epoch, sequence, evidence, or geometry violates the frozen snapshot contract. |
| `digest_mismatch` | Selected digest, claimed frame digest, and actual RGB do not agree. |
| `ambiguous_target` | Target IDs, backend bindings, attributes, or fingerprint candidates are not unique. |
| `target_absent` | The bound target is absent from an otherwise usable observation. |
| `evidence_absent` | Required producer/reader, real observation, vision provenance, backend binding, node evidence, or verified full-viewport CSS/DPR geometry is missing, unsupported, or unreadable. |
| `postcondition_failed` | Expectation was already true, RGB did not change, or fresh actual evidence does not establish the expected effect. |
| `transport_failed` | Dispatch may have occurred but the executor/collaborator did not establish a verified outcome. |
| `executor_refused` | The real executor rejects its own admission, geometry, writer, or operation contract. |

Failures before forwarding an event have `.dispatched=False`; failures after a
send attempt have `.dispatched=True`, including failures to obtain or verify
post-action evidence. A false flag does not promise a reusable focus grant or
an unquarantined writer: the real executor can consume authority and enter its
mutation boundary before the transport wrapper refuses. Callers must not retry
automatically. An unverified dispatched action quarantines the writer, and a
quarantine requires external reconciliation. Fence finalization failure cannot
return success. The caller retains ownership of the actor lease lifecycle.

The transport wrapper retains the precise `GateRefused` reason raised by its
pre-send checks even when the real executor converts a send exception into an
uncertain-outcome receipt. A local authority or evidence refusal is not lost
behind that generic executor receipt.

## Synchronization and evidence limits

The real executor checks authority after a potentially changing reader callback
and consumes focus before side effects. The gate rechecks current state before
each event and defers writer release until postverification. These checks do
not create an atomic transaction spanning independent registry, focus, modal,
capture, and transport systems. **Target, focus, and modal changes must be
serialized with the writer fence by production collaborators**, which must also
implement quarantine reconciliation. Interface presence does not prove that
external synchronization exists.

The verified `FocusPolicy` validates before the action and consumes its grant.
Its public API cannot independently revalidate that consumed grant during the
remaining events. The gate's per-event checks cover current evidence and actor
ownership; they do not establish a per-event focus or modal guarantee.
Independent atomic focus/modal validation in production is **AUSENTE**.

Review observed this limit deterministically: a focus change injected after
the first `mouseMoved` still allowed the following events when the external
collaborator violated the required focus/fence serialization and continued to
report current ownership and observation evidence. This is a recorded contract
limitation, not a repaired or validated guarantee. A deployment lacking the
required synchronization has not established this gate's production
prerequisites, even when local structural controls pass.

`Observation` contains no capture timestamp or action barrier field. The gate
proves post-reader invocation order and a newer authenticated sequence; the
producer must additionally honor its contract to acquire/admit that observation
after dispatch. A local fake control proves this ordering only for the injected
producer. It does not certify real-browser causality, model perception accuracy,
host timing, or production authority integration.

## Provider role configuration

The following names and roles are binding task configuration, not externally
verified product capabilities or executed evaluations:

| Role | Task-configured provider | Capability / limits / tariffs | Evaluation status |
| --- | --- | --- | --- |
| Default perceiver | Meta Muse Spark 1.3 | AUSENTE; explicit operator configuration required | Deterministic fake only |
| Alternative perceiver | Gemini 3.8 Flash | AUSENTE; explicit operator configuration required | Deterministic fake only |
| Out-of-loop judge | Gemini 4 Argon | AUSENTE; quota-floor refusal must precede any future judge transport | Not called by this gate |
| Not configured | DeepSeek V4.1 Flash | AUSENTE | No evaluation dependency |

No absent quota, capability, limit, or tariff is treated as zero. Provider
selection and quota policy belong to their producers; this action gate neither
enables them nor owns their flow switch. A future explicitly configured local
HTTP seam with on-demand capped-unit hooks creates no current local-model
dependency. Tests use no network, keys, live models, sockets, or local service.

## Verification evidence

Required VM command:

```text
python3 -m unittest tests.test_jq3_e_pslot_action_gate
```

**VM verification: PASS.** The final root execution observed:

```text
....................................................................
----------------------------------------------------------------------
Ran 68 tests in 0.190s

OK
```

There were no skipped tests or expected failures. Immediately before this run,
all twelve imported source/package files were re-read through the connector at
explicit ref `bridge/integration` and matched the exact inspected bytes. The
ref was resolved again alongside the run and remained
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. The VM contains this connector-read
runtime dependency closure plus the owned module/tests; this is not a claim of
a full repository checkout or host/browser verification. Earlier failed runs,
their corrections, and the review probes are retained in the task report.

`test_seeded_controls_and_single_condition_binding_counterexamples` uses seed
`0x513345` (decimal `5321541`) and 24 bounded generated cases. Each case first
passes a real-module authorized control and then decrements only the selected
frame sequence by one; the negative must refuse with `STALE_FRAME` and no
transport. Case metadata includes the seed, index, sequence, epoch, generation,
dimensions, box, target name, and `delta_seq=-1`. It contains no RGB payload.
The first reproducible minimal single-condition case is:

```json
{"box":[19,28,6,6],"delta_seq":-1,"epoch":7,"generation":9,"height":49,"index":0,"name":"target-0","seed":5321541,"seq":34754,"width":30}
```

The minimal change is the one-frame decrement, not a claim that an automated
shrinker found a failing implementation. Subtest failure output records the
complete corresponding metadata-only case. All focused negative tests require
authorized real-module controls; tests use no skips or `expectedFailure`.

The test contract uses the real gate, executor, `FocusPolicy`, `FrameRef`, and
`Observation`; only declared authority, perception, transport, clock, and
writer-fence collaborators are fake. Concrete producer compatibility and host
measurements are **AUSENTE**. Collection of this implementation is not
orchestrator acceptance.
