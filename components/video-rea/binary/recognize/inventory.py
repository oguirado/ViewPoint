# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen pinned B1U fixture inventories and their retained byte ranges."""

from hashlib import sha256
from pathlib import Path

from factory.re_factory.kernel.profiles import KernelError, canonical_s

from .. import godot, unity, unreal
from .fixture_format import MAX_ARCHIVE_BYTES, InventoryError, parse_archive

_FIXTURES = {spec.FAMILY: spec for spec in (godot, unity, unreal)}
_OPAQUE_REASON = "unsupported fixture member"
_FACT_TYPES = {b"T": "text", b"U": "unsigned_integer"}


def _range(offset, data):
    return {"offset": offset, "length": len(data), "sha256": sha256(data).hexdigest()}


def _reopen(family):
    if type(family) is not str or family not in _FIXTURES:
        raise InventoryError("unknown_fixture")
    spec = _FIXTURES[family]
    path = Path(spec.__file__).resolve().with_name("family.fixture")
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            raise InventoryError("unsafe_fixture_path")
        with path.open("rb") as source:
            raw = source.read(MAX_ARCHIVE_BYTES + 1)
    except OSError as error:
        raise InventoryError("fixture_unavailable") from error
    if sha256(raw).hexdigest() != spec.FIXTURE_SHA256:
        raise InventoryError("fixture_pin_mismatch")
    return raw, parse_archive(raw, spec.FAMILY, spec.VARIANT)


def _residuals(raw, ranges):
    runs = []
    for row in ranges:
        if row["state"] != "opaque":
            continue
        start = row["range"]["offset"]
        end = start + row["range"]["length"]
        if runs and runs[-1][1] == start:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))
    return [
        {"kind": "undecoded_range", "reason": _OPAQUE_REASON, "range": _range(start, raw[start:end])}
        for start, end in runs
    ]


def _inventory(raw, archive):
    artifact_sha256 = sha256(raw).hexdigest()
    ranges = [{
        "member_id": None,
        "state": "selected",
        "reason": None,
        "range": _range(0, raw[:archive.body_offset]),
    }]
    by_id = {}
    facts = []
    for member in archive.members:
        member_id = member.member_id.decode("ascii")
        span = _range(member.offset, member.data)
        by_id[member.member_id] = span
        opaque = member.kind == b"O"
        ranges.append({
            "member_id": member_id,
            "state": "opaque" if opaque else "selected",
            "reason": _OPAQUE_REASON if opaque else None,
            "range": span,
        })
        if not opaque:
            facts.append({
                "artifact_sha256": artifact_sha256,
                "member_id": member_id,
                "range": dict(span),
                "type": _FACT_TYPES[member.kind],
                "value": member.value,
            })

    residuals = _residuals(raw, ranges)
    opaque_size = sum(row["range"]["length"] for row in residuals)
    return {
        "schema": "rea.binary.fixture_inventory/v1",
        "profile": "offline_fixture",
        "origin": "fixture",
        "promotion": False,
        "family": archive.family,
        "variant": archive.variant,
        "artifact_sha256": artifact_sha256,
        "coverage": {
            "status": "partial" if residuals else "complete",
            "byte_size": len(raw),
            "selected_bytes": len(raw) - opaque_size,
            "opaque_bytes": opaque_size,
        },
        "ranges": ranges,
        "occurrences": [
            {"sequence": seq, "member_id": name.decode("ascii"), "range": dict(by_id[name])}
            for seq, name in enumerate(archive.occurrences)
        ],
        "typed_facts": facts,
        "residuals": residuals,
    }


_FIELD_ERRORS = {
    "family": "family_mismatch",
    "variant": "family_mismatch",
    "artifact_sha256": "fixture_pin_mismatch",
    "ranges": "range_mismatch",
    "occurrences": "occurrence_mismatch",
    "typed_facts": "typed_fact_mismatch",
    "residuals": "residual_mismatch",
    "coverage": "coverage_mismatch",
}


def _verify(proposed, expected):
    try:
        canonical_s(proposed)
    except KernelError as error:
        raise InventoryError("malformed_inventory") from error
    if type(proposed) is not dict or proposed.keys() != expected.keys():
        raise InventoryError("malformed_inventory")
    for field, value in expected.items():
        if canonical_s(proposed[field]) != canonical_s(value):
            raise InventoryError(_FIELD_ERRORS.get(field, "fixture_scope_mismatch"))


def inventory_fixture(family):
    """Return a receipt for one fixture in the authored family allowlist."""
    return _inventory(*_reopen(family))


def verify_inventory(family, receipt):
    """Verify the complete receipt against freshly reopened fixture bytes."""
    _verify(receipt, inventory_fixture(family))


def round_trip_fixture(family, receipt):
    """Serialize the reopened container with the same index and opaque bytes."""
    raw, archive = _reopen(family)
    _verify(receipt, _inventory(raw, archive))
    encoded = archive.encode()
    if encoded != raw:
        raise InventoryError("round_trip_mismatch")
    return encoded


def verify_fixture_export(family, receipt, member_id, exported):
    """Compare a proposed synthetic export with its selected source member."""
    raw, archive = _reopen(family)
    _verify(receipt, _inventory(raw, archive))
    if type(member_id) is not str:
        raise InventoryError("unknown_export")
    for member in archive.members:
        if member.member_id.decode("ascii") == member_id:
            if member.kind == b"O":
                raise InventoryError("opaque_export")
            if type(exported) is not bytes or exported != member.data:
                raise InventoryError("export_mismatch")
            return
    raise InventoryError("unknown_export")
