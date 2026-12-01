"""Round-seven probe: the sixth review's two high findings and its medium.

Self-contained on purpose. It imports only names the library published before
round six and builds its own graph, receipts, preimage and verifier, so the same
file runs against the parent commit and against the fix. That is what makes the
pair a measurement rather than a claim::

    git archive 2c934944fc65774cf00a741f5c9475a32af3f784 agents/metaviewer_agents \\
        | tar -x -C target/probe-parent-r8

    mkdir -p target/probe-parent-r8/agents/tests/fixtures
    cp agents/tests/test_workflow_run_round7.py target/probe-parent-r8/agents/tests/
    cp agents/tests/fixtures/workflow_run_parent_r5.jsonl \\
       agents/tests/fixtures/workflow_run_parent_r6_nonentry.jsonl \\
       agents/tests/fixtures/workflow_run_parent_r6_inconclusive.jsonl \\
        target/probe-parent-r8/agents/tests/fixtures/

    python3 -B -m unittest target/probe-parent-r8/agents/tests/test_workflow_run_round7.py   # rc 1
    python3 -B -m unittest agents/tests/test_workflow_run_round7.py                          # rc 0

The three fixtures are the parent libraries' own bytes, not bytes this file
composes. ``workflow_run_parent_r5.jsonl`` is the 1154c5d8 history round six
already used; the two ``_r6`` journals were written by
``615ad128dcc00b258d83bb9509394420a1aba8cc`` with this script and its package on
the path (no placeholder, no hand-written frame)::

    journal = Journal.create(root, verifier=Decoder())
    journal.open_run(RUN_ID, graph(), inputs())
    journal.append_claim("draft", 0, ATTEMPT_A)
    journal.append_commit(commit(receipt=receipt(status="waiting", attempt_id=None)))
    journal.append_commit(commit(receipt=receipt(status="running")))
    journal.append_commit(commit(receipt=receipt(status=RETAINED_STATUS,
                                                 evidence=[nonentry_evidence(RETAINED_VERDICT)])))
    journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                 nonentry_evidence("never_entered"))

``RETAINED_STATUS``/``RETAINED_VERDICT`` are ``failed``/``never_entered`` for
``workflow_run_parent_r6_nonentry.jsonl`` - the history the review measured - and
``running``/``unresolved`` for ``workflow_run_parent_r6_inconclusive.jsonl``,
whose retained executor record establishes neither answer.

Each class names one finding and changes one variable against a positive control
in the same case. The last class holds the mutation negative controls: each loads
a copy of the module it targets with one guard removed - one marker, nothing
else - and shows that the assertion the real case makes is exactly the one that
fails without it.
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
    Journal,
    Reconciler,
    Refusal,
    Verifier,
    effect_sha256,
    jcs_bytes,
    project,
    revision_sha256,
    step_key,
    strict_json,
)
from metaviewer_agents.workflow_run import journal as journal_module  # noqa: E402

RUN_ID = "run_01j9f4k2"
AGENT_ID = "agent_editor"
PROFILE_ID = "perfil2-qemu"
SLOT_ID = "slot_7d1c"
CHECKPOINT_REF = "cp_4b90"
FIXTURE_REF = "fixture_guest_edit"
TEXT = "append the release note to the guest buffer\n"
ASSET_SHA256 = "3f8a" * 16
APPROVAL_ID = "ap_01j9f4k2"
CHECKPOINT_NODE = "snap"
CHECKPOINT_ATTEMPT = "att_01j9f4k2_cp"
ATTEMPT_A = "att_01j9f4k2_a"
ATTEMPT_B = "att_01j9f4k2_b"
EDIT_KEY = step_key(RUN_ID, "edit", 0)
DRAFT_KEY = step_key(RUN_ID, "draft", 0)
# The second activation of the draft node: the key a receipt carries when the
# same node runs again, and the one a lookup by node id loses.
ACTIVATION_ONE = step_key(RUN_ID, "draft", 1)
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")
# Repeated here rather than imported so the file also runs against the parent.
EFFECT_WITNESS_FIELDS = ("attempt_id", "binding_generation", "checkpoint_ref",
                         "effect_sha256", "slot_id", "text_sha256")
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PARENT_R5 = FIXTURES / "workflow_run_parent_r5.jsonl"
PARENT_R6_NONENTRY = FIXTURES / "workflow_run_parent_r6_nonentry.jsonl"
PARENT_R6_INCONCLUSIVE = FIXTURES / "workflow_run_parent_r6_inconclusive.jsonl"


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


def checkpoint_envelope(**over):
    base = dict(preimage(), kind="checkpoint", checkpoint_node_id=CHECKPOINT_NODE)
    base.update(over)
    return base


def checkpoint_evidence(**over):
    return evidence("checkpoint", jcs_bytes(checkpoint_envelope(**over)))


def witness_envelope(**over):
    base = {"kind": "effectwitness", "run_id": RUN_ID, "revision_sha256": revision_digest(),
            "node_id": "edit", "step_key": EDIT_KEY, "attempt_id": ATTEMPT_A, "activation": 0,
            "effect_sha256": approval_effect(),
            "text_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
            "checkpoint_ref": CHECKPOINT_REF, "slot_id": SLOT_ID, "binding_generation": "7"}
    base.update(over)
    return base


def guest_effect(**over):
    return evidence("effect", jcs_bytes(witness_envelope(**over)))


def nonentry_evidence(node, attempt, verdict="never_entered", activation=0):
    envelope = {"kind": "nonentry", "run_id": RUN_ID, "revision_sha256": revision_digest(),
                "node_id": node, "activation": activation, "attempt_id": attempt,
                "verdict": verdict}
    return evidence("executor", jcs_bytes(envelope))


def opaque_executor():
    """An executor record this decoder cannot qualify: neither answer."""
    return evidence("executor", b"retained executor verdict: exit 0")


def receipt(**over):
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


def authorize(journal):
    journal.append_preimage(preimage())
    journal.append_binding(APPROVAL_ID, approval_effect(), 0)
    journal.append_authorization(authorization("pending"))
    return journal.append_authorization(authorization("authorized"))


def authorization(state="pending", **over):
    base = {"run_id": RUN_ID, "approval_id": APPROVAL_ID, "effect_sha256": approval_effect(),
            "state": state, "step_key": None, "attempt_id": None}
    if state == "consumed":
        base["step_key"] = EDIT_KEY
        base["attempt_id"] = ATTEMPT_A
    base.update(over)
    return base


def checkpoint_done(journal, attempt=CHECKPOINT_ATTEMPT):
    journal.append_claim(CHECKPOINT_NODE, 0, attempt)
    journal.append_commit(commit(
        receipt=variant(CHECKPOINT_NODE, status="waiting", attempt_id=None), control_edges=[]))
    journal.append_commit(commit(
        receipt=variant(CHECKPOINT_NODE, attempt_id=attempt, status="running"), control_edges=[]))
    return journal.append_commit(commit(
        receipt=variant(CHECKPOINT_NODE, attempt_id=attempt, status="done",
                        slot_id=SLOT_ID, binding_generation="7",
                        checkpoint_ref=CHECKPOINT_REF,
                        answer={"type": "checkpoint_ref", "value": CHECKPOINT_REF},
                        evidence=[checkpoint_evidence()]),
        control_edges=[{"from": "snap.done", "to": "edit.start"}]))


def claimed_edit(journal, attempt=ATTEMPT_A):
    authorize(journal)
    checkpoint_done(journal)
    return journal.append_consumption(APPROVAL_ID, "edit", 0, attempt)


def register(journal, node):
    return journal.append_commit(commit(
        receipt=variant(node, status="waiting", attempt_id=None), control_edges=[]))


def running(journal, node, attempt=None):
    return journal.append_commit(commit(
        receipt=variant(node, attempt_id=attempt, status="running"), control_edges=[]))


def finish(journal, node, attempt=None, status="failed", evidence_items=None,
           control_edges=(), **over):
    fields = {"attempt_id": attempt, "status": status, "answer": None,
              "evidence": list(evidence_items or [])}
    fields.update(over)
    return journal.append_commit(commit(
        receipt=variant(node, **fields), control_edges=list(control_edges)))


def install(directory, fixture, frames=None):
    """Copy one parent journal - or a prefix of it - into a private run directory.

    A prefix of a chained journal is itself a valid journal: every frame names the
    one before it and the first names the genesis digest. Cutting the fixture is
    how "the same history before its last record" is reproduced without inventing
    bytes the parent never wrote.
    """
    root = Path(directory)
    payload = fixture.read_bytes()
    if frames is not None:
        payload = b"\n".join(payload.splitlines()[:frames]) + b"\n"
    (root / "journal.jsonl").write_bytes(payload)
    (root / "owner.lock").write_bytes(b"")
    for name in ("journal.jsonl", "owner.lock"):
        os.chmod(root / name, 0o600)
    return root


def load_module(name, module, old, new):
    """Load a copy of one library module with one marker replaced.

    The control is the module the library ships, not a reimplementation of it:
    one marker changes and everything else - imports, records, refusals - is the
    code under test.
    """
    return load_mutant(name, module, ((old, new),))


def load_mutant(name, module, replacements):
    """Load a copy of one module with the markers of one experiment replaced.

    More than one marker only where the history the case needs is one the shipped
    rule no longer admits: the record has to be writable before the marker it
    exercises can be read, and both markers belong to the same history.
    """
    path = Path(module.__file__)
    source = path.read_text(encoding="utf-8")
    for old, new in replacements:
        if source.count(old) != 1:
            raise AssertionError("the mutant marker is not unique in %s" % path.name)
        source = source.replace(old, new)
    mutant = types.ModuleType("metaviewer_agents.workflow_run._" + name)
    mutant.__package__ = "metaviewer_agents.workflow_run"
    mutant.__file__ = str(path)
    exec(compile(source, str(path), "exec"), mutant.__dict__)
    return mutant


class JournalCase(unittest.TestCase):
    """One private run directory per case, exactly as the library expects."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def open(self):
        handle = Journal.open(self.root, verifier=SyntheticVerifier())
        self.addCleanup(handle.close)
        return handle

    def replay(self, fixture, frames=None):
        install(self.directory.name, fixture, frames)
        return self.open()

    def pinned(self):
        return pin(self.open())


