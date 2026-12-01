"""The MAIN boot owner and same-user client for the frozen Tools service."""

import argparse
import base64
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import stat
import struct
import subprocess
import sys
import time
from types import ModuleType

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key
from jsonschema import ValidationError

from fc_boot import (BATCH_IMAGE_NAME, BATCH_INPUTS, BINDING, BOOT_ID, Boot, Contract, GRANT_BINDING,
                     IsolationUnverified, Refusal, RuntimeFailure, UnsupportedProfile, WITNESS_BINDING,
                     canonical, claim_matches, decode, digest, hash_bytes, make_witness, reject, selected,
                     signing_bytes, sync_directory, verify_release, verify_signature, write_record)

OWNER = "local-user"
OWNER_SLICE = "newton-ia.slice"
R7_ARMS = ("n1", "a1", "a2")
TOOLS_SOCKET = "TOOLS_SOCKET"
PENDING_TOOLS = "pending-tools.json"
MAX_FRAME = 256 * 1024
EXCHANGE_TIMEOUT = 5
MAX_ATTEMPTS = 3
OPERATIONS = {"grant", "claim", "release", "paired-open", "paired-draw", "paired-close", "tombstone"}
RECONCILE_CODES = {"REPLAY_SUPERSEDED", "TRANSACTION_ID_CONFLICT"}
RETRY_CODES = {"OUTCOME_UNKNOWN", "SERVER_BUSY"}
EARLY_BUSY = {"outcome": "refused", "code": "SERVER_BUSY"}
OWNER_ERRORS = (OSError, ValueError, KeyError, ValidationError, InvalidSignature, RuntimeFailure,
                subprocess.SubprocessError)
TOOLS_REFUSALS = {
    "OWNERSHIP_REFUSED": ("Tools refused the profile or owner under its Tier 1 registry",
                          "after local validation and registration of the approved profile"),
    "INVALID_REQUEST": ("Tools rejected the request schema or profile digest binding",
                        "after validating a corrected request"),
    "STALE_EPOCH": ("The request epoch is stale for this Tools lease",
                    "after obtaining a fresh authorized grant"),
    "TRANSACTION_ID_CONFLICT": ("Tools already recorded this transaction ID for a different request",
                                "after reconciling the original transaction"),
    "REPLAY_SUPERSEDED": ("The original Tools transaction can no longer authorize this operation",
                          "after reconciling the original attempt"),
    "WITNESS_INVALID": ("Tools rejected the signature on the MAIN reap witness",
                        "after reconciling the claim with its authenticated witness"),
    "GRANT_EXPIRED": ("The grant no longer authorizes a launch",
                      "after obtaining a fresh authorized grant"),
    "GRANT_MISMATCH": ("The grant or request does not bind the current host, boot, owner and approved profile",
                       "after validating the request and obtaining a matching authorized grant"),
    "CUSTODY_UNPROVED": ("Tools retained the charge because runtime retirement is unproved",
                         "after Tools can verify the original reap witness"),
    "TOOLS_NAMESPACE_MISMATCH": ("The lane owner and Tools socket peer lack proven shared user and network namespaces",
                                 "after the registered owner and Tools share the custody namespaces"),
}


class OutcomeUnknown(Exception):
    """Tools may have committed the pending operation."""

    def __init__(self, transaction_id, recovery=None):
        self.reply = {"outcome": "unknown", "code": "OUTCOME_UNKNOWN", "transaction_id": transaction_id}
        if recovery is not None:
            self.reply.update(retirement=recovery["code"], recovery_required=True)
            if "cause" in recovery:
                self.reply["cause"] = recovery["cause"]
        super().__init__("OUTCOME_UNKNOWN")


class ReconciliationRequired(Exception):
    """A definitive response fenced the transaction and its journal."""

    def __init__(self, reply):
        self.reply = reply
        super().__init__(reply["code"])


class LiveRunHeld(Refusal):
    def __init__(self, reason, next_command):
        super().__init__("HOLD")
        self.action = {"reason": reason, "retry_after": None, "next_command": next_command}
class ToolsRefusal(Refusal):
    def __init__(self, reply, next_command):
        code = reply["code"]
        super().__init__(code)
        reason, retry_after = TOOLS_REFUSALS.get(
            code, ("Tools refused this operation", "after diagnosing the refusal and confirming authorization"))
        self.action = {"reason": reason, "retry_after": retry_after, "next_command": next_command}
        self.reply = {**reply, **self.action}


def fcbootl_command(*args):
    return shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "fcbootl", *args])


class LiveBusy(Refusal):
    def __init__(self, path, reason):
        super().__init__("LIVE_LINES_BUSY")
        self.action = {
            "reason": reason,
            "retry_after": 1,  # Seconds before polling the read-only gate.
            "next_command": fcbootl_command("--check-live-lines", str(path)),
        }


class LiveLedgerInvalid(Refusal):
    def __init__(self, path, line):
        super().__init__("LIVE_LINES_INVALID")
        self.action = {
            "reason": f"Invalid JSON object in live ledger record {line}",
            "retry_after": "after the live ledger is valid",
            "next_command": fcbootl_command("--check-live-lines", str(path)),
        }


@contextmanager
def owned(root):
    lock = root / "owner.lock"
    with os.fdopen(os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "rb") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise PermissionError("unsafe owner lock")
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def launch_owner(command):
    unit = f"mv-fcbootl-{secrets.token_hex(8)}.scope"
    # Tools owns workload RAM admission. The owner scope only limits the process.
    return subprocess.call(["systemd-run", "--user", "--scope", f"--unit={unit}",
                            f"--slice={OWNER_SLICE}", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                            "--", "taskset", "-c", "0-15", "env", "-u", "DISPLAY",
                            "-u", "WAYLAND_DISPLAY", *command])


def default_socket_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / "viewpoint-tools/fcbootl.sock"
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "viewpoint-tools/fcbootl/fcbootl.sock"


