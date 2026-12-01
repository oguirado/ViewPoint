# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the review input adapter and its recorded-view reader.

The rig is the cited one (CTX_RV_fixtures.md:91-104): 640x360 film, 36 mm lens,
sensor 36x24, AUTO, near 0.1/far 100, camera at (0, -3.2, 1.2) looking along +Y.
It gives 200.00 px/m at 3.2 m and puts the visor landmark (0, 0, 1.2) at
(320.000, 180.000).  Nothing here reads, imports or renders a lane on disk.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
import zlib

import numpy as np

from review.inputs import adapter, recorded_view

RECORDED_VIEW = Path(adapter.__file__).resolve().with_name("recorded_view.py")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

FILM = (640, 360)
RIG_WORLD_FROM_CAMERA = (1.0, 0.0, 0.0, 0.0,
                         0.0, 0.0, -1.0, -3.2,
                         0.0, 1.0, 0.0, 1.2,
                         0.0, 0.0, 0.0, 1.0)
EYE_WORLD_FROM_CAMERA = {"right": (1.0, 0.0, 0.0, 0.09,
                                   0.0, 0.0, -1.0, 0.0,
                                   0.0, 1.0, 0.0, 1.2,
                                   0.0, 0.0, 0.0, 1.0),
                         "left": (1.0, 0.0, 0.0, -0.07,
                                  0.0, 0.0, -1.0, 0.0,
                                  0.0, 1.0, 0.0, 1.2,
                                  0.0, 0.0, 0.0, 1.0)}
SHOT_NAME = "CINE FIX \u00b7 Shot"
EYE_NAMES = {"right": "U2 | Right eye POV", "left": "U2 | Left eye POV"}
VISOR_CENTROID = (320.0, 180.0)
RIG_PX_PER_M = 200.0
VISOR_PIXELS = 144
HEAD_PIXELS = 1804
EYE_PIXELS = 208


def pose(world_from_camera, raster, lens, near, far):
    """The `to_record` shape view-u2/view.py:209 serializes, for a landscape gate."""
    matrix = np.array(world_from_camera, dtype=float).reshape(4, 4)
    view = np.linalg.inv(matrix)
    sensor = 36.0
    scale = lens * raster[0] / sensor
    projection = np.zeros((4, 4), dtype=float)
    projection[0, 0] = 2.0 * scale / raster[0]
    projection[1, 1] = 2.0 * scale / raster[1]
    projection[2, 2] = -(far + near) / (far - near)
    projection[2, 3] = -2.0 * far * near / (far - near)
    projection[3, 2] = -1.0
    return {
        "status": "resolved",
        "world_from_camera": matrix.reshape(-1).tolist(),
        "view_matrix": view.reshape(-1).tolist(),
        "projection_matrix": projection.reshape(-1).tolist(),
        "raster": {"width": raster[0], "height": raster[1], "pixel_aspect_x": 1.0,
                   "pixel_aspect_y": 1.0, "crop": None},
        "optics": {"type": "PERSP", "lens_mm": lens, "sensor_width_mm": 36.0,
                   "sensor_height_mm": 24.0, "sensor_fit": "AUTO", "shift_x": 0.0,
                   "shift_y": 0.0, "near_m": near, "far_m": far},
    }


def shot_pose():
    return pose(RIG_WORLD_FROM_CAMERA, FILM, 36.0, 0.1, 100.0)


def eye_pose(side):
    return pose(EYE_WORLD_FROM_CAMERA[side], (512, 484), 30.0, 0.008, 100.0)


def facts_document(frame, camera_name):
    return {
        "schema": "rp4.sn-view-u1.frame/v1",
        "frame": frame,
        "seconds": (frame - 1) / 24.0,
        "camera": {"object": camera_name,
                   "world_from_camera": list(RIG_WORLD_FROM_CAMERA),
                   "lens_mm": 36.0, "sensor_mm": [36.0, 24.0], "sensor_fit": "AUTO",
                   "shift_xy": [0.0, 0.0], "focus_distance_m": 3.2, "aperture_fstop": 4.0},
        "world_from_bone": {},
        "eyes": {
            "Right": {"bone": "VIEW | Right ocular", "mesh": "FACE | Right eye",
                      "position_m": [0.09, 0.0, 1.2], "axis_world": [0.0, 1.0, 0.0],
                      "aim_error_deg": 0.0, "lens_landmark_m": [0.09, 0.0, 1.2],
                      "lens_center_image_xy": [0.5, 0.5],
                      "lens_center_camera_depth_m": 3.2},
            "Left": {"bone": "VIEW | Left ocular", "mesh": "FACE | Left eye",
                     "position_m": [-0.07, 0.0, 1.2], "axis_world": [0.0, 1.0, 0.0],
                     "aim_error_deg": 0.0, "lens_landmark_m": [-0.07, 0.0, 1.2],
                     "lens_center_image_xy": [0.5, 0.5],
                     "lens_center_camera_depth_m": 3.2},
        },
        "play_cap_position_m": [0.09, 0.40, 1.20],
    }


def rest_document():
    return {"schema": "rp4.sn-view-u1b.rest/v1",
            "coordinates": "Blender world meters; neutral armature REST pose",
            "center_m": [0.0, 0.0, 1.2], "forward_world": [0.0, 1.0, 0.0],
            "up_world": [0.0, 0.0, 1.0], "sagittal_normal_world": [1.0, 0.0, 0.0],
            "neutral_visor_angle_deg": 0.0, "eye_mirror_error_mm": 0.0}


def disc(radius, centre):
    height, width = FILM[1], FILM[0]
    rows, columns = np.mgrid[0:height, 0:width]
    distance = (columns + 0.5 - centre[0]) ** 2 + (rows + 0.5 - centre[1]) ** 2
    return (distance <= radius * radius)


