import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cleanup_witness as witness


class DockerWitnessTest(unittest.TestCase):
    def setUp(self):
        self.doc, self.plants = witness._plant_fixtures()
        self.doc["before"]["volumes"].append(["existing-volume", "local"])
        self.doc["after"]["volumes"].append(["existing-volume", "local"])

    def record_plant(self, kind, *, before=False):
        rows, expected = self.plants[kind]
        for view, row in rows.items():
            self.doc["after"][view].append(copy.deepcopy(row))
            if before:
                self.doc["before"][view].append(copy.deepcopy(row))
        return list(expected)

    def test_clean_join_preserves_unrelated_controls(self):
        report = witness.reconcile(self.doc)
        self.assertTrue(report["settled"], report)
        self.assertEqual(report["verdict"], "settled")
        self.assertEqual(report["binding"], self.doc["binding"])
        self.assertEqual(report["residuals"], [])
        self.assertIn(("volume", "existing-volume", "local"), report["unrelated_survivors"])

    def test_each_planted_residual_is_reported(self):
        for kind in self.plants:
            with self.subTest(kind=kind):
                self.setUp()
                identity = self.record_plant(kind, before=True)
                report = witness.reconcile(self.doc)
                self.assertFalse(report["settled"], report)
                self.assertEqual(report["verdict"], "held_unknown")
                self.assertEqual(report["residuals"], [tuple(identity)])
                self.assertEqual(report["missing_unrelated"], [])
                self.assertEqual(report["missed_plants"], [])

    def test_missed_self_check_plant_voids_clean_verdict(self):
        join = witness._join

        def drop_volume(document, retained_intent=None):
            report = join(document, retained_intent)
            if any(row[0] == "volume" for row in report["residuals"]):
                report.update(settled=True, residuals=[])
            return report

        with patch.object(witness, "_join", drop_volume):
            self.assertEqual(witness.reconcile(self.doc), {
                "settled": False, "verdict": "held_unknown", "missed_plants": ["volume"],
            })

    def test_unrecorded_daemon_and_payload_additions_hold(self):
        for kind in ("volume", "network", "payload"):
            with self.subTest(kind=kind):
                self.setUp()
                identity = self.record_plant(kind)
                self.doc["recorded_owned"].remove(identity)
                report = witness.reconcile(self.doc)
                self.assertEqual(report["residuals"], [tuple(identity)])
                self.assertFalse(report["settled"])

    def test_unrecorded_pid_in_owned_scope_holds(self):
        identity = self.record_plant("pid")
        self.doc["recorded_owned"].remove(identity)
        self.doc["after"]["proc"][-1]["scope"] = self.plants["scope"][1][1]
        report = witness.reconcile(self.doc)
        self.assertEqual(report["residuals"], [tuple(identity)])

    def test_cross_uid_namespace_unavailable_and_legacy_pid_custody(self):
        process, identity = self.plants["pid"]
        row = dict(process["proc"])
        row.pop("pid_namespace")
        self.doc["after"]["proc"].append(row)
        recorded = list(identity[:2]) + ["pid:[previous-observation]"] + list(identity[2:])
        self.doc["recorded_owned"].remove(list(identity))
        self.doc["recorded_owned"].append(recorded)
        report = witness.reconcile(self.doc)
        self.assertEqual(report["residuals"], [identity], report)
        self.assertFalse(report["settled"])

    def test_pid_reuse_is_distinguished_by_start_ticks_and_boot(self):
        _, original = self.plants["pid"]
        for old_boot, old_ticks in ((original[1], original[-1] - 1),
                                    ("b" * 8 + "-bbbb-bbbb-bbbb-" + "b" * 12, original[-1])):
            with self.subTest(old_boot=old_boot, old_ticks=old_ticks):
                self.setUp()
                identity = self.record_plant("pid")
                self.doc["recorded_owned"].remove(identity)
                identity[1], identity[-1] = old_boot, old_ticks
                self.doc["recorded_owned"].append(identity)
                report = witness.reconcile(self.doc)
                self.assertTrue(report["settled"], report)

    def test_unlabeled_same_name_is_reported_and_preserved_as_control(self):
        row = {"id": "b" * 64, "name": self.doc["binding"]["container_name"], "attempt_id": None}
        self.doc["before"]["docker_by_name"].append(row)
        self.doc["after"]["docker_by_name"].append(row)
        report = witness.reconcile(self.doc)
        self.assertEqual(report["residuals"], [("container", row["id"])])
        self.assertIn(("container", row["id"]), report["unrelated_survivors"])
        self.assertFalse(report["settled"])

    def test_retained_anchor_requires_separate_final_check(self):
        _, path = self.record_plant("intent", before=True)
        interim = witness.reconcile(self.doc, retained_intent=path)
        self.assertTrue(interim["settled"], interim)
        self.assertEqual(interim["phase"], "retained_intent")
        self.assertFalse(witness.reconcile(self.doc)["settled"])
        self.doc["after"]["intent"].clear()
        final = witness.reconcile(self.doc)
        self.assertTrue(final["settled"], final)
        self.assertEqual(final["phase"], "final")

    def test_retained_anchor_cannot_mask_another_residual(self):
        _, path = self.record_plant("intent")
        identity = self.record_plant("ramdir")
        report = witness.reconcile(self.doc, retained_intent=path)
        self.assertEqual(report["residuals"], [tuple(identity)])
        self.assertFalse(report["settled"])
        self.assertFalse(witness.reconcile(self.doc, retained_intent="/fixture/not-the-intent")["settled"])

    def test_missing_and_inconsistent_views_hold(self):
        for view in self.doc["after"]:
            with self.subTest(missing=view):
                incomplete = copy.deepcopy(self.doc)
                del incomplete["after"][view]
                self.assertEqual(witness.reconcile(incomplete)["verdict"], "held_unknown")
        self.record_plant("container")
        self.doc["after"]["docker_by_id"] = []
        self.assertIn("disagree", witness.reconcile(self.doc)["error"])

    def test_malformed_and_duplicate_native_rows_hold(self):
        for row in ({"id": "short"}, []):
            with self.subTest(row=row):
                self.setUp()
                self.doc["after"]["docker_by_id"].append(row)
                self.assertEqual(witness.reconcile(self.doc)["verdict"], "held_unknown")
        self.setUp()
        self.record_plant("volume")
        self.record_plant("volume")
        self.assertIn("duplicate", witness.reconcile(self.doc)["error"])

    def test_collateral_removal_holds(self):
        self.doc["after"]["volumes"] = []
        report = witness.reconcile(self.doc)
        self.assertEqual(report["missing_unrelated"], [("volume", "existing-volume", "local")])
        self.assertEqual(report["verdict"], "held_unknown")

    def test_pre_dispatch_can_be_proven_without_a_container_id(self):
        self.doc["binding"]["container_id"] = None
        self.doc["recorded_owned"] = []
        report = witness.reconcile(self.doc)
        self.assertTrue(report["settled"], report)

    def test_cli_exit_code_and_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "inventory.json"
            for data, rc, verdict in (
                (json.dumps(self.doc), 0, "settled"),
                ('{"before":null,"before":null}', 1, "held_unknown"),
            ):
                receipt.write_text(data, encoding="utf-8")
                run = subprocess.run(
                    [sys.executable, str(Path(witness.__file__)), str(receipt)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(run.returncode, rc, run.stderr)
                self.assertEqual(json.loads(run.stdout)["verdict"], verdict)


if __name__ == "__main__":
    unittest.main()