class SameUserTools:
    def __init__(self, contract, path=None):
        self.path = default_socket_path() if path is None else Path(path)
        if not self.path.is_absolute() or os.getuid() != os.geteuid():
            raise ValueError("a same-user Tools socket with an absolute path is required")
        self.contract = contract
        self.tier1 = False

    def _validate_reply(self, reply, request):
        op, body, tx = (request[field] for field in ("op", "body", "transaction_id"))
        if not isinstance(reply, dict):
            raise ValueError("invalid Tools reply")
        outcome = reply.get("outcome")
        if "code" in reply:
            if reply["code"] == "OUTCOME_UNKNOWN":
                if reply != OutcomeUnknown(tx).reply:
                    raise ValueError("uncorrelated Tools reply")
                return
            if isinstance(outcome, str) and isinstance(reply["code"], str) and reply["code"]:
                return
        elif op in {"grant", "paired-draw"}:
            self.contract.validate("admission_grant", reply)
            admission = body if op == "grant" else body["request"]
            fields = ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")
            if (reply["admission_request_id"] == admission["request_id"]
                    and selected(reply, fields) == selected(admission, fields)):
                return
        elif op in {"release", "tombstone"}:
            self.contract.validate("release_receipt", reply)
            fields = WITNESS_BINDING if op == "release" else ("host_id", "boot_id", *BINDING)
            if selected(reply, fields) == selected(body, fields):
                return
        elif op == "claim":
            expiry = reply.get("expires_mono_ns")
            if isinstance(expiry, str) and re.fullmatch("[0-9]+", expiry) and claim_matches(reply, body, expiry):
                return
        elif outcome in ("closing", "closed", "open"):
            if op == "paired-open" and reply == {"outcome": outcome, "reservation": body}:
                return
            if op == "paired-close" and outcome != "open" and reply == {"outcome": outcome, **body}:
                return
        raise ValueError("invalid or uncorrelated Tools reply")

    def _exchange(self, frame, request):
        may_have_sent = False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
                deadline = time.monotonic() + EXCHANGE_TIMEOUT
                channel.settimeout(EXCHANGE_TIMEOUT)
                channel.connect(str(self.path))
                pid, uid, _ = struct.unpack("iII", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != os.getuid():
                    raise PermissionError("TOOLS_PEER_MISMATCH")
                if self.tier1 and self._lane_admission(request) and not self._shared_custody_namespaces(pid):
                    return {"outcome": "refused", "code": "TOOLS_NAMESPACE_MISMATCH"}
                self._set_remaining_timeout(channel, deadline)
                may_have_sent = True
                try:
                    channel.sendall(frame)
                    send_failed = False
                except OSError:
                    # A saturated service can refuse and close before reading the request.
                    send_failed = True
                raw = bytearray()
                while True:
                    self._set_remaining_timeout(channel, deadline)
                    chunk = channel.recv(min(65536, MAX_FRAME + 1 - len(raw)))
                    if not chunk:
                        break
                    if len(raw) + len(chunk) > MAX_FRAME or raw.endswith(b"\n") or b"\n" in chunk[:-1]:
                        raise ValueError("invalid Tools reply frame")
                    raw.extend(chunk)
                if not raw.endswith(b"\n"):
                    raise ValueError("invalid Tools reply frame")
                reply = decode(raw[:-1])
                canonical(reply)
                if send_failed and reply != EARLY_BUSY:
                    raise ValueError("no definitive early Tools busy reply")
                self._validate_reply(reply, request)
                return reply
        except (OSError, ValueError, ValidationError, KeyError, RecursionError) as error:
            if may_have_sent:
                raise OutcomeUnknown(request["transaction_id"]) from error
            raise

    @staticmethod
    def _lane_admission(request):
        op, body = request["op"], request["body"]
        admission = body if op == "grant" else body.get("request") if op == "paired-draw" else None
        if not isinstance(admission, dict):
            return False
        from fc_boot_tier1 import LANE_IMAGE_NAME

        profile = admission.get("profile")
        image = profile.get("image") if isinstance(profile, dict) else None
        return isinstance(image, dict) and image.get("name") == LANE_IMAGE_NAME

    @staticmethod
    def _shared_custody_namespaces(pid):
        try:
            return all(os.readlink(f"/proc/thread-self/ns/{name}") == os.readlink(f"/proc/{pid}/ns/{name}")
                       for name in ("user", "net"))
        except OSError:
            return False

    @staticmethod
    def _set_remaining_timeout(channel, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Tools exchange deadline expired")
        channel.settimeout(remaining)


class SocketTools(SameUserTools):
    def __init__(self, root, contract, path=None, *, tier1=False, config_path=None):
        super().__init__(contract, path)
        self.tier1 = tier1
        self.config_path = config_path
        self.pending = root / PENDING_TOOLS

    def refusal(self, reply):
        if self.config_path is None:
            command = fcbootl_command("--help")
        elif reply["code"] == "CUSTODY_UNPROVED":
            command = fcbootl_command("--config", self.config_path, "--socket", str(self.path), "--replay-pending")
        elif reply["code"] in RECONCILE_CODES:
            command = fcbootl_command("--inspect-pending", self.config_path)
        else:
            command = fcbootl_command("--check-config", self.config_path)
        return ToolsRefusal(reply, command)

    def _persist(self, request, *, replace=False):
        # The owner lock serializes journal updates across processes.
        if not replace and os.path.lexists(self.pending):
            raise FileExistsError(self.pending)
        write_record(self.pending, {"socket": str(self.path), "request": request}, replace=True)

    def _load(self):
        return read_pending(self.pending, str(self.path))

    def _finish(self):
        self.pending.unlink()
        sync_directory(self.pending.parent)

    def _send(self, request, *, replay, keep_release=False):
        frame = canonical(request) + b"\n"
        tx = request["transaction_id"]
        try:
            for attempt in range(MAX_ATTEMPTS):
                try:
                    reply = self._exchange(frame, request)
                except OSError:
                    if not replay:
                        self._finish()
                        raise
                except OutcomeUnknown:
                    pass
                else:
                    code = reply.get("code")
                    if code not in RETRY_CODES:
                        if code in RECONCILE_CODES:
                            raise ReconciliationRequired(self.refusal(reply).reply if self.tier1 else reply)
                        if keep_release:
                            if code == "CUSTODY_UNPROVED":
                                # Tools cached a definite refusal. Recheck using the same witness.
                                self._persist({**request, "transaction_id": secrets.token_hex(16)}, replace=True)
                        elif code is not None or request["op"] != "claim" or reply.get("outcome") != "claimed":
                            self._finish()
                        if code is not None:
                            if self.tier1:
                                raise self.refusal(reply)
                            reject(code)
                        return reply
                replay = True
                if attempt + 1 < MAX_ATTEMPTS:
                    time.sleep(0.1 * (2 ** attempt))
        except KeyboardInterrupt as error:
            raise OutcomeUnknown(tx) from error
        raise OutcomeUnknown(tx)

    def call(self, op, body):
        if op not in OPERATIONS or not isinstance(body, dict):
            reject("INVALID_REQUEST")
        try:
            request = self._load()
        except FileNotFoundError:
            request = {"op": op, "body": body, "transaction_id": secrets.token_hex(16)}
            if len(canonical(request)) + 1 > MAX_FRAME:
                reject("INVALID_REQUEST")
            self._persist(request)
            return self._send(request, replay=False)
        if request["op"] != op or canonical(request["body"]) != canonical(body):
            raise OutcomeUnknown(request["transaction_id"])
        return self._send(request, replay=True)

    def replay_pending(self, *, recover_claim=None, recover_release=None):
        request = self._load()
        op = request["op"]
        reply = self._send(request, replay=True, keep_release=op == "release")
        if op == "claim":
            if reply["outcome"] != "claimed":
                reject("GRANT_UNAVAILABLE")
            if recover_claim is None:
                raise OutcomeUnknown(request["transaction_id"])
            return recover_claim(request, reply)
        if op == "release":
            if recover_release is None:
                raise OutcomeUnknown(request["transaction_id"])
            return recover_release(request["body"], reply)
        return reply

    def release_claim(self, claim, witness):
        pending = self._load()
        if pending["op"] != "claim" or pending["body"] != claim:
            raise OutcomeUnknown(pending["transaction_id"])
        request = {"op": "release", "body": witness, "transaction_id": secrets.token_hex(16)}
        if len(canonical(request)) + 1 > MAX_FRAME:
            reject("INVALID_REQUEST")
        self._persist(request, replace=True)
        return self._send(request, replay=True, keep_release=True)

    def paired_open(self, descriptor):
        reply = self.call("paired-open", descriptor)
        if reply != {"outcome": "open", "reservation": descriptor}:
            reject("RESERVATION_CLOSED" if reply.get("reservation") == descriptor
                   and reply.get("outcome") in ("closing", "closed") else "INVALID_TOOLS_REPLY")

    def paired_close(self, reservation_id):
        body = {"reservation_id": reservation_id}
        reply = self.call("paired-close", body)
        if reply not in ({"outcome": "closing", **body}, {"outcome": "closed", **body}):
            reject("INVALID_TOOLS_REPLY")
        return reply["outcome"]


class SocketGrant:
    """A verified admission and its claim/release operations."""

    boot_owner = OWNER

    def __init__(self, client, contract, admission, trust, reservation_id=None):
        self.client = client
        self.psi_sha256 = digest(trust["psi_policy"])
        self.guardian_sha256 = admission["profile"]["guardian_policy_sha256"]
        self.minimum_ram = admission["requested_ram_bytes"]
        if reservation_id is None:
            grant = client.call("grant", admission)
        else:
            grant = client.call("paired-draw", {"reservation_id": reservation_id, "request": admission})
        try:
            contract.validate("admission_grant", grant)
            verify_signature(grant, *trust["tools_key"])
        except (ValueError, ValidationError, InvalidSignature) as error:
            raise Refusal("GRANT_INVALID") from error
        expected = {**selected(admission, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")),
                    "admission_request_id": admission["request_id"],
                    "priority_class": admission["profile"]["priority_class"]}
        if selected(grant, expected) != expected:
            reject("GRANT_MISMATCH")
        self.grant = grant
        self.expected = selected(grant, GRANT_BINDING)
        self.admission_ref = grant["receipt_ref"]

    def claim(self, call):
        reply = self.client.call("claim", call)
        # Tools replays the original claimed reply for this transaction. An
        # already_claimed reply belongs to an earlier transaction's launch.
        if reply["outcome"] != "claimed":
            reject("GRANT_UNAVAILABLE")
        self.claim_call = call
        return reply

    def release(self, witness):
        return self.client.release_claim(self.claim_call, witness)


def run_attempt(client, contract, trust, job, root, adapter, reservation_id=None, *, policy=None):
    if policy is not None:
        authorize_job(contract, job, policy)
    admission = contract.validate("admission_request", job["admission"])
    profile = admission["profile"]
    if (admission["host_id"] != trust["host_id"] or admission["boot_id"] != BOOT_ID.read_text().strip()
            or admission["principal_id"] != OWNER or admission["backend"] != profile["backend"]
            or admission["profile_sha256"] != digest(profile)):
        if policy is not None:
            raise client.refusal({"outcome": "refused", "code": "GRANT_MISMATCH"})
        reject("GRANT_MISMATCH")
    authority = SocketGrant(client, contract, admission, trust, reservation_id)
    request = {"schema": "vp.boot_request/v1", "request_id": job["create_request_id"],
               "op": "create", "profile": profile, "grant": authority.grant}
    contract.validate("boot_request", request)
    journal = root / authority.grant["attempt_id"]
    boot = Boot(contract, authority, None, journal, job["stage_identity"],
                {"tools": trust["tools_key"], "main": trust["main_key"]}, trust["sign_witness"],
                authority=TOOLS_SOCKET, psi_mode=trust["psi_policy"]["mode"], accepted_ttl_ns=trust["ttl_ns"],
                 prepare_runtime=lambda: adapter(job, authority.grant), after_release=client._finish,
                 authorize_profile=policy.authorize if policy is not None else None)
    boot.write("admission.json", admission)
    boot.write("request.json", request)
    try:
        result = boot.run(canonical(request))
    except Refusal as error:
        if policy is not None and not hasattr(error, "action"):
            raise client.refusal({"outcome": "refused", "code": str(error)}) from error
        raise
    except OutcomeUnknown as error:
        if policy is not None and boot.lane_refusal is not None:
            recovery = boot.record_unverified_retirement(authority.grant, boot.lane_refusal)
            raise OutcomeUnknown(error.reply["transaction_id"], recovery) from error
        raise
    except OSError as error:
        if policy is not None and os.path.lexists(client.pending):
            raise OutcomeUnknown(client._load()["transaction_id"]) from error
        raise
    if policy is not None and result[2] is None:
        recovery = read_record(journal / "recovery-required.json")
        raise OutcomeUnknown(client._load()["transaction_id"], recovery)
    if boot.lane_refusal is not None:
        boot.lane_refusal.action = {
            "reason": "The guest refused its bound Atalaya lane",
            "retry_after": "after reading the release and obtaining a fresh authorized attempt",
            "next_command": shlex.join(["cat", "--", str(journal / "release.json")]),
        }
        raise boot.lane_refusal
    return result


def run_pair(client, contract, trust, descriptor, jobs, root, adapter, *, policy=None):
    contract.validate_pair(descriptor)
    if ((descriptor["host_id"], descriptor["boot_id"]) != (trust["host_id"], BOOT_ID.read_text().strip())
            or descriptor["design"] != "A/A" or len(jobs) != 2
            or jobs[0]["admission"]["request_id"] == jobs[1]["admission"]["request_id"]
            or jobs[0]["stage_identity"]["run_id"] == jobs[1]["stage_identity"]["run_id"]
            or any(job["admission"]["profile_sha256"] != descriptor["profile_sha256"]
                   or selected(job["stage_identity"], ("arm", "cell_id", "block_id"))
                   != {"arm": "A", **selected(descriptor, ("cell_id", "block_id"))} for job in jobs)):
        reject("INVALID_REQUEST")
    reservation_id = descriptor["reservation_id"]
    client.paired_open(descriptor)
    try:
        results = []
        for job in jobs:
            result = run_attempt(client, contract, trust, job, root, adapter, reservation_id, policy=policy)
            results.append(result)
            if result[2] is None or policy is not None and result[1] is None:
                break
    except BaseException:
        if not os.path.lexists(client.pending):
            client.paired_close(reservation_id)
        raise
    if policy is not None and os.path.lexists(client.pending):
        raise OutcomeUnknown(client._load()["transaction_id"])
    return {"attempts": results, "pair_state": client.paired_close(reservation_id)}


def private_read(path, limit=MAX_FRAME, *, public=False):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb", buffering=0) as source:
        info = os.fstat(source.fileno())
        forbidden_mode = 0o022 if public else 0o077
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & forbidden_mode
                or info.st_uid != os.getuid() or not 0 < info.st_size <= limit):
            raise PermissionError("unsafe MAIN owner input")
        prefix = b""
        if public:
            header = b"-----BEGIN PUBLIC KEY-----"
            prefix = source.read(len(header))
            if prefix != header:
                raise ValueError("Tools signer pin must be a SubjectPublicKeyInfo PEM")
        data = prefix + source.read(limit + 1 - len(prefix))
        if len(data) != info.st_size or os.fstat(source.fileno()).st_ctime_ns != info.st_ctime_ns:
            raise ValueError("MAIN owner input changed during read")
        return data


def read_pending(path, socket_path):
    record = decode(private_read(path, limit=MAX_FRAME * 2))
    if not isinstance(record, dict) or record.get("socket") != socket_path:
        raise ValueError("pending transaction belongs to a different Tools socket")
    request = record.get("request")
    if (not isinstance(request, dict) or set(request) != {"op", "body", "transaction_id"}
            or not isinstance(request["op"], str) or request["op"] not in OPERATIONS
            or not isinstance(request["body"], dict) or not isinstance(request["transaction_id"], str)
            or not re.fullmatch("[0-9a-f]{32}", request["transaction_id"])):
        raise ValueError("invalid pending Tools transaction")
    return request


def signing_key(issuer, kid, key):
    def sign(value):
        record = {**value, "signer": {"iss": issuer, "kid": kid, "alg": "Ed25519"}}
        signature = key.sign(signing_bytes(record))
        record["signer"]["sig"] = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
        return record
    return (issuer, kid, key.public_key()), sign


def load_public_signer(pin):
    key = load_pem_public_key(private_read(pin["key_path"], public=True))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Ed25519 signer pins required")
    return pin["iss"], pin["kid"], key


def load_signers(config):
    tools = load_public_signer(config["tools_signer"])
    main = config["main_signer"]
    private_key = load_pem_private_key(private_read(main["key_path"]), password=None)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Ed25519 signer pins required")
    main_key, sign = signing_key(main["iss"], main["kid"], private_key)
    return tools, main_key, sign


def load_adapter(config):
    adapter_pin = config["adapter"]
    source = Path(adapter_pin["path"]).read_bytes()
    if hash_bytes(source) != adapter_pin["sha256"]:
        raise ValueError("runtime and observer adapter pin differs")
    module = ModuleType("fc_boot_adapter")
    module.__file__ = adapter_pin["path"]
    exec(compile(source, module.__file__, "exec"), vars(module))
    return module.prepare


def read_record(path):
    return decode(private_read(path))


def record_once(path, record):
    try:
        write_record(path, record)
    except FileExistsError:
        if canonical(read_record(path)) != canonical(record):
            raise ValueError(f"conflicting attempt record: {path.name}")
        sync_directory(path.parent)


def recovery_request(config, root, contract, binding, tools_key):
    attempt_id = binding["attempt_id"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}", attempt_id):
        raise ValueError("invalid recovery attempt ID")
    attempt = root / attempt_id
    info = attempt.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise PermissionError("a private attempt journal is required")
    request = contract.validate("boot_request", read_record(attempt / "request.json"))
    grant = contract.validate("admission_grant", request["grant"])
    verify_signature(grant, *tools_key)
    if (selected(grant, ("host_id", "boot_id", *BINDING)) != selected(binding, ("host_id", "boot_id", *BINDING))
            or grant["host_id"] != config["host_id"] or grant["boot_id"] != BOOT_ID.read_text().strip()
            or grant["principal_id"] != OWNER or grant["profile_sha256"] != digest(request["profile"])
            or grant["backend"] != "firecracker" or request["op"] != "create"):
        reject("GRANT_MISMATCH")
    return attempt, request, grant


def settle_release(client, contract, attempt, grant, witness, reply, tools_key, main_key):
    contract.validate("reap_witness", witness)
    verify_signature(witness, *main_key)
    if (witness != read_record(attempt / "witness.json")
            or selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING)):
        reject("WITNESS_INVALID")
    receipt = verify_release(contract, reply, grant, witness, tools_key)
    record_once(attempt / "release.json", receipt)
    client._finish()
    return receipt


def recover_claim(config, root, contract, client, pending, reply, *, policy=None):
    tools_key, main_key, sign = load_signers(config)
    claim = pending["body"]
    attempt, request, grant = recovery_request(config, root, contract, claim, tools_key)
    if (claim != read_record(attempt / "claim-intent.json") or claim["boot_owner"] != OWNER
            or claim["create_request_sha256"] != digest(request)
            or reply["expires_mono_ns"] != grant["expires_mono_ns"]):
        reject("GRANT_MISMATCH")
    record_once(attempt / "claim.json", reply)
    try:
        witness = read_record(attempt / "witness.json")
    except FileNotFoundError:
        # The lock and the exclusive attempt journal fence any new launch. With
        # launch intent present, only an already published witness can settle.
        if os.path.lexists(attempt / "launch-intent.json"):
            try:
                recovery = read_record(attempt / "recovery-required.json")
            except FileNotFoundError:
                recovery = None
            raise OutcomeUnknown(pending["transaction_id"], recovery)
        admission = contract.validate("admission_request", read_record(attempt / "admission.json"))
        pair = config.get("pair")
        jobs = [config["single"], *(pair["jobs"] if pair else ())]
        job = next((job for job in jobs if job["create_request_id"] == request["request_id"]
                    and job["admission"] == admission), None)
        if job is None or admission["request_id"] != grant["admission_request_id"]:
            reject("GRANT_MISMATCH")
        recovery = attempt / "claim-recovery.json"
        try:
            intent = read_record(recovery)
        except FileNotFoundError:
            intent = {"claim": claim, "observed_mono_ns": str(time.monotonic_ns())}
            write_record(recovery, intent)
        if intent["claim"] != claim:
            reject("GRANT_MISMATCH")
        observed = intent["observed_mono_ns"]
        # prepare resolves the runtime and observer without spawning a runtime.
        # Replays call the observer with the same claim, proof and timestamp.
        _, observe = (policy.prepare(job, grant, root) if policy is not None
                      else load_adapter(config)(job, grant))
        if not callable(observe):
            raise RuntimeFailure("custody observer required")
        proof = {"kind": "never_started", "launch_fenced": True, "spawn_count": 0,
                 "runtime_inventory_absent": True, "sockets_absent": True}
        evidence_ref = observe(claim, proof, observed)
        witness = make_witness(contract, grant, proof, evidence_ref, observed, sign, main_key)
        write_record(attempt / "witness.json", witness)
    contract.validate("reap_witness", witness)
    verify_signature(witness, *main_key)
    if selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING):
        reject("WITNESS_INVALID")
    receipt = client.release_claim(claim, witness)
    return settle_release(client, contract, attempt, grant, witness, receipt, tools_key, main_key)


