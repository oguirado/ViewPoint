#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Review fixture for L10_RECORDING_REFERENCE_ORDER_B37: a case carries its own reference.

The unit splits the open `L10_COMPANION_REQUEST_REPLAY_B35` at one question and refuses the
rest: when a recording-only request declares `cases.case_ids` and `cases.reference_ids`, is the
declared reference list bound to the declared case order, so that a case and its reference move
together and a reference swapped between two cases is refused?

Scope is offline and fixture-only. Nothing here captures, boots a capsule, installs a provider or
reaches the network; `verify_products` and `assembly_credit` are never called, and every request
is `mode=offline_fixture`, `origin=fixture`, `promotion=false`. The live path this row would need
for anything beyond the fixture is AUSENTE, so the review exercises `admit_request`'s refusal of
it and claims no live pass. The accepted contract at `contracts/reconstruction/test_contract.py`
is read-only input: `verify_pins`, `verify_parents`, `build_request` and `admit_request` are
reused as they stand, and nothing in the accepted tree is edited.

Four behaviours carry the unit:

1. The case bank the pin table binds is written as canonical bytes and reopened. Its SHA-256 is
   computed here with `hashlib` and this file's own canonical encoder, so
   `contract.canonical_digest` is never borrowed to agree with itself. The reopened bank has to
   match the `PINS.json` row on disk, the accepted module's pin row and the bank slot it is
   offered in. Each recording reference is then derived *by case id* from the reopened bytes —
   `case.reconstruction.recording.alpha` and `case.reconstruction.recording.beta` — and the two
   references are two different ids.
2. The request in bank order is admitted, with each case bound to the reference its bank row
   names.
3. Reversing both the case ids and their paired references is admitted again. This second
   positive is the new evidence: the check binds a case to its reference, so the order the
   request declares is free as long as every pair stays together, and the admission echoes that
   order instead of normalising it.
4. Single-case subsets are admitted and lie outside this order check: one case declares exactly
   one reference, so there is no pair order to compare. `single_beta` is the second bank row and
   is still admitted, so the check cannot be positional against the bank list.

Three refusals carry the contrast:

5. Holding the case ids in bank order and the grant, the bank and the parents fixed, and swapping
   only the two references, is refused as `case_reference_binding`, the shape of
   `test_contract.py:1451-1455` [CITED]. The mutant passes the pinned request schema and offers
   the accepted reference *set*, so the refusal is positional and not membership.
6. A single case carrying the other case's reference is refused the same way, so the check is a
   pairing even where no order exists.
7. The live path is refused before any order verdict: the same reversal under a live mode is
   `LIVE_EXECUTION_PARKED`, and no order verdict is issued for it.

Each assertion fails if the behaviour it measures is neutralised. Four falsifiers reimport the
accepted module into a private temporary root with exactly one guard or the paired expectation
replaced, refuse by name when the anchor no longer matches exactly once, and show that the
corresponding assertion cannot hold: the swapped references are admitted once the comparison is
gone, the reversal is refused once the expectation is derived from bank order instead of the
declared case ids, the swap is admitted once the comparison becomes a membership test, and a
live request still cannot pass once the live guard is gone, because the pinned schema refuses
`mode`.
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


REQUIRED = ("BANK_FILE", "ContractError", "PARENTS", "REQUEST_FILE", "SCHEMA_FILES",
            "admit_request", "build_request", "verify_parents", "verify_pins")
MISSING = [name for name in REQUIRED if not hasattr(contract, name)]
if MISSING:
    raise RuntimeError(f"the accepted contract no longer exports {MISSING} - do not invent")

RECORDING = "recording_only"
ALPHA = "case.reconstruction.recording.alpha"
BETA = "case.reconstruction.recording.beta"
REFERENCE_ALPHA = "reference.reconstruction.recording.alpha"
REFERENCE_BETA = "reference.reconstruction.recording.beta"
RECORDING_GRANT = "grant.reconstruction.recording"
BINDING = "case_reference_binding"
LIVE = "LIVE_EXECUTION_PARKED"
SCHEMA_REFUSAL = "request_schema"
LIVE_MODE = "live_capture"
FIXTURE_MODE = "offline_fixture"
BANK_SCHEMA = "rea.reconstruction.case_bank/v1"
# [MEASURED] the bank lists the two recording cases in this order.
BANK_ORDER = (ALPHA, BETA)

