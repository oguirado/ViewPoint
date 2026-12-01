# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture conformance of the static native operation matrix.

The fixture `expected_matrix.tsv` is the independent, per-row transcription of
VISION_SDK_CONTRACT.md:54-70. This module compares the shipped manifest fragment
against it in both directions, then proves that each adverse edit fails on its own
row. `contract_matrix.md` is the pinned byte copy of that span, so the transcription
is checked against the contract text itself and not only against its own labels.
No native operation runs here.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from viewpoint_vision.schemas import native_matrix as nm
from viewpoint_vision.schemas.wire import wire_checks
from viewpoint_vision.wire.outcomes import CONTRACT_VERBS

CHECKOUT = Path(os.environ["U01_CHECKOUT"]).resolve()
TEST_DIR = Path(__file__).resolve().parent
SURFACE = TEST_DIR.parent
FIXTURE_PATH = SURFACE / "fixtures" / "expected_matrix.tsv"
WRAPPER_PATH = TEST_DIR / "run_scoped.sh"
INVENTORY_PATH = (
    CHECKOUT
    / "components"
    / "vision-sdk"
    / "viewpoint_vision"
    / "schemas"
    / "native_matrix"
    / "native_operations.json"
)

COLUMNS = (
    "contract_line",
    "producer",
    "native_name",
    "availability",
    "route_verb",
    "reason",
    "planned_sdk_verb",
)
CONTRACT_FIRST_LINE = 54
CONTRACT_LAST_LINE = 70
CONTRACT_RECORDS = 140
NO_ROUTE = "-"
LIVE_REFUSAL = "U01 native matrix inventory is fixture-only. Live execution is AUSENTE."

# Both pins are fixed here, not read from the tree: the excerpt is verified against
# the second pin, and the first pin names the document the span was taken from.
CONTRACT_DOCUMENT = "VISION_SDK_CONTRACT.md"
CONTRACT_SOURCE_SHA256 = "79386d797b5bf5fd37b3fa339d1433881553dda42963d2f3e0090135e6ab7924"
CONTRACT_EXCERPT_SHA256 = "b21afee636430a377ba892379b09c5ca2e28994eda16a94174753642266442f0"
CONTRACT_SOURCE_BYTES = 47868
CONTRACT_SOURCE_LINES = 193
CONTRACT_EXCERPT_PATH = SURFACE / "fixtures" / "contract_matrix.md"
CONTRACT_SPAN_LINES = CONTRACT_LAST_LINE - CONTRACT_FIRST_LINE + 1
# The shipped fragment and its sealed record digest stay byte for byte as accepted.
INVENTORY_FILE_SHA256 = "f53156a548c8ff230cb111a5a3796cc6998f27f9c4af575d59b020ad3a25f99e"
INVENTORY_RECORDS_SHA256 = "7051bf87a59ca28b104faf4bd2772aa7bfa72ffdb418e2411e4cac4cdff381b1"


def finding(code, key, member=None):
    return {"code": code, "key": key, "member": member}


def document():
    return nm.load(INVENTORY_PATH)


