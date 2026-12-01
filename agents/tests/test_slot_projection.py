"""Unit tests for the read-only slot projection (``mvctl slot list``, MCP ``slot_list``).

Every case is synthetic: identifiers follow the campaign fixtures
(``slot-0007``, ``agent-harness-01``) and carry no host path, credential or
process id. Positive cases prove the closed ``vp.slot/v1`` page; negative
cases name the single defect they inject; the edge cases pin the host rails,
the cursor handle and the report. Only the standard library is imported, so
the suite runs with site packages disabled exactly as CI runs it.
"""

import asyncio
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from metaviewer_agents import mcp_server  # noqa: E402
from metaviewer_agents import slots  # noqa: E402

CANARY = "SLOT-CANARY-9d4f2b71-never-echo"
CALLER = "agent-harness-02"
OTHER_CALLER = "agent-harness-03"

# Every host key this module may read, so a test never inherits the shell.
HOST_KEYS = ("MV_SLOT_PAGE_LIMIT", "MV_SLOT_PAGE_LIMIT_MAX", "MV_SLOT_TIMEOUT_MS")


def settings(**overrides):
    """Return unit-decision host rails, without reading the real environment."""
    rails = {"default_limit": 25, "max_limit": 256, "timeout_ms": 5000}
    rails.update(overrides)
    return slots.PageSettings(**rails)


@contextlib.contextmanager
def host_env(**values):
    """Bind exactly the given host keys and restore the caller's environment."""
    saved = {key: os.environ.pop(key, None) for key in HOST_KEYS}
    try:
        os.environ.update({key: value for key, value in values.items()
                           if value is not None})
        yield
    finally:
        for key in HOST_KEYS:
            os.environ.pop(key, None)
        for key, value in saved.items():
            if value is not None:
                os.environ[key] = value


def slot_record(**overrides):
    """Return one valid ready Slot, then apply the caller's overrides."""
    record = {
        "slot_id": "slot-0007",
        "kind": "vm",
        "creator_agent_id": "agent-harness-01",
        "assignee_agent_id": "agent-harness-02",
        "profile_id": "perfil2-qemu",
        "resource_ref": "capsule-qemu-014",
        "desk_id": "desk-qemu-014",
        "grant_ref": "grant-tools-0f3c",
        "binding_generation": "2",
        "state": "ready",
        "charge": "retained",
        "focus": "held",
    }
    record.update(overrides)
    return record


def provisioning_record(**overrides):
    """Return one valid provisioning Slot with no resource binding yet."""
    record = slot_record(
        slot_id="slot-0008", assignee_agent_id=None, resource_ref=None,
        desk_id=None, grant_ref=None, binding_generation="0",
        state="provisioning", charge="pending", focus="available")
    record.update(overrides)
    return record


def custody_record(**overrides):
    """Return one valid custody-hold Slot that retains its charge."""
    record = slot_record(
        slot_id="slot-0009", assignee_agent_id="agent-harness-04",
        resource_ref=None, desk_id=None, grant_ref=None,
        binding_generation="1", state="custody_hold", charge="retained",
        focus="unavailable")
    record.update(overrides)
    return record


def retired_record(**overrides):
    """Return one valid retired Slot whose charge is released."""
    record = slot_record(
        slot_id="slot-0010", assignee_agent_id=None, resource_ref=None,
        desk_id=None, grant_ref=None, binding_generation="3",
        state="retired", charge="released", focus="unavailable")
    record.update(overrides)
    return record


def three_states():
    """Return one provisioning, one custody-hold and one retired record."""
    return [provisioning_record(), custody_record(), retired_record()]


def all_states():
    stopping = slot_record(slot_id="slot-0011", state="stopping", focus="unavailable")
    return [slot_record(), *three_states(), stopping]


def bind_reader(records, *, caller=CALLER):
    snapshot = slots.snapshot_from_records(records, caller=caller)
    return slots.SlotReader(caller=caller, read=lambda deadline: snapshot)


class ForgedCaller(str):
    """A caller object that claims equality with every other identity."""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


def rebound_snapshot(**fields):
    """Return an exact Snapshot whose fields were set after construction.

    ``Snapshot.__new__`` skips ``__init__``, so a test can hand the projection
    the object a misbehaving reader can build.
    """
    snapshot = slots.Snapshot.__new__(slots.Snapshot)
    for name, value in fields.items():
        setattr(snapshot, name, value)
    return snapshot


class HostileMapping(dict):
    """A record that answers lookups with a refusal of its own choosing."""

    def __contains__(self, key):
        raise slots.SlotRefusal("BUSY", "slot-read-capacity-exhausted",
                                retry_after=7)

    def get(self, key, default=None):
        raise slots.SlotRefusal("BUSY", "slot-read-capacity-exhausted",
                                retry_after=7)


class HostileText(str):
    """A field value that answers comparisons with a refusal of its own."""

    def __eq__(self, other):
        raise slots.SlotRefusal("BUSY", "slot-read-capacity-exhausted",
                                retry_after=7)

    def __ne__(self, other):
        raise slots.SlotRefusal("BUSY", "slot-read-capacity-exhausted",
                                retry_after=7)

    __hash__ = str.__hash__


def surface_record(**overrides):
    """Return one closed ``surface/v0.2`` record as the core mailbox carries it."""
    record = {
        "schema": "surface/v0.2",
        "surface_id": "surf-0004",
        "kind": "vm",
        "display": "qemu",
        "state": "active",
    }
    record.update(overrides)
    return record


def catalog_record(**overrides):
    """Return one closed ``catalog_entry/v0.2`` discovery record."""
    record = {
        "schema": "catalog_entry/v0.2",
        "entry_id": "entry-0002",
        "kind": "vm",
        "profile_id": "perfil2-qemu",
    }
    record.update(overrides)
    return record


def page_of(records, *, cursor=None, limit=50, caller=CALLER, rails=None,
            on_report=None):
    """Project one page from ``records`` and return it with its report."""
    report = {}
    page = slots.list_slots(cursor=cursor, limit=limit, caller=caller,
                            reader=lambda deadline: slots.snapshot_from_records(
                                records, caller=caller),
                            settings=rails or settings(),
                            on_report=on_report or report.update)
    return page, report


class Workdir:
    """One scratch directory removed on cleanup."""

    def __init__(self, case):
        self._dir = tempfile.TemporaryDirectory()
        case.addCleanup(self._dir.cleanup)
        self.path = self._dir.name

    def write_page(self, document, *, name="page.json"):
        path = os.path.join(self.path, name)
        self._write(path, json.dumps(document))
        return path

    def _write(self, path, text):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


def violated_guards(record):
    """Return the indexes of the record-local guards ``record`` violates."""
    root = slots.load_schema()
    slot = root["$defs"]["Slot"]
    base = {name: value for name, value in slot.items() if name != "allOf"}
    hits = []
    for index, branch in enumerate(slot["allOf"]):
        candidate = {"$schema": root["$schema"], "$defs": root["$defs"],
                     **base, "allOf": [branch]}
        try:
            slots._validate(record, candidate, candidate, "$")
        except slots.SchemaError:
            hits.append(index)
    return hits


