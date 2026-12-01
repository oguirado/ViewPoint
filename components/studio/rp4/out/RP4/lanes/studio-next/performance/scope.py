"""Run Blender in the lane's CPU-only render scope and record admission."""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import ROOT, OUTPUT, layout_config
GIB = 1 << 30
GROUPS = Path("/sys/fs/cgroup")
LOCALE = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"}
SCOPE_FLAGS = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
         "--expand-environment=no", "-p", "MemoryHigh=6G",
         "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--", "taskset", "-c", "0-15"]
ENV = {
    **LOCALE, "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
    "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none", "LIBGL_ALWAYS_SOFTWARE": "1",
    "GALLIUM_DRIVER": "llvmpipe", "EGL_PLATFORM": "surfaceless",
    "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
    "MESA_SHADER_CACHE_DISABLE": "true", "LP_NUM_THREADS": "8",
    "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
}
ISOLATE = ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net",
           "--bind", str(ROOT), str(ROOT), "--chdir", str(ROOT), "--"]
BLENDER = ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec",
           "-noaudio", "-t", "4"]


class Refusal(Exception):
    pass


def save(name, document):
    (OUTPUT / "evidence" / name).write_text(json.dumps(document, sort_keys=True, indent=2) + "\n")


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            label, count, unit = line.split()
            if unit == "kB":
                return int(count) * 1024
    raise RuntimeError("unverified_mem_available")


def night():
    now = datetime.datetime.now(ZoneInfo("Europe/Madrid")).time()
    return datetime.time(0, 10) <= now < datetime.time(8, 45)


