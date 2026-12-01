# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the `pose_residuals` face and eye readbacks.

The fixture is synthetic and self-contained: a 640x360 film, a 36 mm lens on a
36 mm sensor (640 px of scale, so 200 px/m at the rig's 3.2 m,
CTX_RV_fixtures.md:91-104), a delivery crop of ``(120, 64, 440, 244)``, and a
head yawed 30 deg and rolled 20 deg about its own forward axis.  Its facts are
shaped like ``view-u1b/facts/0089.json``: the ocular entries of
``world_from_bone`` are *scaled* affines (0.92 on the bone's third axis, the real
record's scale), `face_axis` carries `visor_landmark_m` and `head_forward_world`
and no `visor_forward_world`, and the rest frame carries the five landmarks the
posed plane is bound by.

Three numbers say what the fixture discriminates, and all three are recomputed
here:

* the visor sits 0.35 m along the posed forward whose world-X component plus
  its 7.36 mm drop is 0.17718 m, so a readback that measures against
  ``sagittal_normal_world`` instead of the posed lateral axis reports 177.18 mm
  where the true offset is 0 mm;
* the left lens mirrored across that same rest normal lands 81.7 mm from the
  right lens, where the mirrored terms are 0 mm and 0 px;
* the rest centre is 0.400 m behind the eye pair, so a readback that drops the
  rest carry reports 0 mm where the visor direction is 3.814 deg off forward.

Every mask is drawn crop-local, exactly as ``adapter.Facts.mask`` returns it, and
every projection is read from an ``adapter.View`` projection tuple
``(pixel, depth_m, status)``.  The face rows are reopened against a pinhole
written out in this file, so a projection is checked twice.  Nothing is imported
from a lane on disk, no Blender is used and no camera is re-derived from pixels.
"""

import json
import math
import os
import re
import tempfile
import unittest

import numpy as np

from review.inputs import adapter
from review.pose_residuals import eye_symmetry, face_centred, geometry

FILM = (640, 360)
CROP = (120, 64, 440, 244)
EXTENT = (CROP[2] - CROP[0], CROP[3] - CROP[1])
LENS_MM = 36.0
SCALE_PX = 640.0
NEAR_M = 0.1
FAR_M = 100.0
CAMERA_M = (0.0, -3.2, 1.2)
HEAD_M = (0.0, 0.0, 1.2)
YAW_DEG = 30.0
ROLL_DEG = 20.0
EYE_HALF_M = 0.070
LENS_FORWARD_M = 0.007
VISOR_FORWARD_M = 0.35
VISOR_UP_M = -0.00736
BONE_SCALE = 0.92
EYE_RADIUS_PX = 8.0
VISOR_RADIUS_PX = 12.0
CAMERA_NAME = "CINE P \u00b7 Posed"
RIG_WORLD_FROM_CAMERA = (1.0, 0.0, 0.0, 0.0,
                         0.0, 0.0, -1.0, -3.2,
                         0.0, 1.0, 0.0, 1.2,
                         0.0, 0.0, 0.0, 1.0)

#: Rest landmarks: the neutral rig, with the eye pair 0.400 m in front of the
#: dome centre and 7.36 mm above it, as `view-u1b/rest-frame.json` measures.
REST_CENTRE = (0.0, 0.0, 0.0)
REST_EYE_RIGHT = (EYE_HALF_M, -0.400, 0.00736)
REST_EYE_LEFT = (-EYE_HALF_M, -0.400, 0.00736)

#: The scaled ocular affines of `view-u1b/facts/0089.json` are pinned verbatim.
#: The binding test checks both entry lengths and every value. Each of the three
#: column norms is 0.920000, so the block has one uniform scale. The
#: path is only read by `RecordedAffine.test_the_pinned_record_is_the_lane_file`,
#: which binds these constants to the named input and skips when it is absent.
#: [CITED: build/rp4/out/RP4/lanes/studio-next/view-u1b/facts/0089.json]
LANE_FACTS = ("/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next"
              "/view-u1b/facts/0089.json")
RECORDED_RIGHT = (0.13566385209560394, 0.9099427461624146, -2.810359092109138e-07,
                  -0.8164551854133606, -0.9099427461624146, 0.13566361367702484,
                  8.225440950582197e-08, -0.01102943904697895, 9.276380552591945e-08,
                  2.056360273172686e-07, 0.9200003743171692, 1.1939736604690552,
                  0.0, 0.0, 0.0, 1.0)
RECORDED_LEFT = (0.13566385209560394, 0.9099428057670593, 3.495812563869549e-07,
                 -0.7882372140884399, -0.9099427461624146, 0.13566362857818604,
                 1.7821788844685216e-07, -0.20029747486114502, 9.339302664557181e-08,
                 -4.5239926294016186e-07, 0.9200003743171692, 1.1939737796783447,
                 0.0, 0.0, 0.0, 1.0)
RECORDED_LENS_RIGHT = (-0.8164553046226501, -0.011029413901269436, 1.1939735412597656)
RECORDED_LENS_LEFT = (-0.7882372736930847, -0.20029747486114502, 1.1939738988876343)
RECORDED_HEAD_FORWARD = (0.9890679717063904, 0.14746040105819702, 4.053644531154532e-08)
RECORDED_VISOR = (-0.8109833598136902, -0.10695116966962814, 1.1866137981414795)
RECORDED_CENTER_M = (7.059839117573574e-05, 0.005519927479326725, 1.2567200660705566)
RECORDED_FORWARD = (-0.0010649709729477763, -0.9999993443489075, 0.0)
RECORDED_UP = (0.0, 0.0, 1.0)
RECORDED_SAGITTAL = (0.9999993443489075, -0.0010649709729477763, 0.0)
RECORDED_EYE_RIGHT = (0.09530715644359589, -0.410941481590271, 1.2640799283981323)
RECORDED_EYE_LEFT = (-0.09605272114276886, -0.41073766350746155, 1.2640799283981323)

#: Regenerated from the pinned transforms, not copied from the earlier receipt:
#: `hypot` of the two origins reopens at 191.359984 mm, the unit lateral axis is
#: (-0.147460, 0.989068, -6.2e-07) and the eye midpoint is
#: (-0.802346, -0.105663, 1.193974) m [MEASURED].
RECORDED_SEPARATION_MM = 191.35998350402497

EVIDENCE_KEYS = geometry.EVIDENCE_KEYS
CROSSCHECK_KEYS = geometry.CROSSCHECK_KEYS
SEGMENT = re.compile(r"frame (\d+): ([a-z_]+) ([\d.]+)")

#: A rest frame that is present-but-wrong is different from no rest frame at all.
ABSENT = object()


def dot(left, right):
    return sum(left[index] * right[index] for index in range(3))


def cross(left, right):
    return (left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0])


def unit(vector):
    size = math.sqrt(dot(vector, vector))
    return tuple(component / size for component in vector)


def add(left, right):
    return tuple(left[index] + right[index] for index in range(3))


def scale(factor, vector):
    return tuple(factor * component for component in vector)


def rotate(vector, axis, degrees):
    """Rodrigues rotation of `vector` about the unit `axis`."""
    angle = math.radians(degrees)
    return add(add(scale(math.cos(angle), vector),
                   scale(math.sin(angle), cross(axis, vector))),
               scale((1.0 - math.cos(angle)) * dot(axis, vector), axis))


def head_basis(yaw_deg=YAW_DEG, roll_deg=ROLL_DEG):
    """The posed head axes: yaw about world +Z, then roll about the head forward."""
    yaw, roll = math.radians(yaw_deg), math.radians(roll_deg)
    lateral = (math.cos(yaw), math.sin(yaw), 0.0)
    forward = (math.sin(yaw), -math.cos(yaw), 0.0)
    up = (0.0, 0.0, 1.0)
    rolled_lateral = add(scale(math.cos(roll), lateral),
                         scale(math.sin(roll), cross(forward, lateral)))
    rolled_up = add(scale(math.cos(roll), up), scale(math.sin(roll), cross(forward, up)))
    return unit(rolled_lateral), unit(forward), unit(rolled_up)


def ocular_matrix(lateral, forward, up, origin, bone_scale=BONE_SCALE):
    """The recorded ocular shape: one uniform scale on `(-lateral, forward, up)`.

    All three columns carry `bone_scale`, exactly as the lane writes them: the
    three column norms of `view-u1b/facts/0089.json` are 0.920000 each and their
    pairwise dot products are ~1e-7, so the block is a similarity and
    `geometry.affine` admits it on that shape (B4).
    """
    rows = [[bone_scale * -lateral[row], bone_scale * forward[row], bone_scale * up[row],
             origin[row]] for row in range(3)]
    rows.append([0.0, 0.0, 0.0, 1.0])
    return [value for row in rows for value in row]


def film_pixel(point):
    """The rig's own pinhole, written out here independently of the adapter."""
    depth = point[1] - CAMERA_M[1]
    return (FILM[0] / 2.0 + SCALE_PX * point[0] / depth,
            FILM[1] / 2.0 - SCALE_PX * (point[2] - CAMERA_M[2]) / depth)


def crop_pixel(point):
    pixel = film_pixel(point)
    return (pixel[0] - CROP[0], pixel[1] - CROP[1])


def local_pixel(point, crop=CROP):
    pixel = film_pixel(point)
    return (pixel[0] - crop[0], pixel[1] - crop[1])


def disc(radius, centre, shape=(EXTENT[1], EXTENT[0])):
    rows, columns = np.mgrid[0:shape[0], 0:shape[1]]
    return (columns + 0.5 - centre[0]) ** 2 + (rows + 0.5 - centre[1]) ** 2 <= radius * radius


def centroid(picture):
    rows, columns = np.nonzero(picture)
    return (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5), int(rows.size)


def rest_frame(**overrides):
    """The rest landmarks, in the schema `view-u1b/rest-frame.json` publishes."""
    document = {"schema": "rp4.sn-view-u1b.rest/v1",
                "coordinates": "Blender world meters; neutral armature REST pose",
                "center_m": list(REST_CENTRE),
                "forward_world": [0.0, -1.0, 0.0],
                "up_world": [0.0, 0.0, 1.0],
                "sagittal_normal_world": [1.0, 0.0, 0.0],
                "eye_front_center_m": {"Right": list(REST_EYE_RIGHT),
                                       "Left": list(REST_EYE_LEFT)},
                "eye_mirror_error_mm": 0.0,
                "visor_center_m": [0.0, -0.400, 0.0],
                "neutral_visor_angle_deg": 0.0,
                "shoulder_bones": ["bone_6", "bone_10"]}
    document.update(overrides)
    return {key: value for key, value in document.items() if value is not None}


def without(frame, *keys):
    return {key: value for key, value in frame.items() if key not in keys}


class Shot:
    """One frame's calibrated view, in the adapter's `project` tuple shape."""

    def __init__(self, crop=CROP):
        self.raster = type("Raster", (), {"window": tuple(crop)})()

    def project(self, point):
        pixel = film_pixel(point)
        depth = point[1] - CAMERA_M[1]
        x0, y0, x1, y1 = self.raster.window
        local = (pixel[0] - x0, pixel[1] - y0)
        if 0.0 <= local[0] < x1 - x0 and 0.0 <= local[1] < y1 - y0:
            return local, depth, "in_frame"
        return None, depth, "outside_crop"


def adapter_view(crop=CROP):
    """The real `review.inputs.adapter.View`, so the tuple is the shipped one."""
    matrix = np.array(RIG_WORLD_FROM_CAMERA, dtype=float).reshape(4, 4)
    view = np.linalg.inv(matrix)
    projection = np.zeros((4, 4), dtype=float)
    projection[0, 0] = 2.0 * SCALE_PX / FILM[0]
    projection[1, 1] = 2.0 * SCALE_PX / FILM[1]
    projection[2, 2] = -(FAR_M + NEAR_M) / (FAR_M - NEAR_M)
    projection[2, 3] = -2.0 * FAR_M * NEAR_M / (FAR_M - NEAR_M)
    projection[3, 2] = -1.0
    raster = adapter.Raster(FILM[0], FILM[1], 1.0, 1.0, tuple(crop))
    optics = {"near_m": NEAR_M, "far_m": FAR_M, "lens_mm": LENS_MM}
    return adapter.View(CAMERA_NAME, matrix, view, projection, raster, optics)


class Scene:
    """One synthetic posed frame: its geometry, its facts and the passes drawn from it."""

    def __init__(self, number=7, yaw_deg=YAW_DEG, roll_deg=ROLL_DEG,
                 visor_lateral_m=0.0, visor_rotate_deg=0.0, left_lens_lateral_m=0.0,
                 right_lens_lateral_m=0.0,
                 visor_mask_shift_px=(0.0, 0.0), left_mask_from_right=False,
                 left_mask_shift_px=(0.0, 0.0), right_mask_shift_px=(0.0, 0.0),
                 bones=True, rest=ABSENT):
        self.number = number
        self.bones = bones
        self.rest = rest_frame() if rest is ABSENT else rest
        self.lateral, self.forward, self.up = head_basis(yaw_deg, roll_deg)
        self.head = HEAD_M
        self.right_bone = add(self.head, scale(EYE_HALF_M, self.lateral))
        self.left_bone = add(self.head, scale(-EYE_HALF_M, self.lateral))
        self.right_lens = add(add(self.right_bone, scale(LENS_FORWARD_M, self.forward)),
                              scale(right_lens_lateral_m, self.lateral))
        self.left_lens = add(add(self.left_bone, scale(LENS_FORWARD_M, self.forward)),
                             scale(left_lens_lateral_m, self.lateral))
        if isinstance(self.rest, dict) and "center_m" in self.rest:
            eyes = self.rest["eye_front_center_m"]
            carried = tuple(self.rest["center_m"][index]
                            - (eyes["Right"][index] + eyes["Left"][index]) / 2.0
                            for index in range(3))
        else:
            carried = (0.0, 0.0, 0.0)
        rest_lateral, rest_forward, rest_up = (1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)
        self.centre = tuple(self.head[index]
                            + dot(carried, rest_lateral) * self.lateral[index]
                            + dot(carried, rest_forward) * self.forward[index]
                            + dot(carried, rest_up) * self.up[index] for index in range(3))
        self.visor = add(add(self.head,
                             add(scale(VISOR_FORWARD_M, self.forward),
                                 scale(VISOR_UP_M, self.up))),
                         scale(visor_lateral_m, self.lateral))
        if visor_rotate_deg:
            self.visor = add(self.centre,
                             rotate(tuple(self.visor[index] - self.centre[index]
                                          for index in range(3)),
                                    self.lateral, visor_rotate_deg))
        self.visor_mask_shift_px = visor_mask_shift_px
        self.left_mask_from_right = left_mask_from_right
        self.left_mask_shift_px = left_mask_shift_px
        self.right_mask_shift_px = right_mask_shift_px
        self.right_bone_matrix = ocular_matrix(self.lateral, self.forward, self.up,
                                               self.right_bone)
        self.left_bone_matrix = ocular_matrix(self.lateral, self.forward, self.up,
                                              self.left_bone)

    def facts(self):
        document = {"schema": "rp4.sn-view-u1b.frame/v1",
                    "frame": self.number,
                    "seconds": (self.number - 1) / 24.0,
                    "camera": {"object": CAMERA_NAME,
                               "world_from_camera": list(RIG_WORLD_FROM_CAMERA),
                               "lens_mm": LENS_MM, "sensor_mm": [36.0, 24.0],
                               "sensor_fit": "AUTO", "shift_xy": [0.0, 0.0],
                               "focus_distance_m": 3.2, "aperture_fstop": 2.8},
                    "face_axis": {"visor_landmark_m": list(self.visor),
                                  "head_forward_world": list(self.forward),
                                  "body_forward_world": [0.0, -1.0, 0.0],
                                  "head_relative_yaw_deg": 0.0,
                                  "visor_arm_clearance": {"Right": {"lower_bound_mm": 249.0},
                                                          "Left": {"lower_bound_mm": 251.0}}},
                    "eyes": {"Right": {"bone": "VIEW | Right ocular",
                                       "mesh": "FACE | Right eye",
                                       "position_m": list(self.right_bone),
                                       "axis_world": list(self.forward),
                                       "aim_error_deg": 0.0,
                                       "lens_landmark_m": list(self.right_lens)},
                             "Left": {"bone": "VIEW | Left ocular",
                                      "mesh": "FACE | Left eye",
                                      "position_m": list(self.left_bone),
                                      "axis_world": list(self.forward),
                                      "aim_error_deg": 0.0,
                                      "lens_landmark_m": list(self.left_lens)}},
                    "play_cap_position_m": [0.09, 0.40, 0.90]}
        if self.bones:
            document["world_from_bone"] = {
                "VIEW | Right ocular": self.right_bone_matrix,
                "VIEW | Left ocular": self.left_bone_matrix,
                "bone_6": ocular_matrix((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
                                        (-1.148608, -0.377434, 0.861233), 1.0),
                "bone_16": ocular_matrix((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                         (0.3, 0.1, 0.0), 1.0)}
        return document

    def masks(self, crop=CROP):
        picture = {}
        shape = (crop[3] - crop[1], crop[2] - crop[0])
        pixel = local_pixel(self.visor, crop)
        picture["visor"] = disc(VISOR_RADIUS_PX,
                                (pixel[0] + self.visor_mask_shift_px[0],
                                 pixel[1] + self.visor_mask_shift_px[1]), shape)
        right = local_pixel(self.right_lens, crop)
        left = right if self.left_mask_from_right else local_pixel(self.left_lens, crop)
        picture["eye-right"] = disc(EYE_RADIUS_PX,
                                    (right[0] + self.right_mask_shift_px[0],
                                     right[1] + self.right_mask_shift_px[1]), shape)
        picture["eye-left"] = disc(EYE_RADIUS_PX,
                                   (left[0] + self.left_mask_shift_px[0],
                                    left[1] + self.left_mask_shift_px[1]), shape)
        return picture


class Facts:
    """The `facts` protocol of `review.inputs.adapter`, with replaced passes."""

    def __init__(self, scenes, rest=ABSENT, masks=None):
        self._records = {scene.number: scene.facts() for scene in scenes}
        self._masks = masks if masks is not None else {scene.number: scene.masks()
                                                       for scene in scenes}
        if rest is ABSENT:
            if scenes:
                self.rest = scenes[0].rest
            else:
                self.rest = rest_frame()
        else:
            self.rest = rest
        self.pins = {}
        self.lane = None

    def __getitem__(self, number):
        return self._records.get(number)

    def mask(self, number, role):
        return (self._masks.get(number) or {}).get(role)


class Boom:
    """An input that must never be read, for the refusal-order test."""

    def __iter__(self):
        raise AssertionError("the refusal must happen before frame iteration")

    def __getitem__(self, number):
        raise AssertionError("the refusal must happen before indexing an input")

    def __getattr__(self, name):
        raise AssertionError(f"the refusal must happen before reading input attribute {name}")

    def __call__(self, number, role):
        raise AssertionError("the refusal must happen before any view read")


class Refusing:
    """The `facts` protocol where a chosen read raises the adapter's refusal."""

    def __init__(self, record=None, rest=None, masks=None, error=None, at=()):
        self._record = record
        self._rest = rest
        self._masks = masks or {}
        self._error = error
        self._at = set(at)

    @property
    def rest(self):
        if "rest" in self._at:
            raise self._error
        return self._rest

    def __getitem__(self, number):
        if "facts" in self._at:
            raise self._error
        return self._record

    def mask(self, number, role):
        if "mask" in self._at:
            raise self._error
        return self._masks.get(role)


class Broken:
    """Reads that fail in an untyped way stay ordinary absence, not a refusal."""

    rest = None

    def __getitem__(self, number):
        raise KeyError(number)

    def mask(self, number, role):
        raise TypeError("this object has no passes")


class RefusingShot(Shot):
    """A calibrated view whose projection raises the adapter's refusal."""

    def __init__(self, error):
        super().__init__()
        self._error = error

    def project(self, point):
        raise self._error


def refusing_view(error):
    def view(number, role):
        raise error
    return view


def any_shot(number, role):
    """A calibrated shot for whatever frame is asked, so a later read is reached."""
    return Shot() if role == "shot" else None


def rgb(height=EXTENT[1], width=EXTENT[0]):
    return np.full((height, width, 3), 128, dtype=np.uint8)


def view_of(*scenes, shot=None, crop=CROP):
    shots = {scene.number: (shot if shot is not None else Shot(crop)) for scene in scenes}
    return lambda number, role: shots.get(number) if role == "shot" else None


class Base(unittest.TestCase):
    def evaluate(self, module, scenes, facts=None, view=None, raster=EXTENT, **params):
        facts = facts if facts is not None else Facts(scenes)
        view = view if view is not None else view_of(*scenes)
        request = {"id": module.KIND, "origin": "fixture"}
        request.update(params)
        frames = [(scene.number, rgb(raster[1], raster[0])) for scene in scenes]
        result = module.evaluate(frames, facts, view, request)
        self.assert_reopens(result, raster)
        return result

    def metric(self, result, name, frame=None):
        for row in result["evidence"]:
            if row["metric"] == name and (frame is None or row["frame"] == frame):
                return row
        raise AssertionError(f"{name} is absent from the {result['verdict']} evidence: "
                             f"{result['reason']}")

    def metrics(self, result):
        return [row["metric"] for row in result["evidence"]]

    def cross(self, result, fact):
        for row in result["facts_crosscheck"]:
            if row["fact"] == fact:
                return row
        raise AssertionError(f"{fact} is absent from the crosscheck of {result['verdict']}")

    def breaches(self, result):
        """Every limit row over its own threshold; mask areas are floors, not limits."""
        return sorted((row["metric"], row["frame"]) for row in result["evidence"]
                      if row["value"] > row["threshold"]
                      and not row["metric"].endswith("_mask_px"))

    def segments(self, result):
        return [(int(frame), metric, float(value))
                for frame, metric, value in SEGMENT.findall(result["reason"])]

    def assert_reopens(self, result, raster=EXTENT):
        """Every row reopens: contract keys, in-raster box, finite value and error."""
        self.assertEqual(sorted(result), sorted(geometry.RESULT_KEYS))
        self.assertIn(result["verdict"], ("pass", "fail", "unknown"))
        self.assertTrue(result["reason"])
        self.assertTrue(0.0 <= result["confidence"] <= 1.0)
        for row in result["evidence"]:
            self.assertEqual(tuple(row), EVIDENCE_KEYS)
            x0, y0, x1, y1 = row["bbox"]
            self.assertTrue(0 <= x0 <= x1 <= raster[0], row)
            self.assertTrue(0 <= y0 <= y1 <= raster[1], row)
            self.assertTrue(math.isfinite(row["value"]) and math.isfinite(row["threshold"]))
            self.assertEqual(row["image"], "")
        for row in result["facts_crosscheck"]:
            self.assertEqual(tuple(row), CROSSCHECK_KEYS)
            self.assertEqual(len(row["projected_px"]), 2)
            self.assertEqual(len(row["observed_px"]), 2)
            error = math.hypot(row["projected_px"][0] - row["observed_px"][0],
                               row["projected_px"][1] - row["observed_px"][1])
            self.assertAlmostEqual(error, row["error_px"], places=5)


class Contract(Base):
    def test_result_keys_are_the_review_contract_shape(self):
        scenes = (Scene(),)
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, scenes)
            self.assertEqual(result["verdict"], "pass")
            self.assertEqual(tuple(result), geometry.RESULT_KEYS)

    def test_live_path_is_refused_by_literal_before_any_read(self):
        selectors = ("origin", "media", "capture", "device", "live", "url", "stream", "session")
        for selector in selectors:
            for module in (face_centred, eye_symmetry):
                with self.subTest(evaluator=module.KIND, selector=selector):
                    request = {"id": module.KIND, "origin": "fixture"}
                    request[selector] = "capture" if selector == "origin" else None
                    with self.assertRaises(geometry.Refused) as caught:
                        module.evaluate(Boom(), Boom(), Boom(), request)
                    self.assertEqual(str(caught.exception), "LIVE_EXECUTION_PARKED")

    def test_caller_limits_are_echoed_and_used(self):
        scene = Scene(visor_rotate_deg=12.0)
        refused = self.evaluate(face_centred, (scene,))
        self.assertEqual(refused["verdict"], "fail")
        self.assertIn(("visor_forward_deg", 7), self.breaches(refused))
        allowed = self.evaluate(face_centred, (scene,), forward_deg=40.0)
        self.assertEqual(allowed["verdict"], "pass")
        self.assertEqual(self.metric(allowed, "visor_forward_deg", 7)["threshold"], 40.0)

    def test_malformed_frames_are_not_a_verdict(self):
        scene = Scene()
        facts = Facts((scene,))
        request = {"id": face_centred.KIND, "origin": "fixture"}
        for frames in ([(7, rgb().astype(float))], [(0, rgb())], [(7, rgb()), (7, rgb())],
                       [(7, rgb()[:, :, :2])], ["nope"]):
            with self.assertRaises(ValueError):
                face_centred.evaluate(frames, facts, view_of(scene), request)

    def test_empty_frame_selection_is_unknown(self):
        for module in (face_centred, eye_symmetry):
            result = module.evaluate([], Facts(()), view_of(), {"id": module.KIND})
            self.assert_reopens(result)
            self.assertEqual(result["verdict"], "unknown")
            self.assertIn("no frame was supplied", result["reason"])

    def test_params_require_an_id_and_positive_limits(self):
        scene = Scene()
        with self.assertRaises(ValueError):
            face_centred.evaluate([(7, rgb())], Facts((scene,)), view_of(scene), {})
        with self.assertRaises(ValueError):
            face_centred.evaluate([(7, rgb())], Facts((scene,)), view_of(scene),
                                  {"id": "face_centred", "sagittal_mm": 0.0})


class Refusals(Base):
    """B1: a typed `InputRefused` is never weathered into ordinary absence.

    Each site carries the code and reason the adapter itself raises there, and
    both must reach the caller: the literal is what makes the review exit
    `refused` instead of reporting a missing fact, a missing calibration or a
    missing mask.
    """

    #: `(code, reason)` per read site, quoted from `review/inputs/adapter.py`.
    SITES = {"facts": ("frame_mismatch", "facts/0089.json declares frame 88, not 89"),
             "rest": ("rest_invalid", "rest-frame.json is not a JSON object"),
             "view": ("camera_mismatch",
                      "frame 89 facts carry no camera block, so the recorded pose cannot be "
                      "bound to them"),
             "mask": ("mask_unbound",
                      ".runtime/mattes/visor-0089.png is not declared by "
                      ".runtime/delivery/0089.json"),
             "projection": ("projection_invalid",
                            "the serialized gate maps this point to a non-finite pixel")}

    def refusal(self, site="facts"):
        return adapter.InputRefused(*self.SITES[site])

    def refused(self, module, facts, view, site="facts"):
        code, reason = self.SITES[site]
        with self.assertRaises(adapter.InputRefused) as caught:
            module.evaluate([(89, rgb())], facts, view, {"id": module.KIND})
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(str(caught.exception), f"{code}: {reason}")

    def test_a_refused_facts_read_escapes_both_evaluators(self):
        for module in (face_centred, eye_symmetry):
            self.refused(module, Refusing(error=self.refusal("facts"), at=("facts",)),
                         view_of())

    def test_a_refused_rest_read_escapes_both_evaluators(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            self.refused(module, Refusing(record=scene.facts(), rest=scene.rest,
                                          error=self.refusal("rest"), at=("rest",)),
                         any_shot, "rest")

    def test_a_refused_view_is_not_reported_as_absent_calibration(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            self.refused(module, Refusing(record=scene.facts(), rest=scene.rest),
                         refusing_view(self.refusal("view")), "view")

    def test_a_refused_mask_read_escapes_both_evaluators(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            self.refused(module, Refusing(record=scene.facts(), rest=scene.rest,
                                          error=self.refusal("mask"), at=("mask",)),
                         any_shot, "mask")

    def test_a_refused_projection_escapes_both_evaluators(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            self.refused(module,
                         Refusing(record=scene.facts(), rest=scene.rest,
                                  masks=scene.masks()),
                         lambda number, role: RefusingShot(self.refusal("projection"))
                         if role == "shot" else None, "projection")

    def test_genuine_absence_stays_unknown_in_both_evaluators(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            absent = module.evaluate([(89, rgb())], Refusing(), view_of(),
                                     {"id": module.KIND})
            self.assertEqual(absent["verdict"], "unknown")
            self.assertEqual(self.metric(absent, "facts_record")["frame"], 89)
            untyped = module.evaluate([(89, rgb())], Broken(), view_of(),
                                      {"id": module.KIND})
            self.assertEqual(untyped["verdict"], "unknown")
            self.assertEqual(self.metric(untyped, "facts_record")["frame"], 89)
            unpassed = module.evaluate([(7, rgb())],
                                       Refusing(record=scene.facts(), rest=scene.rest),
                                       view_of(scene), {"id": module.KIND})
            self.assertEqual(unpassed["verdict"], "unknown")
            self.assertIn("_mask", " ".join(self.metrics(unpassed)))
            self.assertNotIn("calibrated_view", self.metrics(unpassed))

    def test_the_adapter_itself_raises_the_refusal_the_evaluator_carries_out(self):
        with tempfile.TemporaryDirectory() as root:
            facts_root = os.path.join(root, "facts")
            os.makedirs(facts_root)
            with open(os.path.join(facts_root, "0089.json"), "w", encoding="utf-8") as handle:
                json.dump({"schema": "rp4.sn-view-u1b.frame/v1", "frame": 88}, handle)
            facts = adapter.Facts(root, facts_root, {}, None)
            for module in (face_centred, eye_symmetry):
                with self.assertRaises(adapter.InputRefused) as caught:
                    module.evaluate([(89, rgb())], facts, view_of(), {"id": module.KIND})
                self.assertEqual(caught.exception.code, "frame_mismatch")
                self.assertIn("declares frame 88, not 89", caught.exception.reason)


class RecordedAffine(Base):
    """B1, B4 and B5: the shipped record, pinned verbatim, and the admission rule."""

    def recorded(self, record=None, right=None, left=None):
        document = {"schema": "rp4.sn-view-u1b.frame/v1", "frame": 89,
                    "seconds": (89 - 1) / 24.0,
                    "face_axis": {"visor_landmark_m": list(RECORDED_VISOR),
                                  "head_forward_world": list(RECORDED_HEAD_FORWARD)},
                    "eyes": {"Right": {"lens_landmark_m": list(RECORDED_LENS_RIGHT)},
                             "Left": {"lens_landmark_m": list(RECORDED_LENS_LEFT)}},
                    "world_from_bone": {"VIEW | Right ocular": list(right or RECORDED_RIGHT),
                                        "VIEW | Left ocular": list(left or RECORDED_LEFT)}}
        if record:
            document.update(record)
        return document

    def recorded_rest(self):
        return {"center_m": list(RECORDED_CENTER_M),
                "forward_world": list(RECORDED_FORWARD),
                "up_world": list(RECORDED_UP),
                "sagittal_normal_world": list(RECORDED_SAGITTAL),
                "eye_front_center_m": {"Right": list(RECORDED_EYE_RIGHT),
                                       "Left": list(RECORDED_EYE_LEFT)}}

    def test_scaled_ocular_affines_yield_a_posed_plane(self):
        settings = geometry.limits({}, face_centred.DEFAULT_PARAMS)
        frame, defect = geometry.head_frame(self.recorded(), self.recorded_rest(), {}, settings)
        self.assertIsNone(defect, defect)
        self.assertAlmostEqual(frame["separation_mm"], RECORDED_SEPARATION_MM, places=5)
        self.assertAlmostEqual(frame["separation_mm"], 191.359984, places=5)
        self.assertAlmostEqual(frame["lateral"][0], -0.14746, places=4)
        self.assertAlmostEqual(frame["lateral"][1], 0.98908, places=4)
        self.assertAlmostEqual(geometry.angle_deg(frame["forward"], RECORDED_HEAD_FORWARD),
                               0.0, places=4)
        self.assertAlmostEqual(frame["point"][0], -0.802346, places=5)
        self.assertAlmostEqual(frame["point"][2], 1.193974, places=5)
        carried = geometry.dot(geometry.subtract(frame["centre"], frame["point"]),
                               frame["forward"])
        self.assertAlmostEqual(carried, -0.41636, places=3)

    @unittest.skipUnless(os.path.isfile(LANE_FACTS), f"the lane record {LANE_FACTS} is AUSENTE")
    def test_the_pinned_record_is_the_lane_file(self):
        """B5: the constants above are the file's own numbers, not an adaptation."""
        with open(LANE_FACTS, "rb") as handle:
            document = json.loads(handle.read().decode("utf-8"))
        bones = document["world_from_bone"]
        pinned = {"VIEW | Right ocular": RECORDED_RIGHT, "VIEW | Left ocular": RECORDED_LEFT}
        for name, transform in pinned.items():
            with self.subTest(bone=name):
                self.assertEqual(len(bones[name]), 4 * 4)
                self.assertEqual(bones[name], list(transform))
        self.assertEqual(document["face_axis"]["head_forward_world"],
                         list(RECORDED_HEAD_FORWARD))
        self.assertEqual(document["face_axis"]["visor_landmark_m"], list(RECORDED_VISOR))
        self.assertEqual(document["eyes"]["Right"]["lens_landmark_m"],
                         list(RECORDED_LENS_RIGHT))
        self.assertEqual(document["eyes"]["Left"]["lens_landmark_m"],
                         list(RECORDED_LENS_LEFT))
        self.assertNotIn("visor_forward_world", json.dumps(document))
        right = (RECORDED_RIGHT[3], RECORDED_RIGHT[7], RECORDED_RIGHT[11])
        left = (RECORDED_LEFT[3], RECORDED_LEFT[7], RECORDED_LEFT[11])
        self.assertAlmostEqual(math.dist(right, left) * 1000.0, RECORDED_SEPARATION_MM,
                               places=9)
        self.assertAlmostEqual(math.dist(right, left) * 1000.0, 191.359984, places=6)

    def test_the_record_is_scaled_so_a_rigid_only_test_rejects_it(self):
        matrix = geometry.affine(RECORDED_RIGHT)
        self.assertIsNotNone(matrix)
        norms = [math.sqrt(sum(matrix[row][column] ** 2 for row in range(3)))
                 for column in range(3)]
        for norm in norms:
            self.assertAlmostEqual(norm, 0.92000037, places=6)
        self.assertAlmostEqual(geometry.similarity([[matrix[row][column]
                                                     for column in range(3)]
                                                    for row in range(3)]),
                               0.9200003, places=6)
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(norms[0], 1.0, places=6)

    def test_scaled_record_reaches_the_pixel_step_and_not_the_pose_step(self):
        facts = Facts((), rest=self.recorded_rest(), masks={89: {}})
        facts._records[89] = self.recorded()
        for module in (face_centred, eye_symmetry):
            result = module.evaluate([(89, rgb())], facts, view_of(), {"id": module.KIND})
            self.assert_reopens(result)
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "calibrated_view")["frame"], 89)
            self.assertNotIn("posed_bones", self.metrics(result))
            self.assertNotIn("rest_frame", self.metrics(result))

    def test_mirrored_collapsed_and_malformed_homogeneous_rows_are_refused(self):
        """The three shapes that are not a pose at all, kept apart from shear."""
        reflected = list(RECORDED_RIGHT)
        reflected[10] = -reflected[10]
        collapsed = [0.0] * 16
        collapsed[15] = 1.0
        skewed_row = list(RECORDED_RIGHT)
        skewed_row[12] = 0.25
        for matrix in (reflected, collapsed, skewed_row, tuple(RECORDED_RIGHT[:12]),
                       "nonsense"):
            self.assertIsNone(geometry.affine(matrix), matrix)

    def test_a_genuinely_sheared_linear_block_is_refused_with_its_positive_determinant(self):
        """B4: shear inside the linear block, origins untouched, determinant still > 0."""
        sheared = list(RECORDED_RIGHT)
        sheared[1] += 0.25
        self.assertEqual((sheared[3], sheared[7], sheared[11]),
                         (RECORDED_RIGHT[3], RECORDED_RIGHT[7], RECORDED_RIGHT[11]))
        self.assertGreater(geometry._determinant([[sheared[row * 4 + column]
                                                   for column in range(3)]
                                                  for row in range(3)]), 0.9)
        self.assertIsNone(geometry.affine(sheared))
        self.assertIsNotNone(geometry.affine(list(RECORDED_RIGHT)))
        facts = Facts((), rest=self.recorded_rest(), masks={89: {}})
        facts._records[89] = self.recorded(right=sheared)
        for module in (face_centred, eye_symmetry):
            result = module.evaluate([(89, rgb())], facts, view_of(), {"id": module.KIND})
            self.assert_reopens(result)
            self.assertEqual(result["verdict"], "unknown", module.KIND)
            self.assertEqual(self.metric(result, "posed_bones")["frame"], 89)
            self.assertNotIn("visor_reprojection_px", self.metrics(result))


class FacePositive(Base):
    def test_rolled_symmetric_fixture_passes_with_mask_evidence(self):
        scene = Scene()
        result = self.evaluate(face_centred, (scene,))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "eye_midpoint_sagittal_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_forward_deg")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["threshold"], 5.0)
        self.assertLessEqual(self.metric(result, "visor_forward_deg")["threshold"], 3.0)
        for role in ("visor", "eye_right", "eye_left"):
            self.assertGreaterEqual(self.metric(result, role + "_mask_px")["value"], 100.0)
            self.assertLessEqual(self.metric(result, role + "_reprojection_px")["value"], 0.1)
        self.assertGreaterEqual(self.metric(result, "visor_mask_px")["value"], 440)
        self.assertEqual(len(result["facts_crosscheck"]), 3)
        for row in result["facts_crosscheck"]:
            self.assertLessEqual(row["error_px"], 0.1)
        worst = max(result["facts_crosscheck"], key=lambda row: row["error_px"])
        self.assertEqual(worst["fact"], "eye_right_lens_landmark_m")
        self.assertEqual(worst["error_px"], self.metric(result, "eye_right_reprojection_px")["value"])
        self.assertIn("visor 0.000 mm", result["reason"])
        self.assertIn("mask areas", result["reason"])
        self.assertEqual(self.breaches(result), [])

    def test_pass_reason_uses_worst_residual_frame(self):
        scenes = (Scene(number=7), Scene(number=8, visor_rotate_deg=2.9))
        result = self.evaluate(face_centred, scenes)
        self.assertEqual(result["verdict"], "pass")
        row = self.metric(result, "visor_forward_deg", frame=8)
        self.assertAlmostEqual(row["value"], 2.9, places=6)
        self.assertIn("(worst frame 8)", result["reason"])
        self.assertIn("visor forward 2.900 deg within 3.000 deg", result["reason"])
        self.assertAlmostEqual(result["confidence"], 1 - row["value"] / row["threshold"],
                               places=6)

    def test_rest_normal_reader_would_report_177_mm(self):
        scene = Scene()
        offset = tuple(scene.visor[index] - scene.head[index] for index in range(3))
        naive = abs(dot(offset, (1.0, 0.0, 0.0))) * 1000.0
        self.assertAlmostEqual(naive, 177.18, places=2)
        self.assertAlmostEqual(dot(offset, scene.lateral) * 1000.0, 0.0, places=6)
        result = self.evaluate(face_centred, (scene,))
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)

    def test_projection_is_the_adapters_crop_local_tuple(self):
        scene = Scene()
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,)),
                               view=view_of(scene, shot=adapter_view()))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        rows = (("visor_landmark_m", scene.visor, "visor"),
                ("eye_right_lens_landmark_m", scene.right_lens, "eye-right"),
                ("eye_left_lens_landmark_m", scene.left_lens, "eye-left"))
        for fact, point, role in rows:
            row = self.cross(result, fact)
            nominal = crop_pixel(point)
            self.assertAlmostEqual(row["projected_px"][0], nominal[0], places=4)
            self.assertAlmostEqual(row["projected_px"][1], nominal[1], places=4)
            observed, area = centroid(scene.masks()[role])
            self.assertAlmostEqual(row["observed_px"][0], observed[0], places=4)
            self.assertAlmostEqual(row["observed_px"][1], observed[1], places=4)
            self.assertGreaterEqual(area, 100)

    def test_rest_centre_transport_is_load_bearing(self):
        result = self.evaluate(face_centred,
                               (Scene(rest=rest_frame(center_m=[0.0, 0.0, 0.050])),))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_forward_deg")["value"],
                               math.degrees(math.atan(0.050 / 0.75)), places=3)
        self.assertIn(("visor_forward_deg", 7), self.breaches(result))
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)


