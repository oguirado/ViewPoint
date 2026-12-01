"""Round-six probe: the fifth review's findings and the six surviving mutants.

This file is deliberately self-contained. It imports only names the library
published *before* round six and builds its own graph, receipts, preimage,
verifier and witness envelopes, so the same file runs against the parent commit
and against the fix. That is what makes the pair a measurement rather than a
claim::

    git archive 615ad128dcc00b258d83bb9509394420a1aba8cc agents/metaviewer_agents \
        | tar -x -C target/probe-parent-r6
    mkdir -p target/probe-parent-r6/agents/tests/fixtures
    cp agents/tests/test_workflow_run_round6.py target/probe-parent-r6/agents/tests/
    cp agents/tests/fixtures/workflow_run_parent_r5.jsonl \
        target/probe-parent-r6/agents/tests/fixtures/
    python3 -B -m unittest target/probe-parent-r6/agents/tests/test_workflow_run_round6.py  # rc 1
    python3 -B -m unittest agents/tests/test_workflow_run_round6.py                       # rc 0

Each class names one finding or one surviving mutant and changes one variable
against a positive control in the same case. The last classes hold the mutation
negative controls: each loads a copy of the module it targets with one guard
removed - one marker, nothing else - and shows that the assertion the real case
makes is exactly the one that fails without it.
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
from unittest import mock

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))

from metaviewer_agents.workflow_run import (  # noqa: E402
    Journal,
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
from metaviewer_agents.workflow_run import projection as projection_module  # noqa: E402
from metaviewer_agents.workflow_run import records as records_module  # noqa: E402
from metaviewer_agents.workflow_run.journal import frame_digest  # noqa: E402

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
PREIMAGE_FIELDS = ("approval_node_id", "checkpoint_ref", "edit_node_id",
                   "expected_binding_generation", "fixture_ref", "revision_sha256",
                   "run_id", "slot_id", "text_sha256")
# What the decoded guest-effect witness has to publish. Repeated here rather than
# imported so the file also runs against the parent commit.
EFFECT_WITNESS_FIELDS = ("attempt_id", "binding_generation", "checkpoint_ref",
                         "effect_sha256", "slot_id", "text_sha256")
# The journal the parent commit wrote, byte for byte, from its own library.
PARENT_JOURNAL = Path(__file__).resolve().parent / "fixtures" / "workflow_run_parent_r5.jsonl"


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


def authorization(state="pending", approval_id=APPROVAL_ID, **over):
    base = {"run_id": RUN_ID, "approval_id": approval_id, "effect_sha256": approval_effect(),
            "state": state, "step_key": None, "attempt_id": None}
    if state == "consumed":
        base["step_key"] = EDIT_KEY
        base["attempt_id"] = ATTEMPT_A
    base.update(over)
    return base


def witness_envelope(**over):
    """The synthetic statement a decoded guest-effect witness establishes."""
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


def executor_verdict():
    """The executor's own verdict, kept with the completion that reports it."""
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


def destination(target="note.value", source="edit.answer", key=None):
    node = target.split(".")[0]
    return {"source_port": source, "destination_port": target,
            "destination_step_key": key or step_key(RUN_ID, node, 0)}


def publication(node="note"):
    return {"run_id": RUN_ID, "output_node_id": node}


def checkpoint_envelope(**over):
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


def _register(journal, node):
    return journal.append_commit(commit(
        receipt=variant(node, status="waiting", attempt_id=None, answer=None),
        control_edges=[]))


def _run(journal, node, attempt=None):
    return journal.append_commit(commit(
        receipt=variant(node, status="running", attempt_id=attempt, answer=None),
        control_edges=[]))


def _finish(journal, node, attempt=None, control_edges=(), deliveries=(), **over):
    fields = {"attempt_id": attempt, "status": "done", "answer": None}
    fields.update(over)
    return journal.append_commit(commit(
        receipt=variant(node, **fields),
        control_edges=list(control_edges), deliveries=list(deliveries)))


def edit_done(journal, attempt=ATTEMPT_A, **over):
    fields = {"attempt_id": attempt, "status": "done",
              "answer": {"type": "text", "value": TEXT}, "evidence": [guest_effect()]}
    fields.update(over)
    return journal.append_commit(commit(receipt=receipt(**fields)))


def install_parent_journal(directory):
    """Copy the parent library's journal bytes into a private run directory."""
    root = Path(directory)
    (root / "journal.jsonl").write_bytes(PARENT_JOURNAL.read_bytes())
    (root / "owner.lock").write_bytes(b"")
    for name in ("journal.jsonl", "owner.lock"):
        os.chmod(root / name, 0o600)
    return root


def install_parent_prefix(directory, frames):
    """Copy the first ``frames`` records the parent library wrote.

    A prefix of a chained journal is itself a valid journal: every frame names
    the one before it and the first names the genesis digest. Cutting the fixture
    is therefore how a crash window - a token granted but never consumed - is
    reproduced without inventing bytes the parent never wrote.
    """
    root = Path(directory)
    payload = b"\n".join(PARENT_JOURNAL.read_bytes().splitlines()[:frames]) + b"\n"
    (root / "journal.jsonl").write_bytes(payload)
    (root / "owner.lock").write_bytes(b"")
    for name in ("journal.jsonl", "owner.lock"):
        os.chmod(root / name, 0o600)
    return root


