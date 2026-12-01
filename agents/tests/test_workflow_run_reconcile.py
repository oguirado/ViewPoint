"""Offline unit tests for effect-key reconciliation and approval consumption.

The decisions are pure reads over durable state, so each case is one journal
state plus one observation: what may be delivered without redispatching, what
must be reconciled under the original key, and the one record that reopens a
fenced key. The round-two cases check both sides of the transition after a
reopen: a temporary withholding is not a delivery, and the resolved attempt is.

The round-three cases check the transition the review found misread: the plan is
made for the *current* claim, so a replacement attempt is reconciled under its
own attempt and a replayed ``running`` receipt is reconciled as soon as
authoritative evidence exists.

``consume`` is the one decider that appends: the token and the edit claim it
wins are one record, so the cases assert the pair and not only the token. The
edit's Q3 order - the decision, the checkpoint's qualified receipt, then the
consumption - is driven by ``workflow_run_cases.authorized_edit``.
"""

from __future__ import annotations

import sys
import tempfile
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
    DELIVER,
    IDLE,
    RECONCILE,
    REDISPATCH,
    SETTLED,
    Journal,
    Reconciler,
    Refusal,
    step_key,
)

EDIT_KEY = step_key(cases.RUN_ID, "edit", 0)
NOTE_KEY = step_key(cases.RUN_ID, "note", 0)
DRAFT_KEY = step_key(cases.RUN_ID, "draft", 0)
ATTEMPT_A = "att_01j9f4k2_a"
ATTEMPT_B = "att_01j9f4k2_b"
APPROVAL = "ap_01j9f4k2"
EDGES = [{"from": "edit.done", "to": "note.start"}]


class ReconcileCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.journal = Journal.open(self.directory.name, verifier=cases.SyntheticVerifier())
        self.addCleanup(self.journal.close)
        self.journal.open_run(cases.RUN_ID, cases.graph(), cases.inputs())
        self.reconciler = Reconciler(self.journal)

    def decided(self, action="approve"):
        cases.bind(self.journal)
        self.journal.append_authorization(cases.authorization("pending"))
        next_state = self.reconciler.decide(APPROVAL, action)
        self.journal.append_authorization(next_state)
        cases.checkpoint_done(self.journal)
        return next_state

    def claim(self, node="edit", activation=0, attempt=ATTEMPT_A):
        """Claim one activation: the Q3 order for the edit, a plain claim otherwise."""
        if node != "edit":
            return self.reconciler.claim(node, activation, attempt)
        cases.authorize(self.journal)
        cases.checkpoint_done(self.journal)
        return cases.consume(self.journal, attempt, node, activation)

    def editing(self, answer=cases.TEXT, destinations=(), delivery=None):
        """Register, dispatch and complete the edit, with an optional fan-out."""
        cases.register(self.journal, "edit")
        cases.run(self.journal, "edit", ATTEMPT_A)
        delivered = delivery or ("pending" if destinations else "none")
        self.journal.append_commit(cases.commit(
            receipt=cases.receipt(attempt_id=ATTEMPT_A,
                                  answer={"type": "text", "value": answer},
                                  delivery=delivered),
            control_edges=[dict(edge) for edge in EDGES],
            deliveries=list(destinations)))

    def reopen(self):
        """Close and reopen the run, so every read comes from replay."""
        self.journal.close()
        self.journal = Journal.open(self.directory.name, verifier=cases.SyntheticVerifier())
        self.addCleanup(self.journal.close)
        self.reconciler = Reconciler(self.journal)
        return self.journal


