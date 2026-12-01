"""Durable per-attempt Medicion receipts for the native Firecracker owner."""

from contextlib import contextmanager
from decimal import Decimal
import fcntl
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time

from fc_boot import BOOT_ID, Refusal, RuntimeFailure, canonical, decode, sync_directory, write_record

STAGES = ("pre_attach", "launcher_start", "sdk_attach", "create", "ready", "work_start",
          "work_end", "verify", "stop", "retire", "debit-signed")
C03_EXTENSIONS = {"verify", "debit-signed"}
PENDING_REASONS = {"OUTCOME_UNKNOWN", "REPLAY_SUPERSEDED", "TRANSACTION_ID_CONFLICT",
                   "TOOLS_TRANSACTION_PENDING"}
OUTCOMES = {"ok", "refused", "timeout", "crash", "held"}
CGROUP = Path("/sys/fs/cgroup")
TOOLS_UNITS = {"fcbootl.sock": "vp-fcbootl.service", "fcbootl-next.sock": "vp-fcbootl-next.service"}
TOOLS_IDENTITY_UNAVAILABLE = "MEDICION_TOOLS_IDENTITY_UNAVAILABLE"


def read(path):
    return decode(path.read_bytes())


def boot_id():
    return BOOT_ID.read_text().strip()


def build_identity():
    repo = Path(__file__).resolve().parents[3]

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    head = git("rev-parse", "HEAD")
    git("diff", "--quiet", head, "--", "daemon-adapter/internal/headless", "daemon-adapter/tools", "daemon-adapter/guest-kit")
    return {"head_sha": head, "tree_sha": git("rev-parse", head + "^{tree}")}


def run_identity(config):
    admission = config["single"]["admission"]
    signer_pins = {name: {field: config[name][field] for field in ("iss", "kid")}
                   for name in ("tools_signer", "main_signer")}
    policy = read(Path(config["tier1_policy"]["path"]))
    tools, invocation = tools_identity(Path(config["socket_path"]))
    return {"boot_id": admission["boot_id"], "build": build_identity(),
            "pins": {"host_id": admission["host_id"], "socket": config["socket_path"],
                     "profile_sha256": admission["profile_sha256"],
                     "requested_ram_bytes": admission["requested_ram_bytes"],
                     "psi_policy_sha256": config["psi_policy_sha256"],
                     "grant_ttl_ns": config["accepted_grant_ttl_ns"], "tools_process": tools,
                     "tools_invocation_id": invocation,
                     "sandbox_sha256": policy["sandbox"]["sha256"], "guardian": policy["guardian"],
                     "leaf_caps": policy["leaf_caps"], **signer_pins}}