def records_of(payload):
    return [strict_json(line, limit=1 << 20) for line in payload.splitlines()]


class JournalCase(unittest.TestCase):
    """One private run directory per case, exactly as the library expects."""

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


class ReenteringVerifier(SyntheticVerifier):
    """A decoder that writes to the journal that is deciding its record."""

    def __init__(self, action):
        self.action = action
        self.refusals = []

    def effect_witness(self, item, binding):
        if not self.refusals:
            self.action()
        return super().effect_witness(item, binding)


class SwallowingVerifier(ReenteringVerifier):
    """The same decoder, catching the refusal and answering anyway."""

    def effect_witness(self, item, binding):
        if not self.refusals:
            try:
                self.action()
            except Refusal as exc:
                self.refusals.append(exc)
        return super().effect_witness(item, binding)


class ValidationReentryTests(JournalCase):
    """Finding 5.1: a decoder may not write through the record it decides."""

    def setUp(self):
        super().setUp()
        self.journal = self.pinned()
        claimed_edit(self.journal)
        _register(self.journal, "edit")
        _run(self.journal, "edit", ATTEMPT_A)

    def reopen(self):
        self.journal.close()
        return self.open()

    def test_a_decoder_that_writes_is_refused_and_the_journal_is_unchanged(self):
        journal = self.journal
        verifier = ReenteringVerifier(lambda: journal.append_commit(
            commit(receipt=receipt(attempt_id=ATTEMPT_A))))
        journal.verifier = verifier
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            edit_done(journal)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("could not read that evidence", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        self.assertEqual([entry for entry in journal.commits_by_key[EDIT_KEY]
                          if entry["commit"]["receipt"]["status"] == "done"], [])
        replayed = self.reopen()
        self.assertEqual(len(replayed.records), before)
        self.assertEqual([entry for entry in replayed.commits_by_key[EDIT_KEY]
                          if entry["commit"]["receipt"]["status"] == "done"], [])

    def test_a_decoder_that_swallows_the_refusal_still_records_one_completion(self):
        journal = self.journal
        verifier = SwallowingVerifier(lambda: journal.append_commit(
            commit(receipt=receipt(attempt_id=ATTEMPT_A))))
        journal.verifier = verifier
        answer = edit_done(journal)
        self.assertTrue(answer["appended"])
        self.assertEqual(len(verifier.refusals), 1)
        self.assertEqual(verifier.refusals[0].code, "FORBIDDEN")
        completions = [entry for entry in journal.commits_by_key[EDIT_KEY]
                       if entry["commit"]["receipt"]["status"] == "done"]
        self.assertEqual(len(completions), 1)
        replayed = self.reopen()
        replay_completions = [entry for entry in replayed.commits_by_key[EDIT_KEY]
                              if entry["commit"]["receipt"]["status"] == "done"]
        self.assertEqual(len(replay_completions), 1)
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")

    def test_a_decoder_cannot_close_the_journal_it_is_deciding(self):
        journal = self.journal
        verifier = ReenteringVerifier(journal.close)
        journal.verifier = verifier
        with self.assertRaises(Refusal) as caught:
            edit_done(journal)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertFalse(journal.closed)
        journal.verifier = SyntheticVerifier()
        self.assertTrue(edit_done(journal)["appended"])

    def test_a_decoder_that_writes_during_replay_is_refused(self):
        # The fence covers the replay path as well: the decoder runs while
        # `open()` is deciding a record, and a write from there would land a
        # second frame under the sequence number the replay is reading, leaving a
        # journal no later open can adopt. The subclass below only hands the
        # decoder the handle it writes through - the live cases install the same
        # handle on `journal.verifier` - and leaves the guard itself untouched.
        box = {}

        class Capturing(Journal):
            def __init__(self, *arguments, **keywords):
                super().__init__(*arguments, **keywords)
                box["journal"] = self

        # A run directory of this case's own: the class fixture already holds the
        # writer lock of `self.root`, and the replay below needs the lock itself.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        os.chmod(root, 0o700)
        journal = pin(Journal.open(root, verifier=SyntheticVerifier()))
        claimed_edit(journal)
        expected = len(journal.records)
        journal.close()
        payload = (root / "journal.jsonl").read_bytes()

        class WritingOnReplay(SyntheticVerifier):
            def __init__(self):
                self.refusals = []

            def checkpoint_preimage(self, item, binding):
                if not self.refusals:
                    try:
                        box["journal"].append_preimage(preimage(checkpoint_ref="cp_5c61"))
                    except Refusal as exc:
                        self.refusals.append(exc)
                return super().checkpoint_preimage(item, binding)

        verifier = WritingOnReplay()
        replayed = Capturing.open(root, verifier=verifier)
        self.addCleanup(replayed.close)
        self.assertEqual(len(verifier.refusals), 1)
        self.assertEqual(verifier.refusals[0].code, "FORBIDDEN")
        self.assertIn("validating a record under its writer lock",
                      verifier.refusals[0].reason)
        self.assertEqual(len(replayed.records), expected)
        self.assertEqual([record["seq"] for record in replayed.records],
                         list(range(1, expected + 1)))
        self.assertEqual((root / "journal.jsonl").read_bytes(), payload)


class LegacyHistoryTests(JournalCase):
    """Finding 5.2: the parent library's durable history stays readable."""

    def install(self):
        root = Path(self.directory.name)
        payload = PARENT_JOURNAL.read_bytes()
        (root / "journal.jsonl").write_bytes(payload)
        (root / "owner.lock").write_bytes(b"")
        for name in ("journal.jsonl", "owner.lock"):
            os.chmod(root / name, 0o600)
        return payload

    def replay(self):
        handle = Journal.open(self.root, verifier=SyntheticVerifier())
        self.addCleanup(handle.close)
        return handle

    def test_the_fixture_is_the_complete_history_the_parent_recorded(self):
        payload = self.install()
        records = records_of(payload)
        kinds = [record["body"]["kind"] for record in records]
        self.assertEqual(kinds, ["run", "preimage", "authorization", "authorization", "claim",
                                 "commit", "commit", "commit", "consumption"])
        # The history is one unbroken chain: every frame names the one before it
        # and digests to the bytes it carries, so what replays below is the whole
        # journal and not a prefix of it.
        previous = journal_module.GENESIS
        for index, record in enumerate(records, 1):
            self.assertEqual(record["seq"], index)
            self.assertEqual(record["prev"], previous)
            self.assertEqual(record["sha256"],
                             frame_digest(record["seq"], record["prev"], record["body"]))
            previous = record["sha256"]
        self.assertNotIn("binding", kinds)

    def test_the_parent_history_replays_read_only(self):
        self.install()
        journal = self.replay()
        self.assertEqual(len(journal.records), 9)
        self.assertEqual(journal.run["run_id"], RUN_ID)
        self.assertEqual(journal.authorizations[APPROVAL_ID]["state"], "consumed")
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[EDIT_KEY]],
                         [ATTEMPT_A])
        run = project(journal)
        # Nothing establishes the activation the token was granted for, so the run
        # is readable and not reconciled: the fence is the flag.
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        self.assertEqual(journal.run_record()["reconciliation_required"], True)

    def test_the_binding_lifts_the_fence_and_the_edit_completes(self):
        self.install()
        journal = self.replay()
        self.assertTrue(project(journal)["reconciliation_required"])
        journal.append_binding(APPROVAL_ID, approval_effect(), 0)
        self.assertEqual(journal.snapshot().unbound, {})
        _register(journal, "edit")
        _run(journal, "edit", ATTEMPT_A)
        self.assertTrue(edit_done(journal)["appended"])
        self.assertFalse(project(journal)["reconciliation_required"])
        journal.close()
        replayed = self.replay()
        self.assertTrue(replayed.bindings[APPROVAL_ID]["step_key"] == EDIT_KEY)
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")
        self.assertFalse(project(replayed)["reconciliation_required"])

    def test_a_binding_recorded_after_the_consumption_cannot_move_it(self):
        self.install()
        journal = self.replay()
        with self.assertRaises(Refusal) as caught:
            journal.append_binding(APPROVAL_ID, approval_effect(), 1)
        self.assertIn("already won", caught.exception.reason)
        self.assertNotIn(EDIT_KEY, journal.bindings.get(APPROVAL_ID, {}).values())

    def test_a_fresh_token_still_needs_its_binding(self):
        # The write path is unchanged: only a *replayed* history may lack the
        # binding, and only read-only.
        journal = self.pinned()
        journal.append_preimage(preimage())
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(authorization("pending"))
        self.assertIn("has no bound edit activation", caught.exception.reason)
        self.assertEqual([record["body"]["kind"] for record in journal.records],
                         ["run", "preimage"])

    def test_a_token_appended_after_a_replay_still_needs_its_binding(self):
        # The replay path sets the same relaxed flag the write path reads, so it
        # has to be cleared before the handle is handed to a caller. Left set, a
        # token appended after a reopen would skip the binding the service owes.
        journal = self.pinned()
        journal.append_preimage(preimage())
        journal.close()
        replayed = self.open()
        self.assertEqual(len(replayed.records), 2)
        with self.assertRaises(Refusal) as caught:
            replayed.append_authorization(authorization("pending"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("has no bound edit activation", caught.exception.reason)
        self.assertEqual([record["body"]["kind"] for record in replayed.records],
                         ["run", "preimage"])

    def test_a_consumption_appended_after_a_replay_still_needs_its_binding(self):
        install_parent_prefix(self.directory.name, 4)
        journal = self.replay()
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption(APPROVAL_ID, "edit", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("has no bound edit activation", caught.exception.reason)
        self.assertEqual(len(journal.records), before)

    def test_a_repair_binding_cannot_name_another_effect_than_the_token(self):
        # The crash window between grant and consumption: the token is durable,
        # the binding the service fixes before granting it is not, and nothing
        # else fences the approval. The run is readable and not reconciled.
        install_parent_prefix(self.directory.name, 4)
        journal = self.replay()
        token = journal.authorizations[APPROVAL_ID]
        self.assertEqual(token["state"], "authorized")
        self.assertEqual(journal.snapshot().unbound, {APPROVAL_ID: None})
        self.assertTrue(journal.run_record()["reconciliation_required"])
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        # The repair may only name the effect the durable token carries: another
        # approved preimage of the same run repairs nothing and, because a
        # binding never moves again, wedges the approval for every later
        # consumption.
        foreign = preimage(checkpoint_ref="cp_9z9z")
        journal.append_preimage(foreign)
        other = effect_sha256(foreign)
        self.assertNotEqual(other, token["effect_sha256"])
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_binding(APPROVAL_ID, other, 0)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("its binding cannot name", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        self.assertEqual(journal.snapshot().unbound, {APPROVAL_ID: None})
        self.assertTrue(journal.run_record()["reconciliation_required"])
        self.assertTrue(project(journal)["reconciliation_required"])
        # The token's own effect is what lifts the fence, and only it.
        journal.append_binding(APPROVAL_ID, token["effect_sha256"], 0)
        self.assertEqual(journal.snapshot().unbound, {})
        self.assertFalse(journal.run_record()["reconciliation_required"])
        self.assertFalse(project(journal)["reconciliation_required"])

    def test_a_settled_failure_beside_the_legacy_fence_is_not_terminal(self):
        self.install()
        journal = self.replay()
        journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                     nonentry_evidence("edit", ATTEMPT_A))
        self.assertEqual(journal.snapshot().unresolved, {})
        self.assertTrue(project(journal)["reconciliation_required"])
        dispatch(journal, "tests", ATTEMPT_B)
        journal.append_commit(commit(
            receipt=variant("tests", attempt_id=ATTEMPT_B, status="failed", answer=None,
                            evidence=[executor_verdict()]),
            control_edges=[]))
        # The failure is settled, the approval is not bound: guard 11 forbids the
        # pair `failed`/`reconciliation_required: true`, so the fold publishes the
        # run it can stand behind.
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])


class FailureDispositionTests(JournalCase):
    """Finding 5.3: a settled failure and a replaceable one are told apart."""

    def failed_draft(self, journal, **evidence_over):
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        return journal.append_commit(commit(
            receipt=variant("draft", attempt_id=ATTEMPT_A, status="failed", answer=None,
                            evidence=list(evidence_over.get("evidence", []))),
            control_edges=[]))

    def test_a_failure_whose_executor_record_nothing_decoded_is_not_settled(self):
        # The retained executor record establishes neither answer: the decoder
        # cannot qualify its bytes. Nothing then accounts for the effect, so the
        # run is not terminal - it owes a reconciliation - and the key stays
        # fenced until evidence the service verifies reopens it.
        journal = self.pinned()
        self.failed_draft(journal, evidence=[executor_verdict()])
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(project(journal)["reconciliation_required"])
        journal.close()
        replayed = self.open()
        self.assertEqual(project(replayed)["state"], "running")
        self.assertTrue(project(replayed)["reconciliation_required"])
        self.assertTrue(replayed.append_determination(
            DRAFT_KEY, "draft", 0, ATTEMPT_A,
            nonentry_evidence("draft", ATTEMPT_A))["appended"])
        self.assertEqual(project(replayed)["state"], "running")
        self.assertFalse(project(replayed)["reconciliation_required"])

    def test_a_failure_without_retained_evidence_stays_replaceable(self):
        journal = self.pinned()
        self.failed_draft(journal)
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(project(journal)["reconciliation_required"])
        journal.close()
        replayed = self.open()
        self.assertEqual(project(replayed)["state"], "running")
        self.assertTrue(project(replayed)["reconciliation_required"])
        replayed.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                      nonentry_evidence("draft", ATTEMPT_A))
        self.assertEqual(project(replayed)["state"], "running")
        self.assertFalse(project(replayed)["reconciliation_required"])

    def test_a_settled_failure_beside_a_replaceable_one_is_not_terminal(self):
        # The state and the flag are one decision: a settled failure makes the
        # run terminal only while nothing else still owes a reconciliation.
        journal = self.pinned()
        dispatch(journal, "tests", ATTEMPT_B)
        self.failed_draft(journal, evidence=[evidence("effect", b"the guest moved")])
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(project(journal)["reconciliation_required"])
        journal.append_commit(commit(
            receipt=variant("tests", attempt_id=ATTEMPT_B, status="failed", answer=None,
                            evidence=[]),
            control_edges=[]))
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        journal.close()
        replayed = self.open()
        run = project(replayed)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])

    def test_the_disposition_agrees_between_the_journal_and_the_fold(self):
        # One derived answer, read in one place. Round seven split the two
        # questions the round-six tuple conflated: the kinds the sender produces
        # decide by being retained, and the executor record - the admission record
        # and the refusal record in one shape - is decided by its bytes.
        self.assertEqual(tuple(sorted(records_module.ENTRY_EVIDENCE)),
                         ("checkpoint", "effect"))
        self.assertEqual(tuple(sorted(records_module.EXECUTOR_EVIDENCE)),
                         ("executor",))
        for kind in records_module.ENTRY_EVIDENCE:
            self.setUp()
            journal = self.pinned()
            self.failed_draft(journal, evidence=[evidence(kind, b"the sender answered")])
            self.assertEqual(project(journal)["state"], "failed", kind)
            with self.assertRaises(Refusal):
                journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                             nonentry_evidence("draft", ATTEMPT_A))
        # The executor record the decoder cannot qualify establishes neither
        # answer, so it moves neither: the fold keeps the failure owed and the
        # journal lets the service's own verified evidence reopen the key.
        self.setUp()
        journal = self.pinned()
        self.failed_draft(journal, evidence=[executor_verdict()])
        self.assertEqual(project(journal)["state"], "running")
        self.assertTrue(project(journal)["reconciliation_required"])
        self.assertTrue(journal.append_determination(
            DRAFT_KEY, "draft", 0, ATTEMPT_A,
            nonentry_evidence("draft", ATTEMPT_A))["appended"])
        self.assertFalse(project(journal)["reconciliation_required"])
        # A decoded `never entered` moves both at once: the fold stops calling the
        # failure settled and the journal admits the determination it verifies.
        self.setUp()
        journal = self.pinned()
        self.failed_draft(journal, evidence=[nonentry_evidence("draft", ATTEMPT_A)])
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        self.assertTrue(journal.append_determination(
            DRAFT_KEY, "draft", 0, ATTEMPT_A,
            nonentry_evidence("draft", ATTEMPT_A))["appended"])
        self.assertEqual(project(journal)["state"], "running")
        self.assertFalse(project(journal)["reconciliation_required"])


