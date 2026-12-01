# SPDX-License-Identifier: AGPL-3.0-only
"""Offline tests for the custody-pinned release binding.

Each contrast starts from the same synthetic bundle that the oracle accepts and
changes exactly one field, so a refusal can only come from that field. Without
`verify_release` the oracle cannot even build a bundle; a verifier that skipped
any one check would accept the corresponding mutant and fail these tests.

Two runs are kept apart on purpose. The frozen revision 384252dbdb records its
own scoped run and its own test count, and carries no release test at all. This
later implementation records a combined run that the frozen checkout cannot
execute. The release binds the frozen run, so substituting the later one refuses.

The authority is the second subject. `verify_release_binding` compares a bundle
with whatever coordinate and policy it is given, and never releases anything.
`release_decision` reads the frozen coordinate and the frozen policy from the
module, so a self-consistent review, run and receipt for another tree refuses,
and so does a policy that would admit the later run or another reviewer seat.
"""

from contextlib import contextmanager
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest import mock

from jsonschema import Draft202012Validator

from contracts.loop9.release.verify_release import (
    ADJUDICATION_SCHEMA,
    BLOCKED_REASON,
    FROZEN_COORDINATE,
    FROZEN_RUN_COMMAND,
    FROZEN_RUN_TESTS,
    IMPLEMENTATION_RUN_COMMAND,
    RECEIPT_SCHEMA,
    RELEASE_POLICY,
    REVIEW_SCHEMA,
    release_decision,
    verify_external_receipt,
    verify_release_binding,
)
from contracts.loop9.verify import ContractError, raw_digest
from contracts.loop9.release import verify_release as subject
from contracts.pins import canonical_digest


TESTS = Path(__file__).resolve().parent
CONTRACTS = TESTS.parents[1]
REPO = CONTRACTS.parents[2]
# This unit's own receipt. The historical parent it preserves lives inside it.
RECEIPT = TESTS / "UNIT_RESULT.json"

# [MEASURED] digest of the frozen revision's recorded scoped command. It is a
# literal so the constant, the policy and the preserved receipt must all agree.
FROZEN_RUN_SHA256 = "c39e668d399b49280bc696beaa286e3ec0c35694baeaede10cb9a1139a1b63f6"
IMPLEMENTATION_RUN_SHA256 = raw_digest(IMPLEMENTATION_RUN_COMMAND.encode("utf-8"))

AUTHOR = {"id": "rea-contracts-owner", "family": "anthropic-claude", "revision": "sol-6.2-xhigh"}
REVIEWER = {"id": "glm-high-seat", "family": "glm-high", "revision": "glm-high-4.6-pinned"}
ADJUDICATION = {"id": "astra", "family": "astra-adjudication", "revision": "astra-1125",
                "disposition": "release"}
ADJUDICATION_RECORD = {"schema": ADJUDICATION_SCHEMA,
                       "sha256": canonical_digest(ADJUDICATION), "producer": "astra"}
