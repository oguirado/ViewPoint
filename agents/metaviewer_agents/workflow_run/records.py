"""The contract's records and the guards that are decidable on one record.

Every check returns ``[(code, detail)]`` so a caller can report all defects of a
record rather than the first, and each code names the member the defect belongs
to. The thirteen record-local guards (Q2), the per-node identity and delivery
table (Q14) and the single-use token transitions (Q3) are enforced here; the
service-side correlation the pack assigns to the service - durable dispatch
history, branch eligibility, matching an acknowledgement against the insertion,
and the qualified-evidence reads the pack leaves ABSENT (do not invent) - is
enforced by
``journal``, ``reconcile`` and ``verifier``.

Two guards are about the *choice* a completion records: a ``done`` receipt
commits exactly the control edges of the port it selected, and no receipt that
has selected nothing commits any. Without them a fold could walk a path the run
never declared, which is how a `done` trigger with no edges used to project a
finished run.
"""

from __future__ import annotations

import base64
import binascii

from .canonical import (
    CanonicalError,
    effect_sha256,
    is_digest,
    is_generation,
    is_id,
    sha256_hex,
)
from .errors import Refusal
from .revision import EXCLUSIVE_OUTCOMES, node_kind, node_ports, split_port
from .verifier import EFFECT_WITNESS_FIELDS

__all__ = [
    "ANSWER_TYPES",
    "APPROVAL_STATES",
    "ACKNOWLEDGEMENT_FIELDS",
    "CONSUMPTION",
    "DELIVERY_ADVANCE",
    "DELIVERY_VALUES",
    "DETERMINATION_FIELDS",
    "ENTERED",
    "ENTRY_EVIDENCE",
    "EVIDENCE_KINDS",
    "EXECUTOR_EVIDENCE",
    "NEVER_ENTERED",
    "NONENTRY_EVIDENCE",
    "Q14_TABLE",
    "RECEIPT_FIELDS",
    "RECEIPT_STATUSES",
    "RUN_STATES",
    "TERMINAL_RUN_STATES",
    "check_acknowledgement",
    "check_answer",
    "check_authorization",
    "check_commit",
    "check_destination",
    "check_determination",
    "check_evidence",
    "check_preimage",
    "check_receipt",
    "check_run",
    "check_witness",
    "commit_successor_problems",
    "raise_first",
    "receipt_advance_problems",
    "run_advance_problems",
    "transition_problems",
]

RECEIPT_FIELDS = ("run_id", "revision_sha256", "node_id", "attempt_id", "step_key",
                  "agent_id", "profile_id", "grant_ref", "slot_id", "binding_generation",
                  "checkpoint_ref", "status", "answer", "delivery", "evidence")
RECEIPT_STATUSES = ("waiting", "running", "approval", "done", "failed", "skipped",
                    "stopped", "reconciliation_required")
DELIVERY_VALUES = ("none", "pending", "delivered", "withheld")
RUN_STATES = ("running", "approval", "stopping", "done", "failed", "stopped")
TERMINAL_RUN_STATES = frozenset(("done", "failed", "stopped"))
ANSWER_TYPES = ("text", "boolean", "slot_id", "checkpoint_ref")
EVIDENCE_KINDS = ("admission", "executor", "effect", "checkpoint", "rewind",
                  "release", "native_refusal", "approval")
APPROVAL_STATES = ("pending", "authorized", "denied", "withdrawn", "consumed")

COMMIT_FIELDS = ("version", "receipt", "control_edges", "deliveries")
CONTROL_EDGE_FIELDS = ("from", "to")
DATA_DELIVERY_FIELDS = ("source_port", "destination_port", "destination_step_key")
OUTPUT_DELIVERY_FIELDS = ("run_id", "output_node_id")
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")
AUTHORIZATION_FIELDS = ("run_id", "approval_id", "effect_sha256", "state",
                        "step_key", "attempt_id")
# The destination acknowledgement: the durable insertion of one committed
# destination, keyed by the producer `step_key` and the destination, which is what
# lets recovery finish a partial fan-out without inserting twice.
ACKNOWLEDGEMENT_FIELDS = ("producer_step_key", "producer_attempt_id", "destination",
                          "activation", "evidence")
# The persisted determination that one recorded attempt never entered the sender.
DETERMINATION_FIELDS = ("step_key", "node_id", "activation", "attempt_id", "evidence")
# Evidence kinds that can carry an authoritative statement about entry: the
# executor's admission record and the preserved native refusal.
NONENTRY_EVIDENCE = ("executor", "native_refusal")
# The preserved evidence kinds whose *mere retention* says an attempt reached the
# sender: the guest effect an edit applied and the checkpoint's qualified receipt
# are produced only by an attempt the sender ran.
ENTRY_EVIDENCE = ("checkpoint", "effect")
# The executor's record is retained either way - it is the admission record *and*
# the refusal record - so its kind establishes nothing about entry. This list is
# the mirror of `NONENTRY_EVIDENCE`: the same kind appears on both sides, which
# is why the bytes decide and the journal asks the service's decoder
# (`Journal._entry_verdict`) instead of reading the label.
EXECUTOR_EVIDENCE = ("executor",)
# The two qualified answers that decoder gives about one attempt, as the derived
# verdict one record carries. Both readers - the journal's `run_record` and the
# fold - compare this value rather than re-deriving it from labels, so they
# cannot disagree about whether an attempt was in the sender.
ENTERED = "entered"
NEVER_ENTERED = "never_entered"
# Evidence kind that witnesses a destination's durable insertion.
INSERTION_EVIDENCE = "admission"

# Q14: per-node identity, answer and delivery. `identity` is local (the
# activation dispatches nothing, so attempt_id stays null) or dispatched (the
# attempt is persisted before the effect and kept thereafter).
Q14_TABLE = {
    "trigger": {"identity": "local", "answer": None, "delivery": {"none"}},
    "condition": {"identity": "local", "answer": None, "delivery": {"none"}},
    "output": {"identity": "local", "answer": "accepts",
               "delivery": {"none", "pending", "delivered", "withheld"}},
    "slot-open": {"identity": "dispatched", "answer": "slot_id",
                  "delivery": {"none", "pending", "delivered", "withheld"}},
    "agent": {"identity": "dispatched", "answer": "text",
              "delivery": {"none", "pending", "delivered", "withheld"}},
    "script": {"identity": "dispatched", "answer": "boolean",
               "delivery": {"none", "pending", "delivered", "withheld"}},
    "computer-use:observe": {"identity": "dispatched", "answer": "text",
                             "delivery": {"none", "pending", "delivered", "withheld"}},
    "approval": {"identity": "local", "answer": None, "delivery": {"none"}},
    "checkpoint": {"identity": "dispatched", "answer": "checkpoint_ref",
                   "delivery": {"none", "pending", "delivered", "withheld"}},
    "computer-use:verified_edit": {"identity": "dispatched", "answer": "text",
                                   "delivery": {"none", "pending", "delivered", "withheld"}},
}

