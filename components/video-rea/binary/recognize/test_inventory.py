# SPDX-License-Identifier: AGPL-3.0-only
"""Read-back and rejecting controls for B1U's offline fixtures."""

import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import mock_open, patch

from binary.recognize import (
    InventoryError,
    assess_live_admission,
    inventory_fixture,
    round_trip_fixture,
    verify_fixture_export,
    verify_inventory,
)
from binary.recognize.fixture_format import MAX_ARCHIVE_BYTES, parse_archive

FAMILY_ROOT = Path(__file__).resolve().parents[1]
# Expected values and occurrences are authored independently of the reader.
EXPECTED = {
    "godot": (
        "fixture-pck-v1",
        [("room", b"ROOM", "text", "ROOM"), ("width", b"7", "unsigned_integer", 7),
         ("tail", b"G-?\n", None, None)],
        ["room", "width", "room"],
        [b"G-?\n"],
    ),
    "unity": (
        "fixture-bundle-v1",
        [("atlas", b"SPRIT", "text", "SPRIT"), ("gap", b"xyz", None, None),
         ("count", b"12", "unsigned_integer", 12), ("tail", b"U?\n", None, None)],
        ["count", "atlas", "count"],
        [b"xyz", b"U?\n"],
    ),
    "unreal": (
        "fixture-pak-v1",
        [("level", b"42", "unsigned_integer", 42), ("mesh", b"MESH", "text", "MESH"),
         ("gap", b"ab", None, None), ("tail", b"R?\n", None, None)],
        ["mesh", "level", "mesh", "mesh"],
        [b"abR?\n"],
    ),
}


def fixture_bytes(family):
    return (FAMILY_ROOT / family / "family.fixture").read_bytes()


def reference_read(raw):
    """Read from an independent stream cursor and preserve all opaque bytes."""
    stream = BytesIO(raw)
    signature = stream.readline().decode("ascii").split()
    origin = stream.readline().decode("ascii").strip()
    declarations = []
    for line in stream:
        if line.startswith(b"OCC:"):
            occurrences = line[4:].decode("ascii").strip().split(",")
            break
        kind, name, length = line.decode("ascii").split(":")
        declarations.append((kind, name, int(length)))
    else:
        raise AssertionError("missing occurrence declaration")
    if stream.readline() != b"--\n":
        raise AssertionError("missing end of index")
    body_offset = stream.tell()
    members = []
    for kind, name, length in declarations:
        start = stream.tell()
        data = stream.read(length)
        if len(data) != length:
            raise AssertionError("truncated member")
        members.append((kind, name, start, data))
    if stream.read():
        raise AssertionError("surplus payload")
    return signature, origin, body_offset, members, occurrences