# A policy record is not an adjudication, however well formed it looks.
POLICY = {"schema": "fixture.release-policy/v1", "sha256": "c" * 64, "producer": "fixture-policy"}
PACK = "d" * 64
# The reopen coordinate is a relative path beneath the custody root, so the
# receipt is read from custody and never from the caller.
RECEIPT_COORDINATE = "reviews/release/384252dbdb/external_receipt.json"
# The verifier under repair, read with git so the control survives later work.
PRE_FIX_REVISION = "2942c8c381"
# The verifier that released from caller bytes, which this unit replaces.
BYTES_AUTHORITY_REVISION = "a1b75eecad"
PRE_FIX_MODULE = "components/video-rea/contracts/loop9/release/verify_release.py"
RECEIPT_GIT_PATH = "components/video-rea/contracts/loop9/release/UNIT_RESULT.json"
# Relative to the night evidence root, so no host path enters a tracked file.
REVIEW_PATH = "rev/L9_FIXED_RELEASE_AUTHORITY_B33-fix/REVIEW.json"
FROZEN_READS = ("PINS.json", "loop9/PINS.json", "loop9/loop9_review.schema.json")


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nested = json.loads((CONTRACTS / "loop9" / "PINS.json").read_text(encoding="utf-8"))
        cls.root = json.loads((CONTRACTS / "PINS.json").read_text(encoding="utf-8"))
        cls.review_schema = json.loads(
            (CONTRACTS / "loop9" / "loop9_review.schema.json").read_text(encoding="utf-8"))
        cls.receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))

    # -- fixture documents -------------------------------------------------

    def review(self, coordinate=None):
        coordinate = dict(coordinate if coordinate is not None else FROZEN_COORDINATE)
        return {
            "schema": REVIEW_SCHEMA,
            "run_id": "release-fixture",
            "generation": 0,
            "contract_manifest_sha256": coordinate["nested_manifest_sha256"],
            "schema_sha256": self.nested["files"]["loop9_review.schema.json"],
            "origin": "fixture",
            "promotion": False,
            "assignment_id": "release-fixture",
            "candidate_sha256": canonical_digest(coordinate),
            "pack_sha256": PACK,
            "attempt": 1,
            "author": dict(AUTHOR),
            "reviewer": dict(REVIEWER),
            "eligibility": dict(POLICY),
            "verdict": "accept",
            "reopened_evidence": [{
                "artifact": {"schema": "rea.loop9.contract_pins/v1",
                             "sha256": coordinate["nested_manifest_sha256"],
                             "producer": "rea-contracts-owner"},
                "coordinate": "contracts/loop9/PINS.json",
            }],
            "blocking_findings": [],
            "nonblocking_findings": [],
            "prior_review": None,
        }

    def frozen_run(self, coordinate=None):
        """The result the frozen checkout produced: its own suite, its own count."""
        coordinate = dict(coordinate if coordinate is not None else FROZEN_COORDINATE)
        return {"command_sha256": FROZEN_RUN_SHA256, "rc": 0, "passed": FROZEN_RUN_TESTS,
                "failed": 0, "candidate_sha256": canonical_digest(coordinate)}

    def document(self, coordinate=None, run=None, scope="combined_manifest",
                 verdict="release", review=None, judgement=None):
        coordinate = dict(coordinate if coordinate is not None else FROZEN_COORDINATE)
        return {
            "schema": "rea.loop9.release_review/v1",
            "assignment_id": "release-fixture",
            "coordinate": coordinate,
            "scoped_run": run if run is not None else self.frozen_run(coordinate),
            "release_scope": scope,
            "manifest_release_verdict": verdict,
            "review": review if review is not None else self.review(coordinate),
            "adjudication": dict(judgement if judgement is not None else ADJUDICATION),
        }

    @staticmethod
    def encode(document):
        return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    def receipt_document(self, *, review_sha256, coordinate=RECEIPT_COORDINATE, adjudication=None,
                         released=None):
        released = dict(released if released is not None else FROZEN_COORDINATE)
        return {
            "schema": RECEIPT_SCHEMA,
            "coordinate": coordinate,
            "review_sha256": review_sha256,
            "candidate_sha256": canonical_digest(released),
            "released_manifest_sha256": released["nested_manifest_sha256"],
            "adjudication": dict(adjudication if adjudication is not None else ADJUDICATION_RECORD),
        }

    def staged_root(self, mutate=None):
        """A disposable copy of the frozen contracts tree, optionally damaged once."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / "loop9").mkdir()
        shutil.copyfile(CONTRACTS / "PINS.json", root / "PINS.json")
        shutil.copyfile(CONTRACTS / "loop9" / "PINS.json", root / "loop9" / "PINS.json")
        shutil.copyfile(CONTRACTS / "loop9" / "loop9_review.schema.json",
                        root / "loop9" / "loop9_review.schema.json")
        if mutate is not None:
            mutate(root)
        return root

    # -- assertion helpers -------------------------------------------------

    def verify(self, data, *, pin=None, root=CONTRACTS):
        return verify_release_binding(
            data, custody_sha256=pin if pin is not None else raw_digest(data),
            coordinate=FROZEN_COORDINATE, manifest_root=root)

    def custody(self, receipt=None, *, coordinate=RECEIPT_COORDINATE):
        """A disposable custody root holding one receipt, or holding nothing.

        The bytes are staged where the coordinate says custody put them, so the
        decision can only reach them by reading that file.
        """
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        if receipt is not None:
            target = root / coordinate
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(receipt)
        return root

    @contextmanager
    def custody_opens(self):
        """Track custody opens separately from Path-based frozen input reads."""
        opened = []
        descriptor_open = os.open
        path_open = Path.open
        frozen = {CONTRACTS / name for name in FROZEN_READS}

        def watch_descriptor(path, flags, *args, **kwargs):
            opened.append((path, bool(flags & os.O_DIRECTORY)))
            return descriptor_open(path, flags, *args, **kwargs)

        def watch_path(path, *args, **kwargs):
            if path not in frozen:
                opened.append((path, False))
            return path_open(path, *args, **kwargs)
        with (mock.patch.object(os, "open", watch_descriptor),
              mock.patch.object(Path, "open", watch_path),
              self.watch_receipt_open(opened)):
            yield opened

    def decide(self, data, *, pin=None, root=CONTRACTS, receipt=None, reopened=RECEIPT_COORDINATE,
               custody=None, receipt_pin=None, claim=None):
        """Decide as an operator would: no coordinate and no policy are supplied.

        The receipt is staged in custody under its relative coordinate and the
        pin is supplied separately from the bytes, which is how custody hands
        both over. `claim` offers caller bytes instead: they are never evidence,
        so they cannot release without the file and are refused when they differ
        from it. Whether the decision holds the frozen authority is exactly what
        is under test, so passing it here would hide a regression in the entry
        point's own default path.
        """
        claimed = receipt is not None or custody is not None or claim is not None
        if custody is None and receipt is not None:
            custody = self.custody(receipt)
        if receipt is None:
            receipt_pin = None
        elif receipt_pin is None:
            receipt_pin = raw_digest(receipt)
        return release_decision(
            data, custody_sha256=pin if pin is not None else raw_digest(data),
            manifest_root=root,
            custody_root=custody,
            external_receipt_bytes=claim,
            external_receipt_sha256=receipt_pin,
            external_receipt_coordinate=reopened if claimed else None)

    def assert_refusal(self, code, detail, call, *args, **kwargs):
        """Require the whole refusal text, so one field cannot stand in for another."""
        with self.assertRaises(ContractError) as error:
            call(*args, **kwargs)
        self.assertEqual(str(error.exception), f"{code}: {detail}")

    def assert_accepts_then_refuses(self, mutate, code, detail):
        baseline = self.encode(self.document())
        self.assertEqual(self.verify(baseline)["coordinate"], FROZEN_COORDINATE)
        document = self.document()
        mutate(document)
        self.assert_refusal(code, detail, self.verify, self.encode(document))

    # -- positive oracles --------------------------------------------------

    def test_frozen_coordinate_and_both_run_commands_are_measured(self):
        nested_bytes = (CONTRACTS / "loop9" / "PINS.json").read_bytes()
        root_bytes = (CONTRACTS / "PINS.json").read_bytes()
        self.assertEqual(raw_digest(nested_bytes), FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(raw_digest(root_bytes), FROZEN_COORDINATE["root_manifest_sha256"])

        # The policy binds the frozen run, and the frozen run is the one that
        # revision's own receipt records, byte for byte.
        self.assertEqual(raw_digest(FROZEN_RUN_COMMAND.encode("utf-8")), FROZEN_RUN_SHA256)
        self.assertEqual(RELEASE_POLICY["command_sha256"], FROZEN_RUN_SHA256)
        self.assertEqual(self.receipt["prior_receipt"]["tests_cmd"], FROZEN_RUN_COMMAND)
        self.assertEqual(FROZEN_RUN_TESTS, 18)
        self.assertEqual(RELEASE_POLICY["test_count"], FROZEN_RUN_TESTS)
        measured = self.receipt["prior_receipt"]["oracles"]["scoped_unit_tests"]
        self.assertEqual(int(measured.split(" ", 1)[0]), FROZEN_RUN_TESTS)

        # The combined run of this later implementation is not that run, and it
        # is never what the release binds.
        self.assertEqual(self.receipt["tests_cmd"], IMPLEMENTATION_RUN_COMMAND)
        self.assertNotEqual(IMPLEMENTATION_RUN_COMMAND, FROZEN_RUN_COMMAND)
        self.assertNotEqual(IMPLEMENTATION_RUN_SHA256, FROZEN_RUN_SHA256)
        self.assertNotEqual(RELEASE_POLICY["command_sha256"], IMPLEMENTATION_RUN_SHA256)
        self.assertNotIn("release/test_release.py", FROZEN_RUN_COMMAND)

    def test_matching_bundle_verifies_and_reopens_both_manifests(self):
        data = self.encode(self.document())
        bundle = self.verify(data)
        self.assertEqual(bundle["coordinate"], FROZEN_COORDINATE)
        self.assertEqual(bundle["release_scope"], "combined_manifest")
        self.assertEqual(bundle["manifest_release_verdict"], "release")

    def test_synthetic_review_is_valid_under_the_pinned_contract(self):
        validator = Draft202012Validator(self.review_schema)
        self.assertTrue(validator.is_valid(self.review()))
        # The same fixture with the author reviewing itself is still schema-valid,
        # which is why identity is a verifier check and not a schema keyword.
        self_reviewed = self.review()
        self_reviewed["reviewer"] = dict(AUTHOR)
        self.assertTrue(validator.is_valid(self_reviewed))

    # -- the embedded review -----------------------------------------------

    def test_review_must_satisfy_the_pinned_schema(self):
        validator = Draft202012Validator(self.review_schema)
        self.assertTrue(validator.is_valid(self.document()["review"]))

        # The pinned schema admits no unknown member, so a review cannot carry a
        # receipt claim of its own: the coordinate only ever comes from a reopen.
        claimed = self.document()
        claimed["review"]["external_receipt"] = {"coordinate": RECEIPT_COORDINATE,
                                                 "sha256": "0" * 64}
        self.assertFalse(validator.is_valid(claimed["review"]))
        self.assert_refusal("release_review_schema", "(root)", self.verify,
                            self.encode(claimed))

        # A missing required member refuses at the same place, and a wrong value
        # type names the field the schema refused.
        missing = self.document()
        del missing["review"]["pack_sha256"]
        self.assertFalse(validator.is_valid(missing["review"]))
        self.assert_refusal("release_review_schema", "(root)", self.verify, self.encode(missing))

        wrong = self.document()
        wrong["review"]["attempt"] = 0
        self.assertFalse(validator.is_valid(wrong["review"]))
        self.assert_refusal("release_review_schema", "attempt", self.verify, self.encode(wrong))

    def test_review_schema_is_the_pinned_one(self):
        data = self.encode(self.document())

        def relax_required(root):
            path = root / "loop9" / "loop9_review.schema.json"
            document = json.loads(path.read_text(encoding="utf-8"))
            document["required"] = ["schema"]
            path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")

        def drop_schema(root):
            (root / "loop9" / "loop9_review.schema.json").unlink()

        for label, mutate in (("relaxed", relax_required), ("missing", drop_schema)):
            with self.subTest(label=label):
                self.assert_refusal("release_review_schema", "loop9_review.schema.json",
                                    self.verify, data, root=self.staged_root(mutate))

    def test_review_is_bound_to_the_released_candidate_and_assignment(self):
        validator = Draft202012Validator(self.review_schema)
        cases = (
            ("candidate", "candidate_sha256", "0" * 64),
            ("contract manifest", "contract_manifest_sha256", "0" * 64),
            ("schema digest", "schema_sha256", "0" * 64),
            ("assignment", "assignment_id", "other-assignment"),
        )
        for label, field, value in cases:
            with self.subTest(label=label):
                document = self.document()
                document["review"][field] = value
                # The mutant stays schema-valid, so the refusal cannot come from
                # the schema, a digest or a pin.
                self.assertTrue(validator.is_valid(document["review"]))
                self.assert_refusal("release_review_binding", field, self.verify,
                                    self.encode(document))

        accepted = self.verify(self.encode(self.document()))["review"]
        self.assertEqual(accepted["candidate_sha256"], canonical_digest(FROZEN_COORDINATE))
        self.assertEqual(accepted["contract_manifest_sha256"],
                         FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(accepted["assignment_id"], "release-fixture")

    # -- the mandated single-field contrasts -------------------------------

    def test_matching_bundle_then_single_field_mutations_refuse(self):
        cases = (
            ("tree", lambda doc: doc["coordinate"].__setitem__("tree", "0" * 40),
             "release_candidate_tree", "tree"),
            ("nested digest",
             lambda doc: doc["coordinate"].__setitem__("nested_manifest_sha256", "0" * 64),
             "release_candidate_nested", "nested_manifest_sha256"),
            ("root digest",
             lambda doc: doc["coordinate"].__setitem__("root_manifest_sha256", "0" * 64),
             "release_candidate_root", "root_manifest_sha256"),
            ("revision",
             lambda doc: doc["coordinate"].__setitem__("revision", "0" * 40),
             "release_candidate_revision", "revision"),
            ("manifest release verdict",
             lambda doc: doc.__setitem__("manifest_release_verdict", "withhold"),
             "release_manifest_verdict", "withhold"),
            ("reviewer is the author in id",
             lambda doc: doc["review"]["reviewer"].__setitem__("id", AUTHOR["id"]),
             "reviewer_not_independent", "release-fixture"),
            ("reviewer shares the author family",
             lambda doc: doc["review"]["reviewer"].__setitem__("family", AUTHOR["family"]),
             "reviewer_not_independent", "release-fixture"),
        )
        for label, mutate, code, detail in cases:
            with self.subTest(label=label):
                self.assert_accepts_then_refuses(mutate, code, detail)

        # The custody pin is supplied apart from the bytes, so mutating it is a
        # mutation of the supplied review rather than of the document.
        data = self.encode(self.document())
        self.assert_refusal("release_review_custody_sha256", "0" * 64, self.verify, data,
                            pin="0" * 64)

    def test_b31_fix_only_accept_refuses_for_release(self):
        """The synthetic counterpart of the genuine-evidence control below.

        Every binding matches the frozen coordinate; only the scope is the fix.
        """
        document = self.document(scope="fix_only")
        self.assert_refusal("release_scope", "fix_only", self.verify, self.encode(document))
        # The same document scoped to the combined manifest is accepted, so the
        # refusal above is caused by the scope and by nothing else.
        document["release_scope"] = "combined_manifest"
        self.assertEqual(self.verify(self.encode(document))["release_scope"],
                         "combined_manifest")

    def test_genuine_b31_evidence_cannot_authorize_release(self):
        """The custody-pinned fix-round acceptance of this revision cannot release."""
        binding = self.receipt["prior_receipt_binding"]
        parent = self.receipt["prior_receipt"]
        self.assertEqual(parent["unit"], "L9_ACCEPT_REVIEW_IDENTITY_B31")
        data = self.encode(parent)
        # The pin is the historical receipt's own digest, so these are the bytes
        # custody holds for revision 384252dbdb and not a document of our making.
        self.assertEqual(hashlib.sha256(data).hexdigest(), binding["sha256"])
        self.assertEqual(len(data), binding["bytes"])
        self.assertEqual(parent["release"]["state"], "BLOCKED")
        self.assertIsNone(parent["release"]["released_sha256"])

        self.assert_refusal("release_review_shape", "bundle", release_decision, data,
                            custody_sha256=binding["sha256"], manifest_root=CONTRACTS)
        # With a foreign pin the same bytes never reach the shape check.
        self.assert_refusal("release_review_custody_sha256", "0" * 64, release_decision, data,
                            custody_sha256="0" * 64, manifest_root=CONTRACTS)

    def test_live_scope_refuses(self):
        for scope in ("live", "live_release", ""):
            with self.subTest(scope=scope):
                self.assert_refusal("release_scope", scope, self.verify,
                                    self.encode(self.document(scope=scope)))

    # -- the scoped run ----------------------------------------------------

    def test_scoped_run_must_be_the_frozen_run(self):
        cases = (
            ("red run", {"rc": 1}, "release_scoped_run_result", "rc=1"),
            ("failed leg", {"failed": 2}, "release_scoped_run_result", "failed=2"),
            ("empty coverage", {"passed": 0}, "release_scoped_run_result", "passed=0"),
            ("other command", {"command_sha256": "0" * 64},
             "release_scoped_run_command", "command_sha256"),
            ("other candidate", {"candidate_sha256": "0" * 64},
             "release_scoped_run_candidate", "candidate_sha256"),
        )
        for label, patch, code, detail in cases:
            with self.subTest(label=label):
                run = self.frozen_run()
                run.update(patch)
                self.assert_refusal(code, detail, self.verify,
                                    self.encode(self.document(run=run)))

    def test_later_run_cannot_stand_for_the_frozen_run(self):
        # The combined run of this implementation is a different command.
        later = self.frozen_run()
        later["command_sha256"] = IMPLEMENTATION_RUN_SHA256
        self.assert_refusal("release_scoped_run_command", "command_sha256", self.verify,
                            self.encode(self.document(run=later)))
        # And the frozen command with a longer later count is refused too, so the
        # measured count is part of the frozen result rather than decoration.
        longer = self.frozen_run()
        longer["passed"] = FROZEN_RUN_TESTS + 26
        self.assert_refusal("release_scoped_run_result", f"passed={FROZEN_RUN_TESTS + 26}",
                            self.verify, self.encode(self.document(run=longer)))

    def test_scoped_run_counters_must_be_integers(self):
        cases = (
            ("rc boolean", {"rc": False}, "rc=bool"),
            ("passed boolean", {"passed": True}, "passed=bool"),
            ("failed boolean", {"failed": False}, "failed=bool"),
            ("passed text", {"passed": "18"}, "passed=str"),
            ("failed float", {"failed": 0.0}, "failed=float"),
        )
        for label, patch, detail in cases:
            with self.subTest(label=label):
                run = self.frozen_run()
                run.update(patch)
                self.assert_refusal("release_scoped_run_type", detail, self.verify,
                                    self.encode(self.document(run=run)))
        # The reviewer's document: every numeric check satisfied by booleans.
        boolean_run = {"command_sha256": FROZEN_RUN_SHA256, "rc": False, "failed": False,
                       "passed": True, "candidate_sha256": canonical_digest(FROZEN_COORDINATE)}
        self.assert_refusal("release_scoped_run_type", "rc=bool", self.verify,
                            self.encode(self.document(run=boolean_run)))

    # -- seat, adjudication, reopened evidence, pinned revisions -----------

    def test_reviewer_seat_and_adjudication_are_bound(self):
        def seat(document):
            # A third family: distinct from the author, so independence holds and
            # only the release seat is wrong.
            document["review"]["reviewer"]["family"] = "google-gemini"

        cases = (
            ("reviewer family", seat, "release_reviewer_seat", "google-gemini"),
            ("adjudicator identity",
             lambda doc: doc["adjudication"].__setitem__("id", "glm-high-seat"),
             "release_adjudication", "id=glm-high-seat"),
            ("adjudication disposition",
             lambda doc: doc["adjudication"].__setitem__("disposition", "withhold"),
             "release_adjudication", "disposition=withhold"),
        )
        for label, mutate, code, detail in cases:
            with self.subTest(label=label):
                self.assert_accepts_then_refuses(mutate, code, detail)

        # Astra adjudicating a review Astra supplied is not adjudication.
        document = self.document()
        document["review"]["reviewer"]["id"] = "astra"
        document["review"]["reviewer"]["family"] = "glm-high"
        self.assert_refusal("release_adjudication", "id=astra", self.verify,
                            self.encode(document))

    def test_reopened_evidence_must_carry_the_nested_manifest(self):
        def other_digest(document):
            document["review"]["reopened_evidence"][0]["artifact"]["sha256"] = "0" * 64

        def other_coordinate(document):
            document["review"]["reopened_evidence"][0]["coordinate"] = "contracts/PINS.json"

        def other_artifact(document):
            document["review"]["reopened_evidence"][0]["artifact"]["schema"] = "rea.contract_pins/v1"

        cases = (
            ("other digest", other_digest, "release_reopened_evidence", "contracts/loop9/PINS.json"),
            ("other coordinate", other_coordinate, "release_reopened_evidence",
             "contracts/loop9/PINS.json"),
            ("other artifact", other_artifact, "release_reopened_evidence",
             "contracts/loop9/PINS.json"),
        )
        for label, mutate, code, detail in cases:
            with self.subTest(label=label):
                self.assert_accepts_then_refuses(mutate, code, detail)

        # An empty list never reaches the verifier: the pinned contract requires
        # at least one reopened artifact, so the schema names the field itself.
        empty = self.document()
        empty["review"]["reopened_evidence"] = []
        self.assert_refusal("release_review_schema", "reopened_evidence", self.verify,
                            self.encode(empty))

    def test_unpinned_revision_refuses(self):
        for alias in ("dynamic", "latest"):
            with self.subTest(alias=alias):
                document = self.document()
                document["review"]["reviewer"]["revision"] = alias
                self.assert_refusal("unpinned_revision", alias, self.verify,
                                    self.encode(document))

    # -- the frozen manifests ---------------------------------------------

    def test_manifest_readback_is_required_for_release(self):
        data = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(data)))

        # Neither manifest, and not their readback, is optional for a release.
        self.assert_refusal("release_manifest_reopen", "AUSENTE", release_decision, data,
                            custody_sha256=raw_digest(data), manifest_root=None,
                            external_receipt_bytes=receipt,
                            external_receipt_sha256=raw_digest(receipt),
                            external_receipt_coordinate=RECEIPT_COORDINATE)
        self.assert_refusal("release_manifest_reopen", "AUSENTE", self.verify, data, root=None)

        # The same bytes copied elsewhere still verify, so the controls below
        # damage exactly one manifest in an otherwise identical tree.
        self.assertEqual(self.verify(data, root=self.staged_root())["coordinate"],
                         FROZEN_COORDINATE)

        def drop_nested(root):
            (root / "loop9" / "PINS.json").unlink()

        def alter_nested(root):
            (root / "loop9" / "PINS.json").write_bytes(
                b'{"schema": "rea.loop9.contract_pins/v1", "files": {}}\n')

        def alter_root(root):
            (root / "PINS.json").write_bytes(
                b'{"schema": "rea.contract_pins/v1", "files": {}}\n')

        cases = (("nested missing", drop_nested, "loop9/PINS.json"),
                 ("nested altered", alter_nested, "loop9/PINS.json"),
                 ("root altered", alter_root, "PINS.json"))
        for label, mutate, relative in cases:
            with self.subTest(label=label):
                self.assert_refusal("release_manifest_reopen", relative, self.verify, data,
                                    root=self.staged_root(mutate))

        # A release cannot be stated over a tree whose manifests do not reopen.
        self.assert_refusal("release_manifest_reopen", "PINS.json", release_decision, data,
                            custody_sha256=raw_digest(data),
                            manifest_root=self.staged_root(alter_root),
                            external_receipt_bytes=receipt,
                            external_receipt_sha256=raw_digest(receipt),
                            external_receipt_coordinate=RECEIPT_COORDINATE)

    # -- the external receipt ---------------------------------------------

    def test_release_stays_blocked_without_an_external_receipt(self):
        data = self.encode(self.document())
        frozen_reads = []
        original = Path.read_bytes

        def watch(path):
            frozen_reads.append(path.relative_to(CONTRACTS).as_posix())
            return original(path)

        with self.custody_opens() as opened, mock.patch.object(Path, "read_bytes", watch):
            record = self.decide(data)
        self.assertEqual(opened, [])
        self.assertEqual(tuple(frozen_reads), FROZEN_READS)
        self.assertEqual(record["state"], "BLOCKED")
        self.assertIsNone(record["released_sha256"])
        self.assertIsNone(record["external_receipt"])
        self.assertEqual(record["reason"], BLOCKED_REASON)
        self.assertIn("AUSENTE", record["reason"])
        self.assertEqual(record["review_sha256"], raw_digest(data))
        self.assertEqual(record["candidate_sha256"], canonical_digest(FROZEN_COORDINATE))

    def test_reopened_external_receipt_releases_and_its_mutations_refuse(self):
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))
        record = self.decide(review, receipt=receipt)
        self.assertEqual(record["state"], "RELEASED")
        self.assertEqual(record["released_sha256"], FROZEN_COORDINATE["nested_manifest_sha256"])
        # The recorded coordinate is the one the reopen operation supplied.
        self.assertEqual(record["external_receipt"],
                         {"coordinate": RECEIPT_COORDINATE, "sha256": raw_digest(receipt)})
        self.assertNotEqual(record["reason"], BLOCKED_REASON)

        # An absent pin leaves the bytes unreopened, so nothing is recorded.
        self.assert_refusal("release_external_receipt_sha256", "AUSENTE",
                            verify_external_receipt, receipt, sha256=None,
                            coordinate=RECEIPT_COORDINATE, review_sha256=review_sha256,
                            adjudication=ADJUDICATION)
        self.assert_refusal("release_external_receipt_sha256", "0" * 64,
                            verify_external_receipt, receipt, sha256="0" * 64,
                            coordinate=RECEIPT_COORDINATE, review_sha256=review_sha256,
                            adjudication=ADJUDICATION)

        mutations = (
            ("other review", {"review_sha256": "0" * 64},
             "release_external_receipt_review", "review_sha256"),
            ("other candidate", {"candidate_sha256": "0" * 64},
             "release_external_receipt_candidate", "candidate_sha256"),
            ("other manifest", {"released_manifest_sha256": "0" * 64},
             "release_external_receipt_manifest", "released_manifest_sha256"),
        )
        for label, patch, code, detail in mutations:
            with self.subTest(label=label):
                mutated = self.receipt_document(review_sha256=review_sha256)
                mutated.update(patch)
                body = self.encode(mutated)
                self.assert_refusal(code, detail, verify_external_receipt, body,
                                    sha256=raw_digest(body), coordinate=RECEIPT_COORDINATE,
                                    review_sha256=review_sha256, adjudication=ADJUDICATION)

    def test_external_receipt_adjudication_must_be_the_verified_judgement(self):
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        accepted = self.encode(self.receipt_document(review_sha256=review_sha256))
        self.assertEqual(verify_external_receipt(accepted, sha256=raw_digest(accepted),
                                                 coordinate=RECEIPT_COORDINATE,
                                                 review_sha256=review_sha256,
                                                 adjudication=ADJUDICATION)["adjudication"],
                         ADJUDICATION_RECORD)

        cases = (
            ("policy record", dict(POLICY), "schema=fixture.release-policy/v1"),
            ("foreign producer", {"schema": ADJUDICATION_SCHEMA,
                                  "sha256": canonical_digest(ADJUDICATION),
                                  "producer": "fixture-policy"}, "producer=fixture-policy"),
            ("other digest", {"schema": ADJUDICATION_SCHEMA, "sha256": "0" * 64,
                              "producer": "astra"}, "sha256"),
        )
        for label, adjudication, detail in cases:
            with self.subTest(label=label):
                data = self.encode(self.receipt_document(review_sha256=review_sha256,
                                                         adjudication=adjudication))
                self.assert_refusal("release_external_receipt_adjudication", detail,
                                    verify_external_receipt, data, sha256=raw_digest(data),
                                    coordinate=RECEIPT_COORDINATE,
                                    review_sha256=review_sha256, adjudication=ADJUDICATION)

    def test_receipt_coordinate_comes_from_the_custody_read(self):
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))

        # An absent coordinate names no file, so the coordinate is what refuses
        # and no read is attempted for it.
        self.assert_refusal("release_custody_coordinate", "AUSENTE", self.decide,
                            review, receipt=receipt, reopened=None)
        # A payload recorded elsewhere cannot be the file reopened here, even
        # with a correct pin: the coordinate follows the read, not the payload.
        away = "reviews/release/other/external_receipt.json"
        self.assert_refusal("release_external_receipt_coordinate", RECEIPT_COORDINATE,
                            self.decide, review, receipt=receipt,
                            custody=self.custody(receipt, coordinate=away), reopened=away)
        stayed = self.encode(self.receipt_document(review_sha256=review_sha256))
        self.assert_refusal("release_external_receipt_coordinate", RECEIPT_COORDINATE,
                            verify_external_receipt, stayed, sha256=raw_digest(stayed),
                            coordinate=away, review_sha256=review_sha256,
                            adjudication=ADJUDICATION)

    # -- the custody reader ------------------------------------------------

    def test_custodied_receipt_releases_from_a_regular_file(self):
        """One regular file beneath the root releases, and it releases as a fixture."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        record = self.decide(review, receipt=receipt)
        self.assertEqual(record["state"], "RELEASED")
        self.assertEqual(record["released_sha256"], FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(record["candidate_sha256"], canonical_digest(FROZEN_COORDINATE))
        self.assertEqual(record["release_scope"], "combined_manifest")
        self.assertEqual(record["external_receipt"],
                         {"coordinate": RECEIPT_COORDINATE, "sha256": raw_digest(receipt)})
        self.assertNotEqual(record["reason"], BLOCKED_REASON)
        # An offline file is fixture evidence: it releases, and promotes nothing.
        self.assertEqual(record["origin"], "fixture")
        self.assertIs(record["promotion"], False)

        # A link that stays inside the root still names one regular file beneath
        # it, so it is read; only the link that leaves the root is refused. The
        # payload records the coordinate custody reopened, which is the link.
        inner = self.custody(None)
        (inner / "real").mkdir()
        (inner / "link.json").symlink_to(inner / "real" / "receipt.json")
        linked_bytes = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                         coordinate="link.json"))
        (inner / "real" / "receipt.json").write_bytes(linked_bytes)
        for kind in ("absolute", "relative chain"):
            with self.subTest(link=kind):
                if kind == "relative chain":
                    (inner / "sub").mkdir()
                    (inner / "sub" / "link.json").symlink_to("../real/receipt.json")
                    (inner / "link.json").unlink()
                    (inner / "link.json").symlink_to("sub/link.json")
                linked = self.decide(review, receipt=linked_bytes, custody=inner,
                                     reopened="link.json")
                self.assertEqual(linked["state"], "RELEASED")
                self.assertEqual(linked["external_receipt"]["coordinate"], "link.json")

    def test_removed_file_stays_blocked_despite_identical_caller_bytes(self):
        """Removing the file removes the evidence, however identical the claim is."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        arguments = dict(receipt=receipt, custody=root, claim=receipt)
        self.assertEqual(self.decide(review, **arguments)["state"], "RELEASED")

        (root / RECEIPT_COORDINATE).unlink()
        blocked = self.decide(review, **arguments)
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertIsNone(blocked["released_sha256"])
        self.assertIsNone(blocked["external_receipt"])
        self.assertEqual(blocked["reason"], BLOCKED_REASON)
        self.assertEqual(blocked["origin"], "fixture")
        self.assertIs(blocked["promotion"], False)

        # The verifier this unit replaces released on exactly those bytes with no
        # file anywhere, so the BLOCKED above is the custody read and not a
        # stricter payload check.
        before = self.module_at(BYTES_AUTHORITY_REVISION)
        released = before.release_decision(
            review, custody_sha256=raw_digest(review), manifest_root=CONTRACTS,
            external_receipt_bytes=receipt, external_receipt_sha256=raw_digest(receipt),
            external_receipt_coordinate=RECEIPT_COORDINATE)
        self.assertEqual(released["state"], "RELEASED")
        self.assertEqual(released["released_sha256"], FROZEN_COORDINATE["nested_manifest_sha256"])

    def test_receipt_read_uses_the_validated_descriptor_after_replacement(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        path = root / RECEIPT_COORDINATE
        replacement = path.with_name("replacement.json")
        replacement.write_bytes(receipt + b"\n")
        original_file = path.stat()
        original_fstat = os.fstat
        replaced = []

        def replace_after_stat(fd):
            info = original_fstat(fd)
            if (info.st_dev, info.st_ino) == (original_file.st_dev, original_file.st_ino):
                replacement.replace(path)
                replaced.append(fd)
            return info

        with mock.patch.object(os, "fstat", replace_after_stat):
            record = self.decide(review, receipt=receipt, custody=root, claim=receipt)
        self.assertEqual(len(replaced), 1)
        self.assertEqual(record["state"], "RELEASED")
        self.assertEqual(record["external_receipt"]["sha256"], raw_digest(receipt))
        self.assert_refusal("release_external_receipt_sha256", raw_digest(receipt),
                            self.decide, review, receipt=receipt, custody=root)

    def test_receipt_disappearing_at_open_stays_blocked(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        path = root / RECEIPT_COORDINATE
        original_open = subject._open_custody_receipt
        removed = []

        def unlink_at_open(root_fd, relative):
            if relative == RECEIPT_COORDINATE:
                path.unlink()
                removed.append(relative)
            return original_open(root_fd, relative)

        with mock.patch.object(subject, "_open_custody_receipt", unlink_at_open):
            record = self.decide(review, receipt=receipt, custody=root, claim=receipt)
        self.assertEqual(removed, [RECEIPT_COORDINATE])
        self.assertEqual(record["state"], "BLOCKED")
        self.assertIsNone(record["released_sha256"])
        self.assertIsNone(record["external_receipt"])
        self.assertEqual(record["reason"], BLOCKED_REASON)

    def test_missing_custody_root_is_refused_by_name(self):
        """A root that is not there is a broken arrangement, not a missing receipt."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        cases = (
            ("no root at all", None, "AUSENTE"),
            ("empty root", "", "AUSENTE"),
            ("blank root", "   ", "AUSENTE"),
            ("a path that is not there", TESTS / "absent-custody", "not_a_directory"),
            ("a regular file", TESTS / "verify_release.py", "not_a_directory"),
        )
        for label, root, detail in cases:
            with self.subTest(label=label):
                self.assert_refusal("release_custody_root", detail, release_decision, review,
                                    custody_sha256=raw_digest(review), manifest_root=CONTRACTS,
                                    custody_root=root,
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_bytes=receipt)
        with self.subTest(label="false coordinate precedes absent root"):
            self.assert_refusal("release_custody_coordinate", "type=bool",
                                release_decision, review, custody_sha256=raw_digest(review),
                                manifest_root=CONTRACTS, external_receipt_coordinate=False,
                                external_receipt_sha256=raw_digest(receipt))

    def test_nonregular_custodied_coordinate_is_refused(self):
        """A coordinate that names a directory is refused before it is read."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(None)
        (root / "directory.json").mkdir()
        (root / "real").mkdir()
        (root / "real" / "entry.json").write_bytes(receipt)
        (root / "dirlink.json").symlink_to(root / "real")
        for coordinate in ("directory.json", "dirlink.json"):
            with self.subTest(coordinate=coordinate):
                self.assert_refusal("release_custody_nonregular", coordinate,
                                    release_decision, review,
                                    custody_sha256=raw_digest(review), manifest_root=CONTRACTS,
                                    custody_root=root,
                                    external_receipt_coordinate=coordinate,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_bytes=receipt)

        # The same root holds a regular file, and that one releases, so the
        # refusal above is the coordinate and not the root.
        target = root / RECEIPT_COORDINATE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(receipt)
        self.assertEqual(self.decide(review, receipt=receipt, custody=root)["state"], "RELEASED")

    def test_custody_coordinate_shape_is_refused_before_any_read(self):
        """Refused coordinates cause no receipt-file open."""
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        root = self.custody(None)
        outside = self.custody(None)
        (outside / "sub").mkdir()
        linked_receipts = {}
        for coordinate in ("link.json", "sub/outside.json"):
            data = self.encode(self.receipt_document(review_sha256=review_sha256,
                                                     coordinate=coordinate))
            (outside / coordinate).write_bytes(data)
            linked_receipts[coordinate] = data
        (root / "link.json").symlink_to(outside / "link.json")
        (root / "sub").symlink_to(outside / "sub")
        pin = raw_digest(linked_receipts["link.json"])
        cases = self.relative_escape_cases(root, outside, linked_receipts, review_sha256) + (
            ("boolean", False, "type=bool", pin),
            ("number", 18, "type=int", pin),
            ("missing", None, "AUSENTE", pin),
            ("blank", "   ", "AUSENTE", pin),
            ("NUL", "a\x00b.json", "nul", pin),
            ("absolute", str(outside / "link.json"), "absolute", pin),
            ("absolute beneath the root", str(root / RECEIPT_COORDINATE), "absolute", pin),
            ("traversal", "../outside.json", "traversal", pin),
            ("traversal inside", "reviews/../../outside.json", "traversal", pin),
            ("the root itself", ".", "beneath", pin),
            ("escaping symlink", "link.json", "escaping", pin),
            ("escaping symlink directory", "sub/outside.json", "escaping",
             raw_digest(linked_receipts["sub/outside.json"])),
        )
        with self.custody_opens() as opened:
            fixture = outside / "link.json"
            self.assertEqual(fixture.read_bytes(), linked_receipts["link.json"])
            self.assertEqual(opened, [(fixture, False)])
            for coordinate, data in linked_receipts.items():
                with self.subTest(authorized_coordinate=coordinate):
                    opened.clear()
                    record = self.decide(review, receipt=data, custody=outside, reopened=coordinate)
                    self.assertEqual(record["state"], "RELEASED")
                    self.assertEqual([path for path, is_dir in opened if not is_dir],
                                     [Path(coordinate).name])
            for label, coordinate, detail, receipt_pin in cases:
                with self.subTest(label=label):
                    opened.clear()
                    self.assert_refusal("release_custody_coordinate", detail, release_decision,
                                        review, custody_sha256=review_sha256,
                                        manifest_root=CONTRACTS, custody_root=root,
                                        external_receipt_coordinate=coordinate,
                                        external_receipt_sha256=receipt_pin)
                    expected = [(root.resolve(), True)] if detail == "escaping" else []
                    self.assertEqual(opened, expected)

    def test_changed_bytes_refuse_under_the_independent_pin(self):
        """Changed file bytes refuse under the pin, and a caller copy is no evidence."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        self.assertEqual(self.decide(review, receipt=receipt)["state"], "RELEASED")

        mutated = json.loads(receipt)
        mutated["released_manifest_sha256"] = "0" * 64
        changed = self.encode(mutated)
        root = self.custody(receipt)
        (root / RECEIPT_COORDINATE).write_bytes(changed)

        # Changed bytes with the pin of the bytes that were recorded.
        self.assert_refusal("release_external_receipt_sha256", raw_digest(receipt),
                            self.decide, review, receipt=receipt, custody=root)
        # A missing pin refuses before any custody open, even with a file present.
        with self.custody_opens() as opened:
            for pin in (None, ""):
                with self.subTest(absent_pin=pin):
                    self.assert_refusal("release_external_receipt_sha256", "AUSENTE",
                                        release_decision, review, custody_sha256=raw_digest(review),
                                        manifest_root=CONTRACTS, custody_root=root,
                                        external_receipt_coordinate=RECEIPT_COORDINATE,
                                        external_receipt_sha256=pin)
                    self.assertEqual(opened, [])
        # A caller copy that is not the file custody holds is refused as a claim.
        self.assert_refusal("release_external_receipt_sha256", "caller bytes",
                            self.decide, review, receipt=receipt, claim=changed)

        # With the recorded bytes restored under their own pin the same call
        # releases, so the refusals came from the changed bytes alone.
        (root / RECEIPT_COORDINATE).write_bytes(receipt)
        self.assertEqual(self.decide(review, receipt=receipt, custody=root)["state"], "RELEASED")

    def test_repinned_foreign_adjudication_is_refused(self):
        """Repinning substituted bytes does not launder a foreign adjudication."""
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))
        self.assertEqual(self.decide(review, receipt=receipt)["state"], "RELEASED")

        cases = (
            ("policy record", dict(POLICY), "schema=fixture.release-policy/v1"),
            ("foreign producer", {"schema": ADJUDICATION_SCHEMA,
                                  "sha256": canonical_digest(ADJUDICATION),
                                  "producer": "fixture-policy"}, "producer=fixture-policy"),
            ("other digest", {"schema": ADJUDICATION_SCHEMA, "sha256": "0" * 64,
                              "producer": "astra"}, "sha256"),
        )
        for label, record, detail in cases:
            with self.subTest(label=label):
                data = self.encode(self.receipt_document(review_sha256=review_sha256,
                                                         adjudication=record))
                # The pin agrees with the substituted bytes, so only the record
                # itself can refuse them.
                self.assert_refusal("release_external_receipt_adjudication", detail,
                                    self.decide, review, receipt=data)

    def test_frozen_authority_survives_the_custody_reader(self):
        """A custodied file cannot widen the authority, the candidate or the record."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        self.assertEqual(dict(subject.FROZEN_AUTHORITY["coordinate"]), FROZEN_COORDINATE)
        self.assertEqual(dict(subject.FROZEN_AUTHORITY["policy"]), RELEASE_POLICY)
        for field, value in (("coordinate", self.authority(tree="2" * 40)),
                             ("policy", dict(RELEASE_POLICY, adjudicator_id="carbon-api"))):
            with self.subTest(field=field):
                self.assert_refusal("release_authority_override", field, release_decision,
                                    review, custody_sha256=raw_digest(review),
                                    manifest_root=CONTRACTS, custody_root=root,
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    external_receipt_sha256=raw_digest(receipt),
                                    **{field: value})

        # The receipt still has to name the frozen candidate, however well the
        # rest of it is formed and however correctly it is pinned.
        other = self.authority(nested_manifest_sha256="4" * 64)
        repinned = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                     released=other))
        self.assert_refusal("release_external_receipt_candidate", "candidate_sha256",
                            self.decide, review, receipt=repinned)

        # The recorded decision stays the same four fields, BLOCKED, with nulls.
        recorded = self.receipt["release"]
        self.assertEqual(list(recorded), ["state", "released_sha256", "external_receipt", "reason"])
        self.assertEqual(recorded["state"], "BLOCKED")
        self.assertIsNone(recorded["released_sha256"])
        self.assertIsNone(recorded["external_receipt"])
        self.assertEqual(recorded["reason"], BLOCKED_REASON)

    # -- the frozen release authority -------------------------------------

    def authority(self, **fields):
        """The frozen coordinate with the named fields replaced, and nothing else."""
        coordinate = dict(FROZEN_COORDINATE)
        coordinate.update(fields)
        return coordinate

    def self_consistent(self, coordinate):
        """A review, run and receipt that all agree with one coordinate.

        Both manifests stay exactly as they are on disk: only the coordinate the
        caller names differs, which is the substitution this unit refuses.
        """
        review = self.encode(self.document(coordinate=coordinate))
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                    released=coordinate))
        self.assertEqual(json.loads(receipt)["candidate_sha256"], canonical_digest(coordinate))
        return review, receipt

    def self_consistent_policy(self, policy):
        """A review, run and receipt that all agree with one policy.

        The frozen coordinate, both manifest bytes and the candidate stay as they
        are: the only thing that differs is the policy offered to the decision,
        so a release under it is the policy substitution and not a stale bundle.
        """
        coordinate = dict(FROZEN_COORDINATE)
        judgement = dict(ADJUDICATION, id=policy["adjudicator_id"])
        review = self.review(coordinate)
        review["reviewer"] = dict(REVIEWER, family=policy["reviewer_family"])
        run = {"command_sha256": policy["command_sha256"], "rc": 0,
               "passed": policy["test_count"], "failed": 0,
               "candidate_sha256": canonical_digest(coordinate)}
        data = self.encode(self.document(coordinate, run=run, review=review,
                                         judgement=judgement))
        # The receipt records this judgement, not the frozen one: otherwise the
        # bundle would refuse for a receipt mismatch instead of for the policy.
        record = {"schema": ADJUDICATION_SCHEMA, "sha256": canonical_digest(judgement),
                  "producer": judgement["id"]}
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(data),
                                                    adjudication=record))
        return data, receipt

    def pre_fix_module(self):
        """The verifier before this fix, read from git at the revision under repair."""
        return self.module_at(PRE_FIX_REVISION)

    def module_at(self, revision):
        """The verifier as committed at a revision, read with git."""
        try:
            source = subprocess.run(
                ["git", "show", f"{revision}:{PRE_FIX_MODULE}"],
                cwd=REPO, check=True, capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest(f"git or {revision} is unavailable")
        module = types.ModuleType(f"release_{revision}")
        module.__dict__["__file__"] = PRE_FIX_MODULE
        exec(compile(source, PRE_FIX_MODULE, "exec"), module.__dict__)
        return module

    def test_public_decision_holds_the_frozen_authority(self):
        """The matching fixture releases, and the entry point carries no authority."""
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))

        blocked = self.decide(review)
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertIsNone(blocked["released_sha256"])

        released = self.decide(review, receipt=receipt)
        self.assertEqual(released["state"], "RELEASED")
        self.assertEqual(released["released_sha256"], FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(released["candidate_sha256"], canonical_digest(FROZEN_COORDINATE))

        # The two halves of the binding: the entry point supplies no authority,
        # and the authority it reads cannot be edited.
        parameters = inspect.signature(release_decision).parameters
        for name in ("coordinate", "policy"):
            self.assertIn(name, parameters)
            self.assertIsNone(parameters[name].default)
        with self.assertRaises(TypeError):
            subject.FROZEN_AUTHORITY["coordinate"]["tree"] = "0" * 40
        self.assertEqual(dict(subject.FROZEN_AUTHORITY["coordinate"]), FROZEN_COORDINATE)
        self.assertEqual(dict(subject.FROZEN_AUTHORITY["policy"]), RELEASE_POLICY)

        # Restating the frozen authority is a no-op, not a grant of another one.
        restated = release_decision(review, custody_sha256=review_sha256,
                                    manifest_root=CONTRACTS,
                                    custody_root=self.custody(receipt),
                                    external_receipt_bytes=receipt,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    coordinate=dict(FROZEN_COORDINATE),
                                    policy=dict(RELEASE_POLICY))
        self.assertEqual(restated, released)

        # The fixture helper has to reach the entry point with both keywords
        # defaulted. Its own signature never carried them — the regression this
        # closes is in the call it makes — so record the arguments it actually
        # passes, and refuse a coordinate or a policy there.
        recorded = {}
        # The namespace `decide` resolves the name in, so the recorder sees the
        # call whichever way this module was imported.
        namespace = self.decide.__func__.__globals__
        original = namespace["release_decision"]

        def recorder(bundle_bytes, **keywords):
            recorded.clear()
            recorded.update(keywords)
            return original(bundle_bytes, **keywords)

        namespace["release_decision"] = recorder
        try:
            self.assertEqual(self.decide(review, receipt=receipt)["state"], "RELEASED")
        finally:
            namespace["release_decision"] = original
        self.assertEqual(recorded["external_receipt_coordinate"], RECEIPT_COORDINATE)
        self.assertNotIn("coordinate", recorded)
        self.assertNotIn("policy", recorded)

    def test_another_tree_cannot_be_released_by_the_public_decision(self):
        """A self-consistent review, run and receipt for another tree cannot release.

        Both manifests are byte-identical to their pins throughout: only the tree
        the caller names differs.
        """
        other = self.authority(tree="1" * 40)
        self.assertEqual(raw_digest((CONTRACTS / "loop9" / "PINS.json").read_bytes()),
                         FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(raw_digest((CONTRACTS / "PINS.json").read_bytes()),
                         FROZEN_COORDINATE["root_manifest_sha256"])
        review, receipt = self.self_consistent(other)
        self.assertEqual(json.loads(review)["coordinate"], other)

        # The comparison helper does agree with that coordinate. It has to, or
        # the control below would be refusing for some other reason.
        helper = verify_release_binding(review, custody_sha256=raw_digest(review),
                                        coordinate=other, manifest_root=CONTRACTS)
        self.assertEqual(helper["coordinate"], other)
        self.assertEqual(helper["scoped_run"]["candidate_sha256"], canonical_digest(other))

        # The decision refuses it, whether the caller stays silent or names it.
        # The silent case is the entry point's default path: `decide` binds no
        # coordinate, so the frozen one has to come from the module itself.
        self.assert_refusal("release_candidate_tree", "tree", self.decide, review,
                            receipt=receipt)
        # The same helper, over the same byte-identical manifests, releases the
        # matching fixture, so the refusal above is the tree and nothing else.
        matched = self.encode(self.document())
        matched_receipt = self.encode(self.receipt_document(review_sha256=raw_digest(matched)))
        self.assertEqual(self.decide(matched, receipt=matched_receipt)["state"], "RELEASED")
        self.assert_refusal("release_authority_override", "coordinate", release_decision,
                            review, custody_sha256=raw_digest(review), manifest_root=CONTRACTS,
                            external_receipt_bytes=receipt,
                            external_receipt_sha256=raw_digest(receipt),
                            external_receipt_coordinate=RECEIPT_COORDINATE,
                            coordinate=other)

    def test_each_frozen_coordinate_field_refuses_substitution(self):
        """Revision, tree and both manifest pins are bound, each by its own name."""
        cases = (
            ("revision", "0" * 40, "release_candidate_revision"),
            ("tree", "1" * 40, "release_candidate_tree"),
            ("nested_manifest_sha256", "2" * 64, "release_candidate_nested"),
            ("root_manifest_sha256", "3" * 64, "release_candidate_root"),
        )
        for field, value, code in cases:
            with self.subTest(field=field):
                other = self.authority(**{field: value})
                review, receipt = self.self_consistent(other)
                self.assert_refusal(code, field, self.decide, review, receipt=receipt)
                # The override attempt carries the whole bundle, receipt
                # included, so this call is one the pre-fix entry point would
                # have released for revision and tree rather than merely
                # blocked. Nothing is left out that could explain the refusal.
                self.assert_refusal("release_authority_override", "coordinate",
                                    release_decision, review,
                                    custody_sha256=raw_digest(review),
                                    manifest_root=CONTRACTS,
                                    external_receipt_bytes=receipt,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    coordinate=other)

    def test_former_policy_cannot_be_substituted_for_the_frozen_one(self):
        """A policy that would admit other evidence is refused by name."""
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))
        former = (
            ("later run command", {"command_sha256": IMPLEMENTATION_RUN_SHA256}),
            ("later test count", {"test_count": FROZEN_RUN_TESTS + 26}),
            ("another reviewer seat", {"reviewer_family": "google-gemini"}),
            ("another adjudicator", {"adjudicator_id": "carbon-api"}),
        )
        for label, patch in former:
            with self.subTest(label=label):
                policy = dict(RELEASE_POLICY)
                policy.update(patch)
                self.assert_refusal("release_authority_override", "policy", release_decision,
                                    review, custody_sha256=review_sha256,
                                    manifest_root=CONTRACTS,
                                    external_receipt_bytes=receipt,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    policy=policy)

        # The seat is the sharpest case: under a substituted policy the helper
        # admits a Gemini review, and the decision must refuse it both ways.
        seat = dict(RELEASE_POLICY)
        seat["reviewer_family"] = "google-gemini"
        document = self.document()
        document["review"]["reviewer"]["family"] = "google-gemini"
        data = self.encode(document)
        self.assertEqual(verify_release_binding(
            data, custody_sha256=raw_digest(data), coordinate=FROZEN_COORDINATE,
            policy=seat, manifest_root=CONTRACTS)["review"]["reviewer"]["family"],
            "google-gemini")
        self.assert_refusal("release_reviewer_seat", "google-gemini", self.decide, data)
        self.assert_refusal("release_authority_override", "policy", release_decision, data,
                            custody_sha256=raw_digest(data), manifest_root=CONTRACTS,
                            policy=seat)

    def test_edited_module_authority_is_refused_as_drift(self):
        """Editing the constants is not installing another authority."""
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        policy, coordinate = dict(subject.RELEASE_POLICY), dict(subject.FROZEN_COORDINATE)

        def restore(name, original):
            def undo():
                getattr(subject, name).clear()
                getattr(subject, name).update(original)
            self.addCleanup(undo)
            return undo

        undo_policy = restore("RELEASE_POLICY", policy)
        subject.RELEASE_POLICY["test_count"] = FROZEN_RUN_TESTS + 26
        self.assert_refusal("release_authority_drift", "policy", self.decide, review,
                            receipt=receipt)
        undo_policy()

        # A type-only edit is still an edit: `18.0` compares equal to the frozen
        # `18`, so value equality alone would call this a restatement.
        undo_type = restore("RELEASE_POLICY", policy)
        subject.RELEASE_POLICY["test_count"] = float(FROZEN_RUN_TESTS)
        self.assertEqual(subject.RELEASE_POLICY["test_count"], FROZEN_RUN_TESTS)
        self.assert_refusal("release_authority_drift", "policy", self.decide, review,
                            receipt=receipt)
        undo_type()

        undo_coordinate = restore("FROZEN_COORDINATE", coordinate)
        subject.FROZEN_COORDINATE["tree"] = "1" * 40
        self.assert_refusal("release_authority_drift", "coordinate", self.decide, review,
                            receipt=receipt)
        undo_coordinate()

        # With both constants restored the matching fixture releases again, so the
        # refusals above came from the drift and from nothing else.
        self.assertEqual(self.decide(review, receipt=receipt)["state"], "RELEASED")

    def test_pre_fix_entry_point_released_the_substituted_tree(self):
        """The control for this unit: at 2942c8c381 these inputs returned RELEASED."""
        module = self.pre_fix_module()
        other = self.authority(tree="1" * 40)
        review, receipt = self.self_consistent(other)
        pre_fix = module.release_decision(review, custody_sha256=raw_digest(review),
                                          manifest_root=CONTRACTS,
                                          external_receipt_bytes=receipt,
                                          external_receipt_sha256=raw_digest(receipt),
                                          external_receipt_coordinate=RECEIPT_COORDINATE,
                                          coordinate=other)
        self.assertEqual(pre_fix["state"], "RELEASED")
        self.assertEqual(pre_fix["released_sha256"], FROZEN_COORDINATE["nested_manifest_sha256"])
        self.assertEqual(pre_fix["candidate_sha256"], canonical_digest(other))
        self.assertNotEqual(pre_fix["candidate_sha256"], canonical_digest(FROZEN_COORDINATE))

        # The entry point that can release today refuses the same inputs.
        self.assert_refusal("release_authority_override", "coordinate", release_decision,
                            review, custody_sha256=raw_digest(review), manifest_root=CONTRACTS,
                            external_receipt_bytes=receipt,
                            external_receipt_sha256=raw_digest(receipt),
                            external_receipt_coordinate=RECEIPT_COORDINATE,
                            coordinate=other)

    def test_pre_fix_entry_point_released_under_each_former_policy(self):
        """The policy control: the same policy-matching bundle released at 2942c8c381.

        Each input here agrees with the policy it is offered, so the pre-fix entry
        point has nothing left to refuse and returns RELEASED. The same bytes, the
        same receipt and the same policy then reach this entry point, which refuses
        the policy itself rather than a symptom further down the bundle.
        """
        former = (
            ("later run command", {"command_sha256": IMPLEMENTATION_RUN_SHA256}),
            ("later test count", {"test_count": FROZEN_RUN_TESTS + 26}),
            ("another reviewer seat", {"reviewer_family": "google-gemini"}),
            ("another adjudicator", {"adjudicator_id": "carbon-api"}),
        )
        module = self.pre_fix_module()
        for label, patch in former:
            with self.subTest(label=label):
                policy = dict(RELEASE_POLICY)
                policy.update(patch)
                data, receipt = self.self_consistent_policy(policy)

                # The comparison agrees with the policy, so nothing downstream of
                # the authority is what refuses below.
                self.assertEqual(
                    verify_release_binding(data, custody_sha256=raw_digest(data),
                                           coordinate=FROZEN_COORDINATE, policy=policy,
                                           manifest_root=CONTRACTS)["coordinate"],
                    FROZEN_COORDINATE)

                pre_fix = module.release_decision(
                    data, custody_sha256=raw_digest(data), manifest_root=CONTRACTS,
                    external_receipt_bytes=receipt,
                    external_receipt_sha256=raw_digest(receipt),
                    external_receipt_coordinate=RECEIPT_COORDINATE, policy=policy)
                self.assertEqual(pre_fix["state"], "RELEASED")
                self.assertEqual(pre_fix["released_sha256"],
                                 FROZEN_COORDINATE["nested_manifest_sha256"])

                self.assert_refusal("release_authority_override", "policy",
                                    release_decision, data,
                                    custody_sha256=raw_digest(data),
                                    manifest_root=CONTRACTS,
                                    external_receipt_bytes=receipt,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    policy=policy)

    def test_restated_policy_must_restate_the_types(self):
        """A restatement has to agree in type, not only in value.

        `18.0 == 18` and `True == 1` in Python, so value equality alone would read
        a type-only edit as a restatement and widen the policy the decision then
        verifies the evidence against.
        """
        review = self.encode(self.document())
        review_sha256 = raw_digest(review)
        receipt = self.encode(self.receipt_document(review_sha256=review_sha256))

        def restated(**patch):
            policy = dict(RELEASE_POLICY)
            policy.update(patch)
            return release_decision(review, custody_sha256=review_sha256,
                                    manifest_root=CONTRACTS,
                                    custody_root=self.custody(receipt),
                                    external_receipt_bytes=receipt,
                                    external_receipt_sha256=raw_digest(receipt),
                                    external_receipt_coordinate=RECEIPT_COORDINATE,
                                    policy=policy)

        # The unpatched copy restates the frozen policy exactly and releases.
        self.assertEqual(restated()["state"], "RELEASED")

        cases = (
            ("integral float count", {"test_count": float(FROZEN_RUN_TESTS)}),
            ("boolean count", {"test_count": True}),
            ("count as text", {"test_count": str(FROZEN_RUN_TESTS)}),
            ("list for the tuple",
             {"mutable_revisions": list(RELEASE_POLICY["mutable_revisions"])}),
            ("command as bytes", {"command_sha256": FROZEN_RUN_SHA256.encode("utf-8")}),
        )
        for label, patch in cases:
            with self.subTest(label=label):
                self.assert_refusal("release_authority_override", "policy", restated, **patch)

    def test_appended_parent_receipt_is_preserved_byte_for_byte(self):
        """The complete B32 receipt travels with this one, unchanged."""
        binding = self.receipt["parent_receipt_binding"]
        parent = self.receipt["parent_receipt"]
        self.assertEqual(binding["source"],
                         "2942c8c381:components/video-rea/contracts/loop9/release/UNIT_RESULT.json")
        encoded = self.encode(parent)
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), binding["sha256"])
        self.assertEqual(len(encoded), binding["bytes"])
        self.assertEqual(parent["unit"], "L9_CONTRACT_RELEASE_BINDING_B32")
        # The parent carries its own history, its BLOCKED release and the fix it
        # recorded, so appending this unit's evidence lost none of it.
        self.assertEqual(parent["prior_receipt"]["unit"], "L9_ACCEPT_REVIEW_IDENTITY_B31")
        self.assertEqual(parent["release"]["state"], "BLOCKED")
        self.assertIsNone(parent["release"]["released_sha256"])
        try:
            frozen = subprocess.run(["git", "show", binding["source"]], cwd=REPO, check=True,
                                    capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git or the parent revision is unavailable")
        self.assertEqual(frozen, encoded)

    # -- controls on the verifier itself ----------------------------------

    def test_refusal_names_the_mutated_field(self):
        """A name-blind verifier reports one coordinate for every refusal and fails."""
        document = self.document()
        document["coordinate"]["tree"] = "0" * 40
        data = self.encode(document)

        def name_blind(*args, **kwargs):
            try:
                self.verify(*args, **kwargs)
            except ContractError as error:
                raise ContractError(error.code, "revision") from error

        with self.assertRaises(AssertionError):
            self.assert_refusal("release_candidate_tree", "tree", name_blind, data)

    def test_historical_parent_receipt_is_preserved_byte_for_byte(self):
        binding = self.receipt["prior_receipt_binding"]
        parent = self.receipt["prior_receipt"]
        self.assertEqual(binding["source"],
                         "384252dbdb:components/video-rea/contracts/loop9/UNIT_RESULT.json")
        self.assertEqual(binding["sha256"],
                         "33b52ad439d9a4a1314d00193c4ad7b8aae53048cf2468518a9ec8e6dc27efca")
        self.assertEqual(parent["unit"], "L9_ACCEPT_REVIEW_IDENTITY_B31")
        encoded = self.encode(parent)
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), binding["sha256"])
        self.assertEqual(len(encoded), binding["bytes"])
        self.assertEqual(parent["release"]["state"], "BLOCKED")
        self.assertIsNone(parent["release"]["released_sha256"])
        # The B30 chain travels with the parent, so the history stays reopens-able.
        self.assertEqual(parent["prior_receipt"]["unit"], "L9_ACCEPT_PARENT_TYPES_B31")

        # The preserved copy is the frozen revision's own byte image, not a
        # re-encoding of it.
        try:
            frozen = subprocess.run(
                ["git", "show", f"384252dbdb:{binding['source'].split(':', 1)[1]}"],
                cwd=REPO, check=True, capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git or the frozen revision is unavailable")
        self.assertEqual(hashlib.sha256(frozen).hexdigest(), binding["sha256"])

    def test_b33_fix_receipt_is_embedded_and_reopens_byte_for_byte(self):
        """The complete receipt the review read travels with this one, unchanged."""
        binding = self.receipt["b33_fix_receipt_binding"]
        embedded = self.receipt["b33_fix_receipt"]
        self.assertEqual(binding["source"], f"{BYTES_AUTHORITY_REVISION}:{RECEIPT_GIT_PATH}")
        encoded = self.encode(embedded)
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), binding["sha256"])
        self.assertEqual(len(encoded), binding["bytes"])
        self.assertEqual(embedded["unit"], "L9_FIXED_RELEASE_AUTHORITY_B33")
        self.assertNotEqual(embedded["unit"], self.receipt["unit"])
        # It carries its own history, so the chain stays reopens-able from here.
        self.assertEqual(embedded["parent_receipt"]["unit"], "L9_CONTRACT_RELEASE_BINDING_B32")
        self.assertEqual(embedded["prior_receipt"]["unit"], "L9_ACCEPT_REVIEW_IDENTITY_B31")
        try:
            frozen = subprocess.run(["git", "show", binding["source"]], cwd=REPO, check=True,
                                    capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git or the reviewed revision is unavailable")
        self.assertEqual(frozen, encoded)

    def test_preserved_top_level_fields_are_byte_exact(self):
        """Everything the brief freezes is the reviewed receipt's own value."""
        embedded = self.receipt["b33_fix_receipt"]
        for name in ("tests_cmd", "files", "prior_receipt", "prior_receipt_binding",
                     "parent_receipt", "parent_receipt_binding", "release"):
            self.assertEqual(self.receipt[name], embedded[name], name)
        self.assertEqual(self.receipt["tests_cmd"], IMPLEMENTATION_RUN_COMMAND)
        # Re-encoding is how the preserved copies are measured elsewhere, so an
        # equal value here is a byte-identical block in the written receipt.
        self.assertEqual(self.encode(self.receipt["release"]), self.encode(embedded["release"]))

    def test_review_items_are_inherited_and_left_unresolved(self):
        """The two blocking items of the reviewed receipt are carried, not closed."""
        inherited = self.receipt["inherited_unresolved"]
        ids = [entry["id"] for entry in inherited]
        self.assertEqual(ids, ["PRE_FIX_GEMINI_OUTCOME_OMITTED", "FLOAT_RUN_CONTROL_MISATTRIBUTED",
                               "BASELINE_PROVENANCE_OVERSTATED"])
        self.assertEqual([entry["severity"] for entry in inherited],
                         ["blocking", "blocking", "nonblocking"])
        for entry in inherited:
            self.assertEqual(entry["status"], "inherited_unresolved")
            self.assertEqual(entry["source_review"], REVIEW_PATH)
            self.assertEqual(entry["reviewed_receipt"],
                             f"{BYTES_AUTHORITY_REVISION}:{RECEIPT_GIT_PATH}")
            self.assertNotIn("closed", entry)
            self.assertTrue(entry["detail"].strip())
        # The prose says the same thing, so no reader can take a closure from it.
        notes = " ".join(self.receipt["notes"])
        for identifier in ("PRE_FIX_GEMINI_OUTCOME_OMITTED", "FLOAT_RUN_CONTROL_MISATTRIBUTED"):
            self.assertIn(identifier, notes)
        self.assertIn("inherited and unresolved", notes)

    def test_recorded_release_state_follows_the_absent_receipt(self):
        release = self.receipt["release"]
        self.assertEqual(release["state"], "BLOCKED")
        self.assertIsNone(release["released_sha256"])
        self.assertIsNone(release["external_receipt"])
        self.assertEqual(release["reason"], BLOCKED_REASON)
        self.assert_refusal("LIVE_RELEASE_PARKED", "external receipt AUSENTE — no inventar",
                            verify_external_receipt, None, sha256=None,
                            coordinate=RECEIPT_COORDINATE, review_sha256="a" * 64,
                            adjudication=ADJUDICATION)

    def watch_receipt_open(self, opened):
        """Observe the readable receipt open separately from metadata lookup."""
        receipt_open = subject._open_custody_receipt

        def watch(root_fd, path):
            opened.append((Path(path).name, False))
            return receipt_open(root_fd, path)

        return mock.patch.object(subject, "_open_custody_receipt", watch)

    def relative_escape_cases(self, root, outside, linked_receipts, review_sha256):
        """Stage valid file/dir fixtures for both unauthorized and authorized roots."""
        (outside / "relative-sub").mkdir()
        (root / "relative-link.json").symlink_to(
            os.path.relpath(outside / "relative-link.json", root))
        (root / "relative-sub").symlink_to(os.path.relpath(outside / "relative-sub", root))
        rows = []
        for label, coordinate in (("escaping relative symlink", "relative-link.json"),
                                  ("escaping relative directory link", "relative-sub/receipt.json")):
            receipt = self.encode(self.receipt_document(review_sha256=review_sha256,
                                                        coordinate=coordinate))
            (outside / coordinate).write_bytes(receipt)
            linked_receipts[coordinate] = receipt
            rows.append((label, coordinate, "escaping", raw_digest(receipt)))
        return tuple(rows)

    def test_caller_coordinate_with_trailing_separator_is_refused_before_any_open(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                    coordinate="receipt.json"))
        root = self.custody(receipt, coordinate="receipt.json")
        arguments = dict(receipt=receipt, custody=root)
        self.assertEqual(self.decide(review, reopened="receipt.json", **arguments)["state"],
                         "RELEASED")
        for coordinate in ("receipt.json/", "receipt.json/."):
            with self.subTest(coordinate=coordinate), self.custody_opens() as opened:
                self.assert_refusal("release_custody_coordinate", "directory", self.decide,
                                    review, reopened=coordinate, **arguments)
                self.assertEqual(opened, [])

    def test_symlink_target_with_trailing_separator_is_refused_before_receipt_open(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                    coordinate="link.json"))
        root = self.custody(receipt, coordinate="receipt.json")
        link = root / "link.json"
        link.symlink_to("receipt.json")
        arguments = dict(receipt=receipt, custody=root, reopened="link.json")
        self.assertEqual(self.decide(review, **arguments)["state"], "RELEASED")
        for target in ("receipt.json/", f"{root}/receipt.json/."):
            with self.subTest(target=target), self.custody_opens() as opened:
                link.unlink()
                link.symlink_to(target)
                self.assert_refusal("release_custody_coordinate", "directory", self.decide,
                                    review, **arguments)
                self.assertEqual(opened, [(root.resolve(), True)])
        (root / "real").mkdir()
        (root / "alias").symlink_to("real/")
        coordinate = "alias/receipt.json"
        nested = self.encode(self.receipt_document(review_sha256=raw_digest(review),
                                                   coordinate=coordinate))
        (root / "real" / "receipt.json").write_bytes(nested)
        self.assertEqual(self.decide(review, receipt=nested, custody=root,
                                     reopened=coordinate)["state"], "RELEASED")

    def test_directory_moving_during_lookup_refuses_before_read(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        retired = self.custody(None) / "retired"
        arguments = dict(receipt=receipt, custody=root, claim=receipt)
        self.assertEqual(self.decide(review, **arguments)["state"], "RELEASED")
        path = root / RECEIPT_COORDINATE
        original_entry = path.stat()
        readlink = os.readlink

        def move_after_leaf_lookup(name, *, dir_fd=None):
            try:
                return readlink(name, dir_fd=dir_fd)
            except OSError:
                is_leaf = name == path.name or (
                    name == "" and dir_fd is not None
                    and os.path.samestat(os.fstat(dir_fd), original_entry))
                if is_leaf:
                    (root / "reviews").rename(retired)
                raise

        with (mock.patch.object(os, "readlink", move_after_leaf_lookup),
              mock.patch.object(os, "fdopen", side_effect=AssertionError("moved receipt read")) as read):
            self.assert_refusal("release_custody_coordinate", "stale", self.decide,
                                review, **arguments)
            read.assert_not_called()
        self.assertTrue(retired.is_dir())

    def test_unavailable_kernel_containment_refuses_before_read(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        with (mock.patch.object(subject, "_SYS_OPENAT2", {}),
              mock.patch.object(os, "fdopen", side_effect=AssertionError("uncontained receipt read")) as read):
            self.assert_refusal("release_custody_coordinate", "containment_unavailable",
                                self.decide, review, receipt=receipt, custody=root)
            read.assert_not_called()

    def test_fifo_is_refused_by_descriptor_check_before_read(self):
        review = self.encode(self.document())
        receipt = self.encode(self.receipt_document(review_sha256=raw_digest(review)))
        root = self.custody(receipt)
        self.assertEqual(self.decide(review, receipt=receipt, custody=root)["state"], "RELEASED")
        fifo = "fifo.json"
        os.mkfifo(root / fifo)
        with mock.patch.object(os, "fdopen", side_effect=AssertionError("FIFO reached read")) as read:
            self.assert_refusal("release_custody_nonregular", fifo, self.decide, review,
                                receipt=receipt, custody=root, reopened=fifo)
            read.assert_not_called()

    def test_b35_correction_is_bound_as_historical_evidence(self):
        correction = self.receipt["b34_fix_round"]["b35_historical_correction"]
        self.assertEqual(correction["status"], "historical_evidence")
        self.assertEqual(correction["reviewed_receipt"],
                         f"{BYTES_AUTHORITY_REVISION}:{RECEIPT_GIT_PATH}")
        self.assertEqual(correction["source_review"], REVIEW_PATH)
        self.assertEqual(correction["inherited_unresolved"],
                         [entry["id"] for entry in self.receipt["inherited_unresolved"]
                          if entry["severity"] == "blocking"])

        def reopen(binding):
            data = subprocess.run(["git", "show", binding["source"]], cwd=REPO,
                                  check=True, capture_output=True).stdout
            self.assertEqual(raw_digest(data), binding["sha256"])
            self.assertEqual(len(data), binding["bytes"])
            return data

        b35_receipt = json.loads(reopen(correction["receipt_binding"]))
        self.assertEqual(b35_receipt["unit"], "L9_RELEASE_EVIDENCE_LEDGER_B35")
        b35_fix_receipt = json.loads(reopen(correction["fix_receipt_binding"]))
        self.assertEqual(b35_fix_receipt["unit"], b35_receipt["unit"])
        ledger = json.loads(reopen(correction["ledger_binding"]))
        key = ledger["correction"]["name"]
        self.assertEqual(key, correction["correction_key"])
        self.assertEqual(ledger["correction"]["receipt"], RECEIPT_GIT_PATH)
        corrected = json.loads(reopen(correction["corrected_receipt_binding"]))
        self.assertEqual(self.receipt[key], ledger["correction"]["text"])
        self.assertEqual(self.receipt[key], corrected[key])
        historical_test = reopen(correction["test_source_binding"]).decode("utf-8").splitlines()
        inventory = ledger["absent"][0]["search"]
        for row in inventory["run_counters"]:
            self.assertIn(row["literal"], historical_test[row["line"] - 1])
        for row in inventory["policy_counts"]:
            self.assertIn("float(FROZEN_RUN_TESTS)", historical_test[row["line"] - 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
