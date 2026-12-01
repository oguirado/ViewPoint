# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixture tests for the `gaze_on_target` quick-level check.

The rig is owned and synthetic, and it reuses the cited eye panel rather than a
studio lane: a 512x484 gate (CTX_RV_inputs3d.md:222) at 30 mm, sensor 36x24,
near 0.008/far 100, mounted at the cited 7 mm nodal offset
(CTX_RV_inputs3d.md:205-218).  The right eye sits at (0.09, 0.0, 1.20) with
`axis_world` (0, 1, 0), so the panel centre is (256.000, 242.000) exactly; the
named sphere sits 0.393 m ahead on that axis, at centre (0.09, 0.40, 1.20) and
0.012 m radius, so the first hit is 0.381 m.

Every frame is drawn here.  The target mark is a 6 px disc and the reticle a
40x40 hollow square of 2 px, both tagged by colour and disjoint, so the two
pixel witnesses are measured from the pixels alone rather than taken from the
projection they are compared with.  Drawn at exactly (256.000, 242.000) they
measure 112 px and 304 px with centroids that land on the pixel corner, which is
why every equality below is exact rather than approximate.

Nothing here reads, imports or renders a lane on disk: the recorded poses are
serialized in the `to_record` shape (CTX_RV_inputs3d.md:197) and read back
through the accepted input adapter, which is the only view surface the check
consumes.
"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

from review.gaze import gaze_on_target
from review.inputs import adapter, recorded_view

VIEW_MODULE = Path(recorded_view.__file__).resolve()

PANEL = (512, 484)
LENS_MM = 30.0
NEAR_M = 0.008
FAR_M = 100.0
RIGHT_POSITION = (0.09, 0.0, 1.20)
LEFT_POSITION = (-0.07, 0.0, 1.20)
AXIS = (0.0, 1.0, 0.0)
RIGHT_TARGET = (0.09, 0.40, 1.20)
LEFT_TARGET = (-0.07, 0.40, 1.20)
RADIUS_M = 0.012
AXIS_PIXEL = (256.0, 242.0)
FIRST_HIT_M = 0.381
DEPTH_M = 0.393

TARGET_RGB = (200, 40, 40)
RETICLE_RGB = (40, 200, 240)
TARGET_RADIUS_PX = 6.0
RETICLE_HALF_PX = 20.0
RETICLE_THICKNESS_PX = 2.0

RIGHT_VIEW = "U2 | Right eye POV"
LEFT_VIEW = "U2 | Left eye POV"
CAMERA = "CINE B \u00b7 Approach"

CONTRACT_ROOTS = (
    Path("/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124"
         "/replan-1126/factory1128/review_ctx/REA_REVIEW_CONTRACT.md"),
    Path("/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124"
         "/replan-1126/factory1128/REA_REVIEW_CONTRACT.md"),
)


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


def axis_point(axis, distance=DEPTH_M):
    """The world point `distance` along `axis` from the right eye's nodal point."""
    origin = nodal(RIGHT_POSITION, axis)
    return tuple(origin[index] + distance * float(axis[index]) for index in range(3))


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


def write_lane(root, *, frames=(1,), target=RIGHT_TARGET, eyes=None, poses=None,
               raster=PANEL, status="resolved"):
    """Write facts/NNNN.json and snapshots.jsonl for one synthetic lane."""
    root = Path(root)
    (root / "facts").mkdir(parents=True)
    eyes = eyes_document() if eyes is None else eyes
    for frame in frames:
        (root / "facts" / f"{frame:04d}.json").write_text(
            json.dumps(facts_document(frame, target, eyes)))
    names = {"Right": RIGHT_VIEW, "Left": LEFT_VIEW}
    rows = []
    for frame in frames:
        views = {}
        for side, name in names.items():
            if side not in eyes:
                continue
            if poses and side in poses:
                origin, forward = poses[side]
            else:
                origin, forward = nodal(eyes[side]["position_m"], eyes[side]["axis_world"]), \
                    eyes[side]["axis_world"]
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


def split_reticle():
    """One panel carrying two reticle frames, which is an ambiguous tag."""
    picture = render(reticle_px=None)
    rows, columns = np.mgrid[0:PANEL[1], 0:PANEL[0]]
    for centre in ((216.0, 242.0), (296.0, 242.0)):
        band = np.maximum(np.abs(columns + 0.5 - centre[0]), np.abs(rows + 0.5 - centre[1]))
        picture[(band > RETICLE_HALF_PX - RETICLE_THICKNESS_PX)
                & (band < RETICLE_HALF_PX)] = RETICLE_RGB
    return picture


def question(**overrides):
    """One `gaze_on_target` question, with every parameter the check reads stated."""
    params = {"id": "gaze_on_target", "kind": "gaze_on_target", "eye_side": "Right",
              "target_name": "play_cap", "centre_m": list(RIGHT_TARGET),
              "radius_m": RADIUS_M, "reticle_rgb": list(RETICLE_RGB),
              "target_rgb": list(TARGET_RGB), "tolerance_px": 2.0, "angle_deg": 1.0}
    params.update(overrides)
    return params


