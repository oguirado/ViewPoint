# SPDX-License-Identifier: AGPL-3.0-only
"""Admit the retained B3U body across both Q1 operation faces."""

from contextlib import contextmanager
from dataclasses import replace
from errno import ENOENT
from functools import partial
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

from contracts.ext import successor
from contracts.ext.verify import decode, read_file
from factory.re_factory.kernel import canonical_s
from slot_host.projections.q1_fixtures import fixture
from slot_host.projections.schema import digest
from slot_host.runtime.exchange_fixture import FixtureRejected, validate_fixture

from . import admit_fixture_facts
from .test_lineage import (
    _B2, _EQUAL_EXPORT_PIN, _EQUAL_EXPORT_RECEIPT, _EQUAL_RECEIPT_PIN, _RETAINED_REVISION, _equal_inputs,
)


_GENERATION = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
_OPERATIONS = ("model", "emit")
_FOREIGN_SHA256 = "a" * 64
_CODEFACTS_PIN = "88d719c4c8c51185618ead5cca7bd0bf95113b9f6d5d2978a23b15ec3f0e3815"
# Q1_EXPORT_READ_FAILURE_B4 repaired the export read at this revision.
_REVIEWED_REPAIR = "7e4816434dbcf319ab31b58c6b6c2a17edb0a598"
_RUNTIME = "components/video-rea/slot_host/runtime/exchange_fixture.py"
_FACES = (("model", "Q1 binary_model/model output"), ("emit", "Q1 binary_model/emit input"))
_EXPORT_READS = {
    "missing_at_resolution": ("FIXTURE_WITNESS_READ_FAILED", "FileNotFoundError"),
    "missing_before_byte_read": ("FIXTURE_WITNESS_READ_FAILED", "FileNotFoundError"),
    "readable_substitution": ("FIXTURE_EXPORT_PIN: digest mismatch: equal-content.receipt.json", "ContractError"),
}


def _store(authority, row, raw):
    authority.archive[row["path"]] = raw
    row["sha256"] = sha256(raw).hexdigest()


def _attachments(exchange, operation):
    _, request, result, _, _ = exchange
    return result["outputs"] if operation == "model" else request["inputs"]


def _rebind_outputs(exchange):
    _, request, result, authority, _ = exchange
    parents = [row["sha256"] for row in request["inputs"]]
    for row in result["outputs"]:
        body = decode(authority.archive[row["path"]])
        if "parents" in body:
            _store(authority, row, canonical_s({**body, "parents": parents}))


def _rehash_carrier(exchange):
    _, request, result, authority, _ = exchange
    result["request_sha256"] = digest(request)
    for row, receipt in zip(result["outputs"], result["receipts"]):
        body = decode(authority.archive[receipt["path"]])
        _store(authority, receipt, canonical_s({**body, "output_sha256": row["sha256"]}))


def _with_codefacts(exchange, operation, raw):
    row = next(row for row in _attachments(exchange, operation) if row["role"] == "codefacts")
    _store(exchange[3], row, raw)
    if operation == "emit":
        _rebind_outputs(exchange)
    _rehash_carrier(exchange)


def _validate(exchange):
    provider, request, result, authority, pages = exchange
    return validate_fixture(provider, request, result, authority=authority, pages=pages)


