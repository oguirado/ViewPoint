"""Offline unit tests for the contract records and their guards.

One negative case per guard the contract states on a single record: the ten
receipt guards, the run's terminal flag, the two commit guards, the closed
approval preimage and the single-use token. The positive cases keep the same
fixture one field away from each refusal, so a failing assertion names the guard
rather than the fixture.
"""

from __future__ import annotations

import copy
import sys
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
    check_authorization,
    check_commit,
    check_preimage,
    check_receipt,
    check_run,
    step_key,
)
from metaviewer_agents.workflow_run.records import (  # noqa: E402
    check_acknowledgement,
    check_determination,
    commit_successor_problems,
    receipt_advance_problems,
    run_advance_problems,
    transition_problems,
)

GRAPH = cases.graph()
RUN = cases.run_record()
NOTE_STEP_KEY = step_key(cases.RUN_ID, "note", 0)


def members(problems):
    return [where for where, _ in problems]


class ReceiptGuardTests(unittest.TestCase):
    def test_the_fixture_receipt_is_accepted(self):
        self.assertEqual(check_receipt(cases.receipt(), graph=GRAPH, run=RUN), [])

    def test_guard_1_a_reconciliation_cannot_claim_a_delivery(self):
        problems = check_receipt(cases.receipt(status="reconciliation_required",
                                               delivery="pending"))
        self.assertIn("delivery", members(problems))

    def test_guard_2_a_dispatched_status_with_an_effect_reference_names_its_attempt(self):
        problems = check_receipt(cases.receipt(attempt_id=None))
        self.assertIn("attempt_id", members(problems))
        for status in ("running", "done", "failed", "stopped", "reconciliation_required"):
            with self.subTest(status=status):
                receipt = cases.receipt(status=status, attempt_id=None,
                                        delivery="none", answer=None)
                self.assertIn("attempt_id", members(check_receipt(receipt)))

    def test_guard_2_leaves_a_pure_activation_legal_with_a_null_attempt(self):
        receipt = cases.receipt(node_id="kick", attempt_id=None, slot_id=None,
                                grant_ref=None, checkpoint_ref=None, binding_generation=None,
                                status="done", answer=None, delivery="none", evidence=[])
        self.assertEqual(check_receipt(receipt, graph=GRAPH), [])

    def test_guard_3_a_reconciliation_names_the_attempt_it_reconciles(self):
        receipt = cases.receipt(status="reconciliation_required", delivery="withheld",
                                attempt_id=None, slot_id=None, grant_ref=None,
                                checkpoint_ref=None, binding_generation=None)
        self.assertIn("attempt_id", members(check_receipt(receipt)))

    def test_guard_4_only_a_done_receipt_delivers(self):
        self.assertIn("status", members(check_receipt(cases.receipt(status="running",
                                                                    delivery="pending"))))

    def test_guard_5_a_delivery_carries_the_answer_it_delivers(self):
        self.assertIn("answer", members(check_receipt(cases.receipt(delivery="delivered",
                                                                    answer=None))))

    def test_guard_6_a_slot_pins_its_binding_generation(self):
        self.assertIn("binding_generation",
                      members(check_receipt(cases.receipt(binding_generation=None))))

    def test_guard_7_a_generation_belongs_to_a_slot(self):
        self.assertIn("slot_id", members(check_receipt(cases.receipt(slot_id=None))))

    def test_guard_8_only_done_stopped_and_reconciled_withhold(self):
        for status in ("waiting", "running", "approval", "failed", "skipped"):
            with self.subTest(status=status):
                receipt = cases.receipt(status=status, delivery="withheld")
                self.assertIn("delivery", members(check_receipt(receipt)))

    def test_guard_9_only_a_dispatched_activation_withholds(self):
        receipt = cases.receipt(status="reconciliation_required", delivery="withheld",
                                attempt_id=None)
        self.assertIn("attempt_id", members(check_receipt(receipt)))

    def test_guard_10_a_stop_withholds_a_verified_answer(self):
        receipt = cases.receipt(status="stopped", delivery="withheld", answer=None)
        self.assertIn("answer", members(check_receipt(receipt)))
        kept = cases.receipt(status="stopped", delivery="withheld")
        self.assertEqual(check_receipt(kept), [])

    def test_a_receipt_is_closed_and_typed(self):
        self.assertIn("receipt", members(check_receipt({})))
        self.assertIn("receipt", members(check_receipt(cases.receipt(extra="x"))))
        self.assertIn("receipt.status", members(check_receipt(cases.receipt(status="ok"))))
        self.assertIn("receipt.delivery", members(check_receipt(cases.receipt(delivery="sent"))))
        self.assertIn("receipt.slot_id", members(check_receipt(cases.receipt(slot_id="not an id"))))
        self.assertIn("receipt.binding_generation",
                      members(check_receipt(cases.receipt(binding_generation="07"))))

    def test_evidence_must_decode_to_its_digest(self):
        broken = cases.receipt()
        broken["evidence"] = [{"kind": "effect", "sha256": "0" * 64,
                               "bytes_base64": "Z3Vlc3Q="}]
        self.assertIn("receipt.evidence.0", members(check_receipt(broken)))
        undecodable = cases.receipt()
        undecodable["evidence"] = [dict(cases.evidence("effect", b"x"), bytes_base64="%%")]
        self.assertIn("receipt.evidence.0", members(check_receipt(undecodable)))
        unknown_kind = cases.receipt()
        unknown_kind["evidence"] = [dict(cases.evidence("effect", b"x"), kind="vibes")]
        self.assertIn("receipt.evidence.0", members(check_receipt(unknown_kind)))

    def test_the_q14_row_of_the_node_is_applied(self):
        trigger_answer = cases.receipt(node_id="kick", attempt_id=None, slot_id=None,
                                       grant_ref=None, checkpoint_ref=None,
                                       binding_generation=None, status="done",
                                       delivery="none")
        self.assertIn("receipt.answer", members(check_receipt(trigger_answer, graph=GRAPH)))
        wrong_type = cases.receipt(node_id="verdict", answer={"type": "text", "value": "no"},
                                   attempt_id=None, slot_id=None, grant_ref=None,
                                   checkpoint_ref=None, binding_generation=None,
                                   delivery="none")
        self.assertIn("receipt.answer", members(check_receipt(wrong_type, graph=GRAPH)))
        boolean = cases.receipt(node_id="verdict", answer={"type": "boolean", "value": True},
                                attempt_id=None, slot_id=None, grant_ref=None,
                                checkpoint_ref=None, binding_generation=None,
                                delivery="pending")
        self.assertEqual(check_receipt(boolean, graph=GRAPH), [])
        unpublished = dict(boolean, delivery="none")
        self.assertIn("receipt.delivery", members(check_receipt(unpublished, graph=GRAPH)))
        local_claim = cases.receipt(node_id="gate", slot_id=None, grant_ref=None,
                                    checkpoint_ref=None, binding_generation=None,
                                    answer=None, delivery="none")
        self.assertIn("receipt.attempt_id", members(check_receipt(local_claim, graph=GRAPH)))

    def test_a_receipt_for_another_run_or_revision_is_refused(self):
        self.assertIn("receipt.run_id", members(check_receipt(cases.receipt(run_id="run_other"),
                                                              run=RUN)))
        self.assertIn("receipt.revision_sha256",
                      members(check_receipt(cases.receipt(revision_sha256="0" * 64), run=RUN)))


