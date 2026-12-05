# SPDX-License-Identifier: AGPL-3.0-only
"""Media command runner and device selection for the scoped local profiles."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import common as C

GIB = 1 << 30
FLOOR = 20 * GIB
CAP = 8 * GIB
GROUPS = Path("/sys/fs/cgroup")
LOCALE = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"}
RUNTIME = dict(LOCALE, PATH="/usr/bin:/bin", TMPDIR="/tmp", XDG_CACHE_HOME="/tmp",
               XDG_CONFIG_HOME="/tmp", XDG_RUNTIME_DIR="/tmp", PYTHONDONTWRITEBYTECODE="1",
               BLENDER_USER_CONFIG="/tmp", LIBGL_ALWAYS_SOFTWARE="1", GALLIUM_DRIVER="llvmpipe",
               CUDA_VISIBLE_DEVICES="", NVIDIA_VISIBLE_DEVICES="none", MESA_SHADER_CACHE_DISABLE="true",
               __EGL_VENDOR_LIBRARY_FILENAMES="/usr/share/glvnd/egl_vendor.d/50_mesa.json",
               EGL_PLATFORM="surfaceless", LP_NUM_THREADS="2", OMP_NUM_THREADS="1")


def render_profile(value=None):
    profile = (os.environ.get("VP_RENDER_PROFILE") or "gate-det") if value is None else value
    C.require(profile in ("gate-det", "prod-gpu"), "invalid_render_profile")
    return profile


def select_cuda(bpy, scene, *, denoise=True):
    """Select one CUDA device and disable all CPU rendering devices."""
    C.require(bpy.app.background, "background_blender_required")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "CUDA"
        prefs.refresh_devices()
    except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
        raise C.Refusal("HOLD_DEVICE", f"CUDA initialization: {exc}") from exc
    devices = [device for device in prefs.devices if device.type == "CUDA"]
    C.require(prefs.compute_device_type == "CUDA" and devices, "HOLD_DEVICE", "No CUDA device")
    selected = devices[0]
    for device in prefs.devices:
        device.use = device.id == selected.id and device.type == "CUDA"
    scene.render.engine = "CYCLES"
    scene.render.use_persistent_data = True
    scene.cycles.device = "GPU"
    scene.cycles.use_denoising = False
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except (TypeError, ValueError):
        oidn_available = False
    else:
        oidn_available = scene.cycles.denoiser == "OPENIMAGEDENOISE"
    scene.cycles.use_denoising = denoise and oidn_available
    if scene.cycles.use_denoising and hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = True
    return {"backend": prefs.compute_device_type, "compute_device": scene.cycles.device,
            "devices": [{"name": d.name, "id": d.id, "type": d.type, "enabled": d.use}
                        for d in prefs.devices],
            "denoiser": scene.cycles.denoiser if scene.cycles.use_denoising else "OFF",
            "oidn_available": oidn_available,
            "denoise_gpu_requested": scene.cycles.use_denoising
            and bool(getattr(scene.cycles, "denoising_use_gpu", False))}


def report_cuda(bpy, scene, *, denoise=True):
    readback = select_cuda(bpy, scene, denoise=denoise)
    print("VP_DEVICE " + json.dumps(readback, sort_keys=True), flush=True)
    return readback


def profile_environment(environment, profile):
    env = environment.copy()
    if profile == "prod-gpu":
        for key in ("CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES"):
            env.pop(key, None)
            if key in os.environ:
                env[key] = os.environ[key]
        env["VP_RENDER_PROFILE"] = profile
    return env


def cuda_devices():
    paths = sorted(Path("/dev").glob("nvidia[0-9]*"))
    paths.extend(Path("/dev") / name for name in ("nvidiactl", "nvidia-uvm", "nvidia-uvm-tools"))
    return [str(path) for path in paths if path.is_char_device()]


def cuda_memory_readback():
    """Probe the first visible CUDA device without starting a render session."""
    import ctypes as ct

    nodes = cuda_devices()
    result = {"nodes": nodes}
    if not {"/dev/nvidia-uvm", "/dev/nvidia-uvm-tools"} <= set(nodes) or not all(
            os.access(node, os.R_OK | os.W_OK) for node in nodes):
        return result | {"error": "CUDA device nodes unavailable or not writable"}
    try:
        driver = ct.CDLL("libcuda.so.1")
    except OSError as exc:
        return result | {"error": str(exc)}
    device, context = ct.c_int(), ct.c_void_p()
    free, total = ct.c_size_t(), ct.c_size_t()
    retained = False
    for symbol, args in (
        ("cuInit", (0,)),
        ("cuDeviceGet", (ct.byref(device), 0)),
        ("cuDevicePrimaryCtxRetain", (ct.byref(context), device)),
        ("cuCtxSetCurrent", (context,)),
        ("cuMemGetInfo_v2", (ct.byref(free), ct.byref(total))),
    ):
        status = getattr(driver, symbol)(*args)
        if status:
            result.update(error=symbol, cuda_status=status)
            break
        retained |= symbol == "cuDevicePrimaryCtxRetain"
    else:
        result.update(free_bytes=free.value, total_bytes=total.value)
    if retained:
        driver.cuCtxSetCurrent(ct.c_void_p())
        driver.cuDevicePrimaryCtxRelease_v2(device)
    return result


CUDA_CONFIG = Path("/usr/share/blender/scripts/addons/cycles/source/kernel/device/cuda/config.h")
LEGACY_CUDA_CONFIG_SHA256 = "ba867c2006e0b0fd73b3b66e0805af55ae7b10d21c7f00cba190c6db2a2aa545"


def gb10_kernel_config(work):
    """Provide sm_121 launch bounds to the exact legacy Cycles source on this host."""
    if not CUDA_CONFIG.is_file() or C.sha_file(CUDA_CONFIG) != LEGACY_CUDA_CONFIG_SHA256:
        return None
    expected = b"/* unknown architecture */\n#else"
    original = CUDA_CONFIG.read_bytes()
    C.require(original.count(expected) == 1, "HOLD_DEVICE", "unexpected Cycles architecture guard")
    # Device attributes come from CUDA on the GB10. The block size is a solver
    # tuning choice, and this clause applies only when nvcc targets sm_121.
    clause = b"""/* GB10: sm_121 CUDA driver device attributes. */
