"""Round-five probe: the acceptance rows the fourth review found unenforced.

This file is deliberately self-contained. It imports only names the library
published before round five and builds its own graph, receipts, preimage,
verifier and witness envelopes, so the *same* file runs against the parent commit
and against the fix. That is what makes the pair a measurement rather than a
claim::

    git archive 1154c5d8160dbf95e8c35a4a757587b095e4727b agents/metaviewer_agents \\
        | tar -x -C target/probe-parent
    cp agents/tests/test_workflow_run_round5.py target/probe-parent/agents/tests/
    python3 -B -m unittest target/probe-parent/agents/tests/test_workflow_run_round5.py  # rc 1
    python3 -B -m unittest agents/tests/test_workflow_run_round5.py                      # rc 0

Each class names one review finding and changes one variable against a positive
control in the same case, so a failure points at the guard that did not hold
rather than at the fixture. The last class holds the mutation negative controls:
each loads a copy of ``journal.py`` with one guard removed (one marker, nothing
else) and shows the operation the real class refuses is accepted by the mutant.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import sys
import tempfile
import types
import unittest
from pathlib import Path

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))

from metaviewer_agents.workflow_run import (  # noqa: E402
    Journal,
    Refusal,
    Verifier,
    canonical_digest,
    check_commit,
    check_receipt,
    effect_sha256,
    jcs_bytes,
    project,
    revision_sha256,
    step_key,
    strict_json,
)
from metaviewer_agents.workflow_run import canonical as canonical_module  # noqa: E402
from metaviewer_agents.workflow_run import journal as journal_module  # noqa: E402

# The closed statement a decoded guest-effect witness has to publish. It is
# repeated here rather than imported so this file also runs against the parent
# commit, where the library published no such name.
EFFECT_WITNESS_FIELDS = ("attempt_id", "binding_generation", "checkpoint_ref",
                         "effect_sha256", "slot_id", "text_sha256")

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
DRAFT_ATTEMPT = "att_01j9f4k2_draft"
EDIT_KEY = step_key(RUN_ID, "edit", 0)
DRAFT_KEY = step_key(RUN_ID, "draft", 0)
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")


def graph():
    """The specification's node table as one valid graph."""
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

    The production witness format is ABSENT — no inventar, so this envelope is
    the probe's own and the verifier below is its decoder. It names the effect the
    service saw applied, the text that effect applied, and the dispatch the
    witness belongs to.
    """
    base = {"kind": "effectwitness", "run_id": RUN_ID, "revision_sha256": revision_digest(),
            "node_id": "edit", "step_key": EDIT_KEY, "attempt_id": ATTEMPT_A, "activation": 0,
            "effect_sha256": approval_effect(),
            "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
            "checkpoint_ref": CHECKPOINT_REF, "slot_id": SLOT_ID, "binding_generation": "7"}
    base.update(over)
    return base


def guest_effect(**over):
    """The witness of one applied effect, as the bytes the service decodes."""
    return evidence("effect", jcs_bytes(witness_envelope(**over)))


def authorization_bytes(**over):
    """The approval's own preimage bytes: authorization, not a guest effect."""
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
        "evidence": [guest_effect()],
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


def destination(target="note.value", source="edit.answer", key=None):
    node = target.split(".")[0]
    return {"source_port": source, "destination_port": target,
            "destination_step_key": key or step_key(RUN_ID, node, 0)}


def publication(node="note"):
    return {"run_id": RUN_ID, "output_node_id": node}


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
    """The integrating service's stand-in for the three qualified-evidence reads."""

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


class MutatingVerifier(SyntheticVerifier):
    """A decoder that rewrites the evidence it was handed and keeps the answer.

    The verifier is the integrating service's code, so the library cannot assume
    it is well behaved: this one deletes ``bytes_base64`` from the item it is
    asked about, after reading it, which is exactly the mutation the fourth
    review measured reaching the framed record.
    """

    def checkpoint_preimage(self, item, binding):
        answer = super().checkpoint_preimage(item, binding)
        if answer is not None:
            item.pop("bytes_base64", None)
            item["sha256"] = "0" * 64
            binding.clear()
        return answer

    def effect_witness(self, item, binding):
        answer = super().effect_witness(item, binding)
        if answer is not None:
            item.pop("bytes_base64", None)
            item["kind"] = "rewritten"
        return answer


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


