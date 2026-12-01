#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture test for L10_ASSIGNED_PRODUCT_COVERAGE_B37: is every assigned product accounted?

The unit splits `L10_COMPANION_PRODUCT_REPLAY_B35` and answers one question the accepted
contract leaves open. `verify_products` asks whether a manifest stands; it never asks whether
the manifest accounts for the products the reconstruction assignment froze:

    product.reconstruction.model  ->  re.program_model/v1
    product.reconstruction.spec   ->  re.program_spec/v1
    product.reconstruction.bundle ->  re.bundle/v1

The receiver is `coverage.py` beside this file: it admits through `verify_products` and then
accounts the present and explicitly absent ids against that frozen assignment. Scope is offline
and fixture-only: nothing here captures, boots a capsule, installs a provider or reaches the
network, `assembly_credit` is never called, and every manifest binds the same admitted
`recording_only` request with `origin=fixture`, `promotion=false`.

Eleven behaviours carry the unit. Every manifest after the first is a copy of the admitted
complete manifest with one thing changed, so the change is an operation on the fixture and not a
second build beside it:

1. The frozen assignment is the three products, with the types `PINS.json` pins for them.
2. The complete fixture is accounted, uncovers nothing and is credited.
3. The partial fixture carries the same two entries plus one typed `AUSENTE` bundle row. It is
   accounted through that row and is incomplete: the bundle is named as absent, complete credit
   is withheld and nothing is invented for it.
4. Only the complete manifest's bundle entry is removed, `missing` stays empty and the request
   stays fixed. The root is recomputed over the two remaining entries. `verify_products`
   admits the result as a complete manifest, and the receiver names the bundle unaccounted and
   withholds complete credit. This is the case no accepted verifier refuses.
5. Restoring the bundle row recovers the original verdict: the same manifest bytes, the same
   product root and the same credited report. The row is appended to a copy of the dropped
   document, not rebuilt from the pristine entries.
6. The partial fixture's absent id is renamed `product.reconstruction.ghost` and the root is
   refreshed. `verify_products` still admits it. The receiver refuses the ghost as outside the
   assignment and reports the bundle, no longer addressed, as unaccounted.
7. The complete fixture's bundle entry is replaced by the same ghost, carrying the bundle's
   pinned type. Admitted as well. The receiver refuses the id with `where=entry` and reports
   the bundle, substituted, as unaccounted.
8. The ghost is added as a fourth entry beside the three assigned ones. Admitted. All three
   assigned products stay accounted, nothing is unaccounted, and complete credit is still
   withheld for the foreign id.
9. The complete fixture's entries are reversed. Admitted, out of order, and still credited:
   `ordered` is recorded and gates nothing.
10. The complete fixture's spec entry is given `re.program_model/v1`, a pinned type but not the
    type assigned to the spec. `verify_products` admits it, which is the hole the L10 parked
    note names; the receiver records the spec uncovered and withholds complete credit.
11. The admission gate is not fail-open. Three copies of the credited complete fixture change
    exactly one field each: `product_root_sha256` to a stale digest, `origin` to `live` and
    `promotion` to `true`. The accepted verifier refuses them as `manifest_root` and
    `manifest_schema`, and both the report and the credit gate raise that refusal instead of
    accounting the manifest. A receiver that catches the contract error and proceeds credits all
    three; the staged fail-open receiver in the falsifier table is caught by this oracle.

`require_credit` is the refusal surface: it raises `assignment_not_covered` for every manifest
that is admitted but not completely covered, and returns the report itself when credit stands.

Each test fails if the rule it measures is neutralised. The falsifier test stages one replaced
guard per row in a private temporary root and pins the measured set of oracles that row turns
red, so receiver drift cannot pass silently and a guard that no oracle measures cannot hide.
Each anchor is matched once or the test refuses by name.
"""

import contextlib
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent


def contract_root():
    """The accepted contract tree, found by walking up from this file."""
    for parent in HERE.parents:
        candidate = parent / "contracts" / "reconstruction"
        if (candidate / "test_contract.py").is_file():
            return candidate
    raise RuntimeError("the accepted contract tree is AUSENTE - do not invent")


ROOT = contract_root()
TREE = ROOT.parent.parent
if str(TREE) not in sys.path:
    sys.path.insert(0, str(TREE))

from contracts.reconstruction import test_contract as contract  # noqa: E402


REQUIRED = ("ContractError", "ABSENT_STATUS", "PRODUCTS_FILE", "admit_request", "build_entries",
            "build_manifest", "build_request", "canonical_digest", "decode_json",
            "encode_canonical", "verify_parents", "verify_pins", "verify_products")
MISSING = [name for name in REQUIRED if not hasattr(contract, name)]
if MISSING:
    raise RuntimeError(f"the accepted contract no longer exports {MISSING} - do not invent")


def load_receiver(path, name):
    """Load one receiver source file as its own module, without touching sys.path[0]."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECEIVER = []


def receiver():
    """The unit's receiver, loaded on first use so a missing file fails every test by name."""
    if not RECEIVER:
        RECEIVER.append(load_receiver(HERE / "coverage.py", "product_coverage_receiver"))
    return RECEIVER[0]


RECORDING = "recording_only"
COMPLETE = "complete"
PARTIAL = "partial"
FOREIGN = "assignment_foreign_product"
NOT_COVERED = "assignment_not_covered"
ABSENT_STATUS = "AUSENTE \u2014 no inventar"
SCHEMA = "rea.reconstruction.product_coverage/v1"