class ParentEntryEvidenceTests(JournalCase):
    """Finding 6.1: entry is what the bytes prove, not what the evidence is called."""

    def test_the_parent_non_entry_determination_replays(self):
        journal = self.replay(PARENT_R6_NONENTRY)
        self.assertEqual(len(journal.records), 6)
        self.assertEqual([record["body"]["kind"] for record in journal.records],
                         ["run", "claim", "commit", "commit", "commit", "determination"])
        # The determination the parent wrote and fsynced is adopted: the attempt
        # it names is resolved, and no projection of the history refuses it.
        self.assertIn((DRAFT_KEY, ATTEMPT_A), journal.determinations)
        self.assertEqual(journal.snapshot().unresolved, {})
        run = project(journal)
        self.assertFalse(run["reconciliation_required"])
        self.assertFalse(journal.run_record()["reconciliation_required"])

    def test_the_same_history_before_the_determination_is_a_replaceable_failure(self):
        journal = self.replay(PARENT_R6_NONENTRY, frames=5)
        self.assertEqual(len(journal.records), 5)
        # The retained executor record is the one that says `never_entered`, so
        # the failure is the attempt the service can still reopen: the run is not
        # terminal and both readers publish the same flag for it.
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        self.assertTrue(journal.run_record()["reconciliation_required"])

    def test_the_parent_history_with_an_inconclusive_executor_record_replays(self):
        journal = self.replay(PARENT_R6_INCONCLUSIVE)
        self.assertEqual(len(journal.records), 6)
        self.assertIn((DRAFT_KEY, ATTEMPT_A), journal.determinations)
        # The retained record establishes neither answer, so the determination is
        # what carries the fact - and refusing the history would leave the run
        # unreadable for a record the service did verify.
        self.assertFalse(project(journal)["reconciliation_required"])

    def failed_draft(self, journal, evidence_items):
        journal.append_claim("draft", 0, ATTEMPT_A)
        register(journal, "draft")
        running(journal, "draft", ATTEMPT_A)
        return finish(journal, "draft", attempt=ATTEMPT_A, status="failed",
                      evidence_items=evidence_items)

    def test_the_write_path_leaves_an_unqualified_record_to_the_service(self):
        # The decoder cannot qualify the retained executor record, so it proves
        # neither answer and blocks nothing: the determination carries its own
        # evidence, and that is what the journal verifies before reopening.
        journal = self.pinned()
        self.failed_draft(journal, [opaque_executor()])
        self.assertTrue(journal.run_record()["reconciliation_required"])
        self.assertTrue(project(journal)["reconciliation_required"])
        self.assertTrue(journal.append_determination(
            DRAFT_KEY, "draft", 0, ATTEMPT_A,
            nonentry_evidence("draft", ATTEMPT_A))["appended"])
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_B)["appended"])

    def test_a_decoded_admission_keeps_the_key_fenced(self):
        journal = self.pinned()
        self.failed_draft(journal, [nonentry_evidence("draft", ATTEMPT_A, verdict="entered")])
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         nonentry_evidence("draft", ATTEMPT_A))
        self.assertIn("places it in the sender", caught.exception.reason)
        self.assertEqual(project(journal)["state"], "failed")

    def test_a_decoded_non_entry_reopens_the_key(self):
        journal = self.pinned()
        self.failed_draft(journal, [nonentry_evidence("draft", ATTEMPT_A)])
        # The retained record *is* the non-entry record, so the determination it
        # carries is the qualification the journal asks for.
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(journal.append_determination(
            DRAFT_KEY, "draft", 0, ATTEMPT_A,
            nonentry_evidence("draft", ATTEMPT_A))["appended"])
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_B)["appended"])