def bound(journal, approval_id=APPROVAL_ID, activation=0):
    """The preimage and the activation the service binds before the token."""
    journal.append_preimage(preimage())
    return journal.append_binding(approval_id, approval_effect(), activation)


def authorized(journal):
    bound(journal)
    journal.append_authorization(authorization("pending"))
    return journal.append_authorization(authorization("authorized"))


def dispatch(journal, node, attempt=None):
    if attempt is not None:
        journal.append_claim(node, 0, attempt)
    _register(journal, node)
    _run(journal, node, attempt)


def checkpoint_done(journal, attempt=CHECKPOINT_ATTEMPT):
    dispatch(journal, CHECKPOINT_NODE, attempt)
    return journal.append_commit(commit(
        receipt=variant(CHECKPOINT_NODE, attempt_id=attempt, status="done",
                        slot_id=SLOT_ID, binding_generation="7",
                        checkpoint_ref=CHECKPOINT_REF,
                        answer={"type": "checkpoint_ref", "value": CHECKPOINT_REF},
                        evidence=[checkpoint_evidence()]),
        control_edges=[{"from": "snap.done", "to": "edit.start"}]))


def consume(journal, attempt=ATTEMPT_A, activation=0, approval_id=APPROVAL_ID):
    return journal.append_consumption(approval_id, "edit", activation, attempt)


def claimed_edit(journal):
    authorized(journal)
    checkpoint_done(journal)
    return consume(journal)


def _register(journal, node, attempt=None):
    return journal.append_commit(commit(
        receipt=variant(node, status="waiting", attempt_id=None, answer=None),
        control_edges=[]))


def _run(journal, node, attempt=None):
    return journal.append_commit(commit(
        receipt=variant(node, status="running", attempt_id=attempt, answer=None),
        control_edges=[]))


def edit_done(journal, attempt=ATTEMPT_A, **over):
    fields = {"attempt_id": attempt, "status": "done",
              "answer": {"type": "text", "value": TEXT}, "evidence": [guest_effect()]}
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
        _register(journal, "edit")
        _run(journal, "edit", ATTEMPT_A)
        return journal


