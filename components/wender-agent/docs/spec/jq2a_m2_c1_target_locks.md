# JQ2A M2 C1 — canonical TARGET lock and legacy ActorLock entry

## Source and status

All nineteen bound sources (including task.md and task.json) were read through the GitHub connector with explicit ref bridge/integration. The live source commit was **21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b**. Task metadata had recorded the older bf75fbdbbe9763693fea720d8e8e61075b452488; the task branch starts from the actually resolved live commit.

This is **lock-layer implementation, not integration-dispatch acceptance**.

## Public APIs and source ownership

- wender.act.target_lock_registry exports TargetLockRegistry(registry, *, clock=None), acquire(handle, owner, *, expires_ns, now_ns=None) -> ActorLease, release(lease) -> None, mark_inflight(lease) -> None, and reconcile_quarantine(handle, *, acknowledged: bool) -> None. TargetBusy reports nonblocking contention. TargetLockRefused and PrerequisiteAbsent are typed refusal exceptions.
- Handle(kind, canonical_id, generation) and ActorLease(handle, owner, generation, nonce, expires_ns) are imported from wender.perceive.session_registry when available. That provider is **AUSENTE** in the observed repository, so the owned module defines exactly ordered frozen fallback records; only a missing provider module is caught, never an internal provider import error. Cross-repository values are compared structurally, not by Python class identity.
- The caller's registry supplies current, nonclosed records from get(handle), resolve(handle), lookup(handle), or get_record(handle); missing or stale-generation records refuse. The resource defaults to record.handle.canonical_id. If a capsule and child screen have different identifiers for the **same destination**, the registry must provide positive alias evidence via canonical_resource(handle) or record.actuation_resource, giving both the identical resource string. Do not infer that equivalence from process names. Supported kinds: cdp_tab, x11_window, xvfb_screen, capsule, godot_window.
- wender.act.actor retains legacy ActorLock and the unwired execute stub. Acquired contexts still release on exception. Bare unacquired context raises ActorBusy, intentionally also a TypeError for the new entry contract while retaining its RuntimeError ancestry for old callers. Bare-string/bytes path iterables raise TypeError; iterable preference remains api > ax > coordinates.

## INV-M2-1: canonical action exclusivity and lease fencing

A TARGET slot is indexed by (session-registry object identity, canonical actuation resource) in one short process-local critical section. It is not indexed by the wrapper instance, action path, or mutable stream epoch. All TargetLockRegistry wrappers backed by the same registry share the slot map. Same destination across API, AX, coordinates and Godot excludes; distinct destinations proceed. Contention refuses rather than queuing.

Each acquisition generates a new opaque nonce and binds owner, handle and unbounded integer generation to its issued immutable ActorLease. Release validates the **actual issued lease object**, byte nonce, owner, resource claim and generation. Forged, consumed, replayed and expired leases fail without changing the slot. Unsent live leases can be released; a claim marked inflight, meaning a dispatch might have been sent, cannot be released by its actor lease. Expiry fences the owner's capabilities but **never proves the command stopped** and never reaps the slot. Unknown status remains quarantined (acknowledged=False). Only verified backend quiescence explicitly supplied as acknowledged=True frees a sent claim; stale-generation handles cannot acknowledge another incarnation. A claim survives loss of its wrapper instance.

The registry and canonical-resource resolver run outside the slot mutex, and the injected clock is sampled before it. The slot mutex never spans transport, waits or executor admission. This implementation is process-local; cross-process actuation requires a separately verified host authority.

## INV-M2-2 and INV-M2-3: responsibilities not invented here

Exclusion is **not focus authorization**. A future dispatcher must require current same-target same-domain focus for focus-required actions, without focus stealing or modal bypass. API actions can operate background-safe; AX is session-scoped only with positive backend evidence, else focus-required; coordinates, keyboard insertion and unknown operations refuse without focus evidence.

TargetLockRegistry itself sends **no actions**. An integration dispatcher must check fresh same-handle incarnation, epoch/frame sequence, unique untied target match, current geometry, positive backend and focus evidence **before sending**. A scroll mutating the view is already dispatch: mark_inflight must occur before it. Irreversible calls dispatch at most once under TARGET, with coordinate fallback disabled. Ambiguous outcomes quarantine instead of automatic retries or fabricated success.

## Source coordinates and prerequisites

- wender/act/actor.py:1–94 — legacy path preference, ActorLock metadata/context behavior and stub execute.
- wender/act/cdp_executor.py:77–110,225–335 — action checks, scrolling/DOM dispatch, irreversible gates and coordinate fallback; not yet wired to TARGET admission here.
- wender/act/coordinates.py:38–132 — pure integer geometry planning, including irreversible-coordinate refusal.
- wender/act/api_path.py:162–183 — application API dispatch and its separate irreversible confirmation path.
- docs/spec/jq1_a7_actor_safety_contract.md:60–80,170–220 and docs/spec/jq1_a7_keyboard_pointer_contract.md:40–50,135–190 — earlier *proposed* freshness, focus and keyboard boundaries, not proof of live integration.

Required metadata lock order for later integration: scheduler/fence, registry, budget, target actor metadata, focus domain, stream bank, per-stream metadata. Same-rank targets sort by canonical resource; release in reverse. No metadata mutex may span transport, callbacks, waits or executor admission.

Prerequisite order is identity and streams → ownership and perception → readiness → scheduling and Godot → scorecard. The canonical session_registry provider, verified epoch/stream/focus gates, wired dispatcher, cross-process authority and host integration evidence are **AUSENTE** at the observed ref. A dispatcher **must refuse** while prerequisite gates are absent; no no-op success is authorized.

## Offline verification and limits

The new ordinary unittest module exercises the **production public paths** with only typed registry fakes and fake monotonic clocks. It distinguishes the per-instance-lock mutant from real shared-resource exclusion, with independent-resource positive controls, and distinguishes expiry-auto-reap from correctly quarantined in-flight claims. It also covers nonce replay/forgery, healthy unsent release, acknowledgement, stale generations, legacy bare entry, holder retention on primitive-release failure and path ordering.

No live browser, X server, Godot executable, network calls, processes, disk frames or external codec is required. Results from any local VM test are **VM observations**, not host speed or host integration claims. The conductor's independent gate remains authoritative; expectedFailure is never passing gate evidence.