def tools_identity(path, *, service_reply=False):
    unit = TOOLS_UNITS.get(path.name)
    if unit is None or not path.is_absolute():
        raise Refusal(TOOLS_IDENTITY_UNAVAILABLE)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
            channel.settimeout(5)
            channel.connect(str(path))
            pid, uid, _ = struct.unpack("iII", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            tools = process_identity(pid, "tools") if pid > 1 and uid == os.getuid() else None
            if service_reply and tools is not None and tools["cgroup_unit"] == unit:
                request = {"op": "identity", "transaction_id": secrets.token_hex(16), "body": {}}
                channel.sendall(canonical(request) + b"\n")
                with channel.makefile("rb") as reply:
                    raw = reply.readline(4097)
                if len(raw) > 4096 or not raw.endswith(b"\n"):
                    raise ValueError(TOOLS_IDENTITY_UNAVAILABLE)
                identity = decode(raw)
            else:
                identity = None
        value = subprocess.check_output(
            ["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "MainPID", "-p", "InvocationID"],
            text=True, timeout=5)
        service = dict(line.split("=", 1) for line in value.splitlines())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise Refusal(TOOLS_IDENTITY_UNAVAILABLE) from error
    invocation = service.get("InvocationID", "")
    if (tools is None or tools["cgroup_unit"] != unit or service.get("MainPID") != str(pid)
            or service.get("ActiveState") != "active" or not re.fullmatch(r"[0-9a-f]{32}", invocation)
            or invocation == "0" * 32 or process_identity(pid, "tools") != tools):
        raise Refusal(TOOLS_IDENTITY_UNAVAILABLE)
    return (tools, invocation, identity) if service_reply else (tools, invocation)


def process_identity(pid, role, *, starttime=None):
    proc = Path("/proc") / str(pid)

    def ticks():
        return int((proc / "stat").read_text().rsplit(")", 1)[1].split()[19])

    try:
        first = ticks()
        line, = (entry for entry in (proc / "cgroup").read_text().splitlines()
                 if entry.startswith("0::/"))
        cgroup = line.removeprefix("0::")
        if first != ticks() or (starttime is not None and first != int(starttime)):
            return None
    except (OSError, ValueError, IndexError):
        return None
    unit = next((part for part in reversed(Path(cgroup).parts)
                 if part.endswith((".scope", ".service"))), None)
    return {"pid": pid, "starttime": first, "role": role, "cgroup": cgroup, "cgroup_unit": unit}


@contextmanager
def lock(directory, name):
    with os.fdopen(os.open(directory / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def assignment(directory, join_id, identity, fields):
    directory.mkdir(mode=0o700)
    sync_directory(directory.parent)
    write_record(directory / "assignment.json", {"attempt_id": join_id, "join_id": join_id,
                                                  "role": "MAIN", **identity, **fields})


def error_chain(error):
    while error is not None:
        yield error
        error = error.__cause__


def pending_error(chain):
    return next((item for item in chain
                 if type(item).__name__ in {"OutcomeUnknown", "ReconciliationRequired"}), None)


def error_outcome(error):
    chain = list(error_chain(error))
    if pending_error(chain) is not None:
        return "held"
    if any(isinstance(item, (TimeoutError, subprocess.TimeoutExpired))
           or str(item) in {"GRANT_EXPIRED", "TOOLS_TIMEOUT"} for item in chain):
        return "timeout"
    if isinstance(error, KeyboardInterrupt):
        return "held"
    if isinstance(error, Refusal):
        return "refused"
    return "crash"


def error_reason(error):
    pending = pending_error(error_chain(error))
    if pending is not None:
        return pending.reply["code"]
    if isinstance(error, Refusal):
        return getattr(error, "reason", None) or str(error)
    return type(error).__name__


def runner_command(script, state, flag, run_id=None):
    command = [sys.executable, "-I", "-B", str(Path(script).resolve()), "--state", os.path.abspath(state)]
    if run_id is not None:
        command.extend(["--run-id", run_id])
    return shlex.join([*command, flag])


def runner_recovery(script, state, run_id=None):
    return {"check": runner_command(script, state, "--check"),
            "replay": runner_command(script, state, "--replay-pending", run_id)}


def qualification_state(script, state, owner, run_id, *, replay=False, measurement=None):
    from fc_boot_tier1 import directory

    if replay and run_id is None:
        return state, owner, None  # Explicit replay of an older installation.
    if run_id is None:
        run_id = "qualification-" + secrets.token_hex(16)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}", run_id):
        raise Refusal("INVALID_QUALIFICATION_RUN_ID")
    runs = state / "runs"
    if not replay:
        runs.mkdir(mode=0o700, exist_ok=True)
        sync_directory(state)
    directory(runs, private=True)
    current = runs / run_id
    journal = current / "journal"
    if replay:
        directory(current, private=True)
        directory(journal, private=True)
    else:
        for previous in sorted(runs.iterdir()):
            directory(previous, private=True)
            custody = previous / "journal"
            if any(os.path.lexists(custody / name) for name in ("pending-tools.json", "reservation-active.json")):
                error = Refusal("TOOLS_TRANSACTION_PENDING")
                error.action = retry_fields(str(error), runner_command(script, state, "--replay-pending", previous.name),
                                            retry_after=0)
                if measurement is not None:
                    finalize_missing(measurement, "held", str(error), retry=error.action)
                raise error
        current.mkdir(mode=0o700)
        sync_directory(runs)
        journal.mkdir(mode=0o700)
        sync_directory(current)
    return current, {**owner, "journal_root": str(journal)}, run_id


def retry_fields(reason, next_command, *, retry_after=None):
    return {"reason": reason, "retry_after": retry_after, "next_command": next_command}


def append_stage(path, raw):
    with path.open("ab") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def export_c03(path, raw):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    sync_directory(path.parent)


class Attempt:
    def __init__(self, directory):
        self.directory = directory
        self.assigned = read(directory / "assignment.json")
        self.terminal = directory / "terminal.json"
        self.timeline = directory / "stages.jsonl"
        self.c03_timeline = directory / "c03-stages.jsonl"
        self.detail = directory / "observation.json"
        self.tools_evidence = directory / "tools"
        self.tools_timeline = self.tools_evidence / "stages.jsonl"
        raw_tools = self.tools_timeline.read_bytes() if self.tools_timeline.exists() else b""
        self.tools_failed = bool(raw_tools and not raw_tools.endswith(b"\n"))
        self.observed = (read(self.detail) if self.detail.exists() else
                         {"authority_attempt_id": None, "capsule_id": None, "vm_incarnation": None,
                          "cgroup": None, "cgroup_unit": None, "processes": [],
                          "memory_peak_bytes": None, "cpu_usage_usec": None, "allowed_cpus": None,
                          "workload_cgroup": None, "workload_effective_cpus": None, "ram_reservation_bytes": None,
                          "reservation_start_mono_ns": None, "reservation_end_mono_ns": None,
                                                    "reserved_gib_seconds": None, "release_receipt_id": None,
                          "resource_sample_final": None})
        self.last = None
        self.exclusive = False
        self.observation_failed = False
        self.timeline_failed = False
        self.c03_failed = False
        if self.timeline.exists():
            raw = self.timeline.read_bytes()
            self.timeline_failed = bool(raw and not raw.endswith(b"\n"))
            rows = raw.split(b"\n")[:-1]
            if rows:
                self.last = decode(rows[-1])

    def save(self):
        try:
            write_record(self.detail, self.observed, replace=True)
        except OSError:
            # Measurement storage must not interrupt custody or signed release.
            self.observation_failed = True

    def evidence_identity(self):
        return {**{key: self.assigned[key] for key in ("boot_id", "attempt_id", "join_id", "run_id", "role")},
                **{key: self.observed[key] for key in ("authority_attempt_id", "capsule_id", "vm_incarnation")}}

    def tools_stage(self, name, *, producer="main_owner", stamp=None):
        if self.tools_failed:
            return
        try:
            self.tools_evidence.mkdir(mode=0o700, exist_ok=True)
            if stamp is None:
                stamp = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
            row = {**self.evidence_identity(), "stage": name, "producer": producer,
                   "clock": "CLOCK_MONOTONIC", "t_mono_ns": stamp}
            append_stage(self.tools_timeline, canonical(row) + b"\n")
        except OSError:
            self.tools_failed = True

    def tools_record(self, relative, value):
        path = self.tools_evidence / relative
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            write_record(path, {**self.evidence_identity(), "producer": "main_owner",
                                "clock": "CLOCK_MONOTONIC", "t_mono_ns": time.clock_gettime_ns(time.CLOCK_MONOTONIC),
                                **value})
        except OSError:
            self.tools_failed = True

    def tools_inventory(self, edge, *, leaf=None, holder=None):
        current = {}
        for observed in self.observed["processes"]:
            pid, starttime = observed["pid"], observed["starttime"]
            row = process_identity(pid, observed["role"], starttime=starttime)
            if row is not None and row["starttime"] == starttime:
                current[pid, starttime] = row
        process_rows = list(current.values())
        if holder is not None and "members" in holder:
            holder = {**holder, "members": [member for member in holder["members"] if member is not None
                                           and (member["pid"], int(member["start_ticks"])) in current]}
        scope = self.observed["workload_cgroup"]
        self.tools_record(f"{edge}/pids.json", {"processes": process_rows})
        self.tools_record(f"{edge}/units.json", {
            "units": sorted({row["cgroup_unit"] for row in process_rows if row["cgroup_unit"]}),
            "owner_cgroup": self.observed["cgroup"], "workload_cgroup": scope})
        self.tools_record(f"{edge}/holder.json", {"holder": holder})
        self.tools_record(f"{edge}/cgroup.json", {"path": scope, "records": None if leaf is None else {
            name: read_kernel(leaf / name) for name in ("cgroup.events", "cgroup.procs", "cgroup.freeze",
                                                        "cpuset.cpus.effective", "memory.peak", "cpu.stat")}})
        self.tools_record(f"{edge}/helpers.json", {
            "processes": [row for row in process_rows if row["role"] == "supervisor_waiter"]})

    def stage(self, name, *, producer="main_owner"):
        if boot_id() != self.assigned["boot_id"] or self.terminal.exists():
            raise RuntimeFailure("Medicion stage is outside the assigned boot or attempt")
        stamp = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
        if self.last is not None and (STAGES.index(name) <= STAGES.index(self.last["stage"])
                                      or stamp <= self.last["t_mono_ns"]):
            raise RuntimeFailure("Medicion stages must be strictly ordered")
        if name == "pre_attach":
            self.tools_stage("client_request", producer=producer, stamp=stamp)
            stamp = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
        row = {key: self.assigned[key] for key in ("join_id", "role", "boot_id")}
        row.update(stage=name, t_mono_ns=stamp, run_id=self.assigned["run_id"],
                   attempt_id=self.assigned["attempt_id"])
        raw = canonical(row) + b"\n"
        if not self.timeline_failed:
            try:
                append_stage(self.timeline, raw)
            except OSError:
                # Stop appending after a possible partial write.
                self.timeline_failed = True
        if name not in C03_EXTENSIONS and not (self.timeline_failed or self.c03_failed):
            try:
                append_stage(self.c03_timeline, raw)
            except OSError:
                self.c03_failed = True
        self.last = row
        self.tools_stage(name, producer=producer, stamp=stamp)

    def start(self):
        if self.terminal.exists() or (self.last is not None and self.last["stage"] != "pre_attach"):
            raise RuntimeFailure("Medicion assignment was already dispatched")
        if self.last is None:
            self.stage("pre_attach")
        runner = self.process(os.getpid(), "launcher")
        if runner is not None:
            self.observed.update(cgroup=runner["cgroup"], cgroup_unit=runner["cgroup_unit"],
                                 allowed_cpus=read_kernel(CGROUP / runner["cgroup"].lstrip("/") / "cpuset.cpus"))
            self.save()
        self.stage("launcher_start")
        if self.observation_failed or self.timeline_failed or self.c03_failed:
            raise RuntimeFailure("MEDICION_STORAGE_UNAVAILABLE")

    def remember_process(self, identity):
        if identity is not None and identity not in self.observed["processes"]:
            self.observed["processes"].append(identity)
            self.save()

    def process(self, pid, role, *, starttime=None):
        identity = process_identity(pid, role, starttime=starttime)
        self.remember_process(identity)
        return identity

    def attach(self, pid):
        identity = process_identity(pid, "tools")
        if identity != self.assigned["pins"]["tools_process"]:
            raise Refusal("MEDICION_TOOLS_PEER_CHANGED")
        self.remember_process(identity)
        if self.last["stage"] == "launcher_start":
            self.stage("sdk_attach")

    def grant(self, grant):
        self.observed.update(authority_attempt_id=grant["attempt_id"], capsule_id=grant["slot_id"],
                             ram_reservation_bytes=grant["ram_reservation_bytes"],
                             reservation_start_mono_ns=int(grant["issued_mono_ns"]))
        self.save()
        self.tools_stage("grant_verified")
        self.tools_record("INDEX/SLOT.json", {"slot_id": grant["slot_id"], "lease_id": grant["lease_id"],
                                            "grant_receipt_ref": grant["receipt_ref"],
                                            "admission_request_id": grant["admission_request_id"],
                                            "profile_sha256": grant["profile_sha256"]})
        self.tools_inventory("admission", holder={"lease_id": grant["lease_id"], "slot_id": grant["slot_id"]})

    def workload_scope(self, runtime):
        self.observed["workload_cgroup"] = str(runtime.scope)
        self.observed["workload_effective_cpus"] = read_kernel(runtime.scope / "cpuset.cpus.effective")
        self.save()

    def usage(self, scope, *, final=False, persist=True):
        peak = read_kernel(scope / "memory.peak")
        peak = int(peak) if peak is not None and peak.isdigit() else None
        stats = read_kernel(scope / "cpu.stat")
        usage = next((row.split()[1] for row in (stats or "").splitlines()
                      if re.fullmatch(r"usage_usec [0-9]+", row)), None)
        if peak is not None:
            self.observed["memory_peak_bytes"] = peak
        if usage is not None:
            self.observed["cpu_usage_usec"] = int(usage)
        self.observed["resource_sample_final"] = final and peak is not None and usage is not None
        if persist:
            self.save()

    def debit(self, receipt):
        start = self.observed["reservation_start_mono_ns"]
        end = int(receipt["released_mono_ns"])
        if start is not None and end >= start:
            amount = Decimal(self.observed["ram_reservation_bytes"]) * (end - start) / (2**30 * 10**9)
            self.observed.update(reservation_end_mono_ns=end, reserved_gib_seconds=str(amount))
        self.observed["release_receipt_id"] = receipt["receipt_id"]
        self.save()
        self.tools_record("debit.json", {"receipt": receipt})
        self.stage("debit-signed")

    def complete(self, rows):
        required = ("authority_attempt_id", "capsule_id", "vm_incarnation", "cgroup", "cgroup_unit",
                    "workload_cgroup", "workload_effective_cpus", "memory_peak_bytes", "cpu_usage_usec",
                    "allowed_cpus", "ram_reservation_bytes", "reservation_start_mono_ns",
                    "reservation_end_mono_ns", "reserved_gib_seconds", "release_receipt_id")
        processes = self.observed["processes"]
        return (tuple(row["stage"] for row in rows) == STAGES
                and all(self.observed[key] is not None for key in required)
                and all(isinstance(self.observed[key], str) and self.observed[key].strip()
                        for key in ("allowed_cpus", "workload_cgroup", "workload_effective_cpus"))
                and self.observed["resource_sample_final"] is True
                and {"launcher", "tools", "supervisor", "runtime"} <= {row["role"] for row in processes}
                and all(type(row["pid"]) is int and row["pid"] > 0
                        and type(row["starttime"]) is int and row["starttime"] > 0
                        and row["cgroup"] and row["cgroup_unit"] for row in processes))

    def finish(self, outcome, reason, *, retry=None):
        if outcome not in OUTCOMES or not reason:
            raise ValueError("Invalid Medicion terminal")
        if self.terminal.exists():
            raise FileExistsError(self.terminal)
        if not self.timeline.exists():
            self.timeline.touch(mode=0o600, exist_ok=False)
        raw = self.timeline.read_bytes()
        # An interrupted append can leave an unterminated edge. Preserve the
        # original bytes and export only the complete prefix.
        self.timeline_failed |= bool(raw and not raw.endswith(b"\n"))
        rows = [decode(row) for row in raw.split(b"\n")[:-1]]
        try:
            expected = b"".join(canonical(row) + b"\n" for row in rows if row["stage"] not in C03_EXTENSIONS)
            if not self.c03_timeline.exists() or self.c03_timeline.read_bytes() != expected:
                export_c03(self.c03_timeline, expected)
        except OSError:
            self.c03_failed = True
        if outcome == "ok":
            if self.observation_failed or self.timeline_failed or self.c03_failed or self.tools_failed:
                outcome, reason = "held", "MEDICION_STORAGE_UNAVAILABLE"
            elif not self.complete(rows):
                outcome, reason = "held", "INCOMPLETE_MEDICION_EVIDENCE"
        recovery = self.assigned.get("recovery", {})
        if reason in PENDING_REASONS:
            command, delay = recovery.get("replay"), 0 if reason in {
                "OUTCOME_UNKNOWN", "TOOLS_TRANSACTION_PENDING"} else None
        elif reason in {"RUNNER_DISPATCH_DEADLINE", "COORDINATOR_INTERRUPTED"}:
            command, delay = recovery.get("recover") or recovery.get("check"), None
        else:
            command, delay = recovery.get("check") if outcome != "ok" else None, None
        write_record(self.terminal, {**self.assigned, **self.observed, "outcome": outcome,
                                     **(retry or retry_fields(reason, command, retry_after=delay))})
        return outcome


def read_kernel(path):
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def bind_attempt(config, directory):
    """Bind externally assigned identifiers before saving the recovery configuration."""
    record = Attempt(directory)
    if record.terminal.exists():
        raise Refusal("MEDICION_ATTEMPT_ALREADY_TERMINAL")
    if any(record.assigned[name] != value for name, value in run_identity(config).items()):
        raise Refusal("MEDICION_PINS_CHANGED")
    name = record.assigned["attempt_id"]
    job = config["single"]
    job["admission"]["request_id"] = name
    job["create_request_id"] = "create-" + name
    job["stage_identity"]["run_id"] = name


@contextmanager
def write_plan(directory, assignments):
    directory.mkdir(mode=0o700)
    sync_directory(directory.parent)
    # A recoverer may open the lock only after the plan is visible.
    with lock(directory, "run.lock"):
        write_record(directory / "plan.json", assignments)
        yield materialize(directory)


def materialize(directory):
    records = {}
    for entry in read(directory / "plan.json"):
        name = entry["join_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or name in records:
            raise ValueError("Invalid Medicion assignment identity")
        attempt_dir = directory / name
        if not attempt_dir.exists():
            assignment(attempt_dir, **entry)
        elif not (attempt_dir / "assignment.json").exists():
            write_record(attempt_dir / "assignment.json", {"attempt_id": name, "role": "MAIN", "join_id": name,
                                                           **entry["identity"], **entry["fields"]})
        records[name] = Attempt(attempt_dir)
    return records


def finalize_missing(directory, outcome, reason, *, retry=None):
    with lock(directory, "attempt.lock"):
        record = Attempt(directory)
        if not record.terminal.exists():
            record.finish(outcome, reason, retry=retry)
        return read(record.terminal)


def all_ok(records):
    return all(record.terminal.exists() and read(record.terminal)["outcome"] == "ok"
               for record in records.values())


@contextmanager
def measure_run(config, measurement, *, recovery=None):
    if isinstance(measurement, Path):
        with lock(measurement, "attempt.lock"):
            record = Attempt(measurement)
            if record.terminal.exists():
                raise Refusal("MEDICION_ATTEMPT_ALREADY_TERMINAL")
            record.exclusive = True
            records = {record.assigned["attempt_id"]: record}
            try:
                yield records, True
            except BaseException as error:
                if not record.terminal.exists():
                    record.finish(error_outcome(error), error_reason(error))
                raise
        return

    identity = run_identity(config)
    root = Path(config["journal_root"]) / "medicion"
    root.mkdir(mode=0o700, exist_ok=True)
    jobs = [config["single"], *config["pair"]["jobs"]]
    run_id = jobs[0]["stage_identity"]["block_id"]
    directory = root / run_id
    entries = [{"join_id": job["stage_identity"]["run_id"], "identity": identity,
                "fields": {"run_id": run_id, "arm": "A", "ordinal": index, "recovery": recovery or {}}}
               for index, job in enumerate(jobs, start=1)]
    failure = None
    with write_plan(directory, entries) as records:
        try:
            yield records, False
        except BaseException as error:
            failure = error
            raise
        finally:
            first = next(iter(records.values()))
            if failure is not None and not any(record.terminal.exists() for record in records.values()):
                finalize_missing(first.directory, error_outcome(failure), error_reason(failure))
            for record in records.values():
                finalize_missing(record.directory, "held", "NOT_DISPATCHED_OR_INTERRUPTED")
