# SPDX-License-Identifier: AGPL-3.0-only
"""An unreadable B2U export witness refuses both Q1 codefacts faces."""

from contextlib import contextmanager
from errno import ENOENT
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import unittest
from unittest.mock import patch

from contracts.ext import successor
from contracts.ext.verify import ContractError, decode, read_file
from factory.re_factory.codefacts import admit_fixture_facts, reopen_fixture_facts
from factory.re_factory.kernel import canonical_s
from slot_host.projections.q1_fixtures import fixture
from slot_host.runtime.exchange_fixture import FixtureRejected, validate_fixture


_GENERATION = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
_EXPORT_CODE = "FIXTURE_EXPORT_PIN"
_FACES = (("model", "Q1 binary_model/model output"), ("emit", "Q1 binary_model/emit input"))
_B2 = import_module("slot_host.adapters.craft-anything.fixture_format")
_EXPORT_RECEIPT = Path(_B2.__file__).with_name("equal-content.receipt.json")
_SUBSTITUTED_RECEIPT = Path(_B2.__file__).with_name("retained-format.receipt.json")
# Canonical B3U admission as recorded with the B3 fix at 5456659d1.
_EXPORT_SHA256 = "9a3f40c6bc27d6a4c9f62229d0a57527ae04dbd309a38a53c6791db59a22d64f"
_ADMISSION_SHA256 = "5d49295cc2e737bb26533f97d53604d36fa4d2facb34f77b374cbdc2ea52a444"
_B3U_JOB_SHA256 = "aef900829ea9f91920c2d6641c96ce556a51f3473c666286734ca6f149a709bd"
_CODEFACTS_SHA256 = "88d719c4c8c51185618ead5cca7bd0bf95113b9f6d5d2978a23b15ec3f0e3815"
_ARTIFACT_SHA256 = "fc3a07a9abffb8e1b915058f90aa916028051f8582a0abf33d7bb8c955fe9436"
# Both Q1 faces carry one lift job and one IR predecessor.
_JOB_SHA256 = "ded5f7a37d0bf7a5ca416431eda1f2e43ef45a818c577985ea72aea2d523ab0f"
_IR_SHA256 = "cfd092f61934726203b00724e84c2457fbdbd06b8c8812a557c7362863dfdb36"


def _face(operation, **options):
    return fixture(operation, generation=_GENERATION, **options)


def _validate(carrier):
    provider, request, result, authority, pages = carrier
    return validate_fixture(provider, request, result, authority=authority, pages=pages)


@contextmanager
def _export_absent(stage):
    """Fail the export receipt with ENOENT at strict path resolution or at the byte read."""
    missing = FileNotFoundError(ENOENT, "No such file or directory", str(_EXPORT_RECEIPT))
    if stage == "resolution":
        resolve = Path.resolve

        def resolve_without_export(path, *, strict=False):
            if path == _EXPORT_RECEIPT and strict:
                raise missing
            return resolve(path, strict=strict)

        replaced = patch.object(Path, "resolve", resolve_without_export)
    else:
        read_bytes = Path.read_bytes

        def read_without_export(path):
            if path == _EXPORT_RECEIPT:
                raise missing
            return read_bytes(path)

        replaced = patch.object(Path, "read_bytes", read_without_export)
    with replaced:
        yield missing


