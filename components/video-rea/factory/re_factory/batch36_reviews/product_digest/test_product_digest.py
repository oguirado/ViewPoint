#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture test for L10_SOURCE_DIGEST_PRODUCT_B36: a source digest is not product evidence.

The unit narrows the open `L10_COMPANION_PRODUCT_REPLAY_B35` to one question and refuses the
rest. When the first product of a complete manifest offers its own source digest as its entry
digest, does `verify_products` refuse it as `source_digest_only`, and is that refusal the
contract's own rather than the pinned schema's? Scope is offline and fixture-only: nothing here
captures, boots a capsule, installs a provider or reaches the network. No assembly, request or
production admission verdict is produced: `assembly_credit` is never called, and every request
here is `mode=offline_fixture`, `origin=fixture`, `promotion=false`.

The accepted contract at `contracts/reconstruction/test_contract.py` is read-only input. Its
`PINS.json`, `products.schema.json`, `verify_pins`, `verify_parents`, `build_request`,
`admit_request`, `build_entries`, `build_manifest`, `encode_canonical`, `decode_json`,
`round_trip` and `verify_products` are reused as they stand, and nothing in the accepted tree
is edited. `verify_products` reads the source-digest guard before the pinned schema, so a
refusal code alone cannot tell a contract refusal from a document the schema would reject
anyway. The schema proof is therefore an oracle of its own.

Five behaviours carry the unit:

1. The recording-only request is built once, written, reopened and admitted. Its reopened
   bytes are frozen, and every manifest here binds exactly those bytes.
2. A genuine complete manifest is serialized and reopened from disk. `verify_products`
   reports `state=complete`, the assigned product ids in order and no missing product.
3. In a second copy the first `entry_sha256` is replaced with that entry's own
   `source_sha256`, and the enclosing manifest is rebuilt from the same request bytes. It
   differs from the genuine copy at that one leaf and at the product root that covers it.
4. The second copy passes the pinned schema. The schema is the one on disk by a digest
   computed here, and a validator compiled here and the contract's own validator both accept
   the copy. The same schema rejects a null digest, so the acceptance is not a permissive one.
5. `verify_products` refuses the second copy as `source_digest_only`, naming the first
   product, while the genuine copy is still admitted.

A schema rejection cannot satisfy the last oracle. A null digest is refused with the same code
and is schema-invalid; an upper-case digest passes the guard and is refused as
`manifest_schema`. Only the conjunction of the schema proof and the refusal is counted here.

Each test fails if the rule it measures is neutralised. The last four tests import the
accepted module from a private temporary root with exactly one guard replaced, or with the
pinned products schema replaced and re-pinned, and run the same oracle against it. Each anchor
is matched once or the test refuses by name, so contract drift cannot pass silently.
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

from jsonschema import Draft202012Validator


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


REQUIRED = ("ContractError", "PRODUCTS_FILE", "SCHEMA_FILES", "admit_request", "build_entries",
            "build_manifest", "build_request", "decode_json", "encode_canonical", "round_trip",
            "verify_parents", "verify_pins", "verify_products")
MISSING = [name for name in REQUIRED if not hasattr(contract, name)]
if MISSING:
    raise RuntimeError(f"the accepted contract no longer exports {MISSING} - do not invent")

RECORDING = "recording_only"
RECORDING_GRANT = "grant.reconstruction.recording"
COMPLETE = "complete"
REFUSAL = "source_digest_only"
SCHEMA_REFUSAL = "manifest_schema"
BINDING_REFUSAL = "manifest_request_binding"
FIRST_PRODUCT = "product.reconstruction.model"
# The products the fixture assigns, in the order the accepted contract builds them, each with
# the product type `PINS.json` pins for it.
ASSIGNED = (
    (FIRST_PRODUCT, "re.program_model/v1"),
    ("product.reconstruction.spec", "re.program_spec/v1"),
    ("product.reconstruction.bundle", "re.bundle/v1"),
)

