"""Round-four probe: the acceptance rows the third review found unenforced.

This file is deliberately self-contained. It imports only names the library
published before round four and builds its own graph, receipts, preimage and
verifier, so the *same* file runs against the parent commit and against the fix.
That is what makes the pair a measurement rather than a claim::

    git archive 522a2fde333ca8df61934eb90829d0ec905280bb agents/metaviewer_agents \\
        | tar -x -C target/probe-parent
    cp agents/tests/test_workflow_run_round4.py target/probe-parent/agents/tests/
    python3 -B -m unittest target/probe-parent/agents/tests/test_workflow_run_round4.py  # rc 1
    python3 -B -m unittest agents/tests/test_workflow_run_round4.py                       # rc 0

Every case names one row and changes one variable against a positive control in
the same case, so a failure points at the guard that did not hold rather than at
the fixture. The last two classes are the negative controls: each loads a copy of
``journal.py`` with one guard removed (one marker, nothing else) and shows the
operations the real class refuses are accepted by the mutant.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))

from metaviewer_agents.workflow_run import (  # noqa: E402
    EFFECT_WITNESS_FIELDS,
    MAX_RECORD_BYTES,
    Journal,
    Refusal,
    Verifier,
    check_commit,
    check_receipt,
    effect_sha256,
    jcs_bytes,
    project,
    step_key,
    strict_json,
    validate_graph,
)
from metaviewer_agents.workflow_run import canonical as canonical_module  # noqa: E402
from metaviewer_agents.workflow_run import journal as journal_module  # noqa: E402

DOCUMENT_BOUND = canonical_module.MAX_JSON_BYTES

RUN_ID = "run_01j9f4k2"
AGENT_ID = "agent_editor"
PROFILE_ID = "perfil2-qemu"
SLOT_ID = "slot_7d1c"
CHECKPOINT_REF = "cp_4b90"
FIXTURE_REF = "fixture_guest_edit"
TEXT = "append the release note to the guest buffer\n"
ASSET_SHA256 = "3f8a" * 16
APPROVAL_ID = "ap_01j9f4k2"
SECOND_APPROVAL_ID = "ap_01j9f4k2_b"
CHECKPOINT_NODE = "snap"
CHECKPOINT_ATTEMPT = "att_01j9f4k2_cp"
ATTEMPT_A = "att_01j9f4k2_a"
ATTEMPT_B = "att_01j9f4k2_b"
EDIT_KEY = step_key(RUN_ID, "edit", 0)
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")


def graph():
    """The specification's node table as one valid graph.

    ``ask.denied`` is wired to nothing, which is what makes a denial the outcome
    of an approval whose edge set is empty.
    """
    return {
        "workflow_id": "wf_release_gate",
        "baseRevision": None,
        "inputs": {"desk": "slot_id", "agent": "agent_id", "profile": "profile_id",
                   "note": "text"},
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


def inputs():
    return {"desk": SLOT_ID, "agent": AGENT_ID, "profile": PROFILE_ID, "note": TEXT}


def revision_digest():
    from metaviewer_agents.workflow_run import revision_sha256

    return revision_sha256(graph())


def evidence(kind, payload):
    return {"kind": kind, "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes_base64": base64.b64encode(payload).decode("ascii")}


def preimage(**over):
    """The closed nine-member approval preimage of the edit."""
    base = {
        "approval_node_id": "ask",
        "checkpoint_ref": CHECKPOINT_REF,
        "edit_node_id": "edit",
        "expected_binding_generation": "7",
        "fixture_ref": FIXTURE_REF,
        "revision_sha256": revision_digest(),
        "run_id": RUN_ID,
        "slot_id": SLOT_ID,
        "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
    }
    base.update(over)
    return base


def approval_effect(**over):
    return effect_sha256(preimage(**over))


def authorization(state="pending", approval_id=APPROVAL_ID, **over):
    base = {"run_id": RUN_ID, "approval_id": approval_id, "effect_sha256": approval_effect(),
            "state": state, "step_key": None, "attempt_id": None}
    if state == "consumed":
        base["step_key"] = EDIT_KEY
        base["attempt_id"] = ATTEMPT_A
    base.update(over)
    return base


def witness_envelope(**over):
    """The synthetic statement a decoded guest-effect witness establishes.

    The production witness format is ABSENT, so this envelope is the probe's own
    and the verifier below is its decoder. Round five requalified this fixture:
    round four's positive witness was the approval preimage, whose bytes are the
    *authorization* the operator granted, and a digest over them proves nothing
    about the guest. The statement names the effect the service saw applied, the
    text it applied, and the dispatch it belongs to.
    """
    base = {"kind": "effectwitness", "run_id": RUN_ID, "revision_sha256": revision_digest(),
            "node_id": "edit", "step_key": EDIT_KEY, "attempt_id": ATTEMPT_A, "activation": 0,
            "effect_sha256": approval_effect(),
            "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
            "checkpoint_ref": CHECKPOINT_REF, "slot_id": SLOT_ID, "binding_generation": "7"}
    base.update(over)
    return base


def effect_witness(attempt=ATTEMPT_A, activation=0, **over):
    """One attempt's guest-effect witness, as the bytes the service decodes."""
    return evidence("effect", jcs_bytes(witness_envelope(attempt_id=attempt,
                                                         activation=activation, **over)))


