# PROTO1 Area B: fail-closed action policy (`p1-wa-action-policy`)

## Status and provenance

**PREPARED, NOT ACCEPTED.** This task adds a closed adapter/action policy without
inventing W8U receipts, OS attestation or missing transport operations. The
authoritative target is `oguirado/wender-agent`, ref `bridge/integration`; the
ref was observed at commit `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`.
The inbox task recorded older commit `dfbd97722a730154c1d0f9f332518d852deca888`;
that record does not supersede the current observed branch. The source was read
via the connected GitHub MCP at the explicit integration ref on 2026-10-21.

The request names `gemini-spark-mcp`, while the actual available invocation is
ChatGPT's connected GitHub tool. The metadata strings in the outbox must remain
unchanged for correlation; this difference is not proof that Gemini Spark ran.
No code changes were applied to the remote repository in this preparation because
the supplied write rule requires separate operator confirmation per remote write.
A pull request, even if subsequently published, is **collection**, not acceptance.

## Public API and wire contract

The only new runtime source module is
`wender/act/proto1_action_policy.py` (`wa.act.proto1_action_policy`, layer 3).
It imports the actual production owners lazily; missing owners fail loudly.
The public entry points are:

- `parse_envelope(body: bytes) -> dict`: strict canonical JSON/UTF-8
  parser with `MAX_BODY_BYTES == 65536` and duplicate-key, trailing-data,
  float, NaN, invalid scalar/type and unknown-version rejection.
- `parse_adapter_input(value: dict) -> dict`: separately validates adapter
  identity, target handle, frame identities, digests and nullable owner evidence.
- `RouteEvidence`, `PixelCalibration`, `Decision`, `Admission`:
  explicit, separate host-declared route and binding metadata; no shell strings.
- `ActionPolicy(fence=real_W8UFence, clock=...)` with `admit(...)`,
  `dispatch(admission, callback)`, `snapshot()`.
- `make_response`, `encode_response`, `client_rc`, and `PolicyRefused.code`.

`parse_envelope` requires exactly these top-level fields, in this order:

`schema, run_id, lease_id, epoch, generation, action_id, action_seq,
observed_frame_seq, observed_frame_sha256, deadline_ns, verb, args,
grant_sha256`.

`schema` is `w8u.action/v1`. Digests have **exactly 64 lowercase hex** bytes;
all counters and coordinates are exact Python integers (not bool/floats),
generation is positive, and deadlines are absolute monotonic nanoseconds.
Canonical JSON uses compact separators, UTF-8, no ASCII-only escaping and the
declared field order. Nested objects must be closed per verb; fields and adapter
extensions outside their contracts refuse. Duplicate nested keys refuse before
an actuator is acquired. No security authority is granted by a `lease_id` or
a `grant_sha256` string in the untrusted wire.

The **adapter input fields**, never added to the closed seat/wire envelope, are
in order: `run_id, target_handle, epoch, binding_sha256, frame_refs,
state_sha256, action_id, trace_sha256, outcome, owner_receipt`. A runtime handle
contains `kind, canonical_id, generation`; it must resolve at that incarnation
through the real `SessionRegistry`. Frame identities, strictly ascending, contain
`frame_seq, width, height, rgb24_sha256, binding_sha256`. Every adapter
binding digest must match its frame identity, and the final frame identity must
agree with the current registered real observation's frame sequence, dimensions,
RGB digest and epoch. The independently calculated SHA-256 of compact,
key-sorted UTF-8 observation state must equal `state_sha256`. A frame digest or
binding string alone is not provenance; the real registry's current
`admit_observation` still must succeed. Null evidence means *unknown*.

`outcome` and `owner_receipt` may only be null at this owner boundary: non-null
values refuse `E_UNCERTAIN` because no merged real owner-receipt validator is
available here. The parser neither synthesizes receipt bytes nor signs
authoritative cleanup.

