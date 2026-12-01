"""MAIN's owner-side client for Tools' managed Firecracker Mark and Back."""

import hashlib
import os
from pathlib import Path
import re
import stat
import time

from cryptography.exceptions import InvalidSignature
from jsonschema import Draft202012Validator, ValidationError, validators
from referencing import Registry, Resource

from fc_boot import (BINDING as SLOT_FIELDS, Refusal, canonical, decode, digest, hash_bytes,
                     selected, verify_release, verify_signature, write_record)
from fc_boot_owner import (MAX_FRAME, OWNER, OutcomeUnknown, SocketTools, owned,
                           read_record, record_once)


BINDING = ("host_id", "boot_id", *SLOT_FIELDS)
ADMISSION = ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")
FENCE = ("parent", "old_child", "checkpoint")
CHANNEL = ("restore_id", "child", "channel_sha256")
RESTORE_SCHEMA_SHA256 = "5fdfa27efea846fa65e5c99e8371128d6dbd69812d449ac065eb46261a4f87ea"
OPERATIONS = frozenset(("grant", "claim", "release", "restore-fence", "restore-transfer",
                        "restore-authorize", "restore-status", "restore-settle", "restore-cancel"))
READBACK_CODES = frozenset(("OUTCOME_UNKNOWN", "REPLAY_SUPERSEDED", "TRANSACTION_ID_CONFLICT",
                            "DISPATCH_PENDING", "CUSTODY_UNPROVED"))


class RestoreRefused(Refusal):
    def __init__(self, code, *, outcome="refused", transaction_id=None):
        super().__init__(code)
        self.reply = {"outcome": outcome, "code": code, "reason": code, "retry_after": None,
                      "next_command": "reconcile_readonly" if code in READBACK_CODES else "diagnose_readonly"}
        if transaction_id is not None:
            self.reply["transaction_id"] = transaction_id