class SchemaPinTests(unittest.TestCase):
    """The module's tables and the shipped schema cannot drift apart."""

    def test_shipped_schema_is_the_slot_contract(self):
        root = json.loads(Path(slots.SCHEMA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(root["$schema"], slots.DRAFT)
        self.assertEqual(root["$id"], slots.SCHEMA_ID)
        self.assertEqual(slots.SCHEMA_PATH,
                         str(ROOT / "metaviewer_agents" / "schemas" / "sdk"
                             / "vp.slot.v1.schema.json"))
        self.assertEqual(slots.load_schema(), root)
        self.assertIn("Slot", root["$defs"])
        self.assertIn("SlotPage", root["$defs"])

    def test_slot_field_order_is_the_schema_field_order(self):
        root = slots.load_schema()
        slot = root["$defs"]["Slot"]
        self.assertEqual(list(slot["required"]), list(slots.SLOT_FIELD_ORDER))
        self.assertEqual(list(slot["properties"]), list(slots.SLOT_FIELD_ORDER))
        self.assertIs(slot["additionalProperties"], False)

    def test_page_is_closed_to_items_and_next_cursor(self):
        page = slots.load_schema()["$defs"]["SlotPage"]
        self.assertEqual(sorted(page["required"]), ["items", "next_cursor"])
        self.assertEqual(sorted(page["properties"]), ["items", "next_cursor"])
        self.assertIs(page["additionalProperties"], False)
        self.assertEqual(page["properties"]["next_cursor"]["type"],
                         ["string", "null"])

    def test_closed_literals_match_the_schema(self):
        root = slots.load_schema()
        self.assertEqual(root["$defs"]["Kind"]["const"], "vm")
        slot = root["$defs"]["Slot"]["properties"]
        for name, expected in (
            ("state", ["provisioning", "ready", "stopping", "retired",
                       "custody_hold"]),
            ("charge", ["pending", "retained", "released"]),
            ("focus", ["available", "held", "unavailable"]),
        ):
            reference = slot[name]["$ref"]
            node = root["$defs"][reference.rsplit("/", 1)[-1]]
            self.assertEqual(node["enum"], expected)

    def test_generation_and_id_patterns_close_the_end_of_input(self):
        root = slots.load_schema()
        generation = root["$defs"]["Generation"]["pattern"]
        identifier = root["$defs"]["Id"]["pattern"]
        for value in ("0", "1", "27"):
            self.assertIsNotNone(re.search(generation, value))
        for value in ("", "01", "1\n", "-1"):
            self.assertIsNone(re.search(generation, value), value)
        for value in ("slot-0007", "A", "a_b-c9"):
            self.assertIsNotNone(re.search(identifier, value))
        for value in ("", "-slot", "slot/7", "slot 7", "slot\n", "a.b:c"):
            self.assertIsNone(re.search(identifier, value), value)

    def test_reply_enum_is_the_slice_one_refusal_set(self):
        # The specification's Refusal enum, restated here as a contract pin so
        # a code added or dropped in the module fails this test.
        contract = {
            "BUSY", "CUSTODY_UNPROVED", "EXECUTOR_FAILED", "FOCUS_UNAVAILABLE",
            "FORBIDDEN", "HOLD", "INVALID_GRAPH", "NO_LEASE", "NOT_FOUND",
            "PROFILE_NOT_ADMITTED", "REQUEST_ID_CONFLICT", "STALE_BINDING",
            "UNCERTAIN_OUTCOME", "UNSUPPORTED_CAPABILITY",
        }
        self.assertEqual(contract, set(slots.REFUSAL_CODES))
        self.assertEqual(set(slots.REFUSAL_TEXT), set(slots.REFUSAL_CODES))
        self.assertEqual(len(set(slots.REFUSAL_TEXT.values())),
                         len(slots.REFUSAL_TEXT))


class DependencyTests(unittest.TestCase):
    """The projection and its suite add no dependency to the agent package."""

    def test_the_module_imports_with_site_packages_disabled(self):
        # -E -S is the offline gate: no site directory, no PYTHONPATH.
        script = ("import sys; sys.path.insert(0, '.');"
                  " from metaviewer_agents import slots; print(slots.OP)")
        completed = subprocess.run(
            [sys.executable, "-E", "-S", "-c", script],
            cwd=str(ROOT), capture_output=True, timeout=60, check=False)
        self.assertEqual(completed.returncode, 0,
                         completed.stderr.decode("utf-8", "replace"))
        self.assertEqual(completed.stdout.strip(), b"slot_list")
        # Control: the same interpreter cannot import a site package, so the
        # case above proves the module needs none.
        control = subprocess.run(
            [sys.executable, "-E", "-S", "-c",
             "import importlib.util, sys;"
             " sys.exit(0 if importlib.util.find_spec('jsonschema') else 1)"],
            capture_output=True, timeout=60, check=False)
        self.assertEqual(control.returncode, 1)

    def test_this_suite_imports_nothing_outside_the_standard_library(self):
        source = Path(__file__).read_text(encoding="utf-8")
        imports = set()
        for line in source.splitlines():
            match = re.match(r"(?:from|import)\s+([A-Za-z_][A-Za-z0-9_.]*)", line)
            if match:
                imports.add(match.group(1).split(".")[0])
        third_party = imports - set(sys.stdlib_module_names) - {"metaviewer_agents"}
        self.assertEqual(third_party, set())

    def test_every_declared_export_is_defined(self):
        for name in slots.__all__:
            self.assertTrue(hasattr(slots, name), name)


class SnapshotTests(unittest.TestCase):
    """Snapshot identity and bounds apply to every injected reader."""

    def test_a_bound_snapshot_carries_its_caller_and_a_pinned_identity(self):
        reader = bind_reader(three_states())
        deadline = slots.Deadline(1000)
        snapshot = reader.read(deadline)
        self.assertEqual(snapshot.caller, CALLER)
        self.assertEqual(len(snapshot.records), 3)
        self.assertRegex(snapshot.source_identity, r"\A[a-f0-9]{64}\Z")
        again = bind_reader(three_states()).read(slots.Deadline(1000))
        self.assertEqual(again.source_identity, snapshot.source_identity)

    def test_a_reader_may_return_only_a_snapshot(self):
        # A bare record sequence, a mapping, a string and None are refused: the
        # only product that carries a proven caller is a Snapshot.
        for product in ({}, "records", b"records", None, [slot_record()]):
            with self.subTest(product=type(product).__name__):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    slots.list_slots(cursor=None, limit=5, caller=CALLER,
                                     reader=lambda deadline, value=product: value,
                                     settings=settings())
                self.assertEqual(caught.exception.code, "EXECUTOR_FAILED")
                self.assertEqual(caught.exception.reason,
                                 "slot-reader-not-a-snapshot")

    def test_the_reader_records_are_never_iterated(self):
        # An object the reader still owns is not plain data: iterating it is
        # the unbounded read the boundary refuses, so the type is decided first
        # and neither __iter__ nor __len__ is ever reached.
        class Lazy:
            def __init__(self):
                self.touched = []

            def __iter__(self):
                self.touched.append("iter")
                raise slots.SlotRefusal("BUSY", "reader-chose-this")

            def __len__(self):
                self.touched.append("len")
                raise slots.SlotRefusal("BUSY", "reader-chose-this")

        lazy = Lazy()
        snapshot = rebound_snapshot(source_identity="fixture", caller=CALLER,
                                    records=lazy)
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=5, caller=CALLER,
                             reader=lambda deadline: snapshot,
                             settings=settings())
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("EXECUTOR_FAILED", "slot-reader-not-a-snapshot"))
        self.assertEqual(lazy.touched, [])

    def test_a_rebound_field_that_is_not_plain_data_is_not_a_snapshot(self):
        class Records:
            def __iter__(self):
                return iter(())

        for label, fields in (
            ("empty-identity", {"source_identity": "", "caller": CALLER,
                                "records": ()}),
            ("identity-not-a-string", {"source_identity": 7, "caller": CALLER,
                                       "records": ()}),
            ("caller-is-an-object", {"source_identity": "fixture",
                                     "caller": ForgedCaller(CALLER),
                                     "records": ()}),
            ("records-are-not-a-tuple", {"source_identity": "fixture",
                                         "caller": CALLER,
                                         "records": Records()}),
        ):
            with self.subTest(field=label):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    slots.list_slots(cursor=None, limit=5, caller=CALLER,
                                     reader=lambda deadline, value=fields:
                                     rebound_snapshot(**value),
                                     settings=settings())
                self.assertEqual((caught.exception.code, caught.exception.reason),
                                 ("EXECUTOR_FAILED",
                                  "slot-reader-not-a-snapshot"))

    def test_the_public_projection_refuses_a_snapshot_subclass(self):
        # project_page is exported, so it carries the same exact-type gate the
        # reader boundary does: a subclass accessor never chooses the answer.
        class Deferred(slots.Snapshot):
            __slots__ = ()

            def __init__(self):
                self.source_identity = "fixture"
                self.caller = CALLER

            @property
            def records(self):
                raise slots.SlotRefusal("BUSY", "reader-chose-this")

        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.project_page(Deferred(), cursor=None, limit=5, caller=CALLER,
                               settings=settings(), on_report=lambda _r: None)
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("EXECUTOR_FAILED", "slot-reader-not-a-snapshot"))

    def test_a_snapshot_that_cannot_be_read_is_a_reader_failure(self):
        # The boundary owns the words: a snapshot whose field access raises
        # answers slot-reader-failed, not whatever the reader would have said.
        snapshot = rebound_snapshot(source_identity="fixture", caller=CALLER)
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=5, caller=CALLER,
                             reader=lambda deadline: snapshot,
                             settings=settings())
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("EXECUTOR_FAILED", "slot-reader-failed"))

    def test_a_snapshot_from_records_refuses_a_non_sequence(self):
        for records in ({}, "records", b"records", None):
            with self.subTest(records=type(records).__name__):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    slots.snapshot_from_records(records, caller=CALLER)
                self.assertEqual(caught.exception.code, "EXECUTOR_FAILED")
                self.assertEqual(caught.exception.reason,
                                 "slot-reader-not-a-record-list")

    def test_the_record_cap_refuses_instead_of_paging_a_partial_scan(self):
        records = [slot_record(slot_id="slot-%05d" % index)
                   for index in range(slots.MAX_RECORDS + 1)]
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.snapshot_from_records(records, caller=CALLER)
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertEqual(caught.exception.reason, "slot-scan-exceeds-record-cap")

    def test_a_direct_snapshot_cannot_skip_the_record_cap(self):
        records = [None] * (slots.MAX_RECORDS + 1)
        snapshot = slots.Snapshot(source_identity="fixture", caller=CALLER, records=records)
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=1, caller=CALLER,
                             reader=lambda deadline: snapshot, settings=settings())
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertEqual(caught.exception.reason, "slot-scan-exceeds-record-cap")

    def test_a_foreign_snapshot_is_refused_before_its_size_is_inspected(self):
        # Matched pair: the same two snapshots, read as the caller that does
        # not own them and as the caller that does. A foreign snapshot must be
        # refused for what it is, never for how many records it holds.
        empty = slots.Snapshot(source_identity="fixture",
                               caller=OTHER_CALLER, records=())
        over_cap = slots.Snapshot(source_identity="fixture",
                                  caller=OTHER_CALLER,
                                  records=(None,) * (slots.MAX_RECORDS + 1))
        for label, snapshot in (("empty", empty), ("over-cap", over_cap)):
            with self.subTest(snapshot=label):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    slots.list_slots(cursor=None, limit=1, caller=CALLER,
                                     reader=lambda deadline: snapshot,
                                     settings=settings())
                self.assertEqual(
                    (caught.exception.code, caught.exception.reason),
                    ("FORBIDDEN", "snapshot-caller-mismatch"))
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=1, caller=OTHER_CALLER,
                             reader=lambda deadline: over_cap,
                             settings=settings())
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("UNCERTAIN_OUTCOME", "slot-scan-exceeds-record-cap"))

    def test_a_deadline_reports_the_budget_a_reader_may_spend(self):
        spent = slots.Deadline(1)
        time.sleep(0.005)
        self.assertTrue(spent.expired())
        self.assertEqual(spent.remaining_ms(), 0)
        with self.assertRaises(slots.ReadTimeout):
            spent.check()
        fresh = slots.Deadline(5000)
        self.assertFalse(fresh.expired())
        self.assertGreater(fresh.remaining_ms(), 0)
        fresh.check()
        for budget in (0, -1, slots.CALL_CEILING_MS + 1, "5", 5.0, True):
            with self.subTest(budget=budget):
                with self.assertRaises(ValueError):
                    slots.Deadline(budget)

    def test_the_identity_binds_the_snapshot_bytes(self):
        first = bind_reader([slot_record()]).read(slots.Deadline(1000))
        second = bind_reader(
            [slot_record(profile_id="different-profile")]).read(slots.Deadline(1000))
        self.assertNotEqual(first.source_identity, second.source_identity)


class DeadlineBoundaryTests(unittest.TestCase):
    """One absolute expiry bounds the read and the transport's wait for it."""

    def test_the_minimum_budget_keeps_sub_millisecond_precision(self):
        # Whole milliseconds are what truncate a budget: at the minimum the
        # rail admits, they are already zero, so a wait derived from them is a
        # zero-length wait and an immediate read can never win it.
        budget = slots.Deadline(1)
        self.assertGreater(budget.remaining_seconds(), 0)
        self.assertLessEqual(budget.remaining_seconds(), 0.001)
        self.assertEqual(budget.remaining_ms(), 0)

    def test_the_read_is_measured_against_the_transport_instant(self):
        deadline = slots.Deadline(1000)
        seen = []

        def counted(view):
            seen.append(view)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        slots.list_slots(cursor=None, limit=1, caller=CALLER, reader=counted,
                         settings=settings(), deadline=deadline)
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0], slots.DeadlineView)
        self.assertNotIsInstance(seen[0], slots.Deadline)
        self.assertEqual(seen[0].expires_ns, deadline.expires_ns)
        self.assertEqual(seen[0].budget_ms, deadline.budget_ms)

    def test_a_reader_cannot_extend_the_budget_it_was_given(self):
        deadline = slots.Deadline(25)
        expiry = deadline.expires_ns

        def greedy(view):
            for name, value in (("expires_ns", view.expires_ns + 10 ** 9),
                                ("budget_ms", 60_000)):
                with self.assertRaises(AttributeError):
                    setattr(view, name, value)
            time.sleep(0.03)  # longer than the 25 ms budget it tried to move
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=1, caller=CALLER, reader=greedy,
                             settings=settings(timeout_ms=25),
                             deadline=deadline)
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("UNCERTAIN_OUTCOME", "slot-reader-timeout"))
        self.assertEqual(deadline.expires_ns, expiry)

    def test_a_reader_that_answers_inside_the_budget_is_projected(self):
        # Positive control for the case above: the same reader without the
        # overrun is an ordinary success, so the refusal is the budget's.
        deadline = slots.Deadline(1000)
        page = slots.list_slots(
            cursor=None, limit=1, caller=CALLER,
            reader=lambda view: slots.snapshot_from_records(
                [slot_record()], caller=CALLER),
            settings=settings(), deadline=deadline)
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])


