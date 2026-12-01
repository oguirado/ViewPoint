"""Synthetic cases for the workflow run suites.

Synthetic only: identifiers, texts and digests are made up, no host path and no
credential appears here (LAWS L5). The graph is the shape the specification's
node table describes - trigger, one borrow, an agent, a digest-pinned script, a
condition, an approval, a checkpoint, a verified edit and the two output rows -
so one fixture exercises every semantic rule the validator enforces.

The ``register``, ``dispatch``, ``finish`` and ``publish`` helpers drive one
activation through the Q2 rows a journal admits: registration (``waiting``), the
durable dispatch (``running``), the verified completion (``done``) and the
destination acknowledgement that lets a publication report ``delivered``.

``authorize``, ``checkpoint_done`` and ``consume`` drive the Q3 order a consumed
approval needs: the preimage, the activation binding the service fixes before the
token, the decision, the checkpoint's qualified receipt bound to the reservation,
and the consumption that wins the edit claim.
``SyntheticVerifier`` is the integrating service's stand-in - the production
receipt, witness and admission formats are AUSENTE, so the tests carry an
envelope of their own and never claim it is the production one.
"""

from __future__ import annotations

import base64
import binascii
import hashlib

from metaviewer_agents.workflow_run import (
    EFFECT_WITNESS_FIELDS,
    Verifier,
    jcs_bytes,
    step_key,
    strict_json,
)

# The pinned digest of `graph()`: a frozen vector, re-derived by the revision
# suite so a change to canonicalisation cannot pass unnoticed.
REVISION_DIGEST = "3fa7c830f138e97626506ef67709501840d1275532a9f01f5ddfc7e83bf5c26f"
RUN_ID = "run_01j9f4k2"
AGENT_ID = "agent_editor"
PROFILE_ID = "perfil2-qemu"
SLOT_ID = "slot_7d1c"
CHECKPOINT_REF = "cp_4b90"
FIXTURE_REF = "fixture_guest_edit"
TEXT = "append the release note to the guest buffer\n"
ASSET_SHA256 = "3f8a" * 16
APPROVAL_ID = "ap_01j9f4k2"
EDIT_ATTEMPT = "att_01j9f4k2_edit"
CHECKPOINT_NODE = "snap"
CHECKPOINT_ATTEMPT = "att_01j9f4k2_cp"
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")


def graph():
    """A valid graph: every node kind the slice admits, on both branch rows."""
    return {
        "workflow_id": "wf_release_gate",
        "baseRevision": None,
        "inputs": {
            "desk": "slot_id",
            "agent": "agent_id",
            "profile": "profile_id",
            "note": "text",
        },
        "defaults": {"agent_id": {"input": "agent"}, "profile_id": {"input": "profile"}},
        "nodes": [
            {"id": "kick", "kind": "trigger", "event": "manual"},
            {"id": "borrow", "kind": "slot-open", "backend": "vm", "mode": "attach",
             "slot_id": {"input": "desk"}},
            {"id": "draft", "kind": "agent", "instruction": "write a release note from the diff"},
            {"id": "tests", "kind": "script", "asset_id": "asset_release_gate",
             "sha256": ASSET_SHA256, "args": ["--profile", "release"], "target": "run_workspace"},
            {"id": "gate", "kind": "condition"},
            {"id": "ask", "kind": "approval"},
            {"id": "snap", "kind": "checkpoint"},
            {"id": "edit", "kind": "computer-use", "operation": "verified_edit",
             "fixture_ref": FIXTURE_REF},
            {"id": "note", "kind": "output", "accepts": "text"},
            {"id": "verdict", "kind": "output", "accepts": "boolean"},
        ],
        "edges": [
            {"from": "kick.ready", "to": "borrow.start"},
            {"from": "borrow.ready", "to": "draft.start"},
            {"from": "draft.done", "to": "tests.start"},
            {"from": "tests.done", "to": "gate.start"},
            {"from": "tests.passed", "to": "gate.value"},
            {"from": "gate.yes", "to": "ask.start"},
            {"from": "borrow.slot", "to": "ask.slot"},
            {"from": "draft.answer", "to": "ask.text"},
            {"from": "ask.approved", "to": "snap.start"},
            {"from": "borrow.slot", "to": "snap.slot"},
            {"from": "snap.done", "to": "edit.start"},
            {"from": "borrow.slot", "to": "edit.slot"},
            {"from": "snap.checkpoint", "to": "edit.checkpoint"},
            {"from": "draft.answer", "to": "edit.text"},
            {"from": "edit.done", "to": "note.start"},
            {"from": "edit.answer", "to": "note.value"},
            {"from": "gate.no", "to": "verdict.start"},
            {"from": "tests.passed", "to": "verdict.value"},
        ],
    }