class DecoderDiagnosticsTests(JournalCase):
    """Finding 5.4: a decoder's own message is not a public reason."""

    def claimed(self, verifier):
        handle = Journal.open(self.root, verifier=verifier)
        self.addCleanup(handle.close)
        pin(handle)
        claimed_edit(handle)
        _register(handle, "edit")
        _run(handle, "edit", ATTEMPT_A)
        return handle

    def test_a_raising_decoder_is_a_typed_refusal_without_its_message(self):
        class Raising(SyntheticVerifier):
            def effect_witness(self, item, binding):
                raise ValueError("private-marker-7319 at /home/secret/path")

        journal = self.claimed(Raising())
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            edit_done(journal)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertNotIn("private-marker-7319", caught.exception.reason)
        self.assertNotIn("/home/secret", caught.exception.reason)
        self.assertEqual(len(journal.records), before)
        self.assertEqual(journal.pending_recovery, None)

    def test_an_unexpected_member_is_not_published(self):
        class Overfull(SyntheticVerifier):
            def effect_witness(self, item, binding):
                answer = super().effect_witness(item, binding)
                if answer is not None:
                    answer["private-marker-member"] = "private-marker-value"
                return answer

        journal = self.claimed(Overfull())
        before = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            edit_done(journal)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("is not the closed statement", caught.exception.reason)
        self.assertNotIn("private-marker", caught.exception.reason)
        self.assertEqual(len(journal.records), before)

    def test_the_refused_record_leaves_a_reopenable_journal(self):
        class Raising(SyntheticVerifier):
            def effect_witness(self, item, binding):
                raise TypeError("private-marker-7319")

        journal = self.claimed(Raising())
        with self.assertRaises(Refusal):
            edit_done(journal)
        journal.close()
        replayed = self.open()
        self.assertEqual([record["body"]["kind"] for record in replayed.records],
                         ["run", "preimage", "binding", "authorization", "authorization",
                          "claim", "commit", "commit", "commit", "consumption",
                          "commit", "commit"])