def recover_release(config, root, contract, client, witness, receipt):
    tools_key, main_key, _ = load_signers(config)
    attempt, _, grant = recovery_request(config, root, contract, witness, tools_key)
    return settle_release(client, contract, attempt, grant, witness, receipt, tools_key, main_key)


def tier1_policy(config):
    if "tier" in config or "adapter" in config:
        raise UnsupportedProfile("The native boot owner rejects caller-selected tiers and adapters")
    from fc_boot_tier1 import Tier1Policy
    pin = config.get("tier1_policy")
    if not isinstance(pin, dict):
        raise UnsupportedProfile("An approved Tier 1 policy pin is required")
    value = decode(private_read(pin["path"]))
    if digest(value) != pin["sha256"]:
        raise UnsupportedProfile("The provisioned Tier 1 policy digest differs")
    return Tier1Policy(value)


def tier1_jobs(config, contract, policy):
    pair = config["pair"]
    contract.validate_pair(pair["reservation"])
    jobs = [config["single"], *pair["jobs"]]
    if (len(jobs) != len(R7_ARMS) or len({job["admission"]["request_id"] for job in jobs}) != len(R7_ARMS)
            or len({job["create_request_id"] for job in jobs}) != len(R7_ARMS)
            or len({job["stage_identity"]["run_id"] for job in jobs}) != len(R7_ARMS)):
        refusal = Refusal("INVALID_REQUEST")
        refusal.action = {
            "reason": "Tier 1 requires a single job and two paired jobs with distinct admission request IDs",
            "retry_after": "after the owner configuration specifies the required jobs with distinct IDs",
        }
        raise refusal
    if len({job["admission"]["profile_sha256"] for job in jobs}) != 1:
        refusal = UnsupportedProfile("All live attempts must use the same pinned profile")
        refusal.action.update(
            retry_after="after all live attempts use the same approved profile",
            next_command=fcbootl_command("--help"),
        )
        raise refusal
    for job in jobs:
        authorize_job(contract, job, policy)
    return jobs