class EffectKeyTests(ReconcileCase):
    def test_an_unclaimed_key_is_idle(self):
        plan = self.reconciler.plan(NOTE_KEY)
        self.assertEqual(plan["decision"], IDLE)
        self.assertIsNone(plan["answer"])

    def test_a_pending_answer_is_delivered_to_its_outstanding_destination(self):
        self.claim()
        self.editing(destinations=[cases.destination("note.value")])
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], DELIVER)
        self.assertEqual(plan["answer"], {"type": "text", "value": cases.TEXT})
        self.assertEqual(plan["destinations"], [cases.destination("note.value")])
        self.assertTrue(plan["durable"])

    def test_an_acknowledged_answer_leaves_nothing_to_deliver(self):
        self.claim()
        self.editing(destinations=[cases.destination("note.value")])
        self.journal.append_acknowledgement(EDIT_KEY, ATTEMPT_A,
                                            cases.destination("note.value"), 0,
                                            cases.evidence("admission", b"inserted"))
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], SETTLED)
        self.assertEqual(plan["answer"], {"type": "text", "value": cases.TEXT})

    def test_a_local_completion_is_settled_without_a_destination(self):
        self.claim()
        self.editing()
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], SETTLED)
        self.assertEqual(plan["status"], "done")

    def test_a_recorded_attempt_with_inconclusive_evidence_is_reconciled(self):
        self.claim()
        for observed in (None, True):
            with self.subTest(observed=observed):
                plan = self.reconciler.plan(EDIT_KEY, observed=observed)
                self.assertEqual(plan["decision"], RECONCILE)
                self.assertEqual(plan["attempt_id"], ATTEMPT_A)
                self.assertFalse(plan["durable"])
                self.assertIsNone(plan["requires"])

    def test_only_a_persisted_determination_reopens_a_fenced_key(self):
        self.claim("draft", 0, ATTEMPT_A)
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], RECONCILE)
        self.assertEqual(plan["requires"], "determination")
        with self.assertRaises(Refusal) as caught:
            self.claim("draft", 0, ATTEMPT_B)
        self.assertIn("unresolved attempt", caught.exception.reason)
        self.reconciler.determine(DRAFT_KEY,
                                  cases.nonentry_evidence("draft", ATTEMPT_A))
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], REDISPATCH)
        self.assertTrue(plan["durable"])
        self.assertTrue(self.claim("draft", 0, ATTEMPT_B)["appended"])

    def test_a_determination_needs_the_service_to_verify_the_non_entry(self):
        self.claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.determine(DRAFT_KEY, cases.evidence("executor", b"never entered"))
        self.assertIn("could not verify", caught.exception.reason)
        # Evidence about another attempt establishes nothing about this one.
        with self.assertRaises(Refusal) as caught:
            self.reconciler.determine(DRAFT_KEY,
                                      cases.nonentry_evidence("draft", ATTEMPT_B))
        self.assertIn("could not verify", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.determine(DRAFT_KEY,
                                      cases.nonentry_evidence("draft", ATTEMPT_A,
                                                              verdict="entered"))
        self.assertIn("reached the sender", caught.exception.reason)
        self.assertEqual(self.reconciler.plan(DRAFT_KEY, observed=False)["decision"], RECONCILE)

    def test_a_failed_attempt_keeps_the_key_fenced_after_a_reopen(self):
        self.claim("draft", 0, ATTEMPT_A)
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT_A)
        self.journal.append_commit(cases.commit(
            receipt=cases.receipt_variant("draft", attempt_id=ATTEMPT_A, status="failed",
                                          answer=None, delivery="none",
                                          evidence=[cases.evidence("effect", b"the guest moved")]),
            control_edges=[], deliveries=[]))
        self.reopen()
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], SETTLED)
        self.assertIsNone(plan["requires"])
        with self.assertRaises(Refusal) as caught:
            self.reconciler.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        self.assertIn("places it in the sender", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            self.claim("draft", 0, ATTEMPT_B)
        self.assertIn("applied at most once", caught.exception.reason)

    def test_a_reconciliation_withholds_and_never_delivers(self):
        self.claim()
        cases.register(self.journal, "edit")
        cases.run(self.journal, "edit", ATTEMPT_A)
        withheld = self.reconciler.reconciliation_receipt(
            cases.receipt(attempt_id=ATTEMPT_A, answer=None))
        self.assertEqual(withheld["status"], "reconciliation_required")
        self.assertEqual(withheld["delivery"], "withheld")
        self.journal.append_commit(cases.commit(receipt=withheld, control_edges=[]))
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], RECONCILE)
        self.reopen()
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], RECONCILE)
        self.assertFalse(plan["durable"])
        self.assertTrue(self.journal.adopted)

    def test_a_resolved_reconciliation_delivers_its_verified_answer(self):
        self.claim()
        cases.register(self.journal, "edit")
        cases.run(self.journal, "edit", ATTEMPT_A)
        withheld = self.reconciler.reconciliation_receipt(
            cases.receipt(attempt_id=ATTEMPT_A, answer=None))
        self.journal.append_commit(cases.commit(receipt=withheld, control_edges=[]))
        self.reopen()

        destination = cases.destination("note.value")
        self.journal.append_commit(cases.commit(
            receipt=cases.receipt(attempt_id=ATTEMPT_A,
                                  answer={"type": "text", "value": cases.TEXT},
                                  delivery="pending"),
            control_edges=[dict(edge) for edge in EDGES], deliveries=[destination]))
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], DELIVER)
        self.assertEqual(plan["answer"], {"type": "text", "value": cases.TEXT})
        self.assertEqual(plan["destinations"], [destination])
        self.reopen()
        self.assertEqual(self.reconciler.plan(EDIT_KEY)["decision"], DELIVER)

    def test_a_fenced_stop_settles_without_delivering(self):
        self.claim()
        cases.register(self.journal, "edit")
        cases.run(self.journal, "edit", ATTEMPT_A)
        self.journal.append_commit(cases.commit(
            receipt=cases.receipt(attempt_id=ATTEMPT_A, status="stopped", delivery="withheld"),
            control_edges=[]))
        plan = self.reconciler.plan(EDIT_KEY)
        self.assertEqual(plan["decision"], SETTLED)
        self.assertEqual(plan["status"], "stopped")
        self.assertIsNone(plan["answer"])

    def test_an_effect_key_is_a_digest(self):
        with self.assertRaises(Refusal) as caught:
            self.reconciler.plan("not a digest")
        self.assertEqual(caught.exception.code, "FORBIDDEN")

    def test_unresolved_reports_every_key_with_an_outstanding_attempt(self):
        self.claim("edit", 0, ATTEMPT_A)
        self.claim("draft", 0, "att_draft")
        self.assertEqual(self.reconciler.unresolved(), sorted([EDIT_KEY, DRAFT_KEY]))
        self.editing()
        self.assertEqual(self.reconciler.unresolved(), [DRAFT_KEY])

    def test_the_same_claim_replayed_is_not_written_twice(self):
        first = self.claim("draft", 0, ATTEMPT_A)
        self.assertTrue(first["appended"])
        second = self.claim("draft", 0, ATTEMPT_A)
        self.assertFalse(second["appended"])
        self.assertEqual(second["record"]["seq"], first["record"]["seq"])

    def test_a_reconciliation_receipt_names_its_attempt_and_no_answer(self):
        with self.assertRaises(Refusal) as caught:
            self.reconciler.reconciliation_receipt(cases.receipt(attempt_id=None))
        self.assertIn("names the attempt", caught.exception.reason)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.reconciliation_receipt(cases.receipt(attempt_id=ATTEMPT_A))
        self.assertIn("no verified answer", caught.exception.reason)