Response field order: `schema, action_id, action_seq, lease_id, epoch, status,
code, emitted, result_known, applied_tick, outcome_sha256`.
Statuses are `refused`, `admitted`, `applied`, `uncertain`; this owner emits only
`admitted`, pre-dispatch `refused`, or send-unknown `uncertain`. `applied` is
reserved for a separately authenticated owner receipt. `OK_ADMITTED` is
**admission only**, never proof of an applied effect. With absent receipt
validator, `result_known=false`, `applied_tick=null` and `outcome_sha256=null`.
Even a real in-process W8U `Completion` does not magically become an external
owner receipt. Owner CLI return-code map: OK=0, E_SCHEMA=2, unavailable
E_VERB=4, verification refusals=5, uncertainty=6. Stream numeric errors are
outside this protocol.

## Closed verb and route policy

The closed verb set is `observe, locate, click, type, key, drag, scroll, wait,
assert`. The module validates all shapes, but never improvises unproven mappings:

| Verb | Admitted implementation / reason for refusal |
| --- | --- |
| `observe` | Registered/current read-only observation admission; no send. |
| `locate` | Unique real current STATE `node.id`, read-only; no send. |
| `click` | Validated left-button AX `click` through genuine CDP availability; otherwise calibrated, grounded and reversible coordinate `plan_click`. Other buttons unavailable. |
| `type` | AX `insert_text` only on editable target plus authenticated, editable focus; Unicode UTF-8, no NUL, maximum 4096 bytes. |
| `key` | CDP `press` only, for the actually implemented CDP key table; ordered unique `Shift, Control, Alt, Super` mapped to bitmask only when independent transport evidence declares support. `down/up` and the rest of the larger requested vocabulary remain unavailable. |
| `drag` | Shape and point bounds checked, `E_VERB`: no proven merged owner transport route. |
| `scroll` | Signed deltas each in `[-120,120]`, at least one nonzero, validated points; `E_VERB`: unproven merged mapping. |
| `wait` | Read-only policy admission of `0..5000` ms, only if it fits the absolute deadline. Does not sleep, send or claim completed waiting. |
| `assert` | Read-only check that the requested state digest matches current independently computed state. |

Raw coordinate proposals must have exact nonnegative, in-frame integer pixels,
a unique grounded node and independently declared current calibrated DPR/frame/
viewport agreement. The exact requested pixel must equal its current registered
node center; the coordinate planner may not silently relocate it. `ax.match`
must re-resolve the prior structural descriptor without ties or a missing
fingerprint. Without calibration or previously recorded unique grounding,
coordinates refuse `E_UNCERTAIN`. No irreversible coordinate fallback is ever
allowed; an irreversible structural action requires a non-established, unique
L0/L1 `ax.match` result, not visual similarity.

Path preference is structural AX before coordinates; an `api` operation is not
invented from a label. Evidence `RouteEvidence` is supplied out-of-band by the
host, and a candidate AX operation must additionally be in actual
`cdp_executor.OPS`. Neither caller payload strings nor executable argv grant
operation availability. The real W8UFence prepares mutations only after all
pure parsing, shape, identity, freshness, grounding, editable-focus and route
gates have passed. Actual W8U preparation validates trusted OS pin/vectors,
resource authentication, real budget, mint-only locks, one-use focus and
writer permits. Dispatch uses only `W8UFence.send` and a *typed* outside
transport callback; no arbitrary shell or network transport is instantiated.

A successful `admit` increments its run-local contiguous `action_seq` and
retains a digest-bound replay record. Refusals before admission do not increment
sequence or send. Byte-identical replay with identical adapter binding returns
the original admission/result; changed replay receives `E_SCHEMA`. A concurrent
prepare of the same action ID receives `E_LOCK` until the in-flight admission
finishes. Dispatch is single-use; its result is retained. If the real W8U fence
reports possible send or lost acknowledgement, the fence quarantines physical
custody: **never retry with a new action ID**. Only the external authenticated
W8U owner can authorize quiescence/reconciliation.

