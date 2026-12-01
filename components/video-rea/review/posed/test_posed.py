# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the posed `face_centred` and `eye_symmetry` readbacks.

The fixture is synthetic and self-contained: a 640x360 film, a 36 mm lens on a
36 mm sensor (640 px of scale, so 200 px/m at the CTX rig's 3.2 m,
CTX_RV_fixtures.md:91-104), a delivery crop of ``(120, 64, 440, 244)`` and a head
that is yawed 30 deg and rolled 20 deg about its own forward axis.  The roll is
what makes the rest normal useless as a posed plane: the visor sits 0.35 m along
the posed head forward, whose world-X component is 0.175 m, so any readback that
measures against ``sagittal_normal_world`` instead of the posed lateral axis
reports 175 mm where the true offset is 0 mm.

Every mask is drawn crop-local, exactly as ``adapter.Facts.mask`` returns it, and
every projection is read from the real ``adapter.View`` projection tuple
``(pixel, depth_m, status)``.  Nothing is imported from a lane on disk, no Blender
is used and no camera is re-derived from pixels.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

import numpy as np

from review.inputs import adapter
from review.media.validate import check_result
from review.posed import eye_symmetry, face_centred

RECORDED_VIEW = Path(adapter.__file__).resolve().with_name("recorded_view.py")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

FILM = (640, 360)
CROP = (120, 64, 440, 244)
EXTENT = (CROP[2] - CROP[0], CROP[3] - CROP[1])
LENS_MM = 36.0
NEAR_M = 0.1
FAR_M = 100.0
SCALE_PX = LENS_MM * FILM[0] / 36.0
CAMERA_M = (0.0, -3.2, 1.2)
HEAD_M = (0.0, 0.0, 1.2)
YAW_DEG = 30.0
ROLL_DEG = 20.0
EYE_HALF_M = 0.070
LENS_FORWARD_M = 0.007
VISOR_FORWARD_M = 0.35
EYE_RADIUS_PX = 8.0
VISOR_RADIUS_PX = 12.0
HEAD_RADIUS_PX = 48.0
CAMERA_NAME = "CINE P \u00b7 Posed"
RIG_WORLD_FROM_CAMERA = (1.0, 0.0, 0.0, 0.0,
                         0.0, 0.0, -1.0, -3.2,
                         0.0, 1.0, 0.0, 1.2,
                         0.0, 0.0, 0.0, 1.0)
#: `face_axis.eye_mirror` on the `asymmetric_eye_centres` mutant reports
#: "eye centre reflection error is 12.000016 mm" with status REJECT [CITED:
#: view-u1b/evidence/gate-negative-scene.json checks.negative_controls[2],
#: top-level status NEGATIVES_REJECTED]. Synthetic reconstruction of the
#: mesh displacement in view-u1b/scene_gate.py.
EVIDENCED_ASYM_M = 0.012000016
#: The rest-normal offset a naive reader would report on the rolled positive.
NAIVE_WORLD_X_MM = VISOR_FORWARD_M * math.sin(math.radians(YAW_DEG)) * 1000.0

RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")


def _dot(left, right):
    return sum(left[i] * right[i] for i in range(3))


def _cross(left, right):
    return (left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0])


def _unit(vector):
    length = math.sqrt(_dot(vector, vector))
    return tuple(component / length for component in vector)


def _add(left, right):
    return tuple(left[i] + right[i] for i in range(3))


def _scale(factor, vector):
    return tuple(factor * vector[i] for i in range(3))


def head_basis(yaw_deg=YAW_DEG, roll_deg=ROLL_DEG):
    """The posed head axes: yaw about world +Z, then roll about the head forward."""
    yaw, roll = math.radians(yaw_deg), math.radians(roll_deg)
    lateral = (math.cos(yaw), math.sin(yaw), 0.0)
    forward = (math.sin(yaw), -math.cos(yaw), 0.0)
    up = (0.0, 0.0, 1.0)
    rolled_lateral = _add(_scale(math.cos(roll), lateral),
                          _scale(math.sin(roll), _cross(forward, lateral)))
    rolled_up = _add(_scale(math.cos(roll), up),
                     _scale(math.sin(roll), _cross(forward, up)))
    return _unit(rolled_lateral), _unit(forward), _unit(rolled_up)


def bone_matrix(lateral, forward, up, origin, scale=1.0):
    """Use the fixture's head axes as columns in a row-major bone transform."""
    rows = [[scale * lateral[row], scale * up[row], scale * forward[row], origin[row]]
            for row in range(3)]
    rows.append([0.0, 0.0, 0.0, 1.0])
    return [value for row in rows for value in row]


# The head bone shares the sagittal plane of view-u1b. Its origin is distinct
# from the head centre, and its local axes need not be the anatomical axes.
NEUTRAL_BONE_AXES = head_basis(13.0, -11.0)
NEUTRAL_BONE_OFFSET = (0.0, 0.013, -0.084)
NEUTRAL_HEAD_BONE = bone_matrix(*NEUTRAL_BONE_AXES, _add(HEAD_M, NEUTRAL_BONE_OFFSET),
                                scale=0.92)


def film_pixel(point):
    """The CTX rig's own pinhole, written out independently of the adapter."""
    depth = point[1] - CAMERA_M[1]
    return (FILM[0] / 2.0 + SCALE_PX * point[0] / depth,
            FILM[1] / 2.0 - SCALE_PX * (point[2] - CAMERA_M[2]) / depth)


def crop_pixel(point):
    pixel = film_pixel(point)
    return (pixel[0] - CROP[0], pixel[1] - CROP[1])


def back_project(pixel, depth):
    """The world point whose delivery pixel is `pixel`, at the given axial depth."""
    return ((pixel[0] + CROP[0] - FILM[0] / 2.0) * depth / SCALE_PX,
            CAMERA_M[1] + depth,
            CAMERA_M[2] + (FILM[1] / 2.0 - (pixel[1] + CROP[1])) * depth / SCALE_PX)