def metric(result, name):
    """Return the one evidence value carrying `name`."""
    values = [row["value"] for row in result["evidence"] if row["metric"] == name]
    if len(values) != 1:
        raise AssertionError(f"{name} appears {len(values)} times in {result['evidence']}")
    return values[0]


def contract_path():
    """Return the review contract this check is written against, or None."""
    named = os.environ.get("REA_REVIEW_CONTRACT")
    candidates = ([Path(named)] if named else []) + list(CONTRACT_ROOTS)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def scan_keys(text, start):
    """Return the top-level keys of the brace-balanced object at `start`, and its end."""
    depth = 0
    quoted = False
    escaped = False
    token = ""
    keys = []
    cursor = start
    while cursor < len(text):
        character = text[cursor]
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
                if depth == 1 and text[cursor + 1:cursor + 2] == ":":
                    keys.append(token)
            else:
                token += character
        elif character == '"':
            quoted = True
            token = ""
        elif character in "{[":
            depth += 1
        elif character in "}]":
            depth -= 1
            if depth == 0:
                return keys, cursor + 1
        cursor += 1
    raise AssertionError("the contract object is not brace-balanced")


def object_start(text, head):
    """Return the index of the `{` that opens the object introduced by `head`."""
    return text.index(head) + len(head) - 1