class InputShapeTests(JournalCase):
    """Finding 5.5: an undeclared key is counted whatever type it has."""

    def test_mixed_type_undeclared_keys_are_counted_not_sorted(self):
        journal = self.open()
        supplied = dict(inputs())
        supplied["private-marker"] = "value"
        supplied[7] = "another"
        with self.assertRaises(Refusal) as caught:
            journal.open_run(RUN_ID, graph(), supplied)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertIn("2 undeclared member", caught.exception.reason)
        self.assertNotIn("private-marker", caught.exception.reason)
        self.assertEqual(journal.records, [])

    def test_the_refused_run_leaves_an_empty_journal(self):
        journal = self.open()
        supplied = dict(inputs())
        supplied[("tuple", 1)] = None
        with self.assertRaises(Refusal) as caught:
            journal.open_run(RUN_ID, graph(), supplied)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.records, [])
        self.assertIsNone(replayed.run)

    def test_the_declared_key_set_still_pins_a_valid_run(self):
        journal = self.open()
        pin(journal)
        self.assertEqual(journal.inputs, inputs())
        self.assertEqual([record["body"]["kind"] for record in journal.records], ["run"])


class ReserveHeadroomTests(JournalCase):
    """Mutant M02: the recovery reserve is not ordinary append budget."""

    LIMIT = 8192

    def test_the_recovery_reserve_stays_out_of_the_append_budget(self):
        journal = self.pinned()
        with mock.patch.object(journal_module, "MAX_JOURNAL_BYTES", self.LIMIT):
            journal.append_preimage(preimage())
            admitted, refusal = 0, None
            while True:
                try:
                    journal.append_claim("draft", admitted, "att_01j9f4k2_%03d" % admitted)
                except Refusal as exc:
                    refusal = exc
                    break
                admitted += 1
            self.assertGreaterEqual(admitted, 1)
            self.assertIn("leaving no room for a recovery audit", refusal.reason)
            size = os.fstat(journal.fd).st_size
            self.assertLessEqual(size, self.LIMIT - journal_module.RECOVERY_RESERVE_BYTES)

    def test_the_reserve_is_what_lets_the_recovery_audit_land(self):
        journal = self.pinned()
        with mock.patch.object(journal_module, "MAX_JOURNAL_BYTES", self.LIMIT):
            journal.append_preimage(preimage())
            admitted = 0
            while True:
                try:
                    journal.append_claim("draft", admitted, "att_01j9f4k2_%03d" % admitted)
                except Refusal:
                    break
                admitted += 1
            filled = os.fstat(journal.fd).st_size
            self.assertGreater(filled, self.LIMIT - journal_module.RECOVERY_RESERVE_BYTES - 512)
            journal.close()
            with open(self.root / "journal.jsonl", "ab") as handle:
                handle.write(b'{"seq": 99, "prev": "')
            replayed = Journal.open(self.root, verifier=SyntheticVerifier())
            self.addCleanup(replayed.close)
            with self.assertRaises(Refusal) as caught:
                replayed.append_claim("draft", admitted, "att_01j9f4k2_torn")
            self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
            record = replayed.recover()
            self.assertEqual(record["body"]["kind"], "recovery")
            self.assertLessEqual(os.fstat(replayed.fd).st_size, self.LIMIT)
            self.assertEqual(project(replayed)["state"], "running")


