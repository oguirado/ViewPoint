# C6 actor safety contract: decisions and executable pins

## Status and source binding

**Design delivery, not a production patch.** This document resolves F-ACT-01
through F-ACT-06 as **PROPOSAL** decisions and accompanies
`tests/test_jq1_a7_actor_safety_contract.py`. Passing local reference-model tests
establish only conformance of that explicitly local model. They do not establish
that the host or production executor implements these decisions. The new
production expected-failure test names the **missing-fresh-snapshot gate defect**.
Host integration evidence is required before any finding is declared fixed.

Repository: `oguirado/wender-agent`. Requested and explicitly read ref:
`bridge/integration`. Observed commit:
`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`. The GitHub connector resolved this
commit before source reads. The seven bound files were fetched at that explicit
ref as base64, decoded without text normalization, and their Git blob hashes
checked against the resolved commit's tree. All matched. Every source citation
below refers to those bytes at that commit, with one-based line numbers.

The task card and metadata, also read at the requested ref, record the older
commit `7dd2d87adc32cf4e34a22fdb014046cb9d5cf24f`. The attached instruction takes
precedence: use the observed live ref and branch from its resolved commit. This
discrepancy does not change the task identifiers. The earlier source commit
mentioned inside `WA_S2_ACT_CONTRACTS.md:5` is that document's historical scope,
not the observed source commit of this delivery. Its findings are rechecked
against the current bound code.

### Verified source index

