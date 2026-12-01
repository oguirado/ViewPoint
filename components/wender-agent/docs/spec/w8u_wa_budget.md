# W8U WA BudgetGovernor: scheduler budget contract

Status: **PREPARED, not accepted**. The scoped owner is
`wender/act/budget_governor.py`; action/wire/receipt and host transport
contracts remain separate integration dependencies.

## Source binding

Inspected `oguirado/wender-agent` at **`bridge/integration`** commit
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. The task metadata
also cites `caf4a85a9b2847784dca6a5dadcc989d2a6dca2f`; this is **not**
the commit observed when resolving the current ref. Do not conflate them.

- `wender/act/window_scheduler.py:557-571` requires provider `reserve`
  and `settle`, explicit readiness/identity/fence gates and a shared writer
  fence; offline mode alone is insufficient.
- `wender/act/window_scheduler.py:638-639` invokes
  `budget.reserve(handle, cost, action_id=..., deadline_ns=...)`.
- `wender/act/window_scheduler.py:710-720` passes `consumed=True`
  only if the writer permit has `possible_send`.
- `wender/act/window_scheduler.py:735-787` holds ambiguous sends in
  quarantine until positive reconciliation and then settles.
- `wender/act/window_scheduler.py:341-360` makes the shared
  `WriterFence.check` mark a possible send before invoking transport I/O.
- `wender/perceive/session_registry.py:57-68` pins the canonical
  handle kind, identity and positive generation.
- `tests/test_jq2a_m6_c1_window_scheduler_implementation.py:164-199`
  documents the scheduler-facing test-double invocation pattern.

## Interface and admission rules

`BudgetGovernor(global_budget, per_target_budget, *,
service_cap_ns=None, clock=None, telemetry=None)` retains explicit finite
integer global and canonical target limits, including no inferred default
for an absent dictionary target. Scheduler-facing `reserve(handle, cost,
*, action_id, deadline_ns)` uses the injected monotonic `clock` and
requires a concrete `telemetry` **list** of event dictionaries. Both are
required before an action-bound reservation changes the ledger. An explicitly
supplied `now_ns` remains supported; legacy reservation without
`action_id` defaults to `now_ns=0` as before. The service cap must be
positive and fit within the absolute deadline.

The frozen public `Reservation` retains precisely four fields:
`handle`, `cost`, `deadline_ns`, `nonce`. The immutable canonical
handle snapshot and the `action_id` are associated inside the private
pending record. Telemetry events have keys `event`, `action_id`,
`handle` (kind, canonical_id, generation), `cost`, and `consumed`.
An event is appended inside the same ledger lock as its transition; the
list is deliberately not an arbitrary user callback. Event kinds are
`reserve`, `invalidate`, `commit`, `settle`, `cancel`.

`settle(reservation, *, consumed: bool)` consumes the exact held integer
once when `True`, or refunds it once when `False`. The caller may pass
`False` **only** after positively proving that no send was possible.
Unknown, sent or timeout-ambiguous work must remain charged/held until a
terminal acknowledgement or quiescence witness; timing out alone is not a
refund witness. The governor does not authenticate a dispatch fence or
discover whether a transport send happened; those are host responsibilities.
`commit` still irreversibly spends and `cancel`/`release` still
silently ignore a duplicate already-cancelled token. A repeated
`settle`, a forged or foreign token, or settlement after `commit` is
strictly rejected. New generation invalidates *unsent* old holds but cannot
undo already consumed credit.

Implementation anchors:
`wender/act/budget_governor.py:137-176` configuration,
`:177-192` explicit limits and refund,
`:193-209` telemetry and spend,
`:210-274` admission,
`:275-314` consumption and strict settlement,
`:315-336` legacy cancellation.

## Refusal/error contract

- `ValueError("cost must be a positive int")` for bool,
  noninteger, zero or negative cost. Invalid action IDs and non-boolean
  settlement flags are also `ValueError`.
- `ConfigurationRequired("CONFIG_REQUIRED: telemetry is absent")`
  or `("CONFIG_REQUIRED: clock is absent")` on action-bound admissions;
  `("CONFIG_REQUIRED: service_cap_ns is absent")` when not configured;
  `("CONFIG_REQUIRED: missing budget for ...")` for an absent target.
- `DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")`.
- `BudgetExhausted("BUDGET_EXHAUSTED: global credits")` or
  `("BUDGET_EXHAUSTED: per-target credits")`, without partial reservation.
- `StaleHandle("STALE_HANDLE: superseded incarnation")` for an old
  generation; `ReservationInactive("RESERVATION_INACTIVE: not a pending issued token")`
  for invalid/double/foreign settlements.

These subclass the existing `BudgetError` where applicable.

## Gate evidence and limitations

Owned gate: `python3 -m unittest tests.test_w8u_wa_budget_unit`
from the repository root, with NumPy installed. The suite contains positive
and must-FAIL checks in the same invocation: explicit configuration, exact
integer budgets, expired deadlines, boolean cost, overcommit, forged/foreign
reservations, generation swaps, repeated settlement, legacy cancel, parallel
barriers, scheduler reserve/settle, no-send STOP fence and quarantine after
an ambiguous sent request. All fixtures and capacities are **TARGET**
values. It patches disk, network and process entry points to refuse I/O.

**VM execution was not established**: the connected GitHub reader provides
the private source, but this session has no verified, runnable checkout of
that private repository inside the available VM. No successful unittest
output is claimed. The integrator must run the exact command against the
PR head, require nonempty passing tests and zero skips/expected failures/
unexpected successes before accepting.

**AUSENTE:** revision-pinned `w8u-os-contract` frame witnesses;
common XWD subset/same-grab pair, W8U wire credit/ACK/END digest domains,
action/receipt response schema implementations, live host fencing evidence,
independent frame acceptance vectors and end-to-end process cleanup.
These belong to other owners or later integration waves; this branch does not
invent values, remove prerequisite gates, write frames to disk or claim
host measurements.
