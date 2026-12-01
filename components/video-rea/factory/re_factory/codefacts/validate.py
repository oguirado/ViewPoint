# SPDX-License-Identifier: AGPL-3.0-only
"""Validate structural facts and source lineage against the B1U/B2U fixtures."""

from hashlib import sha256
from importlib import import_module

from binary.recognize import InventoryError, assess_live_admission, round_trip_fixture
from factory.re_factory.kernel.profiles import KernelError, canonical_s, decode_json


_B1_FAMILIES = ("godot", "unity", "unreal")
_B2_FORMAT = "slot_host.adapters.craft-anything.fixture_format"
_B2_OPERATIONS = ("container_walk", "game_assets_list", "game_assets_export")
_B1_PRODUCER = {
    "slot_id": "binary.recognize",
    "engine": "binary.recognize.inventory",
    "revision": "ed723c0cb7c584d5b6867fdfd4df0052f94a57c5",
}
_B2_PRODUCER = {
    "slot_id": "craft-anything",
    "engine": "slot_host.adapters.craft-anything.format_reference",
}


class FactAdmissionError(ValueError):
    """A fixture proposal or its source evidence failed admission."""

    def __init__(self, code, detail=None):
        self.code = code
        super().__init__(code if detail is None else f"{code}: {detail}")


def _snapshot(record, code):
    try:
        return decode_json(canonical_s(record), profile="S")
    except KernelError as error:
        raise FactAdmissionError(code, error.code) from error


def _digest(record):
    return sha256(canonical_s(record)).hexdigest()


def _fields(record, fields, code):
    if type(record) is not dict or record.keys() != set(fields):
        raise FactAdmissionError(code)


def _span(row):
    return {key: row[key] for key in ("offset", "length", "sha256")}


def _read_family(family, sources):
    _fields(sources, ("inventory",), "source_fields")
    inventory = sources["inventory"]
    try:
        raw = round_trip_fixture(family, inventory)
    except InventoryError as error:
        raise FactAdmissionError("b1_inventory", error.code) from error

    ranges = []
    for row in inventory["ranges"]:
        member = row["member_id"]
        kind = "metadata" if member is None else row["state"]
        ranges.append({"member": member, "kind": kind, **row["range"]})
    order = [row["member_id"] for row in inventory["occurrences"]]
    facts = [
        (row["member_id"], row["type"], row["value"], "Observed")
        for row in inventory["typed_facts"]
    ]
    return raw, inventory["variant"], ranges, order, facts, _B1_PRODUCER


def _read_retained_format(sources):
    _fields(sources, _B2_OPERATIONS, "source_fields")
    reader = import_module(_B2_FORMAT)
    receipts = {}
    for operation in _B2_OPERATIONS:
        try:
            receipts[operation] = reader.reopen_format(operation, sources[operation])
        except (OSError, ValueError) as error:
            raise FactAdmissionError("b2_retained_format", f"{operation}: {error}") from error

    export_receipt = receipts["game_assets_export"]
    identity_fields = ("source_sha256", "inventory_sha256", "fixture_witness_sha256")
    if any(receipt[field] != export_receipt[field] for receipt in receipts.values() for field in identity_fields):
        raise FactAdmissionError("b2_source_job_mismatch")
    revisions = {
        reader.WITNESS_SHA256: "b9a5b3d092cd82426a26dac95dc7e284e62394cb",
        reader.EQUAL_CONTENT_WITNESS_SHA256: "c2f24a9cfd966e436ccdf6a5e8a78639b3ff0afa",
    }
    revision = revisions.get(export_receipt["fixture_witness_sha256"])
    if revision is None:
        raise FactAdmissionError("b2_producer_revision_absent")

    export = sources["game_assets_export"]["result"]
    raw = bytes.fromhex(export["export"]["archive_hex"])
    inventory = export["inventory"]
    ranges = [
        {"member": row["ordinal"], "kind": row["kind"], **_span(row)}
        for row in inventory["ranges"]
    ]
    order = [row["ordinal"] for row in inventory["occurrences"]]
    facts = [
        (row["member"], "asset_sha256", row["sha256"], "Derived")
        for row in ranges if row["kind"] == "asset"
    ]
    return raw, inventory["variant"], ranges, order, facts, dict(_B2_PRODUCER, revision=revision)


def _coverage(raw, ranges):
    """Verify exact tiling and coalesce adjacent opaque extents."""
    cursor = 0
    opaque = []
    for row in ranges:
        end = row["offset"] + row["length"]
        if row["offset"] != cursor or not cursor < end <= len(raw):
            raise FactAdmissionError("range_tiling")
        if sha256(raw[cursor:end]).hexdigest() != row["sha256"]:
            raise FactAdmissionError("range_digest")
        if row["kind"] == "opaque":
            if opaque and opaque[-1][1] == cursor:
                opaque[-1] = (opaque[-1][0], end)
            else:
                opaque.append((cursor, end))
        cursor = end
    if cursor != len(raw):
        raise FactAdmissionError("range_tiling")
    return opaque