class Q1CodefactsHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs, retained = _equal_inputs(verify_committed=True)
        receipt = admit_fixture_facts(*inputs)
        cls.codefacts = canonical_s(inputs[2]["codefacts"])
        cls.admission_sha256 = sha256(canonical_s(receipt)).hexdigest()
        if cls.admission_sha256 != retained["receipt_sha256"]:
            raise AssertionError("B3U admission differs from the retained pin")

    def carrier(self, operation, *, generation=_GENERATION, origin="fixture"):
        exchange = fixture(operation, generation=generation, origin=origin)
        _with_codefacts(exchange, operation, self.codefacts)
        return exchange

    def test_same_admitted_bytes_pass_model_output_and_emit_input(self):
        exchange = successor.FixtureExchange(_GENERATION)
        self.assertEqual(exchange.schema_digests, successor.FixtureExchange(
            successor.PORTABLE_FIXTURE_GENERATION).schema_digests)
        self.assertNotEqual(successor.PORTABLE_FIXTURE_GENERATION, _GENERATION)
        self.assertEqual(exchange.codefacts_pins["admission_sha256"], self.admission_sha256)
        self.assertEqual(exchange.codefacts_pins["export_receipt_sha256"], _EQUAL_EXPORT_PIN)
        self.assertEqual(sha256(self.codefacts).hexdigest(), _CODEFACTS_PIN)
        job_and_ir = {}
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                _, request, result, authority, _ = carrier
                with patch("slot_host.runtime.exchange_fixture.read_file", wraps=read_file) as reopen:
                    proof = _validate(carrier)
                reopen.assert_called_once_with(_EQUAL_EXPORT_RECEIPT, "FIXTURE_EXPORT_PIN", _EQUAL_EXPORT_PIN)
                self.assertEqual(proof["operation_id"], operation)
                self.assertEqual(proof["role"], "binary_model")
                self.assertEqual(proof["exchange_generation"], _GENERATION)
                self.assertEqual(proof["execution_profile"], "offline_fixture")
                self.assertEqual(proof["live_status"], "LIVE_EXECUTION_PARKED")
                self.assertEqual(result["status"], "OK")
                job, = (row for row in request["inputs"] if row["record_schema"] == "re.lift.job/v1")
                ir, = (row for row in request["inputs"] if row["record_schema"] == "re.lift.ir/v1")
                self.assertEqual(proof["job_sha256"], job["sha256"])
                self.assertEqual(proof["job_sha256"], authority.job_sha256)
                self.assertEqual(sha256(authority.archive[ir["path"]]).hexdigest(), ir["sha256"])
                self.assertIn(ir["sha256"], authority.predecessor_sha256s)
                row = next(row for row in _attachments(carrier, operation) if row["role"] == "codefacts")
                self.assertEqual(row["record_schema"], "re.codefacts/v1")
                self.assertEqual(row["sha256"], _CODEFACTS_PIN)
                self.assertEqual(authority.archive[row["path"]], self.codefacts)
                job_and_ir[operation] = (job["sha256"], ir["sha256"])
        self.assertEqual(set(job_and_ir), set(_OPERATIONS))
        self.assertEqual(job_and_ir["model"], job_and_ir["emit"])

    def test_rehashed_predecessor_substitution_refused_on_both_faces(self):
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                row = next(row for row in carrier[1]["inputs"] if row["record_schema"] == "re.lift.ir/v1")
                authority = carrier[3]
                body = decode(authority.archive[row["path"]])
                _store(authority, row, canonical_s({**body, "parents": [_FOREIGN_SHA256]}))
                _rebind_outputs(carrier)
                _rehash_carrier(carrier)
                self.assertNotIn(row["sha256"], authority.predecessor_sha256s)
                self.assertEqual(carrier[2]["request_sha256"], digest(carrier[1]))
                with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PARENT_MISMATCH$"):
                    _validate(carrier)

    def test_missing_export_receipt_refused_on_both_faces(self):
        resolve = Path.resolve
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                missing = FileNotFoundError(ENOENT, "No such file or directory", str(_EQUAL_EXPORT_RECEIPT))

                def resolve_without_export(path, *, strict=False):
                    if path == _EQUAL_EXPORT_RECEIPT and strict:
                        raise missing
                    return resolve(path, strict=strict)

                with patch.object(Path, "resolve", resolve_without_export):
                    with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_WITNESS_READ_FAILED$") as caught:
                        _validate(carrier)
                self.assertIs(caught.exception.__cause__, missing)

    def test_export_disappearing_after_resolution_refused_on_both_faces(self):
        read_bytes = Path.read_bytes
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                missing = FileNotFoundError(ENOENT, "No such file or directory", str(_EQUAL_EXPORT_RECEIPT))

                def read_without_export(path):
                    if path == _EQUAL_EXPORT_RECEIPT:
                        raise missing
                    return read_bytes(path)

                with patch.object(Path, "read_bytes", read_without_export):
                    with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_WITNESS_READ_FAILED$") as caught:
                        _validate(carrier)
                self.assertIs(caught.exception.__cause__, missing)

    def test_missing_witness_refused_on_both_faces(self):
        witness = Path(_B2.__file__).with_name("equal-content.fixture.json")
        open_path = Path.open
        for operation in _OPERATIONS:
            # The walk and list each read the witness before the admission reader reopens it.
            for successful_reads in (0, 2):
                with self.subTest(operation=operation, successful_reads=successful_reads):
                    carrier = self.carrier(operation)
                    missing = FileNotFoundError(ENOENT, "No such file or directory", str(witness))
                    reads = 0

                    def open_with_missing_witness(path, *args, **kwargs):
                        nonlocal reads
                        if path == witness:
                            if reads == successful_reads:
                                raise missing
                            reads += 1
                        return open_path(path, *args, **kwargs)

                    with patch.object(Path, "open", open_with_missing_witness):
                        with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_WITNESS_READ_FAILED$") as caught:
                            _validate(carrier)
                    self.assertIs(caught.exception.__cause__, missing)

    def test_rehashed_body_must_match_the_independent_export(self):
        def drop_opaque(body):
            body["residuals"].pop()
            return body["residuals"]

        changes = {
            "artifact_sha256": lambda body: _FOREIGN_SHA256,
            "decoding_context": lambda body: {**body["decoding_context"], "base": 1},
            "producer": lambda body: {**body["producer"], "revision": _RETAINED_REVISION},
            "functions": lambda body: [{"function_id": "f0"}],
            "coverage": lambda body: {**body["coverage"], "examined": body["coverage"]["total"]},
            "residuals": drop_opaque,
        }
        for operation in _OPERATIONS:
            for field, change in changes.items():
                with self.subTest(operation=operation, field=field):
                    carrier = self.carrier(operation)
                    body = decode(self.codefacts)
                    body[field] = change(body)
                    _with_codefacts(carrier, operation, canonical_s(body))
                    with self.assertRaisesRegex(FixtureRejected, f"^codefacts_mismatch: {field}$"):
                        _validate(carrier)

    def test_admission_requires_independent_export_pin_and_canonical_body(self):
        def substitute_export(path, code, pin):
            return read_file(path.with_name("retained-format.receipt.json"), code, pin)

        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                with patch("slot_host.runtime.exchange_fixture.read_file", side_effect=substitute_export):
                    with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_EXPORT_PIN: digest mismatch:"):
                        _validate(carrier)
                _with_codefacts(carrier, operation, self.codefacts + b"\n")
                with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_RECORD_MISMATCH$"):
                    _validate(carrier)

    def test_rehashed_job_substitution_refused_on_both_faces(self):
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                authority = carrier[3]
                row = next(row for row in carrier[1]["inputs"] if row["role"] == "lift_job")
                body = decode(authority.archive[row["path"]])
                _store(authority, row, canonical_s({**body, "function_ids": ["f0"]}))
                _rebind_outputs(carrier)
                _rehash_carrier(carrier)
                with self.assertRaisesRegex(FixtureRejected, "^UNSEALED_JOB$"):
                    _validate(carrier)

    def test_missing_parent_pins_and_legacy_envelope_are_refused(self):
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                authority = replace(carrier[3], predecessor_sha256s=None)
                with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PARENT_MISMATCH$"):
                    _validate((*carrier[:3], authority, carrier[4]))
                body = {"schema": "re.codefacts/v1", "origin": "fixture",
                        "job_sha256": authority.job_sha256, "parents": []}
                _with_codefacts(carrier, operation, canonical_s(body))
                with self.assertRaisesRegex(FixtureRejected, "^codefacts_fields$"):
                    _validate(carrier)

    def test_legacy_generations_keep_their_existing_fact_envelopes(self):
        for generation in (successor.HISTORICAL_FIXTURE_GENERATION, successor.PUBLISHED_PORTABLE_FIXTURE_GENERATION,
                           successor.PORTABLE_FIXTURE_GENERATION):
            for operation in _OPERATIONS:
                with self.subTest(generation=generation, operation=operation):
                    self.assertEqual(_validate(fixture(operation, generation=generation))["exchange_generation"],
                                     generation)
                    with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PARENT_MISMATCH$"):
                        _validate(self.carrier(operation, generation=generation))

    def test_rehashed_lift_and_claim_parents_keep_the_diagnostic(self):
        for schema in ("re.lift.emit/v1", "re.claim/v1"):
            with self.subTest(schema=schema):
                carrier = self.carrier("emit")
                row = next(row for row in carrier[2]["outputs"] if row["record_schema"] == schema)
                authority = carrier[3]
                body = decode(authority.archive[row["path"]])
                _store(authority, row, canonical_s({**body, "parents": [_FOREIGN_SHA256]}))
                _rehash_carrier(carrier)
                with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PARENT_MISMATCH$"):
                    _validate(carrier)

    def test_nonfixture_job_is_parked_before_readback_or_spawn(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected process launch")), patch(
                "slot_host.runtime.exchange_fixture._admit_codefacts",
                side_effect=AssertionError("unexpected fact admission")):
            for operation in _OPERATIONS:
                with self.subTest(operation=operation):
                    with self.assertRaisesRegex(FixtureRejected, "^LIVE_EXECUTION_PARKED:"):
                        _validate(self.carrier(operation, origin="private"))