class Q1ExportReadFailureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reopen the canonical B3U admission from the committed witness bytes.
        pins = successor.FixtureExchange(_GENERATION).codefacts_pins
        sources = {
            "container_walk": _B2.run_format("container_walk", fixture_case="equal-content"),
            "game_assets_list": _B2.run_format("game_assets_list", fixture_case="equal-content"),
            "game_assets_export": decode(read_file(_EXPORT_RECEIPT, _EXPORT_CODE, _EXPORT_SHA256)),
        }
        cls.admission = admit_fixture_facts("b2uf", sources, reopen_fixture_facts("b2uf", sources))
        cls.pins = pins

    def assert_read_failure(self, carrier, missing):
        with self.assertRaises(FixtureRejected) as caught:
            _validate(carrier)
        self.assertEqual(str(caught.exception), "FIXTURE_WITNESS_READ_FAILED")
        self.assertIs(caught.exception.__cause__, missing)

    def test_unresolvable_export_is_an_unreadable_witness_on_both_faces(self):
        for operation, face in _FACES:
            with self.subTest(face=face):
                carrier = _face(operation)
                with _export_absent("resolution") as missing:
                    self.assert_read_failure(carrier, missing)

    def test_export_vanishing_before_the_byte_read_is_an_unreadable_witness_on_both_faces(self):
        for operation, face in _FACES:
            with self.subTest(face=face):
                carrier = _face(operation)
                with _export_absent("byte read") as missing:
                    self.assert_read_failure(carrier, missing)

    def test_canonical_b3u_digest_reopens_on_both_faces_after_the_refusal(self):
        admission = self.admission
        self.assertEqual((admission["status"], admission["rc"]), ("OK", 0))
        self.assertEqual(sha256(canonical_s(admission)).hexdigest(), _ADMISSION_SHA256)
        self.assertEqual((admission["origin"], admission["profile"], admission["promotion"]),
                         ("fixture", "offline_fixture", False))
        self.assertEqual(admission["codefacts_sha256"], _CODEFACTS_SHA256)
        self.assertEqual(admission["job_sha256"], _B3U_JOB_SHA256)
        self.assertEqual((admission["artifact_sha256"], admission["round_trip_sha256"]),
                         (_ARTIFACT_SHA256, _ARTIFACT_SHA256))
        self.assertEqual(self.pins["admission_sha256"], _ADMISSION_SHA256)
        self.assertEqual(self.pins["export_receipt_sha256"], _EXPORT_SHA256)
        identities = []
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected process launch")) as spawn:
            for operation, face in _FACES:
                with self.subTest(face=face):
                    carrier = _face(operation)
                    # The admitted bytes are refused while their export witness is absent.
                    with _export_absent("resolution") as missing:
                        self.assert_read_failure(carrier, missing)
                    # The refusal changed nothing: the same carrier reopens.
                    with patch("slot_host.runtime.exchange_fixture.read_file", wraps=read_file) as reopen:
                        proof = _validate(carrier)
                    reopen.assert_called_once_with(_EXPORT_RECEIPT, _EXPORT_CODE, _EXPORT_SHA256)
                    _, request, result, authority, _ = carrier
                    self.assertEqual((proof["operation_id"], proof["role"]), (operation, "binary_model"))
                    self.assertEqual(proof["exchange_generation"], _GENERATION)
                    self.assertEqual((proof["execution_profile"], proof["live_status"]),
                                     ("offline_fixture", "LIVE_EXECUTION_PARKED"))
                    job, = (row for row in request["inputs"] if row["role"] == "lift_job")
                    self.assertEqual((proof["job_sha256"], authority.job_sha256), (job["sha256"], job["sha256"]))
                    attachments = result["outputs"] if operation == "model" else request["inputs"]
                    codefacts, = (row for row in attachments if row["role"] == "codefacts")
                    self.assertEqual((codefacts["record_schema"], codefacts["sha256"], result["status"]),
                                     ("re.codefacts/v1", _CODEFACTS_SHA256, "OK"))
                    self.assertEqual(sha256(authority.archive[codefacts["path"]]).hexdigest(), _CODEFACTS_SHA256)
                    ir, = (row for row in request["inputs"] if row["record_schema"] == "re.lift.ir/v1")
                    identities.append((proof["job_sha256"], ir["sha256"]))
            spawn.assert_not_called()
        self.assertEqual(identities, [(_JOB_SHA256, _IR_SHA256)] * len(_FACES))

    def test_readable_substituted_export_keeps_the_export_pin_on_both_faces(self):
        substitute = _SUBSTITUTED_RECEIPT.read_bytes()
        self.assertNotEqual(sha256(substitute).hexdigest(), _EXPORT_SHA256)
        read_bytes = Path.read_bytes
        for operation, face in _FACES:
            with self.subTest(face=face):
                carrier = _face(operation)

                def read_substituted_export(path):
                    return substitute if path == _EXPORT_RECEIPT else read_bytes(path)

                with patch.object(Path, "read_bytes", read_substituted_export):
                    with self.assertRaises(FixtureRejected) as caught:
                        _validate(carrier)
                # The readable substitute keeps the contract refusal and its own position in the chain.
                self.assertEqual(str(caught.exception), f"{_EXPORT_CODE}: digest mismatch: equal-content.receipt.json")
                self.assertIs(type(caught.exception.__cause__), ContractError)
                self.assertEqual(caught.exception.__cause__.code, _EXPORT_CODE)
                self.assertIsNone(caught.exception.__cause__.__cause__)
                # The same read of an absent receipt is the witness failure.
                with _export_absent("byte read") as missing:
                    self.assert_read_failure(carrier, missing)

    def test_private_job_stays_parked_before_the_export_read_on_both_faces(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected process launch")) as spawn:
            for operation, face in _FACES:
                with self.subTest(face=face):
                    carrier, private = _face(operation), _face(operation, origin="private")
                    # The fixture route reports the absent export witness.
                    with _export_absent("resolution") as missing:
                        self.assert_read_failure(carrier, missing)
                    # The live route is parked first and never reaches that read.
                    with patch("slot_host.runtime.exchange_fixture._admit_codefacts",
                               side_effect=AssertionError("unexpected fact admission")) as admit:
                        with _export_absent("resolution"):
                            with self.assertRaises(FixtureRejected) as caught:
                                _validate(private)
                        admit.assert_not_called()
                    self.assertTrue(str(caught.exception).startswith("LIVE_EXECUTION_PARKED:"), str(caught.exception))
                    self.assertIsNot(caught.exception.__cause__, missing)
            spawn.assert_not_called()
