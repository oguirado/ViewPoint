"""The MAIN boot owner and same-user client for the frozen Tools service."""

import argparse
import base64
from contextlib import contextmanager, nullcontext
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
                     Refusal, RuntimeFailure, UnsupportedProfile, WITNESS_BINDING,
                     canonical, decode, digest, hash_bytes, make_witness, reject, selected,
                     signing_bytes, sync_directory, verify_release, verify_signature, write_record)

import fc_boot_medicion as medicion

OWNER = "local-user"
OWNER_SLICE = "newton-ia.slice"
TOOLS_SOCKET = "TOOLS_SOCKET"
MAX_FRAME = 256 * 1024
EXCHANGE_TIMEOUT = 5
MAX_ATTEMPTS = 3
OPERATIONS = {"grant", "claim", "release", "paired-open", "paired-draw", "paired-close", "tombstone"}
RECONCILE_CODES = {"REPLAY_SUPERSEDED", "TRANSACTION_ID_CONFLICT"}
RETRY_CODES = {"OUTCOME_UNKNOWN", "SERVER_BUSY"}
EARLY_BUSY = {"outcome": "refused", "code": "SERVER_BUSY"}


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


def launch_owner(command, *, describe=False):
    unit = f"mv-fcbootl-{secrets.token_hex(8)}.scope"
    # Bound an offline describe scope independently of its waiting process.
    deadline = ["-p", "RuntimeMaxSec=25s"] if describe else []
    # Tools owns workload RAM admission. The owner scope only limits the process.
    return subprocess.call(["systemd-run", "--user", "--scope", f"--unit={unit}",
                            f"--slice={OWNER_SLICE}", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                            "-p", "AllowedCPUs=0-15", *deadline,
                            "--", "taskset", "-c", "0-15", "env", "-u", "DISPLAY",
                            "-u", "WAYLAND_DISPLAY", *command])


def default_socket_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / "viewpoint-tools/fcbootl.sock"
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "viewpoint-tools/fcbootl/fcbootl.sock"