# Q2: the two transition tables. A terminal status has an empty row.
RUN_TRANSITIONS = {
    None: {"running"},
    "running": {"approval", "done", "failed", "stopping"},
    "approval": {"running", "failed", "stopping"},
    "stopping": {"stopped"},
    "done": set(),
    "failed": set(),
    "stopped": set(),
}
RECEIPT_TRANSITIONS = {
    None: {"waiting"},
    "waiting": {"running", "approval", "skipped", "failed", "stopped"},
    "approval": {"done", "stopped", "failed"},
    "running": {"done", "failed", "stopped", "reconciliation_required"},
    "reconciliation_required": {"done", "failed", "stopped"},
    "done": set(),
    "failed": set(),
    "skipped": set(),
    "stopped": set(),
}

# Q2: an answer delivery may still advance on a done receipt, and only forward.
DELIVERY_ADVANCE = {
    "none": {"pending", "delivered", "withheld"},
    "pending": {"delivered", "withheld"},
    "delivered": set(),
    "withheld": set(),
}

# Q3: the single-use token. `pending -> authorized|denied`, stop withdraws,
# `authorized -> consumed` together with the edit dispatch claim.
CONSUMPTION = {
    "pending": {"approve": "authorized", "deny": "denied", "stop": "withdrawn"},
    "authorized": {"consume": "consumed", "stop": "withdrawn"},
    "denied": {},
    "withdrawn": {},
    "consumed": {},
}

EFFECT_REFERENCES = ("slot_id", "grant_ref", "checkpoint_ref")
RECEIPT_IDENTITY = ("run_id", "revision_sha256", "node_id", "step_key", "agent_id", "profile_id")
RECEIPT_CLAIM = ("attempt_id", "grant_ref", "slot_id", "binding_generation", "checkpoint_ref")
POST_DISPATCH_STATUSES = frozenset(("running", "done", "failed", "stopped",
                                    "reconciliation_required"))
# Statuses a dispatched activation reaches only after its durable claim: a
# `done` or `running` receipt of a dispatched node without an attempt would be a
# completion or a run that never entered the sender.
POST_DISPATCH_REQUIRED = frozenset(("running", "done", "reconciliation_required"))


def raise_first(problems):
    """Refuse with the first defect of a record.

    A record that breaks one of the contract's own guards is not acceptable
    input, so it is refused as a forbidden request (``FORBIDDEN``) rather than
    reported as a runtime outcome of the operation.
    """
    if not problems:
        return
    code, detail = problems[0]
    raise Refusal("FORBIDDEN", "%s: %s" % (code, detail))


def _closed(problems, where, record, required, optional=()):
    if not isinstance(record, dict):
        problems.append((where, "%s is an object" % where))
        return False
    members = set(record)
    missing = sorted(set(required) - members)
    extra = sorted(members - set(required) - set(optional))
    if missing:
        problems.append((where, "%s is missing %s" % (where, ", ".join(missing))))
    if extra:
        problems.append((where, "%s carries unexpected %s" % (where, ", ".join(extra))))
    return not missing and not extra


def check_answer(answer):
    """``$defs.Answer``: exactly one of text, boolean, slot_id, checkpoint_ref."""
    problems = []
    if not _closed(problems, "answer", answer, ("type", "value")):
        return problems
    kind = answer["type"]
    value = answer["value"]
    if kind not in ANSWER_TYPES:
        problems.append(("answer.type", "answer.type %r is not an answer type" % (kind,)))
    elif kind == "text":
        if not isinstance(value, str):
            problems.append(("answer.value", "a text answer carries a string"))
    elif kind == "boolean":
        if type(value) is not bool:
            problems.append(("answer.value", "a boolean answer carries a boolean"))
    elif not is_id(value):
        problems.append(("answer.value", "a %s answer carries an Id" % kind))
    return problems


def check_evidence(evidence):
    """``$defs.Evidence``: decode the bytes and check them against the digest.

    A base64 value that does not decode, or bytes whose digest is not the
    recorded one, do not establish the fact the evidence claims.
    """
    problems = []
    if not _closed(problems, "evidence", evidence, ("kind", "sha256", "bytes_base64")):
        return problems
    if evidence["kind"] not in EVIDENCE_KINDS:
        problems.append(("evidence.kind", "evidence.kind %r is not an evidence kind" % (evidence["kind"],)))
    if not is_digest(evidence["sha256"]):
        problems.append(("evidence.sha256", "evidence.sha256 is not a Digest"))
    encoded = evidence["bytes_base64"]
    if not isinstance(encoded, str) or not encoded:
        problems.append(("evidence.bytes_base64", "evidence.bytes_base64 is a non-empty string"))
        return problems
    try:
        payload = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError):
        problems.append(("evidence.bytes_base64", "evidence.bytes_base64 is not strict base64"))
        return problems
    if is_digest(evidence["sha256"]):
        if sha256_hex(payload) != evidence["sha256"]:
            problems.append(("evidence.sha256",
                             "the preserved bytes hash to another digest than the recorded one"))
    return problems