class RunGuardTests(unittest.TestCase):
    def test_the_fixture_run_is_accepted(self):
        self.assertEqual(check_run(cases.run_record()), [])

    def test_guard_11_no_terminal_state_keeps_the_flag(self):
        for state in ("done", "failed", "stopped"):
            with self.subTest(state=state):
                self.assertIn("reconciliation_required",
                              members(check_run(cases.run_record(state=state,
                                                                 reconciliation_required=True))))
                self.assertEqual(check_run(cases.run_record(state=state)), [])

    def test_a_run_is_closed_and_typed(self):
        self.assertIn("run", members(check_run(dict(cases.run_record(), extra=1))))
        without = cases.run_record()
        without.pop("outputs")
        self.assertIn("run", members(check_run(without)))
        self.assertIn("run.state", members(check_run(cases.run_record(state="queued"))))
        self.assertIn("run.reconciliation_required",
                      members(check_run(cases.run_record(reconciliation_required=None))))
        self.assertIn("run.revision", members(check_run(cases.run_record(
            revision={"workflow_id": "wf", "revision_sha256": "abc"}))))

    def test_outputs_are_typed_answers_keyed_by_node_id(self):
        self.assertTrue(any(where.startswith("run.outputs")
                            for where in members(check_run(cases.run_record(outputs={"note": {}})))))
        good = cases.run_record(outputs={"note": {"type": "text", "value": "done"}})
        self.assertEqual(check_run(good), [])
        self.assertIn("run.outputs", members(check_run(cases.run_record(
            outputs={"not an id": {"type": "text", "value": "x"}}))))

    def test_an_approval_record_carries_three_members(self):
        approval = {"approval_id": "ap_01j9f4k2", "step_id": "ask",
                    "effect_sha256": cases.effect_digest()}
        self.assertEqual(check_run(cases.run_record(approvals=[approval])), [])
        self.assertIn("run.approvals.0", members(check_run(cases.run_record(
            approvals=[dict(approval, effect_sha256="short")]))))