class ReplacementAttemptTests(ReconcileCase):
    """The plan is made for the claim that is current, not for a replaced one."""

    def failed(self, attempt=ATTEMPT_A):
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", attempt)
        self.journal.append_commit(cases.commit(
            receipt=cases.receipt_variant("draft", attempt_id=attempt, status="failed",
                                          answer=None, delivery="none"),
            control_edges=[], deliveries=[]))

    def test_a_replacement_attempt_is_reconciled_under_its_own_attempt(self):
        self.claim("draft", 0, ATTEMPT_A)
        self.failed()
        self.reconciler.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], REDISPATCH)
        self.assertEqual(plan["attempt_id"], ATTEMPT_A)
        self.claim("draft", 0, ATTEMPT_B)
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], RECONCILE)
        self.assertEqual(plan["attempt_id"], ATTEMPT_B)
        self.reopen()
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(plan["decision"], RECONCILE)
        self.assertEqual(plan["attempt_id"], ATTEMPT_B)

    def test_the_replacement_attempt_runs_through_its_own_receipts(self):
        self.claim("draft", 0, ATTEMPT_A)
        self.failed()
        self.reconciler.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        self.claim("draft", 0, ATTEMPT_B)
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT_B)
        self.assertEqual(self.reconciler.plan(DRAFT_KEY)["decision"], IDLE)
        self.assertEqual(self.reconciler.plan(DRAFT_KEY, observed=True)["decision"], RECONCILE)
        self.assertEqual(self.reconciler.plan(DRAFT_KEY, observed=False)["requires"],
                         "determination")
        cases.finish(self.journal, "draft", control_edges=[{"from": "draft.done",
                                                            "to": "tests.start"}],
                     attempt_id=ATTEMPT_B, answer={"type": "text", "value": "a release note"})
        plan = self.reconciler.plan(DRAFT_KEY)
        self.assertEqual(plan["decision"], SETTLED)
        self.assertEqual(plan["status"], "done")
        self.reopen()
        self.assertEqual(self.reconciler.plan(DRAFT_KEY)["status"], "done")

    def test_a_replayed_running_attempt_is_reconciled_when_evidence_exists(self):
        self.claim("draft", 0, ATTEMPT_A)
        cases.register(self.journal, "draft")
        cases.run(self.journal, "draft", ATTEMPT_A)
        self.assertEqual(self.reconciler.plan(DRAFT_KEY)["decision"], IDLE)
        for observed in (True, False):
            with self.subTest(observed=observed):
                plan = self.reconciler.plan(DRAFT_KEY, observed=observed)
                self.assertEqual(plan["decision"], RECONCILE)
                self.assertEqual(plan["attempt_id"], ATTEMPT_A)
        self.reopen()
        plan = self.reconciler.plan(DRAFT_KEY, observed=True)
        self.assertEqual(plan["decision"], RECONCILE)
        self.assertEqual(plan["attempt_id"], ATTEMPT_A)

    def test_a_returned_plan_cannot_change_the_next_plan(self):
        self.claim("draft", 0, ATTEMPT_A)
        self.failed()
        self.reconciler.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        self.claim("draft", 0, ATTEMPT_B)
        plan = self.reconciler.plan(DRAFT_KEY, observed=False)
        plan["decision"] = REDISPATCH
        plan["attempt_id"] = ATTEMPT_A
        again = self.reconciler.plan(DRAFT_KEY, observed=False)
        self.assertEqual(again["decision"], RECONCILE)
        self.assertEqual(again["attempt_id"], ATTEMPT_B)

    def test_a_returned_preimage_cannot_change_the_digest(self):
        self.decided("approve")
        token = self.journal.authorizations[APPROVAL]
        first = self.reconciler.preimage_for(APPROVAL)
        self.assertEqual(cases.effect_digest(), token["effect_sha256"])
        self.assertEqual(first, cases.preimage())
        first["slot_id"] = "slot_other"
        self.assertEqual(self.reconciler.preimage_for(APPROVAL), cases.preimage())
        self.assertEqual(self.journal.preimages[token["effect_sha256"]], cases.preimage())


