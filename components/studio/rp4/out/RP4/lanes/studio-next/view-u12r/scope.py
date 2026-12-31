#!/usr/bin/env python3
"""Admit a Blender background command using the RP4 CPU resource contract."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
EVIDENCE = Path(os.environ.get("RP4_CHECK_EVIDENCE", ROOT/"evidence")).resolve()
if not (EVIDENCE == ROOT/"evidence" or (ROOT/".runtime") in EVIDENCE.parents):
    raise ValueError("scope receipts must stay inside the lane")
GIB = 1024**3
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC",
           DISPLAY="", WAYLAND_DISPLAY="", CUDA_VISIBLE_DEVICES="",
           HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
           LIBGL_ALWAYS_SOFTWARE="1", GALLIUM_DRIVER="llvmpipe", EGL_PLATFORM="surfaceless",
           __EGL_VENDOR_LIBRARY_FILENAMES="/usr/share/glvnd/egl_vendor.d/50_mesa.json",
           MESA_LOADER_DRIVER_OVERRIDE="llvmpipe",
           XDG_CACHE_HOME=str(ROOT / ".runtime"), TMPDIR=str(ROOT / ".runtime"),
           PYTHONDONTWRITEBYTECODE="1", PWD=str(ROOT))

def available():
    with open("/proc/meminfo") as source:
        return next(int(line.split()[1]) * 1024 for line in source if line.startswith("MemAvailable:"))

def closed_window():
    now = datetime.datetime.now(ZoneInfo("Europe/Madrid")).time()
    return datetime.time(0, 10) <= now < datetime.time(8, 45)

def reserved():
    scopes = subprocess.check_output(
        ["systemctl", "--user", "list-units", "--type=scope", "--state=running",
         "--plain", "--no-legend"], text=True, env=ENV).splitlines()
    units = [line.split()[0] for line in scopes if line.split()]
    if not units:
        return []
    properties = subprocess.check_output(
        ["systemctl", "--user", "show", "-p", "Id", "-p", "MemoryMax",
         "-p", "MemoryCurrent", *units], text=True, env=ENV)
    active = []
    for block in properties.strip().split("\n\n"):
        data = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if data.get("MemoryMax") == str(8 * GIB):
            current = int(data["MemoryCurrent"])
            if current >= 256 * 1024**2:
                active.append({"unit": data["Id"], "current_bytes": current,
                               "reserved_bytes": max(0, 8 * GIB - current)})
    return active

def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--retryable":
        row = json.loads((EVIDENCE / f"{sys.argv[2]}-scope.json").read_text())
        return 0 if row.get("refusal") else 1
    label, *arguments = sys.argv[1:]
    (ROOT / ".runtime").mkdir(exist_ok=True)
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    if not label.replace("-", "").isalnum():
        raise ValueError("invalid receipt label")
    next_command = ["./run.sh"]
    port_lane = os.environ.get("RP4_PORT_LANE")
    if port_lane in {"view-u6", "view-u8b", "view-u9", "view-u10", "view-u11"}:
        next_command = ["./port.sh", port_lane]
    reservations = reserved()
    ram = available()
    projected = ram - sum(row["reserved_bytes"] for row in reservations) - 8 * GIB
    prefix = ["systemd-run", "--user", "--scope", "--quiet",
              "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0",
              "nice", "-n", "15", "taskset", "-c", "0-15"]
    if arguments and arguments[0] == "--exec":
        command = prefix + arguments[1:]
    else:
        if arguments and arguments[0].endswith(".blend"):
            arguments[0] = str((ROOT / arguments[0]).resolve())
        for index, value in enumerate(arguments[:-1]):
            if value == "--python":
                arguments[index + 1] = str((ROOT / arguments[index + 1]).resolve())
        command = prefix + ["blender", "-b", "--disable-autoexec", "-t", "16",
                            "--python-exit-code", "9", *arguments]
    row = {"label": label, "command": command, "mem_available_bytes": ram,
           "projected_headroom_bytes": projected, "reservations": reservations,
           "environment": {key: ENV[key] for key in ("LC_ALL", "LANG", "TZ", "DISPLAY",
                                                      "CUDA_VISIBLE_DEVICES", "GALLIUM_DRIVER",
                                                      "__EGL_VENDOR_LIBRARY_FILENAMES", "EGL_PLATFORM")}}
    night = closed_window()
    if night or projected < 20 * GIB:
        row["rc"] = 2
        row["refusal"] = {"reason": "Toro window" if night else "RAM admission",
                          "retry_when": "08:45 Europe/Madrid" if night else "projected headroom >= 20 GiB",
                          "next_command": next_command}
    else:
        started = time.monotonic()
        with (EVIDENCE / f"{label}.log").open("w") as log:
            row["rc"] = subprocess.call(command, cwd=ROOT, env=ENV, stdout=log, stderr=log)
        row["wall_seconds"] = round(time.monotonic() - started, 3)
        if row["rc"] != 0:
            with (EVIDENCE / f"{label}.log").open() as log:
                for line in log:
                    if line.startswith('{"reason":'):
                        reported = json.loads(line)
                        if set(reported) == {"reason", "retry_when", "next_command"}:
                            row["refusal"] = {**reported, "next_command": next_command}
    if "refusal" in row:
        print(json.dumps(row["refusal"], ensure_ascii=False))
    (EVIDENCE / f"{label}-scope.json").write_text(json.dumps(row, indent=2) + "\n")
    return row["rc"]

if __name__ == "__main__":
    sys.exit(main())