class FixtureInventoryTests(unittest.TestCase):
    def assert_refused(self, code, check, *args):
        with self.assertRaises(InventoryError) as error:
            check(*args)
        self.assertEqual(error.exception.code, code)

    def assert_reopened_span(self, raw, span, offset, payload):
        self.assertEqual(span, {
            "offset": offset,
            "length": len(payload),
            "sha256": sha256(payload).hexdigest(),
        })
        self.assertEqual(raw[offset:offset + len(payload)], payload)

    def test_all_family_inventories_reopen_exact_ranges_occurrences_and_typed_facts(self):
        for family, (variant, members, sequence, opaque_runs) in EXPECTED.items():
            with self.subTest(family=family):
                raw = fixture_bytes(family)
                signature, origin, body, reopened, uses = reference_read(raw)
                self.assertEqual(signature, ["REA-FIXTURE", family, variant])
                self.assertEqual(origin, "origin=fixture")
                self.assertEqual(uses, sequence)
                self.assertEqual([(name, data) for _, name, _, data in reopened],
                                 [(name, data) for name, data, _, _ in members])

                receipt = inventory_fixture(family)
                verify_inventory(family, receipt)
                self.assertEqual(receipt, inventory_fixture(family))
                self.assertEqual(receipt["profile"], "offline_fixture")
                self.assertEqual(receipt["origin"], "fixture")
                self.assertIs(receipt["promotion"], False)
                self.assertEqual((receipt["family"], receipt["variant"]), (family, variant))
                digest = sha256(raw).hexdigest()
                self.assertEqual(receipt["artifact_sha256"], digest)
                self.assertEqual(len(receipt["ranges"]), len(members) + 1)
                index, *ranges = receipt["ranges"]
                self.assertIsNone(index["member_id"])
                self.assertEqual(index["state"], "selected")
                self.assert_reopened_span(raw, index["range"], 0, raw[:body])
                expected_ranges = {}
                expected_facts = []
                for row, (_, name, offset, data), (_, _, fact_type, value) in zip(
                    ranges, reopened, members, strict=True
                ):
                    self.assertEqual(row["member_id"], name)
                    self.assert_reopened_span(raw, row["range"], offset, data)
                    expected_ranges[name] = row["range"]
                    if fact_type is None:
                        self.assertEqual(row["state"], "opaque")
                        self.assertTrue(row["reason"])
                    else:
                        self.assertEqual(row["state"], "selected")
                        self.assertIsNone(row["reason"])
                        expected_facts.append({
                            "artifact_sha256": digest,
                            "member_id": name,
                            "range": row["range"],
                            "type": fact_type,
                            "value": value,
                        })
                self.assertEqual(receipt["typed_facts"], expected_facts)
                self.assertEqual(receipt["occurrences"], [
                    {"sequence": seq, "member_id": name, "range": expected_ranges[name]}
                    for seq, name in enumerate(sequence)
                ])
                self.assertEqual(len(receipt["residuals"]), len(opaque_runs))
                for residual, opaque in zip(receipt["residuals"], opaque_runs, strict=True):
                    self.assertEqual(residual["kind"], "undecoded_range")
                    self.assertTrue(residual["reason"])
                    self.assert_reopened_span(raw, residual["range"], raw.index(opaque, body), opaque)
                opaque_size = sum(map(len, opaque_runs))
                self.assertEqual(receipt["coverage"], {
                    "status": "partial",
                    "byte_size": len(raw),
                    "selected_bytes": len(raw) - opaque_size,
                    "opaque_bytes": opaque_size,
                })

    def test_round_trip_is_accepted_by_independent_reader_and_export_matches(self):
        for family, (_, members, _, _) in EXPECTED.items():
            with self.subTest(family=family):
                raw = fixture_bytes(family)
                receipt = inventory_fixture(family)
                rebuilt = round_trip_fixture(family, receipt)
                self.assertEqual(reference_read(rebuilt), reference_read(raw))
                self.assertEqual(rebuilt, raw)
                for name, payload, fact_type, _ in members:
                    if fact_type is not None:
                        verify_fixture_export(family, receipt, name, payload)

    def test_decoy_family_refused_even_with_same_layout_and_spoofed_id(self):
        decoy = fixture_bytes("unity").replace(b"unity", b"godot", 1)
        self.assert_refused("family_mismatch", parse_archive, decoy, "godot", "fixture-pck-v1")
        self.assert_refused("family_mismatch", verify_inventory, "godot", inventory_fixture("unity"))
        self.assert_refused("unknown_fixture", inventory_fixture, "../unity/family.fixture")
        with patch("binary.recognize.inventory.Path.open", mock_open(read_data=decoy)):
            self.assert_refused("fixture_pin_mismatch", inventory_fixture, "godot")

    def test_swapped_chunk_or_repacked_index_is_refused(self):
        receipt = inventory_fixture("godot")
        receipt["ranges"][1], receipt["ranges"][2] = receipt["ranges"][2], receipt["ranges"][1]
        self.assert_refused("range_mismatch", verify_inventory, "godot", receipt)
        raw = fixture_bytes("godot")
        for changed in (
            raw.replace(b"ROOM7G-?", b"7ROOMG-?"),
            raw.replace(b"ROOM", b"FOAM"),
        ):
            with self.subTest(changed=changed):
                with patch("binary.recognize.inventory.Path.open", mock_open(read_data=changed)):
                    self.assert_refused("fixture_pin_mismatch", inventory_fixture, "godot")

    def test_omitted_repeat_is_refused_even_after_sequence_numbers_are_repaired(self):
        receipt = inventory_fixture("unreal")
        receipt["occurrences"].pop(2)
        for sequence, occurrence in enumerate(receipt["occurrences"]):
            occurrence["sequence"] = sequence
        self.assert_refused("occurrence_mismatch", verify_inventory, "unreal", receipt)
        self.assert_refused("occurrence_mismatch", round_trip_fixture, "unreal", receipt)

    def test_fake_or_opaque_export_is_refused(self):
        receipt = inventory_fixture("godot")
        self.assert_refused("export_mismatch", verify_fixture_export, "godot", receipt, "room", b"MESH")
        self.assert_refused("opaque_export", verify_fixture_export, "godot", receipt, "tail", b"G-?\n")
        self.assert_refused("unknown_export", verify_fixture_export, "godot", receipt, "absent", b"ROOM")

    def test_dropped_residual_and_promoted_opaque_coverage_are_refused(self):
        receipt = inventory_fixture("unity")
        receipt["residuals"].pop()
        self.assert_refused("residual_mismatch", verify_inventory, "unity", receipt)
        receipt = inventory_fixture("unreal")
        receipt["coverage"]["status"] = "complete"
        self.assert_refused("coverage_mismatch", verify_inventory, "unreal", receipt)

    def test_typed_facts_reject_cross_fixture_and_fake_values(self):
        receipt = inventory_fixture("godot")
        receipt["typed_facts"][0]["artifact_sha256"] = inventory_fixture("unity")["artifact_sha256"]
        self.assert_refused("typed_fact_mismatch", verify_inventory, "godot", receipt)
        receipt = inventory_fixture("godot")
        receipt["typed_facts"][1]["value"] = "7"
        self.assert_refused("typed_fact_mismatch", verify_inventory, "godot", receipt)

    def test_fixture_scope_and_closed_fields_are_enforced(self):
        receipt = inventory_fixture("godot")
        receipt["promotion"] = True
        self.assert_refused("fixture_scope_mismatch", verify_inventory, "godot", receipt)
        receipt = inventory_fixture("godot")
        receipt["ranges"][0]["range"]["offset"] = False
        self.assert_refused("range_mismatch", verify_inventory, "godot", receipt)
        receipt["fixture_only"] = True
        self.assert_refused("malformed_inventory", verify_inventory, "godot", receipt)

    def test_bounded_malformed_indices_ranges_and_payloads_are_refused(self):
        raw = fixture_bytes("godot")
        cases = (
            ("malformed_index", raw.replace(b"origin=fixture", b"origin=private")),
            ("malformed_member", raw.replace(b"T:room:4", b"T:room:04")),
            ("malformed_member", raw.replace(b"O:tail:4", b"X:tail:4")),
            ("duplicate_member", raw.replace(b"O:tail:4", b"O:room:4")),
            ("member_range", raw.replace(b"O:tail:4", b"O:tail:4000")),
            ("member_range", raw[:-1]),
            ("member_range", raw + b"padding"),
            ("unknown_occurrence", raw.replace(b"room,width,room", b"room,other,room")),
            ("invalid_unsigned", raw.replace(b"ROOM7", b"ROOMx")),
            ("invalid_text", raw.replace(b"ROOM", b"\x00OOM")),
            ("fixture_size", raw.ljust(MAX_ARCHIVE_BYTES + 1, b"x")),
        )
        for code, altered in cases:
            with self.subTest(code=code):
                self.assert_refused(code, parse_archive, altered, "godot", "fixture-pck-v1")


