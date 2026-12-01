"""Round eight of the workflow run journal: one decision, one answer.

Each class names the finding it holds the case for - of the round-seven review,
and then of round eight's own pre-review - and the case that makes it fail. The
library is a pure offline fold over an append-only journal, so the acceptance here
is unit level: no CLI and no MCP verb is added, and nothing below claims a live
run.

Self-contained on purpose, like the round-seven file: it imports only names the
library published before round eight and drives its history through
``workflow_run_cases``, so the same file runs against any revision and against the
fix. That is what makes the pair a measurement rather than a claim::

    git archive a98cf3d07c8b32faf6349a1fda992cb09d194e07 agents/metaviewer_agents \\
        | tar -x -C target/probe-parent-r8

    mkdir -p target/probe-parent-r8/agents/tests/fixtures
    cp agents/tests/test_workflow_run_round8.py agents/tests/workflow_run_cases.py \\
        target/probe-parent-r8/agents/tests/
    cp agents/tests/fixtures/workflow_run_parent_r8_legacy.jsonl \\
        target/probe-parent-r8/agents/tests/fixtures/

    python3 -B -m unittest discover -s target/probe-parent-r8/agents/tests \\
        -p 'test_workflow_run_round8.py'       # rc 1
    python3 -B -m unittest discover -s agents/tests \\
        -p 'test_workflow_run_round8.py'       # rc 0

``PreDecisionRecordTests`` measures the reader against the parent's own bytes
rather than against a history this file wrote, so its cases pass on ``a98cf3d`` -
which decoded every commit - and on the fix, and fail on the round-eight
candidate that answered those records from their labels alone. Swap the archive
revision for ``159fec82c12ead3ce0ee4ec6ee3b60ff7304b1f0`` to measure that pair.

The mutation controls at the end load a copy of the library module with one
marker replaced - one marker, nothing else - and show that the assertion the real
case makes is exactly the one that fails without it.
"""

from __future__ import annotations

import json
import os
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

from metaviewer_agents.workflow_run import (  # noqa: E402
    Journal,
    Reconciler,
    Refusal,
    project,
    step_key,
)
from metaviewer_agents.workflow_run import journal as journal_module  # noqa: E402
import workflow_run_cases as cases  # noqa: E402
from workflow_run_mutants import load_mutant  # noqa: E402

RUN_ID = cases.RUN_ID
APPROVAL_ID = cases.APPROVAL_ID
ATTEMPT_A = "att_01j9f4k2_a"
ATTEMPT_B = "att_01j9f4k2_b"
DRAFT_KEY = step_key(RUN_ID, "draft", 0)
ACTIVATION_ONE = step_key(RUN_ID, "draft", 1)
FIXTURES = Path(__file__).resolve().parent / "fixtures"
# The parent revision's own bytes (a98cf3d), written before the decision was
# stored with the commit: no commit body in it carries an `entry` member.
PARENT_LEGACY = FIXTURES / "workflow_run_parent_r8_legacy.jsonl"
# The three answers an attempt's retained evidence can give about its entry.
ENTERED = "entered"
NEVER_ENTERED = "never_entered"
INCONCLUSIVE = "inconclusive"


class Contradicting(cases.SyntheticVerifier):
    """A decoder that answers the other way about the same bytes."""

    def never_entered(self, evidence, binding):
        answer = super().never_entered(evidence, binding)
        return None if answer is None else not answer


class Unreadable(cases.SyntheticVerifier):
    """A decoder that cannot read the record at all."""

    def never_entered(self, evidence, binding):
        raise ValueError("this decoder cannot read the record")


def evidence_for(verdict):
    """The retained executor record that establishes one of the three answers."""
    if verdict == INCONCLUSIVE:
        return cases.executor_evidence(b"retained executor verdict: exit 0")
    return cases.nonentry_evidence("draft", ATTEMPT_A, verdict=verdict)