def graph_copy(**changes):
    """A copy of the fixture graph with the named top-level members replaced."""
    clone = graph()
    for key, value in changes.items():
        clone[key] = value
    return clone


def inputs(**over):
    """The resolved inputs of the fixture graph."""
    base = {"desk": SLOT_ID, "agent": AGENT_ID, "profile": PROFILE_ID, "note": TEXT}
    base.update(over)
    return base


def evidence(kind, payload):
    """An Evidence record whose digest is computed rather than stated."""
    return {
        "kind": kind,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "bytes_base64": base64.b64encode(payload).decode("ascii"),
    }


def receipt(**over):
    """A dispatched, verified text receipt for the edit activation.

    A ``done`` edit carries the guest-effect witness of the attempt it reports,
    because Q14 admits that completion only "after verified guest effect". A case
    that supplies its own evidence keeps it, and a case that reports another
    status supplies whatever that row requires.
    """
    base = {
        "run_id": RUN_ID,
        "revision_sha256": REVISION_DIGEST,
        "node_id": "edit",
        "attempt_id": EDIT_ATTEMPT,
        "step_key": step_key(RUN_ID, "edit", 0),
        "agent_id": AGENT_ID,
        "profile_id": PROFILE_ID,
        "grant_ref": "grant_8f21",
        "slot_id": SLOT_ID,
        "binding_generation": "7",
        "checkpoint_ref": CHECKPOINT_REF,
        "status": "done",
        "answer": {"type": "text", "value": TEXT},
        "delivery": "none",
        "evidence": [],
    }
    base.update(over)
    if "evidence" not in over and base["node_id"] == "edit" \
            and (base["status"] == "done" or base["answer"] is not None):
        # Q14: a done verified edit and one whose verified answer stop suppressed
        # both retain the effect evidence that verified them.
        base["evidence"] = [effect_evidence(attempt_id=base["attempt_id"])]
    return base


def waiting_receipt(**over):
    """The registration of one activation: status ``waiting``, no attempt."""
    base = receipt(status="waiting", attempt_id=None, answer=None, delivery="none",
                   slot_id=None, grant_ref=None, checkpoint_ref=None,
                   binding_generation=None, evidence=[])
    base.update(over)
    return base


def receipt_variant(node, **over):
    """A receipt for another node of the fixture, with its own step key."""
    base = {"node_id": node, "step_key": step_key(RUN_ID, node, 0), "attempt_id": None,
            "slot_id": None, "grant_ref": None, "checkpoint_ref": None,
            "binding_generation": None, "answer": None, "delivery": "none", "evidence": []}
    base.update(over)
    return receipt(**base)


def destination(target="note.value", source="edit.answer", key=None):
    """A ``DataDelivery`` of the fixture graph, keyed by the destination node."""
    node = target.split(".")[0]
    return {"source_port": source, "destination_port": target,
            "destination_step_key": key or step_key(RUN_ID, node, 0)}


def publication(node="note"):
    """An ``OutputDelivery`` of the fixture graph."""
    return {"run_id": RUN_ID, "output_node_id": node}


