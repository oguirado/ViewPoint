"""MAIN client for Tools' QEMU desk custody socket.

The owner journals each transaction before sending. On startup it can replay
the journal using only its provisioned configuration. A claim still requires
the Tools desk launch fence before spawn or input.
"""

from contextlib import ExitStack
import os
from pathlib import Path
import re
import stat
import time

from cryptography.exceptions import InvalidSignature
from jsonschema import Draft202012Validator, ValidationError, validators
from referencing import Registry, Resource

from fc_boot import (BINDING, BOOT_ID, WITNESS_BINDING, RuntimeFailure, canonical, decode, digest,
                     hash_bytes, selected, sync_directory, verify_release, verify_signature, write_record)
from fc_boot_owner import MAX_FRAME, OWNER, RETRY_CODES, OutcomeUnknown, SameUserTools, owned, private_read


# Tools commit 99248553f25c242c1fa7eeaafb12214694030d5c, vp_fc_wire.py.
SCHEMAS = {
    "boot_request": ("", "76b1f330cbc7388b91397dd0e140b2d5704bc40b750960dc2e9c892e53e68d25"),
    "capsule_profile": ("", "715b20391482a0056af83b21e2a93cbe5b678549c4ab78a5330a7494a6acfc16"),
    "admission_grant": ("qemu-v1", "a6fe2786186949069048a65399cd4308628cba70e552a72566af7de38051a950"),
    "admission_request": ("qemu-v1", "692e185e20a70a65ef40e84eaa22b16ea389a07dcf42a7608c5989d5718c93cf"),
    "reap_witness": ("qemu-v1", "5426bd1a9ce6c4464de5e094e0039f1cd8ba0a12f3dbdde66f1500b333f3eab8"),
    "release_receipt": ("qemu-v1", "59f3d9b1bdabd1ef8220a148b40ef8ce8b937038b656ec39e3224d80b5ad48c5"),
}
TRANSACTION_ID = re.compile(r"[0-9a-f]{32}")
REFUSAL_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,79}")
UNSETTLED = RETRY_CODES | {"FCBOOTL_UNAVAILABLE", "GRANT_INVALID", "GRANT_MISMATCH"}
CLEANUP_OPERATIONS = {"release", "tombstone", "desk-release"}
JOURNAL_LIMIT = 3 * MAX_FRAME


def early_fence_transaction(grant):
    return hash_bytes(canonical(["desk-early-fence", grant["admission_request_id"]]))[:32]