class ProjectionTests(unittest.TestCase):
    """A complete snapshot becomes one closed SlotPage, ordered and complete."""

    def test_ready_record_projects_one_closed_page(self):
        page, report = page_of([slot_record()])
        self.assertEqual(sorted(page), ["items", "next_cursor"])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])
        self.assertIsNone(page["next_cursor"])
        self.assertEqual(sorted(page["items"][0]), sorted(slots.SLOT_FIELD_ORDER))
        self.assertEqual(report["projected"], 1)
        self.assertIs(slots.validate_page(page), page)

    def test_every_lifecycle_state_is_listed(self):
        page, report = page_of(all_states())
        self.assertEqual([item["state"] for item in page["items"]],
                         ["ready", "provisioning", "custody_hold", "retired", "stopping"])
        self.assertEqual(report["invalid"], 0)
        self.assertEqual(report["projected"], 5)

    def test_empty_source_is_the_ordinary_end_of_a_scan(self):
        page, report = page_of([])
        self.assertEqual(page, {"items": [], "next_cursor": None})
        self.assertEqual(report["scanned"], 0)

    def test_order_is_by_slot_id_not_by_reader_order(self):
        page, _report = page_of([slot_record(slot_id="slot-b"),
                                 slot_record(slot_id="slot-a"),
                                 slot_record(slot_id="slot-c")])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-a", "slot-b", "slot-c"])

    def test_pagination_advances_without_gaps_or_repeats(self):
        records = [slot_record(slot_id="slot-%03d" % index) for index in range(5)]
        seen, cursor, pages = [], None, 0
        while True:
            page, _report = page_of(records, cursor=cursor, limit=2)
            seen.extend(item["slot_id"] for item in page["items"])
            cursor = page["next_cursor"]
            pages += 1
            if cursor is None:
                break
            self.assertLess(pages, 10)
        self.assertEqual(seen, ["slot-%03d" % index for index in range(5)])
        self.assertEqual(pages, 3)

    def test_continuation_after_the_first_page_names_one_position(self):
        first, _report = page_of(three_states(), limit=1)
        second, _report = page_of(three_states(),
                                  cursor=first["next_cursor"], limit=10)
        self.assertEqual([item["slot_id"] for item in first["items"]],
                         ["slot-0008"])
        self.assertEqual([item["slot_id"] for item in second["items"]],
                         ["slot-0009", "slot-0010"])

    def test_final_page_reports_null_cursor(self):
        page, _report = page_of(three_states(), limit=3)
        self.assertEqual(len(page["items"]), 3)
        self.assertIsNone(page["next_cursor"])

    def test_long_identifier_still_yields_a_short_cursor(self):
        long_id = "s" + "0" * 500
        page, _report = page_of([slot_record(slot_id=long_id),
                                 slot_record(slot_id=long_id + "-b")], limit=1)
        self.assertEqual(len(page["next_cursor"]), slots.CURSOR_LENGTH)
        self.assertNotIn(long_id, page["next_cursor"])

    def test_page_bytes_do_not_depend_on_source_property_order(self):
        record = slot_record()
        shuffled = {name: record[name] for name in reversed(list(record))}
        first, _report = page_of([record])
        second, _report = page_of([shuffled])
        self.assertEqual(slots.canonical(first), slots.canonical(second))

    def test_projection_returns_copies_of_the_source_record(self):
        record = slot_record()
        page, _report = page_of([record])
        page["items"][0]["state"] = "retired"
        self.assertEqual(record["state"], "ready")

    def test_duplicate_slot_id_is_refused_instead_of_paged(self):
        with self.assertRaises(slots.SlotRefusal) as caught:
            page_of([slot_record(), slot_record(assignee_agent_id="agent-harness-05")])
        self.assertEqual(caught.exception.code, "UNCERTAIN_OUTCOME")
        self.assertEqual(caught.exception.reason, "slot-source-ambiguous")

    def test_the_assembled_page_is_validated_before_it_is_returned(self):
        page, _report = page_of(three_states())
        self.assertEqual(slots.validate_page(page), page)
        broken = {"items": three_states(), "next_cursor": None, "status": "ok"}
        with self.assertRaises(slots.SchemaError):
            slots.validate_page(broken)

    def test_report_counts_are_complete_and_carry_fixed_tokens_only(self):
        records = [slot_record(slot_id=CANARY),
                   surface_record(surface_id=CANARY),
                   catalog_record(entry_id=CANARY),
                   {"schema": CANARY},
                   slot_record(slot_id=CANARY + "-2", state="retired")]
        page, report = page_of(records)
        self.assertEqual(report["scanned"], 5)
        self.assertEqual(report["projected"], 1)
        self.assertEqual(report["unmapped"], 2)
        self.assertEqual(report["unknown"], 1)
        self.assertEqual(report["invalid"], 1)
        self.assertNotIn(CANARY, slots.canonical(report))
        for entry in report["records"]:
            self.assertEqual(sorted(entry), ["outcome", "reason"])
            self.assertRegex(entry["reason"], r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")


class ClassificationTests(unittest.TestCase):
    """Unknown and unmapped records are reported, never guessed."""

    def test_surface_record_is_reported_unmapped(self):
        page, report = page_of([surface_record()])
        self.assertEqual(page, {"items": [], "next_cursor": None})
        self.assertEqual(report["records"],
                         [{"outcome": "unmapped", "reason": "slot-mapping-absent"}])

    def test_surface_record_with_the_vm_kind_is_still_unmapped(self):
        _page, report = page_of([surface_record(kind="vm", profile_id="perfil2-qemu")])
        self.assertEqual(report["unmapped"], 1)
        self.assertEqual(report["projected"], 0)

    def test_catalog_entry_is_reported_unmapped(self):
        _page, report = page_of([catalog_record()])
        self.assertEqual(report["records"],
                         [{"outcome": "unmapped",
                           "reason": "catalog-entry-has-no-slot-facts"}])

    def test_unknown_schema_and_unknown_shape_are_reported_unknown(self):
        _page, report = page_of([{"schema": "future/v9"}, {"note": "no schema"}, 7])
        self.assertEqual(report["unknown"], 3)
        self.assertEqual([entry["reason"] for entry in report["records"]],
                         ["record-not-an-object", "unknown-record-schema",
                          "unrecognized-record"])

    def test_one_defect_per_case_is_reported_and_the_defect_is_named(self):
        cases = (
            ("state-not-a-slot-state", slot_record(state="active")),
            ("unknown-field-lease-ref", dict(slot_record(), lease_ref="lease-1")),
            ("binding-generation-with-a-leading-zero",
             slot_record(binding_generation="02")),
            ("assignee-not-an-opaque-id", slot_record(assignee_agent_id="agent/2")),
        )
        for name, record in cases:
            with self.subTest(case=name):
                page, report = page_of([record])
                self.assertEqual(page["items"], [])
                self.assertEqual(report["invalid"], 1)
                self.assertEqual(report["records"],
                                 [{"outcome": "invalid",
                                   "reason": "slot-record-fails-schema"}])

    def test_invalid_and_valid_records_share_one_report(self):
        page, report = page_of([slot_record(state="active"), slot_record()])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])
        self.assertEqual(report["invalid"], 1)
        self.assertEqual(report["projected"], 1)

    def test_a_deep_unknown_record_does_not_withhold_a_valid_slot(self):
        # An ordinary record the projection will never emit must not decide
        # whether the valid slots beside it are published. Only the fields
        # classification needs are read, so nesting this module does not
        # inspect cannot refuse the scan.
        nested = {"leaf": "value"}
        for _ in range(9):
            nested = {"child": nested}
        unknown = {"schema": "surface/v0.2",
                   "detail": [nested, {"note": "synthetic"}]}
        page, report = page_of([slot_record(), unknown])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])
        self.assertEqual(report["scanned"], 2)
        self.assertEqual(report["unmapped"], 1)
        self.assertEqual(report["records"],
                         [{"outcome": "unmapped",
                           "reason": "slot-mapping-absent"}])

    def test_a_value_the_projection_never_emits_cannot_refuse_the_scan(self):
        # A hostile value inside an unknown record is never asked anything,
        # because that record is never emitted: it cannot turn the whole read
        # into a refusal while a valid slot sits beside it.
        unknown = {"schema": "future/v9", "detail": HostileText("value")}
        page, report = page_of([slot_record(), unknown])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])
        self.assertEqual(report["records"],
                         [{"outcome": "unknown",
                           "reason": "unknown-record-schema"}])

    def test_a_plain_record_that_is_not_an_object_still_coexists(self):
        page, report = page_of([slot_record(), 7, None, "text", [1, 2]])
        self.assertEqual([item["slot_id"] for item in page["items"]],
                         ["slot-0007"])
        self.assertEqual(report["unknown"], 4)
        self.assertEqual({entry["reason"] for entry in report["records"]},
                         {"record-not-an-object"})

    def test_a_record_key_the_reader_still_owns_is_the_boundary_refusal(self):
        # Keys are the one part of a record classification must read, so a key
        # that is not plain text is refused before anything is looked up.
        for label, record in (
                ("key", {HostileText("slot_id"): "slot-0007"}),
                ("schema", {"schema": HostileText("surface/v0.2")})):
            with self.subTest(part=label):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    page_of([record])
                self.assertEqual((caught.exception.code,
                                  caught.exception.reason),
                                 ("EXECUTOR_FAILED", "slot-reader-failed"))


class PageContractTests(unittest.TestCase):
    """Both transports accept exactly the specification's Page."""

    def test_both_transports_parse_the_same_request_objects(self):
        for document in ({}, {"limit": 1}, {"limit": 256}, {"cursor": "a" * 43}):
            with self.subTest(document=sorted(document)):
                self.assertEqual(slots.parse_page(document, settings=settings()),
                                 slots.check_page_arguments(document,
                                                            settings=settings()))

    def test_both_transports_refuse_the_same_request_objects(self):
        for document in ({"limit": 0}, {"limit": "5"}, {"cursor": None},
                         {"cursor": CANARY}, {"extra": 1}, [], None):
            with self.subTest(document=document):
                with self.assertRaises(slots.PageArgumentError) as direct:
                    slots.parse_page(document, settings=settings())
                result = slots.handle_call(document, environ={})
                self.assertTrue(result.is_error)
                self.assertEqual(result.structured["code"], "invalid_arguments")
                self.assertEqual(result.structured["reason"],
                                 direct.exception.reason)

    def test_absent_fields_take_host_values_not_frozen_ones(self):
        rails = settings(default_limit=7, max_limit=9)
        self.assertEqual(slots.parse_page({}, settings=rails), (None, 7))
        self.assertEqual(slots.parse_page({"limit": 9}, settings=rails),
                         (None, 9))
        with self.assertRaises(slots.PageArgumentError) as caught:
            slots.parse_page({"limit": 10}, settings=rails)
        self.assertEqual(caught.exception.reason, "limit-above-host-ceiling")

    def test_host_configuration_is_read_rather_than_hardcoded(self):
        rails = slots.host_settings({"MV_SLOT_PAGE_LIMIT": "3",
                                     "MV_SLOT_PAGE_LIMIT_MAX": "4",
                                     "MV_SLOT_TIMEOUT_MS": "900"})
        self.assertEqual(
            (rails.default_limit, rails.max_limit, rails.timeout_ms), (3, 4, 900))
        for environ in ({"MV_SLOT_PAGE_LIMIT": "zero"},
                        {"MV_SLOT_PAGE_LIMIT": "0"},
                        {"MV_SLOT_PAGE_LIMIT_MAX": "2", "MV_SLOT_PAGE_LIMIT": "3"},
                        {"MV_SLOT_TIMEOUT_MS": "0"}):
            with self.subTest(environ=sorted(environ)):
                with self.assertRaises(slots.SlotRefusal) as caught:
                    slots.host_settings(environ)
                self.assertEqual(caught.exception.code, "EXECUTOR_FAILED")
                self.assertEqual(caught.exception.reason,
                                 "host-configuration-invalid")

    def test_limit_zero_never_looks_like_a_finished_scan(self):
        with self.assertRaises(slots.PageArgumentError) as caught:
            page_of([slot_record()], limit=0)
        self.assertEqual(caught.exception.reason, "limit-below-minimum")

    def test_a_closed_page_refuses_a_field_the_contract_does_not_define(self):
        with self.assertRaises(slots.PageArgumentError) as caught:
            slots.parse_page({"cursor": None}, settings=settings())
        self.assertEqual(caught.exception.reason, "cursor-not-a-string")

    def test_a_page_can_name_neither_a_reader_nor_a_caller(self):
        for field in ("agent_id", "caller", "reader", "store"):
            with self.subTest(field=field):
                with self.assertRaises(slots.PageArgumentError) as caught:
                    slots.parse_page({field: CANARY}, settings=settings())
                self.assertEqual(caught.exception.reason,
                                 "page-unexpected-field")