# The accepted source text each falsifier replaces. Every anchor is copied from the accepted
# file, so a rewrite there refuses here instead of measuring something else.
ORDER_GUARD = ('    if list(request["cases"]["reference_ids"]) != expected:\n'
               '        raise ContractError("case_reference_binding", f"expected {expected}")\n')
ORDER_REPLACEMENT = "    pass  # neutralised by this review\n"
COMPARISON_LINE = '    if list(request["cases"]["reference_ids"]) != expected:\n'
MEMBERSHIP_LINE = '    if sorted(request["cases"]["reference_ids"]) != sorted(expected):\n'
EXPECTED_LINE = ('    expected = [reopened["cases"][case_id]["reference_id"] '
                 'for case_id in case_ids]\n')
BANK_ORDER_EXPECTED = ('    expected = [case["reference_id"] for case in bank_record["cases"]\n'
                       '                if case["modality"] == modality]\n')
LIVE_GUARD = ('    if (not isinstance(request, dict) or request.get("mode") != "offline_fixture"\n'
              '            or request.get("origin") != "fixture" '
              'or request.get("promotion") is not False):\n')
LIVE_REPLACEMENT = "    if False:  # neutralised by this review\n"


def canonical(document):
    """Canonical JSON bytes, computed here rather than borrowed from the module under review."""
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return (text + "\n").encode("utf-8")


def digest_of(payload):
    """SHA-256 of the bytes that were actually reopened."""
    return hashlib.sha256(payload).hexdigest()


def diff_paths(left, right):
    """The document paths where two canonical structures disagree, in sorted key order."""
    found = []

    def walk(one, other, path):
        if type(one) is not type(other):
            found.append(path)
            return
        if isinstance(one, dict):
            for key in sorted(set(one) | set(other)):
                if key not in one or key not in other:
                    found.append(path + (key,))
                else:
                    walk(one[key], other[key], path + (key,))
            return
        if isinstance(one, list):
            if len(one) != len(other):
                found.append(path)
                return
            for index, (mine, theirs) in enumerate(zip(one, other)):
                walk(mine, theirs, path + (index,))
            return
        if one != other:
            found.append(path)

    walk(left, right, ())
    return found


def reopen_bank(pins, records):
    """Write the pinned bank record as canonical bytes, reopen it and measure it here."""
    name = pins["bindings"]["bank"]
    payload = canonical(records[name])
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"{name}.json"
        path.write_bytes(payload)
        read = path.read_bytes()
        if read != payload:
            raise AssertionError(f"{name} did not reopen to the bytes written")
        document = json.loads(read.decode("utf-8"))
        if canonical(document) != read:
            raise AssertionError(f"{name} does not re-encode to its reopened bytes")
    return {"name": name, "document": document, "bytes": read, "sha256": digest_of(read)}


def recording_pairs(bank):
    """The recording cases of the reopened bank, in the order the bank lists them."""
    return [(case["case_id"], case["reference_id"]) for case in bank["cases"]
            if case.get("modality") == RECORDING]


def reference_by_id(bank, case_id):
    """One case's reference, found by id rather than by position."""
    matches = [case["reference_id"] for case in bank["cases"] if case.get("case_id") == case_id]
    if len(matches) != 1:
        raise AssertionError(f"{case_id} names {len(matches)} bank rows, not one - do not invent")
    return matches[0]


def snapshot(name, request):
    """One case document with the bytes and the slots a mutation has to leave alone."""
    return {
        "name": name,
        "document": request,
        "bytes": canonical(request),
        "case_ids": list(request["cases"]["case_ids"]),
        "reference_ids": list(request["cases"]["reference_ids"]),
        "grant_slot": canonical(request["grants"]),
        "bank_slot": canonical(request["cases"]["bank"]),
        "parents": canonical(request["parents"]),
        "witness_slot": canonical(request["witness"]),
    }