def witness_envelope(**over):
    """The synthetic statement a decoded guest-effect witness establishes.

    The production witness format is AUSENTE - no inventar, so this envelope is
    the test's own: the effect the service saw applied, the text that effect
    applied, and the dispatch the witness belongs to. ``SyntheticVerifier``
    decodes it, and the library compares the statement it answers with the token
    that won the claim and the receipt that reports the completion. The approval
    preimage is deliberately *not* a witness here: its bytes are the
    authorization, and a digest over them proves nothing about the guest.
    """
    base = {
        "kind": "effectwitness",
        "run_id": RUN_ID,
        "revision_sha256": REVISION_DIGEST,
        "node_id": "edit",
        "step_key": step_key(RUN_ID, "edit", 0),
        "attempt_id": EDIT_ATTEMPT,
        "activation": 0,
        "effect_sha256": effect_digest(),
        "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
        "checkpoint_ref": CHECKPOINT_REF,
        "slot_id": SLOT_ID,
        "binding_generation": "7",
    }
    base.update(over)
    return base


def effect_evidence(attempt_id=None, activation=0, **over):
    """The witness of one approved effect, as the bytes the service decodes."""
    return evidence("effect", jcs_bytes(witness_envelope(
        attempt_id=attempt_id or EDIT_ATTEMPT, activation=activation, **over)))


def authorization_evidence(payload=b"approval granted"):
    """The approval's own bytes: authorization, not a guest-effect witness."""
    return evidence("effect", payload)


def binding(approval_id="ap_01j9f4k2", activation=0, **over):
    """The activation binding the service records before it grants the token."""
    base = {
        "activation": activation,
        "approval_id": approval_id,
        "checkpoint_ref": CHECKPOINT_REF,
        "effect_sha256": effect_digest(),
        "expected_binding_generation": "7",
        "node_id": "edit",
        "slot_id": SLOT_ID,
        "step_key": step_key(RUN_ID, "edit", activation),
    }
    base.update(over)
    return base


def executor_evidence(payload=b"retained executor verdict: exit 0"):
    """The executor record a completed script keeps with its Boolean answer."""
    return evidence("executor", payload)


def commit(**over):
    """A Commit wrapping one receipt, with no outstanding destination."""
    base = {
        "version": "v1",
        "receipt": receipt(),
        "control_edges": [{"from": "edit.done", "to": "note.start"}],
        "deliveries": [],
    }
    base.update(over)
    return base


def preimage(**over):
    """The closed nine-member approval preimage of the edit."""
    base = {
        "approval_node_id": "ask",
        "checkpoint_ref": CHECKPOINT_REF,
        "edit_node_id": "edit",
        "expected_binding_generation": "7",
        "fixture_ref": FIXTURE_REF,
        "revision_sha256": REVISION_DIGEST,
        "run_id": RUN_ID,
        "slot_id": SLOT_ID,
        "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
    }
    base.update(over)
    return base


def effect_digest(**over):
    from metaviewer_agents.workflow_run import effect_sha256

    return effect_sha256(preimage(**over))


def authorization(state="pending", **over):
    """An approval token in one of its five states."""
    base = {
        "run_id": RUN_ID,
        "approval_id": "ap_01j9f4k2",
        "effect_sha256": effect_digest(),
        "state": state,
        "step_key": None,
        "attempt_id": None,
    }
    if state == "consumed":
        base["step_key"] = receipt()["step_key"]
        base["attempt_id"] = receipt()["attempt_id"]
    base.update(over)
    return base


def register(journal, node, control_edges=()):
    """Commit the ``waiting`` registration of one activation."""
    return journal.append_commit(commit(
        receipt=waiting_receipt(node_id=node, step_key=step_key(RUN_ID, node, 0)),
        control_edges=list(control_edges)))


def run(journal, node, attempt=None, control_edges=()):
    """Commit the ``running`` observation of one activation."""
    return journal.append_commit(commit(
        receipt=receipt_variant(node, attempt_id=attempt, status="running"),
        control_edges=list(control_edges)))