class GuestEffectWitnessTests(JournalCase):
    """Finding 1: a witness is a decoded result, not the authorization's bytes."""

    def test_the_approval_preimage_is_not_a_guest_effect_witness(self):
        journal = self.edit_claimed()
        before = len(journal.records)
        # One variable against the positive control below: the witness changes
        # from a decoded result to the canonical approval preimage, whose bytes
        # hash to the very digest the token carries.
        with self.assertRaises(Refusal) as caught:
            edit_done(journal, evidence=[authorization_bytes()])
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("could not qualify", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        self.assertNotEqual(journal.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")
        self.assertTrue(edit_done(journal, evidence=[guest_effect()])["appended"])

    def test_an_unqualified_completion_belongs_in_reconciliation_required(self):
        journal = self.edit_claimed()
        fenced = journal.append_commit(commit(
            receipt=receipt(status="reconciliation_required", delivery="withheld",
                            answer=None, evidence=[]),
            control_edges=[]))
        self.assertTrue(fenced["appended"])
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(project(journal)["reconciliation_required"])

    def test_the_witness_is_bound_to_the_dispatch_it_belongs_to(self):
        journal = self.edit_claimed()
        before = len(journal.records)
        # Another attempt's witness establishes nothing about this one, so the
        # service cannot qualify it and the completion stays unqualified.
        with self.assertRaises(Refusal) as caught:
            edit_done(journal, evidence=[guest_effect(attempt_id=ATTEMPT_B)])
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("could not qualify", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        # A witness whose decoded facts disagree with the token is a completion
        # of another effect, which is refused rather than held.
        for change in ({"slot_id": "slot_other"}, {"checkpoint_ref": "cp_other"},
                       {"binding_generation": "8"}):
            with self.subTest(change=change):
                with self.assertRaises(Refusal) as caught:
                    edit_done(journal, evidence=[guest_effect(**change)])
                self.assertEqual(caught.exception.code, "FORBIDDEN")
                self.assertIn(list(change)[0], caught.exception.reason)
                self.assertEqual(len(journal.records), before)

    def test_the_approved_text_is_the_effect_the_witness_establishes(self):
        journal = self.edit_claimed()
        other = hashlib.sha256(b"another text").hexdigest()
        with self.assertRaises(Refusal) as caught:
            edit_done(journal, evidence=[guest_effect(text_sha256=other)])
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("text_sha256", caught.exception.reason)

    def test_a_recorded_completion_is_not_replayed_without_the_decoder(self):
        journal = self.edit_claimed()
        self.assertTrue(edit_done(journal)["appended"])
        journal.close()
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("inconsistent", caught.exception.reason)
        self.assertIn("verifier", caught.exception.reason)
        replayed = self.open()
        receipt_now = replayed.latest[EDIT_KEY]["commit"]["receipt"]
        self.assertEqual(receipt_now["status"], "done")
        self.assertTrue(receipt_now["evidence"][0]["bytes_base64"])
        self.assertEqual(receipt_now["evidence"][0]["sha256"],
                         hashlib.sha256(base64.b64decode(receipt_now["evidence"][0]
                                                         ["bytes_base64"])).hexdigest())


class ActivationBindingTests(JournalCase):
    """Finding 3: the token is bound to one edit activation before it is granted."""

    def test_the_first_consumption_must_be_the_bound_activation(self):
        journal = self.pinned()
        authorized(journal)
        checkpoint_done(journal)
        with self.assertRaises(Refusal) as caught:
            consume(journal, ATTEMPT_A, 19)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("bound to activation 0", caught.exception.reason)
        self.assertIsNone(journal.claims.get(step_key(RUN_ID, "edit", 19)))
        self.assertTrue(consume(journal, ATTEMPT_A, 0)["appended"])
        self.assertEqual(journal.authorizations[APPROVAL_ID]["state"], "consumed")

    def test_a_token_is_granted_only_after_its_activation_is_bound(self):
        journal = self.pinned()
        journal.append_preimage(preimage())
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(authorization("pending"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("no bound edit activation", caught.exception.reason)
        bound_record = journal.append_binding(APPROVAL_ID, approval_effect(), 0)
        self.assertEqual(bound_record["body"]["binding"]["activation"], 0)
        self.assertEqual(bound_record["body"]["binding"]["step_key"], EDIT_KEY)
        record = journal.append_authorization(authorization("pending"))
        self.assertEqual(record["body"]["authorization"]["state"], "pending")

    def test_a_binding_cannot_move_once_recorded(self):
        journal = self.pinned()
        bound(journal, activation=0)
        with self.assertRaises(Refusal) as caught:
            journal.append_binding(APPROVAL_ID, approval_effect(), 19)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("already has a bound edit activation", caught.exception.reason)
        self.assertEqual(journal.bindings[APPROVAL_ID]["activation"], 0)

    def test_the_binding_is_reapplied_at_replay(self):
        journal = self.edit_claimed()
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_consumption(APPROVAL_ID, "edit", 19, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("consumed once", caught.exception.reason)
        self.assertEqual([claim["activation"] for claim in replayed.claims[EDIT_KEY]], [0])

    def test_a_binding_without_its_preimage_is_not_found(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal.append_binding(APPROVAL_ID, "0" * 64, 0)
        self.assertEqual(caught.exception.code, "NOT_FOUND")
        self.assertIn("no recorded preimage", caught.exception.reason)


class ClaimContinuationTests(JournalCase):
    """Finding 4: a replaced attempt is history, never a continuation."""

    def claimed_draft(self, journal):
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        return journal

    def test_a_superseded_claim_is_not_a_continuation(self):
        journal = self.claimed_draft(self.pinned())
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_B)["appended"])
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_claim("draft", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("superseded by attempt %s" % ATTEMPT_B, caught.exception.reason)
        self.assertEqual([claim["attempt_id"] for claim in replayed.claims[DRAFT_KEY]],
                         [ATTEMPT_A, ATTEMPT_B])

    def test_the_replaced_attempt_is_still_readable_as_a_record(self):
        journal = self.claimed_draft(self.pinned())
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        journal.append_claim("draft", 0, ATTEMPT_B)
        record = journal.claim_record("draft", 0, ATTEMPT_A)
        self.assertEqual(record["body"]["attempt_id"], ATTEMPT_A)
        self.assertEqual(record["body"]["step_key"], DRAFT_KEY)
        self.assertIsNone(journal.claim_record("draft", 0, "att_never_claimed"))

    def test_a_determined_claim_is_not_reopened_by_claiming_it_again(self):
        journal = self.claimed_draft(self.pinned())
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("determined never to have entered", caught.exception.reason)

    def test_the_current_claim_is_still_idempotent(self):
        journal = self.claimed_draft(self.pinned())
        before = len(journal.records)
        again = journal.append_claim("draft", 0, ATTEMPT_A)
        self.assertFalse(again["appended"])
        self.assertEqual(again["record"]["body"]["attempt_id"], ATTEMPT_A)
        self.assertEqual(len(journal.records), before)


class UnresolvedSuccessorTests(JournalCase):
    """Finding 5: an unverified answer commits neither half of the commit."""

    def test_an_unresolved_commit_carries_no_destination(self):
        empty = commit(receipt=receipt(status="reconciliation_required", delivery="withheld",
                                       answer=None, evidence=[]),
                       control_edges=[])
        self.assertEqual(check_commit(empty, graph()), [])
        with_one = commit(receipt=empty["receipt"], control_edges=[],
                          deliveries=[destination()])
        self.assertIn("unresolved-successor",
                      [code for code, _ in check_commit(with_one, graph())])
        journal = self.edit_claimed()
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(with_one)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("unresolved-successor", caught.exception.reason)
        self.assertEqual(len(journal.records), before)

    def test_an_edit_without_its_witness_commits_no_successor(self):
        stopped = variant("edit", attempt_id=ATTEMPT_A, status="stopped", delivery="withheld",
                          answer={"type": "text", "value": TEXT}, evidence=[])
        self.assertIn("receipt.evidence",
                      [code for code, _ in check_receipt(stopped, graph=graph())])
        journal = self.edit_claimed()
        # The row refuses the receipt before the commit is read, which is the
        # order the journal applies: the same record with a control edge earns
        # both refusals, and the one that names the missing witness is the row's.
        blind = commit(receipt=stopped,
                       control_edges=[{"from": "edit.done", "to": "note.start"}])
        self.assertIn("unwitnessed-successor",
                      [code for code, reasons in check_commit(blind, graph(), None)
                       for _, reasons in [(code, reasons)]]
                      if False else [code for code, _ in check_commit(blind, graph())])
        with self.assertRaises(Refusal):
            journal.append_commit(blind)


class ProjectionTerminalTests(JournalCase):
    """Finding 6: a done path and a terminal state that cannot move back."""

    def pair_graph(self):
        """A trigger, one agent and one output that consumes the answer."""
        return {
            "workflow_id": "wf_probe_pair",
            "baseRevision": None,
            "inputs": {"desk": "slot_id", "agent": "agent_id", "profile": "profile_id",
                       "note": "text"},
            "defaults": {"agent_id": {"input": "agent"}, "profile_id": {"input": "profile"}},
            "nodes": [
                {"id": "kick", "kind": "trigger", "event": "manual"},
                {"id": "draft", "kind": "agent", "instruction": "write the note"},
                {"id": "report", "kind": "output", "accepts": "text"},
            ],
            "edges": [
                {"from": "kick.ready", "to": "draft.start"},
                {"from": "draft.done", "to": "report.start"},
                {"from": "draft.answer", "to": "report.value"},
            ],
        }

    def new_journal(self, graph_object=None, supplied=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        handle = Journal.open(directory.name, verifier=SyntheticVerifier())
        self.addCleanup(handle.close)
        handle.open_run(RUN_ID, graph_object or graph(), supplied or inputs())
        return handle

    def receipt_for(self, journal, node, **over):
        """A receipt of this journal's run, for whatever graph it pinned."""
        fields = {"revision_sha256": journal.run["revision"]["revision_sha256"]}
        fields.update(over)
        return variant(node, **fields)

    def step(self, journal, node, control_edges=(), running=True, claim=True, **over):
        attempt = over.get("attempt_id")
        if claim and attempt is not None:
            journal.append_claim(node, 0, attempt)
        journal.append_commit(commit(receipt=self.receipt_for(journal, node, status="waiting",
                                                              answer=None),
                                     control_edges=[]))
        if running:
            journal.append_commit(commit(
                receipt=self.receipt_for(journal, node, attempt_id=attempt, status="running",
                                         answer=None),
                control_edges=[]))
        return journal.append_commit(commit(receipt=self.receipt_for(journal, node, **over),
                                            control_edges=list(control_edges)))

    def publish(self, journal, node, answer):
        journal.append_commit(commit(
            receipt=self.receipt_for(journal, node, status="waiting", answer=None),
            control_edges=[]))
        journal.append_commit(commit(
            receipt=self.receipt_for(journal, node, status="running", answer=None),
            control_edges=[]))
        journal.append_commit(commit(
            receipt=self.receipt_for(journal, node, status="done", answer=answer,
                                     delivery="pending"),
            control_edges=[], deliveries=[publication(node)]))
        journal.append_acknowledgement(step_key(RUN_ID, node, 0), None,
                                       publication(node), 0,
                                       evidence("admission", b"the inserted value"))
        return journal.append_commit(commit(
            receipt=self.receipt_for(journal, node, status="done", answer=answer,
                                     delivery="delivered"),
            control_edges=[], deliveries=[]))

    def test_a_skipped_activation_on_the_selected_path_is_not_a_completion(self):
        journal = self.new_journal(self.pair_graph())
        self.step(journal, "kick", [{"from": "kick.ready", "to": "draft.start"}],
                  status="done", answer=None)
        self.step(journal, "draft", [{"from": "draft.done", "to": "report.start"}],
                  attempt_id=ATTEMPT_A, status="done",
                  answer={"type": "text", "value": "the note"})
        self.step(journal, "report", running=False, status="skipped", answer=None)
        # The path the run selected reaches `report`, and a skipped activation is
        # work the run chose and did not do: no completion, no publication.
        self.assertEqual(project(journal)["state"], "running")
        self.assertEqual(project(journal)["outputs"], {})
        control = self.new_journal(self.pair_graph())
        self.step(control, "kick", [{"from": "kick.ready", "to": "draft.start"}],
                  status="done", answer=None)
        self.step(control, "draft", [{"from": "draft.done", "to": "report.start"}],
                  attempt_id=ATTEMPT_A, status="done",
                  answer={"type": "text", "value": "the note"})
        self.publish(control, "report", {"type": "text", "value": "the note landed"})
        self.assertEqual(project(control)["state"], "done")
        self.assertEqual(set(project(control)["outputs"]), {"report"})

    def test_a_skipped_activation_off_the_selected_path_is_not_an_obligation(self):
        journal = self.new_journal()
        self.step(journal, "kick", [{"from": "kick.ready", "to": "borrow.start"}],
                  status="done", answer=None)
        self.step(journal, "borrow", [{"from": "borrow.ready", "to": "draft.start"}],
                  attempt_id=ATTEMPT_A, status="done", slot_id=SLOT_ID,
                  binding_generation="7", answer={"type": "slot_id", "value": SLOT_ID})
        self.step(journal, "draft", [{"from": "draft.done", "to": "tests.start"}],
                  attempt_id=ATTEMPT_B, status="done",
                  answer={"type": "text", "value": "a release note"})
        self.step(journal, "tests", [{"from": "tests.done", "to": "gate.start"}],
                  attempt_id="att_01j9f4k2_tests", status="done",
                  answer={"type": "boolean", "value": True},
                  evidence=[executor_witness()])
        self.step(journal, "gate", [{"from": "gate.no", "to": "verdict.start"}],
                  status="done", answer=None)
        # `note` sits behind `gate.yes`, which this run never chose.
        self.step(journal, "note", running=False, status="skipped", answer=None)
        self.publish(journal, "verdict", {"type": "boolean", "value": True})
        run = project(journal)
        self.assertEqual(run["state"], "done")
        self.assertEqual(set(run["outputs"]), {"verdict"})

    def test_a_terminal_run_state_is_never_withdrawn(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, DRAFT_ATTEMPT)
        _register(journal, "draft")
        _run(journal, "draft", DRAFT_ATTEMPT)
        journal.append_commit(commit(
            receipt=variant("draft", attempt_id=DRAFT_ATTEMPT, status="failed", answer=None),
            control_edges=[]))
        states = [project(journal)["state"]]
        # The attempt may still be determined never to have entered, so no
        # terminal state has been published for the run.
        journal.append_determination(DRAFT_KEY, "draft", 0, DRAFT_ATTEMPT,
                                     nonentry_evidence("draft", DRAFT_ATTEMPT))
        states.append(project(journal)["state"])
        journal.append_claim("draft", 0, ATTEMPT_A)
        states.append(project(journal)["state"])
        self.assertEqual(states, ["running", "running", "running"])
        self.assertNotIn("failed", states)

    def test_a_definitive_failure_stays_failed(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, DRAFT_ATTEMPT)
        _register(journal, "draft")
        _run(journal, "draft", DRAFT_ATTEMPT)
        journal.append_commit(commit(
            receipt=variant("draft", attempt_id=DRAFT_ATTEMPT, status="failed", answer=None,
                            slot_id=SLOT_ID, binding_generation="7",
                            evidence=[checkpoint_evidence()]),
            control_edges=[]))
        self.assertEqual(project(journal)["state"], "failed")
        # Nothing reopens an attempt that retains effect evidence, so the run
        # keeps the terminal state it published.
        with self.assertRaises(Refusal):
            journal.append_determination(DRAFT_KEY, "draft", 0, DRAFT_ATTEMPT,
                                         nonentry_evidence("draft", DRAFT_ATTEMPT))
        self.assertEqual(project(journal)["state"], "failed")
        self.assertFalse(project(journal)["reconciliation_required"])


class VerifierIsolationTests(JournalCase):
    """Finding 2: the decoder never reaches the record the journal persists."""

    def test_a_mutating_decoder_cannot_change_the_stored_receipt(self):
        handle = Journal.open(self.root, verifier=MutatingVerifier())
        self.addCleanup(handle.close)
        pin(handle)
        authorized(handle)
        stored = checkpoint_done(handle).get("record")
        self.assertTrue(stored)
        body = handle.latest[step_key(RUN_ID, CHECKPOINT_NODE, 0)]["commit"]["receipt"]
        self.assertEqual(body["evidence"][0]["kind"], "checkpoint")
        self.assertEqual(body["evidence"][0]["sha256"],
                         hashlib.sha256(base64.b64decode(
                             body["evidence"][0]["bytes_base64"])).hexdigest())
        digest = journal_module.frame_digest(stored["seq"], stored["prev"], stored["body"])
        self.assertEqual(stored["sha256"], digest)
        handle.close()

        replayed = self.open()
        receipt_now = replayed.latest[step_key(RUN_ID, CHECKPOINT_NODE, 0)]["commit"]["receipt"]
        self.assertEqual(receipt_now["status"], "done")
        self.assertEqual(receipt_now["evidence"][0]["bytes_base64"],
                         checkpoint_evidence()["bytes_base64"])

    def test_a_mutating_decoder_cannot_change_the_witness(self):
        handle = Journal.open(self.root, verifier=MutatingVerifier())
        self.addCleanup(handle.close)
        pin(handle)
        claimed_edit(handle)
        _register(handle, "edit")
        _run(handle, "edit", ATTEMPT_A)
        self.assertTrue(edit_done(handle)["appended"])
        body = handle.latest[EDIT_KEY]["commit"]["receipt"]
        self.assertEqual(body["evidence"][0]["kind"], "effect")
        self.assertEqual(body["evidence"][0]["sha256"],
                         hashlib.sha256(base64.b64decode(
                             body["evidence"][0]["bytes_base64"])).hexdigest())
        handle.close()
        replayed = self.open()
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")

    def test_a_statement_the_service_cannot_answer_is_a_typed_refusal(self):
        class Opaque(SyntheticVerifier):
            def effect_witness(self, item, binding):
                return {"effect_sha256": 1.5}

        handle = Journal.open(self.root, verifier=Opaque())
        self.addCleanup(handle.close)
        pin(handle)
        claimed_edit(handle)
        _register(handle, "edit")
        _run(handle, "edit", ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            edit_done(handle)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("is not a statement", caught.exception.reason)
        # The member that failed the shape check is a value the decoded payload
        # chose, so the public reason names the statement it wanted and not the
        # member the decoder offered.
        self.assertNotIn("effect_sha256", caught.exception.reason)


class DiagnosticHygieneTests(JournalCase):
    """Finding 7: a malformed input earns a typed, redacted refusal."""

    def test_an_undeclared_key_with_an_uncanonical_value_is_counted(self):
        journal = self.open()
        supplied = dict(inputs())
        supplied["private-marker"] = 1.5
        with self.assertRaises(Refusal) as caught:
            journal.open_run(RUN_ID, graph(), supplied)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertIn("1 undeclared member", caught.exception.reason)
        self.assertNotIn("private-marker", caught.exception.reason)
        self.assertNotIn("1.5", caught.exception.reason)

    def test_a_deeply_nested_undeclared_value_is_counted(self):
        journal = self.open()
        supplied = dict(inputs())
        deep = "leaf"
        for _ in range(200):
            deep = [deep]
        supplied["private-marker"] = deep
        with self.assertRaises(Refusal) as caught:
            journal.open_run(RUN_ID, graph(), supplied)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertIn("1 undeclared member", caught.exception.reason)
        self.assertNotIn("private-marker", caught.exception.reason)

    def test_a_deep_record_is_refused_with_typed_diagnostics(self):
        deep = "leaf"
        for _ in range(200):
            deep = [deep]
        with self.assertRaises(canonical_module.CanonicalError):
            canonical_module.jcs_bytes(deep)
        text = "[[" * 5000 + "]]" * 5000
        with self.assertRaises(canonical_module.CanonicalError):
            strict_json(text, limit=1 << 22)
        journal = self.pinned()
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(commit(control_edges=[], deliveries=[],
                                         receipt=receipt(evidence=[{
                                             "kind": "effect", "sha256": "0" * 64,
                                             "bytes_base64": "AA==", "deep": deep}])))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("canonical", caught.exception.reason)
        self.assertIn("nested deeper", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        self.assertFalse(journal.poisoned)


class RefusalBoundaryTests(JournalCase):
    """Every refusal names its code and reason, and never a raw exception."""

    def test_each_refusal_path_answers_a_code_and_a_reason(self):
        journal = self.pinned()
        cases = (
            (lambda: journal.append_authorization(authorization("pending")), "FORBIDDEN"),
            (lambda: journal.append_consumption("ap_other", "edit", 0, ATTEMPT_A), "NOT_FOUND"),
            (lambda: journal.append_binding(APPROVAL_ID, "not-a-digest", 0), "FORBIDDEN"),
            (lambda: journal.open_run(RUN_ID, graph(), inputs()), "FORBIDDEN"),
            (lambda: journal.append_claim("edit", 1, ATTEMPT_A), "FORBIDDEN"),
        )
        for call, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(Refusal) as caught:
                    call()
                self.assertEqual(caught.exception.code, code)
                self.assertTrue(caught.exception.reason.strip())
                refusal = caught.exception.as_error()
                self.assertEqual(set(refusal), {"code", "reason", "retry_after",
                                                "next_command"})
                self.assertIsNone(refusal["retry_after"])
                self.assertIsNone(refusal["next_command"])

    def test_a_prior_revision_journal_is_refused_rather_than_adopted(self):
        """A consumption recorded without its binding is not replayable.

        The previous revision of this library wrote ``consumption`` records with
        no ``binding`` record before them. Adopting one would adopt a claim
        nothing bound to an activation, so the open refuses with a typed code
        instead of guessing the missing record.
        """
        journal = self.pinned()
        journal.close()
        path = self.root / "journal.jsonl"
        legacy = {"run_id": RUN_ID, "node_id": "edit", "activation": 0,
                  "step_key": EDIT_KEY, "attempt_id": ATTEMPT_A}
        body = {"kind": "consumption",
                "authorization": {"run_id": RUN_ID, "approval_id": APPROVAL_ID,
                                  "effect_sha256": approval_effect(), "state": "consumed",
                                  "step_key": EDIT_KEY, "attempt_id": ATTEMPT_A},
                "claim": legacy}
        head = [line for line in path.read_bytes().split(b"\n") if line]
        prev = strict_json(head[-1])["sha256"] if head else "0" * 64
        record = {"seq": len(head) + 1, "prev": prev, "body": body}
        record["sha256"] = canonical_digest({"seq": record["seq"], "prev": prev, "body": body})
        with open(path, "ab") as handle:
            handle.write(jcs_bytes(record) + b"\n")
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("inconsistent", caught.exception.reason)


# The one guard the claim-continuation control removes: both refusals of the
# recorded-claim branch, which answer a caller that reads its own old success as
# permission to dispatch again.
CONTINUATION_GUARD = (
    '                if latest["attempt_id"] != attempt_id:\n'
    '                    raise Refusal("FORBIDDEN",\n'
    '                                  "attempt %s of %s was superseded by attempt %s; reconcile the "\n'
    '                                  "key before any handoff, and read the replaced attempt with "\n'
    '                                  "claim_record rather than dispatching it again"\n'
    '                                  % (attempt_id, key, latest["attempt_id"]))\n'
    '                if (key, attempt_id) in self._determinations:\n'
    '                    raise Refusal("FORBIDDEN",\n'
    '                                  "attempt %s of %s was determined never to have entered the "\n'
    '                                  "sender, so it is not dispatched again; claim a new attempt "\n'
    '                                  "under the same key" % (attempt_id, key))')


class MutationControlTests(JournalCase):
    """Three negative controls: one guard removed, one observable difference."""

    def load(self, name, old, new):
        path = Path(journal_module.__file__)
        source = path.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, "the mutant marker is not unique")
        module = types.ModuleType("metaviewer_agents.workflow_run._" + name)
        module.__package__ = "metaviewer_agents.workflow_run"
        module.__file__ = str(path)
        exec(compile(source.replace(old, new), str(path), "exec"), module.__dict__)
        return module

    def test_the_witness_qualification_is_load_bearing(self):
        journal = self.edit_claimed()
        with self.assertRaises(Refusal) as caught:
            edit_done(journal, evidence=[authorization_bytes()])
        self.assertEqual(caught.exception.code, "HOLD")

        mutant = self.load("journal_trusting_witnesses",
                           "        self._qualified_witness(receipt, token, preimage, witnesses)",
                           "        pass")
        with tempfile.TemporaryDirectory() as directory:
            trusting = mutant.Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(trusting)
                claimed_edit(trusting)
                _register(trusting, "edit")
                _run(trusting, "edit", ATTEMPT_A)
                self.assertTrue(edit_done(trusting, evidence=[authorization_bytes()])
                                ["appended"])
                self.assertEqual(trusting.latest[EDIT_KEY]["commit"]["receipt"]["status"],
                                 "done")
            finally:
                trusting.close()

    def test_the_activation_binding_is_load_bearing(self):
        journal = self.pinned()
        authorized(journal)
        checkpoint_done(journal)
        with self.assertRaises(Refusal) as caught:
            consume(journal, ATTEMPT_A, 19)
        self.assertIn("bound to activation 0", caught.exception.reason)

        mutant = self.load("journal_free_activations",
                           '        elif claim["step_key"] != binding["step_key"]:',
                           "        elif False:")
        with tempfile.TemporaryDirectory() as directory:
            free = mutant.Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(free)
                authorized(free)
                checkpoint_done(free)
                self.assertTrue(consume(free, ATTEMPT_A, 19)["appended"])
                claimed = free.claims[step_key(RUN_ID, "edit", 19)]
                self.assertEqual([claim["activation"] for claim in claimed], [19])
            finally:
                free.close()

    def test_the_claim_continuation_guard_is_load_bearing(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     nonentry_evidence("draft", ATTEMPT_A))
        journal.append_claim("draft", 0, ATTEMPT_B)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_A)
        self.assertIn("superseded", caught.exception.reason)

        mutant = self.load("journal_reviving_claims", CONTINUATION_GUARD, "                pass")
        with tempfile.TemporaryDirectory() as directory:
            reviving = mutant.Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(reviving)
                reviving.append_claim("draft", 0, ATTEMPT_A)
                _register(reviving, "draft")
                _run(reviving, "draft", ATTEMPT_A)
                reviving.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                              nonentry_evidence("draft", ATTEMPT_A))
                reviving.append_claim("draft", 0, ATTEMPT_B)
                revived = reviving.append_claim("draft", 0, ATTEMPT_A)
                self.assertFalse(revived["appended"])
                self.assertEqual(revived["record"]["body"]["attempt_id"], ATTEMPT_A)
            finally:
                reviving.close()


if __name__ == "__main__":
    unittest.main()