def build_cases(genuine, bank):
    """The genuine, permuted, subset and refused pairings, each with the bytes it came from."""
    order = [case_id for case_id, _ in recording_pairs(bank)]
    paired = [reference_by_id(bank, case_id) for case_id in order]
    layouts = {
        "bank_order": (order, paired),
        "reversed_pairs": (list(reversed(order)), list(reversed(paired))),
        "single_alpha": ([ALPHA], [reference_by_id(bank, ALPHA)]),
        "single_beta": ([BETA], [reference_by_id(bank, BETA)]),
        "swapped_references": (order, list(reversed(paired))),
        "single_beta_with_alpha_reference": ([BETA], [reference_by_id(bank, ALPHA)]),
    }
    cases = {}
    for name, (case_ids, reference_ids) in layouts.items():
        request = copy.deepcopy(genuine)
        request["cases"]["case_ids"] = list(case_ids)
        request["cases"]["reference_ids"] = list(reference_ids)
        cases[name] = snapshot(name, request)
    live = copy.deepcopy(cases["reversed_pairs"]["document"])
    live["mode"] = LIVE_MODE
    cases["live_reversed"] = snapshot("live_reversed", live)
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


@contextlib.contextmanager
def neutralised_contract(tag, guard, replacement):
    """Import the accepted contract with exactly one guard replaced, in a private root."""
    source = (ROOT / "test_contract.py").read_text(encoding="utf-8")
    matches = source.count(guard)
    if matches != 1:
        raise AssertionError(f"{tag}: the accepted anchor matches {matches} times, not once")
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        (base / "mutant_contract.py").write_text(source.replace(guard, replacement),
                                                 encoding="utf-8")
        for name in ("PINS.json",) + contract.SCHEMA_FILES:
            (base / name).write_bytes((ROOT / name).read_bytes())
        spec = importlib.util.spec_from_file_location(f"reference_order_mutant_{tag}",
                                                      base / "mutant_contract.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module


class ReferenceOrderReviewTest(unittest.TestCase):
    """One positive oracle per accepted shape and one contrast per refusal."""

    @classmethod
    def setUpClass(cls):
        cls.contract_pins, _, cls.validators = contract.verify_pins(ROOT)
        cls.disk_pins = json.loads((ROOT / "PINS.json").read_bytes())
        cls.records = contract.verify_parents(cls.contract_pins)
        cls.bank = reopen_bank(cls.contract_pins, cls.records)
        cls.genuine = contract.build_request(cls.contract_pins, RECORDING, records=cls.records)
        cls.cases = build_cases(cls.genuine, cls.bank["document"])

    def admission(self, name):
        """One admission, measured on first use, so a refusal fails its own test."""
        return measured(f"admission:{name}", lambda: contract.admit_request(
            copy.deepcopy(self.cases[name]["document"]), self.contract_pins, self.validators,
            records=self.records))

    def assertRefused(self, code, name):
        """Admit a copy of one preserved case and require exactly one refusal code."""
        with self.assertRaises(contract.ContractError) as raised:
            contract.admit_request(copy.deepcopy(self.cases[name]["document"]),
                                   self.contract_pins, self.validators, records=self.records)
        self.assertEqual(raised.exception.code, code, str(raised.exception))
        return raised.exception

    def outcome(self, module, pins, validators, records, name):
        """The refusal code a call ends with, or None and the admission when it is admitted."""
        try:
            return None, module.admit_request(copy.deepcopy(self.cases[name]["document"]), pins,
                                              validators, records=records)
        except contract.ContractError as error:
            return error.code, None

    def assertOnlyTheReferencesMoved(self, name):
        """The case holds every other slot and differs from bank order by its references only."""
        base = self.cases["bank_order"]
        case = self.cases[name]
        self.assertEqual(diff_paths(base["document"], case["document"]),
                         [("cases", "reference_ids", 0), ("cases", "reference_ids", 1)])
        for slot in ("case_ids", "grant_slot", "bank_slot", "parents", "witness_slot"):
            self.assertEqual(case[slot], base[slot], slot)
        self.assertNotEqual(case["reference_ids"], base["reference_ids"])
        restored = copy.deepcopy(case["document"])
        restored["cases"]["reference_ids"] = copy.deepcopy(base["reference_ids"])
        self.assertEqual(canonical(restored), base["bytes"])

    # ---- positive oracles -----------------------------------------------------------

    def test_the_pinned_bank_reopens_and_names_one_reference_per_case(self):
        bank = self.bank
        self.assertEqual(self.disk_pins["bindings"]["bank"], bank["name"])
        self.assertEqual(bank["sha256"], digest_of(bank["bytes"]))
        self.assertEqual(bank["sha256"], self.disk_pins["parents"][bank["name"]]["sha256"])
        self.assertEqual(bank["sha256"],
                         self.contract_pins["parents"][bank["name"]]["sha256"])
        self.assertEqual(bank["document"]["schema"], BANK_SCHEMA)
        self.assertIs(bank["document"]["synthetic"], True)
        self.assertEqual(bank["document"]["origin"], "fixture")
        self.assertIs(bank["document"]["promotion"], False)
        self.assertEqual(canonical(json.loads(bank["bytes"].decode("utf-8"))), bank["bytes"])
        order = [case_id for case_id, _ in recording_pairs(bank["document"])]
        self.assertEqual(order, list(BANK_ORDER))
        alpha = reference_by_id(bank["document"], ALPHA)
        beta = reference_by_id(bank["document"], BETA)
        self.assertEqual(alpha, REFERENCE_ALPHA)
        self.assertEqual(beta, REFERENCE_BETA)
        self.assertNotEqual(alpha, beta)
        declared = self.cases["bank_order"]
        self.assertEqual(declared["case_ids"], order)
        self.assertEqual(declared["reference_ids"], [alpha, beta])
        self.assertEqual(self.genuine["cases"]["case_ids"], order)
        self.assertEqual(self.genuine["cases"]["reference_ids"], [alpha, beta])
        self.assertEqual(declared["document"]["cases"]["bank"]["sha256"], bank["sha256"])
        self.assertEqual(declared["document"]["cases"]["bank"]["schema"], BANK_SCHEMA)
        request = declared["document"]
        self.assertEqual(request["mode"], FIXTURE_MODE)
        self.assertEqual(request["origin"], "fixture")
        self.assertIs(request["promotion"], False)
        self.assertEqual(request["modality"], RECORDING)
        self.assertIsNone(request["grants"]["passive_file"])
        self.assertEqual(self.disk_pins["bindings"]["grants"][RECORDING], RECORDING_GRANT)
        self.assertEqual(request["grants"][RECORDING]["sha256"],
                         self.disk_pins["parents"][RECORDING_GRANT]["sha256"])
        self.assertEqual(len(set(declared["reference_ids"])), len(BANK_ORDER))

    def test_bank_order_is_admitted_with_each_case_bound_to_its_reference(self):
        case = self.cases["bank_order"]
        admission = self.admission("bank_order")
        self.assertIs(admission["admitted"], True)
        self.assertEqual(admission["modality"], RECORDING)
        self.assertEqual(admission["case_ids"], case["case_ids"])
        self.assertEqual(admission["reference_ids"], case["reference_ids"])
        self.assertEqual(list(zip(admission["case_ids"], admission["reference_ids"])),
                         [(ALPHA, REFERENCE_ALPHA), (BETA, REFERENCE_BETA)])
        self.assertEqual(admission["bank_sha256"], self.bank["sha256"])
        self.assertEqual(admission["request_sha256"], digest_of(case["bytes"]))
        self.assertEqual(admission["grant"]["grant_id"], RECORDING_GRANT)
        self.assertEqual(admission["grant"]["kind"], RECORDING)

    def test_reversing_both_cases_and_their_paired_references_is_admitted(self):
        case = self.cases["reversed_pairs"]
        base = self.cases["bank_order"]
        self.assertEqual(case["case_ids"], list(reversed(base["case_ids"])))
        self.assertEqual(case["reference_ids"], list(reversed(base["reference_ids"])))
        self.assertEqual(diff_paths(base["document"], case["document"]),
                         [("cases", "case_ids", 0), ("cases", "case_ids", 1),
                          ("cases", "reference_ids", 0), ("cases", "reference_ids", 1)])
        self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(case["document"]))
        admission = self.admission("reversed_pairs")
        self.assertIs(admission["admitted"], True)
        self.assertEqual(admission["case_ids"], case["case_ids"])
        self.assertEqual(admission["reference_ids"], case["reference_ids"])
        self.assertEqual(list(zip(admission["case_ids"], admission["reference_ids"])),
                         [(BETA, REFERENCE_BETA), (ALPHA, REFERENCE_ALPHA)])
        baseline = self.admission("bank_order")
        self.assertNotEqual(admission["request_sha256"], baseline["request_sha256"])
        self.assertEqual(admission["request_sha256"], digest_of(case["bytes"]))
        for field in ("request_id", "modality", "grant", "bank_sha256", "template_sha256",
                      "witness_sha256", "render_profile_sha256", "producer_sha256",
                      "product_type", "parent_sha256", "witness_id", "producer_id",
                      "render_profile_id"):
            self.assertEqual(admission[field], baseline[field], field)
        self.assertEqual(admission["case_ids"], list(reversed(baseline["case_ids"])))
        self.assertEqual(sorted(admission["reference_ids"]),
                         sorted(baseline["reference_ids"]))

    def test_single_case_subsets_are_admitted_outside_the_order_check(self):
        bank = self.bank["document"]
        self.assertEqual([case_id for case_id, _ in recording_pairs(bank)].index(BETA), 1)
        for name, case_id in (("single_alpha", ALPHA), ("single_beta", BETA)):
            with self.subTest(subset=name):
                case = self.cases[name]
                self.assertEqual(case["case_ids"], [case_id])
                self.assertEqual(case["reference_ids"], [reference_by_id(bank, case_id)])
                self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(case["document"]))
                admission = self.admission(name)
                self.assertIs(admission["admitted"], True)
                self.assertEqual(admission["case_ids"], [case_id])
                self.assertEqual(admission["reference_ids"], [reference_by_id(bank, case_id)])
                self.assertEqual(admission["bank_sha256"], self.bank["sha256"])

    # ---- negative contrasts ---------------------------------------------------------

    def test_swapping_only_the_references_is_refused_as_case_reference_binding(self):
        case = self.cases["swapped_references"]
        base = self.cases["bank_order"]
        self.assertEqual(case["case_ids"], base["case_ids"])
        self.assertEqual(case["reference_ids"], list(reversed(base["reference_ids"])))
        self.assertEqual(sorted(case["reference_ids"]), sorted(base["reference_ids"]))
        self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(case["document"]),
                        "the mutant has to pass the pinned schema, or the refusal is not the "
                        "pairing rule")
        error = self.assertRefused(BINDING, "swapped_references")
        expected = [reference_by_id(self.bank["document"], case_id)
                    for case_id in case["case_ids"]]
        self.assertIn(str(expected), str(error))
        self.assertOnlyTheReferencesMoved("swapped_references")
        self.assertNotEqual(case["bytes"], base["bytes"])
        self.assertNotEqual(digest_of(case["bytes"]), digest_of(base["bytes"]))

    def test_a_single_case_carrying_another_cases_reference_is_refused_by_pairing(self):
        case = self.cases["single_beta_with_alpha_reference"]
        self.assertEqual(case["case_ids"], [BETA])
        self.assertEqual(case["reference_ids"], [REFERENCE_ALPHA])
        self.assertIn(REFERENCE_ALPHA, [reference for _, reference
                                        in recording_pairs(self.bank["document"])])
        self.assertTrue(self.validators[contract.REQUEST_FILE].is_valid(case["document"]),
                        "the mutant has to pass the pinned schema, or the refusal is not the "
                        "pairing rule")
        error = self.assertRefused(BINDING, "single_beta_with_alpha_reference")
        self.assertIn(str([REFERENCE_BETA]), str(error))
        self.assertNotEqual(REFERENCE_ALPHA, REFERENCE_BETA)

    def test_the_live_path_is_refused_before_any_order_verdict(self):
        case = self.cases["live_reversed"]
        self.assertEqual(case["document"]["mode"], LIVE_MODE)
        self.assertNotEqual(case["document"]["mode"], FIXTURE_MODE)
        self.assertEqual(diff_paths(self.cases["reversed_pairs"]["document"], case["document"]),
                         [("mode",)])
        error = self.assertRefused(LIVE, "live_reversed")
        self.assertNotEqual(error.code, BINDING,
                            "an order verdict on a live path would be a fabricated live pass")
        self.assertIs(self.admission("reversed_pairs")["admitted"], True)

    # ---- falsifiers -----------------------------------------------------------------

    def test_the_order_guard_is_what_produces_case_reference_binding(self):
        with neutralised_contract("order", ORDER_GUARD, ORDER_REPLACEMENT) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records,
                                           "swapped_references")
            self.assertIsNone(code)
            self.assertIs(admission["admitted"], True)
            self.assertEqual(admission["reference_ids"],
                             self.cases["swapped_references"]["reference_ids"])
            self.assertNotEqual(code, BINDING,
                                "the guard this review measures is gone, so its refusal "
                                "assertion cannot hold")
            for control in ("bank_order", "reversed_pairs"):
                with self.subTest(control=control):
                    self.assertIsNone(self.outcome(mutant, pins, validators, records,
                                                   control)[0])

    def test_the_paired_expectation_is_what_admits_the_reversal(self):
        accepted = self.admission("reversed_pairs")
        self.assertIs(accepted["admitted"], True)
        with neutralised_contract("bank_order", EXPECTED_LINE, BANK_ORDER_EXPECTED) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            self.assertIsNone(self.outcome(mutant, pins, validators, records, "bank_order")[0])
            code, admitted = self.outcome(mutant, pins, validators, records, "reversed_pairs")
            self.assertIsNone(admitted)
            self.assertEqual(code, BINDING,
                             "a literal bank-order expectation cannot admit the reversal")
            self.assertEqual(accepted["request_sha256"],
                             digest_of(canonical(self.cases["reversed_pairs"]["document"])),
                             "the refused document is byte for byte the one the accepted "
                             "module admits")
            self.assertEqual(self.outcome(mutant, pins, validators, records, "single_beta")[0],
                             BINDING)

    def test_the_refusal_is_positional_and_not_membership(self):
        with neutralised_contract("membership", COMPARISON_LINE, MEMBERSHIP_LINE) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records,
                                           "swapped_references")
            self.assertIsNone(code)
            self.assertIs(admission["admitted"], True)
            self.assertEqual(sorted(admission["reference_ids"]),
                             sorted(self.cases["bank_order"]["reference_ids"]))
            self.assertNotEqual(code, BINDING,
                                "a membership test would admit this swap, so the positional "
                                "assertion cannot hold")

    def test_the_live_path_cannot_pass_with_the_live_guard_removed(self):
        with neutralised_contract("live", LIVE_GUARD, LIVE_REPLACEMENT) as mutant:
            pins, _, validators = mutant.verify_pins()
            records = mutant.verify_parents(pins)
            code, admission = self.outcome(mutant, pins, validators, records, "live_reversed")
            self.assertIsNone(admission)
            self.assertNotEqual(code, LIVE)
            self.assertEqual(code, SCHEMA_REFUSAL,
                             "the pinned schema has to refuse a live mode on its own")
            self.assertIsNone(self.outcome(mutant, pins, validators, records,
                                           "reversed_pairs")[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
