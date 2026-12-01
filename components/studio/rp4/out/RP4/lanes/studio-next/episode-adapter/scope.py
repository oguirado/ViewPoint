#!/usr/bin/env python3
"""Run one heavy SN-C-EPISODE phase in the lane's CPU-only scope after host admission.

    python3 -B scope.py <phase> <plan.json>

The plan lists commands by name. Outside the scope this script checks the Toro lease window
and the RAM admission figure, then starts the scope. Inside it reads back the effective limits,
proves the software GL renderer, runs every command in a read-only namespace that can write
only inside this lane, and checkpoints RAM and the clock around each command.
Exit 0 ran every command, 1 is a refusal (reason, retry_when, next_command), 2 is a harness error.
"""
import datetime
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
GIB, MIB = 1 << 30, 1 << 20
GROUPS = Path("/sys/fs/cgroup")
ZONE = ZoneInfo("Europe/Madrid")
LOCALE = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"}
LIMITS = {"memory.high": 6 * GIB, "memory.max": 8 * GIB, "memory.swap.max": 0}
RESERVE, FLOOR, IDLE = 8 * GIB, 20 * GIB, 256 * MIB
SCOPE = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
         "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--", "taskset", "-c", "0-15"]
SOFTWARE_GL = {
    "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0",
    "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none", "LIBGL_ALWAYS_SOFTWARE": "1",
    "GALLIUM_DRIVER": "llvmpipe", "EGL_PLATFORM": "surfaceless",
    "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
    "MESA_SHADER_CACHE_DISABLE": "true", "LP_NUM_THREADS": "8",
    "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
}
# Everything outside this lane is read-only for the command and it has no network.
ISOLATE = ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net",
           "--bind", str(ROOT), str(ROOT), "--chdir", str(ROOT), "--"]
PHASE = re.compile(r"[a-z][a-z0-9-]{0,31}\Z")


class Refusal(Exception):
    """Host admission refused the run; nothing heavy was started."""


def save(name, document):
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / name).write_text(json.dumps(document, sort_keys=True, indent=2, allow_nan=False) + "\n")


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            label, count, unit = line.split()
            if unit == "kB":
                return int(count) * 1024
    raise RuntimeError("unverified_mem_available")


def local_now():
    return datetime.datetime.now(ZONE)


def night(now=None):
    """The Toro lifetime lease keeps heavy runs out of 00:10 through 08:45 local."""
    moment = (now or local_now()).time()
    return datetime.time(0, 10) <= moment < datetime.time(8, 45)


def live_scopes():
    """Memory in use by every live scope whose hard cap is one 8 GiB reservation."""
    scopes = {}
    for scope in GROUPS.rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() != str(RESERVE):
                continue
            if "populated 1" not in (scope / "cgroup.events").read_text().splitlines():
                continue
            scopes[str(scope)] = int((scope / "memory.current").read_text())
        except (FileNotFoundError, ProcessLookupError):
            continue  # a scope can exit while it is enumerated
    return scopes


def admission():
    """MemAvailable minus the unused part of every live 8G reservation, minus the new one."""
    scopes = live_scopes()
    # An idle scope (under 256 MiB) counts at its current use, not at its reservation.
    reserved = sum(RESERVE - used if used >= IDLE else used for used in scopes.values())
    memory = available()
    headroom = memory - reserved - RESERVE
    return {"mem_available_bytes": memory, "live_8g_scopes_bytes": scopes,
            "active_scope_reservations_bytes": reserved, "new_scope_reservation_bytes": RESERVE,
            "post_reservation_headroom_bytes": headroom, "minimum_headroom_bytes": FLOOR}


def own_cgroup():
    return GROUPS / Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")


def children(pid):
    """Descendants of one process, each known by its exact PID."""
    parents = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                stat = (entry / "stat").read_text()
                parents[int(entry.name)] = int(stat[stat.rindex(")") + 2:].split()[1])
            except (FileNotFoundError, ProcessLookupError, OSError):
                continue
    found, frontier = [], [pid]
    while frontier:
        frontier = [child for child, parent in parents.items() if parent in frontier and child not in found]
        found.extend(frontier)
    return found


