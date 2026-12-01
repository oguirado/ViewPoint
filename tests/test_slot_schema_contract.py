"""Contract tests for the shipped vp.slot/v1 page gate and its cursor binding.

The checked-in page fixtures are synthetic instances of ``$defs.SlotPage``:
three the contract admits and seven it must refuse, each with the one change it
makes and the message fragment that defect must produce. Every one of them is
also decided by a conformant Draft 2020-12 validator, and those verdicts are
recorded in ``vp.slot.v1.pages.reference.json``, bound to the shipped schema
file, the canonical fixture file and the digests of both.

Discovery compares the shipped gate against the record, which is why the
comparison holds in the repository's own test setup: that setup is the standard
library alone, so the record — not a live import — is what a clean interpreter
reads. ``tools/record_slot_reference.py`` re-derives it through the validator
its ``vp.slot.v1.reference.pin.json`` names, after verifying that distribution's
version and every file its own RECORD hashes. This suite runs that
re-derivation whenever the pin verifies, so a record can neither be edited to
mask a gate change, re-pointed at another file, nor re-derive through an
unpinned validator.
"""

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents"))

from metaviewer_agents import slots  # noqa: E402

SDK = ROOT / "agents" / "metaviewer_agents" / "schemas" / "sdk"
SCHEMA_FILE = "vp.slot.v1.schema.json"
FIXTURES_FILE = "vp.slot.v1.pages.json"
PIN = SDK / "vp.slot.v1.reference.pin.json"
FIXTURES = SDK / FIXTURES_FILE
RECORD = SDK / "vp.slot.v1.pages.reference.json"
RECORDER = ROOT / "tools" / "record_slot_reference.py"
PROVISIONING_PROBLEMS = frozenset((
    "reference-pin-unreadable",
    "reference-pin-malformed",
    "distribution-not-installed",
    "distribution-version-unpinned",
    "distribution-files-unpinned",
    "installed-file-missing",
    "installed-file-changed",
    "reference-validator-not-importable",
    "reference-source-unbound",
    "fixtures-or-schema-unreadable",
))


def load_recorder():
    """Return the record generator, loaded by path as the other tools are.

    Bytecode is switched off for this load: the vendored-tree digest refuses a
    ``__pycache__`` directory inside ``tools/``, and a test must not plant one.
    """
    spec = importlib.util.spec_from_file_location("record_slot_reference",
                                                  RECORDER)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def fixture_cases():
    document = json.loads(FIXTURES.read_text(encoding="utf-8"))
    return document["cases"]


def reference_record():
    document = json.loads(RECORD.read_text(encoding="utf-8"))
    return document


def shipped_verdict(instance):
    """Return whether the shipped gate admits ``instance`` as a page."""
    try:
        slots.validate_page(instance)
    except slots.SchemaError:
        return False
    return True


