"""Run lane Blender work with CPU-only rendering and audited resource admission."""
from datetime import datetime, time
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
GIB = 1024 ** 3
CGROUP = Path("/sys/fs/cgroup")
ENV = {
    "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC",
    "PYTHONDONTWRITEBYTECODE": "1", "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none",
    "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe",
    "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
    "MESA_SHADER_CACHE_DISABLE": "true", "LP_NUM_THREADS": "4", "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1", "HOME": str(ROOT), "TMPDIR": str(ROOT / "evidence"),
    "XDG_CACHE_HOME": str(ROOT / "evidence"), "XDG_CONFIG_HOME": str(ROOT / "evidence"),
    "BLENDER_USER_CONFIG": str(ROOT / "evidence"),
}


def available():
    line = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:"))
    name, count, unit = line.split()
    if unit != "kB":
        raise RuntimeError("unexpected MemAvailable units")
    return int(count) * 1024


def admit():
    if time(0, 10) <= datetime.now(ZoneInfo("Europe/Madrid")).time() < time(8, 45):
        raise RuntimeError("Toro window")
    live = {}
    for scope in CGROUP.rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() == str(8 * GIB):
                live[str(scope)] = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            if scope.exists() and (scope / "memory.max").exists():
                raise
    free = available()
    projected = free - sum(max(0, 8 * GIB - used) if used >= GIB // 4 else used
                           for used in live.values()) - 8 * GIB
    if projected < 20 * GIB:
        raise RuntimeError(f"RAM admission held with {projected} bytes of headroom")
    return {"measurement_tag": "[MEASURED]", "mem_available_bytes": free,
            "live_8g_scopes_bytes": live, "projected_headroom_bytes": projected}


def scoped(command, runtime):
    return ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
            "--expand-environment=no", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
            "-p", "MemorySwapMax=0", "--",
            "/usr/bin/taskset", "-c", "0-15", "/usr/bin/python3", "-IB", str(__file__),
            "--inside", str(runtime), str(os.getpriority(os.PRIO_PROCESS, 0)), *command]


def inside(command, runtime, inherited_nice):
    current = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
    group = CGROUP / current
    limits = {name: int((group / name).read_text())
              for name in ("memory.high", "memory.max", "memory.swap.max")}
    if (group.suffix != ".scope" or sorted(os.sched_getaffinity(0)) != list(range(16))
        or os.getpriority(os.PRIO_PROCESS, 0) != inherited_nice or limits !=
        {"memory.high": 6 * GIB, "memory.max": 8 * GIB, "memory.swap.max": 0}):
        raise RuntimeError("effective scope mismatch")
    if available() < 20 * GIB:
        raise RuntimeError("RAM checkpoint below floor")
    print(f"effective_nice={inherited_nice}", flush=True)
    isolation = ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net",
                 "--bind", str(ROOT), str(ROOT), "--chdir", str(ROOT), "--"]
    local = {**ENV, **{key:str(runtime) for key in
                       ("TMPDIR","XDG_CACHE_HOME","XDG_CONFIG_HOME","BLENDER_USER_CONFIG")}}
    return subprocess.run(isolation + command, env=local, check=False).returncode


def main():
    args = sys.argv[1:]
    if args == ["--admit-only"]:
        print(json.dumps({"status":"ADMIT", **admit()}, sort_keys=True))
        return
    if args[0] == "--inside":
        sys.exit(inside(args[3:], Path(args[1]), int(args[2])))
    label, source, script, *extra = args
    evidence = Path(extra[1]).resolve() if label == "gate-geometry" else ROOT / "evidence"
    if not evidence.is_relative_to(ROOT/"evidence"):
        raise RuntimeError("invalid receipt write path")
    evidence.mkdir(exist_ok=True)
    command = ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec",
               "-noaudio", str(Path(source).resolve()), "-t", "4", "--python-exit-code", "3",
               "--python", str(Path(script).resolve()), "--", *extra]
    if label.startswith("pipeline"):
        command = ["/usr/bin/python3","-IB",str(Path(script).resolve()),str(Path(source).resolve()),*extra]
    if label == "panel-package":
        command = ["/usr/bin/python3","-IB",str(Path(script).resolve())]
    admission = admit()
    with TemporaryDirectory(prefix=".runtime-",dir=ROOT/"evidence") as runtime:
        local_env = {**ENV, **{key:runtime for key in
                              ("TMPDIR","XDG_CACHE_HOME","XDG_CONFIG_HOME","BLENDER_USER_CONFIG")}}
        receipt = {"admission":admission, "argv":scoped(command, runtime), "child_argv":command,
                   "launch_command":[sys.executable,*sys.argv], "environment":local_env,
                   "inherited_nice":os.getpriority(os.PRIO_PROCESS, 0),
                   "gpu_devices":"hidden by bwrap /dev", "network":"unshared by bwrap"}
        with (evidence / f"{label}.log").open("w") as log:
            start = monotonic()
            receipt["rc"] = subprocess.run(receipt["argv"], stdout=log, stderr=log,
                                           cwd=ROOT, check=False).returncode
            receipt["wall_seconds"] = monotonic()-start
    (evidence / f"{label}.scope.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    sys.exit(receipt["rc"])


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"reason": str(exc), "retry_when": "scope and RAM admission pass",
                          "next_command": [sys.executable, *sys.argv]}), file=sys.stderr)
        sys.exit(2)