def shot_pose(crop=CROP):
    """The `to_record` shape `view-u2/view.py:209` serializes, with this delivery crop."""
    matrix = np.array(RIG_WORLD_FROM_CAMERA, dtype=float).reshape(4, 4)
    view = np.linalg.inv(matrix)
    projection = np.zeros((4, 4), dtype=float)
    projection[0, 0] = 2.0 * SCALE_PX / FILM[0]
    projection[1, 1] = 2.0 * SCALE_PX / FILM[1]
    projection[2, 2] = -(FAR_M + NEAR_M) / (FAR_M - NEAR_M)
    projection[2, 3] = -2.0 * FAR_M * NEAR_M / (FAR_M - NEAR_M)
    projection[3, 2] = -1.0
    return {
        "status": "resolved",
        "world_from_camera": matrix.reshape(-1).tolist(),
        "view_matrix": view.reshape(-1).tolist(),
        "projection_matrix": projection.reshape(-1).tolist(),
        "raster": {"width": FILM[0], "height": FILM[1], "pixel_aspect_x": 1.0,
                   "pixel_aspect_y": 1.0,
                   "crop": list(crop) if crop is not None else None},
        "optics": {"type": "PERSP", "lens_mm": LENS_MM, "sensor_width_mm": 36.0,
                   "sensor_height_mm": 24.0, "sensor_fit": "AUTO", "shift_x": 0.0,
                   "shift_y": 0.0, "near_m": NEAR_M, "far_m": FAR_M},
    }


def disc(radius, centre, shape=(EXTENT[1], EXTENT[0])):
    rows, columns = np.mgrid[0:shape[0], 0:shape[1]]
    return (columns + 0.5 - centre[0]) ** 2 + (rows + 0.5 - centre[1]) ** 2 <= radius * radius


def centroid(picture):
    rows, columns = np.nonzero(picture)
    return (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5), int(rows.size)


def _chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def png_gray8(picture):
    array = np.asarray(picture, dtype=np.uint8)
    height, width = array.shape
    raw = bytearray()
    for row in array:
        raw.append(0)
        raw.extend(row.tobytes())
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw))) + _chunk(b"IEND", b""))


def reflected_left_lens(scene):
    """The left lens reflected across the head's own midline, written out here."""
    offset = _dot(_add(scene.left_lens, _scale(-1.0, scene.head_bone_origin)),
                  scene.lateral)
    return tuple(scene.left_lens[i] - 2.0 * offset * scene.lateral[i] for i in range(3))


def mirror_px(scene):
    """The pixel distance between the mirrored left lens and the observed right lens."""
    mirrored = crop_pixel(reflected_left_lens(scene))
    observed, _ = centroid(scene.masks()["eye-right"])
    return math.hypot(mirrored[0] - observed[0], mirrored[1] - observed[1])


def rest_frame():
    """The rest landmarks the posed plane is bound by (CTX_RV_inputs3d.md:100-118)."""
    return {"schema": "rp4.sn-view-u1b.rest/v1",
            "coordinates": "Blender world meters; neutral armature REST pose",
            "center_m": list(HEAD_M),
            "forward_world": [0.0, -1.0, 0.0],
            "up_world": [0.0, 0.0, 1.0],
            "sagittal_normal_world": [1.0, 0.0, 0.0],
            "eye_front_center_m": {"Right": [EYE_HALF_M, 0.0, HEAD_M[2]],
                                   "Left": [-EYE_HALF_M, 0.0, HEAD_M[2]]},
            "eye_mirror_error_mm": 0.0,
            "neutral_visor_angle_deg": 0.0}