class SocketTools:
    def __init__(self, root, contract, path=None, *, tier1=False):
        self.path = default_socket_path() if path is None else Path(path)
        if not self.path.is_absolute() or os.getuid() != os.geteuid():
            raise ValueError("a same-user Tools socket with an absolute path is required")
        self.contract = contract
        self.tier1 = tier1
        self.pending = root / "pending-tools.json"
        self.reservation = root / "reservation-active.json"
        self.measurement = None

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
            if (outcome in ("claimed", "already_claimed") and isinstance(expiry, str)
                    and re.fullmatch("[0-9]+", expiry)
                    and reply == {"outcome": outcome, **body, "expires_mono_ns": expiry}):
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
                if self.measurement is not None:
                    self.measurement.attach(pid)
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
    def _set_remaining_timeout(channel, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Tools exchange deadline expired")
        channel.settimeout(remaining)

    def _persist(self, request, *, replace=False):
        # The owner lock serializes journal updates across processes.
        if not replace and os.path.lexists(self.pending):
            raise FileExistsError(self.pending)
        write_record(self.pending, {"socket": str(self.path), "request": request}, replace=True)

    def _load(self):
        record = decode(private_read(self.pending, limit=MAX_FRAME * 2))
        if record["socket"] != str(self.path):
            raise ValueError("pending transaction belongs to a different Tools socket")
        request = record["request"]
        if (set(request) != {"op", "body", "transaction_id"} or request["op"] not in OPERATIONS
                or not isinstance(request["body"], dict)
                or not re.fullmatch("[0-9a-f]{32}", request["transaction_id"])):
            raise ValueError("invalid pending Tools transaction")
        return request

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
                    if self.measurement is not None and (code not in RETRY_CODES or attempt + 1 == MAX_ATTEMPTS):
                        self.measurement.tools_record(f"transactions/{tx}.json", {
                            "transaction_id": tx, "operation": request["op"],
                            "outcome": reply.get("outcome"), "reply_code": code})
                    if code not in RETRY_CODES:
                        if code in RECONCILE_CODES:
                            raise ReconciliationRequired(reply)
                        if keep_release:
                            if code == "CUSTODY_UNPROVED":
                                # Tools cached a definite refusal. Recheck using the same witness.
                                self._persist({**request, "transaction_id": secrets.token_hex(16)}, replace=True)
                        elif code is not None or request["op"] != "claim" or reply.get("outcome") != "claimed":
                            self._finish()
                        if code is not None:
                            if self.tier1 and code == "OWNERSHIP_REFUSED" and "next_action" in reply:
                                raise UnsupportedProfile("Tools has not approved the profile digest for Tier 1")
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

    def replay_pending(self, *, recover_claim=None, recover_release=None, before_release=None):
        request = self._load()
        op = request["op"]
        if op == "release" and before_release is not None:
            receipt = before_release(request["body"])
            if receipt is not None:
                return recover_release(request["body"], receipt)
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

    def close_reservation(self, *, replay=False):
        reservation_id = read_record(self.reservation)["reservation_id"]
        try:
            state = self.paired_close(reservation_id)
        except Refusal as error:
            if not replay or str(error) != "UNKNOWN_RESERVATION":
                raise
            state = "closed"
        if state == "closed":
            self.reservation.unlink()
            sync_directory(self.reservation.parent)
        return state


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


def run_attempt(client, contract, trust, job, root, adapter, reservation_id=None, *, policy=None,
                measurement=None):
    if measurement is None:
        return boot_attempt(client, contract, trust, job, root, adapter, reservation_id, policy=policy)
    ownership = nullcontext() if measurement.exclusive else medicion.lock(measurement.directory, "attempt.lock")
    with ownership:
        try:
            measurement.start()
            client.measurement = measurement
            result = boot_attempt(client, contract, trust, job, root, adapter, reservation_id,
                                  policy=policy, measurement=measurement)
        except Exception as error:
            if not measurement.terminal.exists():
                measurement.finish(medicion.error_outcome(error), medicion.error_reason(error))
            raise
        finally:
            client.measurement = None
        outcome, reason = measurement.result
        measurement.finish(outcome, reason)
        return result


def boot_attempt(client, contract, trust, job, root, adapter, reservation_id=None, *, policy=None,
                 measurement=None):
    if policy is not None:
        authorize_job(contract, job, policy)
    admission = contract.validate("admission_request", job["admission"])
    profile = admission["profile"]
    if (admission["host_id"] != trust["host_id"] or admission["boot_id"] != BOOT_ID.read_text().strip()
            or admission["principal_id"] != OWNER or admission["backend"] != profile["backend"]
            or admission["profile_sha256"] != digest(profile)):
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
                 authorize_profile=policy.authorize if policy is not None else None, measurement=measurement)
    boot.write("admission.json", admission)
    boot.write("request.json", request)
    if measurement is not None:
        measurement.grant(authority.grant)
        measurement.tools_record("profile.json", {"profile": profile, "profile_sha256": admission["profile_sha256"]})
    try:
        result = boot.run(canonical(request))
    except OSError as error:
        if policy is not None and os.path.lexists(client.pending):
            raise OutcomeUnknown(client._load()["transaction_id"]) from error
        raise
    if measurement is not None:
        failure = boot.failure
        if failure is None:
            measurement.result = ("ok", "VERIFIED_AND_DEBIT_SIGNED")
        else:
            measurement.result = (medicion.error_outcome(failure), medicion.error_reason(failure))
    if policy is not None and result[2] is None:
        recovery = read_record(journal / "recovery-required.json")
        raise OutcomeUnknown(client._load()["transaction_id"], recovery) from boot.failure
    return result


def run_pair(client, contract, trust, descriptor, jobs, root, adapter, *, policy=None, attempt=None):
    contract.validate_pair(descriptor)
    if ((descriptor["host_id"], descriptor["boot_id"]) != (trust["host_id"], BOOT_ID.read_text().strip())
            or descriptor["design"] != "A/A" or len(jobs) != 2
            or jobs[0]["admission"]["request_id"] == jobs[1]["admission"]["request_id"]
            or jobs[0]["stage_identity"]["run_id"] == jobs[1]["stage_identity"]["run_id"]
            or any(job["admission"]["profile_sha256"] != descriptor["profile_sha256"]
                   or selected(job["stage_identity"], ("arm", "cell_id", "block_id"))
                   != {"arm": "A", **selected(descriptor, ("cell_id", "block_id"))} for job in jobs)):
        reject("INVALID_REQUEST")
    dispatch = run_attempt if attempt is None else attempt
    return run_reserved(client, descriptor, jobs, lambda job, reservation_id:
                        dispatch(client, contract, trust, job, root, adapter, reservation_id, policy=policy),
                        require_result=policy is not None)


