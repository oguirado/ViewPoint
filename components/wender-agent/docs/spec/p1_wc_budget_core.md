# P1 WC C-budget and C-ports: atomic budget admission

## Boundary and source provenance

Task: `p1-wc-budget-core/a1`; repository: `oguirado/wender-agent`.
The ChatGPT GitHub connector resolved `bridge/integration` to
`9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7` and read the two
bound files at that ref; SHA-identical copies were fetched at the
resolved commit. The task-card's earlier `1f5623b...` source commit
is **not** the observed ref head. This worker branch started from the
observed commit. Neither source file came from the default branch.

Source anchors, line numbers on the worker branch unless noted:

- `wender/act/budget_governor.py:54-70`: structural Handle
  validation; `:98-105`: frozen Reservation layout;
  `:128-171`: constructor, ledgers and weak issued-token registry;
  `:204-281`: atomic reserve and generation preflight;
  `:283-297`: commit; `:299-321`: settle; `:323-345`: cancel.
- `wender/perceive/session_registry.py:57-75` **at integration
  9c418c4**: canonical Handle requires exact integer generation >= 1;
  `:119-149`: FrameRef's source digest, owned immutable RGB24;
  `:152-173`: Observation's handle, epoch and sequence;
  `:389-415`: register; `:480-498`: frame admission;
  `:500-509`: observation admission;
  `:579-589`: STOP and deferred cleanup reconciliation.
- `wender/act/window_scheduler.py`: WriterFence publishes per-epoch
  permits and refuses subsequent writes after STOP. It is used by
  the focused offline test; it is **not** changed by this task.
- Source SHA-256 at `bridge/integration` before this worker's changes:
  - `wender/act/budget_governor.py`:
    `15ec1056b147e21e7e2493765d9b0ecd243e1d1002f76cacbd8e597230d2c2c3`
  - `wender/perceive/session_registry.py`:
    `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d`

## Interface and authority

Preserve
`BudgetGovernor(global_budget, per_target_budget, *,
service_cap_ns=None, clock=None, telemetry=None)`;
`reserve(handle, cost, *, deadline_ns, now_ns=None, action_id=None)`;
`commit(reservation)`; `cancel(reservation)` / `release(reservation)`;
and scheduler extension `settle(reservation, *, consumed=bool)`.
The returned frozen Reservation fields remain exactly
`handle, cost, deadline_ns, nonce`. **Never** pass `actual_cost` or
`now_ns` to `commit`.

Admission must receive structural Handle fields in order
`kind, canonical_id, generation`; generation is an exact integer >= 1.
A configured resource key may be a structural handle, `(kind, id)` or
the canonical id. The same trusted id for `capsule` and `xvfb_screen`
shares a target credit ledger, while `(kind, id)` maintains a distinct
generation fence. No display-name based aliases are inferred.

The governor does not issue transport permits. Host ownership, writer
fences, STOP/quarantine, freshness, app outcome and retry authority
remain separate. `reserve` holds credits, `commit` irrevocably records
one *possible* send, and `settle(consumed=True)` is similarly charged.
An UNKNOWN reply is not proof of no send. Only provably unsent pending
work may use `cancel` or `settle(consumed=False)`.

## Atomic ledger proof and refusal contracts

For each account (global and every canonical target), an independent
caller-side invariant must hold after every transition:

    initial credits = remaining credits + sum(live hold costs) + spent credits

All admission preflight work happens under one budget lock, but without
mutating any account: validate stale generation, minted-token collision,
global availability, target availability, and potential refunds from
old *unsent* holds of the exact incarnation. A failed generation
rollover must not retire a hold, advance the generation fence,
initialize a target ledger, spend or refund a credit, or publish an
action event. After all checks pass, retire superseded unsent holds
and install the new hold atomically. Previously committed spending
remains spent.

Refusals, with a public-ledger snapshot immediately before and after:

