# SPDX-License-Identifier: AGPL-3.0-only
"""Retained fixture lineage and adverse claims on the same source archive."""

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch

from factory.re_factory.kernel.profiles import canonical_s, decode_json
from slot_host.projections.schema import digest as profile_r_digest

from . import (
    FactAdmissionError,
    admit_fixture_facts,
    assess_live_fact_admission,
    project_fixture_fact_lineage,
    reopen_fixture_facts,
    verify_fixture_admission_receipt,
    verify_fixture_fact_lineage,
)
from .test_codefacts import _B2, _B2_SOURCE, _RECEIPT_PINS, _family_sources, _format_sources


_OPERATIONS = ("container_walk", "game_assets_list", "game_assets_export")
_EQUAL_CASE = "equal-content"
_EQUAL_EXPORT_RECEIPT = Path(_B2.__file__).with_name("equal-content.receipt.json")
_EQUAL_EXPORT_PIN = "9a3f40c6bc27d6a4c9f62229d0a57527ae04dbd309a38a53c6791db59a22d64f"
_EQUAL_RECEIPT_PIN = "5d49295cc2e737bb26533f97d53604d36fa4d2facb34f77b374cbdc2ea52a444"
_EQUAL_LINEAGE_PIN = "39150ffbdf32c3c949c9b03af0f722ddf3a61d80e556c9d7d67bd564c279368a"
_EQUAL_SOURCE_PIN = "fc3a07a9abffb8e1b915058f90aa916028051f8582a0abf33d7bb8c955fe9436"
_RETAINED_REVISION = "b9a5b3d092cd82426a26dac95dc7e284e62394cb"
_EQUAL_REVISION = "c2f24a9cfd966e436ccdf6a5e8a78639b3ff0afa"


def _pin(raw):
    return sha256(raw).hexdigest()


def _digest(record):
    return _pin(canonical_s(record))


def _seal(family, sources, receipt_pin):
    proposal = reopen_fixture_facts(family, sources)
    receipt = admit_fixture_facts(family, sources, proposal)
    return (family, sources, proposal), {
        "receipt_bytes": canonical_s(receipt),
        "receipt_sha256": receipt_pin,
    }


def _equal_inputs(*, verify_committed=False):
    raw = _EQUAL_EXPORT_RECEIPT.read_bytes()
    if _pin(raw) != _EQUAL_EXPORT_PIN:
        raise AssertionError("equal-content export receipt differs from the committed pin")
    if verify_committed:
        checkout = Path(__file__).resolve().parents[5]
        relative = _EQUAL_EXPORT_RECEIPT.relative_to(checkout)
        committed = subprocess.check_output(["git", "show", f"HEAD:{relative}"], cwd=checkout)
        if raw != committed:
            raise AssertionError("equal-content export receipt differs from the committed bytes")
    sources = {
        "container_walk": _B2.run_format("container_walk", fixture_case=_EQUAL_CASE),
        "game_assets_list": _B2.run_format("game_assets_list", fixture_case=_EQUAL_CASE),
        "game_assets_export": decode_json(raw, profile="S"),
    }
    return _seal("b2uf", sources, _EQUAL_RECEIPT_PIN)


def _reopen_at_revision(revision, sources):
    checkout = Path(__file__).resolve().parents[5]
    adapter = Path(_B2.__file__).relative_to(checkout).parent
    files = ["fixture_format.py", "format_reference.py", "retained-format.fixture.json"]
    if revision == _EQUAL_REVISION:
        files.append("equal-content.fixture.json")
    with TemporaryDirectory() as directory:
        for name in files:
            raw = subprocess.check_output(["git", "show", f"{revision}:{adapter / name}"], cwd=checkout)
            Path(directory, name).write_bytes(raw)
        package = ModuleType("historical_b2_fixture")
        package.__path__ = [directory]
        with patch.dict(sys.modules, {package.__name__: package}):
            reader = import_module(f"{package.__name__}.fixture_format")
            return {operation: reader.reopen_format(operation, report) for operation, report in sources.items()}


