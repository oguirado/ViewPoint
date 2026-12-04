"""Run the pinned R7 guest against a disposable, fixed-sequence private ledger."""

import argparse
from contextlib import closing, contextmanager
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
from socketserver import BaseRequestHandler, UnixStreamServer
import sqlite3
import struct
import subprocess
import sys
import tempfile
from threading import Thread
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from jsonschema.exceptions import ValidationError

from fc_boot import (BINDING, BOOT_ID, Contract, WITNESS_BINDING, canonical, decode, digest, hash_bytes, selected,
                     sync_directory, verify_release, verify_signature, write_record)
from fc_boot_owner import MAX_FRAME, OWNER, private_read, signing_key
from fc_boot_tier1 import CGROUP, LIMIT_FILES, Tier1Policy, arm_harness, read_pin, require


PROFILE = "5acc992f67f384ce577db059ff498841efd88bd3a6dfc5d09ac4e5853c46362b"
GUARDIAN = "ea4d4a70de5ceba26b72cc0b6bc100d756df4c74d31233234288c27934af7af7"
SANDBOX = "cd6b143283b464baf078ab09ca19dadc5bcc2423b833c4f9dd7e83f9ba1b640b"
PSI_DIGEST = "5c791b28ed6851819b2f8d13d805df8af3c818238b7d7b0e47481c40403aed10"
PSI_POLICY = {
    "version": "local-v1", "mode": "enforce", "sampler": "linux-proc-pressure-avg10/v1",
    "max_age_ns": 5_000_000_000,
    "thresholds_bps": {"cpu_some_avg10_bps": 9500, "io_full_avg10_bps": 2500, "memory_full_avg10_bps": 500},
}
RAM = 800_268_288
TTL = 300_000_000_000
LEAF_CAPS = {"memory.high": str(384 << 20), "memory.max": str(512 << 20), "memory.swap.max": "0",
             "cpu.max": "100000 100000", "pids.max": "64", "cpuset.cpus": "0-15"}
