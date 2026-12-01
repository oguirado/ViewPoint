# SPDX-License-Identifier: AGPL-3.0-only
"""Offline fixture contract for the L10 reconstruction request, case bank and products.

Scope is offline and fixture-only: nothing here captures, boots a capsule, installs a
provider or reaches the network. The module answers three questions and refuses the rest.

1. Does the pinned contract still describe the bytes on disk? `verify_pins` reopens
   `request.schema.json`, `case_bank.schema.json` and `products.schema.json`, hashes each
   one canonically and refuses inventory or digest drift.
2. May this request be admitted? `admit_request` binds the nine declared coordinates of a
   reconstruction request: grants, modality, template, case and reference ids, witness,
   render profile, authorized producer, product type and parent digests. A recording-only
   request and a separately granted passive-file request are the only accepted modalities.
   Every other mode is `LIVE_EXECUTION_PARKED`, because the live gates are AUSENTE.
   Parent and companion references must name the source for the granted modality or the
   top-level template. Every parent a requested case marks `required` must stand in the
   request with its digest, and each schema may appear only once in the request's parents.
3. Does this product manifest stand? `PINS.json` → `products` assigns every product id of
   this fixture its type and the digest of the synthetic bytes it is made of, and
   the producer binding must agree with the fixture's authorized producer record and
   case-bank references. `verify_products` requires each entry's lineage to contain
   exactly the source and template admitted for the request. It also refuses a repeated
   product id, a manifest that does not bind the canonical bytes of an admitted request,
   an unpinned or cross-modality source, an unpinned parent, an unpinned or misassigned
   product type, a digest that differs from the pinned payload's digest, and a source
   digest offered as the product's own evidence. Entries and
   typed rows have to partition the assigned ids exactly, so no id may be invented,
   duplicated or dropped. A partial manifest carries one typed
   `AUSENTE — no inventar` row per missing product; a complete manifest carries none.
   `round_trip` re-encodes either state to the same canonical bytes.

Coverage, type and digest of a product are separate bindings, and each is checked against
its own pinned coordinate rather than against the workspace of product types: a manifest
that keeps a pinned digest somewhere in the table, or a type the factory would eventually
admit, still fails when it is not the type or the bytes this fixture assigned to that id.

The eleven synthetic parent records and three product-type descriptors below are embedded
here and pinned independently in `PINS.json`, so a pin is never computed from the record it
is meant to guard. Every parent is marked `synthetic`, `origin=fixture`, `promotion=false`.
Two of the three grants share the `passive_file` kind; only the grant a binding slot names
may be offered, and a request that declares another pinned grant in its recording slot is
refused by kind.

The assembly is a separate surface. `assembly_credit` reopens the accepted L9-CONTRACTS,
L9-JOURNAL and L9-RECONSTRUCT protocol receipts at the receiving tree, repins the bytes it
actually read against the complete digest map the caller must supply, and reaches exactly
one answer: `credit: false`. Every receipt carries the same five fields and they are typed:
`accepted` and `promotion` are JSON booleans and `origin` is text, so an integer verdict or a
boolean origin is `assembly_receipt_shape` and never a truthiness read. Receipts that reopen
but are not fixture receipts (`origin=fixture`, `promotion=false`, the fixture receipt schema)
are `LIVE_EXECUTION_PARKED` refusals, so no receipt this fixture can read promotes the
reconstruction it describes. This
fixture declares no receiving-tree coordinate (`PINS.json` → `assembly.receipts` is empty),
so `assembly_credit` on this tree refuses with `assembly_receipt_coordinate_absent` and the
fixture earns no L10_CONTRACT assembly credit; the assembly has to reopen and repin its own
receipts at its own tree.

What `assembly_credit` demonstrates is synthetic receipt readback and repinning, not the
L10_CONTRACT assembly gate. The accepted L9-CONTRACTS, L9-JOURNAL and L9-RECONSTRUCT
protocol receipts are AUSENTE — no inventar at this tree, so the gate stays pending until
the receiving assembly independently verifies and repins the actual accepted receipt bytes.

Refusal order is part of the contract, because a mutation that changes one field leaves its
neighbours stale:

`admit_request`: live path → request shape → pinned schema → verified parent map → grant
slot, kind and separation → template → case bank → cases and reference ids → witness →
render profile → producer → product type → parents (required null, attribution and pin,
schema uniqueness, admitted binding, required case coverage) → companions (pin,
attribution and admitted binding). The parent map checks the authorized producer binding
and case-bank parent attribution before request references are resolved.

`verify_products`: verified parent map → document shape → product assignment → product id
uniqueness and digest roles → pinned schema → request binding → state and missing rows →
entry source, parent pins and attribution, source lineage, remaining lineage, assigned
product type and pinned payload digest → assigned-id coverage → product root.

Reuse is read-only: `contracts.loop9.verify` supplies the JSON readback, the raw digest and
the error type, and `contracts.pins` supplies the canonical hash used by every pin here.
"""

import json
from pathlib import Path, PurePosixPath
import tempfile
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from contracts.loop9.verify import ContractError, decode_json, raw_digest
from contracts.pins import canonical_digest


ROOT = Path(__file__).resolve().parent
PINS_NAME = "PINS.json"
PINS_SCHEMA = "rea.reconstruction.contract_pins/v1"
REQUEST_FILE = "request.schema.json"
BANK_FILE = "case_bank.schema.json"
PRODUCTS_FILE = "products.schema.json"
SCHEMA_FILES = (REQUEST_FILE, BANK_FILE, PRODUCTS_FILE)

REQUEST_SCHEMA = "rea.reconstruction.request/v1"
BANK_SCHEMA = "rea.reconstruction.case_bank/v1"
PRODUCTS_SCHEMA = "rea.reconstruction.products/v1"

ABSENT_STATUS = "AUSENTE \u2014 no inventar"

ASSEMBLY_PROTOCOLS = ("L9-CONTRACTS", "L9-JOURNAL", "L9-RECONSTRUCT")
RECEIPT_FIELDS = {"schema", "protocol", "accepted", "origin", "promotion"}
RECEIPT_SCHEMA = "rea.reconstruction.assembly_receipt.fixture/v1"
LIVE_GATE = "LIVE_EXECUTION_PARKED"

# Independently fixed pins of the two synthetic source records below. The bank repeats them
# as literals and PINS.json pins them again, so drift is a refusal and not a quiet
# recomputation.
SOURCE_JOURNAL_PIN = "dff1270ad2a7f4f04ae4cf86a59b2f2ce9314bc37bae721717c1f126732652c5"
SOURCE_PASSIVE_PIN = "ff1df0f318ce0b2e2edfaedb9a0935fada765a3a02a51f23f79253d5ae9b7ed4"
PRODUCER_RECORD = "producer.reconstruction.fixture"
PRODUCER_NAME = "rea.fixture"

# Synthetic payloads whose digests the source records declare. These bytes are the fixture:
# no capture, file read or decoder produced them.
JOURNAL_PAYLOAD = b"fixture: recorded journal alpha,beta\n"
PASSIVE_PAYLOAD = b"fixture: passive file gamma\n"

# The synthetic bytes each reconstruction product is made of. `PINS.json` -> `products`
# fixes the type every id carries and the digest of these bytes, so a product entry is
# measured against the pin and never against a digest it supplies about itself.
PRODUCT_PAYLOADS = {
    "product.reconstruction.model": b"fixture: program model\n",
    "product.reconstruction.spec": b"fixture: program spec\n",
    "product.reconstruction.bundle": b"fixture: bundle manifest\n",
}