class PreimageRevisionTests(JournalCase):
    """Mutant M03: a preimage of another revision is a different effect."""

    def test_a_preimage_from_another_revision_is_refused(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal.append_preimage(preimage(revision_sha256="0" * 64))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("the preimage names another revision", caught.exception.reason)
        self.assertEqual(len(journal.records), 1)

    def test_the_pinned_revision_is_the_one_accepted(self):
        journal = self.pinned()
        record = journal.append_preimage(preimage())
        self.assertEqual(record["body"]["kind"], "preimage")
        self.assertEqual(len(journal.preimages), 1)


class AppliedKeyTests(JournalCase):
    """Mutant M04: an applied effect key admits no second claim."""

    def completed_draft(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        _finish(journal, "draft", attempt=ATTEMPT_A,
                control_edges=[{"from": "draft.done", "to": "tests.start"}],
                answer={"type": "text", "value": "a release note"})
        return journal

    def test_an_applied_effect_key_is_refused_after_a_reopen(self):
        journal = self.completed_draft()
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("an effect key is applied at most once", caught.exception.reason)
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("an effect key is applied at most once", caught.exception.reason)
        self.assertEqual([claim["attempt_id"] for claim in replayed.claims[DRAFT_KEY]],
                         [ATTEMPT_A])

    def test_the_first_claim_is_accepted_before_the_key_is_applied(self):
        journal = self.pinned()
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[DRAFT_KEY]],
                         [ATTEMPT_A])