def run_reserved(client, descriptor, jobs, dispatch, *, require_result):
    write_record(client.reservation, {"reservation_id": descriptor["reservation_id"]})
    try:
        client.paired_open(descriptor)
    except Refusal:
        if not os.path.lexists(client.pending):
            client.reservation.unlink()
            sync_directory(client.reservation.parent)
        raise
    try:
        results = []
        for job in jobs:
            result = dispatch(job, descriptor["reservation_id"])
            results.append(result)
            if result[2] is None or require_result and result[1] is None:
                break
    except BaseException:
        if not os.path.lexists(client.pending):
            client.close_reservation()
        raise
    if os.path.lexists(client.pending):
        raise OutcomeUnknown(client._load()["transaction_id"])
    return {"attempts": results, "pair_state": client.close_reservation()}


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


def signing_key(issuer, kid, key):
    def sign(value):
        record = {**value, "signer": {"iss": issuer, "kid": kid, "alg": "Ed25519"}}
        signature = key.sign(signing_bytes(record))
        record["signer"]["sig"] = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
        return record
    return (issuer, kid, key.public_key()), sign


def load_signers(config):
    tools, main = config["tools_signer"], config["main_signer"]
    public_key = load_pem_public_key(private_read(tools["key_path"], public=True))
    private_key = load_pem_private_key(private_read(main["key_path"]), password=None)
    if not isinstance(public_key, Ed25519PublicKey) or not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Ed25519 signer pins required")
    main_key, sign = signing_key(main["iss"], main["kid"], private_key)
    return (tools["iss"], tools["kid"], public_key), main_key, sign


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


def recovery_request(config, root, contract, binding, tools_key, *, current_boot=True):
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
            or grant["host_id"] != config["host_id"]
            or (current_boot and grant["boot_id"] != BOOT_ID.read_text().strip())
            or grant["principal_id"] != OWNER or grant["profile_sha256"] != digest(request["profile"])
            or grant["backend"] != "firecracker" or request["op"] != "create"):
        reject("GRANT_MISMATCH")
    return attempt, request, grant


def prepare_recovery_terminal(contract, attempt, grant, witness, main_key):
    contract.validate("reap_witness", witness)
    verify_signature(witness, *main_key)
    if selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING):
        reject("WITNESS_INVALID")
    checkpoint = attempt / "settlement.json"
    terminal = attempt / "terminal.json"
    if checkpoint.exists():
        saved = read_record(checkpoint)
        if saved["witness"] != witness or saved["terminal"].get("authority") != TOOLS_SOCKET:
            reject("WITNESS_INVALID")
        record_once(terminal, saved["terminal"])
    elif not terminal.exists():
        if witness["proof"]["kind"] != "never_started":
            # The preceding writer could persist the witness and release
            # transaction before publishing its guest outcome.
            if read_record(attempt / "witness.json") != witness:
                reject("WITNESS_INVALID")
            status = {"code": "OUTCOME_UNKNOWN", "reason": "ORIGINAL_NATIVE_RESULT_UNAVAILABLE"}
        else:
            status = {"code": "COORDINATOR_INTERRUPTED"}
        record_once(terminal, {"authority": TOOLS_SOCKET, **status})
    record_once(attempt / "witness.json", witness)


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
        checkpoint = attempt / "settlement.json"
        if checkpoint.exists():
            witness = read_record(checkpoint)["witness"]
        elif (attempt / "outcome.json").exists() and any((attempt / name).exists() for name in (
                "retirement.json", "native-retirement.json", "native-exits.json", "native-stop.json")):
            witness = recover_retired(config, root, contract, attempt, request, grant, claim, sign, main_key, policy,
                                      pending["transaction_id"])
        else:
            witness = recover_unstarted(config, root, contract, pending, attempt, request, grant, sign,
                                        main_key, policy)
    prepare_recovery_terminal(contract, attempt, grant, witness, main_key)
    receipt = client.release_claim(claim, witness)
    return settle_release(client, contract, attempt, grant, witness, receipt, tools_key, main_key)