class UnboundDispatchTests(JournalCase):
    """Finding 6.2: an unbound approval fences every claim path, and the plan."""

    def unbound(self):
        return self.replay(PARENT_R5)

    def test_the_recorded_claim_is_not_a_dispatch_decision_while_unbound(self):
        journal = self.unbound()
        self.assertEqual(journal.snapshot().unbound, {APPROVAL_ID: EDIT_KEY})
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("no bound edit activation", caught.exception.reason)
        # The claim the parent recorded is untouched: the refusal is a fence, not
        # a rewrite of the history that is already durable.
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[EDIT_KEY]],
                         [ATTEMPT_A])

    def test_a_replacement_attempt_is_not_admitted_while_unbound(self):
        journal = self.unbound()
        journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                     nonentry_evidence("edit", ATTEMPT_A))
        # The determination frees the key, and the fence still decides: the base
        # refused this history outright, so the adoption may not admit a dispatch
        # the base never did.
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[EDIT_KEY]],
                         [ATTEMPT_A])
        self.assertEqual([record["body"]["kind"] for record in journal.records][-1],
                         "determination")

    def test_the_plan_surfaces_the_same_hold(self):
        journal = self.unbound()
        plan = Reconciler(journal).plan(EDIT_KEY)
        self.assertEqual(plan["decision"], "reconcile")
        self.assertFalse(plan["durable"])
        self.assertEqual(plan["requires"], "binding")
        self.assertEqual(plan["attempt_id"], ATTEMPT_A)

    def test_the_repair_binding_reopens_the_original_claim_and_not_the_replacement(self):
        journal = self.unbound()
        effect = journal.authorizations[APPROVAL_ID]["effect_sha256"]
        journal.append_binding(APPROVAL_ID, effect, 0)
        self.assertEqual(journal.snapshot().unbound, {})
        # Bound and claimed, with no committed outcome yet: a reconciliation, but
        # no longer one the service owes a binding for.
        plan = Reconciler(journal).plan(EDIT_KEY)
        self.assertEqual(plan["decision"], "reconcile")
        self.assertIsNone(plan["requires"])
        # The attempt that already owns the key is answered as the record it is.
        first = journal.append_claim("edit", 0, ATTEMPT_A)
        self.assertFalse(first["appended"])
        self.assertEqual(first["record"]["body"]["claim"]["attempt_id"], ATTEMPT_A)
        # A replacement is still not dispatchable: nothing has determined that
        # the recorded attempt never entered.
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("needs the service to determine", caught.exception.reason)

    def test_the_hold_survives_a_reopen(self):
        journal = self.unbound()
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_claim("edit", 0, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertEqual(Reconciler(replayed).plan(EDIT_KEY)["requires"], "binding")

    def test_the_binding_lifts_the_hold_after_a_reopen(self):
        journal = self.unbound()
        effect = journal.authorizations[APPROVAL_ID]["effect_sha256"]
        journal.append_binding(APPROVAL_ID, effect, 0)
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.snapshot().unbound, {})
        self.assertFalse(replayed.append_claim("edit", 0, ATTEMPT_A)["appended"])
        # The claim the parent recorded still has no committed outcome, so the run
        # stays unreconciled - for the reason the records give, and no longer for
        # the binding that is now durable.
        self.assertTrue(replayed.run_record()["reconciliation_required"])
        self.assertIsNone(Reconciler(replayed).plan(EDIT_KEY)["requires"])