def owner_journal_root(config):
    if config["mode"] != TOOLS_SOCKET:
        raise ValueError("owner configuration must select TOOLS_SOCKET")
    root = Path(config["journal_root"])
    info = root.lstat()
    if (root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError("a canonical private journal root is required")
    return root


def inspect_pending(config_path):
    config = decode(private_read(config_path))
    root = owner_journal_root(config)
    socket_path = Path(config["socket_path"])
    if not socket_path.is_absolute():
        raise ValueError("an absolute Tools socket path is required")
    # The record is published atomically. Read a snapshot without opening the owner lock or the socket.
    try:
        request = read_pending(root / PENDING_TOOLS, str(socket_path))
    except FileNotFoundError:
        return {"outcome": "clear", "code": "NO_PENDING_TOOLS_TRANSACTION"}
    return {
        "outcome": "refused", "code": "PENDING_TOOLS_TRANSACTION",
        **selected(request, ("transaction_id", "op")), "request_sha256": digest(request),
        "reason": "The MAIN owner journal still holds this Tools transaction",
        "retry_after": "after authenticated reconciliation of the original transaction",
        "next_command": fcbootl_command("--inspect-pending", config_path),
    }


def check_lane_custody(policy, config_path):
    try:
        policy.check_lane_custody()
    except IsolationUnverified as error:
        error.action = {"retry_after": "when the pinned Tools observer can capture handles on the private runtime tmpfs"}
        if config_path is not None:
            error.action["next_command"] = fcbootl_command("--check-lane-custody", config_path)
        raise


def run_config(config, *, replay_pending=False, live_lines=None, native=False, config_path=None, live_label=None):
    root = owner_journal_root(config)
    contract = Contract(config["contract_root"])
    policy = tier1_policy(config) if native or "tier1_policy" in config else None
    client = SocketTools(root, contract, config.get("socket_path"), tier1=policy is not None, config_path=config_path)
    with owned(root):
        if replay_pending:
            return client.replay_pending(
                recover_claim=lambda pending, reply: recover_claim(config, root, contract, client, pending, reply, policy=policy),
                recover_release=lambda witness, receipt: recover_release(config, root, contract, client, witness, receipt))
        if os.path.lexists(client.pending):
            raise OutcomeUnknown(client._load()["transaction_id"])
        if policy is not None:
            jobs = tier1_jobs(config, contract, policy)
            lanes = is_lane_job(jobs[0])
            preflight = (lambda: check_lane_custody(policy, config_path)) if lanes else None
            admission = jobs[0]["admission"]
            batch_profile = (admission["profile_sha256"]
                             if admission["profile"]["image"]["name"] == BATCH_IMAGE_NAME else None)
            with live_markers(live_lines, jobs, live_label=live_label,
                              batch_profile=batch_profile, lanes=lanes, preflight=preflight) as marker:
                result = run_jobs(config, root, contract, client, policy=policy)
                if lanes:
                    result["lane_witnesses"] = released_lane_witnesses(
                        root, result, evidence_root=Path(policy.value["evidence_root"]))
                refusals = isolation_refusals(result, root)
                if refusals:
                    result["refusals"] = refusals
                if native_complete(result, jobs):
                    attempts = boot_attempts(result)
                    marker["release_refs"] = {
                        arm: {"attempt_id": receipt["attempt_id"], "id": receipt["receipt_id"], "sha256": digest(receipt)}
                        for arm, (_, _, receipt) in zip(R7_ARMS, attempts)
                    }
                    if batch_profile is not None:
                        marker["release_receipt_ids"] = {receipt["attempt_id"]: receipt["receipt_id"]
                                                         for _, _, receipt in attempts}
                        marker["measurements"] = {receipt["attempt_id"]: measurement
                                                  for _, measurement, receipt in attempts}
                    if lanes:
                        fields = ("attempt_id", "lanes_sha256", "release_receipt_id", "release_sha256",
                                  "proof_ref", "evidence_ref")
                        marker["lane_evidence"] = dict(zip(
                            R7_ARMS, (selected(row, fields) for row in result["lane_witnesses"]),
                            strict=True))
                    marker["status"] = "completed"
                return result
        return run_jobs(config, root, contract, client)


def authorize_job(contract, job, policy):
    admission = job["admission"]
    profile = admission.get("profile")
    if "tier" in job or "tier" in admission or isinstance(profile, dict) and "tier" in profile:
        raise UnsupportedProfile("Caller tier overrides are forbidden")
    contract.validate("admission_request", admission)
    policy.authorize(admission["profile_sha256"], profile)


def boot_attempts(result):
    return [result["single"], *result.get("pair", {}).get("attempts", ())]


def isolation_refusals(result, root):
    # Keep recovery data adjacent to the frozen vp.boot_response/v1 records.
    actions = {}
    for response, _, receipt in boot_attempts(result):
        if response.get("code") == "ISOLATION_UNVERIFIED" and receipt is not None:
            terminal = root / receipt["attempt_id"] / "terminal.json"
            actions[response["request_id"]] = {
                "reason": read_record(terminal)["reason"],
                "retry_after": None,
                "next_command": shlex.join(["cat", "--", str(terminal)]),
            }
    return actions


def native_complete(result, jobs):
    from fc_boot_tier1 import CELL_IMAGE, LANE_IMAGE_NAME

    pair = result.get("pair", {})
    attempts = boot_attempts(result)
    if len(jobs) != 3 or len(attempts) != len(jobs) or pair.get("pair_state") != "closed":
        return False

    first_admission = jobs[0]["admission"]
    if first_admission["profile"]["image"]["name"] == BATCH_IMAGE_NAME and any(
            job["admission"]["profile_sha256"] != first_admission["profile_sha256"] for job in jobs[1:]):
        return False

    batch = {"commands": [{"n": n, "sum": sum(i * i for i in range(1, n + 1))} for n in BATCH_INPUTS],
             "authenticated_boots": 1, "verified_commands": len(BATCH_INPUTS),
             "verified_commands_per_boot": len(BATCH_INPUTS)}
    workloads = {CELL_IMAGE["name"]: 385, BATCH_IMAGE_NAME: batch, LANE_IMAGE_NAME: 385}
    attempt_ids, receipt_ids = set(), set()
    for job, (response, value, receipt) in zip(jobs, attempts, strict=True):
        admission = job["admission"]
        expected = workloads.get(admission["profile"]["image"]["name"])
        if (expected is None or value != expected or receipt is None
                or response.get("request_id") != job["create_request_id"]
                or response.get("outcome") != "known" or response.get("state") != "reaped"
                or response.get("operation_state") != "completed"
                or response.get("binding") != selected(receipt, BINDING)
                or selected(receipt, ("host_id", "boot_id", "backend", "profile_sha256"))
                != selected(admission, ("host_id", "boot_id", "backend", "profile_sha256"))
                or receipt["release_basis"] != "reaped" or receipt["disposition"] != "released"):
            return False
        attempt_ids.add(receipt["attempt_id"])
        receipt_ids.add(receipt["receipt_id"])
    return (len(attempt_ids) == len(receipt_ids) == len(jobs)
            and (not is_lane_job(jobs[0]) or lane_complete(result)))



def check_live_quiescence(log):
    active = Counter()
    try:
        log.seek(0)
        for line in log:
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete live record")
            if not line.strip():
                continue
            record = decode(line)
            if not isinstance(record, dict):
                raise ValueError("Invalid live record")
            event = record.get("event")
            if event not in ("START", "LIVE_START", "END", "LIVE_END"):
                continue
            front = record.get("front")
            run = record.get("run_id") or record.get("run") or record.get("what")
            if not all(isinstance(value, str) and value for value in (front, run)):
                raise ValueError("Missing live run identity")
            key = front, run
            if event in ("START", "LIVE_START"):
                active[key] += 1
            elif active[key]:
                active[key] -= 1
    except (OSError, ValueError) as error:
        raise LiveRunHeld("The live ledger cannot establish an idle run window", "diagnose_readonly") from error
    if any(active.values()):
        raise LiveRunHeld("The live ledger contains an open run", "verify_readback")


def is_lane_job(job):
    from fc_boot_tier1 import LANE_IMAGE_NAME

    return job["admission"]["profile"]["image"]["name"] == LANE_IMAGE_NAME


def lane_complete(result):
    pair = result.get("pair", {})
    attempts = [result["single"], *pair.get("attempts", [])]
    witnesses = result.get("lane_witnesses", ())
    return (
        len(attempts) == 3 and pair.get("pair_state") == "closed"
        and all(attempt[1] == 385 and attempt[2] is not None for attempt in attempts)
        and len(witnesses) == len(attempts)
        and all(witness["mount03"]["status"] == "PASS" for witness in witnesses)
    )


def released_lane_witnesses(root, result, *, evidence_root):
    from fc_boot_tier1 import LANE_ENDPOINTS, LANE_PORTS, read_pin

    witnesses = []
    attempts = [result["single"], *result.get("pair", {}).get("attempts", [])]
    for response, value, release in attempts:
        if (value != 385 or response.get("state") != "reaped"
                or release is None or release.get("release_basis") != "reaped"):
            continue
        attempt = root / response["binding"]["attempt_id"]
        try:
            witness = read_record(attempt / "lanes.json")
        except FileNotFoundError:
            continue  # The completion gate requires a witness for every attempt.
        if (response["binding"] != selected(release, BINDING) or witness["clean_lanes"] != len(LANE_PORTS)
                or witness.get("cross_lane_refusals") != list(range(len(LANE_PORTS)))
                or selected(witness, WITNESS_BINDING) != selected(release, WITNESS_BINDING)):
            raise RuntimeFailure("The lane witness does not match the released boot")
        reap_path = attempt / "witness.json"
        try:
            # Boot verified the Tools signature before persisting the receipt.
            # Read back the exact witness and custody bytes to which it refers.
            reap = read_record(reap_path)
            proof_ref = {"id": reap["witness_id"], "sha256": digest(reap)}
            evidence_ref = reap["evidence_ref"]
            if (read_record(attempt / "release.json") != release or release["proof_ref"] != proof_ref
                    or selected(reap, WITNESS_BINDING) != selected(release, WITNESS_BINDING)
                    or reap["proof"]["kind"] != "reaped"
                    or not re.fullmatch(r"fc-[0-9a-f]{32}", evidence_ref["id"])):
                raise ValueError("The receipt does not reference this attempt's reap evidence")
            path = evidence_root / (evidence_ref["id"] + ".json")
            custody = decode(read_pin(path, evidence_ref["sha256"], 1 << 20))
            bindings = custody["lane_socket_bindings"]
            endpoints = bindings["endpoints"]
            if (custody["schema"] != "vp.fc_custody/v1" or custody["proof"] != reap["proof"]
                    or custody["observed_mono_ns"] != reap["observed_mono_ns"]
                    or selected(custody["claim"], ("host_id", "boot_id", *BINDING))
                    != selected(reap, ("host_id", "boot_id", *BINDING))
                    or not isinstance(endpoints, dict) or set(endpoints) != set(LANE_ENDPOINTS)
                    or not bindings["runtime_handle"] or not all(endpoints.values())):
                raise ValueError("The custody artifact does not contain this boot's captured lane handles")
        except (OSError, KeyError, TypeError, ValueError) as error:
            refusal = IsolationUnverified("The released boot's custody evidence could not be verified")
            refusal.action = {
                "retry_after": "after reading back this attempt's custody evidence and obtaining a fresh authorized attempt",
                "next_command": shlex.join(["cat", "--", str(reap_path)]),
            }
            raise refusal from error
        witnesses.append({**witness, "lanes_sha256": digest(witness),
                          "release_receipt_id": release["receipt_id"], "release_sha256": digest(release),
                          "proof_ref": proof_ref, "evidence_ref": evidence_ref})
    return witnesses


def verify_live_ledger(log, path):
    open_entries = Counter()
    log.seek(0)
    for number, line in enumerate(log, start=1):
        try:
            record = decode(line)
        except ValueError as error:
            raise LiveLedgerInvalid(path, number) from error
        if not isinstance(record, dict):
            raise LiveLedgerInvalid(path, number)
        event = record.get("event")
        if event not in {"START", "END", "LIVE_START", "LIVE_END"}:
            continue
        front = record.get("front")
        run = record.get("run_id") or record.get("run") or record.get("what")
        if not line.endswith(b"\n") or not all(isinstance(value, str) and value for value in (front, run)):
            raise LiveLedgerInvalid(path, number)
        key = front, run
        if event.endswith("START"):
            open_entries[key] += 1
        elif open_entries[key]:
            open_entries[key] -= 1
    if any(open_entries.values()):
        raise LiveBusy(path, "A live ledger entry is still open")


@contextmanager
def live_ledger(path, *, write=False):
    if path is None:
        raise ValueError("The R7 live output path is required")
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("The R7 live output path must be canonical")
    flags = os.O_RDWR | os.O_APPEND if write else os.O_RDONLY
    with os.fdopen(os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK), "a+b" if write else "rb") as log:
        info = os.fstat(log.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise PermissionError("Unsafe R7 live output")
        lock = fcntl.LOCK_EX if write else fcntl.LOCK_SH
        try:
            fcntl.flock(log, lock | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise LiveBusy(path, "Another live writer holds the ledger lock") from error
        verify_live_ledger(log, path)
        yield log


@contextmanager
def live_markers(path, jobs, *, live_label=None, batch_profile=None, lanes=False, preflight=None):
    # The owner writes shared evidence outside the sandbox. The VMM does not
    # inherit the log or any other evidence descriptor.
    with ExitStack() as stack:
        try:
            if path is None:
                raise ValueError("The R7 live output path is required")
            path = Path(path)
            if not path.is_absolute() or path.resolve(strict=True) != path:
                raise ValueError("The R7 live output path must be canonical")
            flags = os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
            log = stack.enter_context(os.fdopen(os.open(path, flags), "a+b", buffering=0))
            info = os.fstat(log.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
                raise PermissionError("Unsafe R7 live output")
        except (OSError, ValueError, RuntimeError) as error:
            raise LiveRunHeld("The live ledger could not be opened safely", "diagnose_readonly") from error
        try:
            fcntl.flock(log, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            if lanes:
                raise LiveBusy(path, "Another live writer holds the ledger lock") from error
            raise LiveRunHeld("Another live run owns the ledger lock", "verify_readback") from error
        except OSError as error:
            raise LiveRunHeld("The live ledger lock could not be verified", "diagnose_readonly") from error
        if lanes:
            verify_live_ledger(log, path)
        else:
            check_live_quiescence(log)
        if preflight is not None:
            preflight()
        run = secrets.token_hex(16)
        fd = log.fileno()

        def append(event, what="FC-BOOT-L", **fields):
            record = {"event": event, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "front": "MAIN", "what": what, **fields}
            if lanes and what == "FC-BOOT-L":
                record["what"] = "SCALER-B4"
            if batch_profile is not None and event in ("LIVE_START", "LIVE_END"):
                record.update(what="SCALER-B9", resource="fc", profile_sha256=batch_profile)
            row = canonical(record) + b"\n"
            if log.write(row) != len(row):
                raise OSError("Short R7 live record")

        marker = {"status": "failed"}
        rc = 1
        campaign_started = False
        try:
            # A complete append is already visible if its sync fails. Pair it
            # with a terminal under the lock before returning the I/O error.
            if live_label is not None:
                append("START", live_label)
                campaign_started = True
                os.fsync(fd)
            append("START" if lanes else "LIVE_START", run=run,
                   attempts=dict(zip(R7_ARMS, (job["stage_identity"]["run_id"] for job in jobs))))
            try:
                os.fsync(fd)
                yield marker
            finally:
                append("END" if lanes else "LIVE_END", run=run, **marker)
                os.fsync(fd)
            rc = int(marker["status"] != "completed")
        except OutcomeUnknown:
            rc = 4
            raise
        except Refusal:
            raise
        except OWNER_ERRORS:
            rc = 3
            raise
        except KeyboardInterrupt:
            rc = 130
            raise
        finally:
            if campaign_started:
                append("END", live_label, rc=rc)
                os.fsync(fd)


def run_jobs(config, root, contract, client, *, policy=None):
    tools_key, main_key, sign = load_signers(config)
    psi_policy = decode(private_read(config["psi_policy_path"]))
    if digest(psi_policy) != config["psi_policy_sha256"] or psi_policy["mode"] not in {"shadow", "enforce"}:
        raise ValueError("invalid Tools PSI policy pin")
    ttl_ns = config["accepted_grant_ttl_ns"]
    if not ttl_ns or any(type(value) is not int or value <= 0 for value in ttl_ns):
        raise ValueError("approved grant TTLs required")
    trust = {"host_id": config["host_id"], "ttl_ns": tuple(ttl_ns), "psi_policy": psi_policy,
             "tools_key": tools_key, "main_key": main_key, "sign_witness": sign}
    prepare = load_adapter(config) if policy is None else lambda job, grant: policy.prepare(job, grant, root)
    result = {"single": run_attempt(client, contract, trust, config["single"], root, prepare, policy=policy)}
    if policy is not None and os.path.lexists(client.pending):
        raise OutcomeUnknown(client._load()["transaction_id"])
    if (config["pair"] is not None and result["single"][2] is not None
            and (policy is None or result["single"][1] is not None)):
        descriptor, jobs = config["pair"]["reservation"], config["pair"]["jobs"]
        result["pair"] = run_pair(client, contract, trust, descriptor, jobs, root, prepare, policy=policy)
    return result


def main(argv=None, *, offline_fixture=False, report_failure=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    native = bool(argv and argv[0] == "fcbootl")
    if native:
        argv.pop(0)
    parser = argparse.ArgumentParser(
        prog="fcbootl" if native else None, description=__doc__,
        epilog="Set tools_signer.key_path to the Ed25519 SubjectPublicKeyInfo PEM exported by the Tools provisioner.")
    parser.add_argument("--config", required=not native)
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument("--replay-pending", action="store_true")
    parser.add_argument("--inside-owner", action="store_true", help=argparse.SUPPRESS)
    if native:
        replay.add_argument("--replay-desk", action="store_true",
                            help="Replay the provisioned QEMU desk journal with MAIN and Tools public key pins")
        parser.add_argument("--desk-transaction", help="Replay a specific QEMU desk transaction")
        parser.add_argument("--socket", help="Absolute same-user Tools service socket")
        parser.add_argument("--live-lines", help="Existing operator-owned LIVE_LINES.jsonl")
        parser.add_argument("--live-label", help="Wrap the native run in a named MAIN START/END pair")
        checks = parser.add_mutually_exclusive_group()
        checks.add_argument("--check-live-lines", metavar="PATH", help="Check live ledger availability in read-only mode")
        checks.add_argument("--check-config", metavar="PATH", help="Validate the local Tier 1 profile and owner policy")
        checks.add_argument("--check-lane-custody", metavar="CONFIG", help="Probe local lane handle capture without admission")
        checks.add_argument("--inspect-pending", metavar="CONFIG", help="Inspect the local Tools journal in read-only mode")
        parser.add_argument("--tier", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if native and args.tier is not None:
            raise UnsupportedProfile("Caller tier overrides are forbidden")
        desk_replay = native and args.replay_desk
        if native and args.desk_transaction is not None and not desk_replay:
            raise ValueError("A desk transaction requires --replay-desk")
        if native and args.live_label is not None and (
            args.replay_pending or desk_replay or not args.live_label.strip()
        ):
            raise LiveRunHeld("A nonempty live label requires a new native run", "diagnose_readonly")
        if desk_replay and args.live_lines is not None:
            raise ValueError("Desk journal replay does not take a live run ledger")
        if native and args.inspect_pending is not None:
            if args.config or args.socket or args.live_lines or args.replay_pending or desk_replay or args.live_label:
                parser.error("--inspect-pending is standalone")
            reply = inspect_pending(os.path.abspath(args.inspect_pending))
            print(canonical(reply).decode())
            return int(reply["outcome"] != "clear")
        if native and (args.check_config is not None or args.check_lane_custody is not None):
            custody = args.check_lane_custody is not None
            flag, path = ("--check-lane-custody", args.check_lane_custody) if custody else ("--check-config", args.check_config)
            if args.config or args.socket or args.live_lines or args.replay_pending or desk_replay or args.live_label:
                parser.error(f"{flag} is standalone")
            if custody and not args.inside_owner:
                return launch_owner([sys.executable, "-B", str(Path(__file__).resolve()), "fcbootl",
                                     "--inside-owner", flag, os.path.abspath(path)])
            config = decode(private_read(path))
            policy = tier1_policy(config)
            contract = Contract(config["contract_root"])
            jobs = tier1_jobs(config, contract, policy)
            if custody:
                if not is_lane_job(jobs[0]):
                    raise UnsupportedProfile("Lane custody requires the pinned Atalaya lane profile")
                check_lane_custody(policy, os.path.abspath(path))
            print(canonical({"outcome": "ready", "code": "LANE_CUSTODY_READY" if custody else "LOCAL_POLICY_READY",
                             "profile_sha256": jobs[0]["admission"]["profile_sha256"]}).decode())
            return 0
        if native and args.check_live_lines is not None:
            if args.config or args.socket or args.live_lines or args.replay_pending or desk_replay or args.live_label:
                parser.error("--check-live-lines is standalone")
            with live_ledger(args.check_live_lines):
                print(canonical({"outcome": "ready", "code": "LIVE_LINES_READY"}).decode())
            return 0
        if native and not (args.config and args.socket):
            parser.error("--config and --socket are required for running or replaying")
        if not native and not args.replay_pending and not offline_fixture:
            raise UnsupportedProfile("Firecracker launch requires the native fcbootl command")
        if not args.inside_owner:
            command = [sys.executable, "-B", str(Path(__file__).resolve()), *(["fcbootl"] if native else []),
                       "--inside-owner", "--config", str(Path(args.config).resolve())]
            if native:
                command.extend(["--socket", args.socket])
                if args.live_lines is not None:
                    command.extend(["--live-lines", args.live_lines])
                if args.live_label is not None:
                    command.extend(["--live-label", args.live_label])
            if args.replay_pending:
                command.append("--replay-pending")
            if desk_replay:
                command.append("--replay-desk")
                if args.desk_transaction is not None:
                    command.extend(["--desk-transaction", args.desk_transaction])
            return launch_owner(command)
        config = decode(private_read(args.config))
        if native:
            if config.get("socket_path") != args.socket:
                raise ValueError("The Tools socket must match the private owner configuration")
            if desk_replay:
                from qemu_desk import DeskContract, DeskCustody, DeskRefusal

                if config["mode"] != TOOLS_SOCKET:
                    raise ValueError("owner configuration must select TOOLS_SOCKET")
                client = DeskCustody(
                    DeskContract(config["contract_root"]), args.socket,
                    host_id=config["host_id"],
                    tools_key=load_public_signer(config["tools_signer"]),
                    main_key=load_public_signer(config["main_signer"]),
                    journal_root=config["journal_root"],
                    recovery=[sys.executable, "-B", str(Path(__file__).resolve()), "fcbootl",
                              "--config", args.config, "--socket", args.socket, "--replay-desk"],
                )
                try:
                    try:
                        result = client.replay_pending(args.desk_transaction)
                    except DeskRefusal as error:
                        retirement = error.reply.get("retirement")
                        if retirement is None or retirement["claim"] is not None:
                            raise
                        fence_transaction = hash_bytes(canonical(["desk-expiry", error.transaction_id]))[:32]
                        try:
                            result = client.fence_unclaimed(retirement["grant"], fence_transaction)
                        except DeskRefusal as fence_error:
                            if fence_error.reply["code"] == "NOT_FENCEABLE":
                                raise error from fence_error
                            raise
                except DeskRefusal as error:
                    print(canonical(error.reply).decode())
                    return 4 if error.reply["code"] == "OUTCOME_UNKNOWN" else 1
                print(canonical(result).decode())
                return 0
            result = run_config(config, replay_pending=args.replay_pending, live_lines=args.live_lines, native=True,
                                live_label=args.live_label, config_path=str(Path(args.config).resolve()))
        else:
            result = run_config(config, replay_pending=args.replay_pending)
        print(canonical(result).decode())
        if args.replay_pending:
            return 0
        if native:
            jobs = [config["single"], *config["pair"]["jobs"]]
            complete = native_complete(result, jobs)
            if not complete and report_failure is not None:
                error = RuntimeFailure("Firecracker qualification did not complete")
                error.reason = str(error)
                report_failure(error)
            return int(not complete)
        return int(any("code" in attempt[0] for attempt in boot_attempts(result))
                   or ("pair" in result and result["pair"]["pair_state"] != "closed"))
    except OutcomeUnknown as error:
        if native and args.config:
            reason = "Tools may have recorded the pending operation. Keep the original transaction and witness."
            retry_after = "when the original transaction can be reconciled with Tools"
            if error.reply.get("cause") == "LANE_DENIED":
                reason = "The guest refused its bound Atalaya lane and retirement is unverified"
                retry_after = "after Tools verifies retirement"
            error.reply.update(
                reason=reason,
                retry_after=retry_after,
                next_command=fcbootl_command("--config", str(Path(args.config).resolve()),
                                             "--socket", args.socket, "--replay-pending"),
            )
        if report_failure is None:
            print(canonical(error.reply).decode(), file=sys.stderr)
        else:
            report_failure(error)
        return 4
    except (ReconciliationRequired, Refusal) as error:
        if report_failure is not None:
            report_failure(error)
            return 1
        if isinstance(error, ReconciliationRequired):
            reply = error.reply
            reason = f"Tools requires reconciliation of the recorded transaction ({reply['code']})"
        elif isinstance(error, ToolsRefusal):
            reply = error.reply
            reason = reply["reason"]
        else:
            reply = {"outcome": "refused", "code": str(error), **getattr(error, "action", {})}
            reason = f"The boot owner refused the request ({reply['code']})"
        if native:
            diagnostic = shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "fcbootl", "--help"])
            config_path = args.check_config or args.check_lane_custody or args.config
            if config_path and reply.get("code") == "INVALID_REQUEST" and reply.get("retry_after"):
                diagnostic = fcbootl_command("--check-config", str(Path(config_path).resolve()))
            if isinstance(error, IsolationUnverified):
                reason = error.reason
            reply = {"reason": reason, "retry_after": None, "next_command": diagnostic, **reply}
        print(canonical(reply).decode())
        return 1
    except OWNER_ERRORS as error:
        if report_failure is None:
            print(str(error), file=sys.stderr)
        else:
            report_failure(error)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