class FaceNegative(Base):
    def test_visor_rotated_alone_fails_forward_with_quiet_pixels(self):
        """The brief's negative: rotate only the visor, leave every pixel honest."""
        result = self.evaluate(face_centred, (Scene(visor_rotate_deg=12.0),))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_forward_deg")["value"], 12.0,
                               places=4)
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_reprojection_px")["value"], 0.1)
        self.assertEqual(self.breaches(result), [("visor_forward_deg", 7)])
        self.assertEqual(self.segments(result), [(7, "visor_forward_deg", 12.0)])
        self.assertIn("still match their observed centroids", result["reason"])

    def test_visor_shifted_100_mm_fails_sagittal_with_honest_facts(self):
        result = self.evaluate(face_centred, (Scene(visor_lateral_m=0.100),))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_sagittal_mm")["value"], 100.0,
                               places=4)
        self.assertAlmostEqual(self.metric(result, "visor_forward_deg")["value"],
                               math.degrees(math.atan(0.100 / 0.75)), places=4)
        self.assertLessEqual(self.metric(result, "visor_reprojection_px")["value"], 0.1)
        self.assertIn(("visor_sagittal_mm", 7), self.breaches(result))

    def test_mask_drawn_off_its_projection_fails_on_pixels_only(self):
        result = self.evaluate(face_centred, (Scene(visor_mask_shift_px=(10.0, 0.0)),))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_reprojection_px")["value"], 10.0,
                               delta=0.05)
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_forward_deg")["value"], 1e-6)
        self.assertEqual(self.breaches(result), [("visor_reprojection_px", 7)])

    def test_geometry_breach_survives_a_missing_calibration(self):
        result = self.evaluate(face_centred, (Scene(visor_lateral_m=0.100),),
                               view=lambda number, role: None)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_sagittal_mm")["value"], 100.0,
                               places=4)
        metrics = self.metrics(result)
        self.assertNotIn("visor_reprojection_px", metrics)
        self.assertNotIn("visor_mask_px", metrics)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("calibration AUSENTE", result["reason"])
        self.assertIn("no reprojection error and no mask area are reported", result["reason"])
        self.assertNotIn("match their observed centroids", result["reason"])

    def test_geometry_breach_survives_a_missing_mask(self):
        scene = Scene(visor_lateral_m=0.100)
        masks = {7: {"eye-right": scene.masks()["eye-right"],
                     "eye-left": scene.masks()["eye-left"]}}
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,), masks=masks))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "visor_sagittal_mm")["value"], 100.0,
                               places=4)
        metrics = self.metrics(result)
        self.assertNotIn("visor_mask_px", metrics)
        self.assertNotIn("visor_reprojection_px", metrics)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("the visor mask is absent", result["reason"])
        self.assertIn("no reprojection error and no mask area are reported", result["reason"])

    def test_geometry_breach_reports_a_subfloor_visor_mask(self):
        scene = Scene(visor_rotate_deg=12.0)
        visor_mask = disc(3, crop_pixel(scene.visor))
        _centre, area = centroid(visor_mask)
        masks = {7: {**scene.masks(), "visor": visor_mask}}
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,), masks=masks))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.breaches(result), [("visor_forward_deg", 7)])
        row = self.metric(result, "visor_mask_px", frame=7)
        self.assertEqual(row["value"], area)
        self.assertTrue(0 < area < row["threshold"])
        self.assertNotIn("visor_reprojection_px", self.metrics(result))
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn(f"visor_mask_px {area} px below its {row['threshold']:g} px floor",
                      result["reason"])
        self.assertIn("centroid and reprojection are unavailable", result["reason"])

    def test_the_right_eye_displaced_12_mm_breaches_the_midpoint_alone(self):
        """B3: the `asymmetric_eye_centres` mutant, with honest facts and masks.

        `FACE | Right eye` moves +12 mm along the lateral axis, so the eye
        midpoint moves 6 mm: half the displacement, over the 5 mm limit.  A
        midpoint computed as a constant zero reports 0.000 mm against these same
        masks and passes, so this row is the only thing standing between that
        branch and a vacuous oracle.
        """
        result = self.evaluate(face_centred, (Scene(right_lens_lateral_m=0.012),))
        self.assertEqual(result["verdict"], "fail")
        row = self.metric(result, "eye_midpoint_sagittal_mm")
        self.assertEqual(row["frame"], 7)
        self.assertAlmostEqual(row["value"], 6.0, places=4)
        self.assertAlmostEqual(row["threshold"], 5.0, places=6)
        self.assertGreater(row["value"], row["threshold"])
        self.assertEqual(self.breaches(result), [("eye_midpoint_sagittal_mm", 7)])
        self.assertEqual(self.segments(result), [(7, "eye_midpoint_sagittal_mm", 6.0)])
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_forward_deg")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "visor_reprojection_px")["value"], 0.1)
        self.assertLessEqual(self.metric(result, "eye_right_reprojection_px")["value"], 0.1)
        self.assertLessEqual(self.metric(result, "eye_left_reprojection_px")["value"], 0.1)
        self.assertEqual(len(result["facts_crosscheck"]), 3)

    def test_distinct_failures_on_distinct_frames_reopen_at_their_own_coordinates(self):
        scenes = (Scene(number=7, visor_rotate_deg=12.0),
                  Scene(number=8, visor_lateral_m=0.010),
                  Scene(number=9, visor_mask_shift_px=(10.0, 0.0)))
        result = self.evaluate(face_centred, scenes)
        self.assertEqual(result["verdict"], "fail")
        found = self.segments(result)
        self.assertEqual([item[:2] for item in found],
                         [(7, "visor_forward_deg"), (8, "visor_sagittal_mm"),
                          (9, "visor_reprojection_px")])
        for frame, metric, value in found:
            self.assertAlmostEqual(self.metric(result, metric, frame)["value"], value,
                                   places=3)
        self.assertAlmostEqual(self.metric(result, "visor_forward_deg", 7)["value"], 12.0,
                               places=4)
        self.assertAlmostEqual(self.metric(result, "visor_sagittal_mm", 8)["value"], 10.0,
                               places=4)
        self.assertAlmostEqual(self.metric(result, "visor_reprojection_px", 9)["value"], 10.0,
                               delta=0.05)
        self.assertLess(self.metric(result, "visor_forward_deg", 8)["value"], 3.0)
        self.assertNotIn(("visor_forward_deg", 8), self.breaches(result))
        self.assertLessEqual(self.metric(result, "visor_sagittal_mm", 7)["value"], 1e-6)

    def test_an_unknown_frame_does_not_hide_a_breach_on_another(self):
        scenes = (Scene(number=7, visor_rotate_deg=12.0), Scene(number=8))
        facts = Facts(scenes)
        del facts._records[8]
        result = self.evaluate(face_centred, scenes, facts=facts)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.metric(result, "facts_record", 8)["frame"], 8)
        self.assertIn(("visor_forward_deg", 7), self.breaches(result))

    def test_split_small_or_foreign_mask_yields_unknown(self):
        scene = Scene()
        picture = scene.masks()
        picture["visor"] = (picture["visor"] | np.roll(picture["visor"], 40, axis=1)
                            | np.roll(picture["visor"], 40, axis=0))
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,), masks={7: picture}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(self.metric(result, "visor_blobs")["frame"], 7)
        small = dict(scene.masks(), visor=disc(2.0, crop_pixel(scene.visor)))
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,), masks={7: small}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertLess(self.metric(result, "visor_mask_px")["value"], 100.0)
        foreign = dict(scene.masks(), visor=np.ones((100, 100), bool))
        result = self.evaluate(face_centred, (scene,), facts=Facts((scene,), masks={7: foreign}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(self.metric(result, "visor_mask_extent")["frame"], 7)

    def test_media_and_pose_must_be_one_crop(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            with self.assertRaises(ValueError):
                self.evaluate(module, (scene,), view=view_of(scene, shot=Shot((0, 0, 640, 360))))


class RestAndPose(Base):
    """B3: a rest binding that cannot be established is `unknown`, never skipped."""

    def test_legacy_rest_basis_limit_bounds_skew(self):
        settings = {"rest_basis_deg": 1.0, "rest_binding_mm": 1.0}
        basis, defect = geometry.rest_basis(rest_frame(), settings)
        self.assertIsNotNone(basis)
        self.assertIsNone(defect)

        tilt = math.radians(2.0)
        skewed = rest_frame(forward_world=[math.sin(tilt), -math.cos(tilt), 0.0])
        basis, defect = geometry.rest_basis(skewed, settings)
        self.assertIsNone(basis)
        self.assertEqual(defect[:3], ("rest_skew_deg", 2.0, 1.0))

        basis, defect = geometry.rest_basis(skewed, {**settings, "rest_skew_deg": 3.0})
        self.assertIsNotNone(basis)
        self.assertIsNone(defect)

    def test_missing_rest_yields_unknown_in_both_evaluators(self):
        scene = Scene(rest=None)
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,), facts=Facts((scene,), rest=None))
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "rest_frame")["frame"], 7)

    def test_each_missing_rest_landmark_names_its_own_defect(self):
        full = rest_frame()
        cases = {"rest_eye_landmarks": without(full, "eye_front_center_m"),
                 "rest_forward": without(full, "forward_world"),
                 "rest_up": without(full, "up_world"),
                 "rest_sagittal_normal": without(full, "sagittal_normal_world"),
                 "rest_centre": without(full, "center_m")}
        for metric, rest in cases.items():
            for module in (face_centred, eye_symmetry):
                result = self.evaluate(module, (Scene(),), facts=Facts((Scene(),), rest=rest))
                self.assertEqual(result["verdict"], "unknown", (metric, module.KIND))
                self.assertEqual(self.metric(result, metric)["frame"], 7, (metric, module.KIND))

    def test_contradictory_or_degenerate_rest_yields_unknown(self):
        cases = {"rest_basis_deg": rest_frame(sagittal_normal_world=[0.0, 1.0, 0.0]),
                 "rest_orthogonality": rest_frame(up_world=[0.0, -1.0, 0.0]),
                 "rest_binding_mm": rest_frame(center_m=[0.010, 0.0, 0.0]),
                 "rest_eye_landmarks": rest_frame(eye_front_center_m={
                     "Right": [0.0, -0.4, 0.0], "Left": [0.0, -0.4, 0.0]})}
        for metric, rest in cases.items():
            for module in (face_centred, eye_symmetry):
                result = self.evaluate(module, (Scene(),), facts=Facts((Scene(),), rest=rest))
                self.assertEqual(result["verdict"], "unknown", (metric, module.KIND))
                self.assertEqual(self.metric(result, metric)["frame"], 7, (metric, module.KIND))
        mirrored = rest_frame(up_world=[0.0, 0.0, -1.0])
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (Scene(),), facts=Facts((Scene(),), rest=mirrored))
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "rest_basis_deg")["frame"], 7)

    def test_rest_forward_and_lateral_must_be_perpendicular(self):
        scene = Scene()
        tilt = math.radians(30)
        cases = (([math.sin(tilt), -math.cos(tilt), 0.0], 30.0),
                 ([1.0, 0.0, 0.0], 90.0))
        for module in (face_centred, eye_symmetry):
            for forward, departure in cases:
                with self.subTest(evaluator=module.KIND, departure=departure):
                    facts = Facts((scene,), rest=rest_frame(forward_world=forward))
                    result = self.evaluate(module, (scene,), facts=facts)
                    self.assertEqual(result["verdict"], "unknown")
                    row = self.metric(result, "rest_skew_deg", frame=7)
                    self.assertEqual(row["value"], departure)
                    self.assertEqual(row["threshold"], 1.0)
                    self.assertIn(f"rest_skew_deg {departure:.3f} deg against 1.000 deg",
                                  result["reason"])
                    self.assertEqual(result["facts_crosscheck"], [])

    def test_absent_or_degenerate_pose_yields_unknown(self):
        collapsed = Scene()
        collapsed.left_bone_matrix = list(collapsed.right_bone_matrix)
        cases = {"posed_bones": Scene(bones=False),
                 "posed_eye_separation_mm": collapsed}
        for metric, scene in cases.items():
            for module in (face_centred, eye_symmetry):
                result = self.evaluate(module, (scene,))
                self.assertEqual(result["verdict"], "unknown", (metric, module.KIND))
                self.assertEqual(self.metric(result, metric)["frame"], 7)

    def test_absent_head_forward_is_unknown(self):
        scene = Scene()
        facts = Facts((scene,))
        del facts._records[7]["face_axis"]["head_forward_world"]
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,), facts=facts)
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "head_forward")["frame"], 7)

    def test_contradicted_head_forward_is_unknown(self):
        scene = Scene()
        facts = Facts((scene,))
        facts._records[7]["face_axis"]["head_forward_world"] = list(scene.lateral)
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,), facts=facts)
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "pose_basis_deg")["frame"], 7)

    def test_the_fixture_carries_no_visor_forward_world_and_none_is_read(self):
        scene = Scene()
        document = scene.facts()
        self.assertNotIn("visor_forward_world", json.dumps(document))
        result = self.evaluate(face_centred, (scene,))
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.metric(result, "visor_forward_deg")["frame"], 7)