def check_receipt(receipt, graph=None, run=None):
    """The ten receipt guards of Q2 plus the Q14 row of the node it names."""
    problems = []
    if not _closed(problems, "receipt", receipt, RECEIPT_FIELDS):
        return problems
    for member in ("run_id", "node_id", "agent_id", "profile_id"):
        if not is_id(receipt[member]):
            problems.append(("receipt." + member, "receipt.%s is not an Id" % member))
    if not is_digest(receipt["revision_sha256"]):
        problems.append(("receipt.revision_sha256", "receipt.revision_sha256 is not a Digest"))
    if not is_digest(receipt["step_key"]):
        problems.append(("receipt.step_key", "receipt.step_key is not a Digest"))
    if receipt["attempt_id"] is not None and not is_id(receipt["attempt_id"]):
        problems.append(("receipt.attempt_id", "receipt.attempt_id is an Id or null"))
    for member in ("grant_ref", "slot_id", "checkpoint_ref"):
        if receipt[member] is not None and not is_id(receipt[member]):
            problems.append(("receipt." + member, "receipt.%s is an Id or null" % member))
    if receipt["binding_generation"] is not None and not is_generation(receipt["binding_generation"]):
        problems.append(("receipt.binding_generation",
                         "receipt.binding_generation is a Generation or null"))
    if receipt["status"] not in RECEIPT_STATUSES:
        problems.append(("receipt.status", "receipt.status %r is not a receipt status" % (receipt["status"],)))
    if receipt["delivery"] not in DELIVERY_VALUES:
        problems.append(("receipt.delivery", "receipt.delivery %r is not a delivery value" % (receipt["delivery"],)))
    if receipt["answer"] is not None:
        problems.extend(("receipt." + code, detail) for code, detail in check_answer(receipt["answer"]))
    if not isinstance(receipt["evidence"], list):
        problems.append(("receipt.evidence", "receipt.evidence is an array"))
    else:
        for index, item in enumerate(receipt["evidence"]):
            problems.extend(("receipt.evidence.%d" % index, detail)
                            for _, detail in check_evidence(item))
    if problems:
        return problems

    status, delivery = receipt["status"], receipt["delivery"]
    attempt = receipt["attempt_id"]
    # Guard 1.
    if status == "reconciliation_required" and delivery != "withheld":
        problems.append(("delivery",
                         "a reconciliation_required receipt withholds its delivery"))
    # Guard 2: a dispatched status on a receipt that carries an effect reference
    # names the attempt that entered the sender.
    carries = [member for member in EFFECT_REFERENCES if receipt[member] is not None]
    if status in ("running", "done", "reconciliation_required", "failed", "stopped") and carries:
        if attempt is None:
            problems.append(("attempt_id",
                             "a %s receipt that carries %s names its attempt"
                             % (status, ", ".join(carries))))
    # Guard 3.
    if status == "reconciliation_required" and attempt is None:
        problems.append(("attempt_id", "a reconciliation_required receipt names the attempt it reconciles"))
    # Guards 4, 5.
    if delivery in ("pending", "delivered") and status != "done":
        problems.append(("status", "a %s delivery belongs to a done receipt, not to %s" % (delivery, status)))
    if delivery in ("pending", "delivered") and receipt["answer"] is None:
        problems.append(("answer", "a %s delivery carries the answer it delivers" % delivery))
    # Guards 6, 7.
    if receipt["slot_id"] is not None and receipt["binding_generation"] is None:
        problems.append(("binding_generation", "a receipt that names a slot pins its binding generation"))
    if receipt["binding_generation"] is not None and receipt["slot_id"] is None:
        problems.append(("slot_id", "a pinned binding generation belongs to a slot"))
    # Guards 8, 9, 10.
    if delivery == "withheld" and status not in ("done", "stopped", "reconciliation_required"):
        problems.append(("delivery", "only done, stopped and reconciliation_required withhold"))
    if delivery == "withheld" and attempt is None and not _local_output(receipt, graph):
        # Q14 lets the one activation that dispatches nothing - an output - report
        # its publication as withheld, because a stop fences the publication and
        # not an attempt it never had. Every other withholding names the attempt
        # whose work is being held.
        problems.append(("attempt_id",
                         "only a dispatched activation withholds, or a local output whose "
                         "publication is fenced"))
    if status == "stopped" and delivery == "withheld" and receipt["answer"] is None:
        problems.append(("answer", "a stop withholds a verified answer and nothing else"))

    if graph is not None:
        problems.extend(_receipt_row_problems(receipt, graph))
    if run is not None:
        if receipt["run_id"] != run["run_id"]:
            problems.append(("receipt.run_id", "the receipt names %s, the run is %s"
                             % (receipt["run_id"], run["run_id"])))
        if receipt["revision_sha256"] != run["revision"]["revision_sha256"]:
            problems.append(("receipt.revision_sha256", "the receipt pins another revision than the run"))
    return problems


def _local_output(receipt, graph):
    """Whether the receipt is the activation of an output, which dispatches nothing."""
    if not isinstance(graph, dict):
        return False
    node = {item.get("id"): item for item in graph.get("nodes") or []}.get(receipt["node_id"])
    return node is not None and node_kind(node) == "output"