def reopen_fixture_facts(family, sources):
    """Reopen the reference projection for the caller's selected family.

    B1 sources use the key ``inventory``. B2 sources are keyed by the exact
    ``container_walk``, ``game_assets_list`` and ``game_assets_export`` operations.
    The projection covers archive structure at file-relative offsets. Parent,
    job and projection digests use the kernel's canonical Profile S bytes.
    """
    if type(family) is not str or family not in (*_B1_FAMILIES, "b2uf"):
        raise FactAdmissionError("unknown_fixture_family")
    sources = _snapshot(sources, "malformed_sources")
    if family == "b2uf":
        raw, variant, ranges, order, facts, producer = _read_retained_format(sources)
    else:
        raw, variant, ranges, order, facts, producer = _read_family(family, sources)

    opaque = _coverage(raw, ranges)
    artifact = sha256(raw).hexdigest()
    job = {
        "origin": "fixture",
        "profile": "offline_fixture",
        "family": family,
        "variant": variant,
        "artifact_sha256": artifact,
        "parents": {name: _digest(report) for name, report in sources.items()},
    }
    job_sha256 = _digest(job)
    by_member = {row["member"]: row for row in ranges if row["member"] is not None}
    return {
        "job": job,
        "job_sha256": job_sha256,
        "ranges": ranges,
        "occurrences": [
            {"sequence": sequence, "member": member, "range": _span(by_member[member])}
            for sequence, member in enumerate(order)
        ],
        "typed_facts": [
            {"job_sha256": job_sha256, "artifact_sha256": artifact, "member": member,
             "range": _span(by_member[member]), "type": tag, "value": value,
             "confidence_class": confidence}
            for member, tag, value, confidence in facts
        ],
        "codefacts": {
            "schema": "re.codefacts/v1",
            "artifact_sha256": artifact,
            "decoding_context": {"image": artifact, "isa": "AUSENTE", "base": 0},
            "producer": dict(producer),
            "functions": [], "blocks": [], "edges": [], "xrefs": [], "defuse": [],
            "residuals": [
                {"kind": "undecoded_range", "reason": "opaque fixture member",
                 "source_sha256": artifact,
                 "range": {"offset": start, "length": end - start,
                           "sha256": sha256(raw[start:end]).hexdigest()}}
                for start, end in opaque
            ],
            "coverage": {
                "examined": len(raw) - sum(end - start for start, end in opaque),
                "total": len(raw),
            },
        },
    }


def admit_fixture_facts(family, sources, proposal):
    """Return a fixture fact-admission receipt after independent source readback."""
    proposal = _snapshot(proposal, "malformed_proposal")
    reference = reopen_fixture_facts(family, sources)
    _fields(proposal, reference, "proposal_fields")
    for field in ("job", "job_sha256", "ranges", "occurrences", "typed_facts"):
        # Profile S equality distinguishes JSON booleans from integers.
        if canonical_s(proposal[field]) != canonical_s(reference[field]):
            raise FactAdmissionError("fixture_fact_mismatch", field)

    codefacts = proposal["codefacts"]
    expected_codefacts = reference["codefacts"]
    _fields(codefacts, expected_codefacts, "codefacts_fields")
    for field, expected in expected_codefacts.items():
        if canonical_s(codefacts[field]) != canonical_s(expected):
            raise FactAdmissionError("codefacts_mismatch", field)

    job = reference["job"]
    return {
        "schema": "re.codefacts.fixture_admission/v1",
        "status": "OK",
        "rc": 0,
        "origin": "fixture",
        "profile": "offline_fixture",
        "promotion": False,
        "family": family,
        "variant": job["variant"],
        "artifact_sha256": job["artifact_sha256"],
        "job_sha256": reference["job_sha256"],
        "parents": job["parents"],
        "codefacts_sha256": _digest(codefacts),
        "projection_sha256": _digest(proposal),
        "round_trip_sha256": job["artifact_sha256"],
    }


def verify_fixture_admission_receipt(family, sources, proposal, *, receipt_bytes, receipt_sha256):
    """Rebuild a retained fixture receipt and require byte-for-byte identity.

    Supply the raw retained Profile S bytes and a trusted lowercase SHA-256
    pin obtained independently of the receipt and proposal. The selected
    family and frozen source reports are also caller inputs. Return the
    freshly rebuilt fixture receipt after verifying all of those bindings.
    """
    if type(receipt_bytes) is not bytes:
        raise FactAdmissionError("fixture_receipt_bytes")
    if type(receipt_sha256) is not str or sha256(receipt_bytes).hexdigest() != receipt_sha256:
        raise FactAdmissionError("fixture_receipt_pin")

    receipt = admit_fixture_facts(family, sources, proposal)
    if canonical_s(receipt) != receipt_bytes:
        raise FactAdmissionError("fixture_receipt_mismatch")
    return receipt


def assess_live_fact_admission(role, operation, profile, job_origin, *, evidence=None,
                               dependencies=()):
    """Report absent authority for the exact successor model route."""
    if (role, operation, profile) != ("binary_model", "model", "external_process"):
        return {"status": "LIVE_EXECUTION_PARKED", "promotion": False,
                "reason": "unrecognized_exact_route", "gates": {}}
    result = assess_live_admission(role, operation, profile, job_origin, evidence=evidence,
                                   dependencies=dependencies)
    if result["reason"] == "offline_fixture_only":
        result["gates"].update({
            "U2/U3 frozen U1a reproduction": "AUSENTE",
            "independent fact readback": "AUSENTE",
        })
        if "capture" in dependencies:
            result["gates"]["complete re.trace/v1 and independent expected_witness"] = "AUSENTE"
    return result