class EyePositive(Base):
    def test_rolled_symmetric_fixture_passes_with_mask_evidence(self):
        scene = Scene()
        result = self.evaluate(eye_symmetry, (scene,))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertLessEqual(self.metric(result, "eye_mirror_mm")["value"], 1e-6)
        self.assertLessEqual(self.metric(result, "eye_mirror_px")["value"], 0.1)
        self.assertLessEqual(self.metric(result, "eye_mirror_mm")["threshold"], 1.0)
        self.assertLessEqual(self.metric(result, "eye_mirror_px")["threshold"], 1.0)
        for role in ("eye_left", "eye_right"):
            self.assertGreaterEqual(self.metric(result, role + "_mask_px")["value"], 100.0)
            self.assertLessEqual(self.metric(result, role + "_reprojection_px")["value"], 0.1)
        self.assertEqual(len(result["facts_crosscheck"]), 3)
        self.assertIn("mirrored across the posed sagittal plane lands 0.000 mm", result["reason"])
        self.assertEqual(self.breaches(result), [])

    def test_pass_reason_uses_worst_residual_frame(self):
        scenes = (Scene(number=7), Scene(number=8, left_lens_lateral_m=0.0009))
        result = self.evaluate(eye_symmetry, scenes)
        self.assertEqual(result["verdict"], "pass")
        row = self.metric(result, "eye_mirror_mm", frame=8)
        mirror_px = self.metric(result, "eye_mirror_px", frame=8)["value"]
        self.assertAlmostEqual(row["value"], 0.9, places=6)
        self.assertIn("(worst frame 8)", result["reason"])
        self.assertIn(f"lands 0.900 mm and {mirror_px:.3f} px", result["reason"])
        self.assertAlmostEqual(result["confidence"], 1 - row["value"] / row["threshold"],
                               places=6)

    def test_rest_normal_reader_would_report_82_mm(self):
        scene = Scene()
        reflected = tuple(scene.left_lens[index]
                          - 2.0 * (scene.left_lens[0] - scene.head[0]) * (1.0 if index == 0
                                                                         else 0.0)
                          for index in range(3))
        naive = math.dist(reflected, scene.right_lens) * 1000.0
        self.assertGreater(naive, 70.0)
        result = self.evaluate(eye_symmetry, (scene,))
        self.assertLessEqual(self.metric(result, "eye_mirror_mm")["value"], 1e-6)

    def test_each_lens_is_checked_against_its_own_mask(self):
        result = self.evaluate(eye_symmetry, (Scene(left_mask_from_right=True),))
        self.assertEqual(result["verdict"], "fail")
        self.assertIn(("eye_left_reprojection_px", 7), self.breaches(result))
        self.assertGreater(self.metric(result, "eye_left_reprojection_px")["value"], 15.0)
        self.assertLessEqual(self.metric(result, "eye_right_reprojection_px")["value"], 0.1)
        self.assertEqual(self.breaches(result), [("eye_left_reprojection_px", 7)])