def finish(journal, node, control_edges=(), deliveries=(), **over):
    """Commit the completing observation of a local or dispatched node."""
    fields = {"status": "done"}
    fields.update(over)
    if node == "tests" and fields["status"] == "done" and "evidence" not in over:
        # Q14 publishes a witnessed Boolean: the synthetic executor keeps its own
        # verdict with the completion that reports it.
        fields["evidence"] = [executor_evidence()]
    if node == "edit" and "evidence" not in over \
            and (fields["status"] == "done" or fields.get("answer") is not None):
        # Q14 admits a verified edit only "after verified guest effect", so the
        # completion - and the suppression of a verified answer - keeps the
        # witness of the attempt it reports.
        fields["evidence"] = [effect_evidence(attempt_id=fields.get("attempt_id"))]
    return journal.append_commit(commit(
        receipt=receipt_variant(node, **fields),
        control_edges=list(control_edges), deliveries=list(deliveries)))


def acknowledge(journal, node, destination_object, activation=0, payload=b"inserted"):
    """Record the durable insertion of one committed destination."""
    return journal.append_acknowledgement(step_key(RUN_ID, node, 0), None,
                                          destination_object, activation,
                                          evidence("admission", payload))


def publish(journal, node, answer, control_edges=(), payload=b"published"):
    """Register, run, publish and acknowledge one output activation."""
    register(journal, node)
    run(journal, node)
    finish(journal, node, control_edges=control_edges, delivery="pending",
           deliveries=[publication(node)], answer=answer)
    acknowledge(journal, node, publication(node), payload=payload)
    return finish(journal, node, control_edges=control_edges, delivery="delivered", answer=answer)


def run_record(**over):
    """A ``Run`` in ``running``: five members plus the flag."""
    base = {
        "run_id": RUN_ID,
        "revision": {"workflow_id": "wf_release_gate", "revision_sha256": REVISION_DIGEST},
        "state": "running",
        "reconciliation_required": False,
        "approvals": [],
        "outputs": {},
    }
    base.update(over)
    return base


def checkpoint_envelope(**over):
    """The synthetic receipt a checkpoint's evidence carries.

    The production qualified receipt format is AUSENTE, so this envelope is the
    test's own: the nine preimage members the receipt establishes, plus the
    address it establishes them for. ``SyntheticVerifier`` decodes it and the
    library compares what it returns with the approved preimage.
    """
    base = dict(preimage(), kind="checkpoint", checkpoint_node_id=CHECKPOINT_NODE)
    base.update(over)
    return base


def checkpoint_evidence(**over):
    """Checkpoint evidence whose bytes are the synthetic qualified receipt."""
    return evidence("checkpoint", jcs_bytes(checkpoint_envelope(**over)))


def nonentry_envelope(node, attempt, activation=0, verdict="never_entered",
                      evidence_kind="executor", **over):
    """The synthetic authoritative statement about one attempt's entry."""
    base = {
        "kind": "nonentry",
        "run_id": RUN_ID,
        "revision_sha256": REVISION_DIGEST,
        "node_id": node,
        "activation": activation,
        "attempt_id": attempt,
        "verdict": verdict,
    }
    base.update(over)
    return evidence_kind, base


def nonentry_evidence(node, attempt, activation=0, verdict="never_entered",
                      evidence_kind="executor", **over):
    """Evidence carrying the synthetic non-entry verdict about one attempt."""
    kind, envelope = nonentry_envelope(node, attempt, activation, verdict, evidence_kind, **over)
    return evidence(kind, jcs_bytes(envelope))