## Refusal families and ownership

| Code | Examples |
| --- | --- |
| `E_SCHEMA` | duplicate/unknown keys, invalid UTF-8, malformed key/modifiers, float or bool integer, noncanonical body, wrong pixel, changed replay |
| `E_VERB` | unknown verb, unproven drag/scroll, key/down/up or wider key/button mapping |
| `E_LOCK` | unknown registered generation, conflicting real lease/target/writer fence |
| `E_EPOCH` | requested registered epoch mismatch |
| `E_STALE_FRAME` | expired/superseded sequence, dimensions, state/frame mismatch |
| `E_FOCUS` | missing or unauthenticated real focus, noneditable text target |
| `E_BUDGET` | budget owner cannot reserve exact cost |
| `E_DEADLINE` | absolute expired deadline or wait beyond it |
| `E_UNCERTAIN` | ambiguous/missing target, unproven calibration, irreversible coordinate proposal, missing receipt validator or lost acknowledgement |

The model never derives pixels from holdings screenshots or moving DOM IDs. No
unavailable native OS functionality is simulated. The existing W8U custody
module remains responsible for its own physical cleanup and authentication.
The action policy remains strictly scoped to its three exclusively granted
source/test/document paths plus the two outbox deliverables.

## Source citations (current integration ref)

- Path preference: [`actor.py:13-25`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/actor.py#L13-L25).
- Real planner and refusal: [`coordinates.py:14-40`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/coordinates.py#L14-L40), [`:87-133`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/coordinates.py#L87-L133).
- Actual CDP op/key vocabulary: [`cdp_executor.py:16-40`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/cdp_executor.py#L16-L40); execution entry point [`:372-390`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/cdp_executor.py#L372-L390).
- AX matching and irreversible ladder: [`ax.py:251-302`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/perceive/ax.py#L251-L302).
- Focus categories: [`focus_policy.py:64-85`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/focus_policy.py#L64-L85).
- Real registry frame provenance: [`session_registry.py:443-510`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/perceive/session_registry.py#L443-L510).
- Real W8U prepare/send/quarantine: [`w8u_fence.py:507-810`](https://github.com/oguirado/wender-agent/blob/9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7/wender/act/w8u_fence.py#L507-L810).

## Tests, gate evidence, and AUSENTE

The exclusive gate is:

```sh
python3 -m unittest tests.test_p1_wa_action_policy_unit
```

The focused test suite calls the actual production modules lazily and uses a
real registered target, real `SessionRegistry`, `FrameRef`, `Observation`,
`TargetLockRegistry`, `FocusPolicy`, `W8UFence` and `BudgetGovernor`; a counting
in-memory callback is the only external execution channel. It defines independent
RAM-only TARGET vector/digest constructors and uses barrier-based concurrency
(no sleeps). It covers admitted structural/coordinate/local routes, key/text/
button bounds, unknown verbs/mappings, malformed JSON, wrong generation/epoch,
ambiguous target, stale frame, missing focus, exhausted budget, irreversible
coordinate-only proposal, idempotent replay, changed replay and lost ACK.

**Observed local checks in this staging area are not an integration gate.** A
full repository checkout on the current `bridge/integration` was not available
through the provided GitHub read connector. Unless an exact full-checkout VM
command is executed and its full result recorded, **gate status is BLOCKED**;
no `OK`, semantic-mutant ratio, host latency or acceptance is inferred. Local
source syntax/parser checks, where run, are labeled as such in `report.md`.

**AUSENTE:** real external host and screen calibration attestations, accepted
revision-bound W8U OS vectors, complete drag/scroll/down/up transport mappings,
owner receipt bytes/validator and authoritative receipt cleanup, a host end-to-
end protocol suite, an integration VM checkout and host-measured performance.
Fake time is TARGET data, not MEASURED performance. No encoded/reconstructible
frames, screenshots, credentials, logs or fixture images are stored on disk.
