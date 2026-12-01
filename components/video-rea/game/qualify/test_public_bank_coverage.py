# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise D4_BANK with pinned public inputs and independently resealed controls."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory.re_factory.kernel import canonical_s
from game.qualify import public_bank
from game.qualify import test_modality_controls as fixture


class PublicBankCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builder = fixture.ModalityControlsTests()
        fixture.ModalityControlsTests.setUpClass()

    def run_cli(self, *options, module="game.qualify.public_bank", origin="fixture"):
        output = subprocess.run([sys.executable, "-B", "-m", module, "--origin", origin, *options],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        self.assertEqual((3, ""), (output.returncode, output.stderr))
        return json.loads(output.stdout)

    def qualify(self, bundle, *, compare_unchecked=False):
        assignment, *journals = bundle
        for journal in journals:
            journal["assignment_sha256"] = fixture.digest(assignment)
        pins = {}
        with TemporaryDirectory(dir=fixture.HERE) as scratch:
            options = ["--modality-canary", fixture.CANARY]
            for name, document in zip(public_bank.INPUTS, bundle, strict=True):
                path = Path(scratch) / f"{name}.json"
                path.write_bytes(canonical_s(document))
                pins[name] = fixture.digest(document)
                options.extend((f"--modality-{name}", str(path), f"--modality-{name}-sha256", pins[name]))
            if compare_unchecked:
                reduced = self.run_cli("--require-modality", *options, module="game.qualify")["modality"]
                self.assertEqual("PASS", reduced["status"])
                self.assertEqual(pins, reduced["input_sha256"])
            return self.run_cli(*options), pins

    def assert_refusal(self, report, pins, *, source, reason, coordinate, terminals, status="FAIL"):
        self.assertNotIn("modality", report)
        bank = report["bank"]
        self.assertEqual(status, bank["status"])
        self.assertIn(reason, bank["reason"])
        self.assertEqual({"source": source, "sha256": pins[source], "coordinate": coordinate,
                          "actual_terminal": terminals}, bank["offense"])

    def test_complete_public_bank_delegates_to_the_accepted_modality_cli(self):
        bundle = self.builder.fixture()
        original = self.builder.row(bundle[1], fixture.CROSS, "vision-only")["occurrences"]
        first, repeated = (original[index]["vision"] for index in (1, 3))
        self.assertEqual(first["rgb_sha256"], repeated["rgb_sha256"])
        self.assertEqual((20, 60), (first["presentation"]["pts_ticks"], repeated["presentation"]["pts_ticks"]))
        report, pins = self.qualify(bundle)
        bank, modality = report["bank"], report["modality"]
        self.assertEqual(("D4_BANK", "fixture", False, "PASS"),
                         (bank["scaler"], bank["origin"], bank["promotion"], bank["status"]))
        self.assertEqual(public_bank.INVENTORY_SHA256, bank["inventory_sha256"])
        self.assertEqual({"branches": 7, "assigned_by_modality": dict.fromkeys(fixture.ARM_STREAMS, 7)}, bank["coverage"])
        self.assertEqual(pins, bank["input_sha256"])
        self.assertEqual(pins, modality["input_sha256"])
        self.builder.assert_complete_match(modality)
        resets = [reset for scope in modality["arms"].values() for case in scope["cases"]
                  for reset in case["resets"].values()]
        for field in ("namespace", "reset_sha256"):
            self.assertEqual(42, len({reset[field] for reset in resets}))

    def test_explicit_terminals_keep_the_full_bank_denominator(self):
        bundle = self.builder.fixture()
        expected = ("completed", "failed", "refused", "timeout", "unknown", "cancelled", "missing_replay")
        for journal in bundle[1:]:
            for arm in fixture.ARM_STREAMS:
                rows = [row for row in journal["replays"] if row["assignment_id"].endswith(f"/{arm}")]
                for row, terminal in zip(rows, expected, strict=True):
                    row["terminal"] = terminal
                    if terminal == "missing_replay":
                        row["occurrences"] = []
        report, _ = self.qualify(bundle)
        self.assertEqual("INCOMPLETE", report["bank"]["status"])
        for scope in report["modality"]["arms"].values():
            self.assertEqual((7, 36), (scope["assigned"], scope["scheduled_occurrences"]))
            self.assertEqual({side: dict.fromkeys(expected, 1) for side in fixture.SIDES}, scope["terminal_counts"])

    def test_resealed_three_way_branch_omission_is_detected_against_the_inventory(self):
        bundle = self.builder.fixture()
        for document, field in zip(bundle, ("assignments", "replays", "replays"), strict=True):
            document[field] = [row for row in document[field] if not row["assignment_id"].startswith("v1-cross-001/a/")]
        report, pins = self.qualify(bundle, compare_unchecked=True)
        self.assert_refusal(report, pins, source="assignment", reason="missing_branch",
                            coordinate={"family": "synth_game", "case_id": "v1-cross-001", "branch": "a"},
                            terminals=dict.fromkeys(fixture.SIDES, "AUSENTE"))

    def test_resealed_missing_modality_and_repeated_tick_are_detected(self):
        coordinate = {"family": "synth_game", "case_id": "v1-cross-001", "branch": "a", "modality": "joined"}
        identity = "v1-cross-001/a/joined"
        bundle = self.builder.fixture()
        for document, field in zip(bundle, ("assignments", "replays", "replays"), strict=True):
            document[field].remove(self.builder.row(document, fixture.CROSS, "joined"))
        report, pins = self.qualify(bundle, compare_unchecked=True)
        self.assert_refusal(report, pins, source="assignment", reason="missing_modality", coordinate=coordinate,
                            terminals=dict.fromkeys(fixture.SIDES, "AUSENTE"))

        bundle = self.builder.fixture()
        for document in bundle:
            self.builder.row(document, fixture.CROSS, "joined")["occurrences"].pop(3)
        report, pins = self.qualify(bundle, compare_unchecked=True)
        self.assert_refusal(report, pins, source="assignment", reason="missing_scheduled_tick",
                            coordinate={**coordinate, "assignment_id": identity, "tick": 3},
                            terminals=dict.fromkeys(fixture.SIDES, "completed"))

    def test_lost_terminal_is_reported_as_absence(self):
        bundle = self.builder.fixture()
        row = self.builder.row(bundle[2], fixture.CROSS, "joined")
        bundle[2]["replays"].remove(row)
        report, pins = self.qualify(bundle)
        self.assert_refusal(report, pins, source="reconstruction", reason="replay_terminal_AUSENTE", status="INCOMPLETE",
                            coordinate={"family": "synth_game", "case_id": "v1-cross-001", "branch": "a",
                                        "modality": "joined", "assignment_id": row["assignment_id"],
                                        "side": "reconstruction"},
                            terminals={"original": "completed", "reconstruction": "AUSENTE"})

    def test_reused_reset_reports_both_coordinates_and_actual_terminals(self):
        bundle = self.builder.fixture()
        first = self.builder.row(bundle[0], fixture.WIDE, "vision-only")
        second = self.builder.row(bundle[0], fixture.WIDE, "joined")
        side = "reconstruction"
        reused = first["resets"]["original"]
        second["resets"][side] = reused
        replay = self.builder.row(bundle[2], fixture.WIDE, "joined")
        replay.update(reset=reused, terminal="cancelled")
        report, pins = self.qualify(bundle)
        coord = {"family": "WIDE", "case_id": "S2-wide-observations", "branch": "public"}
        self.assert_refusal(report, pins, source="assignment", reason="reused_reset", coordinate={
            **coord, "assignment_id": second["assignment_id"], "side": side, "modality": "joined",
            "reset_sha256": reused["reset_sha256"], "reused_field": "namespace", "first_use": {
                **coord, "assignment_id": first["assignment_id"], "side": "original", "modality": "vision-only",
                "reset_sha256": reused["reset_sha256"],
            }}, terminals={"original": "completed", "reconstruction": "cancelled"})

    def test_prediction_truth_and_canary_refuse_at_the_offending_tick(self):
        for field, value, reason in (("truth", "hidden oracle data", "unexpected fields truth"),
                                     ("id", "prefix/" + fixture.CANARY, "truth canary")):
            with self.subTest(field=field):
                bundle = self.builder.fixture()
                replay = self.builder.row(bundle[2], fixture.WIDE, "vision-only")
                replay["terminal"] = "failed"
                replay["occurrences"][2]["vision"]["widget"][field] = value
                report, pins = self.qualify(bundle)
                self.assert_refusal(report, pins, source="reconstruction", reason=reason, coordinate={
                    "family": "WIDE", "case_id": "S2-wide-observations", "branch": "public",
                    "modality": "vision-only", "assignment_id": replay["assignment_id"],
                    "side": "reconstruction", "tick": 2,
                }, terminals={"original": "completed", "reconstruction": "failed"})
                self.assertNotIn(value, json.dumps(report))

    def test_vision_build_handle_and_binary_frames_report_their_actual_side_and_terminal(self):
        for arm, side, stream in (("vision-only", "original", "build_sha256"),
                                  ("binary-only", "reconstruction", "vision")):
            with self.subTest(arm=arm):
                bundle = self.builder.fixture()
                journal = bundle[1 + fixture.SIDES.index(side)]
                replay = self.builder.row(journal, fixture.CROSS, arm)
                replay["terminal"] = "refused"
                occurrence = replay["occurrences"][1]
                if stream == "build_sha256":
                    occurrence["vision"][stream] = fixture.digest("withheld build handle")
                else:
                    occurrence[stream] = self.builder.row(journal, fixture.CROSS, "vision-only")["occurrences"][1][stream]
                report, pins = self.qualify(bundle)
                self.assert_refusal(report, pins, source=side, reason=f"unexpected fields {stream}", coordinate={
                    "family": "synth_game", "case_id": "v1-cross-001", "branch": "a", "modality": arm,
                    "assignment_id": replay["assignment_id"], "side": side, "tick": 1,
                }, terminals=dict.fromkeys(fixture.SIDES, "completed") | {side: "refused"})

    def test_first_divergence_remains_the_reducers_decision(self):
        bundle = self.builder.fixture()
        replay = self.builder.row(bundle[2], fixture.CROSS, "vision-only")
        replay["occurrences"][3]["vision"]["presentation"]["pts_ticks"] = 61
        report, _ = self.qualify(bundle)
        self.assertEqual("FAIL", report["bank"]["status"])
        self.assertNotIn("offense", report["bank"])
        case = self.builder.case(report["modality"], fixture.CROSS, "vision-only")
        issue = case["first_divergence"]
        self.assertEqual(("presentation.pts_ticks", 3, 60, 61),
                         (issue["field"], issue["tick"], issue["expected"], issue["observed"]))
        self.assertEqual(dict.fromkeys(fixture.SIDES, "completed"), case["terminals"])

    def test_changed_inventory_is_refused_before_candidate_readback(self):
        changed = json.loads(public_bank.INVENTORY.read_bytes())
        changed["branches"].pop()
        with TemporaryDirectory(dir=fixture.HERE) as scratch:
            path = Path(scratch) / "inventory.json"
            path.write_bytes(canonical_s(changed))
            with patch.object(public_bank, "INVENTORY", path), self.assertRaises(public_bank.BankRefusal) as caught:
                public_bank.read_public_bank(None, None, None, origin="fixture", canary=fixture.CANARY)
        self.assertIn("digest mismatch", str(caught.exception))
        self.assertEqual("inventory", caught.exception.offense["source"])

    def test_live_and_heldout_are_refused_before_evidence_readback(self):
        poison = ("--modality-assignment", "/dev/null", "--modality-assignment-sha256", "bad")
        for reason, report in (("LIVE_EXECUTION_PARKED", self.run_cli(*poison, origin="live")),
                               ("held-out custody", self.run_cli(*poison, "--phase-verification", "/dev/null"))):
            self.assertNotIn("modality", report)
            bank = report["bank"]
            self.assertEqual(("fixture", False, "INCOMPLETE"), (bank["origin"], bank["promotion"], bank["status"]))
            self.assertIn(reason, bank["reason"])
            self.assertEqual(["AUSENTE"] * 3, [bank[field] for field in ("G15", "ORACLE-F", "heldout_scoring")])


if __name__ == "__main__":
    unittest.main()
