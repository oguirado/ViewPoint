# W8U actuation custody fence

## Status and scope

**PREPARED.** This change supplies the owned, offline-testable fence and explicit
adapters over the existing registry, locks, focus policy and writer fence. A
passing local gate and a collection pull request do not certify ACCEPT. Acceptance
requires the conductor's mandatory cases against their merged production owners
at the accepted revisions.

The source baseline is `bridge/integration` resolved to
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. The inbox metadata's older source commit
does not replace that observed baseline. New interfaces are in
`wender/act/w8u_fence.py`; the existing lock owner gains nonce-bound `owns` and
optional exact-lease reconciliation in `wender/act/target_lock_registry.py`.

## Interfaces and authority

| Owned interface | Contract |
| --- | --- |
| `AuthenticatedRegistryAdapter.get(handle)` | Calls the real `SessionRegistry.resolve`, retaining its current handle, epoch and closed-state decision. |
| `canonical_resource(handle)` | Authenticates a `DisplayGrant(handle, epoch, seat, display, domain, proof)` through the injected authority. Derives an unambiguous internal JSON key from authenticated seat/display; caller payload strings supply no authority. |
| `SchedulerLockAdapter` | Implements scheduler-shaped `try_acquire`, `release` and `quarantine` using real minted leases. Sent release requires a previously recorded positive acknowledgement. Both signs of reconciliation bind `expected_lease` to the exact mint. |
| `SchedulerFocusAdapter` | Verifies explicit `FocusEvidence(handle, epoch, domain, editable, proof)`, then invokes real `set_focus`, `grant`, `validate` and `consume`. It never fabricates a `FocusLease` or assumes a native `FocusPolicy.try_acquire`. |
| `RevisionPinnedFrames` | Requires `contract_id == "w8u-os-contract"`, an explicit revision pin, independently supplied accepted/rejected vectors and a verifier. Checks real observation/frame identity, dimensions and RGB digest. |
| `W8UFence.prepare/send/reconcile/stop` | Receives an already parsed internal `ActionRequest`, an observation and frame evidence. Reserves injected budget authority and sends once through a genuine `DispatchContext`. |

The authentication capability explicitly implements `grant_for`, `verify_grant`,
`focus_for` and `verify_focus`. Verification must authenticate handle incarnation,
epoch, seat/display and focus domain outside the action payload. Missing or
conflicting proof refuses before acquisition. Bindings cannot change within a
handle incarnation; one display cannot acquire conflicting focus domains.
Distinct capsule, screen and child-window handles therefore contend for one
physical resource. A separate authenticated display remains usable.

The registry adapter cache is shared per real `SessionRegistry` and rejects
conflicting authority or clock objects. This preserves the raw lock owner's
registry-identity namespace across adapter construction. Scope remains in-process;
independent registries or processes require their production owner's coordination.

The injected budget implements `reserve`, `validate` and `settle`; expiry does not
manufacture a refund or quiescence acknowledgement. The new fence imports no
sibling W8U modules. Its existing `WindowScheduler` dependency transitively
imports the already present `budget_governor`; the fence does not instantiate or
substitute that module for the injected budget capability.

## Send, replay and cleanup

`owns(lease, *, now_ns)` validates the exact issued object, independently captured
nonce/owner/handle/generation/expiration, registry identity, current slot and
quarantine under `_SLOT_GUARD`. Registry and alias callbacks execute outside that
guard; a second locked check detects release/reacquire or quarantine during a
callback. Frozen-object field mutation is not accepted as a change of authority.

Preparation snapshots the request and observation binding without emitting an
event. Identical replay returns the original preparation/outcome; changed payload
or evidence refuses. Sending revalidates current registry epoch, authenticated
resource, nonce ownership, current registered frame, budget and focus. Focus is
consumed and the actor marked inflight before `DispatchContext.send`, whose native
`WriterFence.check` runs immediately before the irreversible callback. A readiness
probe does not call `check`, because that method marks a possible send. All external
callbacks, including clocks and cleanup providers, run outside metadata locks.

Missing/conflicting terminal acknowledgement, UNKNOWN, callback failure, or a
completion crossing STOP/deadline retains uncertainty and physical quarantine.
Expiry alone never frees a sent claim. Positive quiescence can release it through
exact-mint reconciliation. Cleanup progress is retained so a later acknowledgement
resumes unfinished work without releasing focus or settling budget twice;
reconciliation reserves its transition before invoking providers. Reconciliation
never retries the original action or changes its uncertain result into an effect.
STOP remains persistent for its resource and does not stop another display.

