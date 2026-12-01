# SPDX-License-Identifier: AGPL-3.0-only
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from contracts.ext.verify import canonical_digest
from factory.re_factory.kernel.profiles import sha256_strict
from game.fit.fixture_physics import CALIBRATION_DIR, project_fixture_fit
from game.fit.physics import Fit, PARAMETERS, ruler_bounds
from game.scene.fixture_inputs import contract_catalog
from game.scene.fixture_v1 import verify_prediction_seal


FIT = Path(__file__).resolve().parents[1]
V1 = FIT.parent / "scene" / "fixture_candidate"
V1_PIN = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"
CASE_ID = "v1-gui-001"
ARM = "public"
SELECTED_FRAME = 0
REPEATED_FRAME = 1
OTHER_EPOCH_FRAME = 3
ABSENT = {"status": "AUSENTE", "value": None}


class FixturePhysicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ruler = json.loads((CALIBRATION_DIR / "ruler.json").read_bytes())
        cls.report = verify_prediction_seal(V1, V1_PIN)
        cls.case, = (row for row in cls.report["predictions"]
                     if (row["case_id"], row["arm"]) == (CASE_ID, ARM))
        cls.selected_witness = cls.case["events"][0]["witness"]["occurrence"]

    def project(self, **overrides):
        options = {
            "destination": V1, "receipt_sha256": V1_PIN, "case_id": CASE_ID, "arm": ARM,
            "frame_index": SELECTED_FRAME, "origin": "offline_fixture", "ruler": self.ruler,
            "fit": Fit(dict.fromkeys(PARAMETERS), {}, 0),
            "fit_episodes": [sha256(b"synthetic calibration fit").hexdigest()],
            "held_out_episodes": [sha256(b"synthetic calibration disjoint split").hexdigest()],
            "residuals": [{"metric": "fixture reprojection", "value": 0, "unit": "px"}],
            "clock": None, "intervals": {},
        }
        return project_fixture_fit(**(options | overrides))

    def test_selected_ruler_reopens_bounds_and_occurrence_in_both_contracts(self):
        physics, fit = json.loads(json.dumps(self.project()))
        pin = canonical_digest(physics)
        self.assertEqual({"schema": "rea.game.physics/v1", "sha256": pin}, fit["physics"])
        records = {pin: physics}
        contract_catalog().validate_closure("rea.game.physics_fit/v1", fit, records)
        scale = records[fit["physics"]["sha256"]]["pixel_to_world"]
        # The planted interval is 0.20–0.24 m over 20–25 px.
        self.assertEqual({"value": 0.01, "lower": 0.008, "upper": 0.012,
                          "world_unit": "m", "per": "px",
                          "provenance": self.selected_witness | {"label": "inferred"}}, scale)
        self.assertEqual([self.selected_witness], physics["fit_witnesses"])
        self.assertEqual([{"parameter": "pixel_to_world", "lower": 0.008, "upper": 0.012}],
                         fit["uncertainty"]["bounds"])
        self.assertNotIn("pixel_to_world", fit["uncertainty"]["unresolved"])

    def test_pixel_only_projection_preserves_the_public_scale_absence(self):
        with patch("game.fit.fixture_physics.pinned_bytes",
                   side_effect=AssertionError("pixel-only fit opened the calibration selection")):
            physics, fit = self.project(ruler=None, frame_index=REPEATED_FRAME)
        self.assertEqual({"value": None, "reason": "ruler AUSENTE"}, physics["pixel_to_world"])
        self.assertEqual(REPEATED_FRAME, physics["fit_witnesses"][0]["frame_index"])
        self.assertIn("pixel_to_world", fit["uncertainty"]["unresolved"])
        self.assertFalse(any(row["parameter"] == "pixel_to_world"
                             for row in fit["uncertainty"]["bounds"]))
        reopened = verify_prediction_seal(V1, V1_PIN)
        self.assertEqual(self.report, reopened)
        self.assertTrue(all(case["world_scale"] == ABSENT for case in reopened["predictions"]))

    def test_rejects_replacement_ruler_even_with_a_recomputed_digest(self):
        replacement = self.ruler | {"world_um": [2_000_000, 2_400_000]}
        replacement_pin = sha256_strict(replacement).sha256
        self.assertEqual((Fraction(2, 25), Fraction(3, 25)),
                         ruler_bounds(replacement, replacement_pin,
                                      recording_sha256=self.ruler["recording_sha256"],
                                      geometry_epoch=self.ruler["geometry_epoch"]))
        with self.assertRaisesRegex(ValueError, "unbound or fabricated scale"):
            self.project(ruler=replacement)
        selection = json.loads((CALIBRATION_DIR / "selection.json").read_bytes())
        with TemporaryDirectory(dir=FIT) as directory:
            root = Path(directory)
            (root / "selection.json").write_text(
                json.dumps(selection | {"ruler_sha256": replacement_pin}), encoding="utf-8")
            with patch("game.fit.fixture_physics.CALIBRATION_DIR", root):
                with self.assertRaisesRegex(ValueError, "fixture pin mismatch: selection.json"):
                    self.project(ruler=replacement)

    def test_rejects_ruler_from_a_different_epoch_in_the_same_recording(self):
        foreign = self.case["occurrences"][OTHER_EPOCH_FRAME]
        witness = next(event["witness"] for event in self.case["events"]
                       if event["witness"]["occurrence"]["frame_index"] == OTHER_EPOCH_FRAME)
        self.assertEqual(self.selected_witness["video_sha256"], witness["occurrence"]["video_sha256"])
        self.assertEqual(foreign["clock"], witness["clock"])
        self.assertNotEqual(self.ruler["geometry_epoch"], foreign["clock"]["geometry_epoch"])
        wrong_epoch = self.ruler | {"geometry_epoch": foreign["clock"]["geometry_epoch"]}
        self.assertEqual((Fraction(1, 125), Fraction(3, 250)),
                         ruler_bounds(wrong_epoch, sha256_strict(wrong_epoch).sha256,
                                      recording_sha256=self.ruler["recording_sha256"],
                                      geometry_epoch=foreign["clock"]["geometry_epoch"]))
        with self.assertRaisesRegex(ValueError, "unbound or fabricated scale"):
            self.project(ruler=wrong_epoch)

    def test_rejects_different_occurrence_even_when_frame_bytes_match(self):
        original = self.case["occurrences"][SELECTED_FRAME]
        repeated = self.case["occurrences"][REPEATED_FRAME]
        self.assertEqual(original["rgb_sha256"], repeated["rgb_sha256"])
        self.assertEqual(original["file_sha256"], repeated["file_sha256"])
        self.assertEqual(original["clock"]["geometry_epoch"], repeated["clock"]["geometry_epoch"])
        self.assertNotEqual(original["pts_ticks"], repeated["pts_ticks"])
        with self.assertRaisesRegex(ValueError, "does not bind the selected calibration occurrence"):
            self.project(frame_index=REPEATED_FRAME)

    def test_live_path_refuses_before_reading_fixture_evidence(self):
        with (patch("game.fit.fixture_physics.verify_prediction_seal") as reopen,
              patch("game.fit.fixture_physics.pinned_bytes") as calibration):
            with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED: live gate AUSENTE"):
                self.project(origin="live")
            reopen.assert_not_called()
            calibration.assert_not_called()
