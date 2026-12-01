# JQ2A M2 C2 — FocusPolicy and TARGET-aware CDP executor

## Scope and source coordinates

Task: \`jq2a-m2-c2-focus-executor\` attempt \`a1\`.
Bound repository: \`oguirado/wender-agent\`. Read at explicit ref
\`bridge/integration\`, resolving live head
\`21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b\`.
The task card records older commit
\`596ab8cc2d9eb822e7bd2e79749ce4198549f89a\`;
the live ref, not the card's historical commit, is the branch base.

Relevant observed source (one-based coordinates on the live ref):

- \`wender/act/actor.py:12-26,31-91\`: path preference and a local
  nonblocking lock; no canonical-target dispatcher.
- \`wender/act/cdp_executor.py:78-164\`: original argument and operation
  validation; \`:206-253\`: original box and DOM object resolution;
  \`:258-367\`: CDP and pointer sends; \`:370-559\`: legacy executor,
  irreversible fresh match and coordinate fallback.
- \`wender/act/coordinates.py:15-153\`: pure, integer CSS-space
  \`plan_click\`, \`plan_hover\`, \`plan_lpath_click\`, geometry/viewport
  refusal; \`wender/act/api_path.py:1-182\`: independent API path.
- \`wender/perceive/ax.py:185-304\`: fingerprint,
  \`describe\`, \`match\`, \`snapshot_sha\`.
- \`docs/spec/jq1_a7_actor_safety_contract.md\` and
  \`docs/spec/jq1_a7_keyboard_pointer_contract.md\`: prior proposals
  and admission/receipt hazards, not proof of host integration.
- The task's 13 bound test modules were read from this explicit ref
  for legacy/executor behavioral context.

## Proposed APIs now implemented in the two owned modules

\`FocusPolicy(registry, locks, *, clock=None)\` takes mandatory structural
providers. \`registry.get(handle)\` supplies a current record with
\`handle, epoch, closed\`; \`locks.owns(lease, *, now_ns)\` must
authenticate the currently issued nonce, actor owner and generation.
No optimistic default is provided. \`set_focus(handle, *, domain,
epoch)\` is a **trusted focus-event ingestion** method, not a
window-focusing operation. \`set_modal(handle_or_none, *, domain)\`
records modal ownership, invalidating outstanding focus grants.
\`grant(lease, *, domain, now_ns=None)\` returns a frozen \`FocusLease\`
only if explicit focus, epoch, modal and live ownership match.
\`validate(lease, focus, observation, *, domain, now_ns=None)\` additionally
checks the identical granted object; \`consume(focus)\` spends the lease
nonce before the first transport write. A consumed or expired token
cannot be silently reused.

\`classify(path, op)\` returns \`FocusClass.BACKGROUND_SAFE\`,
\`SESSION_SCOPED\`, \`FOCUS_REQUIRED\`, or \`REFUSE\`.
Known API calls can be background-safe; named AX DOM operations are
only *candidates* for session-scoped access. Unknown operations
refuse, and keyboard/pointer operations require focus. **This
CDP integration always requires explicit valid focus**, even for a
potentially session-scoped AX operation: positive backend evidence
for a focus waiver is not yet established by a merged provider.

\`run_ax_action\` preserves all eight prior positional/keyword
arguments, then adds keyword-only \`lease, focus, observation,
registry, focus_policy, writer_fence, clock\`. An action with target
metadata or any supplied authority argument uses the TARGET-aware
route; partial authority refuses before transport. The separate
legacy path is left unchanged for compatibility and is **not**
represented as meeting M2 actor/focus admission.

The target-aware route requires all authorities, an observation
authenticated by \`registry.validate_observation(observation)\`, and a
nonblocking writer fence with \`acquire(lease) -> bool\`,
\`release(lease)\`, \`quarantine(lease)\`. No such fence is invented
when the upstream implementation is absent. The CDP input domain is
\`cdp:<session_id>\`, and the record must belong to that session.
An observation binds handle, generation, geometry epoch, frame
sequence, frame identity, positive integer DPR, state and target-only
viewport. \`read_nodes()\` is required to return a readable, fresh
unique L0/L1 AX match with a current backend id before any transport
send, including implicit DOM scrolling; tie and \`StopIteration\`
refuse. Keyboard operations require the observed focused element
to be the exact target. Pointer commands use only the same-target
observed box and viewport through \`wender.act.coordinates\`;
caller-supplied or sibling viewport/box overrides refuse. A TARGET
send occurs at most once even if \`retries>1\`, with no coordinate
redispatch after a transport failure. A missing or ambiguous
acknowledgment quarantines the fence. Definitively verified post
observations release it.

## Invariant reasoning and metadata order

**M2-1.** The writer fence is acquired nonblockingly before freshness
reads, and the nonce is consumed before any mutation. A separate,
higher-level canonical lock registry must coordinate API, AX,
coordinates, Godot, and capsule-child aliases. This module does not
claim system-wide exclusion without that provider. Lock/registry
metadata checks are short and do not hold internal mutexes across
CDP sends, user callbacks, reader calls or sleeps. The owned focus
mutex covers only focus/grant metadata; dependent lock providers
must follow scheduler/fence -> registry -> budget -> actor metadata ->
focus -> stream metadata order and release in reverse.

**M2-2.** Neither \`grant\` nor the executor calls a window-focus
primitive. Stale focus epoch, modal mismatch, other-target focus,
unknown operations, missing focused editable target, and forged
focus grants fail before CDP mutation.

**M2-3.** Frame/geometry identity is checked before admission and
again immediately before dispatch. Fresh backend ties, unreadable
snapshots and missing backend ids refuse. Coordinate planning is
derived from the target's observation, not an arbitrary viewport.
An irreversible action does not retry or fall back; an ambiguous
outcome is quarantined rather than interpreted as unsent.

## Prerequisites and blocked limits — AUSENTE

The live integration ref does **not** contain
\`wender/perceive/session_registry.py\` or
\`wender/act/target_lock_registry.py\`. The four canonical record
imports use the task-permitted identical frozen fallback only if the
*provider module itself* is missing; internal provider import faults
are not suppressed. The fallback is a type definition, **never**
a success-producing registry/lock implementation. No shared writer
fence, authenticated observation issuance, full stream readiness,
atomic capsule/child aliasing, scheduler budget admission, or Godot
cross-path lease enforcement is established in this scope. The
implementation order remains identity/streams -> ownership/perception
-> readiness -> scheduling/Godot -> scorecard. Host integration
acceptance and prerequisite gates are **AUSENTE**, not passed.

The legacy bare-context exception type in \`actor.py\` is not changed
(outside owned paths); the legacy executor is not converted to
TARGET authority. Positive offline fake observations do not prove
browser DOM focus behavior, actual application acceptance, remote
cancellation after lease expiry, or an atomic transport acknowledgment.
No VM timing is extrapolated to host performance. No live
browser/X/Godot/process/network/frame file was used.