def recovery_job(config, contract, attempt, request, grant):
    admission = contract.validate("admission_request", read_record(attempt / "admission.json"))
    pair = config.get("pair")
    jobs = [config["single"], *(pair["jobs"] if pair else ())]
    job = next((job for job in jobs if job["create_request_id"] == request["request_id"]
                and job["admission"] == admission), None)
    fields = ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")
    if (job is None or admission["request_id"] != grant["admission_request_id"]
            or selected(admission, fields) != selected(grant, fields)):
        reject("GRANT_MISMATCH")
    return job


def recover_retired(config, root, contract, attempt, request, grant, claim, sign, main_key, policy, transaction_id):
    binding = selected(grant, WITNESS_BINDING)
    outcome = read_record(attempt / "outcome.json")
    if (read_record(attempt / "launch-intent.json") != binding or outcome["binding"] != binding
            or outcome["terminal"].get("authority") != TOOLS_SOCKET):
        reject("WITNESS_INVALID")
    job = recovery_job(config, contract, attempt, request, grant)
    runtime, observe = (policy.prepare(job, grant, root) if policy is not None
                        else load_adapter(config)(job, grant))
    if not callable(observe):
        raise RuntimeFailure("custody observer required")
    retirement = attempt / "retirement.json"
    try:
        retired = read_record(retirement)
    except FileNotFoundError:
        if policy is None:
            raise RuntimeFailure("native retirement proof required")
        fence = read_record(attempt / "native-fence.json")
        if fence != {"invocation_id": runtime.name, "launch_fenced": True}:
            reject("WITNESS_INVALID")
        native = attempt / "native-retirement.json"
        try:
            saved = read_record(native)
        except FileNotFoundError:
            exits_path = attempt / "native-exits.json"
            try:
                exits = read_record(exits_path)
            except FileNotFoundError:
                try:
                    exits = runtime.exits_from_stop(read_record(attempt / "native-stop.json"))
                except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
                    raise OutcomeUnknown(transaction_id) from error
                record_once(exits_path, exits)
            # Tools requires a typed exit for both the runtime and supervisor.
            # Retain the observations and original claim for reconciliation.
            if any(member["exit"]["kind"] == "unobserved" for member in exits["members"]):
                raise OutcomeUnknown(transaction_id)
            saved = runtime.retirement_from_exits(exits)
            record_once(native, saved)
        runtime.resume_retirement(saved)
        retired = {"binding": binding, "proof": saved["proof"], "observed_mono_ns": str(time.monotonic_ns())}
        record_once(retirement, retired)
    if retired["binding"] != binding:
        reject("WITNESS_INVALID")
    proof, observed = retired["proof"], retired["observed_mono_ns"]
    evidence = observe(claim, proof, observed)
    witness = make_witness(contract, grant, proof, evidence, observed, sign, main_key)
    record_once(attempt / "settlement.json", {"terminal": outcome["terminal"], "witness": witness})
    return witness


def recover_unstarted(config, root, contract, pending, attempt, request, grant, sign, main_key, policy):
    # Launch intent without observed custody keeps the original claim fenced.
    if os.path.lexists(attempt / "launch-intent.json"):
        try:
            recovery = read_record(attempt / "recovery-required.json")
        except FileNotFoundError:
            recovery = None
        raise OutcomeUnknown(pending["transaction_id"], recovery)
    job = recovery_job(config, contract, attempt, request, grant)
    recovery = attempt / "claim-recovery.json"
    try:
        intent = read_record(recovery)
    except FileNotFoundError:
        intent = {"claim": pending["body"], "observed_mono_ns": str(time.monotonic_ns())}
        write_record(recovery, intent)
    if intent["claim"] != pending["body"]:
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
    evidence_ref = observe(pending["body"], proof, observed)
    return make_witness(contract, grant, proof, evidence_ref, observed, sign, main_key)


def recover_release(config, root, contract, client, witness, receipt):
    tools_key, main_key, _ = load_signers(config)
    attempt, _, grant = recovery_request(config, root, contract, witness, tools_key)
    prepare_recovery_terminal(contract, attempt, grant, witness, main_key)
    return settle_release(client, contract, attempt, grant, witness, receipt, tools_key, main_key)


