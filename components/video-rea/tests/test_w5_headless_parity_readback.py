"""Exercise the selected parity test and reopen its evidence after fixture cleanup."""

from copy import deepcopy
import hashlib
import unittest
from unittest.mock import patch

from test_w5_local_gate_readback import DurableReadbackFixture, PARITY_SOURCE
import w5_local_gate as gate


class HeadlessParityReadbackTests(DurableReadbackFixture, unittest.TestCase):
    def parity_check(self, report, leg):
        return self.check_record(report, leg, "entry_parity")

    def reseal(self, check):
        check["evidence_sha256"] = hashlib.sha256(gate.record_bytes(check["evidence"])).hexdigest()

    def historical_receipt(self, report):
        for receipt in report["candidate"]["legs"].values():
            parity = receipt.get("checks", {}).get("entry_parity")
            if parity is not None:
                for field in ("evidence", "evidence_sha256", "test", "test_outcome"):
                    parity.pop(field)
        return report

    def historical_all_pass_receipt(self):
        report = self.historical_receipt(self.run_fixture())
        candidate = report["candidate"]
        w5a, w5b = (candidate["legs"][leg] for leg in gate.LEG_NAMES)
        binding = gate.qualification_binding(w5b["binding"], w5a, "a" * 64)
        w5b["checks"][gate.QUALIFICATION_CHECK] = {"status": "PASS", "scope": gate.SCOPE, "binding": binding}
        report["rc2"]["entry_parity"] = {
            "status": "PASS", "argv": list(gate.PARITY_ARGV), "returncode": 0, "tests": 1, "skipped": 0,
            "core_sha256": "b" * 64, "output_sha256": "c" * 64,
        }
        report["status"] = candidate["status"] = w5b["status"] = "PASS"
        return report

    def run_verbose_fixture(self, mode):
        source = PARITY_SOURCE + """\
        mixed = mode.endswith("_and_skip")
        if mode == "long_output" or mixed:
            import atexit
            atexit.register(print, "fixture diagnostic " * 1024)
        for selector in ("create", "run", "stop"):
            with self.subTest(selector=selector):
                if selector == "run":
                    if mode in ("subtest_fail", "subtest_fail_and_skip"):
                        self.fail("synthetic subtest assertion")
                    if mode in ("subtest_error", "subtest_error_and_skip"):
                        raise RuntimeError("synthetic subtest error")
                    if mode == "subtest_skip":
                        self.skipTest("synthetic subtest skip")
                if selector == "stop" and mixed:
                    self.skipTest("synthetic subtest skip after failure")
"""
        with patch("test_w5_local_gate_readback.PARITY_SOURCE", source):
            return self.run_fixture(w5a_parity=mode)

    def test_fresh_reader_verifies_real_parity_per_leg_after_cleanup(self):
        report = self.run_fixture()
        rc, output = self.reopen()
        self.assertEqual((rc, output["status"], output["hosted_ci"]), (3, "HOLD", "AUSENTE"))
        legs = output["readback"]["legs"]
        self.assertEqual([leg for leg, *_ in self.parity_calls], ["w5a", "w5b"])
        self.assertEqual((legs["w5a"]["status"], legs["w5b"]["status"]), ("PASS", "HOLD"))
        self.assertEqual(self.check_record(report, "w5b", gate.QUALIFICATION_CHECK)["status"], "HOLD")
        for leg, argv, core_digest, log_path, log in self.parity_calls:
            with self.subTest(leg=leg):
                self.assertFalse(log_path.exists())
                self.assertIn(f"test_entry_parity ({gate.PARITY_TEST}) ... ok".encode(), log)
                check = self.parity_check(report, leg)
                self.assertEqual(legs[leg]["checks"]["entry_parity"], check)
                self.assertEqual(check["status"], "PASS")
                evidence = check["evidence"]
                pins = self.index["legs"][leg]
                parent = self.index["base"] if leg == "w5a" else self.index["legs"]["w5a"]["head"]
                self.assertEqual(evidence, {
                    "schema": "rea.w5.entry_parity_evidence/v1",
                    "check": "entry_parity",
                    "binding": {
                        "scope": "offline_fixture", "leg": leg, "base": self.index["base"],
                        "head": pins["head"], "parents": [parent], "range": pins["range"],
                        "rea_tree": pins["rea_tree"], "archive_sha256": pins["archive_sha256"],
                        "owner_index_sha256": self.owner_digest,
                    },
                    "argv": list(argv), "test": gate.PARITY_TEST, "core_sha256": core_digest,
                    "tests": 1, "skipped": 0, "test_outcome": "ok", "returncode": 0,
                    "reason": None, "output_sha256": hashlib.sha256(log).hexdigest(),
                })
                self.assertEqual(argv, ("python3", "-B", "-m", "unittest", "-v", gate.PARITY_TEST))
                self.assertEqual(core_digest, pins["core_sha256"])
                self.assertEqual(check["evidence_sha256"], hashlib.sha256(gate.record_bytes(evidence)).hexdigest())
        live_rc, live = self.reopen(extra=("--mode", "live", "--owner-index", str(self.root / "absent")))
        self.assertEqual((live_rc, live["status"], live["reason"]), (3, "HOLD", "LIVE_EXECUTION_PARKED"))
        self.assertNotIn("readback", live)

    def test_real_zero_exit_skip_fails_and_w5b_stays_unstarted(self):
        report = self.run_fixture(w5a_parity="skip")
        check = self.parity_check(report, "w5a")
        self.assertEqual((self.exit, check["status"], check["reason"]), (5, "FAIL", "INCOMPLETE_ENTRY_PARITY"))
        self.assertEqual((check["tests"], check["skipped"], check["returncode"], check["test_outcome"]),
                         (1, 1, 0, "skipped"))
        self.assertEqual([leg for leg, *_ in self.parity_calls], ["w5a"])
        rc, output = self.reopen()
        self.assertEqual((rc, output["status"]), (5, "FAIL"))
        legs = output["readback"]["legs"]
        self.assertEqual(legs["w5a"]["checks"]["entry_parity"], check)
        self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})
        check["status"] = "PASS"
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_STATUS_MISMATCH")

    def test_failed_test_is_readable_as_failure_with_its_observation(self):
        for leg in gate.LEG_NAMES:
            with self.subTest(leg=leg):
                self.parity_calls.clear()
                report = self.run_fixture(**{f"{leg}_parity": "fail"})
                check = self.parity_check(report, leg)
                self.assertEqual((self.exit, check["status"], check["returncode"], check["test_outcome"]),
                                 (5, "FAIL", 1, "FAIL"))
                rc, output = self.reopen()
                self.assertEqual((rc, output["status"]), (5, "FAIL"))
                legs = output["readback"]["legs"]
                self.assertEqual(legs[leg]["checks"]["entry_parity"], check)
                if leg == "w5a":
                    self.assertEqual([observed for observed, *_ in self.parity_calls], ["w5a"])
                    self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})
                else:
                    self.assertEqual([observed for observed, *_ in self.parity_calls], ["w5a", "w5b"])
                    self.assertEqual(legs["w5a"]["checks"]["entry_parity"], self.parity_check(report, "w5a"))
                    self.assertNotIn(gate.QUALIFICATION_CHECK, report["candidate"]["legs"]["w5b"]["checks"])

    def test_subtest_failures_retain_the_selected_test_outcome(self):
        for mode, outcome in (("subtest_fail", "FAIL"), ("subtest_error", "ERROR")):
            with self.subTest(mode=mode):
                report = self.run_verbose_fixture(mode)
                check = self.parity_check(report, "w5a")
                self.assertEqual((self.exit, check["returncode"], check["test_outcome"], check.get("reason")),
                                 (5, 1, outcome, None))
                self.assertIn(f"(selector='run') ... {outcome}".encode(), self.parity_calls[-1][-1])
                rc, output = self.reopen()
                self.assertEqual((rc, output["status"]), (5, "FAIL"))
                legs = output["readback"]["legs"]
                self.assertEqual(legs["w5a"]["checks"]["entry_parity"], check)
                self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})

    def test_zero_exit_subtest_skip_is_observed_and_fails_closed(self):
        report = self.run_verbose_fixture("subtest_skip")
        check = self.parity_check(report, "w5a")
        self.assertEqual((self.exit, check["returncode"], check["skipped"], check["test_outcome"], check["reason"]),
                         (5, 0, 1, "skipped", "INCOMPLETE_ENTRY_PARITY"))
        self.assertIn(b"(selector='run') ... skipped", self.parity_calls[-1][-1])
        rc, output = self.reopen()
        self.assertEqual((rc, output["status"]), (5, "FAIL"))
        legs = output["readback"]["legs"]
        self.assertEqual(legs["w5a"]["checks"]["entry_parity"], check)
        self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})

    def test_failed_subtests_keep_their_outcome_and_skip_count_after_long_output(self):
        for mode, outcome in (("subtest_fail_and_skip", "FAIL"), ("subtest_error_and_skip", "ERROR")):
            with self.subTest(mode=mode):
                self.parity_calls.clear()
                report = self.run_verbose_fixture(mode)
                self.assertEqual([leg for leg, *_ in self.parity_calls], ["w5a"])
                _, _, _, log_path, log = self.parity_calls[0]
                self.assertFalse(log_path.exists())
                failed = f"(selector='run') ... {outcome}".encode()
                skipped = b"(selector='stop') ... skipped"
                for observation in (failed, skipped):
                    self.assertIn(observation, log[:2048])
                    self.assertNotIn(observation, log[-16384:])
                check = self.parity_check(report, "w5a")
                self.assertEqual((self.exit, check["status"], check["returncode"], check["tests"],
                                  check["skipped"], check["test_outcome"], check.get("reason")),
                                 (5, "FAIL", 1, 1, 1, outcome, None))
                self.assertEqual(check["output_sha256"], hashlib.sha256(log).hexdigest())
                rc, output = self.reopen()
                self.assertEqual((rc, output["status"]), (5, "FAIL"))
                legs = output["readback"]["legs"]
                self.assertEqual(legs["w5a"]["checks"]["entry_parity"], check)
                self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})

    def test_passing_parity_is_observed_before_a_long_output_tail(self):
        report = self.run_verbose_fixture("long_output")
        check = self.parity_check(report, "w5a")
        log = self.parity_calls[0][-1]
        outcome = f"test_entry_parity ({gate.PARITY_TEST}) ... ok".encode()
        self.assertIn(outcome, log[:2048])
        self.assertNotIn(outcome, log[-16384:])
        self.assertEqual((check["status"], check["returncode"], check["test_outcome"], check["output_sha256"]),
                         ("PASS", 0, "ok", hashlib.sha256(log).hexdigest()))
        rc, output = self.reopen()
        self.assertEqual((rc, output["status"]), (3, "HOLD"))
        self.assertEqual(output["readback"]["legs"]["w5a"]["checks"]["entry_parity"], check)

    def test_reader_rejects_self_consistent_foreign_core_pin(self):
        report = self.run_fixture()
        check = self.parity_check(report, "w5a")
        foreign = self.index["legs"]["w5b"]["core_sha256"]
        self.assertNotEqual(check["core_sha256"], foreign)
        check["core_sha256"] = check["evidence"]["core_sha256"] = foreign
        self.reseal(check)
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_CORE_MISMATCH")

    def test_reader_rejects_w5a_observation_transplanted_into_w5b(self):
        report = self.run_fixture()
        first, second = (self.parity_check(report, leg) for leg in gate.LEG_NAMES)
        second["evidence"] = first["evidence"]
        second["evidence_sha256"] = first["evidence_sha256"]
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_EVIDENCE_BINDING_MISMATCH")

    def test_reader_rejects_a_changed_w5b_parent(self):
        report = self.run_fixture()
        check = self.parity_check(report, "w5b")
        check["evidence"]["binding"]["parents"] = [self.index["base"]]
        self.reseal(check)
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_EVIDENCE_BINDING_MISMATCH")

    def test_reader_rejects_a_changed_selected_test_or_output(self):
        report = self.run_fixture()
        check = self.parity_check(report, "w5b")
        check["test"] = gate.RECEIVE_TEST
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_INVOCATION_MISMATCH")
        check["test"] = gate.PARITY_TEST
        check["output_sha256"] = "0" * 64
        self.assert_readback_stops(report, "FAIL", "ENTRY_PARITY_EVIDENCE_RESULT_MISMATCH")

    def test_reader_holds_when_green_commands_lack_parity_evidence(self):
        report = self.run_fixture()
        check = self.parity_check(report, "w5b")
        check.pop("evidence", None)
        rc, output = self.reopen(report)
        self.assertEqual((rc, output["status"], output["reason"]), (3, "HOLD", "ENTRY_PARITY_EVIDENCE_ABSENT"))
        self.assertEqual(output["missing_pin"], "legs.w5b.checks.entry_parity.evidence")
        legs = output["readback"]["legs"]
        self.assertEqual(legs["w5a"]["checks"]["entry_parity"], self.parity_check(report, "w5a"))
        self.assertEqual({name: value["status"] for name, value in legs["w5b"]["checks"].items()},
                         {"laws_range": "PASS", "contracts": "PASS"})

    def test_historical_all_pass_receipt_exposes_commands_and_holds_parity(self):
        report = self.historical_all_pass_receipt()
        rc, output = self.reopen(report)
        self.assertEqual((rc, output["status"], output["reason"]), (3, "HOLD", "ENTRY_PARITY_EVIDENCE_ABSENT"))
        legs = output["readback"]["legs"]
        self.assertEqual(set(legs), set(gate.LEG_NAMES))
        for leg in gate.LEG_NAMES:
            self.assertEqual(legs[leg]["status"], "HOLD")
            self.assertEqual(legs[leg]["checks"], {name: self.check_record(report, leg, name)
                                                   for name in gate.RETAINED_COMMANDS})

    def test_historical_rc2_failure_takes_precedence_over_missing_parity(self):
        report = self.historical_all_pass_receipt()
        report["rc2"]["entry_parity"].update(status="FAIL", returncode=1)
        report["status"] = "FAIL"
        rc, output = self.reopen(report)
        self.assertEqual((rc, output["status"]), (5, "FAIL"))
        self.assertNotIn("reason", output)
        for leg in gate.LEG_NAMES:
            self.assertEqual(output["readback"]["legs"][leg]["checks"], {
                name: self.check_record(report, leg, name) for name in gate.RETAINED_COMMANDS
            })

    def test_missing_parity_cannot_mask_invalid_rc2_status(self):
        original = self.historical_receipt(self.run_fixture())
        for name in ("barrier", "entry_parity"):
            with self.subTest(check=name):
                report = deepcopy(original)
                report["rc2"][name]["status"] = "UNSTARTED"
                self.assert_readback_stops(report, "FAIL", "COMMAND_REPORT_INVALID")

    def test_historical_command_failures_take_precedence_over_missing_parity(self):
        for options, failed_leg, failed_check in (({"law_failure": True}, "w5a", "laws_range"),
                                                   ({"contract_failure": True}, "w5b", "contracts")):
            with self.subTest(leg=failed_leg, check=failed_check):
                report = self.historical_receipt(self.run_fixture(**options))
                rc, output = self.reopen(report)
                self.assertEqual((rc, output["status"]), (5, "FAIL"))
                legs = output["readback"]["legs"]
                self.assertEqual(legs[failed_leg]["status"], "FAIL")
                failure = legs[failed_leg]["checks"][failed_check]
                self.assertEqual((failure["status"], failure["returncode"]), ("FAIL", 1))
                self.assertEqual(failure, self.check_record(report, failed_leg, failed_check))
                if failed_leg == "w5a":
                    self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})
                else:
                    self.assertEqual(legs["w5a"]["status"], "HOLD")
                    self.assertEqual(set(legs["w5a"]["checks"]), set(gate.RETAINED_COMMANDS))

    def test_missing_parity_cannot_mask_invalid_check_or_leg_status(self):
        original = self.historical_receipt(self.run_fixture())
        invalid_check = deepcopy(original)
        self.check_record(invalid_check, "w5b", "root_suite")["status"] = "UNSTARTED"
        self.assert_readback_stops(invalid_check, "FAIL", "CANDIDATE_CHECK_STATUS_INVALID")
        invalid_leg = deepcopy(original)
        invalid_leg["candidate"]["legs"]["w5a"]["status"] = "HOLD"
        self.assert_readback_stops(invalid_leg, "FAIL", "CANDIDATE_RECEIPT_STATUS_MISMATCH")

    def test_missing_parity_cannot_admit_w5b_after_failed_w5a(self):
        report = self.historical_receipt(self.run_fixture(law_failure=True))
        report["candidate"]["legs"]["w5b"] = {"status": "HOLD"}
        self.assert_readback_stops(report, "FAIL", "W5B_STARTED_WITHOUT_W5A_PASS")

    def test_missing_parity_cannot_mask_forged_candidate_or_root_statuses(self):
        original = self.historical_receipt(self.run_fixture(contract_failure=True))
        for status in ("PASS", "HOLD"):
            with self.subTest(root_status=status):
                report = deepcopy(original)
                report["status"] = status
                self.assert_readback_stops(report, "FAIL", "COMMAND_REPORT_STATUS_MISMATCH")
        original["candidate"]["status"] = "PASS"
        self.assert_readback_stops(original, "FAIL", "CANDIDATE_RECEIPT_STATUS_MISMATCH")

        green_commands = self.historical_all_pass_receipt()
        green_commands["rc2"]["entry_parity"] = gate.GateStop(
            "HOLD", "RC2_CORE_BINARY_ABSENT", "RC2_CORE_BINARY"
        ).report()
        self.assert_readback_stops(green_commands, "FAIL", "COMMAND_REPORT_STATUS_MISMATCH")

    def test_missing_parity_cannot_mask_a_foreign_w5b_qualification_binding(self):
        report = self.historical_receipt(self.run_fixture())
        candidate = report["candidate"]
        w5a, w5b = (candidate["legs"][leg] for leg in gate.LEG_NAMES)
        binding = gate.qualification_binding(w5b["binding"], w5a, "a" * 64)
        w5b["checks"][gate.QUALIFICATION_CHECK] = {"status": "PASS", "scope": gate.SCOPE, "binding": binding}
        candidate["status"] = w5b["status"] = "PASS"
        rc, output = self.reopen(report)
        self.assertEqual((rc, output["status"]), (3, "HOLD"))
        self.assertIn("w5b", output["readback"]["legs"])
        self.assertEqual(output["readback"]["legs"]["w5b"]["status"], "HOLD")
        self.assert_readback_stops({**report, "status": "PASS"}, "FAIL", "COMMAND_REPORT_STATUS_MISMATCH")
        binding["accepted_w5a_receipt_sha256"] = "b" * 64
        self.assert_readback_stops(report, "FAIL", "QUALIFICATION_RECEIPT_BINDING_MISMATCH")

    def test_missing_w5b_selection_or_archive_holds_after_verified_w5a(self):
        for missing, reason in (("assembly", "ASSEMBLY_MISSING_LEG"), ("archive", "OWNER_LEG_PIN_ABSENT")):
            with self.subTest(missing=missing):
                self.parity_calls.clear()
                report = self.run_fixture(missing=missing)
                self.assertEqual((self.exit, report["candidate"]["legs"]["w5b"]["reason"]), (3, reason))
                self.assertEqual([leg for leg, *_ in self.parity_calls], ["w5a"])
                rc, output = self.reopen()
                self.assertEqual((rc, output["status"]), (3, "HOLD"))
                legs = output["readback"]["legs"]
                self.assertEqual(legs["w5a"]["checks"]["entry_parity"], self.parity_check(report, "w5a"))
                self.assertEqual(legs["w5b"], {"status": "HOLD"})