def admit():
    if night():
        raise Refusal("toro_window")
    scopes = {}
    for scope in GROUPS.rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() == str(8 * GIB):
                scopes[str(scope)] = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            if scope.exists() and (scope / "memory.max").exists():
                raise
    mem = available()
    reserved = sum(max(0, 8*GIB-used) for used in scopes.values() if used >= GIB//4)
    headroom = mem - reserved - 8*GIB
    proof = {"available_bytes": mem, "reserved_bytes": reserved, "requested_bytes": 8*GIB,
             "projected_headroom_bytes": headroom, "live_8g_scopes_bytes": scopes}
    if headroom < 20*GIB:
        raise Refusal("insufficient_ram_headroom")
    return proof


def scoped(phase, parent_niceness):
    home = OUTPUT / ".runtime" / phase
    home.mkdir(parents=True, exist_ok=True)
    environment = {**ENV, "PERF_STAGE": OUTPUT.name, "PERF_PARENT_NICE": str(parent_niceness), **dict.fromkeys(("HOME", "TMPDIR", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME",
                                           "XDG_CACHE_HOME", "BLENDER_USER_CONFIG"), str(home))}
    cg = Path("/proc/self/cgroup").read_text().strip().split("::")[-1]
    group = GROUPS / cg.lstrip("/")
    limits = {key: int((group / key).read_text().strip())
              for key in ("memory.high", "memory.max", "memory.swap.max")}
    cpus = sorted(os.sched_getaffinity(0))
    nice = os.nice(0)
    if (group.name != f"rp4-sn-c-perf-{phase}.scope" or cpus != list(range(16)) or nice != parent_niceness
            or limits != {"memory.high": 6*GIB, "memory.max": 8*GIB, "memory.swap.max": 0}):
        raise RuntimeError("effective_scope_mismatch")
    receipt = {"phase": phase, "scope": cg, "limits_bytes": limits, "cpu_affinity": cpus,
               "parent_niceness": parent_niceness, "child_niceness": nice, "checkpoints_available_bytes": {}, "commands": [], "renderer": None,
               "environment": ENV}

    def checkpoint(name):
        remaining = available()
        receipt["checkpoints_available_bytes"][name] = remaining
        if night():
            raise Refusal("toro_window")
        if remaining < 20 * GIB:
            raise Refusal("insufficient_ram_at_checkpoint")

    def run(name, cmd):
        checkpoint("before_" + name)
        argv = ISOLATE + cmd
        result_path = OUTPUT / "evidence" / (name + ".log")
        with result_path.open("w") as log:
            rc = subprocess.run(argv, env=environment, cwd=ROOT, stdout=log,
                                stderr=subprocess.STDOUT).returncode
        receipt["commands"].append({"argv": argv, "rc": rc, "log": str(result_path.relative_to(ROOT))})
        if rc:
            raise RuntimeError(f"{name} returned {rc}, see {result_path}")
        checkpoint("after_" + name)
        return result_path

    try:
        egl = run(f"egl_{phase}", ["/usr/bin/eglinfo", "-B", "-p", "surfaceless"])
        renderer = [line.split("renderer:", 1)[-1].strip() for line in egl.read_text().splitlines()
                    if "profile renderer:" in line]
        if not renderer or any("llvmpipe" not in name.lower() for name in renderer):
            raise RuntimeError("software_egl_renderer_unverified")
        receipt["renderer"] = renderer[0]
        if phase == "build":
            for mode in ("blocking", "final", "miss"):
                run(f"build_{mode}", BLENDER + ["--python-exit-code", "2",
                    "--python", str(ROOT / "animate.py"), "--", mode])
        elif phase == "qualified":
            for mode in ("final", "miss"):
                run(f"qualified_{mode}", BLENDER + ["--python-exit-code", "2", "--python",
                    str(ROOT / "retarget.py"), "--", mode])
        elif phase == "oracle":
            for mode, filename in (("blocking", "blocking.blend"), ("final", "take.blend"),
                                   ("miss", "miss.blend"), ("tipped", "take.blend"), ("narrow", "take.blend"), ("occluded", "take.blend"), ("false_crt", "miss.blend")):
                run(f"oracle_{mode}", BLENDER + [str(OUTPUT / filename), "--python-exit-code", "2",
                     "--python", str(ROOT / "oracle.py"), "--", mode])
        elif phase == "priority":
            run("render_priority", BLENDER + [str(OUTPUT / "take.blend"), "--python-exit-code", "2",
                     "--python", str(ROOT / "render.py"), "--", "priority"])
        elif phase == "render":
            miss_mode = "miss_full" if OUTPUT.name == "qualified-replay" else "miss"
            for mode, filename in (("final", "take.blend"), (miss_mode, "miss.blend")):
                run(f"render_{mode}", BLENDER + [str(OUTPUT / filename), "--python-exit-code", "2",
                     "--python", str(ROOT / "render.py"), "--", mode])
        elif phase == "miss-tail":
            run("render_miss_tail", BLENDER + [str(OUTPUT / "miss.blend"), "--python-exit-code", "2",
                "--python", str(ROOT / "render.py"), "--", "miss_tail"])
        elif phase == "replay-fixture":
            for mode in ("prefix", "fixture"):
                run(mode, BLENDER + ["--python-exit-code", "2", "--python",
                    str(ROOT / "replay_fixture.py"), "--", mode])
        else:
            raise RuntimeError("unknown phase")
    finally:
        save(f"scope_{phase}.json", receipt)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "inside":
        scoped(sys.argv[2], int(sys.argv[3]))
        return 0
    phase, = sys.argv[1:]
    if phase not in {"build", "oracle", "render", "qualified", "priority", "miss-tail", "replay-fixture"}:
        raise RuntimeError("unknown phase")
    (OUTPUT / "evidence").mkdir(parents=True, exist_ok=True)
    layout_config()
    proof = admit()
    parent_niceness = os.nice(0)
    argv = [*SCOPE_FLAGS[:5], f"--unit=rp4-sn-c-perf-{phase}", *SCOPE_FLAGS[5:],
            "/usr/bin/python3", "-IB", str(ROOT / "scope.py"), "inside", phase, str(parent_niceness)]
    env = {key: value for key, value in os.environ.items()
           if key not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")}
    rc = subprocess.run(argv, env={**env, **LOCALE}, cwd=ROOT).returncode
    save(f"admission_{phase}.json", {**proof, "parent_niceness": parent_niceness, "argv": argv, "rc": rc})
    return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Refusal, RuntimeError, OSError, ValueError) as exc:
        refused = isinstance(exc, Refusal)
        print(json.dumps({"reason": str(exc), "retry_when": "after 08:45 Europe/Madrid and RAM admission"
                          if refused else "after correcting the recorded harness error",
                          "next_command": ["/usr/bin/python3", "-IB", str(ROOT / "scope.py"), (sys.argv[2] if len(sys.argv) == 4 and sys.argv[1] == "inside" else sys.argv[-1])]}))
        sys.exit(1 if refused else 2)
