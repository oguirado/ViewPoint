# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the RF-V public pack, its receipt handoff, and adverse contrasts."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from io import BytesIO, StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from contracts.ext.verify import canonical_digest
from game.scene.fixture_inputs import (PHYSICS, PREP_FILES, VISUAL_SEAL, _dense, _recording,
                                      contract_catalog, public_recordings, reopen_public, seed_commitment,
                                      validate_seed_split)
from game.scene.fixture_v1 import (CELLS, check_public_predictions, main, observe, run, validate_prediction_claims,
                                   validate_scale, verify_prediction_seal)
from game.scene.tests.public_evidence import require_public_evidence_root
from game.scene.validation import validate_scene
from game.track.atlas import Pose, build_atlas, dwell_ticks, matte_texel, validate_atlas_raster
from game.track.extract import forced_matches
from source.records import digest
from test_calibration import recording as calibration_rasters
from test_scene import fixtures


SCENE = Path(__file__).resolve().parents[1]


class PublicFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        evidence_root = require_public_evidence_root()
        cls.prep = evidence_root / "replan/rf-v-fixture-prep"
        cls.visual = evidence_root / "seed/visual"
        cls.evidence = reopen_public(cls.prep, cls.visual)
        cls.catalog = contract_catalog()
        cls.recordings, cls.seeds = public_recordings(cls.evidence)
        scratch = tempfile.TemporaryDirectory(dir=SCENE)
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.bundle = cls.root / "sealed"
        cls.receipt_sha = run(cls.prep, cls.visual, cls.bundle, origin="offline_fixture")
        cls.report = verify_prediction_seal(cls.bundle, cls.receipt_sha)

    def case(self, name, arm):
        return next(item for item in self.report["predictions"] if (item["case_id"], item["arm"]) == (name, arm))

    def fixture(self, name, arm):
        return next(item for item in self.recordings if (item.case_id, item.arm) == (name, arm))

    def test_accepted_public_inputs_and_repeatable_seal(self):
        self.assertTrue(set(PREP_FILES) <= self.report["source_pins"].keys())
        self.assertEqual(self.report["source_pins"]["s2_seal_sha256"], VISUAL_SEAL)
        self.assertEqual(self.report["gates"]["live"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(self.report["heldout_truth"], "AUSENTE")
        self.assertIs(self.report["promotion"], False)
        self.assertEqual(self.report["implementation_pins"]["game/scene/fixture_v1.py"],
                         digest((SCENE / "fixture_v1.py").read_bytes()))
        other = self.root / "repeat"
        self.assertEqual(run(self.prep, self.visual, other, origin="offline_fixture"), self.receipt_sha)
        self.assertEqual((self.bundle / "predictions.json").read_bytes(), (other / "predictions.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "publication_conflict"):
            run(self.prep, self.visual, other, origin="offline_fixture")

    def test_changed_public_pins_or_seed_media_refuse_before_publication(self):
        read = Path.read_bytes
        for path in (self.prep / "SOURCE_PINS.json", self.prep / "REFERENCE_OBSERVATIONS.json",
                     self.prep / "READBACK.json", self.visual / "SEAL.json", self.visual / "media/wide-00002.png"):
            with self.subTest(path=path.name):
                def changed(item):
                    raw = read(item)
                    return raw + b" " if item == path else raw

                dest = self.root / "changed-input"
                with patch.object(Path, "read_bytes", changed):
                    with self.assertRaisesRegex(ValueError, "fixture pin mismatch"):
                        run(self.prep, self.visual, dest, origin="offline_fixture")
                self.assertFalse(dest.exists())

    def test_missing_public_pack_returns_hold_without_publishing(self):
        for argument in ("prep", "visual"):
            with self.subTest(argument=argument), patch("sys.stderr", StringIO()) as stderr:
                sources = {"prep": self.prep, "visual": self.visual}
                sources[argument] = self.root / "absent-pack"
                dest = self.root / "must-not-publish"
                args = ["run", "--origin", "offline_fixture", "--prep", str(sources["prep"]),
                        "--visual", str(sources["visual"]), "--output", str(dest)]
                self.assertEqual(3, main(args))
                self.assertIn("HOLD", stderr.getvalue())
                self.assertFalse(dest.exists())

    def test_missing_receipt_wrong_pin_and_changed_prediction_refuse(self):
        with self.assertRaises(OSError):
            verify_prediction_seal(self.root / "unpublished", self.receipt_sha)
        with self.assertRaisesRegex(ValueError, "fixture pin mismatch"):
            verify_prediction_seal(self.bundle, "0" * 64)
        read = Path.read_bytes

        def changed(path):
            raw = read(path)
            return raw + b"\n" if path.name == "predictions.json" else raw

        with patch.object(Path, "read_bytes", changed):
            with self.assertRaisesRegex(ValueError, "fixture pin mismatch: predictions.json"):
                verify_prediction_seal(self.bundle, self.receipt_sha)

    def test_heldout_argument_and_live_origin_are_refused_before_input_read(self):
        missing = self.root / "never-read"
        argv = ["run", "--origin", "offline_fixture", "--prep", str(self.prep),
                "--visual", str(self.visual), "--output", str(missing)]
        with (patch.object(Path, "read_bytes", side_effect=AssertionError("opened an input")),
              patch("sys.stderr", StringIO()) as stderr):
            with self.assertRaises(SystemExit) as err:
                main([*argv, "--heldout-truth", str(missing)])
            self.assertEqual(err.exception.code, 2)
            self.assertIn("unrecognized arguments", stderr.getvalue())
            with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
                run(missing, missing, missing, origin="live")
            with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
                observe(None, None, origin="live")
        self.assertFalse(missing.exists())

    def test_shared_seed_is_refused_across_arms_and_families(self):
        locked = tuple(self.seeds.values())
        validate_seed_split(locked, (seed_commitment(1337),))
        with self.assertRaisesRegex(ValueError, "shared fixture seed"):
            validate_seed_split(locked, (locked[0],))
        with self.assertRaisesRegex(ValueError, "shared fixture seed"):
            verify_prediction_seal(self.bundle, self.receipt_sha, heldout_seed_commitments=(locked[0],))
        with self.assertRaisesRegex(ValueError, "shared fixture seed"):
            validate_seed_split(locked, (seed_commitment(1337), seed_commitment(1337)))
        changed = deepcopy(self.evidence.cases)
        changed["S2-synth-gui-dev"]["input"]["seed"] = changed["S2-wide-observations"]["input"]["seed"]
        with self.assertRaisesRegex(ValueError, "shared fixture seed"):
            public_recordings(replace(self.evidence, cases=changed))

    def test_marked_crossing_reuses_observed_identity_without_filling_contact(self):
        item = self.case("v1-cross-001", "b")
        red, = [row for row in item["tracks"] if ":red:" in row["track_id"]]
        self.assertEqual([(sample["witness"]["clock"]["pts_ticks"], sample["bbox"][0])
                          for sample in red["samples"]], [(0, 36), (20, 52), (60, 84), (80, 100)])
        self.assertEqual(red["gaps"], [{"after_frame": 1, "before_frame": 3, "reason": "mark_not_visible"}])
        self.assertEqual([(row["transition"], row["witness"]["clock"]["pts_ticks"])
                          for row in item["events"] if row["transition"] in {"mark_not_visible", "mark_visible_again"}],
                         [("mark_not_visible", 40), ("mark_visible_again", 60)])
        for sample in red["samples"]:
            footprint = bytes.fromhex(item["masks_hex"][sample["mask"]["sha256"]])
            self.assertEqual(digest(footprint), sample["mask"]["sha256"])
            self.assertEqual(set(footprint), {1})
            self.assertIsNone(sample["pivot_px"])
            self.assertEqual(sample["unknown_alpha_reason"], "composited_raster")

    def test_crossing_swap_refuses_even_with_unchanged_rgb_and_clock(self):
        candidates = deepcopy(self.report["predictions"])
        target = next(row for row in candidates if (row["case_id"], row["arm"]) == ("v1-cross-001", "b"))
        red, green = [row for row in target["trajectories"] if row["frame_index"] == 4]
        red["bbox"], green["bbox"] = green["bbox"], red["bbox"]
        with self.assertRaisesRegex(ValueError, "crossing identity swap"):
            check_public_predictions(self.evidence, candidates)
        with self.assertRaisesRegex(ValueError, "trajectory identity"):
            validate_prediction_claims(self.fixture("v1-cross-001", "b"), target, self.catalog)

    def test_equal_appearance_preserves_competing_ids_and_refuses_unique_assignment(self):
        a, b = (self.case("v1-ambig-001", arm) for arm in ("a", "b"))
        self.assertEqual(a["trajectories"], b["trajectories"])
        self.assertEqual(a["unresolved"], b["unresolved"])
        self.assertEqual([row["frame_index"] for row in a["unresolved"]], [2, 3, 4])
        self.assertEqual([len(row["candidate_boxes"]) for row in a["unresolved"]], [1, 2, 2])
        self.assertTrue(all(len(row["candidate_track_ids"]) == 2 for row in a["unresolved"]))
        candidate = deepcopy(a)
        candidate["unresolved"] = []
        with self.assertRaisesRegex(ValueError, "trajectory identity"):
            validate_prediction_claims(self.fixture("v1-ambig-001", "a"), candidate, self.catalog)

    def test_camera_pan_cut_and_d12_clipped_and_unseen_coverage(self):
        pan, cut = (self.case("v1-cam-001", arm) for arm in ("a", "b"))
        self.assertEqual([shot["start_reason"] for shot in pan["scene"]["shots"]], ["recording_start"])
        self.assertEqual([row["transform"]["camera_offset_px"] for row in pan["occurrences"]],
                         [[0, 0], [4, 0], [8, 0], [12, 0], [16, 0], [20, 0]])
        self.assertEqual(cut["events"][-1]["transition"], "camera_discontinuity")
        self.assertEqual(cut["events"][-1]["witness"]["clock"]["pts_ticks"], 160)
        self.assertEqual(cut["scene"]["shots"][-1]["tile_witnesses"], [])
        for row in cut["occurrences"][-2:]:
            self.assertIn("camera_period_unresolved", row["degraded"])
            self.assertIsNone(row["transform"]["camera_offset_px"])
        candidates = deepcopy(self.report["predictions"])
        bad_pan = next(row for row in candidates if (row["case_id"], row["arm"]) == ("v1-cam-001", "a"))
        bad_pan["scene"]["shots"][0]["level_map"]["camera_samples"][-1]["offset_px"][0] += 1
        with self.assertRaisesRegex(ValueError, "wrong camera registration"):
            check_public_predictions(self.evidence, candidates)

        fixture = _dense("D12", "clipped", "synth_game",
                         calibration_rasters((22, 0, 144, 16), size=16, positions=(4, 4, 4)), 40)
        result = observe(fixture, self.catalog, origin="offline_fixture")
        shot, = result["scene"]["shots"]
        witness = {"row": 6, "column": 12, "frame_index": 0, "visible_xywh": [188, 96, 4, 16]}
        self.assertIn(witness, shot["tile_witnesses"])
        self.assertIsNone(shot["level_map"]["tiles"]["grid"][6][12])
        self.assertEqual(shot["level_map"]["tiles"]["grid"][3][3], ".")
        moved = deepcopy(result)
        fake = moved["scene"]["shots"][0]
        next(row for row in fake["tile_witnesses"] if row == witness)["visible_xywh"][2] = 5
        with self.assertRaisesRegex(ValueError, "candidate scene disagrees"):
            validate_prediction_claims(fixture, moved, self.catalog)
        self.assertEqual(validate_scene(fixtures()["valid"]), fixtures()["valid"])
        with self.assertRaisesRegex(ValueError, "scene schema rejected"):
            validate_scene(fixtures()["invalid"])

    def test_gui_recurrence_pointer_motion_and_cut_keep_exact_pts(self):
        item = self.case("v1-gui-001", "public")
        rows = item["occurrences"]
        self.assertEqual([row["pts_ticks"] for row in rows], [0, 40, 80, 120, 160])
        self.assertEqual([row["screen_transition"]["boundary"] for row in rows[1:]], [False, False, True, False])
        self.assertEqual(rows[0]["rgb_sha256"], rows[1]["rgb_sha256"])
        self.assertEqual(rows[3]["rgb_sha256"], rows[4]["rgb_sha256"])
        self.assertEqual([(row["transition"], row["witness"]["clock"]["pts_ticks"]) for row in item["events"]],
                         [("recording_start", 0), ("pointer_moved", 80), ("screen_boundary", 120)])
        candidate = deepcopy(item)
        candidate["occurrences"][2]["screen_transition"]["boundary"] = True
        with self.assertRaisesRegex(ValueError, "candidate occurrences"):
            validate_prediction_claims(self.fixture("v1-gui-001", "public"), candidate, self.catalog)

    def test_equal_pts_and_equal_rasters_keep_distinct_occurrence_records(self):
        fixture = self.fixture("v1-gui-001", "public")
        clocks = (0, 0, 80, 120, 160)
        rows = ((frame.index, tick, frame.image, None, None)
                for frame, tick in zip(fixture.frames, clocks, strict=True))
        repeated = _recording("same-pts", "public", "synth_gui", rows)
        result = observe(repeated, self.catalog, origin="offline_fixture")
        a, b = result["occurrences"][:2]
        self.assertEqual((a["pts_ticks"], a["file_sha256"]), (b["pts_ticks"], b["file_sha256"]))
        self.assertEqual((a["frame_index"], b["frame_index"]), (0, 1))
        self.assertEqual([row["pts_ticks"] for row in result["trajectories"]], list(clocks))
        self.assertFalse(b["screen_transition"]["boundary"])

    def test_sparse_s2_retains_source_indices_and_measurement_strata(self):
        wide = self.case("S2-wide-observations", "public")
        self.assertEqual([(row["frame_index"], row["pts_ticks"]) for row in wide["occurrences"]],
                         [(0, 0), (2, 100), (3, 120), (9, 340)])
        self.assertEqual([row["frame_index"] for row in wide["trajectories"]], [0, 2, 3, 9])
        self.assertTrue(all(row["continuity"] == "frame_local" for row in wide["trajectories"]))
        self.assertTrue(wide["trajectories"][0]["occlusion"] == "partial")
        self.assertEqual(wide["atlas"]["status"], "AUSENTE")
        gui = self.case("S2-synth-gui-dev", "public")
        self.assertEqual([(row["frame_index"], row["pts_ticks"], row["duration_ticks"])
                          for row in gui["occurrences"]], [(0, 0, 38), (1, 38, 36), (98, 11172, 240)])
        self.assertIsNone(gui["occurrences"][-1]["screen_transition"])
        self.assertEqual({(row["family"], tuple(row["resolution_px"])) for row in self.report["strata"]},
                         {("WIDE", (192, 112)), ("synth_game", (192, 112)), ("synth_gui", (640, 360))})
        self.assertTrue(all(row["cells"] == CELLS and row["calibrated_floor"] == "AUSENTE"
                            for row in self.report["strata"]))
        for candidate in self.report["predictions"]:
            occurrences = {row["frame_index"]: row for row in candidate["occurrences"]}
            self.assertEqual(len(occurrences), len(candidate["occurrences"]))
            for event in candidate["events"]:
                witness = event["witness"]
                original = occurrences[witness["occurrence"]["frame_index"]]
                self.assertEqual(witness["clock"], original["clock"])
                self.assertEqual(witness["occurrence"]["frame_sha256"], original["file_sha256"])
                self.assertNotEqual(event["record"]["event_kind"], "input")
            for sample in candidate["trajectories"]:
                self.assertEqual(sample["clock"], occurrences[sample["frame_index"]]["clock"])

    def test_clock_shift_erased_player_and_invented_input_refuse(self):
        source = self.fixture("S2-wide-observations", "public")
        frame = source.frames[1]
        shifted = replace(source, frames=(source.frames[0], replace(frame, ticks=101), *source.frames[2:]))
        with self.assertRaisesRegex(ValueError, "source manifest"):
            observe(shifted, self.catalog, origin="offline_fixture")
        erased = frame.image.copy()
        erased[(erased == (198, 190, 39)).all(axis=2)] = (0, 0, 0)
        changed = replace(source, frames=(source.frames[0], replace(frame, image=erased), *source.frames[2:]))
        with self.assertRaisesRegex(ValueError, "changed fixture occurrence"):
            observe(changed, self.catalog, origin="offline_fixture")
        claim = deepcopy(self.case("v1-gui-001", "public"))
        claim["events"][-1]["record"].update(event_kind="input", input={"control": "click", "state": "pressed", "tick": 3})
        with self.assertRaisesRegex(ValueError, "candidate events"):
            validate_prediction_claims(self.fixture("v1-gui-001", "public"), claim, self.catalog)

    def test_scale_refuses_missing_provenance_outside_bounds_and_forged_witness(self):
        nominal = self.evidence.records[PHYSICS]
        self.assertEqual(canonical_digest(nominal), PHYSICS)
        self.assertEqual(validate_scale(nominal, self.catalog)["value"], 0.04)
        refs = self.evidence.references["v1-scale-001"]
        with self.assertRaisesRegex(ValueError, r"pixel_to_world: anyOf"):
            validate_scale(refs["missing_provenance"], self.catalog)
        with self.assertRaisesRegex(ValueError, "lower <= value <= upper"):
            validate_scale(refs["outside_bounds"], self.catalog)
        with self.assertRaisesRegex(ValueError, "minItems"):
            self.catalog.validate("rea.game.sprite_atlas/v1", refs["unwitnessed_atlas"])
        fabricated = deepcopy(nominal)
        fabricated["pixel_to_world"]["value"] = 0.041
        with self.assertRaisesRegex(ValueError, "pinned scale witness"):
            validate_scale(fabricated, self.catalog)
        candidate = deepcopy(self.case("v1-cross-001", "b"))
        candidate["world_scale"]["value"] = 0.04
        with self.assertRaisesRegex(ValueError, "candidate world_scale"):
            validate_prediction_claims(self.fixture("v1-cross-001", "b"), candidate, self.catalog)

    def test_matte_atlas_retains_unknowns_and_checks_deepest_mip_seams(self):
        item = self.case("v1-cross-001", "b")
        tracks = item["tracks"]
        track = {"schema": tracks[0]["schema"], "sha256": canonical_digest(tracks[0])}
        witnesses = tuple(sample["witness"] for sample in tracks[0]["samples"][:2])

        def pair(fg, alpha, bg):
            return tuple(alpha * f + (1 - alpha) * b for f, b in zip(fg, bg, strict=True)), bg

        fg = (0.75, 0.5, 0.25)
        backgrounds = ((0.0, 0.2, 0.0), (1.0, 0.8, 1.0))
        half = tuple(pair(fg, 0.5, bg) for bg in backgrounds)
        for result, expected in zip(matte_texel(half, tau=0.5, tolerance=1e-9), (*fg, 0.5), strict=True):
            self.assertAlmostEqual(result, expected)
        self.assertIsNone(matte_texel(half[:1], tau=0.5, tolerance=1e-9))
        weak = tuple(pair(fg, 0.5, bg) for bg in ((0.0, 0.0, 0.0), (0.499, 0.1, 0.1)))
        self.assertIsNone(matte_texel(weak, tau=0.5, tolerance=1e-9))
        self.assertIsNone(matte_texel((*half, ((0.0, 0.0, 0.0), (0.8, 0.8, 0.8))),
                                     tau=0.5, tolerance=1e-9))
        self.assertEqual(dwell_ticks([(0, 0), (1, 20), (2, 20), (4, 80), (5, 103)]), [20, 23])
        pose = Pose(track, (2, 1), (half, ()), (0, 0), (20,), witnesses)

        def pack(*poses):
            return build_atlas(poses, size=(32, 16), deepest_mip=2, tau=0.5, tolerance=1e-9)

        opaque = tuple(pair(fg, 1.0, bg) for bg in backgrounds)
        atlas, data = pack(pose, replace(pose, dwell_pts_ticks=(37,)), replace(pose, texel_observations=(opaque, ())))
        self.catalog.validate(atlas["schema"], atlas)
        validate_atlas_raster(atlas, data)
        first = atlas["regions"][0]
        self.assertEqual(first["dwell_pts_ticks"], [20, 37])
        self.assertEqual(first["unknown_texels"], 1)
        self.assertEqual(first["pivot_px"], [0, 0])
        self.assertEqual(atlas["extrusion_px"], 4)
        self.assertEqual(Counter(tuple(row["padded_xywh"]) for row in atlas["regions"]).total(), 2)
        with self.assertRaisesRegex(ValueError, "valid pivot"):
            pack(replace(pose, pivot_px=(2, 0)))
        with self.assertRaisesRegex(ValueError, "identified alpha"):
            pack(replace(pose, texel_observations=(weak, ())))
        with self.assertRaisesRegex(ValueError, "witnessed texels"):
            pack(replace(pose, witnesses=(witnesses[0], witnesses[0])))
        with Image.open(BytesIO(data)) as sheet:
            x, y, _, _ = first["padded_xywh"]
            sheet.putpixel((x, y), (255, 0, 0, 255))
            painted = BytesIO()
            sheet.save(painted, format="PNG")
        poisoned = deepcopy(atlas)
        poisoned["raster"]["sha256"] = digest(painted.getvalue())
        with self.assertRaisesRegex(ValueError, "seam extrusion mismatch"):
            validate_atlas_raster(poisoned, painted.getvalue())


class AssociationTests(unittest.TestCase):
    def test_matching_accepts_forced_reassignment_and_withholds_symmetric_pair(self):
        self.assertEqual(forced_matches({"a": [0, 1], "b": [0]}), {"a": 1, "b": 0})
        self.assertEqual(forced_matches({"a": [0, 1], "b": [0, 1]}), {})
        self.assertEqual(forced_matches({"a": [0], "b": [0]}), {})
