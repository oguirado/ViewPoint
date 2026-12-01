# SPDX-License-Identifier: AGPL-3.0-only
"""Read back the explicitly selected strict Q1 fixture matrix."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from contracts.ext import successor
from contracts.ext.verify import decode
from slot_host.adapters.rea import admission
from slot_host.adapters.rea.adapter_gate import OfflineKit
from slot_host.projections.q1_conformance import ConformanceReadbackError, verify_offline_conformance
from slot_host.projections.q1_fixtures import COMPONENT, frozen_operations
from slot_host.projections.schema import digest, jcs_bytes
from slot_host.projections.tests.test_q1_exchange import (
    CANONICAL_RECEIPT, CANONICAL_RECEIPT_SHA256, spawn_refusal,
)


GENERATION = successor.PORTABLE_FIXTURE_GENERATION
STRICT_RECEIPT = "slot_host/adapters/rea/Q1_STRICT_PORTABLE_OFFLINE_CONFORMANCE.json"
HISTORICAL_RECEIPT = "slot_host/projections/Q1_OFFLINE_CONFORMANCE.json"
OLDER_RECEIPTS = {
    HISTORICAL_RECEIPT: "cb2836dce20249033eae4ad1cc3df2952397499e1ef2ff504fe3c3144209e9f8",
    "slot_host/projections/Q1_PORTABLE_OFFLINE_CONFORMANCE.json":
        "f0a038049e5bee450f7b1cd75fb4d0f6ac73a49d3b9d635ff9c3226cd2cad7cb",
}


class StrictPortableMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = OfflineKit()
        cls.raw = (COMPONENT / STRICT_RECEIPT).read_bytes()
        cls.pin = sha256(cls.raw).hexdigest()

    def matrix(self):
        return admission.AdmissionGate(self.kit, exchange_generation=GENERATION).install_matrix()

    def assert_rejects_rehashed_receipt(self, receipt, diagnostic, *, generation=GENERATION):
        raw = jcs_bytes(receipt) + b"\n"
        receipt_path, _ = admission._Q1_RECEIPTS[generation]
        self.assertNotEqual(raw, (COMPONENT / receipt_path).read_bytes())
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / Path(receipt_path).name
            path.write_bytes(raw)
            with (patch.dict(admission._Q1_RECEIPTS, {generation: (str(path), sha256(raw).hexdigest())}),
                  self.assertRaisesRegex(ValueError, diagnostic)):
                admission.AdmissionGate(self.kit, exchange_generation=generation).install_matrix()

    def test_strict_matrix_reopens_verified_receipt_and_stays_parked(self):
        with patch("subprocess.Popen", side_effect=AssertionError("matrix started a provider")) as starts:
            matrix = self.matrix()
        self.assertEqual(starts.call_count, 0)

        _, witness = spawn_refusal(generation=GENERATION)
        verified = verify_offline_conformance(
            self.raw, self.pin, exchange_generation=GENERATION,
            operations=frozen_operations(generation=GENERATION), spawn_witness=witness,
        )
        pins = COMPONENT / "contracts/ext/Q1_EXCHANGE_PORTABLE_PINS.json"
        self.assertEqual(sha256(pins.read_bytes()).hexdigest(), GENERATION)
        q1 = matrix["q1"]
        self.assertEqual((q1["receipt"], q1["sha256"], q1["exchange_generation"]),
                         (STRICT_RECEIPT, self.pin, GENERATION))
        self.assertEqual(q1["exchange_schema_sha256"], decode(pins.read_bytes())["schemas"])
        self.assertEqual(q1["fixture_operations"], verified["successor"])
        self.assertEqual(q1["fixture_operations"].keys(), successor.OPERATIONS.keys())
        self.assertEqual(q1["spawn_refusal"], witness)
        self.assertEqual(witness["process_starts"], 0)
        self.assertEqual(q1["current_spawn_refusal"], {"status": "unverified", "process_starts": None})

        historical = admission.AdmissionGate(
            self.kit, exchange_generation=successor.HISTORICAL_FIXTURE_GENERATION,
        ).install_matrix()["q1"]
        self.assertEqual((historical["receipt"], historical["sha256"], historical["exchange_generation"]),
                         (HISTORICAL_RECEIPT, OLDER_RECEIPTS[HISTORICAL_RECEIPT],
                          successor.HISTORICAL_FIXTURE_GENERATION))
        for key in ("legacy_generation", "legacy_base", "legacy_byte_parity", "projection_sha256",
                    "projections.json", "offline-receipts.json", "legacy_polarities"):
            self.assertEqual(q1[key], historical[key])
        for polarities in q1["legacy_polarities"].values():
            self.assertEqual({name: row["outcome"] for name, row in polarities.items()},
                             {"nominal": "pass", "negative": "fail"})

        self.assertEqual(set(matrix["live_gates"].values()), {"AUSENTE"})
        self.assertEqual(verified["production_generation"], "AUSENTE")
        rows = [matrix, *q1["fixture_operations"].values()]
        rows.extend(row for operation in matrix["operations"].values() for row in operation["transports"].values())
        for row in rows:
            self.assertEqual(row.get("installation_status", row.get("availability")), "not_installed")
            self.assertEqual(row["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(matrix["live_admission_receipt"], "AUSENTE")

    def test_strict_matrix_rejects_either_older_receipt(self):
        for name, pin in OLDER_RECEIPTS.items():
            path = COMPONENT / name
            with (self.subTest(receipt=name),
                  patch.dict(admission._Q1_RECEIPTS, {GENERATION: (str(path), self.pin)})):
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), pin)
                with self.assertRaisesRegex(ValueError, "Q1_CONFORMANCE: digest mismatch"):
                    self.matrix()
                with (patch.dict(admission._Q1_RECEIPTS, {GENERATION: (str(path), pin)}),
                      self.assertRaisesRegex(successor.SelectionError, "STALE_EXCHANGE_GENERATION: Q1_CONFORMANCE")):
                    self.matrix()

    def test_strict_matrix_rejects_mixed_generation_selectors(self):
        for name in OLDER_RECEIPTS:
            with self.subTest(receipt=name):
                receipt = decode(self.raw)
                receipt["successor"]["lift"] = decode((COMPONENT / name).read_bytes())["successor"]["lift"]
                self.assert_rejects_rehashed_receipt(receipt, "Q1_CONFORMANCE: successor binding differs for lift")

        receipt = decode(self.raw)
        receipt["successor"]["lift"]["request_selector"] = "urn:rea.slot_request:v1#slot=binary_lift"
        self.assert_rejects_rehashed_receipt(receipt, "Q1_CONFORMANCE: successor binding differs for lift")

    def test_strict_matrix_rejects_missing_or_extra_legacy_evidence(self):
        receipt = decode(self.raw)
        del receipt["legacy"]["polarities"]["admit-and-project"]["negative"]
        self.assert_rejects_rehashed_receipt(receipt, "Q1_CONFORMANCE: replayed legacy parity differs")

        receipt = decode(self.raw)
        polarities = receipt["legacy"]["polarities"]
        polarities["extra-case"] = polarities["admit-and-project"]
        self.assert_rejects_rehashed_receipt(receipt, "Q1_CONFORMANCE: replayed legacy parity differs")

    def test_strict_matrix_rejects_changed_exchange_schema_pin(self):
        receipt = decode(self.raw)
        historical = decode((COMPONENT / HISTORICAL_RECEIPT).read_bytes())
        receipt["exchange_schema_sha256"][successor.REQUEST] = historical["exchange_schema_sha256"][successor.REQUEST]
        self.assert_rejects_rehashed_receipt(receipt, "Q1_CONFORMANCE: offline receipt does not bind")

    def test_strict_receipt_readback_rejects_trailing_attachment_line_separator(self):
        q1 = self.matrix()["q1"]
        _, witness = spawn_refusal(generation=GENERATION)
        operations = frozen_operations(generation=GENERATION)
        original = operations["load"]
        for separator in ("\n", "\r\n", "\u2028", "\u2029"):
            with self.subTest(separator=repr(separator)):
                request = deepcopy(original.request)
                attachment = request["inputs"][0]
                old_path = attachment["path"]
                attachment["path"] += separator
                archive = dict(original.authority.archive)
                archive[attachment["path"]] = archive.pop(old_path)
                invalid = replace(original, request=request,
                                  result=dict(original.result, request_sha256=digest(request)),
                                  authority=replace(original.authority, archive=archive))
                with self.assertRaisesRegex(ConformanceReadbackError,
                                            r"Q1_READBACK_OPERATION: load: urn:rea\.slot_request:v2 violates"):
                    verify_offline_conformance(
                        self.raw, q1["sha256"], exchange_generation=q1["exchange_generation"],
                        operations={**operations, "load": invalid}, spawn_witness=witness,
                    )

    def test_default_matrix_binds_the_same_verified_receipt_and_facts_as_q1(self):
        with patch("subprocess.Popen", side_effect=AssertionError("matrix started a provider")) as starts:
            matrix = admission.AdmissionGate(self.kit).install_matrix()
        starts.assert_not_called()
        generation = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
        _, witness = spawn_refusal(generation=generation)
        verified = verify_offline_conformance(
            CANONICAL_RECEIPT.read_bytes(), CANONICAL_RECEIPT_SHA256, exchange_generation=generation,
            operations=frozen_operations(), spawn_witness=witness,
        )
        q1 = matrix["q1"]
        self.assertEqual((q1["receipt"], q1["sha256"], q1["exchange_generation"]),
                         (CANONICAL_RECEIPT.relative_to(COMPONENT).as_posix(), CANONICAL_RECEIPT_SHA256, generation))
        self.assertEqual(q1["exchange_schema_sha256"], verified["exchange_schema_sha256"])
        self.assertEqual(q1["fixture_operations"], verified["successor"])
        self.assertEqual(q1["legacy_polarities"], verified["legacy"]["polarities"])
        self.assertEqual(q1["spawn_refusal"], witness)
        self.assertEqual(witness["process_starts"], 0)
        self.assertEqual(matrix["installation_status"], "not_installed")
        self.assertEqual(matrix["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(matrix["live_admission_receipt"], "AUSENTE")
        self.assertEqual(set(matrix["live_gates"].values()), {"AUSENTE"})

    def test_default_matrix_rejects_all_older_receipts_even_with_their_own_pins(self):
        generation = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
        for path, pin in {**OLDER_RECEIPTS, STRICT_RECEIPT: self.pin}.items():
            with (self.subTest(receipt=path),
                  patch.dict(admission._Q1_RECEIPTS, {generation: (path, CANONICAL_RECEIPT_SHA256)}),
                  self.assertRaisesRegex(ValueError, "Q1_CONFORMANCE: digest mismatch")):
                admission.AdmissionGate(self.kit).install_matrix()
            with (self.subTest(receipt=path, pin=pin),
                  patch.dict(admission._Q1_RECEIPTS, {generation: (path, pin)}),
                  self.assertRaisesRegex(successor.SelectionError, "STALE_EXCHANGE_GENERATION: Q1_CONFORMANCE")):
                admission.AdmissionGate(self.kit).install_matrix()

    def test_default_matrix_rejects_rehashed_zero_start_claim_without_exact_refusals(self):
        generation = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
        receipt = decode(CANONICAL_RECEIPT.read_bytes())
        expected = receipt["spawn_refusal"]["paths"]
        for case, paths in (
            ("omitted offline refusal", {key: value for key, value in expected.items() if key != "offline_fixture"}),
            ("substituted live refusal", {**expected, "external_process": expected["offline_fixture"]}),
            ("extra route", {**expected, "unregistered": expected["offline_fixture"]}),
        ):
            with self.subTest(case=case):
                changed = {**receipt, "spawn_refusal": {"process_starts": 0, "paths": paths}}
                self.assert_rejects_rehashed_receipt(
                    changed, "Q1_CONFORMANCE: invalid retained spawn refusal", generation=generation,
                )

    def test_default_matrix_rejects_transplanted_proof_mixed_selector_and_changed_pin(self):
        generation = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION
        canonical_raw = CANONICAL_RECEIPT.read_bytes()
        old = decode(self.raw)
        for name, change in (
            ("older-proof", {"model": old["successor"]["model"]}),
            ("mixed-selector", {"model": {**decode(canonical_raw)["successor"]["model"],
                                          "result_selector": "urn:rea.slot_result:v2#slot=binary_model&operation=emit"}}),
        ):
            with self.subTest(case=name):
                receipt = decode(canonical_raw)
                receipt["successor"].update(change)
                self.assert_rejects_rehashed_receipt(
                    receipt, "Q1_CONFORMANCE: successor binding differs for model", generation=generation,
                )
        receipt = decode(canonical_raw)
        receipt["exchange_schema_sha256"][successor.REQUEST] = "0" * 64
        self.assert_rejects_rehashed_receipt(
            receipt, "Q1_CONFORMANCE: offline receipt does not bind", generation=generation,
        )
