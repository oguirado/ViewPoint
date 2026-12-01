"""Public journal regressions and mutation controls for round nine."""

import unittest

from test_workflow_run_round8 import (
    ACTIVATION_ONE,
    ATTEMPT_A,
    ATTEMPT_B,
    DRAFT_KEY,
    ENTERED,
    PARENT_LEGACY,
    RUN_ID,
    JournalCase,
    Unreadable,
    cases,
)
from metaviewer_agents.workflow_run import (
    Journal, Reconciler, Refusal, effect_sha256, project, text_sha256,
)
from metaviewer_agents.workflow_run import journal as journal_module
from workflow_run_mutants import load_mutant


class EntryDecisionTests(JournalCase):
    def failed_successor(self, running_evidence, successor_evidence):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        running = cases.receipt_variant("draft", attempt_id=ATTEMPT_A, status="running",
                                        evidence=running_evidence)
        journal.append_commit(cases.commit(receipt=running, control_edges=[]))
        journal.close()
        journal = self.reopen()
        appended = cases.finish(journal, "draft", attempt_id=ATTEMPT_A, status="failed",
                                evidence=successor_evidence)
        return journal, appended["record"]["body"]

    def assert_entry_fenced(self, journal):
        old_head = journal.head
        self.assertEqual((project(journal)["state"], project(journal)["reconciliation_required"]),
                         ("failed", False))
        with self.assertRaisesRegex(Refusal, "places it in the sender"):
            Reconciler(journal).determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        with self.assertRaisesRegex(Refusal, "applied at most once"):
            journal.append_claim("draft", 0, ATTEMPT_B)
        self.assertEqual(journal.head, old_head)

    def test_a_decoderless_successor_preserves_positive_entry(self):
        entered = cases.nonentry_evidence("draft", ATTEMPT_A, verdict=ENTERED)
        journal, body = self.failed_successor([entered], [entered])
        self.assertEqual(body["entry"], ENTERED)
        self.assert_entry_fenced(journal)
        journal.close()
        self.assert_entry_fenced(self.reopen(cases.SyntheticVerifier()))

    def test_replay_preserves_entry_over_a_previously_written_null_successor(self):
        entered = cases.nonentry_evidence("draft", ATTEMPT_A, verdict=ENTERED)
        journal, _ = self.failed_successor([entered], [entered])
        journal.close()
        self.forge(lambda body: body.update(entry=None))
        self.assert_entry_fenced(self.reopen())

    def test_a_decoderless_successor_leaves_inconclusive_entry_unsettled(self):
        opaque = cases.executor_evidence(b"no decision")
        journal, body = self.failed_successor([opaque], [opaque])
        self.assertIsNone(body["entry"])
        self.assertEqual((project(journal)["state"], project(journal)["reconciliation_required"]),
                         ("running", True))


class EntryQualificationTests(JournalCase):
    def write_failed(self, executor):
        journal = Journal.create(self.root)
        self.addCleanup(journal.close)
        journal.open_run(RUN_ID, cases.graph(), cases.inputs())
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        cases.finish(journal, "draft", attempt_id=ATTEMPT_A, status="failed", evidence=[executor])
        journal.close()

    def test_conflicting_nonentry_plan_can_be_resolved_by_qualifying_entry_once(self):
        executor = cases.nonentry_evidence("draft", ATTEMPT_A, verdict=ENTERED)
        self.write_failed(executor)
        journal = self.reopen(cases.SyntheticVerifier())
        planner = Reconciler(journal)
        plan = planner.plan(DRAFT_KEY, observed=False)
        self.assertEqual((plan["decision"], plan["requires"]), ("reconcile", "entry_qualification"))
        with self.assertRaisesRegex(Refusal, "places it in the sender"):
            planner.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        result = planner.qualify_entry(DRAFT_KEY, executor["sha256"])
        self.assertTrue(result["appended"])
        self.assertEqual(result["record"]["body"]["evidence_sha256"], executor["sha256"])
        self.assertEqual(project(journal)["state"], "failed")
        journal.close()
        journal = self.reopen()
        repeat = Reconciler(journal).qualify_entry(DRAFT_KEY, executor["sha256"])
        self.assertEqual(repeat, {"record": result["record"], "appended": False})
        self.assertEqual(journal.head, result["record"]["sha256"])
        plan = Reconciler(journal).plan(DRAFT_KEY, observed=False)
        self.assertEqual((plan["decision"], plan["requires"]), ("settled", None))
        self.assertFalse(project(journal)["reconciliation_required"])
        with self.assertRaisesRegex(Refusal, "places it in the sender"):
            Reconciler(journal).determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        with self.assertRaisesRegex(Refusal, "applied at most once"):
            journal.append_claim("draft", 0, ATTEMPT_B)

    def test_only_the_current_activations_retained_executor_digest_can_qualify(self):
        executor = cases.nonentry_evidence("draft", ATTEMPT_A, verdict=ENTERED)
        self.write_failed(executor)
        journal = self.reopen(cases.SyntheticVerifier())
        head = journal.head
        with self.assertRaisesRegex(Refusal, "requires retained executor evidence"):
            Reconciler(journal).qualify_entry(DRAFT_KEY, "0" * 64)
        with self.assertRaisesRegex(Refusal, "current activation"):
            journal.append_entry_qualification(DRAFT_KEY, "draft", 1, ATTEMPT_A, executor["sha256"])
        self.assertEqual(journal.head, head)

    def test_a_retained_nonentry_verdict_cannot_be_qualified_as_entry(self):
        executor = cases.nonentry_evidence("draft", ATTEMPT_A)
        self.write_failed(executor)
        journal = self.reopen(cases.SyntheticVerifier())
        with self.assertRaisesRegex(Refusal, "proves non-entry"):
            Reconciler(journal).qualify_entry(DRAFT_KEY, executor["sha256"])

    def test_identical_legacy_bytes_hold_until_an_explicit_qualification(self):
        self.install(PARENT_LEGACY)
        for verifier, requires in ((None, "entry_verifier"),
                                   (Unreadable(), "entry_verifier"),
                                   (cases.SyntheticVerifier(), "entry_qualification")):
            with self.subTest(requires=requires):
                with Journal.open(self.root, verifier=verifier) as journal:
                    self.assertEqual(project(journal)["state"], "running")
                    self.assertEqual(Reconciler(journal).plan(ACTIVATION_ONE)["requires"], requires)
                    if requires == "entry_qualification":
                        receipt = journal.latest[ACTIVATION_ONE]["commit"]["receipt"]
                        Reconciler(journal).qualify_entry(ACTIVATION_ONE, receipt["evidence"][-1]["sha256"])
        for verifier in (None, Unreadable(), cases.SyntheticVerifier()):
            with self.subTest(verifier=verifier):
                with Journal.open(self.root, verifier=verifier) as journal:
                    self.assertEqual(project(journal)["state"], "failed")
                    self.assertFalse(project(journal)["reconciliation_required"])