class AdmissionTests(unittest.TestCase):
    def test_exact_live_routes_park_with_applicable_receipts_absent(self):
        routes = (
            ("binary_ingest", "load", {"U6", "U15"}),
            ("binary_lift", "decode", {"U6", "U7", "U15"}),
            ("binary_lift", "lift", {"U6", "U7", "U8", "U15"}),
            ("binary_lift", "opt", {"U6", "U7", "U8", "U15"}),
            ("binary_lift", "eval", {"U6", "U7", "U8", "U15"}),
            ("binary_model", "model", {"U6", "U7", "U8", "U10", "U15"}),
            ("binary_model", "emit", {"U6", "U7", "U8", "U10", "U15"}),
        )
        unit_gates = {"U6", "U7", "U8", "U10", "U15"}
        for role, operation, required in routes:
            for origin in ("private", "fixture"):
                with self.subTest(operation=operation, origin=origin):
                    result = assess_live_admission(role, operation, "external_process", origin)
                    self.assertEqual(result["status"], "LIVE_EXECUTION_PARKED")
                    self.assertIs(result["promotion"], False)
                    self.assertEqual(result["reason"], "offline_fixture_only")
                    self.assertEqual(unit_gates & result["gates"].keys(), required)
                    for gate in (
                        "U0 offline closure", "U0 image digest", "U1a manifest digest",
                        "U1a vector digest", "RF-Q live host admission", "MAIN enrolment",
                        "Tools T03", "Tools T05", "Tools T06",
                        "independent exact-operation retained readback",
                    ):
                        self.assertEqual(result["gates"][gate], "AUSENTE")

    def test_fabricated_live_pins_cannot_clear_hold_or_admission(self):
        route = ("binary_model", "model", "external_process", "private")
        dependencies = ("llvm_seed", "sleigh_icicle", "busybox", "optional_capability",
                        "physical", "capture")
        absent = assess_live_admission(*route, dependencies=dependencies)
        supplied = {gate: b'{"status":"PASS"}' for gate in absent["gates"]}
        result = assess_live_admission(*route, dependencies=dependencies, evidence=supplied)
        self.assertEqual(result, absent)
        self.assertEqual(result["status"], "LIVE_EXECUTION_PARKED")
        for gate in (
            "H-SEED", "H-15", "H-BB", "H-EXT", "D-TORO-STANDBY-NO-CONNECTION",
            "owner-approved C7 path binding", "production re.codefacts/v1 schema and pins",
        ):
            self.assertEqual(result["gates"][gate], "AUSENTE")

    def test_pinned_evidence_matches_only_its_exact_route_and_never_dispatches(self):
        route = ("binary_model", "model", "external_process", "fixture")
        gate = "U15"
        payload = b"B1U synthetic receipt pin test"
        with patch("binary.recognize.admission._FROZEN_PINS",
                   {(route, gate): sha256(payload).hexdigest()}):
            matching = assess_live_admission(*route, evidence={gate: payload})
            changed = assess_live_admission(*route, evidence={gate: payload + b"!"})
            foreign = assess_live_admission(
                "binary_model", "emit", "external_process", "fixture", evidence={gate: payload}
            )
        self.assertEqual(matching["gates"][gate], "PIN_MATCH")
        self.assertEqual(changed["gates"][gate], "PIN_MISMATCH")
        self.assertEqual(foreign["gates"][gate], "AUSENTE")
        for result in (matching, changed, foreign):
            self.assertEqual(result["status"], "LIVE_EXECUTION_PARKED")
            self.assertIs(result["promotion"], False)
            self.assertEqual(result["gates"]["RF-Q live host admission"], "AUSENTE")

    def test_substituted_roles_operations_profiles_and_origins_refuse(self):
        for route in (
            ("binary_ingest", "model", "external_process", "private"),
            ("binary_lift", "binary_lift", "external_process", "fixture"),
            ("binary_ingest", "load", "offline_fixture", "fixture"),
            ("binary_model", "model", "external_process", "unverified"),
        ):
            with self.subTest(route=route):
                result = assess_live_admission(*route)
                self.assertEqual(result["status"], "LIVE_EXECUTION_PARKED")
                self.assertEqual(result["reason"], "unrecognized_exact_route")