#elif __CUDA_ARCH__ == 1210
#  define GPU_MULTIPRESSOR_MAX_REGISTERS 65536
#  define GPU_MULTIPROCESSOR_MAX_BLOCKS 24
#  define GPU_BLOCK_MAX_THREADS 1024
#  define GPU_THREAD_MAX_REGISTERS 255
#  define GPU_KERNEL_BLOCK_NUM_THREADS 256
#  define GPU_KERNEL_MAX_REGISTERS 96

"""
    overlay = work / "cycles-gb10-config.h"
    adapted = original.replace(expected, clause + expected)
    if not overlay.exists():
        with overlay.open("xb") as stream:
            stream.write(adapted)
    C.require(not overlay.is_symlink() and overlay.read_bytes() == adapted,
              "HOLD_DEVICE", "changed GB10 Cycles configuration")
    return overlay


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:") and line.split()[-1] == "kB":
            return int(line.split()[1]) * 1024
    raise RuntimeError("MemAvailable unavailable")


def checkpoint():
    memory = available()
    C.require(memory >= FLOOR, "ram_checkpoint_hold")
    return memory


def cap_bytes():
    configured = os.environ.get("VP_EPISODE_MEMORY_MAX", "8G")
    C.require(configured in ("8G", "16G"), "invalid_scope_memory_max")
    C.require(render_profile() == "gate-det" or configured == "8G", "HOLD_SCOPE")
    return int(configured[:-1]) * GIB


def admission():
    cap = cap_bytes()
    memory = checkpoint()
    if cap == 16 * GIB:
        headroom = memory - cap
        C.require(headroom >= FLOOR, "ram_admission_hold")
        return {"available_bytes": memory, "reservation_bytes": cap, "rule": "explicit-16G",
                "post_reservation_headroom_bytes": headroom}
    reservations = {}
    for scope in GROUPS.rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() != str(CAP):
                continue
            if "populated 1" in (scope / "cgroup.events").read_text().splitlines():
                reservations[str(scope)] = int((scope / "memory.current").read_text())
        except (FileNotFoundError, ProcessLookupError):
            continue
    used = sum(max(0, CAP - value) if value >= 256 * (1 << 20) else value
               for value in reservations.values())
    headroom = memory - used - cap
    C.require(headroom >= FLOOR, "ram_admission_hold")
    return {"available_bytes": memory, "reserved_bytes": used,
            "post_reservation_headroom_bytes": headroom, "live_8g_scopes": reservations,
            "reservation_bytes": cap, "rule": "8G-live-reservations"}


def containment():
    path = Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    group = GROUPS / path
    limits = {name: (group / name).read_text().strip()
              for name in ("memory.high", "memory.max", "memory.swap.max")}
    return path, limits, sorted(os.sched_getaffinity(0)), os.nice(0)


def matches_scope(cap, priority, observed):
    path, limits, affinity, niceness = observed
    expected = {"memory.high": str(6 * GIB), "memory.max": str(cap), "memory.swap.max": "0"}
    return path.endswith(".scope") and limits == expected and affinity == list(range(16)) and niceness == priority


def scoped(work, reads, commands):
    """Run media commands in a verified CPU scope and record each observed exit."""
    priority = max(15, os.nice(0))
    try:
        in_scope = matches_scope(cap_bytes(), priority, containment())
    except OSError:
        in_scope = False
    if in_scope:
        available_bytes = checkpoint()
        admitted = {"available_bytes": available_bytes, "reservation_bytes": cap_bytes(),
                    "additional_reservation_bytes": 0, "rule": "verified-existing-scope"}
    else:
        admitted = admission()
    receipt = work / "scope.json"
    plan = work / "scope-plan.json"
    profile = render_profile()
    if profile == "prod-gpu":
        reads = [*reads, Path(__file__).resolve().parents[2]]
    if profile == "prod-gpu":
        commands = [dict(command, argv=[*command["argv"], "--cycles-device", "CUDA"])
                    if Path(command["argv"][0]).name == "blender" else command for command in commands]
    C.write(plan, {"read_roots": [str(root) for root in reads], "commands": commands,
                   "admission": admitted, "niceness": priority,
                   **({"profile": profile} if profile == "prod-gpu" else {})})
    argv = [sys.executable, "-EB", "-m", "viewpoint.episode_local.host", str(plan)]
    if not in_scope:
        argv = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
                "-p", "MemoryHigh=6G", "-p", f"MemoryMax={admitted['reservation_bytes'] // GIB}G",
                "-p", "MemorySwapMax=0", "--", "nice", "-n", str(priority - os.nice(0)),
                "taskset", "-c", "0-15", *argv]
    runtime = Path(__file__).resolve().parents[2]
    result = subprocess.run(argv, cwd=runtime, env=dict(os.environ, **LOCALE), capture_output=True)
    if not receipt.exists():
        raise RuntimeError(f"scope exited {result.returncode}: {result.stderr.decode(errors='replace')[-400:]}")
    actual = C.load(receipt)
    actual["launcher_argv"] = argv
    actual["launcher_rc"] = result.returncode
    C.write(receipt, actual)
    if actual.get("reason"):
        raise C.Refusal(actual["reason"])
    if result.returncode != 0:
        raise RuntimeError(f"scope exited {result.returncode}: {result.stderr.decode(errors='replace')[-400:]}")
    return actual


def sandbox(work, roots, profile="gate-det"):
    argv = ["bwrap", "--die-with-parent", "--unshare-net", "--new-session", "--dev", "/dev",
            "--proc", "/proc", "--tmpfs", "/tmp", "--ro-bind", "/usr", "/usr"]
    for name in ("/lib", "/lib64", "/bin", "/sbin"):
        if Path(name).is_symlink():
            argv += ["--symlink", os.readlink(name), name]
        elif Path(name).exists():
            argv += ["--ro-bind", name, name]
    for name in ("/etc/alternatives", "/etc/ld.so.cache", "/etc/fonts"):
        if Path(name).exists():
            argv += ["--ro-bind", name, name]
    if profile == "prod-gpu":
        for device in cuda_devices():
            argv += ["--dev-bind", device, device]
        # CUDA on GB10 queries the kernel's memory topology and module state.
        for path in ("/sys/devices/system/memory/block_size_bytes",
                     "/sys/devices/system/cpu/online", "/sys/devices/system/node",
                     "/sys/module/nvidia/initstate", "/sys/module/nvidia_uvm/initstate"):
            if Path(path).exists():
                argv += ["--ro-bind", path, path]
        for gpu in sorted(Path("/proc/driver/nvidia/gpus").glob("*")):
            numa_node = Path("/sys/bus/pci/devices") / gpu.name / "numa_node"
            if numa_node.is_file():
                physical = numa_node.resolve()
                argv += ["--ro-bind", str(physical), str(physical),
                         "--symlink", str(physical.parent), str(numa_node.parent)]
        overlay = gb10_kernel_config(Path(work))
        if overlay is not None:
            argv += ["--ro-bind", str(overlay), str(CUDA_CONFIG)]
    for root in dict.fromkeys(roots):
        if root != str(work):
            argv += ["--ro-bind", root, root]
    return [*argv, "--bind", str(work), str(work), "--chdir", str(work), "--"]


def inside(plan_path):
    work = plan_path.parent
    plan = C.load(plan_path)
    observed = containment()
    if not matches_scope(plan["admission"]["reservation_bytes"], plan["niceness"], observed):
        raise RuntimeError("effective scope mismatch")
    _, limits, affinity, niceness = observed
    record = {"admission": plan["admission"], "limits_bytes": {key: int(value) for key, value in limits.items()},
              "cpu_affinity": affinity, "niceness": niceness, "commands": [], "checkpoints_bytes": []}
    receipt = work / "scope.json"
    profile = render_profile(plan.get("profile", "gate-det"))
    environment = profile_environment(RUNTIME, profile)
    for command in plan["commands"]:
        try:
            record["checkpoints_bytes"].append(checkpoint())
        except C.Refusal as exc:
            record["reason"] = exc.reason
            C.write(receipt, record)
            return 1
        started = time.monotonic()
        execution_profile = profile if Path(command["argv"][0]).name == "blender" else "gate-det"
        prefix = sandbox(work, plan["read_roots"], execution_profile)
        with (work / (command["name"] + ".log")).open("wb") as stream:
            proc = subprocess.Popen([*prefix, *command["argv"]],
                                    env=environment if execution_profile == "prod-gpu" else RUNTIME,
                                    stdout=stream, stderr=subprocess.STDOUT)
            try:
                rc = proc.wait(timeout=command["timeout"])
            except subprocess.TimeoutExpired:
                os.kill(proc.pid, signal.SIGKILL)
                proc.wait()
                rc = 124
        record["commands"].append({"argv": command["argv"], "name": command["name"],
                                   "rc": rc, "elapsed_s": round(time.monotonic() - started, 3)})
        C.write(receipt, record)
        if rc != 0:
            return 0  # the caller interprets the recorded child exit
    try:
        record["checkpoints_bytes"].append(checkpoint())
    except C.Refusal as exc:
        record["reason"] = exc.reason
        C.write(receipt, record)
        return 1
    C.write(receipt, record)
    return 0


if __name__ == "__main__":
    sys.exit(inside(Path(sys.argv[1])))
