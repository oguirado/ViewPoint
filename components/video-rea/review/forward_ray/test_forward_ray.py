# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the forward-interval `gaze_on_target` check.

The rig is owned and synthetic, and it reuses the cited eye panel rather than a
studio lane: a 512x484 gate (CTX_RV_inputs3d.md:222) at 30 mm, sensor 36x24, near
0.008/far 100, mounted at the cited 7 mm nodal offset (CTX_RV_inputs3d.md:209-218).
The right eye sits at (0.09, 0.0, 1.20) with `axis_world` (0, 1, 0), so the panel
centre is (256.000, 242.000) exactly; the named sphere sits 0.393 m ahead on that
axis at centre (0.09, 0.40, 1.20), and its stated extent decides the forward
interval: 0.012 m radius gives [0.381, 0.405], 0.40 m gives [0, 0.793] because the
nodal point then stands inside the extent.

The four closed controls of this unit are all decided through `evaluate`:

* an outside hit, where the eye stands outside the extent and enters it ahead;
* the eye standing inside the extent, which must hit at 0 m and not at a negative
  distance the caller cannot tell from a miss;
* a target wholly behind the eye, which must fail at its own frame;
* a moved reticle with the geometric hit held fixed, which must fail on the pixel
  clause alone.

The edges the arithmetic has to hold are decided through `evaluate` as well:

* a target centre 1e-9 m off the axis with a 1e-10 m extent, which is a miss and not
  a 0.0 m miss rounded out of the receipt;
* a 1.2e154 m miss against an 8e153 m extent, where squaring `radius` and `miss`
  overflows and used to turn the miss into a hit;
* two-axis misses at the rounding boundary, including one whose reported float
  distance equals the supplied radius;
* the same moved reticle passing at 4 px and failing at the adjacent smaller
  tolerance, with both operands preserved in the receipts;
* an inside extent whose half-chord square overflows but whose exit is finite;
* a recorded pose 3 deg away from `axis_world` with the aim band widened to 8 deg,
  which stays `unknown` because a stale pose is a calibration residual and not the
  caller's aim band;
* a second target component at column 400 within the full-frame search;
* a question that omits `tolerance_px`, which is `unknown` with `tolerance_px
  AUSENTE` rather than measured against a default nobody stated.

Every frame is drawn here.  The target mark is a 6 px disc and the reticle a 40x40
hollow square of 2 px, both tagged by colour and disjoint, so the two pixel
witnesses are measured from the pixels alone rather than taken from the projection
they are compared with.