class Scene:
    """One synthetic posed frame: its geometry, its facts and the masks drawn from it."""

    def __init__(self, number=7, yaw_deg=YAW_DEG, roll_deg=ROLL_DEG,
                 visor_lateral_m=0.0, visor_up_m=0.0, right_lens_lateral_m=0.0,
                 visor_mask_shift_px=(0.0, 0.0), left_mask_from_right=False,
                 right_lens_pixel_shift=(0.0, 0.0), eye_radius_px=EYE_RADIUS_PX,
                 head_forward_yaw_deg=0.0, bones=True, in_frame=None,
                 right_eye_offset_m=0.0, both_eyes_offset_m=0.0, snap_visor_pixel=False,
                 head_bone_lateral_m=0.0):
        self.number = number
        self.bones = bones
        self.in_frame = in_frame
        self.visor_mask_shift_px = visor_mask_shift_px
        # Avoid pixel centres landing exactly on the snapped disc's circumference.
        self.visor_radius_px = VISOR_RADIUS_PX + 0.125 if snap_visor_pixel else VISOR_RADIUS_PX
        self.left_mask_from_right = left_mask_from_right
        self.eye_radius_px = eye_radius_px
        self.lateral, self.forward, self.up = head_basis(yaw_deg, roll_deg)
        self.head = HEAD_M
        self.head_bone_origin = _add(self.head, self.pose_direction(
            _add(NEUTRAL_BONE_OFFSET, (head_bone_lateral_m, 0.0, 0.0))))
        self.right_eye_offset = _scale(right_eye_offset_m, self.lateral)
        self.right_bone = _add(self.head, _scale(EYE_HALF_M + both_eyes_offset_m, self.lateral))
        self.right_bone = _add(self.right_bone, self.right_eye_offset)
        self.left_bone = _add(self.head, _scale(-EYE_HALF_M + both_eyes_offset_m, self.lateral))
        self.right_lens = _add(_add(self.right_bone, _scale(LENS_FORWARD_M, self.forward)),
                               _scale(right_lens_lateral_m, self.lateral))
        if any(right_lens_pixel_shift):
            depth = self.right_lens[1] - CAMERA_M[1]
            nominal = crop_pixel(self.right_lens)
            self.right_lens = back_project((nominal[0] + right_lens_pixel_shift[0],
                                            nominal[1] + right_lens_pixel_shift[1]), depth)
        self.left_lens = _add(self.left_bone, _scale(LENS_FORWARD_M, self.forward))
        self.visor = _add(_add(self.head, _scale(VISOR_FORWARD_M, self.forward)),
                          _scale(visor_lateral_m, self.lateral))
        self.visor = _add(self.visor, _scale(visor_up_m, self.up))
        if snap_visor_pixel:
            # Intersect a pixel-centred camera ray with the displaced visor plane.
            pixel = tuple(math.floor(value) + 0.5 for value in crop_pixel(self.visor))
            direction = _add(back_project(pixel, 1.0), _scale(-1.0, CAMERA_M))
            camera_offset = _dot(_add(self.head, _scale(-1.0, CAMERA_M)), self.lateral)
            depth = (camera_offset + visor_lateral_m) / _dot(direction, self.lateral)
            self.visor = back_project(pixel, depth)
        yaw = math.radians(head_forward_yaw_deg)
        self.stated_forward = _add(_scale(math.cos(yaw), self.forward),
                                   _scale(math.sin(yaw), _cross(self.up, self.forward)))
        self.right_bone_matrix = bone_matrix(self.lateral, self.forward, self.up,
                                             self.right_bone)
        self.left_bone_matrix = bone_matrix(self.lateral, self.forward, self.up,
                                            self.left_bone)

    def pose_direction(self, vector):
        # The neutral anatomical axes are world +X, -Y, +Z.
        x, y, z = vector
        return _add(_add(_scale(x, self.lateral), _scale(-y, self.forward)), _scale(z, self.up))

    def facts(self):
        document = {"schema": "rp4.sn-view-u1b.frame/v1",
                    "frame": self.number,
                    "seconds": (self.number - 1) / 24.0,
                    "camera": {"object": CAMERA_NAME,
                               "world_from_camera": list(RIG_WORLD_FROM_CAMERA),
                               "lens_mm": LENS_MM, "sensor_mm": [36.0, 24.0],
                               "sensor_fit": "AUTO", "shift_xy": [0.0, 0.0]},
                    "face_axis": {"visor_landmark_m": list(self.visor),
                                  "head_forward_world": list(self.stated_forward),
                                  "body_forward_world": [0.0, -1.0, 0.0],
                                  "head_relative_yaw_deg": 0.0},
                    "eyes": {
                        "Right": {"bone": "VIEW | Right ocular",
                                  "mesh": "FACE | Right eye",
                                  "position_m": list(self.right_bone),
                                  "axis_world": list(self.forward),
                                  "lens_landmark_m": list(self.right_lens)},
                        "Left": {"bone": "VIEW | Left ocular",
                                 "mesh": "FACE | Left eye",
                                 "position_m": list(self.left_bone),
                                 "axis_world": list(self.forward),
                                 "lens_landmark_m": list(self.left_lens)}}}
        if self.in_frame is not None:
            document["in_frame"] = self.in_frame
        if self.bones:
            document["world_from_bone"] = {
                "VIEW | Right ocular": self.right_bone_matrix,
                "VIEW | Left ocular": self.left_bone_matrix,
                "bone_0": bone_matrix(*head_basis(0.0, 0.0), (0.0, 0.0, 1.0)),
                "bone_5": bone_matrix(*map(self.pose_direction, NEUTRAL_BONE_AXES),
                                      self.head_bone_origin, scale=0.92)}
        return document

    def masks(self):
        films = {}
        pixel = crop_pixel(self.visor)
        films["visor"] = disc(self.visor_radius_px, (pixel[0] + self.visor_mask_shift_px[0],
                                                pixel[1] + self.visor_mask_shift_px[1]))
        right = crop_pixel(self.right_lens)
        left = right if self.left_mask_from_right else crop_pixel(self.left_lens)
        if any(self.right_eye_offset):
            nominal = crop_pixel(_add(self.right_lens, _scale(-1.0, self.right_eye_offset)))
            dx, dy = (round(moved - base) for moved, base in zip(right, nominal))
            films["eye-right"] = np.roll(disc(self.eye_radius_px, nominal), (dy, dx), axis=(0, 1))
        else:
            films["eye-right"] = disc(self.eye_radius_px, right)
        films["eye-left"] = (films["eye-right"] if self.left_mask_from_right
                             else disc(self.eye_radius_px, left))
        films["head"] = disc(HEAD_RADIUS_PX, crop_pixel(self.head))
        films["dome-aov"] = np.ones((EXTENT[1], EXTENT[0]), dtype=bool)
        return films


class Lane:
    """A synthetic lane in a temporary directory, in the coverage matte layout."""

    def __init__(self, root, scenes):
        self.root = Path(root)
        self.scenes = tuple(scenes)
        (self.root / "facts").mkdir(parents=True)
        for scene in self.scenes:
            (self.root / "facts" / f"{scene.number:04d}.json").write_text(
                json.dumps(scene.facts()))
        (self.root / "rest-frame.json").write_text(json.dumps(rest_frame()))
        coverage = self.root / "evidence" / "coverage"
        coverage.mkdir(parents=True)
        rows, snapshots = [], []
        for scene in self.scenes:
            files = {}
            for role, picture in scene.masks().items():
                name = f"{role}-{scene.number:04d}.png"
                data = png_gray8(picture)
                (coverage / name).write_bytes(data)
                files[f"evidence/coverage/{name}"] = sha256(data).hexdigest()
            rows.append(json.dumps({"frame": scene.number, "files": files}))
            snapshots.append(json.dumps({"schema": "rp4.sn-view-u2.snapshot/v1",
                                         "frame": scene.number,
                                         "camera": {"object": CAMERA_NAME},
                                         "views": {CAMERA_NAME: shot_pose()}}))
        (self.root / "evidence" / "render-frames.jsonl").write_text("\n".join(rows) + "\n")
        (self.root / "snapshots.jsonl").write_text("\n".join(snapshots) + "\n")
        self.rasters = {scene.number: (FILM[0], FILM[1], CROP) for scene in self.scenes}

    def load(self):
        return adapter.load_inputs(self.root / "facts", RECORDED_VIEW, self.rasters)

    def frames(self, scale=1.0):
        return [(scene.number,
                 np.full((EXTENT[1], EXTENT[0], 3), int(round(255 * scale)), dtype=np.uint8))
                for scene in self.scenes]