class CommitGuardTests(unittest.TestCase):
    def test_the_fixture_commit_is_accepted(self):
        self.assertEqual(check_commit(cases.commit(), GRAPH, RUN), [])

    def test_guard_12_and_13_deliveries_track_the_receipt(self):
        self.assertIn("deliveries", members(check_commit(cases.commit(
            deliveries=[{"source_port": "edit.answer", "destination_port": "note.value",
                         "destination_step_key": NOTE_STEP_KEY}]), GRAPH)))
        pending = cases.receipt(delivery="pending")
        self.assertIn("deliveries", members(check_commit(cases.commit(receipt=pending), GRAPH)))

    def test_a_pending_destination_is_pinned_to_an_edge_of_the_activation(self):
        destination = {"source_port": "edit.answer", "destination_port": "note.value",
                       "destination_step_key": NOTE_STEP_KEY}
        pending = cases.receipt(delivery="pending")
        self.assertEqual(check_commit(cases.commit(receipt=pending, deliveries=[destination]),
                                      GRAPH), [])
        other_source = dict(destination, source_port="draft.answer")
        self.assertIn("deliveries.0", members(check_commit(
            cases.commit(receipt=pending, deliveries=[other_source]), GRAPH)))
        not_an_edge = dict(destination, destination_port="edit.slot")
        self.assertIn("deliveries.0", members(check_commit(
            cases.commit(receipt=pending, deliveries=[not_an_edge]), GRAPH)))
        control = dict(destination, source_port="edit.done", destination_port="note.start")
        self.assertIn("deliveries.0", members(check_commit(
            cases.commit(receipt=pending, deliveries=[control]), GRAPH)))
        self.assertIn("deliveries", members(check_commit(
            cases.commit(receipt=pending, deliveries=[destination, destination]), GRAPH)))

    def test_a_publication_belongs_to_its_output_activation(self):
        pending = cases.receipt(node_id="note", attempt_id=None, slot_id=None, grant_ref=None,
                                checkpoint_ref=None, binding_generation=None,
                                delivery="pending")
        publication = {"run_id": cases.RUN_ID, "output_node_id": "note"}
        self.assertEqual(check_commit(cases.commit(receipt=pending, control_edges=[],
                                                   deliveries=[publication]), GRAPH), [])
        self.assertIn("deliveries.0", members(check_commit(cases.commit(
            receipt=pending, control_edges=[],
            deliveries=[dict(publication, run_id="run_other")]), GRAPH)))
        self.assertIn("deliveries.0", members(check_commit(cases.commit(
            receipt=cases.receipt(delivery="pending"), control_edges=[],
            deliveries=[publication]), GRAPH)))

    def test_control_edges_belong_to_the_committed_activation(self):
        self.assertIn("control_edges.0", members(check_commit(cases.commit(
            control_edges=[{"from": "draft.done", "to": "tests.start"}]), GRAPH)))
        self.assertIn("control_edges.0", members(check_commit(cases.commit(
            control_edges=[{"from": "edit.done", "to": "tests.start"}]), GRAPH)))
        self.assertIn("control_edges.0", members(check_commit(cases.commit(
            control_edges=[{"from": "edit.answer", "to": "note.value"}]), GRAPH)))

    def test_a_verified_edit_without_its_witness_is_not_a_completion(self):
        blind = cases.receipt(evidence=[])
        self.assertIn("receipt.evidence", members(check_commit(cases.commit(receipt=blind), GRAPH)))
        nothing_chosen = cases.commit(receipt=blind, control_edges=[])
        self.assertIn("receipt.evidence", members(check_commit(nothing_chosen, GRAPH)))

    def test_the_commit_is_closed_and_versioned(self):
        self.assertIn("version", members(check_commit(cases.commit(version="v2"), GRAPH)))
        self.assertIn("commit", members(check_commit(dict(cases.commit(), extra=1), GRAPH)))

    def test_an_unresolved_attempt_leaves_the_run_flagged(self):
        unresolved = cases.receipt(status="reconciliation_required", delivery="withheld",
                                   answer=None)
        self.assertIn("receipt.status", members(check_commit(
            cases.commit(receipt=unresolved, control_edges=[]), GRAPH, RUN)))
        flagged = cases.run_record(reconciliation_required=True)
        self.assertEqual(check_commit(cases.commit(receipt=unresolved, control_edges=[]),
                                      GRAPH, flagged), [])