def saved_release(config, root, contract, witness):
    tools_key, main_key, _ = load_signers(config)
    attempt, _, grant = recovery_request(config, root, contract, witness, tools_key)
    prepare_recovery_terminal(contract, attempt, grant, witness, main_key)
    path = attempt / "release.json"
    return read_record(path) if path.exists() else None


def completed_release(config, root, contract):
    releases = sorted(root.glob("*/release.json"))
    if not releases:
        return None
    tools_key, main_key, _ = load_signers(config)
    receipts = []
    for path in releases:
        receipt = read_record(path)
        attempt, request, grant = recovery_request(config, root, contract, receipt, tools_key, current_boot=False)
        if path.parent != attempt or read_record(attempt / "terminal.json").get("authority") != TOOLS_SOCKET:
            reject("WITNESS_INVALID")
        recovery_job(config, contract, attempt, request, grant)
        witness = contract.validate("reap_witness", read_record(attempt / "witness.json"))
        verify_signature(witness, *main_key)
        if selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING):
            reject("WITNESS_INVALID")
        receipts.append(verify_release(contract, receipt, grant, witness, tools_key))
    return max(receipts, key=lambda receipt: (int(receipt["released_mono_ns"]), receipt["attempt_id"]))


def require_reservation_replay():
    raise ReconciliationRequired({"outcome": "held", "code": "TOOLS_TRANSACTION_PENDING",
                                  "reason": "The original Tools reservation still needs reconciliation.",
                                  "retry_after": 1})


