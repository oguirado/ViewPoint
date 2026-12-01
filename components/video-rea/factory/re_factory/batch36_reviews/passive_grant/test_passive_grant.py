#!/usr/bin/env python3
"""Review fixture for L10_PASSIVE_GRANT_REOPEN_B36: a passive file carries its own grant.

The unit narrows the open `L10_COMPANION_REQUEST_REPLAY_B35` to one question and refuses the
rest. When a request declares `modality=passive_file`, does the passive slot carry the passive
grant, and does the admission refuse the request when it does not? Scope is offline and
fixture-only: nothing here captures, boots a capsule, installs a provider or reaches the
network. No assembly, product or production admission verdict is produced. `verify_products`
and `assembly_credit` are never called, and every request here is `mode=offline_fixture`,
`origin=fixture`, `promotion=false`.

The accepted contract at `contracts/reconstruction/test_contract.py` is read-only input. Its
pinned synthetic parents, `verify_pins`, `verify_parents`, `build_request` and `admit_request`
are reused as they stand, and nothing in the accepted tree is edited.

Four behaviours carry the unit:

1. The recording and passive grant records are written as canonical bytes and reopened from
   disk. Their SHA-256 values are computed here, from the reopened bytes, with `hashlib` and a
   canonical encoder local to this file: `contract.canonical_digest` is never used, so a slot
   that matched only because both sides shared one helper could not pass. Each digest has to
   equal the row in `PINS.json` on disk, the row the accepted module holds, and the request
   slot it is offered in.
2. The genuine passive request is admitted with `modality=passive_file` and exactly the passive
   grant digest, id and kind.
3. Replacing only the passive slot with `null` is refused as `passive_grant_absent`.
4. Copying the recording grant into that slot is refused as `grant_kind`.

Both mutants pass the pinned request schema, so neither refusal can be a shape or schema
refusal. Every case keeps the canonical bytes it was built from, and each mutation is proved
to touch the passive slot alone: the recording slot bytes never move, and restoring the passive
slot reproduces the genuine bytes exactly.

Each test fails if the rule it measures is neutralised. The last three tests reimport the
accepted module with exactly one guard or the grant report replaced in a private copy and show
that the asserted refusal or equality cannot survive the removal, while the genuine request
still admits with the exact digest. Each anchor is matched once or the test refuses by name, so
contract drift cannot pass silently.
"""

import copy
import contextlib
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


