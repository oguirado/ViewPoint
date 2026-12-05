"""Private authority launch registration against a churning desk scope.

Pinned Tools registers a desk only when the frozen scope holds exactly the
sealed launch members. A member that briefly runs a child process at the
registration instant must not turn a live, enrollable desk into a refused
registration, because a refused registration is journaled by Tools and leaves
a born desk with no release path. A process that stays outside the sealed
inventory must still be refused.
"""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from b5_host_fixtures import require_private_stack, require_user_invocation, require_user_runtime


REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "docs/b5/g02_private_runtime.py"
SPEC = importlib.util.spec_from_file_location("g02_private_runtime", SOURCE)

# Runs inside a delegated transient unit. It drives the pinned Tools custody
# verifier through the private authority's own scoped fence, exactly as the
# authority wires it, against real cgroups and processes.
REGISTRATION_CONTROL = r"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import time

from tools import vp_fc_wire as wire
from tools.vp_fc_custody import Custody, HostDeskFence

source, runtime, unit, mode, trials = (Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3],
                                       sys.argv[4], int(sys.argv[5]))
sys.path.insert(0, str(source.parent))
import g02_private_runtime as bootstrap

desks = bootstrap.delegated_desks(unit)
fences, work, evidence = (runtime / name for name in ("fences", "rt", "evidence"))
for path in (fences, work, evidence):
    path.mkdir(mode=0o700)
fence = bootstrap.scoped_desk_fence(HostDeskFence, fences, desks, work)
boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
custody = Custody(str(evidence.resolve()), os.getuid(), str(desks), str(work.resolve()),
                  boot=lambda: boot, desk_fence=fence)
policy = {"memory_high": 1 << 30, "memory_max": 1 << 31, "memory_swap_max": 0,
          "pids_max": 64, "cpu_quota_us": 200000, "cpu_period_us": 100000}

# Each member joins the scope itself before it reports ready. The helper of the
# churn mode keeps running short-lived children inside the scope, as a desk
# helper that polls an external command does. The resident extra is a process
# that is in the scope but outside the sealed inventory for the whole trial.
MEMBER = '''
import os, sys, time
from pathlib import Path
(Path(sys.argv[1]) / "cgroup.procs").write_text(str(os.getpid()))
os.write(1, b"1")
if sys.argv[2] == "churn":
    while True:
        child = os.fork()
        if child == 0:
            time.sleep(0.03)
            os._exit(0)
        os.waitpid(child, 0)
        time.sleep(0.01)
while True:
    time.sleep(1)
'''