class ApprovalRecordTests(unittest.TestCase):
    def test_the_preimage_is_closed_and_digestible(self):
        self.assertEqual(check_preimage(cases.preimage()), [])
        self.assertIn("preimage", members(check_preimage({})))
        self.assertIn("preimage", members(check_preimage(cases.preimage(extra="x"))))
        self.assertIn("preimage.text_sha256",
                      members(check_preimage(cases.preimage(text_sha256="not a digest"))))
        self.assertIn("preimage.expected_binding_generation",
                      members(check_preimage(cases.preimage(expected_binding_generation="07"))))
        undigestible = cases.preimage()
        undigestible["\u00e9"] = "non-ascii"
        self.assertIn("preimage", members(check_preimage(undigestible)))

    def test_a_consumed_token_carries_the_claim_it_won(self):
        self.assertEqual(check_authorization(cases.authorization("consumed")), [])
        self.assertIn("authorization.step_key", members(check_authorization(
            cases.authorization("consumed", step_key=None))))
        self.assertIn("authorization.step_key", members(check_authorization(
            cases.authorization("consumed", attempt_id=None))))

    def test_an_unconsumed_token_holds_no_claim(self):
        for state in ("pending", "authorized", "denied", "withdrawn"):
            with self.subTest(state=state):
                self.assertEqual(check_authorization(cases.authorization(state)), [])
                self.assertIn("authorization.step_key", members(check_authorization(
                    cases.authorization(state, attempt_id="att_01j9f4k2_edit"))))

    def test_the_token_states_are_the_five_published_ones(self):
        self.assertIn("authorization.state", members(check_authorization(
            cases.authorization("expired"))))