# The guards and the reports the falsifiers neutralise. Each anchor is the accepted source
# text, so a rewrite of the accepted file refuses here instead of measuring something else.
SOURCE_DIGEST_GUARD = (
    "        if offered is None or offered == source or offered in pinned_digests "
    "| source_digests:\n"
    '            raise ContractError("source_digest_only", product_id)')
NEUTRALISED = "        pass  # neutralised by this review"
ORDER_GUARD = '        "product_ids": [entry["product_id"] for entry in entries],\n'
ORDER_REPLACEMENT = (
    '        "product_ids": [entry["product_id"] for entry in reversed(entries)],\n')
STATE_GUARD = '        "state": document["state"],\n'
STATE_REPLACEMENT = '        "state": "partial",\n'
MISSING_GUARD = '        "missing": [row["product_id"] for row in document["missing"]],\n'
MISSING_REPLACEMENT = (
    '        "missing": [row["product_id"] for row in document["missing"]]\n'
    '                        + ["product.reconstruction.bundle"],\n')
BINDING_GUARD = '        "request_sha256": raw_digest(request_bytes),\n'
BINDING_REPLACEMENT = (
    '        "request_sha256": raw_digest(bytes(request_bytes) + b"\\n"),\n')
# The `entry_sha256` property of the accepted products schema, and a replacement that refuses
# every digest, so the private root stays a pinned and internally consistent schema tree.
ENTRY_DIGEST_PROPERTY = {"$ref": "#/$defs/digest"}
REJECTING_ENTRY_DIGEST_PROPERTY = {"type": "integer"}


def canonical(document):
    """Canonical JSON bytes, computed here rather than borrowed from the module under review."""
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return (text + "\n").encode("utf-8")


def digest_of(payload):
    """SHA-256 of the bytes that were actually reopened."""
    return hashlib.sha256(payload).hexdigest()


def leaf_differences(left, right, path=()):
    """The leaf paths at which two JSON documents differ."""
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return {path}
        return set().union(*(leaf_differences(left[key], right[key], path + (key,))
                             for key in left))
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return {path}
        return set().union(*(leaf_differences(item, other, path + (index,))
                             for index, (item, other) in enumerate(zip(left, right))))
    return set() if left == right else {path}


def serialize(module, path, document):
    """Serialize one manifest as canonical bytes, write it and reopen it from disk."""
    data = module.encode_canonical(document)
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    read = path.read_bytes()
    if read != data or canonical(document) != data:
        raise AssertionError(f"{path.parent.name} did not reopen to the canonical bytes written")
    return read, module.decode_json(read)


MEASURED = {}


def setUpModule():
    """Forget the previous run's measurements; each run measures afresh, once."""
    MEASURED.clear()


def measured(key, collector):
    """Measure once per suite run, so one broken behaviour fails one test, not the class."""
    if key not in MEASURED:
        MEASURED[key] = collector()
    return MEASURED[key]


def frozen_request():
    """The recording-only request, frozen once: built, written, reopened and admitted."""
    def freeze():
        pins, _, validators = contract.verify_pins(ROOT)
        records = contract.verify_parents(pins)
        request = contract.build_request(pins, RECORDING, records=records)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_bytes(canonical(request))
            data = path.read_bytes()
            reopened = contract.decode_json(data)
            if (canonical(reopened) != data or contract.encode_canonical(reopened) != data
                    or reopened != request):
                raise AssertionError("the request did not reopen to its own canonical bytes")
            admission = contract.admit_request(reopened, pins, validators, records=records)
        if (admission["modality"] != RECORDING
                or admission["grant"]["grant_id"] != RECORDING_GRANT
                or admission["grant"]["kind"] != RECORDING
                or admission["request_sha256"] != digest_of(data)):
            raise AssertionError("the frozen request is not the admitted recording-only request")
        return {"bytes": data, "admission": admission,
                "entries": contract.build_entries(pins, RECORDING)}
    return measured("request", freeze)


