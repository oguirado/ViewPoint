# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for recorded-mode admission.

Every lane here is written into a temporary directory and every witness is issued
by these tests, because the real lanes ship no witness: `view-u2` and `view-u3`
have a recording and nothing that pins it, so opening them through this gate
refuses `witness_absent` and real calibration stays unqualified [AUSENTE].

The rig is the cited one (CTX_RV_fixtures.md:91-104): 640x360 film, 36 mm lens,
sensor 36x24, AUTO, near 0.1/far 100, camera at (0, -3.2, 1.2) looking along +Y,
visor landmark (0, 0, 1.2) at (320.000, 180.000) and 3.2 m.  The producer is an
owned stand-in for `view-u2/view.py` that is never imported; the gate binds the
recording to its *bytes*, and `calibrated=` declares which identity those bytes
stand for.  `review/inputs` and `review/calibration` are only ever opened for
reading.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from review.inputs import adapter, recorded_view
from review.inputs.test_adapter import (
    EYE_NAMES, FILM, RIG_WORLD_FROM_CAMERA, SHOT_NAME, centroid, eye_pose, png_gray8,
    role_pass,
)
from review.calibration import binding as calibration
from review.recorded_gate import binding

RECORDED_VIEW = Path(recorded_view.__file__).resolve()
RECORDED_DIGEST = sha256(RECORDED_VIEW.read_bytes()).hexdigest()
VISOR_WORLD = (0.0, 0.0, 1.2)
VISOR_FILM_PIXEL = (320.0, 180.0)
VISOR_DEPTH_M = 3.2
CROP = (100, 60, 420, 240)
TWO_FRAMES = (1, 2)

#: An owned stand-in for the supplied module: an identity, never imported here.
PRODUCER_TEXT = '''"""Owned stand-in for view-u2/view.py: identity only, never imported."""
CAPTURE = "capture(scene, frame, cameras, *, eye, oblique, hero_raster, study_raster)"
'''

#: A second producer, so a foreign declaration has somewhere to point.
OTHER_PRODUCER_TEXT = '''"""Owned stand-in for a different producer: not the pinned module."""
def load(lane_root):
    return None
'''


def record(transform, raster=FILM, lens=36.0, aspect=(1.0, 1.0), crop=None,
           fit="AUTO", near=0.1, far=100.0):
    """The `to_record` shape `view-u2/view.py:209` serializes, gate-consistent."""
    matrix = np.array(transform, dtype=float).reshape(4, 4)
    width, height = raster
    ycor = aspect[1] / aspect[0]
    resolved = fit
    if resolved == "AUTO":
        resolved = "HORIZONTAL" if width >= ycor * height else "VERTICAL"
    sensor = 24.0 if fit == "VERTICAL" else 36.0
    view_fac = width if resolved == "HORIZONTAL" else ycor * height
    scale = lens * view_fac / sensor
    projection = np.zeros((4, 4), dtype=float)
    projection[0, 0] = 2.0 * scale / width
    projection[1, 1] = 2.0 * scale / (ycor * height)
    projection[2, 2] = -(far + near) / (far - near)
    projection[2, 3] = -2.0 * far * near / (far - near)
    projection[3, 2] = -1.0
    return {"status": "resolved",
            "world_from_camera": matrix.reshape(-1).tolist(),
            "view_matrix": np.linalg.inv(matrix).reshape(-1).tolist(),
            "projection_matrix": projection.reshape(-1).tolist(),
            "raster": {"width": width, "height": height,
                       "pixel_aspect_x": aspect[0], "pixel_aspect_y": aspect[1],
                       "crop": None if crop is None else list(crop)},
            "optics": {"type": "PERSP", "lens_mm": lens, "sensor_width_mm": 36.0,
                       "sensor_height_mm": 24.0, "sensor_fit": fit, "shift_x": 0.0,
                       "shift_y": 0.0, "near_m": near, "far_m": far}}


def moved(dx):
    """The rigid camera moved `dx` metres along +X, matrices kept consistent."""
    matrix = np.array(RIG_WORLD_FROM_CAMERA, dtype=float).reshape(4, 4).copy()
    matrix[0, 3] += dx
    return matrix.reshape(-1).tolist()