class FactsPatch:
    """The lane's facts with one mask pass and/or the rest frame replaced."""

    def __init__(self, facts, role=None, picture=None, rest=None, missing_roles=(), bones=None):
        self._facts = facts
        self._masks = dict.fromkeys(missing_roles)
        if role is not None:
            self._masks[role] = picture
        self._bones = bones
        self.rest = facts.rest if rest is None else rest

    def __getitem__(self, number):
        record = self._facts[number]
        if self._bones is not None:
            return dict(record, world_from_bone=self._bones)
        return record

    def mask(self, number, role):
        if role in self._masks:
            return self._masks[role]
        return self._facts.mask(number, role)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-posed-", dir=Path(__file__).resolve().parent))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def lane(self, *scenes, name="lane"):
        return Lane(self.tmp / name, scenes or (Scene(),))

    def evaluate(self, module, lane, patch=None, **params):
        facts, view = lane.load()
        request = {"id": module.KIND, "origin": "fixture", **params}
        inputs = facts if patch is None else FactsPatch(facts, **patch)
        result = module.evaluate(lane.frames(), inputs, view, request)
        self.assert_evidence_reopens(result, lane, patch or {})
        return result, facts, view

    def metric(self, result, name, frame=7):
        for row in result["evidence"]:
            if (row["frame"], row["metric"]) == (frame, name):
                return row
        raise AssertionError(f"{name} is absent from the evidence of {result['verdict']}")

    def cross(self, result, fact):
        for row in result["facts_crosscheck"]:
            if row["fact"] == fact:
                return row
        raise AssertionError(f"{fact} is absent from the crosscheck of {result['verdict']}")

    def breaches(self, result):
        """Every limit row that is over its own threshold; mask areas are floors."""
        return sorted(row["metric"] for row in result["evidence"]
                      if row["value"] > row["threshold"]
                      and not row["metric"].endswith("_mask_px"))

    def assert_evidence_reopens(self, result, lane, patch):
        """Reopen crop boxes and projected and observed pixels from the fixture."""
        expected_frames = [scene.number for scene in lane.scenes]
        self.assertEqual(list(dict.fromkeys(row["frame"] for row in result["evidence"])),
                         expected_frames)
        verdict = {"pass": "pass", "fail": "fail", "unknown": "incomplete"}[result["verdict"]]
        inputs = {"media_sha256": sha256(b"fixture media").hexdigest(),
                  "facts_sha256": sha256(b"fixture facts").hexdigest(),
                  "questions_sha256": sha256(b"fixture question").hexdigest(),
                  "frames": [expected_frames[0], expected_frames[-1], 1]}
        questions = {"schema": "rea.review.questions.v0",
                     "questions": [{"id": result["id"], "kind": result["id"],
                                    "shots": [CAMERA_NAME], "frames": inputs["frames"][:2]}]}
        document = {"schema": "rea.review.result.v0", "level": "quick", "verdict": verdict,
                    "inputs": inputs, "tools": [{"name": "posed fixture"}], "results": [result]}
        self.assertEqual(check_result(document, questions),
                         {"verdict": verdict, "results": {result["id"]: result["verdict"]}})
        self.assertEqual(tuple(result), RESULT_KEYS)

        roi = [0, 0, *EXTENT]
        expected_crosschecks = []
        for scene in lane.scenes:
            masks = scene.masks()
            for role in patch.get("missing_roles", ()):
                masks.pop(role)
            if "role" in patch:
                masks[patch["role"]] = patch["picture"]
            pixel_rows = {
                "visor_reprojection_px": ("visor_landmark_m", "visor", scene.visor),
                "eye_left_reprojection_px": ("eye_left_lens_landmark_m", "eye-left", scene.left_lens),
                "eye_right_reprojection_px": ("eye_right_lens_landmark_m", "eye-right", scene.right_lens),
                "eye_mirror_px": ("mirrored_left_lens_landmark_m", "eye-right", reflected_left_lens(scene)),
            }
            rows = [row for row in result["evidence"] if row["frame"] == scene.number]
            measured_roles = {pixel_rows[row["metric"]][1] for row in rows
                              if row["metric"].endswith("_reprojection_px")}
            for row in rows:
                metric = row["metric"]
                self.assertEqual(tuple(row), EVIDENCE_KEYS)
                self.assertEqual(row["image"], "")
                expected_bbox = roi
                role = metric.rsplit("_mask_", 1)[0].replace("_", "-")
                if metric.endswith("_mask_px"):
                    expected_bbox = self.mask_bounds(masks[role], roi)
                    self.assertEqual(row["value"], int(np.count_nonzero(masks[role])))
                if metric == "eye_mask_reuse":
                    self.assertTrue(np.array_equal(masks["eye-left"], masks["eye-right"]))
                    expected_bbox = self.mask_bounds(masks["eye-right"], roi)
                if metric == "eye_lens_separation_px":
                    left = self.mask_bounds(masks["eye-left"], roi)
                    right = self.mask_bounds(masks["eye-right"], roi)
                    expected_bbox = [min(left[0], right[0]), min(left[1], right[1]),
                                     max(left[2], right[2]), max(left[3], right[3])]
                    self.assertAlmostEqual(row["value"], math.dist(
                        centroid(masks["eye-left"])[0], centroid(masks["eye-right"])[0]), places=5)
                if metric in pixel_rows:
                    fact, role, point = pixel_rows[metric]
                    expected_bbox = self.mask_bounds(masks[role], roi)
                    if metric == "eye_mirror_px" and "eye-left" in measured_roles:
                        left = self.mask_bounds(masks["eye-left"], roi)
                        x0, y0, x1, y1 = expected_bbox
                        expected_bbox = [min(x0, left[0]), min(y0, left[1]),
                                         max(x1, left[2]), max(y1, left[3])]
                    observed, _ = centroid(masks[role])
                    expected_crosschecks.append((fact, crop_pixel(point), observed, row))
                self.assertEqual(row["bbox"], expected_bbox, row)
        self.assertEqual(len(result["facts_crosscheck"]), len(expected_crosschecks))
        for row, (fact, projected, observed, evidence) in zip(
                result["facts_crosscheck"], expected_crosschecks):
            self.assertEqual(tuple(row), CROSSCHECK_KEYS)
            self.assertEqual(row["fact"], fact)
            for actual, expected in zip(row["projected_px"], projected):
                self.assertAlmostEqual(actual, expected, places=5)
            for actual, expected in zip(row["observed_px"], observed):
                self.assertAlmostEqual(actual, expected, places=5)
            self.assertAlmostEqual(row["error_px"], math.dist(projected, observed), places=5)
            self.assertEqual(row["error_px"], evidence["value"])
            self.assertEqual(row["tolerance_px"], evidence["threshold"])

    @staticmethod
    def mask_bounds(mask, roi):
        columns = np.flatnonzero(mask.any(axis=0))
        rows = np.flatnonzero(mask.any(axis=1))
        if not rows.size:
            return roi
        return [int(columns[0]), int(rows[0]), int(columns[-1]) + 1, int(rows[-1]) + 1]


