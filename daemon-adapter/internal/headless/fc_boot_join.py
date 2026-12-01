"""Join a host-authorized GrokBot decision to settled FC-BOOT-L custody."""

from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path
import re
from sqlite3 import OperationalError
import stat

from cryptography.exceptions import InvalidSignature
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing import Registry, Resource

from fc_boot import (BINDING, WITNESS_BINDING, Refusal, RuntimeFailure, canonical, claim_matches, decode, digest,
                     hash_bytes, selected, verify_release, verify_signature)
from fc_boot_owner import read_record


_SCHEMA_DIR = Path(__file__).resolve().parents[3] / "components/vp-direct/schemas"
_SCHEMA_PINS = {
    "types": "f581faa23ab0808d4b0cdece638b88b217e9b4d446ae2827503f561c0d2c50f8",
    "decision": "be75b861a548eb753158a0732b83d33321800024044b456cec7af8d2f3c0eead",
}
_BUS_FIELDS = ("room_id", "owner_principal", "binding_id", "binding_revision", "seat_id", "fence")
_CLAIM_FIELDS = ("host_id", "boot_id", *BINDING)


@dataclass(frozen=True)
class DecisionClaim:
    """Host readback of the handled decision, live bus identity and exact create claim.

    The decision digest covers the effective Core request. The separate create
    digest covers the native request and its signed grant. The host owns their
    association and reads it together with the current room, seat and fence.
    """
    decision_sha256: str
    bus: dict
    attempt_id: str
    create_request_sha256: str
    boot_owner: str


class JoinRefusal(Refusal):
    def __init__(self, code, reason, next_command):
        super().__init__(code)
        self.action = {"reason": reason, "retry_after": None, "next_command": next_command}


class DecisionJoin:
    """Read-only host entry. The trusted claim reader must attest current bus authority.

    The reader must return a DecisionClaim for the supplied decision ID, or
    None when the record is unavailable. A caller-supplied decision cannot act
    as that reader. This entry grants no dispatch or cleanup authority.
    """

    def __init__(self, contract, journal_root, verify_keys, read_current_claim):
        self.contract = contract
        self.root = Path(journal_root)
        self.keys = verify_keys
        self.read_current_claim = read_current_claim
        info = self.root.lstat()
        if (self.root.resolve(strict=True) != self.root or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError("a canonical private journal root is required")
        schemas = {}
        for name, expected in _SCHEMA_PINS.items():
            raw = (_SCHEMA_DIR / f"gb.{name}.schema.json").read_bytes()
            if hash_bytes(raw) != expected:
                raise ValueError(f"frozen GrokBot schema digest differs: {name}")
            schemas[name] = decode(raw)
        registry = Registry().with_resource(schemas["types"]["$id"], Resource.from_contents(schemas["types"]))
        self.validator = Draft202012Validator(schemas["decision"], registry=registry, format_checker=FormatChecker())

    def _claim(self, decision):
        try:
            claim = deepcopy(self.read_current_claim(decision["decision_id"]))
            if (isinstance(claim, DecisionClaim) and claim.decision_sha256 == digest(decision)
                    and canonical(claim.bus) == canonical(selected(decision, _BUS_FIELDS))):
                return claim
        except (LookupError, OSError, OperationalError, ValueError) as error:
            raise JoinRefusal("STALE_BINDING", "Current bus authority is unavailable", "diagnose_readonly") from error
        raise JoinRefusal("STALE_BINDING", "Decision and current bus authority differ", "diagnose_readonly")

    def release(self, decision):
        decision = deepcopy(decision)
        try:
            self.validator.validate(decision)
        except ValidationError as error:
            raise JoinRefusal("INVALID_REQUEST", "Decision does not match gb.decision/v1", "diagnose_readonly") from error
        if decision["state"] != "handled":
            raise JoinRefusal("HOLD", "Decision has no handled outcome", "verify_readback")
        claim = self._claim(decision)
        try:
            grant, receipt = self._release(claim)
        except (OSError, KeyError, TypeError, ValueError, RuntimeFailure, ValidationError, InvalidSignature) as error:
            raise JoinRefusal("CUSTODY_UNPROVED", "Create claim, reap witness or signed release could not be joined",
                              "reconcile_readonly") from error
        if self._claim(decision) != claim:
            raise JoinRefusal("STALE_BINDING", "Bus claim changed during readback", "diagnose_readonly")
        return {"decision_id": decision["decision_id"], "decision_sha256": claim.decision_sha256,
                "create_request_sha256": claim.create_request_sha256, **selected(grant, WITNESS_BINDING),
                "release_ref": {"id": receipt["receipt_id"], "sha256": digest(receipt)}}

    def _release(self, claim):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}", claim.attempt_id):
            raise ValueError("invalid attempt ID")
        attempt = self.root / claim.attempt_id
        info = attempt.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("a private attempt journal is required")
        request = self.contract.validate("boot_request", read_record(attempt / "request.json"))
        grant = self.contract.validate("admission_grant", request["grant"])
        verify_signature(grant, *self.keys["tools"])
        if (request["op"] != "create" or digest(request) != claim.create_request_sha256
                or grant["attempt_id"] != claim.attempt_id or grant["principal_id"] != claim.boot_owner
                or grant["backend"] != "firecracker" or digest(request["profile"]) != grant["profile_sha256"]):
            raise ValueError("create request differs from the host claim")
        expected = {**selected(grant, _CLAIM_FIELDS), "boot_owner": claim.boot_owner,
                    "create_request_sha256": claim.create_request_sha256}
        recorded = read_record(attempt / "claim.json")
        if not claim_matches(recorded, expected, grant["expires_mono_ns"]):
            raise ValueError("durable claim differs from the host claim")
        witness = self.contract.validate("reap_witness", read_record(attempt / "witness.json"))
        verify_signature(witness, *self.keys["main"])
        if (selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING)
                or witness["proof"]["kind"] != "reaped"):
            raise ValueError("reap witness differs from the claimed attempt")
        receipt = verify_release(self.contract, read_record(attempt / "release.json"), grant, witness, self.keys["tools"])
        return grant, receipt