class Fixture:
    """One owned lane in a temporary directory, in one of the two recorded layouts."""

    def __init__(self, root, frames=TWO_FRAMES, layout="delivery",
                 producer="view-u2/view.py", producer_text=PRODUCER_TEXT, shots=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.frames = tuple(frames)
        self.layout = layout
        self.producer_name = producer
        self.records = {}
        self.cameras = {"shot": SHOT_NAME, "eye_right": EYE_NAMES["right"],
                        "eye_left": EYE_NAMES["left"]}
        producer_path = self.root / producer
        producer_path.parent.mkdir(parents=True, exist_ok=True)
        producer_path.write_text(producer_text)
        self.producer_path = producer_path
        if shots is not None:
            (self.root / "SHOTS.json").write_text(json.dumps(shots))
        if layout == "delivery":
            self._delivery()
        elif layout == "snapshots":
            self._snapshots()
        else:
            raise AssertionError(layout)

    # -- layouts -----------------------------------------------------------
    def _delivery(self):
        delivery = self.root / ".runtime" / "delivery"
        mattes = self.root / ".runtime" / "mattes"
        delivery.mkdir(parents=True, exist_ok=True)
        mattes.mkdir(parents=True, exist_ok=True)
        for frame in self.frames:
            files = {}
            for side in ("left", "right"):
                name = f"eye-{side}-{frame:04d}.png"
                data = png_gray8(role_pass(f"eye-{side}"))
                (mattes / name).write_bytes(data)
                files[".runtime/mattes/" + name] = sha256(data).hexdigest()
            pose = record(moved(0.05 * (frame - 1)))
            self.records[(frame, "shot")] = pose
            (delivery / f"{frame:04d}.json").write_text(json.dumps({
                "frame": frame, "camera": SHOT_NAME, "files": files, "view": pose}))
        self.recording = [".runtime/delivery/" + f"{frame:04d}.json" for frame in self.frames]

    def _snapshots(self):
        rows = []
        for frame in self.frames:
            views = {SHOT_NAME: record(RIG_WORLD_FROM_CAMERA)}
            self.records[(frame, "shot")] = views[SHOT_NAME]
            for side in ("right", "left"):
                views[EYE_NAMES[side]] = eye_pose(side)
                self.records[(frame, f"eye_{side}")] = views[EYE_NAMES[side]]
            rows.append(json.dumps({"schema": "rp4.sn-view-u2.snapshot/v1", "frame": frame,
                                    "camera": {"object": SHOT_NAME}, "views": views}))
        (self.root / "snapshots.jsonl").write_text("\n".join(rows) + "\n")
        self.recording = ["snapshots.jsonl"]

    # -- edits a lane can suffer after its witness was issued ---------------
    def delivery_row(self, frame):
        return self.root / ".runtime" / "delivery" / f"{frame:04d}.json"

    def rewrite_delivery(self, frame, **changes):
        row = json.loads(self.delivery_row(frame).read_text())
        row.update(changes)
        self.delivery_row(frame).write_text(json.dumps(row))


def witness_document(fixture, poses=None, producer=None, recording=None, lane=None,
                     reader=None, cameras=None, schema=binding.WITNESS_SCHEMA):
    """The independent pin: lane, reader, producer, recordings and canonical poses."""
    if poses is None:
        poses = dict(fixture.records)
    names = fixture.cameras if cameras is None else cameras
    entries = []
    for (frame, role), pose in sorted(poses.items()):
        entries.append(binding.pinned_pose(pose, frame, role, camera=names[role]))
    files = fixture.recording if recording is None else recording
    return {
        "schema": schema,
        "lane": str(fixture.root if lane is None else lane),
        "reader": {"name": binding.READER_NAME,
                   "sha256": RECORDED_DIGEST if reader is None else reader},
        "producer": {"path": fixture.producer_name if producer is None else producer,
                     "sha256": sha256(fixture.producer_path.read_bytes()).hexdigest()},
        "recording": [{"path": name,
                       "sha256": sha256((fixture.root / name).read_bytes()).hexdigest()}
                      for name in files],
        "poses": entries,
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-recorded-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.witnesses = 0

    def lane(self, name="lane", **kwargs):
        return Fixture(self.tmp / name, **kwargs)

    def witness(self, fixture, name=None, **kwargs):
        self.witnesses += 1
        path = self.tmp / (name or f"witness-{self.witnesses}.json")
        path.write_text(json.dumps(witness_document(fixture, **kwargs)))
        return path

    def identity(self, fixture):
        """The declared fixture identity those producer bytes stand for."""
        return {"name": "view-u2/view.py",
                "sha256": sha256(fixture.producer_path.read_bytes()).hexdigest()}

    def load(self, fixture, witness, rasters=None, **kwargs):
        kwargs.setdefault("calibrated", self.identity(fixture))
        return binding.load_inputs(fixture.root, RECORDED_VIEW, rasters,
                                   witness=witness, fixture=True, **kwargs)

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(adapter.InputRefused) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return caught.exception


class DeliveryOnlyLane(Base):
    """The owned delivery-only fixture: a recording, no facts, one witness."""

    def test_delivery_only_lane_admits_a_witnessed_shot(self):
        lane = self.lane()
        facts, view = self.load(lane, self.witness(lane))
        self.assertIsInstance(facts, adapter.Facts)
        self.assertIsNone(facts[1])
        self.assertIsNone(facts.rest)
        pose = view(1, "shot")
        self.assertIsNotNone(pose)
        self.assertEqual(pose.status, "resolved")
        pixel, depth, status = pose.project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, VISOR_DEPTH_M, places=9)
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=6)
        self.assertAlmostEqual(pixel[1], VISOR_FILM_PIXEL[1], places=6)

    def test_the_reference_pixel_inverse_projects_to_the_reference_point(self):
        lane = self.lane(frames=(1,))
        _, view = self.load(lane, self.witness(lane))
        pose = view(1, "shot")
        pixel, depth, _ = pose.project(VISOR_WORLD)
        ray = pose.ray(pixel)
        self.assertIsNotNone(ray)
        origin, direction = ray
        self.assertAlmostEqual(float(np.linalg.norm(direction)), 1.0, places=12)
        landed = np.asarray(origin) + float(depth) * np.asarray(direction)
        for left, right in zip(landed, VISOR_WORLD):
            self.assertAlmostEqual(float(left), right, places=9)
        again, _, _ = pose.project(landed)
        self.assertAlmostEqual(again[0], pixel[0], places=6)
        self.assertAlmostEqual(again[1], pixel[1], places=6)
        self.assertIsNone(pose.ray((VISOR_FILM_PIXEL[0] + FILM[0], VISOR_FILM_PIXEL[1])))

    def test_a_known_landmark_projects_through_a_shifted_crop(self):
        lane = self.lane(frames=(1,))
        lane.rewrite_delivery(1, view=record(RIG_WORLD_FROM_CAMERA, crop=CROP))
        lane.records[(1, "shot")] = record(RIG_WORLD_FROM_CAMERA, crop=CROP)
        facts, view = self.load(lane, self.witness(lane), {1: (FILM[0], FILM[1], CROP)})
        pixel, depth, status = view(1, "shot").project(VISOR_WORLD)
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, VISOR_DEPTH_M, places=9)
        # (320, 180) on the film gate, less the crop origin (100, 60)
        self.assertAlmostEqual(pixel[0], 220.0, places=6)
        self.assertAlmostEqual(pixel[1], 120.0, places=6)
        self.assertEqual(view.bound(1)["gate"]["source"], "caller")
        self.assertEqual(view.bound(1)["gate"]["crop"], list(CROP))

    def test_facts_masks_and_pins_keep_the_adapter_meanings(self):
        lane = self.lane(frames=(1,))
        facts, view = self.load(lane, self.witness(lane))
        matte = facts.mask(1, "eye-right")
        self.assertEqual(matte.shape, (FILM[1], FILM[0]))
        self.assertEqual(int(np.count_nonzero(matte)), 208)
        self.assertAlmostEqual(centroid(matte)[0], 334.0, places=6)
        self.assertAlmostEqual(centroid(matte)[1], 180.0, places=6)
        self.assertIs(facts.pins, view.pins)
        self.assertIsNone(facts.mask(1, "head"))

    def test_pins_cover_every_consumed_byte(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        facts, view = self.load(lane, witness)
        facts.mask(1, "eye-right")
        expected = {str(RECORDED_VIEW): RECORDED_DIGEST}
        for path in (lane.producer_path, witness, lane.delivery_row(1),
                     lane.root / ".runtime" / "mattes" / "eye-right-0001.png"):
            expected[str(path.resolve())] = sha256(path.read_bytes()).hexdigest()
        for path, digest in expected.items():
            self.assertIn(path, facts.pins)
            self.assertEqual(facts.pins[path], digest, path)

    def test_route_records_the_reader_witness_producer_and_recordings(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        _, view = self.load(lane, witness)
        self.assertEqual(view.ran, calibration.RAN_RECORDED)
        route = view.route
        self.assertEqual(route["mode"], "recorded_witness")
        self.assertTrue(route["admitted"])
        self.assertFalse(route["qualified"])
        self.assertEqual(route["reader"]["name"], binding.READER_NAME)
        self.assertEqual(route["reader"]["sha256"], RECORDED_DIGEST)
        self.assertEqual(route["witness"]["path"], str(witness.resolve()))
        self.assertEqual(route["witness"]["sha256"],
                         sha256(witness.read_bytes()).hexdigest())
        self.assertEqual(route["witness"]["schema"], binding.WITNESS_SCHEMA)
        self.assertEqual(route["witness"]["poses"], 1)
        self.assertEqual(route["producer"]["path"], str(lane.producer_path.resolve()))
        self.assertEqual(route["producer"]["sha256"], self.identity(lane)["sha256"])
        self.assertEqual([entry["path"] for entry in route["recording"]],
                         [str((lane.root / lane.recording[0]).resolve())])
        self.assertTrue(route["recording"][0]["consumed"])
        self.assertEqual(route["view_module"]["sha256"], RECORDED_DIGEST)
        self.assertEqual(view.lane, lane.root.resolve())
        self.assertEqual(view.source["kind"], calibration.RAN_RECORDED)
        self.assertTrue(view.source["producer"]["verified"])
        self.assertFalse(view.source["qualified"])
        # the accepted ledger still reports the pose it bound
        ledger = view.bound(1)
        self.assertEqual(ledger["source"]["kind"], calibration.RAN_RECORDED)
        self.assertEqual(ledger["gate"]["width"], FILM[0])
        self.assertEqual(ledger["optics"]["lens_mm"], 36.0)

    def test_equivalent_producer_spellings_resolve_to_one_file(self):
        producer = "view-u2/view.py"
        lane = self.lane(frames=(1,), shots={"projection_api": str(
            (self.tmp / "lane" / producer).resolve())})
        witness = self.witness(lane, producer=producer)
        facts, view = self.load(lane, witness,
                                recording={"producer": "./" + producer})
        self.assertEqual(len(view.route["declarations"]), 2)
        for entry in view.route["declarations"]:
            self.assertEqual(entry["path"], str(lane.producer_path.resolve()))
            self.assertEqual(entry["sha256"], self.identity(lane)["sha256"])
        self.assertIn("lane:SHOTS.json:projection_api",
                      [entry["declared_by"] for entry in view.route["declarations"]])
        self.assertIn("caller",
                      [entry["declared_by"] for entry in view.route["declarations"]])
        self.assertAlmostEqual(view(1, "shot").project(VISOR_WORLD)[0][0],
                               VISOR_FILM_PIXEL[0], places=6)

    def test_review_inputs_and_the_lane_are_not_written(self):
        lane = self.lane(frames=(2,))
        inputs = Path(adapter.__file__).resolve().parent

        def snapshot(root):
            return {str(path): sha256(path.read_bytes()).hexdigest()
                    for path in sorted(root.rglob("*")) if path.is_file()}

        inputs_before, lane_before = snapshot(inputs), snapshot(lane.root)
        facts, view = self.load(lane, self.witness(lane))
        self.assertIsNotNone(view(2, "shot"))
        self.assertEqual(snapshot(inputs), inputs_before)
        self.assertEqual(snapshot(lane.root), lane_before)

    def test_the_witness_itself_can_be_pinned_by_the_caller(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        pinned = {"path": str(witness), "sha256": sha256(witness.read_bytes()).hexdigest()}
        facts, view = self.load(lane, pinned)
        self.assertEqual(view.route["witness"]["sha256"], pinned["sha256"])
        self.assertEqual(view.route["witness"]["poses"], 1)


class SnapshotsLane(Base):
    """A recorded lane in the `snapshots.jsonl` layout, still without facts."""

    def test_every_role_the_witness_pins_is_admitted(self):
        lane = self.lane(layout="snapshots", frames=(1,))
        witness = self.witness(lane)
        facts, view = self.load(lane, witness)
        self.assertIsNone(facts[1])
        shot = view(1, "shot")
        pixel, depth, _ = shot.project(VISOR_WORLD)
        self.assertAlmostEqual(pixel[0], VISOR_FILM_PIXEL[0], places=6)
        self.assertAlmostEqual(depth, VISOR_DEPTH_M, places=9)
        eye = view(1, "eye_right")
        self.assertEqual(eye.camera, EYE_NAMES["right"])
        center, eye_depth, status = eye.project((0.09, 1.0, 1.2))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(center[0], 256.0, places=6)
        self.assertAlmostEqual(center[1], 242.0, places=6)
        self.assertAlmostEqual(eye_depth, 1.0, places=9)
        self.assertEqual(view.bound(1, "eye_left")["role"], "eye_left")

    def test_a_pose_the_witness_does_not_pin_is_refused(self):
        lane = self.lane(layout="snapshots", frames=(1,))
        witness = self.witness(lane, poses={(1, "shot"): lane.records[(1, "shot")]})
        _, view = self.load(lane, witness)
        self.assertIsNotNone(view(1, "shot"))
        refused = self.refused("witness_unwitnessed", view, 1, "eye_right")
        self.assertIn("not admitted", refused.reason)

    def test_a_pinned_pose_the_recording_no_longer_serves_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, poses={(1, "eye_right"): lane.records[(1, "shot")]})
        refused = self.refused("witness_pose_absent", self.load, lane, witness)
        self.assertIn("no longer serves", refused.reason)


class PinnedDimensions(Base):
    """The pin covers transform, effective projection, optics, aspect and crop."""

    def test_the_digest_changes_with_every_pinned_dimension(self):
        base = record(RIG_WORLD_FROM_CAMERA)
        reference = binding.pinned_pose(base, 1, "shot", camera=SHOT_NAME)["sha256"]
        variants = {
            "transform": record(moved(0.01)),
            "optics.lens_mm": record(RIG_WORLD_FROM_CAMERA, lens=43.0),
            "optics.sensor_fit": record(RIG_WORLD_FROM_CAMERA, fit="VERTICAL"),
            "gate.pixel_aspect_x": record(RIG_WORLD_FROM_CAMERA, aspect=(2.0, 1.0)),
            "gate.crop": record(RIG_WORLD_FROM_CAMERA, crop=CROP),
        }
        for name, variant in variants.items():
            with self.subTest(name):
                self.assertNotEqual(
                    binding.pinned_pose(variant, 1, "shot", camera=SHOT_NAME)["sha256"],
                    reference)
        self.assertEqual(binding.pinned_pose(base, 1, "shot", camera=SHOT_NAME)["sha256"],
                         reference)
        # a matrix-only edit is a different projection, hence a different pin
        edited = record(RIG_WORLD_FROM_CAMERA)
        edited["projection_matrix"] = list(edited["projection_matrix"])
        edited["projection_matrix"][0] *= 1.1
        self.assertNotEqual(
            binding.pinned_pose(edited, 1, "shot", camera=SHOT_NAME)["sha256"], reference)

    def test_the_pinned_producer_is_the_supplied_module_identity(self):
        # the gate reuses the accepted binder rather than restating its constants
        self.assertIs(binding.calibration, calibration)
        self.assertEqual(calibration.CALIBRATED_MODULE["name"], "view-u2/view.py")
        self.assertEqual(calibration.CALIBRATED_MODULE["sha256"],
                         "5d3bd9664eafd35f28aef802c3d3fb85623fb49aa809b263fe4908e529000a40")
        self.assertEqual(binding.READER_NAME, "review/inputs/recorded_view.py")
        self.assertEqual(binding.WITNESS_SCHEMA, "rea.recorded-witness/v1")
        self.assertEqual(Path(recorded_view.__file__).name, "recorded_view.py")

    def test_an_optic_pinned_as_an_integer_agrees(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, poses={(1, "shot"): record(RIG_WORLD_FROM_CAMERA,
                                                                lens=36)})
        _, view = self.load(lane, witness)
        self.assertEqual(view(1, "shot").optics["lens_mm"], 36.0)

    def test_the_same_pose_pins_the_same_bytes_through_a_caller_gate(self):
        lane = self.lane(frames=(1,))
        pose = lane.records[(1, "shot")]
        issued = binding.pinned_pose(pose, 1, "shot", camera=SHOT_NAME)
        _, view = self.load(lane, self.witness(lane), {1: (FILM[0], FILM[1], None)})
        served = binding.pose_document(1, "shot", view(1, "shot"))
        self.assertEqual(dict(served, sha256=binding.pose_digest(served)), issued)


class Refusals(Base):
    """Every negative contrast: what a witness refuses, and why it must."""

    def test_a_recorded_lane_without_a_witness_is_unqualified(self):
        lane = self.lane(frames=(1,))
        refused = self.refused("witness_absent", binding.load_inputs, lane.root,
                               RECORDED_VIEW, None, fixture=True,
                               calibrated=self.identity(lane))
        self.assertIn("stays unqualified", refused.reason)

    def test_a_witness_for_another_lane_is_refused(self):
        first = self.lane(name="first", frames=(1,))
        second = self.lane(name="second", frames=(1,))
        witness = self.witness(first)
        refused = self.refused("witness_lane_mismatch", self.load, second, witness)
        self.assertIn(str(first.root.resolve()), refused.reason)

    def test_a_witness_for_another_reader_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, reader="0" * 64)
        refused = self.refused("witness_reader_mismatch", self.load, lane, witness)
        self.assertIn(RECORDED_DIGEST, refused.reason)

    def test_a_witness_with_a_stale_digest_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["poses"][0]["sha256"] = "1" * 64
        witness = self.tmp / "stale.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn("stale digest", refused.reason)

    def test_a_witness_changed_after_the_caller_pinned_it_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        pinned = {"path": str(witness),
                  "sha256": sha256(witness.read_bytes()).hexdigest()}
        document = json.loads(witness.read_text())
        document["reader"]["name"] = "another/reader.py"
        witness.write_text(json.dumps(document))
        self.refused("witness_changed", self.load, lane, pinned)

    def test_a_changed_recording_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        row = json.loads(lane.delivery_row(1).read_text())
        lane.delivery_row(1).write_text(json.dumps(row, indent=2))
        refused = self.refused("recording_mismatch", self.load, lane, witness)
        self.assertIn("changed after it was witnessed", refused.reason)

    def test_a_recording_the_reader_never_read_is_refused(self):
        lane = self.lane(frames=(1,))
        (lane.root / "notes.txt").write_text("not a recording\n")
        witness = self.witness(lane,
                               recording=lane.recording + ["notes.txt"])
        refused = self.refused("recording_unconsumed", self.load, lane, witness)
        self.assertIn("never read it", refused.reason)

    def test_a_stale_pose_served_for_another_frame_is_refused(self):
        lane = self.lane(frames=TWO_FRAMES)
        witness = self.witness(lane)
        stale = json.loads(lane.delivery_row(1).read_text())["view"]
        lane.rewrite_delivery(2, view=stale)
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("frame 2 shot: transform", refused.reason)

    def test_a_view_matrix_edit_alone_is_refused(self):
        """The matrix project/ray use, held only to an affine tolerance, is pinned."""
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        row = json.loads(lane.delivery_row(1).read_text())
        row["view"]["view_matrix"] = list(row["view"]["view_matrix"])
        row["view"]["view_matrix"][3] += 9e-5
        lane.delivery_row(1).write_text(json.dumps(row))
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("view_matrix", refused.reason)

    def test_a_witness_that_does_not_pin_a_file_it_serves_is_refused(self):
        lane = self.lane(frames=TWO_FRAMES)
        witness = self.witness(lane, recording=[lane.recording[0]])
        refused = self.refused("recording_unpinned", self.load, lane, witness)
        self.assertIn("covers the whole recording", refused.reason)

    def test_a_witness_that_names_another_reader_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["reader"]["name"] = "view-u3/view.py"
        witness = self.tmp / "other-reader.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_reader_mismatch", self.load, lane, witness)
        self.assertIn(binding.READER_NAME, refused.reason)

    def test_a_reader_name_that_is_another_path_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["reader"]["name"] = str(self.tmp / "elsewhere" / "recorded_view.py")
        (self.tmp / "elsewhere").mkdir()
        (self.tmp / "elsewhere" / "recorded_view.py").write_bytes(
            RECORDED_VIEW.read_bytes())
        witness = self.tmp / "elsewhere-reader.json"
        witness.write_text(json.dumps(document))
        self.refused("witness_reader_mismatch", self.load, lane, witness)

    def test_a_reader_name_that_only_looks_like_a_tail_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["reader"]["name"] = ".../recorded_view.py"
        witness = self.tmp / "dotted-reader.json"
        witness.write_text(json.dumps(document))
        self.refused("witness_reader_mismatch", self.load, lane, witness)

    def test_the_pinned_pose_format_is_the_documented_one(self):
        self.assertEqual(binding.POSE_KEYS,
                         ("frame", "role", "camera", "gate", "optics", "projection",
                          "transform", "view_matrix"))
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["poses"][0].pop("view_matrix")
        witness = self.tmp / "short-pose.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn("no 'view_matrix'", refused.reason)

    def test_shots_or_the_producer_cannot_be_claimed_as_the_recording(self):
        for name in ("SHOTS.json", "view-u2/view.py"):
            with self.subTest(name):
                lane = self.lane(name="lane-" + name.replace("/", "-"),
                                 frames=(1,), shots={"projection_api": "view-u2/view.py"})
                witness = self.witness(lane, recording=[name],
                                       name="claimed-" + name.replace("/", "-") + ".json")
                refused = self.refused("recording_unconsumed", self.load, lane, witness)
                self.assertIn("never read it", refused.reason)

    def test_a_gate_entry_with_an_unknown_key_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["poses"][0]["gate"]["zoom"] = 2.0
        witness = self.tmp / "gate-key.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn("zoom", refused.reason)

    def test_a_recording_over_the_gate_limit_is_refused_before_it_is_read(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        original = binding.MAX_RECORD_BYTES
        self.addCleanup(setattr, binding, "MAX_RECORD_BYTES", original)
        binding.MAX_RECORD_BYTES = 8
        refused = self.refused("recording_too_large", self.load, lane, witness)
        self.assertIn("cannot verify", refused.reason)

    def test_a_second_admission_is_the_same_admission(self):
        # frame 2 is not witnessed: reading its matte makes the reader open a row the
        # witness does not pin, which an unguarded second admit() would refuse
        lane = self.lane(frames=TWO_FRAMES)
        witness = self.witness(lane, poses={(1, "shot"): lane.records[(1, "shot")]},
                               recording=[lane.recording[0]])
        facts, view = self.load(lane, witness)
        self.assertEqual(facts.mask(2, "eye-right").shape, (FILM[1], FILM[0]))
        self.assertIs(view.admit(), view)
        self.assertIsNotNone(view(1, "shot"))

    def test_a_witness_with_another_schema_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, schema="rea.recorded-witness/v2")
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn(binding.WITNESS_SCHEMA, refused.reason)

    def test_a_witness_pose_with_an_unknown_claim_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["poses"][0]["extra_claim"] = "trust me"
        witness = self.tmp / "unknown-key.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn("unknown", refused.reason)

    def test_a_pinned_recording_that_is_no_longer_on_this_host_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["recording"].append({"path": ".runtime/delivery/0009.json",
                                      "sha256": "5" * 64})
        witness = self.tmp / "vanished.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("recording_mismatch", self.load, lane, witness)
        self.assertIn("changed after it was witnessed", refused.reason)

    def test_a_caller_declaration_with_another_digest_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        refused = self.refused("producer_mismatch", self.load, lane, witness,
                               recording={"producer": lane.producer_name,
                                          "sha256": "4" * 64})
        self.assertIn("pins", refused.reason)

    def test_a_frame_the_media_asserts_must_be_pinned_before_any_pose(self):
        lane = self.lane(frames=TWO_FRAMES)
        witness = self.witness(lane, poses={(1, "shot"): lane.records[(1, "shot")]})
        refused = self.refused("witness_unwitnessed", self.load, lane, witness,
                               {2: (FILM[0], FILM[1], None)})
        self.assertIn("not admitted", refused.reason)

    def test_an_optic_that_is_not_a_number_is_refused_with_a_code(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        row = json.loads(lane.delivery_row(1).read_text())
        row["view"]["optics"]["type"] = float("nan")
        lane.delivery_row(1).write_text(json.dumps(row))
        refused = self.refused("view_record_invalid", self.load, lane, witness)
        self.assertIn("cannot be read as a calibration", refused.reason)

    def test_a_matrix_only_edit_is_refused(self):
        """The accepted binder's re-derivation refuses this before the witness runs;
        the optics swap and the view-matrix edit above are the classes only the
        witness catches."""
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        row = json.loads(lane.delivery_row(1).read_text())
        row["view"]["projection_matrix"] = list(row["view"]["projection_matrix"])
        row["view"]["projection_matrix"][0] *= 1.1
        lane.delivery_row(1).write_text(json.dumps(row))
        refused = self.refused("projection_mismatch", self.load, lane, witness)
        self.assertIn("effective projection matrix", refused.reason)

    def test_an_optics_swap_under_the_same_camera_name_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        lane.rewrite_delivery(1, view=record(moved(0.05), lens=43.0))
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("optics.lens_mm", refused.reason)
        self.assertIn("43.0", refused.reason)

    def test_a_camera_moved_with_its_matrix_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        lane.rewrite_delivery(1, view=record(moved(0.25)))
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("transform", refused.reason)

    def test_a_changed_pixel_aspect_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        lane.rewrite_delivery(1, view=record(moved(0.05), aspect=(2.0, 1.0)))
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("gate.pixel_aspect_x", refused.reason)

    def test_a_shifted_crop_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        shifted = (101, 60, 421, 240)
        lane.rewrite_delivery(1, view=record(moved(0.05), crop=shifted))
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("gate.crop", refused.reason)
        self.assertIn("101", refused.reason)

    def test_a_stand_in_identity_cannot_be_declared_for_a_real_lane(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        self.refused("identity_without_fixture", binding.load_inputs, lane.root,
                     RECORDED_VIEW, None, witness=witness, fixture=False,
                     calibrated=self.identity(lane))

    def test_a_pinned_camera_that_is_not_the_served_one_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, cameras={"shot": "CINE FIX \u00b7 Other"})
        refused = self.refused("witness_pose_mismatch", self.load, lane, witness)
        self.assertIn("camera", refused.reason)

    def test_a_witness_that_pins_one_pose_twice_is_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["poses"].append(dict(document["poses"][0]))
        witness = self.tmp / "duplicate.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("witness_invalid", self.load, lane, witness)
        self.assertIn("twice", refused.reason)

    def test_a_witness_whose_producer_is_not_on_this_host_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane, producer="view-u9/view.py")
        refused = self.refused("producer_missing", self.load, lane, witness)
        self.assertIn("no such file is on this host", refused.reason)

    def test_no_view_module_at_all_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        refused = self.refused("view_module_missing", binding.load_inputs, lane.root,
                               self.tmp / "absent_view.py", None, witness=witness,
                               fixture=True, calibrated=self.identity(lane))
        self.assertIn("is not a file", refused.reason)

    def test_a_witness_inside_the_lane_is_refused(self):
        lane = self.lane(frames=(1,))
        inside = lane.root / "witness.json"
        inside.write_text(json.dumps(witness_document(lane)))
        refused = self.refused("witness_not_independent", self.load, lane, inside)
        self.assertIn("cannot carry the pin", refused.reason)

    def test_a_foreign_producer_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        refused = self.refused("witness_producer_foreign", binding.load_inputs,
                               lane.root, RECORDED_VIEW, None, witness=witness,
                               fixture=False)
        self.assertIn(calibration.CALIBRATED_MODULE["sha256"], refused.reason)

    def test_producer_bytes_that_are_not_the_witness_digest_are_refused(self):
        lane = self.lane(frames=(1,))
        document = witness_document(lane)
        document["producer"]["sha256"] = "2" * 64
        witness = self.tmp / "foreign.json"
        witness.write_text(json.dumps(document))
        refused = self.refused("producer_mismatch", self.load, lane, witness)
        self.assertIn("changed after the recording was witnessed", refused.reason)

    def test_a_lane_declaration_that_resolves_to_another_file_is_refused(self):
        lane = self.lane(frames=(1,),
                         shots={"projection_api": "view-u3/view.py"})
        (lane.root / "view-u3").mkdir()
        (lane.root / "view-u3" / "view.py").write_text(OTHER_PRODUCER_TEXT)
        witness = self.witness(lane)
        refused = self.refused("producer_disagreement", self.load, lane, witness)
        self.assertIn("one recording, one producer", refused.reason)

    def test_a_caller_pin_cannot_replace_the_witness(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        self.refused("recording_invalid", self.load, lane, witness,
                     recording={"producer": "view-u2/view.py",
                                "records": {lane.recording[0]: "3" * 64}})

    def test_a_reader_that_is_not_the_shipped_one_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        copy = self.tmp / "recorded_view.py"
        copy.write_bytes(RECORDED_VIEW.read_bytes() + b"\n")
        refused = self.refused("view_module_untrusted", binding.load_inputs, lane.root,
                               copy, None, witness=witness, fixture=True,
                               calibrated=self.identity(lane))
        self.assertIn("cannot produce this lane's calibration", refused.reason)

    def test_a_fixture_that_does_not_declare_its_identity_is_refused(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        self.refused("fixture_identity_invalid", binding.load_inputs, lane.root,
                     RECORDED_VIEW, None, witness=witness, fixture=True)

    def test_no_pose_is_served_when_the_witness_cannot_be_read(self):
        lane = self.lane(frames=(1,))
        self.refused("witness_missing", self.load, lane, self.tmp / "absent.json")


class AcceptedBinderContrast(Base):
    """What the accepted binder serves, this gate refuses -- the review's finding.

    `review.calibration.binding` admits a recording through the producer
    declaration.  On the same owned lane it serves a pose carried in from another
    frame and an optics swap under the same camera name; the witness refuses both.
    That contrast is the reason recorded-mode admission was split out.
    """

    def accepted(self, fixture):
        return calibration.load_inputs(fixture.root, RECORDED_VIEW, None, fixture=True,
                                       calibrated=self.identity(fixture),
                                       recording={"producer": fixture.producer_name})

    def test_the_accepted_binder_serves_the_stale_pose_this_gate_refuses(self):
        lane = self.lane(frames=TWO_FRAMES)
        witness = self.witness(lane)
        stale = json.loads(lane.delivery_row(1).read_text())["view"]
        lane.rewrite_delivery(2, view=stale)
        accepted_facts, accepted = self.accepted(lane)
        accepted_facts.mask(2, "eye-right")
        served = accepted(2, "shot")
        self.assertIsNotNone(served)
        self.assertAlmostEqual(served.world_from_camera[0, 3], 0.0, places=9)
        self.assertAlmostEqual(served.project(VISOR_WORLD)[0][0], VISOR_FILM_PIXEL[0],
                               places=6)
        self.refused("witness_pose_mismatch", self.load, lane, witness)

    def test_the_accepted_binder_serves_the_optics_swap_this_gate_refuses(self):
        lane = self.lane(frames=(1,))
        witness = self.witness(lane)
        lane.rewrite_delivery(1, view=record(RIG_WORLD_FROM_CAMERA, lens=43.0))
        accepted_facts, accepted = self.accepted(lane)
        accepted_facts.mask(1, "eye-right")
        self.assertEqual(accepted(1, "shot").optics["lens_mm"], 43.0)
        self.assertAlmostEqual(accepted.bound(1)["optics"]["lens_mm"], 43.0, places=9)
        self.refused("witness_pose_mismatch", self.load, lane, witness)


if __name__ == "__main__":
    unittest.main()