class ApprovalConsumptionTests(ReconcileCase):
    def test_an_authenticated_decision_authorizes_once(self):
        token = self.decided("approve")
        self.assertEqual(token["state"], "authorized")
        self.assertIsNone(token["step_key"])
        self.assertIsNone(token["attempt_id"])
        with self.assertRaises(Refusal) as caught:
            self.reconciler.decide(APPROVAL, "approve")
        self.assertIn("second decision", caught.exception.reason)

    def test_a_deny_selects_the_denied_outcome(self):
        token = self.decided("deny")
        self.assertEqual(token["state"], "denied")
        with self.assertRaises(Refusal) as caught:
            self.reconciler.consume(APPROVAL, "edit", 0, ATTEMPT_A)
        self.assertIn("only an authorized token", caught.exception.reason)

    def test_the_token_is_consumed_with_the_claim_it_wins_in_one_record(self):
        self.decided("approve")
        consumed = self.reconciler.consume(APPROVAL, "edit", 0, ATTEMPT_A)
        self.assertEqual(consumed["authorization"]["state"], "consumed")
        self.assertEqual(consumed["authorization"]["step_key"], EDIT_KEY)
        self.assertEqual(consumed["authorization"]["attempt_id"], ATTEMPT_A)
        self.assertEqual(consumed["claim"]["step_key"], EDIT_KEY)
        self.assertEqual(consumed["claim"]["attempt_id"], ATTEMPT_A)
        record = self.journal.records[-1]
        self.assertEqual(record["body"]["kind"], "consumption")
        self.assertEqual(self.journal.authorizations[APPROVAL]["state"], "consumed")
        self.assertEqual(self.journal.claims[EDIT_KEY][0]["attempt_id"], ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.consume(APPROVAL, "edit", 0, ATTEMPT_A)
        self.assertIn("consumed once", caught.exception.reason)

    def test_consumption_requires_the_approved_edit_activation(self):
        self.decided("approve")
        with self.assertRaises(Refusal) as caught:
            self.reconciler.consume(APPROVAL, "note", 0, ATTEMPT_B)
        self.assertIn("the approved edit is edit", caught.exception.reason)

    def test_a_consumed_token_admits_no_further_transition(self):
        self.decided("approve")
        self.reconciler.consume(APPROVAL, "edit", 0, ATTEMPT_A)
        for action in ("withdraw", "decide"):
            with self.subTest(action=action):
                with self.assertRaises(Refusal):
                    if action == "withdraw":
                        self.reconciler.withdraw(APPROVAL)
                    else:
                        self.reconciler.decide(APPROVAL, "deny")

    def test_stop_withdraws_pending_and_authorized_tokens_only(self):
        cases.bind(self.journal)
        self.journal.append_authorization(cases.authorization("pending"))
        withdrawn = self.reconciler.withdraw(APPROVAL)
        self.assertEqual(withdrawn["state"], "withdrawn")
        self.journal.append_authorization(withdrawn)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.withdraw(APPROVAL)
        self.assertIn("cannot be withdrawn", caught.exception.reason)

    def test_an_authorized_token_is_withdrawn_by_stop(self):
        self.decided("approve")
        self.assertEqual(self.reconciler.withdraw(APPROVAL)["state"], "withdrawn")

    def test_an_unknown_approval_is_not_found(self):
        with self.assertRaises(Refusal) as caught:
            self.reconciler.decide("ap_unknown", "approve")
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_the_resolved_edit_must_be_the_effect_the_approval_names(self):
        cases.bind(self.journal)
        self.journal.append_authorization(cases.authorization("pending"))
        self.journal.append_authorization(cases.authorization("authorized"))
        cases.checkpoint_done(self.journal, text_sha256="0" * 64)
        with self.assertRaises(Refusal) as caught:
            self.reconciler.consume(APPROVAL, "edit", 0, ATTEMPT_A)
        self.assertIn("another text_sha256", caught.exception.reason)
        self.assertEqual(self.journal.authorizations[APPROVAL]["state"], "authorized")
        self.assertEqual(self.journal.claims.get(EDIT_KEY), None)

    def test_the_preimage_of_a_token_is_readable(self):
        self.decided("approve")
        self.assertEqual(self.reconciler.preimage_for(APPROVAL), cases.preimage())

    def test_the_approval_token_never_offers_a_retry_or_a_command(self):
        with self.assertRaises(Refusal) as caught:
            self.reconciler.decide(APPROVAL, "approve")
        self.assertIsNone(caught.exception.retry_after)
        self.assertIsNone(caught.exception.next_command)
        self.assertEqual(set(caught.exception.as_error()),
                         {"code", "reason", "retry_after", "next_command"})


if __name__ == "__main__":
    unittest.main()
