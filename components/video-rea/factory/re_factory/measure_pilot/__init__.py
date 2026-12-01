"""Seal the queued fixture pilots using K2 and the real Medicion constructor."""

from hashlib import sha256
from pathlib import Path

from engine.trials import pairs

from ..kernel import Digest, KernelError, canonical_s, load_json, sha256_strict
from ..kernel.profiles import is_sha256
from ..measure_contract import contract
from .cells import (
    BOUND_METADATA, CELLS, FACTORY, MCAP_REA_REVISION, MEDICION_REVISION, UNMEASURED,
    cell_contract,
)
from .revision import check_revision_pin


SEALED = Path(__file__).resolve().with_name("sealed")
RECEIPT_SHA256 = "392955c09fb6ee077c024cbc64385a7709d44011996cff2b493c7e6ceaaa5776"


def seal_cell(record, metadata):
    """Validate nightly policy and return Profile S contract and Medicion seals."""
    if metadata.get("promotion") is not False or record.get("promotion", False) is not False:
        raise contract.ContractError("promotion_forbidden")
    profiles = {record.get("reference_profile"), record.get("candidate_profile")}
    if profiles & {"sampled", "diagnostic"}:
        # These queued fixtures carry no qualified profile-specific overhead proof.
        raise contract.ContractError("capture_overhead_proof_required")
    if profiles != {"boundary"}:
        raise contract.ContractError("boundary_capture_required")
    if (record.get("mode") != "pilot" or record.get("evidence_origin") != "fixture"
            or metadata.get("origin") != "fixture" or metadata.get("run_status") != "queued"):
        raise contract.ContractError("fixture_pilot_required")

    floor = metadata.get("aa_floor")
    stratum = metadata["workload"].get("stratum")
    if (type(floor) is not dict or not isinstance(stratum, str) or not stratum.strip()
            or floor.get("stratum") != stratum or record.get("strata") != [stratum]):
        raise contract.ContractError("missing_aa_floor_stratum")
    if (floor.get("mode") != "aa" or floor.get("comparison_id") != record.get("baseline_id")
            or floor.get("profile") != record.get("reference_profile")
            or floor.get("status") != UNMEASURED or "interval" not in floor
            or floor["interval"] is not None):
        raise contract.ContractError("invalid_queued_aa_floor")
    for field in BOUND_METADATA:
        if record.get(f"{field}_sha256") != sha256_strict(metadata[field]).sha256:
            raise contract.ContractError(f"{field}_digest_mismatch")
    data = contract.contract_bytes(record)
    if (record["quality_guard"]["oracle_sha256"] != record["oracle_sha256"]
            or record["quality_guard"]["metric"] != metadata["oracle"]["metric"]):
        raise contract.ContractError("quality_guard_mismatch")

    registration, assignments = contract.register(record)
    return data, registration, assignments


def batch():
    """Build reproducible payloads and a K1 publication receipt."""
    files = {}
    cells = {}
    refs = []
    for cell in CELLS:
        record, metadata = cell_contract(cell)
        _check_build_revisions(metadata, MCAP_REA_REVISION, MEDICION_REVISION)
        data, registration, assignments = seal_cell(record, metadata)
        digest = sha256(data).hexdigest()
        cells[cell] = {**metadata, "measure_contract_ref": digest}
        for label, schema, payload, pin in (
            ("contract", contract.SCHEMA, data, Digest("S", "sha256_strict", digest)),
            ("preregistration", pairs.PREREGISTRATION, registration.data,
             Digest("M", "sha256_file", registration.digest)),
            ("assignments", pairs.ASSIGNMENTS, assignments.data,
             Digest("M", "sha256_file", assignments.digest)),
        ):
            path = f"{cell}.{label}.json"
            files[path] = payload
            refs.append({"path": path, "schema": schema, **pin.as_record()})
    receipt = {
        "schema": "re.measure-pilot-seal/v1", "kind": "result", "slot": "MCAP",
        "request_id": "MCAP", "provider_revision": MCAP_REA_REVISION, "rc": 0, "status": "OK",
        "cells": cells, "receipts": refs, "metrics": {},
    }
    _check_receipt_pin(receipt, RECEIPT_SHA256)
    return files, receipt


