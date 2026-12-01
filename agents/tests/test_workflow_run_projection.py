"""Offline unit tests for the projection into ``vp.workflow_run/v1`` ``Run``.

One fixture run per state, so each case states the record it folds. The
projection is rebuilt from the durable records every time, which is what makes
these cases meaningful: the same six members, derived from what the journal
holds and from nothing else.

The round-two cases pin the two folds that were wrong: ``Run.outputs`` holds a
publication only once the acknowledgement of its insertion is durable (and never
a producer's own delivery), and completion is decided from the *selected* path,
so an output on a branch the run never took is not an obligation.

Negative control: ``test_negative_control_the_terminal_flag_guard_is_load_bearing``
loads a copy of ``records.py`` whose ``TERMINAL_RUN_STATES`` is empty - one
change, nothing else - and shows the guard that refuses a terminal state carrying
``reconciliation_required: true`` is what the real module enforces.
"""

from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path

AGENTS_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTS_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTS_ROOT))
TESTS_ROOT = Path(__file__).resolve().parent
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

import workflow_run_cases as cases  # noqa: E402

from metaviewer_agents.workflow_run import (  # noqa: E402
    Journal,
    Reconciler,
    Refusal,
    check_run,
    project,
    step_key,
)
from metaviewer_agents.workflow_run import records as records_module  # noqa: E402

EDIT_KEY = step_key(cases.RUN_ID, "edit", 0)
NOTE_KEY = step_key(cases.RUN_ID, "note", 0)
ATTEMPT = "att_01j9f4k2_a"
APPROVAL = "ap_01j9f4k2"
KICK_TO_BORROW = [{"from": "kick.ready", "to": "borrow.start"}]
BORROW_TO_DRAFT = [{"from": "borrow.ready", "to": "draft.start"}]
DRAFT_TO_TESTS = [{"from": "draft.done", "to": "tests.start"}]
TESTS_TO_GATE = [{"from": "tests.done", "to": "gate.start"}]
GATE_YES = [{"from": "gate.yes", "to": "ask.start"}]
GATE_NO = [{"from": "gate.no", "to": "verdict.start"}]
ASK_TO_SNAP = [{"from": "ask.approved", "to": "snap.start"}]
SNAP_TO_EDIT = [{"from": "snap.done", "to": "edit.start"}]
EDIT_TO_NOTE = [{"from": "edit.done", "to": "note.start"}]


class ProjectionCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.journal = Journal.open(self.directory.name, verifier=cases.SyntheticVerifier())
        self.addCleanup(self.journal.close)
        self.journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())

    def local(self, node, control_edges=(), **over):
        cases.register(self.journal, node)
        cases.run(self.journal, node)
        cases.finish(self.journal, node, control_edges=control_edges, **over)

    def dispatched(self, node, attempt, control_edges=(), **over):
        self.journal.append_claim(node, 0, attempt)
        cases.register(self.journal, node)
        cases.run(self.journal, node, attempt)
        cases.finish(self.journal, node, control_edges=control_edges, attempt_id=attempt, **over)

    def start(self):
        self.local("kick", KICK_TO_BORROW)
        self.dispatched("borrow", "att_borrow", BORROW_TO_DRAFT,
                        slot_id=cases.SLOT_ID, binding_generation="7",
                        answer={"type": "slot_id", "value": cases.SLOT_ID})
        self.dispatched("draft", "att_draft", DRAFT_TO_TESTS,
                        answer={"type": "text", "value": "a release note"})
        self.dispatched("tests", "att_tests", TESTS_TO_GATE,
                        answer={"type": "boolean", "value": True})

    def published(self, node, answer, control_edges=()):
        return cases.publish(self.journal, node, answer, control_edges=control_edges)

    def edit(self, destinations=(), control_edges=EDIT_TO_NOTE):
        """Consume the approval, claim, dispatch and complete the edit."""
        cases.authorize(self.journal)
        cases.checkpoint_done(self.journal)
        cases.consume(self.journal, ATTEMPT)
        cases.register(self.journal, "edit")
        cases.run(self.journal, "edit", ATTEMPT)
        cases.finish(self.journal, "edit", control_edges=control_edges, delivery="pending",
                     deliveries=list(destinations), attempt_id=ATTEMPT,
                     slot_id=cases.SLOT_ID, binding_generation="7",
                     checkpoint_ref=cases.CHECKPOINT_REF,
                     answer={"type": "text", "value": cases.TEXT})

    def edit_delivered(self):
        """The same attempt once every destination is acknowledged."""
        cases.finish(self.journal, "edit", control_edges=EDIT_TO_NOTE, delivery="delivered",
                     attempt_id=ATTEMPT, slot_id=cases.SLOT_ID, binding_generation="7",
                     checkpoint_ref=cases.CHECKPOINT_REF,
                     answer={"type": "text", "value": cases.TEXT})


