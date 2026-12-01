#!/usr/bin/env python3
"""Run one headless MAIN managed restore against the same-user Tier 1 service."""

import argparse
from codecs import getincrementaldecoder
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import signal
import shlex
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jsonschema import ValidationError

from fc_boot import (BOOT_ID, Contract, Refusal, canonical, decode, digest, hash_bytes, make_witness,
                     selected, verify_release, verify_signature, write_record)
from fc_boot_owner import OWNER, OutcomeUnknown, launch_owner, load_signers, owned, read_record, record_once
from fc_restore_owner import BINDING, CHANNEL, FENCE, ManagedRestore, RestoreRefused, RestoreSocket, mark_checkpoint


UNIT = "vp-fcbootl-next.service"
TOOLS_PIN = "795f65f806a44441dcdd8b9c954eab4ddbb13c8a"
WHAT = "C7-managed-restore"
RESOURCE = "fc"
COMPLETION = "vp.c7_completion/v1"
ROLES = ("replacement", "old", "parent")
# How NativeTier1 closes an attempt it retires: a VMM it stopped, or one it never spawned.
CLOSURES = frozenset(("reaped", "never_started"))
# Only an unknown Tools outcome is recovered by replaying the episode.
RETRY = frozenset(("OUTCOME_UNKNOWN", "SERVER_BUSY"))
# Tools keeps the reservations of a restore from its transfer until it is settled.
HOLD_PHASES = frozenset(("transferred", "dispatch_pending", "completed"))
# A live episode keeps its custody this long while Tools answers busy or not at all.
BUSY_BUDGET = 5.0
MAX_LIVE_LINE_BYTES = 1 << 20
LEDGER_SCOPE_FIELDS = frozenset(("front", "event", "resource", "note", "what"))
LEDGER_UNIT = "fcbootl-next"
HOLD_OUTCOMES = HOLD_PHASES | {"fenced", "unavailable"}
HEX_ID = re.compile(r"[0-9a-f]{32}")
ATTEMPT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}")
PATH_ARGUMENTS = ("state", "socket", "live_lines", "contract_root", "restore_schema", "config", "launcher")
SETTLED = (OSError, ValueError, RuntimeError, InvalidSignature, ValidationError)
FAILURES = (Refusal, OSError, KeyError, TypeError, ValueError, InvalidSignature, ValidationError,
            RuntimeError, subprocess.SubprocessError, KeyboardInterrupt)
TOOLS_READY_EVIDENCE = ("Publish the active vp-fcbootl-next service and a READY note naming its socket, "
                        "unit, the pinned revision and the current systemd invocation ID.")
TOOLS_IDENTITY_EVIDENCE = ("Bind the activated Tools listener's identity to the admitted host, boot, "
                           "cutover, approved revision and signer.")
TOOLS_HELD_EVIDENCE = ("Reconcile restore {} held by Tools. After a transfer this Tools pin admits no "
                       "cancel, so the reservation stays held until Tools settles or releases it.")
NEW_STATE_EVIDENCE = "Every attempt of this episode is released. Provision a new state directory for another episode."
CUSTODY_EVIDENCE = ("Reconcile the attempt journals under {}. A claimed attempt without a release needs MAIN "
                    "custody recovery before another run.")
PROVISIONING_EVIDENCE = "Repair the private provisioning of the C7 driver: its check failed with {}."
JOURNAL_EVIDENCE = "Evidence under {} failed MAIN's verification ({}). Reconcile the journal."
DRIVER_EVIDENCE = {
    "OWNER_SCOPE_UNVERIFIED": "Start the driver only through its launcher, which creates the qualified MAIN scope.",
    "OWNER_DIRECTORY_UNVERIFIED": "Keep the state directory and every attempt journal UID-owned with mode 0700.",
    "LIVE_LINES_INVALID": "Repair the shared live ledger: a row is unparsable, or a scoped run has an invalid "
                          "identity or an unbalanced START and END pair.",
    "LIVE_LINES_WRITE_FAILED": "Free space on the filesystem that holds the shared live ledger.",
    "LIVE_LINES_SCAN_UNAVAILABLE": "Restore access to the shared live ledger and private temporary storage "
                                   "for verification.",
    "LIVE_FRONT_BUSY": "Wait for the existing Firecracker front to publish its matching END.",
}
DRIVER_FALLBACK = "Resolve {} in the C7 driver before another run."


def require(test, code):
    if not test:
        raise RestoreRefused(code)


def missing(path):
    return not os.path.lexists(path)


def code(error):
    return getattr(error, "reply", {}).get("code") or str(error) or type(error).__name__


def note(path, record):
    """Keep the first record of an ambiguous state; later cleanup must not mask the cause."""
    try:
        write_record(path, record)
    except FileExistsError:
        pass


def private_dir(path):
    info = path.lstat()
    require(path.is_absolute() and path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "OWNER_DIRECTORY_UNVERIFIED")


def published(path, document):
    """Confirm evidence that is already on disk. A missing or different record is a conflict."""
    try:
        require(path.lstat().st_mode & 0o222 == 0 and read_record(path) == document, "EVIDENCE_CONFLICT")
    except FileNotFoundError as error:
        raise RestoreRefused("EVIDENCE_CONFLICT") from error


def publish(directory, name, document, *, write=True):
    """Publish evidence once, or only confirm that the same bytes are already published."""
    path = directory / (name + ".json")
    if write:
        try:
            write_record(path, document, mode=0o400)
        except FileExistsError:
            pass
    published(path, document)
    return {"id": name, "sha256": digest(document)}


class LiveRestoreSocket(RestoreSocket):
    def _validate_reply(self, reply, request):
        if request["op"] != "identity":
            return super()._validate_reply(reply, request)
        if (not isinstance(reply, dict) or reply.get("schema") != "vp.fc_service_identity/v1"
                or reply.get("ready") is not True or type(reply.get("desk_enabled")) is not bool
                or any(reply.get(field) != value for field, value in self.expected_service.items())):
            raise RestoreRefused("TOOLS_NEXT_IDENTITY_UNVERIFIED")

    def qualify_service(self):
        """Bind the read-only identity reply to the protected owner pins and Unix peer."""
        request = {"op": "identity", "body": {}, "transaction_id": secrets.token_hex(16)}
        try:
            return self._exchange(canonical(request) + b"\n", request)
        except (OSError, ValueError, OutcomeUnknown) as error:
            raise RestoreRefused("TOOLS_NEXT_IDENTITY_UNVERIFIED") from error

    def call(self, op, body, *, transaction_id):
        # The same transaction ID is replayed, so Tools answers at most once. Custody stays
        # with this invocation for as long as the budget allows instead of ending the episode.
        deadline, delay = time.monotonic() + BUSY_BUDGET, 0.05
        while True:
            try:
                return super().call(op, body, transaction_id=transaction_id)
            except RestoreRefused as error:
                if error.reply["code"] not in RETRY or time.monotonic() + delay >= deadline:
                    raise
                time.sleep(delay)
                delay = min(2 * delay, 0.5)