class AppliedClaimTests(JournalCase):
    def test_done_claim_retries_are_refused_live_and_on_reopen(self):
        journal = self.pinned()
        claim = journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        self.assertFalse(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])
        cases.finish(journal, "draft", attempt_id=ATTEMPT_A,
                     control_edges=[{"from": "draft.done", "to": "tests.start"}],
                     answer={"type": "text", "value": cases.TEXT})
        for reopened in (False, True):
            with self.subTest(reopened=reopened):
                if reopened:
                    journal.close()
                    journal = self.reopen()
                with self.assertRaisesRegex(Refusal, "settled.*claim_record"):
                    Reconciler(journal).claim("draft", 0, ATTEMPT_A)
                self.assertEqual(journal.claim_record("draft", 0, ATTEMPT_A),
                                 claim["record"])

    def test_a_terminal_failure_fences_other_keys_before_and_after_reopen(self):
        journal = self.pinned()
        self.failed_draft(journal, ENTERED)
        head = journal.head
        for reopened in (False, True):
            with self.subTest(reopened=reopened):
                if reopened:
                    journal.close()
                    journal = self.reopen()
                with self.assertRaisesRegex(Refusal, "run is terminal"):
                    journal.append_claim("tests", 0, ATTEMPT_B)
                with self.assertRaisesRegex(Refusal, "run is terminal"):
                    cases.register(journal, "tests")
                self.assertEqual(journal.head, head)
                self.assertEqual(project(journal)["state"], "failed")

    def test_a_prior_determination_cannot_plan_redispatch_in_a_terminal_run(self):
        journal = self.pinned()
        self.failed_draft(journal, "never_entered")
        planner = Reconciler(journal)
        planner.determine(DRAFT_KEY, cases.nonentry_evidence("draft", ATTEMPT_A))
        journal.append_claim("tests", 0, ATTEMPT_B)
        cases.register(journal, "tests")
        cases.run(journal, "tests", ATTEMPT_B)
        cases.finish(journal, "tests", attempt_id=ATTEMPT_B, status="failed", evidence=[
            cases.nonentry_evidence("tests", ATTEMPT_B, verdict=ENTERED),
        ])
        self.assertEqual(project(journal)["state"], "failed")
        self.assertEqual(planner.plan(DRAFT_KEY)["decision"], "settled")


class ActivationVerifier(cases.SyntheticVerifier):
    def __init__(self, activation, attempt):
        self.activation = activation
        self.attempt = attempt

    def checkpoint_preimage(self, evidence, binding):
        if (binding["activation"], binding["attempt_id"], binding["step_key"]) != (
                self.activation, self.attempt, cases.step_key(RUN_ID, "snap", self.activation)):
            return None
        return super().checkpoint_preimage(evidence, binding)


