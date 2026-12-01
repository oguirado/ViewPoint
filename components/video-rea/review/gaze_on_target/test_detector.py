# SPDX-License-Identifier: AGPL-3.0-only
"""Public synthetic controls for the `gaze_on_target` review detector.

Every number the detector reports is recomputed here from the scene definition and
never from the detector: the scene is the contract's [TARGET] fixture, an eye at
(0.09, 0.0, 1.2) whose unit axis is (0.0, 0.8, -0.6), a named sphere of 0.02 m
radius centred at (0.09, 0.40, 0.90) and the tolerance pair 2 px / 1 deg.

The shot camera is chosen so the geometry is exact: it sits at (0.09, -3.20, 0.90)
looking along +Y with +Z up, so the sphere centre is on its optical axis at depth
3.6 m and 640 px of focal length give the lane's 177.78 px/m.  The sightline
through the cited 7 mm nodal point therefore passes through the sphere centre, and
both marks project to the principal point (336.0, 233.333333).
"""

from dataclasses import dataclass, replace
import json
from math import acos, cos, degrees, hypot, radians, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from review.gaze_on_target.detector import (
    CROSSCHECK_KEYS,
    EVIDENCE_KEYS,
    LIVE_PARKED,
    MIN_MARK_PX,
    NODAL_OFFSET_M,
    OFFLINE_SEAT,
    RESULT_KEYS,
    _ray_sphere,
    evaluate,
    refuse_live,
)
from review.inputs.adapter import Facts, InputRefused, View
from review.inputs.test_adapter import pose, shot_pose

POSITION = (0.09, 0.0, 1.2)
AXIS = (0.0, 0.8, -0.6)
CAP = (0.09, 0.40, 0.90)
RADIUS = 0.02
SHOT_ORIGIN = (0.09, -3.20, 0.90)
SHOT_RIGHT = (1.0, 0.0, 0.0)
SHOT_UP = (0.0, 0.0, 1.0)
SHOT_FORWARD = (0.0, 1.0, 0.0)
FOCAL_PX = 640.0
PRINCIPAL = (336.0, 700.0 / 3.0)
FILM = (1920, 1080)
BACKGROUND = (12, 12, 12)
TARGET_RGB = (241, 76, 32)
RETICLE_RGB = (32, 200, 216)
TOLERANCE_PX = 2.0
ANGLE_DEG = 1.0


@dataclass(frozen=True)
class Unresolved:
    """The `view-u2` record for a view the calibration could not resolve."""

    reason: str
    status: str = "unresolved"


@dataclass(frozen=True)
class Camera:
    """A pinhole view with the half-open delivery crop `view-u2/view.py` uses."""

    origin: tuple
    right: tuple
    up: tuple
    forward: tuple
    focal_px: float
    principal: tuple
    film: tuple
    crop: tuple | None = None
    near_m: float = 0.008
    far_m: float = 1000.0
    world_from_camera: tuple | None = None

    @property
    def bounds(self):
        return self.crop if self.crop is not None else (0, 0, self.film[0], self.film[1])

    @property
    def size(self):
        x0, y0, x1, y1 = self.bounds
        return (x1 - x0, y1 - y0)

    def project(self, point):
        offset = tuple(point[index] - self.origin[index] for index in range(3))
        across = _dot(offset, self.right)
        up = _dot(offset, self.up)
        depth = _dot(offset, self.forward)
        if depth <= 0:
            return None, depth, "behind"
        if not self.near_m <= depth <= self.far_m:
            return None, depth, "clipped_depth"
        x0, y0, _, _ = self.bounds
        pixel = (self.principal[0] + self.focal_px * across / depth - x0,
                 self.principal[1] - self.focal_px * up / depth - y0)
        width, height = self.size
        if not (0 <= pixel[0] < width and 0 <= pixel[1] < height):
            return None, depth, "outside_crop"
        return pixel, depth, "in_frame"


class World:
    """The `view(n, name)` callable: per-frame calibrated views, and a call log."""

    def __init__(self, shot, eyes):
        self.shot = shot
        self.eyes = eyes
        self.calls = []

    def __call__(self, number, name):
        self.calls.append((number, name))
        if name == "shot":
            return self.shot
        fallback = Unresolved(f"no calibrated {name} at frame {number}")
        return self.eyes.get((number, name), self.eyes.get(name, fallback))


def _dot(left, right):
    return sum(left[index] * right[index] for index in range(3))


def _length(vector):
    return sqrt(_dot(vector, vector))


def _unit(vector):
    length = _length(vector)
    return tuple(item / length for item in vector)


def _cross(left, right):
    return (left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0])


def _rotate_x(vector, angle_deg):
    """Rotate a world vector about world X by `angle_deg`, as the decoy fixture does."""
    angle = radians(angle_deg)
    return (vector[0],
            vector[1] * cos(angle) - vector[2] * sin(angle),
            vector[1] * sin(angle) + vector[2] * cos(angle))


def eye_origin(position=POSITION, axis=AXIS):
    """The cited nodal point: 7 mm along the axis from the bone origin."""
    return tuple(position[index] + NODAL_OFFSET_M * axis[index] for index in range(3))


def eye_camera(axis=AXIS, position=POSITION):
    """The calibrated eye view: its -Z column is the optical axis, its origin the nodal point."""
    forward = _unit(axis)
    origin = eye_origin(position, forward)
    z_axis = tuple(-item for item in forward)
    right = _unit(_cross((0.0, 0.0, 1.0), z_axis))
    up = _cross(z_axis, right)
    pose = tuple((right[row], up[row], z_axis[row], origin[row]) for row in range(3)) + (
        (0.0, 0.0, 0.0, 1.0),)
    return Camera(origin=origin, right=right, up=up, forward=forward, focal_px=FOCAL_PX,
                  principal=PRINCIPAL, film=FILM, world_from_camera=pose)