def _receipt_row_problems(receipt, graph):
    """The Q14 row of the node the receipt names, applied at the journal boundary.

    The row decides the identity (``local`` never carries an attempt, a
    dispatched operation carries the original one from its dispatch on), the
    answer each status may carry, and the delivery each status may report. The
    table is exhaustive together with the Q2 status table, so the rule is applied
    to every status rather than only to the terminal ones.
    """
    problems = []
    nodes = {node.get("id"): node for node in graph["nodes"]}
    node = nodes.get(receipt["node_id"])
    if node is None:
        return [("receipt.node_id", "%r is not a node of the pinned graph" % (receipt["node_id"],))]
    kind = node_kind(node)
    row = Q14_TABLE.get(kind)
    if row is None:
        return problems
    status = receipt["status"]
    answer = receipt["answer"]
    delivery = receipt["delivery"]
    attempt = receipt["attempt_id"]
    witnessed = [item for item in receipt["evidence"] if isinstance(item, dict)]

    # Only the approval activation opens a decision, so only it may enter the
    # status the decision is waited under.
    if status == "approval" and kind != "approval":
        problems.append(("receipt.status", "only an approval activation enters status approval: "
                                           "%s does not" % kind))

    # Identity: local means null for the whole life of the activation; a
    # dispatched operation names its original attempt from the dispatch on.
    if row["identity"] == "local":
        if attempt is not None:
            problems.append(("receipt.attempt_id", "a %s activation dispatches nothing" % kind))
        if status == "reconciliation_required":
            problems.append(("receipt.status", "only a dispatched operation reconciles: %s is local" % kind))
        if delivery == "withheld" and kind != "output":
            problems.append(("receipt.delivery", "only a dispatched operation withholds: %s is local" % kind))
    elif status in POST_DISPATCH_REQUIRED:
        if attempt is None:
            problems.append(("receipt.attempt_id",
                             "a %s receipt in %s names the attempt that entered the sender"
                             % (kind, status)))

    if status == "done":
        wanted = row["answer"]
        if wanted is None:
            if answer is not None:
                problems.append(("receipt.answer", "a done %s activation publishes no answer" % kind))
            if delivery != "none":
                problems.append(("receipt.delivery", "a done %s activation publishes nothing" % kind))
        else:
            expects = _expected_answer_type(node, wanted)
            if answer is None:
                problems.append(("receipt.answer", "a done %s activation carries its %s answer"
                                 % (kind, expects)))
            elif answer["type"] != expects:
                problems.append(("receipt.answer", "%s publishes %s, this answer is %s"
                                 % (kind, expects, answer["type"])))
            if delivery not in _done_delivery(row, kind):
                problems.append(("receipt.delivery", "a done %s activation reports %s"
                                 % (kind, sorted(_done_delivery(row, kind)))))
        if kind == "checkpoint":
            if receipt["checkpoint_ref"] is None:
                problems.append(("receipt.checkpoint_ref",
                                 "a done checkpoint carries the checkpoint it verified"))
            elif answer is not None and answer.get("value") != receipt["checkpoint_ref"]:
                # The typed answer is the checkpoint the receipt verified: an
                # answer naming another checkpoint would bind the edit to a
                # reservation this activation never held.
                problems.append(("receipt.answer",
                                 "a done checkpoint answers with the checkpoint_ref it verified"))
            if not any(item.get("kind") == "checkpoint" for item in witnessed):
                problems.append(("receipt.evidence",
                                 "a done checkpoint carries its verified receipt as evidence"))
        if kind == "computer-use:verified_edit":
            if receipt["checkpoint_ref"] is None:
                problems.append(("receipt.checkpoint_ref",
                                 "a done verified edit names the checkpoint it consumed"))
            if not any(item.get("kind") == "effect" for item in witnessed):
                problems.append(("receipt.evidence",
                                 "a done verified edit carries its effect witness"))
        if kind == "script" and not any(item.get("kind") == "executor" for item in witnessed):
            # Q14 publishes a witnessed Boolean: the answer is the retained
            # executor's verdict on the pinned asset, so a completion that keeps no
            # executor record is an answer the run cannot show it earned.
            problems.append(("receipt.evidence",
                             "a done script carries the retained executor witness of its run"))
        if kind == "slot-open" and answer is not None and receipt["slot_id"] is not None:
            if answer.get("value") != receipt["slot_id"]:
                problems.append(("receipt.answer", "a slot-open answer names the slot it borrowed"))
    elif status in ("waiting", "running", "approval", "failed", "skipped"):
        if answer is not None:
            problems.append(("receipt.answer", "a %s receipt carries no answer" % status))
        if delivery != "none":
            problems.append(("receipt.delivery", "a %s receipt owes no answer delivery" % status))
    elif status == "stopped":
        if delivery == "withheld":
            if answer is None or row["answer"] is None:
                problems.append(("receipt.answer", "a stop withholds a verified answer and nothing else"))
            elif answer["type"] != _expected_answer_type(node, row["answer"]):
                problems.append(("receipt.answer", "%s publishes %s, this stop withholds %s"
                                 % (kind, _expected_answer_type(node, row["answer"]), answer["type"])))
            elif kind == "computer-use:verified_edit" \
                    and not any(item.get("kind") == "effect" for item in witnessed):
                # Q14 keeps the witness beside the suppressed answer: a stop can
                # fence a verified effect, but it cannot stand in for one.
                problems.append(("receipt.evidence",
                                 "a stopped verified edit that withholds a verified answer carries "
                                 "the effect witness that verified it"))
        elif answer is not None:
            problems.append(("receipt.answer", "a stopped receipt that withholds nothing carries no answer"))
        if delivery not in ("none", "withheld"):
            problems.append(("receipt.delivery", "a stopped receipt delivers nothing"))
    elif status == "reconciliation_required":
        if answer is not None:
            problems.append(("receipt.answer", "an inconclusive attempt has no verified answer yet"))
    return problems


def _done_delivery(row, kind):
    """The delivery values a ``done`` receipt of this node kind may report.

    Every done row may report ``none`` (no eligible destination) except an
    output, whose done means its publication to ``Run.outputs``: that value is
    pending, acknowledged, or withheld by a stop, never absent.
    """
    allowed = set(row["delivery"])
    if kind == "output":
        allowed.discard("none")
    return allowed


def _expected_answer_type(node, wanted):
    if wanted == "accepts":
        return node.get("accepts")
    return wanted


def check_run(run):
    """``$defs.Run``: six members, and guard 11 over the terminal states."""
    problems = []
    if not _closed(problems, "run", run, ("run_id", "revision", "state",
                                          "reconciliation_required", "approvals", "outputs")):
        return problems
    if not is_id(run["run_id"]):
        problems.append(("run.run_id", "run.run_id is not an Id"))
    if _closed(problems, "run.revision", run["revision"], ("workflow_id", "revision_sha256")):
        if not is_id(run["revision"]["workflow_id"]):
            problems.append(("run.revision", "run.revision.workflow_id is not an Id"))
        if not is_digest(run["revision"]["revision_sha256"]):
            problems.append(("run.revision", "run.revision.revision_sha256 is not a Digest"))
    if run["state"] not in RUN_STATES:
        problems.append(("run.state", "run.state %r is not a run state" % (run["state"],)))
    if type(run["reconciliation_required"]) is not bool:
        problems.append(("run.reconciliation_required", "the flag is a boolean"))
    if not isinstance(run["approvals"], list):
        problems.append(("run.approvals", "run.approvals is an array"))
    else:
        for index, approval in enumerate(run["approvals"]):
            where = "run.approvals.%d" % index
            if _closed(problems, where, approval, ("approval_id", "step_id", "effect_sha256")):
                for member in ("approval_id", "step_id"):
                    if not is_id(approval[member]):
                        problems.append((where, "%s.%s is not an Id" % (where, member)))
                if not is_digest(approval["effect_sha256"]):
                    problems.append((where, "%s.effect_sha256 is not a Digest" % where))
    if not isinstance(run["outputs"], dict):
        problems.append(("run.outputs", "run.outputs is an object keyed by node ID"))
    else:
        for node_id, answer in run["outputs"].items():
            if not is_id(node_id):
                problems.append(("run.outputs", "an output is keyed by an Id, not %r" % (node_id,)))
            problems.extend(("run.outputs." + code, detail) for code, detail in check_answer(answer))
    # Guard 11: every terminal run state has finished reconciling.
    if run["state"] in TERMINAL_RUN_STATES and run["reconciliation_required"] is not False:
        problems.append(("reconciliation_required",
                         "%s is terminal, so no attempt may still be unresolved" % run["state"]))
    return problems