def authorization_bytes(**over):
    """The approval's own preimage bytes: authorization, not a guest-effect witness."""
    return evidence("effect", jcs_bytes(preimage(**over)))


def executor_witness():
    return evidence("executor", b"retained executor verdict: exit 0")


def receipt(**over):
    """A dispatched, verified completion of the edit."""
    base = {
        "run_id": RUN_ID,
        "revision_sha256": revision_digest(),
        "node_id": "edit",
        "attempt_id": ATTEMPT_A,
        "step_key": EDIT_KEY,
        "agent_id": AGENT_ID,
        "profile_id": PROFILE_ID,
        "grant_ref": "grant_8f21",
        "slot_id": SLOT_ID,
        "binding_generation": "7",
        "checkpoint_ref": CHECKPOINT_REF,
        "status": "done",
        "answer": {"type": "text", "value": TEXT},
        "delivery": "none",
        "evidence": [effect_witness()],
    }
    base.update(over)
    return base


def variant(node, **over):
    base = {"node_id": node, "step_key": step_key(RUN_ID, node, 0), "attempt_id": None,
            "slot_id": None, "grant_ref": None, "checkpoint_ref": None,
            "binding_generation": None, "answer": None, "delivery": "none", "evidence": []}
    base.update(over)
    return receipt(**base)


def commit(**over):
    base = {"version": "v1", "receipt": receipt(),
            "control_edges": [{"from": "edit.done", "to": "note.start"}], "deliveries": []}
    base.update(over)
    return base


def checkpoint_envelope(**over):
    """The synthetic qualified receipt a checkpoint's evidence carries."""
    base = dict(preimage(), kind="checkpoint", checkpoint_node_id=CHECKPOINT_NODE)
    base.update(over)
    return base


def checkpoint_evidence(**over):
    return evidence("checkpoint", jcs_bytes(checkpoint_envelope(**over)))


def nonentry_evidence(node, attempt, verdict="never_entered", activation=0):
    envelope = {"kind": "nonentry", "run_id": RUN_ID, "revision_sha256": revision_digest(),
                "node_id": node, "activation": activation, "attempt_id": attempt,
                "verdict": verdict}
    return evidence("executor", jcs_bytes(envelope))


class SyntheticVerifier(Verifier):
    """The integrating service's stand-in for the two qualified-evidence reads."""

    def checkpoint_preimage(self, item, binding):
        envelope = _envelope(item)
        if envelope is None or envelope.get("kind") != "checkpoint":
            return None
        for member in ("run_id", "revision_sha256", "checkpoint_node_id"):
            if envelope.get(member) != binding[member]:
                return None
        return {name: envelope[name] for name in PREIMAGE_FIELDS}

    def effect_witness(self, item, binding):
        envelope = _envelope(item)
        if envelope is None or envelope.get("kind") != "effectwitness":
            return None
        for member in ("run_id", "revision_sha256", "node_id", "step_key", "attempt_id",
                       "activation"):
            if envelope.get(member) != binding[member]:
                return None
        return {name: envelope[name] for name in EFFECT_WITNESS_FIELDS}

    def never_entered(self, item, binding):
        envelope = _envelope(item)
        if envelope is None or envelope.get("kind") != "nonentry":
            return None
        for member in ("run_id", "revision_sha256", "node_id", "activation", "attempt_id"):
            if envelope.get(member) != binding[member]:
                return None
        if envelope.get("verdict") == "never_entered":
            return True
        if envelope.get("verdict") == "entered":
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