def stop(pid):
    """End one process tree by exact PID: leaves first, SIGTERM, then SIGKILL after a grace."""
    tree = sorted(children(pid), reverse=True) + [pid]
    for number in tree:
        try:
            os.kill(number, signal.SIGTERM)
        except ProcessLookupError:
            pass
    time.sleep(5)
    for number in tree:
        try:
            os.kill(number, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run(plan, receipt, environment, group):
    for item in plan["commands"]:
        name = item["name"]
        log = EVIDENCE / "logs" / receipt["phase"] / f"{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        peak = [int((group / "memory.current").read_text())]
        watching = threading.Event()

        def watch():
            while not watching.wait(0.1):
                try:
                    peak[0] = max(peak[0], int((group / "memory.current").read_text()))
                except (FileNotFoundError, ProcessLookupError):
                    return

        checkpoint(receipt, f"before:{name}")
        argv = ISOLATE + [str(part) for part in item["argv"]]
        started = time.monotonic()
        with log.open("w") as stream:
            process = subprocess.Popen(argv, env=environment, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
            monitor = threading.Thread(target=watch, daemon=True)
            monitor.start()
            try:
                rc = process.wait(timeout=item.get("timeout_s", 4 * 3600))
            except subprocess.TimeoutExpired:
                stop(process.pid)
                rc = process.wait()
                receipt["timeout"] = name
            watching.set()
            monitor.join()
        row = {"name": name, "argv": argv, "rc": rc, "seconds": round(time.monotonic() - started, 3),
               "peak_memory_bytes": peak[0], "log": str(log.relative_to(ROOT))}
        receipt["commands"].append(row)
        save(f"scope_{receipt['phase']}.json", receipt)
        if rc:
            raise RuntimeError(f"{name} returned {rc}, see {log.relative_to(ROOT)}")
        checkpoint(receipt, f"after:{name}")


def checkpoint(receipt, at):
    now, memory = local_now(), available()
    receipt["checkpoints"].append({"at": at, "local_time": now.isoformat(timespec="seconds"),
                                   "mem_available_bytes": memory})
    if night(now):
        raise Refusal("toro_window")
    if memory < FLOOR:
        raise Refusal("ram_checkpoint_hold")


def scoped(phase, parent_niceness, plan):
    home = ROOT / ".runtime" / phase
    home.mkdir(parents=True, exist_ok=True)
    environment = {**SOFTWARE_GL, **LOCALE, **dict.fromkeys(
        ("HOME", "TMPDIR", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "BLENDER_USER_CONFIG"), str(home))}
    cg = Path("/proc/self/cgroup").read_text().strip()
    group = GROUPS / cg.split("::")[-1].lstrip("/")
    limits = {key: int((group / key).read_text().strip()) for key in LIMITS}
    cpus = sorted(os.sched_getaffinity(0))
    nice = os.nice(0)
    # The worker inherits its niceness unless it is above the lane's floor of 15.
    expected_nice = max(parent_niceness, 15)
    if (group.name != f"rp4-sn-c-episode-{phase}.scope" or cpus != list(range(16)) or nice != expected_nice
            or limits != LIMITS):
        raise RuntimeError("effective_scope_mismatch")
    receipt = {"unit": "SN-C-EPISODE", "phase": phase, "scope": cg, "limits_bytes": limits, "cpu_affinity": cpus,
               "parent_niceness": parent_niceness, "child_niceness": nice, "renderer": None,
               "isolation": ISOLATE[:7], "environment": {k: v for k, v in environment.items() if k != "PATH"},
               "checkpoints": [], "commands": [], "status": "FAIL"}
    save(f"scope_{phase}.json", receipt)
    # The software renderer is proved before any command of the plan can start.
    run({"commands": [{"name": "egl", "argv": ["/usr/bin/eglinfo", "-B", "-p", "surfaceless"]}]}, receipt, environment, group)
    log = ROOT / receipt["commands"][-1]["log"]
    names = [line.split("renderer:", 1)[-1].strip() for line in log.read_text().splitlines()
             if "profile renderer:" in line]
    if not names or any("llvmpipe" not in name.lower() for name in names):
        raise RuntimeError("software_egl_renderer_unverified")
    receipt["renderer"] = names[0]
    run(plan, receipt, environment, group)
    receipt["status"] = "PASS"
    save(f"scope_{phase}.json", receipt)
    return receipt


def inside(phase, parent_niceness, plan_path):
    plan = json.loads(Path(plan_path).read_bytes())
    return scoped(phase, parent_niceness, plan)


def main():
    if sys.argv[1] == "inside":
        inside(sys.argv[2], int(sys.argv[3]), sys.argv[4])
        return 0
    phase, plan_path = sys.argv[1:]
    if not PHASE.fullmatch(phase) or not Path(plan_path).is_file():
        raise RuntimeError("expected: scope.py <phase> <plan.json>")
    if night():
        raise Refusal("toro_window")
    proof = admission()
    if proof["post_reservation_headroom_bytes"] < FLOOR:
        raise Refusal("ram_admission_hold")
    parent_niceness = os.nice(0)
    argv = [*SCOPE[:5], f"--unit=rp4-sn-c-episode-{phase}", *SCOPE[5:], "/usr/bin/nice", "-n",
            str(max(0, 15 - parent_niceness)), "/usr/bin/python3", "-IB", str(ROOT / "scope.py"), "inside", phase,
            str(parent_niceness), str(Path(plan_path).resolve())]
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")}
    rc = subprocess.run(argv, env={**environment, **LOCALE}, cwd=ROOT).returncode
    save(f"admission_{phase}.json", {**proof, "parent_niceness": parent_niceness,
                                     "local_time": local_now().isoformat(timespec="seconds"), "argv": argv, "rc": rc})
    return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refusal as exc:
        print(json.dumps({"reason": str(exc), "retry_when": "after 08:45 Europe/Madrid and RAM admission",
                          "next_command": ["/usr/bin/python3", "-B", str(ROOT / "scope.py"), *sys.argv[1:3]]}))
        sys.exit(1)
    except (OSError, ValueError, RuntimeError, KeyError, IndexError) as exc:
        print(json.dumps({"reason": "harness_error", "detail": str(exc),
                          "retry_when": "after correcting the recorded harness error",
                          "next_command": ["/usr/bin/python3", "-B", str(ROOT / "scope.py"), *sys.argv[1:3]]}))
        sys.exit(2)