class CursorTests(unittest.TestCase):
    """The handle is opaque, caller-scoped and bound to one snapshot."""

    def test_handle_is_opaque_fixed_length_and_position_free(self):
        page, _report = page_of([slot_record(slot_id="slot-0001"),
                                 slot_record(slot_id="slot-0002")], limit=1)
        cursor = page["next_cursor"]
        self.assertEqual(len(cursor), slots.CURSOR_LENGTH)
        self.assertRegex(cursor, r"\A[A-Za-z0-9_-]{43}\Z")
        self.assertNotIn("slot-0001", cursor)
        self.assertNotIn(CALLER, cursor)
        self.assertEqual(slots.check_cursor(cursor), cursor)

    def test_handle_is_deterministic_for_the_same_caller_and_snapshot(self):
        records = three_states()
        first, _report = page_of(records, limit=1)
        second, _report = page_of(records, limit=1)
        self.assertEqual(first["next_cursor"], second["next_cursor"])

    def test_handle_from_another_caller_names_no_position_here(self):
        records = three_states()
        mine, _report = page_of(records, limit=1)
        with self.assertRaises(slots.SlotRefusal) as caught:
            page_of(records, cursor=mine["next_cursor"], limit=1,
                    caller=OTHER_CALLER)
        self.assertEqual(caught.exception.code, "NOT_FOUND")
        self.assertEqual(caught.exception.reason,
                         "continuation-not-in-this-snapshot")

    def test_handle_from_a_different_snapshot_is_refused(self):
        first, _report = page_of(three_states(), limit=1)
        with self.assertRaises(slots.SlotRefusal) as caught:
            page_of(three_states() + [slot_record(slot_id="slot-0011")],
                    cursor=first["next_cursor"], limit=1)
        self.assertEqual(caught.exception.reason,
                         "continuation-not-in-this-snapshot")

    def test_a_changed_record_with_the_same_ids_refuses_the_old_handle(self):
        before = three_states()
        first, _report = page_of(before, limit=1)
        after = three_states()
        after[1] = custody_record(assignee_agent_id="agent-harness-05")
        with self.assertRaises(slots.SlotRefusal) as caught:
            page_of(after, cursor=first["next_cursor"], limit=1)
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_a_changed_source_identity_with_equal_records_is_refused(self):
        records = three_states()
        first, _report = page_of(records, limit=1)
        other_source = slots.snapshot_from_records(
            records, caller=CALLER, source_identity="f" * 64)
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.project_page(other_source, cursor=first["next_cursor"],
                               limit=1, caller=CALLER, settings=settings())
        self.assertEqual(caught.exception.reason,
                         "continuation-not-in-this-snapshot")

    def test_tampered_handle_is_refused(self):
        page, _report = page_of(three_states(), limit=1)
        cursor = page["next_cursor"]
        tampered = ("A" if cursor[0] != "A" else "B") + cursor[1:]
        with self.assertRaises(slots.SlotRefusal) as caught:
            page_of(three_states(), cursor=tampered, limit=1)
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_malformed_handle_is_a_page_argument_error(self):
        for cursor in ("", "short", "x" * (slots.CURSOR_MAX_INPUT + 1),
                       "x" * 43 + "="):
            with self.subTest(length=len(cursor)):
                with self.assertRaises(slots.PageArgumentError):
                    slots.check_cursor(cursor)

    def test_a_malformed_handle_causes_zero_source_reads(self):
        reads = []

        def reader(deadline):
            reads.append(1)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        with self.assertRaises(slots.PageArgumentError):
            slots.list_slots(cursor="not-a-handle", limit=5, caller=CALLER,
                             reader=reader, settings=settings())
        self.assertEqual(reads, [])

    def test_resolution_stops_at_the_named_position(self):
        # The guarantee is one constant-time comparison per candidate, and the
        # scan stops at the match: a handle for the last position costs one
        # comparison per record, a handle naming nothing costs the same.
        records = [slot_record(slot_id="slot-%03d" % index) for index in range(4)]

        def counted_page(cursor):
            calls = []
            original = slots.hmac.compare_digest

            def counting(left, right):
                calls.append(1)
                return original(left, right)

            with mock.patch.object(slots.hmac, "compare_digest", counting):
                page, _report = page_of(records, cursor=cursor, limit=1)
            return page, len(calls)

        last, _report = page_of(records, limit=3)
        # The handle names the third of four positions: three comparisons.
        _page, comparisons = counted_page(last["next_cursor"])
        self.assertEqual(comparisons, 3)
        foreign = slots.encode_cursor("slot-0000", caller=CALLER,
                                     scan_digest="0" * 64)
        with self.assertRaises(slots.SlotRefusal):
            counted_page(foreign)
        calls = []
        with mock.patch.object(slots.hmac, "compare_digest",
                               lambda left, right: calls.append(1) or False):
            with self.assertRaises(slots.SlotRefusal):
                page_of(records, cursor=foreign, limit=1)
        self.assertEqual(len(calls), len(records))


    def test_the_handle_is_pinned_to_the_scan_material(self):
        # The handle is a digest over (caller, operation, snapshot identity,
        # record bytes, position). Pinning its value is what distinguishes an
        # equivalent-looking implementation from the contracted one: dropping
        # any input, or reordering the material, moves these bytes.
        records = [slot_record(), provisioning_record()]
        page, _report = page_of(records, limit=1)
        self.assertEqual(page["next_cursor"],
                         "oS-PNYfu8B_sY39lgyKACi4VHlh0i6wHcAaUEDMFcqs")
        foreign, _report = page_of(records, limit=1, caller=OTHER_CALLER)
        self.assertEqual(foreign["next_cursor"],
                         "x5e_by22F2hitaksp_4HlXlbtHcV0mr2_Zad5ozXpZk")
        # Same records, one changed byte: the handle must move again.
        changed = [slot_record(), provisioning_record(binding_generation="1")]
        moved, _report = page_of(changed, limit=1)
        self.assertNotEqual(moved["next_cursor"], page["next_cursor"])


class QualificationTests(unittest.TestCase):
    """A provisioned session alone is not a qualified slot reader."""

    def test_the_registry_marks_unmapped_production_sources(self):
        by_source = {entry["source"]: entry for entry in slots.SOURCES}
        self.assertNotIn("slot-store", by_source)
        self.assertEqual(by_source["core-surface-mailbox"]["mapping"], "absent")
        self.assertEqual(by_source["catalog-registry"]["mapping"], "absent")

    def test_an_unbound_reader_is_unqualified(self):
        record = slots.qualify()
        self.assertEqual(record["status"], "unqualified")
        self.assertEqual(record["reason"], "slot-reader-unbound")
        self.assertFalse(slots.advertised())

    def test_a_reader_bound_to_another_caller_is_unqualified(self):
        reader = bind_reader([], caller=OTHER_CALLER)
        record = slots.qualify(_Session(), reader=reader)
        self.assertEqual(record["reason"], "slot-reader-caller-mismatch")
        self.assertFalse(slots.advertised(_Session(), reader=reader))

    def test_a_bound_reader_and_an_authenticated_caller_qualify_without_reading(self):
        def unexpected_read():
            self.fail("advertisement opened the reader")

        reader = slots.SlotReader(caller=CALLER, read=unexpected_read)
        record = slots.qualify(_Session(), reader=reader)
        self.assertEqual(record["status"], "qualified")
        self.assertEqual(record["reason"], "slot-reader-bound")
        self.assertEqual(record["caller"], CALLER)
        self.assertTrue(slots.advertised(_Session(), reader=reader))

    def test_a_mailbox_session_alone_never_qualifies(self):
        class _Mailbox:
            session_id = CALLER

            def request(self, body, expect, *, timeout_ms):
                raise AssertionError("never called")

        self.assertFalse(slots.advertised(_Mailbox()))
        self.assertIsNone(slots.provisioned_caller(object()))

    def test_a_bound_reader_without_a_caller_is_unqualified(self):
        record = slots.qualify(_Session(None), reader=bind_reader([]))
        self.assertEqual(record["reason"], "caller-identity-not-provisioned")

    def test_an_invalid_reader_is_unqualified(self):
        reader = slots.SlotReader(caller=CALLER, read=None)
        record = slots.qualify(_Session(), reader=reader)
        self.assertEqual(record["status"], "unqualified")
        self.assertEqual(record["reason"], "slot-reader-invalid")
        self.assertFalse(slots.advertised(_Session(), reader=reader))

    def test_the_qualification_record_never_reaches_a_wire(self):
        record = slots.qualify()
        self.assertEqual(sorted(record), ["caller", "reason", "sources", "status"])
        self.assertNotIn("schema", record)
        self.assertNotIn("op", record)