SHOT = Camera(origin=SHOT_ORIGIN, right=SHOT_RIGHT, up=SHOT_UP, forward=SHOT_FORWARD,
              focal_px=FOCAL_PX, principal=PRINCIPAL, film=FILM)


def blob(colour, centre, size):
    """A square blob whose centroid is exactly `x0 + size / 2` on both axes."""
    x0 = int(round(centre[0] - size / 2))
    y0 = int(round(centre[1] - size / 2))
    return [(colour, x0, y0, x0 + size, y0 + size)]


def ring(colour, centre, size):
    """A one-pixel square outline: symmetric, so its centroid is `x0 + size / 2`."""
    x0 = int(round(centre[0] - size / 2))
    y0 = int(round(centre[1] - size / 2))
    x1, y1 = x0 + size, y0 + size
    return [(colour, x0, y0, x1, y0 + 1), (colour, x0, y1 - 1, x1, y1),
            (colour, x0, y0, x0 + 1, y1), (colour, x1 - 1, y0, x1, y1)]


def paint(shape, blocks):
    """Paint half-open rectangles onto a fresh RGB8 frame."""
    height, width = shape
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    rgb[:, :] = BACKGROUND
    for colour, x0, y0, x1, y1 in blocks:
        rgb[y0:y1, x0:x1] = colour
    return rgb


def shot_frame(shape, reticle_centre, target_centre, *, reticle_tag=RETICLE_RGB,
               target_tag=TARGET_RGB, extra=()):
    """Paint the two tagged marks the detector measures, plus any extra blocks."""
    blocks = (list(extra) + ring(reticle_tag, reticle_centre, 40)
              + blob(target_tag, target_centre, 8))
    return paint(shape, blocks)


def projected_centre(shot=None):
    """Where the named sphere centre lands in the shot view."""
    camera = shot or SHOT
    pixel, _, _ = camera.project(CAP)
    return pixel


def sightline_pixel(axis=AXIS, position=POSITION, depth=3.6, shot=None):
    """Project the eye sightline at `depth` through the shot view, independently."""
    camera = shot or SHOT
    origin = eye_origin(position, axis)
    forward = _unit(axis)
    rate = _dot(forward, camera.forward)
    start = _dot(tuple(origin[index] - camera.origin[index] for index in range(3)), camera.forward)
    point = tuple(origin[index] + (depth - start) / rate * forward[index] for index in range(3))
    pixel, _, _ = camera.project(point)
    return pixel


def aim_error(axis=AXIS, position=POSITION, centre=CAP):
    """The aim error the detector must recompute, in degrees."""
    origin = eye_origin(position, axis)
    to_centre = _unit(tuple(centre[index] - origin[index] for index in range(3)))
    cosine = _dot(_unit(axis), to_centre)
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def hit_distance(axis=AXIS, origin=None, centre=CAP, radius=RADIUS):
    """The first forward intersection of the axial ray with the sphere, or -1.0."""
    start = eye_origin(POSITION, axis) if origin is None else origin
    forward = _unit(axis)
    offset = tuple(centre[index] - start[index] for index in range(3))
    b = _dot(offset, forward)
    discriminant = b * b - (_dot(offset, offset) - radius * radius)
    if discriminant < 0:
        return -1.0
    root = sqrt(discriminant)
    return next((distance for distance in (b - root, b + root) if distance > 0), -1.0)


def facts_for(frame=1, axis=AXIS, side="Right", aim=0.0, **extra):
    """One frame of the per-frame facts, with the fields the detector may not trust."""
    record = {"eyes": {side: {"position_m": list(POSITION), "axis_world": list(axis),
                              "aim_error_deg": aim}},
              "play_cap_position_m": list(CAP)}
    record.update(extra)
    return {frame: record}


def question(**overrides):
    """The [TARGET] fixture question, overridable per test."""
    params = {"id": "gaze_on_target", "eye_side": "Right", "target_name": "play_cap",
              "centre_m": list(CAP), "radius_m": RADIUS, "reticle_rgb": list(RETICLE_RGB),
              "target_rgb": list(TARGET_RGB), "tolerance_px": TOLERANCE_PX,
              "angle_deg": ANGLE_DEG}
    params.update(overrides)
    return params


SHOT_SHAPE = (FILM[1], FILM[0])