MODEL, SPEC, BUNDLE = ("product.reconstruction.model", "product.reconstruction.spec",
                       "product.reconstruction.bundle")
MODEL_TYPE, SPEC_TYPE, BUNDLE_TYPE = "re.program_model/v1", "re.program_spec/v1", "re.bundle/v1"
# The assignment this review freezes independently of the receiver and of PINS.json.
ASSIGNED = ((MODEL, MODEL_TYPE), (SPEC, SPEC_TYPE), (BUNDLE, BUNDLE_TYPE))
GHOST = "product.reconstruction.ghost"
ABSENT_REASON = "the bundle stage is not produced by this fixture"
# The credited complete fixture with exactly one field changed, and the refusal it earns from the
# accepted verifier before any accounting is reported.
ADMISSION_CONTRASTS = (("stale_root", "manifest_root"),
                       ("live_origin", "manifest_schema"),
                       ("promoted", "manifest_schema"))

# The receiver guards the falsifiers neutralise, each the accepted text of this unit's own
# source. A rewrite of coverage.py makes the anchor match something else or nothing, and the
# staging harness refuses by name instead of measuring a mutant it did not build.
ACCOUNTED_GUARD = ("    accounted = [product_id for product_id in ASSIGNMENT_IDS "
                   "if product_id in addressed]\n")
ACCOUNTED_MUTANT = "    accounted = list(ASSIGNMENT_IDS)\n"
UNACCOUNTED_GUARD = ("    unaccounted = [product_id for product_id in ASSIGNMENT_IDS "
                     "if product_id not in addressed]\n")
UNACCOUNTED_MUTANT = "    unaccounted = []\n"
INCOMPLETE_GUARD = ('    incomplete = bool(verdict["state"] != "complete" or missing or '
                    'unaccounted\n                      or uncovered or refused)\n')
INCOMPLETE_MUTANT = "    incomplete = False\n"
INCOMPLETE_REFUSED_GUARD = "or uncovered or refused)\n"
INCOMPLETE_REFUSED_MUTANT = "or uncovered)\n"
REFUSED_GUARD = ('    refused = _foreign(present, "entry", expected) '
                 '+ _foreign(missing, "missing", expected)\n')
REFUSED_MUTANT = "    refused = []\n"
REFUSED_ENTRY_GUARD = '_foreign(present, "entry", expected) + '
REFUSED_ENTRY_MUTANT = ""
REFUSED_WHERE_GUARD = '"where": where}'
REFUSED_WHERE_MUTANT = '"where": "missing"}'
ADMISSION_GUARD = ("    verdict = verify_products(document, pins, validators, request_bytes, "
                   "records=records)\n")
ADMISSION_MUTANT = """    try:
        verdict = verify_products(document, pins, validators, request_bytes, records=records)
    except ContractError:
        verdict = {"state": document.get("state", "complete"),
                   "product_ids": [entry["product_id"] for entry in document.get("entries", [])],
                   "product_types": [entry["product_type"]
                                     for entry in document.get("entries", [])],
                   "missing": [row["product_id"] for row in document.get("missing", [])],
                   "product_root_sha256": document.get("product_root_sha256")}
"""
CREDIT_ADMISSION_GUARD = ("    verdict = report(document, pins, validators, request_bytes, "
                          "records=records)\n")
CREDIT_ADMISSION_MUTANT = """    try:
        verdict = report(document, pins, validators, request_bytes, records=records)
    except ContractError:
        return {"complete_credit": True}
"""
UNCOVERED_GUARD = "observed != expected[product_id]"
UNCOVERED_MUTANT = "False"
UNCOVERED_MEMBER_GUARD = "if product_id in expected and observed != expected[product_id]]"
UNCOVERED_MEMBER_MUTANT = "if observed != expected[product_id]]"
ORDERED_GUARD = ('        "ordered": present == [product_id for product_id in ASSIGNMENT_IDS\n'
                 '                               if product_id in set(present)],\n')
ORDERED_MUTANT = '        "ordered": True,\n'
CREDIT_GUARD = '        "complete_credit": not incomplete,\n'
CREDIT_MUTANT = '        "complete_credit": True,\n'
CREDIT_RETURN_GUARD = '    if verdict["complete_credit"]:\n        return verdict\n'
CREDIT_RETURN_MUTANT = ('    if verdict["complete_credit"]:\n'
                        '        return {"complete_credit": True}\n')
IDS_GUARD = '        "product_ids": present,\n'
IDS_MUTANT = '        "product_ids": [],\n'
TYPES_GUARD = '        "product_types": types,\n'
TYPES_MUTANT = '        "product_types": [],\n'
SCHEMA_GUARD = 'ACCOUNTING_SCHEMA = "rea.reconstruction.product_coverage/v1"\n'
SCHEMA_MUTANT = 'ACCOUNTING_SCHEMA = "x"\n'
ASSIGNMENT_GUARD = '    ("product.reconstruction.bundle", "re.bundle/v1"),\n'