class DeliveryAcknowledgementTests(JournalCase):
    """Mutant M06: a destination leaves the commit only once it is acknowledged.

    Two guards sit on that single transition and each refuses in its own words,
    so each is pinned separately: the commit-level check refuses the destination
    that leaves without its insertion, and the succession check refuses a
    ``delivered`` receipt whose pending observation never recorded one. Removing
    either leaves the other, which is exactly why the mutation survived a probe
    that only asked whether the operation was refused.
    """

    def pending_draft(self, journal):
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        held = [destination("ask.text", "draft.answer")]
        _finish(journal, "draft", attempt=ATTEMPT_A, delivery="pending",
                deliveries=held,
                control_edges=[{"from": "draft.done", "to": "tests.start"}],
                answer={"type": "text", "value": "a release note"})
        return held

    def deliver(self, journal):
        return _finish(journal, "draft", attempt=ATTEMPT_A, delivery="delivered",
                       control_edges=[{"from": "draft.done", "to": "tests.start"}],
                       answer={"type": "text", "value": "a release note"})

    def test_a_destination_leaves_the_commit_only_with_its_acknowledgement(self):
        journal = self.pinned()
        self.pending_draft(journal)
        with self.assertRaises(Refusal) as caught:
            self.deliver(journal)
        self.assertEqual(caught.exception.code, "REQUEST_ID_CONFLICT")
        self.assertIn("left the commit without an acknowledgement", caught.exception.reason)
        self.assertEqual(journal.latest[DRAFT_KEY]["commit"]["receipt"]["delivery"], "pending")

    def test_a_delivered_receipt_names_the_pending_observation_it_advances(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        _register(journal, "draft")
        _run(journal, "draft", ATTEMPT_A)
        # The attempt completed with delivery `none`, so no destination was ever
        # recorded and no insertion can excuse the later `delivered`.
        _finish(journal, "draft", attempt=ATTEMPT_A, delivery="none",
                control_edges=[{"from": "draft.done", "to": "tests.start"}],
                answer={"type": "text", "value": "a release note"})
        with self.assertRaises(Refusal) as caught:
            self.deliver(journal)
        self.assertEqual(caught.exception.code, "REQUEST_ID_CONFLICT")
        self.assertIn("a delivered receipt names the acknowledgements of the destinations its "
                      "pending observation recorded", caught.exception.reason)
        self.assertEqual(journal.latest[DRAFT_KEY]["commit"]["receipt"]["delivery"], "none")

    def test_the_acknowledged_destination_may_be_reported_delivered(self):
        journal = self.pinned()
        held = self.pending_draft(journal)
        journal.append_acknowledgement(DRAFT_KEY, ATTEMPT_A, held[0], 0,
                                       evidence("admission", b"the inserted note"))
        self.deliver(journal)
        self.assertEqual(journal.latest[DRAFT_KEY]["commit"]["receipt"]["delivery"], "delivered")


class PublicationIdentityTests(JournalCase):
    """Mutant M10: a publication names the run whose output it is."""

    def published_note(self):
        journal = self.pinned()
        _register(journal, "note")
        _run(journal, "note")
        _finish(journal, "note", delivery="pending", deliveries=[publication("note")],
                answer={"type": "text", "value": "the note landed"})
        journal.append_acknowledgement(step_key(RUN_ID, "note", 0), None,
                                       publication("note"), 0,
                                       evidence("admission", b"the inserted note"))
        return journal

    def test_a_publication_for_another_run_is_not_an_output(self):
        journal = self.published_note()
        forged = {"run_id": "run_9z9z9z9", "output_node_id": "note"}
        with self.assertRaises(Refusal) as caught:
            journal.append_acknowledgement(step_key(RUN_ID, "note", 0), None, forged, 0,
                                           evidence("admission", b"the inserted note"))
        self.assertIn("did not commit", caught.exception.reason)
        self.assertEqual(set(project(journal)["outputs"]), {"note"})

    def test_the_fold_refuses_a_publication_of_another_run(self):
        # The append boundary already refuses that forgery, so the fold's own
        # guard is exercised on the state it protects: one snapshot whose only
        # acknowledgement names another run. Removing the guard publishes the
        # foreign value as this run's output.
        journal = self.published_note()
        state = journal.snapshot()
        state.acknowledgements = {
            (step_key(RUN_ID, "note", 0), "digest"): {
                "producer_step_key": step_key(RUN_ID, "note", 0),
                "producer_attempt_id": None,
                "destination": {"run_id": "run_9z9z9z9", "output_node_id": "note"},
                "activation": 0,
                "evidence": evidence("admission", b"the inserted note"),
                "seq": 1,
            }
        }
        stand_in = types.SimpleNamespace(snapshot=lambda: state)
        self.assertEqual(project(stand_in)["outputs"], {})

    def test_the_matching_publication_is_the_output(self):
        journal = self.published_note()
        self.assertEqual(project(journal)["outputs"], {"note": {"type": "text",
                                                                "value": "the note landed"}})

    def test_the_fold_refuses_a_publication_from_a_different_output_node(self):
        journal = self.published_note()
        view = journal.snapshot()
        self.assertIn("note", projection_module.project_state(view)["outputs"])
        acknowledgement, = view.acknowledgements.values()
        acknowledgement["destination"]["output_node_id"] = "verdict"
        self.assertEqual(projection_module.project_state(view)["outputs"], {})


class PendingDeliveryCompletionTests(JournalCase):
    """Mutant M12: a completion is not finished while a destination is outstanding."""

    def publish(self, journal, node, answer):
        _register(journal, node)
        _run(journal, node)
        _finish(journal, node, delivery="pending", deliveries=[publication(node)],
                answer=answer)
        journal.append_acknowledgement(step_key(RUN_ID, node, 0), None,
                                       publication(node), 0,
                                       evidence("admission", b"the inserted value"))
        return _finish(journal, node, delivery="delivered", answer=answer)

    def step(self, journal, node, control_edges=(), running=True, claim=None,
             deliveries=(), **over):
        if claim is not None:
            journal.append_claim(node, 0, claim)
        journal.append_commit(commit(
            receipt=variant(node, status="waiting", attempt_id=None, answer=None),
            control_edges=[]))
        if running:
            journal.append_commit(commit(
                receipt=variant(node, attempt_id=claim, status="running", answer=None),
                control_edges=[]))
        return journal.append_commit(commit(
            receipt=variant(node, attempt_id=claim, **over),
            control_edges=list(control_edges), deliveries=list(deliveries)))

    def completed_path(self, journal, draft_delivery, draft_deliveries):
        self.step(journal, "kick",
                  control_edges=[{"from": "kick.ready", "to": "borrow.start"}],
                  status="done")
        self.step(journal, "borrow", claim=ATTEMPT_A, slot_id=SLOT_ID,
                  binding_generation="7",
                  control_edges=[{"from": "borrow.ready", "to": "draft.start"}],
                  status="done", answer={"type": "slot_id", "value": SLOT_ID})
        self.step(journal, "draft", claim=ATTEMPT_B, delivery=draft_delivery,
                  deliveries=draft_deliveries,
                  control_edges=[{"from": "draft.done", "to": "tests.start"}],
                  status="done", answer={"type": "text", "value": "a release note"})
        self.step(journal, "tests", claim="att_01j9f4k2_tests", evidence=[executor_verdict()],
                  control_edges=[{"from": "tests.done", "to": "gate.start"}],
                  status="done", answer={"type": "boolean", "value": True})
        self.step(journal, "gate", control_edges=[{"from": "gate.no", "to": "verdict.start"}],
                  status="done")
        # `note` sits behind `gate.yes`, which this run never chose.
        self.step(journal, "note", running=False, status="skipped")
        self.publish(journal, "verdict", {"type": "boolean", "value": True})

    def test_an_outstanding_destination_keeps_the_run_running(self):
        journal = self.pinned()
        # A data destination this run never took: `ask` sits behind `gate.yes`.
        held = [destination("ask.text", "draft.answer")]
        self.completed_path(journal, "pending", held)
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertEqual(set(run["outputs"]), {"verdict"})
        journal.close()
        replayed = self.open()
        self.assertEqual(project(replayed)["state"], "running")

    def test_the_same_path_without_the_destination_is_done(self):
        journal = self.pinned()
        self.completed_path(journal, "none", [])
        run = project(journal)
        self.assertEqual(run["state"], "done")
        self.assertEqual(set(run["outputs"]), {"verdict"})

    def test_the_selected_path_requires_its_output_to_have_published(self):
        journal = self.pinned()
        self.completed_path(journal, "none", [])
        view = journal.snapshot()
        self.assertEqual(projection_module.project_state(view)["state"], "done")
        key, = view.acknowledgements
        del view.acknowledgements[key]
        run = projection_module.project_state(view)
        self.assertEqual(run["state"], "running")
        self.assertEqual(run["outputs"], {})


class MutationControlTests(unittest.TestCase):
    """Each round-six guard is load-bearing: remove it and the case fails."""

    def load(self, name, module, old, new):
        path = Path(module.__file__)
        source = path.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, "the mutant marker is not unique")
        mutant = types.ModuleType("metaviewer_agents.workflow_run._" + name)
        mutant.__package__ = "metaviewer_agents.workflow_run"
        mutant.__file__ = str(path)
        exec(compile(source.replace(old, new), str(path), "exec"), mutant.__dict__)
        return mutant

    def test_the_validation_fence_is_load_bearing(self):
        # Control: the real module refuses the reentrant write and frames one
        # completion. The mutant only stops raising, so the decoder's own append
        # re-enters the validation that called it: the journal ends up with many
        # completions of one attempt and no longer replays.
        mutant = self.load(
            "journal_unfenced_validation", journal_module,
            """        self._fenced()
        self._validating = True""",
            "        self._validating = True")
        for module, expected in ((journal_module, 1), (mutant, 2)):
            with tempfile.TemporaryDirectory() as directory:
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    pin(journal)
                    claimed_edit(journal)
                    _register(journal, "edit")
                    _run(journal, "edit", ATTEMPT_A)
                    reentry = SwallowingVerifier(lambda: journal.append_commit(
                        commit(receipt=receipt(attempt_id=ATTEMPT_A))))
                    journal.verifier = reentry
                    self.assertTrue(edit_done(journal)["appended"])
                    done = [entry for entry in journal.commits_by_key[EDIT_KEY]
                            if entry["commit"]["receipt"]["status"] == "done"]
                    if expected == 1:
                        self.assertEqual(len(done), 1)
                        self.assertEqual([caught.code for caught in reentry.refusals],
                                         ["FORBIDDEN"])
                        self.assertIn("validating a record", reentry.refusals[0].reason)
                finally:
                    journal.close()
                if expected > 1:
                    self.assertGreater(len(done), 1)
                    with self.assertRaises(Refusal) as caught:
                        module.Journal.open(directory, verifier=SyntheticVerifier())
                    self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")

    def test_the_entry_evidence_rule_is_load_bearing(self):
        # The mutant answers the fold's question with the pre-round-seven rule: a
        # failure is settled as soon as it kept any evidence at all, so the
        # attempt the decoder proved never entered is published as the run's own
        # failure. The real fold reads the qualified verdict and keeps the key
        # owed.
        mutant = self.load(
            "projection_kind_only_disposition", projection_module,
            "        if _proves_entry(receipt, entry_verdicts):",
            "        if receipt[\"attempt_id\"] is None or receipt[\"evidence\"]:")
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal.open(directory, verifier=SyntheticVerifier())
            try:
                pin(journal)
                journal.append_claim("draft", 0, ATTEMPT_A)
                _register(journal, "draft")
                _run(journal, "draft", ATTEMPT_A)
                journal.append_commit(commit(
                    receipt=variant("draft", attempt_id=ATTEMPT_A, status="failed",
                                    answer=None,
                                    evidence=[nonentry_evidence("draft", ATTEMPT_A)]),
                    control_edges=[]))
                state = journal.snapshot()
            finally:
                journal.close()
        stand_in = types.SimpleNamespace(snapshot=lambda: state)
        self.assertEqual(project(stand_in)["state"], "running")
        self.assertTrue(project(stand_in)["reconciliation_required"])
        self.assertEqual(mutant.project(stand_in)["state"], "failed")
        self.assertFalse(mutant.project(stand_in)["reconciliation_required"])

    def test_the_legacy_fence_is_load_bearing(self):
        mutant = self.load("journal_unguarded_history", journal_module,
                           "            view.unbound = dict(self._unbound)",
                           "            view.unbound = {}")
        for module, expected in ((journal_module, True), (mutant, False)):
            with tempfile.TemporaryDirectory() as directory:
                install_parent_journal(directory)
                journal = module.Journal.open(directory, verifier=SyntheticVerifier())
                try:
                    # The recorded attempt is resolved first, so the flag below
                    # answers one question only: is this history bound?
                    journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                                 nonentry_evidence("edit", ATTEMPT_A))
                    fenced = {APPROVAL_ID: EDIT_KEY} if expected else {}
                    self.assertEqual(journal.snapshot().unbound, fenced)
                    self.assertEqual(project(journal)["reconciliation_required"], expected)
                finally:
                    journal.close()


if __name__ == "__main__":
    unittest.main()
