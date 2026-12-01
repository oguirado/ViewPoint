"""Opt-in G11 throughput acceptance on the registered C7 rewind artifacts."""

from argparse import Namespace
import json
import os
from pathlib import Path
import secrets
import time
import unittest
from unittest.mock import patch

from fc_boot import digest
from fc_restore_live import verified_profile
from fc_restore_live_native import NativeC7, runtime_artifacts
import test_fc_restore_live_native as fixture


def ready_throughput(cold_ns, fork_ns):
    """Compare ready guests per second for equally sized groups of successful launches."""
    if not cold_ns or len(cold_ns) != len(fork_ns) or min((*cold_ns, *fork_ns)) <= 0:
        raise AssertionError("G11 requires matched, positive readiness samples")
    cold_total, fork_total = sum(cold_ns), sum(fork_ns)
    ratio = cold_total / fork_total
    if cold_total < 2 * fork_total:
        raise AssertionError(f"G11 throughput below 2× cold starts: {ratio:.4f}×")
    return ratio


class ReadyThroughputControl(unittest.TestCase):
    def test_g11_enforces_the_ready_throughput_threshold(self):
        with self.assertRaisesRegex(AssertionError, "G11 throughput below"):
            ready_throughput([200, 200], [100, 101])
        self.assertEqual(ready_throughput([200, 200], [100, 100]), 2)
        for cold, forks in (([], []), ([200], [100, 100]), ([200], [0])):
            with self.assertRaisesRegex(AssertionError, "matched, positive"):
                ready_throughput(cold, forks)


class ApprovedRewind(fixture.C7Q2Fixture, unittest.TestCase):
    cell_type = NativeC7

    def setUp(self):
        required = ("FC_BOOT_C7_OWNER_CONFIG", "FC_BOOT_C7_TOOLS_SOCKET", "FC_BOOT_CONTRACT_ROOT",
                    "FC_BOOT_Q2_CGROUP")
        absent = [name for name in required if not os.environ.get(name)]
        self.assertFalse(absent, f"G11 provisioning absent: {', '.join(absent)}")
        args = Namespace(config=Path(os.environ[required[0]]), socket=Path(os.environ[required[1]]),
                         contract_root=Path(os.environ[required[2]]))
        owner, _, _, admission, pins = verified_profile(args)
        super().setUp()
        self.tools.profile = admission["profile"]
        self.policy.held = runtime_artifacts(owner["runtime"], self.tools.profile, pins)

    def launch_ready(self, cell, point, seed):
        # Both arms end at the actual rewind broker's authenticated ready handshake.
        started = time.monotonic_ns()
        with patch.object(NativeC7, "preflight", fixture.qualified):
            cell.launch(point, seed)
        return time.monotonic_ns() - started

    def close_cleanly(self, cell):
        proof, observations = cell.retire()
        self.assertEqual((proof["kind"], observations), ("reaped", {"scope_gone": True, "surviving_pids": []}))
        self.assertFalse(cell.scope.exists() or cell.workspace.exists())

    def test_registered_rewind_ready_forks_double_cold_throughput(self):
        self.point = "c7-" + secrets.token_hex(16)
        seed = secrets.token_hex(32)
        value = digest(["g11-baseline", self.point])
        parent = self.cell("parent")
        self.launch_ready(parent, None, seed)
        parent.act(value)
        path = self.evidence / (self.point + ".disk")
        parent.mark(path)
        point = self.manifest(path, self.point)
        samples = {"cold": [], "fork": []}
        for index, order in enumerate((("cold", "fork"), ("fork", "cold")) * 2):
            for arm in order:
                cell = self.cell(f"{arm}-{index}")
                elapsed = self.launch_ready(cell, point if arm == "fork" else None, seed)
                if arm == "cold":
                    cell.act(value)
                self.assertEqual(cell.read()["value"], value)
                self.close_cleanly(cell)
                samples[arm].append(elapsed)
            self.assertEqual(parent.read()["value"], value)
        self.close_cleanly(parent)
        print("C7_G11_TIMING " + json.dumps({"profile_sha256": self.policy.held[0],
                                          "cold_ready_ns": samples["cold"],
                                          "fork_ready_ns": samples["fork"]}), flush=True)
        ready_throughput(samples["cold"], samples["fork"])


if __name__ == "__main__":
    unittest.main()