@contextmanager
def _export_read(condition):
    """Make the export receipt absent at strict resolution, absent before the byte read, or substituted."""
    if condition == "missing_at_resolution":
        missing = FileNotFoundError(ENOENT, "No such file or directory", str(_EQUAL_EXPORT_RECEIPT))
        resolve = Path.resolve

        def resolve_without_export(path, *, strict=False):
            if path == _EQUAL_EXPORT_RECEIPT and strict:
                raise missing
            return resolve(path, strict=strict)

        replaced = patch.object(Path, "resolve", resolve_without_export)
    else:
        read_bytes = Path.read_bytes
        if condition == "missing_before_byte_read":
            missing = FileNotFoundError(ENOENT, "No such file or directory", str(_EQUAL_EXPORT_RECEIPT))

            def read_export(path):
                if path == _EQUAL_EXPORT_RECEIPT:
                    raise missing
                return read_bytes(path)
        else:
            missing = None
            substitute = _EQUAL_EXPORT_RECEIPT.with_name("retained-format.receipt.json").read_bytes()

            def read_export(path):
                return substitute if path == _EQUAL_EXPORT_RECEIPT else read_bytes(path)

        replaced = patch.object(Path, "read_bytes", read_export)
    with replaced:
        yield missing


def _read_outcome(validate, carrier, condition, refused):
    """Return the refusal and the type of its chained cause for one export receipt condition."""
    try:
        with _export_read(condition):
            validate(carrier)
    except refused as error:
        return str(error), type(error.__cause__).__name__
    return "OK", None


