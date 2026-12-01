# SPDX-License-Identifier: AGPL-3.0-only
"""Admit the retained B3U body across both Q1 operation faces."""

from dataclasses import replace
from errno import ENOENT
from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import patch

from contracts.ext import successor
from contracts.ext.verify import decode, read_file
from factory.re_factory.kernel import canonical_s
from slot_host.projections.q1_fixtures import fixture
from slot_host.projections.schema import digest
from slot_host.runtime.exchange_fixture import FixtureRejected, validate_fixture

from . import admit_fixture_facts
from .test_lineage import _B2, _equal_inputs, _RETAINED_REVISION


_GENERATION = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
_OPERATIONS = ("model", "emit")
_FOREIGN_SHA256 = "a" * 64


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
        inputs, retained = _equal_inputs()
        receipt = admit_fixture_facts(*inputs)
        cls.codefacts = canonical_s(inputs[2]["codefacts"])
        cls.admission_sha256 = sha256(canonical_s(receipt)).hexdigest()
        if cls.admission_sha256 != retained["receipt_sha256"]:
            raise AssertionError("B3U admission differs from the retained pin")

    def carrier(self, operation, *, generation=_GENERATION, origin="fixture"):
        provider, request, result, authority, pages = fixture(operation, generation=generation, origin=origin)
        pins = tuple(row["sha256"] for row in request["inputs"] if row["role"] not in ("lift_job", "codefacts"))
        authority = replace(authority, predecessor_sha256s=pins)
        exchange = provider, request, result, authority, pages
        _with_codefacts(exchange, operation, self.codefacts)
        return exchange

    def test_same_admitted_bytes_pass_model_output_and_emit_input(self):
        exchange = successor.FixtureExchange(_GENERATION)
        self.assertEqual(exchange.schema_digests, successor.FixtureExchange(
            successor.PORTABLE_FIXTURE_GENERATION).schema_digests)
        self.assertNotEqual(successor.PORTABLE_FIXTURE_GENERATION, _GENERATION)
        self.assertEqual(exchange.codefacts_pins["admission_sha256"], self.admission_sha256)
        self.assertEqual(sha256(self.codefacts).hexdigest(),
                         "88d719c4c8c51185618ead5cca7bd0bf95113b9f6d5d2978a23b15ec3f0e3815")
        jobs = set()
        ir_pins = set()
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                carrier = self.carrier(operation)
                authority = carrier[3]
                proof = _validate(carrier)
                self.assertEqual(proof["operation_id"], operation)
                self.assertEqual(proof["role"], "binary_model")
                self.assertEqual(proof["exchange_generation"], _GENERATION)
                self.assertEqual(proof["execution_profile"], "offline_fixture")
                self.assertEqual(proof["live_status"], "LIVE_EXECUTION_PARKED")
                self.assertEqual(proof["job_sha256"], authority.job_sha256)
                jobs.add(proof["job_sha256"])
                ir_pins.update(row["sha256"] for row in carrier[1]["inputs"] if
                               row["record_schema"] == "re.lift.ir/v1")
                row = next(row for row in _attachments(carrier, operation) if row["role"] == "codefacts")
                self.assertEqual(authority.archive[row["path"]], self.codefacts)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(ir_pins), 1)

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
                with self.assertRaisesRegex(FixtureRejected, "^FIXTURE_PARENT_MISMATCH$"):
                    _validate(carrier)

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
        carrier = self.carrier("model")

        def substitute_export(path, code, pin):
            return read_file(path.with_name("retained-format.receipt.json"), code, pin)

        with patch("slot_host.runtime.exchange_fixture.read_file", side_effect=substitute_export):
            with self.assertRaisesRegex(FixtureRejected, "FIXTURE_EXPORT_PIN"):
                _validate(carrier)
        _with_codefacts(carrier, "model", self.codefacts + b"\n")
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
