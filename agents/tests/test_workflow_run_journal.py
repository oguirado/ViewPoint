"""Offline unit tests for the run journal: durability, replay and at-most-once.

The four crash cases the unit requires live here - a truncated last line, a
duplicate effect key, replay idempotence and a refused second writer - beside the
fault-injected append, the rewritten-journal refusal and the privacy checks.

The round-two cases name the boundary each fix protects: the prefix is fsynced
before it is exposed, one handle serializes its own writers, a failed receipt
does not reopen its effect key, a destination is acknowledged before it is
reported delivered, and the consumption of an approval is one record with the
claim it wins.

The round-three cases close what the review found open: an edit is claimed only
by the consumption that wins it, the token and the derived maps are read through
copies, a determination needs the service to verify the non-entry it rests on, a
consumption needs the checkpoint's qualified receipt, and the recovery audit may
use the reserve it was held in.

Negative control: ``test_the_at_most_once_guard_is_load_bearing`` loads a copy of
``journal.py`` whose ``_attempt_blocker`` always answers ``None`` (one change,
nothing else) and shows the same operations that the real class refuses are
accepted by the mutant.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))
TESTS_ROOT = Path(__file__).resolve().parent
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

import workflow_run_cases as cases  # noqa: E402

from metaviewer_agents.workflow_run import Journal, Refusal, canonical_digest, step_key  # noqa: E402
from metaviewer_agents.workflow_run import journal as journal_module  # noqa: E402

EDIT_KEY = step_key(cases.RUN_ID, "edit", 0)
NOTE_KEY = step_key(cases.RUN_ID, "note", 0)
TESTS_KEY = step_key(cases.RUN_ID, "tests", 0)
DRAFT_KEY = step_key(cases.RUN_ID, "draft", 0)
SNAP_KEY = step_key(cases.RUN_ID, cases.CHECKPOINT_NODE, 0)
ATTEMPT_A = "att_01j9f4k2_a"
ATTEMPT_B = "att_01j9f4k2_b"
EDGES = [{"from": "edit.done", "to": "note.start"}]
DRAFT_DONE = [{"from": "draft.done", "to": "tests.start"}]


class JournalCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def open(self, root=None):
        handle = Journal.open(root or self.root, verifier=cases.SyntheticVerifier())
        self.addCleanup(handle.close)
        return handle

    def pinned(self, root=None):
        journal = self.open(root)
        journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
        return journal

    def claimed(self, attempt=ATTEMPT_A, root=None):
        """Pin the run and walk the Q3 order that wins the edit claim."""
        journal = self.pinned(root)
        cases.authorized_edit(journal, attempt)
        return journal

    def dispatched(self, node="draft", attempt=ATTEMPT_A, root=None):
        """Claim and complete one dispatched activation that needs no approval."""
        journal = self.pinned(root)
        journal.append_claim(node, 0, attempt)
        cases.register(journal, node)
        cases.run(journal, node, attempt)
        journal.append_commit(cases.commit(
            receipt=cases.receipt_variant(node, attempt_id=attempt, status="done",
                                          answer={"type": "text", "value": "a release note"}),
            control_edges=[{"from": "%s.done" % node, "to": "tests.start"}]))
        return journal

    def draft(self, attempt=ATTEMPT_A, root=None, status="done", evidence=None):
        """Claim, register and run the dispatched agent activation, then finish it."""
        journal = self.pinned(root)
        journal.append_claim("draft", 0, attempt)
        cases.register(journal, "draft")
        cases.run(journal, "draft", attempt)
        journal.append_commit(cases.commit(
            receipt=cases.receipt_variant(
                "draft", attempt_id=attempt, status=status,
                answer={"type": "text", "value": "a release note"} if status == "done" else None,
                evidence=list(evidence or [])),
            control_edges=list(DRAFT_DONE) if status == "done" else []))
        return journal

    def edit_commit(self, attempt=ATTEMPT_A, answer=cases.TEXT, status="done",
                    deliveries=(), control_edges=EDGES, delivery=None):
        delivered = delivery or "none"
        if status == "done" and delivery is None:
            delivered = "pending" if deliveries else "none"
        elif status == "reconciliation_required":
            delivered = "withheld"
        return cases.commit(
            receipt=cases.receipt(attempt_id=attempt, status=status, delivery=delivered,
                                  answer=None if answer is None else
                                  {"type": "text", "value": answer}),
            control_edges=[dict(edge) for edge in control_edges], deliveries=list(deliveries))

    def completed(self, journal=None, attempt=ATTEMPT_A, **over):
        journal = journal or self.claimed(attempt)
        cases.register(journal, "edit")
        cases.run(journal, "edit", attempt)
        journal.append_commit(self.edit_commit(attempt=attempt, **over))
        return journal

    def second_process(self, root):
        script = (
            "import sys\n"
            "sys.path.insert(0, %r)\n"
            "sys.path.insert(0, %r)\n"
            "from metaviewer_agents.workflow_run import Journal, Refusal\n"
            "import workflow_run_cases as cases\n"
            "try:\n"
            "    Journal.open(%r, verifier=cases.SyntheticVerifier()).close()\n"
            "except Refusal as refusal:\n"
            "    print(refusal.code)\n"
            "else:\n"
            "    print('OPENED')\n"
        ) % (str(AGENTS_ROOT), str(TESTS_ROOT), str(root))
        environment = {key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ}
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                              env=environment, check=False)


class AppendAndReplayTests(JournalCase):
    def test_a_record_appends_once_and_replays_identically(self):
        journal = self.pinned()
        record = journal.append_claim("draft", 0, ATTEMPT_A)
        self.assertTrue(record["appended"])
        self.assertEqual(record["record"]["seq"], 2)
        head = journal.head
        journal.close()

        replayed = self.open()
        self.assertEqual(len(replayed.records), 2)
        self.assertEqual(replayed.head, head)
        self.assertEqual(replayed.run, {"run_id": cases.RUN_ID,
                                        "revision": {"workflow_id": "wf_release_gate",
                                                     "revision_sha256": cases.REVISION_DIGEST}})
        self.assertEqual(replayed.unresolved, {DRAFT_KEY: ATTEMPT_A})
        self.assertEqual(replayed.inputs, cases.inputs())
        self.assertEqual(replayed.assets,
                         [{"asset_id": "asset_release_gate", "sha256": cases.ASSET_SHA256}])

    def test_the_chain_covers_every_record(self):
        journal = self.completed()
        previous = journal_module.GENESIS
        for record in journal.records:
            self.assertEqual(record["prev"], previous)
            self.assertEqual(record["sha256"],
                             journal_module.frame_digest(record["seq"], record["prev"],
                                                         record["body"]))
            previous = record["sha256"]
        self.assertEqual(previous, journal.head)

    def test_the_run_is_pinned_once_with_its_inputs_and_assets(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal.open_run("run_other", cases.graph(), cases.inputs())
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        with self.assertRaises(Refusal) as caught:
            journal.open_run("run_other", cases.graph_copy(workflow_id="wf_other"), cases.inputs())
        self.assertIn("already pins run", caught.exception.reason)

    def test_a_run_without_its_resolved_inputs_is_not_pinned(self):
        journal = self.open()
        with self.assertRaises(Refusal) as caught:
            journal.open_run(cases.RUN_ID, cases.graph(), {"desk": cases.SLOT_ID})
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        private = cases.inputs(desk="../../etc/passwd")
        with self.assertRaises(Refusal) as caught:
            journal.open_run(cases.RUN_ID, cases.graph(), private)
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertNotIn("passwd", caught.exception.reason)
        self.assertEqual(journal.records, [])

    def test_a_graph_the_validator_refuses_is_not_pinned(self):
        journal = self.open()
        broken = cases.graph_copy(nodes=[])
        with self.assertRaises(Refusal) as caught:
            journal.open_run(cases.RUN_ID, broken, cases.inputs())
        self.assertEqual(caught.exception.code, "INVALID_GRAPH")
        self.assertEqual(journal.records, [])

    def test_a_claim_must_carry_the_key_of_its_own_triple(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal._append({"kind": "claim", "run_id": cases.RUN_ID, "node_id": "edit",
                             "activation": 0, "step_key": "0" * 64,
                             "attempt_id": ATTEMPT_A})
        self.assertIn("key of its own triple", caught.exception.reason)

    def test_a_commit_must_name_a_claimed_attempt(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(self.edit_commit())
        self.assertIn("never claimed", caught.exception.reason)
        cases.register(journal, "edit")
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(self.edit_commit())
        self.assertIn("never claimed", caught.exception.reason)

    def test_a_commit_for_another_run_is_refused(self):
        journal = self.claimed()
        count = len(journal.records)
        other = cases.commit(receipt=cases.receipt(run_id="run_other"))
        with self.assertRaises(Refusal):
            journal.append_commit(other)
        self.assertEqual(len(journal.records), count)

    def test_the_first_observation_of_an_activation_is_its_registration(self):
        journal = self.claimed()
        with self.assertRaises(Refusal) as caught:
            cases.run(journal, "edit", ATTEMPT_A)
        self.assertEqual(caught.exception.code, "REQUEST_ID_CONFLICT")
        self.assertIn("not its registration", caught.exception.reason)
        cases.register(journal, "edit")
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(self.edit_commit(control_edges=EDGES))
        self.assertIn("may not become", caught.exception.reason)
        cases.run(journal, "edit", ATTEMPT_A)
        self.assertTrue(journal.append_commit(self.edit_commit(control_edges=EDGES))["appended"])

    def test_the_pinned_graph_is_an_owned_snapshot(self):
        graph = cases.graph()
        inputs = cases.inputs()
        journal = self.open()
        journal.open_run(cases.RUN_ID, graph, inputs)
        graph["workflow_id"] = "wf_other"
        graph["nodes"].append({"id": "smuggled", "kind": "trigger", "event": "manual"})
        inputs["desk"] = "slot_other"
        self.assertEqual(journal.graph["workflow_id"], "wf_release_gate")
        self.assertEqual(len(journal.graph["nodes"]), 10)
        self.assertEqual(journal.inputs, cases.inputs())
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.graph["workflow_id"], "wf_release_gate")
        self.assertEqual(replayed.inputs, cases.inputs())

    def test_a_read_never_hands_out_the_live_record(self):
        journal = self.claimed()
        record = journal.records[-1]
        record["body"]["claim"]["attempt_id"] = "att_tampered"
        self.assertEqual(journal.records[-1]["body"]["claim"]["attempt_id"], ATTEMPT_A)
        claim = journal.claims[EDIT_KEY][0]
        claim["attempt_id"] = "att_tampered"
        self.assertEqual(journal.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)
        token = journal.authorizations[cases.APPROVAL_ID]
        token["state"] = "authorized"
        self.assertEqual(journal.authorizations[cases.APPROVAL_ID]["state"], "consumed")
        journal.close()
        replayed = self.open()
        self.assertEqual(replayed.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)
        self.assertEqual(replayed.authorizations[cases.APPROVAL_ID]["state"], "consumed")


class CrashTests(JournalCase):
    def _torn(self, payload=b'{"seq": 3, "prev": "', journal=None):
        path = (journal.root if journal else self.root) / "journal.jsonl"
        with open(path, "ab") as handle:
            handle.write(payload)
        return payload

    def test_a_truncated_last_line_leaves_the_prefix_and_refuses_appends(self):
        journal = self.claimed()
        expected = len(journal.records)
        journal.close()
        tail = self._torn()

        reopened = self.open()
        self.assertEqual(len(reopened.records), expected)
        self.assertEqual(reopened.torn["bytes"], len(tail))
        self.assertEqual(reopened.torn["sha256"], hashlib.sha256(tail).hexdigest())
        self.assertEqual(reopened.unresolved, {EDIT_KEY: ATTEMPT_A})
        with self.assertRaises(Refusal) as caught:
            reopened.append_commit(self.edit_commit())
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("torn tail", caught.exception.reason)

    def test_reading_a_torn_journal_never_repairs_it(self):
        journal = self.claimed()
        expected = len(journal.records)
        journal.close()
        self._torn()
        first = self.open()
        report = dict(first.torn)
        first.close()
        second = self.open()
        self.assertEqual(second.torn, report)
        self.assertEqual(len(second.records), expected)

    def test_recovery_adopts_the_prefix_and_audits_the_dropped_bytes(self):
        journal = self.claimed()
        journal.close()
        tail = self._torn(b'{"seq": 3, "prev": "' + b"0" * 64 + b'", "body":')

        reopened = self.open()
        head_before = reopened.head
        audit = reopened.recover()["body"]
        self.assertEqual(audit["kind"], "recovery")
        self.assertEqual(audit["dropped_bytes"], len(tail))
        self.assertEqual(audit["dropped_sha256"], hashlib.sha256(tail).hexdigest())
        self.assertEqual(audit["from_head"], head_before)
        self.assertIsNone(reopened.torn)
        self.assertIsNone(reopened.pending_recovery)
        self.assertFalse(reopened.poisoned)
        self.assertFalse((self.root / journal_module.RECOVERY_INTENT).exists())

        self.completed(reopened)
        reopened.close()

        replayed = self.open()
        self.assertIsNone(replayed.torn)
        kinds = [record["body"]["kind"] for record in replayed.records]
        self.assertEqual(kinds.count("recovery"), 1)
        self.assertEqual(kinds[-1], "commit")
        self.assertGreater(kinds.index("recovery"), 1)

    def test_a_recovery_that_crashed_before_its_audit_is_completed(self):
        journal = self.claimed()
        journal.close()
        tail = self._torn(b'{"seq": 3, "prev": "' + b"0" * 64 + b'", "body":')

        reopened = self.open()
        with mock.patch.object(Journal, "_append",
                               side_effect=Refusal("UNCERTAIN_OUTCOME", "crash before audit")):
            with self.assertRaises(Refusal):
                reopened.recover()
        self.assertIsNone(reopened.torn)
        self.assertIsNotNone(reopened.pending_recovery)
        reopened.close()

        resumed = self.open()
        self.assertIsNone(resumed.torn)
        self.assertEqual(resumed.pending_recovery["dropped_bytes"], len(tail))
        with self.assertRaises(Refusal) as caught:
            resumed.append_commit(self.edit_commit())
        self.assertIn("recovery audit", caught.exception.reason)
        audit = resumed.recover()["body"]
        self.assertEqual(audit["dropped_bytes"], len(tail))
        self.assertIsNone(resumed.pending_recovery)
        resumed.close()

        settled = self.open()
        self.assertIsNone(settled.pending_recovery)
        kinds = [record["body"]["kind"] for record in settled.records]
        self.assertEqual(kinds.count("recovery"), 1)

    def test_a_recovery_that_crashed_after_its_audit_removes_the_intent(self):
        journal = self.claimed()
        journal.close()
        tail = self._torn(b'{"seq": 3, "prev": "' + b"0" * 64 + b'", "body":')

        reopened = self.open()
        with mock.patch.object(Journal, "_clear_intent", side_effect=OSError("crash before unlink")):
            with self.assertRaises(OSError):
                reopened.recover()
        self.assertTrue((self.root / journal_module.RECOVERY_INTENT).exists())
        reopened.close()

        recovered = self.open()
        self.assertIsNone(recovered.pending_recovery)
        self.assertFalse((self.root / journal_module.RECOVERY_INTENT).exists())
        kinds = [record["body"]["kind"] for record in recovered.records]
        self.assertEqual(kinds.count("recovery"), 1)
        self.assertEqual(recovered.torn, None)

    def test_a_torn_first_record_is_not_adopted(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        descriptor = os.open(root / "journal.jsonl",
                             os.O_CREAT | os.O_WRONLY | os.O_CLOEXEC, 0o600)
        try:
            payload = b'{"seq": 1, "prev": "' + b"0" * 64 + b'", "bo'
            os.write(descriptor, payload)
        finally:
            os.close(descriptor)
        journal = Journal.open(root)
        self.addCleanup(journal.close)
        self.assertEqual(journal.records, [])
        self.assertIsNone(journal.run)
        with self.assertRaises(Refusal) as caught:
            journal.recover()
        self.assertIn("precede the run pin", caught.exception.reason)
        self.assertEqual((root / "journal.jsonl").read_bytes(), payload)

    def test_recovery_refuses_a_journal_without_a_torn_tail(self):
        journal = self.claimed()
        with self.assertRaises(Refusal) as caught:
            journal.recover()
        self.assertIn("no torn tail", caught.exception.reason)

    def test_a_rewritten_journal_is_refused_rather_than_repaired(self):
        journal = self.completed()
        journal.close()
        path = self.root / "journal.jsonl"
        raw = path.read_bytes()
        records = raw.split(b"\n")
        record = records[1]
        index = record.index(b'"sha256":"') + len(b'"sha256":"')
        broken = bytearray(record)
        broken[index] = ord("0") if record[index:index + 1] != b"0" else ord("1")
        path.write_bytes(b"\n".join([records[0], bytes(broken)] + records[2:]))

        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("was rewritten", caught.exception.reason)
        self.assertEqual(path.read_bytes(), b"\n".join([records[0], bytes(broken)] + records[2:]))

    def test_a_broken_chain_is_refused(self):
        journal = self.claimed()
        journal.close()
        path = self.root / "journal.jsonl"
        lines = path.read_bytes().split(b"\n")
        lines[0] = lines[0].replace(b'"seq":1', b'"seq":7')
        path.write_bytes(b"\n".join(lines))
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertIn("numbered", caught.exception.reason)


class AtMostOnceTests(JournalCase):
    def test_replay_of_one_commit_is_idempotent(self):
        journal = self.completed()
        head = journal.head
        count = len(journal.records)
        again = journal.append_commit(self.edit_commit())
        self.assertFalse(again["appended"])
        self.assertEqual(again["record"]["seq"], count)
        self.assertEqual(journal.head, head)
        self.assertEqual(len(journal.records), count)
        journal.close()

        replayed = self.open()
        self.assertEqual(len(replayed.records), count)
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")

    def test_a_changed_payload_under_the_same_attempt_is_a_conflict(self):
        journal = self.completed()
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(self.edit_commit(answer="second"))
        self.assertEqual(caught.exception.code, "REQUEST_ID_CONFLICT")
        self.assertIn("another payload", caught.exception.reason)

    def test_duplicate_effect_key_is_refused_before_the_second_handoff(self):
        journal = self.draft()
        count = len(journal.records)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("applied at most once", caught.exception.reason)
        self.assertEqual(len(journal.records), count)

    def test_an_edit_is_claimed_only_by_the_consumption_that_wins_it(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("only by the approval consumption", caught.exception.reason)
        self.assertIsNone(journal.claims.get(EDIT_KEY))
        self.assertTrue(cases.consume(journal, ATTEMPT_A)["appended"])
        self.assertEqual(journal.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)

    def test_a_second_unresolved_attempt_for_one_key_is_refused(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("unresolved attempt", caught.exception.reason)

    def test_a_failed_receipt_does_not_reopen_its_effect_key(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        journal.append_commit(cases.commit(
            receipt=cases.receipt_variant("draft", attempt_id=ATTEMPT_A, status="failed",
                                          answer=None, delivery="none"),
            control_edges=[], deliveries=[]))
        journal.close()

        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("applied at most once", caught.exception.reason)
        self.assertEqual(replayed.latest[DRAFT_KEY]["commit"]["receipt"]["status"], "failed")

    def test_a_failed_receipt_that_keeps_its_effect_evidence_keeps_the_key_fenced(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        journal.append_commit(cases.commit(
            receipt=cases.receipt_variant(
                "draft", attempt_id=ATTEMPT_A, status="failed", answer=None, delivery="none",
                evidence=[cases.evidence("effect", b"the guest moved")]),
            control_edges=[], deliveries=[]))
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("draft", ATTEMPT_A))
        self.assertIn("places it in the sender", caught.exception.reason)
        journal.close()
        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            replayed.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("applied at most once", caught.exception.reason)

    def test_a_persisted_determination_reopens_a_key_that_never_entered(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("unresolved attempt", caught.exception.reason)
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     cases.nonentry_evidence("draft", ATTEMPT_A))
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_B)["appended"])
        self.assertEqual(journal.unresolved[DRAFT_KEY], ATTEMPT_B)
        journal.close()

        replayed = self.open()
        self.assertEqual(replayed.unresolved[DRAFT_KEY], ATTEMPT_B)
        self.assertIn((DRAFT_KEY, ATTEMPT_A), replayed.determinations)

    def test_a_determination_needs_authoritative_nonentry_evidence(self):
        journal = self.claimed()
        for kind in ("effect", "admission", "checkpoint"):
            with self.subTest(kind=kind):
                with self.assertRaises(Refusal) as caught:
                    journal.append_determination(EDIT_KEY, "edit", 0, ATTEMPT_A,
                                                 cases.evidence(kind, b"evidence"))
                self.assertIn("never entered", caught.exception.reason)

    def test_a_determined_attempt_admits_no_later_commit(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                     cases.nonentry_evidence("draft", ATTEMPT_A,
                                                             evidence_kind="native_refusal"))
        cases.register(journal, "draft")
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(cases.commit(
                receipt=cases.receipt_variant("draft", attempt_id=ATTEMPT_A, status="failed",
                                              answer=None, delivery="none"),
                control_edges=[], deliveries=[]))
        self.assertIn("determined never to have entered", caught.exception.reason)

    def test_durability_is_fsynced_before_the_caller_hears_about_it(self):
        journal = self.claimed()
        calls = []

        def record(descriptor):
            calls.append(descriptor)

        with mock.patch.object(journal_module.os, "fsync", side_effect=record) as patched:
            cases.register(journal, "edit")
        self.assertEqual(patched.call_count, 2)
        self.assertEqual(calls, [journal.fd, journal.dirfd])

    def test_a_failed_fsync_poisons_the_journal(self):
        journal = self.claimed()
        records = len(journal.records)
        head = journal.head
        with mock.patch.object(journal_module.os, "fsync", side_effect=OSError("storage fault")):
            with self.assertRaises(OSError):
                cases.register(journal, "edit")
        self.assertTrue(journal.poisoned)
        self.assertEqual(len(journal.records), records)
        self.assertEqual(journal.head, head)
        with self.assertRaises(Refusal) as caught:
            cases.register(journal, "edit")
        self.assertIn("poisoned", caught.exception.reason)

    def test_the_prefix_is_fsynced_before_replay_reports_it_durable(self):
        journal = self.completed()
        journal.close()
        calls = []

        with mock.patch.object(journal_module.os, "fsync",
                               side_effect=lambda descriptor: calls.append(descriptor)):
            replayed = Journal.open(self.root, verifier=cases.SyntheticVerifier())
            self.addCleanup(replayed.close)
        self.assertTrue(replayed.adopted)
        self.assertEqual(calls[:2], [replayed.fd, replayed.dirfd])
        self.assertEqual(replayed.latest[EDIT_KEY]["commit"]["receipt"]["status"], "done")

    def test_a_prefix_that_cannot_be_adopted_is_not_exposed(self):
        journal = self.completed()
        journal.close()
        with mock.patch.object(journal_module.os, "fsync", side_effect=OSError("storage fault")):
            with self.assertRaises(Refusal) as caught:
                Journal.open(self.root, verifier=cases.SyntheticVerifier())
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("durably adopted", caught.exception.reason)
        reopened = self.open()
        self.assertEqual(len(reopened.commits_by_key[EDIT_KEY]), 3)

    def test_creating_a_run_directory_syncs_its_entry_in_the_parent(self):
        markers = []
        real_mkdir = os.mkdir

        def record_mkdir(*args, **kwargs):
            markers.append("mkdir")
            return real_mkdir(*args, **kwargs)

        def record_sync(descriptor):
            markers.append("fsync")

        with mock.patch.object(journal_module.os, "mkdir", side_effect=record_mkdir):
            with mock.patch.object(journal_module.os, "fsync", side_effect=record_sync):
                journal = Journal.create(self.root / "run_01")
                self.addCleanup(journal.close)
        self.assertEqual(markers[:2], ["mkdir", "fsync"])
        self.assertGreaterEqual(markers.count("fsync"), 3)
        self.assertTrue(journal.adopted)

    def test_a_journal_at_its_byte_bound_can_be_reopened(self):
        journal = self.pinned()
        original = journal_module.MAX_JOURNAL_BYTES
        reserve = journal_module.RECOVERY_RESERVE_BYTES
        try:
            with mock.patch.object(journal_module, "MAX_JOURNAL_BYTES", 4096):
                with mock.patch.object(journal_module, "RECOVERY_RESERVE_BYTES", 1024):
                    seq = 0
                    while True:
                        seq += 1
                        try:
                            journal.append_claim("draft", seq, "att_%d" % seq)
                        except Refusal as refusal:
                            self.assertIn("recovery audit", refusal.reason)
                            break
                    self.assertGreaterEqual(seq, 2)
                    self.assertFalse(journal.poisoned)
        finally:
            journal_module.MAX_JOURNAL_BYTES = original
            journal_module.RECOVERY_RESERVE_BYTES = reserve
        journal.close()
        replayed = self.open()
        self.assertEqual(len(replayed.records), len(journal.records))
        self.assertIsNone(replayed.torn)


class DeliveryAcknowledgementTests(JournalCase):
    def prepare(self, journal):
        """Commit the pending fan-out of the pinned script before any insertion."""
        journal.append_claim("tests", 0, "att_tests")
        cases.register(journal, "tests")
        cases.run(journal, "tests", "att_tests")
        destinations = [cases.destination("gate.value", "tests.passed"),
                        cases.destination("verdict.value", "tests.passed")]
        pending = cases.receipt_variant("tests", attempt_id="att_tests", status="done",
                                        answer={"type": "boolean", "value": True},
                                        delivery="pending",
                                        evidence=[cases.executor_evidence()])
        journal.append_commit(cases.commit(
            receipt=pending,
            control_edges=[{"from": "tests.done", "to": "gate.start"}],
            deliveries=destinations))
        return destinations

    def deliver(self, journal):
        delivered = cases.receipt_variant("tests", attempt_id="att_tests", status="done",
                                          answer={"type": "boolean", "value": True},
                                          delivery="delivered",
                                          evidence=[cases.executor_evidence()])
        return journal.append_commit(cases.commit(
            receipt=delivered,
            control_edges=[{"from": "tests.done", "to": "gate.start"}], deliveries=[]))

    def test_a_destination_is_acknowledged_before_it_is_reported_delivered(self):
        journal = self.claimed()
        destinations = self.prepare(journal)
        with self.assertRaises(Refusal) as caught:
            self.deliver(journal)
        self.assertIn("unacknowledged", caught.exception.reason)
        journal.close()

        replayed = self.open()
        with self.assertRaises(Refusal) as caught:
            self.deliver(replayed)
        self.assertIn("unacknowledged", caught.exception.reason)
        replayed.append_acknowledgement(TESTS_KEY, "att_tests", destinations[0], 0,
                                        cases.evidence("admission", b"gate value inserted"))
        with self.assertRaises(Refusal) as caught:
            self.deliver(replayed)
        self.assertIn("unacknowledged", caught.exception.reason)
        replayed.append_acknowledgement(TESTS_KEY, "att_tests", destinations[1], 0,
                                        cases.evidence("admission", b"verdict value inserted"))
        self.assertTrue(self.deliver(replayed)["appended"])
        self.assertEqual(len(replayed.acknowledgements), 2)
        replayed.close()

        third = self.open()
        self.assertEqual(third.latest[TESTS_KEY]["commit"]["receipt"]["delivery"], "delivered")
        self.assertEqual(len(third.acknowledgements), 2)

    def test_a_delivered_receipt_without_a_pending_observation_is_refused(self):
        journal = self.claimed()
        cases.register(journal, "edit")
        cases.run(journal, "edit", ATTEMPT_A)
        journal.append_commit(self.edit_commit(control_edges=EDGES, deliveries=()))
        delivered = cases.commit(
            receipt=cases.receipt(attempt_id=ATTEMPT_A, delivery="delivered",
                                  answer={"type": "text", "value": cases.TEXT}),
            control_edges=EDGES, deliveries=[])
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(delivered)
        self.assertIn("acknowledgements", caught.exception.reason)

    def test_the_chosen_control_edges_of_an_attempt_are_committed_once(self):
        journal = self.claimed()
        cases.register(journal, "edit")
        cases.run(journal, "edit", ATTEMPT_A)
        destination = cases.destination("note.value")
        journal.append_commit(self.edit_commit(control_edges=EDGES,
                                               deliveries=[destination]))
        journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A, destination, 0,
                                       cases.evidence("admission", b"inserted"))
        moved = cases.commit(
            receipt=cases.receipt(attempt_id=ATTEMPT_A, delivery="delivered",
                                  answer={"type": "text", "value": cases.TEXT}),
            control_edges=[], deliveries=[])
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(moved)
        self.assertIn("control-edges", caught.exception.reason)

    def test_the_selected_outcome_of_a_condition_is_committed_once(self):
        journal = self.claimed()
        cases.register(journal, "gate")
        cases.run(journal, "gate")
        cases.finish(journal, "gate", control_edges=[{"from": "gate.yes", "to": "ask.start"}])
        with self.assertRaises(Refusal) as caught:
            cases.finish(journal, "gate",
                         control_edges=[{"from": "gate.no", "to": "verdict.start"}])
        self.assertIn("committed once", caught.exception.reason)

    def test_an_acknowledgement_must_settle_a_committed_destination(self):
        journal = self.claimed()
        cases.register(journal, "edit")
        cases.run(journal, "edit", ATTEMPT_A)
        journal.append_commit(self.edit_commit())
        with self.assertRaises(Refusal) as caught:
            journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A,
                                           cases.destination("note.value"), 0,
                                           cases.evidence("admission", b"x"))
        self.assertIn("did not commit", caught.exception.reason)

        destination = cases.destination("note.value")
        journal.append_commit(self.edit_commit(deliveries=[destination]))
        journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A, destination, 0,
                                       cases.evidence("admission", b"x"))
        with self.assertRaises(Refusal) as caught:
            journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A, destination, 0,
                                           cases.evidence("admission", b"x"))
        self.assertIn("already acknowledged", caught.exception.reason)

    def test_an_acknowledgement_is_bound_to_the_destination_activation(self):
        wrong = cases.destination("note.value", key=step_key(cases.RUN_ID, "note", 7))
        journal = self.claimed()
        cases.register(journal, "edit")
        cases.run(journal, "edit", ATTEMPT_A)
        journal.append_commit(self.edit_commit(deliveries=[wrong]))
        with self.assertRaises(Refusal) as caught:
            journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A, wrong, 0,
                                           cases.evidence("admission", b"x"))
        self.assertIn("destination activation", caught.exception.reason)

        other = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, other, True)
        second = Journal.open(other, verifier=cases.SyntheticVerifier())
        self.addCleanup(second.close)
        second.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
        cases.authorized_edit(second, ATTEMPT_A)
        cases.register(second, "edit")
        cases.run(second, "edit", ATTEMPT_A)
        second.append_commit(self.edit_commit(deliveries=[cases.destination("note.value")]))
        second.append_acknowledgement(EDIT_KEY, ATTEMPT_A, cases.destination("note.value"), 0,
                                      cases.evidence("admission", b"x"))
        with self.assertRaises(Refusal) as caught:
            second.append_acknowledgement(EDIT_KEY, ATTEMPT_A,
                                          cases.destination("note.value"), 0,
                                          cases.evidence("admission", b"x"))
        self.assertIn("already acknowledged", caught.exception.reason)


class WriterTests(JournalCase):
    def test_a_second_writer_is_refused(self):
        journal = self.claimed()
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "BUSY")
        self.assertIn("another writer", caught.exception.reason)
        self.assertTrue(cases.register(journal, "edit")["appended"])

    def test_a_second_writer_in_another_process_is_refused(self):
        journal = self.claimed()
        result = self.second_process(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "BUSY")
        journal.close()
        result = self.second_process(self.root)
        self.assertEqual(result.stdout.strip(), "OPENED", result.stderr)

    def test_concurrent_claims_on_one_handle_serialize(self):
        journal = self.pinned()
        outcomes = []
        barrier = threading.Barrier(2)

        def claim(attempt):
            barrier.wait()
            try:
                outcomes.append(("appended", journal.append_claim("draft", 0, attempt)["appended"]))
            except Refusal as refusal:
                outcomes.append(("refused", refusal.code))

        threads = [threading.Thread(target=claim, args=(attempt,))
                   for attempt in (ATTEMPT_A, ATTEMPT_B)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
            self.assertFalse(thread.is_alive())
        self.assertEqual(sum(1 for kind, _ in outcomes if kind == "appended"), 1, outcomes)
        self.assertEqual([code for kind, code in outcomes if kind == "refused"], ["FORBIDDEN"])
        self.assertEqual(len(journal.records), 2)
        self.assertEqual(len(journal.claims[DRAFT_KEY]), 1)
        journal.close()

        replayed = self.open()
        self.assertEqual(len(replayed.records), 2)
        self.assertEqual(len(replayed.claims[DRAFT_KEY]), 1)
        previous = journal_module.GENESIS
        for record in replayed.records:
            self.assertEqual(record["prev"], previous)
            previous = record["sha256"]

    def test_concurrent_commits_on_one_handle_keep_one_chain(self):
        journal = self.claimed()
        errors = []
        barrier = threading.Barrier(2)

        answers = {"note": {"type": "text", "value": "the note"},
                   "verdict": {"type": "boolean", "value": True}}

        def commit(node, edges):
            barrier.wait()
            try:
                cases.register(journal, node)
                cases.run(journal, node)
                cases.finish(journal, node, control_edges=edges, delivery="pending",
                             deliveries=[cases.publication(node)], answer=answers[node])
            except BaseException as failure:  # noqa: BLE001 - the test asserts it did not fire
                errors.append(failure)

        # Both activations are outputs, which publish no control outcome: the
        # branch that reached them was chosen by the condition that owns it.
        threads = [threading.Thread(target=commit, args=("note", [])),
                   threading.Thread(target=commit, args=("verdict", []))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual([record["seq"] for record in journal.records],
                         list(range(1, len(journal.records) + 1)))
        # The activation binding the Q3 order records before the token is one of
        # the records the two threads append beside it.
        self.assertEqual(len(journal.records), 16)
        journal.close()
        replayed = self.open()
        self.assertEqual([record["seq"] for record in replayed.records],
                         list(range(1, 17)))

    def test_private_evidence_is_required(self):
        journal = self.claimed()
        journal.close()
        os.chmod(self.root, 0o755)
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertIn("0700", caught.exception.reason)
        os.chmod(self.root, 0o700)
        os.chmod(self.root / "journal.jsonl", 0o644)
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertIn("0600", caught.exception.reason)

    def test_a_relative_or_symlinked_directory_is_refused(self):
        with self.assertRaises(Refusal):
            Journal.open("relative/path")
        link = self.root / "link"
        os.symlink(self.root, link)
        with self.assertRaises(Refusal) as caught:
            Journal.open(link)
        self.assertIn("canonical", caught.exception.reason)

    def test_closing_releases_the_writer_lock(self):
        journal = self.claimed()
        journal.close()
        journal.close()
        self.assertTrue(journal.closed)
        reopened = Journal.open(self.root, verifier=cases.SyntheticVerifier())
        reopened.close()


class ApprovalJournalTests(JournalCase):
    def decided(self, journal):
        cases.authorize(journal)
        cases.checkpoint_done(journal)

    def test_an_authorization_requires_its_preimage(self):
        journal = self.pinned()
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(cases.authorization("pending"))
        self.assertIn("preimage is not recorded", caught.exception.reason)

    def test_a_consumed_token_is_recorded_only_with_its_claim(self):
        journal = self.pinned()
        self.decided(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(cases.authorization("consumed"))
        self.assertIn("dispatch claim it won", caught.exception.reason)
        journal.append_consumption("ap_01j9f4k2", "edit", 0, ATTEMPT_A)
        self.assertEqual(journal.authorizations["ap_01j9f4k2"]["state"], "consumed")
        self.assertEqual(journal.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)

    def test_a_consumed_token_admits_no_second_transition(self):
        journal = self.pinned()
        self.decided(journal)
        journal.append_consumption("ap_01j9f4k2", "edit", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(cases.authorization("withdrawn"))
        self.assertIn("may not become", caught.exception.reason)

    def test_a_preimage_from_another_run_or_revision_is_refused(self):
        journal = self.pinned()
        for change in ({"run_id": "run_other"},
                       {"revision_sha256": "0" * 64},
                       {"edit_node_id": "note"},
                       {"approval_node_id": "edit"},
                       {"fixture_ref": "fixture_other"}):
            with self.subTest(change=change):
                with self.assertRaises(Refusal) as caught:
                    journal.append_preimage(cases.preimage(**change))
                self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(len(journal.records), 1)

    def test_a_token_opens_pending_and_keeps_one_effect(self):
        journal = self.pinned()
        cases.bind(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(cases.authorization("authorized"))
        self.assertIn("opens pending", caught.exception.reason)
        journal.append_authorization(cases.authorization("pending"))
        second = cases.preimage(slot_id="slot_other")
        journal.append_preimage(second)
        with self.assertRaises(Refusal) as caught:
            journal.append_authorization(cases.authorization(
                "authorized", effect_sha256=cases.effect_digest(slot_id="slot_other")))
        # One approval is bound to one effect: the token cannot be re-pointed at a
        # second effect any more than a second token can carry the first one.
        self.assertIn("bound to effect", caught.exception.reason)

    def test_consuming_needs_an_authorized_token_and_the_approved_edit(self):
        journal = self.pinned()
        cases.bind(journal)
        journal.append_authorization(cases.authorization("pending"))
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption("ap_01j9f4k2", "edit", 0, ATTEMPT_A)
        self.assertIn("only an authorized token", caught.exception.reason)
        journal.append_authorization(cases.authorization("authorized"))
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption("ap_01j9f4k2", "note", 0, ATTEMPT_A)
        self.assertIn("the approved edit is edit", caught.exception.reason)

    def test_the_digest_is_recomputed_from_the_resolved_edit(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal, text_sha256="0" * 64)
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption(cases.APPROVAL_ID, "edit", 0, ATTEMPT_A)
        self.assertIn("another text_sha256", caught.exception.reason)
        self.assertNotIn("consumed", [token["state"]
                                      for token in journal.authorizations.values()])
        self.assertIsNone(journal.claims.get(EDIT_KEY))

    def test_a_consumption_needs_the_checkpoint_it_reserves(self):
        journal = self.pinned()
        cases.authorize(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption(cases.APPROVAL_ID, "edit", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("qualified receipt", caught.exception.reason)
        self.assertIsNone(journal.claims.get(EDIT_KEY))

    def test_a_consumption_needs_the_service_that_verifies_the_receipt(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        journal = Journal.open(root)
        self.addCleanup(journal.close)
        journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
        cases.authorize(journal)
        with self.assertRaises(Refusal) as caught:
            cases.checkpoint_done(journal)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("verifier", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_consumption(cases.APPROVAL_ID, "edit", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("qualified receipt", caught.exception.reason)
        self.assertEqual(journal.authorizations[cases.APPROVAL_ID]["state"], "authorized")
        self.assertIsNone(journal.claims.get(EDIT_KEY))
        journal.close()

    def test_a_recorded_consumption_is_not_replayed_without_the_verifier(self):
        journal = self.claimed()
        journal.close()
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("verifier", caught.exception.reason)
        replayed = self.open()
        self.assertEqual(replayed.authorizations[cases.APPROVAL_ID]["state"], "consumed")

    def test_a_crash_at_the_consumption_boundary_cannot_split_them(self):
        journal = self.pinned()
        self.decided(journal)
        with mock.patch.object(journal_module.os, "fsync", side_effect=OSError("storage fault")):
            with self.assertRaises(OSError):
                journal.append_consumption("ap_01j9f4k2", "edit", 0, ATTEMPT_A)
        journal.close()

        replayed = self.open()
        consumed = [authorization for authorization in replayed.authorizations.values()
                    if authorization["state"] == "consumed"]
        claimed = replayed.claims.get(EDIT_KEY, [])
        self.assertEqual(bool(consumed), bool(claimed),
                         (consumed, claimed))
        if consumed:
            self.assertEqual(claimed[0]["attempt_id"], consumed[0]["attempt_id"])
        else:
            kinds = [record["body"]["kind"] for record in replayed.records]
            self.assertEqual(kinds.count("consumption"), 0)
            self.assertEqual(kinds[-1], "commit")

    def test_one_preimage_is_recorded_once(self):
        journal = self.pinned()
        journal.append_preimage(cases.preimage())
        with self.assertRaises(Refusal) as caught:
            journal.append_preimage(cases.preimage())
        self.assertIn("already recorded", caught.exception.reason)


class RoundThreeTests(JournalCase):
    """The guards round three added, one case and one variable each."""

    def test_a_bare_edit_claim_and_its_receipts_are_refused(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_A)
        self.assertIn("only by the approval consumption", caught.exception.reason)
        cases.register(journal, "edit")
        with self.assertRaises(Refusal) as caught:
            cases.run(journal, "edit", ATTEMPT_A)
        self.assertIn("never claimed", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(self.edit_commit())
        self.assertIn("never claimed", caught.exception.reason)
        self.assertIsNone(journal.claims.get(EDIT_KEY))
        cases.consume(journal, ATTEMPT_A)
        cases.run(journal, "edit", ATTEMPT_A)
        self.assertTrue(journal.append_commit(self.edit_commit())["appended"])

    def test_a_returned_token_cannot_consume_twice(self):
        journal = self.claimed()
        returned = journal.authorizations[cases.APPROVAL_ID]
        self.assertEqual(returned["state"], "consumed")
        returned["state"] = "authorized"
        returned["attempt_id"] = ATTEMPT_B
        self.assertEqual(journal.authorizations[cases.APPROVAL_ID]["state"], "consumed")
        with self.assertRaises(Refusal) as caught:
            cases.consume(journal, ATTEMPT_B, activation=1)
        self.assertIn("consumed once", caught.exception.reason)
        journal.close()
        replayed = self.open()
        self.assertEqual([claim["attempt_id"] for claim in replayed.claims[EDIT_KEY]], [ATTEMPT_A])

    def test_a_determination_is_refused_without_the_service_verifier(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        journal = Journal.open(root)
        self.addCleanup(journal.close)
        journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("draft", ATTEMPT_A))
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("verifier", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("unresolved attempt", caught.exception.reason)

    def test_a_determination_whose_evidence_shows_entry_is_refused(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("draft", ATTEMPT_A,
                                                                 verdict="entered"))
        self.assertIn("reached the sender", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertIn("unresolved attempt", caught.exception.reason)

    def test_nonentry_evidence_from_another_attempt_is_refused(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("draft", ATTEMPT_B))
        self.assertIn("could not verify", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("snap", ATTEMPT_A))
        self.assertIn("could not verify", caught.exception.reason)
        self.assertEqual(journal.determinations, {})

    def test_a_checkpoint_answering_another_reference_is_refused(self):
        journal = self.pinned()
        journal.append_claim("snap", 0, "att_snap")
        cases.register(journal, "snap")
        cases.run(journal, "snap", "att_snap")
        with self.assertRaises(Refusal) as caught:
            journal.append_commit(cases.commit(
                receipt=cases.receipt_variant(
                    "snap", attempt_id="att_snap", status="done", slot_id=cases.SLOT_ID,
                    binding_generation="7", checkpoint_ref=cases.CHECKPOINT_REF,
                    answer={"type": "checkpoint_ref", "value": "cp_other"},
                    evidence=[cases.checkpoint_evidence()]),
                control_edges=[{"from": "snap.done", "to": "edit.start"}]))
        self.assertIn("checkpoint_ref it verified", caught.exception.reason)

    def test_a_consumption_with_another_slot_is_held(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal, receipt_slot="slot_other")
        with self.assertRaises(Refusal) as caught:
            cases.consume(journal, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "HOLD")
        self.assertIn("verified slot slot_other", caught.exception.reason)
        self.assertEqual(journal.authorizations[cases.APPROVAL_ID]["state"], "authorized")

    def test_a_consumption_with_a_stale_generation_is_stale_binding(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal, receipt_generation="8")
        with self.assertRaises(Refusal) as caught:
            cases.consume(journal, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "STALE_BINDING")
        self.assertIn("verified generation 8", caught.exception.reason)

    def test_a_qualified_checkpoint_is_not_replayed_without_the_verifier(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        journal.close()
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("verifier", caught.exception.reason)
        replayed = self.open()
        self.assertEqual(replayed.claims[SNAP_KEY][0]["attempt_id"], cases.CHECKPOINT_ATTEMPT)


class RecoveryReserveTests(JournalCase):
    """The recovery audit is what the reserve is held for."""

    def test_a_recovery_audit_fits_in_the_reserved_bytes(self):
        journal = self.pinned()
        maximum, reserve = journal_module.MAX_JOURNAL_BYTES, journal_module.RECOVERY_RESERVE_BYTES
        try:
            with mock.patch.object(journal_module, "MAX_JOURNAL_BYTES", 4096):
                with mock.patch.object(journal_module, "RECOVERY_RESERVE_BYTES", 1024):
                    seq = 0
                    while True:
                        seq += 1
                        try:
                            journal.append_claim("draft", seq, "att_%d" % seq)
                        except Refusal as refusal:
                            self.assertIn("recovery audit", refusal.reason)
                            break
                    self.assertGreaterEqual(seq, 2)
                    size = os.path.getsize(self.root / "journal.jsonl")
                    self.assertLessEqual(size, 4096 - 1024)
        finally:
            journal_module.MAX_JOURNAL_BYTES = maximum
            journal_module.RECOVERY_RESERVE_BYTES = reserve
        journal.close()

        path = self.root / "journal.jsonl"
        tail = b'{"seq": 99, "prev": "' + b"0" * 64 + b'", "body":'
        with open(path, "ab") as handle:
            handle.write(tail)
        with mock.patch.object(journal_module, "MAX_JOURNAL_BYTES", 4096):
            with mock.patch.object(journal_module, "RECOVERY_RESERVE_BYTES", 1024):
                reopened = self.open()
                self.assertIsNotNone(reopened.torn)
                audit = reopened.recover()["body"]
                self.assertEqual(audit["dropped_bytes"], len(tail))
                reopened.close()
        settled = self.open()
        self.assertIsNone(settled.pending_recovery)
        self.assertIsNone(settled.torn)

    def test_an_interrupted_intent_publication_leaves_no_intent(self):
        journal = self.claimed()
        journal.close()
        tail = b'{"seq": 99, "prev": "' + b"0" * 64 + b'", "body":'
        with open(self.root / "journal.jsonl", "ab") as handle:
            handle.write(tail)

        reopened = self.open()
        real_write = journal_module._write_all

        def short_write(descriptor, payload):
            real_write(descriptor, payload[:4])
            raise OSError("short write at the intent")

        with mock.patch.object(journal_module, "_write_all", side_effect=short_write):
            with self.assertRaises(OSError):
                reopened.recover()
        self.assertFalse((self.root / journal_module.RECOVERY_INTENT).exists())
        self.assertFalse((self.root / (journal_module.RECOVERY_INTENT + ".new")).exists())
        self.assertTrue(reopened.poisoned)
        reopened.close()

        resumed = self.open()
        self.assertEqual(resumed.torn["bytes"], len(tail))
        self.assertIsNone(resumed.pending_recovery)
        self.assertEqual(resumed.recover()["body"]["dropped_bytes"], len(tail))

    def test_an_intent_is_cleared_only_after_its_audit_is_adopted(self):
        journal = self.claimed()
        journal.close()
        tail = b'{"seq": 99, "prev": "' + b"0" * 64 + b'", "body":'
        with open(self.root / "journal.jsonl", "ab") as handle:
            handle.write(tail)

        reopened = self.open()
        with mock.patch.object(Journal, "_clear_intent", side_effect=OSError("crash before unlink")):
            with self.assertRaises(OSError):
                reopened.recover()
        self.assertTrue((self.root / journal_module.RECOVERY_INTENT).exists())
        kinds = [record["body"]["kind"] for record in reopened.records]
        self.assertEqual(kinds.count("recovery"), 1)
        reopened.close()

        with mock.patch.object(journal_module.os, "fsync", side_effect=OSError("storage fault")):
            with self.assertRaises(Refusal) as caught:
                Journal.open(self.root, verifier=cases.SyntheticVerifier())
        self.assertIn("durably adopted", caught.exception.reason)
        self.assertTrue((self.root / journal_module.RECOVERY_INTENT).exists())

        adopted = self.open()
        self.assertIsNone(adopted.pending_recovery)
        self.assertFalse((self.root / journal_module.RECOVERY_INTENT).exists())
        self.assertEqual([record["body"]["kind"] for record in adopted.records].count("recovery"), 1)


class RoundThreeNegativeControlTests(JournalCase):
    """One change, one observable difference, for each round-three guard."""

    def load(self, name, old, new):
        path = Path(journal_module.__file__)
        source = path.read_text(encoding="utf-8")
        self.assertEqual(source.count(old), 1, "the mutant marker is not unique")
        module = types.ModuleType("metaviewer_agents.workflow_run._" + name)
        module.__package__ = "metaviewer_agents.workflow_run"
        module.__file__ = str(path)
        exec(compile(source.replace(old, new), str(path), "exec"), module.__dict__)
        return module

    def test_the_consumption_requirement_is_load_bearing(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("edit", 0, ATTEMPT_A)
        self.assertIn("only by the approval consumption", caught.exception.reason)
        self.assertIsNone(journal.claims.get(EDIT_KEY))

        mutant = self.load(
            "journal_claiming_edits",
            '        if node is None or node_kind(node) != "computer-use:verified_edit":\n'
            "            return",
            "        return")
        with tempfile.TemporaryDirectory() as directory:
            bare = mutant.Journal.open(directory, verifier=cases.SyntheticVerifier())
            try:
                bare.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
                cases.authorize(bare)
                cases.checkpoint_done(bare)
                bare.append_claim("edit", 0, ATTEMPT_A)
                self.assertEqual(bare.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)
            finally:
                bare.close()

    def test_the_verifier_answer_is_load_bearing(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal):
            journal.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                         cases.nonentry_evidence("draft", ATTEMPT_A,
                                                                 verdict="entered"))
        mutant = self.load(
            "journal_trusting_evidence",
            "        verdict = self._decoded(verifier.never_entered, evidence, binding,\n"
            '                                "the non-entry decoder")',
            "        verdict = True")
        with tempfile.TemporaryDirectory() as directory:
            trusting = mutant.Journal.open(directory, verifier=cases.SyntheticVerifier())
            try:
                trusting.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
                trusting.append_claim("draft", 0, ATTEMPT_A)
                trusting.append_determination(DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                              cases.nonentry_evidence("draft", ATTEMPT_A,
                                                                      verdict="entered"))
                self.assertIn((DRAFT_KEY, ATTEMPT_A), trusting.determinations)
            finally:
                trusting.close()

    def test_the_single_use_snapshot_is_load_bearing(self):
        journal = self.claimed()
        returned = journal.authorizations[cases.APPROVAL_ID]
        returned["state"] = "authorized"
        # The copy is what makes the mutation invisible: the token the journal
        # enforces stays consumed, so the second consumption is refused both by
        # the single-use token and by the activation it already reached.
        self.assertEqual(journal.authorizations[cases.APPROVAL_ID]["state"], "consumed")
        with self.assertRaises(Refusal):
            cases.consume(journal, ATTEMPT_B, activation=1)

        mutant = self.load(
            "journal_live_tokens",
            """            return {key: detached(value) for key, value in self._authorizations.items()}""",
            """            return self._authorizations""")
        with tempfile.TemporaryDirectory() as directory:
            live = mutant.Journal.open(directory, verifier=cases.SyntheticVerifier())
            try:
                live.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
                cases.authorized_edit(live, ATTEMPT_A)
                live.authorizations[cases.APPROVAL_ID]["state"] = "authorized"
                self.assertEqual(live.authorizations[cases.APPROVAL_ID]["state"], "authorized")
            finally:
                live.close()


class NegativeControlTests(JournalCase):
    """One change, one observable difference: the at-most-once guard."""

    def mutant(self):
        path = Path(journal_module.__file__)
        source = path.read_text(encoding="utf-8")
        marker = ('        if (step_key, latest["attempt_id"]) in self._determinations:\n'
                  '            return None\n'
                  '        return latest')
        self.assertEqual(source.count(marker), 1)
        mutated = source.replace(marker, "        return None")
        module = types.ModuleType("metaviewer_agents.workflow_run._journal_mutant")
        module.__package__ = "metaviewer_agents.workflow_run"
        module.__file__ = str(path)
        exec(compile(mutated, str(path), "exec"), module.__dict__)
        return module.Journal

    def run_case(self, journal_class):
        with tempfile.TemporaryDirectory() as directory:
            journal = journal_class.open(directory)
            try:
                journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
                journal.append_claim("draft", 0, ATTEMPT_A)
                cases.register(journal, "draft")
                cases.run(journal, "draft", ATTEMPT_A)
                journal.append_commit(self_commit(ATTEMPT_A))
                journal.append_claim("draft", 0, ATTEMPT_B)
            finally:
                journal.close()
        return "accepted"

    def test_the_at_most_once_guard_is_load_bearing(self):
        with self.assertRaises(Refusal) as caught:
            self.run_case(Journal)
        self.assertIn("applied at most once", caught.exception.reason)
        self.assertEqual(self.run_case(self.mutant()), "accepted")


def self_commit(attempt):
    return cases.commit(
        receipt=cases.receipt_variant("draft", attempt_id=attempt, status="done",
                                      answer={"type": "text", "value": "a release note"}),
        control_edges=list(DRAFT_DONE))


if __name__ == "__main__":
    unittest.main()