def pin(journal):
    journal.open_run(RUN_ID, graph(), inputs())
    return journal


def authorized(journal):
    """The preimage, the bound activation and the two decisions a consumption needs."""
    journal.append_preimage(preimage())
    journal.append_binding(APPROVAL_ID, approval_effect(), 0)
    journal.append_authorization(authorization("pending"))
    return journal.append_authorization(authorization("authorized"))


def dispatch(journal, node, attempt=None):
    """Claim, register and dispatch one activation, up to its completion."""
    if attempt is not None:
        journal.append_claim(node, 0, attempt)
    _register(journal, node)
    _run(journal, node, attempt)


def checkpoint_done(journal, attempt=CHECKPOINT_ATTEMPT, receipt_slot=SLOT_ID,
                    receipt_generation="7", envelope=None, evidence_items=None,
                    dispatched=False):
    """Claim, dispatch and complete the checkpoint, with its qualified receipt."""
    if not dispatched:
        dispatch(journal, CHECKPOINT_NODE, attempt)
    over = {"slot_id": receipt_slot, "expected_binding_generation": receipt_generation}
    items = evidence_items if evidence_items is not None else [checkpoint_evidence(**over)]
    return journal.append_commit(commit(
        receipt=variant(CHECKPOINT_NODE, attempt_id=attempt, status="done",
                        slot_id=receipt_slot, binding_generation=receipt_generation,
                        checkpoint_ref=CHECKPOINT_REF,
                        answer={"type": "checkpoint_ref", "value": CHECKPOINT_REF},
                        evidence=items),
        control_edges=[{"from": "snap.done", "to": "edit.start"}]))


def consume(journal, attempt=ATTEMPT_A, activation=0):
    return journal.append_consumption(APPROVAL_ID, "edit", activation, attempt)


def claimed_edit(journal, attempt=ATTEMPT_A):
    """The full Q3 order: preimage, decision, qualified checkpoint, consumption."""
    authorized(journal)
    checkpoint_done(journal)
    return consume(journal, attempt)


def _register(journal, node):
    return journal.append_commit(commit(
        receipt=variant(node, status="waiting", attempt_id=None, answer=None),
        control_edges=[]))


def _run(journal, node, attempt=None):
    return journal.append_commit(commit(
        receipt=variant(node, status="running", attempt_id=attempt, answer=None),
        control_edges=[]))


def edit_done(journal, attempt=ATTEMPT_A, **over):
    fields = {"attempt_id": attempt, "status": "done", "answer": {"type": "text", "value": TEXT},
              "evidence": [effect_witness()]}
    fields.update(over)
    return journal.append_commit(commit(receipt=receipt(**fields)))


class JournalCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def open(self, verifier=True):
        handle = Journal.open(self.root, verifier=SyntheticVerifier() if verifier else None)
        self.addCleanup(handle.close)
        return handle

    def pinned(self, verifier=True):
        return pin(self.open(verifier))

    def edit_claimed(self):
        journal = self.pinned()
        claimed_edit(journal)
        return journal


class ActivationBindingTests(JournalCase):
    """Finding 1: one approved effect carries one token and one activation."""

    def test_a_second_token_over_the_same_effect_is_refused(self):
        journal = self.pinned()
        authorized(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(authorization("pending",
                                                       approval_id=SECOND_APPROVAL_ID))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("one approved effect carries one token", caught.exception.reason)
        self.assertEqual(sorted(journal.authorizations), [APPROVAL_ID])

    def test_so_a_second_activation_of_the_edit_is_unreachable(self):
        journal = self.pinned()
        authorized(journal)
        checkpoint_done(journal)
        self.assertTrue(consume(journal, ATTEMPT_A, 0)["appended"])
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(authorization("authorized",
                                                       approval_id=SECOND_APPROVAL_ID))
        self.assertIn("one approved effect carries one token", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption(SECOND_APPROVAL_ID, "edit", 1, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "NOT_FOUND")
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[EDIT_KEY]], [ATTEMPT_A])
        self.assertEqual(journal.claims.get(step_key(RUN_ID, "edit", 1)), None)

    def test_the_binding_is_reapplied_at_replay(self):
        journal = self.edit_claimed()
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_authorization(authorization("pending",
                                                        approval_id=SECOND_APPROVAL_ID))
        self.assertIn("one approved effect carries one token", caught.exception.reason)
        self.assertEqual(replayed.authorizations[APPROVAL_ID]["state"], "consumed")