class ReaderAgreementTests(JournalCase):
    """Finding 6.3: the journal and the fold publish one reconciliation answer."""

    def assert_readers_agree(self, journal, expected):
        self.assertEqual(journal.run_record()["reconciliation_required"], expected)
        self.assertEqual(project(journal)["reconciliation_required"], expected)

    def legacy_history(self):
        return self.replay(PARENT_R5)

    def test_the_readers_agree_on_the_unbound_fence(self):
        journal = self.legacy_history()
        self.assert_readers_agree(journal, True)
        journal.close()
        replayed = self.open()
        self.assert_readers_agree(replayed, True)

    def test_the_readers_agree_on_a_witnessed_legacy_completion(self):
        journal = self.legacy_history()
        token = journal.authorizations[APPROVAL_ID]
        preimage_object = journal.preimages[token["effect_sha256"]]
        register(journal, "edit")
        running(journal, "edit", ATTEMPT_A)
        journal.append_commit(commit(
            receipt=receipt(attempt_id=ATTEMPT_A,
                            slot_id=preimage_object["slot_id"],
                            checkpoint_ref=preimage_object["checkpoint_ref"],
                            binding_generation=preimage_object["expected_binding_generation"],
                            evidence=[guest_effect()]),
            control_edges=[{"from": "edit.done", "to": "note.start"}]))
        # The verified guest effect is what lifts the fence, and both readers read
        # the same durable bytes: a completion the fold accepts may not leave the
        # journal reporting a reconciliation no caller can see.
        self.assertEqual(journal.snapshot().unbound, {APPROVAL_ID: EDIT_KEY})
        self.assert_readers_agree(journal, False)
        journal.close()
        replayed = self.open()
        self.assert_readers_agree(replayed, False)
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")

    def test_the_readers_agree_on_a_replaceable_failure(self):
        install(self.directory.name, PARENT_R6_NONENTRY, frames=5)
        journal = self.open()
        self.assert_readers_agree(journal, True)
        journal.close()
        replayed = self.open()
        self.assert_readers_agree(replayed, True)
        replayed.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                      nonentry_evidence("draft", ATTEMPT_A))
        self.assert_readers_agree(replayed, False)