class TransitionTests(unittest.TestCase):
    def test_every_run_row_admits_and_refuses(self):
        rows = {
            None: {"running"},
            "running": {"approval", "done", "failed", "stopping"},
            "approval": {"running", "failed", "stopping"},
            "stopping": {"stopped"},
        }
        states = ("running", "approval", "stopping", "done", "failed", "stopped")
        for was, admitted in rows.items():
            for now in states:
                with self.subTest(was=was, now=now):
                    problems = transition_problems("run", was, now)
                    self.assertEqual(problems == [], now in admitted or now == was)

    def test_every_receipt_row_admits_and_refuses(self):
        rows = {
            None: {"waiting"},
            "waiting": {"running", "approval", "skipped", "failed", "stopped"},
            "approval": {"done", "stopped", "failed"},
            "running": {"done", "failed", "stopped", "reconciliation_required"},
            "reconciliation_required": {"done", "failed", "stopped"},
        }
        states = ("waiting", "running", "approval", "done", "failed", "skipped",
                  "stopped", "reconciliation_required")
        for was, admitted in rows.items():
            for now in states:
                with self.subTest(was=was, now=now):
                    problems = transition_problems("receipt", was, now)
                    self.assertEqual(problems == [], now in admitted or now == was)

    def test_a_terminal_status_is_immutable_and_delivery_only_advances(self):
        before = cases.receipt()
        after = cases.receipt()
        self.assertEqual(receipt_advance_problems(before, after), [])
        advanced = cases.receipt(delivery="pending")
        self.assertEqual(receipt_advance_problems(before, advanced), [])
        self.assertIn("state-transition", [code for code, _ in receipt_advance_problems(
            before, cases.receipt(status="running"))])
        self.assertIn("delivery-regression", [code for code, _ in receipt_advance_problems(
            cases.receipt(delivery="pending"), before)])

    def test_attempt_evidence_answer_and_identity_may_not_move(self):
        before = cases.receipt(status="running")
        replaced = cases.receipt(attempt_id="att_other")
        self.assertEqual([code for code, _ in receipt_advance_problems(before, replaced)][0],
                         "attempt-replaced")
        erased = cases.receipt(status="reconciliation_required", delivery="withheld",
                               attempt_id=None, slot_id=None, grant_ref=None,
                               checkpoint_ref=None, binding_generation=None)
        codes = [code for code, _ in receipt_advance_problems(before, erased)]
        self.assertIn("attempt-erased", codes)
        terminal = cases.receipt()
        rewritten = cases.receipt(evidence=[cases.evidence("effect", b"another witness")])
        self.assertIn("evidence-rewritten",
                      [code for code, _ in receipt_advance_problems(terminal, rewritten)])
        answered = cases.receipt(answer={"type": "text", "value": "another"})
        self.assertIn("answer-replaced",
                      [code for code, _ in receipt_advance_problems(terminal, answered)])
        moved = cases.receipt(node_id="snap", checkpoint_ref=cases.CHECKPOINT_REF)
        self.assertIn("receipt-mutated",
                      [code for code, _ in receipt_advance_problems(terminal, moved)])

    def test_a_run_keeps_its_identity_and_its_pin(self):
        before = cases.run_record()
        self.assertEqual(run_advance_problems(before, cases.run_record(state="done")), [])
        self.assertIn("run-unpinned", [code for code, _ in run_advance_problems(
            None, cases.run_record(revision={}))])
        self.assertIn("run-unreconciled", [code for code, _ in run_advance_problems(
            before, cases.run_record(state="done", reconciliation_required=True))])
        moved = cases.run_record(run_id="run_other")
        self.assertIn("run-mutated", [code for code, _ in run_advance_problems(before, moved)])

    def test_the_fixture_receipt_is_a_copy_not_a_shared_record(self):
        first = cases.receipt()
        second = cases.receipt()
        first["answer"]["value"] = "changed"
        self.assertNotEqual(first["answer"], second["answer"])
        self.assertEqual(copy.deepcopy(second), second)