class CheckpointQualificationTests(JournalCase):
    """Finding 2: the checkpoint's ports open only on a qualified receipt."""

    def test_a_checkpoint_completion_needs_the_service_that_decodes_it(self):
        journal = self.pinned(verifier=False)
        authorized(journal)
        dispatch(journal, CHECKPOINT_NODE, CHECKPOINT_ATTEMPT)
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            checkpoint_done(journal, dispatched=True)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("verifier", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        statuses = [entry["commit"]["receipt"]["status"] for entry in
                    journal.commits_by_key.get(step_key(RUN_ID, CHECKPOINT_NODE, 0)) or []]
        self.assertNotIn("done", statuses)

    def test_an_unqualified_receipt_keeps_the_ports_closed(self):
        journal = self.pinned()
        authorized(journal)
        opaque = [evidence("checkpoint", b"bytes no decoder wrote")]
        with self.assertRaises(Refusal) as caught:
            checkpoint_done(journal, evidence_items=opaque)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("could not qualify", caught.exception.reason)

    def test_a_qualified_receipt_that_disagrees_with_the_activation_is_refused(self):
        journal = self.pinned()
        authorized(journal)
        moved = [checkpoint_evidence(slot_id="slot_other",
                                     expected_binding_generation="7")]
        with self.assertRaises(Refusal) as caught:
            checkpoint_done(journal, evidence_items=moved)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("verifies slot_id", caught.exception.reason)

    def test_the_qualified_completion_is_accepted_and_replayed(self):
        journal = self.pinned()
        authorized(journal)
        checkpoint_done(journal)
        self.assertEqual(journal.claims[step_key(RUN_ID, CHECKPOINT_NODE, 0)][0]["attempt_id"],
                         CHECKPOINT_ATTEMPT)
        journal.close()
        replayed = self.open()
        latest = replayed.latest[step_key(RUN_ID, CHECKPOINT_NODE, 0)]["commit"]["receipt"]
        self.assertEqual(latest["status"], "done")
        self.assertEqual(latest["checkpoint_ref"], CHECKPOINT_REF)


class EditCompletionBindingTests(JournalCase):
    """Finding 2: a completion is read back against the token that won its claim."""

    def setUp(self):
        super().setUp()
        self.journal = self.edit_claimed()
        _register(self.journal, "edit")
        _run(self.journal, "edit", ATTEMPT_A)

    def test_the_bound_completion_is_accepted(self):
        self.assertTrue(edit_done(self.journal)["appended"])
        self.assertEqual(self.journal.latest[EDIT_KEY]["commit"]["receipt"]["answer"]["value"],
                         TEXT)

    def test_another_reservation_is_refused(self):
        for change in ({"checkpoint_ref": "cp_other"},
                       {"slot_id": "slot_other", "binding_generation": "7"},
                       {"binding_generation": "8"}):
            with self.subTest(change=change):
                with self.assertRaises(Refusal) as caught:
                    edit_done(self.journal, **change)
                self.assertEqual(caught.exception.code, "FORBIDDEN")
                self.assertIn("the approval reserved", caught.exception.reason)

    def test_arbitrary_effect_bytes_are_not_a_witness(self):
        with self.assertRaises(Refusal) as caught:
            edit_done(self.journal, evidence=[evidence("effect", b"guest buffer moved")])
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("could not qualify", caught.exception.reason)

    def test_unapproved_text_is_not_an_answer(self):
        with self.assertRaises(Refusal) as caught:
            edit_done(self.journal, answer={"type": "text", "value": "something else"})
        self.assertIn("did not authorize", caught.exception.reason)

    def test_the_binding_is_reapplied_at_replay(self):
        self.journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            edit_done(replayed, checkpoint_ref="cp_other")
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("the approval reserved", caught.exception.reason)
        self.assertTrue(edit_done(replayed)["appended"])


class RecordBoundTests(JournalCase):
    """Finding 3: a valid write is always copyable by the readers that follow."""

    def test_a_completion_above_the_document_bound_is_accepted_and_replayed(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        long_answer = "x" * (DOCUMENT_BOUND + 512)
        self.assertGreater(len(long_answer), DOCUMENT_BOUND)
        self.assertLess(len(long_answer), MAX_RECORD_BYTES)
        journal.append_commit(commit(
            receipt=variant("draft", attempt_id=ATTEMPT_A, status="done",
                            answer={"type": "text", "value": long_answer}),
            control_edges=[{"from": "draft.done", "to": "tests.start"}]))
        self.assertEqual(journal.latest[step_key(RUN_ID, "draft", 0)]["commit"]["receipt"]
                         ["answer"]["value"], long_answer)
        self.assertEqual(project(journal)["state"], "running")
        self.assertEqual(len(journal.snapshot().records), len(journal.records))
        journal.close()

        replayed = self.open()
        self.assertEqual(replayed.latest[step_key(RUN_ID, "draft", 0)]["commit"]["receipt"]
                         ["answer"]["value"], long_answer)
        self.assertEqual(project(replayed)["state"], "running")

    def test_a_record_over_its_own_bound_is_refused_before_the_write(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        before = len(journal.records)
        oversized = "y" * (MAX_RECORD_BYTES + 1)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(commit(
                receipt=variant("draft", attempt_id=ATTEMPT_A, status="done",
                                answer={"type": "text", "value": oversized}),
                control_edges=[]))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("byte bound", caught.exception.reason)
        self.assertFalse(journal.poisoned)
        self.assertEqual(len(journal.records), before)
        journal.close()

        replayed = self.open()
        self.assertEqual(len(replayed.records), before)


class NonEntryRecoveryTests(JournalCase):
    """Finding 4: one durable non-entry transition the plan, journal and fold share."""

    def running_attempt(self, journal, node="draft", attempt=ATTEMPT_A):
        journal.append_claim(node, 0, attempt)
        _register(journal, node)
        _run(journal, node, attempt)
        return journal

    def test_a_running_attempt_can_be_determined_never_to_have_entered(self):
        journal = self.running_attempt(self.pinned())
        key = step_key(RUN_ID, "draft", 0)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("applied at most once", caught.exception.reason)
        journal.append_determination(key, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_B)["appended"])
        self.assertEqual(journal.unresolved[key], ATTEMPT_B)

    def test_an_evidence_backed_entry_is_not_a_determination(self):
        journal = self.running_attempt(self.pinned())
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(step_key(RUN_ID, "draft", 0), "draft", 0, ATTEMPT_A,
                                         nonentry_evidence("draft", ATTEMPT_A, verdict="entered"))
        self.assertIn("reached the sender", caught.exception.reason)

    def test_a_failed_attempt_that_never_entered_leaves_the_run_recoverable(self):
        journal = self.running_attempt(self.pinned())
        key = step_key(RUN_ID, "draft", 0)
        journal.append_commit(commit(
            receipt=variant("draft", attempt_id=ATTEMPT_A, status="failed", answer=None),
            control_edges=[]))
        # Q2 makes `failed` terminal for a *run*, and this attempt carries no
        # verified answer and no effect evidence: the service may still determine
        # that it never entered, so publishing `failed` here would publish a
        # terminal state the next durable record withdraws.
        self.assertEqual(project(journal)["state"], "running")
        journal.append_determination(key, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        self.assertEqual(project(journal)["state"], "running")
        self.assertFalse(project(journal)["reconciliation_required"])
        kinds = [record["body"]["kind"] for record in journal.records]
        self.assertIn("determination", kinds)
        self.assertEqual(journal.by_attempt[(key, ATTEMPT_A)]["commit"]["receipt"]["status"],
                         "failed")

    def test_the_recovery_of_an_edit_claim_keeps_the_token_single_use(self):
        journal = self.edit_claimed()
        _register(journal, "edit")
        _run(journal, "edit", ATTEMPT_A)
        journal.append_commit(commit(
            receipt=variant("edit", attempt_id=ATTEMPT_A, status="failed", answer=None),
            control_edges=[]))
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_B)
        self.assertIn("needs the service to determine", caught.exception.reason)
        journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                     nonentry_evidence("edit", ATTEMPT_A))
        self.assertTrue(journal.append_claim("edit", 0, ATTEMPT_B)["appended"])
        self.assertEqual(journal.authorizations[APPROVAL_ID]["state"], "consumed")
        with self.assertRaises(Refusal) as caught:
            consume(journal, ATTEMPT_B)
        self.assertIn("consumed once", caught.exception.reason)
        journal.close()
        replayed = self.open()
        self.assertEqual([claim["attempt_id"] for claim in replayed.claims[EDIT_KEY]],
                         [ATTEMPT_A, ATTEMPT_B])
        self.assertEqual(replayed.authorizations[APPROVAL_ID]["state"], "consumed")


class SelectionSourceTests(JournalCase):
    """Finding 5: a choice belongs to the completing activation's own outcome."""

    def test_an_output_cannot_carry_the_edge_that_selected_it(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(journal)
                delivery = {"run_id": RUN_ID, "output_node_id": "note"}
                inherited = commit(
                    receipt=variant("note", status="done", delivery="pending",
                                    answer={"type": "text", "value": TEXT}),
                    control_edges=[{"from": "edit.done", "to": "note.start"}],
                    deliveries=[delivery])
                self.assertIn("control_edges.0",
                              [code for code, _ in check_commit(inherited, graph())])
                with self.assertRaises(Refusal) as caught:
                    journal.append_commit(inherited)
                self.assertIn("sourced by edit", caught.exception.reason)
            finally:
                journal.close()

    def test_a_failed_or_stopped_receipt_commits_no_choice(self):
        for status in ("failed", "stopped"):
            with self.subTest(status=status):
                self.assertEqual(
                    [code for code, _ in check_commit(
                        commit(receipt=receipt(status=status, answer=None)), graph())],
                    ["control-edges"])

    def test_an_outcome_without_a_successor_is_still_a_choice(self):
        denial = commit(receipt=variant("ask", status="done", answer=None), control_edges=[])
        self.assertEqual([code for code, _ in check_commit(denial, graph())], [])
        consent = commit(receipt=variant("ask", status="done", answer=None),
                         control_edges=[{"from": "ask.approved", "to": "snap.start"}])
        self.assertEqual([code for code, _ in check_commit(consent, graph())], [])
        neither = commit(receipt=variant("ask", status="done", answer=None),
                         control_edges=[{"from": "gate.yes", "to": "ask.start"}])
        self.assertIn("control_edges.0", [code for code, _ in check_commit(neither, graph())])


class DetachedResultTests(JournalCase):
    """Finding 6: a caller cannot change what the journal will replay."""

    def test_a_returned_record_is_the_callers_own_copy(self):
        journal = self.open()
        record = journal.open_run(RUN_ID, graph(), inputs())
        before = journal.snapshot().records[0]["sha256"]
        record["body"]["graph"]["nodes"][0]["id"] = "mutated"
        record["body"]["run_id"] = "run_mutated"
        record["sha256"] = "0" * 64
        snapshot = journal.snapshot().records[0]
        self.assertEqual(snapshot["sha256"], before)
        self.assertEqual(snapshot["body"]["graph"]["nodes"][0]["id"], "kick")
        self.assertEqual(journal_module.frame_digest(snapshot["seq"], snapshot["prev"],
                                                     snapshot["body"]), snapshot["sha256"])
        journal.close()

        replayed = self.open()
        self.assertEqual(replayed.records[0]["body"]["run_id"], RUN_ID)
        self.assertEqual(replayed.graph["nodes"][0]["id"], "kick")

    def test_the_token_and_the_preimage_are_returned_detached(self):
        journal = self.open()
        pin(journal)
        journal.append_preimage(preimage())
        journal.append_binding(APPROVAL_ID, approval_effect(), 0)
        token = journal.append_authorization(authorization("pending"))
        token["body"]["authorization"]["state"] = "consumed"
        preimage_record = journal.preimages[approval_effect()]
        preimage_record["slot_id"] = "slot_other"
        self.assertEqual(journal.authorizations[APPROVAL_ID]["state"], "pending")
        recorded = journal.preimages[approval_effect()]
        self.assertEqual(recorded["slot_id"], SLOT_ID)

    def test_a_recovery_audit_is_returned_detached(self):
        journal = self.pinned()
        journal.close()
        path = self.root / "journal.jsonl"
        tail = b'{"seq": 99, "prev": "0", "body":'
        with open(path, "ab") as handle:
            handle.write(tail)
        replayed = self.open()
        self.assertEqual(replayed.torn["bytes"], len(tail))
        audit = replayed.recover()
        audit["body"]["dropped_bytes"] = 1
        self.assertEqual(replayed.records[-1]["body"]["dropped_bytes"], len(tail))
        self.assertEqual(replayed.records[-1]["body"]["kind"], "recovery")


class LocalOutputRowTests(JournalCase):
    """Finding 7: the Q14 rows for a fenced publication and a script's verdict."""

    def test_a_local_output_withholds_its_publication_without_an_attempt(self):
        withheld = variant("note", status="done", delivery="withheld", attempt_id=None,
                           answer={"type": "text", "value": TEXT})
        self.assertEqual(check_receipt(withheld, graph=graph()), [])
        journal = self.pinned()
        _register(journal, "note")
        _run(journal, "note")
        self.assertTrue(journal.append_commit(commit(receipt=withheld, control_edges=[]))
                        ["appended"])
        self.assertEqual(journal.latest[step_key(RUN_ID, "note", 0)]["commit"]["receipt"]
                         ["delivery"], "withheld")
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.latest[step_key(RUN_ID, "note", 0)]["commit"]["receipt"]
                         ["delivery"], "withheld")
        self.assertEqual(check_receipt(replayed.latest[step_key(RUN_ID, "note", 0)]
                                       ["commit"]["receipt"], graph=graph()), [])

    def test_a_dispatched_activation_still_names_its_attempt_to_withhold(self):
        wrong = variant("draft", status="done", delivery="withheld", attempt_id=None,
                        answer={"type": "text", "value": "a note"})
        self.assertIn("receipt.attempt_id",
                      [code for code, _ in check_receipt(wrong, graph=graph())])

    def test_a_script_verdict_needs_the_executor_that_returned_it(self):
        blind = variant("tests", status="done", attempt_id="att_tests",
                        answer={"type": "boolean", "value": False}, evidence=[])
        self.assertIn("receipt.evidence",
                      [code for code, _ in check_receipt(blind, graph=graph())])
        witnessed = variant("tests", status="done", attempt_id="att_tests",
                            answer={"type": "boolean", "value": False},
                            evidence=[executor_witness()])
        self.assertEqual(check_receipt(witnessed, graph=graph()), [])
        journal = self.pinned()
        journal.append_claim("tests", 0, "att_tests")
        _register(journal, "tests")
        _run(journal, "tests", "att_tests")
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(commit(receipt=blind,
                                         control_edges=[{"from": "tests.done",
                                                         "to": "gate.start"}]))
        self.assertIn("executor witness", caught.exception.reason)
        self.assertTrue(journal.append_commit(commit(
            receipt=witnessed, control_edges=[{"from": "tests.done", "to": "gate.start"}]))
            ["appended"])
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.latest[step_key(RUN_ID, "tests", 0)]["commit"]["receipt"]
                         ["answer"], {"type": "boolean", "value": False})