def run_config(config, *, replay_pending=False, live_lines=None, native=False, measurements=None, single=False):
    if config["mode"] != TOOLS_SOCKET:
        raise ValueError("owner configuration must select TOOLS_SOCKET")
    root = Path(config["journal_root"])
    info = root.lstat()
    if (root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError("a canonical private journal root is required")
    contract = Contract(config["contract_root"])
    policy = None
    if native or "tier1_policy" in config:
        if "tier" in config or "adapter" in config:
            raise UnsupportedProfile("The native boot owner rejects caller-selected tiers and adapters")
        from fc_boot_tier1 import Tier1Policy
        pin = config.get("tier1_policy")
        if not isinstance(pin, dict):
            raise UnsupportedProfile("An approved Tier 1 policy pin is required")
        value = decode(private_read(pin["path"]))
        if digest(value) != pin["sha256"]:
            raise UnsupportedProfile("The provisioned Tier 1 policy digest differs")
        policy = Tier1Policy(value)
    client = SocketTools(root, contract, config.get("socket_path"), tier1=policy is not None)
    with owned(root):
        if replay_pending:
            result = None
            reservation_state = None
            if os.path.lexists(client.pending):
                result = client.replay_pending(
                    recover_claim=lambda pending, reply: recover_claim(config, root, contract, client, pending, reply,
                                                                       policy=policy),
                    recover_release=lambda witness, receipt: recover_release(config, root, contract, client, witness,
                                                                             receipt),
                    before_release=lambda witness: saved_release(config, root, contract, witness))
            if os.path.lexists(client.reservation):
                reservation_state = client.close_reservation(replay=True)
                if reservation_state != "closed":
                    require_reservation_replay()
            if result is not None:
                return result
            receipt = completed_release(config, root, contract)
            if receipt is not None:
                return receipt
            if reservation_state is not None:
                return {"pair_state": reservation_state}
            reject("NO_RECOVERABLE_SETTLEMENT")
        if os.path.lexists(client.pending):
            raise OutcomeUnknown(client._load()["transaction_id"])
        if os.path.lexists(client.reservation):
            require_reservation_replay()
        if policy is not None:
            pair = config["pair"]
            contract.validate_pair(pair["reservation"])
            jobs = [config["single"]] if single else [config["single"], *pair["jobs"]]
            if any(len({field(job) for job in jobs}) != len(jobs) for field in
                   (lambda job: job["admission"]["request_id"], lambda job: job["create_request_id"],
                    lambda job: job["stage_identity"]["run_id"])):
                reject("INVALID_REQUEST")
            for job in jobs:
                authorize_job(contract, job, policy)
            admission = jobs[0]["admission"]
            batch_profile = (admission["profile_sha256"]
                             if admission["profile"]["image"]["name"] == BATCH_IMAGE_NAME else None)
            with live_markers(live_lines, jobs, batch_profile=batch_profile) as marker:
                if measurements is None:
                    result = run_jobs(config, root, contract, client, policy=policy)
                else:
                    result = run_jobs(config, root, contract, client, policy=policy,
                                      measurements=measurements, single=single)
                refusals = isolation_refusals(result, root)
                if refusals:
                    result["refusals"] = refusals
                complete = native_complete(result, jobs, single=single)
                if complete and (measurements is None or medicion.all_ok(measurements)):
                    if batch_profile is not None:
                        attempts = boot_attempts(result)
                        marker["release_receipt_ids"] = {receipt["attempt_id"]: receipt["receipt_id"]
                                                         for _, _, receipt in attempts}
                        marker["measurements"] = {receipt["attempt_id"]: measurement
                                                  for _, measurement, receipt in attempts}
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
        if response.get("code") == "ISOLATION_UNVERIFIED":
            terminal = root / receipt["attempt_id"] / "terminal.json"
            actions[response["request_id"]] = {
                "reason": read_record(terminal)["reason"],
                "retry_after": None,
                "next_command": shlex.join(["cat", "--", str(terminal)]),
            }
    return actions


def native_complete(result, jobs, *, single=False):
    from fc_boot_tier1 import CELL_IMAGE

    pair = result.get("pair", {})
    attempts = boot_attempts(result)
    if (len(jobs) != (1 if single else 3) or len(attempts) != len(jobs)
            or (not single and pair.get("pair_state") != "closed")):
        return False

    first_admission = jobs[0]["admission"]
    if first_admission["profile"]["image"]["name"] == BATCH_IMAGE_NAME and any(
            job["admission"]["profile_sha256"] != first_admission["profile_sha256"] for job in jobs[1:]):
        return False

    batch = {"commands": [{"n": n, "sum": sum(i * i for i in range(1, n + 1))} for n in BATCH_INPUTS],
             "authenticated_boots": 1, "verified_commands": len(BATCH_INPUTS),
             "verified_commands_per_boot": len(BATCH_INPUTS)}
    workloads = {CELL_IMAGE["name"]: 385, BATCH_IMAGE_NAME: batch}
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
    return len(attempt_ids) == len(receipt_ids) == len(jobs)


@contextmanager
def live_markers(path, jobs, *, batch_profile=None):
    if path is None:
        raise ValueError("The R7 live output path is required")
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("The R7 live output path must be canonical")
    run = secrets.token_hex(16)
    # The owner writes shared evidence outside the sandbox. The VMM does not
    # inherit the log or any other evidence descriptor.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW), "ab", buffering=0) as log:
        info = os.fstat(log.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise PermissionError("Unsafe R7 live output")

        def emit(event, **fields):
            record = {"event": event, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "front": "MAIN", "what": "FC-BOOT-L", "run": run, "resource": "fc", **fields}
            if batch_profile is not None:
                record.update(what="SCALER-B9", resource="fc", profile_sha256=batch_profile)
            row = canonical(record) + b"\n"
            if log.write(row) != len(row):
                raise OSError("Short R7 live record")
            os.fsync(log.fileno())

        marker = {"status": "failed"}
        emit("LIVE_START", attempts=dict(zip(("n1", "a1", "a2")[:len(jobs)],
                                             (job["stage_identity"]["run_id"] for job in jobs))))
        try:
            yield marker
        finally:
            emit("LIVE_END", **marker)


def single_reservation(pair):
    return {**pair, "reservation_id": pair["reservation_id"] + "-single", "draw_budget": 1}


def run_jobs(config, root, contract, client, *, policy=None, measurements=None, single=False):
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
    def attempt(client, contract, trust, job, root, adapter, reservation_id=None, *, policy=None):
        if measurements is None:
            return run_attempt(client, contract, trust, job, root, adapter, reservation_id, policy=policy)
        return run_attempt(client, contract, trust, job, root, adapter, reservation_id, policy=policy,
                           measurement=measurements[job["stage_identity"]["run_id"]])

    if single or (policy is not None and "qualification_id" in config):
        descriptor = single_reservation(config["pair"]["reservation"])
        contract.validate_pair(descriptor)
        job = config["single"]
        reserved = run_reserved(client, descriptor, [job], lambda job, reservation_id:
                                attempt(client, contract, trust, job, root, prepare, reservation_id, policy=policy),
                                require_result=True)
        if reserved["pair_state"] != "closed":
            require_reservation_replay()
        result = {"single": reserved["attempts"][0]}
    else:
        result = {"single": attempt(client, contract, trust, config["single"], root, prepare, policy=policy)}
    if single:
        return result
    if policy is not None and os.path.lexists(client.pending):
        raise OutcomeUnknown(client._load()["transaction_id"])
    if (not single and config["pair"] is not None and result["single"][2] is not None
            and (policy is None or result["single"][1] is not None)):
        descriptor, jobs = config["pair"]["reservation"], config["pair"]["jobs"]
        if measurements is None:
            result["pair"] = run_pair(client, contract, trust, descriptor, jobs, root, prepare, policy=policy)
        else:
            result["pair"] = run_pair(client, contract, trust, descriptor, jobs, root, prepare, policy=policy,
                                      attempt=attempt)
    return result


def main(argv=None, *, offline_fixture=False, report_failure=None, measurement=None, measurement_recovery=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    native = bool(argv and argv[0] == "fcbootl")
    if native:
        argv.pop(0)
    parser = argparse.ArgumentParser(
        prog="fcbootl" if native else None, description=__doc__,
        epilog="Set tools_signer.key_path to the Ed25519 SubjectPublicKeyInfo PEM exported by the Tools provisioner.")
    parser.add_argument("--config", required=True)
    parser.add_argument("--replay-pending", action="store_true")
    parser.add_argument("--inside-owner", action="store_true", help=argparse.SUPPRESS)
    if native:
        parser.add_argument("--socket", required=True, help="Absolute same-user Tools service socket")
        parser.add_argument("--live-lines", help="Existing operator-owned LIVE_LINES.jsonl")
        parser.add_argument("--tier", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if native and args.tier is not None:
            raise UnsupportedProfile("Caller tier overrides are forbidden")
        if not native and not args.replay_pending and not offline_fixture:
            raise UnsupportedProfile("Firecracker launch requires the native fcbootl command")
        if not args.inside_owner:
            command = [sys.executable, "-B", str(Path(__file__).resolve()), *(["fcbootl"] if native else []),
                       "--inside-owner", "--config", str(Path(args.config).resolve())]
            if native:
                command.extend(["--socket", args.socket])
                if args.live_lines is not None:
                    command.extend(["--live-lines", args.live_lines])
            if args.replay_pending:
                command.append("--replay-pending")
            return launch_owner(command)
        config = decode(private_read(args.config))
        if native:
            if config.get("socket_path") != args.socket:
                raise ValueError("The Tools socket must match the private owner configuration")
            if measurement is None or args.replay_pending:
                result = run_config(config, replay_pending=args.replay_pending, live_lines=args.live_lines, native=True)
            else:
                with medicion.measure_run(config, measurement, recovery=measurement_recovery) as (records, single):
                    result = run_config(config, live_lines=args.live_lines, native=True,
                                        measurements=records, single=single)
        else:
            result = run_config(config, replay_pending=args.replay_pending)
        print(canonical(result).decode())
        if args.replay_pending:
            return 0
        if native:
            single = isinstance(measurement, Path)
            jobs = [config["single"]] if single else [config["single"], *config["pair"]["jobs"]]
            complete = native_complete(result, jobs, single=single)
            if measurement is not None:
                complete = complete and medicion.all_ok(records)
            if not complete and report_failure is not None:
                error = RuntimeFailure("Firecracker qualification did not complete")
                error.reason = str(error)
                report_failure(error)
            return int(not complete)
        return int(any("code" in attempt[0] for attempt in boot_attempts(result))
                   or ("pair" in result and result["pair"]["pair_state"] != "closed"))
    except OutcomeUnknown as error:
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
        else:
            reply = {"outcome": "refused", "code": str(error), **getattr(error, "action", {})}
            reason = f"The boot owner refused the request ({reply['code']})"
        if native:
            diagnostic = shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "fcbootl", "--help"])
            reply = {"reason": reason, "retry_after": None, "next_command": diagnostic, **reply}
        print(canonical(reply).decode())
        return 1
    except (OSError, ValueError, KeyError, ValidationError, InvalidSignature, RuntimeFailure,
            subprocess.SubprocessError) as error:
        if report_failure is None:
            print(str(error), file=sys.stderr)
        else:
            report_failure(error)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