class Q14IdentityTests(unittest.TestCase):
    """The row applies to every status, not only to the terminal ones."""

    def test_a_dispatched_completion_without_its_attempt_is_refused(self):
        blind = cases.receipt(attempt_id=None, slot_id=None, grant_ref=None,
                              checkpoint_ref=None, binding_generation=None)
        self.assertIn("receipt.attempt_id", members(check_receipt(blind, graph=GRAPH)))
        for node in ("borrow", "draft", "tests", "snap"):
            with self.subTest(node=node):
                receipt = cases.receipt_variant(node, status="done", answer=None,
                                                delivery="none", evidence=[])
                self.assertIn("receipt.attempt_id",
                              members(check_receipt(receipt, graph=GRAPH)))

    def test_a_local_activation_carries_no_attempt_in_any_status(self):
        for status in ("running", "done", "failed"):
            with self.subTest(status=status):
                receipt = cases.receipt_variant("gate", status=status, attempt_id="att_gate",
                                                answer=None, delivery="none", evidence=[])
                self.assertIn("receipt.attempt_id",
                              members(check_receipt(receipt, graph=GRAPH)))
        local_running = cases.receipt_variant("gate", status="running", answer=None,
                                              delivery="none", evidence=[])
        self.assertEqual(check_receipt(local_running, graph=GRAPH), [])

    def test_a_done_checkpoint_carries_its_verified_receipt(self):
        unfinished = cases.receipt_variant("snap", attempt_id="att_snap", status="done",
                                           checkpoint_ref="cp_4b90", answer=None,
                                           delivery="none", evidence=[])
        self.assertIn("receipt.evidence", members(check_receipt(unfinished, graph=GRAPH)))
        no_reference = cases.receipt_variant("snap", attempt_id="att_snap", status="done",
                                             checkpoint_ref=None, answer=None, delivery="none",
                                             evidence=[cases.evidence("checkpoint", b"receipt")])
        self.assertIn("receipt.checkpoint_ref",
                      members(check_receipt(no_reference, graph=GRAPH)))

    def test_a_slot_open_answer_names_the_slot_it_borrowed(self):
        borrowed = cases.receipt_variant("borrow", attempt_id="att_borrow", status="done",
                                         slot_id=cases.SLOT_ID, binding_generation="7",
                                         answer={"type": "slot_id", "value": cases.SLOT_ID},
                                         delivery="none", evidence=[])
        self.assertEqual(check_receipt(borrowed, graph=GRAPH), [])
        other = dict(borrowed, answer={"type": "slot_id", "value": "slot_other"})
        self.assertIn("receipt.answer", members(check_receipt(other, graph=GRAPH)))

    def test_only_a_dispatched_operation_enters_reconciliation_or_withholding(self):
        gate = cases.receipt_variant("gate", status="reconciliation_required",
                                     delivery="withheld", answer=None, evidence=[])
        codes = members(check_receipt(gate, graph=GRAPH))
        self.assertIn("receipt.status", codes)
        self.assertIn("receipt.delivery", codes)


class EvidenceRecordTests(unittest.TestCase):
    def determination(self, **over):
        base = {"step_key": cases.step_key(cases.RUN_ID, "edit", 0), "node_id": "edit",
                "activation": 0, "attempt_id": "att_01j9f4k2_a",
                "evidence": cases.evidence("executor", b"launch refused before exec")}
        base.update(over)
        return base

    def acknowledgement(self, **over):
        base = {"producer_step_key": cases.step_key(cases.RUN_ID, "edit", 0),
                "producer_attempt_id": "att_01j9f4k2_a",
                "destination": cases.destination("note.value"), "activation": 0,
                "evidence": cases.evidence("admission", b"value inserted")}
        base.update(over)
        return base

    def test_the_determination_is_closed_and_typed(self):
        self.assertEqual(check_determination(self.determination()), [])
        self.assertIn("determination", members(check_determination(self.determination(extra=1))))
        self.assertIn("determination.step_key",
                      members(check_determination(self.determination(step_key="not a digest"))))
        self.assertIn("determination.activation",
                      members(check_determination(self.determination(activation=-1))))
        self.assertIn("determination.attempt_id",
                      members(check_determination(self.determination(attempt_id=None))))

    def test_only_nonentry_evidence_can_reopen_a_key(self):
        for kind in ("effect", "admission", "checkpoint", "approval"):
            with self.subTest(kind=kind):
                self.assertIn("determination.evidence",
                              members(check_determination(
                                  self.determination(evidence=cases.evidence(kind, b"x")))))
        self.assertEqual(check_determination(
            self.determination(evidence=cases.evidence("native_refusal", b"refused"))), [])

    def test_the_acknowledgement_carries_one_delivery_form_and_its_insertion(self):
        self.assertEqual(check_acknowledgement(self.acknowledgement()), [])
        self.assertIn("acknowledgement.destination",
                      members(check_acknowledgement(self.acknowledgement(
                          destination={"run_id": cases.RUN_ID, "output_node_id": "note",
                                       "source_port": "edit.answer"}))))
        self.assertIn("acknowledgement.evidence",
                      members(check_acknowledgement(self.acknowledgement(
                          evidence=cases.evidence("effect", b"x")))))
        self.assertIn("acknowledgement",
                      members(check_acknowledgement(self.acknowledgement(extra=1))))