def contract_root():
    """The accepted contract tree, found by walking up from this file."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "contracts" / "reconstruction"
        if (candidate / "test_contract.py").is_file():
            return candidate
    raise RuntimeError("the accepted contract tree is AUSENTE - do not invent")


ROOT = contract_root()
TREE = ROOT.parent.parent
if str(TREE) not in sys.path:
    sys.path.insert(0, str(TREE))

from contracts.reconstruction import test_contract as contract  # noqa: E402


REQUIRED = ("ContractError", "PARENTS", "SCHEMA_FILES", "REQUEST_FILE", "admit_request",
            "build_request", "verify_parents", "verify_pins")
MISSING = [name for name in REQUIRED if not hasattr(contract, name)]
if MISSING:
    raise RuntimeError(f"the accepted contract no longer exports {MISSING} - do not invent")

RECORDING = "recording_only"
PASSIVE = "passive_file"
ABSENT = "passive_grant_absent"
KIND = "grant_kind"
GRANT_SCHEMA = "rea.reconstruction.grant/v1"
RECORDING_GRANT = "grant.reconstruction.recording"
PASSIVE_GRANT = "grant.reconstruction.passive"
UNBOUND_PASSIVE_GRANT = "grant.reconstruction.passive_secondary"

# The guards and the grant report the falsifier tests neutralise. Each anchor is the accepted
# source text, so a rewrite of the accepted file refuses here instead of measuring something
# else.
ABSENT_GUARD = (
    '        raise ContractError("recording_grant_absent" if modality == "recording_only"\n'
    '                            else "passive_grant_absent", modality)')
ABSENT_REPLACEMENT = "        pass  # neutralised by this review"
KIND_GUARD = (
    '    if grant["kind"] != modality:\n'
    '        raise ContractError("grant_kind", f"{grant[\'grant_id\']} is {grant[\'kind\']}")')
KIND_REPLACEMENT = (
    '    if grant["kind"] != modality:\n'
    "        pass  # neutralised by this review")
REPORT_GUARD = (
    '        "grant": {"grant_id": grant["grant_id"], "kind": grant["kind"],\n'
    '                  "sha256": offered["sha256"]},')
REPORT_REPLACEMENT = (
    '        "grant": {"grant_id": grant["grant_id"], "kind": grant["kind"],\n'
    '                  "sha256": grants["recording_only"]["sha256"]},')
# [MEASURED] refusal each neutralised guard falls through to, from the accepted source.
ABSENT_FALL_THROUGH = "record_shape"
KIND_FALL_THROUGH = "grant_not_separate"


def canonical(document):
    """Canonical JSON bytes, computed here rather than borrowed from the module under review."""
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return (text + "\n").encode("utf-8")


def digest_of(payload):
    """SHA-256 of the bytes that were actually reopened."""
    return hashlib.sha256(payload).hexdigest()


def reopen_grants(pins, records):
    """Write each bound grant record as canonical bytes, reopen the bytes and measure them."""
    bindings = pins["bindings"]["grants"]
    reopened = {}
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        for slot in (RECORDING, PASSIVE):
            name = bindings[slot]
            payload = canonical(records[name])
            path = base / f"{name}.json"
            path.write_bytes(payload)
            read = path.read_bytes()
            if read != payload:
                raise AssertionError(f"{name} did not reopen to the bytes written")
            record = json.loads(read.decode("utf-8"))
            if canonical(record) != read:
                raise AssertionError(f"{name} does not re-encode to its reopened bytes")
            reopened[slot] = {"name": name, "record": record, "bytes": read,
                              "sha256": digest_of(read)}
    return reopened


def build_cases(genuine):
    """The genuine request and the two mutants that change only the passive grant slot."""
    null = copy.deepcopy(genuine)
    null["grants"][PASSIVE] = None
    copied = copy.deepcopy(genuine)
    copied["grants"][PASSIVE] = copy.deepcopy(genuine["grants"][RECORDING])
    cases = {}
    for name, request in (("genuine", genuine), ("passive_slot_null", null),
                          ("recording_grant_in_passive_slot", copied)):
        cases[name] = {
            "document": request,
            "bytes": canonical(request),
            "recording_slot": canonical(request["grants"][RECORDING]),
            "passive_slot": canonical(request["grants"][PASSIVE]),
        }
    return cases


MEASURED = {}


def setUpModule():
    """Forget the previous run's measurements; each run measures afresh, once."""
    MEASURED.clear()


def measured(key, collector):
    """Measure once per suite run, so one broken behaviour fails one test, not the class."""
    if key not in MEASURED:
        MEASURED[key] = collector()
    return MEASURED[key]


def restore_passive_slot(genuine, request):
    """The case bytes with its passive slot taken back from the genuine request."""
    restored = copy.deepcopy(request)
    restored["grants"][PASSIVE] = copy.deepcopy(genuine["grants"][PASSIVE])
    return canonical(restored)