def build_case(module):
    """Serialize and reopen the genuine complete manifest and its altered second copy."""
    pins, _, validators = module.verify_pins(module.ROOT)
    frozen = frozen_request()
    genuine_manifest = module.build_manifest(frozen["bytes"], copy.deepcopy(frozen["entries"]),
                                             state=COMPLETE)
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        genuine_bytes, genuine = serialize(module, base / "genuine" / "manifest.json",
                                           genuine_manifest)
        altered_entries = copy.deepcopy(genuine["entries"])
        altered_entries[0]["entry_sha256"] = altered_entries[0]["source_sha256"]
        altered_bytes, altered = serialize(
            module, base / "second" / "manifest.json",
            module.build_manifest(frozen["bytes"], altered_entries, state=COMPLETE))
    return {"pins": pins, "validators": validators, "records": module.verify_parents(pins),
            "genuine": genuine, "genuine_bytes": genuine_bytes, "altered": altered,
            "altered_bytes": altered_bytes, "altered_entries": altered_entries}


def refusal(module, case, document):
    """The ContractError `verify_products` ends with, or None when the manifest is admitted."""
    try:
        module.verify_products(document, case["pins"], case["validators"],
                               frozen_request()["bytes"], records=case["records"])
    except contract.ContractError as error:
        return error
    return None