class RestoreSocket(SocketTools):
    """Same-user FC transport with explicit caller-owned transaction IDs."""

    def __init__(self, root, contract, path, schema_path, tools_key, *, peer_pid=None):
        super().__init__(root, contract, path, tier1=True, peer_pid=peer_pid)
        with os.fdopen(os.open(schema_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as schema_file:
            if not stat.S_ISREG(os.fstat(schema_file.fileno()).st_mode):
                raise RestoreRefused("RESTORE_SCHEMA_UNVERIFIED")
            raw = schema_file.read(MAX_FRAME + 1)
        if hash_bytes(raw) != RESTORE_SCHEMA_SHA256:
            raise RestoreRefused("RESTORE_SCHEMA_UNVERIFIED")
        schema = decode(raw)
        strict = validators.extend(Draft202012Validator, type_checker=(
            Draft202012Validator.TYPE_CHECKER.redefine("integer", lambda _, value: type(value) is int)))
        schemas = [schema, *(entry.schema for entry in contract.schemas.values())]
        registry = Registry().with_resources((item["$id"], Resource.from_contents(item)) for item in schemas)
        self.restore_schemas = {
            name: strict({"$ref": schema["$id"] + "#/$defs/" + name}, registry=registry)
            for name in ("artifact", "checkpoint", "state", "restore-fence")
        }
        self.tools_key = tools_key

    def validate_grant(self, grant):
        try:
            self.contract.validate("admission_grant", grant)
            self._verify_tools_signature(grant)
        except (ValidationError, ValueError) as error:
            raise RestoreRefused("GRANT_INVALID") from error

    def _verify_tools_signature(self, record):
        try:
            verify_signature(record, *self.tools_key)
        except InvalidSignature as error:
            raise ValueError("untrusted Tools signature") from error

    def _exchange(self, frame, request):
        address = self.path.lstat()
        if (not stat.S_ISSOCK(address.st_mode) or address.st_uid != os.getuid()
                or stat.S_IMODE(address.st_mode) != 0o600):
            raise PermissionError("Tools socket must be UID-owned mode 0600")
        return super()._exchange(frame, request)

    def _validate_reply(self, reply, request):
        op, body, tx = (request[key] for key in ("op", "body", "transaction_id"))
        if isinstance(reply, dict) and "code" in reply:
            if (not isinstance(reply["code"], str) or not re.fullmatch(r"[A-Z][A-Z_0-9]*", reply["code"])
                    or "schema" in reply or reply.get("outcome") in {
                        "dispatch_authorized", "dispatch_pending", "completed", "fenced",
                        "transferred", "canceled", "claimed", "already_claimed", "released"}):
                raise ValueError("contradictory Tools refusal")
            return super()._validate_reply(reply, request)
        if not op.startswith("restore-"):
            super()._validate_reply(reply, request)
            if op == "grant":
                self.validate_grant(reply)
            if op == "release":
                self._verify_tools_signature(reply)
                if reply["proof_ref"] != {"id": body["witness_id"], "sha256": digest(body)}:
                    raise ValueError("uncorrelated Tools release")
            return

        self.restore_schemas["state"].validate(reply)
        outcome = reply["outcome"]
        if reply["restore_id"] != body["restore_id"]:
            raise ValueError("uncorrelated restore")
        if op == "restore-fence" and selected(reply, FENCE) != selected(body, FENCE):
            raise ValueError("uncorrelated restore fence")
        if "grant" in reply:
            self.validate_grant(reply["grant"])
            if selected(reply["grant"], BINDING) != reply["child"]:
                raise ValueError("uncorrelated replacement grant")
        if "release_receipt" in reply:
            release = reply["release_receipt"]
            self._verify_tools_signature(release)
            if selected(release, BINDING) != reply["old_child"]:
                raise ValueError("uncorrelated old-child release")
        if outcome == "dispatch_authorized" and (op != "restore-authorize" or reply["dispatch_transaction_id"] != tx):
            raise ValueError("uncorrelated dispatch permit")
        if op == "restore-authorize" and (
                outcome not in ("dispatch_authorized", "dispatch_pending", "completed")
                or selected(reply, CHANNEL) != selected(body, CHANNEL)):
            raise ValueError("uncorrelated restore channel")
        if op == "restore-settle" and (outcome != "completed" or reply["evidence_ref"] != body["evidence_ref"]):
            raise ValueError("uncorrelated restore settlement")
        if op in ("restore-transfer", "restore-cancel"):
            witness = body["reap_witness"]
            release = reply["release_receipt"]
            if release["proof_ref"] != {"id": witness["witness_id"], "sha256": digest(witness)}:
                raise ValueError("uncorrelated transfer reap witness")
        if op == "restore-transfer":
            grant, admission = reply["grant"], body["request"]
            if (grant["admission_request_id"] != admission["request_id"]
                    or selected(grant, ADMISSION) != selected(admission, ADMISSION)):
                raise ValueError("uncorrelated transfer admission")
        if op not in ("restore-fence", "restore-status") and (
                outcome == "fenced" or (op == "restore-cancel") != (outcome == "canceled")):
            raise ValueError("unexpected restore outcome")

    def call(self, op, body, *, transaction_id):
        if (op not in OPERATIONS or type(body) is not dict or not isinstance(transaction_id, str)
                or not re.fullmatch(r"[0-9a-f]{32}", transaction_id)):
            raise RestoreRefused("INVALID_REQUEST")
        request = {"op": op, "body": body, "transaction_id": transaction_id}
        try:
            frame = canonical(request) + b"\n"
        except (ValueError, RecursionError) as error:
            raise RestoreRefused("INVALID_REQUEST") from error
        if len(frame) > MAX_FRAME:
            raise RestoreRefused("INVALID_REQUEST")
        try:
            reply = self._exchange(frame, request)
        except OutcomeUnknown as error:
            raise RestoreRefused("OUTCOME_UNKNOWN", outcome="unknown", transaction_id=transaction_id) from error
        except (OSError, ValueError) as error:
            raise RestoreRefused("FCBOOTL_UNAVAILABLE") from error
        if "code" in reply:
            raise RestoreRefused(reply["code"], outcome=reply["outcome"], transaction_id=transaction_id)
        return reply


def mark_checkpoint(client, directory, point_id, parent_grant, *, max_bytes=1 << 30):
    """Publish Tools' manifest for an already frozen, independently readable disk."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", point_id):
        raise RestoreRefused("INVALID_REQUEST")
    client.validate_grant(parent_grant)
    directory = Path(directory)
    disk = directory / (point_id + ".disk")
    with owned(client.pending.parent):
        try:
            return _publish_checkpoint(client, directory, disk, point_id, parent_grant, max_bytes)
        except (OSError, ValidationError) as error:
            raise RestoreRefused("RESTORE_DISK_UNVERIFIED") from error


def _publish_checkpoint(client, directory, disk, point_id, parent_grant, max_bytes):
    with os.fdopen(os.open(disk, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        before = os.fstat(handle.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or before.st_nlink != 1
                or before.st_mode & 0o222 or not 0 < before.st_size <= max_bytes):
            raise RestoreRefused("RESTORE_DISK_UNVERIFIED")
        checksum = hashlib.sha256()
        remaining = before.st_size
        while remaining:
            data = handle.read(min(remaining, 1 << 20))
            if not data:
                raise RestoreRefused("RESTORE_DISK_UNVERIFIED")
            remaining -= len(data)
            checksum.update(data)
        fields = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
        if any(getattr(before, key) != getattr(after, key)
               for after in (os.fstat(handle.fileno()), disk.lstat()) for key in fields):
            raise RestoreRefused("RESTORE_DISK_UNVERIFIED")
        os.fsync(handle.fileno())
    manifest = {"schema": "vp.restore_checkpoint/v1", "parent": selected(parent_grant, BINDING),
                "disk_bytes": before.st_size, "disk_sha256": checksum.hexdigest()}
    client.restore_schemas["checkpoint"].validate(manifest)
    path = directory / (point_id + ".json")
    try:
        write_record(path, manifest, mode=0o400)
    except FileExistsError:
        info = path.lstat()
        if info.st_mode & 0o222 or canonical(read_record(path)) != canonical(manifest):
            raise RestoreRefused("RESTORE_DISK_UNVERIFIED")
    return {"id": point_id, "sha256": digest(manifest)}


class ManagedRestore:
    """Orchestrate one Back using the owner's reap, dispatch and independent reader."""

    def __init__(self, client, main_key, *, clock=time.monotonic_ns):
        self.client = client
        self.main_key = main_key
        self.clock = clock

    def _call(self, op, body, *, transaction_id=None):
        # Stable over owner restarts. A changed body cannot replay an earlier effect.
        tx = transaction_id or digest(["vp.restore_owner/v1", op, body])[:32]
        return self.client.call(op, body, transaction_id=tx)

    def _check_witness(self, witness, grant):
        try:
            self.client.contract.validate("reap_witness", witness)
            verify_signature(witness, *self.main_key)
        except (InvalidSignature, ValidationError, ValueError) as error:
            raise RestoreRefused("WITNESS_INVALID") from error
        if (selected(witness, (*BINDING, "backend", "profile_sha256"))
                != selected(grant, (*BINDING, "backend", "profile_sha256"))):
            raise RestoreRefused("GRANT_MISMATCH")

    @staticmethod
    def _recover_old_witness(root, fenced, grant, reap_old):
        if fenced["outcome"] != "fenced":
            raise RestoreRefused("CUSTODY_UNPROVED", outcome="held")
        attempt = root / grant["attempt_id"]
        info = attempt.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError("a private old-child attempt journal is required")
        source = attempt / "witness.json"
        try:
            return read_record(source)
        except FileNotFoundError:
            # On restart an existing intent bars a second reap. Only the
            # attempt's durable signed witness can resolve an ambiguous reap.
            write_record(root / (fenced["restore_id"] + "-reap-intent.json"), selected(fenced, FENCE))
            reap_old()
            return read_record(source)

    def back(self, *, restore_id, checkpoint, parent, old_child, old_claim, replacement,
             reap_old, dispatch, readback):
        """Keep the parent, reap the old child and dispatch only on a fresh Tools permit.

        The host's reap callback durably publishes the signed witness to the old
        attempt's witness.json before returning. Transfer uses that witness, and
        the independent observer reads the Core effect journal to settle dispatch.
        """
        self.client.validate_grant(parent)
        self.client.validate_grant(old_child)
        try:
            self.client.contract.validate("admission_request", replacement)
            profile_sha256 = digest(replacement["profile"])
            claim = selected(old_claim, (*BINDING, "boot_owner"))
            fence = {"restore_id": restore_id, "checkpoint": checkpoint, "parent": selected(parent, BINDING),
                     "old_child": selected(old_child, BINDING), "old_claim_sha256": digest(old_claim)}
            self.client.restore_schemas["restore-fence"].validate(fence)
        except (KeyError, TypeError, ValidationError, ValueError) as error:
            raise RestoreRefused("INVALID_REQUEST") from error
        if (selected(old_child, ADMISSION) != selected(parent, ADMISSION)
                or selected(old_child, ADMISSION) != selected(replacement, ADMISSION)
                or old_child["principal_id"] != OWNER or old_child["backend"] != "firecracker"
                or replacement["profile_sha256"] != profile_sha256
                or selected(claim, BINDING) != fence["old_child"]
                or claim["boot_owner"] != OWNER
                or parent["slot_id"] == old_child["slot_id"]):
            raise RestoreRefused("GRANT_MISMATCH")
        root = self.client.pending.parent
        with owned(root):
            record_once(root / (restore_id + "-intent.json"),
                        {"socket": str(self.client.path), "fence": fence, "replacement": replacement,
                         "parent_grant_sha256": digest(parent), "old_grant_sha256": digest(old_child)})
            fenced = self._call("restore-fence", fence)
            if fenced["outcome"] == "canceled":
                raise RestoreRefused("LEASE_CONFLICT")
            witness_path = root / (restore_id + "-reap.json")
            try:
                witness = read_record(witness_path)
            except FileNotFoundError:
                try:
                    witness = self._recover_old_witness(root, fenced, old_child, reap_old)
                except (OSError, RuntimeError) as error:
                    raise RestoreRefused("CUSTODY_UNPROVED", outcome="held") from error
                self._check_witness(witness, old_child)
                record_once(witness_path, witness)
            else:
                self._check_witness(witness, old_child)
            transferred = self._call("restore-transfer", {
                "restore_id": restore_id, "request": replacement, "reap_witness": witness,
            })
            self._bound_to_fence(transferred, fence)
            grant = transferred["grant"]
            verify_release(self.client.contract, transferred["release_receipt"], old_child, witness,
                           self.client.tools_key)
            body = selected(transferred, CHANNEL)
            if body["channel_sha256"] != digest([
                    "vp.restore_channel/v1", fence, body["child"], grant["receipt_ref"]]):
                raise RestoreRefused("RESTORE_STALE_CHANNEL")
            tx = digest(["vp.restore_owner/v1", "restore-authorize", body])[:32]
            record_once(root / (restore_id + "-dispatch.json"), {"transaction_id": tx, "body": body})
            authorized = self._call("restore-authorize", body, transaction_id=tx)
            self._bound_to_fence(authorized, fence)
            if authorized["grant"] != grant or authorized["dispatch_transaction_id"] != tx:
                raise RestoreRefused("TRANSACTION_ID_CONFLICT", transaction_id=tx)
            if authorized["outcome"] == "completed":
                return authorized
            if authorized["outcome"] == "dispatch_authorized":
                if not int(grant["issued_mono_ns"]) <= self.clock() < int(grant["expires_mono_ns"]):
                    raise RestoreRefused("GRANT_EXPIRED", transaction_id=tx)
                try:
                    dispatch(authorized)
                except (OSError, RuntimeError, KeyboardInterrupt) as error:
                    raise RestoreRefused("OUTCOME_UNKNOWN", outcome="unknown", transaction_id=tx) from error
            try:
                evidence = readback(authorized)
                if evidence is not None:
                    self.client.restore_schemas["artifact"].validate(evidence)
            except (OSError, RuntimeError, ValueError, ValidationError) as error:
                raise RestoreRefused("DISPATCH_PENDING", outcome="held", transaction_id=tx) from error
            if evidence is None:
                raise RestoreRefused("DISPATCH_PENDING", outcome="held", transaction_id=tx)
            try:
                settled = self._call("restore-settle", {"restore_id": restore_id, "evidence_ref": evidence})
            except RestoreRefused as error:
                if error.reply["code"] != "CUSTODY_UNPROVED":
                    raise
                # Tools rejected the evidence while the original dispatch still owns the slot.
                raise RestoreRefused("CUSTODY_UNPROVED", outcome="held", transaction_id=tx) from error
            self._bound_to_fence(settled, fence)
            if (settled["grant"] != grant or settled["dispatch_transaction_id"] != tx
                    or selected(settled, CHANNEL) != body):
                raise RestoreRefused("TRANSACTION_ID_CONFLICT", transaction_id=tx)
            return settled

    @staticmethod
    def _bound_to_fence(state, fence):
        if selected(state, FENCE) != selected(fence, FENCE):
            raise RestoreRefused("GRANT_MISMATCH")

    def retire(self, grant, witness):
        self.client.validate_grant(grant)
        self._check_witness(witness, grant)
        reply = self._call("release", witness)
        return verify_release(self.client.contract, reply, grant, witness, self.client.tools_key)