class EyeMaskEvidence(Base):
    def test_close_projections_require_two_distinct_eye_masks(self):
        scene = Scene(yaw_deg=88.0, roll_deg=0.0)
        genuine = scene.masks()
        right = genuine["eye-right"]
        self.assertFalse(np.array_equal(genuine["eye-left"], right))
        for module in (face_centred, eye_symmetry):
            with self.subTest(evaluator=module.KIND, masks="genuine"):
                result = self.evaluate(module, (scene,), reprojection_px=1.0)
                self.assertEqual(result["verdict"], "pass", result["reason"])
                self.assertNotIn("distinct_eye_masks", self.metrics(result))
            for label, substitute in (("aliased", right), ("copied", right.copy())):
                with self.subTest(evaluator=module.KIND, masks=label):
                    masks = {scene.number: {**genuine, "eye-left": substitute}}
                    result = self.evaluate(module, (scene,), facts=Facts((scene,), masks=masks),
                                           reprojection_px=1.0)
                    self.assertEqual(result["verdict"], "unknown", result["reason"])
                    row = self.metric(result, "distinct_eye_masks", frame=scene.number)
                    self.assertEqual((row["value"], row["threshold"]), (1.0, 2.0))
                    self.assertEqual(tuple(row["bbox"]), geometry.mask_box(right))
                    for side in ("left", "right"):
                        row = self.metric(result, f"eye_{side}_reprojection_px")
                        self.assertLessEqual(row["value"], row["threshold"])
                    self.assertNotIn("eye_mirror_px", self.metrics(result))

    def test_duplicate_eye_masks_preserve_geometric_breaches(self):
        pose = {"yaw_deg": 88.0, "roll_deg": 0.0}
        cases = ((face_centred, Scene(**pose, visor_rotate_deg=12.0), "visor_forward_deg"),
                 (eye_symmetry, Scene(**pose, left_lens_lateral_m=-0.012), "eye_mirror_mm"))
        for module, scene, breach in cases:
            with self.subTest(evaluator=module.KIND):
                masks = scene.masks()
                masks["eye-left"] = masks["eye-right"].copy()
                facts = Facts((scene,), masks={scene.number: masks})
                result = self.evaluate(module, (scene,), facts=facts, reprojection_px=1.1)
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertEqual(self.breaches(result), [(breach, scene.number)])
                self.metric(result, "distinct_eye_masks", frame=scene.number)
                self.assertNotIn("eye_mirror_px", self.metrics(result))