def role_pass(role):
    """The lane's 1920-gate geometry, drawn at the rig gate (CTX_RV_fixtures.md:99-101)."""
    height, width = FILM[1], FILM[0]
    picture = np.zeros((height, width), dtype=np.uint8)
    if role == "head":
        picture[disc(24.0, VISOR_CENTROID)] = 255
    elif role == "visor":
        picture[174:186, 314:326] = 255
    elif role == "eye-right":
        picture[disc(8.0, (334.0, 180.0))] = 255
    elif role == "eye-left":
        picture[disc(8.0, (306.0, 180.0))] = 255
    elif role == "dome-aov":
        picture[40:320, 100:540] = 255
    else:
        raise AssertionError(role)
    return picture


def contributor_index():
    height, width = FILM[1], FILM[0]
    index = np.zeros((height, width), dtype=np.uint8)
    index[disc(24.0, VISOR_CENTROID)] = 1
    index[174:186, 314:326] = 2
    index[disc(8.0, (334.0, 180.0))] = 3
    index[disc(8.0, (306.0, 180.0))] = 4
    return index


def _chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def png_gray8(picture, filter_type=0):
    array = np.asarray(picture, dtype=np.uint8)
    height, width = array.shape
    raw = bytearray()
    previous = np.zeros(width, dtype=np.int64)
    for row in array.astype(np.int64):
        left = np.concatenate(([0], row[:-1]))
        above_left = np.concatenate(([0], previous[:-1]))
        if filter_type == 0:
            filtered = row
        elif filter_type == 1:
            filtered = row - left
        elif filter_type == 2:
            filtered = row - previous
        elif filter_type == 3:
            filtered = row - ((left + previous) >> 1)
        elif filter_type == 4:
            estimate = left + previous - above_left
            pa = np.abs(estimate - left)
            pb = np.abs(estimate - previous)
            pc = np.abs(estimate - above_left)
            predictor = np.where((pa <= pb) & (pa <= pc), left,
                                 np.where(pb <= pc, previous, above_left))
            filtered = row - predictor
        else:
            raise AssertionError(filter_type)
        raw.append(filter_type)
        raw.extend((filtered & 0xFF).astype(np.uint8).tobytes())
        previous = row
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw))) + _chunk(b"IEND", b""))


def png_gray16(picture):
    array = np.asarray(picture, dtype=np.uint16)
    height, width = array.shape
    raw = bytearray()
    for row in array:
        raw.append(0)
        raw.extend(row.astype(">u2").tobytes())
    header = struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw))) + _chunk(b"IEND", b""))


def centroid(picture):
    rows, columns = np.nonzero(picture)
    return (float(columns.mean() + 0.5), float(rows.mean() + 0.5))


class Lane:
    """A synthetic lane in a temporary directory, in one of the recorded layouts.

    `pose_root` splits the lane the way the workspace does: facts and mattes stay
    under `root`, while the recorded poses (``snapshots.jsonl`` or
    ``.runtime/delivery``) live in the sibling lane `pose_root`.
    """

    def __init__(self, root, layout="coverage", frames=(1, 2), camera=SHOT_NAME,
                 eyes=True, rest=True, pose_root=None, facts=True):
        self.root = Path(root)
        self.pose_root = Path(pose_root) if pose_root is not None else None
        self.records_root = self.pose_root or self.root
        self.frames = tuple(frames)
        self.camera = camera
        self.root.mkdir(parents=True, exist_ok=True)
        self.records_root.mkdir(parents=True, exist_ok=True)
        if facts:
            (self.root / "facts").mkdir(parents=True)
            for frame in self.frames:
                self.write_facts(frame, facts_document(frame, camera))
            if rest:
                (self.root / "rest-frame.json").write_text(json.dumps(rest_document()))
        self.bindings = {}
        if layout == "coverage":
            self.write_coverage()
            self.write_snapshots(eyes)
        elif layout == "poses":
            self.write_snapshots(eyes)
        elif layout == "delivery":
            self.write_delivery()
        elif layout == "facts":
            pass
        else:
            raise AssertionError(layout)

    def write_facts(self, frame, document):
        path = self.root / "facts" / f"{frame:04d}.json"
        path.write_text(json.dumps(document))

    def write_coverage(self):
        coverage = self.root / "evidence" / "coverage"
        coverage.mkdir(parents=True)
        lines = []
        for frame in self.frames:
            files = {}
            for role in adapter.ROLES:
                name = f"{role}-{frame:04d}.png"
                data = png_gray8(role_pass(role))
                (coverage / name).write_bytes(data)
                files[f"evidence/coverage/{name}"] = sha256(data).hexdigest()
            lines.append(json.dumps({"frame": frame, "files": files}))
        self.bindings["render-frames"] = self.root / "evidence" / "render-frames.jsonl"
        self.bindings["render-frames"].write_text("\n".join(lines) + "\n")

    def write_snapshots(self, eyes):
        rows = []
        for frame in self.frames:
            views = {self.camera: shot_pose()}
            if eyes:
                views[EYE_NAMES["right"]] = eye_pose("right")
                views[EYE_NAMES["left"]] = eye_pose("left")
            views["U2 | Oblique"] = eye_pose("right")
            rows.append(json.dumps({"schema": "rp4.sn-view-u2.snapshot/v1", "frame": frame,
                                    "seconds": (frame - 1) / 24.0,
                                    "camera": {"object": self.camera}, "views": views}))
        self.bindings["snapshots"] = self.records_root / "snapshots.jsonl"
        self.bindings["snapshots"].write_text("\n".join(rows) + "\n")

    def write_delivery(self):
        mattes = self.root / ".runtime" / "mattes"
        delivery = self.records_root / ".runtime" / "delivery"
        mattes.mkdir(parents=True)
        delivery.mkdir(parents=True)
        for frame in self.frames:
            files = {}
            for side in ("left", "right"):
                name = f"eye-{side}-{frame:04d}.png"
                data = png_gray8(role_pass(f"eye-{side}"))
                (mattes / name).write_bytes(data)
                files[f".runtime/mattes/{name}"] = sha256(data).hexdigest()
            (delivery / f"{frame:04d}.json").write_text(json.dumps({
                "frame": frame, "camera": self.camera, "files": files, "view": shot_pose()}))
        self.bindings["delivery"] = delivery

    def pass_file(self, name, picture):
        directory = self.root / "passes"
        directory.mkdir(exist_ok=True)
        path = directory / name
        path.write_bytes(png_gray8(picture))
        return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-inputs-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def lane(self, name="lane", **kwargs):
        return Lane(self.tmp / name, **kwargs)

    def load(self, lane, rasters=None, **kwargs):
        return adapter.load_inputs(lane.root, RECORDED_VIEW, rasters,
                                   view_lane=lane.pose_root, **kwargs)

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(adapter.InputRefused) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return caught.exception


