# SPDX-License-Identifier: AGPL-3.0-only
"""Offline controls for Wave P admission, registration and the frozen scorer."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import calm_window
import command_workload
import timed


class TimedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frozen = timed.frozen()
        cls.protocol = frozen["protocol.json"]
        cls.arm = frozen["arms/P.json"]

    def test_schedule(self):
        pilots, orders = timed.schedule(self.protocol["estimator"])
        self.assertEqual(pilots, ("AB", "BA", "AB"))
        self.assertEqual(orders, ("ABBA", "BAAB") * 6)
        self.assertTrue(all(order.count("A") == order.count("B") == 2 for order in orders))

    def test_pooled_budgets_and_dormant_control(self):
        a = {"side": "A", "outer_ns": 100, "verified_receipts": 3}
        b = {"side": "B", "outer_ns": 101, "verified_receipts": 3, "complete_scopes": 3,
             "calibration_scopes": 10, "scope_incremental_ns": 400, "instrument_attributable_ns": 1,
             "attribution_outer_ns": 101}
        scores = timed.score([(a, b, b, a)] * 12, self.protocol)
        self.assertEqual(scores["scope_incremental_ns"]["paired_interval"], [40, 40])
        self.assertTrue(all(score["pass"] for score in scores.values()))
        self.assertAlmostEqual(scores["verified_throughput_loss_pct"]["estimate"], 100 / 101)

        over = b | {"scope_incremental_ns": 420, "instrument_attributable_ns": 2, "outer_ns": 104}
        self.assertFalse(any(stat["pass"] for stat in timed.score([(a, over, over, a)] * 12,
                                                                 self.protocol).values()))
        dormant = timed.score([(a, a | {"side": "B"})] * 12, self.protocol, dormant=True)
        self.assertEqual(dormant["compiled_out_loss_pct_vs_compiled_in_disabled"]["paired_interval"], [0, 0])
        with self.assertRaisesRegex(ValueError, "missing qualification block"):
            timed.score([(a, b)] * 11, self.protocol)
        with self.assertRaisesRegex(ValueError, "unidentified throughput"):
            timed.score([(a, b | {"outer_ns": 0})] * 12, self.protocol)

    def test_bootstrap_keeps_whole_blocks_and_uses_frozen_draws(self):
        def statistic(sample):
            assert all(left == -right for left, right in sample)
            return {"mean": sum(left for left, _ in sample) / len(sample)}

        pools = [(index, -index) for index in range(12)]
        result = timed.bootstrap(pools, self.protocol["estimator"], statistic)["mean"]
        self.assertEqual(result, {"estimate": 5.5, "paired_interval": [3.5, 7.416666666666667]})

    def test_missing_lease_does_not_enter_sampling(self):
        shared = {"affinity": list(range(20)), "cpuset.cpus": "", "cpuset.cpus.effective": "0-19",
                  "cpuset.cpus.exclusive.effective": "", "cpuset.cpus.partition": "member"}
        with (patch.object(calm_window, "inspect", return_value=shared),
              patch.object(calm_window, "sample") as sample):
            admission, spec = timed.admission(SimpleNamespace(registration=None, registration_sha256=None),
                                              self.protocol, self.arm)
        self.assertEqual(admission["status"], "NOT-DONE")
        self.assertIn("CPUs 16-19 are not exclusively leased", admission["errors"])
        self.assertIsNone(spec)
        sample.assert_not_called()
        leased = {key: "16-19" if key.startswith("cpuset.cpus") else value for key, value in shared.items()}
        leased.update(affinity=list(range(16, 20)))
        leased["cpuset.cpus.partition"] = "isolated"
        calm_window.exclusive(leased)
        with self.assertRaisesRegex(ValueError, "not exclusively leased"):
            calm_window.exclusive(leased | {"cpuset.cpus.partition": "isolated invalid"})

    def test_watcher_requires_fresh_three_sample_grant(self):
        samples = [{"monotonic_ns": t * 120_000_000_000, "cpu_pct": 34, "load1": 7, "gpu_pct": 9}
                   for t in range(3)]
        lease = {"id": "test", "private_start_watcher": {"lease_id": "test", "samples": samples}}
        calm_window.check_watcher(lease, self.protocol, 240_000_000_000)
        with self.assertRaisesRegex(ValueError, "stale or foreign"):
            calm_window.check_watcher(lease, self.protocol, 361_000_000_000)
        samples[1]["gpu_pct"] = 10
        with self.assertRaisesRegex(ValueError, "threshold"):
            calm_window.check_watcher(lease, self.protocol, 240_000_000_000)

    def test_missed_group_retains_unrun_slots(self):
        runner = timed.Run.__new__(timed.Run)
        runner.protocol = self.protocol
        emitted = []
        runner.emit = lambda kind, data: emitted.append((kind, data))
        with patch.object(runner, "slot", create=True, return_value={"status": "INVALID"}) as slot:
            with self.assertRaisesRegex(ValueError, "invalid slot"):
                runner.group(None, {"attempts": ["registered"]}, Path("."), "primary", "ABBA")
        slot.assert_called_once()
        self.assertEqual([item[1].get("status") for item in emitted], ["NOT-RUN"] * 3 + [None])
        self.assertEqual(emitted[-1][1]["replacement"], None)

    def test_backend_receipt_and_refusal(self):
        argv = ["-IB", "-c", "import json, sys; print(json.dumps({'status': sys.argv[1], 'value': 7}))"]
        spec = {"display": None, "backend": {"path": sys.executable},
                "success": {"status": "VERIFIED"}, "receipt_fields": ["value"], "attempts": [
                    {"id": "ok", "argv": [*argv, "VERIFIED"]},
                    {"id": "refused", "argv": [*argv, "REFUSED"]},
                ]}
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            profile = command_workload.Profile(spec, workspace, {}, {}, None)
            with profile.slot(workspace) as observer:
                self.assertEqual(observer.verify("ok"), sha256(b'{"value":7}').hexdigest())
                self.assertIsNone(observer.verify("refused"))
                self.assertTrue(Path(observer.environment["HOME"]).is_relative_to(workspace))


if __name__ == "__main__":
    unittest.main()