def check_preimage(preimage):
    """``$defs.ApprovalPreimage``: closed, typed, and digestible."""
    problems = []
    if not _closed(problems, "preimage", preimage, PREIMAGE_FIELDS):
        return problems
    for member in ("approval_node_id", "checkpoint_ref", "edit_node_id", "fixture_ref", "run_id", "slot_id"):
        if not is_id(preimage[member]):
            problems.append(("preimage." + member, "preimage.%s is not an Id" % member))
    for member in ("revision_sha256", "text_sha256"):
        if not is_digest(preimage[member]):
            problems.append(("preimage." + member, "preimage.%s is not a Digest" % member))
    if not is_generation(preimage["expected_binding_generation"]):
        problems.append(("preimage.expected_binding_generation",
                         "preimage.expected_binding_generation is a Generation"))
    if problems:
        return problems
    try:
        effect_sha256(preimage)
    except CanonicalError as exc:
        problems.append(("preimage", "the preimage has no canonical digest: %s" % exc))
    return problems


def check_witness(statement):
    """The statement a decoded guest-effect witness has to publish.

    Q14 admits a ``done`` verified edit "after verified guest effect" and Q13
    leaves the witness payload's format ABSENT, so this library parses no payload
    and invents none. It fixes what the service's decoder must *answer* and checks
    that answer: the effect the operator approved, the text that effect applied,
    and the dispatch facts - attempt, reservation, slot and generation - that make
    the witness this activation's. A witness that answers anything else is a
    completion of another effect than the run was permitted to apply.
    """
    problems = []
    if not _closed(problems, "witness", statement, EFFECT_WITNESS_FIELDS):
        return problems
    for member in ("attempt_id", "checkpoint_ref", "slot_id"):
        if not is_id(statement[member]):
            problems.append(("witness." + member, "witness.%s is not an Id" % member))
    for member in ("effect_sha256", "text_sha256"):
        if not is_digest(statement[member]):
            problems.append(("witness." + member, "witness.%s is not a Digest" % member))
    if not is_generation(statement["binding_generation"]):
        problems.append(("witness.binding_generation",
                         "witness.binding_generation is a Generation"))
    return problems


def check_authorization(authorization):
    """``$defs.ApprovalAuthorization``: five states, both dispatch members or neither."""
    problems = []
    if not _closed(problems, "authorization", authorization, AUTHORIZATION_FIELDS):
        return problems
    if not is_id(authorization["run_id"]):
        problems.append(("authorization.run_id", "authorization.run_id is not an Id"))
    if not is_id(authorization["approval_id"]):
        problems.append(("authorization.approval_id", "authorization.approval_id is not an Id"))
    if not is_digest(authorization["effect_sha256"]):
        problems.append(("authorization.effect_sha256", "authorization.effect_sha256 is not a Digest"))
    state = authorization["state"]
    if state not in APPROVAL_STATES:
        problems.append(("authorization.state", "authorization.state %r is not a token state" % (state,)))
    step = authorization["step_key"]
    attempt = authorization["attempt_id"]
    if state == "consumed":
        if step is None or attempt is None:
            problems.append(("authorization.step_key",
                             "a consumed authorization carries the claim it won"))
        elif not is_digest(step) or not is_id(attempt):
            problems.append(("authorization.step_key",
                             "a consumed authorization carries a Digest step_key and an Id attempt_id"))
    else:
        if step is not None or attempt is not None:
            problems.append(("authorization.step_key",
                             "a %s authorization holds no dispatch claim" % state))
    return problems


