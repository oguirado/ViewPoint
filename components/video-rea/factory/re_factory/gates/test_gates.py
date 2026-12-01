# SPDX-License-Identifier: AGPL-3.0-only
"""G-ALL exit oracles and planted mutants for the overnight scope."""

import io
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
        with patch.object(sys, "path", [str(gate.MED_ROOT), *sys.path]):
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
        with patch.dict("os.environ", REA_K1_AF_ROOT=str(gate.AF_ROOT)):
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

    def test_fixture_parity_requires_the_accepted_binding_source(self):
        relative = "slot_host/runtime/binding.py"
        binding = gate.COMPONENT / relative
        q1 = "d971dd9f01e9cd87d2c265cd1df74212225caccc"
        superseded = gate.git("show", f"{q1}:components/video-rea/{relative}")
        accepted = binding.read_bytes()
        open_path = Path.open

        with patch.dict("os.environ", REA_K1_AF_ROOT=str(gate.AF_ROOT)):
            self.assertIn("K1-M-V01", checks.check_parity()["checks"])
            for label, substitute in (("superseded Q1", superseded), ("altered B2", accepted + b"\n"),
                                      ("missing B2", None)):
                def open_source(path, *args, **kwargs):
                    if path != binding:
                        return open_path(path, *args, **kwargs)
                    if substitute is None:
                        raise FileNotFoundError(path)
                    return io.BytesIO(substitute)

                with self.subTest(source=label), patch.object(Path, "open", open_source):
                    with self.assertRaises(KernelError) as refusal:
                        checks.check_parity()
                    self.assertEqual((refusal.exception.code, refusal.exception.rc), ("fixture_check_failed", 5))
                    self.assertIn(str(binding), str(refusal.exception))

    def test_pinned_scoped_run_and_hash_bound_receipt(self):
        revision = gate.git("rev-parse", "HEAD").decode().strip()
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            destination = Path(directory) / "published"
            rc = gate.run(revision, destination)
            report = json.loads((destination / gate.REPORT).read_bytes())
            self.assertEqual(rc, 0, report["legs"])
            receipt_pin = sha256((destination / "receipt.json").read_bytes()).hexdigest()
            receipt = gate.qualify_fixture(destination, expected_receipt_sha256=receipt_pin)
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
            for leg in ("kernel-parity.json", "adverse-fixtures.json", "projections.json", "oracle-bank-q1.json"):
                self.assertEqual((destination / leg).read_bytes(),
                                 (gate.GATES / "g-all-receipt" / leg).read_bytes(), leg)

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