class EyeNegative(Base):
    def test_an_unprojectable_mirror_reports_its_status_and_no_pixel_mirror(self):
        """B2: the reflected lens leaves the crop while both lenses and masks stay in it.

        The head is unrolled and the delivery crop is 240 px wide, so the left
        lens sits at 135.86 px and the right at 214.0 px inside the frame while
        the reflected left lens lands at 264.2 px, `outside_crop`.  The geometry
        breach is real and retained; the pixel mirror term is not measured, so it
        must not appear as a 0.000 px row that disowns its own reason.
        """
        crop = (120, 64, 360, 244)
        extent = (crop[2] - crop[0], crop[3] - crop[1])
        scene = Scene(yaw_deg=0.0, roll_deg=0.0, left_lens_lateral_m=-0.25)
        result = self.evaluate(eye_symmetry, (scene,), raster=extent,
                               facts=Facts((scene,), masks={7: scene.masks(crop=crop)}),
                               view=view_of(scene, shot=adapter_view(crop)))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"], 250.0, places=4)
        self.assertNotIn("eye_mirror_px", self.metrics(result))
        self.assertEqual(self.metric(result, "eye_mirror_projection")["frame"], 7)
        self.assertIn("outside_crop", result["reason"])
        self.assertIn("eye_mirror_px is absent rather than a value nobody measured",
                      result["reason"])
        self.assertIn("only the pixel rows listed for that frame were measured",
                      result["reason"])
        self.assertLessEqual(self.metric(result, "eye_left_reprojection_px")["value"], 0.1)
        self.assertLessEqual(self.metric(result, "eye_right_reprojection_px")["value"], 0.1)
        self.assertGreaterEqual(self.metric(result, "eye_left_mask_px")["value"], 100.0)
        self.assertGreaterEqual(self.metric(result, "eye_right_mask_px")["value"], 100.0)
        self.assertEqual(self.segments(result), [(7, "eye_mirror_mm", 250.0)])

    def test_shifted_eye_fails_in_mm_and_in_px(self):
        """The brief's negative: shift one eye 12 mm, pixels honest on both sides."""
        result = self.evaluate(eye_symmetry, (Scene(left_lens_lateral_m=-0.012),))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"], 12.0, places=4)
        self.assertGreater(self.metric(result, "eye_mirror_px")["value"], 1.0)
        self.assertLess(self.metric(result, "eye_mirror_px")["value"], 4.0)
        self.assertLessEqual(self.metric(result, "eye_left_reprojection_px")["value"], 0.1)
        self.assertLessEqual(self.metric(result, "eye_right_reprojection_px")["value"], 0.1)
        self.assertEqual(self.breaches(result),
                         [("eye_mirror_mm", 7), ("eye_mirror_px", 7)])

    def test_shifted_eye_survives_a_missing_mask(self):
        scene = Scene(left_lens_lateral_m=-0.012)
        result = self.evaluate(eye_symmetry, (scene,), facts=Facts((scene,), masks={7: {}}))
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"], 12.0, places=4)
        metrics = self.metrics(result)
        self.assertNotIn("eye_mirror_px", metrics)
        self.assertNotIn("eye_left_mask_px", metrics)
        self.assertNotIn("eye_right_mask_px", metrics)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("the eye-left mask is absent", result["reason"])
        self.assertIn("no reprojection error and no mask area are reported", result["reason"])
        self.assertNotIn("match their observed centroids", result["reason"])

    def test_shifted_eye_reports_a_subfloor_eye_mask(self):
        scene = Scene(left_lens_lateral_m=-0.012)
        eye_mask = disc(3, crop_pixel(scene.left_lens))
        _centre, area = centroid(eye_mask)
        masks = {7: {**scene.masks(), "eye-left": eye_mask}}
        result = self.evaluate(eye_symmetry, (scene,), facts=Facts((scene,), masks=masks))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.breaches(result), [("eye_mirror_mm", 7)])
        row = self.metric(result, "eye_left_mask_px", frame=7)
        self.assertEqual(row["value"], area)
        self.assertTrue(0 < area < row["threshold"])
        self.assertNotIn("eye_left_reprojection_px", self.metrics(result))
        self.assertNotIn("eye_mirror_px", self.metrics(result))
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn(f"eye_left_mask_px {area} px below its {row['threshold']:g} px floor",
                      result["reason"])
        self.assertIn("centroid and reprojection are unavailable", result["reason"])

    def test_shifted_eye_survives_a_missing_calibration(self):
        result = self.evaluate(eye_symmetry, (Scene(left_lens_lateral_m=-0.012),),
                               view=lambda number, role: None)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm")["value"], 12.0, places=4)
        self.assertNotIn("eye_mirror_px", self.metrics(result))
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("calibration AUSENTE", result["reason"])

    def test_distinct_failures_on_distinct_frames_reopen_at_their_own_coordinates(self):
        scenes = (Scene(number=7, left_lens_lateral_m=-0.012),
                  Scene(number=8, right_mask_shift_px=(3.0, 0.0)))
        result = self.evaluate(eye_symmetry, scenes)
        self.assertEqual(result["verdict"], "fail")
        found = self.segments(result)
        self.assertEqual([item[:2] for item in found],
                         [(7, "eye_mirror_mm"), (7, "eye_mirror_px"),
                          (8, "eye_mirror_px")])
        for frame, metric, value in found:
            self.assertAlmostEqual(self.metric(result, metric, frame)["value"], value,
                                   places=3)
        self.assertAlmostEqual(self.metric(result, "eye_mirror_mm", 7)["value"], 12.0,
                               places=4)
        self.assertLessEqual(self.metric(result, "eye_mirror_mm", 8)["value"], 1e-6)
        self.assertAlmostEqual(self.metric(result, "eye_right_reprojection_px", 8)["value"],
                               3.0, delta=0.05)
        self.assertNotIn(("eye_mirror_mm", 8), self.breaches(result))
        self.assertNotIn(("eye_left_reprojection_px", 8), self.breaches(result))

    def test_absent_lens_landmark_is_unknown(self):
        scene = Scene()
        facts = Facts((scene,))
        del facts._records[7]["eyes"]["Left"]["lens_landmark_m"]
        result = self.evaluate(eye_symmetry, (scene,), facts=facts)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(self.metric(result, "eye_landmarks")["frame"], 7)