class GazeOnTargetFixture(unittest.TestCase):
    """The aligned and decoy fixtures the contract requires to pass and to fail."""

    def test_aligned_gaze_passes(self):
        """The shipped positive oracle: axis on the centre, both marks on the projection."""
        centre = projected_centre()
        reticle = sightline_pixel()
        self.assertAlmostEqual(centre[0], 336.0, places=9)
        self.assertAlmostEqual(centre[1], 700.0 / 3.0, places=9)
        self.assertAlmostEqual(reticle[0], centre[0], places=9)
        self.assertAlmostEqual(reticle[1], centre[1], places=9)
        result = evaluate([(1, shot_frame(SHOT_SHAPE, reticle, centre))],
                          facts_for(), World(SHOT, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "pass")
        values = {row["metric"]: row["value"] for row in result["evidence"]}
        self.assertAlmostEqual(values["ray_hit_distance_m"], hit_distance(), places=6)
        self.assertAlmostEqual(values["ray_hit_distance_m"], 0.473, places=6)
        self.assertAlmostEqual(values["aim_error_deg"], 0.0, places=6)
        self.assertAlmostEqual(values["reticle_target_offset_px"], 0.0, places=6)
        self.assertEqual(values["target_mark_px"], 64.0)
        self.assertEqual(values["reticle_mark_px"], 156.0)
        crosscheck = {row["fact"].rsplit("@", 1)[0]: row for row in result["facts_crosscheck"]}
        self.assertEqual(crosscheck["target_centre_shot"]["projected_px"], [336.0, 233.333333])
        self.assertEqual(crosscheck["target_centre_shot"]["observed_px"], [336.0, 233.0])
        self.assertAlmostEqual(crosscheck["target_centre_shot"]["error_px"], 1.0 / 3.0, places=5)
        self.assertAlmostEqual(crosscheck["eye_axis_Right@target_depth"]["error_px"], 1.0 / 3.0,
                               places=5)
        self.assertAlmostEqual(result["confidence"], 1.0 - (1.0 / 3.0) / TOLERANCE_PX, places=5)
        self.assertIn("stands on play_cap", result["reason"])

    def test_nodal_offset_is_the_cited_seven_millimetres(self):
        """The 7 mm nodal offset must move the reported hit by exactly 0.007 m."""
        centre = projected_centre()
        result = evaluate([(1, shot_frame(SHOT_SHAPE, sightline_pixel(), centre))],
                          facts_for(), World(SHOT, {"eye_right": eye_camera()}), question())
        reported = {row["metric"]: row["value"] for row in result["evidence"]}["ray_hit_distance_m"]
        without_offset = hit_distance(origin=POSITION)
        self.assertAlmostEqual(reported, 0.473, places=6)
        self.assertAlmostEqual(without_offset, 0.480, places=6)
        self.assertAlmostEqual(without_offset - reported, NODAL_OFFSET_M, places=9)

    def test_eye_inside_the_sphere_hits_the_forward_exit(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        result = evaluate([(1, frame)], facts_for(), World(SHOT, {"eye_right": eye_camera()}),
                          question(radius_m=0.5))
        self.assertEqual(result["verdict"], "pass")
        hit = next(row["value"] for row in result["evidence"]
                   if row["metric"] == "ray_hit_distance_m")
        self.assertAlmostEqual(hit, 0.993, places=6)

    def test_sphere_intersections_require_a_strictly_positive_distance(self):
        for centre_x, expected in ((2.0, 1.0), (-2.0, -1.0), (-1.0, -1.0), (1.0, 2.0)):
            with self.subTest(centre_x=centre_x):
                self.assertEqual(_ray_sphere((0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                                             (centre_x, 0.0, 0.0), 1.0), expected)

    def test_aim_error_deg_in_the_facts_is_never_trusted(self):
        """The real corpus negative writes 93.255 deg; honest geometry must still pass."""
        centre = projected_centre()
        result = evaluate([(1, shot_frame(SHOT_SHAPE, sightline_pixel(), centre))],
                          facts_for(aim=93.255), World(SHOT, {"eye_right": eye_camera()}),
                          question())
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual({row["metric"]: row["value"]
                                for row in result["evidence"]}["aim_error_deg"], 0.0, places=6)

    def test_rotated_eye_toward_a_decoy_fails_the_named_hit(self):
        """The negative contrast: aim_error_deg is written 0.000 while the eye looks away."""
        axis = _rotate_x(AXIS, 6.0)
        origin = eye_origin(POSITION, axis)
        decoy = tuple(origin[index] + 0.493 * _unit(axis)[index] for index in range(3))
        self.assertGreater(hit_distance(axis=_unit(axis), centre=decoy), 0.0)
        self.assertLess(hit_distance(axis=_unit(axis)), 0.0)
        self.assertAlmostEqual(aim_error(_unit(axis)), 6.085030, places=6)
        centre = projected_centre()
        reticle = sightline_pixel(_unit(axis))
        frame = shot_frame(SHOT_SHAPE, reticle, centre)
        self.assertAlmostEqual(reticle[0], 336.0, places=6)
        self.assertAlmostEqual(reticle[1], 222.508395, places=6)
        projected_gap = hypot(reticle[0] - centre[0], reticle[1] - centre[1])
        self.assertAlmostEqual(projected_gap, 10.824938, places=6)
        shared_shot = replace(SHOT, origin=(0.0, -3.2, 1.2), principal=(320.0, 180.0),
                              film=(640, 360))
        for actual, expected in ((projected_centre(shared_shot), centre),
                                 (sightline_pixel(_unit(axis), shot=shared_shot), reticle)):
            for coordinate, expected_coordinate in zip(actual, expected):
                self.assertAlmostEqual(coordinate, expected_coordinate, places=9)
        result = evaluate([(1, frame)], facts_for(axis=_unit(axis), aim=0.0),
                          World(SHOT, {"eye_right": eye_camera(_unit(axis))}), question())
        self.assertEqual(result["verdict"], "fail")
        values = {row["metric"]: row["value"] for row in result["evidence"]}
        self.assertEqual(values["ray_hit_distance_m"], -1.0)
        self.assertAlmostEqual(values["aim_error_deg"], 6.085030, places=6)
        self.assertAlmostEqual(values["reticle_target_offset_px"], 10.0, places=6)
        self.assertLess(abs(values["reticle_target_offset_px"] - projected_gap), 1.0)
        self.assertGreater(values["reticle_target_offset_px"], TOLERANCE_PX)
        self.assertLessEqual(values["reticle_centre_error_px"], 0.5)
        self.assertGreater(result["confidence"], 0.0)
        self.assertIn("does not stand on play_cap", result["reason"])
        self.assertIn("misses the named sphere", result["reason"])
        self.assertIn("6.085030 deg", result["reason"])

    def test_a_half_degree_rotation_is_a_weaker_pass_than_alignment(self):
        """Confidence must follow the tightest consumed tolerance, not the verdict alone."""
        axis = _unit(_rotate_x(AXIS, 0.5))
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(axis), centre)
        result = evaluate([(1, frame)], facts_for(axis=axis),
                          World(SHOT, {"eye_right": eye_camera(axis)}), question())
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual(aim_error(axis), 0.507099, places=6)
        self.assertAlmostEqual(result["confidence"], 0.492901, places=6)

    def test_misregistered_projected_sightline_fails_with_coincident_marks(self):
        axis = _unit(_rotate_x(AXIS, 0.5))
        frame = shot_frame(SHOT_SHAPE, (336.0, 235.0), (336.0, 235.0))
        result = evaluate([(1, frame)], facts_for(axis=axis),
                          World(SHOT, {"eye_right": eye_camera(axis)}), question())
        values = {row["metric"]: row["value"] for row in result["evidence"]}
        self.assertGreater(values["ray_hit_distance_m"], 0.0)
        self.assertLess(values["aim_error_deg"], ANGLE_DEG)
        self.assertEqual(values["reticle_target_offset_px"], 0.0)
        self.assertLess(values["target_centre_error_px"], TOLERANCE_PX)
        self.assertGreater(values["reticle_centre_error_px"], TOLERANCE_PX)
        self.assertEqual(result["verdict"], "fail")
        self.assertIn("projected sightline", result["reason"])

    def test_separated_marks_fail_when_both_projections_are_in_tolerance(self):
        frame = shot_frame(SHOT_SHAPE, (336.0, 235.0), (336.0, 232.0))
        result = evaluate([(1, frame)], facts_for(), World(SHOT, {"eye_right": eye_camera()}),
                          question())
        values = {row["metric"]: row["value"] for row in result["evidence"]}
        self.assertGreater(values["ray_hit_distance_m"], 0.0)
        self.assertEqual(values["aim_error_deg"], 0.0)
        self.assertLess(values["target_centre_error_px"], TOLERANCE_PX)
        self.assertLess(values["reticle_centre_error_px"], TOLERANCE_PX)
        self.assertEqual(values["reticle_target_offset_px"], 3.0)
        self.assertEqual(result["verdict"], "fail")
        self.assertIn("observed reticle sits", result["reason"])


class AdapterContractTests(unittest.TestCase):
    """Exercise the frozen adapter with cropped RGB fixtures."""

    def facts(self, record=None):
        root = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parent)))
        if record is not None:
            (root / "0001.json").write_text(json.dumps(record), encoding="utf-8")
        return Facts(root, root, pins={}, book=None)

    def world(self, axis=AXIS, crop=(300, 200, 380, 270)):
        shot = shot_pose()
        shot["raster"]["crop"] = crop
        eye = pose(eye_camera(axis).world_from_camera, (512, 484), 30.0, 0.008, 100.0)
        return World(View.from_record(shot), {"eye_right": View.from_record(eye)})

    def test_aligned_adapter_facts_and_views_pass_with_cropped_ray_samples(self):
        world = self.world()
        origin = eye_origin()
        probe = tuple(value + step for value, step in zip(origin, AXIS))
        for sample in (origin, probe):
            pixel, depth, status = world.shot.project(sample)
            self.assertIsNone(pixel)
            self.assertGreater(depth, 0.0)
            self.assertEqual(status, "outside_crop")

        frame = shot_frame((70, 80), (36, 33), (36, 33))
        facts = self.facts(facts_for()[1] | {"frame": 1})
        result = evaluate([(1, frame)], facts, world, question())

        self.assertEqual(result["verdict"], "pass", result["reason"])
        target, sightline = result["facts_crosscheck"]
        self.assertEqual(target["fact"], "target_centre_shot@f1")
        self.assertEqual(sightline["fact"], "eye_axis_Right@target_depth@f1")
        for mark in (target, sightline):
            self.assertEqual(mark["projected_px"][0], 36.0)
            self.assertAlmostEqual(mark["projected_px"][1], 100 / 3, places=6)
            self.assertEqual(mark["observed_px"], [36.0, 33.0])

    def test_missing_adapter_facts_are_unknown_with_delivered_roi(self):
        world = self.world()
        result = evaluate([(1, paint((70, 80), []))], self.facts(), world, question())

        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("calibration AUSENTE", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        row, = result["evidence"]
        self.assertEqual((row["frame"], row["metric"], row["bbox"]),
                         (1, "roi_px", [0, 0, 80, 70]))

    def test_invalid_adapter_facts_are_refused(self):
        with self.assertRaises(InputRefused) as caught:
            evaluate([(1, paint((70, 80), []))], self.facts([]), self.world(), question())
        self.assertEqual(caught.exception.code, "facts_invalid")

    def test_rotated_decoy_fails_through_adapter_view(self):
        axis = _rotate_x(AXIS, 6.0)
        origin = eye_origin(axis=axis)
        decoy = tuple(value + 0.493 * step for value, step in zip(origin, axis))
        self.assertGreater(hit_distance(axis=axis, centre=decoy), 0.0)
        frame = shot_frame((70, 80), (36, 23), (36, 33))
        result = evaluate([(1, frame)], facts_for(axis=axis, aim=0.0), self.world(axis), question())

        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("misses the named sphere", result["reason"])
        self.assertEqual(len(result["facts_crosscheck"]), 2)

    def test_adapter_view_requires_visible_target_and_sightline(self):
        scenarios = (((340, 200, 400, 270), AXIS, "target centre"),
                     ((300, 228, 380, 270), _rotate_x(AXIS, 6.0),
                      "eye sightline at target depth"))
        for crop, axis, label in scenarios:
            with self.subTest(label=label):
                world = self.world(axis, crop)
                width, height = world.shot.raster.extent
                result = evaluate([(1, paint((height, width), []))], facts_for(axis=axis),
                                  world, question())

                self.assertEqual(result["verdict"], "unknown")
                self.assertIn(f"{label} of frame 1 is outside_crop", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                row, = result["evidence"]
                self.assertEqual((row["frame"], row["metric"]), (1, "roi_px"))
                x0, y0, x1, y1 = row["bbox"]
                self.assertTrue(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height)

    def test_adapter_projection_refusal_propagates(self):
        world = self.world()
        frame = paint((70, 80), [])
        centre = world.shot.project(CAP)
        for label, earlier in (("target centre", []), ("eye origin", [centre])):
            with self.subTest(label=label):
                refusal = InputRefused("projection_invalid", "invalid serialized gate")
                shot = SimpleNamespace(raster=world.shot.raster,
                                       project=Mock(side_effect=[*earlier, refusal]))
                with self.assertRaises(InputRefused) as caught:
                    evaluate([(1, frame)], facts_for(), World(shot, world.eyes), question())
                self.assertIs(caught.exception, refusal)


class ContractShapeTests(unittest.TestCase):
    """The result row must carry exactly the keys the review contract names."""

    def test_result_carries_exactly_the_contract_keys(self):
        centre = projected_centre()
        result = evaluate([(1, shot_frame(SHOT_SHAPE, sightline_pixel(), centre))],
                          facts_for(), World(SHOT, {"eye_right": eye_camera()}), question())
        self.assertEqual(tuple(sorted(result)), tuple(sorted(RESULT_KEYS)))
        self.assertEqual(result["id"], "gaze_on_target")
        self.assertIn(result["verdict"], {"pass", "fail", "unknown"})
        self.assertIsInstance(result["confidence"], float)
        self.assertTrue(result["evidence"])
        for row in result["evidence"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(EVIDENCE_KEYS)))
            self.assertEqual(row["image"], "")
            self.assertEqual(len(row["bbox"]), 4)
            self.assertIsInstance(row["frame"], int)
        for row in result["facts_crosscheck"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(CROSSCHECK_KEYS)))
            self.assertEqual(len(row["projected_px"]), 2)
            self.assertEqual(len(row["observed_px"]), 2)

    def test_echoes_the_fixture_tolerance_pair(self):
        """`tolerance_px` 2 and `angle_deg` 1 are echoed into the compared thresholds."""
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        echoed = evaluate([(1, frame)], facts_for(),
                          World(SHOT, {"eye_right": eye_camera()}), question())
        thresholds = {row["metric"]: row["threshold"] for row in echoed["evidence"]}
        self.assertEqual(thresholds["reticle_target_offset_px"], TOLERANCE_PX)
        self.assertEqual(thresholds["aim_error_deg"], ANGLE_DEG)
        self.assertEqual(echoed["facts_crosscheck"][0]["tolerance_px"], TOLERANCE_PX)
        defaulted = evaluate([(1, frame)], facts_for(),
                             World(SHOT, {"eye_right": eye_camera()}),
                             question(tolerance_px=None, angle_deg=None))
        defaults = {row["metric"]: row["threshold"] for row in defaulted["evidence"]}
        self.assertEqual(defaults["reticle_target_offset_px"], 2.0)
        self.assertEqual(defaults["aim_error_deg"], 1.0)
        loosened = evaluate([(1, frame)], facts_for(),
                            World(SHOT, {"eye_right": eye_camera()}),
                            question(tolerance_px=6.5, angle_deg=0.25))
        relaxed = {row["metric"]: row["threshold"] for row in loosened["evidence"]}
        self.assertEqual(relaxed["reticle_target_offset_px"], 6.5)
        self.assertEqual(relaxed["aim_error_deg"], 0.25)

    def test_bbox_is_half_open_and_crop_local(self):
        """A delivery crop must report crop-local, half-open boxes, not film coordinates."""
        crop = (300, 200, 400, 300)
        cropped = Camera(origin=SHOT_ORIGIN, right=SHOT_RIGHT, up=SHOT_UP, forward=SHOT_FORWARD,
                         focal_px=FOCAL_PX, principal=PRINCIPAL, film=FILM, crop=crop)
        local_centre = projected_centre(cropped)
        local_reticle = sightline_pixel(shot=cropped)
        self.assertAlmostEqual(local_centre[0], 36.0, places=9)
        self.assertAlmostEqual(local_centre[1], 100.0 / 3.0, places=9)
        frame = shot_frame((100, 100), local_reticle, local_centre)
        result = evaluate([(1, frame)], facts_for(),
                          World(cropped, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "pass")
        rows = {row["metric"]: row for row in result["evidence"]}
        self.assertEqual(rows["target_mark_px"]["bbox"], [32, 29, 40, 37])
        self.assertEqual(rows["reticle_mark_px"]["bbox"], [16, 13, 56, 53])
        for row in result["evidence"]:
            x0, y0, x1, y1 = row["bbox"]
            self.assertTrue(0 <= x0 < x1 <= 100 and 0 <= y0 < y1 <= 100, row)


class RefusalTests(unittest.TestCase):
    """Every absence the contract names must return `unknown`, never a quiet pass."""

    def test_unknown_cites_the_region_of_interest(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        facts = facts_for()
        del facts[1]["eyes"]
        result = evaluate([(1, frame)], facts,
                          World(SHOT, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["evidence"][0]["metric"], "roi_px")
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, FILM[0], FILM[1]])
        self.assertGreater(result["evidence"][0]["value"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("calibration AUSENTE", result["reason"])

    def test_missing_eye_record_is_unknown(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        facts = facts_for(side="Left")
        result = evaluate([(1, frame)], facts,
                          World(SHOT, {"eye_right": eye_camera(), "eye_left": eye_camera()}),
                          question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("eyes[Right]", result["reason"])

    def test_unresolved_eye_view_is_unknown(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        eyes = {"eye_right": Unresolved("eye POV camera absent from the take")}
        result = evaluate([(1, frame)], facts_for(), World(SHOT, eyes), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("eye POV camera absent", result["reason"])

    def test_inconsistent_calibration_is_unknown(self):
        """A view pose 3 deg off the facts is a calibration fault, not a verdict."""
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        eyes = {"eye_right": eye_camera(_rotate_x(AXIS, 3.0))}
        result = evaluate([(1, frame)], facts_for(), World(SHOT, eyes), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("calibration inconsistent", result["reason"])
        ignored = evaluate([(1, frame)], facts_for(), World(SHOT, eyes), question(angle_deg=4.0))
        self.assertEqual(ignored["verdict"], "pass")

    def test_target_outside_the_crop_is_unknown(self):
        """`non_in_frame` must be unknown: there is no extent to observe."""
        crop = (0, 0, 200, 150)
        cropped = Camera(origin=SHOT_ORIGIN, right=SHOT_RIGHT, up=SHOT_UP, forward=SHOT_FORWARD,
                         focal_px=FOCAL_PX, principal=PRINCIPAL, film=FILM, crop=crop)
        _, _, status = cropped.project(CAP)
        self.assertEqual(status, "outside_crop")
        result = evaluate([(1, paint((150, 200), ring(RETICLE_RGB, (36.0, 33.0), 20)))],
                          facts_for(), World(cropped, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("extent AUSENTE", result["reason"])
        self.assertIn("outside_crop", result["reason"])

    def test_target_depth_plane_behind_the_eye_ray_origin_is_unknown(self):
        centre = (CAP[0] - 0.0055, CAP[1], CAP[2])
        forward = _unit((1.0, 0.008, -0.006))
        right = _unit(_cross(forward, (0.0, 0.0, 1.0)))
        up = _cross(right, forward)
        origin = tuple(value - 3.6 * direction for value, direction in zip(centre, forward))
        shot = Camera(origin, right, up, forward, 8.0, (60.0, 60.0), (120, 120))
        target_pixel, target_depth, _ = shot.project(centre)
        _, origin_depth, _ = shot.project(eye_origin())
        depth_delta = target_depth - origin_depth
        self.assertAlmostEqual(depth_delta / _dot(AXIS, forward), -0.057, places=9)
        self.assertGreater(hit_distance(centre=centre), 0.0)
        self.assertLess(aim_error(centre=centre), ANGLE_DEG)
        line_pixel = sightline_pixel(depth=target_depth, shot=shot)
        self.assertLess(hypot(line_pixel[0] - 60.0, line_pixel[1] - 60.0), TOLERANCE_PX)

        frame = shot_frame((120, 120), target_pixel, target_pixel)
        result = evaluate([(1, frame)], facts_for(), World(shot, {"eye_right": eye_camera()}),
                          question(centre_m=centre))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no forward intersection", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        row, = result["evidence"]
        self.assertEqual((row["frame"], row["metric"]), (1, "roi_px"))
        x0, y0, x1, y1 = row["bbox"]
        self.assertTrue(0 <= x0 < x1 <= 120 and 0 <= y0 < y1 <= 120)

    def test_calibrated_raster_extent_must_match_the_delivered_frame(self):
        centre = projected_centre()
        calibrated_views = (
            SHOT, SimpleNamespace(project=SHOT.project, raster=SimpleNamespace(extent=FILM)),
            SimpleNamespace(project=SHOT.project, raster=SimpleNamespace(size=FILM)),
        )
        for shot in calibrated_views:
            for shape in ((360, 640), (8, 8)):
                with self.subTest(shot=shot, shape=shape):
                    frame = shot_frame(shape, centre, centre)
                    result = evaluate([(1, frame)], facts_for(),
                                      World(shot, {"eye_right": eye_camera()}), question())
                    self.assertEqual(result["verdict"], "unknown")
                    self.assertIn("shot raster", result["reason"])
                    self.assertEqual(result["facts_crosscheck"], [])
                    row, = result["evidence"]
                    self.assertEqual((row["frame"], row["metric"]), (1, "roi_px"))
                    self.assertEqual(row["bbox"], [0, 0, shape[1], shape[0]])

    def test_both_projections_respect_the_delivered_frame_right_boundary(self):
        frame = paint((360, 336), [(TARGET_RGB, 334, 231, 335, 235),
                                   (RETICLE_RGB, 335, 231, 336, 235)])
        shot = SimpleNamespace(project=SHOT.project)
        shifted_centre = (CAP[0] - 0.003, CAP[1], CAP[2])
        self.assertEqual(projected_centre()[0], frame.shape[1])
        shifted_pixel, _, _ = SHOT.project(shifted_centre)
        self.assertLess(shifted_pixel[0], frame.shape[1])
        self.assertEqual(sightline_pixel()[0], frame.shape[1])
        for centre, label in ((CAP, "target centre"),
                              (shifted_centre, "eye sightline at target depth")):
            with self.subTest(label=label):
                result = evaluate([(1, frame)], facts_for(),
                                  World(shot, {"eye_right": eye_camera()}),
                                  question(centre_m=centre))
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn(f"{label} of frame 1 projects outside", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                row, = result["evidence"]
                self.assertEqual((row["frame"], row["metric"]), (1, "roi_px"))
                x0, y0, x1, y1 = row["bbox"]
                self.assertTrue(0 <= x0 < x1 <= 336 and 0 <= y0 < y1 <= 360)

    def test_target_behind_the_shot_camera_is_unknown(self):
        behind = Camera(origin=(0.09, 4.0, 0.90), right=(-1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                        forward=(0.0, 1.0, 0.0), focal_px=FOCAL_PX, principal=PRINCIPAL,
                        film=FILM)
        result = evaluate([(1, paint((1080, 1920), ()))], facts_for(),
                          World(behind, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("behind", result["reason"])

    def test_absent_target_extent_is_unknown(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        world = World(SHOT, {"eye_right": eye_camera()})
        for missing in ("centre_m", "radius_m"):
            result = evaluate([(1, frame)], facts_for(), world, question(**{missing: None}))
            self.assertEqual(result["verdict"], "unknown", missing)
            self.assertIn("no extent", result["reason"])

    def test_ambiguous_marks_are_unknown(self):
        centre = projected_centre()
        world = World(SHOT, {"eye_right": eye_camera()})
        same = evaluate([(1, shot_frame(SHOT_SHAPE, sightline_pixel(), centre))], facts_for(),
                        world, question(reticle_rgb=list(TARGET_RGB)))
        self.assertEqual(same["verdict"], "unknown")
        self.assertIn("ambiguous", same["reason"])
        split = paint(SHOT_SHAPE, ring(RETICLE_RGB, (100.0, 100.0), 20)
                      + ring(RETICLE_RGB, (600.0, 600.0), 20) + blob(TARGET_RGB, centre, 8))
        two = evaluate([(1, split)], facts_for(), world, question())
        self.assertEqual(two["verdict"], "unknown")
        self.assertIn("no single component", two["reason"])
        tiny = paint(SHOT_SHAPE, [(RETICLE_RGB, 316, 213, 318, 214)]
                     + blob(TARGET_RGB, centre, 8))
        floor = evaluate([(1, tiny)], facts_for(), world, question())
        self.assertEqual(floor["verdict"], "unknown")
        self.assertIn(f"at least {MIN_MARK_PX} px", floor["reason"])

    def test_the_shot_alone_decides_the_marks(self):
        """No reticle tag in the shot is unknown even with perfect geometry in the facts."""
        centre = projected_centre()
        frame = paint(SHOT_SHAPE, blob(TARGET_RGB, centre, 8))
        result = evaluate([(1, frame)], facts_for(),
                          World(SHOT, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("reticle_rgb", result["reason"])

    def test_no_frames_raises_before_observation(self):
        world = World(SHOT, {"eye_right": eye_camera()})
        with self.assertRaisesRegex(ValueError, "at least one frame"):
            evaluate([], facts_for(), world, question())
        with self.assertRaisesRegex(ValueError, "at least one frame"):
            evaluate(iter(()), facts_for(), world, question(centre_m=None))
        self.assertEqual(world.calls, [])

    def test_absent_eye_side_is_unknown(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        result = evaluate([(1, frame)], facts_for(),
                          World(SHOT, {"eye_right": eye_camera()}), question(eye_side=None))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("eye_side AUSENTE", result["reason"])


class SideAndFrameTests(unittest.TestCase):
    """The side selects the calibrated view, and frames combine as a conjunction."""

    def test_eye_side_selects_the_matching_calibrated_view(self):
        """Only the Left record and the Left view are usable: either wrong pick refuses."""
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        world = World(SHOT, {"eye_right": eye_camera(_rotate_x(AXIS, 3.0)),
                             "eye_left": eye_camera()})
        result = evaluate([(1, frame)], facts_for(side="Left"), world, question(eye_side="Left"))
        self.assertEqual(result["verdict"], "pass")
        self.assertIn((1, "eye_left"), world.calls)
        self.assertNotIn((1, "eye_right"), world.calls)
        self.assertIn("Left axial ray", result["reason"])
        self.assertTrue(all(row["fact"].startswith(("target_centre_shot", "eye_axis_Left"))
                            for row in result["facts_crosscheck"]))
        wrong = evaluate([(1, frame)], facts_for(side="Left"), world, question())
        self.assertEqual(wrong["verdict"], "unknown")
        self.assertIn("eyes[Right]", wrong["reason"])

    def test_frames_combine_as_a_conjunction(self):
        centre = projected_centre()
        rotated = _unit(_rotate_x(AXIS, 6.0))
        aligned = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        looking_away = shot_frame(SHOT_SHAPE, sightline_pixel(rotated), centre)
        facts = facts_for(frame=1)
        facts.update(facts_for(frame=3, axis=rotated))
        world = World(SHOT, {(1, "eye_right"): eye_camera(),
                             (3, "eye_right"): eye_camera(rotated)})
        result = evaluate([(1, aligned), (3, looking_away)], facts, world, question())
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual({row["frame"] for row in result["evidence"]}, {1, 3})
        self.assertEqual([row["fact"].split("@")[-1] for row in result["facts_crosscheck"]],
                         ["f1", "f1", "f3", "f3"])

    def test_duplicate_and_descending_frame_numbers_raise(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, centre, centre)
        facts = facts_for()
        facts.update(facts_for(frame=3))
        world = World(SHOT, {"eye_right": eye_camera()})
        for numbers in ((1, 1), (3, 1)):
            with self.subTest(numbers=numbers):
                with self.assertRaisesRegex(ValueError, "strictly increasing"):
                    evaluate(((n, frame) for n in numbers), facts, world, question())
        self.assertEqual(world.calls, [])

    def test_an_undecidable_frame_keeps_the_verdict_unknown(self):
        """One observed pass plus one unobservable frame is not a pass."""
        centre = projected_centre()
        aligned = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        facts = facts_for(frame=1)
        facts[2] = {"play_cap_position_m": list(CAP)}
        world = World(SHOT, {(1, "eye_right"): eye_camera()})
        result = evaluate([(1, aligned), (2, aligned)], facts, world, question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("calibration AUSENTE", result["reason"])

    def test_the_facts_targets_map_is_absent_and_never_read(self):
        """The per-frame facts carry no `targets` map, so `params` alone names the sphere."""
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        world = World(SHOT, {"eye_right": eye_camera()})
        facts = facts_for()
        facts[1]["targets"] = {"play_cap": {"centre_m": [9.0, 9.0, 9.0], "radius_m": 5.0}}
        result = evaluate([(1, frame)], facts, world, question())
        self.assertEqual(result["verdict"], "pass")
        off_axis = evaluate([(1, frame)], facts_for(), world, question(centre_m=[0.29, 0.40, 0.90]))
        self.assertEqual(off_axis["verdict"], "fail")
        self.assertGreater({row["metric"]: row["value"]
                            for row in off_axis["evidence"]}["target_centre_error_px"], TOLERANCE_PX)
        self.assertIn("projected centre", off_axis["reason"])

    def test_facts_may_be_a_one_based_sequence(self):
        """A sequence is indexed by the one-based frame number itself, as the contract writes it."""
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        result = evaluate([(1, frame)], [None, facts_for()[1]],
                          World(SHOT, {"eye_right": eye_camera()}), question())
        self.assertEqual(result["verdict"], "pass")

    def test_the_detector_is_deterministic(self):
        centre = projected_centre()
        frame = shot_frame(SHOT_SHAPE, sightline_pixel(), centre)
        world = World(SHOT, {"eye_right": eye_camera()})
        first = evaluate([(1, frame)], facts_for(), world, question())
        second = evaluate([(1, frame)], facts_for(), world, question())
        self.assertEqual(first, second)


class LiveGateTests(unittest.TestCase):
    """Every live gate in this unit is AUSENTE: it must be refused, never faked."""

    def test_a_live_capture_or_model_seat_is_refused_by_literal(self):
        self.assertIsNone(refuse_live(OFFLINE_SEAT, "quick"))
        for seat, level in (("vision_pool", "full"), ("capsule_capture", "quick"),
                            (OFFLINE_SEAT, "full")):
            record = refuse_live(seat, level)
            self.assertEqual(record, {"seat": seat, "literal": LIVE_PARKED})
            self.assertEqual(record["literal"], "LIVE_EXECUTION_PARKED")
        with self.assertRaises(ValueError):
            refuse_live("")


class ProtocolTests(unittest.TestCase):
    """Malformed protocol use is a caller bug and must raise, not guess."""

    def setUp(self):
        self.frame = paint((8, 8), ())

    def test_non_uint8_or_misshapen_frames_raise(self):
        world = World(SHOT, {"eye_right": eye_camera()})
        for frames in ([(1, np.zeros((4, 4, 3), dtype=np.float32))],
                       [(1, np.zeros((4, 4), dtype=np.uint8))],
                       [(1, np.zeros((0, 4, 3), dtype=np.uint8))],
                       [(0, self.frame)], [("1", self.frame)], [self.frame]):
            with self.assertRaises(ValueError):
                evaluate(frames, facts_for(), world, question())

    def test_malformed_params_raise(self):
        world = World(SHOT, {"eye_right": eye_camera()})
        for overrides in ({"eye_side": "right"}, {"eye_side": "right eye"},
                          {"tolerance_px": 0}, {"angle_deg": -1.0}, {"tolerance_px": "2"},
                          {"reticle_rgb": [1, 2]}, {"reticle_rgb": [1, 2, 256]},
                          {"radius_m": 0.0}, {"centre_m": [0.0, 0.0]}, {"id": ""},
                          {"centre_m": [0.0, float("nan"), 0.0]}):
            with self.assertRaises(ValueError, msg=str(overrides)):
                evaluate([(1, self.frame)], facts_for(), world, question(**overrides))

    def test_missing_id_or_params_raise(self):
        world = World(SHOT, {"eye_right": eye_camera()})
        with self.assertRaises(ValueError):
            evaluate([(1, self.frame)], facts_for(), world, {"eye_side": "Right"})
        with self.assertRaises(ValueError):
            evaluate([(1, self.frame)], facts_for(), world, None)
        with self.assertRaises(ValueError):
            evaluate([(1, self.frame)], facts_for(), None, question())


if __name__ == "__main__":
    unittest.main()