class Contract(Base):
    def test_result_keys_are_the_review_contract_shape(self):
        for module in (face_centred, eye_symmetry):
            self.assertEqual(module.RESULT_KEYS, RESULT_KEYS)
            self.assertEqual(module.EVIDENCE_KEYS, EVIDENCE_KEYS)
            self.assertEqual(module.CROSSCHECK_KEYS, CROSSCHECK_KEYS)
        for verdicts in (face_centred.VERDICTS, eye_symmetry.VERDICTS):
            self.assertEqual(verdicts, ("pass", "fail", "unknown"))

    def test_live_path_is_refused_by_literal_before_any_read(self):
        lane = self.lane()
        facts, view = lane.load()
        for module in (face_centred, eye_symmetry):
            for request in ({"id": module.KIND, "origin": "capture"},
                            {"id": module.KIND, "media": "take.mp4"},
                            {"id": module.KIND, "live": True}):
                with self.assertRaises(module.Refused) as caught:
                    module.evaluate(lane.frames(), facts, view, request)
                self.assertEqual(str(caught.exception), "LIVE_EXECUTION_PARKED")

    def test_caller_limits_are_echoed_and_used(self):
        face = self.evaluate(face_centred, self.lane(Scene(visor_lateral_m=0.060), name="f"),
                             sagittal_mm=100.0, forward_deg=15.0)[0]
        self.assertEqual(face["verdict"], "pass", face["reason"])
        self.assertEqual(self.metric(face, "visor_sagittal_mm")["threshold"], 100.0)
        self.assertEqual(self.metric(face, "visor_forward_deg")["threshold"], 15.0)
        eye = self.evaluate(eye_symmetry,
                            self.lane(Scene(right_lens_lateral_m=EVIDENCED_ASYM_M), name="e"),
                            mirror_mm=200.0, tolerance_px=5.0)[0]
        self.assertEqual(eye["verdict"], "pass", eye["reason"])
        self.assertEqual(self.metric(eye, "eye_mirror_mm")["threshold"], 200.0)
        self.assertEqual(self.metric(eye, "eye_mirror_px")["threshold"], 5.0)

    def test_malformed_frames_are_not_a_verdict(self):
        lane = self.lane()
        facts, view = lane.load()
        for module in (face_centred, eye_symmetry):
            with self.assertRaises(ValueError):
                module.evaluate([(7, np.zeros((EXTENT[1], EXTENT[0], 3)))],
                                facts, view, {"id": module.KIND})
            with self.assertRaises(ValueError):
                module.evaluate([], facts, view, {"id": ""})

    def test_empty_frames_with_valid_id_are_malformed(self):
        for module in (face_centred, eye_symmetry):
            with self.subTest(kind=module.KIND):
                with self.assertRaisesRegex(ValueError, "at least one one-based frame"):
                    module.evaluate(iter(()), None, None, {"id": module.KIND})

    def test_id_must_match_the_actual_result_schema(self):
        lane = self.lane()
        for module in (face_centred, eye_symmetry):
            with self.subTest(kind=module.KIND):
                with self.assertRaisesRegex(ValueError, "valid review question id"):
                    module.evaluate(lane.frames(), None, None, {"id": "question with spaces"})

    def test_all_rest_plane_bindings_are_required(self):
        scene = Scene()
        lane = self.lane(scene)
        for module in (face_centred, eye_symmetry):
            for field, metric in (("center_m", "rest_centre"),
                                  ("sagittal_normal_world", "rest_sagittal_normal"),
                                  ("forward_world", "rest_forward"), ("up_world", "rest_up")):
                with self.subTest(kind=module.KIND, field=field):
                    rest = rest_frame()
                    del rest[field]
                    result, _, _ = self.evaluate(module, lane, patch={"rest": rest})
                    self.assertEqual(result["verdict"], "unknown", result["reason"])
                    self.assertEqual(self.metric(result, metric)["bbox"], [0, 0, *EXTENT])
                    self.assertEqual(result["facts_crosscheck"], [])

    def test_invalid_nested_head_and_ocular_transforms_are_unknown(self):
        scene = Scene()
        lane = self.lane(scene)
        for module in (face_centred, eye_symmetry):
            for bone in ("bone_5", "VIEW | Right ocular"):
                with self.subTest(kind=module.KIND, bone=bone):
                    bones = scene.facts()["world_from_bone"]
                    matrix = bones[bone]
                    nested = [matrix[i:i + 4] for i in range(0, 16, 4)]
                    nested[0][1] = "invalid"
                    bones[bone] = nested
                    result, _, _ = self.evaluate(module, lane, patch={"bones": bones})
                    self.assertEqual(result["verdict"], "unknown", result["reason"])
                    self.assertEqual(self.metric(result, "posed_bones")["bbox"], [0, 0, *EXTENT])
                    self.assertEqual(result["facts_crosscheck"], [])

    def test_missing_head_bone_yields_unknown_with_the_inspected_roi(self):
        scene = Scene()
        lane = self.lane(scene)
        bones = scene.facts()["world_from_bone"]
        del bones["bone_5"]
        for module in (face_centred, eye_symmetry):
            with self.subTest(kind=module.KIND):
                result, _, _ = self.evaluate(module, lane, patch={"bones": bones})
                self.assertEqual(result["verdict"], "unknown", result["reason"])
                self.assertEqual(self.metric(result, "posed_bones")["bbox"], [0, 0, *EXTENT])
                self.assertEqual(result["facts_crosscheck"], [])

    def test_pose_limits_are_validated_and_echoed(self):
        lane = self.lane()
        rest = rest_frame()
        skew = math.radians(2.5)
        rest["forward_world"] = [math.sin(skew), -math.cos(skew), 0.0]
        for module in (face_centred, eye_symmetry):
            with self.subTest(kind=module.KIND):
                for name in ("rest_skew_deg", "min_separation_mm"):
                    with self.assertRaisesRegex(ValueError, name):
                        self.evaluate(module, lane, **{name: False})
                result, _, _ = self.evaluate(module, lane, patch={"rest": rest})
                self.assertEqual(result["verdict"], "unknown")
                row = self.metric(result, "rest_skew_deg")
                self.assertEqual((row["value"], row["threshold"]), (2.5, 1.0))
                result, _, _ = self.evaluate(module, lane, min_separation_mm=150.0)
                self.assertEqual(result["verdict"], "unknown")
                row = self.metric(result, "posed_eye_separation_mm")
                self.assertEqual((row["value"], row["threshold"]), (140.0, 150.0))

    def test_valid_bone_scales_leave_world_geometry_and_crosschecks_unchanged(self):
        scene = Scene(head_bone_lateral_m=0.000024)
        lane = self.lane(scene)
        for module in (face_centred, eye_symmetry):
            baseline, _, _ = self.evaluate(module, lane)
            self.assertEqual(baseline["verdict"], "pass", baseline["reason"])
            for scale in (1.0, 1.25):
                with self.subTest(kind=module.KIND, scale=scale):
                    bones = scene.facts()["world_from_bone"]
                    for bone in ("bone_5", "VIEW | Right ocular", "VIEW | Left ocular"):
                        matrix = bones[bone]
                        column_norm = math.hypot(*matrix[0:12:4])
                        for row in (0, 4, 8):
                            matrix[row:row + 3] = [value * scale / column_norm
                                                   for value in matrix[row:row + 3]]
                    result, _, _ = self.evaluate(module, lane, patch={"bones": bones})
                    self.assertEqual(result, baseline)

    def assert_independent_evaluator(self, target, sibling):
        lane = self.lane()
        script = """
import importlib
import sys
import numpy as np
import review.posed
from review.inputs import adapter

posed_dir, target, sibling, facts_dir, recorded_view = sys.argv[1:]
review.posed.__path__ = [posed_dir]
sys.modules['review.posed.' + sibling] = None
module = importlib.import_module('review.posed.' + target)
facts, view = adapter.load_inputs(facts_dir, recorded_view, {rasters!r})
frames = [(7, np.zeros({shape!r}, dtype=np.uint8))]
result = module.evaluate(frames, facts, view, {{'id': target, 'origin': 'fixture'}})
assert result['verdict'] == 'pass', result
""".format(rasters=lane.rasters, shape=(EXTENT[1], EXTENT[0], 3))
        result = subprocess.run([sys.executable, "-B", "-c", script,
                                 str(Path(__file__).resolve().parent), target, sibling,
                                 str(lane.root / "facts"), str(RECORDED_VIEW)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_face_centred_evaluates_with_eye_symmetry_unavailable(self):
        self.assert_independent_evaluator("face_centred", "eye_symmetry")

    def test_eye_symmetry_evaluates_with_face_centred_unavailable(self):
        self.assert_independent_evaluator("eye_symmetry", "face_centred")


class FacePositive(Base):
    def test_rolled_cropped_head_passes_with_reopened_values(self):
        scene = Scene()
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertLess(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertLess(self.metric(result, "eye_midpoint_sagittal_mm")["value"], 1e-6)
        self.assertLess(self.metric(result, "visor_forward_deg")["value"], 1e-5)
        self.assertGreater(NAIVE_WORLD_X_MM, 100.0)
        for fact in ("visor_landmark_m", "eye_right_lens_landmark_m",
                     "eye_left_lens_landmark_m"):
            row = self.cross(result, fact)
            self.assertLess(row["error_px"], 0.25, row)
            self.assertEqual(row["tolerance_px"], 4.0)

    def test_projection_is_the_adapters_crop_local_tuple_and_its_own_pinhole(self):
        scene = Scene()
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        shot = view(scene.number, "shot")
        self.assertEqual(shot.raster.window, CROP)
        for point, fact in ((scene.visor, "visor_landmark_m"),
                            (scene.right_lens, "eye_right_lens_landmark_m"),
                            (scene.left_lens, "eye_left_lens_landmark_m")):
            row = self.cross(result, fact)
            pixel, depth, status = shot.project(point)
            self.assertEqual(status, "in_frame")
            self.assertAlmostEqual(pixel[0], row["projected_px"][0], places=5)
            self.assertAlmostEqual(pixel[1], row["projected_px"][1], places=5)
            self.assertAlmostEqual(crop_pixel(point)[0], row["projected_px"][0], places=4)
            self.assertAlmostEqual(crop_pixel(point)[1], row["projected_px"][1], places=4)
            self.assertGreater(depth, 2.0)
        masks = scene.masks()
        for role, fact in (("visor", "visor_landmark_m"),
                           ("eye-right", "eye_right_lens_landmark_m"),
                           ("eye-left", "eye_left_lens_landmark_m")):
            measured, area = centroid(masks[role])
            row = self.cross(result, fact)
            self.assertAlmostEqual(measured[0], row["observed_px"][0], places=5)
            self.assertAlmostEqual(measured[1], row["observed_px"][1], places=5)
            self.assertEqual(self.metric(result, f"{role.replace('-', '_')}_mask_px")["value"],
                             float(area))


class FaceNegative(Base):
    def test_visor_and_its_honest_facts_moved_off_plane_fail_at_zero_reprojection(self):
        scene = Scene(visor_lateral_m=0.060, snap_visor_pixel=True)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertAlmostEqual(self.metric(result, "visor_sagittal_mm")["value"], 60.0,
                               places=3)
        self.assertGreater(self.metric(result, "visor_forward_deg")["value"], 3.0)
        self.assertEqual(self.cross(result, "visor_landmark_m")["error_px"], 0.0)
        for fact in ("visor_landmark_m", "eye_right_lens_landmark_m",
                     "eye_left_lens_landmark_m"):
            self.assertLess(self.cross(result, fact)["error_px"], 0.25)
        self.assertEqual(self.breaches(result), ["visor_forward_deg", "visor_sagittal_mm"])
        self.assertIn("largest measured pixel error", result["reason"])

    def test_honest_in_plane_visor_shift_fails_on_forward_angle(self):
        scene = Scene(visor_up_m=0.060)
        result, _, _ = self.evaluate(face_centred, self.lane(scene))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.metric(result, "visor_sagittal_mm")["value"], 0.0)
        angular = self.metric(result, "visor_forward_deg")
        self.assertAlmostEqual(angular["value"], math.degrees(math.atan2(0.060, VISOR_FORWARD_M)),
                               places=5)
        self.assertEqual(angular["threshold"], 3.0)
        self.assertLess(self.cross(result, "visor_landmark_m")["error_px"], 0.25)
        self.assertEqual(self.breaches(result), ["visor_forward_deg"])

    def test_mask_drawn_off_its_projection_fails_on_pixels_only(self):
        scene = Scene(visor_mask_shift_px=(12.0, 0.0))
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertLess(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertAlmostEqual(self.metric(result, "visor_reprojection_px")["value"], 12.0,
                               delta=0.3)
        self.assertEqual(self.breaches(result), ["visor_reprojection_px"])
        self.assertIn("frame 7: visor_reprojection_px", result["reason"])

    def test_absent_pose_yields_unknown_with_the_inspected_roi(self):
        scene = Scene(bones=False)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(len(result["evidence"]), 1)
        row = result["evidence"][0]
        self.assertEqual(row["frame"], scene.number)
        self.assertEqual(row["bbox"], [0, 0, EXTENT[0], EXTENT[1]])
        self.assertEqual(row["metric"], "posed_bones")
        self.assertIn("The inspected ROI is [0, 0, 320, 180]", result["reason"])
        self.assertIn("world_from_bone", result["reason"])

    def test_head_forward_that_contradicts_the_posed_lateral_is_unknown(self):
        scene = Scene(head_forward_yaw_deg=30.0)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        row = self.metric(result, "pose_basis_deg")
        self.assertAlmostEqual(row["value"], 30.0, places=3)
        self.assertEqual(row["threshold"], 2.0)
        self.assertIn("contradicts the posed lateral axis", result["reason"])
        self.assertIn("The inspected ROI is [0, 0, 320, 180]", result["reason"])

    def test_mask_that_is_not_the_crop_extent_cannot_be_a_centroid(self):
        scene = Scene()
        lane = self.lane(scene)
        films = np.zeros((FILM[1], FILM[0]), dtype=bool)
        films[disc(VISOR_RADIUS_PX, film_pixel(scene.visor), (FILM[1], FILM[0]))] = True
        result, _, _ = self.evaluate(face_centred, lane, patch={"role": "visor", "picture": films})
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        row = self.metric(result, "visor_mask_extent_px")
        self.assertEqual(row["value"], float(FILM[0] * FILM[1]))
        self.assertEqual(row["threshold"], float(EXTENT[0] * EXTENT[1]))
        self.assertIn("not crop-local", result["reason"])

    def test_eye_pair_translation_is_not_attributed_to_the_visor(self):
        scene = Scene(both_eyes_offset_m=0.020)
        result, _, _ = self.evaluate(face_centred, self.lane(scene))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.metric(result, "visor_sagittal_mm")["value"], 0.0)
        self.assertEqual(self.metric(result, "eye_midpoint_sagittal_mm")["value"], 20.0)
        self.assertEqual(self.breaches(result), ["eye_midpoint_sagittal_mm"])

    def test_geometry_failure_survives_partial_pixel_evidence(self):
        scene = Scene(visor_lateral_m=0.060)
        lane = self.lane(scene)
        for missing in (("visor",), ("visor", "eye-right", "eye-left")):
            with self.subTest(missing=missing):
                result, _, _ = self.evaluate(face_centred, lane, patch={"missing_roles": missing})
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertEqual(self.metric(result, "visor_sagittal_mm")["value"], 60.0)
                self.assertEqual(len(result["facts_crosscheck"]), 3 - len(missing))
                self.assertIn("pixel crosschecks unavailable", result["reason"])
                self.assertNotIn("visor_mask_px", result["reason"])
                self.assertNotIn("pixel error 0.000", result["reason"])

    def test_geometry_and_pixel_breaches_keep_their_own_frames(self):
        lane = self.lane(Scene(number=7, visor_lateral_m=0.060),
                         Scene(number=8, visor_mask_shift_px=(12.0, 0.0)))
        result, _, _ = self.evaluate(face_centred, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("frame 7: visor_sagittal_mm 60.000 mm exceeds", result["reason"])
        self.assertIn("frame 8: visor_reprojection_px", result["reason"])
        self.assertEqual(self.metric(result, "visor_sagittal_mm", 8)["value"], 0.0)
        self.assertLess(self.metric(result, "visor_reprojection_px", 7)["value"], 0.25)


class EyePositive(Base):
    def test_mirrored_eyes_pass_with_mm_and_px_residuals(self):
        scene = Scene()
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertLess(self.metric(result, "eye_mirror_mm")["value"], 1e-6)
        self.assertLess(self.metric(result, "eye_mirror_px")["value"], 0.25)
        self.assertEqual(self.metric(result, "eye_mirror_mm")["threshold"], 1.0)
        self.assertEqual(self.metric(result, "eye_mirror_px")["threshold"], 1.0)
        areas = (self.metric(result, "eye_left_mask_px")["value"],
                 self.metric(result, "eye_right_mask_px")["value"])
        self.assertEqual(areas[0], areas[1])

    def test_both_observed_lenses_are_checked_against_their_own_projection(self):
        scene = Scene()
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(sorted(row["fact"] for row in result["facts_crosscheck"]),
                         ["eye_left_lens_landmark_m", "eye_right_lens_landmark_m",
                          "mirrored_left_lens_landmark_m"])
        for fact in ("eye_left_lens_landmark_m", "eye_right_lens_landmark_m"):
            self.assertLess(self.cross(result, fact)["error_px"], 0.25)
        mirror = self.cross(result, "mirrored_left_lens_landmark_m")
        self.assertLess(mirror["error_px"], 0.25)
        masks = scene.masks()
        right, area = centroid(masks["eye-right"])
        self.assertAlmostEqual(right[0], mirror["observed_px"][0], places=5)
        self.assertAlmostEqual(right[1], mirror["observed_px"][1], places=5)
        reflected = reflected_left_lens(scene)
        self.assertAlmostEqual(crop_pixel(reflected)[0], mirror["projected_px"][0], places=4)
        self.assertAlmostEqual(crop_pixel(reflected)[1], mirror["projected_px"][1], places=4)
        self.assertEqual(area, int(self.metric(result, "eye_right_mask_px")["value"]))


class EyeNegative(Base):
    def test_one_eye_displaced_with_equal_areas_fails(self):
        scene = Scene(right_lens_pixel_shift=(2.0, 0.0))
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.metric(result, "eye_left_mask_px")["value"],
                         self.metric(result, "eye_right_mask_px")["value"],
                         "this negative carries exactly equal eye areas")
        for fact in ("eye_left_lens_landmark_m", "eye_right_lens_landmark_m"):
            self.assertLess(self.cross(result, fact)["error_px"], 0.25)
        expected_mm = 1000.0 * math.dist(reflected_left_lens(scene), scene.right_lens)
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"], expected_mm,
                               places=5)
        self.assertGreater(expected_mm, 10.0)
        self.assertAlmostEqual(self.metric(result, "eye_mirror_px")["value"],
                               mirror_px(scene), delta=0.3)
        self.assertEqual(self.breaches(result), ["eye_mirror_mm", "eye_mirror_px"])
        self.assertIn("measured areas eye_left_mask_px 202 px, eye_right_mask_px 202 px",
                      result["reason"])

    def test_duplicated_mask_over_the_opposite_eye_fails(self):
        scene = Scene(left_mask_from_right=True)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertLess(self.metric(result, "eye_mirror_mm")["value"], 1e-6)
        self.assertLess(self.metric(result, "eye_mirror_px")["value"], 0.25)
        separation = self.metric(result, "eye_left_reprojection_px")["value"]
        self.assertGreater(separation, 20.0)
        self.assertEqual(self.breaches(result), ["eye_left_reprojection_px", "eye_mask_reuse"])
        self.assertAlmostEqual(self.cross(result, "eye_right_lens_landmark_m")["error_px"],
                               0.0, delta=0.25)

    def test_duplicate_mask_fails_even_when_both_projections_fit(self):
        scene = Scene(yaw_deg=88.0, roll_deg=0.0, left_mask_from_right=True)
        result, _, _ = self.evaluate(eye_symmetry, self.lane(scene))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.breaches(result), ["eye_mask_reuse"])
        row = self.metric(result, "eye_mask_reuse")
        self.assertEqual((row["value"], row["threshold"]), (2.0, 1.0))
        for fact in ("eye_left_lens_landmark_m", "eye_right_lens_landmark_m"):
            witness = self.cross(result, fact)
            self.assertLess(witness["error_px"], witness["tolerance_px"])

    def test_distinct_masks_inside_one_pixel_tolerance_are_unresolved(self):
        scene = Scene(yaw_deg=88.0, roll_deg=0.0)
        result, _, _ = self.evaluate(eye_symmetry, self.lane(scene))
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(self.breaches(result), [])
        row = self.metric(result, "eye_lens_separation_px")
        self.assertGreater(row["value"], 0.0)
        self.assertLessEqual(row["value"], row["threshold"])
        self.assertEqual(len(result["facts_crosscheck"]), 3)

    def test_the_evidenced_asymmetric_rig_fails(self):
        scene = Scene(right_lens_lateral_m=EVIDENCED_ASYM_M)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"],
                               EVIDENCED_ASYM_M * 1000.0, places=6)
        self.assertEqual(self.breaches(result)[0], "eye_mirror_mm")
        self.assertIn("12.000", result["reason"])

    def test_absent_pose_yields_unknown_with_the_inspected_roi(self):
        scene = Scene(bones=False)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        row = result["evidence"][0]
        self.assertEqual(row["bbox"], [0, 0, EXTENT[0], EXTENT[1]])
        self.assertEqual(row["metric"], "posed_bones")
        self.assertIn("The inspected ROI is [0, 0, 320, 180]", result["reason"])

    def test_an_eye_mask_below_the_floor_is_unknown_not_a_pass(self):
        scene = Scene(eye_radius_px=1.0)
        lane = self.lane(scene)
        result, facts, view = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        row = self.metric(result, "eye_left_mask_px")
        self.assertLess(row["value"], row["threshold"])
        self.assertIn("too few pixels", result["reason"])

    def test_missing_rest_plane_yields_unknown(self):
        scene = Scene()
        lane = self.lane(scene)
        rest = dict(rest_frame())
        rest["sagittal_normal_world"] = [0.0, 1.0, 0.0]
        result, _, _ = self.evaluate(eye_symmetry, lane, patch={"rest": rest})
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(self.metric(result, "rest_basis_deg")["value"], 90.0)
        self.assertIn("does not reproduce the recorded rest sagittal normal",
                      result["reason"])

    def test_whole_eye_displacement_leaves_the_head_plane_fixed(self):
        scene = Scene(right_eye_offset_m=0.017)
        result, _, _ = self.evaluate(eye_symmetry, self.lane(scene))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.metric(result, "eye_left_mask_px")["value"], 202)
        self.assertEqual(self.metric(result, "eye_right_mask_px")["value"], 202)
        self.assertEqual(self.metric(result, "eye_mirror_mm")["value"], 17.0)
        self.assertGreater(self.metric(result, "eye_mirror_px")["value"], 1.0)
        for side in ("left", "right"):
            row = self.metric(result, f"eye_{side}_reprojection_px")
            self.assertLess(row["value"], row["threshold"])

    def test_unbound_calibration_cannot_hide_a_whole_eye_displacement(self):
        lane = self.lane(Scene(right_eye_offset_m=0.017))
        substituted = NEUTRAL_HEAD_BONE.copy()
        substituted[3] -= 0.0085
        result, _, _ = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(self.metric(result, "eye_mirror_mm")["value"], 17.0)
        self.assertGreater(self.metric(result, "eye_mirror_px")["value"], 1.0)
        for calibration in (NEUTRAL_HEAD_BONE, substituted):
            measured, _, _ = self.evaluate(eye_symmetry, lane,
                                           rest_world_from_head_bone=calibration)
            self.assertEqual(measured, result)

    def test_asymmetric_geometry_survives_partial_pixel_evidence(self):
        lane = self.lane(Scene(right_lens_lateral_m=EVIDENCED_ASYM_M))
        for missing, expected in ((("eye-left",), 2), (("eye-left", "eye-right"), 0)):
            with self.subTest(missing=missing):
                result, _, _ = self.evaluate(eye_symmetry, lane, patch={"missing_roles": missing})
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"],
                                       EVIDENCED_ASYM_M * 1000, places=5)
                self.assertEqual(len(result["facts_crosscheck"]), expected)
                self.assertIn("pixel crosschecks unavailable", result["reason"])
                self.assertNotIn("eye_left_mask_px", result["reason"])
                self.assertNotIn("0/0 px", result["reason"])

    def test_mirror_and_own_projection_breaches_keep_their_own_frames(self):
        lane = self.lane(Scene(number=7, right_lens_lateral_m=EVIDENCED_ASYM_M),
                         Scene(number=8, left_mask_from_right=True))
        result, _, _ = self.evaluate(eye_symmetry, lane)
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("frame 7: eye_mirror_mm 12.000 mm exceeds", result["reason"])
        self.assertIn("frame 8: eye_left_reprojection_px", result["reason"])
        self.assertEqual(self.metric(result, "eye_mirror_mm", 8)["value"], 0.0)
        self.assertLess(self.metric(result, "eye_left_reprojection_px", 7)["value"], 0.25)


if __name__ == "__main__":
    unittest.main()