class CallerAdmissionTests(unittest.TestCase):
    """Caller identity is settled before the source is read at all."""

    MALFORMED = "agent harness!/" + CANARY

    def reader(self, reads, *, caller=None):
        def counted(deadline):
            reads.append(1)
            return slots.Snapshot(source_identity="fixture",
                                  caller=self.MALFORMED if caller is None else caller,
                                  records=[slot_record()])

        return slots.SlotReader(caller=self.MALFORMED, read=counted)

    def test_the_projection_refuses_a_malformed_caller_without_reading(self):
        reads = []
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.list_slots(cursor=None, limit=1, caller=self.MALFORMED,
                             reader=self.reader(reads), settings=settings())
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("FORBIDDEN", "caller-identity-not-provisioned"))
        self.assertEqual(reads, [])

    def test_the_canonical_caller_projects_the_same_fixture(self):
        # Control: the record and the reader are identical to the refusal
        # above; only the caller identity differs, so the refusal is the
        # grammar and not the fixture.
        page, report = page_of([slot_record()])
        self.assertEqual([item["slot_id"] for item in page["items"]], ["slot-0007"])
        self.assertEqual(report["projected"], 1)

    def test_the_boundary_refuses_a_malformed_session_before_reading(self):
        reads = []
        result = call_slot_list({"limit": 1}, _Session(self.MALFORMED),
                                self.reader(reads))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "FORBIDDEN",
                          "reason": "caller-identity-not-provisioned",
                          "retry_after": None, "next_command": None})
        self.assertEqual(reads, [])
        self.assertNotIn(CANARY, result.content[0].text)

    def test_the_cli_refuses_a_malformed_bound_caller_before_reading(self):
        reads = []
        page = Workdir(self).write_page({"limit": 1})
        out, err = io.StringIO(), io.StringIO()
        code = slots.run_cli(["--json-arg", page], out=out, err=err,
                             environ={}, reader=self.reader(reads))
        self.assertEqual((code, err.getvalue()), (3, ""))
        self.assertEqual(json.loads(out.getvalue())["error"],
                         {"code": "FORBIDDEN",
                          "reason": "caller-identity-not-provisioned",
                          "retry_after": None, "next_command": None})
        self.assertEqual(reads, [])
        self.assertNotIn(CANARY, out.getvalue())

    def test_a_snapshot_refuses_a_caller_that_is_not_a_plain_string(self):
        class Caller:
            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

        for caller in (Caller(), 7, "agent-harness".encode("ascii")):
            with self.subTest(caller=type(caller).__name__):
                with self.assertRaises(ValueError):
                    slots.Snapshot(source_identity="fixture", caller=caller,
                                   records=[])

    def test_a_caller_object_never_proves_scope_through_its_own_comparison(self):
        snapshot = rebound_snapshot(source_identity="fixture",
                                    caller=ForgedCaller(OTHER_CALLER),
                                    records=())
        with self.assertRaises(slots.SlotRefusal) as caught:
            slots.project_page(snapshot, cursor=None, limit=1, caller=CALLER,
                               settings=settings(), on_report=lambda _r: None)
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("FORBIDDEN", "snapshot-caller-mismatch"))

    def test_a_forged_caller_never_reaches_the_projection_or_the_reader(self):
        # The forged object overrides both comparisons, so only an exact-type
        # rail can refuse it; the refusal also has to precede every read.
        forger = ForgedCaller(CALLER)
        reads = []
        reader = slots.SlotReader(CALLER,
                                  lambda deadline: reads.append(1) or
                                  slots.snapshot_from_records([slot_record()],
                                                              caller=CALLER))
        with self.subTest(entry="project_page"):
            snapshot = slots.snapshot_from_records([slot_record()], caller=CALLER)
            with self.assertRaises(slots.SlotRefusal) as caught:
                slots.project_page(snapshot, cursor=None, limit=1, caller=forger,
                                   settings=settings(), on_report=lambda _r: None)
            self.assertEqual((caught.exception.code, caught.exception.reason),
                             ("FORBIDDEN", "caller-identity-not-provisioned"))
        with self.subTest(entry="list_slots"):
            with self.assertRaises(slots.SlotRefusal) as caught:
                slots.list_slots(cursor=None, limit=1, caller=forger,
                                 reader=reader.read, settings=settings())
            self.assertEqual((caught.exception.code, caught.exception.reason),
                             ("FORBIDDEN", "caller-identity-not-provisioned"))
        with self.subTest(entry="prepare_call"):
            prepared = slots.prepare_call({"limit": 1}, _Session(forger),
                                          reader=reader)
            self.assertTrue(prepared.is_error)
            self.assertEqual(prepared.structured["error"],
                             {"code": "FORBIDDEN",
                              "reason": "caller-identity-not-provisioned",
                              "retry_after": None, "next_command": None})
        with self.subTest(entry="reader_bound_to_a_forged_caller"):
            forged_reader = slots.SlotReader(forger, reader.read)
            self.assertEqual(
                slots.qualify(_Session(CALLER), reader=forged_reader)["status"],
                "unqualified")
            result = call_slot_list({}, _Session(CALLER), forged_reader)
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error"],
                             {"code": "FORBIDDEN",
                              "reason": "slot-reader-caller-mismatch",
                              "retry_after": None, "next_command": None})
        with self.subTest(entry="cli"):
            # The CLI takes its caller from the bound reader, so the forged
            # object is refused by the identity rail before the binding is
            # even compared.
            page = Workdir(self).write_page({"limit": 1})
            out, err = io.StringIO(), io.StringIO()
            code = slots.run_cli(["--json-arg", page], out=out, err=err,
                                 environ={},
                                 reader=slots.SlotReader(forger, reader.read))
            self.assertEqual((code, err.getvalue()), (3, ""))
            self.assertEqual(json.loads(out.getvalue())["error"],
                             {"code": "FORBIDDEN",
                              "reason": "caller-identity-not-provisioned",
                              "retry_after": None, "next_command": None})
        self.assertEqual(reads, [])


class _Session:
    """A provisioned transport double with one authenticated session."""

    def __init__(self, session_id=CALLER):
        self.session_id = session_id

    def request(self, body, expect, *, timeout_ms):
        raise AssertionError("the slot projection must not open a mailbox")


def call_slot_list(arguments, client, reader=None):
    server = mcp_server.create_server(client=client, slot_reader=reader)
    return asyncio.run(server.call_tool("slot_list", arguments))


