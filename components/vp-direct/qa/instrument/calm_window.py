# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only admission and slot-boundary checks for the Wave P lease."""

import math
import os
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")
MEASURED_CPUS = set(range(16, 20))
FACTORY_CPUS = set(range(16))
CPUSET_FIELDS = ("cpuset.cpus", "cpuset.cpus.effective", "cpuset.cpus.exclusive.effective",
                 "cpuset.cpus.partition")
EXCLUSIONS = {"PR1–PR6", "ID", "BULK", "TRIAL", "U", "Q", "T", "HOST", "CI", "KVM",
              "unregistered-build", "unregistered-cpu-memory-io"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def cpus(value):
    result = set()
    for item in value.split(","):
        if item:
            first, _, last = item.partition("-")
            result.update(range(int(first), int(last or first) + 1))
    return result


def read(path):
    return path.read_text(encoding="ascii").strip()


def optional(path):
    try:
        return read(path)
    except OSError:
        return None


def cgroup_of(tid):
    entries = read(Path("/proc") / str(tid) / "cgroup").splitlines()
    group, = (line[3:] for line in entries if line.startswith("0::"))
    require(group.startswith("/") and ".." not in Path(group).parts, "invalid cgroup path")
    return group


def pressure():
    values = {}
    for resource, kind in (("cpu", "some"), ("memory", "full"), ("io", "full")):
        name = f"{resource}_{kind}_avg10_pct"
        row, = (line for line in read(Path("/proc/pressure") / resource).splitlines()
                if line.startswith(kind + " "))
        token, = (token for token in row.split() if token.startswith("avg10="))
        values[name] = float(token.split("=")[1])
    return values


def inspect():
    """Return the actual evidence, including nulls and errors, before any acquisition."""
    record = {}
    try:
        group = cgroup_of("self")
        path = CGROUP / group.lstrip("/")
        record.update(cgroup=group, owner_uid=os.geteuid(), affinity=sorted(os.sched_getaffinity(0)))
        for field in (*CPUSET_FIELDS, "cpu.max", "memory.high", "memory.max"):
            record[field] = optional(path / field)
        if record["cpuset.cpus.effective"] is None:
            # This contextual reading is never used to admit the leaf scope.
            for ancestor in path.parents:
                if ancestor.is_relative_to(CGROUP) and optional(ancestor / "cpuset.cpus.effective") is not None:
                    record["nearest_cpuset_ancestor"] = {
                        "cgroup": "/" + ancestor.relative_to(CGROUP).as_posix().removeprefix("."),
                        **{field: optional(ancestor / field) for field in CPUSET_FIELDS},
                    }
                    break
        record["pressure"] = pressure()
        record["kernel_boot_id"] = read(Path("/proc/sys/kernel/random/boot_id"))
    except (OSError, ValueError) as error:
        record["error"] = str(error)
    return record


def exclusive(record):
    require("error" not in record, "missing kernel isolation evidence")
    require(record.get("cpuset.cpus.partition") in {"isolated", "root"} and
            all(record.get(field) is not None and cpus(record[field]) == MEASURED_CPUS
                for field in ("cpuset.cpus", "cpuset.cpus.effective", "cpuset.cpus.exclusive.effective")) and
            set(record["affinity"]) == MEASURED_CPUS, "CPUs 16-19 are not exclusively leased")


def identity(path, expected):
    info = path.stat()
    require((info.st_dev, info.st_ino, info.st_uid) ==
            (expected["device"], expected["inode"], expected["owner_uid"]), "cgroup identity changed")


def members(path, expected_cpus):
    roster = {}
    for task in path.glob("**/cgroup.threads"):
        placement = "/" + task.parent.relative_to(CGROUP).as_posix()
        for tid in map(int, read(task).split()):
            require(cgroup_of(tid) == placement and os.sched_getaffinity(tid) <= expected_cpus,
                    "thread placement changed")
            stat = read(Path("/proc") / str(tid) / "stat").rsplit(")", 1)[1].split()
            roster[tid] = int(stat[19])  # kernel start ticks disambiguate reused IDs
    require(roster, "missing cgroup thread roster")
    return roster


def capped(path):
    limits = {}
    for field, ceiling in (("memory.high", 6 << 30), ("memory.max", 8 << 30)):
        finite = [int(value) for candidate in (path, *path.parents) if candidate.is_relative_to(CGROUP)
                  if (value := optional(candidate / field)) not in (None, "max")]
        require(finite and 0 < min(finite) <= ceiling, f"missing {field} scope cap")
        limits[field] = min(finite)
    for candidate in (path, *path.parents):
        if candidate.is_relative_to(CGROUP):
            quota = optional(candidate / "cpu.max")
            require(quota is None or quota.split()[:1] == ["max"], "ancestor has a CPU quota")
    return limits


def private_runtime():
    mounts = read(Path("/proc/self/mountinfo")).splitlines()
    for target in ("/tmp", f"/run/user/{os.getuid()}"):
        match = [line for line in mounts if line.split()[4] == target]
        require(match and match[-1].split(" - ", 1)[1].split()[0] == "tmpfs",
                "missing disposable tmpfs for live runtime")
    devices = read(Path("/proc/net/dev")).splitlines()[2:]
    require({row.split(":", 1)[0].strip() for row in devices} == {"lo"},
            "qualification network namespace is not private")


def counter(path, key):
    raw = read(path)
    if key is not None:
        value, = (line.split()[1] for line in raw.splitlines() if line.split()[:1] == [key])
    else:
        value = raw
    number = int(value)
    require(number >= 0, "negative counter")
    return number


def check_other_work(allowed):
    """Reject visible runnable or uninterruptible userspace work outside leased groups."""
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            for thread in (process / "task").iterdir():
                if int(thread.name) in allowed:
                    continue
                fields = read(thread / "stat").rsplit(")", 1)[1].split()
                is_kernel_thread = bool(int(fields[6]) & 0x00200000)
                require(is_kernel_thread or fields[0] not in {"R", "D"},
                        f"unregistered runnable or blocked task {thread.name}")
        except (FileNotFoundError, ProcessLookupError):
            continue  # task exited before collection


def check_watcher(lease, protocol, now_ns):
    limits = protocol["private_start_watcher"]
    samples = lease["private_start_watcher"]["samples"]
    require(len(samples) == limits["consecutive_samples"], "missing private-start watcher samples")
    for sample in samples:
        for key, limit in (("cpu_pct", "cpu_pct_strictly_below"),
                           ("load1", "load1_strictly_below"), ("gpu_pct", "gpu_pct_strictly_below")):
            require(0 <= sample[key] < limits[limit], "private-start watcher threshold exceeded")
    stamps = [sample["monotonic_ns"] for sample in samples]
    interval = limits["interval_s"] * 1_000_000_000
    require(all(second - first >= interval for first, second in zip(stamps, stamps[1:])) and
            0 <= now_ns - stamps[-1] <= interval and lease["private_start_watcher"]["lease_id"] == lease["id"],
            "private-start watcher grant is stale or foreign")


def sample(protocol, lease, record, now_ns, *, acquisition=False):
    exclusive(record)
    require(lease["id"] and lease["boot_id"] == record["kernel_boot_id"] and
            lease["owner_uid"] == record["owner_uid"] and lease["cgroup"] == record["cgroup"] and
            lease["start_ns"] <= now_ns < lease["end_ns"] and
            set(lease["excluded"]) >= EXCLUSIONS, "missing or expired host exclusion lease")
    scope = CGROUP / record["cgroup"].lstrip("/")
    identity(scope, lease)
    require("/" in record["cgroup"] and record["cgroup"] != "/", "root cgroup cannot be the leased scope")
    require((record["cpu.max"] or "").split()[:1] == ["max"], "leased scope has a CPU quota")
    # A private PID namespace would hide competing host processes.
    require(lease["host_pid_namespace"] == os.readlink("/proc/self/ns/pid"),
            "host PID namespace not verified")
    nspid, = (row.split()[1:] for row in read(Path("/proc/self/status")).splitlines()
              if row.startswith("NSpid:"))
    require(nspid == [str(os.getpid())], "nested PID namespace or foreign procfs")
    record["caps"] = capped(scope)
    private_runtime()
    measured = members(scope, MEASURED_CPUS)
    require(os.getpid() in measured and all(os.sched_getaffinity(tid) == MEASURED_CPUS for tid in measured),
            "measured thread affinity differs from the lease")
    record["threads"] = measured
    for name, value in record["pressure"].items():
        require(0 <= value <= protocol["controls"]["pressure_abort_ceilings"][name],
                f"pressure ceiling exceeded: {name}")

    sensors = lease["thermal_sensors"]
    require(sensors, "missing thermal sensor identities")
    record["thermal_celsius"] = {}
    for name, spec in sensors.items():
        path = Path(spec["path"]).resolve(strict=True)
        require(path.is_relative_to("/sys") and spec["celsius_divisor"] > 0, "invalid thermal sensor")
        value = float(read(path)) / spec["celsius_divisor"]
        require(math.isfinite(value) and 0 < value <= spec["max_celsius"], "thermal sensor outside lease")
        record["thermal_celsius"][name] = value

    record["factory"] = {}
    allowed = set(measured)
    require(lease["factory"], "missing registered factory")
    for name, spec in lease["factory"].items():
        factory = (CGROUP / spec["cgroup"].lstrip("/")).resolve(strict=True)
        require(factory.is_relative_to(CGROUP) and factory != CGROUP and
                not factory.is_relative_to(scope) and not scope.is_relative_to(factory),
                "factory overlaps the measured or host cgroup")
        identity(factory, spec)
        factory_cpus = cpus(read(factory / "cpuset.cpus.effective"))
        require(factory_cpus and factory_cpus <= FACTORY_CPUS, "invalid factory cpuset")
        threads = members(factory, factory_cpus)
        require(not (threads.keys() & allowed), "duplicate factory thread")
        allowed.update(threads)
        work = spec["work"]
        require(work["unit"] and spec["throttle"]["unit"], "missing factory counter units")
        record["factory"][name] = {
            "threads": threads, "cpus": sorted(factory_cpus),
            "work_total": counter(Path(work["path"]), work["key"]),
            "throttle_total": counter(factory / "cpu.stat", spec["throttle"]["key"]),
        }
    check_other_work(allowed)
    if acquisition:
        check_watcher(lease, protocol, now_ns)
    return record