class UndecodedEntryTests(JournalCase):
    """Finding: what a record proves is a fact about its bytes, not its opener.

    The entry verdict is derived from the retained evidence, so a reader with no
    decoder can only report that the question is open. What it may never do is
    publish the answer that ends the run: a terminal ``failed`` with the flag
    cleared, for an effect the service would then prove never happened, is a
    state the fold would have to withdraw.
    """

    def undecoded(self):
        handle = Journal.open(self.root)
        self.addCleanup(handle.close)
        return pin(handle)

    def failed_with(self, journal, evidence_items):
        journal.append_claim("draft", 0, ATTEMPT_A)
        register(journal, "draft")
        running(journal, "draft", ATTEMPT_A)
        return finish(journal, "draft", attempt=ATTEMPT_A, status="failed",
                      evidence_items=evidence_items)

    def test_a_journal_without_a_decoder_publishes_no_terminal_failure(self):
        journal = self.undecoded()
        self.failed_with(journal, [opaque_executor()])
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        self.assertTrue(journal.run_record()["reconciliation_required"])

    def test_a_journal_without_a_decoder_answers_hold_and_not_entry(self):
        journal = self.undecoded()
        self.failed_with(journal, [opaque_executor()])
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         nonentry_evidence("draft", ATTEMPT_A))
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("verifier", caught.exception.reason)
        # The bytes establish nothing, so the refusal may not claim they do.
        self.assertNotIn("reached the sender", caught.exception.reason)

    def test_the_same_bytes_answer_the_same_run_with_or_without_a_decoder(self):
        journal = self.undecoded()
        self.failed_with(journal, [opaque_executor()])
        without = project(journal)
        journal.close()
        with_decoder = project(self.open())
        self.assertEqual(without["state"], with_decoder["state"])
        self.assertEqual(without["reconciliation_required"],
                         with_decoder["reconciliation_required"])

    def test_the_decoded_answer_is_published_and_detached(self):
        journal = self.pinned()
        self.failed_with(journal, [nonentry_evidence("draft", ATTEMPT_A)])
        self.assertEqual(journal.snapshot().entry_verdicts[(DRAFT_KEY, ATTEMPT_A)],
                         "never_entered")
        state = journal.snapshot()
        state.entry_verdicts.clear()
        # A caller's copy: clearing it cannot move the fold that reads the live
        # verdict back to a settled failure.
        self.assertEqual(journal.snapshot().entry_verdicts[(DRAFT_KEY, ATTEMPT_A)],
                         "never_entered")
        self.assertTrue(project(journal)["reconciliation_required"])