class Episode:
    """Keep ambiguous native steps fenced and replay only durable evidence."""

    def __init__(self, root, evidence, restore_id, client, main_key, sign, admission, runtime):
        self.root = root
        self.evidence = evidence
        self.restore_id = restore_id
        self.client = client
        self.owner = ManagedRestore(client, main_key)
        self.sign = sign
        self.admission = admission
        self.runtime = runtime
        self.instances = {}
        self.claims = {}

    def request(self, role):
        return {**self.admission, "request_id": f"c7-{self.restore_id}-{role}"}

    def attempt(self, grant):
        attempt_id = grant["attempt_id"]
        require(ATTEMPT_ID.fullmatch(attempt_id), "GRANT_INVALID")
        path = self.root / attempt_id
        path.mkdir(mode=0o700, exist_ok=True)
        private_dir(path)
        record_once(path / "grant.json", grant)
        return path

    def seed(self, parent):
        """The point secret stays in the private owner journal and the sealed artifact."""
        path = self.attempt(parent) / "seed.json"
        if missing(path):
            try:
                write_record(path, {"seed": secrets.token_hex(32)}, mode=0o400)
            except FileExistsError:
                pass
        seed = read_record(path)["seed"]
        require(isinstance(seed, str) and re.fullmatch(r"[0-9a-f]{64}", seed), "OWNER_JOURNAL_UNVERIFIED")
        return seed

    def admit(self, role):
        request = self.request(role)
        grant_file = self.root / (role + "-grant.json")
        if missing(grant_file):
            grant = self.owner._call("grant", request)
            record_once(grant_file, grant)
        else:
            grant = read_record(grant_file)
        self.client.validate_grant(grant)
        require(grant["admission_request_id"] == request["request_id"]
                and selected(grant, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256"))
                == selected(request, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")),
                "GRANT_MISMATCH")
        require(grant["ram_reservation_bytes"] >= request["requested_ram_bytes"], "GRANT_INVALID")
        request = {"schema": "vp.boot_request/v1", "request_id": "create-" + request["request_id"],
                   "op": "create", "profile": request["profile"], "grant": grant}
        self.client.contract.validate("boot_request", request)
        attempt = self.attempt(grant)
        record_once(attempt / "request.json", request)
        claim = {**selected(grant, BINDING), "boot_owner": OWNER, "create_request_sha256": digest(request)}
        record_once(attempt / "claim-intent.json", claim)
        claimed = attempt / "claim.json"
        if missing(claimed):
            self.fresh(grant)
            reply = self.owner._call("claim", claim)
            require(reply["expires_mono_ns"] == grant["expires_mono_ns"], "GRANT_MISMATCH")
            record_once(claimed, claim)
        else:
            require(read_record(claimed) == claim, "GRANT_MISMATCH")
        self.claims[role] = (grant, claim)
        return grant, claim

    @staticmethod
    def fresh(grant):
        require(int(grant["issued_mono_ns"]) <= time.monotonic_ns() < int(grant["expires_mono_ns"]),
                "GRANT_EXPIRED")

    def launch(self, role, grant, point=None, parent=None):
        self.fresh(grant)
        attempt = self.attempt(grant)
        seed = self.seed(parent)
        self.begin(attempt / "launch-intent.json", {"role": role, "checkpoint": point})
        instance = self.runtime.prepare(grant, attempt)
        self.instances[role] = instance
        instance.launch(point, seed)

    @staticmethod
    def begin(path, body):
        try:
            write_record(path, body)
        except FileExistsError as error:
            raise RestoreRefused("NATIVE_RESULT_UNPROVED", outcome="held") from error

    def observe(self, role, phase):
        require(role in self.instances, "NATIVE_RESULT_UNPROVED")
        record = self.instances[role].read()
        require(type(record) is dict and set(record) == {"value", "observation_id"}
                and isinstance(record["value"], str) and re.fullmatch(r"[0-9a-f]{64}", record["value"])
                and isinstance(record["observation_id"], str)
                and re.fullmatch(r"[0-9a-f]{64}", record["observation_id"]), "READBACK_UNVERIFIED")
        record_once(self.root / (phase + ".json"), record)
        return record

    def checkpoint(self, parent):
        identifier = "c7-" + self.restore_id
        intent = self.root / "mark-intent.json"
        checkpoint_file = self.root / "checkpoint.json"
        if missing(checkpoint_file):
            self.begin(intent, {"point": identifier})
            instance = self.instances["parent"]
            instance.act(digest(["c7-baseline", self.restore_id]))
            baseline = self.observe("parent", "baseline")
            require(baseline["value"] == digest(["c7-baseline", self.restore_id]), "READBACK_UNVERIFIED")
            instance.mark(self.evidence / (identifier + ".disk"))
            checkpoint = mark_checkpoint(self.client, self.evidence, identifier, parent)
            record_once(checkpoint_file, checkpoint)
            return checkpoint
        return read_record(checkpoint_file)

    def reap(self, role, grant, claim):
        attempt = self.attempt(grant)
        witness = attempt / "witness.json"
        if missing(witness):
            require(role in self.instances, "CUSTODY_UNPROVED")
            self.begin(attempt / "retirement-intent.json", claim)
            proof, observations = self.instances[role].retire()
            # A VMM that was never spawned closes on the same proved evidence as a reaped one.
            require(proof["kind"] in CLOSURES and observations["scope_gone"] is True
                    and observations["surviving_pids"] == [], "CUSTODY_UNPROVED")
            observed = str(time.monotonic_ns())
            ref = self.instances[role].observe(claim, proof, observed)
            record_once(witness, make_witness(self.client.contract, grant, proof, ref, observed,
                                             self.sign, self.owner.main_key))
        self.instances.pop(role, None)
        signed = read_record(witness)
        self.owner._check_witness(signed, grant)
        record_once(attempt / "terminal.json",
                    {"outcome": signed["proof"]["kind"], "witness_sha256": digest(signed)})
        return signed

    def terminal(self, grant, witness, receipt, *, write=True):
        self.owner._check_witness(witness, grant)
        verify_release(self.client.contract, receipt, grant, witness, self.client.tools_key)
        release = self.root / grant["attempt_id"] / "release.json"
        if write:
            record_once(release, receipt)
        else:
            # A replay reads the journal. It never repairs it.
            require(not missing(release) and read_record(release) == receipt, "EVIDENCE_CONFLICT")
        return receipt

    def release(self, role, grant, claim):
        witness = self.reap(role, grant, claim)
        release = self.attempt(grant) / "release.json"
        receipt = self.owner.retire(grant, witness) if missing(release) else read_record(release)
        return self.terminal(grant, witness, receipt)

    def prove_old_release(self, permit):
        old, _ = self.claims["old"]
        old_witness = read_record(self.attempt(old) / "witness.json")
        self.terminal(old, old_witness, permit["release_receipt"])

    def dispatch(self, permit):
        self.prove_old_release(permit)
        self.claims["replacement"] = (
            permit["grant"], {**permit["child"], "boot_owner": OWNER,
                              "create_request_sha256": permit["channel_sha256"]})
        record_once(self.root / "permit.json", permit)
        self.launch("replacement", permit["grant"], permit["checkpoint"], self.claims["parent"][0])

    def readback(self, permit):
        self.prove_old_release(permit)
        report = self.root / "readback.json"
        if not missing(report):
            evidence = read_record(report)
            self.match_readback(permit, evidence)
            return publish(self.evidence, "c7-" + self.restore_id + "-readback", evidence)
        if not {"replacement", "parent"} <= self.instances.keys():
            return None
        self.observe("replacement", "restored")
        self.observe("parent", "parent-after")
        effect = read_record(self.root / "effect.json")
        evidence = {"schema": "vp.restore_effect/v1", **selected(permit, (*FENCE, *CHANNEL, "dispatch_transaction_id")),
                    "effect_count": 1, "effect_sha256": digest(effect)}
        self.match_readback(permit, evidence)
        record_once(report, evidence)
        return publish(self.evidence, "c7-" + self.restore_id + "-readback", evidence)

    def match_readback(self, permit, evidence):
        fields = (*FENCE, *CHANNEL, "dispatch_transaction_id")
        baseline, changed, restored, parent = (
            read_record(self.root / (name + ".json")) for name in ("baseline", "changed", "restored", "parent-after")
        )
        effect = read_record(self.root / "effect.json")
        require(selected(evidence, fields) == selected(permit, fields)
                and evidence["effect_count"] == 1 and evidence["effect_sha256"] == digest(effect)
                and effect == {"restore_id": self.restore_id, "old_child": permit["old_child"],
                               "baseline": baseline, "changed": changed}
                and baseline["value"] == restored["value"] == parent["value"] != changed["value"]
                and len({item["observation_id"] for item in (baseline, changed, restored, parent)}) == 4,
                "READBACK_UNVERIFIED")

    def status(self):
        return self.client.call("restore-status", {"restore_id": self.restore_id},
                                transaction_id=secrets.token_hex(16))

    def journal_grant(self, attempt):
        private_dir(attempt)
        grant = read_record(attempt / "grant.json")
        self.client.validate_grant(grant)
        require(grant["attempt_id"] == attempt.name and any(
            grant["admission_request_id"] == self.request(role)["request_id"] for role in ROLES)
            and selected(grant, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256"))
            == selected(self.admission, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")),
            "OWNER_JOURNAL_UNVERIFIED")
        return grant

    def retired(self, attempts, state):
        """Prove every known reservation closed under this episode's signed binding."""
        released = {}
        for attempt in attempts:
            release = attempt / "release.json"
            if not missing(release):
                grant = self.journal_grant(attempt)
                witness = read_record(attempt / "witness.json")
                receipt = self.terminal(grant, witness, read_record(release), write=False)
                released[attempt.name] = grant, receipt
        for role in ROLES:
            path = self.root / (role + "-grant.json")
            if not missing(path):
                grant = read_record(path)
                self.client.validate_grant(grant)
                if grant["attempt_id"] not in released:
                    return False
                require(grant == released[grant["attempt_id"]][0]
                        and grant["admission_request_id"] == self.request(role)["request_id"],
                        "OWNER_JOURNAL_UNVERIFIED")
        if state is not None:
            if state["outcome"] != "canceled":
                return False
            for role in ("parent", "old_child"):
                binding = state[role]
                if binding["attempt_id"] not in released:
                    return False
                grant, receipt = released[binding["attempt_id"]]
                require(selected(grant, BINDING) == binding
                        and (role != "old_child" or receipt == state["release_receipt"]),
                        "OWNER_JOURNAL_UNVERIFIED")
        return bool(released) and len(released) == len(attempts)

    def cancel(self, state):
        """Tools releases the old child through cancel while no transfer followed the fence."""
        old, old_claim = self.claims["old"]
        try:
            witness = self.reap("old", old, old_claim)
            canceled = self.owner._call("restore-cancel", {"restore_id": self.restore_id, "reap_witness": witness})
            require(canceled["outcome"] == "canceled", "RESTORE_CANCEL_UNVERIFIED")
            self.terminal(old, witness, canceled["release_receipt"])
            return canceled
        except SETTLED as error:
            note(self.attempt(old) / "custody-hold.json", {"reason": type(error).__name__, "code": code(error),
                                                           "outcome": "held"})
            return state

    def close(self, roles, *, release):
        """Retire the custody this invocation still holds, one role at a time."""
        for role in roles:
            if role not in self.instances:
                continue
            grant, claim = self.claims[role]
            try:
                (self.release if release else self.reap)(role, grant, claim)
            except SETTLED as error:
                note(self.attempt(grant) / "custody-hold.json", {"reason": type(error).__name__, "code": code(error),
                                                                 "outcome": "held"})

    def hold(self, state, cause):
        """Record the Tools phase that keeps the reservations and the class of the latest failure."""
        path = self.root / "hold.json"
        record = {"restore_id": self.restore_id, "outcome": state["outcome"], "code": cause,
                  "dispatch_transaction_id": state.get("dispatch_transaction_id")}
        try:
            write_record(path, record)
        except FileExistsError:
            first = read_record(path)
            require(first.get("restore_id") == self.restore_id, "OWNER_JOURNAL_UNVERIFIED")
            # A later failure supersedes the class of the earlier one. The first cause stays on record.
            write_record(path, {**first, "first_code": first.get("first_code", first.get("code")), "code": cause,
                                "outcome": first["outcome"] if state["outcome"] == "unavailable" else state["outcome"],
                                "dispatch_transaction_id": record["dispatch_transaction_id"]
                                or first.get("dispatch_transaction_id")}, replace=True)

    def abort(self, cause):
        """Settle custody after a failure.

        Before a transfer every launch retires through an ordinary Tools release.
        After the fence Tools still owns the reservations: a fence that never
        transferred is canceled and the parent released; once a transfer or a
        dispatch happened Tools admits no release, so live custody is reaped
        behind a signed witness and the reservation stays held with Tools.
        """
        if missing(self.root / (self.restore_id + "-intent.json")):
            self.close(ROLES, release=True)
            return
        try:
            state = self.status()
        except SETTLED as error:
            state = {"outcome": "unavailable", "code": code(error)}
        if state["outcome"] == "fenced" and "old" in self.claims:
            state = self.cancel(state)
        if state["outcome"] == "canceled":
            self.close(("parent",), release=True)
            return
        self.close(ROLES, release=False)
        self.hold(state, cause)

    def outcome(self, permit, releases):
        """Derive the completed record from evidence on disk, never from stored observations.

        Nothing is written here: the readback evidence was published before settlement
        and every release receipt must already be in its attempt journal.
        """
        evidence = read_record(self.root / "readback.json")
        reference = publish(self.evidence, "c7-" + self.restore_id + "-readback", evidence, write=False)
        self.match_readback(permit, evidence)
        for binding, receipt in zip(("parent", "old_child", "child"), releases, strict=True):
            grant = permit[binding]
            attempt = self.root / grant["attempt_id"]
            self.terminal(self.journal_grant(attempt), read_record(attempt / "witness.json"), receipt,
                          write=False)
        return {"schema": COMPLETION, "outcome": "completed", "restore_id": self.restore_id,
                "checkpoint": permit["checkpoint"], "dispatch_transaction_id": permit["dispatch_transaction_id"],
                "readback": reference, "baseline": read_record(self.root / "baseline.json"),
                "restored": read_record(self.root / "restored.json"), "releases": list(releases)}

    def replay(self):
        """Re-derive a completed episode and require MAIN's signature over every printed field."""
        done = self.root / "result.json"
        if missing(done):
            return None
        stored = read_record(done)
        require(isinstance(stored, dict) and stored.get("schema") == COMPLETION
                and stored.get("restore_id") == self.restore_id, "OWNER_JOURNAL_UNVERIFIED")
        verify_signature(stored, *self.owner.main_key)
        permit = read_record(self.root / "permit.json")
        releases = [read_record(self.root / permit[key]["attempt_id"] / "release.json")
                    for key in ("parent", "old_child", "child")]
        require(stored == self.sign(self.outcome(permit, releases)), "OWNER_JOURNAL_UNVERIFIED")
        return stored

    def run(self):
        replay = self.replay()
        if replay is not None:
            return replay
        record_once(self.root / "episode.json", {"restore_id": self.restore_id, "admission": self.admission})
        parent, parent_claim = self.admit("parent")
        if missing(self.root / "checkpoint.json"):
            self.launch("parent", parent, parent=parent)
        point = self.checkpoint(parent)
        old, old_claim = self.admit("old")
        effect_path = self.root / "effect.json"
        if missing(effect_path):
            self.launch("old", old, point, parent)
            baseline = read_record(self.root / "baseline.json")
            old_before = self.observe("old", "old-before")
            require(old_before["value"] == baseline["value"], "READBACK_UNVERIFIED")
            changed = digest(["c7-act", self.restore_id])
            self.begin(self.root / "act-intent.json", {"value": changed})
            self.instances["old"].act(changed)
            observed = self.observe("old", "changed")
            require(observed["value"] == changed and changed != baseline["value"], "READBACK_UNVERIFIED")
            # This durable record survives the guest rollback.
            record_once(effect_path, {"restore_id": self.restore_id, "old_child": selected(old, BINDING),
                                      "baseline": baseline, "changed": observed})
        settled = self.owner.back(
            restore_id=self.restore_id, checkpoint=point, parent=parent, old_child=old, old_claim=old_claim,
            replacement=self.request("replacement"), reap_old=lambda: self.reap("old", old, old_claim),
            dispatch=self.dispatch, readback=self.readback)
        old_release = self.terminal(old, self.reap("old", old, old_claim), settled["release_receipt"])
        replacement = settled["grant"]
        replacement_claim = {**settled["child"], "boot_owner": OWNER,
                             "create_request_sha256": settled["channel_sha256"]}
        replacement_release = self.release("replacement", replacement, replacement_claim)
        parent_release = self.release("parent", parent, parent_claim)
        readback = self.readback(settled)
        require(readback is not None and readback == settled["evidence_ref"], "READBACK_UNVERIFIED")
        result = self.sign(self.outcome(settled, (parent_release, old_release, replacement_release)))
        record_once(self.root / "result.json", result)
        return result


@contextmanager
def ledger_file(path, write=False):
    flags = (os.O_RDWR | os.O_APPEND) if write else os.O_RDONLY
    try:
        opened = os.fdopen(os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK), "r+b" if write else "rb",
                           buffering=0 if write else -1)
    except OSError as error:
        raise RestoreRefused("LIVE_LINES_SCAN_UNAVAILABLE") from error
    with opened as stream:
        try:
            info = os.fstat(stream.fileno())
            require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and info.st_nlink == 1 and not info.st_mode & 0o002
                    and (not info.st_mode & 0o020 or info.st_gid == os.getgid()), "LIVE_LINES_INVALID")
            fcntl.flock(stream, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        except OSError as error:
            raise RestoreRefused("LIVE_LINES_SCAN_UNAVAILABLE") from error
        yield stream


class OversizedLedgerRow:
    """Validate one JSON object without buffering its values or nested keys."""

    SPACE = re.compile(r"[ \t\r\n]+")
    STRING_TEXT = re.compile(r'[^"\\\x00-\x1f]+')
    DIGITS = re.compile(r"[0-9]+")
    STACK_MEMORY = 16 << 10

    def __init__(self, stream, first):
        self.stream = stream
        self.decode = getincrementaldecoder("utf-8")()
        self.text, self.offset, self.final = "", 0, False
        self.fields = {}
        self.load(first)

    def load(self, raw):
        self.final = not raw or raw.endswith(b"\n")
        self.text = self.decode.decode(raw, final=self.final)
        self.offset = 0

    def peek(self):
        while self.offset == len(self.text) and not self.final:
            self.load(self.stream.readline(MAX_LIVE_LINE_BYTES + 1))
        return self.text[self.offset:self.offset + 1]

    def take(self, char):
        if self.peek() != char:
            return False
        self.offset += 1
        return True

    def expect(self, char):
        require(self.take(char), "LIVE_LINES_INVALID")

    def match(self, pattern):
        self.peek()
        match = pattern.match(self.text, self.offset)
        if match is None:
            return ""
        self.offset = match.end()
        return match[0]

    def spaces(self):
        while self.match(self.SPACE):
            continue

    def string(self, field=None):
        self.expect('"')
        keep = field in LEDGER_SCOPE_FIELDS or field == "key"
        kept, names_unit = "", False
        while not self.take('"'):
            part = self.match(self.STRING_TEXT)
            if not part:
                self.expect("\\")
                escape = self.peek()
                require(bool(escape), "LIVE_LINES_INVALID")
                self.offset += 1
                if escape == "u":
                    for _ in range(4):
                        digit = self.peek()
                        require(bool(digit) and digit in "0123456789abcdefABCDEF", "LIVE_LINES_INVALID")
                        escape += digit
                        self.offset += 1
                part = decode(('"\\' + escape + '"').encode("utf-8"))
            if field == "note":
                if not names_unit:
                    text = kept + part
                    names_unit = LEDGER_UNIT in text
                    kept = text[-(len(LEDGER_UNIT) - 1):]
            elif keep:
                keep = len(kept) + len(part) <= 64
                if keep:
                    kept += part
        return names_unit if field == "note" else kept if keep else None

    def digits(self):
        require(bool(self.match(self.DIGITS)), "LIVE_LINES_INVALID")
        while self.match(self.DIGITS):
            continue

    def number(self):
        self.take("-")
        if not self.take("0"):
            digit = self.peek()
            require(bool(digit) and digit in "123456789", "LIVE_LINES_INVALID")
            self.digits()
        if self.take("."):
            self.digits()
        if self.take("e") or self.take("E"):
            if not self.take("+"):
                self.take("-")
            self.digits()

    def scalar(self, field):
        char = self.peek()
        if char == '"':
            return self.string(field)
        if char in ("t", "f", "n"):
            for part in {"t": "true", "f": "false", "n": "null"}[char]:
                self.expect(part)
        else:
            self.number()
        return None

    def object(self):
        self.expect("{")
        self.spaces()
        if self.take("}"):
            return
        # Keep only the closing delimiter of each ancestor. Deep inputs spill to a private file.
        with tempfile.SpooledTemporaryFile(max_size=self.STACK_MEMORY) as ancestors:
            depth, delimiter = 0, "}"
            while True:
                field = None
                if delimiter == "}":
                    key = self.string("key" if depth == 0 else None)
                    if key in LEDGER_SCOPE_FIELDS:
                        require(key not in self.fields, "LIVE_LINES_INVALID")
                        field = key
                    self.spaces()
                    self.expect(":")
                    self.spaces()
                opening = self.peek()
                if opening in ("{", "["):
                    self.offset += 1
                    if field is not None:
                        self.fields[field] = None
                    nested = "}" if opening == "{" else "]"
                    self.spaces()
                    if not self.take(nested):
                        ancestors.seek(depth)
                        ancestors.write(delimiter.encode("ascii"))
                        depth += 1
                        delimiter = nested
                        continue
                else:
                    value = self.scalar(field)
                    if field is not None:
                        self.fields[field] = value
                self.spaces()
                while self.take(delimiter):
                    if depth == 0:
                        return
                    depth -= 1
                    ancestors.seek(depth)
                    delimiter = ancestors.read(1).decode("ascii")
                    self.spaces()
                self.expect(",")
                self.spaces()

    def outside_scope(self):
        self.spaces()
        self.object()
        self.spaces()
        require(not self.peek(), "LIVE_LINES_INVALID")
        return (self.fields.get("resource") != RESOURCE and self.fields.get("what") not in
                (WHAT, UNIT.removesuffix(".service")) and not (
                    self.fields.get("front") == "Tools" and self.fields.get("event") == "READY"
                    and self.fields.get("note")))


def rows(stream):
    try:
        stream.seek(0)
        for line, raw in enumerate(iter(lambda: stream.readline(MAX_LIVE_LINE_BYTES + 1), b""), 1):
            try:
                if len(raw) > MAX_LIVE_LINE_BYTES:
                    require(OversizedLedgerRow(stream, raw).outside_scope(), "LIVE_LINES_INVALID")
                else:
                    try:
                        row = decode(raw)
                    except RecursionError:
                        require(OversizedLedgerRow(stream, raw).outside_scope(), "LIVE_LINES_INVALID")
                    else:
                        require(isinstance(row, dict), "LIVE_LINES_INVALID")
                        yield row
            except (ValueError, RecursionError) as error:
                failure = RestoreRefused("LIVE_LINES_INVALID")
                failure.reply["ledger_line"] = line
                raise failure from error
    except OSError as error:
        raise RestoreRefused("LIVE_LINES_SCAN_UNAVAILABLE") from error


def endpoint(socket_path):
    try:
        address = socket_path.lstat()
    except FileNotFoundError as error:
        raise RestoreRefused("TOOLS_NEXT_NOT_READY") from error
    require(socket_path.resolve(strict=True) == socket_path and stat.S_ISSOCK(address.st_mode)
            and address.st_uid == os.getuid() and stat.S_IMODE(address.st_mode) == 0o600,
            "TOOLS_NEXT_SOCKET_UNVERIFIED")
    return address.st_dev, address.st_ino, address.st_ctime_ns


def service():
    """The main PID and invocation ID of the Tools service active now."""
    unit = subprocess.run(["systemctl", "--user", "show", UNIT, "--property=ActiveState", "--property=MainPID",
                           "--property=InvocationID"], check=False, capture_output=True, text=True, timeout=5)
    fields = dict(line.split("=", 1) for line in unit.stdout.splitlines() if "=" in line)
    pid, invocation = fields.get("MainPID", ""), fields.get("InvocationID", "")
    require(unit.returncode == 0 and fields.get("ActiveState") == "active" and pid.isdecimal() and int(pid) > 1
            and re.fullmatch(r"[0-9a-f]{32}", invocation) and invocation != "0" * 32, "TOOLS_NEXT_NOT_READY")
    return int(pid), invocation


def ready_record(row, socket_path, active):
    """A READY note counts only for this service invocation, socket and pinned revision."""
    if (row.get("event") != "READY" or row.get("front") != "Tools" or type(row.get("rc")) is not int
            or row["rc"] != 0 or not isinstance(row.get("note"), str)):
        return False
    _pid, invocation = active
    expected = {"unit": UNIT.removesuffix(".service"), "socket": str(socket_path), "pin": TOOLS_PIN,
                "invocation": invocation}
    tokens = {}
    for word in row["note"].split():
        tokens.setdefault(word.partition("=")[0], set()).add(word)
    return all(tokens.get(key) == {f"{key}={value}"} for key, value in expected.items())


def qualified_peer(socket_path, live_lines, prepare=None):
    active = service()
    identity = endpoint(socket_path)

    def matches_ready(row):
        return ready_record(row, socket_path, active)

    def confirm_active():
        require(service() == active and endpoint(socket_path) == identity,
                "TOOLS_NEXT_INVOCATION_CHANGED")

    with ledger_file(live_lines) as stream:
        matched = False
        for row in rows(stream):
            if matches_ready(row):
                matched = True
        require(matched, "TOOLS_NEXT_READY_UNBOUND")
    prepared = active[0] if prepare is None else prepare(active[0], confirm_active, matches_ready)
    confirm_active()
    return prepared


def log_row(stream, invocation, restore_id, event, **fields):
    row = canonical({"at": datetime.now(timezone.utc).isoformat(), "event": event, "front": "MAIN",
                     "resource": RESOURCE, "run_id": invocation, "restore_id": restore_id,
                     "what": WHAT, **fields}) + b"\n"
    size = stream.seek(0, os.SEEK_END)
    if size and os.pread(stream.fileno(), 1, size - 1) != b"\n":
        row = b"\n" + row
    require(stream.write(row) == len(row), "LIVE_LINES_WRITE_FAILED")
    os.fsync(stream.fileno())


def unfinished(stream, restore_id, matches_ready=None):
    # Use a disposable file-backed index so unmatched START records cannot accumulate in RAM.
    try:
        with tempfile.TemporaryDirectory(prefix="c7-ledger-") as scratch, closing(
                sqlite3.connect(Path(scratch) / "open-runs.sqlite3")) as index:
            index.execute("PRAGMA journal_mode=OFF")
            index.execute("PRAGMA cache_size=-1024")
            index.execute("CREATE TABLE open_runs (front TEXT, what TEXT, invocation TEXT, episode TEXT,"
                          " UNIQUE (front, what, invocation))")
            ready = matches_ready is None
            for row in rows(stream):
                if not ready and matches_ready(row):
                    ready = True
                event = row.get("event")
                if row.get("resource") != RESOURCE or event not in ("START", "END", "LIVE_START", "LIVE_END"):
                    continue
                front, what = row.get("front"), row.get("what")
                invocation = row.get("run" if event.startswith("LIVE_") else "run_id")
                episode = row.get("restore_id")
                require(all(isinstance(value, str) and value for value in (front, what, invocation)),
                        "LIVE_LINES_INVALID")
                if (front, what) == ("MAIN", WHAT):
                    require(isinstance(episode, str) and HEX_ID.fullmatch(episode) and HEX_ID.fullmatch(invocation),
                            "LIVE_LINES_INVALID")
                key = tuple(json.dumps(value) for value in (front, what, invocation))
                if event.endswith("START"):
                    index.execute("INSERT INTO open_runs VALUES (?, ?, ?, ?)", (*key, json.dumps(episode)))
                else:
                    (stored,) = index.execute(
                        "DELETE FROM open_runs WHERE (front, what, invocation) = (?, ?, ?) RETURNING episode", key
                    ).fetchone() or (None,)
                    require(stored is not None and json.loads(stored) == episode, "LIVE_LINES_INVALID")
            require(ready, "TOOLS_NEXT_READY_UNBOUND")
            scope = tuple(json.dumps(value) for value in ("MAIN", WHAT, restore_id))
            require(index.execute("SELECT 1 FROM open_runs WHERE (front, what, episode) != (?, ?, ?) LIMIT 1",
                                  scope).fetchone() is None, "LIVE_FRONT_BUSY")
            for (invocation,) in index.execute("SELECT invocation FROM open_runs ORDER BY rowid"):
                yield json.loads(invocation)
    except sqlite3.IntegrityError as error:
        raise RestoreRefused("LIVE_LINES_INVALID") from error
    except (OSError, sqlite3.Error) as error:
        raise RestoreRefused("LIVE_LINES_SCAN_UNAVAILABLE") from error


def check_live_front(path, restore_id, matches_ready=None):
    with ledger_file(path) as stream, closing(unfinished(stream, restore_id, matches_ready)) as open_runs:
        next(open_runs, None)


@contextmanager
def live_episode(live_lines, restore_id, replay, confirm_active, matches_ready):
    """A replay closes an interrupted START as completed only after its evidence verified."""
    with ledger_file(live_lines, write=True) as stream, closing(
            unfinished(stream, restore_id, matches_ready)) as open_runs:
        # READY and exclusivity must hold in the locked ledger before the first append.
        invocation = next(open_runs, None)
        had_open_run = invocation is not None
        confirm_active()
        while invocation is not None:
            status = "completed" if replay is not None else "interrupted"
            log_row(stream, invocation, restore_id, "END", status=status)
            invocation = next(open_runs, None)
        if replay is not None:
            yield
            return
        if had_open_run:
            confirm_active()
        invocation = secrets.token_hex(16)
        log_row(stream, invocation, restore_id, "START")
    status = "failed"
    try:
        yield
        status = "completed"
    except RestoreRefused as error:
        status = error.reply["outcome"]
        raise
    finally:
        with ledger_file(live_lines, write=True) as stream:
            log_row(stream, invocation, restore_id, "END", status=status)


def validate_scope():
    group = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
    scope = Path("/sys/fs/cgroup") / group
    require(re.fullmatch(r"mv-fcbootl-[0-9a-f]{16}\.scope", scope.name) is not None
            and "newton-ia.slice" in scope.parts and os.sched_getaffinity(0) == set(range(16))
            and os.getuid() != 0 and not {"DISPLAY", "WAYLAND_DISPLAY"} & os.environ.keys()
            and (scope / "memory.high").read_text().strip() == str(6 << 30)
            and (scope / "memory.max").read_text().strip() == str(8 << 30),
            "OWNER_SCOPE_UNVERIFIED")


def verified_profile(args):
    try:
        config = read_record(args.config)
    except FileNotFoundError as error:
        raise RestoreRefused("C7_PROVISIONING_ABSENT") from error
    require(isinstance(config, dict)
            and set(config) == {"service_config", "service_sha256", "service_revision",
                                "admission", "tools_signer", "main_signer", "runtime"}
            and isinstance(config["service_revision"], str)
            and re.fullmatch(r"[0-9a-f]{40}", config["service_revision"]), "C7_PROVISIONING_UNVERIFIED")
    service_config = read_record(config["service_config"])
    require(digest(service_config) == config["service_sha256"] and service_config["auth_mode"] == "same_user"
            and service_config["socket_path"] == str(args.socket) and service_config.get("cutover_sha256"),
            "TOOLS_NEXT_CONFIG_UNVERIFIED")
    contract = Contract(args.contract_root)
    admission = config["admission"]
    contract.validate("admission_request", {**admission, "request_id": "c7-preflight"})
    profile = admission["profile"]
    pins = service_config["profiles"].get(admission["profile_sha256"], {})
    require(admission["principal_id"] == OWNER and admission["backend"] == profile["backend"] == "firecracker"
            and admission["host_id"] == service_config["host_id"]
            and admission["boot_id"] == BOOT_ID.read_text().strip()
            and digest(profile) == admission["profile_sha256"]
            and profile["credential_free"] is True and profile.get("credential_provenance")
            and profile["persistence"]["snapshot"] is True
            and profile["class"] == "headless" and profile["network_policy"] == {"mode": "none"}
            and profile["trust_class"] == "operator_owned"
            and all(profile.get(field) is False for field in ("untrusted_input", "web_input", "speculative"))
            and type(pins.get("tier")) is int and pins["tier"] == 1 and "lanes" not in pins
            and pins["guardian_sha256"] == profile["guardian_policy_sha256"]
            and pins["credential_provenance"] == profile["credential_provenance"],
            "C7_TIER1_PROFILE_UNVERIFIED")
    return config, service_config, contract, admission, pins


def setup(args, peer, root):
    config, service_config, contract, admission, pins = verified_profile(args)
    evidence = Path(service_config["evidence_root"])
    private_dir(evidence)
    tools_key, main_key, sign = load_signers(config)
    for key, issuer in ((tools_key, "viewpoint-tools"), (main_key, OWNER)):
        require(key[:2] == (issuer, hash_bytes(key[2].public_bytes(Encoding.Raw, PublicFormat.Raw))),
                "C7_SIGNER_UNVERIFIED")
    if "signer" in service_config:
        require(tools_key[:2] == (service_config["signer"]["iss"], service_config["signer"]["kid"]),
                "C7_SIGNER_UNVERIFIED")
    require(Path(config["main_signer"]["key_path"]) == Path(service_config["ledger_root"]) / "fcbootl-witness.pem",
            "C7_SIGNER_UNVERIFIED")
    client = LiveRestoreSocket(root, contract, args.socket, args.restore_schema, tools_key, peer_pid=peer)
    client.expected_service = {"host_id": admission["host_id"], "boot_id": admission["boot_id"],
                               "auth_mode": "same_user", "revision": config["service_revision"],
                               "cutover_sha256": service_config["cutover_sha256"],
                               "signer": {"iss": tools_key[0], "kid": tools_key[1], "alg": "Ed25519"}}
    from fc_restore_live_native import Runtime
    runtime = Runtime(config["runtime"], service_config, admission["profile"], pins, evidence)
    return client, main_key, sign, admission, runtime, evidence


def owner_journal(root, restore_id):
    """Validate the local restore and dispatch correlation without inferring an outcome."""
    hold_path = root / "hold.json"
    dispatch_path = root / (restore_id + "-dispatch.json")
    require(all(path == dispatch_path for path in root.glob("*-dispatch.json")), "OWNER_JOURNAL_UNVERIFIED")
    hold_present = not missing(hold_path)
    dispatch_present = not missing(dispatch_path)
    hold = read_record(hold_path) if hold_present else None
    dispatch_id = None
    if dispatch_present:
        dispatch = read_record(dispatch_path)
        require(isinstance(dispatch, dict) and set(dispatch) == {"transaction_id", "body"},
                "OWNER_JOURNAL_UNVERIFIED")
        body, dispatch_id = dispatch["body"], dispatch["transaction_id"]
        require(isinstance(body, dict) and set(body) == set(CHANNEL)
                and body["restore_id"] == restore_id and isinstance(body["child"], dict)
                and set(body["child"]) == set(BINDING)
                and isinstance(body["child"]["attempt_id"], str)
                and ATTEMPT_ID.fullmatch(body["child"]["attempt_id"])
                and isinstance(body["channel_sha256"], str)
                and re.fullmatch(r"[0-9a-f]{64}", body["channel_sha256"])
                and isinstance(dispatch_id, str) and HEX_ID.fullmatch(dispatch_id)
                and dispatch_id == digest(["vp.restore_owner/v1", "restore-authorize", body])[:32],
                "OWNER_JOURNAL_UNVERIFIED")
        if not missing(root / "permit.json"):
            permit = read_record(root / "permit.json")
            require(isinstance(permit, dict) and all(permit.get(key) == value for key, value in body.items())
                    and permit.get("dispatch_transaction_id") == dispatch_id, "OWNER_JOURNAL_UNVERIFIED")
        claim_path = root / body["child"]["attempt_id"] / "claim.json"
        if not missing(claim_path):
            claim = read_record(claim_path)
            require(isinstance(claim, dict) and all(claim.get(key) == value for key, value in body["child"].items())
                    and claim.get("boot_owner") == OWNER
                    and claim.get("create_request_sha256") == body["channel_sha256"], "OWNER_JOURNAL_UNVERIFIED")
    else:
        require(missing(root / "permit.json") and missing(root / "readback.json"), "OWNER_JOURNAL_UNVERIFIED")
    if hold_present:
        require(isinstance(hold, dict)
                and {"restore_id", "outcome", "code", "dispatch_transaction_id"} <= hold.keys()
                and hold.keys() <= {"restore_id", "outcome", "code", "dispatch_transaction_id", "first_code"}
                and hold["restore_id"] == restore_id and isinstance(hold["outcome"], str)
                and hold["outcome"] in HOLD_OUTCOMES and isinstance(hold["code"], str) and bool(hold["code"])
                and ("first_code" not in hold or isinstance(hold["first_code"], str) and bool(hold["first_code"]))
                and (hold["dispatch_transaction_id"] is None or hold["dispatch_transaction_id"] == dispatch_id)
                and (hold["outcome"] not in ("dispatch_pending", "completed")
                     or hold["dispatch_transaction_id"] is not None), "OWNER_JOURNAL_UNVERIFIED")
    return hold, dispatch_id


def journal_identity(root):
    if missing(root):
        return None
    private_dir(root)
    path = root / "identity.json"
    if missing(path):
        require(next(root.iterdir(), None) is None, "OWNER_JOURNAL_UNVERIFIED")
        return None
    identity = read_record(path)
    require(isinstance(identity, dict) and set(identity) == {"restore_id"}
            and isinstance(identity["restore_id"], str) and HEX_ID.fullmatch(identity["restore_id"]),
            "OWNER_JOURNAL_UNVERIFIED")
    return identity["restore_id"]


def authenticate(prepared, pid):
    client = prepared[0]
    client.peer_pid = pid
    return client.qualify_service()["revision"]


def reconciliation_binding(raw):
    key, _, value = raw.partition(":")
    pattern = {"transaction_id": HEX_ID, "attempt_id": ATTEMPT_ID}.get(key)
    if pattern is None or not pattern.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a transaction_id or attempt_id binding")
    return key, value


def read_action(args, binding):
    if binding is None:
        action = {"command": "diagnose_readonly", "args": {"scope": "this_record"}}
        mode = "--diagnose-readonly=this_record"
    else:
        key, value = binding
        action = {"command": "reconcile_readonly", "args": {key: value}}
        mode = f"--reconcile-readonly={key}:{value}"
    # The deployed launcher accepts just the original three modes. The current driver
    # can invoke the scoped read directly with the same protected paths and scope checks.
    command = [sys.executable, "-E", "-B", str(Path(__file__).resolve())]
    for name in PATH_ARGUMENTS:
        command.extend(("--" + name.replace("_", "-"), str(getattr(args, name))))
    return action, shlex.join([*command, mode])


def survey(args, binding=None):
    """Qualify the same peer as --check and read the journal without changing it."""
    root = args.state / "attempts"
    journal_present = not missing(root)
    report = {"outcome": "diagnostic", "unit": "LIVEDRV-C7", "tools_revision": TOOLS_PIN,
               "tools_socket": str(args.socket), "live_lines": str(args.live_lines), "journal_present": journal_present,
               "tools_ready": False}
    required = []
    next_binding = None
    read_only = getattr(args, "diagnose_readonly", None) or binding is not None

    def result(status, next_command=None, **fields):
        report.update(status=status, next_command=next_command, required_changes=required, **fields)
        report["reason"] = next((report[key] for key in ("journal_error", "completion_error", "provisioning_blocker",
                                                         "tools_blocker", "ledger_blocker", "reconciliation_error")
                                 if key in report), None)
        if report["reason"] is None and status in ("blocked", "interrupted"):
            report["reason"] = "C7_RECONCILIATION_REQUIRED"
        report["retry_after"] = None
        if read_only:
            report["next_command"] = None
        elif status in ("blocked", "interrupted"):
            report["next_action"], report["next_command"] = read_action(args, next_binding)
        return report

    def tools_blocked(error):
        blocker = code(error)
        report.update(tools_blocker=blocker, tools_ready=False)
        report.pop("service_revision", None)
        required.append({"owner": "Tools", "evidence": TOOLS_IDENTITY_EVIDENCE
                         if blocker == "TOOLS_NEXT_IDENTITY_UNVERIFIED" else TOOLS_READY_EVIDENCE})

    def ledger_blocked(error):
        if "ledger_blocker" not in report:
            blocker = code(error)
            report["ledger_blocker"] = blocker
            line = getattr(error, "reply", {}).get("ledger_line")
            if line is not None:
                report["ledger_line"] = line
            required.append({"owner": "MAIN",
                             "evidence": DRIVER_EVIDENCE.get(blocker, DRIVER_FALLBACK.format(blocker))})

    def verify_front(restore_id):
        try:
            check_live_front(args.live_lines, restore_id, matches_ready)
        except (OSError, ValueError) as error:
            blocker = code(error)
            if blocker == "TOOLS_NEXT_READY_UNBOUND":
                tools_blocked(error)
            else:
                ledger_blocked(error)
            return False
        if confirm_active is not None:
            try:
                confirm_active()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                tools_blocked(error)
                return False
        return True

    prepared, provisioning = None, None
    try:
        prepared = setup(args, None, root)
    except (*SETTLED, KeyError, TypeError) as error:
        provisioning = code(error)

    def qualify(pid, confirm_active, matches_ready):
        revision = None if prepared is None else authenticate(prepared, pid)
        return revision, confirm_active, matches_ready

    confirm_active = matches_ready = None
    try:
        revision, confirm_active, matches_ready = qualified_peer(args.socket, args.live_lines, qualify)
    except (Refusal, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        if code(error) in ("LIVE_LINES_INVALID", "LIVE_LINES_SCAN_UNAVAILABLE"):
            ledger_blocked(error)
        else:
            tools_blocked(error)
    else:
        if revision is not None:
            report.update(service_revision=revision, tools_ready=True)
    if provisioning is not None:
        report["provisioning_blocker"] = provisioning
        required.append({"owner": "MAIN", "evidence": PROVISIONING_EVIDENCE.format(provisioning)})
    report.update(completed=False, result_present=False, readback_present=not missing(root / "readback.json"),
                  tools_outcome=None, held_attempts=[])
    restore_id, hold, dispatch_id = None, None, None
    try:
        restore_id = journal_identity(root)
        if restore_id is not None:
            hold, dispatch_id = owner_journal(root, restore_id)
    except (*SETTLED, KeyError, TypeError) as error:
        required.append({"owner": "MAIN", "evidence": JOURNAL_EVIDENCE.format(root, code(error))})
        return result("blocked", journal_error=code(error))
    if dispatch_id is not None:
        next_binding = "transaction_id", dispatch_id
    attempts = {path.parent for name in ("grant", "claim-intent", "claim", "witness", "release")
                for path in root.glob(f"*/{name}.json")}
    report.update(restore_id=restore_id, result_present=not missing(root / "result.json"),
                  dispatch_transaction_id=dispatch_id,
                  tools_outcome=None if hold is None else hold["outcome"],
                  held_attempts=sorted(path.name for path in attempts if not missing(path / "witness.json")
                                       and missing(path / "release.json")))
    verify_front(restore_id)
    episode = None
    if restore_id is not None and prepared is not None:
        client, main_key, sign, admission, runtime, evidence = prepared
        episode = Episode(root, evidence, restore_id, client, main_key, sign, admission, runtime)
    if next_binding is None and episode is not None and len(attempts) == 1:
        (attempt,) = attempts
        try:
            episode.journal_grant(attempt)
        except (*SETTLED, KeyError, TypeError):
            pass
        else:
            next_binding = "attempt_id", attempt.name
    if binding is not None:
        key, value = binding
        if key == "transaction_id":
            require(value == dispatch_id, "C7_RECONCILIATION_BINDING_UNVERIFIED")
        else:
            attempt = root / value
            require(episode is not None and attempt in attempts, "C7_RECONCILIATION_BINDING_UNVERIFIED")
            episode.journal_grant(attempt)
        report["reconciliation_binding"] = {key: value}

    fence = None if restore_id is None else root / (restore_id + "-intent.json")
    status_needed = dispatch_id is not None or hold is not None or (fence is not None and not missing(fence))
    state = None
    if report["tools_ready"] and episode is not None and status_needed:
        try:
            state = episode.status()
            if fence is not None and not missing(fence):
                episode.owner._bound_to_fence(state, read_record(fence)["fence"])
            if state.get("dispatch_transaction_id") is not None:
                dispatch = read_record(root / (restore_id + "-dispatch.json"))
                require(state["dispatch_transaction_id"] == dispatch_id
                        and selected(state, CHANNEL) == dispatch["body"], "OWNER_JOURNAL_UNVERIFIED")
        except (*SETTLED, KeyError, TypeError) as error:
            state = None
            report["reconciliation_error"] = code(error)
        else:
            report["tools_outcome"] = state["outcome"]
    if report["result_present"]:
        # A stored record is a completion only while MAIN's signature and every release verify again.
        if episode is not None:
            try:
                completed = episode.replay()
                require(state is not None and state["outcome"] == "completed"
                        and completed["dispatch_transaction_id"] == state["dispatch_transaction_id"],
                        "OWNER_JOURNAL_UNVERIFIED")
            except (*SETTLED, KeyError, TypeError) as error:
                required.append({"owner": "MAIN", "evidence": JOURNAL_EVIDENCE.format(root, code(error))})
                report["completion_error"] = code(error)
            else:
                # The status query and replay verification may have outlasted Tools readiness.
                if not required and verify_front(restore_id):
                    return result("completed", shlex.join([str(args.launcher), "--run"]), completed=True)
        return result("blocked")
    if required:
        return result("blocked")
    if (hold is not None and state is not None and state["outcome"] in ("dispatch_pending", "completed")
            and hold["code"] in RETRY and report["readback_present"]):
        # The dispatch transaction and its independent readback are durable. The next run replays the
        # settlement under that identity, and Tools replays the authorization without a new permit.
        if not verify_front(restore_id):
            return result("blocked")
        return result("resumable", shlex.join([str(args.launcher), "--run"]))
    if not attempts and not status_needed and not any(root.glob("*-grant.json")):
        return result("ready", shlex.join([str(args.launcher), "--run"]))
    try:
        retired = episode is not None and episode.retired(attempts, state)
    except (*SETTLED, KeyError, TypeError) as error:
        required.append({"owner": "MAIN", "evidence": JOURNAL_EVIDENCE.format(root, code(error))})
        return result("blocked", journal_error=code(error))
    if retired and dispatch_id is None and hold is None and (not status_needed or state is not None):
        required.append({"owner": "MAIN", "evidence": NEW_STATE_EVIDENCE})
        return result("terminal")
    if hold is None:
        required.append({"owner": "MAIN", "evidence": CUSTODY_EVIDENCE.format(root)})
        if status_needed:
            required.append({"owner": "Tools", "evidence": TOOLS_HELD_EVIDENCE.format(restore_id)})
        return result("interrupted")
    required.append({"owner": "Tools", "evidence": TOOLS_HELD_EVIDENCE.format(restore_id)})
    return result("blocked")


def run_driver(args):
    validate_scope()
    private_dir(args.state)
    root = args.state / "attempts"
    binding = getattr(args, "reconcile_readonly", None)
    if args.diagnose or getattr(args, "diagnose_readonly", None) or binding is not None:
        return survey(args, binding)

    def prepare(pid, confirm_active, matches_ready):
        prepared = setup(args, pid, root)
        return prepared, authenticate(prepared, pid), confirm_active, matches_ready

    prepared, service_revision, confirm_active, matches_ready = qualified_peer(args.socket, args.live_lines, prepare)
    client, main_key, sign, admission, runtime, evidence = prepared
    if args.check:
        restore_id = journal_identity(root)
        if restore_id is not None:
            owner_journal(root, restore_id)
        check_live_front(args.live_lines, restore_id, matches_ready)
        confirm_active()
        return {"outcome": "ready", "code": "C7_PREFLIGHT_OK", "resource": RESOURCE,
                "tools_revision": TOOLS_PIN, "service_revision": service_revision}
    with owned(args.state):
        restore_id = journal_identity(root)
        check_live_front(args.live_lines, restore_id, matches_ready)
        if restore_id is None:
            root.mkdir(mode=0o700, exist_ok=True)
            restore_id = secrets.token_hex(16)
            record_once(root / "identity.json", {"restore_id": restore_id})
        owner_journal(root, restore_id)
        episode = Episode(root, evidence, restore_id, client, main_key, sign, admission, runtime)
        # Verification precedes every completed END row. A tampered journal refuses here instead.
        replay = episode.replay()
        with live_episode(args.live_lines, restore_id, replay, confirm_active, matches_ready):
            if replay is not None:
                return replay
            try:
                return episode.run()
            except FAILURES as error:
                episode.abort(code(error))
                raise


def handoff(args):
    """The report that decides the next command after a failure. One that fails itself names no command."""
    try:
        return survey(args)
    except FAILURES as error:
        return {"status": "unavailable", "required_changes": [
            {"owner": "MAIN", "evidence": DRIVER_EVIDENCE.get(code(error), DRIVER_FALLBACK.format(code(error)))}]}


def refusal(error, args, report=None):
    """Shape every failure as an r34 refusal whose next command cannot repeat it.

    A transient failure names --run only while the journal can resume the episode. Any other
    failure names the report that tells who must act, or nothing when no command helps.
    """
    fallback = "C7_PREFLIGHT_UNVERIFIED" if args.check else "C7_RECONCILIATION_REQUIRED"
    reply = dict(getattr(error, "reply", None)
                 or {"outcome": "refused", "code": str(error) if isinstance(error, Refusal) else fallback,
                     "reason": type(error).__name__})
    action = getattr(error, "action", {})
    if "reason" not in reply and (getattr(error, "reason", None) or action.get("reason")):
        reply["reason"] = getattr(error, "reason", None) or action["reason"]
    if report is None:
        if getattr(args, "diagnose_readonly", None) or getattr(args, "reconcile_readonly", None):
            report = {"status": "unavailable", "required_changes": []}
        else:
            report = handoff(args)
    transient = reply["code"] in RETRY
    delay = reply.get("retry_after", action.get("retry_after"))
    if type(delay) not in (int, float) or not 0 < delay < float("inf"):
        delay = None
    if args.check:
        # A preflight that names no delay is worth repeating only after something changed.
        mode = "--check" if transient and delay is not None else None
    elif transient and report["status"] in ("ready", "resumable", "completed"):
        mode = "--run"
        if delay is None:
            delay = BUSY_BUDGET
    elif report["status"] in ("blocked", "terminal", "interrupted"):
        mode = "--diagnose"
    else:
        mode = None
    required = list(report["required_changes"])
    if reply["code"] == "TOOLS_NEXT_IDENTITY_UNVERIFIED" and not any(
            change["owner"] == "Tools" for change in required):
        required.append({"owner": "Tools", "evidence": TOOLS_IDENTITY_EVIDENCE})
    if mode is None and not required:
        required.append({"owner": "MAIN", "evidence": DRIVER_EVIDENCE.get(reply["code"],
                                                                           DRIVER_FALLBACK.format(reply["code"]))})
    return {**reply, "reason": reply.get("reason", reply["code"]), "retry_after": delay,
            "next_command": None if mode is None else shlex.join([str(args.launcher), mode]),
            "required_changes": required}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--diagnose", action="store_true")
    mode.add_argument("--diagnose-readonly", choices=("this_record",))
    mode.add_argument("--reconcile-readonly", type=reconciliation_binding)
    for name in PATH_ARGUMENTS:
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    parser.add_argument("--inside-scope", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.umask(0o077)
    if not args.inside_scope:
        uid, gid = os.getuid(), os.getgid()
        bootstrap = ("import os, sys; os.setgroups([]); os.setgid(int(sys.argv[1])); "
                     "os.setuid(int(sys.argv[2])); os.execv(sys.argv[3], sys.argv[3:])")
        return launch_owner([
            "/usr/bin/unshare", f"--map-user={uid}", f"--map-group={gid}", "--map-users=0:100000:1",
            "--map-groups=0:100000:1", "--setgroups", "allow", "--setuid", "0", "--setgid", "0",
            "/usr/bin/python3", "-I", "-B", "-c", bootstrap, str(gid), str(uid), sys.executable, "-E", "-B",
            str(Path(__file__).resolve()), *sys.argv[1:], "--inside-scope",
        ])

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        reply = run_driver(args)
    except FAILURES as error:
        print(canonical(refusal(error, args)).decode())
        return 1
    print(canonical(reply).decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