class JournalCase(unittest.TestCase):
    """One private run directory per case, exactly as the library expects."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "run"

    def pinned(self, module=None, verifier=None):
        module = module or journal_module
        handle = module.Journal.create(
            self.root, verifier=cases.SyntheticVerifier() if verifier is None else verifier)
        self.addCleanup(handle.close)
        handle.open_run(RUN_ID, cases.graph(), cases.inputs())
        return handle

    def reopen(self, verifier=None):
        handle = Journal.open(self.root, verifier=verifier)
        self.addCleanup(handle.close)
        return handle

    def failed_draft(self, journal, verdict, status="failed", **over):
        """Claim, register, run and complete one draft activation."""
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        return cases.finish(journal, "draft", attempt_id=ATTEMPT_A, status=status,
                            evidence=[evidence_for(verdict)], **over)

    def record(self, verdict):
        """Write one failed draft attempt and close the writer."""
        journal = self.pinned()
        self.failed_draft(journal, verdict)
        journal.close()

    def install(self, fixture):
        """Copy one parent journal into a private run directory, byte for byte."""
        self.root.mkdir(mode=0o700)
        (self.root / "journal.jsonl").write_bytes(fixture.read_bytes())
        (self.root / "owner.lock").write_bytes(b"")
        for name in ("journal.jsonl", "owner.lock"):
            os.chmod(self.root / name, 0o600)
        return self.root

    def forge(self, change):
        """Rewrite the newest record's body and re-digest its frame.

        The chain in front of it is untouched, so the result is a journal whose
        frames are all well formed and whose newest *body* is one this library
        has to refuse: the shape a reader meets when a writer recorded something
        it cannot read, with no click of a crash to explain it.
        """
        path = self.root / "journal.jsonl"
        lines = path.read_bytes().splitlines()
        record = json.loads(lines[-1])
        change(record["body"])
        record["sha256"] = journal_module.frame_digest(record["seq"], record["prev"],
                                                       record["body"])
        lines[-1] = cases.jcs_bytes(record)
        path.write_bytes(b"\n".join(lines) + b"\n")


class EntryDecisionTests(JournalCase):
    """Finding 8.1: the decision is a fact of the record, not of the opener.

    The round-seven candidate stored the decision in memory and re-derived it on
    replay, so a positive entry - an executor record the service decoded as
    ``entered`` - came back as ``failed`` with the flag cleared for a reader that
    had the decoder, and as ``running`` with ``reconciliation_required`` for one
    that did not, on the same journal head. A reader's answer about another
    process's effect is not a property of the bytes it happened to be opened
    with.
    """

    def readers(self):
        """The two ``Run`` readers and the plan, from one fresh open each."""
        rows = []
        for label, verifier in (("original", cases.SyntheticVerifier()),
                                ("absent", None),
                                ("contradicting", Contradicting()),
                                ("unreadable", Unreadable())):
            journal = self.reopen(verifier)
            try:
                run = project(journal)
                rows.append((label, run["state"], run["reconciliation_required"],
                             journal.run_record()["reconciliation_required"],
                             Reconciler(journal).plan(DRAFT_KEY)["decision"]))
            finally:
                journal.close()
        return rows

    def test_a_failure_that_proved_entry_is_the_same_run_for_every_reader(self):
        self.record(ENTERED)
        rows = self.readers()
        for label, state, flag, live, decision in rows:
            with self.subTest(reader=label):
                self.assertEqual(state, "failed")
                self.assertFalse(flag)
                self.assertFalse(live)
                self.assertEqual(decision, "settled")

    def test_a_failure_that_proved_non_entry_is_reconciled_for_every_reader(self):
        self.record(NEVER_ENTERED)
        rows = self.readers()
        for label, state, flag, live, decision in rows:
            with self.subTest(reader=label):
                self.assertEqual(state, "running")
                self.assertTrue(flag)
                self.assertTrue(live)
                self.assertEqual(decision, "reconcile")

    def test_a_failure_nothing_could_qualify_is_reconciled_for_every_reader(self):
        self.record(INCONCLUSIVE)
        rows = self.readers()
        for label, state, flag, live, decision in rows:
            with self.subTest(reader=label):
                self.assertEqual(state, "running")
                self.assertTrue(flag)
                self.assertTrue(live)
                self.assertEqual(decision, "reconcile")

    def test_the_decision_travels_with_the_record_it_was_taken_on(self):
        self.record(ENTERED)
        journal = self.reopen()
        try:
            bodies = [record["body"] for record in journal.records
                      if record["body"]["kind"] == "commit"]
            self.assertEqual([body["entry"] for body in bodies],
                             [None, None, ENTERED])
        finally:
            journal.close()

    def test_a_record_whose_decision_contradicts_its_own_evidence_is_refused(self):
        # A stopped receipt withholds a verified answer, which exists only
        # because the sender ran the attempt. A record that decided `never
        # entered` over those bytes contradicts itself, and the reader says so
        # instead of publishing the answer the record chose.
        forgetful = load_mutant(
            "journal_always_nonentry", journal_module,
            '                body["entry"] = derived',
            '                body["entry"] = "never_entered"',
            guard="the entry decision the writer takes")
        journal = self.pinned(module=forgetful)
        try:
            self.failed_draft(journal, ENTERED, status="stopped", delivery="withheld",
                              answer={"type": "text", "value": "the note"})
        finally:
            journal.close()
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertIn("contrary entry decision", caught.exception.reason)

    def test_a_decision_this_journal_cannot_read_is_refused(self):
        # The member is authoritative, so a value outside {entered,
        # never_entered, null} is a record this reader cannot answer for. It is
        # refused instead of published as an open question every fold then reads.
        self.record(ENTERED)
        self.forge(lambda body: body.__setitem__("entry", "maybe"))
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("entry decision this journal cannot read", caught.exception.reason)
        self.assertIsNone(caught.exception.retry_after)
        self.assertIsNone(caught.exception.next_command)

    def test_a_commit_record_carries_one_commit_and_one_decision(self):
        # The frame's member set is what makes `entry` readable at all: a third
        # member is a body this journal does not know how to fold, and the chain
        # digest cannot tell it from a mistake.
        self.record(ENTERED)
        self.forge(lambda body: body.__setitem__("note", "extra"))
        with self.assertRaises(Refusal) as caught:
            Journal.open(self.root)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertIn("a commit record carries one Commit", caught.exception.reason)


class PlanAgreementTests(JournalCase):
    """Finding 8.2: the plan and the ``Run`` give one answer about one key.

    A failed receipt the fold reports as ``reconciliation_required`` is not a key
    a caller may stop on. The candidate answered ``settled`` from the plan while
    the two ``Run`` readers answered ``running`` with the flag, so a caller
    following the per-key plan was told to stop while the run still owed the
    effect.
    """

    def plan_and_run(self, observed=None):
        journal = self.reopen()
        try:
            run = project(journal)
            plan = Reconciler(journal).plan(DRAFT_KEY, observed=observed)
            return run, plan
        finally:
            journal.close()

    def live_and_reopened(self, verdict, observed=None):
        """The same two answers from the writing handle and from the bytes."""
        journal = self.pinned()
        try:
            self.failed_draft(journal, verdict)
            live = (project(journal), Reconciler(journal).plan(DRAFT_KEY, observed=observed))
        finally:
            journal.close()
        return live, self.plan_and_run(observed)

    def test_the_plan_does_not_settle_a_failure_the_run_still_owes(self):
        (live_run, live_plan), (run, plan) = self.live_and_reopened(INCONCLUSIVE)
        for row_run, row_plan in ((live_run, live_plan), (run, plan)):
            self.assertEqual(row_run["state"], "running")
            self.assertTrue(row_run["reconciliation_required"])
            self.assertEqual(row_plan["decision"], "reconcile")
            self.assertFalse(row_plan["durable"])
            self.assertIsNone(row_plan["requires"])
            self.assertEqual(row_plan["attempt_id"], ATTEMPT_A)

    def test_authoritative_non_entry_names_the_record_the_plan_requires(self):
        _, (_, plan) = self.live_and_reopened(INCONCLUSIVE, observed=False)
        self.assertEqual(plan["decision"], "reconcile")
        self.assertEqual(plan["requires"], "determination")

    def test_a_failure_that_proved_entry_is_settled_by_both(self):
        (live_run, live_plan), (run, plan) = self.live_and_reopened(ENTERED)
        for row_run, row_plan in ((live_run, live_plan), (run, plan)):
            self.assertEqual((row_run["state"], row_run["reconciliation_required"]),
                             ("failed", False))
            self.assertEqual(row_plan["decision"], "settled")
            self.assertTrue(row_plan["durable"])


class ConsumptionValidationTests(JournalCase):
    """Finding 8.3: a mistyped member is a refusal, not a host error.

    The candidate looked the attempt id up in the owner map before validating it,
    so an array or an object reached a dictionary lookup and raised ``TypeError``
    out of the public API while the parent answered a typed ``FORBIDDEN``. A
    boundary that leaks a host error is a boundary that cannot answer a caller.
    """

    def test_a_consumption_names_its_attempt_with_an_id(self):
        journal = self.pinned()
        cases.authorize(journal)
        head, count = journal.head, len(journal.records)
        for value in ([], {}, ["att_01j9f4k2_a"], {"attempt_id": ATTEMPT_A}, 7, True):
            with self.subTest(value=value):
                with self.assertRaises(Refusal) as caught:
                    journal.append_consumption(APPROVAL_ID, "edit", 0, value)
                self.assertEqual(caught.exception.code, "FORBIDDEN")
                self.assertEqual(journal.head, head)
                self.assertEqual(len(journal.records), count)

    def test_a_typed_attempt_still_wins_its_claim(self):
        journal = self.pinned()
        cases.authorize(journal)
        cases.checkpoint_done(journal)
        self.assertTrue(cases.consume(journal, ATTEMPT_A)["appended"])
        self.assertEqual([claim["attempt_id"] for claim in journal.claims[
            step_key(RUN_ID, "edit", 0)]], [ATTEMPT_A])

    def test_a_claim_names_its_node_and_activation_by_type(self):
        # `derive_step_key` raises `CanonicalError` - a `ValueError` published
        # under no code - for these two members, so every public call that derives
        # a key types them first: the write that dispatches, the write that wins
        # the token, and the read an audit takes.
        journal = self.pinned()
        cases.authorize(journal)
        head, count = journal.head, len(journal.records)
        for name, values in (("node_id", ({}, [], 7, True, "", "a b")),
                             ("activation", ("0", True, -1, 1.5))):
            for value in values:
                node_id, activation = ((value, 0) if name == "node_id" else ("draft", value))
                with self.subTest(member=name, value=value):
                    for call in (lambda: journal.append_claim(node_id, activation, ATTEMPT_A),
                                 lambda: journal.append_consumption(
                                     APPROVAL_ID, node_id, activation, ATTEMPT_A),
                                 lambda: journal.claim_record(node_id, activation, ATTEMPT_A)):
                        with self.assertRaises(Refusal) as caught:
                            call()
                        self.assertEqual(caught.exception.code, "FORBIDDEN")
                    self.assertEqual(journal.head, head)
                    self.assertEqual(len(journal.records), count)


def before_the_rule(root):
    """Write the history the current one-dispatch rule no longer admits."""
    writer = load_mutant(
        "journal_any_owner", journal_module,
        "        owner = self._attempt_keys.get(attempt_id)", "        owner = None",
        guard="the one-dispatch owner rule that a pre-rule history bypasses")
    journal = writer.Journal.create(root, verifier=cases.SyntheticVerifier())
    try:
        journal.open_run(RUN_ID, cases.graph(), cases.inputs())
        journal.append_claim("draft", 0, ATTEMPT_A)
        journal.append_claim("draft", 1, ATTEMPT_A)
    finally:
        journal.close()


class AmbiguousOwnerTests(JournalCase):
    """Finding 8.4: two recorded claims cannot both answer as the dispatch.

    A history written before the one-dispatch rule may record one attempt id
    under two activations. The candidate kept the last key read, so replay order
    decided which of the two recorded claims was answered ``appended: false`` -
    a successful dispatch decision - and refused the other.
    """

    def test_both_recorded_claims_are_refused_as_a_dispatch_decision(self):
        before_the_rule(self.root)
        journal = self.reopen()
        head = journal.head
        for activation in (0, 1):
            with self.subTest(activation=activation):
                with self.assertRaises(Refusal) as caught:
                    journal.append_claim("draft", activation, ATTEMPT_A)
                self.assertEqual(caught.exception.code, "FORBIDDEN")
                self.assertIn("recorded under 2 effect keys", caught.exception.reason)
        self.assertEqual(journal.head, head)

    def test_the_recorded_claims_stay_readable_as_the_audit_they_are(self):
        before_the_rule(self.root)
        journal = self.reopen()
        for activation, key in ((0, DRAFT_KEY), (1, ACTIVATION_ONE)):
            with self.subTest(activation=activation):
                record = journal.claim_record("draft", activation, ATTEMPT_A)
                self.assertEqual(record["body"]["attempt_id"], ATTEMPT_A)
                self.assertEqual(record["body"]["step_key"], key)

    def test_one_recorded_claim_still_answers_as_the_record_it_is(self):
        journal = self.pinned()
        self.assertTrue(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])
        self.assertFalse(journal.append_claim("draft", 0, ATTEMPT_A)["appended"])

    def test_a_live_attempt_id_may_not_claim_a_second_key(self):
        journal = self.pinned()
        journal.append_claim("draft", 0, ATTEMPT_A)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 1, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("already the dispatch", caught.exception.reason)

    def test_a_third_key_is_the_same_ambiguity(self):
        # Neither recorded key is the dispatch, so a key neither of them names is
        # not "already the dispatch of" one of them either: the refusal may not
        # hand the caller an ownership the policy says cannot be established, and
        # it may not prescribe a dispatch this journal then refuses.
        before_the_rule(self.root)
        journal = self.reopen()
        head = journal.head
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("tests", 0, ATTEMPT_A)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("recorded under 2 effect keys", caught.exception.reason)
        self.assertNotIn("already the dispatch", caught.exception.reason)
        self.assertEqual(journal.head, head)


class PreDecisionRecordTests(JournalCase):
    """Pre-decision receipts expose retained proof and keep dispatch fenced.

    ``workflow_run_parent_r8_legacy.jsonl`` is the parent library's own bytes, so
    this class measures the reader against the record. One draft failure retained
    a guest-effect witness. Another retained an executor record a compatible
    decoder reads as ``entered``. The second decision becomes part of the fold
    once the verifier appends a qualification.
    """

    def replay(self, verifier):
        self.install(PARENT_LEGACY)
        journal = Journal.open(self.root, verifier=verifier)
        self.addCleanup(journal.close)
        return journal

    def test_the_witness_a_record_carries_still_proves_entry(self):
        # The record's own members, with no decoder installed and none needed.
        journal = self.replay(None)
        self.assertEqual(journal.snapshot().entry_verdicts[(DRAFT_KEY, ATTEMPT_A)], ENTERED)
        self.assertEqual(Reconciler(journal).plan(DRAFT_KEY)["decision"], "settled")

    def test_the_decoded_failure_is_settled_after_qualification(self):
        journal = self.replay(cases.SyntheticVerifier())
        planner = Reconciler(journal)
        self.assertEqual(planner.plan(ACTIVATION_ONE)["requires"], "entry_qualification")
        executor = journal.latest[ACTIVATION_ONE]["commit"]["receipt"]["evidence"][-1]
        self.assertTrue(planner.qualify_entry(ACTIVATION_ONE, executor["sha256"])["appended"])
        run = project(journal)
        self.assertEqual(run["state"], "failed")
        self.assertFalse(run["reconciliation_required"])
        self.assertFalse(journal.run_record()["reconciliation_required"])

    def test_that_answer_is_the_reader_s_where_no_record_states_it(self):
        # Nothing in a pre-decision frame records which decoder the writer had, so
        # a reader without one cannot recover that answer. Pinned so the next round
        # cannot quietly choose the weaker one instead: what a decoder-less reader
        # must never do is publish `failed` off bytes it did not decode.
        journal = self.replay(None)
        self.assertIsNone(journal.snapshot().entry_verdicts[(ACTIVATION_ONE, ATTEMPT_B)])
        run = project(journal)
        self.assertEqual(run["state"], "running")
        self.assertTrue(run["reconciliation_required"])
        self.assertEqual(Reconciler(journal).plan(ACTIVATION_ONE)["requires"], "entry_verifier")

    def test_the_effect_key_of_that_attempt_stays_fenced(self):
        journal = self.replay(cases.SyntheticVerifier())
        head = journal.head
        with self.assertRaises(Refusal) as caught:
            journal.append_determination(ACTIVATION_ONE, "draft", 1, ATTEMPT_B,
                                         cases.nonentry_evidence("draft", ATTEMPT_B,
                                                                 activation=1))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertIn("places it in the sender", caught.exception.reason)
        self.assertEqual(journal.head, head)
        with self.assertRaises(Refusal) as caught:
            journal.append_claim("draft", 1, "att_01j9f4k2_c")
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(journal.head, head)


class MutationControlTests(JournalCase):
    """Each round-eight guard is load-bearing: remove it and the case fails."""

    def test_the_durable_decision_is_load_bearing(self):
        forgetful = load_mutant(
            "journal_forgets_entry", journal_module,
            '                body["entry"] = derived',
            '                body["entry"] = None',
            guard="the entry decision the writer takes")
        for module, expected in ((journal_module, "failed"), (forgetful, "running")):
            with self.subTest(module=module.__name__):
                self.reset()
                journal = self.pinned(module=module)
                try:
                    self.failed_draft(journal, ENTERED)
                finally:
                    journal.close()
                reopened = self.reopen()
                try:
                    self.assertEqual(project(reopened)["state"], expected)
                finally:
                    reopened.close()

    def test_reading_the_decision_back_is_load_bearing(self):
        # The decision stored with the record is what a replay publishes. A reader
        # that answers None instead drops the failure the writer settled, which is
        # the defect this round is about.
        blind = load_mutant(
            "journal_ignores_entry", journal_module,
            "        return recorded\n",
            "        return None\n",
            guard="the decision a replayed commit publishes")
        for module, expected in ((journal_module, "failed"), (blind, "running")):
            with self.subTest(module=module.__name__):
                self.reset()
                self.record(ENTERED)
                journal = module.Journal.open(self.root)
                try:
                    self.assertEqual(project(journal)["state"], expected)
                finally:
                    journal.close()

    def test_the_pre_decision_decode_is_load_bearing(self):
        # A pre-decision frame can supply proof to the fence, even before the
        # qualification that makes the proof part of the durable fold.
        blind = load_mutant(
            "journal_ignores_pre_decision", journal_module,
            """        if "entry" not in body:
            try:
                return self._entry_verdict(receipt)""",
            """        if "entry" not in body:
            try:
                return None""",
            guard="the decode of a record written before the decision")
        for module, expected in ((journal_module, ENTERED), (blind, None)):
            with self.subTest(module=module.__name__):
                self.reset()
                self.install(PARENT_LEGACY)
                journal = module.Journal.open(self.root, verifier=cases.SyntheticVerifier())
                try:
                    journal.verifier = None
                    self.assertEqual(journal.entry_reading(ACTIVATION_ONE, ATTEMPT_B), expected)
                finally:
                    journal.close()

    def test_the_label_arm_is_load_bearing(self):
        # The two retained kinds are proof of entry with no decoder at all: an
        # effect witness and a qualified checkpoint receipt exist only because the
        # sender ran the attempt. Answer None instead and a record that decides
        # otherwise is no longer refused as the contradiction it is: the read
        # still opens, publishes an undecided attempt and reopens its key.
        blind = load_mutant(
            "journal_label_blind_entry", journal_module,
            "        return ENTERED if kinds & set(ENTRY_EVIDENCE) else None",
            "        return None",
            guard="the retained-witness arm of the label read")
        for module, opens in ((journal_module, False), (blind, True)):
            with self.subTest(module=module.__name__):
                self.reset()
                journal = self.pinned(module=module)
                try:
                    self.witness_draft(journal)
                finally:
                    journal.close()
                # The record's only proof of entry is the witness it retained; a
                # decision of `None` over those bytes is the forged shape.
                self.forge(lambda body: body.__setitem__("entry", None))
                if opens:
                    reopened = module.Journal.open(self.root)
                    try:
                        self.assertIsNone(
                            reopened.snapshot().entry_verdicts[(DRAFT_KEY, ATTEMPT_A)])
                    finally:
                        reopened.close()
                else:
                    with self.assertRaises(Refusal) as caught:
                        module.Journal.open(self.root)
                    self.assertIn("contrary entry decision", caught.exception.reason)

    def witness_draft(self, journal):
        """One failed draft whose only proof of entry is the witness it retained."""
        journal.append_claim("draft", 0, ATTEMPT_A)
        cases.register(journal, "draft")
        cases.run(journal, "draft", ATTEMPT_A)
        cases.finish(journal, "draft", attempt_id=ATTEMPT_A, status="failed",
                     evidence=[cases.effect_evidence(attempt_id=ATTEMPT_A)])

    def test_the_unreadable_decision_is_load_bearing(self):
        # A decision this journal cannot name is refused rather than published as
        # an open question. Without the check the forged record opens and its value
        # lands in the map every fold reads.
        blind = load_mutant(
            "journal_unreadable_decision", journal_module,
            """        if recorded is not None and recorded not in (ENTERED, NEVER_ENTERED):
            raise Refusal("FORBIDDEN",
                          "a commit record carries an entry decision this journal cannot read")""",
            """        if False:
            raise Refusal("FORBIDDEN",
                          "a commit record carries an entry decision this journal cannot read")""",
            guard="the entry decision a commit record must name")
        for module, opens in ((journal_module, False), (blind, True)):
            with self.subTest(module=module.__name__):
                self.reset()
                self.record(ENTERED)
                self.forge(lambda body: body.__setitem__("entry", "maybe"))
                if opens:
                    journal = module.Journal.open(self.root)
                    try:
                        self.assertEqual(
                            journal.snapshot().entry_verdicts[(DRAFT_KEY, ATTEMPT_A)],
                            "maybe")
                    finally:
                        journal.close()
                else:
                    with self.assertRaises(Refusal) as caught:
                        module.Journal.open(self.root)
                    self.assertIn("cannot read", caught.exception.reason)

    def test_the_commit_shape_is_load_bearing(self):
        # The member set is what makes the decision readable at all: without it a
        # body with an unknown member folds, and the record that carries the
        # authoritative answer is no longer the one this library defined.
        blind = load_mutant(
            "journal_commit_shape", journal_module,
            """            if set(body) not in ({"kind", "commit"}, {"kind", "commit", "entry"}):""",
            """            if False:""",
            guard="the member set a commit record may carry")
        for module, opens in ((journal_module, False), (blind, True)):
            with self.subTest(module=module.__name__):
                self.reset()
                self.record(ENTERED)
                self.forge(lambda body: body.__setitem__("note", "extra"))
                if opens:
                    journal = module.Journal.open(self.root)
                    journal.close()
                else:
                    with self.assertRaises(Refusal) as caught:
                        module.Journal.open(self.root)
                    self.assertIn("carries one Commit", caught.exception.reason)

    def test_the_decoder_side_determination_fence_is_load_bearing(self):
        # A writer with no decoder stores an open question; the same journal read
        # with one shows evidence that places the attempt in the sender. The key
        # stays fenced either way, or the repair a determination authorises
        # dispatches an effect the evidence says was already applied.
        blind = load_mutant(
            "journal_decision_only_fence", journal_module,
            '                return _stronger_entry(stored, self._entry_verdict(entry["commit"]["receipt"]))',
            '                return stored',
            guard="the decoded proof of entry that fences a determination")
        for module, admitted in ((journal_module, False), (blind, True)):
            with self.subTest(module=module.__name__):
                self.reset()
                journal = module.Journal.create(self.root)
                try:
                    journal.open_run(RUN_ID, cases.graph(), cases.inputs())
                    self.failed_draft(journal, ENTERED)
                finally:
                    journal.close()
                reopened = module.Journal.open(self.root, verifier=cases.SyntheticVerifier())
                try:
                    if admitted:
                        self.assertTrue(reopened.append_determination(
                            DRAFT_KEY, "draft", 0, ATTEMPT_A,
                            cases.nonentry_evidence("draft", ATTEMPT_A))["appended"])
                    else:
                        with self.assertRaises(Refusal) as caught:
                            reopened.append_determination(
                                DRAFT_KEY, "draft", 0, ATTEMPT_A,
                                cases.nonentry_evidence("draft", ATTEMPT_A))
                        self.assertIn("places it in the sender", caught.exception.reason)
                finally:
                    reopened.close()

    def test_last_one_wins_is_load_bearing(self):
        last_wins = load_mutant(
            "journal_last_owner", journal_module,
            '        self._attempt_keys.setdefault(body["attempt_id"], set()).add(body["step_key"])',
            '        self._attempt_keys[body["attempt_id"]] = {body["step_key"]}',
            guard="recording every effect key an attempt id is written under")
        for module, appended in ((journal_module, None), (last_wins, False)):
            with self.subTest(module=module.__name__):
                self.reset()
                before_the_rule(self.root)
                journal = module.Journal.open(self.root)
                try:
                    if appended is None:
                        with self.assertRaises(Refusal):
                            journal.append_claim("draft", 1, ATTEMPT_A)
                    else:
                        # The mutant answers the second recorded claim as its own
                        # dispatch decision: the failure the finding measured.
                        self.assertEqual(journal.append_claim("draft", 1, ATTEMPT_A)["appended"],
                                         appended)
                finally:
                    journal.close()

    def test_the_consumption_validation_is_load_bearing(self):
        untyped = load_mutant(
            "journal_untyped_consumption", journal_module,
            """            if not is_id(attempt_id):
                raise Refusal("FORBIDDEN", "a consumed token carries the claim it won")""",
            """            if False:
                raise Refusal("FORBIDDEN", "a consumed token carries the claim it won")""",
            guard="the attempt-id typing of a consumption")
        for module, expected in ((journal_module, Refusal), (untyped, TypeError)):
            with self.subTest(module=module.__name__):
                self.reset()
                journal = self.pinned(module=module)
                try:
                    cases.authorize(journal)
                    with self.assertRaises(expected):
                        journal.append_consumption(APPROVAL_ID, "edit", 0, [])
                finally:
                    journal.close()

    def test_the_blocker_is_load_bearing_for_admission(self):
        # The mutation the campaign measured as M04: with the blocker read out of
        # the fence, a reopened journal admits a second claim on a key whose effect
        # is already recorded. The blocker - not its applied-key branch - is what
        # stops the second dispatch.
        unfenced = load_mutant(
            "journal_unfenced_blocker", journal_module,
            """        if (step_key, latest["attempt_id"]) in self._determinations:
            return None
        return latest""",
            """        if (step_key, latest["attempt_id"]) in self._determinations:
            return None
        return None""",
            guard="the blocker that fences an applied effect key")
        for module, admitted in ((journal_module, False), (unfenced, True)):
            with self.subTest(module=module.__name__):
                self.reset()
                self.applied_draft(module)
                reopened = module.Journal.open(self.root)
                try:
                    if admitted:
                        self.assertTrue(reopened.append_claim("draft", 0, ATTEMPT_B)["appended"])
                    else:
                        # Only the admission is asserted here: which of the two
                        # fences answers is the branch control's question.
                        with self.assertRaises(Refusal) as caught:
                            reopened.append_claim("draft", 0, ATTEMPT_B)
                        self.assertEqual(caught.exception.code, "FORBIDDEN")
                finally:
                    reopened.close()

    def test_the_applied_branch_selects_the_reason(self):
        # With the blocker in place the applied-key branch decides the wording, not
        # the admission: the second claim is refused either way, and the caller is
        # told which of the two fences it met. The campaign's surviving mutant was
        # the blocker above, not this branch.
        wording = load_mutant(
            "journal_blind_applied", journal_module,
            """        if self._by_attempt.get((step_key, blocker["attempt_id"])) is not None:""",
            """        if False:""",
            guard="the applied-key branch of the fence")
        for module, reason in ((journal_module, "applied at most once"),
                               (wording, "unresolved attempt")):
            with self.subTest(module=module.__name__):
                self.reset()
                self.applied_draft(module)
                reopened = module.Journal.open(self.root)
                try:
                    with self.assertRaises(Refusal) as caught:
                        reopened.append_claim("draft", 0, ATTEMPT_B)
                    self.assertEqual(caught.exception.code, "FORBIDDEN")
                    self.assertIn(reason, caught.exception.reason)
                    self.assertTrue(reopened.records)
                finally:
                    reopened.close()

    def applied_draft(self, module):
        """One completed draft whose effect is recorded, written through ``module``."""
        journal = module.Journal.create(self.root, verifier=cases.SyntheticVerifier())
        try:
            journal.open_run(RUN_ID, cases.graph(), cases.inputs())
            journal.append_claim("draft", 0, ATTEMPT_A)
            cases.register(journal, "draft")
            cases.run(journal, "draft", ATTEMPT_A)
            cases.finish(journal, "draft", attempt_id=ATTEMPT_A, status="done",
                         control_edges=[{"from": "draft.done", "to": "tests.start"}],
                         answer={"type": "text", "value": "the note"})
        finally:
            journal.close()

    def reset(self):
        """Start a fresh run directory for one mutant of a paired control."""
        self.directory.cleanup()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "run"


if __name__ == "__main__":
    unittest.main()