class RigProjection(Base):
    def test_rig_reproduces_the_cited_scale_and_visor_pixel(self):
        facts, view = self.load(self.lane())
        shot = view(1, "shot")
        self.assertIsNotNone(shot)
        self.assertEqual(shot.raster.extent, FILM)
        self.assertAlmostEqual(shot.projection_matrix[0][0], 2.0, places=9)
        self.assertAlmostEqual(shot.projection_matrix[1][1], 32.0 / 9.0, places=9)
        pixel, depth, status = shot.project((0.0, 0.0, 1.2))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(depth, 3.2, places=9)
        self.assertAlmostEqual(pixel[0], VISOR_CENTROID[0], places=9)
        self.assertAlmostEqual(pixel[1], VISOR_CENTROID[1], places=9)
        moved = shot.project((1.0 / RIG_PX_PER_M, 0.0, 1.2))[0]
        self.assertAlmostEqual(moved[0] - VISOR_CENTROID[0], 1.0, places=9)
        self.assertAlmostEqual(shot.project((0.0, -0.2, 1.2))[1], 3.0, places=12)
        self.assertAlmostEqual(shot.to_record()["optics"]["lens_mm"], 36.0, places=9)

    def test_shifted_crop_reports_crop_local_pixels(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (100, 60, 420, 240))})
        shot = view(1, "shot")
        self.assertEqual(shot.raster.extent, (320, 180))
        pixel, _, status = shot.project((0.0, 0.0, 1.2))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], 220.0, places=9)
        self.assertAlmostEqual(pixel[1], 120.0, places=9)
        # The eye panel is its own gate and is never cropped by the media raster.
        eye = view(1, "eye_right")
        self.assertEqual(eye.raster.extent, (512, 484))
        self.assertAlmostEqual(eye.project((0.09, 0.40, 1.20))[0][0], 256.0, places=6)

    def test_crop_boundary_is_half_open(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (128, 64, 448, 244))})
        shot = view(1, "shot")
        inside, _, status = shot.project(((128.0 - 320.0) / RIG_PX_PER_M, 0.0, 1.2))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(inside[0], 0.0, places=9)
        pixel, depth, status = shot.project(((127.5 - 320.0) / RIG_PX_PER_M, 0.0, 1.2))
        self.assertEqual(status, "outside_crop")
        self.assertIsNone(pixel)
        self.assertAlmostEqual(depth, 3.2, places=9)

    def test_inverse_ray_round_trips_through_every_projection(self):
        facts, view = self.load(self.lane())
        shot = view(1, "shot")
        for world in ((0.0, 0.0, 1.2), (0.5, 0.1, 1.4), (-1.0, 0.2, 1.0), (1.0, 0.5, 1.5)):
            with self.subTest(world=world):
                pixel, depth, status = shot.project(world)
                self.assertEqual(status, "in_frame")
                origin, direction = shot.ray(pixel)
                self.assertAlmostEqual(float(np.linalg.norm(direction)), 1.0, places=12)
                np.testing.assert_allclose(origin, (0.0, -3.2, 1.2), atol=1e-12)
                offset = np.array(world, dtype=float) - origin
                forward = float(offset @ direction)
                self.assertGreater(forward, 0.0)
                residual = offset - forward * direction
                self.assertLess(float(np.linalg.norm(residual)), 1e-9)
                self.assertAlmostEqual(forward, float(np.linalg.norm(offset)), places=9)

    def test_ray_rejects_pixels_outside_the_gate(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (100, 60, 420, 240))})
        shot = view(1, "shot")
        self.assertIsNone(shot.ray((-0.001, 10.0)))
        self.assertIsNone(shot.ray((320.0, 10.0)))
        self.assertIsNone(shot.ray((float("nan"), 10.0)))
        self.assertIsNone(shot.ray((1.0, 2.0, 3.0)))
        self.assertIsNotNone(shot.ray((0.0, 0.0)))

    def test_inverse_ray_round_trips_inside_a_cropped_gate(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (100, 60, 420, 240))})
        shot = view(1, "shot")
        self.assertEqual(shot.raster.extent, (320, 180))
        for world in ((0.0, 0.0, 1.2), (0.5, 0.1, 1.4), (-1.0, 0.2, 1.0)):
            with self.subTest(world=world):
                pixel, depth, status = shot.project(world)
                self.assertEqual(status, "in_frame")
                self.assertTrue(0.0 <= pixel[0] < 320.0 and 0.0 <= pixel[1] < 180.0)
                origin, direction = shot.ray(pixel)
                self.assertAlmostEqual(float(np.linalg.norm(direction)), 1.0, places=12)
                offset = np.array(world, dtype=float) - origin
                forward = float(offset @ direction)
                self.assertGreater(forward, 0.0)
                residual = offset - forward * direction
                self.assertLess(float(np.linalg.norm(residual)), 1e-9)
        # The crop origin is added back exactly once: film column 100 is local 0,
        # which is left of the optical axis, and column 420 (local 320) is out.
        origin, direction = shot.ray((0.0, 0.0))
        np.testing.assert_allclose(origin, (0.0, -3.2, 1.2), atol=1e-12)
        self.assertLess(float(direction[0]), 0.0)
        self.assertIsNone(shot.ray((320.0, 0.0)))

    def shifted_gate(self, translate=(64.0, 72.0)):
        """The shot pose through an off-centre gate: P[0][2] and P[1][2] are not 0."""
        record = shot_pose()
        record["projection_matrix"][2] = -2.0 * translate[0] / FILM[0]
        record["projection_matrix"][6] = 2.0 * translate[1] / FILM[1]
        return record

    def test_inverse_ray_round_trips_through_a_shifted_frustum(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        rows[0]["views"][SHOT_NAME] = self.shifted_gate()
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        shot = view(1, "shot")
        self.assertLess(shot.projection_matrix[0][2], 0.0)
        self.assertGreater(shot.projection_matrix[1][2], 0.0)
        pixel, depth, status = shot.project((0.0, 0.0, 1.2))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], VISOR_CENTROID[0] + 64.0, places=9)
        self.assertAlmostEqual(pixel[1], VISOR_CENTROID[1] + 72.0, places=9)
        for world in ((0.0, 0.0, 1.2), (0.3, 0.15, 1.3), (-0.4, 0.0, 1.1)):
            with self.subTest(world=world):
                pixel, depth, status = shot.project(world)
                self.assertEqual(status, "in_frame")
                origin, direction = shot.ray(pixel)
                self.assertAlmostEqual(float(np.linalg.norm(direction)), 1.0, places=12)
                offset = np.array(world, dtype=float) - origin
                forward = float(offset @ direction)
                self.assertGreater(forward, 0.0)
                residual = offset - forward * direction
                self.assertLess(float(np.linalg.norm(residual)), 1e-9)

    def test_crop_upper_edge_is_outside_the_gate(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (100, 60, 420, 240))})
        shot = view(1, "shot")
        # Film column 420 is the first column the crop does not hold: local x ==
        # the extent, so it is outside a half-open window and carries no pixel.
        edge_x, depth, status = shot.project(((420.0 - VISOR_CENTROID[0]) / RIG_PX_PER_M,
                                              0.0, 1.2))
        self.assertIsNone(edge_x)
        self.assertEqual(status, "outside_crop")
        edge_y, depth, status = shot.project((0.0, 0.0, 1.2 - (240.0 - VISOR_CENTROID[1])
                                              / RIG_PX_PER_M))
        self.assertIsNone(edge_y)
        self.assertEqual(status, "outside_crop")
        inside, _, status = shot.project((0.0, 0.0, 1.2 - (239.0 - VISOR_CENTROID[1])
                                          / RIG_PX_PER_M))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(inside[1], 239.0 - 60.0, places=9)

    def test_statuses_that_are_not_observable_return_no_pixel(self):
        facts, view = self.load(self.lane())
        shot = view(1, "shot")
        cases = [((0.0, -4.0, 1.2), "behind"), ((0.0, -3.15, 1.2), "clipped_depth"),
                 ((0.0, 200.0, 1.2), "clipped_depth"), ((3.0, 0.0, 1.2), "outside_crop")]
        for world, expected in cases:
            with self.subTest(world=world):
                pixel, depth, status = shot.project(world)
                self.assertIsNone(pixel)
                self.assertEqual(status, expected)
                self.assertIn(status, adapter.STATUSES)
        behind_depth = shot.project((0.0, -4.0, 1.2))[1]
        self.assertAlmostEqual(behind_depth, -0.8, places=9)


