"""Fold the journal into the published ``vp.workflow_run/v1`` ``Run``.

The projection is exactly the six members the contract publishes - run_id,
revision, state, reconciliation_required, approvals, outputs - and it is
rebuilt from the durable records every time, never from a previous projection:
the reconciler trusts neither the state nor the intentions of the process that
wrote the journal. The fold reads one snapshot of the journal, so it describes
one durable state rather than the sequence a writer happened to land in.

Two folds are worth naming. ``Run.outputs`` holds a publication only once the
destination acknowledgement of its insertion is durable, so a producer that
merely reported ``delivered`` (or an activation that is not an output node) adds
nothing. Completion is decided from the *selected* path: the control edges the
commits chose, walked from the trigger, together with the publications those
outputs owe. An output on a branch the run never took is not an obligation, and
a completion that selected nothing is not a completion: ``records.check_commit``
refuses a ``done`` receipt whose committed edges are not the edges of the port it
selected, so the path this fold walks is a path the run actually declared. Only a
``done`` receipt finishes work on that path; ``skipped`` belongs to an activation
the run never took.

``failed`` is projected from a *definitive* failure only, and "definitive" is
the qualified answer about the attempt, not the labels its evidence happens to
carry. Q2 makes a failure terminal for the run unless the retained evidence
establishes that the attempt never entered the sender: only the service's
decoder can say that, and when it says so the key is still owed, so the run is
not terminal and stays ``reconciliation_required`` until the evidence is
recorded as a determination. Every other failure - a verified answer, a
retained guest effect or qualified checkpoint receipt, an executor record the
decoder places in the sender or cannot qualify at all, no evidence - is the
run's own observation and is published as ``failed``. The state and the flag are
one decision, not two: guard 11 refuses a terminal state that carries the flag,
so a run with any outstanding reconciliation is published as ``running``.
Neither answer reads a status a receipt passed through, and neither reads an
evidence *kind* the two sides of entry share: the executor's record is the
admission record and the refusal record, so its bytes decide and its label does
not.

Three of the six run states are reachable here. ``stopping`` and ``stopped`` are
not: run stop is a service operation (it withdraws approvals, fences dispatch,
reconciles in-flight effects, releases the run's focus claim and slot borrow), so
this library never infers a terminal stop from a path or from a missing record.
A stopped *receipt* is projected as the row it is.
"""

from __future__ import annotations

from .canonical import detached
from .errors import Refusal
from .records import ENTERED, check_run
from .revision import split_port

__all__ = ["failure_is_settled", "project", "reconciliation_flag", "unbound_keys"]

TERMINAL_RECEIPT_STATUSES = frozenset(("done", "skipped", "failed", "stopped"))


def reconciliation_flag(unresolved, unbound, receipts, entry_verdicts):
    """The one ``reconciliation_required`` answer both ``Run`` readers publish.

    ``project()`` folds a snapshot and ``Journal.run_record()`` answers from the
    live maps; if each assembled this flag itself they could report two runs over
    one durable history, and a commit would then be checked against a run no
    caller can be shown. So the predicate lives here once, and both call it.

    Every disjunct is a fact about the records, not about the writer's intention:
    an attempt with no committed outcome, a receipt that reports the
    reconciliation itself, a failure that authoritative non-entry evidence can
    still reopen, and an approval whose activation this history cannot bind.
    """
    if unresolved:
        return True
    if any(receipt["status"] == "reconciliation_required" for receipt in receipts):
        return True
    _, replaceable = _failure_disposition(receipts, entry_verdicts)
    if replaceable:
        return True
    return bool(unbound_keys(unbound, receipts)) or any(
        value is None for value in unbound.values())


def unbound_keys(unbound, receipts):
    """The step keys an approval this history cannot bind still fences.

    A replayed history may record a token whose activation binding the service
    never wrote. Nothing then establishes which activation the approved effect was
    granted for, so no dispatch is admitted under that key. The fence lifts on the
    two records that do establish it: the service's binding, and a verified
    ``done`` completion of the edit the token claimed - Q14 admits that receipt
    only after the guest effect, so the effect it reports is the one the approval
    was granted over, whatever activation carried it.
    """
    completed = {receipt["step_key"] for receipt in receipts if receipt["status"] == "done"}
    return {step_key for step_key in unbound.values()
            if step_key is not None and step_key not in completed}


def project(journal):
    """Rebuild the ``Run`` of one journal and assert it satisfies its own guards."""
    return project_state(journal.snapshot())


