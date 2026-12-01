# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the public atlas candidate, its exported raster, and resealed counterexamples."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from factory.re_factory.kernel import canonical_s, publish
from game.scene.fixture_inputs import contract_catalog
from game.scene.fixture_v1 import _receipt, main, verify_prediction_seal
from game.scene.tests.public_evidence import require_public_evidence_root
from game.track.atlas import validate_atlas_raster
from source.records import canonical, digest


SCENE = Path(__file__).resolve().parents[1]
LEGACY_RECEIPT = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"
LEGACY_REPORT = "da23030cb92881ed2893442601629a5b0d8225f7ad4440f9945a7eb277cfe8fd"
WITHHELD = ("ORACLE-F", "calibrated_floor", "heldout_scoring", "G2", "G3A", "G3B", "FL2", "G4", "W5-VISION")


class PublicAtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = require_public_evidence_root()
        cls.sources = {"prep": cls.evidence / "replan/rf-v-fixture-prep", "visual": cls.evidence / "seed/visual"}
        scratch = tempfile.TemporaryDirectory(dir=SCENE)
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.out = cls.root / "varied"
        cls.receipt_sha = cls.build(cls.out)
        cls.report = verify_prediction_seal(cls.out, cls.receipt_sha)
        cls.fixture = cls.report["atlas_fixture"]
        cls.atlas = cls.fixture["atlas"]["record"]
        cls.raster = (cls.out / cls.atlas["raster"]["path"]).read_bytes()

    @classmethod
    def cli_args(cls, destination, *args):
        return ["run", "--origin", "offline_fixture", "--prep", str(cls.evidence / "replan/rf-v-fixture-prep"),
                "--visual", str(cls.evidence / "seed/visual"), "--output", str(destination), *args]

    @classmethod
    def build(cls, destination, *args):
        output = StringIO()
        with redirect_stdout(output):
            if main(cls.cli_args(destination, *args)) != 0:
                raise AssertionError("the public fixture entry point refused the atlas input")
        return output.getvalue().strip()

    def reseal(self, report, name, *, include_raster=True):
        destination = self.root / name
        data = canonical(report)
        receipt = _receipt(digest(data), report["source_pins"], report["implementation_pins"])
        files = {"predictions.json": data}
        if include_raster:
            files[self.atlas["raster"]["path"]] = self.raster
        publish(destination, files, receipt)
        self.assertEqual((destination / "predictions.json").read_bytes(), data)
        return destination, digest(canonical_s(receipt))

    def test_source_bound_readback_reopens_the_original_public_pins(self):
        argv = ["verify", "--output", str(self.out), "--receipt-sha256", self.receipt_sha,
                "--prep", str(self.sources["prep"]), "--visual", str(self.sources["visual"])]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(0, main(argv))
        self.assertEqual(self.receipt_sha, output.getvalue().strip())

    def test_source_bound_readback_refuses_a_resealed_presentation_occurrence(self):
        report = deepcopy(self.report)
        case = next(row for row in report["predictions"] if row["case_id"] == "S2-wide-observations")
        case["occurrences"][0]["duration_ticks"] = 1
        with self.assertRaisesRegex(ValueError, "candidate occurrences"):
            verify_prediction_seal(*self.reseal(report, "source-occurrence"), **self.sources)

    def test_source_bound_readback_refuses_a_resealed_camera_witness_at_the_same_count(self):
        report = deepcopy(self.report)
        case = next(row for row in report["predictions"] if (row["case_id"], row["arm"]) == ("v1-cam-001", "a"))
        shot = next(shot for shot in case["scene"]["shots"] if shot["tile_witnesses"])
        shot["tile_witnesses"][0]["frame_index"] += 1
        with self.assertRaisesRegex(ValueError, "candidate scene"):
            verify_prediction_seal(*self.reseal(report, "source-camera"), **self.sources)

    def test_source_bound_readback_rejects_a_resealed_crossing_swap(self):
        report = deepcopy(self.report)
        case = next(row for row in report["predictions"] if (row["case_id"], row["arm"]) == ("v1-cross-001", "b"))
        red, green = [row for row in case["trajectories"] if row["frame_index"] == 4]
        red["bbox"], green["bbox"] = green["bbox"], red["bbox"]
        with self.assertRaisesRegex(ValueError, "crossing identity swap"):
            verify_prediction_seal(*self.reseal(report, "source-crossing"), **self.sources)

    def test_source_bound_readback_refuses_a_shared_heldout_seed(self):
        shared = self.report["seed_commitments"]["WIDE"]
        with self.assertRaisesRegex(ValueError, "shared fixture seed"):
            verify_prediction_seal(self.out, self.receipt_sha, heldout_seed_commitments=(shared,), **self.sources)

    def test_source_bound_readback_refuses_a_resealed_fabricated_scale(self):
        report = deepcopy(self.report)
        case = next(row for row in report["predictions"] if row["case_id"] == "v1-cross-001")
        case["world_scale"]["value"] = 0.04
        with self.assertRaisesRegex(ValueError, "candidate world_scale"):
            verify_prediction_seal(*self.reseal(report, "source-scale"), **self.sources)

    def test_public_atlas_binds_reopened_pixels_pivots_and_occurrence_intervals(self):
        atlas = self.atlas
        contract_catalog().validate_closure(atlas["schema"], atlas, self.fixture["records"])
        validate_atlas_raster(atlas, self.raster)
        self.assertEqual(self.fixture["atlas"]["status"], "WITNESSED")
        self.assertEqual(self.fixture["source_manifest"]["time_base"], [1, 1000])
        self.assertEqual(atlas["extrusion_px"], 4)
        idle, step, repeat, uncertain = self.fixture["runs"]
        self.assertEqual([row["pose"] for row in self.fixture["runs"]], ["idle", "step", "idle", "uncertain"])
        self.assertEqual(idle["region_id"], repeat["region_id"])
        self.assertNotEqual(idle["region_id"], step["region_id"])
        self.assertIsNone(uncertain["region_id"])
        self.assertEqual(len(atlas["regions"]), 2)
        by_id = {row["id"]: row for row in atlas["regions"]}
        for row, expected_pixels, pivot, dwell in (
            (idle, "ff0000ff00ff00550000ffaa00000000", [0, 1], [49, 48]),
            (step, "0000ffffffff00aaff00ff5500ffffaa", [1, 0], [64]),
        ):
            region = by_id[row["region_id"]]
            self.assertEqual(region["crop_sha256"], digest(bytes.fromhex(expected_pixels)))
            self.assertEqual(region["pivot_px"], pivot)
            self.assertEqual(region["dwell_pts_ticks"], dwell)
            self.assertEqual(region["unknown_texels"], 0)
        self.assertEqual(
            [([sample["pts_ticks"] for sample in row["samples"]], row["until"]["pts_ticks"])
             for row in self.fixture["runs"]],
            [([0, 17], 49), ([49, 72], 113), ([113, 132], 161), ([161, 196], 240)],
        )
        self.assertEqual([item["occurrence"]["frame_index"] for item in atlas["composite_witnesses"]],
                         [0, 1, 2, 3, 4, 5])
        self.assertEqual([item["clock"]["pts_ticks"] for item in atlas["composite_witnesses"]],
                         [0, 17, 49, 72, 113, 132])

    def test_readback_rejects_swapped_composite_witnesses_even_when_resealed(self):
        report = deepcopy(self.report)
        atlas = report["atlas_fixture"]["atlas"]["record"]
        witnesses = atlas["composite_witnesses"]
        witnesses[0], witnesses[2] = witnesses[2], witnesses[0]
        contract_catalog().validate_closure(atlas["schema"], atlas, self.fixture["records"])
        with self.assertRaisesRegex(ValueError, "composite witness .* inventory mismatch"):
            verify_prediction_seal(*self.reseal(report, "swapped-witnesses"))

    def test_readback_rejects_swapped_pose_samples_even_when_resealed(self):
        report = deepcopy(self.report)
        first, step = report["atlas_fixture"]["runs"][:2]
        first["samples"][0], step["samples"][0] = step["samples"][0], first["samples"][0]
        with self.assertRaisesRegex(ValueError, "pose occurrence or dwell endpoint mismatch"):
            verify_prediction_seal(*self.reseal(report, "swapped-samples"))

    def test_readback_rejects_valid_resealed_crop_from_the_wrong_pose(self):
        report = deepcopy(self.report)
        atlas = report["atlas_fixture"]["atlas"]["record"]
        idle, step = atlas["regions"]
        for key in ("crop_sha256", "xywh", "padded_xywh"):
            idle[key], step[key] = step[key], idle[key]
        validate_atlas_raster(atlas, self.raster)
        with self.assertRaisesRegex(ValueError, "crop does not reproduce its authored pose"):
            verify_prediction_seal(*self.reseal(report, "wrong-pose"))

    def test_readback_rejects_resealed_pivot_and_dwell_alterations(self):
        for key, fake, error in (("pivot_px", [1, 1], "pivot is detached"),
                                 ("dwell_pts_ticks", [48, 49], "dwell does not reproduce")):
            with self.subTest(field=key):
                report = deepcopy(self.report)
                report["atlas_fixture"]["atlas"]["record"]["regions"][0][key] = fake
                with self.assertRaisesRegex(ValueError, error):
                    verify_prediction_seal(*self.reseal(report, key))
        report = deepcopy(self.report)
        report["atlas_fixture"]["runs"][0]["until"]["pts_ticks"] += 1
        with self.assertRaisesRegex(ValueError, "pose occurrence or dwell endpoint mismatch"):
            verify_prediction_seal(*self.reseal(report, "shifted-pts"))

    def test_missing_exported_raster_cannot_reopen(self):
        with self.assertRaises(FileNotFoundError):
            verify_prediction_seal(*self.reseal(self.report, "missing-raster", include_raster=False))

    def test_uniform_background_withdraws_alpha_without_dropping_source_occurrences(self):
        out = self.root / "uniform"
        report = verify_prediction_seal(out, self.build(out, "--atlas-backgrounds", "uniform"))
        fixture = report["atlas_fixture"]
        self.assertEqual(fixture["source_manifest"]["arm"], "uniform")
        self.assertNotEqual(fixture["source_manifest"], self.fixture["source_manifest"])
        self.assertEqual(fixture["atlas"]["status"], "AUSENTE")
        self.assertEqual([row["region_id"] for row in fixture["runs"]], [None] * 4)
        self.assertEqual([row["until"]["pts_ticks"] for row in fixture["runs"]], [49, 113, 161, 240])
        self.assertEqual(len(fixture["source_manifest"]["occurrences"]), 9)
        self.assertEqual(set(p.name for p in out.iterdir()), {"predictions.json", "receipt.json"})
        fixture["runs"][0]["region_id"] = self.fixture["runs"][0]["region_id"]
        with self.assertRaisesRegex(ValueError, "claims alpha without background diversity"):
            verify_prediction_seal(*self.reseal(report, "uniform-false-alpha"))

    def test_fixture_refuses_live_and_promotion_claims(self):
        out = self.root / "live"
        args = self.cli_args(out)
        args[2] = "live"
        stderr = StringIO()
        with redirect_stderr(stderr), patch.object(Path, "read_bytes", side_effect=AssertionError("read live input")):
            self.assertEqual(main(args), 2)
        self.assertIn("LIVE_EXECUTION_PARKED", stderr.getvalue())
        self.assertFalse(out.exists())
        with self.assertRaisesRegex(ValueError, "public scope"):
            promoted = deepcopy(self.report)
            promoted["promotion"] = True
            verify_prediction_seal(*self.reseal(promoted, "promotion"))
        for gate in (*WITHHELD, "live"):
            with self.subTest(gate=gate):
                report = deepcopy(self.report)
                report["gates"][gate] = "PASS"
                with self.assertRaisesRegex(ValueError, "cannot admit held-out scoring, FL2, G4, W5-VISION"):
                    verify_prediction_seal(*self.reseal(report, f"forged-{gate}"))
        self.assertEqual(self.report["gates"]["live"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(self.report["heldout_truth"], "AUSENTE")
        self.assertIs(self.report["promotion"], False)
        self.assertTrue(all(self.report["gates"][name] == "AUSENTE" for name in WITHHELD))
        receipt = json.loads((self.out / "receipt.json").read_bytes())
        self.assertEqual((receipt["status"], receipt["rc"]), ("INCOMPLETE", 3))

    def test_accepted_sealed_candidate_keeps_its_existing_scope(self):
        accepted = SCENE / "fixture_candidate"
        old = verify_prediction_seal(accepted, LEGACY_RECEIPT, **self.sources)
        self.assertEqual(digest((accepted / "predictions.json").read_bytes()), LEGACY_REPORT)
        self.assertEqual(old["gates"], {
            "G1A": "fixture_candidate", "G1B": "fixture_candidate",
            "independent_qualification": "AUSENTE", "live": "LIVE_EXECUTION_PARKED",
        })
        self.assertEqual(old["heldout_truth"], "AUSENTE")
        self.assertIs(old["promotion"], False)
        self.assertEqual(old["predictions"], self.report["predictions"])
        self.assertEqual(old["strata"], self.report["strata"])
        self.assertEqual({row["family"] for row in old["predictions"]}, {"WIDE", "synth_game", "synth_gui"})
        self.assertTrue(all(row["atlas"]["status"] == "AUSENTE" for row in old["predictions"]))

    def test_source_bound_readback_refuses_a_resealed_stratum_heldout_claim(self):
        report = verify_prediction_seal(SCENE / "fixture_candidate", LEGACY_RECEIPT)
        wide = next(row for row in report["strata"] if row["family"] == "WIDE")
        wide["heldout_truth"] = "PASS"
        seal = self.reseal(report, "stratum-heldout", include_raster=False)
        with self.assertRaisesRegex(ValueError, "prediction strata disagree"):
            verify_prediction_seal(*seal, **self.sources)

    def test_source_bound_readback_refuses_a_resealed_stratum_occurrence_count(self):
        report = verify_prediction_seal(SCENE / "fixture_candidate", LEGACY_RECEIPT)
        wide = next(row for row in report["strata"] if row["family"] == "WIDE")
        case = next(row for row in wide["cases"] if row["case_id"] == "S2-wide-observations")
        case["occurrences"] += 1
        seal = self.reseal(report, "stratum-occurrence-count", include_raster=False)
        with self.assertRaisesRegex(ValueError, "prediction strata disagree"):
            verify_prediction_seal(*seal, **self.sources)

    def test_resealed_legacy_report_refuses_changed_gate_dispositions(self):
        accepted = SCENE / "fixture_candidate"
        legacy = verify_prediction_seal(accepted, LEGACY_RECEIPT)
        for field in (*legacy["gates"], "heldout_truth", *WITHHELD):
            with self.subTest(field=field):
                report = deepcopy(legacy)
                if field == "heldout_truth":
                    report[field] = "PASS"
                else:
                    report["gates"][field] = "PASS"
                seal = self.reseal(report, f"legacy-{field}", include_raster=False)
                with self.assertRaisesRegex(ValueError, "public fixture gate dispositions"):
                    verify_prediction_seal(*seal)
