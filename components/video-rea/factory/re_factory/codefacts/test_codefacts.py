# SPDX-License-Identifier: AGPL-3.0-only
"""Positive readback and discriminating controls for B3U."""

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import unittest

from binary.recognize import inventory_fixture
from factory.re_factory.kernel.profiles import canonical_s, load_json
from slot_host.projections.schema import digest as profile_r_digest

from . import (
    FactAdmissionError,
    admit_fixture_facts,
    assess_live_fact_admission,
    reopen_fixture_facts,
    verify_fixture_admission_receipt,
)


_B2 = import_module("slot_host.adapters.craft-anything.fixture_format")
_B2_SOURCE = "78ecce8ea55aa51616851f09ea893a17b654e62def6f05e3ec87031c52bad9be"
# The accepted B3U UNIT_RESULT.json at 9eddb439b pins these receipts.
_RECEIPT_PINS = {
    "godot": "01c7d4cd89dcc4c49a13135c399a1d8128560612163c1d6d430d7f1ed856ba0d",
    "unity": "fb3c43b849e47deb37afb6266cabe35d11d230ba246ce65ee65ddc7bb90bad3e",
    "unreal": "a04d7bbddf8a1ec55af5cf18a431f65199a6ea82baaf21529db8703ff30f7b72",
    "b2uf": "8e576746cb3c810164f2772bcd2f5c1bc3bad5d07cc03d42b343d9fc634b1f8a",
}


def _sha(raw):
    return sha256(raw).hexdigest()


def _digest(record):
    return _sha(canonical_s(record))


def _family_sources(family):
    return {"inventory": inventory_fixture(family)}


def _format_sources():
    retained = Path(_B2.__file__).with_name("retained-format.receipt.json")
    return {
        "container_walk": _B2.run_format("container_walk"),
        "game_assets_list": _B2.run_format("game_assets_list"),
        "game_assets_export": load_json(retained, profile="S"),
    }