class McpBoundaryTests(unittest.TestCase):
    """The MCP boundary answers with the shared Slice 1 envelope."""

    def setUp(self):
        self.enterContext(host_env())

    def test_a_bound_snapshot_is_projected_into_the_shared_envelope(self):
        result = call_slot_list({"limit": 5}, _Session(), bind_reader([slot_record()]))
        self.assertFalse(result.isError)
        envelope = result.structuredContent
        self.assertEqual(envelope["schema"], slots.REPLY_SCHEMA)
        self.assertEqual(envelope["op"], "slot_list")
        self.assertTrue(envelope["ok"])
        self.assertIsNone(envelope["error"])
        self.assertEqual(envelope["evidence"], [])
        self.assertEqual([item["slot_id"] for item in envelope["result"]["items"]],
                         ["slot-0007"])
        self.assertIsNone(envelope["result"]["next_cursor"])
        self.assertEqual(result.content[0].text, slots.canonical(envelope))

    def test_every_lifecycle_state_crosses_the_boundary(self):
        result = call_slot_list({}, _Session(), bind_reader(all_states()))
        items = result.structuredContent["result"]["items"]
        self.assertEqual([item["state"] for item in items],
                         ["ready", "provisioning", "custody_hold", "retired", "stopping"])

    def test_another_callers_snapshot_is_refused(self):
        foreign = bind_reader([slot_record()], caller=OTHER_CALLER)
        result = call_slot_list({}, _Session(), slots.SlotReader(CALLER, foreign.read))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "FORBIDDEN", "reason": "snapshot-caller-mismatch",
                          "retry_after": None, "next_command": None})

    def test_an_unbound_snapshot_is_a_typed_refusal(self):
        result = call_slot_list({}, _Session())
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "UNSUPPORTED_CAPABILITY", "reason": "slot-reader-unbound",
                          "retry_after": None, "next_command": None})

    def test_a_bound_reader_requires_the_same_provisioned_caller_before_reading(self):
        def unexpected_read(deadline):
            self.fail("an unauthorized call opened the reader")

        reader = slots.SlotReader(caller=CALLER, read=unexpected_read)
        for caller, reason in ((None, "caller-identity-not-provisioned"),
                               (OTHER_CALLER, "slot-reader-caller-mismatch")):
            with self.subTest(caller=caller):
                result = call_slot_list({}, _Session(caller), reader)
                self.assertTrue(result.isError)
                self.assertEqual(result.structuredContent["error"],
                                 {"code": "FORBIDDEN", "reason": reason,
                                  "retry_after": None, "next_command": None})

    def test_invalid_arguments_carry_the_four_fields_and_no_echo(self):
        for arguments in ({"limit": 0}, {"cursor": None}, {"extra": CANARY},
                          {"cursor": CANARY}, "not-an-object", [1]):
            with self.subTest(arguments=str(arguments)[:12]):
                result = call_slot_list(arguments, _Session())
                self.assertTrue(result.isError)
                record = result.structuredContent
                self.assertEqual(sorted(record),
                                 ["code", "next_command", "reason", "retry_after"])
                self.assertEqual(record["code"], "invalid_arguments")
                self.assertRegex(record["reason"], r"\A[a-z0-9-]+\Z")
                self.assertIsNone(record["retry_after"])
                self.assertIsNone(record["next_command"])
                self.assertNotIn(CANARY, result.content[0].text)
                self.assertEqual(result.content[0].text,
                                 slots.INPUT_TEXT["input_error"])

    def test_a_missing_module_is_a_complete_install_record(self):
        with mock.patch.object(mcp_server, "_get_slots", side_effect=ImportError):
            result = call_slot_list({}, _Session())
        self.assertTrue(result.isError)
        envelope = result.structuredContent
        self.assertEqual(envelope["schema"], slots.REPLY_SCHEMA)
        self.assertEqual(envelope["op"], slots.OP)
        self.assertFalse(envelope["ok"])
        self.assertIsNone(envelope["result"])
        self.assertEqual(envelope["evidence"], [])
        self.assertEqual(envelope["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "slot-module-missing",
                          "retry_after": None, "next_command": None})
        # The install record is the module's own envelope, byte for byte.
        self.assertEqual(result.content[0].text, slots.canonical(envelope))
        self.assertEqual(result.content[0].text,
                         slots.canonical(slots.refusal_reply(
                             slots.SlotRefusal("EXECUTOR_FAILED",
                                               "slot-module-missing"))))

    def test_a_callerless_snapshot_is_refused_at_the_boundary(self):
        snapshot = slots.Snapshot(source_identity="fixture",
                                  caller=None, records=[slot_record()])
        result = call_slot_list({}, _Session(),
                                slots.SlotReader(CALLER, lambda deadline: snapshot))
        self.assertTrue(result.isError)
        self.assertIsNone(result.structuredContent["result"])
        self.assertEqual(result.structuredContent["error"],
                         {"code": "FORBIDDEN", "reason": "snapshot-caller-mismatch",
                          "retry_after": None, "next_command": None})

    def test_a_bare_record_sequence_is_refused_at_the_boundary(self):
        result = call_slot_list({}, _Session(),
                                slots.SlotReader(CALLER,
                                                 lambda deadline: [slot_record()]))
        self.assertTrue(result.isError)
        self.assertIsNone(result.structuredContent["result"])
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "slot-reader-not-a-snapshot",
                          "retry_after": None, "next_command": None})

    def test_a_reader_chosen_refusal_never_reaches_the_boundary(self):
        # The reader supplies a reason, a retry interval and a command naming a
        # synthetic private profile; none of it may be published.
        remedy = "--json-arg /home/private/profile-" + CANARY + ".json"

        def reader_chose(deadline):
            raise slots.SlotRefusal("BUSY", "reader-chose-this", retry_after=30,
                                    next_command=remedy)

        result = call_slot_list({}, _Session(),
                                slots.SlotReader(CALLER, reader_chose))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED", "reason": "slot-reader-failed",
                          "retry_after": None, "next_command": None})
        self.assertNotIn(CANARY, result.content[0].text)
        self.assertNotIn("reader-chose-this", result.content[0].text)

    def test_a_deferred_reader_refusal_never_chooses_the_answer(self):
        # A reader may hand back a Snapshot subclass whose accessor raises a
        # refusal that names a private profile. Nothing it supplies may reach
        # the boundary: the transport answers with its own fixed fields.
        remedy = "--json-arg /home/private/profile-" + CANARY + ".json"

        class Deferred(slots.Snapshot):
            __slots__ = ()

            def __init__(self):
                self.source_identity = "fixture"
                self.caller = CALLER

            @property
            def records(self):
                raise slots.SlotRefusal("BUSY", "reader-chose-this",
                                        retry_after=30, next_command=remedy)

        deferred = Deferred()
        result = call_slot_list({}, _Session(),
                                slots.SlotReader(CALLER, lambda deadline: deferred))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "slot-reader-not-a-snapshot",
                          "retry_after": None, "next_command": None})
        self.assertNotIn(CANARY, result.content[0].text)
        self.assertNotIn("reader-chose-this", result.content[0].text)

    def test_argument_faults_are_decided_before_the_reader_is_opened(self):
        reads = []
        reader = slots.SlotReader(CALLER, lambda deadline: reads.append(1))
        for arguments, reason in (({"limit": 0}, "limit-below-minimum"),
                                  ({"page": 1}, "page-unexpected-field"),
                                  ({"cursor": CANARY}, "cursor-not-a-handle")):
            with self.subTest(reason=reason):
                prepared = slots.prepare_call(arguments, _Session(), reader=reader)
                self.assertTrue(prepared.is_error)
                self.assertEqual(prepared.structured,
                                 {"code": "invalid_arguments", "reason": reason,
                                  "retry_after": None, "next_command": None})
        self.assertEqual(reads, [])

    def test_qualification_is_decided_before_the_reader_is_opened(self):
        prepared = slots.prepare_call({"limit": 1}, _Session(),
                                      reader=slots.SlotReader(OTHER_CALLER,
                                                              lambda deadline: None))
        self.assertTrue(prepared.is_error)
        self.assertEqual(prepared.structured["error"],
                         {"code": "FORBIDDEN", "reason": "slot-reader-caller-mismatch",
                          "retry_after": None, "next_command": None})

    def test_a_prepared_call_carries_one_deadline_for_the_read_and_the_wait(self):
        prepared = slots.prepare_call({"limit": 1}, _Session(),
                                      reader=bind_reader([slot_record()]))
        self.assertIsInstance(prepared, slots.PreparedCall)
        self.assertEqual(prepared.deadline.budget_ms, 5000)
        self.assertGreater(prepared.deadline.remaining_ms(), 0)
        answer = slots.complete_call(prepared)
        self.assertFalse(answer.is_error)
        self.assertEqual([item["slot_id"] for item in
                          answer.structured["result"]["items"]], ["slot-0007"])

    def test_reads_are_bounded_so_a_stuck_source_answers_plainly(self):
        hold = threading.Event()
        self.addCleanup(hold.set)

        def stuck(deadline):
            hold.wait(30)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        server = mcp_server.create_server(
            client=_Session(), slot_reader=slots.SlotReader(CALLER, stuck))
        with host_env(MV_SLOT_TIMEOUT_MS="25"):
            answers = [asyncio.run(server.call_tool("slot_list", {}))
                       for _ in range(8)]
        reasons = [answer.structuredContent["error"]["reason"] for answer in answers]
        self.assertEqual(len(answers), 8)
        self.assertTrue(all(answer.isError for answer in answers))
        self.assertGreaterEqual(reasons.count("slot-read-capacity-exhausted"), 1)
        self.assertGreaterEqual(reasons.count("slot-reader-timeout"), 1)
        self.assertEqual(set(reasons) - {"slot-reader-timeout",
                                        "slot-read-capacity-exhausted"}, set())
        # The executor that serves stdin was never occupied by those reads.
        pong = asyncio.run(asyncio.wait_for(asyncio.to_thread(lambda: "pong"), 5.0))
        self.assertEqual(pong, "pong")

    def test_every_successful_read_releases_its_admission(self):
        # One long-lived server, more reads than it admits at once: the release
        # is what keeps the success path alive, so deleting it must fail here.
        server = mcp_server.create_server(client=_Session(),
                                          slot_reader=bind_reader([slot_record()]))
        answers = [asyncio.run(server.call_tool("slot_list", {}))
                   for _ in range(mcp_server.SLOT_READ_LIMIT + 1)]
        self.assertEqual([answer.isError for answer in answers],
                         [False] * len(answers))
        self.assertEqual(self.settled_live(server.slot_worker), 0)

    def test_an_abandoned_read_releases_its_admission(self):
        # A read that outlives its budget is abandoned when its loop closes.
        # Its admission must come back to a worker the same server reuses, or
        # a later call would be refused as busy with nothing running.
        gate = threading.Event()
        self.addCleanup(gate.set)

        def held(deadline):
            gate.wait(30)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        server = mcp_server.create_server(
            client=_Session(), slot_reader=slots.SlotReader(CALLER, held))
        with host_env(MV_SLOT_TIMEOUT_MS="20"):
            answers = [asyncio.run(server.call_tool("slot_list", {}))
                       for _ in range(mcp_server.SLOT_READ_LIMIT)]
        self.assertEqual([answer.structuredContent["error"]["reason"]
                          for answer in answers],
                         ["slot-reader-timeout"] * len(answers))
        gate.set()
        self.assertEqual(self.settled_live(server.slot_worker), 0,
                         "an abandoned read kept its admission")
        with host_env(MV_SLOT_TIMEOUT_MS="300"):
            answer = asyncio.run(server.call_tool("slot_list", {}))
        self.assertFalse(answer.isError)
        self.assertEqual(self.settled_live(server.slot_worker), 0)

    @staticmethod
    def settled_live(worker, *, seconds=5):
        """Return the worker's live count once it settles, or what it ends at.

        A read releases its admission on its own thread *after* it hands the
        answer to the loop, so ``_live`` can still be one at the instant a
        caller's await returns. The property here is that the admission comes
        back at all, so this waits for it instead of reading it once; a read
        that never releases still reports one.
        """
        deadline = time.monotonic() + seconds
        while worker._live and time.monotonic() < deadline:
            time.sleep(0.005)
        return worker._live

    def test_a_thread_that_never_starts_releases_its_admission(self):
        worker = mcp_server._SlotWorker(limit=1)

        async def scenario():
            with mock.patch.object(mcp_server.threading, "Thread",
                                   side_effect=RuntimeError("cannot start thread")):
                with self.assertRaises(RuntimeError):
                    worker.submit(lambda: "never")
            self.assertEqual(worker._live, 0)
            return await asyncio.wait_for(worker.submit(lambda: "ok"), 5.0)

        self.assertEqual(asyncio.run(scenario()), "ok")
        self.assertEqual(self.settled_live(worker), 0)

    def test_a_closed_admission_is_not_backpressure(self):
        server = mcp_server.create_server(client=_Session(),
                                          slot_reader=bind_reader([]))
        server.slot_worker.close()
        answer = asyncio.run(server.call_tool("slot_list", {}))
        self.assertTrue(answer.isError)
        self.assertEqual(answer.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED", "reason": "projection-failed",
                          "retry_after": None, "next_command": None})
        self.assertNotEqual(answer.content[0].text, slots.capacity_result().text)

    def test_a_closed_worker_stops_admitting_reads(self):
        worker = mcp_server._SlotWorker()

        async def scenario():
            worker.close()
            with self.assertRaises(mcp_server._SlotReadClosed):
                worker.submit(lambda: "never")

        asyncio.run(scenario())
        self.assertEqual(worker._live, 0)

    def test_serve_stops_admitting_reads_when_its_loop_fails(self):
        seen = {}

        async def failed(server, reader, writer):
            seen["server"] = server
            raise RuntimeError("frame loop failed")

        async def scenario():
            with mock.patch.object(mcp_server, "_serve_frames", new=failed):
                with self.assertRaises(RuntimeError):
                    await mcp_server.serve(client=_Session())

        asyncio.run(scenario())
        self.assertTrue(seen["server"].slot_worker._closed)

    def test_a_read_that_raises_outside_exception_is_answered(self):
        # A reader is untrusted code: SystemExit or KeyboardInterrupt from one
        # read must not end the serial loop with a traceback.
        def exploded(deadline):
            raise SystemExit("reader gave up")

        result = call_slot_list({}, _Session(), slots.SlotReader(CALLER, exploded))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED", "reason": "projection-failed",
                          "retry_after": None, "next_command": None})
        self.assertNotIn("reader gave up", result.content[0].text)

    def test_a_spent_budget_never_opens_the_reader(self):
        reads = []

        def counted(deadline):
            reads.append(deadline.remaining_ms())
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        prepared = slots.prepare_call({"limit": 1}, _Session(),
                                      reader=slots.SlotReader(CALLER, counted))
        self.assertIsInstance(prepared, slots.PreparedCall)
        prepared.deadline.expires_ns = time.monotonic_ns() - 1
        answer = slots.complete_call(prepared)
        self.assertTrue(answer.is_error)
        self.assertEqual(answer.structured["error"],
                         {"code": "UNCERTAIN_OUTCOME",
                          "reason": "slot-reader-timeout",
                          "retry_after": None, "next_command": None})
        self.assertEqual(reads, [])

    def test_a_read_that_spends_its_budget_is_a_typed_timeout(self):
        def over_budget(deadline):
            time.sleep(0.06)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        with host_env(MV_SLOT_TIMEOUT_MS="1"):
            result = call_slot_list({}, _Session(),
                                    slots.SlotReader(CALLER, over_budget))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "UNCERTAIN_OUTCOME",
                          "reason": "slot-reader-timeout",
                          "retry_after": None, "next_command": None})

    def test_a_reader_that_reports_its_timeout_is_refused_the_same_way(self):
        def gave_up(deadline):
            raise slots.ReadTimeout("host-budget-spent")

        result = call_slot_list({}, _Session(),
                                slots.SlotReader(CALLER, gave_up))
        self.assertEqual(result.structuredContent["error"],
                         {"code": "UNCERTAIN_OUTCOME",
                          "reason": "slot-reader-timeout",
                          "retry_after": None, "next_command": None})

    def test_a_spent_budget_does_not_block_the_next_request(self):
        calls = []

        def slow_once(deadline):
            calls.append(1)
            if len(calls) == 1:
                time.sleep(0.4)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        reader = slots.SlotReader(CALLER, slow_once)
        with host_env(MV_SLOT_TIMEOUT_MS="300"):
            first = call_slot_list({}, _Session(), reader)
            second = call_slot_list({}, _Session(), reader)
        self.assertTrue(first.isError)
        self.assertEqual(first.structuredContent["error"]["reason"],
                         "slot-reader-timeout")
        self.assertFalse(second.isError)
        self.assertEqual([item["slot_id"] for item in
                          second.structuredContent["result"]["items"]],
                         ["slot-0007"])

    def test_invalid_host_configuration_is_not_an_argument_fault(self):
        with host_env(MV_SLOT_PAGE_LIMIT="zero"):
            result = call_slot_list({"limit": 1}, _Session())
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["schema"], slots.REPLY_SCHEMA)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "host-configuration-invalid",
                          "retry_after": None, "next_command": None})

    def test_a_native_reader_failure_is_a_typed_refusal(self):
        def read_failed(deadline):
            raise OSError(CANARY)

        result = call_slot_list({}, _Session(), slots.SlotReader(CALLER, read_failed))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED", "reason": "slot-reader-failed",
                          "retry_after": None, "next_command": None})
        self.assertNotIn(CANARY, result.content[0].text)

    def test_the_projection_does_not_resolve_the_legacy_tool_module(self):
        with mock.patch.object(mcp_server, "_get_tools", side_effect=ImportError):
            result = call_slot_list({"limit": 1}, _Session(), bind_reader([slot_record()]))
        self.assertFalse(result.isError)
        self.assertTrue(result.structuredContent["ok"])

    def test_refusals_never_carry_a_traceback(self):
        for arguments in ({"limit": 0}, {}, {"cursor": CANARY}):
            with self.subTest(arguments=sorted(arguments)):
                result = call_slot_list(arguments, _Session())
                text = result.content[0].text
                self.assertNotIn("Traceback", text)
                self.assertNotIn('File "', text)
                self.assertNotIn(CANARY, text)

    def test_advertisement_follows_the_bound_snapshot(self):
        bound = mcp_server.create_server(client=_Session(), slot_reader=bind_reader([]))
        offered = asyncio.run(bound.list_tools())
        self.assertIn("slot_list", [tool.name for tool in offered])
        hidden = asyncio.run(mcp_server.create_server(client=_Session()).list_tools())
        self.assertNotIn("slot_list", [tool.name for tool in hidden])
        self.assertEqual([tool.name for tool in hidden],
                         ["mv_observe", "mv_list", "mv_propose", "mv_wait_verify"])


    def test_a_record_with_its_own_behavior_cannot_choose_the_refusal(self):
        # A reader may hand over records that answer lookups or comparisons
        # themselves. Records are materialized into owned plain data before
        # anything looks at one, so the refusal here is this boundary's.
        for label, record in (
                ("mapping", HostileMapping(slot_record())),
                ("text", slot_record(slot_id=HostileText("slot-0007")))):
            with self.subTest(record=label):
                result = call_slot_list({"limit": 1}, _Session(),
                                        bind_reader([record]))
                self.assertTrue(result.isError)
                self.assertEqual(result.structuredContent["error"],
                                 {"code": "EXECUTOR_FAILED",
                                  "reason": "slot-reader-failed",
                                  "retry_after": None, "next_command": None})
                self.assertNotIn("slot-read-capacity-exhausted",
                                 result.content[0].text)