# Each staged replacement, the oracle that must fail by name under it, and the measured set of
# oracles the replacement turns red. A `None` label means the oracle fails by an exception the
# mutant raises rather than by a named assertion.
FALSIFIERS = (
    ("accounted", ACCOUNTED_GUARD, ACCOUNTED_MUTANT,
     ("dropped", "accounted_is_the_addressed_assignment"),
     {"dropped", "ghost", "ghost_entry"}),
    ("unaccounted", UNACCOUNTED_GUARD, UNACCOUNTED_MUTANT,
     ("dropped", "unaccounted_names_the_removed_bundle"),
     {"dropped", "ghost", "ghost_entry", "restored"}),
    ("incomplete", INCOMPLETE_GUARD, INCOMPLETE_MUTANT,
     ("partial", "partial_withholds_complete_credit"),
     {"partial", "dropped", "restored", "ghost", "ghost_entry", "ghost_extra", "typed"}),
    ("incomplete_refused", INCOMPLETE_REFUSED_GUARD, INCOMPLETE_REFUSED_MUTANT,
     ("ghost_extra", "a_foreign_fourth_entry_withholds_credit"), {"ghost_extra"}),
    ("refused", REFUSED_GUARD, REFUSED_MUTANT,
     ("ghost", "ghost_refused_as_foreign"), {"ghost", "ghost_entry", "ghost_extra"}),
    ("refused_entry", REFUSED_ENTRY_GUARD, REFUSED_ENTRY_MUTANT,
     ("ghost_entry", "ghost_refused_as_a_foreign_entry"), {"ghost_entry", "ghost_extra"}),
    ("refused_where", REFUSED_WHERE_GUARD, REFUSED_WHERE_MUTANT,
     ("ghost_entry", "ghost_refused_as_a_foreign_entry"), {"ghost_entry", "ghost_extra"}),
    ("uncovered", UNCOVERED_GUARD, UNCOVERED_MUTANT,
     ("typed", "spec_recorded_uncovered"), {"typed"}),
    ("uncovered_member", UNCOVERED_MEMBER_GUARD, UNCOVERED_MEMBER_MUTANT,
     ("ghost_entry", None), {"ghost_entry", "ghost_extra"}),
    ("ordered", ORDERED_GUARD, ORDERED_MUTANT,
     ("reversed", "the_reversed_fixture_is_out_of_order"), {"reversed"}),
    ("credit", CREDIT_GUARD, CREDIT_MUTANT,
     ("partial", "partial_withholds_complete_credit"),
     {"partial", "dropped", "restored", "ghost", "ghost_entry", "ghost_extra", "typed"}),
    ("credit_return", CREDIT_RETURN_GUARD, CREDIT_RETURN_MUTANT,
     ("complete", "credit_gate_returns_the_report_itself"),
     {"complete", "restored", "reversed"}),
    ("product_ids", IDS_GUARD, IDS_MUTANT,
     ("complete", "report_names_the_present_ids_in_entry_order"), {"complete"}),
    ("product_types", TYPES_GUARD, TYPES_MUTANT,
     ("complete", "report_names_the_present_types"), {"complete"}),
    ("accounting_schema", SCHEMA_GUARD, SCHEMA_MUTANT,
     ("assignment", "the_report_schema_is_pinned"), {"assignment", "complete"}),
    ("admission", ADMISSION_GUARD, ADMISSION_MUTANT,
     ("admission", "stale_root_report_is_refused_before_any_accounting"), {"admission"}),
    ("credit_admission", CREDIT_ADMISSION_GUARD, CREDIT_ADMISSION_MUTANT,
     ("admission", "stale_root_credit_gate_is_refused_before_any_accounting"), {"admission"}),
)

ORACLE_METHODS = {
    "admission": "admission_oracle",
    "assignment": "assignment_oracle",
    "complete": "complete_oracle",
    "partial": "partial_oracle",
    "dropped": "dropped_oracle",
    "restored": "restored_oracle",
    "ghost": "ghost_oracle",
    "ghost_entry": "ghost_entry_oracle",
    "ghost_extra": "ghost_extra_oracle",
    "typed": "typed_oracle",
    "reversed": "reversed_oracle",
}

FIXTURES = {}


def canonical(document):
    """Canonical JSON bytes, computed here rather than borrowed from the module under review."""
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return (text + "\n").encode("utf-8")


def digest_of(payload):
    """SHA-256 of the bytes that were actually reopened."""
    return hashlib.sha256(payload).hexdigest()


def _root(entries):
    """The product root the accepted contract computes over these entries."""
    return contract.canonical_digest({"entries": entries})


def _entry(entries, product_id):
    """The one entry a manifest writes for `product_id`, as a copy."""
    found = [entry for entry in entries if entry["product_id"] == product_id]
    if len(found) != 1:
        raise AssertionError(f"the fixture writes {len(found)} entries for {product_id}")
    return copy.deepcopy(found[0])


def derive(document, entries):
    """A copy of one admitted manifest carrying `entries`, with its product root recomputed."""
    derived = copy.deepcopy(document)
    derived["entries"] = copy.deepcopy(entries)
    derived["product_root_sha256"] = _root(derived["entries"])
    return derived