def check_commit(commit, graph, run=None):
    """Guards 12 and 13 plus the journal's own rules for one commit.

    The commit is one activation's: its control edges must be incident to that
    activation, be edges of the pinned graph and leave a control port; a data
    destination must be sourced by it, be a pinned edge, carry the type the
    destination wants and be recorded once; a publication may come only from the
    output activation that publishes it, in this run.
    """
    problems = []
    if not _closed(problems, "commit", commit, COMMIT_FIELDS):
        return problems
    if commit["version"] != "v1":
        problems.append(("version", "commit.version is the string v1"))
    receipt = commit["receipt"]
    if not isinstance(receipt, dict):
        problems.append(("receipt", "commit.receipt is a Receipt"))
        return problems
    nodes = {node.get("id"): node for node in graph["nodes"]}
    edges = {(edge["from"], edge["to"]) for edge in graph["edges"]}
    # The two members below are what a commit *hands on*, so an answer the run has
    # not verified is refused before its members are read: Q2 guard 14
    # (`unresolved-successor`) and Q14's `unwitnessed-successor` name the same
    # consequence for an unresolved attempt and for an edit whose effect evidence is
    # absent. The row is checked after, because the row names the missing member.
    problems.extend(_successor_problems(receipt, nodes, receipt.get("node_id"), commit))
    problems.extend(check_receipt(receipt, graph=graph, run=run))
    if problems:
        return problems

    activation = receipt["node_id"]

    if not isinstance(commit["control_edges"], list):
        problems.append(("control_edges", "commit.control_edges is an array"))
        return problems
    for index, edge in enumerate(commit["control_edges"]):
        where = "control_edges.%d" % index
        if not _closed(problems, where, edge, CONTROL_EDGE_FIELDS):
            continue
        # The two members are read as port addresses only once they are strings:
        # a JSON array in `from` is a malformed record, not a node identifier.
        if any(not isinstance(edge[end], str) or "." not in edge[end]
               for end in CONTROL_EDGE_FIELDS):
            problems.append((where, "%s is a pair of port addresses" % where))
            continue
        source_id, source_port = split_port(edge["from"])
        if source_id not in nodes:
            problems.append((where, "%s names no node" % edge["from"]))
        elif source_id != activation:
            # Q2: a completion chooses with its *own* outcome. An edge that merely
            # arrives at the committed activation is the choice of the node that
            # selected it; committing it here would read as a second selection and
            # let the fold walk a path nothing chose.
            problems.append((where, "%s -> %s is sourced by %s, not by the committed "
                                    "activation %s" % (edge["from"], edge["to"], source_id,
                                                       activation)))
        elif (edge["from"], edge["to"]) not in edges:
            problems.append((where, "%s -> %s is not an edge of the pinned graph"
                             % (edge["from"], edge["to"])))
        elif node_ports(nodes[source_id])[1].get(source_port) != "control":
            problems.append((where, "%s is not a control port" % edge["from"]))
    if commit["control_edges"] and receipt["status"] != "done":
        # A choice is made when the activation completes, so only a `done`
        # receipt commits one. A registration, an in-flight observation, a
        # failure, a stop, an untaken branch and an inconclusive attempt have all
        # selected nothing, and recording an edge there would let a fold read a
        # path the run never chose.
        problems.append(("control-edges", "a %s receipt has selected nothing, so it commits no "
                                          "control edge" % receipt["status"]))
    problems.extend(_selection_problems(commit, graph, nodes, activation))

    deliveries = commit["deliveries"]
    if not isinstance(deliveries, list):
        problems.append(("deliveries", "commit.deliveries is an array"))
        return problems
    # Guard 12.
    if receipt["delivery"] in ("none", "delivered") and deliveries:
        problems.append(("deliveries",
                         "a %s receipt leaves no outstanding destination" % receipt["delivery"]))
    # Guard 13.
    if receipt["delivery"] == "pending" and not deliveries:
        problems.append(("deliveries", "a pending receipt records the destination it awaits"))

    seen = []
    for index, delivery in enumerate(deliveries):
        where = "deliveries.%d" % index
        problems.extend(check_destination(delivery, where, nodes, edges, activation,
                                          receipt["run_id"]))
        # Both delivery forms are destinations of this commit: a data
        # destination is keyed by its two ports and its step key, a
        # publication by the run and the output node. Either repeated is one
        # destination recorded twice, which recovery would finish twice. The
        # identity is built only from a shape whose members are strings, so a JSON
        # array in `destination_step_key` is reported by the shape check instead of
        # being used as a set member.
        identity = _delivery_identity(delivery)
        if identity is not None:
            seen.append(identity)
    repeated = sorted({item for item in seen if seen.count(item) > 1})
    if repeated:
        problems.append(("deliveries", "one destination is recorded more than once, so recovery "
                                       "would finish it twice"))

    if run is not None and receipt["status"] == "reconciliation_required" \
            and run.get("reconciliation_required") is not True:
        problems.append(("receipt.status", "an unresolved attempt sets Run.reconciliation_required"))
    return problems


def _successor_problems(receipt, nodes, activation, commit):
    """Q2 guard 14 and Q14's unwitnessed successor, on the same two members.

    Both say the same thing about a completion: nothing is handed on from an
    answer the run has not verified. An unresolved attempt has no verified
    answer, and a verified edit whose completion keeps no effect evidence has no
    qualified effect either, so neither commits a successor nor a destination -
    its record belongs in ``reconciliation_required/withheld`` until evidence
    resolves it.
    """
    if not isinstance(commit.get("control_edges"), list) \
            or not isinstance(commit.get("deliveries"), list):
        return []
    if not commit["control_edges"] and not commit["deliveries"]:
        return []
    if receipt.get("status") == "reconciliation_required":
        return [("unresolved-successor",
                 "an unresolved attempt commits neither a control edge nor a data destination")]
    node = nodes.get(activation) if isinstance(activation, str) else None
    evidence_items = receipt.get("evidence")
    witnessed = isinstance(evidence_items, list) and any(
        isinstance(item, dict) and item.get("kind") == "effect" for item in evidence_items)
    if node is not None and node_kind(node) == "computer-use:verified_edit" and not witnessed:
        return [("unwitnessed-successor",
                 "a verified edit with no retained effect evidence commits neither a control "
                 "edge nor a data destination")]
    return []


def _selection_problems(commit, graph, nodes, activation):
    """The outcome a ``done`` receipt selected, read from the edges it committed.

    A completion is what selects the next activation, so the edges it commits are
    exactly the edges of the outcome it selected - all of them, and no others -
    and they are sourced by the completing activation itself.

    Reading the selection *from* those edges is also what makes an outcome with no
    successor expressible. An approval whose ``denied`` port is wired to nothing
    completes with no edge at all, and it is the only outcome of that approval
    whose edge set is empty, so the denial is decided rather than guessed; an
    approval that wired neither outcome commits nothing either but selects neither,
    which is why that one is refused.
    """
    receipt = commit["receipt"]
    if receipt["status"] != "done" or activation not in nodes:
        return []
    node = nodes[activation]
    kind = node_kind(node)
    outputs = node_ports(node)[1]
    control_ports = sorted(port for port, wanted in outputs.items() if wanted == "control")
    # Only a well-formed pair is read here: a JSON array in `from` is reported by
    # the shape check in `check_commit` and is not a set member.
    present = {(edge["from"], edge["to"]) for edge in commit["control_edges"]
               if isinstance(edge, dict)
               and all(isinstance(edge.get(end), str) for end in CONTROL_EDGE_FIELDS)}

    def outcome(port):
        return {(edge["from"], edge["to"]) for edge in graph["edges"]
                if edge["from"] == "%s.%s" % (activation, port)}

    problems = []
    chosen = sorted({split_port(edge["from"])[1] for edge in commit["control_edges"]
                     if isinstance(edge, dict) and isinstance(edge.get("from"), str)})
    stray = [port for port in chosen if port not in control_ports]
    if stray:
        # An output publishes no control port at all, so any edge it commits is
        # one of these.
        return [("control-edges", "%s.%s is not a control outcome this completion owns"
                 % (activation, stray[0]))]
    exclusive = EXCLUSIVE_OUTCOMES.get(kind)
    if exclusive:
        selected = sorted(port for port in exclusive if outcome(port) == present)
        if len(selected) != 1:
            problems.append(("control-edges",
                             "a done %s selects exactly one of %s by the edges of that outcome, "
                             "and %d of them fit" % (kind, sorted(exclusive), len(selected))))
        return problems
    for port in control_ports:
        missing = sorted(outcome(port) - present)
        if missing:
            problems.append(("control-edges",
                             "%s.%s is selected, so %s must be committed with it"
                             % (activation, port,
                                ", ".join("%s -> %s" % pair for pair in missing))))
    return problems