# Synthetic parent records. Each record is a literal: its digest is fixed in PINS.json, so
# editing a record without editing its pin fails `verify_parents` by name.
PARENTS = {
    "grant.reconstruction.recording": {
        "schema": "rea.reconstruction.grant/v1",
        "grant_id": "grant.reconstruction.recording",
        "kind": "recording_only",
        "authority": "operator-ruling",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "grant.reconstruction.passive": {
        "schema": "rea.reconstruction.grant/v1",
        "grant_id": "grant.reconstruction.passive",
        "kind": "passive_file",
        "authority": "operator-ruling",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    # Pinned but bound to no grant slot. A request may declare it in `grants.recording_only`
    # and the admission refuses it by kind, which is the wrong-kind contrast.
    "grant.reconstruction.passive_secondary": {
        "schema": "rea.reconstruction.grant/v1",
        "grant_id": "grant.reconstruction.passive_secondary",
        "kind": "passive_file",
        "authority": "operator-ruling",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "template.reconstruction.journal_cli": {
        "schema": "rea.reconstruction.template/v1",
        "template_id": "template.reconstruction.journal_cli",
        "steps": ["admit", "model", "spec", "bundle"],
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "template.reconstruction.passive_probe": {
        "schema": "rea.reconstruction.template/v1",
        "template_id": "template.reconstruction.passive_probe",
        "steps": ["admit", "model"],
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "witness.reconstruction.custodian": {
        "schema": "rea.reconstruction.witness/v1",
        "witness_id": "witness.reconstruction.custodian",
        "independent": True,
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "render.reconstruction.probe": {
        "schema": "rea.reconstruction.render_profile/v1",
        "profile_id": "render.reconstruction.probe",
        "mode": "probe",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "producer.reconstruction.fixture": {
        "schema": "rea.reconstruction.producer/v1",
        "producer_id": "producer.reconstruction.fixture",
        "authorized": True,
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "source.reconstruction.journal": {
        "schema": "rea.reconstruction.source/v1",
        "source_id": "source.reconstruction.journal",
        "kind": "recording_only",
        "content_sha256": raw_digest(JOURNAL_PAYLOAD),
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "source.reconstruction.passive": {
        "schema": "rea.reconstruction.source/v1",
        "source_id": "source.reconstruction.passive",
        "kind": "passive_file",
        "content_sha256": raw_digest(PASSIVE_PAYLOAD),
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "bank.reconstruction.fixture": {
        "schema": BANK_SCHEMA,
        "bank_id": "bank.reconstruction.fixture",
        "origin": "fixture",
        "promotion": False,
        "synthetic": True,
        "template_sha256": "cd1b714bfb8edbb0b8f33e40dd44ccb1bf92ba52b33514cb6f7843348c9d4a67",
        "cases": [
            {
                "case_id": "case.reconstruction.recording.alpha",
                "reference_id": "reference.reconstruction.recording.alpha",
                "modality": "recording_only",
                "synthetic": True,
                "parents": [
                    {
                        "schema": "rea.reconstruction.source/v1",
                        "sha256": SOURCE_JOURNAL_PIN,
                        "producer": "rea.fixture",
                        "required": True,
                    }
                ],
            },
            {
                "case_id": "case.reconstruction.recording.beta",
                "reference_id": "reference.reconstruction.recording.beta",
                "modality": "recording_only",
                "synthetic": True,
                "parents": [
                    {
                        "schema": "rea.reconstruction.source/v1",
                        "sha256": SOURCE_JOURNAL_PIN,
                        "producer": "rea.fixture",
                        "required": True,
                    }
                ],
            },
            {
                "case_id": "case.reconstruction.passive.gamma",
                "reference_id": "reference.reconstruction.passive.gamma",
                "modality": "passive_file",
                "synthetic": True,
                "parents": [
                    {
                        "schema": "rea.reconstruction.source/v1",
                        "sha256": SOURCE_PASSIVE_PIN,
                        "producer": "rea.fixture",
                        "required": True,
                    }
                ],
            },
        ],
    },
}

# The three product types of the reconstruction route. Their schema bodies live in the
# factory (RF-R) and are AUSENTE here: only the fixture descriptors are pinned.
PRODUCT_TYPES = {
    "re.program_model/v1": {
        "product_type": "re.program_model/v1",
        "schema_body": "AUSENTE",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "re.program_spec/v1": {
        "product_type": "re.program_spec/v1",
        "schema_body": "AUSENTE",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
    "re.bundle/v1": {
        "product_type": "re.bundle/v1",
        "schema_body": "AUSENTE",
        "synthetic": True,
        "origin": "fixture",
        "promotion": False,
    },
}

PARENT_SCHEMAS = {
    "grant": "rea.reconstruction.grant/v1",
    "template": "rea.reconstruction.template/v1",
    "witness": "rea.reconstruction.witness/v1",
    "render_profile": "rea.reconstruction.render_profile/v1",
    "producer": "rea.reconstruction.producer/v1",
    "source": "rea.reconstruction.source/v1",
    "bank": BANK_SCHEMA,
}

PINS_FIELDS = {"schema", "origin", "promotion", "synthetic", "files", "parents",
               "product_types", "products", "bindings", "assembly"}
PIN_ROW_FIELDS = {"sha256", "role", "synthetic", "origin", "promotion"}
PRODUCT_ROW_FIELDS = {"product_type", "payload_sha256", "synthetic", "origin", "promotion"}
REQUEST_FIELDS = {"schema", "request_id", "mode", "origin", "promotion", "modality",
                  "grants", "template", "cases", "witness", "render_profile", "producer",
                  "product_type", "parents", "companions"}
REFERENCE_FIELDS = {"schema", "sha256", "producer"}


def encode_canonical(document):
    """Canonical JSON bytes: sorted keys, no spaces, LF terminated.

    `canonical_digest` hashes exactly this text, so `canonical_digest(value)` equals
    `raw_digest(encode_canonical(value))` for every document this contract admits.
    """
    text = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return (text + "\n").encode("utf-8")


def _refuse_shape(value, fields, code, detail):
    if not isinstance(value, dict) or value.keys() != fields:
        raise ContractError(code, detail)


def _validators(documents):
    """Compile one validator per pinned schema from an offline registry."""
    try:
        registry = Registry().with_resources(
            (document["$id"], Resource.from_contents(document, default_specification=DRAFT202012))
            for document in documents.values()
        )
        return {name: Draft202012Validator(document, registry=registry,
                                          format_checker=FormatChecker())
                for name, document in documents.items()}
    except (AttributeError, KeyError, TypeError) as error:
        raise ContractError("schema_registry", str(error)) from error


def load_pins(root=ROOT):
    """Read the pin table once and return it with the digest of its own bytes."""
    data = (Path(root) / PINS_NAME).read_bytes()
    return decode_json(data), raw_digest(data)


def verify_pins(root=ROOT, *, manifest_sha256=None):
    """Reopen the three schemas against the pin table and compile their validators."""
    pins, measured = load_pins(root)
    if manifest_sha256 is not None and manifest_sha256 != measured:
        raise ContractError("pins_manifest_sha256", f"{PINS_NAME} is {measured}")
    _refuse_shape(pins, PINS_FIELDS, "pins_manifest_shape", PINS_NAME)
    if pins["schema"] != PINS_SCHEMA:
        raise ContractError("pins_manifest_shape", pins["schema"])
    if (pins["synthetic"] is not True or pins["origin"] != "fixture"
            or pins["promotion"] is not False):
        raise ContractError("pins_manifest_shape", "fixture flags")

    root = Path(root)
    on_disk = {path.name for path in root.glob("*.schema.json")}
    if on_disk != set(SCHEMA_FILES) or set(pins["files"]) != on_disk:
        raise ContractError("pins_inventory", f"disk={sorted(on_disk)} pins={sorted(pins['files'])}")
    documents = {}
    for name in SCHEMA_FILES:
        data = (root / name).read_bytes()
        document = decode_json(data)
        if canonical_digest(document) != pins["files"][name]:
            raise ContractError("pins_schema_sha256", name)
        documents[name] = document
    return pins, documents, _validators(documents)


def verify_parents(pins, records=None, product_types=None):
    """Reopen every embedded parent against its independent pin and its role rule."""
    records = PARENTS if records is None else records
    product_types = PRODUCT_TYPES if product_types is None else product_types
    pinned = pins["parents"]
    if set(records) != set(pinned) or not pinned:
        raise ContractError("parent_inventory",
                            f"embedded={sorted(records)} pins={sorted(pinned)}")
    bindings = pins["bindings"]
    bound_template = pinned[bindings["template"]]["sha256"] if bindings["template"] in pinned else None
    for name in sorted(records):
        record = records[name]
        row = pinned[name]
        _refuse_shape(row, PIN_ROW_FIELDS, "parent_pin_shape", name)
        if row["synthetic"] is not True or row["origin"] != "fixture" or row["promotion"] is not False:
            raise ContractError("parent_flags", name)
        if (record.get("synthetic") is not True or record.get("origin") != "fixture"
                or record.get("promotion") is not False):
            raise ContractError("parent_flags", name)
        if canonical_digest(record) != row["sha256"]:
            raise ContractError("parent_pin_mismatch", name)
        if record.get("schema") != PARENT_SCHEMAS.get(row["role"]):
            raise ContractError("parent_role", name)

    for slot, name in bindings["grants"].items():
        if records[name]["kind"] != slot:
            raise ContractError("grant_binding", name)
    for slot, name in bindings["sources"].items():
        if records[name]["kind"] != slot:
            raise ContractError("parent_role", name)
    if records[bindings["witness"]].get("independent") is not True:
        raise ContractError("witness_not_independent", bindings["witness"])
    producer = records.get(PRODUCER_RECORD, {})
    if (bindings.get("producer") != PRODUCER_RECORD
            or bindings.get("producer_name") != PRODUCER_NAME
            or producer.get("producer_id") != PRODUCER_RECORD):
        raise ContractError("producer_binding", f"expected {PRODUCER_RECORD} as {PRODUCER_NAME}")
    if producer.get("authorized") is not True:
        raise ContractError("producer_not_authorized", PRODUCER_RECORD)
    bank = records[bindings["bank"]]
    if bank["template_sha256"] != bound_template:
        raise ContractError("template_mismatch", "bank.template_sha256")
    for case in bank["cases"]:
        source_slot = bindings["sources"].get(case["modality"])
        source_pin = pinned[source_slot]["sha256"] if source_slot in pinned else None
        expected = {
            PARENT_SCHEMAS["source"]: source_pin,
            PARENT_SCHEMAS["template"]: bound_template,
        }
        seen = set()
        for parent in case["parents"]:
            reference = {key: parent.get(key) for key in REFERENCE_FIELDS}
            record = _pinned_record(reference, pins, "parent", records)
            schema = record["schema"]
            detail = f"{case['case_id']}/{schema}"
            if schema not in expected:
                raise ContractError("parent_unexpected", detail)
            if schema in seen:
                raise ContractError("parent_schema_duplicate", detail)
            seen.add(schema)
            if reference["sha256"] != expected[schema]:
                code = ("case_source_mismatch" if schema == PARENT_SCHEMAS["source"]
                        else "template_substituted")
                raise ContractError(code, detail)

    for name, descriptor in product_types.items():
        row = pins["product_types"].get(name)
        if row is None:
            raise ContractError("product_type_unpinned", name)
        if set(row) != {"sha256", "synthetic", "origin", "promotion", "schema_body"}:
            raise ContractError("parent_pin_shape", name)
        if canonical_digest(descriptor) != row["sha256"]:
            raise ContractError("parent_pin_mismatch", name)
        if row["schema_body"] != "AUSENTE":
            raise ContractError("product_type_schema", name)
    return records


def verify_product_assignment(pins, payloads=None):
    """Reopen the fixture's product assignment against the bytes it names.

    Every assigned id carries one type and the digest of one synthetic payload. The payload
    is read from the module, re-measured here and required to equal its pin, so the pair
    `(assigned type, measured digest)` is what an entry has to match. An assignment with no
    product, an unassigned type, a missing payload or a drifted pin is refused instead of
    shrinking the coverage the manifest is checked against.
    """
    payloads = PRODUCT_PAYLOADS if payloads is None else payloads
    assigned = pins["products"]
    if not assigned:
        raise ContractError("product_assignment_absent", "the pins assign no product")
    measured = {}
    for product_id in sorted(assigned):
        row = assigned[product_id]
        _refuse_shape(row, PRODUCT_ROW_FIELDS, "product_assignment_shape", product_id)
        if row["synthetic"] is not True or row["origin"] != "fixture" or row["promotion"] is not False:
            raise ContractError("product_flags", product_id)
        if row["product_type"] not in pins["product_types"]:
            raise ContractError("product_type_unpinned", row["product_type"])
        payload = payloads.get(product_id)
        if payload is None:
            raise ContractError("product_payload_absent", product_id)
        if raw_digest(payload) != row["payload_sha256"]:
            raise ContractError("product_payload_pin_mismatch", product_id)
        measured[product_id] = {"product_type": row["product_type"],
                                "payload_sha256": raw_digest(payload)}
    return measured


def verify_case_bank(bank, pins, validators):
    """Reopen the synthetic case bank and refuse repeated ids or a substituted template."""
    if bank is None:
        raise ContractError("case_bank_absent", "case bank not supplied")
    _refuse_shape(bank, {"schema", "bank_id", "origin", "promotion", "synthetic",
                         "template_sha256", "cases"}, "case_bank_shape", "case bank")
    case_ids = set()
    references = set()
    for case in bank["cases"] if isinstance(bank["cases"], list) else ():
        if not isinstance(case, dict):
            continue
        case_id = case.get("case_id")
        reference_id = case.get("reference_id")
        if isinstance(case_id, str):
            if case_id in case_ids:
                raise ContractError("duplicate_case_id", case_id)
            case_ids.add(case_id)
        if isinstance(reference_id, str):
            if reference_id in references:
                raise ContractError("duplicate_reference_id", reference_id)
            references.add(reference_id)
    pinned = pins["parents"][pins["bindings"]["bank"]]["sha256"]
    measured = canonical_digest(bank)
    if measured != pinned:
        raise ContractError("case_bank_pin_mismatch", measured)
    if not validators[BANK_FILE].is_valid(bank):
        raise ContractError("case_bank_schema", _first_error(validators[BANK_FILE], bank))
    template = pins["parents"][pins["bindings"]["template"]]["sha256"]
    if bank["template_sha256"] != template:
        raise ContractError("template_mismatch", "case_bank.template_sha256")
    cases = {}
    for case in bank["cases"]:
        if case["synthetic"] is not True:
            raise ContractError("case_flags", case["case_id"])
        cases[case["case_id"]] = case
    return {"bank_id": bank["bank_id"], "sha256": measured, "cases": cases}


def _first_error(validator, document):
    error = min(validator.iter_errors(document),
                key=lambda item: [str(part) for part in item.path], default=None)
    if error is None:
        return "document rejected"
    return f"{'/'.join(str(part) for part in error.path) or '<root>'}: {error.message}"


def _bound_names(pins, role):
    """The pin rows a role is bound to, or None when any pinned record may stand."""
    bindings = pins["bindings"]
    if role == "grant":
        return set(bindings["grants"].values())
    if role in bindings:
        return {bindings[role]}
    return None


def _pinned_record(reference, pins, role, records, *, code=None, bound=True):
    """Return the pinned content record a reference names, or refuse by role.

    `role="parent"` accepts any pinned parent; every other role also requires the pin row to
    declare that role, and a singleton slot must name the record bound for that role rather
    than another pinned record of the same role. The record is read from the verified map,
    never from the module globals, and it is re-measured against its pin row here so a
    caller-supplied map cannot hand back a record its pin no longer describes. Every
    reference is also attributed: its `producer` has to be the identity `PINS.json` ->
    `bindings.producer_name` fixes, so a resolved record cannot be described by an author
    the pins never bound even when its digest is the genuine one.
    """
    refuse = code or f"{role}_unpinned"
    if not isinstance(reference, dict) or reference.keys() != REFERENCE_FIELDS:
        raise ContractError("record_shape", f"{role}: expected {sorted(REFERENCE_FIELDS)}")
    digest = reference["sha256"]
    matches = [name for name, row in pins["parents"].items()
               if row["sha256"] == digest and (role == "parent" or row["role"] == role)]
    if not matches:
        raise ContractError(refuse, f"{role}: {digest}")
    name = matches[0]
    record = records.get(name)
    if record is None:
        raise ContractError(refuse, f"{role}: {name} is not in the verified map")
    if canonical_digest(record) != pins["parents"][name]["sha256"]:
        raise ContractError("parent_pin_mismatch", name)
    if (record.get("synthetic") is not True or record.get("origin") != "fixture"
            or record.get("promotion") is not False):
        raise ContractError("parent_flags", name)
    if reference["schema"] != record["schema"]:
        raise ContractError(code or f"{role}_schema", f"{name}: {reference['schema']}")
    if reference["producer"] != pins["bindings"]["producer_name"]:
        raise ContractError("producer_attribution",
                            f"{name}: {reference['producer']} is not "
                            f"{pins['bindings']['producer_name']}")
    bound_names = _bound_names(pins, role) if bound else None
    if bound_names is not None and name not in bound_names:
        raise ContractError(f"{role}_substituted", name)
    return record


def _reference(pins, records, name, producer=None):
    """One reference to a pinned parent, attributed to the producer the pins fix."""
    return {"schema": records[name]["schema"], "sha256": pins["parents"][name]["sha256"],
            "producer": pins["bindings"]["producer_name"] if producer is None else producer}


def _product_type_reference(pins, name, producer=None):
    return {"schema": name, "sha256": pins["product_types"][name]["sha256"],
            "producer": pins["bindings"]["producer_name"] if producer is None else producer}


def build_request(pins, modality, *, records=None, request_id="request.reconstruction.fixture"):
    """Assemble the fixture request that the pins make admissible."""
    records = verify_parents(pins, records)
    bindings = pins["bindings"]
    bank = records[bindings["bank"]]
    cases = [case for case in bank["cases"] if case["modality"] == modality]
    request = {
        "schema": REQUEST_SCHEMA,
        "request_id": request_id,
        "mode": "offline_fixture",
        "origin": "fixture",
        "promotion": False,
        "modality": modality,
        "grants": {
            "recording_only": _reference(pins, records, bindings["grants"]["recording_only"]),
            "passive_file": None,
        },
        "template": _reference(pins, records, bindings["template"]),
        "cases": {
            "bank": _reference(pins, records, bindings["bank"]),
            "case_ids": [case["case_id"] for case in cases],
            "reference_ids": [case["reference_id"] for case in cases],
        },
        "witness": _reference(pins, records, bindings["witness"]),
        "render_profile": _reference(pins, records, bindings["render_profile"]),
        "producer": _reference(pins, records, bindings["producer"]),
        "product_type": _product_type_reference(pins, "re.program_model/v1"),
        "parents": [
            {"schema": records[bindings["sources"][modality]]["schema"],
             "sha256": pins["parents"][bindings["sources"][modality]]["sha256"],
             "producer": pins["bindings"]["producer_name"],
             "required": True},
        ],
        "companions": [],
    }
    if modality == "passive_file":
        request["grants"]["passive_file"] = _reference(
            pins, records, bindings["grants"]["passive_file"])
    return request


def _verify_request_lineage(reference, expected, modality):
    """Apply the same admitted template and granted source bindings to both slots."""
    schema = reference["schema"]
    digest = reference["sha256"]
    if schema not in expected:
        raise ContractError("parent_unexpected", schema)
    if digest == expected[schema]:
        return
    if schema == PARENT_SCHEMAS["source"]:
        raise ContractError("source_modality_mismatch",
                            f"{digest} is not the {modality} source {expected[schema]}")
    raise ContractError("template_substituted", f"{digest} is not {expected[schema]}")


def admit_request(request, pins, validators, *, bank=None, records=None):
    """Admit one offline reconstruction request, or refuse it by the first failing binding."""
    if (not isinstance(request, dict) or request.get("mode") != "offline_fixture"
            or request.get("origin") != "fixture" or request.get("promotion") is not False):
        raise ContractError(LIVE_GATE,
                            "live admission gates AUSENTE \u2014 no inventar")
    _refuse_shape(request, REQUEST_FIELDS, "request_shape", "unknown or missing request keys")
    if not validators[REQUEST_FILE].is_valid(request):
        raise ContractError("request_schema", _first_error(validators[REQUEST_FILE], request))
    records = verify_parents(pins, records)

    modality = request["modality"]
    grants = request["grants"]
    offered = grants[modality]
    if offered is None:
        raise ContractError("recording_grant_absent" if modality == "recording_only"
                            else "passive_grant_absent", modality)
    grant = _pinned_record(offered, pins, "grant", records)
    if grant["kind"] != modality:
        raise ContractError("grant_kind", f"{grant['grant_id']} is {grant['kind']}")
    if modality == "passive_file":
        recorded = grants["recording_only"]
        if recorded is not None:
            if recorded["sha256"] == offered["sha256"]:
                raise ContractError("grant_not_separate", recorded["sha256"])
            declared = _pinned_record(recorded, pins, "grant", records, bound=False)
            if declared["kind"] != "recording_only":
                raise ContractError("grant_kind",
                                    f"grants.recording_only names {declared['grant_id']} "
                                    f"of kind {declared['kind']}")
    elif grants["passive_file"] is not None:
        raise ContractError("passive_input_in_recording_only", grants["passive_file"]["sha256"])

    _pinned_record(request["template"], pins, "template", records)
    bank_record = _pinned_record(request["cases"]["bank"], pins, "bank", records)
    reopened = verify_case_bank(bank if bank is not None else bank_record, pins, validators)

    case_ids = list(request["cases"]["case_ids"])
    for case_id in case_ids:
        case = reopened["cases"].get(case_id)
        if case is None:
            raise ContractError("case_absent", case_id)
        if case["modality"] != modality:
            raise ContractError("case_modality", case_id)
    expected = [reopened["cases"][case_id]["reference_id"] for case_id in case_ids]
    if list(request["cases"]["reference_ids"]) != expected:
        raise ContractError("case_reference_binding", f"expected {expected}")

    witness = _pinned_record(request["witness"], pins, "witness", records)
    if witness.get("independent") is not True:
        raise ContractError("witness_not_independent", witness.get("witness_id"))
    render_profile = _pinned_record(request["render_profile"], pins, "render_profile", records)
    producer = _pinned_record(request["producer"], pins, "producer", records)
    if producer.get("authorized") is not True:
        raise ContractError("producer_not_authorized", producer.get("producer_id"))
    type_name = request["product_type"]["schema"]
    if type_name not in pins["product_types"]:
        raise ContractError("product_type_unpinned", type_name)
    if request["product_type"]["sha256"] != pins["product_types"][type_name]["sha256"]:
        raise ContractError("product_type_unpinned", type_name)
    if request["product_type"]["producer"] != pins["bindings"]["producer_name"]:
        raise ContractError("producer_attribution",
                            f"product_type {type_name}: "
                            f"{request['product_type']['producer']} is not "
                            f"{pins['bindings']['producer_name']}")

    bound_source = pins["parents"][pins["bindings"]["sources"][modality]]["sha256"]
    expected_lineage = {
        PARENT_SCHEMAS["source"]: bound_source,
        PARENT_SCHEMAS["template"]: request["template"]["sha256"],
    }
    parent_digests = {}
    declared = set()
    for parent in request["parents"]:
        schema = parent["schema"]
        digest = parent["sha256"]
        if digest is None:
            if parent["required"] is True:
                raise ContractError("required_parent_null", schema)
            if parent["producer"] != PRODUCER_NAME:
                raise ContractError("producer_attribution",
                                    f"{schema}: {parent['producer']} is not {PRODUCER_NAME}")
            if schema not in expected_lineage:
                raise ContractError("parent_unexpected", schema)
        else:
            _pinned_record({key: parent[key] for key in REFERENCE_FIELDS}, pins, "parent", records)
        if schema in declared:
            raise ContractError("parent_schema_duplicate", schema)
        declared.add(schema)
        if digest is not None:
            _verify_request_lineage(parent, expected_lineage, modality)
            parent_digests[schema] = digest
    for case_id in case_ids:
        for required in reopened["cases"][case_id]["parents"]:
            if required["required"] is not True:
                continue
            if parent_digests.get(required["schema"]) != required["sha256"]:
                raise ContractError("case_parent_absent",
                                    f"{case_id} requires {required['schema']} {required['sha256']}")
    for companion in request["companions"]:
        if companion["sha256"] is None:
            raise ContractError("companion_unpinned", companion["schema"])
        _pinned_record({key: companion[key] for key in REFERENCE_FIELDS}, pins, "parent",
                       records, code="companion_unpinned")
        _verify_request_lineage(companion, expected_lineage, modality)

    return {
        "admitted": True,
        "request_id": request["request_id"],
        "request_sha256": raw_digest(encode_canonical(request)),
        "modality": modality,
        "grant": {"grant_id": grant["grant_id"], "kind": grant["kind"],
                  "sha256": offered["sha256"]},
        "template_sha256": request["template"]["sha256"],
        "witness_sha256": request["witness"]["sha256"],
        "render_profile_sha256": request["render_profile"]["sha256"],
        "producer_sha256": request["producer"]["sha256"],
        "product_type": {"name": type_name, "sha256": request["product_type"]["sha256"]},
        "bank_sha256": reopened["sha256"],
        "case_ids": case_ids,
        "reference_ids": list(request["cases"]["reference_ids"]),
        "parent_sha256": parent_digests,
        "render_profile_id": render_profile.get("profile_id"),
        "producer_id": producer.get("producer_id"),
        "witness_id": witness.get("witness_id"),
    }


def build_entries(pins, modality, *, payloads=None):
    """One synthetic product per pinned assignment, all of the same admitted source."""
    payloads = PRODUCT_PAYLOADS if payloads is None else payloads
    source = pins["parents"][pins["bindings"]["sources"][modality]]["sha256"]
    template = pins["parents"][pins["bindings"]["template"]]["sha256"]
    producer = pins["bindings"]["producer_name"]
    parents = [
        {"schema": PARENT_SCHEMAS["template"], "sha256": template, "producer": producer},
        {"schema": PARENT_SCHEMAS["source"], "sha256": source, "producer": producer},
    ]
    return [
        {
            "product_id": product_id,
            "product_type": row["product_type"],
            "entry_sha256": raw_digest(payloads[product_id]),
            "source_sha256": source,
            "parents": [dict(parent) for parent in parents],
        }
        for product_id, row in pins["products"].items()
    ]


def build_manifest(request_bytes, entries, *, state, missing=None,
                   manifest_id="manifest.reconstruction.fixture"):
    """Build the typed manifest for one state; the product root covers the entries."""
    if state == "partial" and not missing:
        raise ContractError("manifest_state", "a partial manifest needs its typed AUSENTE rows")
    if state == "complete" and missing:
        raise ContractError("manifest_state", "a complete manifest carries no missing row")
    return {
        "schema": PRODUCTS_SCHEMA,
        "manifest_id": manifest_id,
        "request_sha256": raw_digest(request_bytes),
        "state": state,
        "origin": "fixture",
        "promotion": False,
        "entries": list(entries),
        "missing": list(missing or ()),
        "product_root_sha256": canonical_digest({"entries": list(entries)}),
    }


def _admitted_request(request_bytes, pins, validators, records):
    """The request a manifest binds: canonical bytes of a request this contract admits."""
    try:
        request = decode_json(request_bytes)
    except ContractError as error:
        raise ContractError("manifest_request_binding",
                            "request bytes are not a JSON document") from error
    if encode_canonical(request) != request_bytes:
        raise ContractError("request_not_canonical",
                            f"request bytes are {raw_digest(request_bytes)}")
    return admit_request(request, pins, validators, records=records)


def _verify_product_lineage(entry, pins, records, bound_source, expected_parents):
    product_id = entry["product_id"]
    by_schema = {}
    for parent in entry["parents"]:
        record = _pinned_record(parent, pins, "parent", records)
        by_schema.setdefault(record["schema"], []).append(parent)

    lineage = by_schema.pop(PARENT_SCHEMAS["source"], [])
    if not lineage:
        raise ContractError("source_parent_absent", product_id)
    if len(lineage) > 1:
        raise ContractError("source_lineage_contradiction",
                            f"{product_id}: {len(lineage)} source parents")
    if lineage[0]["sha256"] != bound_source:
        raise ContractError("source_modality_mismatch",
                            f"{product_id}: lineage {lineage[0]['sha256']} is not {bound_source}")

    for schema, parents in by_schema.items():
        if len(parents) > 1:
            raise ContractError("parent_schema_duplicate", f"{product_id}/{schema}")
        if schema not in expected_parents:
            raise ContractError("parent_unexpected", f"{product_id}/{schema}")
        if parents[0]["sha256"] != expected_parents[schema]:
            raise ContractError("parent_substituted", f"{product_id}/{schema}: {parents[0]['sha256']}")
    missing = expected_parents.keys() - by_schema.keys()
    if missing:
        raise ContractError("parent_absent", f"{product_id}: {sorted(missing)}")


def verify_products(document, pins, validators, request_bytes, *, records=None, payloads=None):
    """Admit a typed product manifest or refuse it by the first failing binding."""
    records = verify_parents(pins, records)
    if not isinstance(document, dict):
        raise ContractError("manifest_shape", "expected a manifest object")
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ContractError("manifest_shape", "entries")

    assigned = verify_product_assignment(pins, payloads)
    pinned_digests = {row["sha256"] for row in pins["parents"].values()}
    source_digests = {record["content_sha256"] for record in records.values()
                      if record["schema"] == PARENT_SCHEMAS["source"]}
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ContractError("manifest_shape", "entry")
        product_id = entry.get("product_id")
        if not isinstance(product_id, str) or not product_id:
            raise ContractError("manifest_shape", "product_id")
        if product_id in seen:
            raise ContractError("duplicate_product_id", product_id)
        seen.add(product_id)
        offered = entry.get("entry_sha256")
        source = entry.get("source_sha256")
        if offered is None or offered == source:
            raise ContractError("source_digest_only", product_id)
        if not isinstance(offered, str):
            raise ContractError("manifest_shape", "entry_sha256")
        if not isinstance(source, str):
            raise ContractError("manifest_shape", "source_sha256")
        if offered in pinned_digests or offered in source_digests:
            raise ContractError("source_digest_only", product_id)

    if not validators[PRODUCTS_FILE].is_valid(document):
        raise ContractError("manifest_schema", _first_error(validators[PRODUCTS_FILE], document))

    if not isinstance(request_bytes, (bytes, bytearray)):
        raise ContractError("manifest_request_binding",
                            f"request bytes are {type(request_bytes).__name__}")
    measured = raw_digest(bytes(request_bytes))
    if document["request_sha256"] != measured:
        raise ContractError("manifest_request_binding", f"request is {measured}")
    admission = _admitted_request(bytes(request_bytes), pins, validators, records)

    if document["state"] == "partial" and not document["missing"]:
        raise ContractError("manifest_state", "partial without a row")
    if document["state"] == "complete" and document["missing"]:
        raise ContractError("manifest_state", "complete with a missing row")
    absent = set()
    for row in document["missing"]:
        product_id = row["product_id"]
        if product_id in absent:
            raise ContractError("duplicate_product_id", product_id)
        absent.add(product_id)
        if product_id in seen:
            raise ContractError("missing_present_product", product_id)
        if product_id not in assigned:
            raise ContractError("product_id_unassigned", product_id)

    expected_parents = dict(admission["parent_sha256"])
    bound_source = expected_parents.pop(PARENT_SCHEMAS["source"], None)
    if bound_source is None:
        raise ContractError("source_parent_absent", "the admitted request binds no source")
    expected_parents[PARENT_SCHEMAS["template"]] = admission["template_sha256"]
    for entry in entries:
        product_id = entry["product_id"]
        if product_id not in assigned:
            raise ContractError("product_id_unassigned", product_id)
        source = entry["source_sha256"]
        if source not in pinned_digests:
            raise ContractError("source_unpinned", f"{product_id}/{source}")
        if source != bound_source:
            raise ContractError("source_modality_mismatch",
                                f"{product_id}: {source} is not {bound_source}")
        _verify_product_lineage(entry, pins, records, bound_source, expected_parents)
        if entry["product_type"] not in pins["product_types"]:
            raise ContractError("product_type_unpinned", entry["product_type"])
        if entry["product_type"] != assigned[product_id]["product_type"]:
            raise ContractError("product_type_mismatch",
                                f"{product_id} is {assigned[product_id]['product_type']}, "
                                f"carries {entry['product_type']}")
        expected = assigned[product_id]["payload_sha256"]
        if entry["entry_sha256"] != expected:
            raise ContractError("product_digest_mismatch",
                                f"{product_id}: {entry['entry_sha256']} is not {expected}")

    covered = seen | absent
    if covered != set(assigned):
        raise ContractError("product_coverage",
                            f"unaccounted={sorted(set(assigned) - covered)} "
                            f"unassigned={sorted(covered - set(assigned))}")
    root = canonical_digest({"entries": entries})
    if document["product_root_sha256"] != root:
        raise ContractError("manifest_root", root)
    return {
        "state": document["state"],
        "product_ids": [entry["product_id"] for entry in entries],
        "product_types": [entry["product_type"] for entry in entries],
        "missing": [row["product_id"] for row in document["missing"]],
        "product_root_sha256": root,
    }


def round_trip(document, *, validator=None):
    """Re-encode a typed manifest and require the same document and the same bytes back."""
    if validator is not None and not validator.is_valid(document):
        raise ContractError("manifest_schema", _first_error(validator, document))
    data = encode_canonical(document)
    reopened = decode_json(data)
    if reopened != document:
        raise ContractError("round_trip", "decode differs")
    if encode_canonical(reopened) != data:
        raise ContractError("round_trip", "bytes differ")
    if canonical_digest(document) != raw_digest(data):
        raise ContractError("round_trip", "canonical digest differs from the bytes")
    return data


def _receipt_target(root, relative, protocol):
    """The receipt file a relative coordinate names, as one regular path under the root.

    Every part is walked as written, so a symlinked leaf or a symlinked directory is refused
    before anything is read, and the resolved target is required to stay inside the resolved
    receiving tree.
    """
    if not isinstance(relative, str):
        raise ContractError("assembly_receipt_coordinate", protocol)
    stripped = relative.strip()
    parts = PurePosixPath(stripped).parts
    if (not stripped or stripped.startswith("/") or not parts
            or any(part in ("", ".", "..") for part in parts)):
        raise ContractError("assembly_receipt_coordinate", f"{protocol}: {relative!r}")
    resolved_root = Path(root).resolve()
    walking = resolved_root
    for part in parts:
        walking = walking / part
        if walking.is_symlink():
            raise ContractError("assembly_receipt_coordinate",
                                f"{protocol}: {relative} crosses a symlink")
    try:
        target = (resolved_root / stripped).resolve()
    except (OSError, RuntimeError) as error:
        raise ContractError("assembly_receipt_coordinate", protocol) from error
    if target == resolved_root:
        raise ContractError("assembly_receipt_coordinate", f"{protocol}: {relative} is the root")
    if resolved_root not in target.parents:
        raise ContractError("assembly_receipt_coordinate",
                            f"{protocol}: {relative} escapes the receiving tree")
    return target


def reopen_assembly_receipts(root, coordinates):
    """Reopen the three protocol receipts at the receiving tree and repin their bytes."""
    if (not isinstance(coordinates, dict) or set(coordinates) != set(ASSEMBLY_PROTOCOLS)
            or len(coordinates) != len(ASSEMBLY_PROTOCOLS)):
        raise ContractError("assembly_receipt_coordinate_absent",
                            f"declared {sorted(coordinates) if isinstance(coordinates, dict) else coordinates}; "
                            f"the receiving tree must name {list(ASSEMBLY_PROTOCOLS)}")
    records = {}
    for protocol in ASSEMBLY_PROTOCOLS:
        relative = coordinates[protocol]
        path = _receipt_target(root, relative, protocol)
        if not path.is_file():
            raise ContractError("assembly_receipt_absent",
                                f"{protocol} at {relative} \u2014 AUSENTE, no inventar")
        data = path.read_bytes()
        document = decode_json(data)
        _refuse_shape(document, RECEIPT_FIELDS, "assembly_receipt_shape", protocol)
        if document["protocol"] != protocol:
            raise ContractError("assembly_receipt_shape", f"{protocol}: {document['protocol']}")
        if document["schema"] != RECEIPT_SCHEMA:
            raise ContractError("assembly_receipt_shape",
                                f"{protocol}: {document['schema']} is not {RECEIPT_SCHEMA}")
        if not isinstance(document["accepted"], bool):
            raise ContractError("assembly_receipt_shape", protocol)
        if not isinstance(document["origin"], str) or not isinstance(document["promotion"], bool):
            raise ContractError("assembly_receipt_shape", protocol)
        records[protocol] = {
            "coordinate": relative,
            "schema": document["schema"],
            "accepted": document["accepted"],
            "origin": document["origin"],
            "promotion": document["promotion"],
            "raw_sha256": raw_digest(data),
            "canonical_sha256": canonical_digest(document),
        }
    return records


def assembly_credit(root, pins, *, coordinates=None, repins=None):
    """Decide the L10_CONTRACT assembly credit from receipts reopened at this tree.

    The decision is `credit: false` on every path this module can take. A receipt that is
    not a fixture receipt names a live gate that is AUSENTE, so it is `LIVE_EXECUTION_PARKED`
    rather than accepted; a receipt that is a fixture receipt reopens, is repinned against
    the complete digest map the caller supplies, and earns nothing because it is a fixture.
    """
    declared_protocols = pins["assembly"].get("protocols", [])
    if list(declared_protocols) != list(ASSEMBLY_PROTOCOLS):
        raise ContractError("assembly_protocol_inventory", sorted(declared_protocols))
    declared = pins["assembly"]["receipts"] if coordinates is None else coordinates
    if not declared:
        raise ContractError("assembly_receipt_coordinate_absent",
                            "receiving-tree receipts AUSENTE \u2014 no inventar")
    records = reopen_assembly_receipts(root, declared)
    for protocol, record in records.items():
        if record["origin"] != "fixture" or record["promotion"] is not False:
            raise ContractError(LIVE_GATE,
                                f"{protocol}: origin={record['origin']} "
                                f"promotion={record['promotion']} \u2014 live receipt gates AUSENTE")
    for protocol, record in records.items():
        if record["accepted"] is not True:
            raise ContractError("assembly_receipt_not_accepted", protocol)
    if not isinstance(repins, dict) or not repins:
        raise ContractError("assembly_repin_absent",
                            "the reopened bytes must be repinned, one entry per protocol")
    if set(repins) != set(ASSEMBLY_PROTOCOLS):
        raise ContractError("assembly_repin_mismatch", sorted(repins))
    measured = {protocol: record["raw_sha256"] for protocol, record in records.items()}
    for protocol, expected in repins.items():
        if expected != measured[protocol]:
            raise ContractError("assembly_repin_mismatch",
                                f"{protocol}: pinned {expected} != bytes {measured[protocol]}")
    return {
        "credit": False,
        "reason": "fixture_origin_no_credit",
        "fixture_receipts": sorted(records),
        "receipts": records,
        "repins": measured,
    }


def write_receipts(root, *, accepted=True, origin="fixture", promotion=False):
    """Write the three synthetic protocol receipts a receiving tree would hold."""
    coordinates = {}
    for protocol in ASSEMBLY_PROTOCOLS:
        relative = f"receipts/{protocol.lower()}.json"
        path = Path(root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encode_canonical({
            "schema": RECEIPT_SCHEMA,
            "protocol": protocol,
            "accepted": accepted,
            "origin": origin,
            "promotion": promotion,
        }))
        coordinates[protocol] = relative
    return coordinates


class ReconstructionContractTest(unittest.TestCase):
    """One positive oracle per accepted shape and one contrast per refusal."""

    @classmethod
    def setUpClass(cls):
        cls.pins, cls.documents, cls.validators = verify_pins()
        cls.records = verify_parents(cls.pins)

    # ---- helpers ------------------------------------------------------------------

    def request(self, modality="recording_only"):
        return build_request(self.pins, modality, records=self.records)

    def admitted(self, request=None, modality="recording_only"):
        request = self.request(modality) if request is None else request
        return admit_request(request, self.pins, self.validators, records=self.records), request

    def repins(self, directory, coordinates):
        return {protocol: raw_digest((Path(directory) / relative).read_bytes())
                for protocol, relative in coordinates.items()}

    def assertRefused(self, code, call, *args, **kwargs):
        with self.assertRaises(ContractError) as raised:
            call(*args, **kwargs)
        self.assertEqual(raised.exception.code, code, str(raised.exception))
        return raised.exception

    def assertReceiptFieldTypeRefused(self, field, value):
        """One receipt field carries a foreign JSON type and every protocol refuses it.

        Each protocol is changed in its own copy, so the changed receipt is the only byte
        that differs from the genuine fixture the same helper reopens first.
        """
        for protocol in ASSEMBLY_PROTOCOLS:
            with tempfile.TemporaryDirectory() as directory:
                coordinates = write_receipts(directory)
                genuine = reopen_assembly_receipts(directory, coordinates)
                self.assertEqual(sorted(genuine), sorted(ASSEMBLY_PROTOCOLS))
                path = Path(directory) / coordinates[protocol]
                before = decode_json(path.read_bytes())
                self.assertEqual(set(before), RECEIPT_FIELDS)
                self.assertEqual(genuine[protocol]["raw_sha256"], raw_digest(path.read_bytes()))
                self.assertEqual(genuine[protocol]["canonical_sha256"],
                                 canonical_digest(before))
                changed = dict(before)
                changed[field] = value
                path.write_bytes(encode_canonical(changed))
                after = decode_json(path.read_bytes())
                self.assertEqual(set(after), RECEIPT_FIELDS)
                self.assertIs(type(after[field]), type(value))
                for name in RECEIPT_FIELDS - {field}:
                    self.assertEqual(after[name], before[name])
                for name in ASSEMBLY_PROTOCOLS:
                    if name == protocol:
                        continue
                    intact = Path(directory) / coordinates[name]
                    self.assertEqual(raw_digest(intact.read_bytes()),
                                     genuine[name]["raw_sha256"])
                refused = self.assertRefused("assembly_receipt_shape",
                                             reopen_assembly_receipts, directory, coordinates)
                self.assertIn(protocol, str(refused))
                self.assertRefused("assembly_receipt_shape", assembly_credit, directory,
                                   self.pins, coordinates=coordinates,
                                   repins={name: record["raw_sha256"]
                                           for name, record in genuine.items()})

    # ---- positive oracles ---------------------------------------------------------

    def test_pins_reopen_the_three_schemas(self):
        self.assertEqual(sorted(self.pins["files"]), sorted(SCHEMA_FILES))
        self.assertEqual(self.documents[REQUEST_FILE]["title"], REQUEST_SCHEMA)
        self.assertEqual(self.documents[BANK_FILE]["title"], BANK_SCHEMA)
        self.assertEqual(self.documents[PRODUCTS_FILE]["title"], PRODUCTS_SCHEMA)
        for name in SCHEMA_FILES:
            digest = canonical_digest(self.documents[name])
            self.assertEqual(digest, self.pins["files"][name])
            self.assertEqual(digest, raw_digest(encode_canonical(self.documents[name])))
            self.assertIn(name, self.validators)

    def test_embedded_parents_match_independent_pins(self):
        self.assertEqual(len(self.records), len(self.pins["parents"]))
        self.assertEqual(len(self.records), 11)
        for name, record in self.records.items():
            self.assertEqual(canonical_digest(record), self.pins["parents"][name]["sha256"])
            self.assertIs(record["synthetic"], True)
            self.assertEqual(record["origin"], "fixture")
            self.assertIs(record["promotion"], False)
        bank = self.records[self.pins["bindings"]["bank"]]
        self.assertEqual(canonical_digest(bank), self.pins["parents"]["bank.reconstruction.fixture"]["sha256"])
        watched = [case["case_id"] for case in bank["cases"]]
        self.assertEqual(len(watched), len(set(watched)))
        for name, descriptor in PRODUCT_TYPES.items():
            self.assertEqual(canonical_digest(descriptor), self.pins["product_types"][name]["sha256"])
            self.assertEqual(descriptor["schema_body"], "AUSENTE")
        grants = self.pins["bindings"]["grants"]
        self.assertEqual(grants["recording_only"], "grant.reconstruction.recording")
        self.assertEqual(grants["passive_file"], "grant.reconstruction.passive")
        self.assertNotIn("grant.reconstruction.passive_secondary", set(grants.values()))
        self.assertEqual(self.records["grant.reconstruction.passive_secondary"]["kind"],
                         "passive_file")

    def test_recording_only_request_admitted(self):
        admission, request = self.admitted()
        self.assertIs(admission["admitted"], True)
        self.assertEqual(admission["modality"], "recording_only")
        self.assertEqual(admission["grant"]["kind"], "recording_only")
        self.assertIsNone(request["grants"]["passive_file"])
        self.assertEqual(admission["template_sha256"], request["template"]["sha256"])
        self.assertEqual(admission["witness_sha256"], request["witness"]["sha256"])
        self.assertEqual(admission["render_profile_sha256"], self.pins["parents"][self.pins["bindings"]["render_profile"]]["sha256"])
        self.assertEqual(admission["producer_sha256"], self.pins["parents"][self.pins["bindings"]["producer"]]["sha256"])
        self.assertEqual(admission["product_type"]["name"], "re.program_model/v1")
        self.assertEqual(admission["case_ids"], request["cases"]["case_ids"])
        self.assertEqual(admission["reference_ids"], request["cases"]["reference_ids"])
        self.assertEqual(admission["bank_sha256"], self.pins["parents"][self.pins["bindings"]["bank"]]["sha256"])
        self.assertEqual(admission["parent_sha256"],
                         {"rea.reconstruction.source/v1": SOURCE_JOURNAL_PIN})
        self.assertEqual(admission["request_sha256"], raw_digest(encode_canonical(request)))

    def test_passive_file_request_admitted_with_separate_grant(self):
        admission, request = self.admitted(modality="passive_file")
        recording = self.pins["parents"][self.pins["bindings"]["grants"]["recording_only"]]["sha256"]
        passive = self.pins["parents"][self.pins["bindings"]["grants"]["passive_file"]]["sha256"]
        self.assertNotEqual(recording, passive)
        self.assertEqual(admission["grant"]["kind"], "passive_file")
        self.assertEqual(admission["grant"]["sha256"], passive)
        self.assertEqual(request["grants"]["recording_only"]["sha256"], recording)
        self.assertEqual(self.records["grant.reconstruction.recording"]["kind"], "recording_only")
        self.assertEqual(admission["case_ids"], ["case.reconstruction.passive.gamma"])
        self.assertEqual(admission["parent_sha256"],
                         {"rea.reconstruction.source/v1": SOURCE_PASSIVE_PIN})

    def test_admission_reads_the_verified_records(self):
        request = self.request()
        threaded = admit_request(request, self.pins, self.validators, records=self.records)
        default = admit_request(request, self.pins, self.validators)
        self.assertEqual(threaded, default)
        self.assertEqual(threaded["witness_id"], "witness.reconstruction.custodian")
        self.assertEqual(threaded["producer_id"], "producer.reconstruction.fixture")
        self.assertEqual(threaded["render_profile_id"], "render.reconstruction.probe")
        partial = {name: record for name, record in self.records.items()
                   if name != self.pins["bindings"]["witness"]}
        self.assertRefused("parent_inventory", admit_request, request, self.pins,
                           self.validators, records=partial)

    def test_partial_manifest_round_trips_typed(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        missing = [{"product_id": "product.reconstruction.bundle",
                    "status": ABSENT_STATUS,
                    "reason": "the bundle stage is not produced by this fixture"}]
        manifest = build_manifest(encode_canonical(request), entries[:2], state="partial",
                                  missing=missing)
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        data = round_trip(manifest, validator=self.validators[PRODUCTS_FILE])
        reopened = verify_products(decode_json(data), self.pins, self.validators,
                                   encode_canonical(request), records=self.records)
        self.assertEqual(reopened["state"], "partial")
        self.assertEqual(reopened["missing"], ["product.reconstruction.bundle"])
        self.assertEqual(reopened["product_ids"],
                         ["product.reconstruction.model", "product.reconstruction.spec"])
        self.assertNotIn("product.reconstruction.bundle", reopened["product_ids"])

    def test_complete_manifest_round_trips_typed(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        self.assertEqual(manifest["missing"], [])
        data = round_trip(manifest, validator=self.validators[PRODUCTS_FILE])
        first = verify_products(decode_json(data), self.pins, self.validators,
                                encode_canonical(request))
        second = verify_products(decode_json(data), self.pins, self.validators,
                                 encode_canonical(request))
        self.assertEqual(first, second)
        self.assertEqual(first["product_types"],
                         ["re.program_model/v1", "re.program_spec/v1", "re.bundle/v1"])
        self.assertEqual(first["product_root_sha256"], canonical_digest({"entries": entries}))
        self.assertEqual(round_trip(decode_json(data)), data)

    def test_product_assignment_pinned(self):
        assigned = self.pins["products"]
        self.assertEqual(sorted(assigned), sorted(PRODUCT_PAYLOADS))
        self.assertEqual(set(assigned),
                         {"product.reconstruction.model", "product.reconstruction.spec",
                          "product.reconstruction.bundle"})
        measured = verify_product_assignment(self.pins)
        self.assertEqual(sorted(measured), sorted(assigned))
        for product_id, row in assigned.items():
            self.assertEqual(set(row), PRODUCT_ROW_FIELDS)
            self.assertIs(row["synthetic"], True)
            self.assertEqual(row["origin"], "fixture")
            self.assertIs(row["promotion"], False)
            self.assertIn(row["product_type"], self.pins["product_types"])
            self.assertEqual(raw_digest(PRODUCT_PAYLOADS[product_id]), row["payload_sha256"])
            self.assertEqual(measured[product_id]["payload_sha256"], row["payload_sha256"])
            self.assertEqual(measured[product_id]["product_type"], row["product_type"])
        self.assertEqual([entry["product_type"]
                          for entry in build_entries(self.pins, "recording_only")],
                         ["re.program_model/v1", "re.program_spec/v1", "re.bundle/v1"])
        self.assertEqual(self.pins["bindings"]["producer_name"], "rea.fixture")
        request = self.request()
        self.assertEqual(request["template"]["producer"], self.pins["bindings"]["producer_name"])
        self.assertEqual(request["producer"]["producer"], self.pins["bindings"]["producer_name"])
        self.assertEqual(request["product_type"]["producer"],
                         self.pins["bindings"]["producer_name"])

    def test_manifest_covers_every_assigned_product(self):
        assigned = set(self.pins["products"])
        for modality in ("recording_only", "passive_file"):
            _, request = self.admitted(modality=modality)
            request_bytes = encode_canonical(request)
            entries = build_entries(self.pins, modality)
            self.assertEqual({entry["product_id"] for entry in entries}, assigned)
            complete = build_manifest(request_bytes, entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(complete))
            accepted = verify_products(complete, self.pins, self.validators, request_bytes)
            self.assertEqual(set(accepted["product_ids"]), assigned)
            self.assertEqual(accepted["missing"], [])
            self.assertEqual(accepted["state"], "complete")
            rows = [{"product_id": product_id, "status": ABSENT_STATUS,
                     "reason": "not produced by this fixture stage"}
                    for product_id in ("product.reconstruction.bundle",
                                       "product.reconstruction.spec")]
            partial = build_manifest(request_bytes, entries[:1], state="partial", missing=rows)
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(partial))
            accepted = verify_products(partial, self.pins, self.validators, request_bytes)
            self.assertEqual(accepted["missing"],
                             ["product.reconstruction.bundle", "product.reconstruction.spec"])
            self.assertEqual(accepted["product_ids"], ["product.reconstruction.model"])
            self.assertEqual(set(accepted["product_ids"]) | set(accepted["missing"]), assigned)
            reordered = [entries[2], entries[0], entries[1]]
            shuffled = build_manifest(request_bytes, reordered, state="complete")
            accepted = verify_products(shuffled, self.pins, self.validators, request_bytes)
            self.assertEqual(accepted["product_ids"],
                             ["product.reconstruction.bundle", "product.reconstruction.model",
                              "product.reconstruction.spec"])
            self.assertEqual(accepted["product_root_sha256"],
                             canonical_digest({"entries": reordered}))

    def test_assembly_reopens_and_repins_receipts(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            records = reopen_assembly_receipts(directory, coordinates)
            for protocol, record in records.items():
                data = (Path(directory) / coordinates[protocol]).read_bytes()
                self.assertEqual(record["schema"], RECEIPT_SCHEMA)
                self.assertEqual(record["raw_sha256"], raw_digest(data))
                self.assertEqual(record["canonical_sha256"], canonical_digest(decode_json(data)))
                self.assertEqual(record["origin"], "fixture")
                self.assertIs(record["promotion"], False)
                self.assertIs(record["accepted"], True)
            repins = self.repins(directory, coordinates)
            decision = assembly_credit(directory, self.pins, coordinates=coordinates,
                                       repins=repins)
            self.assertIs(decision["credit"], False)
            self.assertEqual(decision["reason"], "fixture_origin_no_credit")
            self.assertEqual(decision["fixture_receipts"], list(ASSEMBLY_PROTOCOLS))
            self.assertEqual(decision["repins"], repins)
            self.assertEqual(set(decision["repins"]), set(ASSEMBLY_PROTOCOLS))

    def test_assembly_fixture_field_types_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            records = reopen_assembly_receipts(directory, coordinates)
            self.assertEqual(sorted(records), sorted(ASSEMBLY_PROTOCOLS))
            for protocol, record in records.items():
                path = Path(directory) / coordinates[protocol]
                data = path.read_bytes()
                document = decode_json(data)
                self.assertEqual(set(document), RECEIPT_FIELDS)
                self.assertIs(type(document["schema"]), str)
                self.assertEqual(document["schema"], RECEIPT_SCHEMA)
                self.assertIs(type(document["protocol"]), str)
                self.assertEqual(document["protocol"], protocol)
                self.assertIs(document["accepted"], True)
                self.assertIs(type(document["origin"]), str)
                self.assertEqual(document["origin"], "fixture")
                self.assertIs(document["promotion"], False)
                self.assertEqual(record["raw_sha256"], raw_digest(data))
                self.assertEqual(record["canonical_sha256"], canonical_digest(document))
                self.assertEqual(record["raw_sha256"], record["canonical_sha256"])
                self.assertEqual(encode_canonical(document), data)
            repins = self.repins(directory, coordinates)
            self.assertEqual(repins,
                             {name: record["raw_sha256"] for name, record in records.items()})
            decision = assembly_credit(directory, self.pins, coordinates=coordinates,
                                       repins=repins)
            self.assertIs(decision["credit"], False)
            self.assertEqual(decision["reason"], "fixture_origin_no_credit")
            self.assertEqual(decision["fixture_receipts"], list(ASSEMBLY_PROTOCOLS))
            self.assertEqual(decision["receipts"], records)

            respaced = Path(directory) / "respaced"
            self.assertEqual(write_receipts(respaced), coordinates)
            for relative in coordinates.values():
                path = respaced / relative
                document = decode_json(path.read_bytes())
                path.write_bytes(json.dumps(document, ensure_ascii=False, indent=2)
                                 .encode("utf-8") + b"\n")
            reopened = reopen_assembly_receipts(respaced, coordinates)
            measured = self.repins(respaced, coordinates)
            for protocol, record in reopened.items():
                path = respaced / coordinates[protocol]
                self.assertEqual(record["raw_sha256"], raw_digest(path.read_bytes()))
                self.assertEqual(record["raw_sha256"], measured[protocol])
                self.assertEqual(record["canonical_sha256"],
                                 canonical_digest(decode_json(path.read_bytes())))
                self.assertNotEqual(record["raw_sha256"], record["canonical_sha256"])
                self.assertEqual(record["canonical_sha256"],
                                 records[protocol]["canonical_sha256"])
            decision = assembly_credit(respaced, self.pins, coordinates=coordinates,
                                       repins=measured)
            self.assertIs(decision["credit"], False)
            self.assertEqual(decision["reason"], "fixture_origin_no_credit")
            self.assertEqual(decision["repins"], measured)

    # ---- negative contrasts -------------------------------------------------------

    def test_live_request_parked(self):
        request = self.request()
        request["mode"] = "live_capture"
        self.assertRefused(LIVE_GATE, admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        request["origin"] = "live"
        self.assertRefused(LIVE_GATE, admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        request["promotion"] = True
        self.assertRefused(LIVE_GATE, admit_request, request, self.pins,
                           self.validators)

    def test_unpinned_companion_refused(self):
        request = self.request()
        request["companions"] = [{"schema": PARENT_SCHEMAS["source"], "sha256": None,
                                  "producer": "rea.fixture", "required": False}]
        self.assertRefused("companion_unpinned", admit_request, request, self.pins,
                           self.validators)
        request["companions"] = [{"schema": PARENT_SCHEMAS["source"],
                                  "sha256": "9" * 64, "producer": "rea.fixture",
                                  "required": False}]
        self.assertRefused("companion_unpinned", admit_request, request, self.pins,
                           self.validators)

    def test_cross_modality_source_companion_refused(self):
        for modality, foreign in (("recording_only", SOURCE_PASSIVE_PIN),
                                  ("passive_file", SOURCE_JOURNAL_PIN)):
            with self.subTest(modality=modality):
                _, request = self.admitted(modality=modality)
                if modality == "recording_only":
                    self.assertIsNone(request["grants"]["passive_file"])
                request["companions"].append(
                    dict(request["parents"][0], sha256=foreign, required=False))
                self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
                self.assertRefused("source_modality_mismatch", admit_request, request,
                                   self.pins, self.validators)

    def test_foreign_request_template_reference_refused(self):
        reference = _reference(self.pins, self.records, "template.reconstruction.passive_probe")
        for slot in ("parents", "companions"):
            with self.subTest(slot=slot):
                _, request = self.admitted()
                self.assertNotEqual(reference["sha256"], request["template"]["sha256"])
                request[slot].append(dict(reference, required=False))
                self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
                self.assertRefused("template_substituted", admit_request, request,
                                   self.pins, self.validators)

    def test_unrelated_pinned_request_reference_refused(self):
        reference = _reference(self.pins, self.records, "grant.reconstruction.passive")
        for slot in ("parents", "companions"):
            with self.subTest(slot=slot):
                _, request = self.admitted()
                request[slot].append(dict(reference, required=False))
                self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
                self.assertRefused("parent_unexpected", admit_request, request,
                                   self.pins, self.validators)

    def test_duplicate_case_id_refused(self):
        bank = decode_json(encode_canonical(self.records[self.pins["bindings"]["bank"]]))
        bank["cases"][1]["case_id"] = bank["cases"][0]["case_id"]
        self.assertRefused("duplicate_case_id", verify_case_bank, bank, self.pins,
                           self.validators)

    def test_duplicate_reference_id_refused(self):
        bank = decode_json(encode_canonical(self.records[self.pins["bindings"]["bank"]]))
        bank["cases"][2]["reference_id"] = bank["cases"][0]["reference_id"]
        self.assertRefused("duplicate_reference_id", verify_case_bank, bank, self.pins,
                           self.validators)

    def test_duplicate_product_id_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        entries[1]["product_id"] = entries[0]["product_id"]
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("duplicate_product_id", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))

    def test_duplicate_missing_product_id_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        row = {"product_id": "product.reconstruction.bundle", "status": ABSENT_STATUS,
               "reason": "not produced by this fixture"}
        manifest = build_manifest(encode_canonical(request), entries[:2], state="partial",
                                  missing=[row, dict(row)])
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        self.assertRefused("duplicate_product_id", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))

    def test_required_null_parent_refused(self):
        request = self.request()
        request["parents"][0]["sha256"] = None
        self.assertRefused("required_parent_null", admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        request["parents"][0]["required"] = False
        request["parents"][0]["sha256"] = None
        self.assertRefused("case_parent_absent", admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        request["parents"].append({"schema": PARENT_SCHEMAS["template"], "sha256": None,
                                   "producer": "rea.fixture", "required": False})
        admission, _ = self.admitted(request)
        self.assertEqual(admission["parent_sha256"],
                         {"rea.reconstruction.source/v1": SOURCE_JOURNAL_PIN})

    def test_missing_case_parent_refused(self):
        template = self.pins["parents"][self.pins["bindings"]["template"]]["sha256"]
        request = self.request()
        request["parents"] = [{"schema": PARENT_SCHEMAS["template"], "sha256": template,
                               "producer": "rea.fixture", "required": True}]
        self.assertRefused("case_parent_absent", admit_request, request, self.pins,
                           self.validators)
        request = self.request(modality="passive_file")
        request["parents"] = [{"schema": PARENT_SCHEMAS["template"], "sha256": template,
                               "producer": "rea.fixture", "required": True}]
        self.assertRefused("case_parent_absent", admit_request, request, self.pins,
                           self.validators)

    def test_duplicate_parent_schema_refused(self):
        request = self.request()
        request["parents"] = [request["parents"][0], dict(request["parents"][0])]
        self.assertRefused("parent_schema_duplicate", admit_request, request, self.pins,
                           self.validators)
        template = self.pins["parents"][self.pins["bindings"]["template"]]["sha256"]
        request = self.request()
        request["parents"].append({"schema": PARENT_SCHEMAS["template"], "sha256": template,
                                   "producer": "rea.fixture", "required": False})
        admission, _ = self.admitted(request)
        self.assertEqual(sorted(admission["parent_sha256"]),
                         ["rea.reconstruction.source/v1", "rea.reconstruction.template/v1"])

    def test_cross_modality_source_parent_refused(self):
        request = self.request()
        request["parents"][0]["sha256"] = SOURCE_PASSIVE_PIN
        self.assertRefused("source_modality_mismatch", admit_request, request, self.pins,
                           self.validators)
        request = self.request("passive_file")
        request["parents"][0]["sha256"] = SOURCE_JOURNAL_PIN
        self.assertRefused("source_modality_mismatch", admit_request, request, self.pins,
                           self.validators)

    def test_missing_recording_grant_refused(self):
        request = self.request()
        request["grants"]["recording_only"] = None
        self.assertRefused("recording_grant_absent", admit_request, request, self.pins,
                           self.validators)

    def test_passive_file_without_its_own_grant_refused(self):
        request = self.request("passive_file")
        request["grants"]["passive_file"] = None
        self.assertRefused("passive_grant_absent", admit_request, request, self.pins,
                           self.validators)
        request = self.request("passive_file")
        request["grants"]["passive_file"] = request["grants"]["recording_only"]
        self.assertRefused("grant_kind", admit_request, request, self.pins, self.validators)
        request = self.request("passive_file")
        request["grants"]["recording_only"] = request["grants"]["passive_file"]
        self.assertRefused("grant_not_separate", admit_request, request, self.pins,
                           self.validators)

    def test_passive_recording_slot_refused(self):
        request = self.request("passive_file")
        request["grants"]["recording_only"]["sha256"] = "9" * 64
        self.assertRefused("grant_unpinned", admit_request, request, self.pins,
                           self.validators)
        request = self.request("passive_file")
        request["grants"]["recording_only"] = _reference(
            self.pins, self.records, "grant.reconstruction.passive_secondary")
        self.assertRefused("grant_kind", admit_request, request, self.pins, self.validators)
        request = self.request("passive_file")
        request["grants"]["recording_only"] = _reference(
            self.pins, self.records, "template.reconstruction.passive_probe")
        self.assertRefused("grant_unpinned", admit_request, request, self.pins,
                           self.validators)

    def test_passive_grant_in_recording_only_refused(self):
        request = self.request()
        request["grants"]["passive_file"] = _reference(
            self.pins, self.records, self.pins["bindings"]["grants"]["passive_file"])
        self.assertRefused("passive_input_in_recording_only", admit_request, request,
                           self.pins, self.validators)

    def test_source_digest_only_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        entries[0]["entry_sha256"] = None
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("source_digest_only", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        self.assertFalse(self.validators[PRODUCTS_FILE].is_valid(manifest))
        for offered in (entries[0]["source_sha256"],
                        self.pins["parents"][self.pins["bindings"]["template"]]["sha256"],
                        self.records["source.reconstruction.journal"]["content_sha256"]):
            entries = build_entries(self.pins, "recording_only")
            entries[0]["entry_sha256"] = offered
            manifest = build_manifest(encode_canonical(request), entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            self.assertRefused("source_digest_only", verify_products, manifest, self.pins,
                               self.validators, encode_canonical(request))

    def test_product_source_binding_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        entries[0]["source_sha256"] = "f" * 64
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("source_unpinned", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        entries = build_entries(self.pins, "recording_only")
        entries[0]["source_sha256"] = SOURCE_PASSIVE_PIN
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("source_modality_mismatch", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        entries = build_entries(self.pins, "recording_only")
        entries[0]["parents"] = entries[0]["parents"][:1]
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("source_parent_absent", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))

    def test_manifest_request_binding_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        stray = b"not even a valid or admitted request"
        manifest = build_manifest(stray, entries, state="complete")
        self.assertRefused("manifest_request_binding", verify_products, manifest, self.pins,
                           self.validators, stray)
        pretty = json.dumps(request, ensure_ascii=False, indent=1).encode("utf-8")
        manifest = build_manifest(pretty, entries, state="complete")
        self.assertRefused("request_not_canonical", verify_products, manifest, self.pins,
                           self.validators, pretty)
        live = self.request()
        live["mode"] = "live_capture"
        live_bytes = encode_canonical(live)
        manifest = build_manifest(live_bytes, entries, state="complete")
        self.assertRefused(LIVE_GATE, verify_products, manifest, self.pins, self.validators,
                           live_bytes)
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("manifest_request_binding", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(self.request("passive_file")))

    def test_unpinned_parent_digest_refused(self):
        request = self.request()
        request["parents"][0]["sha256"] = "a" * 64
        self.assertRefused("parent_unpinned", admit_request, request, self.pins,
                           self.validators)
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        entries[0]["parents"] = [{"schema": PARENT_SCHEMAS["source"], "sha256": "a" * 64,
                                  "producer": "rea.fixture"}]
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        self.assertRefused("parent_unpinned", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))

    def test_substituted_bindings_refused(self):
        request = self.request()
        request["template"] = _reference(self.pins, self.records,
                                         "template.reconstruction.passive_probe")
        self.assertRefused("template_substituted", admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        request["witness"] = request["template"]
        self.assertRefused("witness_unpinned", admit_request, request, self.pins,
                           self.validators)

    def test_case_bindings_refused(self):
        request = self.request()
        request["cases"]["case_ids"] = ["case.reconstruction.absent.delta"]
        request["cases"]["reference_ids"] = ["reference.reconstruction.absent.delta"]
        self.assertRefused("case_absent", admit_request, request, self.pins, self.validators)
        request = self.request()
        request["cases"]["case_ids"] = ["case.reconstruction.passive.gamma"]
        request["cases"]["reference_ids"] = ["reference.reconstruction.passive.gamma"]
        self.assertRefused("case_modality", admit_request, request, self.pins, self.validators)
        request = self.request()
        request["cases"]["reference_ids"] = ["reference.reconstruction.recording.beta",
                                             "reference.reconstruction.recording.alpha"]
        self.assertRefused("case_reference_binding", admit_request, request, self.pins,
                           self.validators)

    def test_case_bank_pin_mismatch_refused(self):
        bank = decode_json(encode_canonical(self.records[self.pins["bindings"]["bank"]]))
        bank["bank_id"] = "bank.reconstruction.other"
        self.assertRefused("case_bank_pin_mismatch", verify_case_bank, bank, self.pins,
                           self.validators)

    def test_case_bank_source_mismatch_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        name = pins["bindings"]["bank"]
        records[name]["cases"][2]["parents"][0]["sha256"] = SOURCE_JOURNAL_PIN
        pins["parents"][name]["sha256"] = canonical_digest(records[name])
        self.assertRefused("case_source_mismatch", verify_parents, pins, records)
        self.assertRefused("case_source_mismatch", admit_request, self.request(), pins,
                           self.validators, records=records)

    def test_manifest_bindings_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        manifest["request_sha256"] = "b" * 64
        self.assertRefused("manifest_request_binding", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        manifest["product_root_sha256"] = "c" * 64
        self.assertRefused("manifest_root", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        manifest["product_root_sha256"] = canonical_digest({"entries": entries})
        manifest["entries"][0]["product_type"] = "re.unknown/v1"
        self.assertRefused("product_type_unpinned", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))

    def test_manifest_state_refused(self):
        _, request = self.admitted()
        entries = build_entries(self.pins, "recording_only")
        manifest = build_manifest(encode_canonical(request), entries, state="complete")
        manifest["state"] = "partial"
        self.assertRefused("manifest_schema", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        manifest = build_manifest(encode_canonical(request), entries[:2], state="partial",
                                  missing=[{"product_id": "product.reconstruction.bundle",
                                            "status": ABSENT_STATUS, "reason": "not produced"}])
        manifest["missing"][0]["product_id"] = entries[0]["product_id"]
        manifest["product_root_sha256"] = canonical_digest({"entries": manifest["entries"]})
        self.assertRefused("missing_present_product", verify_products, manifest, self.pins,
                           self.validators, encode_canonical(request))
        self.assertRefused("manifest_state", build_manifest, encode_canonical(request),
                           entries[:2], state="partial")

    def test_complete_manifest_over_a_subset_refused(self):
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        entries = build_entries(self.pins, "recording_only")
        assigned = set(self.pins["products"])
        for kept in (entries[:1], entries[:2]):
            manifest = build_manifest(request_bytes, kept, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            self.assertFalse(assigned <= {entry["product_id"] for entry in manifest["entries"]})
            refused = self.assertRefused("product_coverage", verify_products, manifest,
                                         self.pins, self.validators, request_bytes)
            for unaccounted in assigned - {entry["product_id"] for entry in kept}:
                self.assertIn(unaccounted, str(refused))

    def test_partial_manifest_over_invented_or_dropped_products_refused(self):
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        entries = build_entries(self.pins, "recording_only")
        self.assertNotIn("product.reconstruction.ghost", self.pins["products"])
        ghost = {"product_id": "product.reconstruction.ghost", "status": ABSENT_STATUS,
                 "reason": "invented by the manifest"}
        manifest = build_manifest(request_bytes, entries[:2], state="partial", missing=[ghost])
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        self.assertRefused("product_id_unassigned", verify_products, manifest, self.pins,
                           self.validators, request_bytes)
        dropped = build_manifest(
            request_bytes, entries[:1], state="partial",
            missing=[{"product_id": "product.reconstruction.spec", "status": ABSENT_STATUS,
                      "reason": "not produced by this fixture stage"}])
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(dropped))
        refused = self.assertRefused("product_coverage", verify_products, dropped, self.pins,
                                     self.validators, request_bytes)
        self.assertIn("product.reconstruction.bundle", str(refused))
        invented = build_manifest(request_bytes, entries, state="complete")
        invented["entries"][0]["product_id"] = "product.reconstruction.ghost"
        invented["product_root_sha256"] = canonical_digest({"entries": invented["entries"]})
        self.assertRefused("product_id_unassigned", verify_products, invented, self.pins,
                           self.validators, request_bytes)

    def test_relabelled_product_type_refused(self):
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        for index, relabel in ((1, "re.program_model/v1"), (2, "re.program_spec/v1"),
                               (0, "re.bundle/v1")):
            entries = build_entries(self.pins, "recording_only")
            self.assertNotEqual(entries[index]["product_type"], relabel)
            entries[index]["product_type"] = relabel
            manifest = build_manifest(request_bytes, entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            refused = self.assertRefused("product_type_mismatch", verify_products, manifest,
                                         self.pins, self.validators, request_bytes)
            self.assertIn(entries[index]["product_id"], str(refused))

    def test_fabricated_product_digest_refused(self):
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        pinned = {row["payload_sha256"] for row in self.pins["products"].values()}
        for fabricated in ("7" * 64, raw_digest(b"fixture: not the pinned bytes\n")):
            self.assertNotIn(fabricated, pinned)
            entries = build_entries(self.pins, "recording_only")
            entries[0]["entry_sha256"] = fabricated
            manifest = build_manifest(request_bytes, entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            self.assertEqual(manifest["product_root_sha256"],
                             canonical_digest({"entries": manifest["entries"]}))
            self.assertRefused("product_digest_mismatch", verify_products, manifest, self.pins,
                               self.validators, request_bytes)
        entries = build_entries(self.pins, "recording_only")
        entries[0]["entry_sha256"], entries[1]["entry_sha256"] = (
            entries[1]["entry_sha256"], entries[0]["entry_sha256"])
        manifest = build_manifest(request_bytes, entries, state="complete")
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        self.assertRefused("product_digest_mismatch", verify_products, manifest, self.pins,
                           self.validators, request_bytes)

    def test_lineage_of_another_modality_refused(self):
        producer = self.pins["bindings"]["producer_name"]
        for modality, foreign in (("recording_only", SOURCE_PASSIVE_PIN),
                                  ("passive_file", SOURCE_JOURNAL_PIN)):
            _, request = self.admitted(modality=modality)
            request_bytes = encode_canonical(request)
            entries = build_entries(self.pins, modality)
            bound = entries[0]["source_sha256"]
            self.assertNotEqual(bound, foreign)
            entries[0]["parents"].append({"schema": PARENT_SCHEMAS["source"],
                                          "sha256": foreign, "producer": producer})
            manifest = build_manifest(request_bytes, entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            self.assertEqual(manifest["entries"][0]["source_sha256"], bound)
            self.assertEqual([parent["sha256"] for parent in manifest["entries"][0]["parents"]
                              if parent["schema"] == PARENT_SCHEMAS["source"]],
                             [bound, foreign])
            self.assertRefused("source_lineage_contradiction", verify_products, manifest,
                               self.pins, self.validators, request_bytes)

    def assertProductLineageRefused(self, code, request, entries):
        request_bytes = encode_canonical(request)
        manifest = build_manifest(request_bytes, entries, state="complete")
        self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
        self.assertRefused(code, verify_products, manifest, self.pins,
                           self.validators, request_bytes)

    def test_exact_product_lineage_required(self):
        _, request = self.admitted()
        foreign = _reference(self.pins, self.records, "template.reconstruction.passive_probe")
        unrelated = _reference(self.pins, self.records, "grant.reconstruction.passive")
        template, source = build_entries(self.pins, "recording_only")[0]["parents"]
        self.assertNotEqual(template["sha256"], foreign["sha256"])
        for contrast, parents, code in (
                ("substituted", [foreign, source], "parent_substituted"),
                ("omitted", [source], "parent_absent"),
                ("duplicated", [template, source, dict(template)], "parent_schema_duplicate"),
                ("unrelated", [template, source, unrelated], "parent_unexpected")):
            with self.subTest(contrast=contrast):
                entries = build_entries(self.pins, "recording_only")
                entries[0]["parents"] = parents
                self.assertProductLineageRefused(code, request, entries)
        for modality, foreign in (("recording_only", SOURCE_PASSIVE_PIN),
                                  ("passive_file", SOURCE_JOURNAL_PIN)):
            with self.subTest(contrast="sole foreign source", modality=modality):
                admission, request = self.admitted(modality=modality)
                entries = build_entries(self.pins, modality)
                entry = entries[0]
                source_schema = PARENT_SCHEMAS["source"]
                bound = admission["parent_sha256"][source_schema]
                self.assertEqual(entry["source_sha256"], bound)
                self.assertNotEqual(bound, foreign)
                source, = [parent for parent in entry["parents"]
                           if parent["schema"] == source_schema]
                self.assertEqual(source["sha256"], bound)
                source["sha256"] = foreign
                self.assertProductLineageRefused("source_modality_mismatch", request, entries)

    def test_null_parent_producer_attribution_refused(self):
        _, request = self.admitted()
        parent = dict(request["template"], sha256=None, producer="rogue.author", required=False)
        request["parents"].append(parent)
        self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
        self.assertRefused("producer_attribution", admit_request, request,
                           self.pins, self.validators)
        parent["required"] = True
        self.assertRefused("required_parent_null", admit_request, request,
                           self.pins, self.validators)

    def test_optional_null_parent_unexpected_schema_refused(self):
        _, request = self.admitted()
        parent = dict(request["template"], schema="rea.reconstruction.grant/v9",
                      sha256=None, required=False)
        request["parents"].append(parent)
        self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
        self.assertRefused("parent_unexpected", admit_request, request,
                           self.pins, self.validators)

    def test_optional_null_parent_duplicate_schema_refused(self):
        baseline, request = self.admitted()
        pinned = dict(request["template"], required=False)
        absent = dict(pinned, sha256=None)
        single = dict(request, parents=[*request["parents"], absent])
        admission, _ = self.admitted(single)
        self.assertEqual(admission["parent_sha256"], baseline["parent_sha256"])
        for label, pair in (("both null", (absent, absent)),
                            ("pinned first", (pinned, absent)),
                            ("null first", (absent, pinned))):
            with self.subTest(order=label):
                duplicate = dict(request, parents=[*request["parents"], *pair])
                self.assertTrue(self.validators[REQUEST_FILE].is_valid(duplicate))
                self.assertRefused("parent_schema_duplicate", admit_request, duplicate,
                                   self.pins, self.validators)

    def test_producer_only_binding_substitution_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        pins["bindings"]["producer_name"] = "rogue.author"
        request = decode_json(encode_canonical(self.request()).replace(
            b'"rea.fixture"', b'"rogue.author"'))
        self.assertTrue(self.validators[REQUEST_FILE].is_valid(request))
        self.assertRefused("producer_binding", admit_request, request, pins, self.validators)
        self.assertRefused("producer_binding", build_request, pins, "recording_only")

    def test_producer_binding_missing_malformed_or_contradictory_refused(self):
        for binding, replacement in (("producer_name", None), ("producer", ["rea.fixture"]),
                                     ("producer", self.pins["bindings"]["witness"])):
            with self.subTest(binding=binding, replacement=replacement):
                pins = decode_json(encode_canonical(self.pins))
                pins["bindings"][binding] = replacement
                self.assertRefused("producer_binding", verify_parents, pins, self.records)
        for binding in ("producer_name", "producer"):
            with self.subTest(missing=binding):
                pins = decode_json(encode_canonical(self.pins))
                del pins["bindings"][binding]
                self.assertRefused("producer_binding", verify_parents, pins, self.records)

    def test_producer_record_identity_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(self.records))
        name = pins["bindings"]["producer"]
        records[name]["producer_id"] = "producer.reconstruction.rogue"
        pins["parents"][name]["sha256"] = canonical_digest(records[name])
        self.assertRefused("producer_binding", verify_parents, pins, records)

    def test_case_bank_parent_producer_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(self.records))
        name = pins["bindings"]["bank"]
        bank = records[name]
        bank["cases"][0]["parents"][0]["producer"] = "rogue.author"
        self.assertTrue(self.validators[BANK_FILE].is_valid(bank))
        pins["parents"][name]["sha256"] = canonical_digest(bank)
        self.assertRefused("producer_attribution", verify_parents, pins, records)

    def test_case_bank_exact_parent_lineage_required(self):
        self.admitted()
        bindings = self.pins["bindings"]
        template = dict(_reference(self.pins, self.records, bindings["template"]), required=False)
        witness = dict(_reference(self.pins, self.records, bindings["witness"]), required=False)
        grant_digest = self.pins["parents"][bindings["grants"]["recording_only"]]["sha256"]
        alternate_digest = self.pins["parents"]["template.reconstruction.passive_probe"]["sha256"]

        def repin_bank(*parents):
            pins = decode_json(encode_canonical(self.pins))
            records = decode_json(encode_canonical(self.records))
            name = pins["bindings"]["bank"]
            bank = records[name]
            bank["cases"][0]["parents"].extend(parents)
            self.assertTrue(self.validators[BANK_FILE].is_valid(bank))
            pins["parents"][name]["sha256"] = canonical_digest(bank)
            return pins, records

        pins, records = repin_bank(template)
        request = build_request(pins, "recording_only", records=records)
        admit_request(request, pins, self.validators, records=records)
        contrasts = (
            ("unpinned digest", "parent_unpinned", (dict(template, sha256="0" * 64),)),
            ("grant digest", "parent_schema", (dict(template, sha256=grant_digest),)),
            ("alternate template", "template_substituted", (dict(template, sha256=alternate_digest),)),
            ("duplicate template", "parent_schema_duplicate", (template, template)),
            ("unrelated witness", "parent_unexpected", (witness,)),
        )
        for label, code, parents in contrasts:
            with self.subTest(parent=label):
                pins, records = repin_bank(*parents)
                self.assertRefused(code, verify_parents, pins, records)

    def test_producer_attribution_refused(self):
        producer_name = self.pins["bindings"]["producer_name"]
        self.assertEqual(producer_name, "rea.fixture")
        targets = (
            ("template", lambda request: request["template"]),
            ("cases.bank", lambda request: request["cases"]["bank"]),
            ("witness", lambda request: request["witness"]),
            ("render_profile", lambda request: request["render_profile"]),
            ("producer", lambda request: request["producer"]),
            ("product_type", lambda request: request["product_type"]),
            ("parents", lambda request: request["parents"][0]),
        )
        for label, select in targets:
            request = self.request()
            reference = select(request)
            self.assertEqual(reference["producer"], producer_name, label)
            genuine = (reference["schema"], reference["sha256"])
            reference["producer"] = "rogue.author"
            self.assertEqual((reference["schema"], reference["sha256"]), genuine, label)
            refused = self.assertRefused("producer_attribution", admit_request, request,
                                         self.pins, self.validators)
            self.assertIn("rogue.author", str(refused))
            self.assertIn(producer_name, str(refused))
        companion = self.request()
        companion["companions"] = [{"schema": PARENT_SCHEMAS["template"],
                                    "sha256": self.pins["parents"][
                                        self.pins["bindings"]["template"]]["sha256"],
                                    "producer": "rogue.author", "required": False}]
        self.assertRefused("producer_attribution", admit_request, companion, self.pins,
                           self.validators)
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        for index in range(3):
            entries = build_entries(self.pins, "recording_only")
            for parent in entries[index]["parents"]:
                parent["producer"] = "rogue.author"
            manifest = build_manifest(request_bytes, entries, state="complete")
            self.assertTrue(self.validators[PRODUCTS_FILE].is_valid(manifest))
            self.assertRefused("producer_attribution", verify_products, manifest, self.pins,
                               self.validators, request_bytes)

    def test_manifest_field_types_refused(self):
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        for field, value in (("product_id", ["product.reconstruction.model"]),
                             ("product_id", {"product.reconstruction.model": True}),
                             ("entry_sha256", {"a": 1}),
                             ("entry_sha256", ["b" * 64]),
                             ("source_sha256", ["c" * 64]),
                             ("source_sha256", {"d": 1})):
            entries = build_entries(self.pins, "recording_only")
            entries[0][field] = value
            manifest = build_manifest(request_bytes, entries, state="complete")
            self.assertRefused("manifest_shape", verify_products, manifest, self.pins,
                               self.validators, request_bytes)
        entries = build_entries(self.pins, "recording_only")
        entries[1]["product_id"] = entries[0]["product_id"]
        manifest = build_manifest(request_bytes, entries, state="complete")
        self.assertRefused("duplicate_product_id", verify_products, manifest, self.pins,
                           self.validators, request_bytes)
        entries = build_entries(self.pins, "recording_only")
        entries[0]["entry_sha256"] = entries[0]["source_sha256"]
        manifest = build_manifest(request_bytes, entries, state="complete")
        self.assertRefused("source_digest_only", verify_products, manifest, self.pins,
                           self.validators, request_bytes)

    def test_product_assignment_pins_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        pins["products"]["product.reconstruction.model"]["payload_sha256"] = "0" * 64
        self.assertRefused("product_payload_pin_mismatch", verify_product_assignment, pins)
        pins = decode_json(encode_canonical(self.pins))
        del pins["products"]["product.reconstruction.model"]["payload_sha256"]
        self.assertRefused("product_assignment_shape", verify_product_assignment, pins)
        pins = decode_json(encode_canonical(self.pins))
        pins["products"]["product.reconstruction.model"]["origin"] = "live"
        self.assertRefused("product_flags", verify_product_assignment, pins)
        pins = decode_json(encode_canonical(self.pins))
        pins["products"]["product.reconstruction.model"]["product_type"] = "re.unknown/v1"
        self.assertRefused("product_type_unpinned", verify_product_assignment, pins)
        pins = decode_json(encode_canonical(self.pins))
        pins["products"] = {}
        self.assertRefused("product_assignment_absent", verify_product_assignment, pins)
        without = {name: payload for name, payload in PRODUCT_PAYLOADS.items()
                   if name != "product.reconstruction.bundle"}
        self.assertRefused("product_payload_absent", verify_product_assignment, self.pins,
                           without)
        drifted = {**PRODUCT_PAYLOADS, "product.reconstruction.spec": b"other\n"}
        self.assertRefused("product_payload_pin_mismatch", verify_product_assignment,
                           self.pins, drifted)
        _, request = self.admitted()
        request_bytes = encode_canonical(request)
        manifest = build_manifest(request_bytes, build_entries(self.pins, "recording_only"),
                                  state="complete")
        self.assertRefused("product_payload_pin_mismatch", verify_products, manifest,
                           self.pins, self.validators, request_bytes, payloads=drifted)
        self.assertRefused("product_payload_absent", verify_products, manifest, self.pins,
                           self.validators, request_bytes, payloads=without)

    def test_request_schema_refuses_unbound_field(self):
        request = self.request()
        request["grants"]["unrequested"] = None
        self.assertRefused("request_schema", admit_request, request, self.pins,
                           self.validators)
        request = self.request()
        del request["companions"]
        self.assertRefused("request_shape", admit_request, request, self.pins,
                           self.validators)

    def test_admission_rechecks_records(self):
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        witness = pins["bindings"]["witness"]
        records[witness]["independent"] = False
        pins["parents"][witness]["sha256"] = canonical_digest(records[witness])
        request = self.request()
        request["witness"]["sha256"] = canonical_digest(records[witness])
        self.assertRefused("witness_not_independent", admit_request, request, pins,
                           self.validators, records=records)
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        producer = pins["bindings"]["producer"]
        records[producer]["authorized"] = False
        pins["parents"][producer]["sha256"] = canonical_digest(records[producer])
        request = self.request()
        request["producer"]["sha256"] = canonical_digest(records[producer])
        self.assertRefused("producer_not_authorized", admit_request, request, pins,
                           self.validators, records=records)
        records = decode_json(encode_canonical(PARENTS))
        records[self.pins["bindings"]["witness"]]["independent"] = False
        self.assertRefused("parent_pin_mismatch", admit_request, self.request(), self.pins,
                           self.validators, records=records)

    def test_assembly_declares_no_receipt(self):
        self.assertEqual(self.pins["assembly"]["receipts"], {})
        self.assertIs(self.pins["assembly"]["credit"], False)
        self.assertEqual(self.pins["assembly"]["protocols"], list(ASSEMBLY_PROTOCOLS))
        self.assertRefused("assembly_receipt_coordinate_absent", assembly_credit, ROOT,
                           self.pins)
        self.assertRefused("assembly_receipt_coordinate_absent", reopen_assembly_receipts,
                           ROOT, {})
        pins = decode_json(encode_canonical(self.pins))
        pins["assembly"]["protocols"] = ["L9-CONTRACTS"]
        self.assertRefused("assembly_protocol_inventory", assembly_credit, ROOT, pins)

    def test_assembly_absent_receipt_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            repins = self.repins(directory, coordinates)
            (Path(directory) / coordinates["L9-JOURNAL"]).unlink()
            self.assertRefused("assembly_receipt_absent", reopen_assembly_receipts, directory,
                               coordinates)
            self.assertRefused("assembly_receipt_absent", assembly_credit, directory,
                               self.pins, coordinates=coordinates, repins=repins)

    def test_assembly_repin_absent_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            self.assertRefused("assembly_repin_absent", assembly_credit, directory, self.pins,
                               coordinates=coordinates)
            self.assertRefused("assembly_repin_absent", assembly_credit, directory, self.pins,
                               coordinates=coordinates, repins={})
            measured = self.repins(directory, coordinates)
            partial = {protocol: measured[protocol] for protocol in ASSEMBLY_PROTOCOLS[:2]}
            self.assertRefused("assembly_repin_mismatch", assembly_credit, directory,
                               self.pins, coordinates=coordinates, repins=partial)

    def test_assembly_repin_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            repins = self.repins(directory, coordinates)
            stale = dict(repins)
            stale["L9-RECONSTRUCT"] = "d" * 64
            self.assertRefused("assembly_repin_mismatch", assembly_credit, directory, self.pins,
                               coordinates=coordinates, repins=stale)
            path = Path(directory) / coordinates["L9-RECONSTRUCT"]
            respaced = json.dumps(decode_json(path.read_bytes()), ensure_ascii=False,
                                  indent=2).encode("utf-8") + b"\n"
            self.assertNotEqual(raw_digest(respaced), repins["L9-RECONSTRUCT"])
            self.assertEqual(canonical_digest(decode_json(respaced)),
                             canonical_digest(decode_json(path.read_bytes())))
            path.write_bytes(respaced)
            self.assertRefused("assembly_repin_mismatch", assembly_credit, directory, self.pins,
                               coordinates=coordinates, repins=repins)

    def test_assembly_live_receipt_parked(self):
        with tempfile.TemporaryDirectory() as directory:
            for origin, promotion in (("live", False), ("fixture", True),
                                      ("receiving_tree", False)):
                coordinates = write_receipts(directory, origin=origin, promotion=promotion)
                repins = self.repins(directory, coordinates)
                self.assertRefused(LIVE_GATE, assembly_credit, directory, self.pins,
                                   coordinates=coordinates, repins=repins)

    def test_assembly_receipt_not_accepted_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory, accepted=False)
            repins = self.repins(directory, coordinates)
            self.assertRefused("assembly_receipt_not_accepted", assembly_credit, directory,
                               self.pins, coordinates=coordinates, repins=repins)

    def test_assembly_coordinate_shape_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            absolute = dict(coordinates)
            absolute["L9-JOURNAL"] = str(Path(directory) / coordinates["L9-JOURNAL"])
            self.assertRefused("assembly_receipt_coordinate", reopen_assembly_receipts,
                               directory, absolute)
            climbing = dict(coordinates)
            climbing["L9-JOURNAL"] = "../receipts/l9-journal.json"
            self.assertRefused("assembly_receipt_coordinate", reopen_assembly_receipts,
                               directory, climbing)
            for nowhere in (".", " ", "./", ""):
                dotted = dict(coordinates)
                dotted["L9-JOURNAL"] = nowhere
                self.assertRefused("assembly_receipt_coordinate", reopen_assembly_receipts,
                                   directory, dotted)
            partial = {"L9-CONTRACTS": coordinates["L9-CONTRACTS"]}
            self.assertRefused("assembly_receipt_coordinate_absent", assembly_credit, directory,
                               self.pins, coordinates=partial)
            (Path(directory) / coordinates["L9-JOURNAL"]).write_bytes(encode_canonical({
                "schema": RECEIPT_SCHEMA,
                "protocol": "L9-CONTRACTS",
                "accepted": True,
                "origin": "fixture",
                "promotion": False,
            }))
            self.assertRefused("assembly_receipt_shape", reopen_assembly_receipts, directory,
                               coordinates)

    def test_assembly_receipt_schema_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            for protocol, relative in coordinates.items():
                (Path(directory) / relative).write_bytes(encode_canonical({
                    "schema": "rea.assembly_receipt/v2",
                    "protocol": protocol,
                    "accepted": True,
                    "origin": "receiving_tree",
                    "promotion": True,
                }))
            self.assertRefused("assembly_receipt_shape", reopen_assembly_receipts, directory,
                               coordinates)

    def test_assembly_accepted_integer_refused(self):
        self.assertReceiptFieldTypeRefused("accepted", 1)

    def test_assembly_origin_boolean_refused(self):
        self.assertReceiptFieldTypeRefused("origin", True)

    def test_assembly_promotion_integer_refused(self):
        self.assertReceiptFieldTypeRefused("promotion", 0)

    def test_assembly_symlinked_coordinate_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            coordinates = write_receipts(directory)
            outside = Path(directory) / "elsewhere"
            outside.mkdir()
            for relative in coordinates.values():
                (outside / Path(relative).name).write_bytes(
                    (Path(directory) / relative).read_bytes())
            (Path(directory) / "receipts_link").symlink_to(outside, target_is_directory=True)
            linked = dict(coordinates)
            linked["L9-JOURNAL"] = f"receipts_link/{Path(coordinates['L9-JOURNAL']).name}"
            self.assertRefused("assembly_receipt_coordinate", reopen_assembly_receipts,
                               directory, linked)
            leaf = Path(directory) / coordinates["L9-CONTRACTS"]
            leaf.unlink()
            leaf.symlink_to(outside / leaf.name)
            self.assertRefused("assembly_receipt_coordinate", reopen_assembly_receipts,
                               directory, coordinates)

    def test_pin_rows_refused(self):
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        pins["parents"]["bank.reconstruction.fixture"]["sha256"] = "0" * 64
        self.assertRefused("parent_pin_mismatch", verify_parents, pins, records)
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        witness = pins["bindings"]["witness"]
        records[witness]["independent"] = False
        pins["parents"][witness]["sha256"] = canonical_digest(records[witness])
        self.assertRefused("witness_not_independent", verify_parents, pins, records)
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        producer = pins["bindings"]["producer"]
        records[producer]["authorized"] = False
        pins["parents"][producer]["sha256"] = canonical_digest(records[producer])
        self.assertRefused("producer_not_authorized", verify_parents, pins, records)
        pins = decode_json(encode_canonical(self.pins))
        pins["parents"]["bank.reconstruction.fixture"]["origin"] = "live"
        self.assertRefused("parent_flags", verify_parents, pins,
                           decode_json(encode_canonical(PARENTS)))
        pins = decode_json(encode_canonical(self.pins))
        pins["product_types"]["re.bundle/v1"]["schema_body"] = "rea.bundle/v1.schema.json"
        self.assertRefused("product_type_schema", verify_parents, pins,
                           decode_json(encode_canonical(PARENTS)))
        pins = decode_json(encode_canonical(self.pins))
        del pins["product_types"]["re.program_spec/v1"]
        self.assertRefused("product_type_unpinned", verify_parents, pins,
                           decode_json(encode_canonical(PARENTS)))
        pins = decode_json(encode_canonical(self.pins))
        records = decode_json(encode_canonical(PARENTS))
        secondary = "grant.reconstruction.passive_secondary"
        records[secondary]["kind"] = "recording_only"
        pins["parents"][secondary]["sha256"] = canonical_digest(records[secondary])
        pins["bindings"]["grants"]["passive_file"] = secondary
        self.assertRefused("grant_binding", verify_parents, pins, records)

    def test_schema_drift_refused(self):
        self.assertRefused("pins_manifest_sha256", verify_pins, ROOT, manifest_sha256="0" * 64)
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory)
            for name in (PINS_NAME,) + SCHEMA_FILES:
                (staged / name).write_bytes((ROOT / name).read_bytes())
            verify_pins(staged, manifest_sha256=raw_digest((staged / PINS_NAME).read_bytes()))
            schema = decode_json((staged / REQUEST_FILE).read_bytes())
            schema["description"] = "substituted"
            (staged / REQUEST_FILE).write_bytes(encode_canonical(schema))
            self.assertRefused("pins_schema_sha256", verify_pins, staged)
            (staged / REQUEST_FILE).write_bytes((ROOT / REQUEST_FILE).read_bytes())
            (staged / "extra.schema.json").write_bytes(b"{}\n")
            self.assertRefused("pins_inventory", verify_pins, staged)
            (staged / "extra.schema.json").unlink()
            manifest = decode_json((staged / PINS_NAME).read_bytes())
            manifest["files"]["products.schema.json"] = "1" * 64
            (staged / PINS_NAME).write_bytes(encode_canonical(manifest))
            self.assertRefused("pins_schema_sha256", verify_pins, staged)


if __name__ == "__main__":
    unittest.main(verbosity=2)