Nothing here reads, imports or renders a lane on disk: the recorded poses are
serialized in the `to_record` shape (CTX_RV_inputs3d.md:197) and read back through
the accepted input adapter, which is the only view surface the check consumes.
"""

import importlib.util
import json
from fractions import Fraction
from math import hypot, isfinite, nextafter
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from review.forward_ray import gaze_on_target
from review.inputs import adapter, recorded_view

VIEW_MODULE = Path(recorded_view.__file__).resolve()

PANEL = (512, 484)
LENS_MM = 30.0
NEAR_M = 0.008
FAR_M = 100.0
RIGHT_POSITION = (0.09, 0.0, 1.20)
LEFT_POSITION = (-0.07, 0.0, 1.20)
AXIS = (0.0, 1.0, 0.0)
REVERSED = (0.0, -1.0, 0.0)
RIGHT_TARGET = (0.09, 0.40, 1.20)
LEFT_TARGET = (-0.07, 0.40, 1.20)
BEHIND_TARGET = (0.09, -0.40, 1.20)
TANGENT_TARGET = (0.102, 0.40, 1.20)
CLEAR_MISS_TARGET = (0.14, 0.40, 1.20)
RADIUS_M = 0.012
INSIDE_RADIUS_M = 0.40
#: The tangent fixture's transverse separation from the axis-aligned calibrated eye.
TANGENT_MISS_M = 0.102 - 0.09
NEAR_MISS_RADIUS_M = TANGENT_MISS_M * (1 - 5e-13)
#: A target centre a nanometre off the axis, with an extent a tenth of that: the
#: cancellation in `|offset|^2 - along^2` used to report this miss as 0.0 m.
NANOMETRE_TARGET = (0.09 + 1e-9, 0.40, 1.20)
NANOMETRE_RADIUS_M = 1e-10
#: A target centre and extent whose squares overflow the tangency comparison.
OVERFLOW_TARGET = (0.09 + 1.2e154, 0.40, 1.20)
OVERFLOW_RADIUS_M = 8e153
OVERFLOW_MISS_M = 1.2e154
TWO_AXIS_TARGET = (0.0907, 0.40, 1.2005)
TWO_AXIS_RADIUS_M = 0.0008602325267042356
ROUNDED_TANGENT_TARGET = (0.0907, 0.40, 1.2005000000000001)
ROUNDED_TANGENT_RADIUS_M = 0.0008602325267043647
LARGE_INSIDE_RADIUS_M = 1e155
AXIS_PIXEL = (256.0, 242.0)
DEPTH_M = 0.393
FIRST_HIT_M = 0.381
INTERVAL_EXIT_M = 0.405

TARGET_RGB = (200, 40, 40)
RETICLE_RGB = (40, 200, 240)
TARGET_RADIUS_PX = 6.0
RETICLE_HALF_PX = 20.0
RETICLE_THICKNESS_PX = 2.0
TARGET_MARK_PX = 112.0
RETICLE_MARK_PX = 304.0
ROI_WINDOW = [0, 0, *PANEL]
ROI_AREA = float(PANEL[0] * PANEL[1])
#: A second target component, far outside the reticle, that makes the tag ambiguous.
STRAY_COMPONENT = [400, 40, 404, 44]

RIGHT_VIEW = "U2 | Right eye POV"
LEFT_VIEW = "U2 | Left eye POV"
CAMERA = "CINE B \u00b7 Approach"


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


def eye_matrix(origin, forward, up_hint=(0.0, 0.0, 1.0)):
    """A rigid row-major pose: +X right, +Y up, -Z optical forward, at `origin`."""
    axis = np.array(forward, dtype=float)
    axis /= np.linalg.norm(axis)
    right = np.cross(axis, np.array(up_hint, dtype=float))
    right /= np.linalg.norm(right)
    up = np.cross(right, axis)
    matrix = np.eye(4)
    matrix[:3, 0] = right
    matrix[:3, 1] = up
    matrix[:3, 2] = -axis
    matrix[:3, 3] = np.array(origin, dtype=float)
    return matrix.reshape(-1).tolist()


def nodal(position, axis):
    """The cited nodal point: `position_m + 0.007 * axis_world`."""
    return tuple(float(position[index]) + gaze_on_target.NODAL_OFFSET_M * float(axis[index])
                 for index in range(3))


def turned(degrees):
    """The unit axis of an eye that really looks `degrees` below the +Y axis."""
    return (0.0, float(np.cos(np.radians(degrees))), float(-np.sin(np.radians(degrees))))


def eyes_document(right_axis=AXIS, left_axis=AXIS, drop=()):
    """The per-frame `eyes` block, in the shape the lane facts carry."""
    document = {}
    if "Right" not in drop:
        document["Right"] = {"bone": "VIEW | Right ocular", "position_m": list(RIGHT_POSITION),
                             "axis_world": list(right_axis), "aim_error_deg": 0.0,
                             "lens_landmark_m": list(RIGHT_POSITION)}
    if "Left" not in drop:
        document["Left"] = {"bone": "VIEW | Left ocular", "position_m": list(LEFT_POSITION),
                            "axis_world": list(left_axis), "aim_error_deg": 0.0,
                            "lens_landmark_m": list(LEFT_POSITION)}
    return document


def facts_document(frame, target, eyes):
    """One facts/NNNN.json, with the one target the lane can carry."""
    return {"schema": "rp4.sn-view-u1.frame/v1", "frame": frame,
            "seconds": (frame - 1) / 24.0,
            "camera": {"object": CAMERA, "lens_mm": 36.0, "sensor_mm": [36.0, 24.0],
                       "sensor_fit": "AUTO", "shift_xy": [0.0, 0.0]},
            "world_from_bone": {}, "eyes": eyes, "play_cap_position_m": list(target)}


def document_for(eyes, frame):
    """Return the `eyes` block of one frame, allowing a per-frame mapping."""
    if eyes is None:
        return eyes_document()
    if all(isinstance(key, int) for key in eyes):
        return eyes[frame]
    return eyes


def write_lane(root, *, frames=(1,), target=RIGHT_TARGET, eyes=None, poses=None,
               raster=PANEL, status="resolved"):
    """Write facts/NNNN.json and snapshots.jsonl for one synthetic lane.

    `eyes` is either one `eyes` document used by every frame or a mapping from the
    one-based frame number to that frame's document, which is how a lane changes
    an eye's axis between frames without changing the named target.
    """
    root = Path(root)
    (root / "facts").mkdir(parents=True)
    for frame in frames:
        (root / "facts" / f"{frame:04d}.json").write_text(
            json.dumps(facts_document(frame, target, document_for(eyes, frame))))
    names = {"Right": RIGHT_VIEW, "Left": LEFT_VIEW}
    rows = []
    for frame in frames:
        block = document_for(eyes, frame)
        views = {}
        for side, name in names.items():
            if side not in block:
                continue
            if poses and side in poses:
                origin, forward = poses[side]
            else:
                origin, forward = nodal(block[side]["position_m"],
                                        block[side]["axis_world"]), block[side]["axis_world"]
            record = pose(eye_matrix(origin, forward), raster, LENS_MM, NEAR_M, FAR_M)
            record["status"] = status
            views[name] = record
        rows.append(json.dumps({"schema": "rp4.sn-view-u2.snapshot/v1", "frame": frame,
                                "seconds": (frame - 1) / 24.0, "camera": {"object": CAMERA},
                                "views": views}))
    (root / "snapshots.jsonl").write_text("\n".join(rows) + "\n")
    return root


def load(root):
    """Open one lane through the accepted adapter, exactly as the CLI would."""
    return adapter.load_inputs(root, VIEW_MODULE)


def render(target_px=AXIS_PIXEL, reticle_px=AXIS_PIXEL, raster=PANEL,
           target_rgb=TARGET_RGB, reticle_rgb=RETICLE_RGB):
    """Draw one eye-POV panel: a hollow square reticle and a disc target mark."""
    height, width = raster[1], raster[0]
    picture = np.zeros((height, width, 3), dtype=np.uint8)
    rows, columns = np.mgrid[0:height, 0:width]
    if reticle_px is not None:
        band = np.maximum(np.abs(columns + 0.5 - reticle_px[0]),
                          np.abs(rows + 0.5 - reticle_px[1]))
        picture[(band > RETICLE_HALF_PX - RETICLE_THICKNESS_PX)
                & (band < RETICLE_HALF_PX)] = reticle_rgb
    if target_px is not None:
        inside = ((columns + 0.5 - target_px[0]) ** 2
                  + (rows + 0.5 - target_px[1]) ** 2) <= TARGET_RADIUS_PX ** 2
        picture[inside] = target_rgb
    return picture


def ambiguous():
    """One panel whose target tag carries a second 4x4 component far off the axis."""
    picture = render()
    picture[STRAY_COMPONENT[1]:STRAY_COMPONENT[3],
            STRAY_COMPONENT[0]:STRAY_COMPONENT[2]] = TARGET_RGB
    return picture


def question(**overrides):
    """One `gaze_on_target` question, with every parameter the check reads stated."""
    params = {"id": "gaze_on_target", "kind": "gaze_on_target", "eye_side": "Right",
              "target_name": "play_cap", "centre_m": list(RIGHT_TARGET),
              "radius_m": RADIUS_M, "reticle_rgb": list(RETICLE_RGB),
              "target_rgb": list(TARGET_RGB), "tolerance_px": 2.0, "angle_deg": 1.0}
    params.update(overrides)
    return params


def rows_named(result, name, frame=None):
    """Return every evidence row carrying `name`, optionally of one frame only."""
    rows = [row for row in result["evidence"] if row["metric"] == name]
    if frame is not None:
        rows = [row for row in rows if row["frame"] == frame]
    return rows


def row(result, name, frame=None):
    """Return the one evidence row carrying `name`, refusing a duplicate or an absence."""
    rows = rows_named(result, name, frame)
    if len(rows) != 1:
        raise AssertionError(f"{name} appears {len(rows)} times (frame {frame}): {rows}")
    return rows[0]


def value(result, name, frame=None):
    """Return the one evidence value carrying `name`."""
    return row(result, name, frame)["value"]


def recorded(result, name, frame=None):
    """Return whether the frame records `name` at all."""
    return bool(rows_named(result, name, frame))


class Base(unittest.TestCase):
    """One temporary root per test; every lane is written inside it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-forward-ray-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def lane(self, name="lane", **kwargs):
        return write_lane(self.tmp / name, **kwargs)

    def turned_lane(self, name, degrees, **kwargs):
        """A lane whose right eye really is turned, with its facts saying so."""
        axis = turned(degrees)
        return write_lane(self.tmp / name, eyes=eyes_document(right_axis=axis),
                          poses={"Right": (nodal(RIGHT_POSITION, axis), axis)}, **kwargs)

    def decide(self, root, frames, params=None):
        facts, view = load(root)
        return gaze_on_target.evaluate(frames, facts, view,
                                       question() if params is None else params)

    def covers(self, window, item):
        """Whether a half-open window covers a pixel centre or a half-open bbox."""
        if len(item) == 2:
            return window[0] <= item[0] < window[2] and window[1] <= item[1] < window[3]
        return (window[0] <= item[0] and window[1] <= item[1]
                and item[2] <= window[2] and item[3] <= window[3])