def _delivery_identity(delivery):
    """One destination's identity, or ``None`` when it is not a destination shape."""
    if not isinstance(delivery, dict):
        return None
    if set(delivery) not in (set(DATA_DELIVERY_FIELDS), set(OUTPUT_DELIVERY_FIELDS)):
        return None
    if any(not isinstance(value, str) for value in delivery.values()):
        return None
    return tuple(sorted(delivery.items()))


def check_destination(delivery, where, nodes, edges, activation, run_id):
    """One ``Commit.deliveries`` entry against the pinned graph and its producer.

    The entry is either a data destination ``(source port, destination port,
    destination step_key)`` of an edge this activation sources, or the
    publication ``(run_id, output node id)`` of the output activation itself.
    ``nodes`` and ``edges`` are the pinned graph's; ``activation`` is the
    committed receipt's node.
    """
    problems = []
    if not isinstance(delivery, dict):
        return [(where, "%s is an object" % where)]
    members = set(delivery)
    if members == set(OUTPUT_DELIVERY_FIELDS):
        published = delivery["output_node_id"]
        node = nodes.get(published) if isinstance(published, str) else None
        if node is None or node.get("kind") != "output":
            problems.append((where, "%r is not an output node" % (published,)))
        elif published != activation:
            problems.append((where, "the publication of Run.outputs[%s] belongs to that output "
                                    "activation, not to %s" % (published, activation)))
        elif delivery["run_id"] != run_id:
            problems.append((where, "the publication names %s while the receipt names %s"
                             % (delivery["run_id"], run_id)))
        return problems
    if members != set(DATA_DELIVERY_FIELDS):
        return [(where, "%s is neither a data destination nor a publication" % where)]
    if not is_digest(delivery["destination_step_key"]):
        problems.append((where, "destination_step_key is the destination's step key"))
    addresses = (delivery["source_port"], delivery["destination_port"])
    if any(not isinstance(address, str) or "." not in address for address in addresses):
        return problems + [(where, "%s is a pair of port addresses" % where)]
    source_id, source_port = split_port(delivery["source_port"])
    target_id, target_port = split_port(delivery["destination_port"])
    if source_id not in nodes or target_id not in nodes:
        problems.append((where, "%s -> %s names a node the graph does not carry"
                         % (delivery["source_port"], delivery["destination_port"])))
        return problems
    if source_id != activation:
        problems.append((where, "%s is sourced by %s, not by the committed activation %s"
                         % (delivery["source_port"], source_id, activation)))
    elif (delivery["source_port"], delivery["destination_port"]) not in edges:
        problems.append((where, "%s -> %s is not an edge of the pinned graph"
                         % (delivery["source_port"], delivery["destination_port"])))
    outputs = node_ports(nodes[source_id])[1]
    inputs = node_ports(nodes[target_id])[0]
    if source_port not in outputs:
        problems.append((where, "%s is not an output of %s" % (delivery["source_port"], source_id)))
    elif outputs[source_port] == "control":
        problems.append((where, "%s is a control port; control edges contribute zero "
                                "answer destinations" % delivery["source_port"]))
    if target_port not in inputs:
        problems.append((where, "%s is not an input of %s"
                         % (delivery["destination_port"], target_id)))
    elif source_port in outputs and outputs[source_port] != inputs[target_port]:
        problems.append((where, "%s carries %s, %s wants %s"
                         % (delivery["source_port"], outputs[source_port],
                            delivery["destination_port"], inputs[target_port])))
    return problems


def check_determination(payload):
    """The record that one recorded attempt never entered the sender.

    Only authoritative non-entry evidence can say so, and the record names the
    exact claim it speaks about: a determination is what reopens an effect key,
    so it may not be inferred from a missing acknowledgement or a failed reply.
    """
    problems = []
    if not _closed(problems, "determination", payload, DETERMINATION_FIELDS):
        return problems
    if not is_digest(payload["step_key"]):
        problems.append(("determination.step_key", "determination.step_key is a Digest"))
    if not is_id(payload["node_id"]):
        problems.append(("determination.node_id", "determination.node_id is an Id"))
    if type(payload["activation"]) is not int or payload["activation"] < 0:
        problems.append(("determination.activation", "determination.activation is an activation"))
    if not is_id(payload["attempt_id"]):
        problems.append(("determination.attempt_id", "determination.attempt_id is an Id"))
    evidence = payload["evidence"]
    problems.extend(("determination.evidence", detail) for _, detail in check_evidence(evidence))
    if isinstance(evidence, dict) and evidence.get("kind") not in NONENTRY_EVIDENCE:
        problems.append(("determination.evidence",
                         "only %s evidence establishes that the sender was never entered"
                         % (list(NONENTRY_EVIDENCE),)))
    return problems


def check_acknowledgement(payload):
    """One destination acknowledged with the insertion that recorded it.

    The acknowledgement carries the destination it settles and the preserved
    insertion evidence; the journal binds it to the producer's committed
    destination and to the destination activation's own step key.
    """
    problems = []
    if not _closed(problems, "acknowledgement", payload, ACKNOWLEDGEMENT_FIELDS):
        return problems
    if not is_digest(payload["producer_step_key"]):
        problems.append(("acknowledgement.producer_step_key",
                         "acknowledgement.producer_step_key is a Digest"))
    attempt = payload["producer_attempt_id"]
    if attempt is not None and not is_id(attempt):
        problems.append(("acknowledgement.producer_attempt_id",
                         "acknowledgement.producer_attempt_id is an Id or null"))
    if type(payload["activation"]) is not int or payload["activation"] < 0:
        problems.append(("acknowledgement.activation",
                         "acknowledgement.activation is an activation"))
    destination = payload["destination"]
    if not isinstance(destination, dict):
        problems.append(("acknowledgement.destination", "acknowledgement.destination is a Delivery"))
    elif set(destination) not in (set(DATA_DELIVERY_FIELDS), set(OUTPUT_DELIVERY_FIELDS)):
        problems.append(("acknowledgement.destination",
                         "acknowledgement.destination is one Delivery form and no other"))
    for member in ("source_port", "destination_port"):
        if isinstance(destination, dict) and member in destination \
                and not isinstance(destination[member], str):
            problems.append(("acknowledgement.destination", "a destination port is a Port"))
    if isinstance(destination, dict) and "destination_step_key" in destination \
            and not is_digest(destination["destination_step_key"]):
        problems.append(("acknowledgement.destination",
                         "a destination step key is a Digest"))
    evidence = payload["evidence"]
    problems.extend(("acknowledgement.evidence", detail) for _, detail in check_evidence(evidence))
    if isinstance(evidence, dict) and evidence.get("kind") != INSERTION_EVIDENCE:
        problems.append(("acknowledgement.evidence",
                         "an acknowledgement carries the %s evidence of the insertion"
                         % INSERTION_EVIDENCE))
    return problems