| Condition | Expected refusal/effect |
|---|---|
| No configured service cap; action id without clock or telemetry | `ConfigurationRequired`, no balances changed |
| `deadline_ns - now_ns < service_cap_ns`, including cap-minus-one | `DeadlineInfeasible`, no balances changed |
| Cost is bool, non-integer or <=0; malformed Handle | `ValueError`, no balances changed |
| Insufficient global or canonical-target credit | `BudgetExhausted`, no balances changed |
| Superseded `(kind, canonical_id, generation)` | `StaleHandle`, no balances changed |
| Copied nonce token or other governor's token | `ReservationInactive`, no balances changed |
| Duplicate commit or settle | `ReservationInactive`, no balances changed |
| Repeat `cancel` on same **issued** inactive token | No-op, never a second refund |
| Cancel after committed possible send | No-op, spent charge retained |

`_issued` tracks weak references keyed by unpredictable nonce so the
governor can distinguish a genuine retired token, whose duplicate
cancel remains a no-op, from a foreign token copied after retirement.
The same issued-object identity must match, not mere dataclass value
equality. The weak index does not retain all retired reservations
forever. No callbacks, clock reads or random generation are performed
while the account mutex is held.

Exact equality at the service cap admits a positive control. An unsent
cancellation refunds once; committed possible sends followed by
UNKNOWN and retries retain their charges. Barrier-controlled
last-credit admissions must admit only one winner (both when global
credit and when per-target credit is the bottleneck). No sleeps or
scheduling-time performance claims occur in tests.

## C-ports / bounded offline validation

The focused suite uses the **real** SessionRegistry, FrameRef,
Observation, BudgetGovernor and WriterFence; only the external
transport is fake. Canonical RGB24 arrays stay in RAM; a separately
computed SHA-256 of the source bytes, immutable owned pixel contents,
explicit epoch and frame sequence, and post-STOP transport send count
are checked. A stale frame, repeated sequence, old epoch or retired
handle cannot be silently treated as an accepted observation. No X,
Docker, real network, or disk serialization of frame bytes or encoded
fixtures is permitted. Independent arithmetic and byte/hash oracles
are in the test file, outside the production modules.

The suite defines seven deliberate in-memory mutation candidates:
global-budget bypass, target-budget bypass, double refund, missing
spend, deadline off-by-one, token-value-vs-identity, and stale
generation bypass. **Controls run before mutant execution.** Only
semantic divergences on valid mutants count as kills; missing anchors,
unexpected runtime/import failures and invalid positive controls are
reported separately. Actual killed/valid, survivors, equivalents,
invalid controls and missing anchors remain **AUSENTE** until the
full-checkout gate executes successfully. Candidate count (7) is
not a measured kill count.

## Performance targets versus evidence

Host targets, **not** VM assertions or measurements: four 640x360
windows; capture-to-description p95 <= 50 ms; mean real CPU service
<= 8 ms/window; scheduler p95 <= 1 ms/round; offline-transport
round p95 <= 100 ms. Measurement requires separating queue wait,
actual CPU service, provider/transport time and app outcome latency.
An empty timing population must refuse a percentile, not return zero.
No app may be inferred settled from insufficient detector evidence.
These offline unit tests establish only operation bounds,
identity, arithmetic and refusal safety. Live-capsule suitability,
UI profile/image validation, and network/provider quota evidence are
**AUSENTE**; no host timing has been measured.

## Gate and unresolved owner evidence

Required full-checkout gate:

    python3 -m unittest tests.test_p1_wc_budget_core_unit

Local VM source syntax gate:
`python3 -m py_compile` on a byte-identical copy of the focused test
file succeeded. A subsequent invocation of the exact unit command
in a *test-only directory* discovered **10 tests**, but failed with
**10 import errors**, all `ModuleNotFoundError: No module named
'wender'`. This VM had no full `bridge/integration` checkout.
That execution is **not** a valid full-checkout pass, does not prove
the producer is defective, and does not certify any semantic mutation
kill. Required production test result in a complete current checkout
is **AUSENTE**; do not mark this gate `OK`.

Owner-side full-checkout CI execution, host latency instrumentation,
the actual writer/STOP integration and app-verification evidence
remain unresolved. Legacy tests on integration that construct
generation zero or accept arbitrary foreign cancellation will need
owner reconciliation with the strict canonical Handle and
foreign-token contracts; they were not edited here.