LABELS = ("n1", "a1", "a2")
SCRIPT = Path(__file__).resolve()
OWNER_ENTRY = SCRIPT.parents[2] / "tools/fcbootl"
SCOPE_ARGS = ["systemd-run", "--user", "--scope", "--quiet", "--slice=newton-ia.slice",
              "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "AllowedCPUs=0-15"]
GROUP_DROP = ("import os, sys; os.setgroups([]); os.setgid(1000); os.setuid(1000); "
              "os.execv(sys.argv[1], sys.argv[1:])")


def read_record(path, limit=MAX_FRAME):
    return decode(private_read(path, limit=limit))


def read_rows(path):
    raw = private_read(path, limit=MAX_FRAME)
    require(raw.endswith(b"\n"), "Unterminated fixture evidence")
    return [decode(line) for line in raw.split(b"\n")[:-1]]


def headroom():
    with Path("/proc/meminfo").open() as stream:
        available = next(int(line.split()[1]) for line in stream if line.startswith("MemAvailable:"))
    shm = os.statvfs("/dev/shm")
    require(available >= 25 << 20, "Host memory is below the fixture floor")
    require((shm.f_blocks - shm.f_bavail) * 100 <= shm.f_blocks * 60, "Shared memory exceeds the fixture ceiling")


def pressure():
    sampled = time.monotonic_ns()
    metrics = {}
    for resource, category in (("cpu", "some"), ("io", "full"), ("memory", "full")):
        with Path("/proc/pressure", resource).open() as stream:
            avg10 = next(row.split()[1] for row in stream if row.startswith(category + " "))
        name = f"{resource}_{category}_avg10_bps"
        require(avg10.startswith("avg10="), "Host pressure sample is unproved")
        metrics[name] = int(Decimal(avg10.removeprefix("avg10=")) * 100)
    require(all(value < PSI_POLICY["thresholds_bps"][key] for key, value in metrics.items()),
            "Host pressure exceeds the pinned fixture policy")
    require(time.monotonic_ns() - sampled <= PSI_POLICY["max_age_ns"], "Host pressure sample expired")
    return {"mode": "enforce", "decision": "pass", "policy_sha256": PSI_DIGEST,
            "sampled_mono_ns": str(sampled), "metrics": metrics}


def policy_inputs(live):
    profile_path = live / "run-fcbootl/TIER1/capsule_profile_headless_sumsq_v1.r2.json"
    require(profile_path.is_file(), "R7 capsule profile ABSENT — do not invent")
    with os.fdopen(os.open(profile_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        raw = stream.read(MAX_FRAME + 1)
    require(len(raw) <= MAX_FRAME and hash_bytes(raw) ==
            "021931070ff77c0916708207ff83a2334c75893360f3335235d392a2c2aff14f", "R7 profile file pin differs")
    profile = decode(raw)
    require(digest(profile) == PROFILE and digest(PSI_POLICY) == PSI_DIGEST, "R7 profile or PSI pin differs")
    artifact_paths = dict(zip(("firecracker", "kernel", "init"),
                              (live / "bin" / name for name in ("firecracker", "vmlinux-6.1.188", "init-aarch64"))))
    artifact_paths["config"] = live / "cell/headless-sumsq-v1.json"
    guardian = live / "cell/guardian.json"
    for role, path in {**artifact_paths, "guardian": guardian, "Bubblewrap": Path("/usr/bin/bwrap")}.items():
        require(path.is_file(), f"R7 {role} ABSENT — do not invent")
    policy = {
        "profiles": {PROFILE: {"tier": 1, "image": profile["image"],
                               "artifacts": {role: str(path) for role, path in artifact_paths.items()}}},
        "guardian": {"path": str(guardian), "file_sha256": GUARDIAN, "sha256": GUARDIAN},
        "sandbox": {"path": "/usr/bin/bwrap", "sha256": SANDBOX},
    }
    # The fixture and owner each verify the real files and regenerate the initrd.
    Tier1Policy(policy).authorize(PROFILE, profile)
    return profile, policy


def guard_cgroups():
    group = CGROUP / Path(arm_harness().self_cgroup()).relative_to("/")
    holder = group / "holder"
    root = group / "runtime"
    holder.mkdir()
    root.mkdir()
    (holder / "cgroup.procs").write_text(f"{os.getpid()}\n")
    (group / "cgroup.subtree_control").write_text("+cpuset +cpu +memory +pids\n")
    (root / "cgroup.subtree_control").write_text("+cpuset +cpu +memory +pids\n")
    for name in ("memory.high", "memory.max", "cpuset.cpus"):
        (root / name).write_text((group / name).read_text())
    (root / "pids.max").write_text("256\n")
    print(str(root), flush=True)
    try:
        sys.stdin.buffer.read(1)
    finally:
        root.rmdir()


@contextmanager
def delegated_root():
    unit = f"mv-fcbootl-fixture-{secrets.token_hex(8)}.scope"
    argv = [*SCOPE_ARGS, f"--unit={unit}", "-p", "Delegate=yes", "--",
            sys.executable, "-B", str(SCRIPT), "--guard-cgroups"]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as guard:
        try:
            require(select.select([guard.stdout], [], [], 10)[0], "Private cgroup delegation timed out")
            raw = guard.stdout.readline(4096)
            require(raw.startswith(b"/sys/fs/cgroup/") and raw.endswith(b"/runtime\n"),
                    "Private cgroup delegation failed")
            root = Path(os.fsdecode(raw[:-1]))
            require(root.parent.name == unit and "newton-ia.slice" in root.parts,
                    "Unexpected fixture cgroup delegation")
            yield root
        finally:
            guard.stdin.close()
            try:
                status = guard.wait(timeout=10)
            except subprocess.TimeoutExpired:
                subprocess.run(["systemctl", "--user", "stop", unit], check=True, timeout=10)
                raise
            if status != 0:
                subprocess.run(["systemctl", "--user", "stop", unit], check=True, timeout=10)
            require(status == 0, "Private cgroup delegation did not close")


def key_pin(key, issuer, destination, *, private=False):
    public_key = key.public_key()
    raw = public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    if private:
        payload = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    else:
        payload = public_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    with destination.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(destination.parent)
    return {"iss": issuer, "kid": hash_bytes(raw), "key_path": str(destination)}


def owner_config(state, ram, cgroup, contract, profile, policy, run, tools, main):
    journal, evidence, runtime = state / "journal", state / "evidence", ram / "runtime"
    endpoint = ram / "tools.sock"
    for path in (journal, evidence, runtime):
        path.mkdir(mode=0o700)
    sandbox = state / "bwrap"
    payload = read_pin(policy["sandbox"]["path"], SANDBOX, 8 << 20)
    with sandbox.open("xb") as stream:
        stream.write(payload)
        os.fchmod(stream.fileno(), 0o500)
        stream.flush()
        os.fsync(stream.fileno())
    policy["sandbox"]["path"] = str(sandbox)
    policy["guardian"].update(cgroup=str(cgroup), caps={
        name: (cgroup / name).read_text().strip() for name in LIMIT_FILES})
    policy.update(cgroup_root=str(cgroup), runtime_root=str(runtime), evidence_root=str(evidence), leaf_caps=LEAF_CAPS)
    write_record(state / "policy.json", policy)
    write_record(state / "psi.json", PSI_POLICY)

    boot = BOOT_ID.read_text().strip()
    host = f"fc-r7-private-{run}"
    block = run + "-aa"

    def job(label):
        name = run + "-" + label
        return {"admission": {"schema": "vp.admission_request/v1", "request_id": name, "host_id": host,
                              "boot_id": boot, "principal_id": OWNER, "backend": "firecracker",
                              "profile": profile, "profile_sha256": PROFILE, "requested_ram_bytes": RAM},
                "create_request_id": "create-" + name,
                "stage_identity": {"run_id": name, "cell_id": profile["profile_id"], "block_id": block, "arm": "A"}}

    now = time.monotonic_ns()
    pair = {"schema": "vp.paired_reservation/v1", "reservation_id": run + "-pair",
            "cell_id": profile["profile_id"], "block_id": block, "host_id": host, "boot_id": boot,
            "design": "A/A", "profile_sha256": PROFILE, "draw_budget": 2, "max_concurrent": 1,
            "full_cap_bytes": RAM, "opens_mono_ns": str(now), "closes_mono_ns": str(now + TTL)}
    config = {"mode": "TOOLS_SOCKET", "host_id": host, "contract_root": str(contract), "journal_root": str(journal),
              "socket_path": str(endpoint), "single": job("n1"), "pair": {"reservation": pair, "jobs": [job("a1"), job("a2")]},
              "tools_signer": tools, "main_signer": main, "psi_policy_path": str(state / "psi.json"),
              "psi_policy_sha256": PSI_DIGEST, "accepted_grant_ttl_ns": [TTL],
              "tier1_policy": {"path": str(state / "policy.json"), "sha256": digest(policy)}}
    write_record(state / "owner.json", config)
    return config


class PrivateLedger:
    """Serve the frozen wire contract for exactly one sequential R7 batch."""

    def __init__(self, path, config, policy, run, tools_key, main_key, scope):
        self.path, self.config, self.policy, self.run = path, config, policy, run
        self.contract = Contract(config["contract_root"])
        self.sign_tools = signing_key(config["tools_signer"]["iss"], config["tools_signer"]["kid"], tools_key)[1]
        self.main_pin = (OWNER, config["main_signer"]["kid"], main_key.public_key())
        self.jobs = dict(zip(LABELS, [config["single"], *config["pair"]["jobs"]]))
        self.pair = config["pair"]["reservation"]
        self.scope = scope
        self.invocation_id = None
        self.last_refusal = None
        self.steps = [("grant", "n1"), ("claim", "n1"), ("release", "n1"), ("paired-open", None),
                      ("paired-draw", "a1"), ("claim", "a1"), ("release", "a1"),
                      ("paired-draw", "a2"), ("claim", "a2"), ("release", "a2"), ("paired-close", None)]
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE transitions (step INTEGER PRIMARY KEY, tx TEXT UNIQUE, request TEXT, reply BLOB)")
        sync_directory(path.parent)

    def verify_peer(self, channel):
        pid, uid, gid = struct.unpack("iII", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        group = Path(f"/proc/{pid}/cgroup").read_text().strip()
        require(uid == os.getuid() and gid == os.getgid()
                and group.endswith("/newton-ia.slice/" + self.scope), "Fixture owner peer is outside its scope")
        invocation = subprocess.check_output(
            ["systemctl", "--user", "show", self.scope, "--property=InvocationID", "--value"],
            timeout=3, text=True).strip()
        require(re.fullmatch(r"[0-9a-f]{32}", invocation) and int(invocation, 16)
                and self.invocation_id in (None, invocation), "Fixture owner invocation changed")
        self.invocation_id = invocation

    def transact(self, channel, request):
        require(type(request) is dict and set(request) == {"op", "body", "transaction_id"}
                and type(request["body"]) is dict and
                re.fullmatch(r"[0-9a-f]{32}", request["transaction_id"]), "Invalid fixture request")
        tx = request["transaction_id"]
        request_hash = digest(request)
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            self.verify_peer(channel)
            prior = db.execute("SELECT request, reply FROM transitions WHERE tx = ?", (tx,)).fetchone()
            if prior is not None:
                require(prior[0] == request_hash, "Conflicting fixture transaction")
                return decode(prior[1])
            rows = db.execute("SELECT reply FROM transitions ORDER BY step LIMIT ?", (len(self.steps),)).fetchall()
            committed = [decode(row[0]) for row in rows]
            step = len(committed)
            require(step < len(self.steps), "Fixture ledger is closed")
            op, label = self.steps[step]
            require(request["op"] == op, "Fixture operation is out of order")
            reply = self.advance(op, label, request["body"], committed)
            db.execute("INSERT INTO transitions VALUES (?, ?, ?, ?)", (step, tx, request_hash, canonical(reply)))
        return reply

    def advance(self, op, label, body, committed):
        reservation_id = self.pair["reservation_id"]
        if op == "paired-open":
            self.contract.validate_pair(body)
            require(body == self.pair and time.monotonic_ns() < int(body["closes_mono_ns"]),
                    "Fixture pair differs or expired")
            return {"outcome": "open", "reservation": self.pair}
        if op == "paired-close":
            require(body == {"reservation_id": reservation_id}, "Wrong fixture pair")
            return {"outcome": "closed", **body}
        job = self.jobs[label]
        admission = job["admission"]
        if op in ("grant", "paired-draw"):
            expected = admission if op == "grant" else {"reservation_id": reservation_id, "request": admission}
            require(body == expected and (op == "grant" or time.monotonic_ns() < int(self.pair["closes_mono_ns"])),
                    "Fixture admission differs or expired")
            self.contract.validate("admission_request", admission)
            return self.grant(label, admission)
        index = self.steps.index(("grant" if label == "n1" else "paired-draw", label))
        grant = committed[index]
        if op == "claim":
            request = {"schema": "vp.boot_request/v1", "request_id": job["create_request_id"],
                       "op": "create", "profile": admission["profile"], "grant": grant}
            bound = {**selected(grant, ("host_id", "boot_id", *BINDING)), "boot_owner": OWNER,
                     "create_request_sha256": digest(request)}
            require(body == bound and time.monotonic_ns() < int(grant["expires_mono_ns"]), "Invalid fixture claim")
            return {"outcome": "claimed", **bound, "expires_mono_ns": grant["expires_mono_ns"]}
        return self.release(grant, committed[index + 1], body)

    def grant(self, label, admission):
        headroom()
        sample = pressure()
        now = time.monotonic_ns()
        name = f"{self.run}-{label}"
        grant = self.sign_tools({
            "schema": "vp.admission_grant/v1",
            **selected(admission, ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")),
            "admission_request_id": admission["request_id"], "priority_class": admission["profile"]["priority_class"],
            "slot_id": name + "-slot", "lease_id": name + "-lease", "epoch": 1, "attempt_id": name,
            "ram_reservation_bytes": RAM, "receipt_ref": {"id": "same_user:" + name + "-admit", "sha256": digest(admission)},
            "issued_mono_ns": str(now), "expires_mono_ns": str(now + TTL), "psi": sample,
        })
        return self.contract.validate("admission_grant", grant)

    def release(self, grant, claim, witness):
        verify_signature(witness, *self.main_pin)
        self.contract.validate("reap_witness", witness)
        binding = selected(grant, WITNESS_BINDING)
        require(selected(witness, WITNESS_BINDING) == binding, "Fixture witness binding differs")
        name = "fc-" + digest([grant["boot_id"], grant["attempt_id"], grant["lease_id"]])[:32]
        ref = witness["evidence_ref"]
        require(ref["id"] == name, "Fixture custody ID differs")
        custody_path = Path(self.policy["evidence_root"]) / (name + ".json")
        custody = decode(read_pin(custody_path, ref["sha256"], MAX_FRAME))
        proof = witness["proof"]
        root = Path(self.config["journal_root"]) / grant["attempt_id"]
        scope = Path(self.policy["cgroup_root"]) / name
        workspace = Path(self.policy["runtime_root"]) / name
        require(grant["boot_id"] == BOOT_ID.read_text().strip() and
                custody == {"schema": "vp.fc_custody/v1", "claim": {
                                k: v for k, v in claim.items() if k not in ("outcome", "expires_mono_ns")},
                            "proof": proof, "observed_mono_ns": witness["observed_mono_ns"],
                            "scope_path": str(scope), "runtime_dir": str(workspace)}, "Fixture custody differs")
        require(not os.path.lexists(scope) and not os.path.lexists(workspace), "Fixture runtime survived")
        if proof["kind"] == "reaped":
            teardown = read_record(root / "teardown.json")
            roster = read_record(root / "native-roster.json")["members"]
            reservation = read_record(root / "native-reservation.json")
            require(proof["scope"]["path"] == str(scope) and proof["scope"]["gone"] is True
                    and reservation["scope_identity"] == [proof["scope"]["device"], proof["scope"]["inode"]]
                    and teardown.get("scope_populated") == 0 and teardown["scope_gone"] is True
                    and teardown["surviving_pids"] == [] and
                    {tuple(selected(member, ("pid", "start_ticks", "role")).values()) for member in roster}
                    == {tuple(selected(member, ("pid", "start_ticks", "role")).values()) for member in proof["members"]},
                    "Fixture reap evidence is incomplete")
            for member in proof["members"]:
                try:
                    ticks = arm_harness().pid_identity(member["pid"])
                except FileNotFoundError:
                    continue
                require(ticks != int(member["start_ticks"]), "A fixture process survived")
        else:
            require(not (root / "native-spawn.json").exists(), "Fixture never-started proof conflicts with spawn")
        receipt = self.sign_tools({
            "schema": "vp.slot_release_receipt/v1", **binding, "receipt_id": "same_user:" + grant["attempt_id"] + "-release",
            "disposition": "released", "release_basis": proof["kind"], "ram_released_bytes": grant["ram_reservation_bytes"],
            "prior_admission_receipt_ref": grant["receipt_ref"], "released_mono_ns": str(time.monotonic_ns()),
            "proof_ref": {"id": witness["witness_id"], "sha256": digest(witness)},
        })
        return self.contract.validate("release_receipt", receipt)


class FixtureRequest(BaseRequestHandler):
    def handle(self):
        channel = self.request
        channel.settimeout(4)
        try:
            with channel.makefile("rb") as stream:
                raw = stream.readline(MAX_FRAME + 1)
            require(len(raw) <= MAX_FRAME and raw.endswith(b"\n"), "Invalid fixture request frame")
            reply = self.server.ledger.transact(channel, decode(raw[:-1]))
        except (ValueError, KeyError, TypeError, OSError, InvalidSignature, sqlite3.Error,
                subprocess.SubprocessError, ValidationError, RecursionError) as error:
            reason = getattr(error, "reason", type(error).__name__)
            if isinstance(error, ValidationError):
                reason += " at " + ".".join(map(str, error.absolute_path))
            self.server.ledger.last_refusal = reason
            reply = {"outcome": "refused", "code": "INVALID_REQUEST"}
        try:
            channel.sendall(canonical(reply) + b"\n")
        except OSError:
            pass


@contextmanager
def private_server(endpoint, ledger):
    with UnixStreamServer(str(endpoint), FixtureRequest) as server:
        server.ledger = ledger
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def receipt(state, live_lines, config, ledger, result, keys):
    start, end = read_rows(live_lines)
    pair = result["pair"]
    require(start["event"] == "LIVE_START" and end["event"] == "LIVE_END"
            and start["run"] == end["run"] and end["status"] == "completed" and pair["pair_state"] == "closed",
            "Private fixture run markers or paired closure differ")
    with closing(sqlite3.connect(ledger.path)) as db:
        rows = db.execute("SELECT step, reply FROM transitions ORDER BY step LIMIT ?", (len(ledger.steps),)).fetchall()
    require(len(rows) == len(ledger.steps) and decode(rows[-1][1]) == {
        "outcome": "closed", "reservation_id": ledger.pair["reservation_id"]}, "Private ledger pair did not close")
    tools = config["tools_signer"]
    tools_pin = (tools["iss"], tools["kid"], keys["tools"].public_key())
    attempts = {}
    for label, (response, sumsq, release) in zip(LABELS, [result["single"], *pair["attempts"]], strict=True):
        attempt = start["attempts"][label]
        journal = state / "journal" / attempt
        kvm = read_record(journal / "native-kvm.json")
        isolation = read_record(journal / "isolation.json")
        teardown = read_record(journal / "teardown.json")
        grant = read_record(journal / "request.json")["grant"]
        witness = read_record(journal / "witness.json")
        evidence = witness["evidence_ref"]
        custody = decode(read_pin(state / "evidence" / (evidence["id"] + ".json"), evidence["sha256"], MAX_FRAME))
        stages = read_rows(journal / "stages.jsonl")
        verify_signature(grant, *tools_pin)
        verify_signature(witness, *ledger.main_pin)
        verify_release(ledger.contract, release, grant, witness, tools_pin)
        require(response["state"] == "reaped" and response["outcome"] == "known"
                and response["operation_state"] == "completed" and response["binding"] == selected(grant, BINDING)
                and sumsq == 385 and release == read_record(journal / "release.json")
                and release["release_basis"] == "reaped" and kvm["operation"] == "KVM_CREATE_VM"
                and kvm["attempt_id"] == grant["attempt_id"] == release["attempt_id"] == attempt
                and kvm["groups"] == [] and isolation["groups"] == [] and isolation["instance_started"] is True
                and isolation["nonce_bound_hello"] is True and isolation["nonce_bound_pong"] is True
                and isolation["uname_machine"] == "aarch64" and teardown["stop_acknowledged"] is True
                and teardown["scope_populated"] == 0 and teardown["surviving_pids"] == []
                and teardown["scope_gone"] is True, "Private fixture boot oracle failed")
        attempts[label] = {"response": response, "sumsq": sumsq, "grant": grant, "release": release, "custody": custody,
                           "witness": witness, "kvm": kvm, "isolation": isolation, "teardown": teardown, "stages": stages}
    public = {role: key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
              for role, key in keys.items()}
    return {"evidence_scope": "private-r7-fixture", "start": start, "end": end, "pair_state": "closed",
            "pair": ledger.pair, "owner_invocation_id": ledger.invocation_id, "public_keys": public,
            "profile_sha256": PROFILE, "asset_sha256": config["single"]["admission"]["profile"]["image"],
            "guardian_sha256": GUARDIAN, "bwrap_sha256": SANDBOX, "psi_policy_sha256": PSI_DIGEST,
            "attempts": attempts}


def run_fixture(live, contract, state_parent):
    headroom()
    group = CGROUP / Path(arm_harness().self_cgroup()).relative_to("/")
    require(os.getuid() == os.getgid() == 1000 and not {"DISPLAY", "WAYLAND_DISPLAY"} & os.environ.keys()
            and group.name.endswith(".scope") and (group / "memory.high").read_text().strip() == str(6 << 30)
            and (group / "memory.max").read_text().strip() == str(8 << 30),
            "Use the capped R7 fixture scope with displays unset")
    profile, policy = policy_inputs(live)
    run = "r7-fixture-" + secrets.token_hex(8)
    scope = f"mv-fcbootl-{secrets.token_hex(8)}.scope"
    with (tempfile.TemporaryDirectory(prefix="f2-r7-", dir=state_parent) as state_dir,
          tempfile.TemporaryDirectory(prefix="f2-r7-", dir="/dev/shm") as ram_dir, delegated_root() as cgroup):
        state, ram = Path(state_dir), Path(ram_dir)
        tools_key, main_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        tools = key_pin(tools_key, "private-r7-fixture", state / "tools.pub")
        main = key_pin(main_key, OWNER, state / "witness.pem", private=True)
        config = owner_config(state, ram, cgroup, contract, profile, policy, run, tools, main)
        ledger = PrivateLedger(state / "ledger.sqlite3", config, policy, run, tools_key, main_key, scope)
        live_lines = state / "LIVE_LINES.jsonl"
        live_lines.touch(mode=0o600, exist_ok=False)
        command = [*SCOPE_ARGS, f"--unit={scope}", "--", "taskset", "-c", "0-15",
                   "/usr/bin/unshare", "--map-user=1000", "--map-group=1000", "--map-users=0:100000:1",
                   "--map-groups=0:100000:1", "--setgroups", "allow", "--setuid", "0", "--setgid", "0",
                   "/usr/bin/python3", "-I", "-B", "-c", GROUP_DROP, str(OWNER_ENTRY),
                   "--inside-owner", "--config", str(state / "owner.json"),
                   "--socket", config["socket_path"], "--live-lines", str(live_lines)]
        env = {key: value for key, value in os.environ.items() if key not in ("PYTHONHOME", "PYTHONPATH")}
        env["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), "/usr/bin", "/bin"))
        with private_server(Path(config["socket_path"]), ledger):
            with tempfile.TemporaryFile(dir=state) as stdout, tempfile.TemporaryFile(dir=state) as stderr:
                try:
                    run_result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                                env=env, timeout=140)
                except subprocess.TimeoutExpired:
                    subprocess.run(["systemctl", "--user", "stop", scope], timeout=10, check=True)
                    raise
                stdout.seek(0)
                output = stdout.read(MAX_FRAME + 1)
            if run_result.returncode:
                terminal = next((read_record(path) for path in (state / "journal").glob("*/recovery-required.json")), {})
                if not terminal:
                    terminal = next((read_record(path) for path in (state / "journal").glob("*/terminal.json")), {})
                reason = ledger.last_refusal or terminal.get("reason") or terminal.get("code") or "fixture boot failed"
                if not output.startswith(b'{'):
                    raise ValueError(f"Native owner rc {run_result.returncode}: {reason}")
                refusal = decode(output)
                reason = refusal.get("reason", reason)
                raise ValueError(f"Native owner rc {run_result.returncode}: {refusal.get('code', reason)} ({reason})")
            require(len(output) <= MAX_FRAME, "Native owner output exceeds the fixture bound")
            return receipt(state, live_lines, config, ledger, decode(output), {"tools": tools_key, "main": main_key})


class FixtureParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    if argv is None and sys.argv[1:] == ["--guard-cgroups"]:
        guard_cgroups()
        return 0
    parser = FixtureParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True, help="Historical campaign waves/LIVE directory")
    parser.add_argument("--contract", type=Path, required=True, help="Frozen FC_BOOT_CONTRACT directory")
    parser.add_argument("--state-parent", type=Path, required=True, help="Directory for disposable disk-backed ledger")
    os.umask(0o077)
    try:
        args = parser.parse_args(argv)
        result = run_fixture(args.live.resolve(strict=True), args.contract.resolve(strict=True),
                             args.state_parent.resolve(strict=True))
    except (OSError, ValueError, KeyError, TypeError, InvalidSignature, ValidationError, sqlite3.Error,
            subprocess.SubprocessError) as error:
        reason = getattr(error, "reason", None) or getattr(error, "action", {}).get("reason")
        if isinstance(error, ValidationError):
            reason = "Frozen contract rejected fixture input"
        print(json.dumps({"outcome": "refused", "code": "F2_R7_FIXTURE_BLOCKED", "reason": reason or str(error),
                          "retry_after": None, "next_command": [sys.executable, "-B", str(SCRIPT), "--help"]}), flush=True)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
