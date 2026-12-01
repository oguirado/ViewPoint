# SPDX-License-Identifier: AGPL-3.0-only
"""D4 fixture controls through the normal offline command."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from factory.re_factory.kernel import canonical_s
from game.qualify import modality
from game.qualify.measure import readback_v1
from game.qualify.replay_coverage import V1_RECEIPT_SHA256, case_key, reopen_schedule
from game.scene.tests.public_evidence import require_public_evidence_root

HERE = Path(__file__).resolve().parent
ARM_STREAMS = {"vision-only": ("vision",), "binary-only": ("binary",), "joined": ("vision", "binary")}
SIDES = ("original", "reconstruction")
CANARY = "D4_PUBLIC_FIXTURE_TRUTH_CANARY"
WIDE = ("WIDE", 192, 112, "S2-wide-observations", "public")
CROSS = ("synth_game", 192, 112, "v1-cross-001", "a")


def digest(value):
    return sha256(canonical_s(value)).hexdigest()


def source_frames(source):
    time_base = dict(zip(("numerator", "denominator"), source["time_base"], strict=True))
    for index, pts, duration, _, rgb in source["occurrences"]:
        yield ({"frame_index": index, "pts_ticks": pts, "duration_ticks": duration, "time_base": time_base}, rgb)


def observed_frames(case):
    for row in case["occurrences"]:
        yield ({"frame_index": row["frame_index"], "pts_ticks": row["pts_ticks"],
                "duration_ticks": row["duration_ticks"], "time_base": case["time_base"]}, row["rgb_sha256"])


def entries(frames, tape, streams, build, *, extent):
    for visual, step in zip(frames, tape, strict=True):
        tick = step["tick"]
        presentation, rgb = visual
        row = {"tick": tick, "actions": step["actions"], "event_t_us": 1000 * tick}
        effect = digest(["public synthetic effect", tick])
        if "vision" in streams:
            row["vision"] = {"presentation": presentation, "rgb_sha256": rgb,
                             "widget": {"id": "public-widget", "bbox_px": [3, 5, 8, 13]}, "effect_sha256": effect}
        if "binary" in streams:
            row["binary"] = {"build_sha256": build, "offset": extent + tick, "length": 1, "effect_sha256": effect}
        yield row


class ModalityReceiptTests(unittest.TestCase):
    def assert_receipt_command(self, receipt, unit, argv):
        self.assertEqual(unit, receipt["unit"])
        self.assertEqual(argv, shlex.split(receipt["tests_cmd"]))

    def test_receipt_command_matches_its_unit_scope(self):
        receipt = json.loads((HERE / "UNIT_RESULT.json").read_text(encoding="utf-8"))
        prior_unit = "CRITICAL_REFUSAL_TAPE_K3"
        prior = receipt["prior_receipts"][prior_unit]
        scope = ["systemd-run", "--user", "--scope", "-p", "MemoryHigh=6G",
                 "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0"]
        protected = [*scope, "env", "-u", "RF_V_PUBLIC_EVIDENCE", "python3", "-IB",
                     "components/video-rea/slot_host/retention_fixture/run.py",
                     "--workspace", "/home/OPERATOR/.local/state/rea-retention", "--discover", "."]
        public = [*scope, "--", "env",
                  "PYTHONPATH=components/video-rea:components/video-rea/game/scene/tests",
                  "RF_V_PUBLIC_EVIDENCE=/home/OPERATOR/Documentos/construct-rescate/build/rea/out/"
                  "refactory-1124/strategy-evidence",
                  "python3", "-B", "-m", "run_public_evidence_tests",
                  "game.qualify.test_modality_controls", "game.qualify.test_critical_oracle_readback"]
        for record, unit, command, changed_target in (
                (receipt, "RULE_REPLAY_DISCOVERY_ACCOUNTING_B6", protected, "slot_host/runtime"),
                (prior, prior_unit, public, "game.qualify.test_replay_coverage")):
            with self.subTest(unit=unit):
                self.assert_receipt_command(record, unit, command)
                for altered in ([*command[:-1], changed_target], [*command, "--live"]):
                    with self.assertRaises(AssertionError):
                        self.assert_receipt_command({**record, "tests_cmd": shlex.join(altered)}, unit, command)


class ModalityControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = readback_v1(HERE.parent / "scene/fixture_candidate", V1_RECEIPT_SHA256, origin="fixture")
        cls.rows = {case_key(row): row for row in rows if row["family"] in ("WIDE", "synth_game")}

    def fixture(self, schedule=None):
        assignments = {"schema": "rea.game.modality_assignment/v1", "origin": "fixture", "assignments": []}
        journals = {side: {"schema": "rea.game.modality_journal/v1", "origin": "fixture", "side": side,
                           "replays": []} for side in SIDES}
        for key, case in self.rows.items():
            source = schedule[key] if schedule is not None else case["source_manifest"]
            original = list(source_frames(source))
            reconstruction = list(observed_frames(case))
            fixture = {field: case[field] for field in ("family", "case_id", "arm")}
            for arm, streams in ARM_STREAMS.items():
                identity = "/".join((key[3], key[4], arm))
                resets = {side: {"namespace": f"{identity}/{side}", "generation": index,
                                 "state_sha256": digest(["reset state", fixture]),
                                 "reset_sha256": digest(["reset receipt", identity, side])}
                          for index, side in enumerate(SIDES)}
                tape = []
                for tick, (presentation, _) in enumerate(original):
                    actions = [{"step": tick, "action_sha256": digest(["advance", fixture, tick])}]
                    occurrence = {"tick": tick, "actions": actions}
                    if "vision" in streams:
                        occurrence["presentation"] = presentation
                    tape.append(occurrence)
                assigned = {"assignment_id": identity, "modality": arm, "fixture": fixture, "resets": resets,
                            "occurrences": tape}
                builds = {}
                if "binary" in streams:
                    builds = {side: digest(["fixture build", fixture, side]) for side in SIDES}
                    assigned["builds"] = builds
                assignments["assignments"].append(assigned)
                for index, (side, frames) in enumerate(zip(SIDES, (original, reconstruction), strict=True)):
                    journals[side]["replays"].append({
                        "assignment_id": identity, "reset": resets[side], "terminal": "completed",
                        "occurrences": list(entries(frames, tape, streams, builds.get(side), extent=10 * index)),
                    })
        return tuple(json.loads(canonical_s(document)) for document in (assignments, *journals.values()))

    def command(self, *args, origin="fixture"):
        output = subprocess.run([sys.executable, "-B", "-m", "game.qualify", "--origin", origin,
                                 "--require-modality", *args], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(3, output.returncode, output.stderr)
        self.assertEqual("", output.stderr)
        report = json.loads(output.stdout)["modality"]
        self.assertEqual("D4_REDUCER", report["reducer"])
        self.assertFalse(report["promotion"])
        self.assertEqual(["AUSENTE"] * 3, [report[key] for key in ("G15", "heldout_scoring", "medicion_gain")])
        return report

    def qualify(self, bundle=None, *, corrupt=None, missing=None, swap_journals=False):
        assignment, original, reconstruction = self.fixture() if bundle is None else bundle
        assignment_pin = digest(assignment)
        for journal in (original, reconstruction):
            journal.setdefault("assignment_sha256", assignment_pin)
        if swap_journals:
            original, reconstruction = reconstruction, original
        opts = ["--modality-canary", CANARY]
        with TemporaryDirectory(dir=HERE) as scratch:
            for name, document in (("assignment", assignment), ("original", original),
                                   ("reconstruction", reconstruction)):
                path = Path(scratch) / f"{name}.json"
                if name != missing:
                    raw = canonical_s(document)
                    path.write_bytes(raw + (b"\n" if name == corrupt else b""))
                opts.extend((f"--modality-{name}", str(path), f"--modality-{name}-sha256", digest(document)))
            return self.command(*opts)

    @staticmethod
    def row(document, key, arm):
        identity = "/".join((key[3], key[4], arm))
        rows = document["replays"] if "replays" in document else document["assignments"]
        return next(row for row in rows if row["assignment_id"] == identity)

    @staticmethod
    def case(report, key, arm):
        identity = "/".join((key[3], key[4], arm))
        return next(row for row in report["arms"][arm]["cases"] if row["assignment_id"] == identity)

    def assert_complete_match(self, report):
        self.assertEqual(("fixture", "PASS"), (report["origin"], report["status"]))
        self.assertEqual(set(ARM_STREAMS), report["arms"].keys())
        self.assertEqual(3, len(set(report["input_sha256"].values())))
        self.assertEqual(dict.fromkeys(SIDES, "reopened"), report["journal_readback"])
        for arm, streams in ARM_STREAMS.items():
            scope = report["arms"][arm]
            self.assertEqual(set(streams), {"vision", "binary"}.intersection(scope["allowed_inputs"]))
            self.assertEqual((7, 36, 36), (scope["assigned"], scope["scheduled_occurrences"],
                                           scope["verified_prefix_occurrences"]))
            self.assertEqual({"match": 7}, scope["verdict_counts"])
            self.assertEqual({side: {"completed": 7} for side in SIDES}, scope["terminal_counts"])
            for case in scope["cases"]:
                self.assertIsNone(case["first_divergence"])
                self.assertNotEqual(case["resets"]["original"]["namespace"],
                                    case["resets"]["reconstruction"]["namespace"])
                self.assertNotEqual(case["resets"]["original"]["reset_sha256"],
                                    case["resets"]["reconstruction"]["reset_sha256"])

    def test_matches_all_armed_public_fixtures(self):
        self.assert_complete_match(self.qualify())

    def test_matching_pair_uses_independently_reopened_public_schedule(self):
        evidence = require_public_evidence_root()
        schedule, _ = reopen_schedule(evidence / "replan/rf-v-fixture-prep", evidence / "seed/visual", origin="fixture")
        self.assert_complete_match(self.qualify(self.fixture(schedule)))

    def test_identical_pixels_do_not_hide_a_shifted_pts(self):
        bundle = self.fixture()
        arm = "vision-only"
        rows = self.row(bundle[2], CROSS, arm)["occurrences"]
        first, repeated = [rows[index]["vision"] for index in (1, 3)]
        self.assertEqual(first["rgb_sha256"], repeated["rgb_sha256"])
        self.assertNotEqual(first["presentation"]["pts_ticks"], repeated["presentation"]["pts_ticks"])
        repeated["presentation"] = repeated["presentation"] | {"pts_ticks": 61}
        report = self.qualify(bundle)
        case = self.case(report, CROSS, arm)
        issue = case["first_divergence"]
        self.assertEqual(("FAIL", 3, 3, "presentation.pts_ticks", 60, 61, "reconstruction"),
                         (report["status"], case["verified_prefix_occurrences"], issue["tick"], issue["field"],
                          issue["expected"], issue["observed"], issue["side"]))
        self.assertEqual(3, issue["scheduled_presentation"]["frame_index"])
        self.assertEqual({"match": 7}, report["arms"]["binary-only"]["verdict_counts"])

    def test_same_position_widget_replacement_is_an_identity_divergence(self):
        bundle = self.fixture()
        arm = "vision-only"
        row = self.row(bundle[2], WIDE, arm)["occurrences"][2]["vision"]
        row["widget"] = row["widget"] | {"id": "replacement-at-same-bounds"}
        case = self.case(self.qualify(bundle), WIDE, arm)
        issue = case["first_divergence"]
        self.assertEqual((2, "vision.widget.id", "public-widget", "replacement-at-same-bounds"),
                         (issue["tick"], issue["field"], issue["expected"], issue["observed"]))
        self.assertEqual(120, issue["scheduled_presentation"]["pts_ticks"])

    def test_both_sides_omitting_a_wender_action_violates_the_frozen_tape(self):
        bundle = self.fixture()
        arm = "binary-only"
        for journal in bundle[1:]:
            self.row(journal, WIDE, arm)["occurrences"][2]["actions"] = []
        issue = self.case(self.qualify(bundle), WIDE, arm)["first_divergence"]
        self.assertEqual((2, 2, "wender_action", "original", None),
                         (issue["tick"], issue["step"], issue["field"], issue["side"], issue["observed"]))
        self.assertNotIn("scheduled_presentation", issue)

    def test_original_tape_check_requires_ordered_occurrences(self):
        assignment, original, _ = self.fixture()
        for arm in ARM_STREAMS:
            with self.subTest(arm=arm):
                assigned = self.row(assignment, CROSS, arm)
                replay = self.row(original, CROSS, arm)
                self.assertIsNone(modality._original_tape_difference(assigned, replay))

                occurrences = replay["occurrences"]
                reordered = {**replay, "occurrences": [occurrences[1], occurrences[0], *occurrences[2:]]}
                truncated = {**replay, "occurrences": occurrences[:-1]}
                self.assertEqual(
                    {"field": "tick", "expected": 0, "observed": 1, "side": "original"},
                    modality._original_tape_difference(assigned, reordered))
                self.assertEqual(
                    {"field": "tick", "expected": occurrences[-1]["tick"], "observed": None, "side": "original"},
                    modality._original_tape_difference(assigned, truncated))

    def test_binary_timing_and_effect_compare_by_first_tick(self):
        bundle = self.fixture()
        arm = "binary-only"
        rows = self.row(bundle[2], CROSS, arm)["occurrences"]
        rows[3]["binary"]["effect_sha256"] = digest("different effect")
        effect = self.case(self.qualify(deepcopy(bundle)), CROSS, arm)["first_divergence"]
        self.assertEqual((3, "binary.effect_sha256", digest("different effect")),
                         (effect["tick"], effect["field"], effect["observed"]))
        rows[2]["event_t_us"] += 1
        time = self.case(self.qualify(bundle), CROSS, arm)["first_divergence"]
        self.assertEqual((2, "event_t_us", 2000, 2001),
                         (time["tick"], time["field"], time["expected"], time["observed"]))

    def test_earliest_same_build_conflict_survives_equal_replays(self):
        bundle = self.fixture()
        arm = "joined"
        opposed = digest("contrary binary effect")
        for journal in bundle[1:]:
            self.row(journal, CROSS, arm)["occurrences"][1]["binary"]["effect_sha256"] = opposed
        report = self.qualify(bundle)
        issue = self.case(report, CROSS, arm)["first_divergence"]
        self.assertEqual((1, "same_build_effect_conflict", "original", opposed),
                         (issue["tick"], issue["field"], issue["side"], issue["observed"]))
        self.assertEqual(self.row(bundle[0], CROSS, arm)["builds"]["original"], issue["binary_evidence"]["build_sha256"])
        self.assertEqual({"match": 7}, report["arms"]["vision-only"]["verdict_counts"])
        self.assertEqual({"match": 7}, report["arms"]["binary-only"]["verdict_counts"])

    def test_missing_repeated_occurrence_on_both_sides_keeps_the_denominator(self):
        bundle = self.fixture()
        arm = "joined"
        for journal in bundle[1:]:
            self.row(journal, CROSS, arm)["occurrences"].pop(3)
        report = self.qualify(bundle)
        issue = self.case(report, CROSS, arm)["first_divergence"]
        self.assertEqual((3, "missing_occurrence", 60),
                         (issue["tick"], issue["field"], issue["scheduled_presentation"]["pts_ticks"]))
        self.assertEqual(list(SIDES), issue["missing_sides"])
        self.assertEqual(36, report["arms"][arm]["scheduled_occurrences"])

    def test_every_assigned_terminal_survives_unknown_cancellation_and_missing_replay(self):
        bundle = self.fixture()
        for arm in ARM_STREAMS:
            original = self.row(bundle[1], CROSS, arm)
            original["terminal"] = "unknown"
            original["occurrences"] = original["occurrences"][:2]
            self.row(bundle[2], CROSS, arm)["terminal"] = "cancelled"
            missing = self.row(bundle[2], WIDE, arm)
            bundle[2]["replays"].remove(missing)
        report = self.qualify(bundle)
        self.assertEqual("INCOMPLETE", report["status"])
        for arm in ARM_STREAMS:
            scope = report["arms"][arm]
            self.assertEqual((7, 36, {"match": 5, "abstain": 2}),
                             (scope["assigned"], scope["scheduled_occurrences"], scope["verdict_counts"]))
            self.assertEqual({"original": {"completed": 6, "unknown": 1},
                              "reconstruction": {"completed": 5, "cancelled": 1, "missing_replay": 1}},
                             scope["terminal_counts"])
            issue = self.case(report, WIDE, arm)["first_divergence"]
            self.assertEqual((0, "missing_replay", ["reconstruction"]),
                             (issue["tick"], issue["field"], issue["missing_sides"]))

    def test_missing_entire_journal_keeps_all_assigned_terminals(self):
        report = self.qualify(missing="reconstruction")
        self.assertEqual(("INCOMPLETE", {"original": "reopened", "reconstruction": "AUSENTE"}),
                         (report["status"], report["journal_readback"]))
        for scope in report["arms"].values():
            self.assertEqual((7, 36, 0, {"abstain": 7}),
                             (scope["assigned"], scope["scheduled_occurrences"],
                              scope["verified_prefix_occurrences"], scope["verdict_counts"]))
            self.assertEqual({"missing_replay": 7}, scope["terminal_counts"]["reconstruction"])

    def test_unimodal_arms_reopen_with_only_their_allowed_inputs(self):
        for arm in ("vision-only", "binary-only"):
            with self.subTest(arm=arm):
                bundle = self.fixture()
                bundle[0]["assignments"] = [self.row(bundle[0], WIDE, arm)]
                for journal in bundle[1:]:
                    journal["replays"] = [self.row(journal, WIDE, arm)]
                report = self.qualify(bundle)
                self.assertEqual("PASS", report["status"])
                self.assertEqual({arm}, report["arms"].keys())
                self.assertEqual({"match": 1}, report["arms"][arm]["verdict_counts"])

    def test_refuses_build_access_in_vision_only(self):
        bundle = self.fixture()
        row = self.row(bundle[2], WIDE, "vision-only")["occurrences"][0]
        row["vision"]["build_sha256"] = digest("build access")
        report = self.qualify(bundle)
        self.assertEqual("FAIL", report["status"])
        self.assertIn("vision evidence: unexpected fields build_sha256", report["reason"])

    def test_refuses_frames_in_binary_only(self):
        bundle = self.fixture()
        row = self.row(bundle[1], CROSS, "binary-only")["occurrences"][0]
        row["vision"] = self.row(bundle[1], CROSS, "vision-only")["occurrences"][0]["vision"]
        report = self.qualify(bundle)
        self.assertEqual("FAIL", report["status"])
        self.assertIn("binary-only original occurrence: unexpected fields vision", report["reason"])

    def test_refuses_prediction_with_explicit_truth_or_canary_in_an_allowed_field(self):
        for field, leaked in (("truth", "disallowed oracle contents"), ("id", "derived output " + CANARY)):
            with self.subTest(field=field):
                bundle = self.fixture()
                original = self.row(bundle[2], WIDE, "vision-only")["occurrences"][0]
                original["vision"]["widget"] = original["vision"]["widget"] | {field: leaked}
                report = self.qualify(bundle)
                self.assertEqual("FAIL", report["status"])
                self.assertIn("unexpected fields truth" if field == "truth" else "truth canary", report["reason"])
                self.assertNotIn(leaked, json.dumps(report))

    def test_refuses_changed_pins_wrong_roles_and_stale_manifest(self):
        report = self.qualify(corrupt="assignment")
        self.assertEqual("pinned public fixture digest mismatch", report["reason"])
        report = self.qualify(swap_journals=True)
        self.assertIn("original journal does not bind", report["reason"])
        bundle = self.fixture()
        bundle[2]["assignment_sha256"] = digest("prior manifest")
        report = self.qualify(bundle)
        self.assertIn("reconstruction journal does not bind", report["reason"])

    def test_refuses_reused_resets_and_foreign_build_evidence(self):
        bundle = self.fixture()
        resets = self.row(bundle[0], WIDE, "joined")["resets"]
        resets["reconstruction"] = resets["original"]
        report = self.qualify(bundle)
        self.assertIn("independent resets and namespaces required", report["reason"])
        bundle = self.fixture()
        self.row(bundle[2], WIDE, "joined")["occurrences"][0]["binary"]["build_sha256"] = digest("foreign build")
        report = self.qualify(bundle)
        self.assertIn("binary evidence build does not bind", report["reason"])

    def test_refuses_live_and_heldout_before_opening_files(self):
        poison = ("--modality-assignment", "/dev/null", "--modality-assignment-sha256", "bad")
        live = self.command(*poison, origin="live")
        self.assertEqual("INCOMPLETE", live["status"])
        self.assertIn("LIVE_EXECUTION_PARKED", live["reason"])
        heldout = self.command(*poison, "--phase-verification", "/dev/null")
        self.assertEqual("INCOMPLETE", heldout["status"])
        self.assertIn("held-out custody inputs", heldout["reason"])
