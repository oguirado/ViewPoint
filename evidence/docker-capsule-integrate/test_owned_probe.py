"""U13 must qualify an owned probe before it can dispatch L1."""

import argparse
import io
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


HARNESS = Path(__file__).resolve().parent.parent / "docker-capsule-network-u13" / "qualify_docker_capsule.py"


class OwnedProbe(unittest.TestCase):
    def test_live_baseline_resamples_only_proven_psi_refusals(self):
        for expected, refusals, cleanup in (
            ("reached owned probe", 2, "refused_before_reservation"),
            ("host_pressure", 31, "refused_before_reservation"),
            ("L0/baseline", 1, "held_unknown"),
        ):
            with self.subTest(expected=expected):
                qualify = runpy.run_path(str(HARNESS))["qualify"]
                harness = qualify.__globals__
                samples = []
                receipts = []
                now = 0

                def sleep(seconds):
                    nonlocal now
                    now += seconds

                def driver(_argv, _env, request):
                    if request["case"] == "owned-probe":
                        raise harness["Stop"]("reached owned probe")
                    self.assertEqual((request["phase"], request["case"], request["retry"]),
                                     ("L0", "baseline", 0))
                    samples.append((now, request["case_id"]))
                    if len(samples) <= refusals:
                        return dict(request, status="stopped", cleanup_state=cleanup,
                                    uncapped_observed=False, residual_count=0,
                                    error="PSI_PRESSURE_EXCEEDED")
                    checks = dict.fromkeys(("w0_baseline", "medicion_c01_baseline", "medicion_c03_baseline"), True)
                    return dict(request, status="pass", cleanup_state="released_never_allocated",
                                uncapped_observed=False, residual_count=0, checks=checks)

                args = argparse.Namespace(offline=False, driver="/driver", pids=64,
                                          memory_bytes=64 << 20, serial_batch=None)
                with patch.dict(harness, platform_preflight=lambda _args, _env: {},
                                command_json=driver, append_receipt=lambda _log, row: receipts.append(row)), \
                        patch("time.monotonic", lambda: now), patch("time.sleep", sleep):
                    with self.assertRaisesRegex(harness["Stop"], expected):
                        qualify(args, {}, io.StringIO(), "a" * 32)

                count = refusals + (expected == "reached owned probe")
                self.assertEqual([at for at, _ in samples], [60 * n for n in range(count)])
                self.assertEqual(len({case_id for _, case_id in samples}), count)
                self.assertEqual(len(receipts), count + 1)  # includes the platform receipt

    def test_live_l0_requires_retired_owned_probe_before_l1(self):
        for retired in (True, False):
            with self.subTest(retired=retired):
                qualify = runpy.run_path(str(HARNESS))["qualify"]
                harness = qualify.__globals__
                calls = []
                memory = 64 << 20
                pids = 32

                def driver(_argv, _env, request):
                    case = request["case"]
                    calls.append((request["phase"], case))
                    if request["phase"] == "L1":
                        raise harness["Stop"]("reached L1")
                    checks = {
                        "w0_baseline", "medicion_c01_baseline", "medicion_c03_baseline",
                        "configured_caps", "kernel_caps", "rootful_readability",
                        "network_lo_only", "retirement", "w0", "ledger_release", "evidence",
                    }
                    cleanup = "released_never_allocated"
                    if case == "owned-probe":
                        self.assertEqual(request["memory_max_bytes"], memory)
                        self.assertEqual(request["memory_swap_max_bytes"], 0)
                        self.assertEqual(request["pids_max"], pids)
                        self.assertEqual(request["network_policy"], "none")
                        cleanup = "retired" if retired else "held_unknown"
                    return dict(request, status="pass", cleanup_state=cleanup,
                                uncapped_observed=False, residual_count=0,
                                checks=dict.fromkeys(checks, True))

                args = argparse.Namespace(offline=False, driver="/driver", pids=pids,
                                          memory_bytes=memory, serial_batch=None)
                with patch.dict(harness, platform_preflight=lambda _args, _env: {},
                                command_json=driver, append_receipt=lambda _log, _row: None):
                    outcome = "reached L1" if retired else "L0/owned-probe"
                    with self.assertRaisesRegex(harness["Stop"], outcome):
                        qualify(args, {}, io.StringIO(), "a" * 32)
                self.assertEqual(calls, [("L0", "baseline"), ("L0", "owned-probe")] +
                                 ([("L1", "serial-1")] if retired else []))


if __name__ == "__main__":
    unittest.main()