class ClaimBindingTests(JournalCase):
    """Finding: one attempt id is one dispatch, under the key that names it."""

    def test_one_attempt_id_may_not_claim_a_second_effect_key(self):
        journal = self.pinned()
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 1, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn(DRAFT_KEY, caught.exception.reason)
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[DRAFT_KEY]],
                         [ATTEMPT_A])

    def test_a_replayed_history_is_decoded_against_the_key_it_carries(self):
        # A history recorded before the rule may carry one attempt id under two
        # activations. Replay may not refuse it - the bytes are durable - and the
        # decoder has to be asked about the activation the receipt's own key
        # names, or the same record answers for the wrong dispatch. Round eight
        # stores that answer with the record and reads it back instead of asking
        # again, so the decision is asserted where it is taken and again over the
        # bytes, with no decoder installed.
        owner_marker = ("        owner = self._attempt_keys.get(attempt_id)",
                        "        owner = None")
        claim_of_marker = ("""        for claim in self._claims.get(step_key, ()):
            if claim["attempt_id"] == attempt_id:
                return claim""",
                           """        for claims in self._claims.values():
            for claim in claims:
                if claim["attempt_id"] == attempt_id:
                    return claim""")
        writing = load_module("journal_any_owner", journal_module, *owner_marker)
        # The by-node lookup is only readable over a history that recorded one
        # attempt id under two keys, which is a history the owner rule no longer
        # writes: both markers belong to the same record, so both are replaced.
        by_activation = load_mutant("journal_by_activation", journal_module,
                                    (owner_marker, claim_of_marker))
        for module, activation, expected in ((writing, 1, "never_entered"),
                                            (by_activation, 0, None)):
            root = Path(self.directory.name) / ("%s_%d" % (module.__name__.rsplit("_", 1)[-1],
                                                           activation))
            os.mkdir(root, 0o700)
            seen, verdict = self.record(module, root, (ATTEMPT_A, ATTEMPT_A))
            self.assertEqual(seen, [activation])
            self.assertEqual(verdict, expected)
            # Replayed with no decoder at all: the decision the writer took is
            # the one the record carries, so a later reader cannot reconstruct
            # the other answer by asking its own.
            self.assertEqual(self.recorded(root, ATTEMPT_A), expected)

    def record(self, module, root, attempts):
        """Write one history through ``module`` and report its decision."""
        first, second = attempts
        seen = []

        class Recording(SyntheticVerifier):
            def never_entered(self, item, binding):
                seen.append(binding["activation"])
                return super().never_entered(item, binding)

        journal = module.Journal.open(root, verifier=Recording())
        try:
            pin(journal)
            journal.append_claim("draft", 0, first)
            journal.append_claim("draft", 1, second)
            journal.append_commit(commit(
                receipt=variant("draft", step_key=ACTIVATION_ONE, status="waiting",
                                attempt_id=None), control_edges=[]))
            journal.append_commit(commit(
                receipt=variant("draft", step_key=ACTIVATION_ONE, attempt_id=second,
                                status="running"), control_edges=[]))
            journal.append_commit(commit(
                receipt=variant("draft", step_key=ACTIVATION_ONE, attempt_id=second,
                                status="failed",
                                evidence=[nonentry_evidence("draft", second, activation=1)]),
                control_edges=[]))
            return seen, journal.snapshot().entry_verdicts[(ACTIVATION_ONE, second)]
        finally:
            journal.close()

    def recorded(self, root, attempt):
        """Reopen the recorded bytes with no decoder and read the decision back."""
        journal = Journal.open(root)
        try:
            return journal.snapshot().entry_verdicts[(ACTIVATION_ONE, attempt)]
        finally:
            journal.close()

    def test_the_activation_bound_is_the_one_the_receipt_names(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        journal.append_claim("draft", 1, ATTEMPT_B)
        journal.append_commit(commit(
            receipt=variant("draft", step_key=ACTIVATION_ONE, status="waiting",
                            attempt_id=None), control_edges=[]))
        journal.append_commit(commit(
            receipt=variant("draft", step_key=ACTIVATION_ONE, attempt_id=ATTEMPT_B,
                            status="failed",
                            evidence=[nonentry_evidence("draft", ATTEMPT_B, activation=1)]),
            control_edges=[]))
        self.assertEqual(journal.snapshot().entry_verdicts[(ACTIVATION_ONE, ATTEMPT_B)],
                         "never_entered")


class ReplayCostTests(unittest.TestCase):
    """Finding: neither reader may copy the journal once per record.

    The claim fence and the record check both ran a full observation scan from
    every write, so a journal the library itself allows (8 MiB) cost quadratic
    work to build and to reopen. Counting the copies is deterministic where a
    wall-clock bound is not.
    """

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def counted(self, action):
        original = journal_module.detached
        seen = [0]

        def counted(value, *args, **kwargs):
            seen[0] += 1
            return original(value, *args, **kwargs)

        journal_module.detached = counted
        try:
            action()
        finally:
            journal_module.detached = original
        return seen[0]

    def test_the_copies_grow_with_the_records_and_not_with_their_square(self):
        counts = []
        for activations in (20, 40):
            root = Path(self.directory.name) / ("run%d" % activations)
            counts.append(self.counted(lambda root=root, count=activations:
                                       self.build(root, count))
                          + self.counted(lambda root=root: self.replay(root)))
        # Copies per record is the linear answer; the quadratic one copies every
        # observation that exists so far, so doubling the journal quadruples it.
        self.assertLess(counts[1], 3 * counts[0])

    def build(self, root, activations):
        journal = Journal.create(root, verifier=SyntheticVerifier())
        try:
            pin(journal)
            for index in range(activations):
                journal.append_claim("draft", index, "att_01j9f4k2_%022d" % index)
                journal.append_commit(commit(
                    receipt=variant("draft", step_key=step_key(RUN_ID, "draft", index),
                                    status="waiting", attempt_id=None),
                    control_edges=[]))
        finally:
            journal.close()

    def replay(self, root):
        Journal.open(root, verifier=SyntheticVerifier()).close()


class MutationControlTests(unittest.TestCase):
    """Each round-seven guard is load-bearing: remove it and the case fails."""

    def load(self, name, module, old, new):
        return load_module(name, module, old, new)

    def test_the_qualified_entry_rule_is_load_bearing(self):
        # The round-six rule: every executor item is treated as proof of entry.
        # Under it an executor record nothing decoded still fences its key, and
        # the determination the service verified is refused over bytes no reader
        # placed in the sender. The rule is read twice, at the admission that
        # takes the judgement and again over the parent's own bytes, because the
        # second read is the one that adopts a history this revision did not write.
        mutant = self.load(
            "journal_kind_only_entry", journal_module,
            """            if item.get("kind") not in EXECUTOR_EVIDENCE:
                continue
            decided = self._retained_verdict(receipt, item)""",
            """            if item.get("kind") not in EXECUTOR_EVIDENCE:
                continue
            decided = ENTERED""")
        for module, refused in ((journal_module, False), (mutant, True)):
            with tempfile.TemporaryDirectory() as directory:
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    pin(journal)
                    journal.append_claim("draft", 0, ATTEMPT_A)
                    register(journal, "draft")
                    running(journal, "draft", ATTEMPT_A)
                    finish(journal, "draft", attempt=ATTEMPT_A, status="failed",
                           evidence_items=[opaque_executor()])
                    if refused:
                        with self.assertRaises(Refusal) as caught:
                            journal.append_determination(
                                DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                nonentry_evidence("draft", ATTEMPT_A))
                        self.assertIn("places it in the sender", caught.exception.reason)
                    else:
                        self.assertTrue(journal.append_determination(
                            DRAFT_KEY, "draft", 0, ATTEMPT_A,
                            nonentry_evidence("draft", ATTEMPT_A))["appended"])
                finally:
                    journal.close()
        # The replay arm: the parent recorded that determination over an executor
        # record its decoder read as non-entry, and a reader that treats every
        # executor item as proof of entry refuses its own parent's history at
        # record six instead of adopting it.
        for module, refused in ((journal_module, False), (mutant, True)):
            with tempfile.TemporaryDirectory() as directory:
                install(directory, PARENT_R6_NONENTRY)
                if refused:
                    with self.assertRaises(Refusal) as caught:
                        module.Journal.open(directory, verifier=SyntheticVerifier())
                    self.assertIn("record 6", caught.exception.reason)
                    continue
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    self.assertEqual(len(journal.records), 6)
                finally:
                    journal.close()

    def test_the_entry_witness_kind_is_load_bearing(self):
        # A guest-effect witness exists only because the sender ran the attempt,
        # so a determination over it is refused without decoding anything. Drop
        # the kind from `_entry_verdict` and the determination is admitted.
        mutant = self.load(
            "journal_kind_blind_entry", journal_module,
            "            if item.get(\"kind\") in ENTRY_EVIDENCE:",
            "            if item.get(\"kind\") in ():")
        for module, refused in ((journal_module, True), (mutant, False)):
            with tempfile.TemporaryDirectory() as directory:
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    pin(journal)
                    journal.append_claim("draft", 0, ATTEMPT_A)
                    register(journal, "draft")
                    running(journal, "draft", ATTEMPT_A)
                    finish(journal, "draft", attempt=ATTEMPT_A, status="failed",
                           evidence_items=[guest_effect()])
                    if refused:
                        with self.assertRaises(Refusal) as caught:
                            journal.append_determination(
                                DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                nonentry_evidence("draft", ATTEMPT_A))
                        self.assertIn("places it in the sender", caught.exception.reason)
                    else:
                        self.assertTrue(journal.append_determination(
                            DRAFT_KEY, "draft", 0, ATTEMPT_A,
                            nonentry_evidence("draft", ATTEMPT_A))["appended"])
                finally:
                    journal.close()

    def test_the_verified_answer_is_load_bearing(self):
        # A stop withholds a verified answer and no evidence at all, so the answer
        # is the only thing that places the attempt in the sender. Without that
        # arm the determination is admitted over an attempt that plainly ran.
        mutant = self.load(
            "journal_answer_blind_entry", journal_module,
            """        if receipt["answer"] is not None:
            return ENTERED
        verdict = None""",
            "        verdict = None")
        for module, refused in ((journal_module, True), (mutant, False)):
            with tempfile.TemporaryDirectory() as directory:
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    pin(journal)
                    journal.append_claim("draft", 0, ATTEMPT_A)
                    register(journal, "draft")
                    running(journal, "draft", ATTEMPT_A)
                    journal.append_commit(commit(
                        receipt=variant("draft", attempt_id=ATTEMPT_A, status="stopped",
                                        delivery="withheld",
                                        answer={"type": "text", "value": TEXT}),
                        control_edges=[]))
                    if refused:
                        with self.assertRaises(Refusal) as caught:
                            journal.append_determination(
                                DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                nonentry_evidence("draft", ATTEMPT_A))
                        self.assertIn("places it in the sender", caught.exception.reason)
                    else:
                        self.assertTrue(journal.append_determination(
                            DRAFT_KEY, "draft", 0, ATTEMPT_A,
                            nonentry_evidence("draft", ATTEMPT_A))["appended"])
                finally:
                    journal.close()

    def test_the_one_dispatch_rule_is_load_bearing(self):
        mutant = self.load(
            "journal_reused_attempt", journal_module,
            "        owner = self._attempt_keys.get(attempt_id)", "        owner = None")
        for module, refused in ((journal_module, True), (mutant, False)):
            with tempfile.TemporaryDirectory() as directory:
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    pin(journal)
                    self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])
                    if refused:
                        with self.assertRaises(Refusal) as caught:
                            journal.append_claim("draft", 1, ATTEMPT_A)
                        self.assertIn(DRAFT_KEY, caught.exception.reason)
                    else:
                        self.assertTrue(journal.append_claim("draft", 1, ATTEMPT_A)["appended"])
                        self.assertEqual(len(journal.snapshot().claims), 2)
                finally:
                    journal.close()

    def test_the_unbound_claim_fence_is_load_bearing(self):
        mutant = self.load(
            "journal_unfenced_unbound", journal_module,
            """            approval_id = self._unbound_approval(key)
            if approval_id is not None:""",
            """            approval_id = None
            if approval_id is not None:""")
        for module, refused in ((journal_module, True), (mutant, False)):
            with tempfile.TemporaryDirectory() as directory:
                install(directory, PARENT_R5)
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                                 nonentry_evidence("edit", ATTEMPT_A))
                    if refused:
                        with self.assertRaises(Refusal) as caught:
                            journal.append_claim("edit", 0, ATTEMPT_B)
                        self.assertEqual(caught.exception.code, "HOLD")
                        self.assertEqual(
                            [claim["attempt_id"] for claim in journal.claims[EDIT_KEY]],
                            [ATTEMPT_A])
                    else:
                        self.assertTrue(journal.append_claim("edit", 0, ATTEMPT_B)["appended"])
                        self.assertEqual(
                            [claim["attempt_id"] for claim in journal.claims[EDIT_KEY]],
                            [ATTEMPT_A, ATTEMPT_B])
                finally:
                    journal.close()


if __name__ == "__main__":
    unittest.main()