@contextlib.contextmanager
def neutralised_contract(tag, guard, replacement):
    """Import the accepted contract with exactly one guard replaced, in a private root."""
    source = (ROOT / "test_contract.py").read_text(encoding="utf-8")
    matches = source.count(guard)
    if matches != 1:
        raise AssertionError(f"{tag}: the accepted guard matches {matches} times, not once")
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        (base / "mutant_contract.py").write_text(source.replace(guard, replacement),
                                                 encoding="utf-8")
        for name in ("PINS.json",) + contract.SCHEMA_FILES:
            (base / name).write_bytes((ROOT / name).read_bytes())
        spec = importlib.util.spec_from_file_location(f"passive_grant_mutant_{tag}",
                                                      base / "mutant_contract.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module


class PassiveGrantReviewTest(unittest.TestCase):
    """One positive oracle per accepted shape and one contrast per refusal."""

    @classmethod
    def setUpClass(cls):
        cls.contract_pins, _, cls.validators = contract.verify_pins(ROOT)
        cls.disk_pins = json.loads((ROOT / "PINS.json").read_bytes())
        cls.records = contract.verify_parents(cls.contract_pins)
        cls.grants = reopen_grants(cls.disk_pins, cls.records)
        cls.genuine = contract.build_request(cls.contract_pins, PASSIVE, records=cls.records)
        cls.cases = build_cases(cls.genuine)

    @property
    def admission(self):
        """The genuine admission, measured on first use so a refusal fails its own test."""
        return measured("admission", lambda: contract.admit_request(
            copy.deepcopy(self.cases["genuine"]["document"]), self.contract_pins,
            self.validators, records=self.records))

    def assertRefused(self, code, request):
        """Admit a copy of one preserved case and require exactly one refusal code."""
        with self.assertRaises(contract.ContractError) as raised:
            contract.admit_request(copy.deepcopy(request), self.contract_pins, self.validators,
                                   records=self.records)
        self.assertEqual(raised.exception.code, code, str(raised.exception))
        return raised.exception

    def outcome(self, module, pins, validators, records, request):
        """The refusal code a call ends with, or None when the request is admitted."""
        try:
            return None, module.admit_request(copy.deepcopy(request), pins, validators,
                                              records=records)
        except contract.ContractError as error:
            return error.code, None

    def assertOnlyThePassiveSlotMoved(self, name):
        """The case keeps the genuine recording slot and differs only by its passive slot."""
        genuine = self.cases["genuine"]
        case = self.cases[name]
        self.assertEqual(case["recording_slot"], genuine["recording_slot"])
        self.assertEqual(case["document"]["grants"][RECORDING],
                         genuine["document"]["grants"][RECORDING])
        reopened = json.loads(case["bytes"].decode("utf-8"))
        self.assertEqual(canonical(reopened), case["bytes"])
        self.assertEqual(reopened["grants"][RECORDING],
                         json.loads(genuine["bytes"].decode("utf-8"))["grants"][RECORDING])
        self.assertEqual(restore_passive_slot(genuine["document"], case["document"]),
                         genuine["bytes"])

    # ---- positive oracles ---------------------------------------------------------

    def test_the_two_grant_bytes_reopen_to_the_two_request_slots(self):
        self.assertEqual(sorted(self.grants), [PASSIVE, RECORDING])
        granted = self.disk_pins["bindings"]["grants"]
        self.assertEqual(granted, {RECORDING: RECORDING_GRANT, PASSIVE: PASSIVE_GRANT})
        self.assertNotIn(UNBOUND_PASSIVE_GRANT, set(granted.values()))
        for slot in (RECORDING, PASSIVE):
            with self.subTest(slot=slot):
                entry = self.grants[slot]
                record = entry["record"]
                self.assertEqual(record["schema"], GRANT_SCHEMA)
                self.assertEqual(record["grant_id"], entry["name"])
                self.assertEqual(record["kind"], slot)
                self.assertIs(record["synthetic"], True)
                self.assertEqual(record["origin"], "fixture")
                self.assertIs(record["promotion"], False)
                self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(entry["sha256"], digest_of(entry["bytes"]))
                self.assertEqual(entry["sha256"],
                                 self.disk_pins["parents"][entry["name"]]["sha256"])
                self.assertEqual(entry["sha256"],
                                 self.contract_pins["parents"][entry["name"]]["sha256"])
                slot_reference = self.genuine["grants"][slot]
                self.assertEqual(slot_reference["sha256"], entry["sha256"])
                self.assertEqual(slot_reference["schema"], record["schema"])
                self.assertEqual(slot_reference["producer"], "rea.fixture")
        self.assertNotEqual(self.grants[RECORDING]["sha256"], self.grants[PASSIVE]["sha256"])

    def test_genuine_passive_request_is_admitted_with_the_exact_passive_grant(self):
        admission = self.admission
        self.assertIs(admission["admitted"], True)
        self.assertEqual(admission["modality"], PASSIVE)
        self.assertEqual(admission["grant"], {"grant_id": PASSIVE_GRANT, "kind": PASSIVE,
                                              "sha256": self.grants[PASSIVE]["sha256"]})
        self.assertEqual(admission["grant"]["sha256"], self.grants[PASSIVE]["sha256"])
        self.assertNotEqual(admission["grant"]["sha256"], self.grants[RECORDING]["sha256"])
        self.assertEqual(admission["request_sha256"],
                         digest_of(self.cases["genuine"]["bytes"]))
        offered = self.genuine["grants"][PASSIVE]
        self.assertIsNotNone(offered)
        self.assertNotEqual(offered, self.genuine["grants"][RECORDING])
        self.assertEqual(offered["sha256"], self.grants[PASSIVE]["sha256"])

    def test_null_passive_slot_is_refused_as_passive_grant_absent(self):
        request = self.cases["passive_slot_null"]["document"]
        self.assertIsNone(request["grants"][PASSIVE])
        self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(request),
                        "the mutant has to pass the pinned schema, or the refusal is not the "
                        "grant rule")
        error = self.assertRefused(ABSENT, request)
        self.assertIn(PASSIVE, str(error))
        self.assertOnlyThePassiveSlotMoved("passive_slot_null")
        self.assertNotEqual(self.cases["passive_slot_null"]["bytes"],
                            self.cases["genuine"]["bytes"])

    def test_recording_grant_copied_into_the_passive_slot_is_refused_by_kind(self):
        case = self.cases["recording_grant_in_passive_slot"]
        request = case["document"]
        self.assertEqual(request["grants"][PASSIVE],
                         self.cases["genuine"]["document"]["grants"][RECORDING])
        self.assertEqual(request["grants"][PASSIVE]["sha256"], self.grants[RECORDING]["sha256"])
        self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(request),
                        "the mutant has to pass the pinned schema, or the refusal is not the "
                        "grant rule")
        error = self.assertRefused(KIND, request)
        self.assertIn(RECORDING_GRANT, str(error))
        self.assertIn(RECORDING, str(error))
        self.assertOnlyThePassiveSlotMoved("recording_grant_in_passive_slot")
        self.assertNotEqual(case["bytes"], self.cases["genuine"]["bytes"])

    def test_every_case_preserves_the_recording_slot_and_its_own_bytes(self):
        genuine = self.cases["genuine"]
        self.assertEqual(json.loads(genuine["passive_slot"].decode("utf-8")),
                         {"schema": GRANT_SCHEMA, "sha256": self.grants[PASSIVE]["sha256"],
                          "producer": "rea.fixture"})
        self.assertEqual(json.loads(self.cases["passive_slot_null"]["passive_slot"]
                                    .decode("utf-8")), None)
        self.assertEqual(json.loads(self.cases["recording_grant_in_passive_slot"]
                                    ["passive_slot"].decode("utf-8")),
                         json.loads(genuine["recording_slot"].decode("utf-8")))
        for name in self.cases:
            with self.subTest(case=name):
                self.assertOnlyThePassiveSlotMoved(name)
                self.assertEqual(digest_of(self.cases[name]["bytes"]),
                                 digest_of(canonical(json.loads(
                                     self.cases[name]["bytes"].decode("utf-8")))))

    # ---- falsifiers ----------------------------------------------------------------

    def test_the_absent_guard_is_what_produces_passive_grant_absent(self):
        with neutralised_contract("absent", ABSENT_GUARD, ABSENT_REPLACEMENT) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records,
                                           self.genuine)
            self.assertIsNone(code)
            self.assertEqual(admission["grant"]["sha256"], self.grants[PASSIVE]["sha256"])
            neutralised, refused = self.outcome(mutant, pins, validators, records,
                                                self.cases["passive_slot_null"]["document"])
            self.assertIsNone(refused)
            self.assertNotEqual(neutralised, ABSENT,
                                "the guard this review measures is gone, so its assertion "
                                "cannot hold")
            self.assertEqual(neutralised, ABSENT_FALL_THROUGH)

    def test_the_admission_reports_the_offered_grant_not_the_recording_one(self):
        with neutralised_contract("report", REPORT_GUARD, REPORT_REPLACEMENT) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records, self.genuine)
            self.assertIsNone(code)
            self.assertIs(admission["admitted"], True)
            self.assertEqual(admission["grant"]["grant_id"], PASSIVE_GRANT)
            self.assertEqual(admission["grant"]["kind"], PASSIVE)
            self.assertEqual(admission["grant"]["sha256"], self.grants[RECORDING]["sha256"])
            self.assertNotEqual(admission["grant"], self.admission["grant"],
                                "the reported grant is what the admission oracle measures, so "
                                "its equality cannot hold without it")

    def test_the_kind_guard_is_what_produces_grant_kind(self):
        with neutralised_contract("kind", KIND_GUARD, KIND_REPLACEMENT) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records,
                                           self.genuine)
            self.assertIsNone(code)
            self.assertEqual(admission["grant"], {"grant_id": PASSIVE_GRANT, "kind": PASSIVE,
                                                  "sha256": self.grants[PASSIVE]["sha256"]})
            neutralised, refused = self.outcome(
                mutant, pins, validators, records,
                self.cases["recording_grant_in_passive_slot"]["document"])
            self.assertIsNone(refused)
            self.assertNotEqual(neutralised, KIND,
                                "the guard this review measures is gone, so its assertion "
                                "cannot hold")
            self.assertEqual(neutralised, KIND_FALL_THROUGH)


if __name__ == "__main__":
    unittest.main(verbosity=2)