class CliTests(unittest.TestCase):
    """The CLI validates the Page, then answers through the same envelope."""

    def setUp(self):
        self.work = Workdir(self)
        self.page = self.work.write_page({"limit": 2})

    def run_cli(self, argv, *, reader=None):
        out, err = io.StringIO(), io.StringIO()
        code = slots.run_cli(argv, out=out, err=err, environ={}, reader=reader)
        return code, out.getvalue(), err.getvalue()

    def test_a_bound_snapshot_emits_a_nonempty_page_and_exits_zero(self):
        code, out, err = self.run_cli(
            ["--json-arg", self.page], reader=bind_reader(three_states()))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        envelope = json.loads(out)
        self.assertEqual(envelope["schema"], slots.REPLY_SCHEMA)
        self.assertTrue(envelope["ok"])
        self.assertIsNone(envelope["error"])
        self.assertEqual(len(envelope["result"]["items"]), 2)
        self.assertRegex(envelope["result"]["next_cursor"], r"\A[A-Za-z0-9_-]{43}\Z")

    def test_the_cli_follows_its_continuation_to_a_null_cursor(self):
        reader = bind_reader(three_states())
        seen, cursor, pages = [], None, 0
        while True:
            page = self.page if cursor is None else self.work.write_page(
                {"limit": 2, "cursor": cursor}, name="page-%d.json" % pages)
            code, out, err = self.run_cli(["--json-arg", page], reader=reader)
            self.assertEqual((code, err), (0, ""))
            result = json.loads(out)["result"]
            seen.extend(item["slot_id"] for item in result["items"])
            cursor = result["next_cursor"]
            pages += 1
            if cursor is None:
                break
            self.assertLess(pages, 6)
        self.assertEqual(seen, ["slot-0008", "slot-0009", "slot-0010"])
        self.assertEqual(pages, 2)

    def test_an_unbound_reader_is_a_typed_refusal_with_exit_three(self):
        code, out, err = self.run_cli(["--json-arg", self.page])
        self.assertEqual((code, err), (3, ""))
        envelope = json.loads(out)
        self.assertEqual(envelope["schema"], slots.REPLY_SCHEMA)
        self.assertFalse(envelope["ok"])
        self.assertIsNone(envelope["result"])
        self.assertEqual(envelope["error"],
                         {"code": "UNSUPPORTED_CAPABILITY",
                          "reason": "slot-reader-unbound",
                          "retry_after": None, "next_command": None})

    def test_a_reader_that_exits_the_process_is_a_fixed_refusal(self):
        # A reader raising SystemExit must not choose the CLI's exit code: exit
        # 0 with empty stdout would report a page the caller never received.
        def exits(deadline):
            raise SystemExit(0)

        code, out, err = self.run_cli(["--json-arg", self.page],
                                      reader=slots.SlotReader(CALLER, exits))
        self.assertEqual((code, err), (3, ""))
        envelope = json.loads(out)
        self.assertFalse(envelope["ok"])
        self.assertIsNone(envelope["result"])
        self.assertEqual(envelope["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "projection-failed",
                          "retry_after": None, "next_command": None})

    def test_a_missing_caller_is_forbidden(self):
        reader = slots.SlotReader(caller=None, read=bind_reader([slot_record()]).read)
        code, out, _err = self.run_cli(["--json-arg", self.page],
                                       reader=reader)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["error"]["code"], "FORBIDDEN")
        self.assertEqual(json.loads(out)["error"]["reason"],
                         "caller-identity-not-provisioned")

    def test_another_callers_snapshot_is_forbidden(self):
        foreign = bind_reader([slot_record()], caller=OTHER_CALLER)
        code, out, _err = self.run_cli(
            ["--json-arg", self.page],
            reader=slots.SlotReader(CALLER, foreign.read))
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["error"]["reason"],
                         "snapshot-caller-mismatch")

    def test_a_callerless_snapshot_is_forbidden_on_the_cli(self):
        snapshot = slots.Snapshot(source_identity="fixture",
                                  caller=None, records=[slot_record()])
        code, out, err = self.run_cli(
            ["--json-arg", self.page],
            reader=slots.SlotReader(CALLER, lambda deadline: snapshot))
        self.assertEqual((code, err), (3, ""))
        self.assertEqual(json.loads(out)["error"],
                         {"code": "FORBIDDEN", "reason": "snapshot-caller-mismatch",
                          "retry_after": None, "next_command": None})

    def test_a_bare_record_sequence_is_refused_on_the_cli(self):
        code, out, err = self.run_cli(
            ["--json-arg", self.page],
            reader=slots.SlotReader(CALLER, lambda deadline: [slot_record()]))
        self.assertEqual((code, err), (3, ""))
        self.assertEqual(json.loads(out)["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "slot-reader-not-a-snapshot",
                          "retry_after": None, "next_command": None})

    def test_a_deferred_reader_refusal_never_reaches_the_cli(self):
        remedy = "--json-arg /home/private/profile-" + CANARY + ".json"

        class Deferred(slots.Snapshot):
            __slots__ = ()

            def __init__(self):
                self.source_identity = "fixture"
                self.caller = CALLER

            @property
            def records(self):
                raise slots.SlotRefusal("BUSY", "reader-chose-this",
                                        retry_after=30, next_command=remedy)

        deferred = Deferred()
        out, err = io.StringIO(), io.StringIO()
        code = slots.run_cli(
            ["--json-arg", self.page], out=out, err=err, environ={},
            reader=slots.SlotReader(CALLER, lambda deadline: deferred))
        self.assertEqual((code, err.getvalue()), (3, ""))
        self.assertEqual(json.loads(out.getvalue())["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "slot-reader-not-a-snapshot",
                          "retry_after": None, "next_command": None})
        self.assertNotIn(CANARY, out.getvalue())
        self.assertNotIn("Traceback", out.getvalue())

    def test_a_reader_chosen_refusal_never_reaches_the_cli(self):
        remedy = "--json-arg /home/private/profile-" + CANARY + ".json"

        def reader_chose(deadline):
            raise slots.SlotRefusal("BUSY", "reader-chose-this", retry_after=30,
                                    next_command=remedy)

        code, out, err = self.run_cli(
            ["--json-arg", self.page],
            reader=slots.SlotReader(CALLER, reader_chose))
        self.assertEqual((code, err), (3, ""))
        self.assertEqual(json.loads(out)["error"],
                         {"code": "EXECUTOR_FAILED", "reason": "slot-reader-failed",
                          "retry_after": None, "next_command": None})
        self.assertNotIn(CANARY, out + err)
        self.assertNotIn("reader-chose-this", out + err)
        self.assertNotIn("/home/private", out + err)

    def test_a_read_that_spends_its_budget_is_a_typed_timeout_on_the_cli(self):
        # The CLI has no transport wait behind the module, so this control
        # isolates the projection's own post-read budget check.
        def over_budget(deadline):
            time.sleep(0.06)
            return slots.snapshot_from_records([slot_record()], caller=CALLER)

        out, err = io.StringIO(), io.StringIO()
        code = slots.run_cli(
            ["--json-arg", self.page], out=out, err=err,
            environ={"MV_SLOT_TIMEOUT_MS": "1"},
            reader=slots.SlotReader(CALLER, over_budget))
        self.assertEqual((code, err.getvalue()), (3, ""))
        self.assertEqual(json.loads(out.getvalue())["error"],
                         {"code": "UNCERTAIN_OUTCOME",
                          "reason": "slot-reader-timeout",
                          "retry_after": None, "next_command": None})

    def test_missing_json_arg_is_one_fixed_usage_record(self):
        code, out, err = self.run_cli([])
        self.assertEqual((code, out), (2, ""))
        record = json.loads(err)
        self.assertEqual(sorted(record),
                         ["code", "error", "next_command", "reason",
                          "retry_after", "verdict"])
        self.assertEqual(record["verdict"], "refuse")
        self.assertEqual(record["code"], "usage_error")
        self.assertEqual(record["reason"], "json-arg-required")
        self.assertIsNone(record["next_command"])

    def test_malformed_page_is_one_fixed_input_record(self):
        for document in ({"limit": 0}, {"extra": 1}, {"cursor": None}):
            with self.subTest(document=sorted(document)):
                path = self.work.write_page(document, name="bad.json")
                code, out, err = self.run_cli(["--json-arg", path])
                self.assertEqual((code, out), (2, ""))
                record = json.loads(err)
                self.assertEqual(record["code"], "input_error")
                self.assertEqual(record["error"],
                                 slots.INPUT_TEXT["input_error"])

    def test_unreadable_page_is_refused_without_a_traceback(self):
        missing = os.path.join(self.work.path, "absent.json")
        code, out, err = self.run_cli(["--json-arg", missing])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(json.loads(err)["reason"], "page-unreadable")
        self.assertNotIn("Traceback", err)

    def test_strict_json_rejects_duplicate_keys_and_non_finite_numbers(self):
        for text in ('{"limit":1,"limit":1}', '{"limit":NaN}', '{"limit":Infinity}'):
            with self.subTest(text=text):
                path = Path(self.work.path) / "bad.json"
                path.write_text(text, encoding="utf-8")
                code, out, err = self.run_cli(["--json-arg", str(path)])
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(json.loads(err)["reason"], "page-not-json")

    def test_the_byte_cap_refuses_a_truncated_page(self):
        path = Path(self.work.path) / "oversize.json"
        path.write_text("{}" + " " * (slots.MAX_PAGE_BYTES - 1), encoding="utf-8")
        code, out, err = self.run_cli(["--json-arg", str(path)])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(json.loads(err)["reason"], "page-above-cap")

    def test_caller_input_is_never_echoed_by_any_refusal(self):
        path = self.work.write_page({"cursor": CANARY}, name="canary.json")
        code, out, err = self.run_cli(["--json-arg", path])
        self.assertEqual(code, 2)
        self.assertNotIn(CANARY, out + err)
        code, out, err = self.run_cli(["--json-arg", self.page])
        self.assertEqual(code, 3)
        self.assertNotIn(self.page, out + err)

    def test_output_failure_is_settled_inside_the_boundary(self):
        err = io.StringIO()
        code = slots.run_cli(
            ["--json-arg", self.page],
            out=_Broken(), err=err, environ={}, reader=bind_reader([slot_record()]))
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err.getvalue())["reason"], "output-unwritable")

    def test_a_full_output_sink_does_not_escape_with_a_traceback(self):
        self.assertTrue(os.path.exists("/dev/full"),
                        "this platform must provide /dev/full")
        launch = """
from metaviewer_agents import mvctl, slots
caller = "agent-fixture"
reader = slots.SlotReader(caller, lambda deadline: slots.snapshot_from_records([], caller=caller))
raise SystemExit(mvctl.run(slot_reader=reader))
"""
        with host_env(), open("/dev/full", "w", encoding="utf-8") as sink:
            completed = subprocess.run(
                [sys.executable, "-B", "-c", launch, "slot", "list",
                 "--json-arg", self.page],
                cwd=ROOT, stdout=sink,
                stderr=subprocess.PIPE, timeout=60, check=False)
        self.assertEqual(completed.returncode, 2)
        stderr = completed.stderr.decode("utf-8", "replace")
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("Exception ignored", stderr)
        self.assertNotIn("OSError", stderr)
        self.assertEqual(json.loads(stderr.splitlines()[-1])["reason"], "output-unwritable")

    def test_an_absent_standard_stream_is_a_settled_refusal(self):
        # CPython binds None to a standard stream whose descriptor was closed
        # before the process started. That is an unwritable sink, not a
        # traceback: the settled exit code and its record must survive it.
        err = io.StringIO()
        with mock.patch.object(slots.sys, "stdout", None):
            code = slots.run_cli(["--json-arg", self.page], err=err, environ={},
                                 reader=bind_reader([]))
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err.getvalue())["reason"], "output-unwritable")
        with mock.patch.object(slots.sys, "stdout", None), \
                mock.patch.object(slots.sys, "stderr", None):
            self.assertEqual(
                slots.run_cli(["--json-arg", self.page], environ={},
                              reader=bind_reader([])), 2)

    def test_a_closed_stdout_descriptor_does_not_escape_with_a_traceback(self):
        launch = (
            "from metaviewer_agents import mvctl, slots\n"
            "caller = 'agent-fixture'\n"
            "reader = slots.SlotReader(caller, lambda deadline: "
            "slots.snapshot_from_records([], caller=caller))\n"
            "raise SystemExit(mvctl.run(slot_reader=reader))\n")
        with host_env():
            closed = subprocess.run(
                ["/bin/sh", "-c",
                 'exec 1>&-; exec "$0" -B -c "$1" slot list --json-arg "$2"',
                 sys.executable, launch, self.page],
                cwd=ROOT, capture_output=True, timeout=60, check=False)
            silent = subprocess.run(
                ["/bin/sh", "-c",
                 'exec 1>&- 2>&-; exec "$0" -B -c "$1" slot list --json-arg "$2"',
                 sys.executable, launch, self.page],
                cwd=ROOT, capture_output=True, timeout=60, check=False)
        self.assertEqual((closed.returncode, silent.returncode), (2, 2))
        self.assertNotIn(b"Traceback", closed.stderr)
        self.assertNotIn(b"AttributeError", closed.stderr)
        self.assertEqual(json.loads(closed.stderr.splitlines()[-1])["reason"],
                         "output-unwritable")

    def test_a_record_object_the_reader_still_owns_never_reaches_the_source(self):
        class Lazy:
            def __iter__(self):
                raise AssertionError("the projection iterated the reader's object")

        snapshot = rebound_snapshot(source_identity="fixture", caller=CALLER,
                                    records=Lazy())
        code, out, err = self.run_cli(
            ["--json-arg", self.page],
            reader=slots.SlotReader(CALLER, lambda deadline: snapshot))
        self.assertEqual((code, err), (3, ""))
        self.assertEqual(json.loads(out)["error"]["reason"],
                         "slot-reader-not-a-snapshot")

    def test_mvctl_wires_both_spellings_and_nothing_else(self):
        def invoke(argv):
            with host_env():
                return subprocess.run(
                    [sys.executable, "-B", "-m", "metaviewer_agents.mvctl", *argv],
                    cwd=ROOT, capture_output=True, timeout=30, check=False)

        for command in (["slot", "list"], ["slot-list"]):
            with self.subTest(command=command):
                result = invoke([*command, "--json-arg", self.page])
                self.assertEqual((result.returncode, result.stderr), (3, b""))
                self.assertEqual(json.loads(result.stdout)["error"]["reason"],
                                 "slot-reader-unbound")
        for argv in (["slot"], ["slot", "create"], ["slot", "attach"], ["slot", "focus"],
                     ["slot", "stop"], ["list"], ["mv_list"]):
            with self.subTest(argv=argv):
                result = invoke([*argv, "--json-arg", self.page])
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertEqual(json.loads(result.stderr)["code"], "usage_error")
        for flag in ("--surface-id", "--proposal-id", "--session-id", "--limit"):
            with self.subTest(flag=flag):
                result = invoke(["slot", "list", "--json-arg", self.page, flag, CANARY])
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertNotIn(CANARY.encode(), result.stderr)
                self.assertEqual(json.loads(result.stderr), {
                    "verdict": "refuse", "code": "usage_error", "error": "invalid command line",
                    "reason": "unknown-argument", "retry_after": None, "next_command": None,
                })


