# SPDX-License-Identifier: AGPL-3.0-only
"""CPU-only execution, RAM admission and effective scope readback on Linux."""
from datetime import datetime, time
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from evidence import Rejected, demand

GIB = 1 << 30
CGROUP = Path("/sys/fs/cgroup")
CPUS = tuple(range(16))
LIMITS = {"memory.high": 6 * GIB, "memory.max": 8 * GIB, "memory.swap.max": 0}
ENVIRONMENT = {
    "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC",
    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0",
    "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none",
    "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe", "EGL_PLATFORM": "surfaceless",
    "MESA_SHADER_CACHE_DISABLE": "true", "BLENDER_USER_RESOURCES": "",
    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "LP_NUM_THREADS": "4",
}


def render_profile():
    profile = os.environ.get("VP_RENDER_PROFILE") or "gate-det"
    demand(profile in ("gate-det", "prod-gpu"), "invalid_render_profile")
    return profile


def studio_gpu():
    studio_runtime = str(Path(__file__).resolve().parents[1] / "production/lib/viewpoint-studio")
    if studio_runtime not in sys.path:
        sys.path.insert(0, studio_runtime)
    from viewpoint.episode_local import common, gpu, host

    return common, gpu, host


def configure_cycles(bpy, scene):
    common, gpu, _ = studio_gpu()
    try:
        return gpu.configure_with_retry(bpy, scene)
    except common.Refusal as exc:
        raise Rejected(exc.reason, str(exc)) from exc


def limits():
    if render_profile() == "prod-gpu":
        return {"memory.high": 14 * GIB, "memory.max": 16 * GIB, "memory.swap.max": 0}
    return LIMITS


def environment():
    result = os.environ | ENVIRONMENT
    if render_profile() == "prod-gpu":
        _, _, host = studio_gpu()
        result = host.profile_environment(result, "prod-gpu")
    for key in ("DISPLAY", "WAYLAND_DISPLAY"):
        result.pop(key, None)
    return result


def available():
    row, = (line for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemAvailable:"))
    _, count, unit = row.split()
    if unit != "kB":
        raise RuntimeError("unverified_mem_available")
    return int(count) * 1024


def checkpoint(quiet_hours=None):
    if quiet_hours:
        start, end, zone = quiet_hours
        now = datetime.now(ZoneInfo(zone)).time()
        start, end = time.fromisoformat(start), time.fromisoformat(end)
        inside = start <= now < end if start <= end else now >= start or now < end
        if inside:
            raise Rejected("quiet_hours", f"local time is outside {start}–{end} in {zone}")
    memory = available()
    if memory < 20 * GIB:
        raise Rejected("insufficient_ram_at_checkpoint", "available memory reaches 20 GiB")
    return memory


def admission(quiet_hours=None):
    memory = checkpoint(quiet_hours)
    if render_profile() == "prod-gpu":
        return {"available_bytes": memory, "requested_bytes": limits()["memory.max"]}
    scopes = {}
    for scope in sorted(CGROUP.rglob("*.scope")):
        if not (scope / "memory.max").is_file():
            continue
        try:
            if (scope / "memory.max").read_text().strip() == str(8 * GIB):
                scopes[str(scope.relative_to(CGROUP))] = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            if scope.exists():
                raise
    memory = checkpoint(quiet_hours)
    reserved = sum(max(0, 8 * GIB - usage) for usage in scopes.values() if usage >= GIB // 4)
    remaining = memory - reserved - 8 * GIB
    if remaining < 20 * GIB:
        raise Rejected(f"insufficient_ram_headroom:{remaining}", "projected memory reaches 20 GiB")
    return {"available_bytes": memory, "live_8g_scopes_bytes": scopes,
            "reserve_bytes": reserved, "requested_bytes": 8 * GIB,
            "projected_headroom_bytes": remaining}


def _readback():
    row, = (line for line in Path("/proc/self/cgroup").read_text().splitlines()
            if line.startswith("0::"))
    group = CGROUP / row.removeprefix("0::").lstrip("/")
    observed = ({key: (group / key).read_text().strip() for key in limits()}
              if group.suffix == ".scope" else {})
    return group, observed, tuple(sorted(os.sched_getaffinity(0)))


def effective(parent_nice):
    nice = os.nice(0)
    demand(nice == parent_nice and not ({"DISPLAY", "WAYLAND_DISPLAY"} & os.environ.keys())
           and (render_profile() == "prod-gpu" or os.environ.get("CUDA_VISIBLE_DEVICES") == ""),
           "effective_scope_mismatch")
    scope_limits = limits()
    group, observed, cpus = _readback()
    demand(group.suffix == ".scope" and cpus == CPUS
           and observed == {key: str(value) for key, value in scope_limits.items()},
           "effective_scope_mismatch")
    return {"limits_bytes": {key: int(value) for key, value in observed.items()},
            "cpus": list(cpus), "nice": nice}


def command(argv):
    selected = limits()
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect",
            "--expand-environment=no", "-p", f"MemoryHigh={selected['memory.high'] // GIB}G", "-p", f"MemoryMax={selected['memory.max'] // GIB}G",
            "-p", "MemorySwapMax=0", "--", "taskset", "-c", "0-15", *argv]
