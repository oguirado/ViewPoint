# SPDX-License-Identifier: AGPL-3.0-only
"""G-ALL exit oracles and planted mutants for the overnight scope."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from ..kernel import KernelError
from . import __main__ as gate
from . import checks


def complete_rows():
    evidence = {name + ".json": b'{"checks":["witness"]}\n' for name in gate.SCOPED}
    rows = [gate.result(name, 0, evidence={"path": name + ".json", **gate.raw_ref(evidence[name + ".json"])})
            for name in gate.SCOPED]
    rows.extend(gate.result(name, 3, reason=reason) for name, reason in gate.DEFERRED.items())
    return rows, evidence


class MutantTests(unittest.TestCase):
    def test_skipped_leg(self):
        rows, evidence = complete_rows()
        skipped = rows.pop(0)
        del evidence[skipped["receipt"]["path"]]
        with self.assertRaisesRegex(KernelError, "missing_or_unexpected_leg"):
            gate.verify_report(gate.assemble({}, {}, rows), evidence)

    def test_ok_without_receipt(self):
        rows, evidence = complete_rows()
        rows[0]["receipt"] = None
        del evidence["kernel-parity.json"]
        with self.assertRaisesRegex(KernelError, "ok_without_receipt"):
            gate.verify_report(gate.assemble({}, {}, rows), evidence)
        with patch.object(gate, "run_owned", return_value=(0, b"")):
            observed = gate.run_leg("kernel-parity", evidence)
        self.assertEqual((observed["rc"], observed["status"]), (2, "ERROR"))
        self.assertIn("ok_without_receipt", observed["reason"])

    def test_bad_pin(self):
        selector = Path("contracts/ext/PINS.json")
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            root = Path(directory)
            changed = root / selector
            changed.parent.mkdir(parents=True)
            changed.write_bytes((gate.COMPONENT / selector).read_bytes() + b" ")
            with self.assertRaises(KernelError) as refusal:
                checks.check_pins(root)
        self.assertEqual((refusal.exception.rc, refusal.exception.code), (5, "pin_mismatch"))

    def test_missing_stage_contract(self):
        plan, contracts = checks.fixture_plan()
        plan["stages"][0].pop("measure_contract_ref")
        with self.assertRaisesRegex(KernelError, "invalid_stage_contract: .*missing measure_contract_ref"):
            checks.check_stage_contracts(plan, contracts)

    def test_kernel_key_order(self):
        def reverse_key_order(value):
            if isinstance(value, dict):
                value = {key: value[key] for key in sorted(value, reverse=True)}
            return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

        profiles = checks.kernel_profiles()
        self.assertIn("K1-M-V01", checks.check_parity()["checks"])
        with patch.object(profiles, "canonical_s", reverse_key_order):
            with self.assertRaisesRegex(KernelError, "fixture_check_failed"):
                checks.check_parity()

    def test_ok_aggregate_with_incomplete_leg(self):
        rows, evidence = complete_rows()
        with patch.object(gate, "verdict", return_value={"rc": 0, "status": "OK"}):
            mutated = gate.assemble({}, {}, rows)
        with self.assertRaisesRegex(KernelError, "aggregate_rc_mismatch"):
            gate.verify_report(mutated, evidence)
        with patch.object(gate, "worst_rc", return_value=0):
            with self.assertRaisesRegex(KernelError, "aggregate_rc_mismatch"):
                gate.verify_report(mutated, evidence)


class GateTests(unittest.TestCase):
    def test_scoped_legs_pass_with_current_q1_sources(self):
        gate.scope_limits()
        artifacts = {}
        rows = [gate.run_leg(name, artifacts) for name in gate.SCOPED]
        self.assertEqual(gate.verdict(rows), {"rc": 0, "status": "OK"}, rows)
        self.assertEqual(set(artifacts), {name + ".json" for name in gate.SCOPED})
        rows.extend(gate.result(name, 3, reason=reason) for name, reason in gate.DEFERRED.items())
        self.assertEqual(gate.verdict(rows), {"rc": 3, "status": "INCOMPLETE"})

    def test_leg_deadline_refuses_unfinished_child(self):
        argv = (sys.executable, "-B", "-c", "import time; time.sleep(30)")
        with self.assertRaises(KernelError) as refusal:
            gate.run_owned(argv, timeout=0.1)
        self.assertEqual((refusal.exception.code, refusal.exception.rc), ("leg_deadline", 6))

    def test_pinned_scoped_run_and_hash_bound_receipt(self):
        revision = gate.git("rev-parse", "HEAD").decode().strip()
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            destination = Path(directory) / "published"
            rc = gate.run(revision, destination)
            report = json.loads((destination / gate.REPORT).read_bytes())
            self.assertEqual(rc, 0, report["legs"])
            receipt = gate.verify(destination)
            self.assertEqual((receipt["rc"], receipt["status"]), (0, "OK"))
            self.assertEqual(receipt["full"], {"rc": 3, "status": "INCOMPLETE"})
            self.assertEqual(report["scope"], gate.SCOPE)
            self.assertEqual(report["checkout"]["commit"], revision)
            for resource, limit in gate.MEMORY.items():
                self.assertEqual(report["memory_scope"][resource], limit)
            rows = {row["leg"]: row for row in report["legs"]}
            self.assertEqual(rows.keys(), set(gate.REQUIRED))
            for name in gate.SCOPED:
                with self.subTest(leg=name):
                    self.assertEqual((rows[name]["rc"], rows[name]["status"]), (0, "OK"))
                    self.assertTrue((destination / rows[name]["receipt"]["path"]).is_file())
            for name, reason in gate.DEFERRED.items():
                with self.subTest(leg=name):
                    self.assertEqual(rows[name], gate.result(name, 3, reason=reason))
            bank = json.loads((destination / "oracle-bank-q1.json").read_bytes())
            self.assertEqual(bank["cases"].keys(), gate.CASES)
            self.assertTrue(all(pair.keys() == {"nominal", "negative"} for pair in bank["cases"].values()))
            adverse = json.loads((destination / "adverse-fixtures.json").read_bytes())
            self.assertEqual(adverse["mutants_killed"], list(checks.MUTANT_TESTS))

            pins = destination / "pins.json"
            pins.write_bytes(pins.read_bytes() + b" ")
            with self.assertRaisesRegex(KernelError, "leg_receipt_mismatch"):
                gate.verify(destination)

    def test_stub_scan_refuses_planted_asset_factory_stub(self):
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            root = Path(directory)
            (root / "_afstub_k3.py").touch()
            with self.assertRaisesRegex(KernelError, "stub_found: _afstub_k3.py"):
                checks.scan_stubs(root)


class ScopedReceiptIdentityTests(unittest.TestCase):
    historical = gate.GATES / "g-all-receipt"
    # Consumer pin recorded by the accepted K3 unit before this readback.
    expected_sha256 = "b93178abdcddea599fb60197c976fa68050cd5099ddcf340340ce934e2567694"

    def copy_historical(self):
        temporary = tempfile.TemporaryDirectory(dir=gate.GATES)
        self.addCleanup(temporary.cleanup)
        return shutil.copytree(self.historical, Path(temporary.name) / "bundle")

    def assert_refused(self, directory, code, rc):
        with self.assertRaises(KernelError) as refusal:
            gate.qualify_fixture(directory, expected_receipt_sha256=self.expected_sha256)
        self.assertEqual((refusal.exception.code, refusal.exception.rc), (code, rc))

    def cli(self, *options):
        return subprocess.run(
            (sys.executable, "-B", "-m", "factory.re_factory.gates", "qualify-fixture",
             str(self.historical), *options),
            cwd=gate.REPO, env=gate.child_env(), capture_output=True,
            check=False, timeout=gate.DEADLINE_S,
        )

    def test_historical_receipt_is_read_once_and_preserves_scope(self):
        opened = []
        open_path = Path.open

        def record_open(path, *args, **kwargs):
            opened.append(path.name)
            return open_path(path, *args, **kwargs)

        with patch.object(Path, "open", record_open):
            receipt = gate.qualify_fixture(self.historical, expected_receipt_sha256=self.expected_sha256)
        self.assertEqual(opened[0], "receipt.json")
        self.assertCountEqual(opened, ["receipt.json", gate.REPORT, *(name + ".json" for name in gate.SCOPED)])
        self.assertEqual(receipt["schema"], "re.g-all/v1")
        self.assertEqual((receipt["rc"], receipt["status"]), (0, "OK"))
        self.assertEqual(receipt["full"], {"rc": 3, "status": "INCOMPLETE"})

    def test_cli_qualifies_the_pinned_fixture(self):
        result = self.cli("--expected-receipt-sha256", self.expected_sha256)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, (self.historical / "receipt.json").read_bytes())

    def test_different_valid_bundle_is_refused_under_original_pin(self):
        report = json.loads((self.historical / gate.REPORT).read_bytes())
        report["memory_scope"]["cgroup"] = "/fixture/alternate.scope"
        legs = [name + ".json" for name in gate.SCOPED]
        artifacts = {name: (self.historical / name).read_bytes() for name in legs}
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            destination = Path(directory) / "published"
            receipt = gate.receipt_for(report)
            gate.publish(destination, {**artifacts, gate.REPORT: gate.canonical_s(report)}, receipt)
            self.assertEqual(gate.verify(destination), receipt)
            self.assertEqual(receipt["status"], "OK")
            self.assert_refused(destination, "receipt_pin_mismatch", 5)

    def test_resealed_substituted_leg_is_refused(self):
        destination = self.copy_historical()
        leg = destination / "pins.json"
        pins = json.loads(leg.read_bytes())
        pins["base_members"] += 1
        leg_bytes = gate.canonical_s(pins)
        leg.write_bytes(leg_bytes)
        report_path = destination / gate.REPORT
        report = json.loads(report_path.read_bytes())
        row = next(row for row in report["legs"] if row["leg"] == "pins")
        row["receipt"] = {"path": leg.name, **gate.raw_ref(leg_bytes)}
        report_path.write_bytes(gate.canonical_s(report))
        (destination / "receipt.json").write_bytes(gate.canonical_s(gate.receipt_for(report)))

        self.assertEqual(gate.verify(destination)["status"], "OK")
        self.assert_refused(destination, "receipt_pin_mismatch", 5)

    def test_missing_or_malformed_pin_is_refused_before_readback(self):
        for pin, code in ((None, "missing_expected_receipt_sha256"),
                          ("", "missing_expected_receipt_sha256"),
                          ("x" * 64, "invalid_expected_receipt_sha256")):
            with self.subTest(pin=pin), patch.object(Path, "open", side_effect=AssertionError("bundle opened")):
                with self.assertRaises(KernelError) as refusal:
                    gate.qualify_fixture(self.historical, expected_receipt_sha256=pin)
                self.assertEqual((refusal.exception.code, refusal.exception.rc), (code, 2))

    def test_cli_requires_the_pin(self):
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"required: --expected-receipt-sha256", result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_damaged_leg_is_refused_under_genuine_pin(self):
        destination = self.copy_historical()
        leg = destination / "pins.json"
        leg.write_bytes(leg.read_bytes() + b" ")
        self.assert_refused(destination, "leg_receipt_mismatch", 5)

    def test_hash_compares_exact_bytes_before_opening_report(self):
        destination = self.copy_historical()
        receipt = destination / "receipt.json"
        receipt.write_bytes(receipt.read_bytes() + b" ")
        self.assertEqual(gate.verify(destination)["status"], "OK")
        report = destination / gate.REPORT
        report.unlink()
        report.mkdir()
        self.assert_refused(destination, "receipt_pin_mismatch", 5)

    def test_duplicate_receipt_key_is_refused_even_under_matching_pin(self):
        destination = self.copy_historical()
        receipt = destination / "receipt.json"
        raw = b'{"rc":0,' + receipt.read_bytes()[1:]
        receipt.write_bytes(raw)
        with self.assertRaisesRegex(KernelError, "duplicate_json_key"):
            gate.qualify_fixture(destination, expected_receipt_sha256=sha256(raw).hexdigest())

    def test_missing_leg_is_refused_under_genuine_pin(self):
        destination = self.copy_historical()
        (destination / "pins.json").unlink()
        self.assert_refused(destination, "ok_without_receipt", 2)

    def test_receiptless_ok_is_refused(self):
        destination = self.copy_historical()
        (destination / "receipt.json").unlink()
        self.assert_refused(destination, "invalid_receipt_file", 2)

    def test_cli_refuses_live_mode(self):
        result = self.cli("--expected-receipt-sha256", self.expected_sha256, "--mode", "live")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"unrecognized arguments: --mode live", result.stderr)
        self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