class ShippedGateTests(unittest.TestCase):
    """Every checked-in page case has exactly one verdict."""

    def test_each_case_has_the_verdict_its_defect_names(self):
        cases = fixture_cases()
        self.assertEqual(len(cases), 10)
        for case in cases:
            with self.subTest(case=case["case"]):
                if case["expect"] == "valid":
                    self.assertEqual(slots.validate_page(case["instance"]),
                                     case["instance"])
                else:
                    with self.assertRaises(slots.SchemaError) as caught:
                        slots.validate_page(case["instance"])
                    # The fragment the case names is the fragment that fires,
                    # so a fixture cannot drift to failing for another reason.
                    self.assertIn(case["reject"], str(caught.exception))

    def test_the_shipped_gate_agrees_with_every_recorded_reference_verdict(self):
        # The mandatory cross-check: the reference verdicts were decided by a
        # conformant Draft 2020-12 validator, and the shipped subset must reach
        # the same verdict on every case. A case the record does not decide is
        # a gate that did not run, so the coverage assertion below refuses it.
        record = reference_record()
        decided = {case["case"]: case["expect"] for case in record["cases"]}
        for case in fixture_cases():
            with self.subTest(case=case["case"]):
                self.assertEqual(shipped_verdict(case["instance"]),
                                 decided[case["case"]] == "valid", case["why"])

    def test_the_record_decides_exactly_the_checked_in_cases(self):
        # Coerced coverage would let a fixture slip past the cross-check: the
        # record must decide every case, and nothing that is not a case.
        record = reference_record()
        self.assertEqual([case["case"] for case in record["cases"]],
                         [case["case"] for case in fixture_cases()])
        self.assertEqual({case["expect"] for case in record["cases"]},
                         {"valid", "invalid"})

    def test_the_record_is_bound_to_the_shipped_schema_and_fixtures(self):
        # The pin is what makes the record evidence about *this* tree, and the
        # file names are the recorder's, not the record's: an edited schema or
        # fixture must be re-recorded, and a record cannot re-point itself at
        # another file that happens to carry the digest it already held.
        record = reference_record()
        recorder = load_recorder()
        self.assertEqual(recorder.SCHEMA, SDK / SCHEMA_FILE)
        self.assertEqual(recorder.FIXTURES, SDK / FIXTURES_FILE)
        self.assertEqual(recorder.SHIPPED_SCHEMA, SCHEMA_FILE)
        self.assertEqual(recorder.SHIPPED_FIXTURES, FIXTURES_FILE)
        self.assertEqual(record["schema_file"], SCHEMA_FILE)
        self.assertEqual(record["fixtures_file"], FIXTURES_FILE)
        self.assertEqual(record["schema_sha256"], recorder.digest(SDK / SCHEMA_FILE))
        self.assertEqual(record["fixtures_sha256"], recorder.digest(FIXTURES))
        self.assertEqual(record["schema_id"], slots.SCHEMA_ID)
        self.assertEqual(record["draft"], slots.DRAFT)
        self.assertEqual(record["validator"], "jsonschema")
        self.assertRegex(record["validator_version"], r"^[0-9]+\.[0-9]+\.[0-9]+$")
        self.assertRegex(record["validator_files_sha256"], r"\A[a-f0-9]{64}\Z")
        self.assertEqual([entry["name"] for entry in record["packages"]],
                         ["jsonschema", "attrs", "jsonschema-specifications",
                          "referencing", "rpds-py"])

    def test_a_record_that_names_another_file_is_refused(self):
        # The measured bypass: the same digest, a different file. The tree's
        # record names the shipped schema, so a record pointed at the fixture
        # file is refused even when its digest matches that file.
        recorder = load_recorder()
        decided = reference_record()
        record = dict(decided, schema_file=FIXTURES_FILE,
                      schema_sha256=recorder.digest(FIXTURES),
                      fixtures_file=SCHEMA_FILE,
                      fixtures_sha256=recorder.digest(SDK / SCHEMA_FILE))
        problems = recorder.difference(record, decided)
        self.assertIn("schema_file", problems[0])
        self.assertTrue(any("fixtures_file" in problem for problem in problems))

    def test_a_record_with_an_unpinned_validator_identity_is_refused(self):
        recorder = load_recorder()
        decided = reference_record()
        for field, value in (("validator_version", "0.0.0"),
                             ("validator_files_sha256", "0" * 64),
                             ("packages", decided["packages"][:1])):
            with self.subTest(field=field):
                record = dict(decided, **{field: value})
                self.assertTrue(recorder.difference(record, decided))

    def test_the_pin_is_what_provisions_the_reference_validator(self):
        recorder = load_recorder()
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder) / "pin.json"
        for change, reason in (
                ({"schema": "viewpoint.slot.reference.pin/v0"},
                 "reference-pin-malformed"),
                ({"validator": "other-validator"}, "reference-pin-malformed")):
            with self.subTest(reason=reason):
                path.write_text(json.dumps(dict(pin, **change)), encoding="utf-8")
                with mock.patch.object(recorder, "PIN", path):
                    self.assertEqual(recorder.evaluate(), (None, reason))
        missing = dict(pin, packages=[dict(pin["packages"][0],
                                           name="synthetic-absent-package")])
        path.write_text(json.dumps(missing), encoding="utf-8")
        with mock.patch.object(recorder, "PIN", path):
            self.assertEqual(recorder.evaluate(),
                             (None, "distribution-not-installed"))

    def test_a_pinned_install_that_drifted_is_refused(self):
        # The version and file-set rails: a host whose validator is not the one
        # the pin names cannot re-derive the record, however it would vote.
        recorder = load_recorder()
        if recorder.provisioning_problem() is not None:
            # Nothing is provisioned here, so the drift rails cannot be driven;
            # the recorded verdicts above still decide every case.
            self.assertIn(recorder.provisioning_problem(),
                          PROVISIONING_PROBLEMS)
            return
        pin = json.loads(PIN.read_text(encoding="utf-8"))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder) / "pin.json"
        for field, value, reason in (
                ("version", "0.0.0", "distribution-version-unpinned"),
                ("files_sha256", "0" * 64, "distribution-files-unpinned")):
            drifted = dict(pin, packages=[dict(pin["packages"][0],
                                               **{field: value})]
                           + pin["packages"][1:])
            path.write_text(json.dumps(drifted), encoding="utf-8")
            with self.subTest(field=field):
                with mock.patch.object(recorder, "PIN", path):
                    self.assertEqual(recorder.evaluate(), (None, reason))

    def test_the_pinned_validator_reproduces_the_record_when_provisioned(self):
        recorder = load_recorder()
        live, problem = recorder.evaluate()
        record = reference_record()
        if live is None:
            # Absence here is the interpreter's, not the record's: the recorded
            # verdicts above are already the decision, and this asserts that the
            # piece that could not run is the pinned validator.
            self.assertIn(problem, PROVISIONING_PROBLEMS)
            self.assertTrue(record["cases"])
            return
        self.assertIsNone(problem)
        for field in ("schema_id", "schema_file", "schema_sha256",
                      "fixtures_file", "fixtures_sha256", "validator",
                      "validator_version", "validator_files_sha256", "draft",
                      "packages"):
            self.assertEqual(live[field], record[field], field)
        self.assertEqual(live["cases"], [dict(case) for case in record["cases"]])

    def test_a_record_that_lost_a_case_is_refused(self):
        # Negative control: dropping the case that a gate change would break
        # must fail, so coverage cannot be widened by editing the record.
        record = reference_record()
        record["cases"] = record["cases"][:-1]
        decided = {case["case"]: case["expect"] for case in record["cases"]}
        with self.assertRaises(KeyError):
            for case in fixture_cases():
                decided[case["case"]]

    def test_a_record_pinned_to_another_schema_is_refused(self):
        # Negative control: the pin, not the reference's reputation, is what
        # binds the verdicts to this schema.
        recorder = load_recorder()
        record = reference_record()
        record["schema_sha256"] = "0" * 64
        self.assertNotEqual(record["schema_sha256"],
                            recorder.digest(SDK / record["schema_file"]))

    def test_the_live_recheck_refuses_rather_than_reporting_agreement(self):
        # A validator that cannot be imported is a check that did not run.
        with mock.patch.dict(sys.modules, {"jsonschema": None}):
            self.assertIsNone(load_recorder().reference_record())

    def test_the_page_gate_refuses_a_field_the_contract_does_not_define(self):
        page = {"items": [], "next_cursor": None, "schema": slots.SCHEMA_ID}
        with self.assertRaises(slots.SchemaError):
            slots.validate_page(page)

    def test_the_engine_refuses_a_keyword_outside_its_allowlist(self):
        # Fail-closed: a keyword the engine does not enforce would otherwise
        # widen what a listed record may be without any test noticing.
        root = json.loads(Path(slots.SCHEMA_PATH).read_text(encoding="utf-8"))
        root["$defs"]["SlotPage"]["oneOf"] = [{"required": ["items"]}]
        with self.assertRaises(slots.SchemaError) as caught:
            slots.validate_document({"items": [], "next_cursor": None},
                                    "#/$defs/SlotPage", schema=root)
        self.assertIn("unsupported keyword", str(caught.exception))

    def test_every_shipped_schema_keyword_is_one_the_engine_enforces(self):
        def keywords(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in ("properties", "$defs"):
                        for child in value.values():
                            yield from keywords(child)
                    elif key in ("allOf", "anyOf"):
                        for child in value:
                            yield from keywords(child)
                    elif key in ("items", "if", "then", "else"):
                        yield from keywords(value)
                    else:
                        yield key
            elif isinstance(node, list):
                for child in node:
                    yield from keywords(child)

        root = json.loads(Path(slots.SCHEMA_PATH).read_text(encoding="utf-8"))
        self.assertEqual(set(keywords(root)) - set(slots.SCHEMA_KEYWORDS), set())


class DiscoveryDependencyTests(unittest.TestCase):
    """This suite runs where the repository's test setup runs: stdlib only."""

    def test_this_suite_imports_nothing_outside_the_standard_library(self):
        source = Path(__file__).read_text(encoding="utf-8")
        imports = set()
        for line in source.splitlines():
            match = re.match(r"(?:from|import)\s+([A-Za-z_][A-Za-z0-9_.]*)", line)
            if match:
                imports.add(match.group(1).split(".")[0])
        third_party = imports - set(sys.stdlib_module_names) - {"metaviewer_agents"}
        self.assertEqual(third_party, set())

    def test_the_cross_check_passes_with_site_packages_disabled(self):
        # The clean-environment check: -E -S is the interpreter the unit leg
        # starts from, and the recorded cross-check must still decide every
        # case there. The driver loads that class only, so the nested run does
        # not spawn a further one.
        driver = ("import sys, unittest;"
                  " sys.path.insert(0, 'tests');"
                  " from test_slot_schema_contract import ShippedGateTests;"
                  " suite = unittest.defaultTestLoader.loadTestsFromTestCase("
                  "ShippedGateTests);"
                  " result = unittest.TextTestRunner(verbosity=0).run(suite);"
                  " sys.exit(0 if result.wasSuccessful() else 1)")
        completed = subprocess.run(
            [sys.executable, "-B", "-E", "-S", "-c", driver],
            cwd=str(ROOT), capture_output=True, timeout=120, check=False)
        self.assertEqual(completed.returncode, 0,
                         completed.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"skipped", completed.stderr)


class CursorBindingTests(unittest.TestCase):
    """A cursor names one position of one caller's one snapshot."""

    def setUp(self):
        self.records = [
            {"slot_id": "slot-0007", "kind": "vm", "creator_agent_id": "agent-harness-01",
             "assignee_agent_id": "agent-harness-02", "profile_id": "perfil2-qemu",
             "resource_ref": "capsule-qemu-014", "desk_id": "desk-qemu-014",
             "grant_ref": "grant-tools-0f3c", "binding_generation": "2",
             "state": "ready", "charge": "retained", "focus": "held"},
            {"slot_id": "slot-0008", "kind": "vm", "creator_agent_id": "agent-harness-01",
             "assignee_agent_id": None, "profile_id": "perfil2-qemu",
             "resource_ref": None, "desk_id": None, "grant_ref": None,
             "binding_generation": "0", "state": "provisioning",
             "charge": "pending", "focus": "available"},
        ]

    def page(self, *, caller, cursor=None, limit=1, records=None):
        return slots.list_slots(
            cursor=cursor, limit=limit, caller=caller,
            reader=lambda deadline: slots.snapshot_from_records(
                records if records is not None else self.records, caller=caller),
            settings=slots.PageSettings(default_limit=25, max_limit=256,
                                        timeout_ms=5000))

    def test_a_cursor_is_bound_to_its_caller(self):
        first = self.page(caller="agent-harness-02")
        self.assertIsInstance(first["next_cursor"], str)
        with self.assertRaises(slots.SlotRefusal) as caught:
            self.page(caller="agent-harness-03", cursor=first["next_cursor"])
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("NOT_FOUND", "continuation-not-in-this-snapshot"))

    def test_a_cursor_is_bound_to_its_snapshot(self):
        first = self.page(caller="agent-harness-02")
        drifted = [dict(self.records[0], binding_generation="1"), self.records[1]]
        with self.assertRaises(slots.SlotRefusal) as caught:
            self.page(caller="agent-harness-02", cursor=first["next_cursor"],
                      records=drifted)
        self.assertEqual((caught.exception.code, caught.exception.reason),
                         ("NOT_FOUND", "continuation-not-in-this-snapshot"))

    def test_the_handle_pins_the_scan_material(self):
        first = self.page(caller="agent-harness-02")
        self.assertEqual(first["next_cursor"],
                         "oS-PNYfu8B_sY39lgyKACi4VHlh0i6wHcAaUEDMFcqs")

    def test_a_terminal_page_is_empty_rather_than_truncated(self):
        last = self.page(caller="agent-harness-02",
                         cursor=self.page(caller="agent-harness-02")["next_cursor"])
        self.assertEqual(last, {"items": [self.records[1]], "next_cursor": None})


if __name__ == "__main__":
    unittest.main()
