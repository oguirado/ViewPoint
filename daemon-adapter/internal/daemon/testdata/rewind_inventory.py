"""Synthetic descriptor and controller for the scoped Rewind inventory test."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools"))
import arm64_capsule_reconcile as reconcile


def pin(path):
    return {"path": str(path), "sha256": reconcile.digest(path.read_bytes())}


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    path.chmod(0o600)


def setup(root, exe):
    run_id = os.environ["MV_TEST_REWIND_RUN_ID"]
    unit = f"metaviewer-arm64-{run_id}.scope"
    group = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::")
    if (re.fullmatch(r"[0-9a-f]{24}", run_id) is None
            or not group.endswith("/newton-ia.slice/" + unit)):
        raise ValueError("run in the dedicated Rewind inventory test scope")
    cgroup = Path("/sys/fs/cgroup" + group)
    invocation = subprocess.check_output(
        ["systemctl", "--user", "show", "--value", "-p", "InvocationID", unit], text=True).strip()
    guardian = cgroup.stat()

    placeholder = root / "arm64_capsules.py"
    placeholder.write_text("# synthetic dependency\n", encoding="utf-8")
    placeholder.chmod(0o600)
    artifact = pin(placeholder)
    source = pin(exe)
    runner = root / "runner.py"
    runner.write_text(
        'import json, pathlib, sys\n'
        'group = pathlib.Path("/proc/self/cgroup").read_text().strip().removeprefix("0::")\n'
        'print(json.dumps({"guest_command_ready": True, "cgroup": "/sys/fs/cgroup" + group}), flush=True)\n'
        'for _ in sys.stdin:\n'
        '    pass\n',
        encoding="utf-8",
    )
    runner.chmod(0o600)
    commit = "a" * 40
    image = "sha256:" + "b" * 64
    producers = {"setup": artifact, "graphical": source, "guestcommand": source}
    descriptor = {
        "source_commit": commit, "package": {"app": artifact, "asar": artifact},
        "producer_pins": producers, "package_manifest": artifact, "vm_image": image,
        "python": artifact, "runner": artifact, "reconciler": artifact, "files": [],
    }
    write(root / "setup.json", descriptor)
    journal = root / "allocations.jsonl"
    journal.touch(mode=0o600)
    (root / "allocations.lock").touch(mode=0o600)
    actor = "actor-" + reconcile.digest(f"agent:agent-arm64-{run_id}".encode())
    header = {
        "run_id": run_id, "actor": actor, "source_commit": commit, "asar_sha256": artifact["sha256"],
        "session_helper_sha256": artifact["sha256"], "setup_helper_sha256": artifact["sha256"],
        "producer_pins": producers, "package_manifest": artifact,
        "registry_sha256": pin(root / "setup.json")["sha256"],
    }
    config = root / "inventory-config.json"
    write(config, dict(header, schema="arm64-resource-inventory-config/v1",
                       journal=str(journal), root=str(root), images={"vm": image}))
    st = root.stat()
    app_pid = os.getppid()
    app_start = Path(f"/proc/{app_pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    for row in (
        dict(header, stage="session", unit=unit, root_device=st.st_dev, root_inode=st.st_ino),
        dict(stage="guardian_bound", id="guardian", unit=unit, invocation=invocation,
             cgroup=group, device=guardian.st_dev, inode=guardian.st_ino),
        dict(stage="app_pending", id="app"),
        dict(stage="app_bound", id="app", pid=app_pid, cgroup=group, start_ticks=int(app_start)),
    ):
        reconcile.append_inventory(config, "setup", dict(row, producer="setup"), placeholder)

    state = root / "state"
    runtime = root / "runtime"
    for path in (state, runtime):
        path.mkdir(mode=0o700)
    dependencies = {
        "guest_command_runtime": ("__init__", "_schemas", "wire", "schema", "config", "image", "native_checks", "protocol"),
        "rewind_runtime": ("__init__", "config", "native", "controller"),
    }
    # The synthetic controller never reads these artifacts. The host profile
    # still requires the release pin labels and a complete dependency list.
    rewind_pins = {
        "engine": "fe726e0b43c04363ac07e358be4dee982c3947c65ed3ae10c770fef5e1cd756c",
        "kernel": "43597af54cfbca19bcd7d7d91666a0a55e5a33632eada679827b9ac43393edcf",
        "broker": "0b3a451d79a01d74497038d48b9d2d5c3e47c645bb873d2c5cd2b0f7d66cd5c6",
        "busybox": "52151e7f322f926b64049cdaa1410dc3ea6485525e0624b05813791c219ae933",
    }
    write(root / "guest-profile.json", {
        "schema": "mv-rewind-host/v1", "owner_id": actor, "guardian_unit": unit,
        "python": pin(Path(sys.executable).resolve()), "python_prefix": sys.base_prefix,
        "runner": pin(runner), "controller_relative": "rewind_runtime/controller.py",
        "files": [dict(artifact, relative=f"{package}/{name}.py")
                  for package, names in dependencies.items() for name in names],
        "config_template": {
            "schema": "rewind-host-config/v1", "owner_id": actor, "runtime_admitted": True,
            "runtime_root": str(runtime), "external_cgroup": str(cgroup),
            "artifacts": {key: {"path": str(placeholder), "sha256": sha} for key, sha in rewind_pins.items()},
            "startup_seconds": 3, "stop_seconds": 3,
        },
        "state_root": str(state), "runtime_root": str(runtime),
    })


def complete(root):
    config_path = root / "inventory-config.json"
    setup_producer = root / "arm64_capsules.py"
    reconcile.seal_inventory(config_path, "setup", setup_producer)
    reconcile.seal_coordinator(config_path, setup_producer)
    config, _ = reconcile.load_config(config_path)
    reconcile.inventory_state(config, reconcile.read_journal(config["journal"]), complete=True)


if __name__ == "__main__":
    action, directory, executable = sys.argv[1:]
    if action == "setup":
        setup(Path(directory), Path(executable))
    elif action == "complete":
        complete(Path(directory))
    else:
        raise ValueError("unknown fixture action")