def start_member(scope, behaviour):
    process = subprocess.Popen([sys.executable, "-IB", "-c", MEMBER, str(scope), behaviour],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    assert select.select([process.stdout], [], [], 5)[0] and process.stdout.read(1) == b"1"
    return process


def start_ticks(pid):
    return (Path("/proc") / str(pid) / "stat").read_text().rpartition(") ")[2].split()[19]


outcomes = []
for trial in range(trials):
    attempt = os.urandom(16).hex()
    scope = desks / f"{attempt}.scope"
    scope.mkdir()
    for name, value in (("memory.high", policy["memory_high"]), ("memory.max", policy["memory_max"]),
                        ("memory.swap.max", policy["memory_swap_max"]), ("pids.max", policy["pids_max"]),
                        ("cpu.max", f'{policy["cpu_quota_us"]} {policy["cpu_period_us"]}')):
        (scope / name).write_text(str(value), encoding="ascii")
    directory = work / attempt
    directory.mkdir(mode=0o700)
    (directory / "private.qcow2").write_bytes(b"overlay")
    listeners = []
    for leaf in ("control.sock", "ready.sock", "xpra.sock", "helper.sock"):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(directory / leaf))
        listeners.append(listener)
    processes = []
    try:
        roles = (("runtime", "idle"), ("supervisor", "idle"),
                 ("helper", "churn" if mode == "churn" else "idle"))
        members = []
        for role, behaviour in roles:
            process = start_member(scope, behaviour)
            processes.append(process)
            members.append({"pid": process.pid, "role": role, "start_ticks": start_ticks(process.pid)})
        if mode == "resident":
            processes.append(start_member(scope, "idle"))
        claim = {"attempt_id": attempt, "boot_id": boot, "host_id": unit.removesuffix(".service")}
        info = scope.stat()
        inventory = {
            "schema": "vp.qemu_desk_launch/v1", "claim": claim, "incarnation": f"inc-{attempt[:12]}",
            "scope": {"path": str(scope), "device": str(info.st_dev), "inode": str(info.st_ino),
                      "invocation_id": f"inv-{attempt[:12]}"},
            "members": members, "overlay_path": "private.qcow2",
            "sockets": {"control": "control.sock", "guest_ready": "ready.sock", "xpra": "xpra.sock",
                        "helpers": ["helper.sock"]},
        }
        name = f"desk-launch-{attempt}"
        artifact = evidence / f"{name}.json"
        artifact.write_bytes(wire.canonical(inventory))
        artifact.chmod(0o444)
        reference = {"id": name, "sha256": wire.digest(inventory)}
        began = time.monotonic()
        try:
            with ExitStack() as fencing:
                launch = custody.register_desk_launch(reference, claim, policy, fencing)
            outcome = {"registered": launch["members"] == members}
        except (OSError, ValueError) as error:
            outcome = {"registered": False, "error": f"{type(error).__name__}: {error}"}
        outcome["seconds"] = round(time.monotonic() - began, 3)
        outcome["frozen_after"] = (scope / "cgroup.freeze").read_text().strip()
        outcomes.append(outcome)
    finally:
        for process in processes:
            process.kill()
            process.wait(timeout=10)
        for listener in listeners:
            listener.close()
        deadline = time.monotonic() + 5
        while bootstrap.cgroup_events(scope)[b"populated"] != b"0" and time.monotonic() < deadline:
            time.sleep(0.01)
        scope.rmdir()
print(json.dumps(outcomes))
"""


class RegistrationSettleTests(unittest.TestCase):
    def run_control(self, mode, trials):
        module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(module)
        stack = require_private_stack(self, module, REPO)
        require_user_invocation(self)
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        with tempfile.TemporaryDirectory(dir=require_user_runtime(self)) as scratch:
            runtime = Path(scratch).resolve()
            module.tools_export(stack / "tools-8a00cea.tar", runtime)
            result = subprocess.run(
                ["systemd-run", "--user", "--wait", "--collect", "--pipe", "--quiet", f"--unit={unit}",
                 "-p", "Delegate=yes", *module.MEMORY,
                 f"--setenv=PYTHONPATH={module.pythonpath(stack, runtime)}",
                 sys.executable, "-B", "-c", REGISTRATION_CONTROL, str(SOURCE), str(runtime), unit,
                 mode, str(trials)],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_an_idle_desk_registers(self):
        outcomes = self.run_control("idle", 3)
        self.assertEqual([row["registered"] for row in outcomes], [True] * 3, outcomes)

    def test_a_member_running_transient_children_still_registers_every_desk(self):
        outcomes = self.run_control("churn", 8)
        self.assertEqual([row["registered"] for row in outcomes], [True] * 8, outcomes)
        self.assertTrue(all(row["frozen_after"] == "0" for row in outcomes), outcomes)

    def test_a_resident_process_outside_the_inventory_is_still_refused(self):
        outcomes = self.run_control("resident", 3)
        self.assertEqual([row["registered"] for row in outcomes], [False] * 3, outcomes)
        self.assertTrue(all(row["frozen_after"] == "0" for row in outcomes), outcomes)
        # The settle window is bounded well inside the client's five second exchange.
        self.assertTrue(all(row["seconds"] < 4 for row in outcomes), outcomes)


if __name__ == "__main__":
    unittest.main()
