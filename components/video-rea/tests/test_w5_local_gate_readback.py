"""Read fresh W5 command evidence after the fixture and replay scratch are gone."""

from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import w5_local_gate as gate


RUNNER = Path(gate.__file__).resolve()
LAW = "tools/check_laws.py"
CONTRACT = "tools/check_contracts.py"
CHECKERS = {LAW: "laws_range", CONTRACT: "contracts"}
PRIVATE_MARKER = "synthetic-private-diagnostic"
PARITY_SOURCE = """\
import os
from pathlib import Path
import subprocess
import unittest


class HeadlessEntryTests(unittest.TestCase):
    def test_entry_parity(self):
        mode = Path("components/video-rea/parity-mode").read_text()
        if mode == "skip":
            self.skipTest("synthetic parity skip")
        result = subprocess.run(
            [os.environ["MV_E2E_CORE_BIN"]], capture_output=True, text=True, check=True, timeout=5,
        )
        self.assertEqual(result.stdout, Path("components/video-rea/fixture").read_text())
        self.assertNotEqual(mode, "fail")
"""


class DurableReadbackFixture:
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=gate.HERE)))
        self.evidence = self.root / "report.json"
        self.owner = self.root / "owner-index.json"
        self.calls = []
        self.parity_calls = []

    def fixture_revision(self, repo, subject, parent=None):
        gate.git(repo, "add", "-A")
        tree = gate.git(repo, "write-tree")
        parent_line = f"parent {parent}\n" if parent else ""
        identity = "oguirado <247666607+oguirado@users.noreply.github.com> 1700000000 +0000"
        data = f"tree {tree}\n{parent_line}author {identity}\ncommitter {identity}\n\n{subject}\n"
        result = subprocess.run(
            ("git", "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"),
            input=data, text=True, capture_output=True, env=gate.ENV, check=True, timeout=30,
        )
        head = result.stdout.strip()
        gate.git(repo, "update-ref", "HEAD", head)
        return head

    def build_fixture(self, source, law_failure, contract_failure, w5a_parity, w5b_parity):
        gate.git(source, "init", "--quiet", "--template=")
        for relative in (LAW, CONTRACT):
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(gate.ROOT / relative, path)
            path.chmod(0o444)
        for relative in ("deps.lock", ".github/workflows/vendored_assembly.py",
                         f"{gate.VP_DIRECT}/fixture", f"{gate.REA}/fixture"):
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n")
        parity = source / "tests/integration/test_mvctl_core.py"
        parity.parent.mkdir(parents=True)
        parity.write_text(PARITY_SOURCE)
        mode = source / gate.REA / "parity-mode"
        mode.write_text("pass")

        for version in ("v0.1", "v0.2"):
            directory = source / "contracts" / version
            directory.mkdir(parents=True)
            (directory / "fixture.schema.json").write_bytes(gate.record_bytes({
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": f"https://metaviewer.local/contracts/{version}/fixture.schema.json",
                "title": "Fixture", "type": "string",
            }))
            examples = source / "contracts/examples"
            if version == "v0.2":
                examples /= version
            examples.mkdir(parents=True)
            positive = examples / f"fixture.valid.{PRIVATE_MARKER}.json"
            positive.write_text('"fixture"\n')
            (examples / "fixture.invalid.type.json").write_text("42\n")

        base = self.fixture_revision(source, "core: add fixture base")
        fragments = source / "changes/unreleased"
        fragments.mkdir(parents=True)
        (source / gate.REA / "fixture").write_text("w5a\n")
        mode.write_text(w5a_parity)
        (fragments / "fixture-a.md").write_text("- Update the W5a synthetic fixture.\n")
        w5a = self.fixture_revision(source, "Broken subject" if law_failure else "core: update fixture A", base)
        (source / gate.REA / "fixture").write_text("w5b\n")
        mode.write_text(w5b_parity)
        (fragments / "fixture-b.md").write_text("- Update the W5b synthetic fixture.\n")
        if contract_failure:
            positive.write_text("42\n")
        w5b = self.fixture_revision(source, "core: update fixture B", w5a)
        return base, w5a, w5b

    def run_fixture(self, *, law_failure=False, contract_failure=False, missing=None, stale_range=False,
                    w5a_parity="pass", w5b_parity="pass"):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            fixture = Path(directory)
            source = fixture / "source"
            source.mkdir()
            base, w5a, w5b = self.build_fixture(source, law_failure, contract_failure, w5a_parity, w5b_parity)
            a = fixture / "a"
            shutil.copytree(source, a)
            gate.git(a, "reset", "--hard", w5a)
            executable = fixture / "pinned-fixture"
            executable.write_text("#!/bin/sh\nexit 0\n")
            executable.chmod(0o500)
            digest = gate.sha256(executable)
            cores, core_pins = {}, {}
            for label in gate.LEG_NAMES:
                cores[label] = fixture / (label + "-core")
                cores[label].write_text(f"#!/bin/sh\nprintf '%s\\n' {label}\n")
                cores[label].chmod(0o500)
                core_pins[label] = gate.sha256(cores[label])
            retention = fixture / "tools-fixture"
            server = retention / "retention_service/server/test_e2e.py"
            server.parent.mkdir(parents=True)
            server.touch()
            self.index = {
                "scope": gate.SCOPE, "base": base, "gitleaks_sha256": digest,
                "retention_archive_sha256": gate.retention_tree_sha256(retention),
                "legs": {label: {"head": head, "range": f"{base}..{head}", "core_sha256": core_pins[label],
                                 "rea_tree": gate.tree(source, head, gate.REA),
                                 "archive_sha256": gate.archive(source, head, fixture / f"{label}.tar")}
                         for label, head in (("w5a", w5a), ("w5b", w5b))},
            }
            if missing == "archive":
                del self.index["legs"]["w5b"]["archive_sha256"]
            if stale_range:
                self.index["legs"]["w5b"]["range"] = self.index["legs"]["w5a"]["range"]
            self.owner.write_bytes(gate.record_bytes(self.index))
            self.owner_digest = gate.sha256(self.owner)
            self.owner_args = ["--owner-index", str(self.owner), "--owner-index-sha256", self.owner_digest]
            argv = [*self.owner_args, "--gitleaks", str(executable), "--retention-archive", str(retention)]
            if missing not in ("w5a", "both"):
                argv += ["--w5a", str(a), "--w5a-core", str(cores["w5a"])]
            if missing not in ("assembly", "both"):
                argv += ["--w5b", str(source)]
            if missing != "core":
                argv += ["--w5b-core", str(cores["w5b"])]

            real_run, actual_ancestor = gate.Sandbox.run, gate.has_ancestor
            source_digests = {path: gate.sha256(gate.ROOT / path) for path in CHECKERS}
            git_dir = gate.git(gate.ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir")
            scratch = fixture / "scratch"
            scratch.mkdir()

            def run(sandbox, command, *, checkout=None, **kwargs):
                if checkout is None or checkout.repo.name == "rc2":
                    return real_run(sandbox, command, checkout=checkout, **kwargs)
                self.assertFalse(command[2:4] == ("-m", "slot_host.qualify"))
                if command[-1] == gate.PARITY_TEST:
                    log = sandbox.scratch / (checkout.repo.name + "-parity.log")
                    core = kwargs["core"]
                    result = real_run(sandbox, command, checkout=checkout, output_path=log, **kwargs)
                    self.parity_calls.append((checkout.repo.name, tuple(command), gate.sha256(core),
                                              log, log.read_bytes()))
                    return result
                if command[2] in CHECKERS:
                    tool = command[2]
                    self.assertEqual(gate.sha256(checkout.repo / tool), source_digests[tool])
                    result = real_run(sandbox, command, checkout=checkout, **kwargs)
                    log = kwargs["output_path"]
                    self.calls.append((checkout.repo.name, CHECKERS[tool], log, log.read_bytes()))
                    return result
                # Other candidate gates are covered by the replay and qualification suites.
                return {"status": "PASS", "returncode": 0, "argv": list(command), "tests": 1, "skipped": 0}

            def ancestry(repo, head):
                return actual_ancestor(repo, head, base) if repo in (source, a) else actual_ancestor(repo, head)

            with (patch.object(gate, "ROOT", Path(git_dir)),
                  patch.object(gate.tempfile, "gettempdir", return_value=str(scratch)),
                  patch.object(gate, "has_ancestor", side_effect=ancestry),
                  patch.object(gate, "privacy_scan", return_value=(Counter(), {"status": "COMPLETE"})),
                  patch.object(gate.Sandbox, "run", run),
                  self.evidence.open("w") as output, redirect_stdout(output)):
                self.exit = gate.main(argv)
            self.assertEqual(list(scratch.iterdir()), [])
            self.assertEqual(gate.git(a, "status", "--porcelain"), "")
            self.assertEqual(gate.git(source, "status", "--porcelain"), "")
        self.assertFalse(fixture.exists())
        return json.loads(self.evidence.read_bytes())

    def reopen(self, report=None, extra=()):
        if report is not None:
            self.evidence.write_bytes(gate.record_bytes(report))
        proc = subprocess.run(
            [sys.executable, "-B", str(RUNNER), "--readback", str(self.evidence), *self.owner_args, *extra],
            cwd=self.root, env=gate.ENV, capture_output=True, text=True, check=False, timeout=30,
        )
        self.assertFalse(proc.stderr, proc.stderr)
        return proc.returncode, json.loads(proc.stdout)

    def assert_readback_stops(self, report, status, reason):
        rc, readback = self.reopen(report)
        self.assertEqual((rc, readback["status"], readback.get("reason")),
                         (5 if status == "FAIL" else 3, status, reason))
        self.assertNotIn("readback", readback)

    def check_record(self, report, leg, name):
        return report["candidate"]["legs"][leg]["checks"][name]


class DurableReadbackTests(DurableReadbackFixture, unittest.TestCase):
    def test_fresh_reader_verifies_both_checks_after_cleanup_in_train_order(self):
        report = self.run_fixture()
        self.assertEqual((self.exit, report["hosted_ci"]), (3, "AUSENTE"), self.calls)
        rc, output = self.reopen()
        self.assertEqual((rc, output["hosted_ci"]), (3, "AUSENTE"))
        legs = output["readback"]["legs"]
        self.assertEqual((legs["w5a"]["status"], legs["w5b"]["status"]), ("PASS", "HOLD"))
        self.assertEqual(report["candidate"]["legs"]["w5b"]["checks"][gate.QUALIFICATION_CHECK]["status"], "HOLD")
        self.assertEqual([(leg, check) for leg, check, _, _ in self.calls],
                         [("w5a", "laws_range"), ("w5a", "contracts"),
                          ("w5b", "laws_range"), ("w5b", "contracts")])
        self.assertEqual(len({path for _, _, path, _ in self.calls}), 4)
        for leg, name, path, log in self.calls:
            check = self.check_record(report, leg, name)
            self.assertFalse(path.exists())
            self.assertEqual(legs[leg]["checks"][name], check)
            self.assertEqual((check["status"], check["returncode"]), ("PASS", 0))
            pins = self.index["legs"][leg]
            evidence = check["evidence"]
            self.assertEqual(evidence["binding"], {
                "scope": "offline_fixture", "leg": leg, "base": self.index["base"],
                "head": pins["head"], "range": pins["range"], "rea_tree": pins["rea_tree"],
                "archive_sha256": pins["archive_sha256"], "owner_index_sha256": self.owner_digest,
            })
            argv = ["python3", "-B", LAW, "--range", pins["range"]] if name == "laws_range" else [
                "python3", "-B", CONTRACT,
            ]
            self.assertEqual(evidence["argv"], argv)
            self.assertEqual(evidence["returncode"], 0)
            self.assertEqual(evidence["output_sha256"], hashlib.sha256(log).hexdigest())
            self.assertLess(len(gate.record_bytes(evidence)), 1024)

    def test_real_law_failure_preserves_exit_and_prevents_w5b(self):
        self.run_fixture(law_failure=True)
        rc, output = self.reopen()
        self.assertEqual((self.exit, rc), (5, 5))
        legs = output["readback"]["legs"]
        self.assertEqual(legs["w5b"], {"status": "UNSTARTED"})
        self.assertEqual([leg for leg, _, _, _ in self.calls], ["w5a", "w5a"])
        checks = legs["w5a"]["checks"]
        self.assertEqual((checks["laws_range"]["status"], checks["laws_range"]["returncode"]), ("FAIL", 1))
        self.assertEqual((checks["contracts"]["status"], checks["contracts"]["returncode"]), ("PASS", 0))
        self.assertIn(b"subject must use an allowed scope", self.calls[0][3])
        self.assertEqual(self.calls[0][3].count(b"ERROR:"), 1)
        self.assertNotIn(b"subject must use an allowed scope", self.evidence.read_bytes())

    def test_real_contract_failure_preserves_exit_and_attribution(self):
        report = self.run_fixture(contract_failure=True)
        rc, output = self.reopen()
        self.assertEqual((self.exit, rc), (5, 5))
        legs = output["readback"]["legs"]
        self.assertEqual((legs["w5a"]["status"], legs["w5b"]["status"]), ("PASS", "FAIL"))
        checks = legs["w5b"]["checks"]
        self.assertEqual((checks["laws_range"]["status"], checks["laws_range"]["returncode"]), ("PASS", 0))
        self.assertEqual((checks["contracts"]["status"], checks["contracts"]["returncode"]), ("FAIL", 1))
        self.assertNotIn(gate.QUALIFICATION_CHECK, report["candidate"]["legs"]["w5b"]["checks"])
        self.assertIn(PRIVATE_MARKER.encode(), self.calls[-1][3])
        self.assertIn(b"expected pass", self.calls[-1][3])
        self.assertEqual(self.calls[-1][3].count(b"ERROR:"), 1)
        self.assertNotIn(PRIVATE_MARKER.encode(), self.evidence.read_bytes())

    def test_reader_rejects_swapped_leg_evidence_for_same_command(self):
        report = self.run_fixture()
        a, b = (self.check_record(report, leg, "contracts") for leg in gate.LEG_NAMES)
        self.assertEqual(a["output_sha256"], b["output_sha256"])
        for field in ("evidence", "evidence_sha256"):
            a[field], b[field] = b[field], a[field]
        self.assert_readback_stops(report, "FAIL", "COMMAND_EVIDENCE_BINDING_MISMATCH")

    def test_reader_rejects_self_consistent_stale_range_against_owner_pin(self):
        report = self.run_fixture()
        stale = self.index["legs"]["w5a"]["range"]
        leg = report["candidate"]["legs"]["w5b"]
        leg["binding"]["range"] = stale
        for name, check in leg["checks"].items():
            if name in CHECKERS.values():
                check["evidence"]["binding"]["range"] = stale
                if name == "laws_range":
                    check["argv"][-1] = check["evidence"]["argv"][-1] = stale
                check["evidence_sha256"] = hashlib.sha256(gate.record_bytes(check["evidence"])).hexdigest()
        self.assert_readback_stops(report, "FAIL", "CANDIDATE_RECEIPT_BINDING_MISMATCH")

    def test_reader_holds_when_retained_evidence_is_missing(self):
        report = self.run_fixture()
        del self.check_record(report, "w5b", "laws_range")["evidence"]
        self.assert_readback_stops(report, "HOLD", "COMMAND_EVIDENCE_ABSENT")

    def test_reader_rejects_pass_label_with_failing_exit(self):
        report = self.run_fixture(contract_failure=True)
        self.check_record(report, "w5b", "contracts")["status"] = "PASS"
        self.assert_readback_stops(report, "FAIL", "COMMAND_STATUS_EXIT_MISMATCH")

    def test_reader_holds_when_entire_failed_leg_checks_are_stripped(self):
        for label, fixture in (("w5a", {"law_failure": True}), ("w5b", {"contract_failure": True})):
            with self.subTest(leg=label):
                report = self.run_fixture(**fixture)
                self.assertEqual(report["candidate"]["legs"][label]["status"], "FAIL")
                del report["candidate"]["legs"][label]["checks"]
                self.assert_readback_stops(report, "HOLD", "COMMAND_EVIDENCE_ABSENT")

    def test_reader_rejects_stale_owner_range_on_checkless_hold(self):
        report = self.run_fixture(missing="assembly", stale_range=True)
        leg = report["candidate"]["legs"]["w5b"]
        self.assertEqual((leg["status"], leg["reason"]), ("HOLD", "ASSEMBLY_MISSING_LEG"))
        self.assertNotIn("checks", leg)
        self.assert_readback_stops(report, "FAIL", "STALE_LAWS_RANGE")

    def test_reader_rejects_forged_binding_on_checkless_hold(self):
        report = self.run_fixture(missing="core")
        leg = report["candidate"]["legs"]["w5b"]
        self.assertEqual((leg["status"], leg["reason"], leg["missing_pin"]),
                         ("HOLD", "W5B_CORE_BINARY_ABSENT", "W5B_CORE_BINARY"))
        self.assertNotIn("checks", leg)
        rc, output = self.reopen()
        self.assertEqual((rc, output["readback"]["legs"]["w5b"]), (3, {"status": "HOLD"}))
        leg["binding"]["range"] = self.index["legs"]["w5a"]["range"]
        self.assert_readback_stops(report, "FAIL", "CANDIDATE_RECEIPT_BINDING_MISMATCH")

    def test_reader_rejects_forged_missing_pin(self):
        report = self.run_fixture(missing="assembly")
        report["candidate"]["legs"]["w5b"] = {
            "status": "HOLD", "reason": "OWNER_LEG_PIN_ABSENT", "missing_pin": "legs.w5b.archive_sha256",
        }
        self.assert_readback_stops(report, "HOLD", "COMMAND_EVIDENCE_ABSENT")

    def test_reader_requires_exact_missing_owner_pin_receipt(self):
        report = self.run_fixture(missing="archive")
        leg = report["candidate"]["legs"]["w5b"]
        leg["missing_pin"] = "legs.w5b.head"
        self.assert_readback_stops(report, "HOLD", "OWNER_LEG_PIN_ABSENT")

    def test_reader_rejects_forged_root_report_fields(self):
        original = self.run_fixture(contract_failure=True)
        for field, value, reason in (
            ("status", "PASS", "COMMAND_REPORT_STATUS_MISMATCH"),
            ("status", "HOLD", "COMMAND_REPORT_STATUS_MISMATCH"),
            ("status", "UNSTARTED", "COMMAND_REPORT_INVALID"),
            ("scope", "live", "COMMAND_REPORT_INVALID"),
            ("hosted_ci", "PASS", "COMMAND_REPORT_INVALID"),
        ):
            with self.subTest(field=field, value=value):
                report = deepcopy(original)
                report[field] = value
                self.assert_readback_stops(report, "FAIL", reason)

    def test_reader_accepts_exact_candidate_level_missing_assembly_hold(self):
        for missing, reason in (("both", "ASSEMBLY_ABSENT"), ("w5a", "ASSEMBLY_MISSING_LEG")):
            with self.subTest(reason=reason):
                report = self.run_fixture(missing=missing)
                self.assertEqual((report["candidate"]["reason"], self.calls), (reason, []))
                rc, output = self.reopen()
                legs = {label: {"status": "UNSTARTED"} for label in gate.LEG_NAMES}
                self.assertEqual((self.exit, rc, output["readback"]), (3, 3, {"status": "HOLD", "legs": legs}))
                report["candidate"]["missing_pin"] = "w5b"
                self.assert_readback_stops(report, "HOLD", "COMMAND_EVIDENCE_ABSENT")

    def test_reader_rejects_altered_argv_output_and_binding(self):
        original = self.run_fixture()
        for field, value, reason in (
            ("argv", ["python3", "-B", CONTRACT, "--help"], "COMMAND_ARGV_MISMATCH"),
            ("output_sha256", "0" * 64, "COMMAND_EVIDENCE_RESULT_MISMATCH"),
            ("evidence_sha256", "0" * 64, "COMMAND_EVIDENCE_DIGEST_MISMATCH"),
        ):
            with self.subTest(field=field):
                report = deepcopy(original)
                self.check_record(report, "w5b", "contracts")[field] = value
                self.assert_readback_stops(report, "FAIL", reason)
        for field, length in (("rea_tree", 40), ("archive_sha256", 64), ("owner_index_sha256", 64)):
            with self.subTest(field=field):
                report = deepcopy(original)
                evidence = self.check_record(report, "w5b", "contracts")["evidence"]
                evidence["binding"][field] = "0" * length
                self.assert_readback_stops(report, "FAIL", "COMMAND_EVIDENCE_BINDING_MISMATCH")

    def test_missing_selected_assembly_holds_and_preserves_w5a_readback(self):
        report = self.run_fixture(missing="assembly")
        self.assert_unstarted_checks_with_hold(report, "ASSEMBLY_MISSING_LEG", "w5b")

    def test_missing_archive_pin_holds_and_preserves_w5a_readback(self):
        report = self.run_fixture(missing="archive")
        self.assert_unstarted_checks_with_hold(report, "OWNER_LEG_PIN_ABSENT", "legs.w5b.archive_sha256")

    def assert_unstarted_checks_with_hold(self, report, reason, pin):
        self.assertEqual(report["candidate"]["legs"]["w5b"], {
            "status": "HOLD", "reason": reason, "missing_pin": pin,
        })
        rc, output = self.reopen()
        self.assertEqual((self.exit, rc), (3, 3))
        legs = output["readback"]["legs"]
        self.assertEqual(legs["w5b"], {"status": "HOLD"})
        self.assertEqual(legs["w5a"]["checks"]["laws_range"]["status"], "PASS")
        self.assertEqual([leg for leg, _, _, _ in self.calls], ["w5a", "w5a"])

    def test_live_refusal_precedes_readback_inputs(self):
        self.owner_args = ["--owner-index", str(self.owner)]
        rc, output = self.reopen(extra=("--mode", "live"))
        self.assertEqual((rc, output["status"], output["reason"], output["hosted_ci"]),
                         (3, "HOLD", "LIVE_EXECUTION_PARKED", "AUSENTE"))
        self.assertNotIn("readback", output)


if __name__ == "__main__":
    unittest.main()