class Q1BankCaseBindingTests(unittest.TestCase):
    """G-ALL-Q1-NEGATIVE-CASE-BINDING."""

    historical = gate.GATES / "g-all-receipt"
    custody = "custody-and-wrong-binding"
    event_time = "event-and-presentation-time"
    custody_refusal = "ORACLE_PRODUCER_BINDING_MISMATCH"
    event_time_refusal = "ORACLE_EVENT_TIME_MISMATCH"

    def setUp(self):
        self.bank = json.loads((self.historical / "oracle-bank-q1.json").read_bytes())
        self.projection_bytes = (self.historical / "projections.json").read_bytes()
        self.projection = json.loads(self.projection_bytes)

    def exchange_negative_rows(self):
        custody = self.bank["cases"][self.custody]
        event_time = self.bank["cases"][self.event_time]
        custody["negative"], event_time["negative"] = event_time["negative"], custody["negative"]

    def test_complete_negative_rows_are_bound_to_their_cases(self):
        gate.verify_bank(self.bank, self.projection)
        custody = self.bank["cases"][self.custody]
        original_custody = custody["negative"]
        self.exchange_negative_rows()
        for case_id, wrong_code in ((self.custody, self.event_time_refusal),
                                    (self.event_time, self.custody_refusal)):
            with self.subTest(case=case_id):
                reason = f"q1_verdict_mismatch: {case_id}/negative.*{wrong_code}"
                with self.assertRaisesRegex(KernelError, reason) as refusal:
                    gate.verify_bank(self.bank, self.projection)
                self.assertEqual(refusal.exception.rc, 5)
            # Restore custody so the next check can reach the transplanted event row.
            custody["negative"] = original_custody

    def test_resealed_row_cannot_claim_a_foreign_case_or_fixture_digest(self):
        cases = self.bank["cases"]
        for polarity in ("nominal", "negative"):
            for field in ("case_sha256", "fixture_sha256"):
                pair = cases[self.custody]
                row = {**pair[polarity], field: cases[self.event_time][polarity][field]}
                del row["record_sha256"]
                row["record_sha256"] = gate.digest(row)
                with self.subTest(polarity=polarity, field=field), patch.dict(pair, {polarity: row}):
                    reason = f"q1_case_binding_mismatch: {self.custody}/{polarity}"
                    with self.assertRaisesRegex(KernelError, reason) as refusal:
                        gate.verify_bank(self.bank, self.projection)
                    self.assertEqual(refusal.exception.rc, 5)

    def test_fixture_bank_cannot_claim_live_admission(self):
        for field, value in (("live_status", "OK"), ("installation_ref", "fixture-install"),
                             ("executable_path", "/fixture/provider")):
            with self.subTest(field=field), patch.dict(self.bank, {field: value}):
                with self.assertRaisesRegex(KernelError, "q1_live_path_not_parked") as refusal:
                    gate.verify_bank(self.bank, self.projection)
                self.assertEqual(refusal.exception.rc, 5)

    def test_fresh_bank_leg_withholds_exchanged_rows(self):
        self.exchange_negative_rows()
        artifacts = {"projections.json": self.projection_bytes}
        with patch.object(gate, "run_owned", return_value=(0, json.dumps(self.bank).encode())):
            row = gate.run_leg("oracle-bank-q1", artifacts)
        self.assertEqual((row["status"], row["rc"], row["receipt"]), ("FAIL", 5, None))
        self.assertIn(f"q1_verdict_mismatch: {self.custody}/negative", row["reason"])
        self.assertNotIn("oracle-bank-q1.json", artifacts)

    def test_readback_refuses_resealed_bank_under_matching_receipt_pin(self):
        self.exchange_negative_rows()
        artifacts = {name + ".json": (self.historical / (name + ".json")).read_bytes()
                     for name in gate.SCOPED}
        bank_name = "oracle-bank-q1.json"
        artifacts[bank_name] = json.dumps(self.bank).encode()
        report = json.loads((self.historical / gate.REPORT).read_bytes())
        bank_leg = next(row for row in report["legs"] if row["leg"] == "oracle-bank-q1")
        bank_leg["receipt"] = {"path": bank_name, **gate.raw_ref(artifacts[bank_name])}
        artifacts[gate.REPORT] = gate.canonical_s(report)
        with tempfile.TemporaryDirectory(dir=gate.GATES) as directory:
            destination = Path(directory) / "published"
            gate.publish(destination, artifacts, gate.receipt_for(report))
            pin = sha256((destination / "receipt.json").read_bytes()).hexdigest()
            reason = f"q1_verdict_mismatch: {self.custody}/negative"
            with self.assertRaisesRegex(KernelError, reason) as refusal:
                gate.qualify_fixture(destination, expected_receipt_sha256=pin)
            self.assertEqual(refusal.exception.rc, 5)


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

    def reseal_legs(self, directory, replacements):
        report_path = directory / gate.REPORT
        report = json.loads(report_path.read_bytes())
        for row in report["legs"]:
            filename = row["leg"] + ".json"
            if filename in replacements:
                raw = replacements[filename]
                (directory / filename).write_bytes(raw)
                row["receipt"] = {"path": filename, **gate.raw_ref(raw)}
        report_path.write_bytes(gate.canonical_s(report))
        receipt = gate.canonical_s(gate.receipt_for(report))
        (directory / "receipt.json").write_bytes(receipt)
        return sha256(receipt).hexdigest()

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
            opened.append(path)
            return open_path(path, *args, **kwargs)

        with patch.object(Path, "open", record_open):
            receipt = gate.qualify_fixture(self.historical, expected_receipt_sha256=self.expected_sha256)
        self.assertEqual(opened[0], self.historical / "receipt.json")
        bundle_files = [path.name for path in opened if path.parent == self.historical]
        self.assertCountEqual(bundle_files, ["receipt.json", gate.REPORT, *(name + ".json" for name in gate.SCOPED)])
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
        self.reseal_legs(destination, {leg.name: json.dumps(pins, indent=2).encode()})

        self.assertEqual(gate.verify(destination)["status"], "OK")
        self.assert_refused(destination, "receipt_pin_mismatch", 5)

    def test_resealed_leg_requires_nonempty_unique_evidence(self):
        destination = self.copy_historical()
        for raw, code in ((b"", "ok_without_receipt"), (b'{"checks":[]}', "empty_leg_coverage"),
                          (b'{"checks":"skipped"}', "empty_leg_coverage"),
                          (b'{"checks":["x"],"checks":["y"]}', "duplicate_json_key")):
            with self.subTest(raw=raw):
                pin = self.reseal_legs(destination, {"pins.json": raw})
                with self.assertRaises(KernelError) as refusal:
                    gate.qualify_fixture(destination, expected_receipt_sha256=pin)
                self.assertEqual((refusal.exception.code, refusal.exception.rc), (code, 2))

    def assert_resealed_legs_refused(self, destination, replacements, code, rc):
        pin = self.reseal_legs(destination, replacements)
        with self.assertRaises(KernelError) as refusal:
            gate.qualify_fixture(destination, expected_receipt_sha256=pin)
        self.assertEqual((refusal.exception.code, refusal.exception.rc), (code, rc))

    def test_resealed_legs_require_the_producers_check_names(self):
        destination = self.copy_historical()
        for leg in ("kernel-parity", "pins", "adverse-fixtures", "stub-scan"):
            with self.subTest(leg=leg):
                self.assert_resealed_legs_refused(destination, {f"{leg}.json": b'{"checks":["skipped"]}'},
                                                  "empty_leg_coverage", 2)

    def test_resealed_legs_require_the_producers_evidence_fields(self):
        destination = self.copy_historical()
        for leg, field in (("kernel-parity", "medicion_seal"), ("kernel-parity", "value_id"),
                           ("pins", "base_members"), ("pins", "extension_members"), ("pins", "extension"),
                           ("pins", "extension_pin"), ("adverse-fixtures", "plan_id"),
                           ("adverse-fixtures", "stage_ids"), ("adverse-fixtures", "mutants_killed"),
                           ("stub-scan", "pattern"), ("stub-scan", "scope"), ("stub-scan", "matches")):
            with self.subTest(leg=leg, field=field):
                filename = f"{leg}.json"
                payload = json.loads((self.historical / filename).read_bytes())
                del payload[field]
                self.assert_resealed_legs_refused(destination, {filename: gate.canonical_s(payload)},
                                                  "invalid_leg_evidence", 2)

    def test_resealed_legs_refuse_contradictory_evidence(self):
        destination = self.copy_historical()
        for leg, field, value in (("kernel-parity", "value_id", "f" * 64),
                                  ("kernel-parity", "medicion_seal", {"profile": "M", "digest_method": "sha256_file",
                                                                     "sha256": "f" * 64}),
                                  ("pins", "base_members", 1),
                                  ("pins", "base_members", 23.0),
                                  ("adverse-fixtures", "plan_id", {"profile": "S", "digest_method": "sha256_strict",
                                                                  "sha256": "f" * 64}),
                                  ("adverse-fixtures", "stage_ids", ["seed.load"]),
                                  ("adverse-fixtures", "mutants_killed", ["test_skipped_leg"]),
                                  ("stub-scan", "matches", ["_afstub_omitted.py"])):
            with self.subTest(leg=leg, field=field):
                filename = f"{leg}.json"
                payload = json.loads((self.historical / filename).read_bytes())
                payload[field] = value
                self.assert_resealed_legs_refused(destination, {filename: json.dumps(payload).encode()},
                                                  "invalid_leg_evidence", 2)

    def test_resealed_pins_refuse_a_foreign_extension_digest(self):
        destination = self.copy_historical()
        pins = json.loads((self.historical / "pins.json").read_bytes())
        pins["extension_pin"]["sha256"] = pins["extension"] = "f" * 64
        self.assert_resealed_legs_refused(destination, {"pins.json": gate.canonical_s(pins)}, "pin_mismatch", 5)

    def test_run_leg_refuses_checks_without_pin_evidence(self):
        artifacts = {}
        with patch.object(gate, "run_owned", return_value=(0, b'{"checks":["skipped"]}')):
            row = gate.run_leg("pins", artifacts)
        self.assertEqual((row["status"], row["rc"], row["receipt"]), ("ERROR", 2, None))
        self.assertEqual(artifacts, {})

    def assert_fresh_q1_refused(self, name, raw, code, artifacts=None):
        artifacts = {} if artifacts is None else artifacts
        with patch.object(gate, "run_owned", return_value=(0, raw)):
            row = gate.run_leg(name, artifacts)
        self.assertEqual((row["status"], row["rc"], row["receipt"]), ("FAIL", 5, None))
        self.assertTrue(row["reason"].startswith(f"{code}:"), row["reason"])
        self.assertNotIn(f"{name}.json", artifacts)

    def assert_resealed_projection_refused(self, projection, *, check_fresh=False):
        projection_name = "projections.json"
        bank_name = "oracle-bank-q1.json"
        bank = json.loads((self.historical / bank_name).read_bytes())
        bank["projection_sha256"] = gate.digest(projection)
        raw = gate.canonical_s(projection)
        code = "q1_live_path_not_parked"
        if check_fresh:
            with self.subTest(readback="fresh"):
                self.assert_fresh_q1_refused("projections", raw, code)
        with self.subTest(readback="retained"):
            self.assert_resealed_legs_refused(self.copy_historical(), {projection_name: raw,
                                                                    bank_name: gate.canonical_s(bank)}, code, 5)

    def assert_resealed_q1_bank_refused(self, bank, code, *rows):
        for row in rows:
            row["receipt_sha256"] = gate.receipt_digest(row["receipt"])
            del row["record_sha256"]
            row["record_sha256"] = gate.digest(row)
        raw = gate.canonical_s(bank)
        with self.subTest(readback="fresh"):
            projection = (self.historical / "projections.json").read_bytes()
            self.assert_fresh_q1_refused("oracle-bank-q1", raw, code, {"projections.json": projection})
        with self.subTest(readback="retained"):
            self.assert_resealed_legs_refused(self.copy_historical(), {"oracle-bank-q1.json": raw}, code, 5)

    def q1_negative_case(self):
        bank = json.loads((self.historical / "oracle-bank-q1.json").read_bytes())
        return bank, bank["cases"]["custody-and-wrong-binding"]["negative"]

    def test_resealed_projection_requires_record_across_all_route_tables(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        route = "ext.rea.record"
        projection["router_rows"] = [row for row in projection["router_rows"] if row["id"] != route]
        for table in ("route_availability", "route_installation", "cli_shapes", "json_contracts"):
            del projection[table][route]
        self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_projection_cannot_publish_parked_mcp_tools(self):
        for name in ("rea_ext_rea__record", "rea_conform_rea", "rea_conform_rea__custody_negative"):
            with self.subTest(tool=name):
                projection = json.loads((self.historical / "projections.json").read_bytes())
                tools = projection["mcp_tools"]
                tools[name] = {**tools["rea_slot_describe__rea"], "name": name}
                self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_projection_requires_rea_discovery_tool(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        del projection["mcp_tools"]["rea_slot_describe__rea"]
        self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_projection_refuses_parked_operation_as_mcp_discovery(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        projection["mcp_tools"]["rea_slot_describe__rea"]["title"] = "ext.rea.record"
        self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_projection_requires_present_null_operation_params(self):
        for removed in (False, True):
            with self.subTest(removed=removed):
                projection = json.loads((self.historical / "projections.json").read_bytes())
                params = projection["resolved_params"]
                if removed:
                    del params["record"]
                else:
                    params["record"] = "#/properties/params"
                self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_q1_bank_rejects_swapped_case_receipts(self):
        bank, custody = self.q1_negative_case()
        event_time = bank["cases"]["event-and-presentation-time"]["negative"]
        custody["receipt"], event_time["receipt"] = event_time["receipt"], custody["receipt"]
        self.assert_resealed_q1_bank_refused(bank, "q1_receipt_mismatch", custody, event_time)

    def test_resealed_q1_bank_requires_the_complete_case_receipt(self):
        for section, key in (("attempt", "attempt_id"), ("episode", "episode_id"),
                             ("slot", "manifest_sha256"), ("observation", "perception_ceiling")):
            with self.subTest(section=section, key=key):
                bank, row = self.q1_negative_case()
                row["receipt"][section][key] = "f" * 64 if key == "manifest_sha256" else "foreign"
                self.assert_resealed_q1_bank_refused(bank, "q1_receipt_mismatch", row)

    def test_resealed_q1_bank_rejects_an_unrelated_true_assertion(self):
        bank, row = self.q1_negative_case()
        del row["assertions"]["/cleanup_observed"]
        self.assertIs(row["observation"]["artifact_digest_verified"], True)
        row["assertions"]["/artifact_digest_verified"] = True
        self.assert_resealed_q1_bank_refused(bank, "q1_assertion_mismatch", row)

    def test_resealed_q1_bank_requires_observed_values_to_match_assertions(self):
        for value in (True, 0, None):
            with self.subTest(value=value):
                bank, row = self.q1_negative_case()
                if value is None:
                    del row["observation"]["evidence_accepted"]
                else:
                    row["observation"]["evidence_accepted"] = value
                self.assert_resealed_q1_bank_refused(bank, "q1_assertion_mismatch", row)

    def test_resealed_q1_bank_rejects_live_permission_in_a_case_receipt(self):
        bank, row = self.q1_negative_case()
        row["receipt"]["shared_receipt_adapter"]["live_use_permitted"] = True
        self.assert_resealed_q1_bank_refused(bank, "q1_live_path_not_parked", row)

    def test_resealed_q1_bank_requires_the_kit_catalog_pin(self):
        for location in ("bank", "case", "both"):
            with self.subTest(location=location):
                bank, row = self.q1_negative_case()
                if location != "case":
                    bank["fixture_catalog_sha256"] = "f" * 64
                if location != "bank":
                    row["fixture_catalog_sha256"] = "f" * 64
                self.assert_resealed_q1_bank_refused(bank, "q1_case_binding_mismatch", row)

    def test_resealed_projection_cannot_admit_an_external_operation(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        projection["route_availability"]["ext.rea.record"] = "admitted"
        self.assert_resealed_projection_refused(projection)

    def test_resealed_projection_cannot_admit_a_router_row(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        row = next(row for row in projection["router_rows"] if row["id"] == "ext.rea.record")
        row["availability"] = "admitted"
        self.assert_resealed_projection_refused(projection)

    def test_resealed_projection_refuses_parked_operation_in_discovery_row(self):
        projection = json.loads((self.historical / "projections.json").read_bytes())
        row = next(row for row in projection["router_rows"] if row["id"] == "ext.rea")
        row["operation"] = "record"
        self.assert_resealed_projection_refused(projection, check_fresh=True)

    def test_resealed_projection_requires_availability_and_router_rows(self):
        route = "ext.rea.record"
        for omitted in ("route_availability", "router_rows", "both"):
            with self.subTest(omitted=omitted):
                projection = json.loads((self.historical / "projections.json").read_bytes())
                if omitted != "router_rows":
                    del projection["route_availability"][route]
                if omitted != "route_availability":
                    projection["router_rows"] = [row for row in projection["router_rows"] if row["id"] != route]
                self.assert_resealed_projection_refused(projection)

    def test_resealed_projection_refuses_installation_references(self):
        route = "ext.rea.record"
        for field in ("installation_refs", "route_installation", "conformance_receipt_ref"):
            with self.subTest(field=field):
                projection = json.loads((self.historical / "projections.json").read_bytes())
                if field == "installation_refs":
                    projection[field] = ["fixture-install"]
                elif field == "route_installation":
                    projection[field][route] = "fixture-install"
                else:
                    row = next(row for row in projection["router_rows"] if row["id"] == route)
                    row[field] = "fixture-receipt"
                self.assert_resealed_projection_refused(projection)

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
