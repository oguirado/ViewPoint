# JQ2B J7 — Holdings guarded dispatch (offline contract)

This is a **source-agnostic**, fail-closed dispatch/recovery adapter contract, not
proof of a live browser or Godot deployment. Owned API:
`dispatch_guarded(request, *, locks, authorize, send, clock, stop, resolve,
observe, schedule, admit, source_policy, lease_ttl_ns, max_observation_age_ns, owner,
submission_seq=0, focus=None, background_safe=None)`; `dispatch_batch` accepts
`LaneAction` rows and optional side-effect-free readiness/runner injection;
`match_holdings_outcome` and `acknowledge_outcome` finalize only a matched
applied outcome plus positive quiescence. Input `request` is the upstream
canonical `ActionRequest`; `ObservedTarget` wraps an upstream `Observation`
and monotonic capture time without changing canonical types.

## Source evidence at `bridge/integration`

Observed ref commit: `91bfb5106dc60b4c19bc70ddffb127e4f5900d4c`
(not the older `648af0742ca367b5681037d05d8b2b443cf88319` recorded in
the task card). The merged `TargetLockRegistry` uses a registry-scoped,
canonical-resource slot (`wender/act/target_lock_registry.py:62-68`), resolves
current records and `canonical_resource` aliases (`:111-144`), acquires an
expiring nonce lease without reaping active slots (`:146-168`), and exposes
`release`, `mark_inflight`, `reconcile_quarantine` (`:191-225`). These are the
*only* lease methods used. `parallel_perceive` validates target/epoch/frame
binding and copies RAM frames (`wender/perceive/parallel_perceive.py:90-145`),
preserves target-scoped temporal sequences (`:162-201`) and per-index batch
results despite runner failure (`:203-252`). `wender/state/schema.py:21-33`
enumerates handle kinds (`cdp_tab`, `x11_window`, `xvfb_screen`, `capsule`,
`godot_window`) and metadata lock order; `:44-60` and `:65-224` bind the
canonical record shapes (`Handle`, `Observation`, `FrameRef`, `Receipt`,
`ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`,
`Ticket`); `:358-432` validates target envelopes. `schema.py:451-455` alone maps
`canonical_id`, **not** alias resources: dispatch uses the registry's
authoritative alias mapping instead. Source evidence E0 (exact SHA-256 bytes of
`wender/act/target_lock_registry.py`):
`a55e985bffe1898961d757df99cc366093423ba68df020213c0e8027b094de27`.
E1 line 35 verbatim: `class TargetBusy(RuntimeError):`.

## Invariants / guards

- **INV J7 1 — lease isolation:** each action must acquire a public
  `TargetLockRegistry` lease, keyed to the registry's canonical resource,
  including capsule/window aliases. Handle `generation` is an integer `>= 1`
  and `kind` is one of the canonical target kinds. A contending alias cannot
  send. Distinct resource lanes continue independently. No mutex is held across
  injected I/O.
- **INV J7 2 — terminal STOP and freshness:** no send after a STOP observed at
  a fence. The request, current record, generation (`>= 1`), epoch, freshly
  observed canonical frame binding (including `FrameValidationError` rejection
  and SHA-256 frame digest verification), monotonic capture age, deadline,
  lease, scheduler, source-specific capability, revision-bound conductor
  admission and authorization are checked before and after admission; after
  `mark_inflight` these are checked again at the final transport boundary.
  `cdp` requires current focus and CDP provenance; `brokered_ipc` requires
  explicit background-safe capability and Godot provenance. Missing
  callbacks/limits fail with `AUSENTE`, not defaults.
- **INV J7 3 — no false completion:** `mark_inflight` runs *before* the only
  `send`. A possible send, transport exception, refusal after marking, or
  ambiguous receipt remains fenced/quarantined. Expiry never cancels it.
  `DISPATCHED` is local admission only; `ACKNOWLEDGED` requires a complete
  Holdings outcome matching `(seq, requested_tick, order_seq_id)`, valid
  applied tick and digest, plus injected positive backend quiescence. The raw
  receipt, pixels, tree dumps and opaque checkpoints stay volatile.
- **INV J7 4 — drain and deterministic record order:** readiness (optional)
  can finish out of order, but actual sends run once in canonical
  `(submission_seq, handle identity)` order. Per-lane callback crashes or
  backpressure become explicit `DROPPED` rows; other lanes still dispatch.
  Events contain exactly `action_id, event, submission_seq, reason, receipt_ref,
  generation, epoch, frame_seq`; kinds are `OBSERVED, ELIGIBLE, DISPATCHED,
  ACKNOWLEDGED, DROPPED, QUARANTINED, STOPPED`.

Holdings fixture protocol: pause command `{tick, seq, cmd: "pause", args: {}}`;
outcome `{seq, requested_tick, applied_tick, order_seq_id, status, reason,
state_sha256}`. Trusted stream/ticket/session data (`StreamSpec`, `StreamToken`,
`Ticket`) are separate and never implied by a raw outcome. Tests use RAM-only
numpy RGB frames, fake CDP and brokered IPC, fake monotonic clocks and synthetic
procfs/cgroup *text*. All fixture values and explicit age/lease limits are
authored VM targets, not observed host measurements. The source anchors
`HYPERBOOKS_WEB_MGMT_v1.md:447/501/509/517/525/760/764/780` remain contract
citations, not files read or host evidence. Closed T2, honest UI-tree
provenance, capture, reset/score/replay and build ordering are not claimed
as live-integrated here.

## Dependency limits and blocked live claims

Only the merged target-lock API and canonical structural shapes are assumed;
no sibling JQ2-B dependency is imported. Named JQ2-A prerequisites
`session_registry` and `window_stream_bank` retain their canonical `Handle`,
`Observation`, `FrameRef`, `Receipt`, `StreamSpec` and `StreamToken` contracts
unchanged (they are named prerequisites only, never bound source citations) and
are **not** redefined in production. A later scheduler, focus authority,
discovery, brokered IPC and driver must be wired via injected callbacks.
The conductor's revision-bound prior-wave gate receipts are **AUSENTE**:
no host admission or live acceptance is claimed. The mandatory injected
`admit` callback must validate actual prior-wave revision-bound gate receipts;
its positive callback in unit tests is explicitly synthetic, never host proof.
Offline tests cannot prove atomicity with a concurrently toggled external STOP
beyond the last fence; backend/scheduler transport fencing must supply that
guarantee. An unsent lease that expires before `mark_inflight` can remain
unreleasable under the merged API; this is surfaced as
`UNSENT_LEASE_UNRELEASABLE`, never silently cleared. Only a positively
acknowledged quiescent backend may free a possibly sent lease.