class ClaimLookupTests(JournalCase):
    def test_replay_decodes_a_shared_legacy_attempt_under_its_own_activation(self):
        writer = load_mutant("prior_attempt_owner", journal_module,
                             "        owner = self._attempt_keys.get(attempt_id)",
                             "        owner = None", "legacy fixture writer")
        journal = self.pinned(module=writer)
        journal.append_claim("draft", 0, ATTEMPT_A)
        journal.append_claim("draft", 1, ATTEMPT_A)
        journal.append_commit(cases.commit(receipt=cases.receipt_variant(
            "draft", step_key=ACTIVATION_ONE, status="waiting", attempt_id=None),
            control_edges=[]))
        executor = cases.nonentry_evidence("draft", ATTEMPT_A, activation=1)
        journal.append_commit(cases.commit(receipt=cases.receipt_variant(
            "draft", step_key=ACTIVATION_ONE, status="failed", attempt_id=ATTEMPT_A,
            evidence=[executor]), control_edges=[]))
        journal.close()
        self.forge(lambda body: body.pop("entry"))
        seen = []

        class RecordingVerifier(cases.SyntheticVerifier):
            def never_entered(self, evidence, binding):
                seen.append((binding["activation"], binding["attempt_id"],
                             binding["evidence_sha256"]))
                return super().never_entered(evidence, binding)

        with Journal.open(self.root, verifier=RecordingVerifier()) as reader:
            self.assertEqual(seen, [(1, ATTEMPT_A, executor["sha256"])])
            self.assertEqual(reader.entry_reading(ACTIVATION_ONE, ATTEMPT_A), "never_entered")

    def test_consumption_replay_resolves_the_checkpoint_at_its_bound_activation(self):
        verifier = ActivationVerifier(0, cases.CHECKPOINT_ATTEMPT)
        journal = self.pinned(verifier=verifier)
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        cases.consume(journal, ATTEMPT_A)
        journal.close()
        with Journal.open(self.root, verifier=verifier) as reader:
            self.assertEqual(reader.authorizations[cases.APPROVAL_ID]["state"], "consumed")

    def test_checkpoint_replay_recovers_its_claims_activation(self):
        verifier = ActivationVerifier(0, cases.CHECKPOINT_ATTEMPT)
        journal = self.pinned(verifier=verifier)
        cases.checkpoint_done(journal)
        journal.close()
        with Journal.open(self.root, verifier=verifier) as reader:
            key = cases.step_key(RUN_ID, "snap", 0)
            self.assertEqual(reader.latest[key]["commit"]["receipt"]["status"], "done")


class ConsumptionFenceTests(JournalCase):
    def test_a_foreign_preimage_cannot_be_adopted_on_replay(self):
        journal = self.pinned()
        journal.append_preimage(cases.preimage())
        journal.close()
        self.forge(lambda body: body["preimage"].update(revision_sha256="0" * 64))
        with self.assertRaisesRegex(Refusal, "the preimage names another revision") as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")

    def test_two_valid_tokens_cannot_authorize_a_second_dispatch_of_one_key(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        cases.consume(journal, ATTEMPT_A)
        cases.register(journal, "edit")
        cases.run(journal, "edit", ATTEMPT_A)
        cases.finish(journal, "edit", attempt_id=ATTEMPT_A, status="done",
                     control_edges=[{"from": "edit.done", "to": "note.start"}],
                     slot_id=cases.SLOT_ID, binding_generation="7",
                     checkpoint_ref=cases.CHECKPOINT_REF,
                     answer={"type": "text", "value": cases.TEXT},
                     evidence=[cases.effect_evidence(ATTEMPT_A)])
        second_token = "ap_01j9f4k2_second"
        changed = {"text_sha256": text_sha256("a separately approved text")}
        preimage = cases.preimage(**changed)
        effect = effect_sha256(preimage)
        journal.append_preimage(preimage)
        journal.append_binding(second_token, effect, 0)
        for state in ("pending", "authorized"):
            journal.append_authorization(cases.authorization(
                state, approval_id=second_token, effect_sha256=effect))
        checkpoint = "att_01j9f4k2_snap_second"
        key = cases.step_key(RUN_ID, "snap", 1)
        journal.append_claim("snap", 1, checkpoint)
        for status, attempt in (("waiting", None), ("running", checkpoint)):
            journal.append_commit(cases.commit(receipt=cases.receipt_variant(
                "snap", step_key=key, status=status, attempt_id=attempt), control_edges=[]))
        journal.append_commit(cases.commit(receipt=cases.receipt_variant(
            "snap", step_key=key, status="done", attempt_id=checkpoint,
            slot_id=cases.SLOT_ID, binding_generation="7", checkpoint_ref=cases.CHECKPOINT_REF,
            answer={"type": "checkpoint_ref", "value": cases.CHECKPOINT_REF},
            evidence=[cases.checkpoint_evidence(**changed)]),
            control_edges=[{"from": "snap.done", "to": "edit.start"}]))
        for reopened in (False, True):
            with self.subTest(reopened=reopened):
                if reopened:
                    journal.close()
                    journal = self.reopen(cases.SyntheticVerifier())
                head = journal.head
                with self.assertRaisesRegex(Refusal, "applied at most once"):
                    cases.consume(journal, ATTEMPT_B, approval_id=second_token)
                self.assertEqual(journal.head, head)
                self.assertEqual(journal.authorizations[second_token]["state"], "authorized")


if __name__ == "__main__":
    unittest.main()