class Views(Base):
    def test_eye_roles_select_a_side_and_its_own_gate(self):
        facts, view = self.load(self.lane())
        right = view(1, "eye_right")
        left = view(1, "eye_left")
        self.assertIsNot(right, left)
        for eye in (right, left):
            self.assertEqual(eye.raster.extent, (512, 484))
            self.assertAlmostEqual(eye.near_m, 0.008, places=12)
        pixel, depth, status = right.project((0.09, 0.40, 1.20))
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], 256.0, places=6)
        self.assertAlmostEqual(pixel[1], 242.0, places=6)
        self.assertAlmostEqual(depth, 0.40, places=9)
        off_axis = left.project((0.09, 0.40, 1.20))[0]
        self.assertAlmostEqual(off_axis[0], 426.6667, places=3)
        aimed = left.project((-0.07, 0.40, 1.35))
        self.assertEqual(aimed[2], "in_frame")
        self.assertAlmostEqual(aimed[0][0], 256.0, places=6)
        self.assertAlmostEqual(aimed[0][1], 82.0, places=3)
        origin, direction = right.ray((256.0, 242.0))
        np.testing.assert_allclose(direction, (0.0, 1.0, 0.0), atol=1e-12)
        np.testing.assert_allclose(origin, (0.09, 0.0, 1.2), atol=1e-12)

    def test_unresolved_and_ambiguous_records_are_not_poses(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        rows[0]["views"][EYE_NAMES["right"]]["status"] = "unresolved"
        rows[1] = {"frame": 2, "views": {"A": shot_pose(), "B": shot_pose(),
                                         EYE_NAMES["right"]: eye_pose("right"),
                                         EYE_NAMES["left"]: eye_pose("left")}}
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        self.assertIsNotNone(view(1, "shot"))
        self.assertIsNone(view(1, "eye_right"))
        self.assertIsNotNone(view(2, "eye_right"))
        self.assertIsNone(view(2, "shot"))
        self.assertIsNotNone(view(1, "eye_left"))

    def test_pose_whose_matrices_disagree_refuses(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        rows[0]["views"][SHOT_NAME]["view_matrix"][3] += 0.01
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        self.refused("view_record_invalid", view, 1, "shot")

    def test_absent_frame_and_absent_eye_role_are_none(self):
        facts, view = self.load(self.lane(eyes=False))
        self.assertIsNotNone(view(1, "shot"))
        self.assertIsNone(view(1, "eye_right"))
        self.assertIsNone(view(9, "shot"))
        self.assertIsNone(view(9, "eye_right"))

    def test_view_role_is_validated(self):
        facts, view = self.load(self.lane())
        with self.assertRaises(ValueError):
            view(1, "reticle")

    def test_delivery_layout_serves_shot_only(self):
        lane = self.lane(layout="delivery")
        facts, view = self.load(lane)
        shot = view(1, "shot")
        self.assertEqual(shot.raster.extent, FILM)
        self.assertAlmostEqual(shot.project((0.0, 0.0, 1.2))[0][0], 320.0, places=9)
        # The pose record itself is pinned, not only the matte read that follows.
        self.assertIn(str((lane.root / ".runtime" / "delivery" / "0001.json").resolve()),
                      facts.pins)
        self.assertIsNone(view(1, "eye_right"))
        self.assertIsNone(view(1, "eye_left"))
        eye = facts.mask(1, "eye-left")
        self.assertEqual(eye.shape, (360, 640))
        self.assertEqual(int((eye > 0).sum()), EYE_PIXELS)
        self.assertIsNone(facts.mask(1, "head"))
        self.assertIn(str((lane.root / ".runtime" / "delivery" / "0001.json").resolve()),
                      facts.pins)

    def test_the_facts_lane_and_the_pose_lane_are_two_directories(self):
        facts_lane = Lane(self.tmp / "view-u1", layout="facts")
        pose_lane = Lane(self.tmp / "view-u2", layout="poses", facts=False)
        facts, view = adapter.load_inputs(facts_lane.root, RECORDED_VIEW, None,
                                          view_lane=pose_lane.root)
        shot = view(1, "shot")
        self.assertIsNotNone(shot)
        self.assertAlmostEqual(shot.project((0.0, 0.0, 1.2))[0][0], VISOR_CENTROID[0],
                               places=9)
        self.assertIsNotNone(view(1, "eye_left"))
        self.assertEqual(facts.lane, facts_lane.root.resolve())
        self.assertIn(str((pose_lane.root / "snapshots.jsonl").resolve()), facts.pins)
        # No single lane root holds both: the facts lane has no snapshots.jsonl
        # and no .runtime/delivery, so a caller that names no pose lane gets None.
        self.assertFalse((facts_lane.root / "snapshots.jsonl").exists())
        self.assertFalse((facts_lane.root / ".runtime" / "delivery").exists())
        alone, unresolvable = adapter.load_inputs(facts_lane.root, RECORDED_VIEW, None)
        self.assertIsNone(unresolvable(1, "shot"))
        self.assertIsNone(unresolvable(1, "eye_right"))
        self.refused("view_lane_missing", adapter.load_inputs, facts_lane.root,
                     RECORDED_VIEW, None, view_lane=self.tmp / "no-such-lane")

    def test_delivery_record_declaring_another_frame_is_not_served(self):
        lane = self.lane(layout="delivery")
        path = lane.root / ".runtime" / "delivery" / "0001.json"
        row = json.loads(path.read_text())
        row["frame"] = 2
        path.write_text(json.dumps(row))
        self.assertIsNone(recorded_view.load(lane.root)(1, "shot"))
        self.assertIsNotNone(recorded_view.load(lane.root)(2, "shot"))
        facts, view = self.load(lane)
        self.assertIsNone(view(1, "shot"))
        self.assertEqual(view(2, "shot").raster.extent, FILM)

    def test_recorded_view_reader_is_usable_alone(self):

        lane = self.lane()
        source = recorded_view.load(lane.root)
        record = source(1, "shot")
        self.assertEqual(record["status"], "resolved")
        self.assertEqual(record["camera"], SHOT_NAME)
        for key in ("world_from_camera", "view_matrix", "projection_matrix", "raster", "optics"):
            self.assertIn(key, record)
        self.assertEqual(set(source.frames), {1, 2})
        self.assertIn(str(lane.bindings["snapshots"].resolve()), source.pins)
        self.assertIsNone(source(3, "shot"))

    def test_pose_for_a_frame_without_facts_is_served_unbound(self):
        lane = self.lane()
        (lane.root / "facts" / "0002.json").unlink()
        facts, view = self.load(lane)
        self.assertIsNone(facts[2])
        self.assertIsNotNone(view(2, "shot"))
        self.assertIsNotNone(view(2, "eye_right"))

    def test_snapshot_rows_without_a_positive_frame_are_skipped(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        junk = [dict(rows[0], frame=0), dict(rows[0], frame="2"), {"frame": 3, "views": "nope"}]
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in [rows[0]] + junk + [rows[1]]) + "\n")
        source = recorded_view.load(lane.root)
        self.assertEqual(set(source.frames), {1, 2, 3})
        self.assertIsNone(source(0, "shot"))
        self.assertIsNone(source(3, "shot"))
        self.assertIsNotNone(source(1, "shot"))

    def test_the_first_snapshot_row_of_a_frame_is_the_one_served(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        duplicate = json.loads(json.dumps(rows[0]))
        duplicate["views"][SHOT_NAME] = pose(RIG_WORLD_FROM_CAMERA, FILM, 36.0, 0.2, 100.0)
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in [rows[0], duplicate, rows[1]]) + "\n")
        record = recorded_view.load(lane.root)(1, "shot")
        self.assertEqual(record["optics"]["near_m"], 0.1)

    def test_absent_view_module_leaves_every_pose_unresolved(self):

        facts, view = adapter.load_inputs(self.lane().root, None, None)
        self.assertIsNone(view(1, "shot"))
        self.assertIsNone(view(1, "eye_right"))
        self.assertIsNone(facts.mask(1, "visor"))