class FixtureFactsTests(unittest.TestCase):
    def assert_refused(self, code, check, *args, detail=None, **kwargs):
        with self.assertRaises(FactAdmissionError) as caught:
            check(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        if detail is not None:
            self.assertIn(detail, str(caught.exception))

    def assert_receipt_readback(self, family, sources, proposal, receipt_bytes):
        verified = verify_fixture_admission_receipt(
            family, sources, proposal, receipt_bytes=receipt_bytes, receipt_sha256=_RECEIPT_PINS[family],
        )
        self.assertEqual(canonical_s(verified), receipt_bytes)
        return verified

    def assert_rehashed_proposal_refused(self, family, sources, proposal, receipt, code, detail):
        forged_receipt = {
            **receipt,
            "parents": proposal["job"]["parents"],
            "job_sha256": proposal["job_sha256"],
            "codefacts_sha256": _digest(proposal["codefacts"]),
            "projection_sha256": _digest(proposal),
        }
        forged_bytes = canonical_s(forged_receipt)
        self.assert_refused(
            "fixture_receipt_pin", verify_fixture_admission_receipt, family, sources, proposal,
            receipt_bytes=forged_bytes, receipt_sha256=_RECEIPT_PINS[family],
        )
        # Exercise source validation even when the supplied pin matches the altered bytes.
        self.assert_refused(
            code, verify_fixture_admission_receipt, family, sources, proposal, detail=detail,
            receipt_bytes=forged_bytes, receipt_sha256=_sha(forged_bytes),
        )

    def test_family_ranges_occurrences_types_and_opaque_readback(self):
        cases = (
            ("godot", "fixture-pck-v1", ("room", "width", "room"),
             (("room", "text", "ROOM", b"ROOM"), ("width", "unsigned_integer", 7, b"7")),
             (b"G-?\n",)),
            ("unity", "fixture-bundle-v1", ("count", "atlas", "count"),
             (("atlas", "text", "SPRIT", b"SPRIT"), ("count", "unsigned_integer", 12, b"12")),
             (b"xyz", b"U?\n")),
            ("unreal", "fixture-pak-v1", ("mesh", "level", "mesh", "mesh"),
             (("level", "unsigned_integer", 42, b"42"), ("mesh", "text", "MESH", b"MESH")),
             (b"abR?\n",)),
        )
        binary_root = Path(__file__).resolve().parents[3] / "binary"
        for family, variant, order, facts, opaque in cases:
            with self.subTest(family=family):
                sources = _family_sources(family)
                proposal = reopen_fixture_facts(family, sources)
                retained = canonical_s(admit_fixture_facts(family, sources, proposal))
                receipt = self.assert_receipt_readback(
                    family, _family_sources(family), deepcopy(proposal), retained,
                )
                raw = (binary_root / family / "family.fixture").read_bytes()
                self.assertEqual((receipt["status"], receipt["rc"]), ("OK", 0))
                self.assertEqual((receipt["family"], receipt["variant"]), (family, variant))
                self.assertEqual(receipt["artifact_sha256"], _sha(raw))
                self.assertEqual(receipt["round_trip_sha256"], _sha(raw))
                self.assertEqual(receipt["parents"], {"inventory": _digest(sources["inventory"])})
                self.assertEqual(receipt["job_sha256"], _digest(proposal["job"]))
                self.assertEqual(receipt["projection_sha256"], _digest(proposal))
                self.assertEqual(receipt["codefacts_sha256"], _digest(proposal["codefacts"]))
                self.assertEqual((receipt["origin"], receipt["profile"]), ("fixture", "offline_fixture"))
                self.assertIs(receipt["promotion"], False)
                self.assertEqual(receipt, admit_fixture_facts(family, sources, deepcopy(proposal)))

                cursor = 0
                for row in proposal["ranges"]:
                    self.assertEqual(row["offset"], cursor)
                    cursor += row["length"]
                    self.assertEqual(row["sha256"], _sha(raw[row["offset"]:cursor]))
                self.assertEqual(cursor, len(raw))
                self.assertEqual([row["sequence"] for row in proposal["occurrences"]], list(range(len(order))))
                self.assertEqual(tuple(row["member"] for row in proposal["occurrences"]), order)
                for row, (member, tag, value, payload) in zip(proposal["typed_facts"], facts, strict=True):
                    self.assertEqual((row["member"], row["type"], row["value"]), (member, tag, value))
                    self.assertEqual(row["confidence_class"], "Observed")
                    self.assertEqual((row["job_sha256"], row["artifact_sha256"]),
                                     (receipt["job_sha256"], _sha(raw)))
                    span = row["range"]
                    self.assertEqual(raw[span["offset"]:span["offset"] + span["length"]], payload)
                    self.assertEqual(span["sha256"], _sha(payload))
                    for occurrence in proposal["occurrences"]:
                        if occurrence["member"] == member:
                            self.assertEqual(occurrence["range"], span)

                codefacts = proposal["codefacts"]
                self.assertEqual(codefacts["schema"], "re.codefacts/v1")
                self.assertEqual(codefacts["artifact_sha256"], _sha(raw))
                self.assertEqual(codefacts["coverage"], {
                    "examined": len(raw) - sum(map(len, opaque)), "total": len(raw),
                })
                for row, payload in zip(codefacts["residuals"], opaque, strict=True):
                    self.assertEqual(row["kind"], "undecoded_range")
                    self.assertEqual(row["source_sha256"], _sha(raw))
                    span = row["range"]
                    self.assertEqual(raw[span["offset"]:span["offset"] + span["length"]], payload)
                    self.assertEqual(span["sha256"], _sha(payload))

    def test_persisted_retained_format_round_trip_through_all_three_operations(self):
        sources = _format_sources()
        projection = reopen_fixture_facts("b2uf", sources)
        retained = canonical_s(admit_fixture_facts("b2uf", sources, projection))
        receipt = self.assert_receipt_readback("b2uf", _format_sources(), deepcopy(projection), retained)
        self.assertEqual((receipt["origin"], receipt["profile"]), ("fixture", "offline_fixture"))
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["round_trip_sha256"], _B2_SOURCE)
        self.assertEqual(receipt["parents"], {name: _digest(report) for name, report in sources.items()})
        self.assertEqual(
            [(row["offset"], row["length"], row["kind"]) for row in projection["ranges"]],
            [(0, 21, "metadata"), (21, 8, "asset"), (29, 8, "asset"), (37, 6, "opaque")],
        )
        self.assertEqual(
            [(row["sequence"], row["member"], row["range"]["offset"]) for row in projection["occurrences"]],
            [(0, 0, 21), (1, 1, 29), (2, 0, 21), (3, 2, 37)],
        )
        self.assertEqual(
            [(row["type"], row["value"], row["confidence_class"]) for row in projection["typed_facts"]],
            [("asset_sha256", _sha(b"SCORE=4\n"), "Derived"),
             ("asset_sha256", _sha(b"SPEED=2\n"), "Derived")],
        )
        for row in projection["typed_facts"]:
            self.assertEqual(row["job_sha256"], receipt["job_sha256"])
            self.assertEqual(row["artifact_sha256"], _B2_SOURCE)
        self.assertEqual(projection["codefacts"]["coverage"], {"examined": 37, "total": 43})
        self.assertEqual(projection["codefacts"]["residuals"][0]["range"],
                         {"offset": 37, "length": 6, "sha256": _sha(b"\x00\xffOP\r\n")})

    def test_decoy_family_fails_even_with_valid_input_family(self):
        unity = _family_sources("unity")
        unity_proposal = reopen_fixture_facts("unity", unity)
        self.assert_refused("b1_inventory", admit_fixture_facts, "godot", unity, unity_proposal,
                            detail="family_mismatch")
        fake = deepcopy(unity)
        fake["inventory"]["family"] = "godot"
        fake["inventory"]["variant"] = "fixture-pck-v1"
        self.assert_refused("b1_inventory", admit_fixture_facts, "godot", fake, unity_proposal,
                            detail="fixture_pin_mismatch")

    def test_swapped_same_size_chunks_fail_after_receipt_rehash(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        retained = sources["game_assets_export"]
        export = retained["result"]["export"]
        first, second = export["artifacts"][:2]
        first["data_hex"], second["data_hex"] = second["data_hex"], first["data_hex"]
        retained["receipt"]["export_sha256"] = profile_r_digest(export)
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", sources, proposal,
                            detail="export_artifact_bytes")

    def test_swapped_proposal_ranges_fail(self):
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        proposal["ranges"][1:3] = reversed(proposal["ranges"][1:3])
        self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "godot", sources, proposal,
                            detail="ranges")

    def test_missing_repeat_fails_even_after_renumbering(self):
        sources = _family_sources("unreal")
        proposal = reopen_fixture_facts("unreal", sources)
        del proposal["occurrences"][2]
        proposal["occurrences"][2]["sequence"] = 2
        self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "unreal", sources, proposal,
                            detail="occurrences")

    def test_missing_repeat_in_retained_list_fails_with_rehashed_receipt(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        listing = sources["game_assets_list"]
        listing["result"]["assets"].pop(2)
        listing["receipt"]["asset_list_sha256"] = profile_r_digest(listing["result"]["assets"])
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", sources, proposal,
                            detail="asset_list_occurrences")

    def test_fake_export_fails_even_with_the_pinned_archive_bytes(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        retained = sources["game_assets_export"]
        export = retained["result"]["export"]
        export["artifacts"] = []
        retained["receipt"]["export_sha256"] = profile_r_digest(export)
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", sources, proposal,
                            detail="export_artifact_count")

    def test_repacked_valid_archive_cannot_replace_the_pinned_source(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        export = sources["game_assets_export"]["result"]["export"]
        raw = bytes.fromhex(export["archive_hex"])
        repacked = raw[:21] + raw[29:37] + raw[21:29] + raw[37:]
        inventory = _B2.inventory_archive(repacked)
        walk = sources["container_walk"]
        walk["result"]["inventory"] = inventory
        walk["receipt"]["source_sha256"] = _sha(repacked)
        walk["receipt"]["inventory_sha256"] = profile_r_digest(inventory)
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", sources, proposal,
                            detail="inventory_ranges")

    def test_dropped_residual_fails_with_opaque_extent_still_present(self):
        sources = _family_sources("unreal")
        proposal = reopen_fixture_facts("unreal", sources)
        proposal["codefacts"]["residuals"] = []
        self.assert_refused("codefacts_mismatch", admit_fixture_facts, "unreal", sources, proposal,
                            detail="residuals")
        proposal = reopen_fixture_facts("unreal", sources)
        proposal["codefacts"]["coverage"]["examined"] = proposal["codefacts"]["coverage"]["total"]
        self.assert_refused("codefacts_mismatch", admit_fixture_facts, "unreal", sources, proposal,
                            detail="coverage")

    def test_dropped_retained_residual_fails_after_inventory_rehash(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        retained = sources["game_assets_export"]
        retained["result"]["inventory"]["residuals"] = []
        digest = profile_r_digest(retained["result"]["inventory"])
        retained["result"]["export"]["inventory_sha256"] = digest
        retained["receipt"]["inventory_sha256"] = digest
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", sources, proposal,
                            detail="inventory_residuals")

    def test_foreign_parent_fails_even_if_the_job_and_typed_rows_are_rehashed(self):
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        proposal["job"]["parents"]["inventory"] = _digest(inventory_fixture("unity"))
        proposal["job_sha256"] = _digest(proposal["job"])
        for row in proposal["typed_facts"]:
            row["job_sha256"] = proposal["job_sha256"]
        self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "godot", sources, proposal,
                            detail="job")

    def test_wrong_or_missing_retained_operation_fails(self):
        sources = _format_sources()
        proposal = reopen_fixture_facts("b2uf", sources)
        substituted = deepcopy(sources)
        substituted["game_assets_list"] = sources["container_walk"]
        self.assert_refused("b2_retained_format", admit_fixture_facts, "b2uf", substituted, proposal,
                            detail="fixture_result_fields")
        del sources["game_assets_list"]
        self.assert_refused("source_fields", admit_fixture_facts, "b2uf", sources, proposal)

    def test_bad_tag_confidence_value_and_exact_coordinates_fail(self):
        sources = _family_sources("godot")
        reference = reopen_fixture_facts("godot", sources)
        for field, value in (("type", "unknown"), ("confidence_class", "Inferred"), ("value", True),
                             ("range", {**reference["typed_facts"][0]["range"], "offset": 0})):
            with self.subTest(field=field):
                proposal = deepcopy(reference)
                proposal["typed_facts"][0][field] = value
                self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "godot", sources, proposal,
                                    detail="typed_facts")
        proposal = deepcopy(reference)
        proposal["occurrences"][0]["sequence"] = False
        self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "godot", sources, proposal,
                            detail="occurrences")

    def test_forged_producer_private_origin_and_added_legacy_rows_fail(self):
        sources = _family_sources("godot")
        reference = reopen_fixture_facts("godot", sources)
        proposal = deepcopy(reference)
        proposal["codefacts"]["producer"]["engine"] = "toro"
        self.assert_refused("codefacts_mismatch", admit_fixture_facts, "godot", sources, proposal,
                            detail="producer")
        proposal = deepcopy(reference)
        proposal["job"]["origin"] = "private"
        self.assert_refused("fixture_fact_mismatch", admit_fixture_facts, "godot", sources, proposal,
                            detail="job")
        proposal = deepcopy(reference)
        proposal["codefacts"]["binary_lift"] = {}
        self.assert_refused("codefacts_fields", admit_fixture_facts, "godot", sources, proposal)

    def test_malformed_fixture_proposals_are_rejected(self):
        sources = _family_sources("godot")
        reference = reopen_fixture_facts("godot", sources)
        proposal = deepcopy(reference)
        proposal["codefacts"]["coverage"]["examined"] = 7.0
        self.assert_refused("malformed_proposal", admit_fixture_facts, "godot", sources, proposal)
        proposal = deepcopy(reference)
        proposal["codefacts"] = []
        self.assert_refused("codefacts_fields", admit_fixture_facts, "godot", sources, proposal)

    def test_exact_live_model_stays_parked_for_absent_and_self_issued_evidence(self):
        route = ("binary_model", "model", "external_process", "private")
        dependencies = ("llvm_seed", "sleigh_icicle", "busybox", "optional_capability", "physical", "capture")
        missing = assess_live_fact_admission(*route, dependencies=dependencies)
        self.assertEqual(missing["status"], "LIVE_EXECUTION_PARKED")
        self.assertIs(missing["promotion"], False)
        required = (
            "U0 offline closure", "U0 image digest", "U1a manifest digest", "U1a vector digest",
            "U2/U3 frozen U1a reproduction", "U6", "U7", "U8", "U10", "U15", "RF-Q live host admission",
            "MAIN enrolment", "Tools T03", "Tools T05", "Tools T06", "LocalOpenPolicy", "rea.live_activation/v2",
            "pinned capable provider", "fresh ConformanceReceipt", "independent exact-operation retained readback",
            "production re.codefacts/v1 schema and pins", "independent fact readback",
            "H-SEED", "H-15", "H-BB", "H-EXT", "D-TORO-STANDBY-NO-CONNECTION",
            "admitted C4/C5", "MAIN C6 authority", "owner-approved C7 path binding",
            "complete re.trace/v1 and independent expected_witness",
        )
        for gate in required:
            self.assertEqual(missing["gates"][gate], "AUSENTE")
        forged = {gate: b"self-issued evidence" for gate in missing["gates"]}
        self.assertEqual(missing, assess_live_fact_admission(*route, evidence=forged, dependencies=dependencies))
        self.assertEqual(missing, assess_live_fact_admission(*route[:3], "fixture", dependencies=dependencies))
        wrong_routes = (
            ("binary_model", "emit", "external_process", "private"),
            ("binary_lift", "model", "external_process", "private"),
            ("binary_model", "model", "offline_fixture", "fixture"),
            ("binary_model", "model", "external_process", "unverified"),
        )
        for wrong in wrong_routes:
            refusal = assess_live_fact_admission(*wrong)
            self.assertEqual(refusal["reason"], "unrecognized_exact_route")
            self.assertEqual(refusal["status"], "LIVE_EXECUTION_PARKED")
            self.assertIs(refusal["promotion"], False)

    def test_receipt_requires_raw_bytes_and_independent_pin(self):
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        receipt = admit_fixture_facts("godot", sources, proposal)
        retained = canonical_s(receipt)
        for pin in (None, "", _RECEIPT_PINS["godot"].upper(), _RECEIPT_PINS["unity"]):
            with self.subTest(pin=pin):
                self.assert_refused(
                    "fixture_receipt_pin", verify_fixture_admission_receipt, "godot", sources, proposal,
                    receipt_bytes=retained, receipt_sha256=pin,
                )
        for non_bytes in (receipt, retained.decode("utf-8"), bytearray(retained)):
            with self.subTest(receipt_type=type(non_bytes).__name__):
                self.assert_refused(
                    "fixture_receipt_bytes", verify_fixture_admission_receipt, "godot", sources, proposal,
                    receipt_bytes=non_bytes, receipt_sha256=_RECEIPT_PINS["godot"],
                )

    def test_receipt_rejects_reformatted_bytes_even_with_matching_pin(self):
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        reformatted = b" " + canonical_s(admit_fixture_facts("godot", sources, proposal))
        self.assert_refused(
            "fixture_receipt_mismatch", verify_fixture_admission_receipt, "godot", sources, proposal,
            receipt_bytes=reformatted, receipt_sha256=_sha(reformatted),
        )

    def test_receipt_rejects_valid_different_variant_even_with_its_own_pin(self):
        unity = _family_sources("unity")
        unity_proposal = reopen_fixture_facts("unity", unity)
        foreign = canonical_s(admit_fixture_facts("unity", unity, unity_proposal))
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        self.assert_refused(
            "fixture_receipt_mismatch", verify_fixture_admission_receipt, "godot", sources, proposal,
            receipt_bytes=foreign, receipt_sha256=_RECEIPT_PINS["unity"],
        )
        self.assert_refused(
            "b1_inventory", verify_fixture_admission_receipt, "godot", unity, unity_proposal,
            receipt_bytes=foreign, receipt_sha256=_RECEIPT_PINS["unity"],
        )

    def test_receipt_rejects_rehashed_proposal_missing_a_repeat(self):
        sources = _family_sources("unreal")
        proposal = reopen_fixture_facts("unreal", sources)
        receipt = admit_fixture_facts("unreal", sources, proposal)
        del proposal["occurrences"][2]
        proposal["occurrences"][2]["sequence"] = 2
        self.assert_rehashed_proposal_refused(
            "unreal", sources, proposal, receipt, "fixture_fact_mismatch", "occurrences",
        )

    def test_receipt_rejects_rehashed_proposal_with_swapped_ranges_or_foreign_typed_fact(self):
        sources = _family_sources("godot")
        projection = reopen_fixture_facts("godot", sources)
        receipt = admit_fixture_facts("godot", sources, projection)
        swapped = deepcopy(projection)
        swapped["ranges"][1:3] = reversed(swapped["ranges"][1:3])
        foreign_fact = deepcopy(projection)
        foreign_fact["typed_facts"][0]["job_sha256"] = reopen_fixture_facts(
            "unity", _family_sources("unity"),
        )["job_sha256"]
        for proposal, field in ((swapped, "ranges"), (foreign_fact, "typed_facts")):
            with self.subTest(field=field):
                self.assert_rehashed_proposal_refused(
                    "godot", sources, proposal, receipt, "fixture_fact_mismatch", field,
                )

    def test_receipt_rejects_rehashed_swapped_and_fake_exports(self):
        sources = _format_sources()
        projection = reopen_fixture_facts("b2uf", sources)
        receipt = admit_fixture_facts("b2uf", sources, projection)
        for control in ("export_artifact_binding", "export_artifact_count"):
            with self.subTest(control=control):
                forged_sources = deepcopy(sources)
                report = forged_sources["game_assets_export"]
                export = report["result"]["export"]
                if control == "export_artifact_binding":
                    first, second = export["artifacts"][:2]
                    first["data_hex"], second["data_hex"] = second["data_hex"], first["data_hex"]
                    for artifact in (first, second):
                        artifact["sha256"] = _sha(bytes.fromhex(artifact["data_hex"]))
                else:
                    export["artifacts"] = []
                report["receipt"]["export_sha256"] = profile_r_digest(export)

                proposal = deepcopy(projection)
                proposal["job"]["parents"]["game_assets_export"] = _digest(report)
                proposal["job_sha256"] = _digest(proposal["job"])
                for fact in proposal["typed_facts"]:
                    fact["job_sha256"] = proposal["job_sha256"]
                self.assert_rehashed_proposal_refused(
                    "b2uf", forged_sources, proposal, receipt, "b2_retained_format", control,
                )

    def test_receipt_rejects_rehashed_proposal_with_dropped_residual_and_inflated_coverage(self):
        sources = _family_sources("unreal")
        projection = reopen_fixture_facts("unreal", sources)
        receipt = admit_fixture_facts("unreal", sources, projection)
        for field in ("residuals", "coverage"):
            with self.subTest(field=field):
                proposal = deepcopy(projection)
                codefacts = proposal["codefacts"]
                if field == "residuals":
                    codefacts["residuals"] = []
                else:
                    codefacts["coverage"]["examined"] = codefacts["coverage"]["total"]
                self.assert_rehashed_proposal_refused(
                    "unreal", sources, proposal, receipt, "codefacts_mismatch", field,
                )

    def test_receipt_rejects_live_trace_and_toro_claims(self):
        sources = _family_sources("godot")
        proposal = reopen_fixture_facts("godot", sources)
        receipt = admit_fixture_facts("godot", sources, proposal)
        verified = self.assert_receipt_readback("godot", sources, proposal, canonical_s(receipt))
        gate_names = ("independent fact readback", "U10", "U15",
                      "complete re.trace/v1 and independent expected_witness")
        refusal = assess_live_fact_admission(
            "binary_model", "model", "external_process", "private",
            evidence=dict.fromkeys(gate_names, verified), dependencies=("capture",),
        )
        self.assertEqual(refusal["status"], "LIVE_EXECUTION_PARKED")
        self.assertIs(refusal["promotion"], False)
        self.assertTrue(all(refusal["gates"][name] == "AUSENTE" for name in gate_names))

        for extra in ({"profile": "external_process", "promotion": True},
                      {"trace_complete": True}, {"toro_model": True}):
            with self.subTest(claim=extra):
                forged = canonical_s({**receipt, **extra})
                self.assert_refused(
                    "fixture_receipt_mismatch", verify_fixture_admission_receipt, "godot", sources,
                    proposal, receipt_bytes=forged, receipt_sha256=_sha(forged),
                )


if __name__ == "__main__":
    unittest.main()