class _Broken:
    """A sink that fails on both the descriptor and the buffered path."""

    def fileno(self):
        raise OSError("no descriptor")

    def write(self, _text):
        raise OSError("no space left on device")

    def flush(self):
        raise OSError("no space left on device")


class ReplyTests(unittest.TestCase):
    """The envelope is closed and its two branches are exclusive."""

    def test_reply_shape_is_closed(self):
        envelope = slots.reply({"items": [], "next_cursor": None})
        self.assertEqual(sorted(envelope),
                         ["error", "evidence", "ok", "op", "request_id",
                          "result", "schema"])
        self.assertEqual(envelope["schema"], slots.REPLY_SCHEMA)
        self.assertEqual(envelope["op"], "slot_list")
        self.assertTrue(envelope["ok"])
        self.assertIsNone(envelope["error"])
        self.assertEqual(envelope["evidence"], [])

    def test_refusal_reply_carries_the_error_branch_only(self):
        envelope = slots.refusal_reply(
            slots.SlotRefusal("NOT_FOUND", "continuation-not-in-this-snapshot"))
        self.assertFalse(envelope["ok"])
        self.assertIsNone(envelope["result"])
        self.assertEqual(envelope["error"],
                         {"code": "NOT_FOUND",
                          "reason": "continuation-not-in-this-snapshot",
                          "retry_after": None, "next_command": None})

    def test_refusal_rejects_anything_outside_the_contract(self):
        for code, reason, kwargs in (
            ("NOT_A_CODE", "fixed-token", {}),
            ("NOT_FOUND", "Not A Token", {}),
            ("NOT_FOUND", "fixed-token", {"retry_after": -1}),
            ("NOT_FOUND", "fixed-token", {"retry_after": "5"}),
            ("NOT_FOUND", "fixed-token", {"next_command": ""}),
            ("NOT_FOUND", "fixed-token", {"next_command": 7}),
        ):
            with self.subTest(code=code, reason=reason, kwargs=sorted(kwargs)):
                with self.assertRaises(ValueError):
                    slots.SlotRefusal(code, reason, **kwargs)

    def test_next_command_stays_null_when_no_recovery_is_verified(self):
        self.assertIsNone(slots.SlotRefusal(
            "UNSUPPORTED_CAPABILITY", "slot-reader-unbound").next_command)
        self.assertIsNone(slots.SlotRefusal(
            "FORBIDDEN", "caller-identity-not-provisioned").record["next_command"])

    def test_every_code_has_one_fixed_text(self):
        for code in sorted(slots.REFUSAL_CODES):
            refusal = slots.SlotRefusal(code, "fixed-token")
            self.assertEqual(refusal.text, slots.REFUSAL_TEXT[code])
            self.assertNotIn("fixed-token", refusal.text)


class NegativeControlTests(unittest.TestCase):
    """Each reachable guard has a fixture that violates only that guard."""

    # Each case violates exactly one record-local guard of $defs.Slot.allOf.
    ISOLATED = (
        ("custody-hold-without-retained-charge",
         slot_record(state="custody_hold", charge="pending",
                     assignee_agent_id=None, resource_ref=None, desk_id=None,
                     grant_ref=None, focus="available")),
        ("ready-without-a-bound-desk",
         slot_record(state="ready", desk_id=None, focus="available",
                     charge="pending")),
        ("focus-held-on-an-unrecorded-launch",
         slot_record(state="provisioning", focus="held",
                     assignee_agent_id=None, resource_ref=None, desk_id=None,
                     grant_ref=None, charge="pending")),
        ("released-charge-on-a-live-binding",
         slot_record(state="ready", charge="released", focus="available")),
    )

    def test_each_isolated_fixture_violates_exactly_one_guard(self):
        for name, record in self.ISOLATED:
            with self.subTest(case=name):
                self.assertEqual(len(violated_guards(record)), 1)

    def test_the_guard_is_what_refuses_the_record_not_the_fixture(self):
        for name, record in self.ISOLATED:
            with self.subTest(case=name):
                page, report = page_of([record])
                self.assertEqual(page["items"], [])
                self.assertEqual(report["invalid"], 1)

    def test_removing_one_guard_accepts_exactly_its_own_fixture(self):
        root = slots.load_schema()
        slot = root["$defs"]["Slot"]
        for index, (name, record) in enumerate(self.ISOLATED):
            with self.subTest(case=name):
                mutated = dict(slot)
                mutated["allOf"] = [branch for position, branch
                                    in enumerate(slot["allOf"])
                                    if position != index]
                variant = {"$schema": root["$schema"], "$id": root["$id"],
                           "$ref": root.get("$ref"),
                           "$defs": dict(root["$defs"], Slot=mutated)}
                with mock.patch.dict(slots._schema_cache, {"root": variant}):
                    page, report = page_of([record])
                self.assertEqual(report["projected"], 1,
                                 "guard %d is not load-bearing" % index)
                self.assertEqual([item["slot_id"] for item in page["items"]],
                                 [record["slot_id"]])

    def test_the_retirement_guard_is_masked_by_the_focus_guard(self):
        # A retired record whose focus is still held fails the focus guard as
        # well as the retirement guard, so no fixture isolates it. Both
        # mutations are measured: removing either guard alone still refuses it.
        record = slot_record(state="retired", charge="released", focus="held")
        self.assertEqual(sorted(violated_guards(record)), [2, 4])
        root = slots.load_schema()
        slot = root["$defs"]["Slot"]
        for index in (2, 4):
            with self.subTest(removed_guard=index):
                mutated = dict(slot)
                mutated["allOf"] = [branch for position, branch
                                    in enumerate(slot["allOf"])
                                    if position != index]
                variant = {"$schema": root["$schema"], "$id": root["$id"],
                           "$ref": root.get("$ref"),
                           "$defs": dict(root["$defs"], Slot=mutated)}
                with mock.patch.dict(slots._schema_cache, {"root": variant}):
                    page, report = page_of([record])
                self.assertEqual(page["items"], [])
                self.assertEqual(report["invalid"], 1)

    def test_every_isolated_fixture_is_valid_outside_its_guard(self):
        for name, record in self.ISOLATED:
            with self.subTest(case=name):
                self.assertEqual(sorted(record), sorted(slots.SLOT_FIELD_ORDER))

    def test_an_invalid_assembled_page_is_refused_before_success(self):
        # The records are valid Slots; only the assembled page is invalid,
        # because the cursor minter returns a value the contract cannot carry.
        reader = bind_reader(three_states())
        with mock.patch.object(slots, "encode_cursor", return_value=7):
            with self.assertRaises(slots.SlotRefusal) as caught:
                slots.list_slots(
                    cursor=None, limit=1, caller=CALLER,
                    reader=reader.read,
                    settings=settings())
        self.assertEqual(caught.exception.code, "EXECUTOR_FAILED")
        self.assertEqual(caught.exception.reason, "projection-fails-schema")

    def test_an_invalid_assembled_page_never_reaches_the_transport(self):
        with mock.patch.object(slots, "encode_cursor", return_value=7):
            with host_env():
                result = call_slot_list({"limit": 1}, _Session(), bind_reader(three_states()))
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"],
                         {"code": "EXECUTOR_FAILED",
                          "reason": "projection-fails-schema",
                          "retry_after": None, "next_command": None})


if __name__ == "__main__":
    unittest.main()