class ProjectionShapeTests(ProjectionCase):
    def test_the_run_is_exactly_the_six_published_members(self):
        run = project(self.journal)
        self.assertEqual(set(run), {"run_id", "revision", "state",
                                    "reconciliation_required", "approvals", "outputs"})
        self.assertEqual(run["run_id"], cases.RUN_ID)
        self.assertEqual(run["revision"]["revision_sha256"], cases.REVISION_DIGEST)
        self.assertEqual(check_run(run), [])

    def test_a_journal_without_a_run_has_no_projection(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal.open(directory)
            try:
                with self.assertRaises(Refusal) as caught:
                    project(journal)
            finally:
                journal.close()
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_a_fresh_run_is_running_and_reconciled(self):
        run = project(self.journal)
        self.assertEqual(run["state"], "running")
        self.assertFalse(run["reconciliation_required"])
        self.assertEqual(run["approvals"], [])
        self.assertEqual(run["outputs"], {})

    def test_the_projection_never_claims_a_state_the_records_cannot_reach(self):
        states = {project(self.journal)["state"]}
        self.journal.append_claim("draft", 0, ATTEMPT)
        states.add(project(self.journal)["state"])
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT)
        cases.finish(self.journal, "draft", control_edges=[], attempt_id=ATTEMPT,
                     status="reconciliation_required", delivery="withheld", answer=None)
        states.add(project(self.journal)["state"])
        self.assertEqual(states, {"running"})
        self.assertNotIn("stopping", states)
        self.assertNotIn("stopped", states)


class ProjectionStateTests(ProjectionCase):
    def test_a_pending_decision_puts_the_run_in_approval(self):
        cases.bind(self.journal)
        self.journal.append_authorization(cases.authorization("pending"))
        self.assertEqual(project(self.journal)["state"], "approval")
        self.assertEqual(project(self.journal)["approvals"],
                         [{"approval_id": APPROVAL, "step_id": "ask",
                           "effect_sha256": cases.effect_digest()}])

    def test_an_unresolved_attempt_keeps_the_run_flagged(self):
        self.journal.append_claim("draft", 0, ATTEMPT)
        run = project(self.journal)
        self.assertTrue(run["reconciliation_required"])
        self.assertEqual(run["state"], "running")

    def test_an_inconclusive_commit_keeps_the_run_flagged_and_withholds(self):
        self.journal.append_claim("draft", 0, ATTEMPT)
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT)
        cases.finish(self.journal, "draft", control_edges=[], attempt_id=ATTEMPT,
                     status="reconciliation_required", delivery="withheld", answer=None)
        run = project(self.journal)
        self.assertTrue(run["reconciliation_required"])
        self.assertEqual(run["state"], "running")
        self.assertEqual(run["outputs"], {})

    def test_a_definitive_failure_is_terminal(self):
        # A failure before dispatch has nothing to reconcile: no attempt reached
        # the sender, so no determination can reopen it and the run has ended.
        cases.register(self.journal, "draft")
        cases.finish(self.journal, "draft", control_edges=[], status="failed",
                     answer=None, delivery="none")
        run = project(self.journal)
        self.assertEqual(run["state"], "failed")
        self.assertFalse(run["reconciliation_required"])

    def test_a_failure_beside_an_unresolved_attempt_is_not_terminal(self):
        self.journal.append_claim("draft", 0, ATTEMPT)
        self.journal.append_claim("snap", 0, "att_snap")
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT)
        cases.finish(self.journal, "draft", control_edges=[], attempt_id=ATTEMPT,
                     status="failed", answer=None, delivery="none")
        run = project(self.journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])

    def test_a_fenced_attempt_is_accounted_for_without_claiming_a_stopped_run(self):
        self.journal.append_claim("draft", 0, ATTEMPT)
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT)
        cases.finish(self.journal, "draft", control_edges=[], attempt_id=ATTEMPT,
                     status="reconciliation_required", delivery="withheld", answer=None)
        self.assertEqual(project(self.journal)["state"], "running")
        cases.finish(self.journal, "draft", control_edges=[], attempt_id=ATTEMPT,
                     status="stopped", delivery="withheld",
                     answer={"type": "text", "value": "the answer stop fenced"})
        run = project(self.journal)
        # The activation was fenced and its answer withheld, but the run itself was
        # not stopped: run stop is a service act this library never infers.
        self.assertEqual(run["state"], "running")
        self.assertFalse(run["reconciliation_required"])
        self.assertEqual(run["outputs"], {})

    def test_an_authorization_never_becomes_a_live_approval_by_itself(self):
        cases.bind(self.journal)
        self.journal.append_authorization(cases.authorization("pending"))
        reconciler = Reconciler(self.journal)
        self.journal.append_authorization(reconciler.decide(APPROVAL, "deny"))
        run = project(self.journal)
        self.assertEqual(run["state"], "running")
        self.assertEqual(len(run["approvals"]), 1)