@contextlib.contextmanager
def private_root(tag, guards=(), schema=None):
    """Import the accepted contract from a private temporary root.

    `guards` are (accepted text, replacement) pairs, each matched exactly once. `schema`
    replaces the pinned products schema, and the root's pin table is re-pinned to it with this
    file's own canonical encoder, so the root stays a pinned and internally consistent tree.
    """
    source = (ROOT / "test_contract.py").read_text(encoding="utf-8")
    for guard, replacement in guards:
        matches = source.count(guard)
        if matches != 1:
            raise AssertionError(f"{tag}: the accepted guard matches {matches} times, not once")
        source = source.replace(guard, replacement)
    pins = json.loads((ROOT / "PINS.json").read_bytes())
    if schema is not None:
        pins["files"][contract.PRODUCTS_FILE] = digest_of(canonical(schema))
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        (base / "mutant_contract.py").write_text(source, encoding="utf-8")
        (base / "PINS.json").write_bytes(canonical(pins))
        for name in contract.SCHEMA_FILES:
            if name == contract.PRODUCTS_FILE and schema is not None:
                (base / name).write_bytes(canonical(schema))
            else:
                (base / name).write_bytes((ROOT / name).read_bytes())
        spec = importlib.util.spec_from_file_location(f"product_digest_private_{tag}",
                                                      base / "mutant_contract.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module


class ProductDigestTest(unittest.TestCase):
    """One positive oracle per accepted shape and one contrast per refusal."""

    def assertOracleCannotHold(self, module, oracle, label):
        """Run one oracle against a private root and require its named assertion to fail."""
        try:
            oracle(module)
        except AssertionError as error:
            self.assertIn(label, str(error))
        else:
            self.fail(f"{label} holds without the behaviour it measures")

    def source_digest_oracle(self, module, case, document):
        """True only when the pinned schema accepts the document and `verify_products` refuses
        it with `source_digest_only`. A schema rejection, an admission or any other refusal
        is False."""
        if not case["validators"][module.PRODUCTS_FILE].is_valid(document):
            return False
        error = refusal(module, case, document)
        return error is not None and error.code == REFUSAL

    # ---- oracles ------------------------------------------------------------------

    def complete_oracle(self, module):
        """The genuine copy reopens complete, with the assigned products in order and none
        missing."""
        case = build_case(module)
        genuine = case["genuine"]
        validator = case["validators"][module.PRODUCTS_FILE]
        self.assertEqual(module.round_trip(genuine, validator=validator),
                         case["genuine_bytes"], "genuine_reencodes_to_the_reopened_bytes")
        self.assertIsNone(refusal(module, case, genuine), "genuine_copy_is_admitted")
        verdict = module.verify_products(genuine, case["pins"], case["validators"],
                                         frozen_request()["bytes"], records=case["records"])
        self.assertEqual(verdict["state"], COMPLETE, "state_complete")
        self.assertEqual(verdict["product_ids"], [product for product, _ in ASSIGNED],
                         "product_ids_in_order")
        self.assertEqual(verdict["product_types"], [kind for _, kind in ASSIGNED],
                         "every_assigned_product_present_once")
        self.assertEqual((verdict["missing"], genuine["missing"]), ([], []),
                         "no_missing_products")

    def second_copy_oracle(self, module):
        """The second copy differs from the genuine one by the first entry digest alone and
        binds the same request bytes."""
        case = build_case(module)
        genuine, altered = case["genuine"], case["altered"]
        own_source = genuine["entries"][0]["source_sha256"]
        self.assertNotEqual(genuine["entries"][0]["entry_sha256"], own_source,
                            "genuine_first_entry_has_its_own_digest")
        self.assertEqual((altered["entries"][0]["entry_sha256"],
                          altered["entries"][0]["source_sha256"]), (own_source, own_source),
                         "second_copy_offers_its_own_source_digest")
        self.assertEqual(leaf_differences(genuine, altered),
                         {("entries", 0, "entry_sha256"), ("product_root_sha256",)},
                         "second_copy_changes_only_the_first_entry_digest")
        request = digest_of(frozen_request()["bytes"])
        self.assertEqual((genuine["request_sha256"], altered["request_sha256"]),
                         (request, request), "second_copy_binds_the_same_request_bytes")
        for name, document in (("genuine", genuine), ("second_copy", altered)):
            self.assertEqual(document["product_root_sha256"],
                             digest_of(canonical({"entries": document["entries"]})),
                             f"product_root_covers_the_entries:{name}")
        restored = copy.deepcopy(case["altered_entries"])
        restored[0]["entry_sha256"] = genuine["entries"][0]["entry_sha256"]
        self.assertEqual(module.encode_canonical(module.build_manifest(
            frozen_request()["bytes"], restored, state=COMPLETE)), case["genuine_bytes"],
            "restoring_the_digest_reproduces_the_genuine_bytes")

    def pinned_schema_oracle(self, module):
        """The second copy passes the products schema pinned for the root it was built in."""
        case = build_case(module)
        altered = case["altered"]
        schema = json.loads((module.ROOT / module.PRODUCTS_FILE).read_bytes())
        self.assertEqual(digest_of(canonical(schema)), case["pins"]["files"][module.PRODUCTS_FILE],
                         "pinned_schema_is_the_one_on_disk")
        here = Draft202012Validator(schema)
        validator = case["validators"][module.PRODUCTS_FILE]
        self.assertTrue(here.is_valid(altered), "altered_passes_the_pinned_schema")
        self.assertTrue(validator.is_valid(altered), "altered_passes_the_contract_validator")
        self.assertEqual(module.round_trip(altered, validator=validator),
                         case["altered_bytes"], "altered_reencodes_to_the_reopened_bytes")
        null_entries = copy.deepcopy(case["altered_entries"])
        null_entries[0]["entry_sha256"] = None
        self.assertFalse(here.is_valid(module.build_manifest(frozen_request()["bytes"],
                                                             null_entries, state=COMPLETE)),
                         "pinned_schema_rejects_a_null_digest")

    def refusal_oracle(self, module):
        """The genuine copy is admitted and the second copy is refused for its source digest."""
        case = build_case(module)
        self.assertIsNone(refusal(module, case, case["genuine"]), "genuine_copy_is_admitted")
        error = refusal(module, case, case["altered"])
        self.assertEqual(getattr(error, "code", None), REFUSAL,
                         "altered_refused_source_digest_only")
        self.assertEqual(str(error), f"{REFUSAL}: {FIRST_PRODUCT}",
                         "refusal_names_the_first_product")

    # ---- positive oracles and contrasts -------------------------------------------

    def test_genuine_complete_manifest_reopens_complete_in_order_with_nothing_missing(self):
        self.complete_oracle(contract)

    def test_second_copy_differs_only_in_the_first_entry_digest_and_binds_the_same_request(self):
        self.second_copy_oracle(contract)

    def test_second_copy_passes_the_pinned_schema(self):
        self.pinned_schema_oracle(contract)

    def test_verify_products_refuses_the_second_copy_with_source_digest_only(self):
        self.refusal_oracle(contract)

    def test_a_schema_rejection_cannot_satisfy_the_oracle(self):
        case = build_case(contract)
        source = case["altered_entries"][0]["source_sha256"]
        self.assertTrue(self.source_digest_oracle(contract, case, case["altered"]),
                        "the second copy satisfies the oracle")
        for name, offered in (("null_digest", None), ("upper_case_digest", source.upper())):
            with self.subTest(variant=name):
                entries = copy.deepcopy(case["altered_entries"])
                entries[0]["entry_sha256"] = offered
                variant = contract.build_manifest(frozen_request()["bytes"], entries,
                                                  state=COMPLETE)
                self.assertFalse(case["validators"][contract.PRODUCTS_FILE].is_valid(variant),
                                 f"{name} is schema-rejected")
                error = refusal(contract, case, variant)
                # The null digest meets the source-digest guard before the schema is read. The
                # upper-case digest is neither null, nor the source, nor a pinned digest, so
                # only the schema refuses it.
                self.assertEqual(getattr(error, "code", None),
                                 REFUSAL if offered is None else SCHEMA_REFUSAL,
                                 f"{name} is refused")
                self.assertFalse(self.source_digest_oracle(contract, case, variant),
                                 f"{name} does not satisfy the oracle")

    # ---- falsifiers ---------------------------------------------------------------

    def test_the_source_digest_guard_is_what_refuses_the_second_copy(self):
        with private_root("guard", ((SOURCE_DIGEST_GUARD, NEUTRALISED),)) as mutant:
            self.complete_oracle(mutant)
            self.assertOracleCannotHold(mutant, self.refusal_oracle,
                                        "altered_refused_source_digest_only")
            case = build_case(mutant)
            self.assertIsNone(refusal(mutant, case, case["altered"]),
                              "without the guard the second copy is admitted")

    def test_the_report_is_what_the_complete_oracle_measures(self):
        reports = (("order", ORDER_GUARD, ORDER_REPLACEMENT, "product_ids_in_order"),
                   ("state", STATE_GUARD, STATE_REPLACEMENT, "state_complete"),
                   ("missing", MISSING_GUARD, MISSING_REPLACEMENT, "no_missing_products"))
        for tag, guard, replacement, label in reports:
            with self.subTest(report=tag):
                with private_root(tag, ((guard, replacement),)) as mutant:
                    self.assertOracleCannotHold(mutant, self.complete_oracle, label)
                    self.refusal_oracle(mutant)

    def test_the_request_binding_is_what_the_second_copy_oracle_measures(self):
        with private_root("binding", ((BINDING_GUARD, BINDING_REPLACEMENT),)) as mutant:
            self.assertOracleCannotHold(mutant, self.second_copy_oracle,
                                        "second_copy_binds_the_same_request_bytes")
            case = build_case(mutant)
            self.assertEqual(refusal(mutant, case, case["genuine"]).code, BINDING_REFUSAL)
            self.assertEqual(refusal(mutant, case, case["altered"]).code, REFUSAL)

    def test_a_schema_rejection_is_not_the_oracle_when_the_guard_still_refuses(self):
        schema = json.loads((ROOT / contract.PRODUCTS_FILE).read_bytes())
        if schema["$defs"]["entry"]["properties"]["entry_sha256"] != ENTRY_DIGEST_PROPERTY:
            raise AssertionError("the accepted products schema no longer types entry_sha256 "
                                 "as a digest")
        schema["$defs"]["entry"]["properties"]["entry_sha256"] = REJECTING_ENTRY_DIGEST_PROPERTY
        with private_root("schema", (), schema=schema) as mutant:
            self.assertOracleCannotHold(mutant, self.pinned_schema_oracle,
                                        "altered_passes_the_pinned_schema")
            case = build_case(mutant)
            self.assertFalse(case["validators"][mutant.PRODUCTS_FILE].is_valid(case["altered"]),
                             "the replaced pinned schema rejects the second copy")
            self.assertEqual(refusal(mutant, case, case["altered"]).code, REFUSAL,
                             "the guard still refuses before the schema is read")
            self.assertFalse(self.source_digest_oracle(mutant, case, case["altered"]),
                             "a schema rejection is not the oracle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