class MalformedShapeTests(JournalCase):
    """Finding 8: a malformed member is a typed refusal, never a raw exception."""

    def test_an_array_port_address_is_refused_not_raised(self):
        broken = commit(control_edges=[{"from": ["edit", "done"], "to": "note.start"}])
        self.assertIn("control_edges.0", [code for code, _ in check_commit(broken, graph())])
        journal = self.pinned()
        _register(journal, "edit")
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(broken)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(len(journal.records), before)

    def test_an_array_destination_step_key_is_refused_not_raised(self):
        delivery = {"source_port": "edit.answer", "destination_port": "note.value",
                    "destination_step_key": ["not", "a", "digest"]}
        pending = receipt(delivery="pending")
        chosen = [{"from": "edit.done", "to": "note.start"}]
        repeated = commit(receipt=pending, control_edges=chosen,
                          deliveries=[delivery, dict(delivery)])
        self.assertIn("deliveries.0", [code for code, _ in check_commit(repeated, graph())])
        journal = self.pinned()
        _register(journal, "edit")
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(commit(receipt=pending, control_edges=chosen,
                                         deliveries=[delivery]))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("destination_step_key", caught.exception.reason)
        self.assertEqual(len(journal.records), before)


class DiagnosticHygieneTests(JournalCase):
    """Finding 9: a refusal names the field, never the private input."""

    def test_an_undeclared_key_is_counted_and_not_quoted(self):
        journal_inputs = dict(inputs())
        journal_inputs["../../etc/passwd"] = "x"
        journal = self.open()
        with self.assertRaises(Refusal) as caught:
            journal.open_run(RUN_ID, graph(), journal_inputs)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertIn("1 undeclared member", caught.exception.reason)
        self.assertNotIn("passwd", caught.exception.reason)

    def test_an_undeclared_value_is_not_quoted_either(self):
        graph_object = graph()
        graph_object["defaults"] = {"agent_id": {"input": "agent"},
                                    "profile_id": {"input": "../../etc/shadow"}}
        self.assertIn("input-ref", [code for code, _ in validate_graph(graph_object)])
        self.assertNotIn("shadow", repr(validate_graph(graph_object)))


