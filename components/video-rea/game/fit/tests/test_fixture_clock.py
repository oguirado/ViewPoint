# SPDX-License-Identifier: AGPL-3.0-only
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.fit.clock import Clock, infer_clock
from game.fit.fixture_clock import FixtureOccurrence, TickAnchor, infer_fixture_clock
from game.scene.fixture_inputs import VISUAL_SEAL, _course_raster, _recording, contract_catalog, seed_commitment
from game.scene.fixture_v1 import (LEGACY_PUBLIC_GATES, REPORT_KIND, _receipt, canonical, canonical_s,
                                   observe, verify_prediction_seal)


HERE = Path(__file__).resolve().parent
V1 = HERE.parents[1] / "scene" / "fixture_candidate"
V1_RECEIPT = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"
ORIGIN = "offline_fixture"
CASE = "clock-public"
FOREIGN = "clock-foreign"
ARM = "public"
EXPECTED_CLOCK = Clock(10_000_000, 30_000_000, 2)
OTHER_CLOCK = replace(EXPECTED_CLOCK, step_ns=20_000_000)

# Raw PTS, authored presentation effect, hand-tabulated visible tick, evidence status.
# The 80 ms gap admits 30 ms, spends 20 ms and carries 10 ms through hit-stop.
SCHEDULE = (
    (4, "normal", 0, "observed"),
    (14, "normal", 1, "observed"),
    (14, "normal", 1, "observed"),
    (94, "normal", 3, "observed"),
    (95, "hit_stop", 3, "observed"),
    (105, "shake", None, "occluded"),
    (115, "easing", None, "occluded"),
    (125, "normal", 7, "inferred"),
)
PTS = tuple(row[0] for row in SCHEDULE)
PRESENTATION = tuple(row[1] for row in SCHEDULE)


def seal(destination, cases):
    public = verify_prediction_seal(V1, V1_RECEIPT)
    return _write_seal(destination, {
        "schema": REPORT_KIND,
        "origin": "fixture",
        "promotion": False,
        "source_pins": {"s2_seal_sha256": VISUAL_SEAL},
        "implementation_pins": {},
        "seed_commitments": dict(public["seed_commitments"]),
        "gates": dict(LEGACY_PUBLIC_GATES),
        "heldout_truth": "AUSENTE",
        "predictions": cases,
    })


def _write_seal(destination, report):
    destination.mkdir()
    payload = canonical(report)
    receipt = canonical_s(_receipt(sha256(payload).hexdigest(), report["source_pins"],
                                   report["implementation_pins"]))
    (destination / "predictions.json").write_bytes(payload)
    (destination / "receipt.json").write_bytes(receipt)
    return sha256(receipt).hexdigest()


class FixtureClockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(dir=HERE)
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.destination = cls.root / "public-v1"
        plate = _course_raster(0)
        cls.recordings = {
            case: _recording(case, ARM, "synth_game",
                             ((i, pts, plate, None, None) for i, pts in enumerate(PTS)))
            for case in (CASE, FOREIGN)
        }
        catalog = contract_catalog()
        cls.cases = [observe(recording, catalog, origin=ORIGIN)
                     for recording in cls.recordings.values()]
        cls.receipt_sha256 = seal(cls.destination, cls.cases)

    def occurrence(self, case, index):
        recording = self.recordings[case]
        frame = recording.frames[index]
        return FixtureOccurrence(self.receipt_sha256, recording.case_id, recording.arm,
                                 frame.index, frame.file_sha256, frame.ticks, frame.time_base)

    def anchors(self, case=CASE):
        return {index: TickAnchor(self.occurrence(case, index), tick)
                for index, (_, _, tick, status) in enumerate(SCHEDULE) if status == "observed"}

    def fit(self, **overrides):
        options = {"destination": self.destination, "receipt_sha256": self.receipt_sha256,
                   "case_id": CASE, "arm": ARM, "origin": ORIGIN, "presentation": PRESENTATION,
                   "anchors": self.anchors(), "candidates": [EXPECTED_CLOCK, OTHER_CLOCK]}
        return infer_fixture_clock(**(options | overrides))

    def fit_resealed(self, name, report):
        destination = self.root / name
        receipt_sha256 = _write_seal(destination, report)
        anchors = {
            index: replace(anchor, occurrence=replace(anchor.occurrence, receipt_sha256=receipt_sha256))
            for index, anchor in self.anchors().items()
        }
        return self.fit(destination=destination, receipt_sha256=receipt_sha256, anchors=anchors)

    def test_reopens_the_clock_and_every_occurrence(self):
        report = verify_prediction_seal(self.destination, self.receipt_sha256)
        self.assertEqual({"s2_seal_sha256": VISUAL_SEAL}, report["source_pins"])
        self.assertEqual({"WIDE", "synth_gui"}, report["seed_commitments"].keys())
        self.assertEqual(LEGACY_PUBLIC_GATES, report["gates"])
        self.assertEqual("AUSENTE", report["heldout_truth"])
        self.assertIs(report["promotion"], False)
        clock, rows = self.fit()
        self.assertEqual(clock, EXPECTED_CLOCK)
        expected = [
            {"pts_ticks": pts, "presentation": effect, "tick": tick, "status": status,
             "occurrence": self.occurrence(CASE, index)}
            for index, (pts, effect, tick, status) in enumerate(SCHEDULE)
        ]
        self.assertEqual(rows, expected)
        self.assertEqual(rows[1]["occurrence"].file_sha256, rows[2]["occurrence"].file_sha256)
        self.assertNotEqual(rows[1]["occurrence"], rows[2]["occurrence"])

    def test_reads_the_accepted_v1_fixture(self):
        case_id, arm = "v1-cross-001", "a"
        anchor_rows = (
            (0, 0, "a91edd3316cd00801c1fc323605f5c20db0ae7fcdc77d0dab94c564e9e5359c3"),
            (1, 20, "8e8641020db1de2a878008289a498799242b2a011e601021bb39900308ec1608"),
        )
        anchors = {i: TickAnchor(FixtureOccurrence(V1_RECEIPT, case_id, arm, i, file_sha256,
                                                   pts, Fraction(1, 1000)), i)
                   for i, pts, file_sha256 in anchor_rows}
        expected = Clock(20_000_000, 20_000_000, 1)
        clock, rows = self.fit(destination=V1, receipt_sha256=V1_RECEIPT, case_id=case_id, arm=arm,
                               presentation=("normal",) * 5, anchors=anchors,
                               candidates=[expected, replace(expected, step_ns=30_000_000)])
        self.assertEqual(clock, expected)
        self.assertEqual([0, 1, 2, 3, 4], [row["tick"] for row in rows])
        self.assertEqual([anchor.occurrence for anchor in anchors.values()],
                         [row["occurrence"] for row in rows if row["status"] == "observed"])

    def test_rejects_foreign_case_with_identical_timing_and_pixels(self):
        anchors = self.anchors(FOREIGN)
        foreign_clock, _ = self.fit(case_id=FOREIGN, anchors=anchors)
        self.assertEqual(foreign_clock, EXPECTED_CLOCK)
        self.assertEqual(anchors[1].occurrence.file_sha256, self.anchors()[1].occurrence.file_sha256)
        with self.assertRaisesRegex(ValueError, "anchor does not bind"):
            self.fit(anchors=anchors)

    def test_rejects_swapped_equal_pts_anchors(self):
        anchors = self.anchors()
        anchors[1], anchors[2] = anchors[2], anchors[1]
        clock, _ = infer_clock(PTS, Fraction(1, 1000), PRESENTATION,
                               {index: anchor.tick for index, anchor in anchors.items()},
                               [EXPECTED_CLOCK, OTHER_CLOCK])
        self.assertEqual(clock, EXPECTED_CLOCK)
        with self.assertRaisesRegex(ValueError, "anchor does not bind"):
            self.fit(anchors=anchors)

    def test_rejects_changed_rational_time_base(self):
        anchors = self.anchors()
        occurrence = replace(anchors[1].occurrence, time_base=Fraction(1001, 1_000_000))
        anchors[1] = replace(anchors[1], occurrence=occurrence)
        with self.assertRaisesRegex(ValueError, "anchor does not bind"):
            self.fit(anchors=anchors)

    def test_rejects_changed_raw_pts(self):
        anchors = self.anchors()
        occurrence = replace(anchors[1].occurrence, pts_ticks=PTS[1] + 1)
        anchors[1] = replace(anchors[1], occurrence=occurrence)
        with self.assertRaisesRegex(ValueError, "anchor does not bind"):
            self.fit(anchors=anchors)

    def test_rejects_genuinely_ambiguous_candidates(self):
        alternative = replace(EXPECTED_CLOCK, max_frame_ns=31_000_000)
        clock, expected = self.fit(candidates=[EXPECTED_CLOCK])
        alternative_clock, alternative_rows = self.fit(candidates=[alternative])
        self.assertNotEqual(clock, alternative_clock)
        self.assertEqual(expected, alternative_rows)
        with self.assertRaisesRegex(ValueError, "simulation clock unresolved"):
            self.fit(candidates=[EXPECTED_CLOCK, alternative])

    def test_rejects_unpinned_receipt(self):
        with self.assertRaisesRegex(ValueError, "fixture pin mismatch: receipt.json"):
            self.fit(receipt_sha256="0" * 64)

    def test_rejects_resealed_seed_commitment_substitution(self):
        report = verify_prediction_seal(self.destination, self.receipt_sha256)
        report["seed_commitments"]["WIDE"] = seed_commitment(0)
        with self.assertRaisesRegex(ValueError, "seed commitments do not match the pinned public fixture"):
            self.fit_resealed("changed-seed", report)

    def test_rejects_resealed_g1b_pass(self):
        report = verify_prediction_seal(self.destination, self.receipt_sha256)
        report["gates"]["G1B"] = "PASS"
        with self.assertRaisesRegex(ValueError, "public fixture gate dispositions cannot admit"):
            self.fit_resealed("changed-g1b", report)

    def test_rejects_resealed_occurrence_that_disagrees_with_its_source(self):
        case = deepcopy(self.cases[0])
        row = case["occurrences"][1]
        row["pts_ticks"] = row["clock"]["pts_ticks"] = PTS[1] - 1
        destination = self.root / "changed-spine"
        receipt_sha256 = seal(destination, [case])
        with self.assertRaisesRegex(ValueError, "differs from its source manifest"):
            self.fit(destination=destination, receipt_sha256=receipt_sha256)

    def test_rejects_sparse_spine_with_unknown_intermediate_frames(self):
        with self.assertRaisesRegex(ValueError, "requires a dense occurrence spine from reset"):
            self.fit(destination=V1, receipt_sha256=V1_RECEIPT, case_id="S2-wide-observations")

    def test_refuses_live_before_accessing_fixture_files(self):
        with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED: live gate AUSENTE"):
            self.fit(origin="live", destination=self.root / "absent")