class Base(unittest.TestCase):
    """One temporary root per test; every lane is written inside it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rv-gaze-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def lane(self, name="lane", **kwargs):
        return write_lane(self.tmp / name, **kwargs)

    def turned_lane(self, name, degrees, **kwargs):
        """A lane whose right eye really is turned, with its facts saying so."""
        axis = turned(degrees)
        root = write_lane(self.tmp / name, target=kwargs.pop("target", RIGHT_TARGET),
                          eyes=eyes_document(right_axis=axis),
                          poses={"Right": (nodal(RIGHT_POSITION, axis), axis)}, **kwargs)
        return root, axis

    def decide(self, root, frames, params=None):
        facts, view = load(root)
        return gaze_on_target.evaluate(frames, facts, view, question() if params is None else params)


class Oracles(Base):
    def test_aligned_geometry_and_marks_pass(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(result["id"], "gaze_on_target")
        self.assertEqual(result["confidence"], 1.0)
        self.assertAlmostEqual(metric(result, "ray_hit_distance_m"), FIRST_HIT_M, places=9)
        self.assertEqual(metric(result, "ray_miss_m"), 0.0)
        self.assertEqual(metric(result, "aim_error_deg"), 0.0)
        self.assertEqual(metric(result, "reticle_target_offset_px"), 0.0)
        self.assertEqual(metric(result, "target_centre_error_px"), 0.0)
        self.assertEqual(metric(result, "reticle_centre_error_px"), 0.0)
        self.assertEqual(metric(result, "projection_ray_residual_m"), 0.0)
        self.assertEqual(metric(result, "target_mark_px"), 112.0)
        self.assertEqual(metric(result, "reticle_mark_px"), 304.0)
        self.assertEqual([row["fact"] for row in result["facts_crosscheck"]],
                         ["eye_axis_Right@f1", "target_centre_eye_right@f1"])
        for row in result["facts_crosscheck"]:
            self.assertEqual(row["projected_px"], [256.0, 242.0])
            self.assertEqual(row["observed_px"], [256.0, 242.0])
            self.assertEqual(row["error_px"], 0.0)
            self.assertEqual(row["tolerance_px"], 2.0)
        for row in result["evidence"]:
            self.assertEqual(row["image"], "")
        self.assertIn("stands on play_cap", result["reason"])
        self.assertIn("0.381000 m", result["reason"])

    def test_the_first_hit_is_the_named_extent(self):
        root = self.lane()
        result = self.decide(root, [(1, render())])
        # 0.393 m ahead of the nodal point, less the stated 0.012 m radius.
        self.assertAlmostEqual(metric(result, "ray_hit_distance_m"), DEPTH_M - RADIUS_M, places=9)
        wider = self.decide(root, [(1, render())], question(radius_m=0.050))
        self.assertAlmostEqual(metric(wider, "ray_hit_distance_m"), DEPTH_M - 0.050, places=9)
        self.assertAlmostEqual(metric(wider, "ray_miss_m"), 0.0, places=9)
        # A near-tangent entry keeps its own distance instead of falling into the
        # zero clamp that a hit containing the origin uses.
        grazing = self.decide(root, [(1, render())], question(radius_m=0.390))
        self.assertEqual(grazing["verdict"], "pass", grazing["reason"])
        self.assertAlmostEqual(metric(grazing, "ray_hit_distance_m"), DEPTH_M - 0.390, places=9)
        self.assertGreater(metric(grazing, "ray_hit_distance_m"), 0.0)

    def test_extent_that_contains_the_eye_origin_is_a_hit_at_zero_distance(self):
        # The nodal point stands 0.393 m from the named centre, so a 0.5 m radius
        # contains it: the entry distance is zero, a certain hit.  A signed entry
        # distance would be -0.107 m here and any `distance < 0` test a miss.
        self.assertLess(DEPTH_M, 0.5)
        root = self.lane()
        result = self.decide(root, [(1, render())], question(radius_m=0.5))
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(metric(result, "ray_hit_distance_m"), 0.0)
        self.assertGreaterEqual(metric(result, "ray_hit_distance_m"), 0.0)
        self.assertEqual(metric(result, "ray_miss_m"), 0.0)
        self.assertEqual(metric(result, "aim_error_deg"), 0.0)
        self.assertNotIn("misses", result["reason"])
        self.assertIn("first hits at 0.000000 m", result["reason"])
        self.assertEqual(result["confidence"], 1.0)
        wider = self.decide(root, [(1, render())], question(radius_m=2.0))
        self.assertEqual(wider["verdict"], "pass", wider["reason"])
        self.assertEqual(metric(wider, "ray_hit_distance_m"), 0.0)
        self.assertEqual(metric(wider, "ray_miss_m"), 0.0)
        self.assertNotIn("misses", wider["reason"])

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

    def test_attribute_style_projection_is_refused(self):
        root = self.lane()
        facts, _ = load(root)
        record = json.loads((root / "snapshots.jsonl").read_text()
                           .splitlines()[0])["views"][RIGHT_VIEW]

        class Attributed:
            """A pose answering in attributes: the shape that made the last attempt inert."""

            status = "resolved"

            def __init__(self):
                self.raster = adapter.Raster(*PANEL)
                self.world_from_camera = np.array(record["world_from_camera"],
                                                  dtype=float).reshape(4, 4)

            def project(self, world):
                pixel, depth, state = adapter.View.from_record(record).project(world)
                return SimpleNamespace(pixel=pixel, depth_m=depth, status=state)

            def ray(self, pixel):
                return adapter.View.from_record(record).ray(pixel)

        result = gaze_on_target.evaluate([(1, render())], facts,
                                         lambda number, name: Attributed(), question())
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("frozen (pixel, depth_m, status) tuple", result["reason"])

    def test_eye_left_reads_the_left_view(self):
        root = self.lane(target=LEFT_TARGET)
        facts, view = load(root)
        asked = []

        def recorded(number, name):
            asked.append(name)
            return view(number, name)

        params = question(eye_side="Left", centre_m=list(LEFT_TARGET))
        result = gaze_on_target.evaluate([(1, render())], facts, recorded, params)
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(asked, ["eye_left"])
        self.assertEqual([row["fact"] for row in result["facts_crosscheck"]],
                         ["eye_axis_Left@f1", "target_centre_eye_left@f1"])
        self.assertIn("Left eye axis stands on", result["reason"])

    def test_frames_are_conjoined(self):
        root = self.lane(frames=(1, 2))
        passing = self.decide(root, [(1, render()), (2, render())])
        self.assertEqual(passing["verdict"], "pass")
        self.assertEqual({row["frame"] for row in passing["evidence"]}, {1, 2})
        moved = render(reticle_px=(260.0, 242.0))
        failing = self.decide(root, [(1, render()), (2, moved)])
        self.assertEqual(failing["verdict"], "fail")
        self.assertEqual(len(failing["evidence"]), 18)
        self.assertEqual(len(failing["facts_crosscheck"]), 4)
        self.assertEqual([row["fact"] for row in failing["facts_crosscheck"]],
                         ["eye_axis_Right@f1", "target_centre_eye_right@f1",
                          "eye_axis_Right@f2", "target_centre_eye_right@f2"])
        self.assertEqual(self.decide(root, [(2, moved), (1, render())])["verdict"], "fail")

    def test_confidence_tracks_the_tightest_tolerance(self):
        root = self.lane()
        near = self.decide(root, [(1, render(reticle_px=(256.5, 242.0)))])
        self.assertEqual(near["verdict"], "pass", near["reason"])
        self.assertAlmostEqual(metric(near, "reticle_target_offset_px"), 0.5, places=9)
        self.assertAlmostEqual(near["confidence"], 0.75, places=9)
        far = self.decide(root, [(1, render(reticle_px=(260.0, 242.0)))])
        self.assertEqual(far["verdict"], "fail")
        self.assertAlmostEqual(far["confidence"], 1.0, places=9)

    def test_every_tolerance_is_echoed(self):
        root = self.lane()
        tight = self.decide(root, [(1, render(reticle_px=(260.0, 242.0)))],
                            question(tolerance_px=3.05, angle_deg=0.25))
        self.assertEqual(tight["verdict"], "fail")
        self.assertEqual(metric(tight, "reticle_target_offset_px"), 4.0)
        self.assertEqual(metric(tight, "target_centre_error_px"), 0.0)
        thresholds = {row["metric"]: row["threshold"] for row in tight["evidence"]}
        self.assertEqual(thresholds["reticle_target_offset_px"], 3.05)
        self.assertEqual(thresholds["aim_error_deg"], 0.25)
        self.assertEqual(thresholds["ray_miss_m"], RADIUS_M)
        for row in tight["facts_crosscheck"]:
            self.assertEqual(row["tolerance_px"], 3.05)

    def test_missing_tolerances_are_unknown(self):
        root = self.lane()
        frames = [(1, render())]
        for key in ("tolerance_px", "angle_deg"):
            absent = question()
            del absent[key]
            for params in (absent, question(**{key: None})):
                with self.subTest(key=key, present=key in params):
                    result = self.decide(root, frames, params)
                    self.assertEqual(result["verdict"], "unknown", result["reason"])
                    self.assertIn(f"{key} AUSENTE", result["reason"])
                    self.assertEqual(result["facts_crosscheck"], [])
                    self.assertEqual([row["metric"] for row in result["evidence"]], ["roi_px"])

    def test_contract_keys_are_the_review_contract(self):
        path = contract_path()
        if path is None:
            self.fail(f"the review contract is absent; searched {CONTRACT_ROOTS} and "
                      f"$REA_REVIEW_CONTRACT")
        cited = path.read_text(encoding="utf-8")
        start = cited.index('{"schema":"rea.review.result.v0"')
        top, end = scan_keys(cited, start)
        self.assertEqual(sorted(top), ["inputs", "level", "receipt", "refusals", "results",
                                       "schema", "tools", "verdict"])
        block = cited[start:end]
        row_start = object_start(block, '"results":[{')
        row_keys, row_end = scan_keys(block, row_start)
        row_text = block[row_start:row_end]
        evidence_keys, _ = scan_keys(row_text, object_start(row_text, '"evidence":[{'))
        cross_keys, _ = scan_keys(row_text, object_start(row_text, '"facts_crosscheck":[{'))
        verdicts = row_text.split('"verdict":"', 1)[1].split('"', 1)[0].split("|")
        self.assertEqual(verdicts, ["pass", "fail", "unknown"])
        result = self.decide(self.lane(), [(1, render())])
        self.assertEqual(sorted(result), sorted(row_keys))
        self.assertEqual(sorted(result["evidence"][0]), sorted(evidence_keys))
        self.assertEqual(sorted(result["facts_crosscheck"][0]), sorted(cross_keys))
        self.assertIn(result["verdict"], verdicts)
        refused = self.decide(self.lane("absent"), [(1, render())], question(radius_m=None))
        self.assertEqual(refused["verdict"], "unknown")
        self.assertIn(refused["verdict"], verdicts)


class Negatives(Base):
    def test_moved_reticle_alone_fails_with_both_witnesses(self):
        root = self.lane()
        result = self.decide(root, [(1, render(reticle_px=(260.0, 242.0)))])
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(metric(result, "reticle_target_offset_px"), 4.0)
        self.assertEqual(metric(result, "ray_hit_distance_m"), FIRST_HIT_M)
        self.assertEqual(metric(result, "ray_miss_m"), 0.0)
        self.assertEqual(metric(result, "aim_error_deg"), 0.0)
        self.assertTrue(result["reason"].startswith(
            "the Right eye gaze check for play_cap failed: frame 1 shows "))
        self.assertNotIn("misses the named sphere", result["reason"])
        self.assertNotIn("recomputed aim error", result["reason"])
        self.assertIn("observed reticle sits 4.000000 px from the observed target against 2.0 px",
                      result["reason"])
        self.assertIn("(260.000000, 242.000000)", result["reason"])
        self.assertIn("(256.000000, 242.000000)", result["reason"])
        witnesses = result["facts_crosscheck"]
        self.assertEqual(witnesses[0]["observed_px"], [260.0, 242.0])
        self.assertEqual(witnesses[0]["error_px"], 4.0)
        self.assertEqual(witnesses[1]["observed_px"], [256.0, 242.0])
        self.assertEqual(witnesses[1]["error_px"], 0.0)

    def test_reused_rgb_buffer_preserves_each_frames_evidence(self):
        root = self.lane(frames=(1, 2))
        pictures = (render(reticle_px=(260.0, 242.0)), render())

        def reused_frames():
            buffer = np.empty_like(pictures[0])
            for number, picture in enumerate(pictures, start=1):
                np.copyto(buffer, picture)
                yield number, buffer

        separate = enumerate(pictures, start=1)
        for storage, frames in (("separate", separate), ("reused", reused_frames())):
            with self.subTest(storage=storage):
                result = self.decide(root, frames)
                self.assertEqual(result["verdict"], "fail", result["reason"])
                self.assertEqual(
                    [(row["frame"], row["value"]) for row in result["evidence"]
                     if row["metric"] == "reticle_target_offset_px"],
                    [(1, 4.0), (2, 0.0)])
                self.assertEqual(
                    [(row["fact"], row["observed_px"]) for row in result["facts_crosscheck"]
                     if row["fact"].startswith("eye_axis_")],
                    [("eye_axis_Right@f1", [260.0, 242.0]), ("eye_axis_Right@f2", [256.0, 242.0])])

    def test_marks_that_miss_each_other_while_each_sits_inside_its_own_limit(self):
        root = self.lane()
        result = self.decide(root, [(1, render(target_px=(254.0, 242.0),
                                               reticle_px=(258.0, 242.0)))])
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(metric(result, "reticle_target_offset_px"), 4.0)
        self.assertEqual(metric(result, "reticle_centre_error_px"), 2.0)
        self.assertEqual(metric(result, "target_centre_error_px"), 2.0)
        self.assertIn("4.000000 px from the observed target", result["reason"])
        self.assertNotIn("from its projection", result["reason"])
        self.assertNotIn("from the eye axis", result["reason"])

    def test_a_target_mark_off_its_projection_fails_alone(self):
        root = self.lane()
        result = self.decide(root, [(1, render(target_px=(260.0, 242.0),
                                               reticle_px=(258.0, 242.0)))])
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(metric(result, "target_centre_error_px"), 4.0)
        self.assertEqual(metric(result, "reticle_centre_error_px"), 2.0)
        self.assertEqual(metric(result, "reticle_target_offset_px"), 2.0)
        self.assertIn("observed target sits 4.000000 px from its projection", result["reason"])
        self.assertNotIn("from the eye axis", result["reason"])
        self.assertNotIn("px from the observed target", result["reason"])

    def test_a_reticle_mark_off_the_eye_axis_fails_alone(self):
        root = self.lane()
        result = self.decide(root, [(1, render(target_px=(258.0, 242.0),
                                               reticle_px=(260.0, 242.0)))])
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertEqual(metric(result, "reticle_centre_error_px"), 4.0)
        self.assertEqual(metric(result, "target_centre_error_px"), 2.0)
        self.assertEqual(metric(result, "reticle_target_offset_px"), 2.0)
        self.assertIn("observed reticle sits 4.000000 px from the eye axis", result["reason"])
        self.assertNotIn("from its projection", result["reason"])
        self.assertNotIn("px from the observed target", result["reason"])

    def test_the_stated_tolerance_decides_the_same_frame(self):
        root = self.lane()
        frame = [(1, render(reticle_px=(260.0, 242.0)))]
        self.assertEqual(self.decide(root, frame)["verdict"], "fail")
        wide = self.decide(root, frame, question(tolerance_px=8.0))
        self.assertEqual(wide["verdict"], "pass", wide["reason"])
        self.assertEqual(metric(wide, "reticle_target_offset_px"), 4.0)
        self.assertEqual(metric(wide, "reticle_mark_px"), 304.0)

    def test_decoy_on_axis_misses_the_named_target(self):
        root, axis = self.turned_lane("decoy", 6.0)
        facts, view = load(root)
        play_cap_px = view(1, "eye_right").project(RIGHT_TARGET)[0]
        decoy = axis_point(axis)
        decoy_rgb = (180, 120, 40)
        picture = render(target_rgb=decoy_rgb)
        play_cap_mark = render(target_px=play_cap_px, reticle_px=None)
        picture[np.all(play_cap_mark == TARGET_RGB, axis=2)] = TARGET_RGB
        frames = [(1, picture)]
        tolerance_px = 60.0
        wide = question(tolerance_px=tolerance_px, angle_deg=8.0)

        aimed = gaze_on_target.evaluate(
            frames, facts, view, dict(wide, target_name="decoy", centre_m=list(decoy),
                                      radius_m=0.02, target_rgb=list(decoy_rgb)))
        missed = gaze_on_target.evaluate(frames, facts, view, wide)
        self.assertEqual(aimed["verdict"], "pass", aimed["reason"])
        self.assertIn("decoy", aimed["reason"])
        self.assertAlmostEqual(metric(aimed, "ray_hit_distance_m"), DEPTH_M - 0.02)
        self.assertEqual(missed["verdict"], "fail", missed["reason"])
        self.assertEqual(metric(missed, "ray_hit_distance_m"), -1.0)
        self.assertGreater(metric(missed, "ray_miss_m"), RADIUS_M)
        for result in (aimed, missed):
            for clause in ("reticle_target_offset_px", "reticle_centre_error_px",
                           "target_centre_error_px"):
                self.assertLessEqual(metric(result, clause), tolerance_px, result["reason"])
            self.assertLessEqual(metric(result, "aim_error_deg"), wide["angle_deg"])
            self.assertEqual(result["facts_crosscheck"][0]["observed_px"], list(AXIS_PIXEL))
        self.assertEqual(aimed["facts_crosscheck"][1]["observed_px"], list(AXIS_PIXEL))
        self.assertGreater(metric(missed, "reticle_target_offset_px"), 2.0)
        self.assertLess(metric(missed, "target_centre_error_px"), 0.5)
        self.assertIn("misses the named sphere", missed["reason"])
        self.assertNotIn("recomputed aim error", missed["reason"])
        self.assertNotIn("px from", missed["reason"])
        self.assertIn("play_cap", missed["reason"])

    def test_decoy_with_the_reticle_on_the_axis_fails_both_halves(self):
        root, axis = self.turned_lane("decoy", 6.0)
        facts, view = load(root)
        aim = view(1, "eye_right").project(RIGHT_TARGET)[0]
        result = gaze_on_target.evaluate([(1, render(target_px=aim, reticle_px=AXIS_PIXEL))],
                                         facts, view, question())
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertGreater(metric(result, "reticle_target_offset_px"), 2.0)
        self.assertEqual(metric(result, "ray_hit_distance_m"), -1.0)
        self.assertIn("misses the named sphere", result["reason"])
        self.assertGreater(metric(result, "aim_error_deg"), 6.0)
        self.assertIn("gaze check for play_cap failed", result["reason"])

    def test_generous_extent_still_fails_the_aim_tolerance(self):
        root, axis = self.turned_lane("decoy", 6.0)
        facts, view = load(root)
        aim = view(1, "eye_right").project(RIGHT_TARGET)[0]
        result = gaze_on_target.evaluate([(1, render(target_px=aim, reticle_px=aim))], facts,
                                         view, question(radius_m=0.080, tolerance_px=60.0))
        self.assertEqual(result["verdict"], "fail", result["reason"])
        self.assertGreater(metric(result, "ray_hit_distance_m"), 0.0)
        self.assertGreater(metric(result, "aim_error_deg"), 6.0)
        self.assertLess(metric(result, "aim_error_deg"), 6.2)
        self.assertLess(metric(result, "reticle_target_offset_px"), 0.5)
        self.assertIn("recomputed aim error", result["reason"])
        self.assertNotIn("misses the named sphere", result["reason"])

    def test_eyes_aim_error_is_never_trusted(self):
        root = self.lane()
        document = json.loads((root / "facts" / "0001.json").read_text())
        document["eyes"]["Right"]["aim_error_deg"] = 93.255
        (root / "facts" / "0001.json").write_text(json.dumps(document))
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "pass", result["reason"])
        self.assertEqual(metric(result, "aim_error_deg"), 0.0)

    def test_missing_extent_is_unknown(self):
        root = self.lane()
        for absent in ({"radius_m": None}, {"centre_m": None}):
            result = self.decide(root, [(1, render())], question(**absent))
            self.assertEqual(result["verdict"], "unknown", result["reason"])
            self.assertEqual(result["confidence"], 0.0)
            self.assertEqual(result["facts_crosscheck"], [])
            self.assertIn("AUSENTE", result["reason"])
            self.assertIn("no extent", result["reason"])
        named = self.decide(root, [(1, render())], question(target_name=None))
        self.assertEqual(named["verdict"], "unknown")
        self.assertIn("target_name AUSENTE", named["reason"])
        side = self.decide(root, [(1, render())], question(eye_side=None))
        self.assertEqual(side["verdict"], "unknown")
        self.assertIn("eye_side AUSENTE", side["reason"])

    def test_unresolved_eye_view_is_unknown(self):
        root = self.lane(status="unresolved")
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("view(1, 'eye_right') is unresolved", result["reason"])

        class Unresolved:
            status = "unresolved"
            reason = "the eye mount is not parented to VIEW | Right ocular"

        facts, _ = load(self.lane("mounted"))
        stub = gaze_on_target.evaluate([(1, render())], facts,
                                       lambda number, name: Unresolved(), question())
        self.assertEqual(stub["verdict"], "unknown")
        self.assertIn("not parented to VIEW | Right ocular", stub["reason"])

    def test_missing_eye_facts_is_unknown(self):
        root = self.lane(eyes=eyes_document(drop=("Right",)))
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("calibration AUSENTE", result["reason"])
        self.assertIn("eyes[Right]", result["reason"])
        self.assertEqual([(row["metric"], row["value"], row["bbox"]) for row in result["evidence"]],
                         [("roi_px", 512.0 * 484.0, [0, 0, 512, 484])])

    def test_stale_pose_is_unknown(self):
        axis = turned(3.0)
        root = write_lane(self.tmp / "stale", eyes=eyes_document(right_axis=AXIS),
                          poses={"Right": (nodal(RIGHT_POSITION, axis), axis)})
        facts, view = load(root)
        aim = view(1, "eye_right").project(RIGHT_TARGET)[0]
        frame = [(1, render(target_px=aim, reticle_px=aim))]
        for angle_deg in (1.0, 8.0):
            with self.subTest(angle_deg=angle_deg):
                params = question(angle_deg=angle_deg, radius_m=0.5, tolerance_px=60.0)
                result = gaze_on_target.evaluate(frame, facts, view, params)
                self.assertEqual(result["verdict"], "unknown", result["reason"])
                self.assertIn("calibration inconsistent", result["reason"])
                self.assertIn("3.000000 deg from axis_world", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])

    def test_the_named_target_must_be_inside_the_eye_gate(self):
        root = self.lane()
        result = self.decide(root, [(1, render())],
                             question(centre_m=[-4.0, 0.40, 1.20], radius_m=0.5))
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("outside_crop", result["reason"])
        self.assertIn("named target centre", result["reason"])

    def test_nodal_offset_is_load_bearing(self):
        root = self.lane(poses={"Right": (RIGHT_POSITION, AXIS)})
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("calibration inconsistent", result["reason"])
        self.assertIn("0.007000 m from position_m", result["reason"])

    def test_frame_raster_must_match_the_recorded_gate(self):
        root = self.lane(raster=(256, 242))
        result = self.decide(root, [(1, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("reports pixels in a 256x242 gate but the frame is 512x484",
                      result["reason"])

    def test_ambiguous_marks_are_unknown(self):
        root = self.lane()
        two = self.decide(root, [(1, split_reticle())])
        self.assertEqual(two["verdict"], "unknown", two["reason"])
        self.assertIn("tags no single component", two["reason"])
        same = self.decide(root, [(1, render())], question(reticle_rgb=list(TARGET_RGB)))
        self.assertEqual(same["verdict"], "unknown", same["reason"])
        self.assertIn("ambiguous", same["reason"])
        tiny = render(reticle_px=None)
        tiny[10:12, 10:11] = RETICLE_RGB
        small = self.decide(root, [(1, tiny)])
        self.assertEqual(small["verdict"], "unknown", small["reason"])
        self.assertIn("no single component of at least 4 px", small["reason"])

    def test_absent_mark_is_unknown(self):
        root = self.lane()
        result = self.decide(root, [(1, render(reticle_px=None))])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertIn("marks AUSENTE", result["reason"])
        self.assertIn(str(RETICLE_RGB), result["reason"])
        target = self.decide(root, [(1, render(target_px=None))])
        self.assertEqual(target["verdict"], "unknown", target["reason"])
        self.assertIn(str(TARGET_RGB), target["reason"])

    def test_undecidable_frame_is_never_a_pass(self):
        root = self.lane(frames=(1, 2))
        document = json.loads((root / "facts" / "0002.json").read_text())
        document.pop("eyes")
        (root / "facts" / "0002.json").write_text(json.dumps(document))
        result = self.decide(root, [(1, render()), (2, render())])
        self.assertEqual(result["verdict"], "unknown", result["reason"])
        self.assertEqual(len(result["evidence"]), 10)
        self.assertEqual({row["frame"] for row in result["evidence"]}, {1, 2})
        self.assertEqual(result["confidence"], 0.0)

    def test_no_frames_is_unknown(self):
        root = self.lane()
        result = self.decide(root, [])
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual([(row["metric"], row["value"], row["bbox"])
                          for row in result["evidence"]], [("roi_px", 0.0, [0, 0, 0, 0])])

    def test_malformed_protocol_raises(self):
        root = self.lane()
        facts, view = load(root)
        frame = [(1, render())]
        broken = (
            {"id": None},
            {"eye_side": "right"},
            {"tolerance_px": 0.0},
            {"tolerance_px": -2.0},
            {"tolerance_px": float("nan")},
            {"tolerance_px": "2"},
            {"angle_deg": 0.0},
            {"centre_m": [0.09, 0.40]},
            {"centre_m": [0.09, float("inf"), 1.2]},
            {"radius_m": 0.0},
            {"radius_m": -0.012},
            {"reticle_rgb": [40, 200, 300]},
            {"reticle_rgb": [40.0, 200.0, 240.0]},
            {"target_name": 7},
        )
        for overrides in broken:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    gaze_on_target.evaluate(frame, facts, view, question(**overrides))
        for frames in ([(1, render().astype(np.float32))], [(0, render())],
                       [(1, render()[:, :, 0])], [(1, render(), 3)], "frames",
                       [(1, [[0, 0, 0]])]):
            with self.subTest(frames=type(frames).__name__):
                with self.assertRaises(ValueError):
                    gaze_on_target.evaluate(frames, facts, view, question())
        with self.assertRaises(ValueError):
            gaze_on_target.evaluate(frame, facts, "not a view", question())
        with self.assertRaises(ValueError):
            gaze_on_target.evaluate(frame, 7, view, question())
        with self.assertRaises(ValueError):
            gaze_on_target.evaluate(frame, facts, view, "not params")


class Live(Base):
    def test_live_gate_refused(self):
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

    def test_evaluate_parks_live_requests_before_observation(self):
        facts, view = load(self.lane())
        frame = (1, render())
        offline = "eye_pov_pixels_and_facts"
        control = gaze_on_target.evaluate([frame], facts, view,
                                          question(seat=offline, level="quick"))
        self.assertEqual(control["verdict"], "pass", control["reason"])

        for seat, level in (("capsule_capture", "quick"), ("capsule_capture", "full"),
                            (offline, "full")):
            with self.subTest(seat=seat, level=level):
                frames = iter([frame])
                result = gaze_on_target.evaluate(frames, facts, view,
                                                 question(seat=seat, level=level))
                self.assertEqual(result["verdict"], "unknown", result["reason"])
                self.assertIn("LIVE_EXECUTION_PARKED", result["reason"])
                self.assertIn(seat, result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                self.assertIs(next(frames, None), frame)

        for seat in (None, "", 7):
            with self.subTest(seat=seat):
                with self.assertRaises(ValueError):
                    gaze_on_target.evaluate([frame], facts, view, question(seat=seat))


class Mutants(Base):
    """Every surviving mutant of the check must change a decision recorded above."""

    CASES = (
        ("the pixel agreement removed", "    if offset > tolerance:",
         "    if False and offset > tolerance:", "pixel"),
        ("the target projection removed", "    if target_error > tolerance:",
         "    if False and target_error > tolerance:", "target"),
        ("the reticle projection removed", "    if reticle_error > tolerance:",
         "    if False and reticle_error > tolerance:", "reticle"),
        ("the forward-hit clause removed", "    if hit is None:",
         "    if False and hit is None:", "hit"),
        ("the inside-extent hit read as a miss", "    if hit is None:",
         "    if hit is None or hit <= 0.0:", "inside"),
        ("the entry distance left signed", "    return entry if entry > 0.0 else 0.0",
         "    return entry", "signed"),
        ("the aim clause removed", "    if angle > question.angle_deg:",
         "    if False and angle > question.angle_deg:", "aim"),
        ("the calibration binding removed",
         "    if gap > POSE_M or tilt > AXIS_TOLERANCE_DEG:", "    if False:", "binding"),
        ("the nodal offset dropped", "NODAL_OFFSET_M = 0.007", "NODAL_OFFSET_M = 0.0", "nodal"),
        ("the gate binding removed", "    if declared != (width, height):",
         "    if False:", "gate"),
        ("multi-component marks accepted", "    if len(blobs) != 1:", "    if not blobs:", "marks"),
        ("the mark floor removed", "    if int(mask.sum()) < MIN_MARK_PX:",
         "    if int(mask.sum()) < 0:", "floor"),
        ("the cited region blanked",
         "    row = _row(number, bbox, \"roi_px\", _area(bbox), 1.0)\n"
         "    return _Frame(number, \"unknown\", (row,), (), 0.0, reason)",
         "    row = _row(number, bbox, \"roi_px\", 0.0, 1.0)\n"
         "    return _Frame(number, \"unknown\", (row,), (), 0.0, reason)", "cited"),
        ("every frame passed",
         "    verdict = \"unknown\"\n    if any(item.verdict == \"fail\" for item in observed):"
         "\n        verdict = \"fail\"",
         "    verdict = \"pass\"\n    if False:\n        verdict = \"fail\"", "verdict"),
    )

    def module_from(self, source, name):
        path = self.tmp / f"{name}.py"
        path.write_text(source)
        spec = importlib.util.spec_from_file_location(f"_rv_gaze_{name}", str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def scenario(self, module, shots):
        """Return the comparable decisions of one module over a scenario's frames."""
        out = []
        for root, frames, params in shots:
            facts, view = load(root)
            result = module.evaluate(frames, facts, view, question() if params is None else params)
            out.append((result["verdict"], result["reason"],
                        [(row["metric"], row["value"]) for row in result["evidence"]]))
        return out

    def test_mutation_controls(self):
        aligned = self.lane("aligned")
        moved = self.lane("moved")
        split = self.lane("split")
        blind = self.lane("blind", eyes=eyes_document(drop=("Right",)))
        gate = self.lane("gate", raster=(256, 242))
        stale = write_lane(self.tmp / "stale", eyes=eyes_document(right_axis=AXIS),
                           poses={"Right": (nodal(RIGHT_POSITION, turned(3.0)), turned(3.0))})
        aimed, _ = self.turned_lane("aimed", 6.0)
        bristled, _ = self.turned_lane("bristled", 0.9)
        at_six = load(aimed)[1](1, "eye_right").project(RIGHT_TARGET)[0]
        at_fine = load(bristled)[1](1, "eye_right").project(RIGHT_TARGET)[0]
        tiny = render(reticle_px=None)
        tiny[10:12, 10:11] = RETICLE_RGB
        shots = {
            "pixel": [(aligned, [(1, render(target_px=(254.0, 242.0),
                                             reticle_px=(258.0, 242.0)))], None)],
            "target": [(aligned, [(1, render(target_px=(260.0, 242.0),
                                             reticle_px=(258.0, 242.0)))], None)],
            "reticle": [(aligned, [(1, render(target_px=(258.0, 242.0),
                                              reticle_px=(260.0, 242.0)))], None)],
            "hit": [(bristled, [(1, render(target_px=at_fine, reticle_px=at_fine))],
                     question(radius_m=0.005, tolerance_px=20.0))],
            "inside": [(aligned, [(1, render())], question(radius_m=0.5))],
            "signed": [(aligned, [(1, render())], question(radius_m=0.5))],
            "aim": [(aimed, [(1, render(target_px=at_six, reticle_px=at_six))],
                     question(radius_m=0.080, tolerance_px=60.0))],
            "binding": [(stale, [(1, render())],
                         question(radius_m=0.5, tolerance_px=60.0, angle_deg=8.0))],
            "nodal": [(self.lane("offset", poses={"Right": (RIGHT_POSITION, AXIS)}),
                       [(1, render())], None)],
            "gate": [(gate, [(1, render())], None)],
            "marks": [(split, [(1, split_reticle())], None)],
            "floor": [(aligned, [(1, tiny)], None)],
            "cited": [(blind, [(1, render())], None)],
            "verdict": [(moved, [(1, render(reticle_px=(260.0, 242.0)))], None)],
        }
        self.assertEqual(sorted(shots), sorted(case[3] for case in self.CASES))
        source = Path(gaze_on_target.__file__).read_text()
        for label, old, new, key in self.CASES:
            with self.subTest(mutant=label):
                self.assertEqual(source.count(old), 1, f"{old!r} is not a single anchor")
                module = self.module_from(source.replace(old, new), key)
                honest = self.scenario(gaze_on_target, shots[key])
                mutated = self.scenario(module, shots[key])
                self.assertNotEqual(honest, mutated, f"{label} survived the {key} oracle")


if __name__ == "__main__":
    unittest.main()