@contextmanager
def _runtime_at(revision, name):
    """Reopen the Q1 fixture runtime source at a revision of this checkout."""
    checkout = Path(__file__).resolve().parents[5]
    source = subprocess.check_output(["git", "show", f"{revision}:{_RUNTIME}"], cwd=checkout)
    module = ModuleType(f"slot_host.runtime.{name}")
    module.__package__ = "slot_host.runtime"
    with patch.dict(sys.modules, {module.__name__: module}):
        exec(compile(source, f"{revision}:{_RUNTIME}", "exec"), module.__dict__)
        yield module


def _validate_with(module, carrier):
    provider, request, result, authority, pages = carrier
    return module.validate_fixture(provider, request, result, authority=authority, pages=pages)


class Q1OwnerReadbackTests(unittest.TestCase):
    carrier = Q1CodefactsHandoffTests.carrier

    @classmethod
    def setUpClass(cls):
        inputs, retained = _equal_inputs(verify_committed=True)
        receipt = admit_fixture_facts(*inputs)
        cls.admission = receipt
        cls.admission_sha256 = sha256(canonical_s(receipt)).hexdigest()
        cls.codefacts = canonical_s(inputs[2]["codefacts"])
        if cls.admission_sha256 != retained["receipt_sha256"]:
            raise AssertionError("B3U admission differs from the retained pin")

    def test_each_face_refuses_a_missing_export_and_pins_a_readable_substitute(self):
        self.assertEqual((self.admission["status"], self.admission["rc"]), ("OK", 0))
        self.assertEqual((self.admission["origin"], self.admission["profile"]), ("fixture", "offline_fixture"))
        self.assertIs(self.admission["promotion"], False)
        self.assertEqual(self.admission_sha256, _EQUAL_RECEIPT_PIN)
        self.assertEqual((self.admission["codefacts_sha256"], sha256(self.codefacts).hexdigest()),
                         (_CODEFACTS_PIN, _CODEFACTS_PIN))
        for operation, face in _FACES:
            with self.subTest(face=face):
                carrier = self.carrier(operation)
                proof = _validate(carrier)
                _, _, result, _, _ = carrier
                self.assertEqual((proof["operation_id"], proof["role"], result["status"]),
                                 (operation, "binary_model", "OK"))
                self.assertEqual((proof["execution_profile"], proof["live_status"]),
                                 ("offline_fixture", "LIVE_EXECUTION_PARKED"))
                codefacts, = (row for row in _attachments(carrier, operation) if row["role"] == "codefacts")
                self.assertEqual((codefacts["record_schema"], codefacts["sha256"]), ("re.codefacts/v1", _CODEFACTS_PIN))
                for condition, expected in _EXPORT_READS.items():
                    with self.subTest(condition=condition):
                        self.assertEqual(_read_outcome(_validate, carrier, condition, FixtureRejected), expected)

    def test_unrepaired_runtime_reproduces_the_recorded_first_failed_oracle(self):
        # The B3 fix at 5456659d1 first failed this oracle on operation='model'.
        historical = ("FIXTURE_EXPORT_PIN: cannot read equal-content.receipt.json", "ContractError")
        repaired = _EXPORT_READS["missing_before_byte_read"]
        condition = "missing_before_byte_read"
        with (
                _runtime_at(f"{_REVIEWED_REPAIR}^", "before_repair") as before,
                _runtime_at(_REVIEWED_REPAIR, "reviewed_repair") as reviewed,
        ):
            for operation, face in _FACES:
                with self.subTest(face=face):
                    carrier = self.carrier(operation)
                    self.assertEqual(_read_outcome(partial(_validate_with, before), carrier, condition,
                                                   before.FixtureRejected), historical)
                    self.assertEqual(_read_outcome(partial(_validate_with, reviewed), carrier, condition,
                                                   reviewed.FixtureRejected), repaired)
                    self.assertEqual(_read_outcome(_validate, carrier, condition, FixtureRejected), repaired)