class SelectedPathTests(ProjectionCase):
    def test_a_complete_single_branch_run_is_done(self):
        self.start()
        self.local("gate", GATE_NO)
        self.published("verdict", {"type": "boolean", "value": True})
        run = project(self.journal)
        self.assertEqual(run["state"], "done")
        self.assertEqual(run["outputs"], {"verdict": {"type": "boolean", "value": True}})

    def test_the_other_branch_completes_through_the_approval_and_the_edit(self):
        self.start()
        self.local("gate", GATE_YES)
        self.local("ask", ASK_TO_SNAP)
        self.dispatched("snap", "att_snap", SNAP_TO_EDIT, checkpoint_ref=cases.CHECKPOINT_REF,
                        slot_id=cases.SLOT_ID, binding_generation="7",
                        answer={"type": "checkpoint_ref", "value": cases.CHECKPOINT_REF},
                        evidence=[cases.checkpoint_evidence()])
        destination = cases.destination("note.value")
        self.edit(destinations=[destination])
        self.journal.append_acknowledgement(EDIT_KEY, ATTEMPT, destination, 0,
                                            cases.evidence("admission", b"the note value"))
        self.edit_delivered()
        cases.publish(self.journal, "note", {"type": "text", "value": "the note landed"})
        run = project(self.journal)
        self.assertEqual(run["state"], "done")
        self.assertEqual(run["outputs"],
                         {"note": {"type": "text", "value": "the note landed"}})

    def test_an_output_on_the_untaken_branch_is_not_an_obligation(self):
        self.start()
        self.local("gate", GATE_YES)
        self.local("ask", ASK_TO_SNAP)
        self.dispatched("snap", "att_snap", SNAP_TO_EDIT, checkpoint_ref=cases.CHECKPOINT_REF,
                        slot_id=cases.SLOT_ID, binding_generation="7",
                        answer={"type": "checkpoint_ref", "value": cases.CHECKPOINT_REF},
                        evidence=[cases.checkpoint_evidence()])
        destination = cases.destination("note.value")
        self.edit(destinations=[destination])
        self.journal.append_acknowledgement(EDIT_KEY, ATTEMPT, destination, 0,
                                            cases.evidence("admission", b"the note value"))
        self.edit_delivered()
        self.published("note", {"type": "text", "value": "the note landed"})
        run = project(self.journal)
        # `verdict` sits behind `gate.no`, which this run never chose.
        self.assertEqual(run["state"], "done")
        self.assertEqual(set(run["outputs"]), {"note"})

    def test_a_selected_output_that_has_not_published_keeps_the_run_running(self):
        self.start()
        self.local("gate", GATE_NO)
        run = project(self.journal)
        self.assertEqual(run["state"], "running")
        self.assertEqual(run["outputs"], {})
        cases.publish(self.journal, "verdict", {"type": "boolean", "value": True})
        self.assertEqual(project(self.journal)["state"], "done")

    def test_a_pending_publication_is_not_an_output(self):
        self.start()
        self.local("gate", GATE_NO)
        cases.register(self.journal, "verdict")
        cases.run(self.journal, "verdict")
        cases.finish(self.journal, "verdict", control_edges=[],
                     deliveries=[cases.publication("verdict")], delivery="pending",
                     answer={"type": "boolean", "value": True})
        run = project(self.journal)
        self.assertEqual(run["outputs"], {})
        self.assertEqual(run["state"], "running")


