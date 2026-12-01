#!/usr/bin/env python3
"""Shared U13 platform checks and operator entry point."""

import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess


MEMORY_MAX = 8 << 30
MEMORY_HIGH = 6 << 30
PIDS_MAX = 64
RETRIES = 2
DRIVER_SCHEMA = "docker_capsule_qualification/v1"
LOCAL_DOCKER = ("--host", "unix:///var/run/docker.sock")
RELEASED = {"retired", "released_never_allocated"}
CRASH_OUTCOMES = dict(zip(
    (f"B{i}" for i in range(1, 9)),
    ("released_never_allocated", "released_never_allocated", *("retired",) * 6),
))


class Stop(RuntimeError):
    """A qualification gate did not pass."""


def require(condition, message):
    if not condition:
        raise Stop(message)


def current_scope():
    memberships = Path("/proc/self/cgroup").read_text().splitlines()
    matches = [row.removeprefix("0::") for row in memberships if row.startswith("0::/")]
    user_slice = f"/user.slice/user-{os.getuid()}.slice/"
    require(len(matches) == 1 and matches[0].startswith(user_slice) and matches[0].endswith(".scope"),
            "isolated user scope is unproven")
    return Path("/sys/fs/cgroup") / matches[0].lstrip("/")


def scope_value(scope, key, expected):
    require((scope / key).read_text().strip() == str(expected), f"kernel scope gate failed for {key}")


def command_output(argv, env, request=None):
    result = subprocess.run(
        argv, input=None if request is None else json.dumps(request), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, timeout=180,
        check=False, cwd="/",
    )
    require(result.returncode == 0 and len(result.stdout) <= 1 << 20,
            "qualification command failed or exceeded the output bound")
    return result.stdout


def command_json(argv, env, request=None):
    return json.loads(command_output(argv, env, request))


def platform_preflight(args, env):
    scope = current_scope()
    require(os.geteuid() != 0, "qualification requires a non-root user")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    require(all(not int(status[key], 16) & (1 << 12) for key in ("CapEff", "CapPrm", "CapAmb")),
            "CAP_NET_ADMIN present")
    scope_value(scope, "memory.high", MEMORY_HIGH)
    scope_value(scope, "memory.max", MEMORY_MAX)
    scope_value(scope, "memory.swap.max", 0)
    scope_value(scope, "pids.max", PIDS_MAX)
    require({"memory", "pids"} <= set((scope / "cgroup.controllers").read_text().split()),
            "memory and pids controllers are not delegated")
    info = command_json([args.docker, *LOCAL_DOCKER, "info", "--format", "{{json .}}"], env)
    require(isinstance(info, dict) and info.get("ServerVersion") == "29.6.2"
            and info.get("CgroupDriver") == "systemd" and str(info.get("CgroupVersion")) == "2"
            and not any("rootless" in option for option in info.get("SecurityOptions", ())),
            "local rootful Docker platform did not match the qualification design")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    require(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot), "invalid boot ID")
    require(re.fullmatch(r"pid:\[[0-9]+\]", os.readlink("/proc/self/ns/pid")),
            "rootful proc namespace readability is unproven")
    return {"docker_version": info["ServerVersion"], "boot_id": boot, "scope": str(scope)}


def append_receipt(log, row):
    log.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
    log.flush()
    os.fsync(log.fileno())


def executable(value):
    path = Path(value)
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise argparse.ArgumentTypeError("requires an absolute executable path")
    return str(path.resolve(strict=True))


if __name__ == "__main__":
    runner = Path(__file__).resolve().parent.parent / "docker-capsule-network-u13" / "qualify_docker_capsule.py"
    runpy.run_path(str(runner), run_name="__main__")