def _check_file_pin(path, pin):
    if not is_sha256(pin):
        raise contract.ContractError(f"invalid_file_pin: {path}")
    try:
        actual = sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise contract.ContractError(f"file_pin_unreadable: {path}") from exc
    if actual != pin:
        raise contract.ContractError(f"file_pin_mismatch: {path}")


def _check_file_pin_group(metadata, group, field, paths, root, *, revision=None):
    section = metadata.get(group)
    pins = section.get(field) if isinstance(section, dict) else None
    if not isinstance(pins, dict) or pins.keys() != set(paths):
        raise contract.ContractError(f"file_pin_inventory_mismatch: {field}")
    for path, pin in pins.items():
        if revision is None:
            _check_file_pin(root / path, pin)
        else:
            check_revision_pin(root, revision, path, pin)


def _check_build_revisions(metadata, rea_revision, medicion_revision):
    build = metadata.get("build")
    if (not isinstance(build, dict) or build.get("rea_revision") != rea_revision
            or build.get("medicion_revision") != medicion_revision):
        raise contract.ContractError("build_revision_mismatch")
    module = Path(pairs.__file__).resolve()
    pin = build.get("medicion_pairs_file_sha256")
    _check_file_pin(module, pin)
    check_revision_pin(module.parents[2], medicion_revision, "engine/trials/pairs.py", pin)


def _check_file_pins(cell, metadata):
    spec = CELLS[cell]
    _check_build_revisions(metadata, MCAP_REA_REVISION, MEDICION_REVISION)
    _check_file_pin_group(metadata, "workload", "fixture_file_sha256", spec["fixtures"], FACTORY,
                          revision=MCAP_REA_REVISION)
    _check_file_pin_group(metadata, "build", "fixture_source_file_sha256", spec["sources"], FACTORY,
                          revision=MCAP_REA_REVISION)


def _check_receipt_pin(receipt, expected):
    if sha256(canonical_s(receipt)).hexdigest() != expected:
        raise contract.ContractError("seal_bytes_mismatch: receipt.json")


def _verify_sealed(directory, cells, check_file_pins, build_batch, receipt_sha256, revision):
    if directory.is_symlink() or not directory.is_dir():
        raise contract.ContractError("seal_inventory_mismatch")
    receipt_path = directory / "receipt.json"
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise contract.ContractError("seal_bytes_mismatch: receipt.json")
    try:
        stored = load_json(receipt_path, profile="S")
    except KernelError as exc:
        raise contract.ContractError("seal_bytes_mismatch: receipt.json") from exc
    stored_cells = stored.get("cells") if isinstance(stored, dict) else None
    if not isinstance(stored_cells, dict) or stored_cells.keys() != set(cells):
        raise contract.ContractError("seal_bytes_mismatch: receipt.json")
    if stored.get("provider_revision") != revision:
        raise contract.ContractError("provider_revision_mismatch")
    for cell, metadata in stored_cells.items():
        if not isinstance(metadata, dict):
            raise contract.ContractError("seal_bytes_mismatch: receipt.json")
        check_file_pins(cell, metadata)
    _check_receipt_pin(stored, receipt_sha256)

    files, receipt = build_batch()
    files["receipt.json"] = canonical_s(receipt)
    if {path.name for path in directory.iterdir()} != files.keys():
        raise contract.ContractError("seal_inventory_mismatch")
    for name, expected in files.items():
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != expected:
            raise contract.ContractError(f"seal_bytes_mismatch: {name}")
    return receipt


def verify_sealed(directory=SEALED):
    """Verify the frozen receipt, revision pins and complete K2 artifact set."""
    return _verify_sealed(directory, CELLS, _check_file_pins, batch, RECEIPT_SHA256, MCAP_REA_REVISION)