class DeskContract:
    """Read the pinned successor without changing the Firecracker freeze."""

    def __init__(self, schema_root):
        schemas = {}
        for name, (directory, expected) in SCHEMAS.items():
            raw = (Path(schema_root) / directory / f"{name}.schema.json").read_bytes()
            if hash_bytes(raw) != expected:
                raise ValueError(f"Tools desk schema pin differs: {name}")
            schemas[name] = decode(raw)
        # REL3 and the desk launch fence add operation-specific variants outside the frozen QEMU bundle.
        tx_field = {"type": "string", "pattern": r"^[0-9a-f]{32}\Z"}
        properties = {**schemas["release_receipt"]["properties"],
                      "backend": {"const": "qemu"},
                      "release_basis": {"const": "unclaimed_withdrawn"},
                      "transaction_id": tx_field}
        withdrawal = {"type": "object", "properties": properties, "required": list(properties),
                      "additionalProperties": False}
        grant_props = schemas["admission_grant"]["properties"]
        receipt_id = schemas["release_receipt"]["properties"]["receipt_id"]
        signer_schema = schemas["release_receipt"]["properties"]["signer"]
        id_schema = grant_props["principal_id"]
        sha_schema = grant_props["profile_sha256"]
        dec_ns = grant_props["issued_mono_ns"]
        art_ref = grant_props["receipt_ref"]
        dev_id = {"type": "string", "pattern": r"^(0|[1-9][0-9]{0,19})\Z", "maxLength": 20}
        ino_id = {"type": "string", "pattern": r"^[1-9][0-9]{0,19}\Z", "maxLength": 20}
        cpath = {"type": "string", "pattern": r"^/[^\u0000\r\n]+\Z", "maxLength": 4096}

        def obj(props):
            return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

        intent_receipt = obj({
            "schema": {"const": "vp.desk_launch_intent_receipt/v1"},
            **selected(grant_props, ("host_id", "boot_id", *BINDING, "principal_id", "profile_sha256",
                                     "ram_reservation_bytes", "expires_mono_ns", "receipt_ref")),
            "backend": {"const": "qemu"},
            "boot_owner": id_schema,
            "create_request_sha256": sha_schema,
            "transaction_id": tx_field,
            "launch_token": tx_field,
            "begun_mono_ns": dec_ns,
            "receipt_id": receipt_id,
            "signer": signer_schema,
        })
        launch_receipt = obj({
            "schema": {"const": "vp.desk_launch_receipt/v1"},
            **selected(grant_props, ("host_id", "boot_id", *BINDING, "principal_id", "profile_sha256",
                                     "ram_reservation_bytes", "receipt_ref")),
            "backend": {"const": "qemu"},
            "boot_owner": id_schema,
            "transaction_id": tx_field,
            "intent_transaction_id": tx_field,
            "launch_token": tx_field,
            "launch_ref": art_ref,
            "incarnation": id_schema,
            "vm_pid": {"type": "integer", "minimum": 2, "maximum": 2147483647},
            "vm_start_ticks": ino_id,
            "members": {"type": "array", "minItems": 2, "items": obj({
                "pid": {"type": "integer", "minimum": 2, "maximum": 2147483647},
                "role": {"enum": ["runtime", "supervisor", "helper"]},
                "start_ticks": ino_id,
            })},
            "scope": obj({"path": cpath, "device": dev_id, "inode": ino_id, "invocation_id": id_schema}),
            "endpoints": {"type": "array", "minItems": 3, "items": obj({
                "name": {"type": "string", "minLength": 1, "maxLength": 255},
                "path": cpath,
                "role": {"enum": ["control", "guest_ready", "xpra", "helper"]},
                "device": dev_id,
                "inode": ino_id,
            })},
            "registered_mono_ns": dec_ns,
            "receipt_id": receipt_id,
            "signer": signer_schema,
        })
        registry = Registry().with_resources(
            (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
        )
        strict = validators.extend(
            Draft202012Validator,
            type_checker=Draft202012Validator.TYPE_CHECKER.redefine(
                "integer", lambda _, value: type(value) is int
            ),
        )
        self.schemas = {name: strict(schema, registry=registry) for name, schema in schemas.items()}
        self.schemas["desk_release_receipt"] = strict(withdrawal, registry=registry)
        self.schemas["desk_launch_intent_receipt"] = strict(intent_receipt, registry=registry)
        self.schemas["desk_launch_receipt"] = strict(launch_receipt, registry=registry)

    def validate(self, name, value):
        self.schemas[name].validate(value)
        return value


class DeskRefusal(ValueError):
    def __init__(self, code, transaction_id, recovery=None):
        super().__init__(code)
        self.transaction_id = transaction_id
        correlated = isinstance(transaction_id, str) and TRANSACTION_ID.fullmatch(transaction_id)
        if recovery is not None:
            argv = list(recovery)
            if correlated:
                argv.extend(["--desk-transaction", transaction_id])
        else:
            argv = ["vp-tools", "events", "--json"]
            if correlated:
                argv.extend(["--transaction", transaction_id])
        retry_after = 1 if code in {"OWNER_BUSY", "SERVER_BUSY", "FCBOOTL_UNAVAILABLE"} else None
        self.reply = {
            "code": code,
            "reason": code.lower(),
            "retry_after": retry_after,
            "retry_on": None if retry_after is not None else "owner_or_tools_evidence_changed",
            "next_command": {"argv": argv, "scope": "current_lane"},
        }


class DeskCustody(SameUserTools):
    """Verify Tools-signed grants and debits and correlate the claim readback."""

    def __init__(self, contract, path, *, host_id, tools_key, main_key, journal_root,
                 clock=time.monotonic_ns, recovery=None):
        if path is None:
            raise ValueError("a provisioned Tools desk socket is required")
        super().__init__(contract, path)
        self.host_id = host_id
        self.tools_key = tools_key
        self.main_key = main_key
        self.clock = clock
        self.recovery = recovery
        self.root = Path(journal_root)
        info = self.root.lstat()
        if (self.root.resolve(strict=True) != self.root or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise PermissionError("a canonical private desk journal root is required")
        self.journal = self.root / "desk-tools.json"
        self.cleanup = self.root / "desk-tools-cleanup.json"

    def _refusal(self, code, transaction_id):
        return DeskRefusal(code, transaction_id, self.recovery)

    def _load(self, path):
        try:
            record = decode(private_read(path, limit=JOURNAL_LIMIT))
        except FileNotFoundError:
            return None
        if (not isinstance(record, dict) or set(record) != {"socket", "request", "args", "settled"}
                or record["socket"] != str(self.path) or type(record["settled"]) is not bool):
            raise ValueError("invalid desk journal or mismatched Tools socket")
        request = record["request"]
        if (not isinstance(request, dict) or set(request) != {"op", "body", "transaction_id"}
                or not isinstance(request["op"], str) or request["op"] not in self._OPERATIONS
                or not isinstance(request["body"], dict)
                or not isinstance(request["transaction_id"], str)
                or not TRANSACTION_ID.fullmatch(request["transaction_id"])
                or (path == self.cleanup and request["op"] not in CLEANUP_OPERATIONS)
                or not isinstance(record["args"], list)
                or len(record["args"]) != self._OPERATIONS[request["op"]][1]):
            raise ValueError("invalid desk journal transaction")
        return record

    def has_admission(self, admission_id):
        """Look for private wire evidence, including a reply lost before the owner saved it."""
        for path in (self.journal, self.cleanup):
            record = self._load(path)
            if record is None:
                continue
            request = record["request"]
            if request["op"] == "grant":
                if request["transaction_id"] == admission_id:
                    return True
            elif record["args"][0]["admission_request_id"] == admission_id:
                return True
        return False

    def journaled_transaction(self, op, transaction_id):
        record = self._load(self.journal)
        return (record is not None and record["request"]["op"] == op
                and record["request"]["transaction_id"] == transaction_id)

    def replay_pending(self, transaction_id=None, *, authorize_request=None):
        """Recover the last transaction after restart without caller-supplied arguments.

        Keep the last settled request until the next transaction so a crash
        between local settlement and return can still retrieve the result.
        An incomplete cleanup takes precedence over the admission it may
        retire. Replay always goes through Tools for correlation and readback.
        The owner guard verifies the original attempt before a replay is sent.
        """
        return self._transaction(transaction_id=transaction_id, authorize_request=authorize_request)

    def _transaction(self, op=None, transaction_id=None, *args, authorize_request=None):
        if transaction_id is not None and (not isinstance(transaction_id, str)
                                           or not TRANSACTION_ID.fullmatch(transaction_id)):
            raise self._refusal("INVALID_REQUEST", transaction_id)
        with ExitStack() as stack:
            try:
                stack.enter_context(owned(self.root))
                primary = self._load(self.journal)
                cleanup = self._load(self.cleanup)
            except BlockingIOError as error:
                raise self._refusal("OWNER_BUSY", transaction_id) from error
            except (OSError, ValueError, RecursionError) as error:
                raise self._refusal("JOURNAL_UNAVAILABLE", transaction_id) from error
            primary_id = primary["request"]["transaction_id"] if primary else None
            cleanup_id = cleanup["request"]["transaction_id"] if cleanup else None
            primary_open = primary is not None and not primary["settled"]
            cleanup_open = cleanup is not None and not cleanup["settled"]
            # Independent retirement must be possible while an admission reply
            # cannot be authenticated. Keep both original transactions replayable.
            use_cleanup = (
                op == "desk-release"
                or (op is None and transaction_id is not None and transaction_id == cleanup_id
                    and (transaction_id != primary_id or cleanup["request"]["op"] == "desk-release"))
                or (op is None and transaction_id is None and
                    (cleanup_open or (cleanup is not None and cleanup_id == primary_id
                                      and cleanup["request"]["op"] == "desk-release")))
                or (op in CLEANUP_OPERATIONS and transaction_id != primary_id
                    and (cleanup_open or (primary_open and primary["request"]["op"] not in CLEANUP_OPERATIONS)))
            )
            path, previous = (self.cleanup, cleanup) if use_cleanup else (self.journal, primary)
            if op is None:
                if transaction_id is not None and (previous is None
                        or previous["request"]["transaction_id"] != transaction_id):
                    raise self._refusal("INVALID_REQUEST", transaction_id)
                if previous is None:
                    return None
                op = previous["request"]["op"]
                transaction_id = previous["request"]["transaction_id"]
                args = previous["args"]
            if use_cleanup and op not in CLEANUP_OPERATIONS:
                raise self._refusal("TRANSACTION_ID_CONFLICT", transaction_id)
            if not use_cleanup and cleanup_open and transaction_id != primary_id:
                raise self._refusal("OUTCOME_UNKNOWN", cleanup_id)
            record = None

            def send(body):
                nonlocal record
                request = {"op": op, "body": body, "transaction_id": transaction_id}
                if len(canonical(request)) + 1 > MAX_FRAME:
                    raise self._refusal("INVALID_REQUEST", transaction_id)
                entry = {"socket": str(self.path), "request": request, "args": list(args), "settled": False}
                if len(canonical(entry)) + 1 > JOURNAL_LIMIT:
                    raise self._refusal("INVALID_REQUEST", transaction_id)
                if authorize_request is not None:
                    authorize_request(request, args)
                try:
                    if previous is not None and previous["request"]["transaction_id"] == transaction_id:
                        if canonical({**previous, "settled": False}) != canonical(entry):
                            raise self._refusal("TRANSACTION_ID_CONFLICT", transaction_id)
                        sync_directory(self.root)
                        record = previous
                    else:
                        if previous is not None and not previous["settled"]:
                            raise self._refusal("OUTCOME_UNKNOWN", previous["request"]["transaction_id"])
                        write_record(path, entry, replace=True)
                        record = entry
                except OSError as error:
                    raise self._refusal("JOURNAL_UNAVAILABLE", transaction_id) from error
                return self._request(op, body, transaction_id)

            def settle():
                if record is not None and not record["settled"]:
                    try:
                        write_record(path, {**record, "settled": True}, replace=True)
                    except OSError as error:
                        raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error

            try:
                operation, _ = self._OPERATIONS[op]
                result = operation(self, send, transaction_id, *args)
            except DeskRefusal as refusal:
                code = refusal.reply["code"]
                replay_held = (op == "grant" and code == "DESK_ADMISSION_HELD"
                               and previous is not None and not previous["settled"]
                               and previous["request"]["transaction_id"] == transaction_id)
                if "retirement" in refusal.reply and record is not None and record["settled"]:
                    try:
                        write_record(path, {**record, "settled": False}, replace=True)
                    except OSError as error:
                        raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
                # REL3 can report HOLD when replaying a previously committed grant.
                # Keep that wire record available until its original outcome is known.
                elif not replay_held and code not in UNSETTLED and "retirement" not in refusal.reply:
                    settle()
                raise
            if use_cleanup and primary_open and op != "desk-release":
                admission = primary["request"]
                grant = args[0]
                if ((admission["op"] == "grant" and admission["body"]["request_id"] == grant["admission_request_id"]
                     and admission["body"]["profile_sha256"] == grant["profile_sha256"])
                        or (admission["op"] in {"claim", "begin_desk_launch", "register_desk_launch"}
                            and primary["args"][0] == grant)):
                    # Publish the debit as the primary replay target only
                    # after Tools has signed retirement of this exact charge.
                    try:
                        write_record(self.journal, {**record, "settled": True}, replace=True)
                    except OSError as error:
                        raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
            settle()
            return result

    def _validate_reply(self, reply, request):
        op = request["op"]
        if isinstance(reply, dict) and "code" in reply:
            return super()._validate_reply(reply, request)
        if op == "desk-release":
            self.contract.validate("desk_release_receipt", reply)
            if reply["transaction_id"] != request["transaction_id"]:
                raise ValueError("uncorrelated Tools desk withdrawal")
            return
        if op == "begin_desk_launch":
            self.contract.validate("desk_launch_intent_receipt", reply)
            if reply["transaction_id"] != request["transaction_id"]:
                raise ValueError("uncorrelated Tools desk launch intent")
            return
        if op == "register_desk_launch":
            self.contract.validate("desk_launch_receipt", reply)
            if (reply["transaction_id"] != request["transaction_id"]
                    or reply["launch_token"] != request["body"]["launch_token"]
                    or reply["launch_ref"] != request["body"]["launch_ref"]):
                raise ValueError("uncorrelated Tools desk launch receipt")
            return
        return super()._validate_reply(reply, request)

    def _request(self, op, body, transaction_id):
        if not isinstance(transaction_id, str) or not TRANSACTION_ID.fullmatch(transaction_id):
            raise self._refusal("INVALID_REQUEST", transaction_id)
        request = {"op": op, "body": body, "transaction_id": transaction_id}
        frame = canonical(request) + b"\n"
        if len(frame) > MAX_FRAME:
            raise self._refusal("INVALID_REQUEST", transaction_id)
        try:
            info = self.path.lstat()
            if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600):
                raise PermissionError("Tools desk socket must be UID-owned mode 0600")
            reply = self._exchange(frame, request)
        except OutcomeUnknown as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        except OSError as error:
            raise self._refusal("FCBOOTL_UNAVAILABLE", transaction_id) from error
        if "code" in reply:
            code = reply["code"]
            raise self._refusal(code if REFUSAL_CODE.fullmatch(code) else "OUTCOME_UNKNOWN", transaction_id)
        return reply

    def reserve(self, profile, profile_sha256, transaction_id, *, authorize_request=None):
        return self._transaction("grant", transaction_id, profile, profile_sha256,
                                 authorize_request=authorize_request)

    def admission_body(self, profile, profile_sha256, transaction_id):
        try:
            self.contract.validate("capsule_profile", profile)
            if (profile["backend"] != "qemu" or profile["class"] != "desk"
                    or profile["trust_class"] != "operator_owned" or not profile["credential_free"]
                    or digest(profile) != profile_sha256):
                raise ValueError("desk profile differs from the requested pin or trust policy")
            return self.contract.validate("admission_request", {
                "schema": "vp.admission_request/v1",
                "request_id": transaction_id,
                "host_id": self.host_id,
                "boot_id": BOOT_ID.read_text(encoding="ascii").strip(),
                "principal_id": OWNER,
                "backend": "qemu",
                "profile_sha256": profile_sha256,
                "profile": profile,
                "requested_ram_bytes": profile["resources"]["memory_max_bytes"],
            })
        except (OSError, ValueError, ValidationError) as error:
            raise self._refusal("INVALID_REQUEST", transaction_id) from error
    def _reserve(self, send, transaction_id, profile, profile_sha256):
        body = self.admission_body(profile, profile_sha256, transaction_id)
        grant = send(body)
        self._verify_grant(grant, transaction_id)
        if (grant["priority_class"] != profile["priority_class"]
                or grant["ram_reservation_bytes"] < body["requested_ram_bytes"]):
            raise self._refusal("GRANT_MISMATCH", transaction_id)
        self._require_fresh(grant, transaction_id)
        return grant

    def _verify_grant(self, grant, transaction_id):
        try:
            self.contract.validate("admission_grant", grant)
            verify_signature(grant, *self.tools_key)
            if ((grant["host_id"], grant["boot_id"], grant["principal_id"], grant["backend"])
                    != (self.host_id, BOOT_ID.read_text(encoding="ascii").strip(), OWNER, "qemu")
                    or int(grant["issued_mono_ns"]) >= int(grant["expires_mono_ns"])):
                raise ValueError("grant does not bind the local QEMU owner")
        except (OSError, ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("GRANT_INVALID", transaction_id) from error

    def _require_fresh(self, grant, transaction_id, *, claim=None):
        now = self.clock()
        if now < int(grant["issued_mono_ns"]):
            raise self._refusal("GRANT_INVALID", transaction_id)
        if now >= int(grant["expires_mono_ns"]):
            refusal = self._refusal("GRANT_EXPIRED", transaction_id)
            refusal.reply["retirement"] = {"grant": grant, "claim": claim}
            raise refusal

    def claim(self, grant, profile, transaction_id):
        return self._transaction("claim", transaction_id, grant, profile)

    def _claim(self, send, transaction_id, grant, profile):
        self._verify_grant(grant, transaction_id)
        try:
            create = self.contract.validate("boot_request", {
                "schema": "vp.boot_request/v1", "op": "create", "request_id": grant["attempt_id"],
                "grant": grant, "profile": profile,
            })
            if digest(profile) != grant["profile_sha256"]:
                raise ValueError("profile differs from the signed grant")
        except (ValueError, ValidationError) as error:
            raise self._refusal("INVALID_REQUEST", transaction_id) from error
        body = {**selected(grant, ("host_id", "boot_id", *BINDING)), "boot_owner": OWNER,
                "create_request_sha256": digest(create)}
        reply = send(body)
        if reply["expires_mono_ns"] != grant["expires_mono_ns"]:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id)
        self._require_fresh(grant, transaction_id, claim=reply)
        if reply["outcome"] != "claimed":
            raise self._refusal("GRANT_UNAVAILABLE", transaction_id)
        return create, reply

    def release(self, grant, witness, transaction_id):
        return self._transaction("release", transaction_id, grant, witness)

    def _release(self, send, transaction_id, grant, witness):
        self._verify_grant(grant, transaction_id)
        try:
            self.contract.validate("reap_witness", witness)
            verify_signature(witness, *self.main_key)
            if selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING):
                raise ValueError("witness does not bind this attempt")
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("WITNESS_INVALID", transaction_id) from error
        reply = send(witness)
        try:
            return verify_release(self.contract, reply, grant, witness, self.tools_key)
        except (ValueError, ValidationError, InvalidSignature, RuntimeFailure) as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error

    def fence_unclaimed(self, grant, transaction_id):
        """Ask Tools for a signed debit backed by an unclaimed reservation fence."""
        return self._transaction("tombstone", transaction_id, grant)

    def _fence_unclaimed(self, send, transaction_id, grant):
        self._verify_grant(grant, transaction_id)
        body = selected(grant, ("host_id", "boot_id", *BINDING))
        return self.verify_unclaimed(send(body), grant, transaction_id)

    def verify_unclaimed(self, receipt, grant, transaction_id):
        try:
            self.contract.validate("release_receipt", receipt)
            verify_signature(receipt, *self.tools_key)
            earliest = ("issued_mono_ns" if transaction_id == early_fence_transaction(grant)
                        else "expires_mono_ns")
            if (selected(receipt, WITNESS_BINDING) != selected(grant, WITNESS_BINDING)
                    or receipt["disposition"] != "released"
                    or receipt["release_basis"] != "unclaimed_fenced"
                    or receipt["ram_released_bytes"] != grant["ram_reservation_bytes"]
                    or int(receipt["released_mono_ns"]) < int(grant[earliest])
                    or receipt["prior_admission_receipt_ref"] != grant["receipt_ref"]):
                raise ValueError("receipt does not settle this unclaimed reservation")
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        return receipt

    def withdraw_unclaimed(self, grant):
        """REL3 locates the original grant by peer and the grant's wire transaction."""
        return self._transaction("desk-release", grant["admission_request_id"], grant)

    def _withdraw_unclaimed(self, send, transaction_id, grant):
        self._verify_grant(grant, transaction_id)
        if transaction_id != grant["admission_request_id"]:
            raise self._refusal("INVALID_REQUEST", transaction_id)
        return self.verify_withdrawal(send({}), grant)

    def verify_withdrawal(self, receipt, grant):
        transaction_id = grant["admission_request_id"]
        try:
            self.contract.validate("desk_release_receipt", receipt)
            verify_signature(receipt, *self.tools_key)
            if (selected(receipt, WITNESS_BINDING) != selected(grant, WITNESS_BINDING)
                    or receipt["transaction_id"] != transaction_id
                    or receipt["disposition"] != "released"
                    or receipt["ram_released_bytes"] != grant["ram_reservation_bytes"]
                    or receipt["prior_admission_receipt_ref"] != grant["receipt_ref"]
                    or not int(grant["issued_mono_ns"]) <= int(receipt["released_mono_ns"])
                    < int(grant["expires_mono_ns"])):
                raise ValueError("receipt does not settle this desk withdrawal")
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        return receipt

    def begin_desk_launch(self, grant, create, transaction_id):
        """Request and verify a durable Tools begin_desk_launch authorization receipt."""
        return self._transaction("begin_desk_launch", transaction_id, grant, create)

    def _begin_desk_launch(self, send, transaction_id, grant, create):
        self._verify_grant(grant, transaction_id)
        try:
            self.contract.validate("boot_request", create)
            if create.get("grant") != grant:
                raise ValueError("boot_request does not bind the signed grant")
        except (ValueError, ValidationError) as error:
            raise self._refusal("INVALID_REQUEST", transaction_id) from error
        create_sha = digest(create)
        body = {
            **selected(grant, ("host_id", "boot_id", *BINDING, "principal_id", "receipt_ref")),
            "boot_owner": OWNER,
            "create_request_sha256": create_sha,
        }
        receipt = send(body)
        return self.verify_launch_intent(receipt, grant, create_sha, transaction_id)

    def verify_launch_intent(self, receipt, grant, create_sha, transaction_id, *, require_fresh=True):
        try:
            self.contract.validate("desk_launch_intent_receipt", receipt)
            verify_signature(receipt, *self.tools_key)
            fields = ("host_id", "boot_id", *BINDING, "principal_id", "profile_sha256",
                      "ram_reservation_bytes", "receipt_ref")
            if (selected(receipt, fields) != selected(grant, fields)
                    or receipt["boot_owner"] != OWNER
                    or receipt["create_request_sha256"] != create_sha
                    or (transaction_id is not None and receipt["transaction_id"] != transaction_id)
                    or not int(grant["issued_mono_ns"]) <= int(receipt["begun_mono_ns"])
                    < int(receipt["expires_mono_ns"]) <= int(grant["expires_mono_ns"])):
                raise ValueError("launch intent receipt does not bind the claimed grant")
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        if require_fresh:
            self._require_fresh(grant, transaction_id)
            now = self.clock()
            if now < int(receipt["begun_mono_ns"]):
                raise self._refusal("GRANT_INVALID", transaction_id)
            if now >= int(receipt["expires_mono_ns"]):
                raise self._refusal("DESK_LAUNCH_INTENT_EXPIRED", transaction_id)
        return receipt

    def require_launch_intent(self, receipt, grant, claim, transaction_id=None, *, require_fresh=True):
        """Require an authenticated, attempt-bound launch intent receipt before spawn."""
        if not isinstance(receipt, dict):
            raise self._refusal("DESK_LAUNCH_INTENT_REQUIRED", transaction_id)
        tx_id = receipt.get("transaction_id") if transaction_id is None else transaction_id
        if not isinstance(tx_id, str) or not TRANSACTION_ID.fullmatch(tx_id):
            raise self._refusal("DESK_LAUNCH_INTENT_INVALID", transaction_id)
        try:
            verified = self.verify_launch_intent(
                receipt, grant, claim["create_request_sha256"], tx_id, require_fresh=require_fresh
            )
        except DeskRefusal as error:
            if error.reply["code"] in {"GRANT_EXPIRED", "DESK_LAUNCH_INTENT_EXPIRED"}:
                raise
            raise self._refusal("DESK_LAUNCH_INTENT_INVALID", tx_id) from error
        return verified

    def register_desk_launch(self, grant, launch_token, launch_ref, transaction_id, *,
                             intent_transaction_id=None, expected_inventory=None):
        """Register observed desk ownership with Tools and verify the signed launch receipt."""
        receipt = self._transaction("register_desk_launch", transaction_id, grant, launch_token, launch_ref)
        return self._verify_launch_receipt_inventory(
            receipt, transaction_id,
            intent_transaction_id=intent_transaction_id,
            expected_inventory=expected_inventory,
        )

    def _register_desk_launch(self, send, transaction_id, grant, launch_token, launch_ref):
        self._verify_grant(grant, transaction_id)
        if (not isinstance(launch_token, str) or not TRANSACTION_ID.fullmatch(launch_token)
                or not isinstance(launch_ref, dict) or set(launch_ref) != {"id", "sha256"}):
            raise self._refusal("INVALID_REQUEST", transaction_id)
        body = {
            **selected(grant, ("host_id", "boot_id", *BINDING, "principal_id")),
            "boot_owner": OWNER,
            "launch_token": launch_token,
            "launch_ref": launch_ref,
        }
        receipt = send(body)
        return self.verify_launch_receipt(receipt, grant, launch_token, launch_ref, transaction_id)

    def _verify_launch_receipt_inventory(self, receipt, transaction_id, *,
                                         intent_transaction_id=None, expected_inventory=None):
        try:
            if intent_transaction_id is not None and receipt.get("intent_transaction_id") != intent_transaction_id:
                raise ValueError("launch receipt intent_transaction_id mismatch")
            if isinstance(expected_inventory, dict):
                if receipt.get("incarnation") != expected_inventory.get("incarnation"):
                    raise ValueError("launch receipt incarnation mismatch")
                if receipt.get("scope") != expected_inventory.get("scope"):
                    raise ValueError("launch receipt scope mismatch")
                rt_members = [m for m in expected_inventory.get("members", ()) if m.get("role") == "runtime"]
                if (len(rt_members) != 1
                        or receipt.get("vm_pid") != rt_members[0].get("pid")
                        or receipt.get("vm_start_ticks") != rt_members[0].get("start_ticks")):
                    raise ValueError("launch receipt runtime VM identity mismatch")
        except ValueError as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        return receipt

    def verify_launch_receipt(self, receipt, grant, launch_token, launch_ref, transaction_id):
        try:
            self.contract.validate("desk_launch_receipt", receipt)
            verify_signature(receipt, *self.tools_key)
            fields = ("host_id", "boot_id", *BINDING, "principal_id", "profile_sha256",
                      "ram_reservation_bytes", "receipt_ref")
            if (selected(receipt, fields) != selected(grant, fields)
                    or receipt["boot_owner"] != OWNER
                    or receipt["transaction_id"] != transaction_id
                    or receipt["launch_token"] != launch_token
                    or receipt["launch_ref"] != launch_ref
                    or not int(grant["issued_mono_ns"]) <= int(receipt["registered_mono_ns"]) < int(grant["expires_mono_ns"])):
                raise ValueError("launch receipt does not bind the claimed grant and launch reference")
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise self._refusal("OUTCOME_UNKNOWN", transaction_id) from error
        return receipt

    _OPERATIONS = {"grant": (_reserve, 2), "claim": (_claim, 2),
                   "begin_desk_launch": (_begin_desk_launch, 2),
                   "register_desk_launch": (_register_desk_launch, 3),
                   "release": (_release, 2), "tombstone": (_fence_unclaimed, 1), "desk-release": (_withdraw_unclaimed, 1)}