class Oracles(Base):
    """The controls that must pass, on the forward part of the ray."""

    def test_outside_hit_passes_and_reports_the_forward_interval(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(result["id"], "gaze_on_target")
        self.assertEqual(result["confidence"], 1.0)
        self.assertAlmostEqual(value(result, "ray_hit_distance_m"), FIRST_HIT_M, places=9)
        self.assertAlmostEqual(value(result, "forward_interval_start_m"), FIRST_HIT_M, places=9)
        self.assertAlmostEqual(value(result, "forward_interval_end_m"), INTERVAL_EXIT_M, places=9)
        self.assertEqual(value(result, "ray_hit"), 1.0)
        self.assertEqual(value(result, "eye_inside_target"), 0.0)
        self.assertEqual(value(result, "ray_miss_m"), 0.0)
        self.assertEqual(value(result, "aim_error_deg"), 0.0)
        self.assertEqual(value(result, "reticle_target_offset_px"), 0.0)
        self.assertEqual(value(result, "target_centre_error_px"), 0.0)
        self.assertEqual(value(result, "reticle_centre_error_px"), 0.0)
        self.assertEqual(value(result, "projection_ray_residual_m"), 0.0)
        self.assertEqual(value(result, "target_mark_px"), TARGET_MARK_PX)
        self.assertEqual(value(result, "reticle_mark_px"), RETICLE_MARK_PX)
        self.assertIn("stands on play_cap", result["reason"])
        self.assertIn("first hits at 0.381000 m", result["reason"])
        self.assertIn("[0.381000, 0.405000] m", result["reason"])

    def test_the_eye_inside_the_extent_hits_at_zero(self):
        root = self.lane()
        result = self.decide(root, [(1, render())], question(radius_m=INSIDE_RADIUS_M))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(value(result, "ray_hit_distance_m"), 0.0)
        self.assertEqual(value(result, "forward_interval_start_m"), 0.0)
        self.assertAlmostEqual(value(result, "forward_interval_end_m"), 0.793, places=9)
        self.assertEqual(value(result, "ray_hit"), 1.0)
        self.assertEqual(value(result, "eye_inside_target"), 1.0)
        self.assertEqual(value(result, "ray_miss_m"), 0.0)
        self.assertEqual(value(result, "aim_error_deg"), 0.0)
        self.assertEqual(value(result, "reticle_target_offset_px"), 0.0)
        self.assertEqual(value(result, "target_centre_error_px"), 0.0)
        self.assertIn("stands inside the named extent", result["reason"])
        self.assertIn("begins at 0.000000 m", result["reason"])
        self.assertNotIn("-0.007", result["reason"])
        for name in ("ray_hit_distance_m", "forward_interval_start_m"):
            self.assertGreaterEqual(value(result, name), 0.0)

    def test_a_large_extent_with_a_representable_forward_exit_passes(self):
        root = self.lane()
        for radius in (LARGE_INSIDE_RADIUS_M, 1e200):
            with self.subTest(radius=radius):
                result = self.decide(root, [(1, render())], question(radius_m=radius))
                self.assertEqual(result["verdict"], "pass", result["reason"])
                self.assertEqual(value(result, "ray_hit", 1), 1.0)
                self.assertEqual(value(result, "eye_inside_target", 1), 1.0)
                self.assertEqual(value(result, "ray_hit_distance_m", 1), 0.0)
                self.assertEqual(value(result, "forward_interval_start_m", 1), 0.0)
                exit_ = value(result, "forward_interval_end_m", 1)
                self.assertTrue(isfinite(exit_))
                self.assertEqual(exit_, radius)
                self.assertEqual(len(result["facts_crosscheck"]), 2)
                for witness in result["facts_crosscheck"]:
                    self.assertEqual(witness["projected_px"], witness["observed_px"])
                self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_the_extent_only_ever_widens_the_forward_interval(self):
        root = self.lane()
        previous = None
        for radius, expected in ((0.005, 0.388), (0.012, FIRST_HIT_M), (0.050, 0.343),
                                 (0.200, 0.193), (0.386, 0.007), (0.400, 0.0), (1.000, 0.0)):
            with self.subTest(radius=radius):
                result = self.decide(root, [(1, render())], question(radius_m=radius))
                self.assertEqual(result["verdict"], "pass", result["reason"])
                start = value(result, "forward_interval_start_m")
                self.assertGreaterEqual(start, 0.0)
                self.assertAlmostEqual(start, expected, places=9)
                self.assertAlmostEqual(value(result, "forward_interval_end_m"),
                                       DEPTH_M + radius, places=9)
                self.assertEqual(value(result, "ray_hit"), 1.0)
                if previous is not None:
                    self.assertLessEqual(start, previous)
                previous = start

    def test_tangency_at_the_exit_point_is_a_hit(self):
        root = self.lane(target=TANGENT_TARGET)
        facts, view = load(root)
        camera = view(1, "eye_right")
        origin, axis = camera.ray(AXIS_PIXEL)
        self.assertEqual(tuple(axis), AXIS)
        separation = hypot(TANGENT_TARGET[0] - origin[0], TANGENT_TARGET[2] - origin[2])
        self.assertEqual(separation, TANGENT_MISS_M)
        edge = camera.project(TANGENT_TARGET)[0]
        frames = [(1, render(target_px=edge, reticle_px=AXIS_PIXEL))]
        params = question(centre_m=list(TANGENT_TARGET), radius_m=TANGENT_MISS_M,
                          tolerance_px=20.0, angle_deg=3.0)
        result = gaze_on_target.evaluate(frames, facts, view, params)
        self.assertEqual(result["verdict"], "pass", result["reason"])
        entry = value(result, "forward_interval_start_m")
        exit_ = value(result, "forward_interval_end_m")
        self.assertEqual(entry, exit_)
        self.assertAlmostEqual(entry, DEPTH_M, places=9)
        self.assertEqual(value(result, "ray_hit"), 1.0)
        self.assertEqual(value(result, "eye_inside_target"), 0.0)
        self.assertAlmostEqual(value(result, "ray_miss_m"), TANGENT_MISS_M, places=9)
        # A grazing hit keeps no headroom on the extent, so confidence is zero while
        # the verdict is still a pass.
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("0.393000, 0.393000", result["reason"])
        for radius in (nextafter(separation, 0.0), NEAR_MISS_RADIUS_M):
            with self.subTest(radius=radius):
                self.assertGreater(separation, radius)
                miss = gaze_on_target.evaluate(frames, facts, view, dict(params, radius_m=radius))
                self.assertEqual(miss["verdict"], "fail", miss["reason"])
                self.assertEqual(value(miss, "ray_hit"), 0.0)
                self.assertFalse(recorded(miss, "forward_interval_start_m"))
                self.assertFalse(recorded(miss, "forward_interval_end_m"))
                self.assertFalse(recorded(miss, "ray_hit_distance_m"))
                self.assertEqual(miss["facts_crosscheck"], result["facts_crosscheck"])
                self.assertIn("misses the named sphere", miss["reason"])
                self.assertNotIn("px from", miss["reason"])

    def test_the_hit_convention_is_recorded_in_every_receipt(self):
        self.assertIn("max(0", gaze_on_target.HIT_CONVENTION)
        self.assertIn("forward interval", gaze_on_target.HIT_CONVENTION)
        root = self.lane()
        outside = self.decide(root, [(1, render())])
        inside = self.decide(root, [(1, render())], question(radius_m=INSIDE_RADIUS_M))
        for result in (outside, inside):
            for name in ("forward_interval_start_m", "forward_interval_end_m", "ray_hit"):
                self.assertEqual(row(result, name)["frame"], 1)
            self.assertEqual(row(result, "forward_interval_start_m")["threshold"], 0.0)
            self.assertEqual(row(result, "forward_interval_end_m")["threshold"], 0.0)
            self.assertEqual(row(result, "ray_hit")["threshold"], 1.0)
        self.assertIn("forward interval", outside["reason"])
        self.assertNotIn("inside the named extent", outside["reason"])
        self.assertIn("inside the named extent", inside["reason"])

    def test_the_left_eye_reads_the_left_view(self):
        root = self.lane("left", target=LEFT_TARGET)
        result = self.decide(root, [(1, render())],
                             question(eye_side="Left", centre_m=list(LEFT_TARGET)))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertAlmostEqual(value(result, "ray_hit_distance_m"), FIRST_HIT_M, places=9)
        self.assertEqual([cross["fact"] for cross in result["facts_crosscheck"]],
                         ["eye_axis_Left@f1", "target_centre_eye_left@f1"])

    def test_adapter_projection_tuple_and_ray_pair_are_what_is_consumed(self):
        root = self.lane()
        facts, view = load(root)
        eye = view(1, "eye_right")
        projection = eye.project(RIGHT_TARGET)
        self.assertIsInstance(projection, tuple)
        self.assertEqual(len(projection), 3)
        pixel, depth, status = projection
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], AXIS_PIXEL[0], places=9)
        self.assertAlmostEqual(pixel[1], AXIS_PIXEL[1], places=9)
        self.assertAlmostEqual(depth, DEPTH_M, places=9)
        pair = eye.ray(pixel)
        self.assertEqual(len(pair), 2)
        origin, direction = pair
        for index, expected in enumerate(nodal(RIGHT_POSITION, AXIS)):
            self.assertAlmostEqual(float(origin[index]), expected, places=9)
        for index, expected in enumerate(AXIS):
            self.assertAlmostEqual(float(direction[index]), expected, places=9)
        self.assertEqual(gaze_on_target.evaluate([(1, render())], facts, view,
                                                 question())["verdict"], "pass")

    def test_the_roi_tolerance_and_both_pixel_witnesses_are_recorded(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        self.assertEqual(value(result, "roi_px"), ROI_AREA)
        self.assertEqual(row(result, "roi_px")["bbox"], ROI_WINDOW)
        self.assertEqual([cross["fact"] for cross in result["facts_crosscheck"]],
                         ["eye_axis_Right@f1", "target_centre_eye_right@f1"])
        for cross in result["facts_crosscheck"]:
            self.assertEqual(cross["projected_px"], [256.0, 242.0])
            self.assertEqual(cross["observed_px"], [256.0, 242.0])
            self.assertEqual(cross["error_px"], 0.0)
            self.assertEqual(cross["tolerance_px"], 2.0)
        for evidence in result["evidence"]:
            self.assertEqual(evidence["image"], "")
            self.assertEqual(evidence["frame"], 1)
        widened = self.decide(root, [(1, render())], question(tolerance_px=3.05, angle_deg=0.25))
        self.assertEqual(row(widened, "roi_px"), row(result, "roi_px"))
        self.assertEqual(row(widened, "reticle_target_offset_px")["threshold"], 3.05)
        self.assertEqual(row(widened, "aim_error_deg")["threshold"], 0.25)
        for cross in widened["facts_crosscheck"]:
            self.assertEqual(cross["tolerance_px"], 3.05)

    def test_the_reported_window_covers_every_pixel_the_decision_used(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        window = row(result, "roi_px")["bbox"]
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(window, ROI_WINDOW)
        for cross in result["facts_crosscheck"]:
            for point in (cross["projected_px"], cross["observed_px"]):
                with self.subTest(point=point):
                    self.assertTrue(self.covers(window, point), (window, point))
        self.assertEqual(row(result, "target_mark_px")["bbox"], [250, 236, 262, 248])
        self.assertEqual(row(result, "reticle_mark_px")["bbox"], [236, 222, 276, 262])

    def test_the_row_carries_the_review_contract_keys(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        self.assertEqual(set(result), {"id", "verdict", "confidence", "evidence",
                                       "facts_crosscheck", "reason"})
        self.assertIn(result["verdict"], ("pass", "fail", "unknown"))
        for evidence in result["evidence"]:
            self.assertEqual(set(evidence), {"frame", "bbox", "metric", "value", "threshold",
                                             "image"})
        for cross in result["facts_crosscheck"]:
            self.assertEqual(set(cross), {"fact", "projected_px", "observed_px", "error_px",
                                          "tolerance_px"})
        self.assertEqual(gaze_on_target.VERDICTS, ("pass", "fail", "unknown"))
        json.dumps(result, allow_nan=False)

    def test_a_generous_extent_still_fails_the_aim_band(self):
        root = self.turned_lane("aimed", 6.0)
        facts, view = load(root)
        spot = view(1, "eye_right").project(RIGHT_TARGET)[0]
        result = gaze_on_target.evaluate(
            [(1, render(target_px=spot, reticle_px=spot))], facts, view,
            question(radius_m=0.080, tolerance_px=60.0))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(value(result, "ray_hit"), 1.0)
        self.assertGreater(value(result, "ray_hit_distance_m"), 0.0)
        self.assertGreater(value(result, "aim_error_deg"), 6.0)
        self.assertLess(value(result, "aim_error_deg"), 6.2)
        self.assertLess(value(result, "reticle_target_offset_px"), 0.5)
        self.assertIn("recomputed aim error", result["reason"])
        self.assertNotIn("misses the named sphere", result["reason"])
        self.assertNotIn("wholly behind", result["reason"])
        self.assertNotIn("px from", result["reason"])

    def test_the_interval_helper_refuses_malformed_geometry(self):
        inside = gaze_on_target.forward_interval((0.09, 0.007, 1.2), AXIS, RIGHT_TARGET,
                                                 INSIDE_RADIUS_M)
        self.assertTrue(inside.hit)
        self.assertTrue(inside.inside)
        self.assertEqual(inside.start, 0.0)
        self.assertAlmostEqual(inside.end, 0.793, places=9)
        nan = gaze_on_target.forward_interval((float("nan"), 0.007, 1.2), AXIS, RIGHT_TARGET,
                                              RADIUS_M)
        self.assertFalse(nan.meets)
        self.assertFalse(nan.hit)
        for bad in (((0.0, 0.0), AXIS, RIGHT_TARGET, RADIUS_M),
                    ((0.09, 0.007, 1.2), (0.0, 0.0, 0.0), RIGHT_TARGET, RADIUS_M),
                    ((0.09, 0.007, 1.2), AXIS, RIGHT_TARGET, 0.0),
                    ((0.09, 0.007, 1.2), AXIS, RIGHT_TARGET, -1.0),
                    ((0.09, 0.007, 1.2), AXIS, RIGHT_TARGET, "0.012")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    gaze_on_target.forward_interval(*bad)


class Negatives(Base):
    """The controls that must fail, and where they must fail."""

    def test_a_target_wholly_behind_the_eye_fails_at_its_own_frame(self):
        eyes = {1: eyes_document(right_axis=AXIS), 2: eyes_document(right_axis=REVERSED)}
        root = self.lane("behind", frames=(1, 2), target=BEHIND_TARGET, eyes=eyes)
        facts, view = load(root)
        result = gaze_on_target.evaluate([(1, render()), (2, render())], facts, view,
                                         question(centre_m=list(BEHIND_TARGET)))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("wholly behind", result["reason"])
        self.assertIn("frame 1 shows", result["reason"])
        self.assertEqual(value(result, "ray_hit", 1), 0.0)
        self.assertEqual(value(result, "forward_interval_start_m", 1), 0.0)
        self.assertAlmostEqual(value(result, "forward_interval_end_m", 1), -0.395, places=9)
        self.assertEqual(value(result, "eye_inside_target", 1), 0.0)
        self.assertFalse(recorded(result, "ray_hit_distance_m", 1))
        self.assertFalse(recorded(result, "target_centre_error_px", 1))
        self.assertFalse(recorded(result, "projection_ray_residual_m", 1))
        # The marks are pixels, so they are still measured and reported: the gap the
        # corpus calls the evidence survives a centre that cannot be projected.
        self.assertEqual(value(result, "target_mark_px", 1), TARGET_MARK_PX)
        self.assertEqual(value(result, "reticle_mark_px", 1), RETICLE_MARK_PX)
        self.assertEqual(value(result, "reticle_target_offset_px", 1), 0.0)
        self.assertEqual(value(result, "reticle_centre_error_px", 1), 0.0)
        self.assertEqual([cross["fact"] for cross in result["facts_crosscheck"]],
                         ["eye_axis_Right@f1", "eye_axis_Right@f2",
                          "target_centre_eye_right@f2"])
        self.assertEqual(value(result, "ray_hit", 2), 1.0)
        self.assertAlmostEqual(value(result, "ray_hit_distance_m", 2), FIRST_HIT_M, places=9)

    def test_a_ray_that_passes_outside_the_extent_fails_on_geometry_alone(self):
        root = self.lane(target=CLEAR_MISS_TARGET)
        facts, view = load(root)
        spot = view(1, "eye_right").project(CLEAR_MISS_TARGET)[0]
        result = gaze_on_target.evaluate(
            [(1, render(target_px=spot, reticle_px=AXIS_PIXEL))], facts, view,
            question(centre_m=list(CLEAR_MISS_TARGET), tolerance_px=60.0, angle_deg=8.0))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("misses the named sphere", result["reason"])
        self.assertEqual(value(result, "ray_hit"), 0.0)
        self.assertAlmostEqual(value(result, "ray_miss_m"), 0.05, places=9)
        self.assertFalse(recorded(result, "forward_interval_start_m"))
        self.assertFalse(recorded(result, "forward_interval_end_m"))
        self.assertFalse(recorded(result, "ray_hit_distance_m"))
        self.assertLess(value(result, "reticle_target_offset_px"), 60.0)
        self.assertLess(value(result, "aim_error_deg"), 8.0)
        self.assertNotIn("px from", result["reason"])
        self.assertEqual(result["confidence"], 1.0)

    def test_a_two_axis_boundary_miss_fails_with_the_pixels_and_aim_agreeing(self):
        facts, view = load(self.lane())
        camera = view(1, "eye_right")
        origin, axis = camera.ray(AXIS_PIXEL)
        self.assertEqual(tuple(axis), AXIS)
        for centre, radius, norm_ties in (
            (TWO_AXIS_TARGET, TWO_AXIS_RADIUS_M, False),
            (ROUNDED_TANGENT_TARGET, ROUNDED_TANGENT_RADIUS_M, True),
        ):
            with self.subTest(centre=centre, radius=radius):
                dx = Fraction(centre[0]) - Fraction(origin[0])
                dz = Fraction(centre[2]) - Fraction(origin[2])
                self.assertGreater(dx**2 + dz**2, Fraction(radius)**2)
                projected = camera.project(centre)[0]
                result = gaze_on_target.evaluate(
                    [(1, render(target_px=projected))], facts, view,
                    question(centre_m=list(centre), radius_m=radius),
                )
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertIn("misses the named sphere", result["reason"])
                self.assertEqual(value(result, "ray_hit", 1), 0.0)
                self.assertFalse(recorded(result, "ray_hit_distance_m", 1))
                self.assertFalse(recorded(result, "forward_interval_start_m", 1))
                miss = row(result, "ray_miss_m", 1)
                self.assertEqual(miss["threshold"], radius)
                if norm_ties:
                    self.assertEqual(miss["value"], radius)
                else:
                    self.assertGreater(miss["value"], radius)
                self.assertEqual(value(result, "ray_miss_vs_radius", 1), 1.0)
                self.assertLess(result["confidence"], 1e-12)
                for name in ("aim_error_deg", "reticle_target_offset_px"):
                    check = row(result, name, 1)
                    self.assertLess(check["value"], check["threshold"])
                self.assertEqual(len(result["facts_crosscheck"]), 2)
                self.assertEqual(result["facts_crosscheck"][1]["projected_px"], list(projected))
                for witness in result["facts_crosscheck"]:
                    px, py = witness["projected_px"]
                    ox, oy = witness["observed_px"]
                    self.assertEqual(witness["error_px"], hypot(px - ox, py - oy))
                    self.assertLess(witness["error_px"], witness["tolerance_px"])

    def test_a_nanometre_miss_is_not_a_pass(self):
        root = self.lane()
        facts, view = load(root)
        spot = view(1, "eye_right").project(NANOMETRE_TARGET)[0]
        result = gaze_on_target.evaluate(
            [(1, render(target_px=spot, reticle_px=AXIS_PIXEL))], facts, view,
            question(centre_m=list(NANOMETRE_TARGET), radius_m=NANOMETRE_RADIUS_M))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(value(result, "ray_hit"), 0.0)
        self.assertIn("misses the named sphere", result["reason"])
        self.assertFalse(recorded(result, "ray_hit_distance_m"))
        # A six-decimal-place receipt would report this nanometre miss as zero.
        miss = value(result, "ray_miss_m")
        self.assertGreater(miss, 0.0)
        self.assertAlmostEqual(miss, 1e-9, delta=1e-12)
        self.assertGreater(miss, NANOMETRE_RADIUS_M)
        # The sentence that decides the frame must not round the miss away either.
        self.assertIn("passing 1e-09 m from its centre", result["reason"])
        self.assertNotIn("passing 0.000000 m", result["reason"])

    def test_an_overflowing_tangency_comparison_does_not_report_a_hit(self):
        root = self.lane()
        result = self.decide(root, [(1, render())],
                             question(centre_m=list(OVERFLOW_TARGET),
                                      radius_m=OVERFLOW_RADIUS_M))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertIn("misses the named sphere", result["reason"])
        self.assertEqual(value(result, "ray_hit"), 0.0)
        self.assertFalse(recorded(result, "forward_interval_start_m"))
        self.assertFalse(recorded(result, "ray_hit_distance_m"))
        self.assertFalse(recorded(result, "eye_inside_target"))
        miss = value(result, "ray_miss_m")
        self.assertGreater(miss, OVERFLOW_RADIUS_M)
        self.assertAlmostEqual(miss, OVERFLOW_MISS_M, delta=OVERFLOW_MISS_M * 1e-5)
        self.assertIn("passing 1.2e+154 m from its centre", result["reason"])
        json.dumps(result, allow_nan=False)

    def test_a_finite_miss_survives_an_unrepresentable_target_projection(self):
        root = self.lane()
        with np.errstate(over="ignore"):
            result = self.decide(root, [(1, render())], question(centre_m=[1e308, 0.40, 1.20]))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(value(result, "ray_hit", 1), 0.0)
        self.assertEqual(value(result, "ray_miss_m", 1), 1e308)
        self.assertFalse(recorded(result, "ray_hit_distance_m", 1))
        self.assertEqual([witness["fact"] for witness in result["facts_crosscheck"]],
                         ["eye_axis_Right@f1"])
        json.dumps(result, allow_nan=False)

    def test_a_moved_reticle_fails_with_the_geometric_hit_held_fixed(self):
        root = self.lane()
        aligned = self.decide(root, [(1, render())])
        moved = self.decide(root, [(1, render(reticle_px=(260.0, 242.0)))])
        self.assertEqual(moved["verdict"], "fail", moved["reason"])
        for name in ("ray_hit", "forward_interval_start_m", "forward_interval_end_m",
                     "ray_hit_distance_m", "eye_inside_target", "ray_miss_m", "aim_error_deg"):
            with self.subTest(metric=name):
                self.assertEqual(value(moved, name), value(aligned, name))
        self.assertEqual(value(moved, "reticle_target_offset_px"), 4.0)
        self.assertEqual(value(moved, "reticle_centre_error_px"), 4.0)
        self.assertEqual(value(moved, "target_centre_error_px"), 0.0)
        self.assertEqual(row(moved, "roi_px"), row(aligned, "roi_px"))
        self.assertEqual(row(moved, "reticle_mark_px")["bbox"], [240, 222, 280, 262])
        self.assertIn("observed reticle sits 4.000000 px from the observed target against"
                      " 2.0 px", moved["reason"])
        self.assertIn("(260.000000, 242.000000)", moved["reason"])
        self.assertIn("(256.000000, 242.000000)", moved["reason"])
        witnesses = moved["facts_crosscheck"]
        self.assertEqual(witnesses[0]["projected_px"], [256.0, 242.0])
        self.assertEqual(witnesses[0]["observed_px"], [260.0, 242.0])
        self.assertEqual(witnesses[0]["error_px"], 4.0)
        self.assertEqual(witnesses[1]["observed_px"], [256.0, 242.0])
        self.assertEqual(witnesses[1]["error_px"], 0.0)

    def test_adjacent_pixel_tolerances_are_preserved_in_the_receipt(self):
        root = self.lane()
        frames = [(1, render(reticle_px=(260.0, 242.0)))]
        for tolerance, verdict in ((4.0, "pass"), (nextafter(4.0, 0.0), "fail")):
            with self.subTest(tolerance=tolerance):
                result = self.decide(root, frames, question(tolerance_px=tolerance))
                result = json.loads(json.dumps(result, allow_nan=False))
                self.assertEqual(result["verdict"], verdict, result["reason"])
                self.assertEqual(value(result, "ray_hit", 1), 1.0)
                for metric, error in (("reticle_target_offset_px", 4.0),
                                      ("reticle_centre_error_px", 4.0),
                                      ("target_centre_error_px", 0.0)):
                    check = row(result, metric, 1)
                    self.assertEqual((check["value"], check["threshold"]), (error, tolerance))
                eye, target = result["facts_crosscheck"]
                self.assertEqual(eye, {
                    "fact": "eye_axis_Right@f1", "projected_px": [256.0, 242.0],
                    "observed_px": [260.0, 242.0], "error_px": 4.0, "tolerance_px": tolerance,
                })
                self.assertEqual(target["error_px"], 0.0)
                self.assertEqual(target["tolerance_px"], tolerance)
                self.assertEqual(eye["error_px"] <= eye["tolerance_px"], verdict == "pass")

    def test_the_inside_extent_does_not_excuse_the_pixel_clause(self):
        root = self.lane()
        result = self.decide(root, [(1, render(reticle_px=(260.0, 242.0)))],
                             question(radius_m=INSIDE_RADIUS_M))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(value(result, "ray_hit_distance_m"), 0.0)
        self.assertEqual(value(result, "eye_inside_target"), 1.0)
        self.assertEqual(value(result, "ray_hit"), 1.0)
        self.assertIn("4.000000 px from the observed target", result["reason"])

    def test_each_pixel_clause_is_separately_decisive(self):
        root = self.lane()
        cases = {
            "agreement": ((254.0, 242.0), (258.0, 242.0), "from the observed target",
                          ("from its projection", "from the eye axis")),
            "target": ((260.0, 242.0), (258.0, 242.0), "from its projection",
                       ("from the observed target", "from the eye axis")),
            "reticle": ((258.0, 242.0), (260.0, 242.0), "from the eye axis",
                        ("from the observed target", "from its projection")),
        }
        for label, (target_px, reticle_px, named, quiet) in cases.items():
            with self.subTest(clause=label):
                result = self.decide(root, [(1, render(target_px=target_px,
                                                      reticle_px=reticle_px))])
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertIn(named, result["reason"])
                for other in quiet:
                    self.assertNotIn(other, result["reason"])
                self.assertGreaterEqual(value(result, "ray_hit_distance_m"), 0.0)


class Unknowns(Base):
    """Every datum that cannot be observed is `unknown`, never a pass."""

    def test_a_missing_calibrated_eye_is_unknown(self):
        root = self.lane(eyes=eyes_document(drop=("Right",)))
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("calibration AUSENTE", result["reason"])
        self.assertIn("eyes[Right]", result["reason"])
        self.assertEqual([(evidence["metric"], evidence["value"], evidence["bbox"])
                          for evidence in result["evidence"]],
                         [("roi_px", 512.0 * 484.0, [0, 0, 512, 484])])

    def test_an_unobservable_reticle_is_unknown(self):
        root = self.lane()
        result = self.decide(root, [(1, render(reticle_px=None))])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("marks AUSENTE", result["reason"])
        self.assertIn(str(RETICLE_RGB), result["reason"])
        self.assertIn("tags no component of at least 4 px", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual([entry["metric"] for entry in result["evidence"]], ["roi_px"])
        self.assertEqual(row(result, "roi_px")["bbox"], ROI_WINDOW)
        self.assertEqual(value(result, "roi_px"), ROI_AREA)
        target = self.decide(root, [(1, render(target_px=None))])
        self.assertEqual(target["verdict"], "unknown", target["reason"])
        self.assertIn(str(TARGET_RGB), target["reason"])

    def test_an_unobservable_reticle_is_unknown_on_a_geometric_miss(self):
        doubled = render()
        doubled[40:44, 400:404] = RETICLE_RGB
        for label, centre in (("clear_miss", CLEAR_MISS_TARGET), ("behind", BEHIND_TARGET)):
            root = self.lane(label, target=centre)
            params = question(centre_m=list(centre))
            for frame, reason in ((render(reticle_px=None), "marks AUSENTE"),
                                  (doubled, "marks ambiguous")):
                with self.subTest(target=label, reason=reason):
                    result = self.decide(root, [(1, frame)], params)
                    self.assertEqual(result["verdict"], "unknown", result["reason"])
                    self.assertIn(reason, result["reason"])
                    self.assertIn("reticle_rgb", result["reason"])
                    self.assertEqual(result["facts_crosscheck"], [])
                    self.assertEqual([entry["metric"] for entry in result["evidence"]], ["roi_px"])
                    self.assertEqual(row(result, "roi_px")["bbox"], ROI_WINDOW)
                    self.assertEqual(value(result, "roi_px"), ROI_AREA)

    def test_a_mark_floor_is_per_component_and_an_ambiguity_is_named(self):
        root = self.lane()
        specked = render()
        specked[30, 400] = TARGET_RGB
        speck = self.decide(root, [(1, specked)])
        self.assertEqual(speck["verdict"], "pass", speck["reason"])
        self.assertEqual(value(speck, "target_mark_px"), TARGET_MARK_PX)
        self.assertEqual(value(speck, "reticle_mark_px"), RETICLE_MARK_PX)
        two = ambiguous()
        doubled = self.decide(root, [(1, two)])
        self.assertEqual(doubled["verdict"], "unknown", doubled["reason"])
        self.assertIn("marks ambiguous", doubled["reason"])
        self.assertIn("tags 2 components of at least 4 px", doubled["reason"])
        self.assertEqual(doubled["facts_crosscheck"], [])
        self.assertEqual([entry["metric"] for entry in doubled["evidence"]], ["roi_px"])
        self.assertEqual(row(doubled, "roi_px")["bbox"], ROI_WINDOW)
        self.assertEqual(value(doubled, "roi_px"), ROI_AREA)

    def test_an_absent_pixel_tolerance_is_unknown(self):
        root = self.lane()
        params = question()
        params.pop("tolerance_px")
        result = self.decide(root, [(1, render())], params)
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("tolerance_px AUSENTE", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual([evidence["metric"] for evidence in result["evidence"]], ["roi_px"])
        self.assertEqual(result["facts_crosscheck"], [])
        nested = {"id": "gaze_on_target",
                  "params": {key: value for key, value in question().items()
                             if key in ("eye_side", "target_name", "centre_m", "radius_m",
                                        "reticle_rgb", "target_rgb", "angle_deg")}}
        self.assertEqual(self.decide(root, [(1, render())], nested)["verdict"], "unknown")
        self.assertIn("tolerance_px AUSENTE",
                      self.decide(root, [(1, render())], nested)["reason"])
        # Stating it again is what makes the same frame decidable.
        self.assertEqual(self.decide(root, [(1, render())], question())["verdict"], "pass")

    def test_a_stale_pose_is_unknown_whatever_the_aim_band(self):
        stale = write_lane(self.tmp / "stale_band", eyes=eyes_document(right_axis=AXIS),
                           poses={"Right": (nodal(RIGHT_POSITION, turned(3.0)), turned(3.0))})
        for band in (1.0, 8.0):
            with self.subTest(angle_deg=band):
                result = self.decide(stale, [(1, render())], question(angle_deg=band))
                self.assertEqual(result["verdict"], "unknown", result["reason"])
                self.assertIn("calibration inconsistent", result["reason"])
                self.assertIn("3.000000 deg from axis_world", result["reason"])
                self.assertIn(f"against {gaze_on_target.POSE_M} m and"
                              f" {gaze_on_target.POSE_TILT_DEG} deg", result["reason"])
        # The wide band is not what refuses the frame: an eye whose pose and facts
        # agree is decided under the same 8 deg band.
        agreeing = self.turned_lane("agreeing", 3.0)
        facts, view = load(agreeing)
        spot = view(1, "eye_right").project(RIGHT_TARGET)[0]
        wide = gaze_on_target.evaluate(
            [(1, render(target_px=spot, reticle_px=spot))], facts, view,
            question(angle_deg=8.0, radius_m=0.080, tolerance_px=60.0))
        self.assertEqual(wide["verdict"], "pass", wide["reason"])
        self.assertGreater(value(wide, "aim_error_deg"), 2.9)

    def test_unrepresentable_geometry_is_refused_rather_than_emitted(self):
        root = self.lane()
        result = self.decide(root, [(1, render())], question(centre_m=[1.3e308, 1.3e308, 1.20]))
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("no sightline direction", result["reason"])
        with self.assertRaisesRegex(ValueError, "origin and centre"):
            gaze_on_target.forward_interval((1e308, 0.0, 0.0), (1.0, 0.0, 0.0),
                                            (-1e308, 0.0, 0.0), RADIUS_M)
        with self.assertRaisesRegex(ValueError, "forward interval endpoints"):
            gaze_on_target.forward_interval((0.0, 0.0, 0.0), AXIS, (0.0, 1e308, 0.0), 1e308)

    def test_a_hit_whose_centre_cannot_be_observed_is_unknown(self):
        root = self.lane()
        result = self.decide(root, [(1, render())],
                             question(centre_m=[-4.0, 0.40, 1.20], radius_m=5.0))
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("outside_crop", result["reason"])
        self.assertIn("named target centre", result["reason"])

    def test_unresolved_and_inconsistent_views_are_unknown(self):
        unresolved = self.lane("unresolved", status="unresolved")
        result = self.decide(unresolved, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("view(1, 'eye_right') is unresolved", result["reason"])
        gate = self.lane("gate", raster=(256, 242))
        mismatched = self.decide(gate, [(1, render())])
        self.assertEqual(mismatched["verdict"], "unknown", mismatched["reason"])
        self.assertIn("reports pixels in a 256x242 gate but the frame is 512x484",
                      mismatched["reason"])
        stale = write_lane(self.tmp / "stale", eyes=eyes_document(right_axis=AXIS),
                           poses={"Right": (nodal(RIGHT_POSITION, turned(3.0)), turned(3.0))})
        turned_away = self.decide(stale, [(1, render())])
        self.assertEqual(turned_away["verdict"], "unknown", turned_away["reason"])
        self.assertIn("calibration inconsistent", turned_away["reason"])
        self.assertIn("3.000000 deg from axis_world", turned_away["reason"])
        flat = self.lane("flat", poses={"Right": (RIGHT_POSITION, AXIS)})
        dropped = self.decide(flat, [(1, render())])
        self.assertEqual(dropped["verdict"], "unknown", dropped["reason"])
        self.assertIn("0.007000 m from position_m", dropped["reason"])

    def test_no_frames_and_absent_extent_are_unknown(self):
        root = self.lane()
        result = self.decide(root, [])
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual([(evidence["metric"], evidence["value"], evidence["bbox"])
                          for evidence in result["evidence"]], [("roi_px", 0.0, [0, 0, 0, 0])])
        for absent in ({"radius_m": None}, {"centre_m": None}):
            with self.subTest(absent=absent):
                missing = self.decide(root, [(1, render())], question(**absent))
                self.assertEqual(missing["verdict"], "unknown", missing["reason"])
                self.assertIn("AUSENTE", missing["reason"])
                self.assertIn("no extent", missing["reason"])
        named = self.decide(root, [(1, render())], question(target_name=None))
        self.assertEqual(named["verdict"], "unknown")
        self.assertIn("target_name AUSENTE", named["reason"])

    def test_a_frame_without_a_decidable_eye_is_never_a_pass(self):
        root = self.lane(frames=(1, 2))
        document = json.loads((root / "facts" / "0002.json").read_text())
        document.pop("eyes")
        (root / "facts" / "0002.json").write_text(json.dumps(document))
        result = self.decide(root, [(1, render()), (2, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual({evidence["frame"] for evidence in result["evidence"]}, {1, 2})


class Live(Base):
    """The live path is refused by literal, never answered with a fake pass."""

    def test_live_paths_are_refused(self):
        self.assertIsNone(gaze_on_target.refuse_live(gaze_on_target.OFFLINE_SEAT))
        for seat in ("vision_pool", "capsule_capture", "cross_family_model", "network_read"):
            with self.subTest(seat=seat):
                refusal = gaze_on_target.refuse_live(seat)
                self.assertEqual(sorted(refusal), ["literal", "seat"])
                self.assertEqual(refusal["seat"], seat)
                self.assertEqual(refusal["literal"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(gaze_on_target.refuse_live(gaze_on_target.OFFLINE_SEAT, "full"),
                         {"seat": gaze_on_target.OFFLINE_SEAT,
                          "literal": "LIVE_EXECUTION_PARKED"})
        for seat in (None, "", 7):
            with self.subTest(seat=seat):
                with self.assertRaises(ValueError):
                    gaze_on_target.refuse_live(seat)


class Mutants(Base):
    """Every surviving mutant of the check must change a decision recorded here."""

    CASES = (
        ("the entry clamp removed", "    start = max(0.0, entry)", "    start = entry"),
        ("tangency read as a miss", "    hit = exit_ >= start", "    hit = exit_ > start"),
        ("the empty forward interval accepted", "    if not interval.hit:", "    if False:"),
        ("relative tangency slack restored",
         "    if miss_vs_radius > 0:",
         "    margin_sq = max(0, margin_sq)\n"
         "    if miss - extent > 1e-12 * max(extent, miss):"),
        ("the tangency compared after squaring floats",
         "    if miss_vs_radius > 0:",
         "    margin_sq = max(0, margin_sq)\n    if miss * miss > extent * extent:"),
        ("rounded two-axis distance decides tangency",
         "    if miss_vs_radius > 0:",
         "    margin_sq = max(0, margin_sq)\n    if miss > extent:"),
        ("the evidence operands rounded for display",
         '            "value": value, "threshold": threshold, "image": ""}',
         '            "value": float(f"{value:.6g}"), '
         '"threshold": float(f"{threshold:.6g}"), "image": ""}'),
        ("the crosscheck tolerance rounded for display",
         '            "error_px": error, "tolerance_px": tolerance}',
         '            "error_px": error, "tolerance_px": float(f"{tolerance:.6g}")}'),
        ("the large half-chord square converted before scaling",
         "    half = _scaled_sqrt(margin_sq)", "    half = sqrt(float(margin_sq))"),
        ("the perpendicular cancelled away",
         "    perpendicular = tuple(offset[index] - along * direction[index] for index in"
         " range(3))", "    perpendicular = offset"),
        ("the aim band used as the pose tolerance",
         "    if gap > POSE_M or tilt > POSE_TILT_DEG:",
         "    if gap > POSE_M or tilt > question.angle_deg:"),
        ("the absent pixel tolerance defaulted",
         "    tolerance = _value(params, \"tolerance_px\")\n"
         "    if tolerance is None:\n"
         "        return None, (\"tolerance_px AUSENTE, so no limit bounds the pixel agreement;"
         " the\"\n"
         "                      \" tolerance is the caller's and has no corpus value\"\n"
         "                      \" (CTX_RV_methods.md:95)\")\n"
         "    tolerance = _param_positive(tolerance, \"tolerance_px\")",
         "    tolerance = _suspect_tolerance(params)"),
         ("the search ROI narrowed to a component bbox",
          '        _row(number, window, "roi_px", _area(window), 1.0),',
          '        _row(number, pixels.reticle.bbox, "roi_px", _area(pixels.reticle.bbox), 1.0),'),
         ("the pixel agreement removed", "    if pixels.offset > tolerance:",
          "    if False:"),
        ("the target projection removed", "        if pixels.target_error > tolerance:",
         "        if False:"),
         ("the reticle projection removed", "    if pixels.reticle_error > tolerance:",
          "    if False:"),
        ("the aim clause removed", "    if angle > question.angle_deg:", "    if False:"),
        ("the nodal offset dropped", "NODAL_OFFSET_M = 0.007", "NODAL_OFFSET_M = 0.0"),
        ("the gate binding removed", "    if declared != (width, height):", "    if False:"),
        ("the unobservable centre excused", "    if interval.hit and absence is not None:",
         "    if absence is not None and False:"),
        ("every frame passed",
         "    verdict = \"unknown\"\n    if any(item.verdict == \"fail\" for item in observed):"
         "\n        verdict = \"fail\"",
         "    verdict = \"pass\"\n    if False:\n        verdict = \"fail\""),
    )

    REVIEW_CONTRASTS = {
        "rounded two-axis distance decides tangency": "two_axis_rounded_tangent",
        "the evidence operands rounded for display": "moved_just_outside_tolerance",
        "the crosscheck tolerance rounded for display": "moved_just_outside_tolerance",
        "the large half-chord square converted before scaling": "large_inside",
    }

    #: The defaulting helper the tolerance mutant needs, appended to its source.
    SUSPECT = ("\n\ndef _suspect_tolerance(params):\n"
               "    return _limit(params, \"tolerance_px\", 2.0)\n")

    def setUp(self):
        super().setUp()
        self.lanes = {
            "aligned": self.lane("aligned"),
            "tangent": self.lane("tangent", target=TANGENT_TARGET),
            "behind": write_lane(self.tmp / "behind", frames=(1, 2), target=BEHIND_TARGET,
                                 eyes={1: eyes_document(right_axis=AXIS),
                                       2: eyes_document(right_axis=REVERSED)}),
            "miss": self.lane("miss", target=CLEAR_MISS_TARGET),
            "blind": self.lane("blind", eyes=eyes_document(drop=("Right",))),
            "gate": self.lane("gate", raster=(256, 242)),
            "stale": write_lane(self.tmp / "stale", eyes=eyes_document(right_axis=AXIS),
                                poses={"Right": (nodal(RIGHT_POSITION, turned(3.0)),
                                                 turned(3.0))}),
            "aimed": self.turned_lane("aimed", 6.0),
        }
        self.scenarios = self.build_scenarios()

    def build_scenarios(self):
        """Return the labelled controls every mutant is measured against."""
        tangent = load(self.lanes["tangent"])[1](1, "eye_right").project(TANGENT_TARGET)[0]
        spot = load(self.lanes["miss"])[1](1, "eye_right").project(CLEAR_MISS_TARGET)[0]
        aim = load(self.lanes["aimed"])[1](1, "eye_right").project(RIGHT_TARGET)[0]
        nanometre = load(self.lanes["aligned"])[1](1, "eye_right").project(NANOMETRE_TARGET)[0]
        aligned_camera = load(self.lanes["aligned"])[1](1, "eye_right")
        boundary = aligned_camera.project(ROUNDED_TANGENT_TARGET)[0]
        untolerated = question()
        untolerated.pop("tolerance_px")
        return (
            ("outside", self.lanes["aligned"], [(1, render())], None),
            ("inside", self.lanes["aligned"], [(1, render())],
             question(radius_m=INSIDE_RADIUS_M)),
            ("large_inside", self.lanes["aligned"], [(1, render())],
             question(radius_m=LARGE_INSIDE_RADIUS_M)),
            ("tangent", self.lanes["tangent"],
             [(1, render(target_px=tangent, reticle_px=AXIS_PIXEL))],
             question(centre_m=list(TANGENT_TARGET), radius_m=TANGENT_MISS_M,
                      tolerance_px=20.0, angle_deg=3.0)),
            ("near_miss", self.lanes["tangent"],
             [(1, render(target_px=tangent, reticle_px=AXIS_PIXEL))],
             question(centre_m=list(TANGENT_TARGET), radius_m=NEAR_MISS_RADIUS_M,
                      tolerance_px=20.0, angle_deg=3.0)),
            ("nanometre", self.lanes["aligned"],
             [(1, render(target_px=nanometre, reticle_px=AXIS_PIXEL))],
             question(centre_m=list(NANOMETRE_TARGET), radius_m=NANOMETRE_RADIUS_M)),
            ("two_axis_rounded_tangent", self.lanes["aligned"], [(1, render(target_px=boundary))],
             question(centre_m=list(ROUNDED_TANGENT_TARGET), radius_m=ROUNDED_TANGENT_RADIUS_M)),
            ("overflow", self.lanes["aligned"], [(1, render())],
             question(centre_m=list(OVERFLOW_TARGET), radius_m=OVERFLOW_RADIUS_M)),
            ("ambiguous", self.lanes["aligned"], [(1, ambiguous())], None),
            ("untolerated", self.lanes["aligned"], [(1, render())], untolerated),
            ("stale_wide", self.lanes["stale"], [(1, render())], question(angle_deg=8.0)),
            ("behind", self.lanes["behind"], [(1, render()), (2, render())],
             question(centre_m=list(BEHIND_TARGET))),
            ("outside_miss", self.lanes["miss"],
             [(1, render(target_px=spot, reticle_px=AXIS_PIXEL))],
             question(centre_m=list(CLEAR_MISS_TARGET), tolerance_px=60.0, angle_deg=8.0)),
            ("moved", self.lanes["aligned"], [(1, render(reticle_px=(260.0, 242.0)))], None),
            ("moved_just_outside_tolerance", self.lanes["aligned"],
             [(1, render(reticle_px=(260.0, 242.0)))], question(tolerance_px=nextafter(4.0, 0.0))),
            ("apart", self.lanes["aligned"],
             [(1, render(target_px=(254.0, 242.0), reticle_px=(258.0, 242.0)))], None),
            ("target_off", self.lanes["aligned"],
             [(1, render(target_px=(260.0, 242.0), reticle_px=(258.0, 242.0)))], None),
            ("reticle_off", self.lanes["aligned"],
             [(1, render(target_px=(258.0, 242.0), reticle_px=(260.0, 242.0)))], None),
            ("hidden", self.lanes["aligned"], [(1, render(reticle_px=None))], None),
            ("blind", self.lanes["blind"], [(1, render())], None),
            ("stale", self.lanes["stale"], [(1, render())], None),
            ("gate", self.lanes["gate"], [(1, render())], None),
            ("offgate", self.lanes["aligned"], [(1, render())],
             question(centre_m=[-4.0, 0.40, 1.20], radius_m=5.0)),
            ("aimed", self.lanes["aimed"],
             [(1, render(target_px=aim, reticle_px=aim))],
             question(radius_m=0.080, tolerance_px=60.0)),
        )

    def module_from(self, source, name):
        """Write one source and import it as a throwaway module."""
        path = self.tmp / f"{name}.py"
        path.write_text(source)
        spec = importlib.util.spec_from_file_location(f"_rv_forward_ray_{name}", str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def decisions(self, module):
        """Return every scenario's comparable decision from one module.

        A mutant that raises instead of deciding is killed by definition, so the
        exception is recorded as that mutant's decision rather than escaping.
        """
        out = []
        for label, root, frames, params in self.scenarios:
            facts, view = load(root)
            try:
                result = module.evaluate(frames, facts, view, question() if params is None
                                         else params)
            except Exception as error:  # a mutant that cannot decide is not a survivor
                out.append((label, "crash", f"{type(error).__name__}: {error}", (), ()))
                continue
            out.append((label, result["verdict"], result["reason"],
                        tuple((row["frame"], row["metric"], row["value"], row["threshold"],
                               tuple(row["bbox"])) for row in result["evidence"]),
                        tuple(tuple(sorted(row.items())) for row in result["facts_crosscheck"])))
        return out

    def test_the_mutation_controls_are_not_vacuous(self):
        source = Path(gaze_on_target.__file__).read_text()
        stretch = source + self.SUSPECT
        baseline = self.decisions(self.module_from(stretch, "baseline"))
        verdicts = {label: verdict for label, verdict, *_ in baseline}
        self.assertNotIn("crash", verdicts.values())
        self.assertEqual(verdicts, {"outside": "pass", "inside": "pass", "tangent": "pass",
                                    "large_inside": "pass", "near_miss": "fail",
                                    "two_axis_rounded_tangent": "fail",
                                    "nanometre": "fail", "overflow": "fail",
                                    "behind": "fail", "outside_miss": "fail", "moved": "fail",
                                    "moved_just_outside_tolerance": "fail",
                                    "apart": "fail", "target_off": "fail",
                                    "reticle_off": "fail", "aimed": "fail",
                                    "ambiguous": "unknown", "untolerated": "unknown",
                                    "hidden": "unknown",
                                    "blind": "unknown", "stale": "unknown",
                                    "stale_wide": "unknown", "gate": "unknown",
                                    "offgate": "unknown"})
        for index, (label, old, new) in enumerate(self.CASES):
            with self.subTest(mutant=label):
                self.assertEqual(stretch.count(old), 1, f"{label} is not a unique site")
                mutant = self.module_from(stretch.replace(old, new), f"mutant{index}")
                decisions = self.decisions(mutant)
                control = self.REVIEW_CONTRASTS.get(label)
                if control is not None:
                    original = next(item for item in baseline if item[0] == control)
                    changed = next(item for item in decisions if item[0] == control)
                    self.assertNotEqual(original, changed, f"mutant {label} survived {control}")
                else:
                    self.assertNotEqual(decisions, baseline, f"mutant {label} changed no decision")


if __name__ == "__main__":
    unittest.main()