class SyntheticVerifier(Verifier):
    """A stand-in for the service's qualified-evidence decoder.

    It reads the two envelopes above and answers only about the address the
    caller is asking about: evidence that names another run, revision, node,
    activation or attempt establishes nothing here, which is what makes the
    transplanted-evidence case refuse instead of reopen a key.
    """

    def checkpoint_preimage(self, evidence, binding):
        envelope = _envelope(evidence)
        if envelope is None or envelope.get("kind") != "checkpoint":
            return None
        for member in ("run_id", "revision_sha256", "checkpoint_node_id"):
            if envelope.get(member) != binding[member]:
                return None
        return {name: envelope[name] for name in PREIMAGE_FIELDS}

    def effect_witness(self, evidence, binding):
        envelope = _envelope(evidence)
        if envelope is None or envelope.get("kind") != "effectwitness":
            return None
        for member in ("run_id", "revision_sha256", "node_id", "step_key", "attempt_id",
                       "activation"):
            if envelope.get(member) != binding[member]:
                return None
        return {name: envelope[name] for name in EFFECT_WITNESS_FIELDS}

    def never_entered(self, evidence, binding):
        envelope = _envelope(evidence)
        if envelope is None or envelope.get("kind") != "nonentry":
            return None
        for member in ("run_id", "revision_sha256", "node_id", "activation", "attempt_id"):
            if envelope.get(member) != binding[member]:
                return None
        verdict = envelope.get("verdict")
        if verdict == "never_entered":
            return True
        if verdict == "entered":
            return False
        return None


def _envelope(item):
    if not isinstance(item, dict) or not isinstance(item.get("bytes_base64"), str):
        return None
    try:
        payload = base64.b64decode(item["bytes_base64"].encode("ascii"), validate=True)
        envelope = strict_json(payload, limit=4096)
    except (ValueError, binascii.Error):
        return None
    return envelope if isinstance(envelope, dict) else None


def bind(journal, approval_id=APPROVAL_ID, activation=0):
    """Record the approval preimage and the activation the service binds it to."""
    journal.append_preimage(preimage())
    return journal.append_binding(approval_id, effect_digest(), activation)


def authorize(journal, approval_id=APPROVAL_ID, activation=0):
    """Record the preimage, the bound activation and the two decisions Q3 needs."""
    bind(journal, approval_id, activation)
    journal.append_authorization(authorization("pending"))
    return journal.append_authorization(authorization("authorized", approval_id=approval_id))


def checkpoint_done(journal, node=CHECKPOINT_NODE, attempt=None, receipt_slot=SLOT_ID,
                    receipt_generation="7", **over):
    """Commit the checkpoint activation's qualified receipt for its reservation.

    A checkpoint activation that already completed its own qualified receipt is
    reused: the reservation is the one the graph binds, so a second commit for it
    would be a second activation of the same node, not a second verification.
    """
    key = step_key(RUN_ID, node, 0)
    done = [entry for entry in journal.commits_by_key.get(key, [])
            if entry["commit"]["receipt"]["status"] == "done"]
    if done:
        return {"record": done[-1], "appended": False}
    attempt = attempt or CHECKPOINT_ATTEMPT
    journal.append_claim(node, 0, attempt)
    register(journal, node)
    run(journal, node, attempt)
    # The qualified receipt the service decodes describes the same reservation the
    # activation records, so a case that moves one moves both.
    over.setdefault("slot_id", receipt_slot)
    over.setdefault("expected_binding_generation", receipt_generation)
    return journal.append_commit(commit(
        receipt=receipt_variant(node, attempt_id=attempt, status="done",
                                slot_id=receipt_slot, binding_generation=receipt_generation,
                                checkpoint_ref=CHECKPOINT_REF,
                                answer={"type": "checkpoint_ref", "value": CHECKPOINT_REF},
                                evidence=[checkpoint_evidence(**over)]),
        control_edges=[{"from": "snap.done", "to": "edit.start"}]))


def consume(journal, attempt, node="edit", activation=0, approval_id=APPROVAL_ID):
    """Consume the authorized token and win the approved edit's claim."""
    return journal.append_consumption(approval_id, node, activation, attempt)


def authorized_edit(journal, attempt, **over):
    """The full Q3 order: preimage, decision, verified checkpoint, consumption."""
    authorize(journal)
    checkpoint_done(journal, **over)
    return consume(journal, attempt)