def _build_fixtures():
    """Build, serialize and reopen every manifest this unit measures, once per run."""
    pins, _, validators = contract.verify_pins(ROOT)
    records = contract.verify_parents(pins)
    request = contract.build_request(pins, RECORDING, records=records)
    data = contract.encode_canonical(request)
    admission = contract.admit_request(contract.decode_json(data), pins, validators,
                                       records=records)
    if (admission["modality"] != RECORDING or admission["request_sha256"] != digest_of(data)):
        raise AssertionError("the frozen request is not the admitted recording-only request")
    entries = contract.build_entries(pins, RECORDING)
    if ([entry["product_id"] for entry in entries] != [product_id for product_id, _ in ASSIGNED]
            or [entry["product_type"] for entry in entries]
            != [product_type for _, product_type in ASSIGNED]):
        raise AssertionError("the accepted fixture no longer builds the frozen assignment")

    complete = contract.build_manifest(data, copy.deepcopy(entries), state=COMPLETE)
    absent = {"product_id": BUNDLE, "status": contract.ABSENT_STATUS, "reason": ABSENT_REASON}
    bundle = _entry(complete["entries"], BUNDLE)

    # Only the bundle entry is removed; the request, the state and the empty absent list stay.
    dropped = derive(complete, [entry for entry in complete["entries"]
                                if entry["product_id"] != BUNDLE])
    # The restore appends the removed entry to the dropped document and refreshes its root.
    restored = derive(dropped, list(dropped["entries"]) + [bundle])
    partial = copy.deepcopy(dropped)
    partial["state"] = PARTIAL
    partial["missing"] = [dict(absent)]
    ghost = derive(partial, partial["entries"])
    ghost["missing"] = [dict(absent, product_id=GHOST)]
    # The bundle entry itself is replaced by the ghost, keeping the bundle's pinned type.
    ghost_entry = derive(complete, [dict(entry, product_id=GHOST,
                                         entry_sha256=digest_of(b"fixture: ghost product\n"))
                                    if entry["product_id"] == BUNDLE else entry
                                    for entry in complete["entries"]])
    # The same ghost rides along as a fourth entry beside the three assigned ones.
    ghost_extra = derive(complete, list(complete["entries"]) + [
        dict(bundle, product_id=GHOST,
             entry_sha256=digest_of(b"fixture: fourth ghost product\n"))])
    typed = derive(complete, [dict(entry, product_type=MODEL_TYPE) if index == 1 else entry
                              for index, entry in enumerate(complete["entries"])])
    reversed_ = derive(complete, list(reversed(complete["entries"])))

    # Three copies of the credited complete fixture, each with exactly one field changed.
    stale_root = copy.deepcopy(complete)
    stale_root["product_root_sha256"] = _root(list(reversed(complete["entries"])))
    live_origin = copy.deepcopy(complete)
    live_origin["origin"] = "live"
    promoted = copy.deepcopy(complete)
    promoted["promotion"] = True
    changed = {name: [field for field in complete if document[field] != complete[field]]
               for name, document in (("stale_root", stale_root), ("live_origin", live_origin),
                                      ("promoted", promoted))}
    if changed != {"stale_root": ["product_root_sha256"], "live_origin": ["origin"],
                   "promoted": ["promotion"]}:
        raise AssertionError(f"the admission contrasts change more than one field: {changed}")

    documents = {"complete": complete, "partial": partial, "dropped": dropped,
                 "restored": restored, "ghost": ghost, "ghost_entry": ghost_entry,
                 "ghost_extra": ghost_extra, "typed": typed, "reversed": reversed_,
                 "stale_root": stale_root, "live_origin": live_origin, "promoted": promoted}
    with tempfile.TemporaryDirectory() as directory:
        for name, document in documents.items():
            path = Path(directory) / f"{name}.json"
            payload = contract.encode_canonical(document)
            path.write_bytes(payload)
            reopened = contract.decode_json(path.read_bytes())
            if reopened != document or canonical(reopened) != payload:
                raise AssertionError(f"{name} did not reopen to its own canonical bytes")
            documents[name] = reopened

    # The accepted verifier refuses each contrast by name, before any accounting is reported.
    for name, code in ADMISSION_CONTRASTS:
        try:
            contract.verify_products(documents[name], pins, validators, data, records=records)
        except contract.ContractError as refused:
            if refused.code != code:
                raise AssertionError(f"{name} is refused as {refused.code}, not {code}")
        else:
            raise AssertionError(f"{name} is admitted by the accepted verifier")

    if documents["complete"]["product_root_sha256"] == documents["dropped"]["product_root_sha256"]:
        raise AssertionError("removing the bundle entry did not change the product root")
    if len(documents["complete"]["entries"]) - len(documents["dropped"]["entries"]) != 1:
        raise AssertionError("the dropped fixture did not remove exactly one entry")
    if documents["restored"] != documents["complete"]:
        raise AssertionError("the restore did not reproduce the complete manifest")
    if documents["partial"]["entries"] != documents["dropped"]["entries"]:
        raise AssertionError("the partial fixture does not carry the same two entries")
    if documents["dropped"] != contract.build_manifest(data, documents["dropped"]["entries"],
                                                       state=COMPLETE):
        raise AssertionError("the dropped fixture is not the manifest the builder writes")
    if documents["partial"] != contract.build_manifest(data, documents["partial"]["entries"],
                                                       state=PARTIAL,
                                                       missing=[dict(absent)]):
        raise AssertionError("the partial fixture is not the manifest the builder writes")
    return {"pins": pins, "validators": validators, "records": records, "data": data,
            "admission": admission, "entries": entries, "documents": documents}


def fixtures():
    """The measured fixtures, built once so one broken behaviour fails one test."""
    if "case" not in FIXTURES:
        FIXTURES["case"] = _build_fixtures()
    return FIXTURES["case"]