class QualifiedEvidenceMutationTests(JournalCase):
    """Two negative controls: one guard removed, one observable difference."""

    def load(self, name, old, new):
        path = Path(journal_module.__file__)
        source = path.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, "the mutant marker is not unique")
        module = types.ModuleType("metaviewer_agents.workflow_run._" + name)
        module.__package__ = "metaviewer_agents.workflow_run"
        module.__file__ = str(path)
        exec(compile(source.replace(old, new), str(path), "exec"), module.__dict__)
        return module

    def test_the_one_token_rule_is_load_bearing(self):
        journal = self.pinned()
        authorized(journal)
        checkpoint_done(journal)
        consume(journal, ATTEMPT_A, 0)
        with self.assertRaises(Refusal):
            journal.append_authorization(authorization("authorized",
                                                       approval_id=SECOND_APPROVAL_ID))

        mutant = self.load(
            "journal_sharing_effects",
            '        granted_to = self._effect_tokens.get(authorization["effect_sha256"])',
            "        granted_to = None")
        with tempfile.TemporaryDirectory() as directory:
            shared = mutant.Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(shared)
                authorized(shared)
                checkpoint_done(shared)
                consume(shared, ATTEMPT_A, 0)
                shared.append_binding(SECOND_APPROVAL_ID, approval_effect(), 1)
                shared.append_authorization(authorization("pending",
                                                          approval_id=SECOND_APPROVAL_ID))
                shared.append_authorization(authorization("authorized",
                                                          approval_id=SECOND_APPROVAL_ID))
                with self.assertRaises(Refusal) as caught:
                    shared.append_consumption(SECOND_APPROVAL_ID, "edit", 1, ATTEMPT_B)
                self.assertIn("reaches one activation", caught.exception.reason)
            finally:
                shared.close()

    def test_the_checkpoint_qualification_is_load_bearing(self):
        journal = self.pinned(verifier=False)
        authorized(journal)
        with self.assertRaises(Refusal) as caught:
            checkpoint_done(journal)
        self.assertEqual(caught.exception.code, "HOLD")

        mutant = self.load(
            "journal_trusting_checkpoints",
            "                self._qualified_checkpoint(receipt)",
            "                pass")
        with tempfile.TemporaryDirectory() as directory:
            bare = mutant.Journal.open(directory)
            try:
                pin(bare)
                authorized(bare)
                self.assertTrue(checkpoint_done(bare)["appended"])
                self.assertEqual(bare.latest[step_key(RUN_ID, CHECKPOINT_NODE, 0)]
                                 ["commit"]["receipt"]["status"], "done")
            finally:
                bare.close()


if __name__ == "__main__":
    unittest.main()
