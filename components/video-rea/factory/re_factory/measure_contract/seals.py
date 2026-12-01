"""File-addressed Profile M evidence. Preserve producer bytes exactly."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import ClassVar

from engine.trials import pairs

from .contract import ContractError, _digest, _fields, _unique_object, contract_bytes, register

EVIDENCE_SCHEMA = "re.measure-evidence-seal/v1"


@dataclass(frozen=True)
class OpaqueSeal:
    data: bytes
    sha256: str
    profile: ClassVar[str] = "M"


@dataclass(frozen=True)
class FactoryEvidence:
    """A factory receipt with its collection-time pin and original Medicion bytes.

    When reopening the receipt, supply the independently retained digest to read_seal.
    """

    binding: OpaqueSeal
    medicion: pairs.Seal


def verify_evidence_binding(record, assignments, evidence):
    """Verify the pinned factory receipt before inspecting the Medicion record."""
    if type(evidence) is not FactoryEvidence or type(evidence.binding) is not OpaqueSeal:
        raise ContractError("factory evidence binding required")
    binding = evidence.binding
    pin = _digest(binding.sha256, "factory evidence seal pin")
    if type(binding.data) is not bytes or sha256(binding.data).hexdigest() != pin:
        raise ContractError("factory evidence seal digest mismatch")
    try:
        receipt = json.loads(binding.data, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ContractError("invalid factory evidence seal JSON") from exc
    _fields(receipt, {"schema", "contract_sha256", "assignments_sha256", "medicion_evidence_sha256"})
    if receipt["schema"] != EVIDENCE_SCHEMA:
        raise ContractError("unexpected factory evidence seal schema")
    if receipt["contract_sha256"] != sha256(contract_bytes(record)).hexdigest():
        raise ContractError("factory evidence contract digest mismatch")
    _, registered_assignments = register(record)
    if type(assignments) is not pairs.Seal or assignments != registered_assignments:
        raise ContractError("assignments disagree with measurement contract")
    assignments_sha256 = registered_assignments.digest
    if receipt["assignments_sha256"] != assignments_sha256:
        raise ContractError("factory evidence registered assignments digest mismatch")
    medicion = evidence.medicion
    if type(medicion) is not pairs.Seal or receipt["medicion_evidence_sha256"] != medicion.digest:
        raise ContractError("factory Medicion evidence digest mismatch")
    try:
        fields = medicion.record(pairs.EVIDENCE)
    except ValueError as exc:
        raise ContractError("unexpected Medicion evidence schema") from exc
    if fields.get("assignments") != assignments_sha256:
        raise ContractError("Medicion evidence assignments digest mismatch")
    origin = fields.get("origin")
    if origin not in ("fixture", "live"):
        raise ContractError("unexpected Medicion evidence origin")
    if origin != record["evidence_origin"]:
        raise ContractError("Medicion evidence origin disagrees with measurement contract")
    return medicion, fields


def read_seal(path: Path, expected_sha256: str):
    """Verify the byte hash before returning the opaque payload."""
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != expected_sha256:
        raise ContractError(f"{path.name}: seal digest mismatch")
    return OpaqueSeal(data, digest)


def store_seal(directory: Path, data: bytes):
    """Publish producer bytes at their digest. Concurrent retries verify the winner."""
    if type(data) is not bytes:
        raise ContractError("seal payload must be immutable bytes")
    digest = sha256(data).hexdigest()
    target = directory / f"{digest}.json"
    if not target.exists():
        pending = NamedTemporaryFile(dir=directory, prefix=".seal-", delete=False)
        try:
            with pending:
                pending.write(data)
                pending.flush()
                os.fsync(pending.fileno())
            try:
                os.link(pending.name, target)
            except FileExistsError:
                pass
        finally:
            Path(pending.name).unlink()
    seal = read_seal(target, digest)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return seal


def verify_opt1r(directory: Path):
    """Check pinned file hashes and report identities with no canonicalisation."""
    pins = json.loads(Path(__file__).with_name("opt1r_pins.json").read_bytes())
    verified = {}
    for face, pin in pins.items():
        result = read_seal(directory / pin["result_path"], pin["sha256"])
        index = read_seal(directory / pin["index_path"], pin["evidence_sha256"])
        # Decode the identity envelope only after checking the complete byte hash.
        # The original numeric tokens stay in the opaque payload.
        fields = json.loads(result.data, object_pairs_hook=_unique_object,
                            parse_float=lambda token: token)
        if fields["value_id"] != pin["value_id"]:
            raise ContractError(f"{face}: value_id mismatch")
        if (fields["face"] != face or fields["disposition"] != pin["disposition"]
                or fields["evidence_sha256"] != index.sha256):
            raise ContractError(f"{face}: evidence binding mismatch")
        verified[face] = result
    return verified