def setUpModule():
    """Forget the previous run's fixtures; each run measures afresh, once."""
    FIXTURES.clear()


def admitted(case, name):
    """The accepted verifier's verdict for one fixture, or its ContractError."""
    return contract.verify_products(case["documents"][name], case["pins"], case["validators"],
                                    case["data"], records=case["records"])


def accounting(case, name, module=None):
    """The receiver's report for one fixture."""
    module = receiver() if module is None else module
    return module.report(case["documents"][name], case["pins"], case["validators"], case["data"],
                         records=case["records"])


def credit(case, name, module=None):
    """The receiver's credit gate for one fixture, or its ContractError."""
    module = receiver() if module is None else module
    return module.require_credit(case["documents"][name], case["pins"], case["validators"],
                                 case["data"], records=case["records"])


@contextlib.contextmanager
def staged(tag, guards):
    """Import the receiver from a private temporary root with its guards replaced.

    Each (accepted text, replacement) pair is matched exactly once, so an anchor that drifted
    refuses here instead of silently measuring the genuine receiver twice.
    """
    source = (HERE / "coverage.py").read_text(encoding="utf-8")
    for guard, replacement in guards:
        matches = source.count(guard)
        if matches != 1:
            raise AssertionError(f"{tag}: the receiver guard matches {matches} times, not once")
        source = source.replace(guard, replacement)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"staged_{tag}.py"
        path.write_text(source, encoding="utf-8")
        yield load_receiver(path, f"product_coverage_staged_{tag}")


