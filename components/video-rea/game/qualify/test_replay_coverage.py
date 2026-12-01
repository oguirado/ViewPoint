# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory.re_factory.kernel import canonical_s, publish, sha256_rea_pin, sha256_strict
from game.qualify.__main__ import main
from game.qualify.measure import compare_observations, qualify_public_replay, readback_v1
from game.qualify.replay_coverage import (
    bind_reference, case_key, occurrence_difference, public_replay_trace, read_replay_input, reopen_schedule,
)
from game.qualify.rules import S3_FIXTURES_SHA256
from game.scene.fixture_inputs import pinned_bytes
from game.scene.tests.public_evidence import require_public_evidence_root

HERE = Path(__file__).resolve().parent
V1 = HERE.parent / "scene/fixture_candidate"
V1_PIN = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"
WRONG_CAMERA_PIN = "96a6acd3f504ed3ad60a569cfefac5ad23050ddf525748840b8a4c9d44ca38b4"
WIDE = ("WIDE", 192, 112, "S2-wide-observations", "public")
CROSS = ("synth_game", 192, 112, "v1-cross-001", "b")
GUI = ("synth_gui", 640, 360, "v1-gui-001", "public")
PAN = ("synth_game", 192, 112, "v1-cam-001", "a")
CUT = ("synth_game", 192, 112, "v1-cam-001", "b")


class ReplayCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence_skip_reason = None
        try:
            evidence = require_public_evidence_root()
        except unittest.SkipTest as error:
            if "RF_V_PUBLIC_EVIDENCE" in os.environ:
                raise ValueError("RF_V_PUBLIC_EVIDENCE is empty") from error
            cls.evidence_skip_reason = str(error)
            return
        cls.prep = evidence / "replan/rf-v-fixture-prep"
        cls.visual = evidence / "seed/visual"
        cls.schedule, _ = reopen_schedule(cls.prep, cls.visual, origin="fixture")
        raw = pinned_bytes(evidence / "seed/adverse", "FIXTURES.json", S3_FIXTURES_SHA256)
        cls.rows = readback_v1(V1, V1_PIN, origin="fixture")
        cls.prediction_report = json.loads((V1 / "predictions.json").read_bytes())
        cls.traces = {case_key(row): public_replay_trace(row) for row in cls.rows}
        cls.adverse = {row["id"]: row for row in json.loads(raw)}

    def setUp(self):
        if self.evidence_skip_reason is not None:
            self.skipTest(self.evidence_skip_reason)

    def qualify(self, *, candidate=None, **overrides):
        args = {"origin": "fixture", "prep": self.prep, "visual": self.visual,
                "replay_reference": self.traces, "replay_candidate": self.traces} | overrides
        if candidate is None:
            return qualify_public_replay(V1, V1_PIN, V1, V1_PIN, **args)
        with TemporaryDirectory(dir=HERE) as scratch:
            directory = Path(scratch) / "candidate"
            pin = self.seal_candidate(directory, {**self.prediction_report, "predictions": candidate})
            return qualify_public_replay(V1, V1_PIN, directory, pin, **args)

    def stratum(self, report, key):
        return next(row for row in report["strata"] if (row["family"], *row["resolution_px"]) == key[:3])

    def case(self, report, key):
        return next(case for case in self.stratum(report, key)["cases"]
                    if (case["case_id"], case["arm"]) == key[3:])

    def assert_failed(self, report, key, field, frame_index, pts_ticks, prefix, *, side="candidate"):
        self.assertEqual("FAIL", report["fixture_status"])
        self.assertEqual(9, sum(row["scheduled"] for row in report["strata"]))
        self.assertEqual(44, sum(row["scheduled_occurrences"] for row in report["strata"]))
        case = self.case(report, key)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual(len(self.traces[key]["states"]), case["scheduled_occurrences"])
        self.assertEqual(prefix, case["verified_prefix_occurrences"])
        self.assertLess(case["verified_prefix_occurrences"], case["scheduled_occurrences"])
        stratum = self.stratum(report, key)
        self.assertLess(stratum["verified_prefix_occurrences"], stratum["scheduled_occurrences"])
        issue = case["replay_failures"][side]
        self.assertEqual((field, frame_index, pts_ticks),
                         (issue["field"], issue["occurrence"]["frame_index"], issue["occurrence"]["pts_ticks"]))
        return case

    def cli(self, *args, origin="fixture"):
        out = StringIO()
        with redirect_stdout(out):
            rc = main(["--origin", origin, "--require-replay", "--v1", str(V1), "--v1-receipt-sha256", V1_PIN,
                       "--public-prep", str(self.prep), "--public-visual", str(self.visual), *args])
        self.assertEqual(3, rc)
        return json.loads(out.getvalue())

    def test_shared_setup_binds_every_trace_to_the_pinned_public_schedule(self):
        self.assertEqual(self.schedule.keys(), self.traces.keys())
        for row in self.rows:
            key = case_key(row)
            with self.subTest(key=key):
                bind_reference(self.schedule[key], row, self.traces[key])

    def test_cli_reopens_each_public_arm_and_repeated_occurrence(self):
        bundle = [{"family": family, "resolution_px": [width, height], "case_id": case_id, "arm": arm,
                   "trace": trace} for (family, width, height, case_id, arm), trace in self.traces.items()]
        with TemporaryDirectory(dir=HERE) as scratch:
            reference, candidate = Path(scratch) / "reference.json", Path(scratch) / "candidate.json"
            for path in (reference, candidate):
                path.write_bytes(canonical_s(bundle))
            args = ("--candidate-v1", str(V1), "--candidate-v1-receipt-sha256", V1_PIN,
                    "--replay-reference", str(reference))
            report = self.cli(*args, "--replay-candidate", str(candidate))
            missing = self.cli(*args)["measurement"]
        self.assert_failed(missing, GUI, "missing_replay", 0, 0, 0)
        measurement = report["measurement"]
        self.assertEqual("PASS", measurement["fixture_status"])
        self.assertTrue(measurement["replay_required"])
        self.assertFalse(measurement["promotion"])
        self.assertEqual(("AUSENTE", "OPEN"), (measurement["calibrated_floor"], measurement["performance_disposition"]))
        self.assertEqual(["Q-REA-4", "Q-REA-6", "Q-REA-7"], measurement["cells"])
        self.assertEqual({"G2", "G3A", "G3B"}, report["gates"].keys())
        self.assertTrue(all(gate["status"] == "INCOMPLETE" for gate in report["gates"].values()))
        self.assertEqual("804d30018a39ca449539aacc8fe4c974591b88e2567e0105eb29389ffba22d23",
                         measurement["public_schedule"]["sha256"])
        self.assertEqual({("WIDE", 192, 112): (1, 4), ("synth_game", 192, 112): (6, 32),
                          ("synth_gui", 640, 360): (2, 8)},
                         {(row["family"], *row["resolution_px"]): (row["oracle_verified"], row["verified_prefix_occurrences"])
                          for row in measurement["strata"]})
        for stratum in measurement["strata"]:
            self.assertEqual(stratum["scheduled_occurrences"], stratum["verified_prefix_occurrences"])
        for key, trace in self.traces.items():
            case = self.case(measurement, key)
            self.assertEqual(len(trace["states"]), case["scheduled_occurrences"])
            self.assertEqual(case["scheduled_occurrences"], case["verified_prefix_occurrences"])
            self.assertIsNone(case["first_replay_divergence"])
        first, repeat = (self.traces[GUI]["states"][i]["occurrence"] for i in (0, 1))
        self.assertEqual(first["rgb_sha256"], repeat["rgb_sha256"])
        self.assertEqual((0, 40), (first["pts_ticks"], repeat["pts_ticks"]))

    def test_camera_inventory_reopens_sealed_candidate_and_bounds_prefix(self):
        original = json.loads((V1 / "predictions.json").read_bytes())
        traces = [{"family": family, "resolution_px": [width, height], "case_id": case_id, "arm": arm,
                   "trace": trace} for (family, width, height, case_id, arm), trace in self.traces.items()]
        with TemporaryDirectory(dir=HERE) as scratch:
            scratch = Path(scratch)
            replay = scratch / "replay.json"
            replay.write_bytes(canonical_s(traces))
            replay_options = ("--replay-reference", str(replay), "--replay-candidate", str(replay))
            accepted = self.cli("--candidate-v1", str(V1), "--candidate-v1-receipt-sha256", V1_PIN,
                                *replay_options)["measurement"]
            self.assertEqual("PASS", accepted["fixture_status"])
            self.assertFalse(accepted["promotion"])
            self.assertEqual("804d30018a39ca449539aacc8fe4c974591b88e2567e0105eb29389ffba22d23",
                             accepted["public_schedule"]["sha256"])
            for key in (PAN, CUT):
                case = self.case(accepted, key)
                self.assertTrue(case["oracle_verified"])
                self.assertEqual(6, case["verified_prefix_occurrences"])

            for field, key, tick in (("camera_offset_px", PAN, 0),
                                     ("camera_shot_boundary", CUT, 4),
                                     ("camera_degraded", CUT, 5),
                                     ("camera_tile_witnesses", PAN, 5)):
                with self.subTest(field=field):
                    candidate = deepcopy(original)
                    row = next(row for row in candidate["predictions"] if case_key(row) == key)
                    shots = row["scene"]["shots"]
                    if field == "camera_offset_px":
                        shots[0]["level_map"]["camera_samples"][0]["offset_px"][0] += 1
                    elif field == "camera_shot_boundary":
                        shots[1]["start_reason"] = "hud_transition"
                    elif field == "camera_degraded":
                        del shots[1]["observations"][1]["degraded"]
                    else:
                        witness = next(item for item in shots[0]["tile_witnesses"] if item["frame_index"] == tick)
                        witness["column"] += 1

                    options = self.candidate_options(scratch / field, candidate)
                    if field == "camera_offset_px":
                        self.assertEqual(WRONG_CAMERA_PIN, options[-1])
                        with self.assertRaisesRegex(ValueError, "fixture pin mismatch: receipt.json"):
                            self.cli(*options[:-1], V1_PIN, *replay_options)
                    result = self.cli(*options, *replay_options)["measurement"]
                    self.assertEqual("FAIL", result["fixture_status"])
                    self.assertFalse(result["promotion"])
                    self.assertEqual(accepted["public_schedule"], result["public_schedule"])
                    case = self.case(result, key)
                    self.assertFalse(case["oracle_verified"])
                    self.assertEqual(["camera_inventory"], case["failed_guards"])
                    self.assertEqual({}, case["replay_failures"])
                    self.assertEqual(tick, case["verified_prefix_occurrences"])
                    issue = case["first_observation_divergence"]
                    self.assertEqual((field, tick, tick, tick * 40),
                                     (issue["field"], issue["tick"], issue["occurrence"]["frame_index"],
                                      issue["occurrence"]["pts_ticks"]))
                    stratum = self.stratum(result, key)
                    self.assertEqual((6, 5, 32, 26 + tick),
                                     (stratum["scheduled"], stratum["oracle_verified"],
                                      stratum["scheduled_occurrences"], stratum["verified_prefix_occurrences"]))
                    if field == "camera_offset_px":
                        payload = Path(options[1]) / "predictions.json"
                        payload.write_bytes(payload.read_bytes() + b"\n")
                        with self.assertRaisesRegex(ValueError, "fixture pin mismatch: predictions.json"):
                            self.cli(*options, *replay_options)

    def test_camera_prefix_survives_late_shot_split_and_unscheduled_witnesses(self):
        for defect, field, tick in (("split", "camera_shot_boundary", 5),
                                    ("moved_witness", "camera_tile_witnesses", 5),
                                    ("extra_witness", "camera_tile_witnesses", 6)):
            with self.subTest(defect=defect):
                rows = deepcopy(self.rows)
                row = next(row for row in rows if case_key(row) == PAN)
                shots = row["scene"]["shots"]
                shot = shots[0]
                witnesses = shot["tile_witnesses"]
                last_frame = shot["observations"][-1]["frame_index"]
                if defect == "split":
                    observation = shot["observations"].pop()
                    sample = shot["level_map"]["camera_samples"].pop()
                    shots.append({**shot, "start_reason": None, "observations": [observation],
                                  "level_map": {**shot["level_map"], "camera_samples": [sample]},
                                  "tile_witnesses": [w for w in witnesses if w["frame_index"] == last_frame]})
                    shot["tile_witnesses"] = [w for w in witnesses if w["frame_index"] != last_frame]
                else:
                    witness = next(w for w in witnesses if w["frame_index"] == last_frame)
                    if defect == "extra_witness":
                        witness = dict(witness)
                        witnesses.append(witness)
                    witness["frame_index"] = last_frame + 1

                report = self.qualify(candidate=rows)
                self.assertEqual("FAIL", report["fixture_status"])
                self.assertFalse(report["promotion"])
                case = self.case(report, PAN)
                self.assertFalse(case["oracle_verified"])
                self.assertEqual(["camera_inventory"], case["failed_guards"])
                self.assertEqual({}, case["replay_failures"])
                self.assertEqual(tick, case["verified_prefix_occurrences"])
                states = self.traces[PAN]["states"]
                occurrence = states[tick]["occurrence"] if tick < len(states) else None
                self.assertEqual({"tick": tick, "field": field, "occurrence": occurrence},
                                 case["first_observation_divergence"])

    def test_public_entry_point_refuses_bad_candidate_receipts_before_comparing(self):
        args = {"origin": "fixture", "prep": self.prep, "visual": self.visual,
                "replay_reference": self.traces, "replay_candidate": self.traces}
        with patch("game.qualify.measure._compare") as compare:
            with self.assertRaisesRegex(TypeError, "candidate_receipt_sha256"):
                qualify_public_replay(V1, V1_PIN, self.rows, **args)
            compare.assert_not_called()

        for directory, pin, reason in ((V1, None, "V1 prediction receipt pin AUSENTE"),
                                       (V1, WRONG_CAMERA_PIN, "fixture pin mismatch: receipt.json"),
                                       (None, V1_PIN, "V1 candidate prediction directory AUSENTE")):
            with self.subTest(directory=directory, pin=pin), patch("game.qualify.measure._compare") as compare:
                with self.assertRaisesRegex(ValueError, reason):
                    qualify_public_replay(V1, V1_PIN, directory, pin, **args)
                compare.assert_not_called()

    def test_trackless_recording_start_reopens_both_payloads_from_a_sealed_candidate(self):
        original = json.loads((V1 / "predictions.json").read_bytes())
        foreign = next(row for row in original["predictions"] if row["case_id"] == "S2-synth-gui-dev")
        foreign_link = next(event for event in foreign["events"]
                            if event["transition"] == "pointer_moved")["witness"]["recording"]
        with TemporaryDirectory(dir=HERE) as scratch:
            scratch = Path(scratch)
            replay = scratch / "replay.json"
            traces = [{"family": family, "resolution_px": [width, height], "case_id": case_id, "arm": arm,
                       "trace": trace} for (family, width, height, case_id, arm), trace in self.traces.items()]
            replay.write_bytes(canonical_s(traces))
            for defect in (None, "frame", "recording", "both", "foreign_recording", "readdressed_recording",
                           "other_frame_occurrence", "wrong_schema", "wrong_clock_type", "missing_witness"):
                with self.subTest(defect=defect):
                    report = deepcopy(original)
                    row = next(row for row in report["predictions"] if case_key(row) == GUI)
                    event = next(event for event in row["events"] if event["transition"] == "recording_start")
                    self.assertEqual([], row["tracks"])
                    witness = event["witness"]
                    frame = witness["frame"]["sha256"]
                    recording = witness["recording"]["sha256"]
                    if defect == "frame":
                        del row["records"][frame]
                    elif defect == "recording":
                        del row["records"][recording]
                    elif defect == "both":
                        row["records"].clear()
                    elif defect in ("foreign_recording", "readdressed_recording"):
                        digest = foreign_link["sha256"]
                        self.assertNotEqual(recording, digest)
                        if defect == "readdressed_recording":
                            witness["recording"] = foreign_link
                            recording = digest
                        row["records"][recording] = foreign["records"][digest]
                    elif defect == "other_frame_occurrence":
                        pointer = next(event for event in row["events"] if event["transition"] == "pointer_moved")
                        witness["frame"] = pointer["preceding_witness"]["frame"]
                        self.assertNotEqual(frame, witness["frame"]["sha256"])
                    elif defect == "wrong_schema":
                        payload = {**row["records"][frame], "schema": "rea.video_source/v1"}
                        digest = sha256_rea_pin(payload).sha256
                        witness["frame"] = {"schema": payload["schema"], "sha256": digest}
                        row["records"][digest] = payload
                    elif defect == "wrong_clock_type":
                        self.assertEqual(0, witness["clock"]["geometry_epoch"])
                        witness["clock"]["geometry_epoch"] = False
                    elif defect == "missing_witness":
                        del event["witness"]

                    options = self.candidate_options(scratch / (defect or "nominal"), report)
                    if defect:
                        self.assertNotEqual(V1_PIN, options[-1])
                    result = self.cli(*options, "--replay-reference", str(replay), "--replay-candidate", str(replay))
                    measurement = result["measurement"]
                    case = self.case(measurement, GUI)
                    self.assertFalse(measurement["promotion"])
                    self.assertEqual(V1_PIN, measurement["public_schedule"]["v1_receipt_sha256"])
                    self.assertEqual({}, case["replay_failures"])
                    if defect is None:
                        self.assertEqual("PASS", measurement["fixture_status"])
                        self.assertTrue(case["oracle_verified"])
                        self.assertIsNone(case["first_event_witness_divergence"])
                        continue
                    self.assertEqual("FAIL", measurement["fixture_status"])
                    self.assertFalse(case["oracle_verified"])
                    stratum = self.stratum(measurement, GUI)
                    self.assertEqual((2, 1, 8, 3), (stratum["scheduled"], stratum["oracle_verified"],
                                                   stratum["scheduled_occurrences"], stratum["verified_prefix_occurrences"]))
                    self.assert_event_witness_failure(case, event_index=0, transition="recording_start", tick=0)

    def assert_event_witness_failure(self, case, *, event_index, transition, tick):
        self.assertIn("event_witness", case["failed_guards"])
        issue = case["first_event_witness_divergence"]
        self.assertEqual({"tick": tick, "field": "event_witness", "event_index": event_index,
                          "transition": transition, "occurrence": self.traces[GUI]["states"][tick]["occurrence"]}, issue)
        self.assertEqual(issue, case["first_observation_divergence"])
        self.assertEqual(tick, case["verified_prefix_occurrences"])

    def test_event_witness_failure_uses_the_earliest_scheduled_event(self):
        rows = deepcopy(self.rows)
        row = next(row for row in rows if case_key(row) == GUI)
        start, earlier, later = row["events"]
        row["events"] = [start, later, earlier]
        for event in (earlier, later):
            del row["records"][event["witness"]["frame"]["sha256"]]
        self.assertEqual(self.traces[GUI], public_replay_trace(row))
        report = self.qualify(candidate=rows)
        self.assertEqual("FAIL", report["fixture_status"])
        self.assert_event_witness_failure(self.case(report, GUI), event_index=2, transition="pointer_moved", tick=2)

    def test_event_witness_failure_also_reopens_the_preceding_frame(self):
        rows = deepcopy(self.rows)
        row = next(row for row in rows if case_key(row) == GUI)
        event = next(event for event in row["events"] if event["transition"] == "pointer_moved")
        del row["records"][event["preceding_witness"]["frame"]["sha256"]]
        self.assertEqual(self.traces[GUI], public_replay_trace(row))
        report = self.qualify(candidate=rows)
        self.assertEqual("FAIL", report["fixture_status"])
        case = self.case(report, GUI)
        self.assert_event_witness_failure(case, event_index=1, transition="pointer_moved", tick=2)
        ordinary = self.case(compare_observations(self.rows, rows, origin="fixture"), GUI)
        self.assertFalse(ordinary["oracle_verified"])
        self.assertEqual(case["first_event_witness_divergence"], ordinary["first_event_witness_divergence"])

    def test_sealed_late_witness_failure_preserves_earlier_observation_divergence(self):
        states = self.traces[CROSS]["states"]
        for early, late in ((True, False), (False, True), (True, True)):
            with self.subTest(early=early, late=late):
                rows = deepcopy(self.rows)
                row = next(row for row in rows if case_key(row) == CROSS)
                if early:
                    row["occurrences"][0]["degraded"] = ["early-observation-change"]
                last_event = row["events"][-1]
                if late:
                    del last_event["witness"]

                report = self.qualify(candidate=rows)
                case = self.case(report, CROSS)
                self.assertEqual("FAIL", report["fixture_status"])
                self.assertFalse(case["oracle_verified"])
                self.assertEqual({}, case["replay_failures"])
                self.assertEqual(5, case["scheduled_occurrences"])
                witness_issue = case["first_event_witness_divergence"]
                if late:
                    self.assertIn("event_witness", case["failed_guards"])
                    self.assertEqual({"tick": 4, "field": "event_witness", "event_index": 8,
                                      "transition": "mark_moved", "occurrence": states[4]["occurrence"]},
                                     witness_issue)
                else:
                    self.assertIsNone(witness_issue)
                if early:
                    self.assertIn("occurrences", case["failed_guards"])
                    first = states[0]["occurrence"]
                    self.assertEqual({"tick": 0, "field": "observations", "occurrence": first,
                                      "observed_occurrence": first}, case["first_observation_divergence"])
                    self.assertEqual(0, case["verified_prefix_occurrences"])
                else:
                    self.assertEqual(witness_issue, case["first_observation_divergence"])
                    self.assertEqual(4, case["verified_prefix_occurrences"])

    def test_original_combined_candidate_bounds_prefix_after_receipt_readback(self):
        prediction_report = deepcopy(self.prediction_report)
        row = next(row for row in prediction_report["predictions"] if case_key(row) == CROSS)
        row["occurrences"][0]["degraded"].append("changed fixture observation")
        del row["events"][-1]["witness"]

        receipt_pin = "a201be31ccfd8d16db4b6e65d77ca90c4a9ab1a14d298e16fd00ac2faf9f5019"
        predictions_pin = "ec23f1aec2163b306a0955091517c5aa007d7714fed28f16996666bf3c3d5dc7"
        with TemporaryDirectory(dir=HERE) as scratch:
            directory = Path(scratch) / "candidate"
            self.seal_candidate(directory, prediction_report)
            self.assertEqual(receipt_pin, sha256((directory / "receipt.json").read_bytes()).hexdigest())
            self.assertEqual(predictions_pin, sha256((directory / "predictions.json").read_bytes()).hexdigest())
            report = qualify_public_replay(V1, V1_PIN, directory, receipt_pin, origin="fixture",
                                           prep=self.prep, visual=self.visual, replay_reference=self.traces,
                                           replay_candidate=self.traces)

        self.assertEqual("FAIL", report["fixture_status"])
        case = self.case(report, CROSS)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual(5, case["scheduled_occurrences"])
        states = self.traces[CROSS]["states"]
        first = states[0]["occurrence"]
        self.assertEqual({"field": "observations", "tick": 0, "occurrence": first, "observed_occurrence": first},
                         case["first_observation_divergence"])
        self.assertEqual(0, case["verified_prefix_occurrences"])
        self.assertIn("event_witness", case["failed_guards"])
        self.assertEqual({"field": "event_witness", "tick": 4, "event_index": 8, "transition": "mark_moved",
                          "occurrence": states[4]["occurrence"]}, case["first_event_witness_divergence"])

    def test_missing_replay_case_on_one_or_both_sides(self):
        partial = {key: trace for key, trace in self.traces.items() if key != WIDE}
        for reference, sides in ((self.traces, {"candidate"}), (partial, {"reference", "candidate"})):
            with self.subTest(sides=sides):
                report = self.qualify(replay_reference=reference, replay_candidate=partial)
                case = self.assert_failed(report, WIDE, "missing_replay", 0, 0, 0)
                self.assertEqual(sides, case["replay_failures"].keys())
                self.assertEqual(["missing_replay"], case["failed_guards"])
        empty = self.qualify(replay_reference=None, replay_candidate=None)
        self.assertEqual(9, sum(row["scheduled"] for row in empty["strata"]))
        self.assertEqual(0, sum(row["oracle_verified"] for row in empty["strata"]))

    def test_both_traces_omit_a_repeated_occurrence_and_rehash(self):
        partial = deepcopy(self.traces)
        trace = partial[GUI]
        trace["states"].pop(1)
        for tick, state in enumerate(trace["states"]):
            state["tick"] = tick
        trace["state_digests"] = [sha256_strict(state).sha256 for state in trace["states"]]
        report = self.qualify(replay_reference=partial, replay_candidate=partial)
        case = self.assert_failed(report, GUI, "missing_occurrence", 1, 40, 1)
        self.assertEqual(4, self.stratum(report, GUI)["verified_prefix_occurrences"])
        self.assertEqual({"candidate", "reference"}, case["replay_failures"].keys())
        self.assertEqual(2, case["first_replay_divergence"]["observed_occurrence"]["frame_index"])

    def test_shifted_sparse_pts_on_both_sides(self):
        rows = deepcopy(self.rows)
        changed = next(row for row in rows if case_key(row) == WIDE)
        changed["occurrences"][-1]["pts_ticks"] += 1
        traces = self.traces | {WIDE: public_replay_trace(changed)}
        report = self.qualify(candidate=rows, replay_reference=traces, replay_candidate=traces)
        case = self.assert_failed(report, WIDE, "pts_ticks", 9, 340, 3)
        self.assertEqual(3, self.stratum(report, WIDE)["verified_prefix_occurrences"])
        self.assertEqual(341, case["first_replay_divergence"]["observed_occurrence"]["pts_ticks"])
        self.assertEqual("pts_ticks", case["first_observation_divergence"]["field"])

    def test_verified_prefix_uses_pinned_order_with_pts_diagnostics(self):
        rows = deepcopy(self.rows)
        observation = next(row for row in rows if case_key(row) == WIDE)
        replay = deepcopy(observation)
        observation["occurrences"][1]["pts_ticks"] += 1
        replay["occurrences"][-1]["pts_ticks"] += 1
        traces = self.traces | {WIDE: public_replay_trace(replay)}

        def report_pts_tick(expected, supplied):
            issue = occurrence_difference(expected, supplied)
            if issue is not None:
                issue["tick"] = issue["occurrence"]["pts_ticks"]
            return issue

        with patch("game.qualify.measure.occurrence_difference", side_effect=report_pts_tick):
            report = self.qualify(candidate=rows, replay_candidate=traces)
        case = self.assert_failed(report, WIDE, "pts_ticks", 9, 340, 1)
        self.assertEqual(340, case["first_replay_divergence"]["tick"])
        self.assertEqual(observation["occurrences"][1]["pts_ticks"] - 1,
                         case["first_observation_divergence"]["tick"])
        self.assertEqual(1, self.stratum(report, WIDE)["verified_prefix_occurrences"])

    def test_shifted_pts_in_the_source_manifest_only(self):
        rows = deepcopy(self.rows)
        changed = next(row for row in rows if case_key(row) == WIDE)
        changed["source_manifest"]["occurrences"][-1][1] += 1
        report = self.qualify(candidate=rows, replay_candidate=self.traces | {WIDE: public_replay_trace(changed)})
        case = self.assert_failed(report, WIDE, "source_occurrence", 9, 340, 3)
        self.assertEqual("source_occurrence", case["first_observation_divergence"]["field"])

    def test_earlier_event_survives_later_event_order_failure(self):
        for ticks in ((1,), (1, 3, 2)):
            with self.subTest(ticks=ticks):
                trace = self.traces[GUI] | {
                    "events": [{"tick": tick, "kind": "unexpected", "entity": "fixture"} for tick in ticks],
                }
                offers = self.traces | {GUI: trace}
                ordinary = compare_observations(self.rows, self.rows, origin="fixture",
                                                replay_reference=self.traces, replay_candidate=offers)
                case = self.case(ordinary, GUI)
                self.assertFalse(case["oracle_verified"])
                self.assertEqual({"tick": 1, "field": "event"}, case["first_replay_divergence"])

                report = self.qualify(replay_candidate=offers)
                case = self.assert_failed(report, GUI, "event", 1, 40, 1)
                self.assertEqual(1, case["first_replay_divergence"]["tick"])
                self.assertIsNone(case["first_observation_divergence"])

    def test_earlier_state_survives_later_event_order_failure(self):
        trace = deepcopy(self.traces[GUI])
        trace["states"][1]["observations"] = sha256_strict([]).sha256
        trace["state_digests"][1] = sha256_strict(trace["states"][1]).sha256
        trace["events"] = [{"tick": tick, "kind": "unexpected", "entity": "fixture"} for tick in (3, 2)]
        offers = self.traces | {GUI: trace}
        ordinary = compare_observations(self.rows, self.rows, origin="fixture",
                                        replay_reference=self.traces, replay_candidate=offers)
        case = self.case(ordinary, GUI)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual({"tick": 1, "field": "state"}, case["first_replay_divergence"])

        report = self.qualify(replay_candidate=offers)
        self.assert_failed(report, GUI, "observations", 1, 40, 1)

    def test_identical_unordered_traces_fail_from_the_backdated_event(self):
        trace = self.traces[GUI] | {
            "events": [{"tick": tick, "kind": "unexpected", "entity": "fixture"} for tick in (3, 2)],
        }
        traces = self.traces | {GUI: trace}
        ordinary = compare_observations(self.rows, self.rows, origin="fixture",
                                        replay_reference=traces, replay_candidate=deepcopy(traces))
        case = self.case(ordinary, GUI)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual({"tick": 2, "field": "event_order"}, case["first_replay_divergence"])

        report = self.qualify(replay_reference=traces, replay_candidate=traces)
        case = self.assert_failed(report, GUI, "event_order", 2, 80, 2)
        self.assertEqual({"reference", "candidate"}, case["replay_failures"].keys())
        self.assertTrue(all(issue["tick"] == 2 for issue in case["replay_failures"].values()))

    def assert_gui_replay_divergence(self, trace, tick, field, *, public_field=None):
        offers = self.traces | {GUI: trace}
        ordinary = compare_observations(self.rows, self.rows, origin="fixture",
                                        replay_reference=self.traces, replay_candidate=offers)
        case = self.case(ordinary, GUI)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual({"tick": tick, "field": field}, case["first_replay_divergence"])

        report = self.qualify(replay_candidate=offers)
        self.assertEqual("FAIL", report["fixture_status"])
        case = self.case(report, GUI)
        self.assertFalse(case["oracle_verified"])
        self.assertEqual(tick, case["verified_prefix_occurrences"])
        states = self.traces[GUI]["states"]
        occurrence = states[tick]["occurrence"] if tick < len(states) else None
        issue = case["first_replay_divergence"]
        self.assertEqual((tick, public_field or field, occurrence, "candidate"),
                         (issue["tick"], issue["field"], issue["occurrence"], issue["side"]))

    def test_untyped_event_after_valid_event_bounds_prefix_at_reset(self):
        for malformed in ({"tick": True}, {"tick": False}, {"tick": None}, {"tick": 3.0}, {}, None):
            with self.subTest(event=malformed):
                trace = self.traces[GUI] | {"events": [{"tick": 3}, malformed]}
                self.assert_gui_replay_divergence(trace, 0, "event_order")

    def test_earlier_event_survives_out_of_range_event(self):
        expected = self.traces[GUI]
        trace = expected | {"events": [{"tick": 1}, {"tick": len(expected["states"])}]}
        self.assert_gui_replay_divergence(trace, 1, "event")

    def test_earlier_state_survives_out_of_range_event(self):
        trace = deepcopy(self.traces[GUI])
        trace["states"][1]["observations"] = sha256_strict([]).sha256
        trace["state_digests"][1] = sha256_strict(trace["states"][1]).sha256
        end = len(trace["states"])
        for ticks in ((end,), (end, 2)):
            with self.subTest(ticks=ticks):
                trace["events"] = [{"tick": tick} for tick in ticks]
                self.assert_gui_replay_divergence(trace, 1, "state", public_field="observations")

    def test_out_of_range_event_sets_boundary_and_exposes_backdating(self):
        expected = self.traces[GUI]
        end = len(expected["states"])
        for ticks, fault in (((end,), end), ((3, end + 1, 3), 3)):
            with self.subTest(ticks=ticks):
                trace = expected | {"events": [{"tick": tick} for tick in ticks]}
                self.assert_gui_replay_divergence(trace, fault, "event_order")

    def test_state_checks_precede_event_order_at_same_tick(self):
        for field, key, value in (("tick_coverage", "tick", True),
                                  ("state", "observations", sha256_strict([]).sha256),
                                  ("state_digest", "state_digest", sha256_strict([]).sha256)):
            with self.subTest(field=field):
                trace = deepcopy(self.traces[GUI])
                trace["events"] = [{"tick": 3}, {"tick": 1}]
                if field == "state_digest":
                    trace["state_digests"][1] = value
                else:
                    trace["states"][1][key] = value
                    trace["state_digests"][1] = sha256_strict(trace["states"][1]).sha256
                public_field = "observations" if field == "state" else field
                self.assert_gui_replay_divergence(trace, 1, field, public_field=public_field)

    def test_both_comparison_paths_reject_rehashed_state_type_changes(self):
        def compare(**traces):
            return (compare_observations(self.rows, self.rows, origin="fixture", **traces),
                    self.qualify(**traces))

        valid = {"replay_reference": self.traces, "replay_candidate": deepcopy(self.traces)}
        ordinary, public = compare(**valid)
        self.assertEqual("PASS", public["fixture_status"])
        self.assertEqual(44, sum(row["verified_prefix_occurrences"] for row in public["strata"]))
        for report in (ordinary, public):
            self.assertEqual(9, sum(row["oracle_verified"] for row in report["strata"]))
            self.assertIsNone(self.case(report, GUI)["first_replay_divergence"])

        expected = self.traces[GUI]
        occurrence = expected["states"][1]["occurrence"]
        for field in ("tick_coverage", "state_digest"):
            trace = deepcopy(expected)
            state = trace["states"][1]
            if field == "tick_coverage":
                state["tick"] = True
            else:
                state["occurrence"]["frame_index"] = True
            self.assertEqual(expected["states"][1], state)
            trace["state_digests"][1] = sha256_strict(state).sha256
            self.assertNotEqual(expected["state_digests"][1], trace["state_digests"][1])

            for side in ("candidate", "reference"):
                with self.subTest(field=field, side=side):
                    traces = valid | {f"replay_{side}": self.traces | {GUI: trace}}
                    compared, qualified = compare(**traces)
                    plain_case = self.case(compared, GUI)
                    self.assertFalse(plain_case["oracle_verified"])
                    self.assertEqual({"tick": 1, "field": field}, plain_case["first_replay_divergence"])
                    self.assertEqual(9, sum(row["scheduled"] for row in compared["strata"]))
                    self.assertEqual(8, sum(row["oracle_verified"] for row in compared["strata"]))

                    public_case = self.assert_failed(qualified, GUI, field, 1, 40, 1, side=side)
                    self.assertEqual({side}, public_case["replay_failures"].keys())
                    self.assertEqual({**plain_case["first_replay_divergence"], "side": side,
                                      "occurrence": occurrence, "observed_occurrence": state["occurrence"]},
                                     public_case["first_replay_divergence"])
                    self.assertEqual(public["public_schedule"], qualified["public_schedule"])

    def test_rehashed_equal_valued_types_and_unknown_trace_fields_refuse(self):
        trace = deepcopy(self.traces[GUI])
        trace["states"][1]["occurrence"]["frame_index"] = True
        trace["state_digests"][1] = sha256_strict(trace["states"][1]).sha256
        report = self.qualify(replay_candidate=self.traces | {GUI: trace})
        self.assert_failed(report, GUI, "state_digest", 1, 40, 1)

        trace = self.traces[GUI] | {"world_scale": {"status": "ACCEPTED", "value": 2}}
        report = self.qualify(replay_candidate=self.traces | {GUI: trace})
        self.assert_failed(report, GUI, "invalid_replay", 0, 0, 0)

    def test_crossing_swap_is_bound_to_the_first_changed_trajectory_occurrence(self):
        rows = deepcopy(self.rows)
        changed = next(row for row in rows if case_key(row) == CROSS)
        left, right = (sample for sample in changed["trajectories"] if sample["frame_index"] == 3)
        left["track_id"], right["track_id"] = right["track_id"], left["track_id"]
        report = self.qualify(candidate=rows, replay_candidate=self.traces | {CROSS: public_replay_trace(changed)})
        case = self.assert_failed(report, CROSS, "trajectories", 3, 60, 3)
        self.assertEqual("trajectories", case["first_observation_divergence"]["field"])

    def test_fabricated_scale_is_bound_to_the_first_affected_occurrence(self):
        rows = deepcopy(self.rows)
        changed = next(row for row in rows if case_key(row) == WIDE)
        changed["world_scale"] = {"status": "ACCEPTED", "value": 2}
        traces = self.traces | {WIDE: public_replay_trace(changed)}
        report = self.qualify(candidate=rows, replay_reference=traces, replay_candidate=traces)
        case = self.assert_failed(report, WIDE, "world_scale", 0, 0, 0)
        self.assertIn("unwitnessed_scale", case["failed_guards"])
        self.assertEqual("world_scale", case["first_observation_divergence"]["field"])

    def test_candidate_track_closure_is_required_even_with_identical_replay(self):
        key = (*CROSS[:-1], "a")
        entity = "847004d50737996ded8aa4203cdca74482dfb81628df7e344c55e0089d2314a7"
        for defect in ("missing_entity", "changed_entity", "missing_records"):
            with self.subTest(defect=defect):
                rows = deepcopy(self.rows)
                candidate = next(row for row in rows if case_key(row) == key)
                if defect == "missing_entity":
                    self.assertEqual("rea.game.entity/v1", candidate["records"].pop(entity)["schema"])
                elif defect == "changed_entity":
                    candidate["records"][entity]["schema"] = "rea.game.event/v1"
                else:
                    del candidate["records"]
                self.assertEqual(self.traces[key], public_replay_trace(candidate))
                report = self.qualify(candidate=rows)
                case = self.case(report, key)
                self.assertEqual("FAIL", report["fixture_status"])
                self.assertEqual(8, sum(row["oracle_verified"] for row in report["strata"]))
                self.assertFalse(report["promotion"])
                self.assertFalse(case["oracle_verified"])
                guards = ["records", "event_witness"] if defect == "missing_records" else ["records"]
                self.assertEqual(guards, case["failed_guards"])
                self.assertEqual({}, case["replay_failures"])
                self.assertEqual(0, case["verified_prefix_occurrences"])
                self.assertEqual(guards[-1], case["first_observation_divergence"]["field"])

    def test_s3_conflicting_event_is_rejected_even_with_a_valid_trace_digest(self):
        changed = deepcopy(next(row for row in self.rows if case_key(row) == CROSS))
        event = next(row for row in changed["events"] if row["witness"]["occurrence"]["frame_index"] == 1)
        event["record"]["event_kind"] = self.adverse["S3-AMBIGUOUS-03"]["adverse"]["event_kind"]
        report = self.qualify(replay_candidate=self.traces | {CROSS: public_replay_trace(changed)})
        self.assert_failed(report, CROSS, "events", 1, 20, 1)

    def test_s3_duplicate_and_identical_replay_case_refusals(self):
        with TemporaryDirectory(dir=HERE) as scratch:
            path = Path(scratch) / "scope.json"
            for fixture in ("S3-AMBIGUOUS-04", "S3-CONTAINER-12"):
                for side in ("nominal", "adverse"):
                    with self.subTest(fixture=fixture, side=side):
                        probes = self.adverse[fixture][side]["fixture"]["value_probes"]
                        bundle = [{"family": "synth_game", "resolution_px": [192, 112], "case_id": probe["case_id"],
                                   "arm": "a", "trace": self.traces[CROSS] | {"terminal": probe["kind"]}} for probe in probes]
                        path.write_bytes(canonical_s(bundle))
                        if side == "nominal":
                            self.assertEqual(len(probes), len(read_replay_input(path, origin="fixture")))
                        else:
                            with self.assertRaisesRegex(ValueError, "duplicate public replay case"):
                                read_replay_input(path, origin="fixture")

    def test_truncated_public_schedule_and_substituted_v1_pin_refuse(self):
        from game.scene.fixture_inputs import public_recordings

        def truncated(evidence):
            recordings, seeds = public_recordings(evidence)
            return recordings[:-1], seeds

        with patch("game.scene.fixture_inputs.public_recordings", side_effect=truncated):
            with self.assertRaisesRegex(ValueError, "public case schedule pin mismatch"):
                self.qualify()
        control = self.adverse["S3-DECOY-05"]
        mask = int(control["nominal"]["sha256"][0], 16) ^ int(control["adverse"]["sha256"][0], 16)
        bad_pin = format(int(V1_PIN[0], 16) ^ mask, "x") + V1_PIN[1:]
        with self.assertRaisesRegex(ValueError, "accepted V1 public prediction receipt pin required"):
            qualify_public_replay(V1, bad_pin, V1, V1_PIN, origin="fixture", prep=self.prep, visual=self.visual)

    def seal_candidate(self, directory, report):
        from game.scene.fixture_v1 import _receipt
        from source.records import canonical

        payload = canonical(report)
        receipt = _receipt(sha256(payload).hexdigest(), report["source_pins"], report["implementation_pins"])
        publish(directory, {"predictions.json": payload}, receipt)
        return sha256(canonical_s(receipt)).hexdigest()

    def candidate_options(self, directory, report):
        return "--candidate-v1", str(directory), "--candidate-v1-receipt-sha256", self.seal_candidate(directory, report)

    def test_shared_candidate_seed_refused_through_the_public_fixture_entry_point(self):
        report = json.loads((V1 / "predictions.json").read_bytes())
        report["seed_commitments"]["synth_gui"] = report["seed_commitments"]["WIDE"]
        with TemporaryDirectory(dir=HERE) as scratch:
            options = self.candidate_options(Path(scratch) / "candidate", report)
            with self.assertRaisesRegex(ValueError, "shared fixture seed"):
                self.cli(*options)

    def test_candidate_seed_commitments_must_cover_the_pinned_families(self):
        original = json.loads((V1 / "predictions.json").read_bytes())
        wide = original["seed_commitments"]["WIDE"]
        gui = original["seed_commitments"]["synth_gui"]
        for commitments in ({}, {"WIDE": wide}, {"WIDE": gui, "synth_gui": wide},
                            {"WIDE": wide, "synth_gui": gui, "synth_game": "0" * 64}):
            with self.subTest(commitments=commitments), TemporaryDirectory(dir=HERE) as scratch:
                report = {**original, "seed_commitments": commitments}
                options = self.candidate_options(Path(scratch) / "candidate", report)
                with self.assertRaisesRegex(ValueError, "seed commitments do not match the pinned public fixture"):
                    self.cli(*options)

    def test_live_route_refuses_before_any_replay_or_observation_read(self):
        with patch("game.qualify.__main__.readback_v1", side_effect=AssertionError("entered V1")), \
                patch("game.qualify.__main__.read_replay_input", side_effect=AssertionError("entered replay")):
            report = self.cli("--replay-reference", "/must-not-be-opened", origin="live")
        self.assertNotIn("measurement", report)
        self.assertTrue(all("LIVE_EXECUTION_PARKED" in gate["reason"] for gate in report["gates"].values()))
        with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
            self.qualify(origin="live", prep="/must-not-be-opened")
        with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
            compare_observations(None, None, origin="live")