def expected_rows(path=FIXTURE_PATH):
    """Parse and structurally check the labelled fixture rows."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        raise AssertionError("expected_matrix.tsv is empty")
    header = tuple(lines[0].split("\t"))
    if header != COLUMNS:
        raise AssertionError(f"unexpected fixture header {header}")
    rows = []
    for number, line in enumerate(lines[1:], start=2):
        if not line:
            raise AssertionError(f"blank fixture row at line {number}")
        cells = line.split("\t")
        if len(cells) != len(COLUMNS):
            raise AssertionError(f"fixture line {number} has {len(cells)} columns")
        row = dict(zip(COLUMNS, cells))
        row["contract_line"] = int(row["contract_line"])
        rows.append(row)
    return rows


def keyed(records):
    """Map records to their (producer, native_name) key, keeping the first entry."""
    index = {}
    for record in records:
        index.setdefault((record["producer"], record["native_name"]), record)
    return index


def compare(rows, records):
    """Return per-row differences between the labelled fixture and the manifest."""
    found = []
    actual = keyed(records)
    declared = set()
    for row in rows:
        key = (row["producer"], row["native_name"])
        if key in declared:
            found.append(finding("duplicate_native_operation", key))
            continue
        declared.add(key)
        record = actual.get(key)
        if record is None:
            found.append(finding("missing_native_operation", key))
            continue
        if record["availability"] != row["availability"]:
            found.append(finding("availability_mismatch", key))
        if (record["reason"] or NO_ROUTE) != row["reason"]:
            found.append(finding("reason_mismatch", key))
        route = nm.callable_route(record)
        verb = NO_ROUTE if route is None else route["verb"]
        if verb != row["route_verb"]:
            found.append(finding("route_mismatch", key))
    for key in actual:
        if key not in declared:
            found.append(finding("unexpected_native_operation", key))
    return found


def manifest_from_fixture(rows):
    """Build the manifest the labelled rows require, sealed in manifest order."""
    records = sorted(
        (
            {
                "producer": row["producer"],
                "native_name": row["native_name"],
                "availability": row["availability"],
                "reason": row["reason"],
                "route": None,
            }
            for row in rows
        ),
        key=lambda record: (record["producer"], record["native_name"]),
    )
    return {
        "schema": nm.SCHEMA,
        "contract": {"document": "VISION_SDK_CONTRACT.md"},
        "scope": {"kind": "static_inventory"},
        "records": records,
        "inventory_sha256": nm.digest(records),
    }


def mutated(manifest, edit):
    """Return a resealed copy of the manifest with edited records."""
    copy = json.loads(json.dumps(manifest))
    copy["records"] = edit(copy["records"])
    copy["inventory_sha256"] = nm.digest(copy["records"])
    return copy


def dropped(records, producer, native_name):
    return [
        record
        for record in records
        if (record["producer"], record["native_name"]) != (producer, native_name)
    ]


def with_route(records, producer, native_name, route):
    for record in records:
        if (record["producer"], record["native_name"]) == (producer, native_name):
            record["route"] = route
    return records


def finding_keys(found):
    return {item["key"] for item in found}


def finding_codes(found, key):
    return {item["code"] for item in found if item["key"] == key}


def folded(records):
    """Return the case-folded key map a case-insensitive comparison would build."""
    index = {}
    for record in records:
        index.setdefault((record["producer"], record["native_name"].lower()), []).append(record)
    return index


class TestFixtureLabels(unittest.TestCase):
    def test_rows_are_individually_labelled(self):
        rows = expected_rows()
        self.assertEqual(len(rows), CONTRACT_RECORDS)
        for row in rows:
            self.assertGreaterEqual(row["contract_line"], CONTRACT_FIRST_LINE)
            self.assertLessEqual(row["contract_line"], CONTRACT_LAST_LINE)
            self.assertTrue(row["producer"])
            self.assertTrue(row["native_name"])
            self.assertIn(row["availability"], nm.AVAILABILITY)
            self.assertEqual(row["route_verb"], NO_ROUTE)
            self.assertIn(row["reason"], nm.REASONS)

    def test_fixture_keys_are_unique(self):
        rows = expected_rows()
        keys = [(row["producer"], row["native_name"]) for row in rows]
        self.assertEqual(len(set(keys)), len(keys))

    def test_grouped_operations_are_expanded(self):
        index = keyed(document()["records"])
        self.assertEqual(
            {name for producer, name in index if producer == "ve.vmem"},
            {
                "route",
                "answer",
                "get",
                "evidence",
                "last-good",
                "diff-region",
                "seen-defect",
                "check-answer",
                "verify",
                "rollback",
                "ingest",
                "compact",
                "gc",
                "pin",
            },
        )
        self.assertEqual(
            {name for producer, name in index if producer == "ve.vserve"},
            {
                "hello",
                "ping",
                "capabilities",
                "describe",
                "Describe",
                "open_session",
                "close_session",
                "reap",
                "status",
            },
        )

    def test_alias_groups_retain_every_spelling(self):
        index = keyed(document()["records"])
        for producer, names in (
            ("ve.vcore", ("cite-check", "verify-citations", "cite.verify_dir")),
            ("ve.vcore", ("analyze", "pipeline.analyze")),
            ("ve.vserve", ("describe", "Describe")),
            ("ve.serve", ("Start", "Stop", "SizeBytes", "Reap")),
            ("bvqa.adapters", ("mujoco", "mujoco_sim")),
            ("wender.learn.cu_loop", ("run_loop", "cu_loop")),
        ):
            for name in names:
                self.assertIn((producer, name), index, f"{producer}/{name} is missing")
        self.assertIn(("ve.visioncore", "describe"), index)
        self.assertIn(("vision.cli", "stop"), index)
        self.assertIn(("wender.session_registry", "stop"), index)


class TestProductCatalogue(unittest.TestCase):
    def test_the_default_inventory_path_is_the_shipped_fragment(self):
        self.assertEqual(nm.INVENTORY_PATH, INVENTORY_PATH)
        self.assertEqual(nm.load()["inventory_sha256"], document()["inventory_sha256"])
        self.assertEqual(
            hashlib.sha256(INVENTORY_PATH.read_bytes()).hexdigest(), INVENTORY_FILE_SHA256
        )
        self.assertEqual(document()["inventory_sha256"], INVENTORY_RECORDS_SHA256)

    def test_fragment_has_no_findings(self):
        self.assertEqual(nm.findings(json.loads(json.dumps(document()))), [])

    def test_digest_recomputes_in_manifest_order(self):
        manifest = document()
        records = manifest["records"]
        self.assertEqual(manifest["inventory_sha256"], nm.digest(records))
        self.assertEqual(
            [(record["producer"], record["native_name"]) for record in records],
            sorted((record["producer"], record["native_name"]) for record in records),
        )

    def test_no_operation_is_ready(self):
        manifest = document()
        for record in manifest["records"]:
            self.assertNotEqual(record["availability"], "ready")
            self.assertIsNone(record["route"])
            self.assertIsNone(nm.callable_route(record))
            self.assertIn(record["reason"], nm.REASONS)

    def test_resolve_returns_the_recorded_disposition(self):
        manifest = document()
        self.assertEqual(
            nm.resolve("ve.vmem", "ingest", manifest),
            {
                "producer": "ve.vmem",
                "native_name": "ingest",
                "availability": "policy_denied",
                "reason": "memory_store_write_not_granted",
                "route": None,
            },
        )
        self.assertIsNone(nm.resolve("ve.vcore", "pack", manifest)["route"])

    def test_resolve_of_an_unlisted_name_is_unmapped(self):
        manifest = document()
        for producer, name in (
            ("ve.vcore", "verify_citations"),
            ("ve.vserve", "DESCRIBE"),
            ("ve.memory", "answer"),
        ):
            record = nm.resolve(producer, name, manifest)
            self.assertEqual(record["availability"], "unavailable")
            self.assertEqual(record["reason"], nm.UNMAPPED_REASON)
            self.assertIsNone(record["route"])


class TestManifestAgainstFixture(unittest.TestCase):
    def test_complete_keyed_set_matches(self):
        rows = expected_rows()
        records = document()["records"]
        self.assertEqual(compare(rows, records), [])
        self.assertEqual(len(rows), len(records))

    def test_direct_daemon_calls_stay_unavailable(self):
        rows = expected_rows()
        index = keyed(document()["records"])
        daemon = {name for producer, name in index if producer == "ve.vserve"}
        self.assertEqual(len(daemon), 9)
        for name in daemon:
            record = index[("ve.vserve", name)]
            self.assertEqual(record["availability"], "unavailable")
            self.assertEqual(record["reason"], "pooled_route_requires_in_process_ve")
            self.assertIsNone(record["route"])
        for row in rows:
            if row["producer"] == "ve.vserve":
                self.assertEqual(row["reason"], "pooled_route_requires_in_process_ve")

    def test_case_folding_would_hide_the_daemon_pair(self):
        records = document()["records"]
        index = keyed(records)
        self.assertIn(("ve.vserve", "describe"), index)
        self.assertIn(("ve.vserve", "Describe"), index)
        self.assertEqual(len(folded(records)[("ve.vserve", "describe")]), 2)
        self.assertGreater(len(index), len(folded(records)))


PIN_NAME = "visioncore"
PIN_VERSION = "0.4.2"
PIN_COMMIT = "5f2c8d1a9e4b7c0d3a6f9b2e5c8d1a4b7e0c3f69"
PIN_ARTIFACT = "1d" * 32
SDK_VERB = "observe"
VECTOR_KEY = ("synthetic.vector", "probe")
WIRE_SCHEMA_PATH = (
    CHECKOUT
    / "components"
    / "vision-sdk"
    / "viewpoint_vision"
    / "schemas"
    / "wire"
    / "wire.schema.json"
)
SCHEMA_SHA256 = hashlib.sha256(WIRE_SCHEMA_PATH.read_bytes()).hexdigest()


def native_pin(commit=PIN_COMMIT, artifact=PIN_ARTIFACT, name=PIN_NAME, version=PIN_VERSION):
    return {
        "name": name,
        "version": version,
        "commit": commit,
        "artifact_sha256": artifact,
    }


_UNSET = object()


def ready_route(verb=SDK_VERB, mode="read_only", pin=_UNSET, schema=SCHEMA_SHA256):
    """Return the complete route a ready operation binds."""
    return {
        "verb": verb,
        "mode": mode,
        "capability": None,
        "suboperation": None,
        "pin": native_pin() if pin is _UNSET else pin,
        "schema_sha256": schema,
    }


def differing(left, right):
    """Return the members that differ between two route objects."""
    return {
        member
        for member in set(left) | set(right)
        if (member in left) != (member in right) or left.get(member) != right.get(member)
    }


def one_member_edit(route, member, value=None, absent=False):
    """Change exactly one route member, so a refusal can only cite that member."""
    copy = json.loads(json.dumps(route))
    if absent:
        del copy[member]
    else:
        copy[member] = value
    if differing(route, copy) != {member}:
        raise AssertionError(f"the contrast must change only {member}")
    return copy


class TestPlannedRoutes(unittest.TestCase):
    def setUp(self):
        wire = wire_checks.load_wire(WIRE_SCHEMA_PATH)
        self.wire_validator = wire_checks.validator(wire, "native_operation")
        self.wire_validator.validate(self.ready_vector(ready_route())["records"][0])

    def ready_vector(self, route, producer="synthetic.vector", name="probe"):
        records = [
            {
                "producer": producer,
                "native_name": name,
                "availability": "ready",
                "reason": None,
                "route": route,
            }
        ]
        return {
            "schema": nm.SCHEMA,
            "contract": {"document": "VISION_SDK_CONTRACT.md"},
            "scope": {"kind": "static_inventory"},
            "records": records,
            "inventory_sha256": nm.digest(records),
        }

    def refused(self, route):
        """Return the members named by a manifest whose only defect is the route."""
        manifest = self.ready_vector(route)
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {VECTOR_KEY})
        self.assertEqual(manifest["records"][0]["availability"], "ready")
        self.assertIsNone(nm.callable_route(manifest["records"][0]))
        return {item["member"] for item in found}, {item["code"] for item in found}

    def test_a_complete_synthetic_route_is_callable(self):
        route = ready_route()
        self.assertEqual(len(route["schema_sha256"]), 64)
        manifest = self.ready_vector(route)
        self.assertEqual(nm.findings(manifest), [])
        self.assertEqual(nm.callable_route(manifest["records"][0]), route)
        self.assertEqual(nm.validate(manifest), manifest)
        self.assertEqual(nm.callable_route(manifest["records"][0])["mode"], "read_only")
        self.assertEqual(nm.callable_route(manifest["records"][0])["pin"], native_pin())
        members, codes = self.refused(one_member_edit(route, "schema_sha256", absent=True))
        self.assertEqual(members, {"schema_sha256"})
        self.assertEqual(codes, {"missing_route_member"})

    def test_every_planned_verb_forms_a_legal_route(self):
        planned = sorted({row["planned_sdk_verb"] for row in expected_rows()} - {NO_ROUTE})
        self.assertGreaterEqual(len(planned), 10)
        for verb in planned:
            route = ready_route(verb=verb)
            if verb not in CONTRACT_VERBS:
                route.update(verb=SDK_VERB, capability=verb)
            manifest = self.ready_vector(route)
            self.assertEqual(nm.findings(manifest), [], verb)
            self.assertEqual(nm.callable_route(manifest["records"][0]), route)
            refused = {**manifest["records"][0], "route": one_member_edit(route, "pin", None)}
            self.assertIsNone(nm.callable_route(refused), verb)

    def test_each_contract_mode_is_legal_on_a_synthetic_descriptor(self):
        self.assertEqual(nm.MODES, ("read_only", "scratch_edit", "isolated_gui"))
        row = next(
            row for row in expected_rows()
            if (row["producer"], row["native_name"]) == ("vision.cli", "look")
        )
        verb = row["planned_sdk_verb"]
        wire = WIRE_SCHEMA_PATH.read_bytes()
        body = json.loads(wire)["$defs"][verb]
        self.assertEqual(body["properties"]["schema"]["const"], "vp.vision.observe/v1")
        schema = hashlib.sha256(wire).hexdigest()
        for mode in nm.MODES:
            route = ready_route(verb=verb, mode=mode, schema=schema)
            manifest = self.ready_vector(route, row["producer"], row["native_name"])
            self.wire_validator.validate(manifest["records"][0])
            self.assertEqual(nm.findings(manifest), [], mode)
            self.assertEqual(nm.callable_route(manifest["records"][0]), route)
            members, codes = self.refused(one_member_edit(route, "pin", None))
            self.assertEqual(members, {"pin"}, mode)
            self.assertEqual(codes, {"invalid_route_member"}, mode)

    def test_the_mode_and_pin_rules_match_the_accepted_wire_schema(self):
        definitions = json.loads(WIRE_SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(tuple(definitions["mode"]["enum"]), nm.MODES)
        self.assertEqual(set(definitions["native_route"]["required"]), set(nm.ROUTE_MEMBERS))
        self.assertEqual(tuple(definitions["pin"]["required"]), nm.PIN_MEMBERS)
        self.assertIs(definitions["pin"]["additionalProperties"], False)
        self.assertIn("null", definitions["pin"]["properties"]["commit"]["type"])
        self.assertEqual(nm.PIN_MEMBERS, ("name", "version", "commit", "artifact_sha256"))

    def test_capability_id_is_refused_when_used_as_a_wire_verb(self):
        route = dict(ready_route(), capability="ve.analyze", suboperation="analyze")
        manifest = self.ready_vector(route)
        record = manifest["records"][0]
        self.wire_validator.validate(record)
        self.assertEqual(nm.findings(manifest), [])
        self.assertEqual(nm.callable_route(record), route)
        candidate = one_member_edit(route, "verb", "ve.analyze")
        self.assertFalse(self.wire_validator.is_valid({**record, "route": candidate}))
        self.assertEqual(self.refused(candidate), ({"verb"}, {"invalid_route_member"}))

    def test_non_contract_modes_cannot_back_a_ready_operation(self):
        for mode in ("live", "offline", "read-only", "", None, 7):
            with self.subTest(mode=mode):
                members, codes = self.refused(one_member_edit(ready_route(), "mode", mode))
                self.assertEqual((members, codes), ({"mode"}, {"invalid_route_member"}))

    def test_a_null_pin_cannot_back_a_ready_operation(self):
        members, codes = self.refused(one_member_edit(ready_route(), "pin", None))
        self.assertEqual(members, {"pin"})
        self.assertEqual(codes, {"invalid_route_member"})

    def test_a_placeholder_pin_names_every_offending_member(self):
        route = one_member_edit(ready_route(), "pin", {"whatever": 1})
        manifest = self.ready_vector(route)
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {VECTOR_KEY})
        self.assertEqual({item["code"] for item in found}, {"invalid_pin_member"})
        self.assertEqual(
            {item["member"] for item in found},
            {"pin.whatever", "pin.name", "pin.version", "pin.commit", "pin.artifact_sha256"},
        )
        self.assertIsNone(nm.callable_route(manifest["records"][0]))

    def test_a_null_schema_digest_cannot_back_a_ready_operation(self):
        members, codes = self.refused(one_member_edit(ready_route(), "schema_sha256", None))
        self.assertEqual(members, {"schema_sha256"})
        self.assertEqual(codes, {"invalid_route_member"})

    def test_a_malformed_schema_digest_names_the_member(self):
        route = ready_route()
        for digest in ("ABC", PIN_ARTIFACT.upper(), PIN_ARTIFACT[:-1], "z" * 64, 7):
            members, codes = self.refused(one_member_edit(route, "schema_sha256", digest))
            self.assertEqual(members, {"schema_sha256"}, repr(digest))
            self.assertEqual(codes, {"invalid_route_member"}, repr(digest))
        members, codes = self.refused(one_member_edit(route, "schema_sha256", absent=True))
        self.assertEqual((members, codes), ({"schema_sha256"}, {"missing_route_member"}))
        self.assertEqual(nm.callable_route(self.ready_vector(route)["records"][0]), route)

    def test_omitting_a_required_route_member_is_named(self):
        route = ready_route()
        for member in nm.ROUTE_MEMBERS:
            with self.subTest(member=member):
                members, codes = self.refused(one_member_edit(route, member, absent=True))
                code = "missing_route_verb" if member == "verb" else "missing_route_member"
                self.assertEqual((members, codes), ({member}, {code}))

    def test_route_contrasts_are_refused(self):
        route = ready_route()
        cases = (
            ("verb", one_member_edit(route, "verb", ""), {"verb"}, {"missing_route_verb"}),
            ("verb", one_member_edit(route, "verb", 7), {"verb"}, {"missing_route_verb"}),
            ("verb", one_member_edit(route, "verb", "not-a-verb"),
             {"verb"}, {"invalid_route_member"}),
            (
                "verb",
                one_member_edit(route, "verb", absent=True),
                {"verb"},
                {"missing_route_verb"},
            ),
            (
                "authority",
                one_member_edit(route, "authority", "operator"),
                {"authority"},
                {"unknown_route_member"},
            ),
            ("route", None, {"route"}, {"invalid_route"}),
            ("pin", one_member_edit(route, "pin", []), {"pin"}, {"invalid_route_member"}),
            (
                "capability",
                one_member_edit(route, "capability", 7),
                {"capability"},
                {"invalid_route_member"},
            ),
            ("mode", one_member_edit(route, "mode", ""), {"mode"}, {"invalid_route_member"}),
            (
                "mode",
                one_member_edit(route, "mode", "offline"),
                {"mode"},
                {"invalid_route_member"},
            ),
        )
        for label, candidate, members, codes in cases:
            found_members, found_codes = self.refused(candidate)
            self.assertEqual(found_members, members, label)
            self.assertEqual(found_codes, codes, label)

    def test_pin_members_are_typed(self):
        route = ready_route()
        for pin, members in (
            (native_pin(name=""), {"pin.name"}),
            (native_pin(version=""), {"pin.version"}),
            (native_pin(artifact=PIN_ARTIFACT.upper()), {"pin.artifact_sha256"}),
            (native_pin(artifact=PIN_ARTIFACT[:-1]), {"pin.artifact_sha256"}),
            (native_pin(commit=7), {"pin.commit"}),
            ({**native_pin(), "extra": "x"}, {"pin.extra"}),
            (
                {"name": PIN_NAME, "version": PIN_VERSION},
                {"pin.artifact_sha256", "pin.commit"},
            ),
        ):
            manifest = self.ready_vector(one_member_edit(route, "pin", pin))
            found = nm.findings(manifest)
            self.assertEqual(finding_keys(found), {VECTOR_KEY})
            self.assertEqual({item["code"] for item in found}, {"invalid_pin_member"})
            self.assertEqual({item["member"] for item in found}, members, pin)
            self.assertIsNone(nm.callable_route(manifest["records"][0]))

    def test_a_packaged_binary_pin_is_callable_with_a_null_commit(self):
        route = ready_route(pin=native_pin(commit=None, version="7.2.0-r1+packaged"))
        manifest = self.ready_vector(route)
        self.assertEqual(nm.findings(manifest), [])
        self.assertEqual(nm.callable_route(manifest["records"][0]), route)
        self.assertIsNone(nm.callable_route(manifest["records"][0])["pin"]["commit"])
        members, codes = self.refused(one_member_edit(route, "pin", []))
        self.assertEqual((members, codes), ({"pin"}, {"invalid_route_member"}))
        unpinned = {k: v for k, v in route["pin"].items() if k != "commit"}
        members, codes = self.refused(one_member_edit(route, "pin", unpinned))
        self.assertEqual((members, codes), ({"pin.commit"}, {"invalid_pin_member"}))

    def test_null_commit_refuses_package_version_selectors(self):
        route = ready_route(pin=native_pin(commit=None))
        manifest = self.ready_vector(route)
        self.assertEqual(nm.findings(manifest), [])
        self.assertEqual(nm.callable_route(manifest["records"][0]), route)
        for version in ("", " ", "unknown", "UNKNOWN", "dev", "latest", "n/a", "0",
                        "1.*", "1.2.x", "1.x.0", "1.X.0", ">=1.2", "7.2.0 "):
            with self.subTest(version=version):
                candidate = one_member_edit(route, "pin", native_pin(commit=None, version=version))
                self.assertEqual(self.refused(candidate), ({"pin.version"}, {"invalid_pin_member"}))

    def test_a_refused_route_never_becomes_callable(self):
        route = ready_route()
        for member, value in (
            ("mode", "offline"),
            ("pin", None),
            ("pin", {"whatever": 1}),
            ("schema_sha256", None),
            ("schema_sha256", "0" * 63),
        ):
            manifest = self.ready_vector(one_member_edit(route, member, value))
            self.assertIsNone(nm.callable_route(manifest["records"][0]), member)
            self.assertNotEqual(nm.findings(manifest), [], member)

    def test_the_descriptor_check_runs_no_producer(self):
        source = Path(nm.__file__).read_text(encoding="utf-8")
        for forbidden in ("subprocess", "socket", "multiprocessing", "ctypes", "importlib"):
            self.assertNotIn(f"import {forbidden}", source, forbidden)
        ready = self.ready_vector(ready_route())
        refused = self.ready_vector(one_member_edit(ready_route(), "pin", None))["records"][0]
        producer_calls = []
        watched = {"visioncore", "vadapt", "vmem", "wender", "vqa3d", "subprocess", "socket"}

        def watch(frame, event, _):
            if event == "call":
                package = frame.f_globals.get("__name__", "").split(".", 1)[0]
                if package in watched:
                    producer_calls.append(frame.f_code.co_name)

        fixture = {"__name__": "visioncore.fixture"}
        exec("def probe(): pass", fixture)
        previous = sys.getprofile()
        sys.setprofile(watch)
        try:
            fixture["probe"]()
            self.assertEqual(producer_calls, ["probe"])
            producer_calls.clear()
            self.assertEqual(nm.findings(ready), [])
            self.assertEqual(nm.callable_route(ready["records"][0]), ready_route())
            self.assertIsNone(nm.callable_route(refused))
            inventory = nm.load()
            self.assertEqual(nm.findings(inventory), [])
            for record in inventory["records"]:
                self.assertIsNone(nm.callable_route(record))
        finally:
            sys.setprofile(previous)
        self.assertEqual(producer_calls, [])

    def test_route_without_a_ready_operation_is_refused(self):
        manifest = self.ready_vector(ready_route())
        manifest["records"][0]["availability"] = "policy_denied"
        manifest["records"][0]["reason"] = "memory_store_write_not_granted"
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {VECTOR_KEY})
        self.assertIn("route_on_denied_operation", {item["code"] for item in found})
        self.assertIsNone(nm.callable_route(manifest["records"][0]))

    def test_ready_operation_may_not_carry_a_reason(self):
        route = ready_route()
        manifest = self.ready_vector(route)
        unsealed = {**manifest, "inventory_sha256": "0" * 64}
        self.assertEqual(finding_codes(nm.findings(unsealed), None), {"inventory_digest_mismatch"})
        self.assertEqual(nm.callable_route(unsealed["records"][0]), route)
        manifest["records"][0]["reason"] = "operation_probe_missing"
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        found = nm.findings(manifest)
        self.assertEqual(finding_codes(found, VECTOR_KEY), {"reason_on_ready_operation"})
        self.assertFalse(self.wire_validator.is_valid(manifest["records"][0]))
        self.assertIsNone(nm.callable_route(manifest["records"][0]))


class TestAdverseEdits(unittest.TestCase):
    def setUp(self):
        self.rows = expected_rows()
        self.manifest = manifest_from_fixture(self.rows)

    def assert_fails_on_its_own_row(self, manifest, key, code):
        found = compare(self.rows, manifest["records"])
        self.assertEqual(finding_keys(found), {key})
        self.assertIn(code, finding_codes(found, key))

    def test_the_fixture_alone_forms_a_legal_manifest(self):
        self.assertEqual(nm.findings(self.manifest), [])
        self.assertEqual(compare(self.rows, self.manifest["records"]), [])

    def test_dropping_the_case_variant_fails_on_its_own_row(self):
        key = ("ve.vserve", "Describe")
        manifest = mutated(self.manifest, lambda rs: dropped(rs, *key))
        self.assertEqual(nm.findings(manifest), [])
        self.assert_fails_on_its_own_row(manifest, key, "missing_native_operation")
        self.assertIn(("ve.vserve", "describe"), keyed(manifest["records"]))

    def test_dropping_the_citation_aliases_fails_on_its_own_row(self):
        key = ("ve.vcore", "verify-citations")
        manifest = mutated(self.manifest, lambda rs: dropped(rs, *key))
        self.assertEqual(nm.findings(manifest), [])
        self.assert_fails_on_its_own_row(manifest, key, "missing_native_operation")
        self.assertIn(("ve.vcore", "cite-check"), keyed(manifest["records"]))

    def test_dropping_an_alias_spelling_is_not_hidden_by_folding(self):
        key = ("ve.vserve", "Describe")
        manifest = mutated(self.manifest, lambda rs: dropped(rs, *key))
        folded_keys = set()
        for producer, name in folded(manifest["records"]):
            folded_keys.add((producer, name))
        self.assertIn(("ve.vserve", "describe"), folded_keys)
        self.assertEqual(
            {item["key"] for item in compare(self.rows, manifest["records"])}, {key}
        )

    def test_calling_the_denied_ingest_fails_on_its_own_row(self):
        key = ("ve.vmem", "ingest")
        manifest = mutated(
            self.manifest,
            lambda rs: with_route(rs, *key, dict(ready_route(), capability="ve.memory")),
        )
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {key})
        self.assertEqual({item["code"] for item in found}, {"route_on_denied_operation"})
        record = keyed(manifest["records"])[key]
        self.assertEqual(record["reason"], "memory_store_write_not_granted")
        self.assertEqual(record["availability"], "policy_denied")
        self.assertIsNone(nm.callable_route(record))
        self.assertEqual(compare(self.rows, manifest["records"]), [])

    def test_promoting_a_daemon_call_fails_on_its_own_row(self):
        key = ("ve.vserve", "hello")
        manifest = mutated(
            self.manifest,
            lambda rs: with_route(rs, *key, dict(ready_route(verb="act"), capability="ui.act")),
        )
        for record in manifest["records"]:
            if (record["producer"], record["native_name"]) == key:
                record["availability"] = "ready"
                record["reason"] = None
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        self.assertEqual(nm.findings(manifest), [])
        self.assert_fails_on_its_own_row(manifest, key, "availability_mismatch")

    def test_an_extra_record_fails_on_its_own_row(self):
        key = ("ve.vcore", "verify-citations-x")
        manifest = mutated(
            self.manifest,
            lambda rs: rs
            + [
                {
                    "producer": key[0],
                    "native_name": key[1],
                    "availability": "unavailable",
                    "reason": "operation_probe_missing",
                    "route": None,
                }
            ],
        )
        self.assertEqual(nm.findings(manifest), [])
        found = compare(self.rows, manifest["records"])
        self.assertEqual({item["code"] for item in found}, {"unexpected_native_operation"})
        self.assertEqual(finding_keys(found), {key})

    def test_duplicate_key_is_refused(self):
        first = json.loads(json.dumps(self.manifest["records"][0]))
        manifest = mutated(self.manifest, lambda rs: rs + [first])
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {(first["producer"], first["native_name"])})
        self.assertEqual({item["code"] for item in found}, {"duplicate_native_operation"})
        with self.assertRaises(nm.NativeInventoryError) as raised:
            nm.index(manifest["records"])
        self.assertEqual(raised.exception.code, "duplicate_native_operation")

    def test_case_distinct_names_are_not_duplicates(self):
        records = self.manifest["records"]
        self.assertEqual(nm.findings(self.manifest), [])
        self.assertEqual(nm.index(records)[("ve.vserve", "Describe")]["native_name"], "Describe")
        folded_index = folded(records)
        self.assertEqual(len(folded_index[("ve.vserve", "describe")]), 2)

    def test_unsealed_edit_fails_the_digest(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["records"] = dropped(manifest["records"], "ve.vcore", "pack")
        found = nm.findings(manifest)
        self.assertEqual(finding_keys(found), {None})
        self.assertEqual({item["code"] for item in found}, {"inventory_digest_mismatch"})

    def test_digest_is_canonical_not_pretty_printed(self):
        records = self.manifest["records"]
        pretty = json.dumps(records, indent=2, sort_keys=True).encode("utf-8")
        self.assertNotEqual(hashlib.sha256(pretty).hexdigest(), self.manifest["inventory_sha256"])
        self.assertEqual(self.manifest["inventory_sha256"], nm.digest(records))

    def test_unknown_availability_is_refused(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["records"][0]["availability"] = "qualified"
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        found = nm.findings(manifest)
        self.assertEqual(
            finding_keys(found),
            {(manifest["records"][0]["producer"], manifest["records"][0]["native_name"])},
        )
        self.assertIn("unknown_availability", {item["code"] for item in found})

    def test_unknown_reason_is_refused(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["records"][0]["reason"] = "probe_missing"
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        found = nm.findings(manifest)
        self.assertEqual({item["code"] for item in found}, {"unknown_reason"})

    def test_grouped_and_malformed_names_are_refused(self):
        for name, code in (
            ("rollback, ingest", "grouped_native_name"),
            ("", "invalid_native_name"),
            (" ingest", "invalid_native_name"),
            ("in\tgest", "invalid_native_name"),
        ):
            manifest = json.loads(json.dumps(self.manifest))
            manifest["records"][0]["native_name"] = name
            manifest["inventory_sha256"] = nm.digest(manifest["records"])
            found = nm.findings(manifest)
            self.assertEqual({item["code"] for item in found}, {code}, repr(name))

    def test_missing_and_unknown_record_members_are_refused(self):
        manifest = json.loads(json.dumps(self.manifest))
        del manifest["records"][0]["reason"]
        self.assertIn("missing_record_member", {item["code"] for item in nm.findings(manifest)})

        manifest = json.loads(json.dumps(self.manifest))
        manifest["records"][0]["authority"] = "operator"
        manifest["inventory_sha256"] = nm.digest(manifest["records"])
        found = nm.findings(manifest)
        self.assertEqual({item["code"] for item in found}, {"unknown_record_member"})

    def test_document_shape_is_refused(self):
        with self.assertRaises(nm.NativeInventoryError) as raised:
            nm.validate({"schema": "vp.vision.native_operations/v2"})
        self.assertEqual(
            {item["code"] for item in raised.exception.findings}, {"missing_document_member"}
        )

        manifest = json.loads(json.dumps(self.manifest))
        manifest["schema"] = "vp.vision.native_operations/v2"
        found = nm.findings(manifest)
        self.assertEqual({item["code"] for item in found}, {"unsupported_schema"})

    def test_non_object_document_is_refused(self):
        self.assertEqual(
            {item["code"] for item in nm.findings([1, 2, 3])}, {"invalid_document"}
        )


def excerpt_rows(data):
    """Split excerpt bytes into rows, keeping a missing final newline visible."""
    rows = data.split(b"\n")
    return rows[:-1] if data.endswith(b"\n") else rows


def excerpt_findings(data, pin=CONTRACT_EXCERPT_SHA256):
    """Refuse excerpt bytes that do not reproduce the fixed second pin."""
    found = []
    digest = hashlib.sha256(data).hexdigest()
    if digest != pin:
        found.append(finding("excerpt_digest_mismatch", pin, digest))
    if digest == CONTRACT_SOURCE_SHA256:
        found.append(finding("excerpt_is_the_whole_document", pin, CONTRACT_DOCUMENT))
    if b"\r" in data:
        found.append(finding("excerpt_not_lf_only", pin))
    if not data.endswith(b"\n"):
        found.append(finding("excerpt_not_newline_terminated", pin))
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        found.append(finding("excerpt_not_utf8", pin))
    rows = excerpt_rows(data)
    if len(rows) != CONTRACT_SPAN_LINES:
        found.append(finding("excerpt_span_mismatch", pin, len(rows)))
    for offset, row in enumerate(rows):
        if not (row.startswith(b"| ") and row.endswith(b" |")):
            found.append(finding("excerpt_row_not_a_matrix_row", CONTRACT_FIRST_LINE + offset))
    return found


def contract_cells(data=None):
    """The excerpt rows keyed by the contract line each one transcribes."""
    text = (CONTRACT_EXCERPT_PATH.read_bytes() if data is None else data).decode("utf-8")
    return dict(zip(range(CONTRACT_FIRST_LINE, CONTRACT_LAST_LINE + 1), text.splitlines()))


def name_pattern(name):
    """Whole-token pattern for `name`, tolerating the plural a cell may write."""
    if name.endswith("y"):
        stem = re.escape(name[:-1]) + "(?:y|ies)"
    else:
        stem = re.escape(name) + "(?:s|es)?"
    return rf"(?<![A-Za-z0-9_]){stem}(?![A-Za-z0-9_])"


UNPROBED = "operation_probe_missing"
DENIED_REASONS = {
    "alternate_action_gate", "ambient_control", "external_driver_authority",
    "external_launch_admission_evidence_absent", "lifecycle_scope_not_owned",
    "memory_store_write_not_granted", "operator_browser_attach",
    "operator_display_attach", "replay_has_effects",
}

# The grouped transcription is independent of the TSV and the catalogue.
# Columns: original line, producer, planned verb, refusal reason | native names.
# "probe" is operation_probe_missing, the offline disposition for an unprobed operation.
CONTRACT_GROUPS = """\
54 ve.vcore - probe | vcore selftest
54 ve.vcore ve.analyze probe | analyze, pipeline.analyze
54 ve.vcore ve.pack probe | pack
54 ve.vcore ve.cite probe | cite-check, verify-citations, cite.verify_dir
54 ve.vcore reopen probe | rejudge
55 ve.visioncore ve.describe probe | describe
55 ve.visioncore ve.diff probe | regions_of, match_regions
55 ve.visioncore ve.marks probe | candidates, write_marks
55 ve.visioncore ve.ocr probe | preflight, annotate_marks
56 ve.vserve - pooled_route_requires_in_process_ve | hello, ping, capabilities, describe, Describe, open_session, close_session, reap, status
57 ve.vmem ve.memory memory_store_unqualified | route, answer, get, evidence, last-good, diff-region, seen-defect, check-answer, verify
58 ve.vmem - memory_store_write_not_granted | rollback, ingest, compact, gc, pin
59 ve.vqa.frame pixels.read probe | render-dir, capture-dir, screen-dir, synthetic frame, FrameSource, png_dir, rgb24_raw
60 ve.xfb pixels.read probe | read
60 ve.x11_ramcap pixels.read probe | fbread
60 ve.serve - lifecycle_scope_not_owned | Start, Stop, SizeBytes, Reap
60 ve.ramws - probe | status
60 ve.ramws - lifecycle_scope_not_owned | check-disk, sweep, sweep-kept
61 wender.session_registry - probe | register, handle_for, resolve, advance_epoch, stop, acknowledge_cleanup
61 wender.state - probe | build, validate, dumps, choose_rung
62 wender.w8u_desktop ui.act probe | pointer.move, pointer.click, pointer.down, pointer.up, pointer.scroll, key.press, key.down, key.up, text.type, wait
62 wender.act - alternate_action_gate | ActionGateDispatcher, pslot_action_gate, actor
63 wender.cdp_executor dom.read probe | dom.read
63 wender.cdp_executor ax.read probe | ax.read
63 wender.cdp_executor ui.act probe | run_ax_action.click, run_ax_action.focus, run_ax_action.type, run_ax_action.select, run_ax_action.press, run_ax_action.insert_text, run_ax_action.hover, run_ax_action.lpath_click
64 wender.cdp_port - operator_browser_attach | cdp_port
64 vision.cli - operator_display_attach | attach
64 bvqa - external_launch_admission_evidence_absent | blender_live
65 vision.cli - probe | doctor
65 vision.cli open probe | start
65 vision.cli observe probe | look
65 vision.cli - probe | act
65 vision.cli verify probe | check
65 vision.cli close probe | stop
65 vision.cli - lifecycle_scope_not_owned | adopt, sweep
66 wender.godot ui.observe probe | uitree validation, outbox read
66 wender.godot - godot_action_gate_unqualified | inbox, write
66 wender.act - godot_action_gate_unqualified | dispatch, batch
66 wender.blender_bpy scene.read probe | capture_scene, build_blender_state, validate_blender_state
67 wender.plan ui.observe probe | cli
67 wender.tools - external_driver_authority | cu_live, cu_web
67 wender.learn.cu_loop - external_driver_authority | run_loop, cu_loop
67 wender.learn.model_client - external_driver_authority | act
68 wender.trace - probe | recorder, demo_replay, dream_journal
68 wender.trace reopen probe | verify_w8u_trace, determinism verifier
68 wender.learn.replay - replay_has_effects | replay
68 wender.remember.skills - skill_store_not_enrolled | admit
68 wender.remember - skill_store_not_enrolled | store
69 wender - pooled_route_requires_in_process_ve | subprocess VE bridge
69 wender - fixture_only | fake VE bridge
69 wender - probe | credit controller
69 wender - ambient_control | global focus, host clipboard, display discovery, xdotool helper
70 bvqa.adapters - probe | probe, capture, scene_state, act, close, mujoco, mujoco_sim
70 bvqa.adapters - adapter_not_implemented | omniverse, isaac_sim, autocad
70 bvqa.adapters - camera_scene_probe_missing | web3d world query
"""


def expanded_contract_rows():
    for group in CONTRACT_GROUPS.splitlines():
        labels, names = group.split(" | ")
        line, producer, verb, reason = labels.split()
        if reason == "probe":
            reason = UNPROBED
        for name in names.split(", "):
            yield {
                "contract_line": int(line),
                "producer": producer,
                "native_name": name,
                "availability": "policy_denied" if reason in DENIED_REASONS else "unavailable",
                "route_verb": NO_ROUTE,
                "reason": reason,
                "planned_sdk_verb": verb,
            }


# The cell writes the two VE bridges as one slashed group.
NAME_WORDINGS = {("wender", "subprocess VE bridge"): "subprocess/fake VE bridges"}


def citation_mechanism(cell, key):
    """Name the spelling that binds `key` to the cell, or None.

    The fixture keeps the cell's own wording where it can: literally, folded to
    another case (`plan CLI`), pluralised (`Web3D world queries`), the final
    token of a dotted name (`pointer move/click/down/up/scroll`), or the one
    wording in NAME_WORDINGS. No spelling, no transcription by that line.
    """
    name = key[1]
    if re.search(name_pattern(name), cell):
        return "literal"
    if re.search(name_pattern(name), cell, re.IGNORECASE):
        return "folded"
    if "." in name and re.search(name_pattern(name.rsplit(".", 1)[1]), cell, re.IGNORECASE):
        return "qualified"
    wording = NAME_WORDINGS.get(key)
    if wording is not None and wording.casefold() in cell.casefold():
        return "normalised"
    return None


def citation_findings(rows, cells):
    """Bind each fixture row to its expanded operation and pinned prose."""
    expected = keyed(expanded_contract_rows())
    found = []
    for row in rows:
        key = (row["producer"], row["native_name"])
        line = row["contract_line"]
        witness = expected.get(key)
        cell = cells.get(line, "")
        if (
            witness is None
            or line != witness["contract_line"]
            or citation_mechanism(cell, key) is None
        ):
            found.append(finding("citation_name_absent", key, line))
            continue
        for column in ("availability", "route_verb", "reason", "planned_sdk_verb"):
            if row[column] != witness[column]:
                found.append(finding("contract_field_mismatch", key, column))

        verb = witness["planned_sdk_verb"]
        mapping = cell.partition(" | ")[2].partition(" | ")[0]
        if verb != NO_ROUTE and verb not in mapping:
            found.append(finding("citation_verb_absent", key, line))
        reason = witness["reason"]
        if reason != UNPROBED and reason not in cell:
            found.append(finding("citation_reason_absent", key, line))
    return found


class TestCitationBinding(unittest.TestCase):
    """Each citation identifies the contract row for the producer and operation."""

    def setUp(self):
        self.rows = expected_rows()
        self.cells = contract_cells()

    def test_every_fixture_row_names_a_token_on_its_cited_line(self):
        self.assertEqual(
            sorted({row["contract_line"] for row in self.rows}),
            list(range(CONTRACT_FIRST_LINE, CONTRACT_LAST_LINE + 1)),
        )
        self.assertEqual(citation_findings(self.rows, self.cells), [])
        self.assertEqual(compare(expanded_contract_rows(), document()["records"]), [])
        bound = {}
        for row in self.rows:
            mechanism = citation_mechanism(
                self.cells[row["contract_line"]], (row["producer"], row["native_name"])
            )
            self.assertIsNotNone(mechanism, row["native_name"])
            bound[mechanism] = bound.get(mechanism, 0) + 1
        self.assertEqual(bound, {"literal": 120, "folded": 2, "qualified": 17, "normalised": 1})

    def fixture_copy(self, old, new):
        data = FIXTURE_PATH.read_bytes()
        self.addCleanup(self.assert_pristine_rows_pass, data)
        self.assertEqual(data.count(old), 1)
        with tempfile.TemporaryDirectory(prefix="u01-rows-", dir=SURFACE) as directory:
            path = Path(directory) / FIXTURE_PATH.name
            path.write_bytes(data.replace(old, new))
            return expected_rows(path)

    def assert_pristine_rows_pass(self, fixture_before):
        self.assertEqual(FIXTURE_PATH.read_bytes(), fixture_before)
        self.assertEqual(excerpt_findings(CONTRACT_EXCERPT_PATH.read_bytes()), [])
        self.assertEqual(hashlib.sha256(INVENTORY_PATH.read_bytes()).hexdigest(), INVENTORY_FILE_SHA256)
        self.assertEqual(citation_findings(expected_rows(), contract_cells()), [])
        self.assertEqual(compare(expected_rows(), document()["records"]), [])

    def test_citation_and_planned_verb_edits_fail_on_their_own_rows(self):
        prefix = b"54\tve.vcore\tanalyze\tunavailable\t-\toperation_probe_missing\t"
        for old, new, expected in (
            (b"56\tve.vserve\thello\t", b"55\tve.vserve\thello\t",
             finding("citation_name_absent", ("ve.vserve", "hello"), 55)),
            (prefix + b"ve.analyze\n", prefix + b"ve.pack\n",
             finding("contract_field_mismatch", ("ve.vcore", "analyze"), "planned_sdk_verb")),
        ):
            with self.subTest(row=expected["key"]):
                rows = self.fixture_copy(old, new)
                self.assertEqual(compare(rows, document()["records"]), [])
                self.assertEqual(citation_findings(rows, self.cells), [expected])

    def test_vision_cli_planned_mappings_match_the_excerpt_and_reject_clears(self):
        mapping = self.cells[65].split(" | ")[1]
        pairs = re.findall(r"\b([a-z]+)/([a-z]+)\b", mapping)
        self.assertEqual(len(pairs), 4)
        rows = keyed(self.rows)
        for name, verb in pairs:
            with self.subTest(operation=name):
                key = ("vision.cli", name)
                self.assertEqual(rows[key]["planned_sdk_verb"], verb)
                prefix = f"65\tvision.cli\t{name}\tunavailable\t-\t{UNPROBED}\t"
                cleared = self.fixture_copy(
                    f"{prefix}{verb}\n".encode(), f"{prefix}{NO_ROUTE}\n".encode()
                )
                self.assertEqual(
                    citation_findings(cleared, self.cells),
                    [finding("contract_field_mismatch", key, "planned_sdk_verb")],
                )

    def test_joint_png_dir_rename_fails_only_on_the_renamed_row(self):
        original_key = ("ve.vqa.frame", "png_dir")
        renamed_key = ("ve.vqa.frame", "frames")
        rows = self.fixture_copy(b"\tve.vqa.frame\tpng_dir\t", b"\tve.vqa.frame\tframes\t")

        def rename(records):
            keyed(records)[original_key]["native_name"] = renamed_key[1]
            return sorted(records, key=nm.key_of)

        resealed = mutated(document(), rename)
        self.assertEqual(nm.findings(resealed), [])
        self.assertEqual(compare(rows, resealed["records"]), [])
        # "frames" occurs in the cited prose but is not this operation's native name.
        self.assertEqual(citation_mechanism(self.cells[59], renamed_key), "literal")
        self.assertEqual(
            citation_findings(rows, self.cells),
            [finding("citation_name_absent", renamed_key, 59)],
        )

    def test_the_documented_normalisations_still_bind(self):
        for line, key, spelling, mechanism in (
            (67, ("wender.plan", "cli"), "plan CLI", "folded"),
            (69, ("wender", "subprocess VE bridge"), "subprocess/fake VE bridges", "normalised"),
            (70, ("bvqa.adapters", "web3d world query"), "Web3D world queries", "folded"),
        ):
            cell = self.cells[line]
            self.assertIn(spelling, cell)
            self.assertIsNone(re.search(rf"(?<![A-Za-z0-9_]){re.escape(key[1])}(?![A-Za-z0-9_])", cell))
            self.assertEqual(citation_mechanism(cell, key), mechanism, key[0])

    def test_swapped_citations_are_refused(self):
        for swap in (
            {("ve.vcore", "cite-check"): 57, ("ve.vmem", "route"): 54},
            {("ve.visioncore", "describe"): 56, ("ve.vserve", "describe"): 55},
        ):
            with self.subTest(swap=swap):
                rows = [dict(row) for row in self.rows]
                for row in rows:
                    key = (row["producer"], row["native_name"])
                    if key in swap:
                        row["contract_line"] = swap[key]
                self.assertCountEqual(
                    citation_findings(rows, self.cells),
                    [finding("citation_name_absent", key, line) for key, line in swap.items()],
                )


class TestContractExcerptPin(unittest.TestCase):
    """The committed excerpt is the pinned contract span, byte for byte."""

    def setUp(self):
        self.excerpt = CONTRACT_EXCERPT_PATH.read_bytes()
        directory = tempfile.mkdtemp(prefix="u01-excerpt-", dir=SURFACE)
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        self.disposable = Path(directory) / CONTRACT_EXCERPT_PATH.name

    def copy(self, data):
        """Measure a disposable copy, never the committed file."""
        self.disposable.write_bytes(data)
        self.assertNotEqual(self.disposable.resolve(), CONTRACT_EXCERPT_PATH.resolve())
        return self.disposable.read_bytes()

    def test_committed_excerpt_reproduces_the_fixed_second_pin(self):
        self.assertEqual(hashlib.sha256(self.excerpt).hexdigest(), CONTRACT_EXCERPT_SHA256)
        self.assertEqual(excerpt_findings(self.excerpt), [])

    def test_excerpt_preserves_the_lf_transcription_of_the_span(self):
        self.assertEqual(len(excerpt_rows(self.excerpt)), CONTRACT_SPAN_LINES)
        self.assertEqual(self.excerpt.count(b"\n"), CONTRACT_SPAN_LINES)
        self.assertEqual(self.excerpt.count(b"\r"), 0)
        self.assertTrue(self.excerpt.endswith(b"\n"))
        self.assertTrue(self.excerpt.decode("utf-8"))

    def test_every_excerpt_row_is_a_matrix_row(self):
        rows = excerpt_rows(self.excerpt)
        self.assertEqual(len(rows), 17)
        for row in rows:
            self.assertTrue(row.startswith(b"| ") and row.endswith(b" |"), row[:32])

    def test_the_span_is_an_excerpt_and_not_the_document(self):
        self.assertRegex(CONTRACT_SOURCE_SHA256, r"\A[0-9a-f]{64}\Z")
        self.assertRegex(CONTRACT_EXCERPT_SHA256, r"\A[0-9a-f]{64}\Z")
        self.assertNotEqual(CONTRACT_SOURCE_SHA256, CONTRACT_EXCERPT_SHA256)
        self.assertLess(len(self.excerpt), CONTRACT_SOURCE_BYTES)
        self.assertLess(CONTRACT_SPAN_LINES, CONTRACT_SOURCE_LINES)

    def test_one_changed_byte_in_a_disposable_copy_is_refused(self):
        mutated = bytearray(self.excerpt)
        offset = mutated.index(b"| VE ") + 2
        self.assertEqual(bytes(mutated[offset : offset + 2]), b"VE")
        mutated[offset] = ord("W")
        measured = self.copy(bytes(mutated))
        self.assertEqual(len(measured), len(self.excerpt))
        self.assertEqual(sum(a != b for a, b in zip(measured, self.excerpt)), 1)
        found = excerpt_findings(measured)
        self.assertEqual({item["code"] for item in found}, {"excerpt_digest_mismatch"})
        self.assertEqual(found[0]["member"], hashlib.sha256(measured).hexdigest())

    def test_a_copy_outside_the_span_is_refused(self):
        digest = {"excerpt_digest_mismatch"}
        span = {"excerpt_span_mismatch"}
        row = {"excerpt_row_not_a_matrix_row"}
        for data, codes in (
            (excerpt_rows(self.excerpt)[0] + b"\n", digest | span),
            (self.excerpt + b"\n", digest | span | row),
            (b"| VE row |\n" * CONTRACT_SOURCE_LINES, digest | span),
        ):
            self.assertEqual({item["code"] for item in excerpt_findings(self.copy(data))}, codes)

    def test_a_crlf_disposable_copy_is_refused(self):
        found = excerpt_findings(self.copy(self.excerpt.replace(b"\n", b"\r\n")))
        self.assertEqual(
            {item["code"] for item in found},
            {"excerpt_digest_mismatch", "excerpt_not_lf_only", "excerpt_row_not_a_matrix_row"},
        )
        self.assertEqual(
            len([item for item in found if item["code"] == "excerpt_row_not_a_matrix_row"]),
            CONTRACT_SPAN_LINES,
        )

    def test_the_source_pin_cannot_stand_in_for_the_excerpt_pin(self):
        found = excerpt_findings(self.excerpt, CONTRACT_SOURCE_SHA256)
        self.assertEqual({item["code"] for item in found}, {"excerpt_digest_mismatch"})
        self.assertEqual(found[0]["member"], CONTRACT_EXCERPT_SHA256)

    def test_the_committed_excerpt_survives_the_disposable_copies(self):
        self.copy(self.excerpt.replace(b"\n", b"\r\n"))
        self.assertEqual(
            hashlib.sha256(CONTRACT_EXCERPT_PATH.read_bytes()).hexdigest(),
            CONTRACT_EXCERPT_SHA256,
        )


class TestLivePathRefusal(unittest.TestCase):
    def test_wrapper_refuses_arguments(self):
        result = subprocess.run(
            ["bash", str(WRAPPER_PATH), "--live"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(CHECKOUT),
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr.strip(), LIVE_REFUSAL)
        self.assertEqual(result.stdout, "")

    def test_wrapper_refuses_a_bare_capture_request(self):
        result = subprocess.run(
            ["bash", str(WRAPPER_PATH), "capture", "ve.vserve"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(CHECKOUT),
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr.strip(), LIVE_REFUSAL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
