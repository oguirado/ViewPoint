"""Offline regression controls for the v0.4 disposable CLI and additive lease."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests import test_admission_telemetry as fixtures
from tools import docker_managed_contract as docker

CAPS = {"memory_max_bytes": 64 << 20, "memory_swap_max_bytes": 0, "pids_max": 64}


class ReplayParity(unittest.TestCase):
    def exercise(self, fault="", caps=CAPS, network=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for relative in ("bin", "state", "ram", "fake", "profile", "profile/exchange"):
                (root / relative).mkdir(mode=0o700)
            adapter = docker.ManagedDockerAdapter(
                capability=docker.default_capability(), cli_path=docker.install_disposable_cli(root / "bin"),
                state_root=root / "state", ram_root=root / "ram", fake_state_dir=root / "fake",
                fault=fault, capsule_v04=True,
            )
            request = dict(attempt_id="a" * 32, capsule_id="capsule-alpha", surface_id="surface-alpha",
                           profile_id="alpha", owner_id="actor-alpha", generation=1,
                           image_id="sha256:" + "2" * 64, exchange_dir=root / "profile/exchange",
                           require_recording=False, resource_caps=caps, network_policy=network)
            refusal = None
            try:
                binding = adapter.create(**request)
            except docker.ManagedDockerRefused as exc:
                refusal = exc.code
            else:
                adapter.teardown(binding["capsule_id"])
            calls_path = root / "fake/calls.jsonl"
            calls = [json.loads(line) for line in calls_path.read_text().splitlines()] if calls_path.exists() else []
            db_path = root / "fake/containers.json"
            db = json.loads(db_path.read_text()) if db_path.exists() else {}
            return refusal, calls, db

    def test_explicit_caps_happy_and_v04_remove_volumes_flag(self):
        refusal, calls, db = self.exercise()
        self.assertIsNone(refusal)
        self.assertFalse(db)
        create, = [args for args in calls if args[0] == "create"]
        for flag, expected in (("--memory", str(64 << 20)), ("--memory-swap", str(64 << 20)),
                               ("--pids-limit", "64"), ("--restart", "no"), ("--pull", "never"), ("--network", "bridge")):
            self.assertEqual(create[create.index(flag) + 1], expected)
        self.assertTrue(any(args[:3] == ["rm", "-f", "-v"] for args in calls))

    def test_missing_caps_are_refused_without_cli(self):
        refusal, calls, db = self.exercise(caps=None)
        self.assertEqual((refusal, calls, db), ("INCOMPATIBLE_CAPABILITY", [], {}))

    def test_uncapped_refused_before_start(self):
        refusal, calls, db = self.exercise("uncapped")
        self.assertEqual(refusal, "MISMATCHED_CONTAINER")
        self.assertNotIn("start", [row[0] for row in calls])
        self.assertFalse(db)

    def test_swap_nonzero(self):
        self.assert_kernel_fault("swap_nonzero")

    def test_cap_max_literal(self):
        self.assert_kernel_fault("cap_max_literal")

    def test_network_leak(self):
        self.assert_kernel_fault("network_leak", network="none")
        refusal, _, db = self.exercise("network_leak", network="bridge")
        self.assertIsNone(refusal)
        self.assertFalse(db)

    def test_pid_reuse(self):
        self.assert_kernel_fault("pid_reuse")

    def test_boot_change(self):
        self.assert_kernel_fault("boot_change")

    def assert_kernel_fault(self, fault, network=None):
        refusal, calls, db = self.exercise(fault, network=network)
        self.assertEqual(refusal, "MISMATCHED_CONTAINER")
        self.assertIn("start", [row[0] for row in calls])
        self.assertNotIn("exec", [row[0] for row in calls])
        self.assertFalse(db)

    def test_anonymous_image_volume_refused_before_create(self):
        refusal, calls, db = self.exercise("anon_volume")
        self.assertEqual(refusal, "INCOMPATIBLE_CAPABILITY")
        self.assertNotIn("create", [row[0] for row in calls])
        self.assertFalse(db)

    def test_unlabeled_same_name_is_preserved(self):
        refusal, calls, db = self.exercise("unlabeled_same_name")
        self.assertEqual(refusal, "FOREIGN_CONTAINER")
        self.assertNotIn("rm", [row[0] for row in calls])
        container, = db.values()
        self.assertEqual(container["Labels"], {})
        self.assertFalse(container["Running"])


class LedgerParity(unittest.TestCase):
    def test_pids_lease_survives_reopen_and_verified_retirement(self):
        adm = fixtures.adm
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            ledger_dir = adm.ensure_private_dir(base / "ledger", create=True)
            workspace = adm.ensure_private_dir(base / "work", create=True)
            ledger = adm.PrivateAdmissionLedger(ledger_dir)
            request = adm.ReservationRequest(
                attempt_id="attempt-pids", profile_id="mv-pids", generation=1,
                write_roots=(str(workspace),), reserve_pids=64, owner_pid=os.getpid(), owner_token="1" * 32,
            )
            receipt = ledger.admit(
                request, fixtures.make_snapshot(mono_ns=10_000_000_000), now_mono_ns=10_100_000_000,
                create_dispatch=fixtures.observe_create(10_100_000_000),
                post_telemetry=fixtures.make_post_snapshot(mono_ns=10_150_000_000),
                post_now_mono_ns=10_200_000_000,
            )
            self.assertEqual(receipt["decision"], "admitted", receipt)
            self.assertEqual(receipt["schema"], "admission_decision_receipt/v0.2")
            name = receipt["reservation_name"]
            lease_path = ledger.leases_dir / (name + ".json")
            lease = adm.read_private_json(lease_path)
            self.assertEqual((lease["schema"], lease["reserve_pids"]), ("admission_lease_record/v0.3", 64))
            reopened = adm.PrivateAdmissionLedger(ledger_dir)
            retired = reopened.retire(name, retirement_proven=True, cleanup_proof=fixtures.verified_destroy_hook(lease))
            self.assertEqual(retired["decision"], "retired", retired)
            self.assertEqual(adm.read_private_json(lease_path)["reserve_pids"], 64)

    def test_invalid_pids_are_refused_before_reservation(self):
        adm = fixtures.adm
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            ledger = adm.PrivateAdmissionLedger(adm.ensure_private_dir(base / "ledger", create=True))
            workspace = adm.ensure_private_dir(base / "work", create=True)
            for value in (False, 0, -1, "max", 1 << 63):
                request = adm.ReservationRequest(
                    attempt_id="attempt-pids", profile_id="mv-pids", generation=1,
                    write_roots=(str(workspace),), reserve_pids=value,
                )
                result = ledger.admit(request, now_mono_ns=1)
                self.assertEqual(result["reason_code"], "INVALID_REQUEST")
            self.assertEqual(list(ledger.leases_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