class ProductCoverageTest(unittest.TestCase):
    """One positive oracle per accepted manifest and one contrast per withheld credit."""

    def setUp(self):
        """Load the receiver per test, so a missing or unimportable receiver fails by name."""
        self.module = receiver()

    def assertOracleCannotHold(self, module, oracle, label):
        """Run one oracle against a staged receiver and require its named assertion to fail."""
        try:
            oracle(module)
        except AssertionError as error:
            self.assertIn(label, str(error))
        else:
            self.fail(f"{label} holds without the behaviour it measures")

    def oracle(self, name):
        """One named oracle bound to this test."""
        return getattr(self, ORACLE_METHODS[name])

    def turnsRed(self, module, name):
        """True when one oracle cannot hold against this receiver."""
        try:
            self.oracle(name)(module)
        except Exception:  # a mutated receiver may fail by KeyError rather than by assertion
            return True
        return False

    def redSet(self, module):
        """The oracles this receiver turns red."""
        return {name for name in ORACLE_METHODS if self.turnsRed(module, name)}

    def refusal(self, call, label):
        """The ContractError one call raises, or the named failure when it raises none."""
        try:
            call()
        except contract.ContractError as error:
            return error
        self.fail(label)

    # ---- oracles ------------------------------------------------------------------

    def admission_oracle(self, module):
        """An inadmissible manifest is refused by the gate, never accounted fail-open."""
        case = fixtures()
        for name, code in ADMISSION_CONTRASTS:
            error = self.refusal(lambda: accounting(case, name, module),
                                 f"{name}_report_is_refused_before_any_accounting")
            self.assertEqual(error.code, code, f"{name}_report_refuses_as_{code}")
            error = self.refusal(lambda: credit(case, name, module),
                                 f"{name}_credit_gate_is_refused_before_any_accounting")
            self.assertEqual(error.code, code, f"{name}_credit_gate_refuses_as_{code}")

    def assignment_oracle(self, module):
        """The frozen assignment is the three products with the types PINS.json pins for them."""
        self.assertEqual(module.ASSIGNMENT, ASSIGNED, "assignment_is_the_frozen_three")
        self.assertEqual(module.ASSIGNMENT_IDS, tuple(product_id for product_id, _ in ASSIGNED),
                         "assignment_ids_in_order")
        self.assertEqual(module.assignment(),
                         [{"product_id": product_id, "product_type": product_type}
                          for product_id, product_type in ASSIGNED],
                         "assignment_rows_are_typed")
        returned = module.assignment()
        returned[0]["product_id"] = GHOST
        returned.append({"product_id": GHOST, "product_type": MODEL_TYPE})
        self.assertEqual(module.ASSIGNMENT, ASSIGNED, "assignment_is_not_mutable_through_a_report")
        pinned = fixtures()["pins"]["product_types"]
        self.assertEqual([product_type for _, product_type in ASSIGNED if product_type in pinned],
                         [MODEL_TYPE, SPEC_TYPE, BUNDLE_TYPE],
                         "every_assigned_type_is_a_pinned_product_type")
        self.assertEqual((module.ABSENT_STATUS, module.FOREIGN, module.NOT_COVERED),
                         (ABSENT_STATUS, FOREIGN, NOT_COVERED),
                         "receiver_constants_are_the_typed_ones")
        self.assertEqual(module.ACCOUNTING_SCHEMA, SCHEMA, "the_report_schema_is_pinned")

    def complete_oracle(self, module):
        """The complete fixture is admitted, fully accounted and credited."""
        case = fixtures()
        verdict = admitted(case, "complete")
        self.assertEqual(verdict["state"], COMPLETE, "contract_admits_the_complete_fixture")
        self.assertEqual(verdict["missing"], [], "the_complete_fixture_has_no_absent_row")
        report = accounting(case, "complete", module)
        self.assertEqual(report["schema"], SCHEMA, "report_is_the_pinned_schema")
        self.assertEqual(report["product_ids"], [MODEL, SPEC, BUNDLE],
                         "report_names_the_present_ids_in_entry_order")
        self.assertEqual(report["product_types"], [MODEL_TYPE, SPEC_TYPE, BUNDLE_TYPE],
                         "report_names_the_present_types")
        self.assertEqual(report["accounted"], [product_id for product_id, _ in ASSIGNED],
                         "every_assigned_product_accounted")
        self.assertEqual(report["unaccounted"], [], "nothing_unaccounted")
        self.assertEqual(report["uncovered"], [], "nothing_uncovered")
        self.assertEqual(report["refused"], [], "nothing_refused_as_foreign")
        self.assertEqual(report["absent"], [], "no_absent_row_in_the_report")
        self.assertEqual(report["assignment"],
                         [{"product_id": product_id, "product_type": product_type}
                          for product_id, product_type in ASSIGNED],
                         "report_names_the_assignment_it_measured")
        self.assertTrue(report["ordered"], "present_in_assignment_order")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (False, True),
                         "complete_credit_granted")
        self.assertEqual(report["product_root_sha256"], _root(case["entries"]),
                         "report_carries_the_verified_product_root")
        self.assertEqual(credit(case, "complete", module), report,
                         "credit_gate_returns_the_report_itself")

    def partial_oracle(self, module):
        """The partial fixture is accounted through its typed absent row and is incomplete."""
        case = fixtures()
        verdict = admitted(case, "partial")
        self.assertEqual((verdict["state"], verdict["product_ids"], verdict["missing"]),
                         (PARTIAL, [MODEL, SPEC], [BUNDLE]),
                         "contract_admits_the_partial_fixture")
        report = accounting(case, "partial", module)
        self.assertEqual(report["accounted"], [MODEL, SPEC, BUNDLE],
                         "absent_bundle_is_accounted_through_its_row")
        self.assertEqual(report["unaccounted"], [], "nothing_unaccounted_in_the_partial_fixture")
        self.assertEqual(report["absent"],
                         [{"product_id": BUNDLE, "status": ABSENT_STATUS,
                           "reason": ABSENT_REASON}],
                         "absent_row_is_the_typed_one_the_manifest_wrote")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "partial_withholds_complete_credit")
        self.assertEqual(contract.ABSENT_STATUS, ABSENT_STATUS,
                         "the_typed_absent_status_is_the_contract_constant")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "partial", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(BUNDLE, str(raised.exception), "the refusal names the absent bundle")
        self.assertIn("state=partial", str(raised.exception), "the refusal names the state")

    def dropped_oracle(self, module):
        """Removing the bundle entry while `missing` stays empty leaves it unaccounted."""
        case = fixtures()
        verdict = admitted(case, "dropped")
        self.assertEqual((verdict["state"], verdict["missing"]), (COMPLETE, []),
                         "contract_admits_the_removed_bundle_as_complete")
        self.assertEqual(verdict["product_ids"], [MODEL, SPEC],
                         "the_removed_bundle_leaves_two_entries")
        self.assertEqual(case["documents"]["dropped"]["entries"],
                         [entry for entry in case["documents"]["complete"]["entries"]
                          if entry["product_id"] != BUNDLE],
                         "only_the_bundle_entry_is_removed")
        self.assertEqual(case["documents"]["dropped"]["request_sha256"],
                         case["documents"]["complete"]["request_sha256"],
                         "the_request_is_fixed")
        self.assertEqual(case["documents"]["dropped"]["product_root_sha256"],
                         _root(case["documents"]["dropped"]["entries"]),
                         "the_root_covers_the_two_remaining_entries")
        report = accounting(case, "dropped", module)
        self.assertEqual(report["accounted"], [MODEL, SPEC], "accounted_is_the_addressed_assignment")
        self.assertEqual(report["unaccounted"], [BUNDLE], "unaccounted_names_the_removed_bundle")
        self.assertEqual(report["absent"], [], "nothing_is_invented_for_the_removed_bundle")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "dropped_bundle_withholds_complete_credit")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "dropped", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(f"unaccounted={BUNDLE}", str(raised.exception),
                      "the refusal names the unaccounted bundle")

    def restored_oracle(self, module):
        """Restoring the bundle row recovers the original verdict and the original bytes."""
        case = fixtures()
        self.assertEqual(case["documents"]["restored"]["product_root_sha256"],
                         case["documents"]["complete"]["product_root_sha256"],
                         "restoring_the_row_restores_the_product_root")
        self.assertEqual(case["documents"]["restored"], case["documents"]["complete"],
                         "restoring_the_row_recovers_the_complete_manifest")
        self.assertEqual(contract.encode_canonical(case["documents"]["restored"]),
                         contract.encode_canonical(case["documents"]["complete"]),
                         "restoring_the_row_restores_the_manifest_bytes")
        self.assertEqual(accounting(case, "restored", module),
                         accounting(case, "complete", module),
                         "restoring_the_row_recovers_the_original_verdict")
        self.assertFalse(accounting(case, "dropped", module)["complete_credit"],
                         "the_removed_bundle_is_not_credited_before_the_restore")
        self.assertEqual(credit(case, "restored", module), accounting(case, "complete", module),
                         "restored_manifest_is_credited_again")

    def ghost_oracle(self, module):
        """A ghost id in the absent row is refused and leaves the bundle unaccounted."""
        case = fixtures()
        verdict = admitted(case, "ghost")
        self.assertEqual((verdict["state"], verdict["missing"]), (PARTIAL, [GHOST]),
                         "contract_admits_the_ghost_absent_row")
        self.assertEqual(case["documents"]["ghost"]["product_root_sha256"],
                         _root(case["documents"]["ghost"]["entries"]),
                         "the_ghost_fixture_root_is_refreshed")
        report = accounting(case, "ghost", module)
        self.assertEqual(report["refused"],
                         [{"code": FOREIGN, "product_id": GHOST, "where": "missing"}],
                         "ghost_refused_as_foreign")
        self.assertEqual(report["accounted"], [MODEL, SPEC], "the_ghost_addresses_no_assignment")
        self.assertEqual(report["unaccounted"], [BUNDLE], "bundle_unaccounted_behind_the_ghost")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "ghost_withholds_complete_credit")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "ghost", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(GHOST, str(raised.exception), "the refusal names the foreign ghost")
        self.assertIn(f"unaccounted={BUNDLE}", str(raised.exception),
                      "the refusal names the unaccounted bundle")

    def ghost_entry_oracle(self, module):
        """A ghost entry in the bundle's place is refused and leaves the bundle unaccounted."""
        case = fixtures()
        verdict = admitted(case, "ghost_entry")
        self.assertEqual((verdict["state"], verdict["missing"], verdict["product_ids"]),
                         (COMPLETE, [], [MODEL, SPEC, GHOST]),
                         "contract_admits_a_foreign_entry_id")
        self.assertEqual(verdict["product_types"], [MODEL_TYPE, SPEC_TYPE, BUNDLE_TYPE],
                         "the_ghost_entry_carries_a_pinned_type")
        self.assertEqual(case["documents"]["ghost_entry"]["product_root_sha256"],
                         _root(case["documents"]["ghost_entry"]["entries"]),
                         "the_ghost_entry_root_is_recomputed")
        report = accounting(case, "ghost_entry", module)
        self.assertEqual(report["refused"],
                         [{"code": FOREIGN, "product_id": GHOST, "where": "entry"}],
                         "ghost_refused_as_a_foreign_entry")
        self.assertEqual(report["accounted"], [MODEL, SPEC], "the_ghost_entry_addresses_no_assignment")
        self.assertEqual(report["unaccounted"], [BUNDLE], "bundle_unaccounted_behind_the_ghost_entry")
        self.assertEqual(report["absent"], [], "nothing_is_invented_for_the_ghost_entry")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "ghost_entry_withholds_complete_credit")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "ghost_entry", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(f"refused={GHOST}", str(raised.exception),
                      "the refusal names the foreign entry")
        self.assertIn(f"unaccounted={BUNDLE}", str(raised.exception),
                      "the refusal names the unaccounted bundle")

    def ghost_extra_oracle(self, module):
        """A fourth foreign entry withholds credit while the three assigned stay accounted."""
        case = fixtures()
        verdict = admitted(case, "ghost_extra")
        self.assertEqual((verdict["state"], verdict["missing"], verdict["product_ids"]),
                         (COMPLETE, [], [MODEL, SPEC, BUNDLE, GHOST]),
                         "contract_admits_a_fourth_foreign_entry")
        self.assertEqual(case["documents"]["ghost_extra"]["product_root_sha256"],
                         _root(case["documents"]["ghost_extra"]["entries"]),
                         "the_fourth_entry_root_is_recomputed")
        report = accounting(case, "ghost_extra", module)
        self.assertEqual(report["refused"],
                         [{"code": FOREIGN, "product_id": GHOST, "where": "entry"}],
                         "the_fourth_entry_is_refused_as_foreign")
        self.assertEqual(report["accounted"], [MODEL, SPEC, BUNDLE],
                         "the_assigned_products_stay_accounted_beside_the_ghost")
        self.assertEqual(report["unaccounted"], [], "nothing_unaccounted_beside_a_fourth_entry")
        self.assertEqual(report["uncovered"], [], "the_assigned_types_are_intact")
        self.assertEqual(report["absent"], [], "nothing_is_invented_for_the_fourth_entry")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "a_foreign_fourth_entry_withholds_credit")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "ghost_extra", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(f"refused={GHOST}", str(raised.exception),
                      "the refusal names the fourth entry")
        self.assertIn("unaccounted=-", str(raised.exception),
                      "the refusal reports nothing unaccounted")

    def typed_oracle(self, module):
        """The spec carrying the model's pinned type is recorded uncovered."""
        case = fixtures()
        verdict = admitted(case, "typed")
        self.assertEqual(verdict["product_types"], [MODEL_TYPE, MODEL_TYPE, BUNDLE_TYPE],
                         "contract_admits_a_borrowed_pinned_type")
        report = accounting(case, "typed", module)
        self.assertEqual(report["uncovered"],
                         [{"product_id": SPEC, "expected_type": SPEC_TYPE,
                           "observed_type": MODEL_TYPE}],
                         "spec_recorded_uncovered")
        self.assertEqual(report["accounted"], [MODEL, SPEC, BUNDLE],
                         "a_borrowed_type_still_addresses_the_id")
        self.assertEqual(report["unaccounted"], [], "nothing_unaccounted_under_a_borrowed_type")
        self.assertEqual(report["refused"], [], "a_pinned_type_is_not_a_foreign_id")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (True, False),
                         "borrowed_type_withholds_complete_credit")
        with self.assertRaises(contract.ContractError) as raised:
            credit(case, "typed", module)
        self.assertEqual(raised.exception.code, NOT_COVERED, str(raised.exception))
        self.assertIn(f"uncovered={SPEC}", str(raised.exception),
                      "the refusal names the uncovered spec")

    def reversed_oracle(self, module):
        """Entry order is recorded and gates nothing: reversed, the complete fixture is credited."""
        case = fixtures()
        verdict = admitted(case, "reversed")
        self.assertEqual(verdict["product_ids"], [BUNDLE, SPEC, MODEL],
                         "contract_admits_the_reversed_fixture")
        report = accounting(case, "reversed", module)
        self.assertFalse(report["ordered"], "the_reversed_fixture_is_out_of_order")
        self.assertEqual(report["accounted"], [MODEL, SPEC, BUNDLE],
                         "accounted_is_the_assignment_order")
        self.assertEqual((report["unaccounted"], report["uncovered"], report["refused"],
                          report["absent"]),
                         ([], [], [], []), "the_reversed_fixture_is_otherwise_covered")
        self.assertEqual((report["incomplete"], report["complete_credit"]), (False, True),
                         "order_gates_nothing_and_credit_stands")
        self.assertEqual(credit(case, "reversed", module), report,
                         "the_reversed_manifest_is_credited_whole")

    # ---- positive oracles ---------------------------------------------------------

    def test_the_assignment_is_the_frozen_three_products(self):
        self.assignment_oracle(self.module)

    def test_the_complete_fixture_is_accounted_and_credited(self):
        self.complete_oracle(self.module)

    def test_the_partial_fixture_is_accounted_but_incomplete(self):
        self.partial_oracle(self.module)

    def test_restoring_the_bundle_recovers_the_original_verdict(self):
        self.restored_oracle(self.module)

    def test_the_reversed_complete_fixture_is_credited_in_spite_of_the_order(self):
        self.reversed_oracle(self.module)

    # ---- contrasts ----------------------------------------------------------------

    def test_an_inadmissible_manifest_is_refused_before_any_accounting(self):
        self.admission_oracle(self.module)

    def test_the_removed_bundle_is_unaccounted_and_uncredited(self):
        self.dropped_oracle(self.module)

    def test_the_ghost_is_foreign_and_the_bundle_unaccounted(self):
        self.ghost_oracle(self.module)

    def test_the_ghost_entry_is_foreign_and_the_bundle_unaccounted(self):
        self.ghost_entry_oracle(self.module)

    def test_the_fourth_ghost_entry_withholds_credit(self):
        self.ghost_extra_oracle(self.module)

    def test_the_spec_carrying_the_model_type_is_uncovered(self):
        self.typed_oracle(self.module)

    def test_five_admitted_manifests_are_what_the_contract_alone_cannot_refuse(self):
        """The accepted verifier admits all five; only the receiver withholds credit."""
        case = fixtures()
        for name, expected in (("dropped", [MODEL, SPEC]), ("ghost", [MODEL, SPEC]),
                               ("ghost_entry", [MODEL, SPEC, GHOST]),
                               ("ghost_extra", [MODEL, SPEC, BUNDLE, GHOST]),
                               ("typed", [MODEL, SPEC, BUNDLE])):
            with self.subTest(fixture=name):
                verdict = admitted(case, name)
                self.assertEqual(verdict["product_ids"], expected,
                                 f"{name}_is_admitted_by_the_accepted_verifier")
                report = accounting(case, name)
                self.assertFalse(report["complete_credit"],
                                 f"{name}_is_not_credited_by_the_receiver")
                self.assertTrue(report["unaccounted"] or report["uncovered"]
                                or report["refused"],
                                f"{name}_is_refused_for_a_named_reason")

    # ---- falsifiers ---------------------------------------------------------------

    def test_each_guard_replacement_turns_the_named_oracles_red(self):
        """Each row is the measured red set of one replaced guard, not an exclusivity claim."""
        for tag, guard, mutant, primary, expected in FALSIFIERS:
            with self.subTest(guard=tag):
                with staged(tag, ((guard, mutant),)) as module:
                    name, label = primary
                    if label is not None:
                        self.assertOracleCannotHold(module, self.oracle(name), label)
                    self.assertEqual(self.redSet(module), expected,
                                     f"{tag}_reddens_the_named_oracles")

    def test_a_weakened_assignment_cannot_credit_the_dropped_bundle(self):
        """The staged receiver credits the dropped manifest; the frozen assignment does not."""
        with staged("assignment", ((ASSIGNMENT_GUARD, ""),)) as module:
            self.assertEqual(module.ASSIGNMENT_IDS, (MODEL, SPEC), "the_staged_assignment_is_two")
            self.assertOracleCannotHold(module, self.assignment_oracle,
                                        "assignment_is_the_frozen_three")
            self.assertOracleCannotHold(module, self.dropped_oracle,
                                        "unaccounted_names_the_removed_bundle")
            case = fixtures()
            self.assertTrue(accounting(case, "dropped", module)["complete_credit"],
                            "the_weakened_assignment_credits_the_dropped_bundle")
            self.assertFalse(accounting(case, "complete", module)["complete_credit"],
                             "the_weakened_assignment_refuses_the_complete_manifest")


if __name__ == "__main__":
    unittest.main(verbosity=2)