class OutputPublicationTests(ProjectionCase):
    def test_a_producer_that_reported_delivered_is_not_an_output(self):
        self.start()
        destination = cases.destination("note.value")
        self.edit(destinations=[destination])
        self.journal.append_acknowledgement(EDIT_KEY, ATTEMPT, destination, 0,
                                            cases.evidence("admission", b"the note value"))
        self.edit_delivered()
        run = project(self.journal)
        self.assertEqual(run["outputs"], {})
        self.assertEqual(run["state"], "running")

    def test_the_output_appears_only_with_its_acknowledged_insertion(self):
        self.start()
        self.local("gate", GATE_NO)
        cases.register(self.journal, "verdict")
        cases.run(self.journal, "verdict")
        cases.finish(self.journal, "verdict", control_edges=[],
                     deliveries=[cases.publication("verdict")], delivery="pending",
                     answer={"type": "boolean", "value": True})
        self.assertEqual(project(self.journal)["outputs"], {})
        cases.acknowledge(self.journal, "verdict", cases.publication("verdict"))
        run = project(self.journal)
        self.assertEqual(run["outputs"], {"verdict": {"type": "boolean", "value": True}})
        self.assertEqual(run["state"], "running")
        cases.finish(self.journal, "verdict", control_edges=[], delivery="delivered",
                     answer={"type": "boolean", "value": True})
        self.assertEqual(project(self.journal)["state"], "done")

    def test_a_fenced_publication_never_becomes_an_output(self):
        self.start()
        self.local("gate", GATE_NO)
        cases.register(self.journal, "verdict")
        cases.run(self.journal, "verdict")
        cases.finish(self.journal, "verdict", control_edges=[], status="stopped",
                     delivery="none", answer=None, deliveries=[])
        run = project(self.journal)
        self.assertEqual(run["outputs"], {})
        self.assertEqual(run["state"], "running")


class RoundThreeProjectionTests(ProjectionCase):
    """A projection read from one snapshot, and a completion that is complete."""

    def test_a_returned_projection_cannot_change_the_next_projection(self):
        self.start()
        self.local("gate", GATE_NO)
        self.published("verdict", {"type": "boolean", "value": True})
        run = project(self.journal)
        self.assertEqual(run["state"], "done")
        run["outputs"]["verdict"]["value"] = False
        run["state"] = "running"
        run["outputs"]["smuggled"] = {"type": "text", "value": "x"}
        again = project(self.journal)
        self.assertEqual(again["state"], "done")
        self.assertEqual(again["outputs"],
                         {"verdict": {"type": "boolean", "value": True}})

    def test_a_completion_needs_the_selected_activation(self):
        self.local("kick", KICK_TO_BORROW)
        run = project(self.journal)
        # `borrow` sits on the selected path and has no receipt at all: the run
        # has not done what its own choice selected.
        self.assertEqual(run["state"], "running")
        self.dispatched("borrow", "att_borrow", BORROW_TO_DRAFT,
                        slot_id=cases.SLOT_ID, binding_generation="7",
                        answer={"type": "slot_id", "value": cases.SLOT_ID})
        self.dispatched("draft", "att_draft", DRAFT_TO_TESTS,
                        answer={"type": "text", "value": "a release note"})
        self.dispatched("tests", "att_tests", TESTS_TO_GATE,
                        answer={"type": "boolean", "value": True})
        self.local("gate", GATE_NO)
        self.assertEqual(project(self.journal)["state"], "running")
        self.published("verdict", {"type": "boolean", "value": True})
        self.assertEqual(project(self.journal)["state"], "done")


class NegativeControlTests(unittest.TestCase):
    """One change, one observable difference: the terminal run flag guard."""

    def mutant(self):
        path = Path(records_module.__file__)
        source = path.read_text(encoding="utf-8")
        marker = 'TERMINAL_RUN_STATES = frozenset(("done", "failed", "stopped"))'
        self.assertEqual(source.count(marker), 1)
        mutated = source.replace(marker, "TERMINAL_RUN_STATES = frozenset(())")
        module = types.ModuleType("metaviewer_agents.workflow_run._records_mutant")
        module.__package__ = "metaviewer_agents.workflow_run"
        module.__file__ = str(path)
        exec(compile(mutated, str(path), "exec"), module.__dict__)
        return module

    def test_the_terminal_flag_guard_is_load_bearing(self):
        terminal = cases.run_record(state="done", reconciliation_required=True)
        self.assertIn("reconciliation_required", [code for code, _ in check_run(terminal)])
        self.assertEqual(self.mutant().check_run(terminal), [])


if __name__ == "__main__":
    unittest.main()