def commit_successor_problems(before, after, acknowledged):
    """Defects of one commit observation following another of the same attempt.

    The chosen control edges and the identities of the outstanding destinations
    are committed once. A destination leaves the commit only on a receipt that
    reports ``delivered``, and only once its insertion is acknowledged, which is
    what makes a partial fan-out replayable without inserting twice.
    """
    problems = []
    was_status = before["receipt"]["status"]
    was, now = before["receipt"]["delivery"], after["receipt"]["delivery"]
    if before["control_edges"] != after["control_edges"] \
            and was_status not in ("waiting", "running", "reconciliation_required"):
        # The choice is made when the activation completes; before that the
        # observations carry no choice yet. Once made, it never moves.
        problems.append(("control-edges-mutated",
                         "the chosen control edges of one attempt are committed once"))
    kept = [tuple(sorted(item.items())) for item in before["deliveries"]]
    whole = [tuple(sorted(item.items())) for item in after["deliveries"]]
    if kept == whole or was == "none":
        # Nothing was eligible at the earlier observation, so the first eligible
        # set is what the completion records.
        return problems
    if was_status == "reconciliation_required" and was == "withheld":
        # Inconclusive withholding is temporary: the resolution records the
        # destinations the verified answer may now be delivered to.
        return problems
    if now != "delivered" or was != "pending" or after["deliveries"]:
        problems.append(("deliveries-mutated",
                         "a destination leaves the commit only when the receipt reports it "
                         "delivered and its insertion is acknowledged"))
        return problems
    missing = [item for item in before["deliveries"]
               if tuple(sorted(item.items())) not in acknowledged]
    if missing:
        problems.append(("delivery-unacknowledged",
                         "%d destination(s) left the commit without an acknowledgement"
                         % len(missing)))
    return problems


def _state_of(kind, record):
    if record is None or isinstance(record, str):
        return record
    return record.get("state") if kind == "run" else record.get("status")


def transition_problems(kind, before, after):
    """Q2 defects of one state change, or [] when the contract allows it."""
    table = RUN_TRANSITIONS if kind == "run" else RECEIPT_TRANSITIONS
    was, now = _state_of(kind, before), _state_of(kind, after)
    if was == now:
        return []
    if was not in table:
        return [("unknown-state", "%r is not a %s state" % (was, kind))]
    if now not in table[was]:
        return [("state-transition", "%s may not become %s"
                 % (was if was is not None else "the empty state", now))]
    return []


def run_advance_problems(before, after):
    """Q2 defects of one run observation following another, or [] when allowed."""
    problems = list(transition_problems("run", before, after))
    if problems:
        return problems
    created = not isinstance(before, dict) or not before
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    for key in ("run_id", "revision"):
        if not created and before.get(key) != after.get(key):
            problems.append(("run-mutated", "a later observation changed %s" % key))
    if created:
        pinned = after.get("revision") or {}
        if not isinstance(pinned, dict) or not pinned.get("revision_sha256"):
            problems.append(("run-unpinned", "a run is created only after its revision is pinned"))
    if after.get("state") in TERMINAL_RUN_STATES and after.get("reconciliation_required") is not False:
        problems.append(("run-unreconciled", "%s is terminal, so nothing may still be unresolved"
                         % after.get("state")))
    return problems


def receipt_advance_problems(before, after):
    """Q2 defects of one receipt observation following another.

    Four changes are admitted: a status along the table, the single durable
    dispatch claim, an appended evidence item, and a delivery that advances.
    """
    problems = list(transition_problems("receipt", before, after))
    if problems:
        return problems
    created = not isinstance(before, dict) or not before
    was, now = _state_of("receipt", before), _state_of("receipt", after)
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    for key in RECEIPT_IDENTITY:
        if not created and before.get(key) != after.get(key):
            problems.append(("receipt-mutated", "a later observation changed %s" % key))
    claimed = after.get("attempt_id")
    if before.get("attempt_id") is not None and claimed != before.get("attempt_id"):
        problems.append(("attempt-replaced" if claimed is not None else "attempt-erased",
                         "the receipt named attempt %r and now names %r"
                         % (before.get("attempt_id"), claimed)))
    elif before.get("attempt_id") is None and claimed is not None:
        if was == now:
            problems.append(("claim-without-dispatch", "a read claims no attempt"))
        elif now not in POST_DISPATCH_STATUSES:
            problems.append(("claim-without-dispatch",
                             "a %s receipt has not dispatched and cannot own an attempt" % now))
    for key in RECEIPT_CLAIM[1:]:
        earlier = before.get(key)
        if earlier is not None and after.get(key) != earlier:
            problems.append(("reference-replaced", "the effect reference %s came from the dispatch "
                                                   "history and may not move" % key))
    kept = before.get("evidence") or []
    whole = after.get("evidence") or []
    if whole[:len(kept)] != kept:
        problems.append(("evidence-rewritten", "evidence is append-only"))
    if before.get("answer") is not None and after.get("answer") != before.get("answer"):
        problems.append(("answer-replaced", "the verified answer is part of what a terminal status froze"))
    moved = before.get("delivery")
    if not created and moved != after.get("delivery") \
            and not _delivery_advance(before, after):
        problems.append(("delivery-regression", "delivery %s may not become %s"
                         % (moved, after.get("delivery"))))
    return problems


def _delivery_advance(before, after):
    """Whether one receipt may report the later delivery.

    Delivery only moves forward. The one exception is the withholding a
    reconciliation imposes while an attempt is inconclusive: authoritative
    resolution turns the same attempt into ``done`` and its delivery resumes.
    Withholding under a stop fence is permanent, so a ``stopped`` receipt never
    resumes one.
    """
    moved, now = before.get("delivery"), after.get("delivery")
    if now in DELIVERY_ADVANCE.get(moved, set()):
        return True
    return (moved == "withheld" and before.get("status") == "reconciliation_required"
            and now in ("pending", "delivered"))