class FactsAndMasks(Base):
    def test_facts_rest_and_pins_cover_every_consumed_byte(self):
        lane = self.lane()
        facts, view = self.load(lane)
        document = facts[1]
        self.assertEqual(document["frame"], 1)
        self.assertEqual(document["eyes"]["Right"]["axis_world"], [0.0, 1.0, 0.0])
        self.assertIsNone(facts[77])
        self.assertEqual(facts.rest["sagittal_normal_world"], [1.0, 0.0, 0.0])
        self.assertEqual(facts.lane, lane.root.resolve())
        view(1, "shot")
        facts.mask(1, "visor")
        expected = [lane.root / "facts" / "0001.json", lane.root / "rest-frame.json",
                    lane.bindings["snapshots"], lane.bindings["render-frames"],
                    lane.root / "evidence" / "coverage" / "visor-0001.png",
                    RECORDED_VIEW]
        for path in expected:
            key = str(path.resolve())
            self.assertIn(key, facts.pins)
            self.assertEqual(facts.pins[key], sha256(path.read_bytes()).hexdigest())
        self.assertTrue(all(len(value) == 64 for value in facts.pins.values()))

    def test_facts_directory_itself_resolves_to_its_parent_lane(self):
        lane = self.lane()
        facts, view = adapter.load_inputs(lane.root / "facts", RECORDED_VIEW, None)
        self.assertEqual(facts.lane, lane.root.resolve())
        self.assertEqual(facts[1]["frame"], 1)
        self.assertIsNotNone(view(1, "shot"))
        self.assertIn(str((lane.root / "snapshots.jsonl").resolve()), facts.pins)

    def test_coverage_mattes_bind_by_their_declared_digest(self):

        facts, view = self.load(self.lane())
        visor = facts.mask(1, "visor")
        self.assertEqual(visor.shape, (360, 640))
        self.assertEqual(visor.dtype, np.uint8)
        self.assertEqual(int((visor > 0).sum()), VISOR_PIXELS)
        self.assertAlmostEqual(centroid(visor)[0], VISOR_CENTROID[0], places=9)
        self.assertAlmostEqual(centroid(visor)[1], VISOR_CENTROID[1], places=9)
        self.assertEqual(int((facts.mask(1, "head") > 0).sum()), HEAD_PIXELS)
        self.assertAlmostEqual(centroid(facts.mask(1, "head"))[0], 320.0, delta=0.1)
        self.assertEqual(int((facts.mask(1, "eye-left") > 0).sum()), EYE_PIXELS)
        self.assertAlmostEqual(centroid(facts.mask(1, "eye-left"))[0], 306.0, places=9)
        self.assertEqual(int((facts.mask(1, "eye-right") > 0).sum()), EYE_PIXELS)
        self.assertGreater(int((facts.mask(1, "dome-aov") > 0).sum()), 0)
        self.assertIsNone(facts.mask(1, "hand"))
        self.assertIsNone(facts.mask(1, "reticle"))
        self.assertIsNone(facts.mask(1, "target"))
        self.assertIsNone(facts.mask(1, "visible-character"))

    def test_matte_that_is_not_the_frame_extent_is_none(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (128, 64, 448, 244))})
        self.assertIsNone(facts.mask(1, "visor"))
        self.assertIsNone(facts.mask(1, "head"))
        local = self.lane("local", frames=(1,))
        (local.root / "evidence" / "coverage" / "visor-0001.png").write_bytes(
            png_gray8(role_pass("visor")[64:244, 128:448]))
        (local.root / "evidence" / "render-frames.jsonl").write_text(json.dumps(
            {"frame": 1, "files": {"evidence/coverage/visor-0001.png": sha256(
                (local.root / "evidence" / "coverage" / "visor-0001.png").read_bytes()).hexdigest()}}
        ) + "\n")
        facts, view = adapter.load_inputs(local.root, RECORDED_VIEW,
                                          {1: (640, 360, (128, 64, 448, 244))})
        crop_local = facts.mask(1, "visor")
        self.assertEqual(crop_local.shape, (180, 320))
        self.assertAlmostEqual(centroid(crop_local)[0], 320.0 - 128.0, places=9)
        self.assertAlmostEqual(centroid(crop_local)[1], 180.0 - 64.0, places=9)

    def test_fixture_passes_keep_their_ids_and_are_pinned(self):
        lane = self.lane()
        visible = lane.pass_file("visible-character-0001.png", (role_pass("head") > 0) * 255)
        index = lane.pass_file("contributor-index-0001.png", contributor_index())
        facts, view = adapter.load_inputs(
            lane.root, RECORDED_VIEW, None,
            passes={"visible-character": {1: visible},
                    "contributor-index": {1: (index, sha256(index.read_bytes()).hexdigest())}},
            fixture=True)
        character = facts.mask(1, "visible-character")
        self.assertEqual(character.shape, (360, 640))
        self.assertEqual(int((character > 0).sum()), HEAD_PIXELS)
        identifiers = facts.mask(1, "contributor-index")
        self.assertEqual(sorted(int(value) for value in np.unique(identifiers)),
                         [0, 1, 2, 3, 4])
        self.assertEqual(int((identifiers == 2).sum()), VISOR_PIXELS)
        self.assertEqual(int((identifiers == 4).sum()), EYE_PIXELS)
        self.assertIn(str(index.resolve()), facts.pins)
        self.assertIn(str(visible.resolve()), facts.pins)
        self.assertEqual(facts.pins[str(visible.resolve())], sha256(visible.read_bytes()).hexdigest())
        self.assertIsNone(facts.mask(2, "contributor-index"))
        self.assertIsNone(facts.mask(1, "hand"))

    def test_png_filters_and_bit_depths_decode_to_one_picture(self):
        picture = role_pass("eye-left")
        for filter_type in range(5):
            with self.subTest(filter_type=filter_type):
                decoded = adapter._decode_png(png_gray8(picture, filter_type), "fixture")
                np.testing.assert_array_equal(decoded, picture)
        deep = (role_pass("visor").astype(np.uint16) * 257)
        decoded = adapter._decode_png(png_gray16(deep), "fixture")
        np.testing.assert_array_equal(decoded, deep)


