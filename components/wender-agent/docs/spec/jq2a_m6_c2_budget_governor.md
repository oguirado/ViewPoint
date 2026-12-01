# JQ2A M6 C2: BudgetGovernor — isolated accounting primitive

## Source boundary and API

Built against oguirado/wender-agent@bridge/integration as read by the ChatGPT
GitHub connector (head 21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b). The task
metadata described 870b324da99518c0c6c82725e501c3b331cf99f3; that is not the
ref head observed for this implementation. The repository at the observed ref
has no wender/perceive/session_registry.py; the fallback Handle below is
permitted for this dependency state, **not** a replacement for canonical
registry/ownership integration.

wender.act.budget_governor exports:

- Reservation(handle: Handle, cost: int, deadline_ns: int, nonce: bytes) as a
  frozen dataclass with exactly those four fields in that order.
- BudgetGovernor(global_budget: int, per_target_budget: int | dict, *,
  service_cap_ns: int | None = None), with reserve(handle, cost, *,
  deadline_ns, now_ns=0), commit(reservation), cancel(reservation), and
  release (exact alias for cancel). Read-only accounting diagnostics are
  remaining_global, spent_global, pending_count, remaining_for(handle),
  spent_for(handle).
- Typed failures: ConfigurationRequired (CONFIG_REQUIRED),
  BudgetExhausted (BUDGET_EXHAUSTED), DeadlineInfeasible, StaleHandle,
  and ReservationInactive. Invalid input is ValueError.

Handle is imported *only* from wender.perceive.session_registry, except
when that provider module is absent. In that case, this owned module defines an
identical frozen Handle(kind, canonical_id, generation) fallback. Only a
ModuleNotFoundError whose missing name is **exactly** that module is caught;
internal import failures propagate. Structural handle values are snapshotted
into a frozen local Handle on admission. The five permitted kinds are
cdp_tab, x11_window, xvfb_screen, capsule, godot_window.

Target limits may be a nonnegative integer applied to each resource, or a dict
keyed by structural Handle, (kind, canonical_id) tuple or bare canonical-id
string. A missing target in a dict is CONFIG_REQUIRED, not unlimited credit.
A capsule and xvfb_screen with the **same trusted canonical_id** use a
single canonical credit account; aliases with different identifiers must be
resolved by the external registry before calling the governor. Each (kind,
canonical_id) keeps its highest observed nonnegative incarnation generation.
Observing a newer generation invalidates and refunds only outstanding **unsent**
holds of that same identity. A stale generation cannot re-admit. Budget spent
by any incarnation stays spent.

## Invariant argument (G M6 4)

The sole threading.Lock protects both ledgers and the pending-token table.
For each successful reservation of strictly positive integer cost, the
transaction validates configuration, incarnation, remaining **global** and
**per-target** credits, then decrements both and creates exactly one pending
nonce. If either check fails, neither account is charged. Outstanding
reservations are finite because each costs at least one global credit.

While operating under this lock, for each account:

initial_credit == remaining_credit + committed_credit + sum(pending_costs).

A live reservation must be the exact governor-issued object (is, not just
structurally equal to a fabricated token). commit removes it from pending
and records committed consumption, **without** restoring either credit; a
second commit fails. cancel/release remove a pending record and refund both
credits once, atomically. Duplicate cancellation and cancellation following
commit change nothing. A forged replacement of an active token is refused.
No previously committed, possibly sent, UNKNOWN or timed-out operation can be
refunded; a retry must separately reserve and commit a new cost. This is
conservative if the host commits but crashes before writing; the governor may
retain unused credit as spent rather than permit a duplicate side effect.

service_cap_ns must be a positive configured integer; absent cap fails
CONFIG_REQUIRED. The caller supplies original **absolute** deadline_ns
and current now_ns. Admission requires deadline_ns - now_ns >= service_cap_ns
without resetting that deadline for retries. Service-cap coverage for actual
discovery, ownership, transport, verification, extraction and waits is a host
prerequisite; the governor does not measure or promise it. All inputs are
bounded by nonnegative arbitrary-precision Python integers (generations are
not truncated).

The governor takes only its own budget metadata lock and never obtains registry,
scheduler, actor, focus, stream or transport locks; it performs no callbacks,
network, file, subprocess, frame, wall-time or transport I/O under that lock.
The issuer's cryptographic nonce is minted before acquiring the metadata lock.

## Composition and blocked integration gates

**Proposed composition, not dispatched by this task:** under the host scheduler/
STOP fence, acquire/verify the target's canonical actor claim, validate
incarnation and observation identity, and call reserve with the original
absolute deadline. At the same serialized transport-writer fence, before
**each** potentially mutating send (including a retry or cleanup mutation),
check STOP/deadline/lease and call commit *before* touching the transport.
If cancellation is proven to occur without a send, call cancel. After a
possible send, uncertainty must quarantine the target and retain its claim
until terminal acknowledgment or authorized reconciliation. STOP after the
writer's commit boundary cannot undo a prior send or its cost. No new send,
including cleanup, may cross the STOP fence. A host must serialize its own
claim/fence/dispatch authority; reserve by itself is not authorization.

**AUSENTE / BLOCKED for integration dispatch:** canonical session registry and
attested generations, stream bank and frame identity; cross-path actor claim;
fresh perception and STOP-state fence at the transport writer; complete
service-cap evidence and deadline accounting; scheduler bounded queue,
DRR quantum-one TARGET fairness, urgent EDF single-dispatch rule and
submission-sequence ties; Godot/other transports and quarantine reconciliation.
These prerequisites must land and pass their gates in order: identity and
streams → ownership and perception → readiness → scheduling and Godot →
scorecard. The isolated governor never claims the missing APIs exist and
provides no success no-op for them. There is no claimed live integration.

## Source anchors and tests

- wender/act/actor.py:29-86 exposes a per-instance nonblocking actor lock;
  :90-92 remains a stub, not a shared host fence.
- wender/act/cdp_executor.py:370-558 has a retry loop and additional
  possible mutating send sites; existing executor sends are **not** wrapped
  by this governor or a STOP fence.
- wender/perceive/cdp_pipe.py:86-103,165-190 shows a real process/pipe
  transport outside the offline scope.
- docs/spec/jq1_a6_multiwindow_harvest.md:245-272,290-310 distinguishes
  symbolic question send and fenced STOP/timeout from integrated production.
- docs/spec/jq1_a7_actor_safety_contract.md:170-235 requires owned dispatch,
  single attempt, unknown-send quarantine and proper verification.
- Bound fixtures include tests/test_jq1_a6_multiwindow_harvest.py,
  tests/test_fx2_f1_j3_stopstate_wall_matrix.py,
  tests/test_jq1_a6_stop_signals.py, and
  tests/test_jq1_a6_wait_profile_budget.py; none is acceptance for this
  new governor's unsupplied host integration.

tests/test_jq2a_m6_c2_budget_governor_implementation.py exercises the
**production** governor, not a substitute: cross-target global exhaustion
(per-target-only mutant), per-target exhaustion, positive last credit,
concurrent admission of global and target last credit, concurrent duplicate
cancel (double-refund mutant), committed UNKNOWN/retry cost, forged and
single-use tokens, incarnation rollover, deadline checks, canonical aliasing
and forbidden I/O. These are offline, synthetic inputs only.