FULL = (0, 0, FILM[0], FILM[1])


class Probe(Base):
    """Adversarial probes: the shapes a caller can really hand over."""

    def test_full_gate_raster_passes_without_a_delivery_crop(self):
        """A film-sized frame is measured in the same code path as the crop."""
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,), raster=(FILM[0], FILM[1]),
                                   facts=Facts((scene,), masks={7: scene.masks(crop=FULL)}),
                                   view=view_of(scene, shot=Shot(FULL)))
            self.assertEqual(result["verdict"], "pass", (module.KIND, result["reason"]))
            self.assertGreaterEqual(self.metric(result, "visor_mask_px"
                                                if module is face_centred
                                                else "eye_left_mask_px")["value"], 100.0)

    def test_a_lateral_bone_override_naming_no_recorded_bone_is_unknown(self):
        scene = Scene()
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,),
                                   lateral_bones=["VIEW | Right ocular", "VIEW | Missing"])
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "posed_bones")["frame"], 7)

    def test_a_foreign_projection_shape_is_refused_not_scored(self):
        class Foreign(Shot):
            def project(self, point):
                pixel = film_pixel(point)
                return (pixel[0] - CROP[0], pixel[1] - CROP[1])

        scene = Scene()
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, (scene,), view=view_of(scene, shot=Foreign()))
            self.assertEqual(result["verdict"], "unknown", module.KIND)
            self.assertIn("_projection", " ".join(self.metrics(result)))
            self.assertEqual(result["facts_crosscheck"], [])

    def test_a_lens_behind_the_camera_keeps_the_asymmetry_and_drops_the_pixels(self):
        scene = Scene()
        facts = Facts((scene,))
        facts._records[7]["eyes"]["Left"]["lens_landmark_m"] = [-0.05347, -4.0, 1.17606]
        result = self.evaluate(eye_symmetry, (scene,), facts=facts,
                               view=view_of(scene, shot=adapter_view()))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.metric(result, "eye_left_projection")["frame"], 7)
        self.assertIn("behind", result["reason"])
        self.assertGreaterEqual(self.metric(result, "eye_left_mask_px")["value"], 100.0)
        self.assertNotIn("eye_left_reprojection_px", self.metrics(result))
        self.assertNotIn("eye_mirror_px", self.metrics(result))
        self.assertIn("only the pixel rows listed for that frame were measured",
                      result["reason"])

    def test_a_pass_and_an_unknown_frame_is_unknown(self):
        scenes = (Scene(number=7), Scene(number=8))
        facts = Facts(scenes)
        del facts._records[8]
        for module in (face_centred, eye_symmetry):
            result = self.evaluate(module, scenes, facts=facts)
            self.assertEqual(result["verdict"], "unknown")
            self.assertEqual(self.metric(result, "facts_record", 8)["frame"], 8)
            self.assertEqual(self.breaches(result), [])


if __name__ == "__main__":
    unittest.main()