class Refusals(Base):
    def test_facts_frame_that_is_not_n_refuses(self):
        lane = self.lane()
        lane.write_facts(2, facts_document(1, SHOT_NAME))
        facts, view = self.load(lane)
        error = self.refused("frame_mismatch", facts.__getitem__, 2)
        self.assertIn("declares frame 1", str(error))

    def test_zero_based_lane_refuses_at_load(self):
        lane = self.lane()
        (lane.root / "facts" / "0000.json").write_text(json.dumps(facts_document(0, SHOT_NAME)))
        self.refused("facts_zero_based", adapter.load_inputs, lane.root, RECORDED_VIEW)
        empty = self.tmp / "empty"
        empty.mkdir()
        self.refused("facts_missing", adapter.load_inputs, empty, RECORDED_VIEW)

    def test_matte_bytes_that_are_not_the_declared_digest_refuse(self):
        lane = self.lane()
        path = lane.root / "evidence" / "coverage" / "visor-0001.png"
        path.write_bytes(path.read_bytes() + b"\x00")
        facts, view = self.load(lane)
        self.refused("mask_hash_mismatch", facts.mask, 1, "visor")

    def test_matte_no_record_declares_refuses(self):
        lane = self.lane()
        lines = lane.bindings["render-frames"].read_text().splitlines()
        row = json.loads(lines[0])
        row["files"].pop("evidence/coverage/visor-0001.png")
        lane.bindings["render-frames"].write_text(json.dumps(row) + "\n" + lines[1] + "\n")
        facts, view = self.load(lane)
        self.refused("mask_unbound", facts.mask, 1, "visor")

    def test_raster_that_is_not_a_gate_refuses(self):
        facts, view = self.load(self.lane(), {1: (640, 360, (500, 10, 700, 200))})
        self.refused("raster_invalid", view, 1, "shot")

    def test_matte_that_is_not_a_png_refuses(self):
        lane = self.lane()
        path = lane.root / "evidence" / "coverage" / "head-0001.png"
        path.write_bytes(b"not a png at all")
        rows = [json.loads(line) for line in lane.bindings["render-frames"].read_text().splitlines()]
        rows[0]["files"]["evidence/coverage/head-0001.png"] = sha256(path.read_bytes()).hexdigest()
        lane.bindings["render-frames"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        self.refused("mask_invalid", facts.mask, 1, "head")

    def test_media_raster_that_is_not_the_recorded_gate_refuses(self):
        facts, view = self.load(self.lane(), {1: (1920, 1080, None)})
        self.refused("raster_mismatch", view, 1, "shot")

    def test_same_name_pose_binding_applies_the_transform_tolerance(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        for row, offset in zip(rows, (2e-5, 5e-6)):
            moved = list(RIG_WORLD_FROM_CAMERA)
            moved[3] += offset
            row["views"][SHOT_NAME] = pose(moved, FILM, 36.0, 0.1, 100.0)
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        error = self.refused("camera_mismatch", view, 1, "shot")
        self.assertIn("m apart", str(error))
        self.assertAlmostEqual(view(2, "shot").world_from_camera[0, 3], 5e-6)

    def test_adapter_serves_recorded_optics_for_calibration_to_compare(self):
        edits = {"lens_mm": 43.0, "sensor_width_mm": 30.0, "sensor_height_mm": 20.0,
                 "sensor_fit": "VERTICAL", "shift_x": 0.05, "shift_y": -0.05}
        for field, value in edits.items():
            with self.subTest(field=field):
                lane = self.lane(name=field)
                snapshots = lane.bindings["snapshots"]
                rows = [json.loads(line) for line in snapshots.read_text().splitlines()]
                rows[0]["views"][SHOT_NAME]["optics"][field] = value
                snapshots.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
                _, view = self.load(lane)
                self.assertEqual(view(1, "shot").optics[field], value)
                self.assertIsNotNone(view(1, "eye_right"))
                self.assertIsNotNone(view(1, "eye_left"))

    def test_pose_with_the_facts_name_but_another_pose_refuses(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        rows[0]["views"][SHOT_NAME] = pose((1.0, 0.0, 0.0, 0.0,
                                            0.0, 0.0, -1.0, -2.7,
                                            0.0, 1.0, 0.0, 1.2,
                                            0.0, 0.0, 0.0, 1.0), FILM, 36.0, 0.1, 100.0)
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        error = self.refused("camera_mismatch", view, 1, "shot")
        self.assertIn("m apart", str(error))

    def test_divergent_facts_transform_refuses_for_the_same_camera_name(self):
        lane = self.lane()
        document = facts_document(1, SHOT_NAME)
        document["camera"]["world_from_camera"][3] += 0.25
        lane.write_facts(1, document)
        _, view = self.load(lane)
        error = self.refused("camera_mismatch", view, 1, "shot")
        self.assertIn("0.25 m apart", str(error))

    def test_eye_roles_are_bound_to_the_facts_camera_too(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        # Both eye records are intact. The enclosing row's shot is displaced.
        moved = list(RIG_WORLD_FROM_CAMERA)
        moved[3] += 0.5
        rows[0]["views"][SHOT_NAME] = pose(moved, FILM, 36.0, 0.1, 100.0)
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        self.refused("camera_mismatch", view, 1, "eye_right")
        self.refused("camera_mismatch", view, 1, "eye_left")
        self.assertIsNotNone(view(2, "eye_right"))
        self.assertIsNotNone(view(2, "eye_left"))

    def test_pose_that_cannot_be_compared_with_the_facts_refuses(self):
        for missing in ("camera", "world_from_camera"):
            with self.subTest(missing=missing):
                lane = self.lane(name=missing)
                document = facts_document(1, SHOT_NAME)
                owner = document if missing == "camera" else document["camera"]
                del owner[missing]
                lane.write_facts(1, document)
                _, view = self.load(lane)
                error = self.refused("camera_mismatch", view, 1, "shot")
                self.assertIn(missing, str(error))

    def test_pose_records_that_are_not_a_valid_gate_refuse(self):
        def bottom_row(record):
            # A consistent pair whose bottom row is not (0, 0, 0, 1): only the
            # affine check refuses it, the inverse check is satisfied.
            matrix = np.array(record["world_from_camera"], dtype=float).reshape(4, 4)
            matrix[3] = (0.5, 0.0, 0.0, 1.0)
            record["world_from_camera"] = matrix.reshape(-1).tolist()
            record["view_matrix"] = np.linalg.inv(matrix).reshape(-1).tolist()

        def not_perspective(record):
            record["projection_matrix"][14] = -2.0

        def w_axis(record):
            record["projection_matrix"][3] = 0.5

        def near_far(record):
            record["optics"]["near_m"] = 200.0

        for name, mutate in (("bottom-row", bottom_row), ("gate-row", not_perspective),
                             ("w-axis", w_axis), ("near-far", near_far)):
            with self.subTest(case=name):
                lane = self.lane("lane-" + name)
                rows = [json.loads(line)
                        for line in lane.bindings["snapshots"].read_text().splitlines()]
                record = shot_pose()
                mutate(record)
                rows[0]["views"][SHOT_NAME] = record
                lane.bindings["snapshots"].write_text(
                    "\n".join(json.dumps(row) for row in rows) + "\n")
                facts, view = self.load(lane)
                self.refused("view_record_invalid", view, 1, "shot")

    def test_facts_file_that_is_not_utf8_json_refuses(self):
        lane = self.lane()
        (lane.root / "facts" / "0001.json").write_bytes(b'{"frame": 1, "camera": "\xff"}')
        facts, view = self.load(lane)
        self.refused("facts_invalid", facts.__getitem__, 1)
        self.assertEqual(facts[2]["frame"], 2)

    def test_facts_frame_that_is_not_an_integer_refuses(self):
        lane = self.lane()
        (lane.root / "facts" / "0001.json").write_text(
            json.dumps(dict(facts_document(1, SHOT_NAME), frame="1")))
        facts, view = self.load(lane)
        self.refused("frame_invalid", facts.__getitem__, 1)

    def test_delivery_eye_matte_no_record_declares_refuses(self):

        lane = self.lane(layout="delivery")
        path = lane.root / ".runtime" / "delivery" / "0001.json"
        row = json.loads(path.read_text())
        row["files"].pop(".runtime/mattes/eye-left-0001.png")
        path.write_text(json.dumps(row))
        facts, view = self.load(lane)
        self.refused("mask_unbound", facts.mask, 1, "eye-left")
        self.assertEqual(int((facts.mask(1, "eye-right") > 0).sum()), EYE_PIXELS)

    def test_delivery_eye_matte_with_another_digest_refuses(self):
        lane = self.lane(layout="delivery")
        path = lane.root / ".runtime" / "delivery" / "0001.json"
        row = json.loads(path.read_text())
        row["files"][".runtime/mattes/eye-right-0001.png"] = "0" * 64
        path.write_text(json.dumps(row))
        facts, view = self.load(lane)
        self.refused("mask_hash_mismatch", facts.mask, 1, "eye-right")
        self.assertEqual(int((facts.mask(1, "eye-left") > 0).sum()), EYE_PIXELS)

    def test_shot_pose_from_another_lane_refuses(self):
        lane = self.lane()
        rows = [json.loads(line) for line in lane.bindings["snapshots"].read_text().splitlines()]
        for row in rows:
            row["camera"]["object"] = "CINE Z \u00b7 Elsewhere"
            row["views"]["CINE Z \u00b7 Elsewhere"] = row["views"].pop(SHOT_NAME)
        lane.bindings["snapshots"].write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n")
        facts, view = self.load(lane)
        self.refused("camera_mismatch", view, 1, "shot")

    def test_view_module_that_needs_blender_refuses(self):
        lane = self.lane()
        stub = self.tmp / "blender_only_view.py"
        stub.write_text("raise ImportError(\"No module named 'bpy'\")\n")
        error = self.refused("view_module_unavailable", adapter.load_inputs, lane.root, stub)
        self.assertIn("bpy", str(error))
        missing = self.tmp / "no_such_view.py"
        self.refused("view_module_missing", adapter.load_inputs, lane.root, missing)
        bare = self.tmp / "bare_view.py"
        bare.write_text("VALUE = 1\n")
        self.refused("view_module_invalid", adapter.load_inputs, lane.root, bare)

    def test_fixture_passes_are_refused_on_a_live_lane(self):
        lane = self.lane()
        index = lane.pass_file("contributor-index-0001.png", contributor_index())
        self.refused("passes_not_fixture", adapter.load_inputs, lane.root, RECORDED_VIEW, None,
                     passes={"contributor-index": {1: index}})
        facts, view = adapter.load_inputs(lane.root, RECORDED_VIEW, None, fixture=True)
        self.assertIsNone(facts.mask(1, "contributor-index"))
        self.refused("pass_role_invalid", adapter.load_inputs, lane.root, RECORDED_VIEW, None,
                     passes={"visor": {1: index}}, fixture=True)

    def test_tampered_pinned_pass_refuses(self):
        lane = self.lane()
        index = lane.pass_file("contributor-index-0001.png", contributor_index())
        pinned = sha256(index.read_bytes()).hexdigest()
        facts, view = adapter.load_inputs(
            lane.root, RECORDED_VIEW, None,
            passes={"contributor-index": {1: (index, pinned)}}, fixture=True)
        index.write_bytes(png_gray8(contributor_index() * 2))
        self.refused("pass_hash_mismatch", facts.mask, 1, "contributor-index")


if __name__ == "__main__":
    unittest.main()