def project_state(state):
    """Fold a journal view supplied by a snapshot or a locked Journal."""
    if state.run is None:
        raise Refusal("NOT_FOUND", "the journal pins no run")
    # The latest observation of each activation: a receipt may advance a status
    # and a delivery, and a fold reads where it stands now.
    observations = state.observations
    receipts = [entry["commit"]["receipt"] for entry in observations]
    unresolved = bool(state.unresolved)
    open_effect = any(receipt["status"] == "reconciliation_required" for receipt in receipts)
    settled_failure, _ = _failure_disposition(receipts, state.entry_verdicts)
    reconciliation_required = reconciliation_flag(state.unresolved, state.unbound, receipts,
                                                  state.entry_verdicts)
    outputs = _outputs(state)

    run = {
        "run_id": state.run["run_id"],
        "revision": state.run["revision"],
        "state": _state(state, observations, receipts, outputs, unresolved, open_effect,
                        settled_failure, reconciliation_required),
        "reconciliation_required": reconciliation_required,
        "approvals": _approvals(state),
        "outputs": outputs,
    }
    problems = check_run(run)
    if problems:
        code, detail = problems[0]
        raise Refusal("FORBIDDEN", "the projection violates the record it publishes: %s: %s"
                      % (code, detail))
    return run


def _state(state, observations, receipts, outputs, unresolved, open_effect, failed,
           reconciliation_required):
    if unresolved or open_effect:
        # Nothing is terminal while an attempt is unresolved: the flag is only
        # cleared once every unresolved attempt and uncertain cleanup is reconciled.
        return "running"
    if failed and not reconciliation_required:
        # Guard 11: a terminal state carries no outstanding reconciliation. A
        # settled failure beside a still-reopenable one, or beside an approval
        # this history cannot bind, is not the end of the run.
        return "failed"
    if any(authorization["state"] == "pending"
           for authorization in state.authorizations.values()):
        return "approval"
    if receipts and _complete(state, observations, receipts, outputs) \
            and not reconciliation_required:
        # `done` is terminal as well, so it carries the same condition the
        # failure answer above does.
        return "done"
    return "running"


def _complete(state, observations, receipts, outputs):
    """The selected path, its publications and its deliveries are all settled.

    Completion is decided from records alone: every committed receipt is
    terminal, every delivery is acknowledged, every activation on the selected
    control path has *completed*, and every output the path reaches has published
    through an acknowledged insertion. Whether more work is still eligible off
    the selected path is the scheduler's question, not the journal's.

    A ``done`` receipt is the only one that finishes work on the selected path.
    ``skipped`` is the receipt of an activation the run never took, so it is read
    off that path: a skipped activation the path reaches is work the run selected
    and did not do, which is not a completion.
    """
    if state.unresolved:
        return False
    if any(receipt["status"] not in TERMINAL_RECEIPT_STATUSES for receipt in receipts):
        return False
    if any(receipt["status"] in ("failed", "stopped") for receipt in receipts):
        return False
    if any(receipt["delivery"] in ("pending", "withheld") for receipt in receipts):
        return False
    by_id = {node.get("id"): node for node in state.graph["nodes"]}
    finished = {entry["commit"]["receipt"]["node_id"]: entry["commit"]["receipt"]["status"]
                for entry in observations}
    selected = _selected_nodes(state, observations)
    for node_id in sorted(selected):
        if finished.get(node_id) != "done":
            return False
    wanted = {node_id for node_id in selected
              if by_id.get(node_id, {}).get("kind") == "output"}
    return wanted <= set(outputs)


def _proves_entry(receipt, entry_verdicts):
    """Whether one failed attempt is *known* to have reached the sender.

    Three things establish it and nothing else does: a receipt that names no
    dispatch at all, a receipt whose evidence the decoder places in the sender,
    and the two retained kinds that exist only because the sender ran the
    attempt - a guest effect and a qualified checkpoint receipt, which
    ``Journal._entry_verdict`` reports as ``ENTERED`` without asking the decoder.
    """
    if receipt["attempt_id"] is None:
        return True
    return entry_verdicts.get((receipt["step_key"], receipt["attempt_id"])) == ENTERED