| Source | What was inspected |
| --- | --- |
| [wender/act/actor.py:1-55](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/actor.py#L1-L55) | Layer declaration, preference, lock lifecycle, execution stub. |
| [wender/act/cdp_executor.py:1-376](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/act/cdp_executor.py#L1-L376) | Actual injected transport/read interfaces, both match gates, dispatch, verification, retries and coordinate fallback. |
| [wender/perceive/ax.py:1-300](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/wender/perceive/ax.py#L1-L300) | Fingerprints, stable IDs, matching, tie diagnostics and level-only authorization helper. |
| [docs/spec/WA_S2_ACT_CONTRACTS.md:1-154](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/docs/spec/WA_S2_ACT_CONTRACTS.md#L1-L154) | Earlier contract, gaps, and F-ACT-01 through F-ACT-06 at lines 145-150. |
| [tests/test_layers.py:38-57](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_layers.py#L38-L57) | Existing preference, pre-acquired context, busy refusal and stub assertions. The complete file was read. |
| [tests/test_wa1_executor_pins.py:1-300](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_wa1_executor_pins.py#L1-L300) | Existing initial/fresh match gate, retry, verification and irreversible coordinate-refusal pins. |
| [tests/test_layer_check.py:17-50](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tests/test_layer_check.py#L17-L50) | Executable examples rejecting absolute and relative imports from a lower layer into a higher layer. The complete file was read. |

For the offline import closure and layer-rule verification, the package
`__init__.py` files, `wender/state/schema.py`, `tools/__init__.py`, and
`tools/layer_check.py` were additionally fetched at the explicit ref and checked
against the same tree. `AGENTS.md` was read as repository data. Its generic
`web/<tool>/<task-id>` branch convention conflicts with the explicit task branch;
the attached write rule governs. No other source file is a changed artifact.

## Implemented behavior and boundaries

**Implemented** means present in the inspected production source. It does not
mean deployed or verified in a host. **AUSENTE** means the inspected interface
does not establish the behavior; it is not a claim about unseen services.

| Boundary | Implemented evidence | Safety implication |
| --- | --- | --- |
| Path choice | Fixed preference `api`, `ax`, `coordinates`; `set(available)` followed by membership checks (`wender/act/actor.py:10-20`). | Selection neither dispatches nor owns a transaction. Bare strings are not validated. |
| Actor primitive | Each constructor allocates a separate `threading.Lock`; acquisition is nonblocking; `who` is assigned after acquisition (`wender/act/actor.py:31-39`). | Exclusion is per instance. Canonical surface lookup and atomic ownership publication are **AUSENTE**. |
| Release and entry | Release accepts no owner, clears metadata first, and then releases the primitive; entry simply returns the instance (`wender/act/actor.py:41-50`). | Ownership checks and safe bare entry are **AUSENTE**. |
| Actor dispatch | `execute(path, action)` only raises `NotImplementedError` (`wender/act/actor.py:54-55`; existing test `tests/test_layers.py:55-57`). | A real adapter, registry and owner-token API are **AUSENTE**. The standalone CDP executor is not wired by this function. |
| Standalone AX executor | `run_ax_action(cdp, session_id, nodes, action, read_nodes, retries=3, wait_ms=250, sleep=time.sleep, allow_coordinates=False)` exists (`wender/act/cdp_executor.py:218-221`). | Its injected dependencies permit offline tests, but its signature contains no surface owner or actor lock. |
| Irreversible gates | Initial and fresh matches reject ties and levels outside L0/L1 (`wender/act/cdp_executor.py:229-253`). | These checks are necessary but incomplete; unreadable freshness can bypass the fresh gate. |
| Mutation and retries | Scrolling precedes DOM resolution and the runtime call; exceptions and failed expectations can lead to another attempt (`wender/act/cdp_executor.py:175-214`, `283-312`). | A timeout or failed receipt is not evidence that nothing was sent. Scrolling itself already changes the viewport. |
| Coordinates | Reversible click fallback is possible when explicitly enabled; irreversible requests are excluded (`wender/act/cdp_executor.py:255-258`, `314-335`; `tests/test_wa1_executor_pins.py:262-273`). | The proposed adapter must disable internal fallback and apply one policy across every path. |
| Verification | A saved fresh-gate snapshot may be reused as post-state; absent expectations can accept target presence or observed navigation (`wender/act/cdp_executor.py:111-141`, `265-304`). | A returned `verified=1` does not by itself prove a new observation after mutation or the requested irreversible business outcome. |

## PROPOSAL: decisions for F-ACT-01 through F-ACT-06

All entries in the decision column are proposed requirements. None changes the
production code in this delivery.

| Finding | Verified current behavior | Explicit proposed decision |
| --- | --- | --- |
| F-ACT-01 | Bare `__enter__` acquires nothing; exit always releases (`docs/spec/WA_S2_ACT_CONTRACTS.md:145`; `wender/act/actor.py:45-50`). | Reject unowned bare context entry before running the body. Entry is allowed only through the successfully acquired owner-bearing context. Do not silently invent an actor identity or implicitly acquire on bare entry. Reject nested entry on the same transaction. This decision is documented without duplicating the Jules bare-context regression. |
| F-ACT-02 | `release()` receives no owner and clears ownership before primitive release (`docs/spec/WA_S2_ACT_CONTRACTS.md:146`; `wender/act/actor.py:41-43`). | Require the current owner-bearing token and actor identity. A different actor, wrong surface, stale generation, forged token, or repeated release must be refused before any state change. A wrong-owner release must leave the original owner and exclusion intact. A retired token cannot release a later acquisition, even for the same actor name. |
| F-ACT-03 | Each lock instance owns its own primitive; surface identity is not an argument (`docs/spec/WA_S2_ACT_CONTRACTS.md:147`; `wender/act/actor.py:31-39`). | A host-owned registry returns handles to one shared lock entry for each canonical surface. API, AX and coordinates use the same entry, regardless of transport/session handle. Distinct canonical surfaces retain independent exclusion. |
| F-ACT-04 | Acquisition publishes the holder after locking; release clears it before unlocking; `who` is unvalidated (`docs/spec/WA_S2_ACT_CONTRACTS.md:148`; `wender/act/actor.py:35-43`). | Validate nonempty actor and surface metadata before acquisition. Publish and retire ownership atomically with respect to registry observers and contenders. At every observable lifecycle boundary, a held or quarantined transaction has nonempty actor, surface and acquisition-generation metadata. Ownership remains available during fresh validation, dispatch, verification and cleanup. |
| F-ACT-05 | Missing `fp_exact` can yield `L0_EXACT` with `established=True`; the helper accepts the level string alone (`docs/spec/WA_S2_ACT_CONTRACTS.md:149`; `wender/perceive/ax.py:268-279`, `298-300`). | Establishment is discovery, never irreversible authorization. Require a recorded exact fingerprint and a recorded descriptor tied to this authorized request before both gates. Reject `established=True`, ties and relaxed levels. L1 remains eligible only with its recorded stable fingerprint, fresh unique identity, current actionability and explicit request authorization; it is not a waiver of those checks. Do not duplicate the Jules fingerprint-null regression. |
| F-ACT-06 | A bare string is split into characters (`docs/spec/WA_S2_ACT_CONTRACTS.md:150`; `wender/act/actor.py:16-20`). | Reject a single string or bytes object before set conversion. Accept the agreed finite collection of string path labels; reject malformed members. Preserve preference order and the empty/no-recognized-path result. Unknown labels do not create an executor or authorization. |

### Surface and ownership invariants

**PROPOSAL:** the host derives a canonical surface key from its own authority,
the underlying application/document identity, and an incarnation or generation.
It must map API, AX and coordinate aliases of the same mutable surface to that
one key. Neither a caller-selected URL alone nor a transport object's identity
is sufficient. The concrete canonicalization, aliases, process boundaries and
host lifecycle integration are **AUSENTE** from the bound actor interface
(`wender/act/actor.py:28-55`). The reference model takes already-canonical local
strings and deliberately does not claim to implement that mapping.

The proposed owner token is an issuer-controlled capability, distinct from a
display name. Its conceptual fields are surface key, actor identity and a fresh
acquisition generation. Tokens and handles are names for the proposed design,
not exported production interfaces. Validate actor and surface identifiers as
nonempty strings with non-whitespace content. Do not expose credentials or use
an arbitrary public `holder` assignment as authorization.

A short registry synchronization boundary covers lookup/creation, nonblocking
acquisition, owner publication, validated release and diagnostics. It must never
cover a slow transport call. The per-surface exclusion remains held across the
whole action transaction. Acquiring surface A therefore does not keep the
registry metadata guard locked or prevent independent surface B from acting.
Separate processes need one coordinating authority or a proven equivalent;
two in-process dictionaries cannot establish that property.

Observable transitions are `FREE -> OWNED -> VALIDATING -> DISPATCHING ->
VERIFYING -> CLEANUP -> FREE`. Error paths also reach cleanup while retaining
the same owner. A terminal state with unresolved ownership/cleanup becomes
`QUARANTINED` with metadata retained, rather than being advertised as free.
The production implementation must synchronize the primitive and record so no
contender can observe a held lock with missing ownership, or a stale owner
cleared after the next owner acquires. Callback-model checks only assert the
logical boundary invariant; they do not prove atomicity of a real primitive.

Release first validates the token, actor, surface, generation and owned state.
It then retires that exact acquisition in one protected transition. A failed
validation changes nothing. If primitive release or resource cleanup fails,
preserve ownership diagnostics and quarantine the entry until a host recovery
rule has established that reuse is safe. Preserve a primary dispatch/body
failure and attach cleanup failure as additional evidence; never convert either
failure into success. Concrete quarantine persistence, recovery authority and
cancellation deadlines are **AUSENTE** and require host implementation evidence.

## PROPOSAL: adapter boundary and dependencies

### Composition without an upward import

The actor is layer 1 (`wender/act/actor.py:1`); the CDP executor is layer 2
(`wender/act/cdp_executor.py:1`). A direct or relative import of the latter from
the former violates the lower-to-higher rule exercised by
`tests/test_layer_check.py:25-50`. The inspected checker implements that rule at
[tools/layer_check.py:130-143](https://github.com/oguirado/wender-agent/blob/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0/tools/layer_check.py#L130-L143).

Use a **proposed layer-2-or-higher host composition point** that imports both
modules, constructs a trusted adapter and injects its dispatch port into a
future actor entry point. Layer 1 would depend on the callable/interface shape,
without importing the concrete layer-2 implementation. This is a future API
change requiring another task, not a claim that a wrapper can make today's
unchanged stub dispatch.

```python
# PROPOSAL ONLY: neither ActorAdapter nor this execute keyword exists today.
# Future layer-1 actor entry point would delegate to a host-injected port.
def execute(path, action, *, adapter=None):
    if adapter is None:
        raise NotImplementedError("no host action adapter configured")
    return adapter.execute(path, action)

# Future layer-2+ composition point; constructor names are illustrative.
adapter = ActorAdapter(
    surface_registry=host_registry,
    ax_executor=cdp_executor.run_ax_action,
    transport_for_surface=host_transport_resolver,
    snapshot_reader=host_snapshot_reader,
    authorize=host_authorizer,
    verify=host_postcondition_verifier,
    cleanup=host_cleanup,
)
actor.execute(selected_path, request, adapter=adapter)
```

The host must supply the registry and adapter; untrusted callers cannot choose
an isolated registry, bypass the entry point, or silently substitute a weaker
executor. The snippet is interface design, not runnable repository code. The
local model uses a small `execute` contract for testing safety decisions; it
does not install this proposed actor signature or connect a real host.

### Dependency matrix

| Dependency | Existing evidence | Proposed adapter responsibility / missing integration |
| --- | --- | --- |
| Path selector and entry point | `wender/act/actor.py:10-20`, `54-55`. | Validate availability shape, select a policy-eligible path, and delegate through the injected port. Actual wiring: **AUSENTE**. |
| Surface registry and owner token | Existing per-instance primitive only (`wender/act/actor.py:31-50`). | Canonical shared ownership across every path, nonblocking contention, generation-safe release. APIs: **PROPOSAL**; production implementation: **AUSENTE**. |
| AX executor | `run_ax_action` at `wender/act/cdp_executor.py:218-221`. | Inject it from layer 2+. Configure one mutation attempt and disable its coordinate fallback. Do not reinterpret failed receipts as known-unsent outcomes. |
| Transport/session resolver | Executor consumes `cdp.send` and `session_id` (`wender/act/cdp_executor.py:175-214`). | Bind both to the held surface incarnation. Mark any possibly sent side effect before calling the transport, including scrolling. Cross-path host binding: **AUSENTE**. |
| Snapshot and target validator | `read_nodes`, `ax.describe`, `ax.match` (`wender/act/cdp_executor.py:218-253`; `wender/perceive/ax.py:239-295`). | Supply observed generation-bound snapshots; normalize missing/malformed fresh reads to refusal; verify recorded identity and uniqueness at both gates. A snapshot-generation API is **PROPOSAL**. |
| Irreversible authorizer | Executor has a boolean classification and level/tie tests (`wender/act/cdp_executor.py:88-90`, `229-253`). | Bind explicit authorization to actor, surface generation, operation, exact parameters and recorded target. Boolean `irreversible` and a match level are not authorization records. Host authorization API: **AUSENTE**. |
| Postcondition verifier | `_verify_expect` and receipt production (`wender/act/cdp_executor.py:111-141`, `265-304`, `366-376`). | Independently read after dispatch and verify the requested semantic result. Reject stale/saved gate evidence as proof of completion. |
| Wait, cleanup and outcome recording | Injected `sleep` exists; actor exit releases unconditionally (`wender/act/cdp_executor.py:218-219`, `287`; `wender/act/actor.py:48-50`). | Keep lock ownership through bounded observation and resource cleanup. Record uncertain outcomes and retain primary failures. Host budgets, cancellation and durable reconciliation are **AUSENTE**. |
| API and coordinate ports | Preference labels in `wender/act/actor.py:4-10`; coordinate fallback in `wender/act/cdp_executor.py:314-335`. | Inject separate one-attempt ports under the same transaction. Their participation in this host boundary is **AUSENTE** from the bound sources. Coordinates are forbidden for irreversible requests, including explicit selection. |

### Transaction scope and current executor containment

1. **Validate the request before acquiring.** Require nonempty ownership and
   canonical surface metadata, well-shaped available paths, operation parameters,
   an explicit reversibility classification, and the authorization record for an
   irreversible request. Coordinates are ineligible for that request.
2. **Acquire the shared surface entry nonblockingly.** Busy refusal ends this
   transaction; it does not queue, start perception-based target validation, or
   try another transport against the same surface. Independent readers keep the
   read-only behavior stated at `wender/act/actor.py:5`; the action's own identity
   reads occur inside its transaction.
3. **Validate initial identity (G0) and obtain fresh identity (G1) while owned.**
   Preserve the recorded descriptor; never mint its authorization fingerprint
   from the fresh candidate. Resolve current target/backend identity and reject
   ties, unexpected context/generation changes, missing evidence or actionability
   failures before dispatch. A gated read failure must raise `ActionError`.
4. **Dispatch once using the selected port.** For the current CDP call shape,
   inject `retries=1`, `allow_coordinates=False`, and the controlled wait/read
   dependencies. These proposed settings contain internal re-dispatch and
   coordinate fallback; they do not fix the executor or establish host safety.
   The production defaults permit retries (`wender/act/cdp_executor.py:218-219`,
   `283-312`), so disabling only a wrapper's outer retry is insufficient.
5. **Verify independently after possible dispatch.** A guarded executor reader
   must convert `StopIteration`, `IndexError`, missing values and malformed
   snapshots into refusal, rather than returning an unobserved snapshot. However,
   reader injection alone cannot prevent `_next_nodes` from choosing its saved
   gate snapshot (`wender/act/cdp_executor.py:265-281`). Therefore require a
   separate host read made after dispatch, bound to the current incarnation,
   and an action-specific semantic verifier. Do not promote the executor's
   `verified` field directly to authorized completion.
6. **Record the outcome, clean up, then release the exact owner.** Ownership spans
   validation through verification, failure handling and cleanup. After any
   possibly sent mutation, an unknown response, missing verification, or
   unsatisfied expected state is an ambiguous outcome. Stop this request without
   automatic retry or weaker-path fallback. Observation can reconcile it, but a
   new mutation requires a new validated/authorized request and evidence that
   repetition is safe. If an asynchronous command may still arrive, fence or
   drain it before surface reuse; otherwise quarantine. Physical lock release
   alone is not evidence that the application is quiescent.

Classify errors by the transaction phase and recorded send attempts, not by the
exception class alone. In particular, a checked post-state reader can raise
`ActionError` after a mutation was attempted; that remains an uncertain outcome,
not proof of a pre-dispatch refusal. The current executor re-raises `ActionError`
from its dispatch/verification block (`wender/act/cdp_executor.py:283-312`).

Only proof that the chosen executor was unavailable **before any side-effect
attempt**, not a generic caught exception, can make pre-dispatch reselection
eligible under a future explicit host policy. The minimal reference model uses
the stricter rule of one selected path and no fallback in the same request.
Discovery-time absence can instead be removed from the initial availability
collection. No alternate path is automatically tried after an ambiguous API,
AX or coordinate operation.

## PROPOSAL: identity freshness and tie refusal at both snapshot gates

The exact fingerprint hashes ancestor roles, role, normalized name and state
attributes; the stable fingerprint excludes state. Neither includes geometry or
CDP IDs (`wender/perceive/ax.py:191-203`). Matching therefore does not establish
surface/session incarnation or a current transport target by itself. The
context helper compares only coarse signals and does not make its stored
chassis hash or prune version vote (`wender/perceive/ax.py:207-227`).

| Check | G0: initial/request snapshot, under ownership | G1: fresh snapshot immediately before dispatch, under the same ownership |
| --- | --- | --- |
| Observation and identity binding | Require an observed initial snapshot from the authorized surface/incarnation and the recorded target descriptor. | Require a successfully observed new snapshot in this transaction; same authorized incarnation, reader and transport binding. A read that raises or returns no valid snapshot cannot authorize mutation. |
| Recorded fingerprint provenance | Validate the recorded nonempty exact fingerprint and descriptor provenance before calling the matcher. `established=True` is ineligible. | Reuse that recorded descriptor; never turn newly discovered fingerprint data into prior authorization. Require the same provenance checks. |
| Match and ties | Require L0/L1, a concrete candidate, unique accepted identity and `tie=False`. Record match diagnostics. | Re-resolve with the real matcher and apply the same uniqueness, level and tie checks. Do not keep an earlier accepted result when G1 is absent or ambiguous. |
| Current target | Validate operation applicability, current actionability and the candidate's relationship to the authorized semantic target. | Use the fresh matched backend target only. Reject missing backend identity rather than retaining an earlier one; code currently retains it unless the fresh node has a backend ID (`wender/act/cdp_executor.py:251-252`). |
| State/ordinal drift | A recorded ordinal or stable ID is evidence, not a blanket guarantee across page changes. | L1 may accommodate state drift only under explicit operation preconditions. Changed disabled/hidden state, unexpected cardinality or context changes must not be silently authorized by the level. |
| Outcome on refusal | Raise a pre-dispatch `ActionError`; no action transport commands and no weaker-path fallback. Read-only observation calls needed to evaluate the gate may already have occurred. | Same refusal; verification after an attempted mutation cannot retroactively repair a missing pre-dispatch gate. |

The production initial and fresh branches do inspect `tie` when matching occurs
(`wender/act/cdp_executor.py:236-250`). Existing tests use mocked matches to pin
both branches (`tests/test_wa1_executor_pins.py:113-128`) and one duplicate-node
tie (`151-183`). This delivery includes behavioral pins using repository code
and keeps the missing-read defect distinct. `ax.match` can return a node while
also flagging a tie, and its score is diagnostic (`wender/perceive/ax.py:230-236`,
`257-263`). A favorable score never overrides a tie refusal.

Even a successful fresh gate is not an atomic application transaction. A web
page or another external actor can change after the snapshot. Host fencing,
operation-specific read-back and application transaction/idempotency support
must close the relevant window or refuse requests whose effects cannot be
established. Evidence for that stronger host guarantee is **AUSENTE** here.

## Dependency and failure outcomes

Every required outcome below is **PROPOSAL**. The source column identifies the
present behavior or gap motivating it, not an already implemented recovery API.

| Failure or boundary | Required outcome and ownership effect | Source basis |
| --- | --- | --- |
| Unowned context entry | Refuse before body or cleanup; never release someone else's acquisition. | `wender/act/actor.py:45-50`. |
| Empty owner/surface or single-string paths | Validation error before acquisition/dispatch; no partially published owner. | `wender/act/actor.py:16`, `35-39`. |
| Same surface through a second handle/path | `ActorBusy`; existing owner remains intact. Distinct surfaces may proceed. | Per-instance boundary at `wender/act/actor.py:31-39`. |
| Wrong actor/token, stale token, repeated release | Ownership refusal with no mutation of lock record or holder; a later owner cannot be cleared. | Ownerless release at `wender/act/actor.py:41-43`. |
| Initial or fresh tied, relaxed, established or unauthorized identity | `ActionError` before any dispatch; cleanup retains ownership until release. | `wender/perceive/ax.py:257-300`; `wender/act/cdp_executor.py:229-253`. |
| Fresh read raises `StopIteration`/`IndexError`, or yields a non-snapshot | `ActionError` and no action transport commands; observation alone cannot authorize dispatch. The isolated fixture requires zero fake transport calls. Name the missing-fresh-snapshot gate defect. | The exception is currently converted to `None` and the gate skipped (`wender/act/cdp_executor.py:241-245`). |
| Fresh backend ID absent, surface incarnation changed or target is stale | Refuse instead of reusing an old backend ID; no mutation. | Fresh retargeting is conditional at `wender/act/cdp_executor.py:251-252`; fingerprints omit transport IDs at `wender/perceive/ax.py:191-203`. |
| Irreversible request selects coordinates | Refuse that path before dispatch, including direct coordinate calls. | Current fallback exclusion at `wender/act/cdp_executor.py:314`; no actor dispatcher at `wender/act/actor.py:54-55`. |
| Transport unavailable with proven no attempted side effect | No mutation receipt; any reselection requires the explicit pre-dispatch policy. The local reference model stops. | `choose_path` has no failure loop (`wender/act/actor.py:14-20`). |
| Scroll/runtime/API call may have been sent, then raises or times out | Ambiguous outcome; preserve evidence, observe only, never automatic retry or weaker fallback. Hold through cleanup/fencing. | Scroll and runtime sends at `wender/act/cdp_executor.py:179-214`; catch/retry at `309-312`; fallback at `314-335`. |
| Verification fails, raises or lacks a post-dispatch read | Ambiguous outcome, not known-unsent; no fallback. A saved G1 snapshot cannot certify success. | `wender/act/cdp_executor.py:265-281`, `288-312`. |
| Cleanup/primitive release fails or command remains in flight | Preserve primary error and owner metadata; quarantine until safe reuse is established. Do not mask it with a success receipt. | Actor cleanup does not wrap release errors (`wender/act/actor.py:48-50`). |
| All gates and fresh semantic verification succeed | Verified result with recorded identity and transaction evidence; cleanup completes before validated owner release. | Existing receipt fields are at `wender/act/cdp_executor.py:294-304`; integrated owner/provenance fields are **AUSENTE**. |

## Executable evidence: production versus the local reference model

### Real-code fail-closed reproduction

The required test keeps valid recorded `fp_exact` and `fp_stable` from
`ax.describe`, requests an irreversible `click`, and makes the fresh-gate
`read_nodes` raise `StopIteration` before any transport dispatch. It does not
remove or null fingerprints, enter a bare production context, patch out the
executor's matcher, or substitute the local model for the executor.

Desired contract: `ActionError` and zero calls to the injected transport. The
test is marked `unittest.expectedFailure` because the observed source swallows
that read failure at `wender/act/cdp_executor.py:241-244` and reaches the dispatch
loop at `283-286`. The failure is **unobserved freshness authorizing mutation**;
it is not a failure to establish a fingerprint. Fixture/control assertions and
observed production behavior remain separate so an unrelated broken setup is
not advertised as this defect. A future production fix must turn this into an
ordinary passing safety regression after reviewing any unexpected success.

### Local reference-model conformance

The test module explicitly labels its registry, handles, owner tokens, gate
policy and transaction adapter as a local **PROPOSAL reference model**. Its
deterministic callbacks attempt contention at lifecycle boundaries and exercise
wrong-owner release, two handles sharing a surface, independent surfaces,
ownership metadata and cleanup, and ambiguous-outcome refusal to fall back.
They use `unittest` and `unittest.mock`, with no test dependency on network,
browser, GPU, desktop, wall-clock waits, races or frames on disk.

These tests establish logical decisions in that model and actual behavior in
the separate production test class. They do not establish real host registry
canonicalization, cross-thread memory ordering, cross-process synchronization,
transport draining, authorization security, or a completed actor-to-executor
composition. Those are **AUSENTE** until implemented and tested at the host
boundary. The model's stricter one-path transaction is not a copy of the current
executor's retry/fallback behavior.

### Required host integration evidence before declaring fixes

The future integration must demonstrate the following against production
interfaces, with deterministic synchronization and actual dependency injection:

- Two separately obtained handles for the same canonical surface contend across
  API, AX and coordinates at validation, dispatch, verification and cleanup;
  distinct surfaces proceed independently. Exercise aliases and generation
  rollover, including stale handle and stale token refusal.
- A wrong-owner cleanup attempt changes neither the current owner nor exclusion.
  Test nonempty metadata during primitive acquisition/release with controlled
  boundaries, body exceptions and cleanup failures. Demonstrate quarantine and
  preservation of the primary error when release cannot safely complete.
- The real actor entry point delegates through the higher-layer composed adapter,
  with layer-rule checks passing and no direct actor import of the executor.
  Verify the injected executor options are one attempt and no coordinate fallback.
- G0 and G1 independently reject tied/relaxed matches, invalid or missing recorded
  authorization fingerprints, unavailable snapshots, stale incarnation, disabled
  targets and missing fresh backend identity. An irreversible request never
  reaches coordinates. Keep the Jules fingerprint-null and bare-context evidence
  as separate work rather than duplicating its tests in this delivery.
- A possibly sent API, AX or coordinate mutation followed by a timeout or failed
  verification never reaches a weaker transport or an automatic repeat. Include
  viewport scrolling and partial coordinate input in the uncertainty boundary.
- A pre-dispatch snapshot or a transport acknowledgement cannot satisfy the
  independent post-dispatch semantic verifier. Demonstrate late command fencing,
  safe cleanup, and reconciliation before a surface is reused.

Run the delivered offline gate from the materialized repository root:

```sh
python3 -m unittest tests.test_jq1_a7_actor_safety_contract
```

The outbox `report.md` preserves observed VM output, expected failures and
limitations. Timings, if reported by the VM runner, are **VM**, never
**MEASURED**. Collection of a pull request is not acceptance; the orchestrator
runs its own gate and decides acceptance.