class CommitSuccessionTests(unittest.TestCase):
    def pending(self, destinations):
        return cases.commit(receipt=cases.receipt(delivery="pending"),
                            deliveries=list(destinations))

    def delivered(self):
        return cases.commit(receipt=cases.receipt(delivery="delivered"), deliveries=[])

    def test_a_destination_leaves_only_with_its_acknowledgement(self):
        destination = cases.destination("note.value")
        codes = [code for code, _ in commit_successor_problems(self.pending([destination]),
                                                              self.delivered(), set())]
        self.assertEqual(codes, ["delivery-unacknowledged"])
        acknowledged = {tuple(sorted(destination.items()))}
        self.assertEqual(commit_successor_problems(self.pending([destination]),
                                                   self.delivered(), acknowledged), [])

    def test_a_destination_is_never_added_to_a_pending_set(self):
        before = self.pending([cases.destination("note.value")])
        after = self.pending([cases.destination("verdict.value", "edit.answer")])
        self.assertIn("deliveries-mutated",
                      [code for code, _ in commit_successor_problems(before, after, set())])

    def test_the_control_edges_of_a_completion_are_frozen(self):
        before = cases.commit(receipt=cases.receipt(delivery="pending"),
                              control_edges=[{"from": "edit.done", "to": "note.start"}],
                              deliveries=[])
        after = cases.commit(receipt=cases.receipt(delivery="pending"), control_edges=[],
                             deliveries=[])
        self.assertIn("control-edges-mutated",
                      [code for code, _ in commit_successor_problems(before, after, set())])

    def test_a_temporary_withholding_records_the_destinations_it_resumes(self):
        before = cases.commit(receipt=cases.receipt(status="reconciliation_required",
                                                    delivery="withheld", answer=None),
                              control_edges=[], deliveries=[])
        after = cases.commit(receipt=cases.receipt(delivery="pending"), control_edges=[],
                            deliveries=[cases.destination("note.value")])
        self.assertEqual(commit_successor_problems(before, after, set()), [])


class DeliveryAdvanceTests(unittest.TestCase):
    def test_a_reconciled_withholding_resumes_its_delivery(self):
        before = cases.receipt(status="reconciliation_required", delivery="withheld",
                               answer=None)
        after = cases.receipt(status="done", delivery="pending")
        self.assertEqual(receipt_advance_problems(before, after), [])
        again = cases.receipt(status="done", delivery="delivered")
        self.assertEqual(receipt_advance_problems(after, again), [])

    def test_a_stop_fence_and_a_done_decision_keep_their_withholding(self):
        stopped = cases.receipt(status="stopped", delivery="withheld")
        resolved = cases.receipt(status="done", delivery="pending")
        self.assertIn("state-transition",
                      [code for code, _ in receipt_advance_problems(stopped, resolved)])
        done = cases.receipt(delivery="withheld")
        delivered = cases.receipt(status="done", delivery="delivered")
        self.assertIn("delivery-regression",
                      [code for code, _ in receipt_advance_problems(done, delivered)])


if __name__ == "__main__":
    unittest.main()