def failure_is_settled(receipt, entry_verdicts):
    """Whether one failed receipt is a terminal answer about its run.

    ``Reconciler.plan`` and the fold have to give one answer about one key: a
    plan that settled a failure the ``Run`` publishes as
    ``reconciliation_required`` would tell a caller to stop while the run still
    owes the effect. The rule lives here so both read the same one, and a failed
    receipt whose attempt may still be shown never to have entered is not
    settled by a plan any more than by the fold.
    """
    return _proves_entry(receipt, entry_verdicts)


def _failure_disposition(receipts, entry_verdicts):
    """The two answers one failed attempt can give about the *run*.

    Q2 makes ``failed`` terminal for a run, and a failed attempt is not the same
    claim. An attempt that may still be shown never to have entered the sender is
    reopened by a determination and replaced, so a run that published ``failed``
    while that was open would have to move back to ``running``: a terminal state
    the fold reports and then withdraws.

    So only proof of entry settles a failure - ``_proves_entry``. Every other
    failed attempt stays replaceable, and that is one rule for two cases the
    record cannot tell apart without the bytes:

    * an attempt the decoder proved never entered the sender, which a
      determination may reopen (the journal admits that record for exactly this
      reason, ``Journal._check_determination``);
    * an attempt whose retained evidence establishes neither answer - an executor
      record nothing decoded, or any record on a journal that installed no
      decoder. The effect may have been applied, so the run owes a
      reconciliation and the flag says so; settling it would publish a terminal
      failure over an effect nothing accounted for, which is what guard 11
      forbids.

    Neither answer consults the node kind or the status a receipt passed through.
    """
    settled, replaceable = False, False
    for receipt in receipts:
        if receipt["status"] != "failed":
            continue
        if _proves_entry(receipt, entry_verdicts):
            settled = True
        else:
            replaceable = True
    return settled, replaceable



def _selected_nodes(state, observations):
    """Every node the committed control choices reach from the trigger."""
    kinds = {node.get("id"): node.get("kind") for node in state.graph["nodes"]}
    edges = []
    for entry in observations:
        receipt = entry["commit"]["receipt"]
        if receipt["status"] != "done":
            # Only a completion selects; an earlier observation carries no
            # choice, and `records.check_commit` refuses one on a done receipt
            # that did not select the port it committed.
            continue
        for edge in entry["commit"]["control_edges"]:
            source_id, _ = split_port(edge["from"])
            if source_id != receipt["node_id"]:
                # A choice belongs to the activation that made it. An edge this
                # commit only carries is read where its producer committed it, so
                # a completion can never re-point a branch it did not select.
                continue
            edges.append((source_id, split_port(edge["to"])[0]))
    reached = {node_id for node_id, kind in kinds.items() if kind == "trigger"}
    changed = True
    while changed:
        changed = False
        for source_id, target_id in edges:
            if source_id in reached and target_id not in reached:
                reached.add(target_id)
                changed = True
    return reached


def _approvals(state):
    """Approvals recorded in this run, ordered by ID.

    ``step_id`` comes from the preimage the digest was taken over, so an approval
    cannot be re-pointed at another step without changing the digest that the
    token, the decision and this record all name.
    """
    approvals = []
    for approval_id in sorted(state.authorizations):
        token = state.authorizations[approval_id]
        preimage = state.preimages[token["effect_sha256"]]
        approvals.append({
            "approval_id": approval_id,
            "step_id": preimage["approval_node_id"],
            "effect_sha256": token["effect_sha256"],
        })
    return approvals


def _outputs(state):
    """Typed outputs published by output nodes, keyed by node ID.

    An entry exists only once the acknowledgement of its durable insertion is
    recorded: a producer that reports ``delivered`` without an acknowledgement,
    a pending publication and a withheld one all add nothing, and a non-output
    activation's answer never becomes an output.
    """
    run_id = state.run["run_id"]
    outputs = {}
    for key in sorted(state.acknowledgements):
        acknowledgement = state.acknowledgements[key]
        destination = acknowledgement["destination"]
        if set(destination) != {"run_id", "output_node_id"}:
            continue
        if destination["run_id"] != run_id:
            continue
        entry = state.by_attempt.get((acknowledgement["producer_step_key"],
                                     acknowledgement["producer_attempt_id"]))
        if entry is None:
            continue
        receipt = entry["commit"]["receipt"]
        if receipt["node_id"] != destination["output_node_id"] or receipt["answer"] is None:
            continue
        outputs[destination["output_node_id"]] = detached(receipt["answer"])
    return {node_id: outputs[node_id] for node_id in sorted(outputs)}