## Owned errors

`FenceError.code` exposes the supplied W8U error names; no numeric wire mapping is
selected here.

| Code | Owned refusal boundary |
| --- | --- |
| `E_SCHEMA` | Invalid internal snapshot, altered preparation, or changed action replay. |
| `E_LOCK` | Missing/conflicting authentication, custody conflict, forged/foreign lease or preparation, STOP, or invalid custody transition. |
| `E_EPOCH` | Requested/current epoch mismatch or epoch change during authentication. |
| `E_STALE_FRAME` | Missing OS pin/vectors/proof, stale registry provenance, or inconsistent frame binding/bytes. |
| `E_FOCUS` | Missing authenticated focus, invalid/retired grant, modal conflict, or text without editable focus. |
| `E_BUDGET` | Missing, refused, revoked or expired injected budget capability. |
| `E_DEADLINE` | Absolute deadline reached before an authorized send. |
| `E_UNCERTAIN` | Possible effect without valid terminal evidence, unacknowledged sent release, or unfinished terminal cleanup. |

`E_VERB`, protocol response schemas/status translation and CLI return codes belong
to the action protocol owner. A real successful `Completion` is separate from
preparation/admission, which emits no UI event.

## Gate evidence and absent prerequisites

Run from the repository root with the existing NumPy dependency:

```sh
python3 -m unittest tests.test_w8u_wa_fence_unit
```

The gate includes positive one-event control and exact refusal/event-count
assertions for copied/foreign/mutated leases, stale nonces, expired sent custody,
alias conflicts, missing proof, wrong epoch, STOP before send, independent-display
continuity, lost acknowledgement, negative reconciliation, replay, preparation
tampering and recovery after cleanup failure. It composes the real scheduler as
well as direct fence dispatch. Disk/network/process sink spies and metadata-lock
probes guard the in-memory execution. A crash, absent import, skipped case or
expected failure does not count as a successful rejection. The final observed
owned gate runs **63 tests, OK**, with zero skips, expected failures or unexpected
successes. The accompanying report retains exact output. A supplementary legacy
target-lock suite runs 12 tests with two fixture-construction errors: invalid
generation and unsupported-kind fixtures raise the real registry's validation
errors before their intended assertions. Both errors reproduce unchanged with
the untouched baseline; they are neither hidden nor counted as successful
refusals.

All synthetic revision pins, dimensions, clocks and vectors are **TARGET**
fixtures. Any execution duration is a **VM** timing, not a host measurement.
Frames and independent digest builders remain in RAM; there is no X server,
Xvfb, container, browser, application launch or external execution channel.

**AUSENTE:** accepted production `w8u-os-contract` revision and cross-owner vectors;
frozen binding/result schemas; control magic/kind/body values; complete END
numeric errors and shared digest domains; production common-XWD/same-grab pair
validation; credit-capacity/ACK/overgrant protocol; STOP/END/EOF/joined reader
lifecycle; complete `w8u.action/v1` parser and response producer; receipt producer
and witnesses; cross-repository Host fence and `agent_locked` acceptance gates.
Those are injected capabilities or later production-owner integration work.
No local wire constants, fake host receipts, substituted protocol implementations
or production acceptance claims fill these gaps. Missing receipt witnesses remain
the receipt owner's responsibility and cannot be inferred from an offline event.

## Source anchors

The following links are pinned to the observed baseline commit:

- [SessionRegistry resolution and epoch changes](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/session_registry.py#L443-L478).
- [Real frame admission/provenance](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/session_registry.py#L480-L509).
- [Raw lock alias-resource contract and slot scope](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/act/target_lock_registry.py#L89-L169).
- [Focus provider requirements, grants and consumption](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/act/focus_policy.py#L113-L240).
- [Native writer check and DispatchContext.send](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/act/window_scheduler.py#L331-L416).
- [Scheduler token cleanup and completion](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/act/window_scheduler.py#L710-L787) and [terminal acknowledgement handling](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/act/window_scheduler.py#L930-L957).
- [Schema helper returns only canonical_id](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/state/schema.py#L451-L455).

Added-code anchors at this revision: `wender/act/w8u_fence.py:90` (registry),
`:184` (locks), `:295` (focus), `:391` (frame pin), `:507` (fence);
`wender/act/target_lock_registry.py:191` (mint validation), `:229` (`owns`),
`:279` (exact-lease reconciliation); `tests/test_w8u_wa_fence_unit.py:345`
(positive gate control).