class FixtureLineageTests(unittest.TestCase):
    def assert_refuses(self, code, operation, *args, **kwargs):
        with self.assertRaises(FactAdmissionError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def assert_readback(self, inputs, admission):
        lineage = project_fixture_fact_lineage(*inputs, **admission)
        raw = canonical_s(lineage)
        self.assertEqual(
            verify_fixture_fact_lineage(*inputs, **admission, lineage_bytes=raw,
                                        lineage_sha256=_pin(raw)),
            lineage,
        )
        return lineage

    def assert_rehashed_claim_refused(self, inputs, admission, claim):
        raw = canonical_s(claim)
        self.assert_refuses(
            "fixture_lineage_mismatch", verify_fixture_fact_lineage, *inputs, **admission,
            lineage_bytes=raw, lineage_sha256=_pin(raw),
        )

    def test_b1_lineage_binds_facts_to_admitted_job_and_extents(self):
        for family in ("godot", "unity", "unreal"):
            with self.subTest(family=family):
                sources = _family_sources(family)
                inputs, admission = _seal(family, sources, _RECEIPT_PINS[family])
                lineage = self.assert_readback(inputs, admission)
                inventory = sources["inventory"]
                artifact = inventory["artifact_sha256"]
                self.assertEqual(lineage["schema"], "re.codefacts.fixture_fact_lineage/v1")
                self.assertEqual(lineage["fixture_admission_sha256"], _RECEIPT_PINS[family])
                self.assertEqual(lineage["job"], inputs[2]["job"])
                self.assertEqual(lineage["job_sha256"], _digest(lineage["job"]))
                self.assertEqual(lineage["job"]["parents"], {"inventory": _digest(inventory)})
                self.assertEqual(lineage["evidence_sources"], [artifact])
                self.assertEqual(lineage["independent_evidence"], "AUSENTE")
                self.assertEqual(lineage["operation_receipts"], {})
                expected = inventory["typed_facts"]
                self.assertTrue(expected)
                for row, fact in zip(lineage["typed_facts"], expected, strict=True):
                    bound = {
                        "job_sha256": lineage["job_sha256"], "artifact_sha256": artifact,
                        "member": fact["member_id"], "range": fact["range"], "type": fact["type"],
                        "value": fact["value"], "confidence_class": "Observed",
                    }
                    self.assertEqual(row, {**bound, "fact_sha256": _digest(bound)})
                expected_order = [
                    (row["sequence"], row["member_id"], row["range"])
                    for row in inventory["occurrences"]
                ]
                self.assertEqual(
                    [(row["sequence"], row["member"], row["range"]) for row in lineage["occurrences"]],
                    expected_order,
                )

    def assert_b2_operations(self, inputs, lineage, source_pin):
        sources = inputs[1]
        receipts = lineage["operation_receipts"]
        self.assertEqual(set(receipts), set(_OPERATIONS))
        self.assertEqual({row["source_sha256"] for row in receipts.values()}, {source_pin})
        self.assertEqual(len({row["inventory_sha256"] for row in receipts.values()}), 1)
        for operation in _OPERATIONS:
            self.assertEqual(receipts[operation]["operation_id"], operation)
            self.assertEqual(receipts[operation], sources[operation]["receipt"])
            self.assertEqual(lineage["job"]["parents"][operation], _digest(sources[operation]))
        self.assertEqual(receipts["game_assets_export"]["round_trip_sha256"], source_pin)
        self.assertEqual(lineage["evidence_sources"], [source_pin])
        self.assertEqual(lineage["independent_evidence"], "AUSENTE")

    def test_legacy_retained_b2uf_uses_the_same_lineage_reader(self):
        inputs, admission = _seal("b2uf", _format_sources(), _RECEIPT_PINS["b2uf"])
        lineage = self.assert_readback(inputs, admission)
        self.assert_b2_operations(inputs, lineage, _B2_SOURCE)

    def test_declared_producer_reopens_each_pinned_witness_from_its_revision(self):
        for sources, revision in ((_format_sources(), _RETAINED_REVISION),
                                  (_equal_inputs()[0][1], _EQUAL_REVISION)):
            with self.subTest(revision=revision):
                proposal = reopen_fixture_facts("b2uf", sources)
                producer = proposal["codefacts"]["producer"]
                self.assertEqual(producer["revision"], revision)
                self.assertEqual(_reopen_at_revision(producer["revision"], sources),
                                 {operation: report["receipt"] for operation, report in sources.items()})

    def test_equal_content_refuses_historical_producer_even_after_rehashing(self):
        inputs, _ = _equal_inputs()
        family, sources, proposal = inputs
        receipt = admit_fixture_facts(*inputs)
        with self.assertRaises(ValueError):
            _reopen_at_revision(_RETAINED_REVISION, sources)
        proposal["codefacts"]["producer"]["revision"] = _RETAINED_REVISION
        receipt.update(codefacts_sha256=_digest(proposal["codefacts"]), projection_sha256=_digest(proposal))
        raw = canonical_s(receipt)
        self.assert_refuses("codefacts_mismatch", verify_fixture_admission_receipt, family, sources, proposal,
                            receipt_bytes=raw, receipt_sha256=_pin(raw))

    def test_equal_content_preserves_sibling_extents_and_each_occurrence(self):
        inputs, admission = _equal_inputs(verify_committed=True)
        receipt = verify_fixture_admission_receipt(*inputs, **admission)
        self.assertEqual((receipt["status"], receipt["rc"]), ("OK", 0))
        self.assertEqual((receipt["origin"], receipt["profile"]), ("fixture", "offline_fixture"))
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["artifact_sha256"], _EQUAL_SOURCE_PIN)
        self.assertEqual(_pin(admission["receipt_bytes"]), _EQUAL_RECEIPT_PIN)
        lineage = self.assert_readback(inputs, admission)
        self.assertEqual(_digest(lineage), _EQUAL_LINEAGE_PIN)
        self.assert_b2_operations(inputs, lineage, _EQUAL_SOURCE_PIN)
        archive = bytes.fromhex(inputs[1]["game_assets_export"]["result"]["export"]["archive_hex"])
        self.assertEqual(_pin(archive), _EQUAL_SOURCE_PIN)
        self.assertEqual(archive[27:35], archive[38:46])
        content_pin = _pin(archive[27:35])
        for row, (member, offset) in zip(lineage["typed_facts"], ((0, 27), (2, 38)), strict=True):
            bound = {
                "job_sha256": lineage["job_sha256"], "artifact_sha256": _EQUAL_SOURCE_PIN,
                "member": member, "range": {"offset": offset, "length": 8, "sha256": content_pin},
                "type": "asset_sha256", "value": content_pin, "confidence_class": "Derived",
            }
            self.assertEqual(row, {**bound, "fact_sha256": _digest(bound)})
        first, second = lineage["typed_facts"]
        self.assertNotEqual(first["fact_sha256"], second["fact_sha256"])
        occurrences = lineage["occurrences"]
        self.assertEqual(
            [(row["sequence"], row["member"], row["range"]["offset"]) for row in occurrences],
            [(0, 0, 27), (1, 2, 38), (2, 1, 35), (3, 0, 27), (4, 2, 38), (5, 3, 46), (6, 0, 27)],
        )
        self.assertEqual(len({row["occurrence_sha256"] for row in occurrences}), len(occurrences))
        for row in occurrences:
            span = row["range"]
            self.assertEqual(span["sha256"], _pin(archive[span["offset"]:span["offset"] + span["length"]]))
            self.assertEqual(row["job_sha256"], lineage["job_sha256"])
            self.assertEqual(row["artifact_sha256"], _EQUAL_SOURCE_PIN)
            bound = {key: value for key, value in row.items() if key != "occurrence_sha256"}
            self.assertEqual(row["occurrence_sha256"], _digest(bound))
        self.assertEqual(lineage["coverage"], {"examined": 43, "total": 50})
        self.assertEqual(
            [(row["kind"], row["source_sha256"], row["range"]["offset"], row["range"]["length"])
             for row in lineage["residuals"]],
            [("undecoded_range", _EQUAL_SOURCE_PIN, 35, 3),
             ("undecoded_range", _EQUAL_SOURCE_PIN, 46, 4)],
        )

    def test_rehashed_operations_or_occurrences_cannot_become_evidence_sources(self):
        inputs, admission = _equal_inputs()
        admitted = project_fixture_fact_lineage(*inputs, **admission)
        promoted_receipts = [_digest(row) for row in admitted["operation_receipts"].values()]
        promoted_occurrences = [admitted["occurrences"][i]["occurrence_sha256"] for i in (0, 3, 6)]
        for label, promoted in (("operations", promoted_receipts), ("occurrences", promoted_occurrences)):
            with self.subTest(label=label):
                self.assert_rehashed_claim_refused(inputs, admission, {
                    **admitted, "evidence_sources": admitted["evidence_sources"] + promoted,
                })
                self.assert_rehashed_claim_refused(inputs, admission, {
                    **admitted, "independent_evidence": promoted,
                })

    def test_rehashed_fact_cannot_move_to_byte_identical_sibling(self):
        inputs, admission = _equal_inputs()
        lineage = project_fixture_fact_lineage(*inputs, **admission)
        first, second = lineage["typed_facts"]
        self.assertEqual(first["range"]["sha256"], second["range"]["sha256"])
        for member in (first["member"], second["member"]):
            with self.subTest(member=member):
                moved = {key: value for key, value in first.items() if key != "fact_sha256"}
                moved.update(member=member, range=second["range"])
                claim = {**lineage, "typed_facts": [{**moved, "fact_sha256": _digest(moved)}, second]}
                self.assert_rehashed_claim_refused(inputs, admission, claim)

    def test_rehashed_occurrences_preserve_repeats_and_sibling_identity(self):
        inputs, admission = _equal_inputs()
        lineage = project_fixture_fact_lineage(*inputs, **admission)
        remaining = lineage["occurrences"][:3] + lineage["occurrences"][4:]
        claim = {**lineage, "occurrences": []}
        for i, row in enumerate(remaining):
            renumbered = {key: value for key, value in row.items() if key != "occurrence_sha256"}
            renumbered["sequence"] = i
            claim["occurrences"].append({**renumbered, "occurrence_sha256": _digest(renumbered)})
        self.assert_rehashed_claim_refused(inputs, admission, claim)

        # A repeated occurrence is still distinct from a byte-identical sibling.
        claim = deepcopy(lineage)
        occurrence = claim["occurrences"][3]
        del occurrence["occurrence_sha256"]
        occurrence.update(member=2, range=claim["occurrences"][1]["range"])
        occurrence["occurrence_sha256"] = _digest(occurrence)
        self.assert_rehashed_claim_refused(inputs, admission, claim)

    def test_rehashed_opaque_claim_and_dropped_residual_are_refused(self):
        inputs, admission = _equal_inputs()
        lineage = project_fixture_fact_lineage(*inputs, **admission)
        opaque = lineage["residuals"][0]["range"]
        fact = {
            "job_sha256": lineage["job_sha256"], "artifact_sha256": _EQUAL_SOURCE_PIN,
            "member": 1, "range": opaque, "type": "asset_sha256", "value": opaque["sha256"],
            "confidence_class": "Derived",
        }
        self.assert_rehashed_claim_refused(inputs, admission, {
            **lineage, "typed_facts": lineage["typed_facts"] + [{**fact, "fact_sha256": _digest(fact)}],
        })
        self.assert_rehashed_claim_refused(inputs, admission, {
            **lineage, "residuals": lineage["residuals"][1:],
            "coverage": {"examined": 46, "total": 50},
        })

    def test_each_operation_must_reopen_on_the_same_source_archive(self):
        inputs, admission = _equal_inputs()
        family, sources, proposal = inputs
        lineage = self.assert_readback(inputs, admission)
        self.assert_b2_operations(inputs, lineage, _EQUAL_SOURCE_PIN)
        for operation in _OPERATIONS:
            with self.subTest(operation=operation):
                mixed = {**sources, operation: _B2.run_format(operation)}
                self.assert_refuses("b2_source_job_mismatch", project_fixture_fact_lineage,
                                    family, mixed, proposal, **admission)

    def test_rehashed_fake_retained_export_is_refused(self):
        inputs, admission = _equal_inputs()
        family, sources, proposal = inputs
        lineage = self.assert_readback(inputs, admission)
        self.assertEqual(lineage["operation_receipts"]["game_assets_export"]["round_trip_sha256"],
                         _EQUAL_SOURCE_PIN)
        fake = deepcopy(sources["game_assets_export"])
        export = fake["result"]["export"]
        export["artifacts"] = []
        fake["receipt"]["export_sha256"] = profile_r_digest(export)
        self.assert_refuses(
            "b2_retained_format", project_fixture_fact_lineage,
            family, {**sources, "game_assets_export": fake}, proposal, **admission,
        )

    def test_decoy_family_and_unverified_admission_are_refused(self):
        sources = _family_sources("godot")
        inputs, admission = _seal("godot", sources, _RECEIPT_PINS["godot"])
        lineage = self.assert_readback(inputs, admission)
        self.assertEqual(lineage["job"]["family"], "godot")
        self.assert_refuses("b1_inventory", project_fixture_fact_lineage,
                            "unity", sources, inputs[2], **admission)
        self.assert_refuses("fixture_receipt_pin", project_fixture_fact_lineage, *inputs,
                            **{**admission, "receipt_sha256": "0" * 64})
        receipt = admit_fixture_facts(*inputs)
        forged = canonical_s({**receipt, "promotion": True})
        self.assert_refuses("fixture_receipt_mismatch", project_fixture_fact_lineage, *inputs,
                            receipt_bytes=forged, receipt_sha256=_pin(forged))

    def test_lineage_readback_requires_pinned_canonical_bytes_and_admission(self):
        inputs, admission = _equal_inputs()
        lineage = self.assert_readback(inputs, admission)
        raw = canonical_s(lineage)
        self.assert_refuses("fixture_lineage_bytes", verify_fixture_fact_lineage, *inputs, **admission,
                            lineage_bytes=bytearray(raw), lineage_sha256=_pin(raw))
        self.assert_refuses("fixture_lineage_pin", verify_fixture_fact_lineage, *inputs, **admission,
                            lineage_bytes=raw, lineage_sha256="0" * 64)
        self.assert_refuses("fixture_lineage_mismatch", verify_fixture_fact_lineage, *inputs, **admission,
                            lineage_bytes=raw + b"\n", lineage_sha256=_pin(raw + b"\n"))
        self.assert_refuses("fixture_receipt_pin", verify_fixture_fact_lineage, *inputs,
                            **{**admission, "receipt_sha256": "0" * 64},
                            lineage_bytes=raw, lineage_sha256=_pin(raw))

    def test_verified_lineage_cannot_open_live_fact_admission(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected process launch")):
            inputs, admission = _equal_inputs()
            lineage = self.assert_readback(inputs, admission)
            self.assertEqual((lineage["origin"], lineage["profile"]), ("fixture", "offline_fixture"))
            self.assertIs(lineage["promotion"], False)
            self.assert_rehashed_claim_refused(inputs, admission, {
                **lineage, "origin": "private", "profile": "external_process", "promotion": True,
            })
            for job_origin in ("fixture", "private"):
                with self.subTest(job_origin=job_origin):
                    route = ("binary_model", "model", "external_process", job_origin)
                    dependencies = (
                        "llvm_seed", "sleigh_icicle", "busybox", "optional_capability", "physical",
                        "capture",
                    )
                    absent = assess_live_fact_admission(*route, dependencies=dependencies)
                    submitted = assess_live_fact_admission(
                        *route, dependencies=dependencies,
                        evidence=dict.fromkeys(absent["gates"], canonical_s(lineage)),
                    )
                    self.assertEqual(submitted, absent)
                    self.assertEqual(submitted["status"], "LIVE_EXECUTION_PARKED")
                    self.assertEqual(submitted["reason"], "offline_fixture_only")
                    self.assertIs(submitted["promotion"], False)
                    self.assertEqual(set(submitted["gates"].values()), {"AUSENTE"})

