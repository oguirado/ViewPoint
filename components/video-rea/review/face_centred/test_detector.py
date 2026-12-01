# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture rig and checks for the `face_centred` review question."""

import json
import math
import unittest
from types import SimpleNamespace

import numpy as np

from review.inputs.adapter import View

from .detector import Refused, evaluate


RASTER = (640, 360)
LENS_MM = 36.0
SENSOR_MM = (36.0, 24.0)
NEAR_M = 0.1
SHIFTED_CROP = (220, 100, 460, 260)
# Camera at (0, -3.2, 1.2) with local -Z on world +Y: 200.00 px/m at 3.2 m.
CAMERA = ((1.0, 0.0, 0.0, 0.0),
          (0.0, 0.0, -1.0, -3.2),
          (0.0, 1.0, 0.0, 1.2),
          (0.0, 0.0, 0.0, 1.0))
# Dome midpoint 0.300 m behind the visor plane, as the shipped rig has it.
HEAD_CENTRE_M = (0.0, 0.300, 1.2)
VISOR_M = (0.0, 0.0, 1.2)
EYE_RIGHT_M = (0.070, 0.0, 1.2)
EYE_LEFT_M = (-0.070, 0.0, 1.2)
EYES_M = {"Right": EYE_RIGHT_M, "Left": EYE_LEFT_M}
VISOR_SIZE = 12
EYE_RADIUS = 8
HEAD_RADIUS = 24
FACE_AZIMUTH_DEG = 27.78
OCULAR_BONES = {"Right": "VIEW | Right ocular", "Left": "VIEW | Left ocular"}
QUESTION_ID = "fixture.visor_alignment"

REST_FRAME = {
    "schema": "rp4.sn-view-u1b.rest/v1",
    "center_m": list(HEAD_CENTRE_M),
    "forward_world": [0.0, -1.0, 0.0],
    "up_world": [0.0, 0.0, 1.0],
    "sagittal_normal_world": [1.0, 0.0, 0.0],
    "visor_center_m": list(VISOR_M),
    "eye_front_center_m": {side: list(point) for side, point in EYES_M.items()},
}

IDENTITY = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
# The same camera turned around: it looks along world -Y, so the face is behind it.
FLIPPED_CAMERA = ((-1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 1.0, -3.2),
                  (0.0, 1.0, 0.0, 1.2), (0.0, 0.0, 0.0, 1.0))

LANDMARKS = (("visor", "visor_landmark_m"), ("eye-right", "eye_right_lens_landmark_m"),
             ("eye-left", "eye_left_lens_landmark_m"))


class Facts:
    """Frame records, rest frame and per-landmark masks, keyed by one-based frame."""

    def __init__(self, records, rest, masks):
        self.records = records
        self.rest = rest
        self.masks = masks

    def __getitem__(self, index):
        return self.records[index]

    def mask(self, index, kind):
        return self.masks.get((index, kind))


class Shots:
    """Calibrated camera per one-based frame, reached as `view(n, "shot")`."""

    def __init__(self, shots):
        self.shots = shots

    def __call__(self, index, kind):
        if kind != "shot":
            raise KeyError(kind)
        return self.shots.get(index)


def _matmul(left, right):
    return [[sum(left[row][k] * right[k][column] for k in range(4)) for column in range(4)]
            for row in range(4)]


def _apply(matrix, point):
    return tuple(sum(matrix[row][column] * point[column] for column in range(3))
                 + matrix[row][3] for row in range(3))


def _rotate(rotation, point):
    return tuple(sum(rotation[row][column] * point[column] for column in range(3))
                 for row in range(3))


def _unit(value):
    norm = math.sqrt(sum(component * component for component in value))
    return tuple(component / norm for component in value)


def _translation(offset):
    return ((1.0, 0.0, 0.0, offset[0]), (0.0, 1.0, 0.0, offset[1]),
            (0.0, 0.0, 1.0, offset[2]), (0.0, 0.0, 0.0, 1.0))


def _rotation(axis, degrees):
    x, y, z = _unit(axis)
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    skew = ((0.0, -z, y), (z, 0.0, -x), (-y, x, 0.0))
    rows = []
    for row in range(3):
        rows.append([cosine * (1.0 if row == column else 0.0)
                     + sine * skew[row][column]
                     + (1.0 - cosine) * (x, y, z)[row] * (x, y, z)[column]
                     for column in range(3)] + [0.0])
    return tuple(rows) + ((0.0, 0.0, 0.0, 1.0),)


def _place(pose, point):
    """Render the full film independently of the calibrated View used to score it."""
    matrix = np.array(_matmul(pose, CAMERA), float)
    camera = np.linalg.solve(matrix, np.array([*point, 1.0]))
    depth = -camera[2]
    scale = LENS_MM * RASTER[0] / SENSOR_MM[0]
    return (RASTER[0] / 2.0 + scale * camera[0] / depth,
            RASTER[1] / 2.0 - scale * camera[1] / depth)


def _block(rgb, mask, centre, size, colour):
    left, top = int(round(centre[0] - size / 2.0)), int(round(centre[1] - size / 2.0))
    rgb[top:top + size, left:left + size] = colour
    mask[top:top + size, left:left + size] = True


def _disc(rgb, mask, centre, radius, colour):
    rows, columns = np.mgrid[0:RASTER[1], 0:RASTER[0]]
    within = ((columns + 0.5 - centre[0]) ** 2
              + (rows + 0.5 - centre[1]) ** 2) <= radius * radius
    rgb[within] = colour
    if mask is not None:
        mask[within] = True


def _shot(pose, crop=None, *, camera=CAMERA, far=100.0, shift_px=0.0):
    width, height = RASTER
    matrix = np.array(_matmul(pose, camera))
    scale = LENS_MM * width / SENSOR_MM[0]
    projection = [
        [2 * scale / width, 0.0, -2 * shift_px / width, 0.0],
        [0.0, 2 * scale / height, 0.0, 0.0],
        [0.0, 0.0, -(far + NEAR_M) / (far - NEAR_M), -2 * far * NEAR_M / (far - NEAR_M)],
        [0.0, 0.0, -1.0, 0.0],
    ]
    return View.from_record({
        "world_from_camera": matrix.ravel().tolist(),
        "view_matrix": np.linalg.inv(matrix).ravel().tolist(),
        "projection_matrix": np.array(projection).ravel().tolist(),
        "raster": {"width": width, "height": height, "crop": crop},
        "optics": {"lens_mm": LENS_MM, "sensor_width_mm": SENSOR_MM[0],
                   "sensor_height_mm": SENSOR_MM[1], "near_m": NEAR_M, "far_m": far},
    })


def _record(index, pose, visor, eyes, head_forward_deg, fields):
    rotation = [row[:3] for row in pose[:3]]
    forward = _rotate(rotation, REST_FRAME["forward_world"])
    up = _rotate(rotation, REST_FRAME["up_world"])
    turn = _rotation(up, head_forward_deg)
    eye_origins = {}
    for side, name in OCULAR_BONES.items():
        # The recorded lane emits scaled bone matrices and names them in eyes.
        origin = _apply(pose, EYES_M[side])
        eye_origins[name] = [
            0.92 * pose[row][col] if col < 3 else origin[row]
            for row in range(3) for col in range(4)
        ] + [0.0, 0.0, 0.0, 1.0]
    record = {
        "schema": "rp4.sn-view-u1b.frame/v1",
        "frame": index,
        "world_from_bone": eye_origins,
        "face_axis": {"visor_landmark_m": list(visor),
                      "head_forward_world": list(_rotate(turn, forward))},
        "eyes": {side: {"bone": OCULAR_BONES[side], "lens_landmark_m": list(eyes[side])}
                 for side in EYES_M},
    }
    if "world_from_bone" in fields:
        record.pop("world_from_bone")
    for field in ("visor_landmark_m", "head_forward_world"):
        if field in fields:
            record["face_axis"].pop(field)
    if "eyes" in fields:
        record.pop("eyes")
    return record


def build(*, frames=(1,), records=None, pose=None, visor_render=VISOR_M, visor_fact=None,
          eyes_render=None, eyes_fact=None, head_forward_deg=0.0, crop=None, drop=(), split=0):
    """Render independently on the full film, then deliver crop-local RGB and masks."""
    pose = IDENTITY if pose is None else pose
    eyes_render = EYES_M if eyes_render is None else eyes_render
    visor_fact = visor_render if visor_fact is None else visor_fact
    eyes_fact = eyes_render if eyes_fact is None else eyes_fact
    shot = _shot(pose, crop)
    rgb = np.zeros((RASTER[1], RASTER[0], 3), np.uint8)
    masks = {kind: np.zeros((RASTER[1], RASTER[0]), bool) for kind, _ in LANDMARKS}
    head = _place(pose, _apply(pose, HEAD_CENTRE_M))
    _disc(rgb, None, head, HEAD_RADIUS, (96, 96, 104))
    for side, point in eyes_render.items():
        pixel = _place(pose, _apply(pose, point))
        _disc(rgb, masks["eye-" + side.lower()], pixel, EYE_RADIUS, (40, 96, 200))
    visor_pixel = _place(pose, _apply(pose, visor_render))
    if split:
        _block(rgb, masks["visor"], (visor_pixel[0] - split / 2.0 - 2.0, visor_pixel[1]),
               4, (200, 72, 40))
        _block(rgb, masks["visor"], (visor_pixel[0] + split / 2.0 + 2.0, visor_pixel[1]),
               4, (200, 72, 40))
    else:
        _block(rgb, masks["visor"], visor_pixel, VISOR_SIZE, (200, 72, 40))

    x0, y0, x1, y1 = shot.raster.window
    window = np.s_[y0:y1, x0:x1]
    facts = Facts({}, None if "rest" in drop else dict(REST_FRAME), {})
    stated_eyes = {side: _apply(pose, point) for side, point in eyes_fact.items()}
    for index in frames if records is None else records:
        facts.records[index] = _record(index, pose, _apply(pose, visor_fact), stated_eyes,
                                       head_forward_deg, drop)
        for kind, _ in LANDMARKS:
            if kind.replace("-", "_") + "_mask" not in drop:
                facts.masks[index, kind] = masks[kind][window].copy()
    shots = {} if "view" in drop else {index: shot for index in frames}
    return [(index, rgb[window].copy()) for index in frames], facts, Shots(shots)


def _shift(point, offset):
    return tuple(point[i] + offset[i] for i in range(3))


def _visor_tilt(degrees):
    direction = _rotate(_rotation((1.0, 0.0, 0.0), degrees), (0.0, -0.300, 0.0))
    return _shift(HEAD_CENTRE_M, direction)


def _merge(*triples):
    frames, records, masks, shots = [], {}, {}, {}
    for part_frames, part_facts, part_view in triples:
        frames.extend(part_frames)
        records.update(part_facts.records)
        masks.update(part_facts.masks)
        shots.update(part_view.shots)
    return frames, Facts(records, dict(REST_FRAME), masks), Shots(shots)


def _params(**overrides):
    params = {"id": QUESTION_ID}
    params.update(overrides)
    return params


def _rows(result, metric):
    return [row for row in result["evidence"] if row["metric"] == metric]


def _value(result, metric):
    rows = _rows(result, metric)
    return rows[0]["value"] if rows else None


def _world_axis_offset(point, centre):
    """What a world-+X sagittal normal would measure, the naive control."""
    return abs(point[0] - centre[0]) * 1000.0


class FaceCentredTest(unittest.TestCase):
    def assertShape(self, result):
        self.assertEqual(set(result), {"id", "verdict", "confidence", "evidence",
                                       "facts_crosscheck", "reason"})
        self.assertEqual(result["id"], "fixture.visor_alignment")
        self.assertIn(result["verdict"], ("pass", "fail", "unknown"))
        self.assertGreaterEqual(result["confidence"], 0.0)
        self.assertLessEqual(result["confidence"], 1.0)
        self.assertIsInstance(result["reason"], str)
        self.assertTrue(result["reason"])
        self.assertEqual(result["reason"].count("\n"), 0)
        for row in result["evidence"]:
            self.assertEqual(set(row), {"frame", "bbox", "metric", "value", "threshold", "image"})
            self.assertEqual(row["image"], "")
            self.assertEqual(len(row["bbox"]), 4)
            self.assertTrue(all(isinstance(item, int) for item in row["bbox"]))
            self.assertGreater(row["bbox"][2], row["bbox"][0])
            self.assertGreater(row["bbox"][3], row["bbox"][1])
        for row in result["facts_crosscheck"]:
            self.assertEqual(set(row), {"fact", "projected_px", "observed_px", "error_px", "tolerance_px"})
            self.assertEqual(len(row["projected_px"]), 2)
            self.assertEqual(len(row["observed_px"]), 2)
        json.dumps(result, allow_nan=False)

    # Positive oracles.

    def test_axis_aligned_rig_passes(self):
        frames, facts, view = build()
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(len(result["evidence"]), 6)
        self.assertEqual(len(result["facts_crosscheck"]), 3)
        self.assertEqual([row["metric"] for row in result["evidence"]],
                         ["visor_sagittal_mm", "eye_midpoint_sagittal_mm", "visor_forward_deg",
                          "visor_reprojection_px", "eye_right_reprojection_px",
                          "eye_left_reprojection_px"])
        self.assertEqual([row["threshold"] for row in result["evidence"]],
                         [5.0, 5.0, 3.0, 4.0, 4.0, 4.0])
        for metric in ("visor_sagittal_mm", "eye_midpoint_sagittal_mm", "visor_forward_deg",
                       "visor_reprojection_px", "eye_right_reprojection_px",
                       "eye_left_reprojection_px"):
            self.assertEqual(_value(result, metric), 0.0, metric)
        self.assertEqual([row["bbox"] for row in _rows(result, "visor_sagittal_mm")],
                         [[0, 0, 640, 360]])
        self.assertEqual([row["bbox"] for row in result["evidence"][3:]],
                         [[314, 174, 326, 186], [326, 172, 342, 188], [298, 172, 314, 188]])
        for row, point in zip(result["facts_crosscheck"], ([320.0, 180.0], [334.0, 180.0],
                                                         [306.0, 180.0])):
            self.assertEqual(row["projected_px"], point)
            self.assertEqual(row["observed_px"], point)
            self.assertEqual(row["error_px"], 0.0)
            self.assertEqual(row["tolerance_px"], 4.0)
        self.assertIn("frame 1:", result["reason"])

    def test_rotated_aligned_rig_passes(self):
        base_frames, _, _ = build()
        pose = _rotation((1.0, 1.0, 1.0), FACE_AZIMUTH_DEG)
        frames, facts, view = build(pose=pose, crop=SHIFTED_CROP)
        self.assertTrue(np.array_equal(base_frames[0][1][100:260, 220:460], frames[0][1]))
        self.assertEqual(facts[1]["schema"], "rp4.sn-view-u1b.frame/v1")
        self.assertNotIn("head", facts[1])
        self.assertNotIn("in_frame", facts[1])
        self.assertNotIn("visor_forward_world", facts[1]["face_axis"])
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual([row["bbox"] for row in result["evidence"][:3]],
                         [[0, 0, 240, 160]] * 3)
        self.assertEqual([row["bbox"] for row in result["evidence"][3:]],
                         [[94, 74, 106, 86], [106, 72, 122, 88], [78, 72, 94, 88]])
        for row, (_, fact), expected in zip(result["facts_crosscheck"], LANDMARKS,
                                            ([100.0, 80.0], [114.0, 80.0], [86.0, 80.0])):
            self.assertEqual(row["fact"], fact)
            self.assertEqual(row["observed_px"], expected)
            np.testing.assert_allclose(row["projected_px"], expected, atol=1e-10, rtol=0.0)
            self.assertAlmostEqual(row["error_px"], 0.0, places=10)
        for metric in ("visor_sagittal_mm", "eye_midpoint_sagittal_mm", "visor_forward_deg"):
            self.assertAlmostEqual(_value(result, metric), 0.0, places=10)
        self.assertGreaterEqual(_world_axis_offset(_apply(pose, VISOR_M),
                                                    _apply(pose, HEAD_CENTRE_M)), 50.0)

    def test_translated_head_pose_passes(self):
        pose = _translation((0.05, 0.03, 0.02))
        frames, facts, view = build(pose=pose)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "pass")
        visor = _apply(pose, VISOR_M)
        self.assertGreaterEqual(_world_axis_offset(visor, HEAD_CENTRE_M), 40.0,
                                "the plane point must travel with the posed head")

    def test_thresholds_echo_params_and_stay_live(self):
        frames, facts, view = build()
        tight = evaluate(frames, facts, view, _params(sagittal_mm=1.0, forward_deg=1.0,
                                                      tolerance_px=0.5))
        self.assertEqual(tight["verdict"], "pass")
        self.assertEqual([row["threshold"] for row in tight["evidence"]],
                         [1.0, 1.0, 1.0, 0.5, 0.5, 0.5])
        shifted, shifted_facts, shifted_view = build(
            visor_render=_shift(VISOR_M, (0.1, 0.0, 0.0)), visor_fact=VISOR_M)
        strict = evaluate(shifted, shifted_facts, shifted_view, _params())
        self.assertEqual(strict["verdict"], "fail")
        self.assertEqual(_value(strict, "visor_reprojection_px"), 20.0)
        loose = evaluate(shifted, shifted_facts, shifted_view, _params(tolerance_px=25.0))
        self.assertEqual(loose["verdict"], "pass")
        self.assertEqual(_value(loose, "visor_reprojection_px"), 20.0)

    # Negative contrasts.

    def test_visor_shifted_off_plane_with_honest_facts_fails_geometry(self):
        moved = _shift(VISOR_M, (0.1, 0.0, 0.0))
        frames, facts, view = build(visor_render=moved, visor_fact=moved)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(_value(result, "visor_sagittal_mm"), 100.0)
        self.assertEqual(_value(result, "visor_reprojection_px"), 0.0)
        self.assertEqual(_value(result, "eye_right_reprojection_px"), 0.0)
        self.assertIn("visor_sagittal_mm 100.0 mm exceeds 5.0 mm", result["reason"])
        self.assertIn("all three projected landmarks agree", result["reason"])
        self.assertEqual([row["error_px"] for row in result["facts_crosscheck"]], [0.0] * 3)

    def test_pixels_shifted_alone_fail_reprojection(self):
        moved = _shift(VISOR_M, (0.1, 0.0, 0.0))
        frames, facts, view = build(visor_render=moved, visor_fact=VISOR_M, crop=SHIFTED_CROP)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(_value(result, "visor_reprojection_px"), 20.0)
        self.assertEqual(_value(result, "visor_sagittal_mm"), 0.0)
        self.assertEqual(_value(result, "eye_midpoint_sagittal_mm"), 0.0)
        self.assertIn("visor_reprojection_px 20.0 px exceeds 4.0 px", result["reason"])
        self.assertEqual(result["facts_crosscheck"][0]["projected_px"], [100.0, 80.0])
        self.assertEqual(result["facts_crosscheck"][0]["observed_px"], [120.0, 80.0])
        self.assertEqual(_rows(result, "visor_reprojection_px")[0]["bbox"], [114, 74, 126, 86])

    def test_visor_forward_tilt_fails(self):
        moved = _visor_tilt(30.0)
        frames, facts, view = build(visor_render=moved)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(_value(result, "visor_forward_deg"), 30.0, places=10)
        self.assertLess(_value(result, "visor_reprojection_px"), 1.0)
        self.assertEqual(_value(result, "visor_sagittal_mm"), 0.0)

    def test_eye_midpoint_off_plane_fails(self):
        moved = {side: _shift(point, (0.020, 0.0, 0.0)) for side, point in EYES_M.items()}
        frames, facts, view = build(eyes_render=moved, eyes_fact=moved)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(_value(result, "eye_midpoint_sagittal_mm"), 20.0, places=10)
        self.assertEqual(_value(result, "visor_sagittal_mm"), 0.0)
        self.assertEqual(_value(result, "eye_right_reprojection_px"), 0.0)
        self.assertEqual(_value(result, "eye_left_reprojection_px"), 0.0)

    def test_non_in_frame_is_unknown(self):
        shots = {
            "behind": _shot(IDENTITY, SHIFTED_CROP, camera=FLIPPED_CAMERA),
            "clipped_depth": _shot(IDENTITY, SHIFTED_CROP, far=3.0),
            "outside_crop": _shot(IDENTITY, (0, 0, 240, 160)),
        }
        for status, shot in shots.items():
            with self.subTest(status=status):
                frames, facts, _ = build(crop=SHIFTED_CROP)
                self.assertEqual(shot.project(VISOR_M)[2], status)
                result = evaluate(frames, facts, Shots({1: shot}), _params())
                self.assertShape(result)
                self.assertEqual(result["verdict"], "unknown")
                self.assertEqual(result["confidence"], 0.0)
                self.assertEqual(_rows(result, "in_frame")[0]["bbox"], [0, 0, 240, 160])
                self.assertIn(status, result["reason"])

    def test_projection_status_overrides_even_a_pixel_in_the_crop(self):
        frames, facts, view = build(crop=SHIFTED_CROP)
        real_shot = view(1, "shot")

        def project(point):
            pixel, depth, status = real_shot.project(point)
            return (pixel, depth, "not_visible" if point == EYE_LEFT_M else status)

        result = evaluate(frames, facts, Shots({1: SimpleNamespace(project=project)}), _params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("eye-left projection returned not_visible", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])

    def test_missing_posed_basis_is_unknown(self):
        frames, facts, view = build(drop=("world_from_bone",))
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(_rows(result, "posed_bones")[0]["bbox"], [0, 0, 640, 360])
        self.assertIn("world_from_bone", result["reason"])

    def test_missing_rest_frame_is_unknown(self):
        frames, facts, view = build(drop=("rest",))
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(len(_rows(result, "rest_frame")), 1)

    def test_contradicted_head_forward_is_unknown(self):
        frames, facts, view = build(head_forward_deg=10.0)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        row = _rows(result, "pose_basis_deg")[0]
        self.assertAlmostEqual(row["value"], 10.0, places=3)
        self.assertEqual(row["threshold"], 0.5)

    def test_pose_basis_limit_uses_caller_setting(self):
        frames, facts, view = build(head_forward_deg=1.0)
        default = evaluate(frames, facts, view, _params())
        self.assertEqual(default["verdict"], "unknown")
        self.assertEqual(_rows(default, "pose_basis_deg")[0]["threshold"], 0.5)

        tight = evaluate(frames, facts, view, _params(pose_basis_deg=0.25))
        self.assertEqual(tight["verdict"], "unknown")
        row = _rows(tight, "pose_basis_deg")[0]
        self.assertAlmostEqual(row["value"], 1.0)
        self.assertEqual(row["threshold"], 0.25)

        relaxed = evaluate(frames, facts, view, _params(pose_basis_deg=2.0))
        self.assertEqual(relaxed["verdict"], "pass")

    def test_pose_uses_caller_lateral_bones(self):
        frames, facts, view = build(crop=SHIFTED_CROP)
        right, left = "custom-right", "custom-left"
        bones = facts.records[1]["world_from_bone"]
        bones[right] = bones.pop(OCULAR_BONES["Right"])
        bones[left] = bones.pop(OCULAR_BONES["Left"])

        aligned = evaluate(frames, facts, view, _params(lateral_bones=(right, left)))
        self.assertEqual(aligned["verdict"], "pass")
        missing = evaluate(frames, facts, view, _params(lateral_bones=(right, "missing-left")))
        self.assertEqual(missing["verdict"], "unknown")
        self.assertEqual(_rows(missing, "posed_bones")[0]["bbox"], [0, 0, 240, 160])
        self.assertIn("missing-left", missing["reason"])

    def test_missing_landmark_is_unknown(self):
        for field in ("visor_landmark_m", "eyes", "head_forward_world"):
            with self.subTest(field=field):
                frames, facts, view = build(drop=(field,))
                result = evaluate(frames, facts, view, _params())
                self.assertShape(result)
                self.assertEqual(result["verdict"], "unknown")
                self.assertEqual(result["confidence"], 0.0)

    def test_mask_must_match_the_sampled_raster(self):
        frames, facts, view = build(crop=SHIFTED_CROP)
        for bad in (np.ones((160, 239), bool), np.ones((160, 240, 1), bool)):
            with self.subTest(shape=bad.shape):
                facts.masks[1, "eye-left"] = bad
                result = evaluate(frames, facts, view, _params())
                self.assertEqual(result["verdict"], "unknown")
                self.assertEqual(result["facts_crosscheck"], [])
                self.assertEqual([row["bbox"] for row in _rows(result, "eye_left_mask_available")],
                                 [[0, 0, 240, 160]])

    def test_eye_mask_area_floor_is_inclusive_for_both_roles(self):
        for role, cx in (("eye-right", 114), ("eye-left", 86)):
            with self.subTest(role=role):
                frames, facts, view = build(crop=SHIFTED_CROP)
                mask = facts.masks[1, role]
                mask.fill(False)
                mask[75:85, cx - 5:cx + 5] = True
                bbox = [cx - 5, 75, cx + 5, 85]
                metric = role.replace("-", "_")

                at_floor = evaluate(frames, facts, view, _params())
                self.assertShape(at_floor)
                self.assertEqual(at_floor["verdict"], "pass")
                row = _rows(at_floor, f"{metric}_reprojection_px")[0]
                self.assertEqual(row["bbox"], bbox)
                self.assertAlmostEqual(row["value"], 0.0)

                mask[79, cx - 1] = False  # Leave a single connected 99-pixel mask.
                below_floor = evaluate(frames, facts, view, _params())
                self.assertShape(below_floor)
                self.assertEqual(below_floor["verdict"], "unknown")
                self.assertEqual(below_floor["facts_crosscheck"], [])
                self.assertEqual(below_floor["evidence"], [{
                    "frame": 1, "bbox": bbox, "metric": f"{metric}_mask_px",
                    "value": 99, "threshold": 100.0, "image": "",
                }])
                self.assertIn(f"inspected ROI {bbox}", below_floor["reason"])

    def test_missing_mask_is_unknown_even_with_off_plane_visor(self):
        moved = _shift(VISOR_M, (0.1, 0.0, 0.0))
        frames, facts, view = build(drop=("visor_mask",), visor_render=moved, crop=SHIFTED_CROP)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        row = _rows(result, "visor_mask_available")[0]
        self.assertEqual(row["bbox"], [0, 0, 240, 160])
        self.assertIn("mask is absent", result["reason"])
        self.assertNotIn("agree", result["reason"])

    def test_split_mask_is_ambiguous_even_with_off_plane_visor(self):
        moved = _shift(VISOR_M, (0.1, 0.0, 0.0))
        frames, facts, view = build(split=6, visor_render=moved, crop=SHIFTED_CROP)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        row = _rows(result, "visor_blobs")[0]
        self.assertEqual(row["bbox"], [113, 78, 127, 82])
        self.assertEqual(row["value"], 2)
        self.assertEqual(row["threshold"], 1.0)
        self.assertIn("2 blobs", result["reason"])
        self.assertNotIn("agree", result["reason"])

    def test_missing_facts_record_is_unknown(self):
        frames, facts, view = build(frames=(1, 2), records=(1,))
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        row = _rows(result, "facts_record")[0]
        self.assertEqual(row["frame"], 2)
        self.assertEqual(row["bbox"], [0, 0, 640, 360])

    def test_missing_view_is_unknown(self):
        frames, facts, view = build(drop=("view",))
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(len(_rows(result, "calibrated_view")), 1)
        self.assertIn("no calibrated view", result["reason"])

    def test_full_precision_sagittal_limit(self):
        for offset_mm, verdict in ((0.0000999, "pass"), (0.0001001, "fail"), (0.0004, "fail")):
            with self.subTest(offset_mm=offset_mm):
                moved = _shift(VISOR_M, (offset_mm / 1000.0, 0.0, 0.0))
                frames, facts, view = build(visor_fact=moved)
                result = evaluate(frames, facts, view, _params(sagittal_mm=0.0001))
                self.assertEqual(result["verdict"], verdict)
                row = _rows(result, "visor_sagittal_mm")[0]
                self.assertAlmostEqual(row["value"], offset_mm, places=14)
                self.assertEqual(row["threshold"], 0.0001)
                if verdict == "fail":
                    self.assertIn(f"{row['value']!r} mm exceeds 0.0001 mm", result["reason"])

    def test_full_precision_forward_limit(self):
        for angle, verdict in ((2.9996, "pass"), (3.0004, "fail")):
            with self.subTest(angle=angle):
                frames, facts, view = build(visor_render=_visor_tilt(angle))
                result = evaluate(frames, facts, view, _params())
                self.assertEqual(result["verdict"], verdict)
                self.assertAlmostEqual(_value(result, "visor_forward_deg"), angle, places=10)

    def test_full_precision_reprojection_limit(self):
        frames, facts, _ = build(crop=SHIFTED_CROP)
        for shift, verdict in ((3.9996, "pass"), (4.0004, "fail")):
            with self.subTest(shift=shift):
                shot = _shot(IDENTITY, SHIFTED_CROP, shift_px=shift)
                result = evaluate(frames, facts, Shots({1: shot}), _params())
                self.assertEqual(result["verdict"], verdict)
                row = result["facts_crosscheck"][0]
                self.assertAlmostEqual(row["projected_px"][0], 100.0 + shift, places=10)
                self.assertEqual(row["observed_px"], [100.0, 80.0])
                self.assertAlmostEqual(row["error_px"], shift, places=10)
                self.assertEqual(_value(result, "visor_reprojection_px"), row["error_px"])

    def test_live_params_are_refused(self):
        frames, facts, view = build()
        for params in (_params(origin="live"), _params(media="take.mp4"),
                       _params(capture="capsule-1"), _params(live=True)):
            with self.assertRaises(Refused) as caught:
                evaluate(frames, facts, view, params)
            self.assertEqual(str(caught.exception), "LIVE_EXECUTION_PARKED")
        with self.assertRaises(Refused):
            evaluate([], facts, view, _params(origin="live"))

    def test_session_is_refused_before_frame_access(self):
        frames, facts, view = build()

        class FrameProbe:
            accessed = False

            def __iter__(self):
                self.accessed = True
                return iter(frames)

        probe = FrameProbe()
        with self.assertRaises(Refused) as caught:
            evaluate(probe, facts, view, _params(session="capture-1"))
        self.assertEqual(str(caught.exception), "LIVE_EXECUTION_PARKED")
        self.assertFalse(probe.accessed)

    def test_one_breaching_frame_fails_the_set(self):
        clean = build(frames=(1,))
        moved = _shift(VISOR_M, (0.1, 0.0, 0.0))
        dirty = build(frames=(2,), visor_render=moved, visor_fact=moved)
        frames, facts, view = _merge(clean, dirty)
        result = evaluate(frames, facts, view, _params())
        self.assertShape(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual([row["frame"] for row in _rows(result, "visor_sagittal_mm")], [1, 2])
        self.assertEqual([row["value"] for row in _rows(result, "visor_sagittal_mm")], [0.0, 100.0])
        self.assertEqual(result["confidence"], 0.95)
        self.assertEqual([row["bbox"] for row in _rows(result, "visor_reprojection_px")],
                         [[314, 174, 326, 186], [334, 174, 346, 186]])
        for field in ("observed_px", "projected_px"):
            self.assertEqual([row[field] for row in result["facts_crosscheck"][::3]],
                             [[320.0, 180.0], [340.0, 180.0]])
        self.assertIn("frame 2:", result["reason"])

    def test_input_contract_is_enforced(self):
        frames, facts, view = build()
        rgb = frames[0][1]
        cases = [
            ([], facts, view, _params()),
            ([(1, rgb), (1, rgb)], facts, view, _params()),
            ([(0, rgb)], facts, view, _params()),
            ([(1, rgb.astype(float))], facts, view, _params()),
            ([(1, rgb[:, :, 0])], facts, view, _params()),
            (frames, facts, view, {}),
        ]
        for case in cases:
            with self.assertRaises(ValueError):
                evaluate(*case)
        for bad in ({"sagittal_mm": 0.0}, {"forward_deg": -1.0}, {"tolerance_px": True},
                    {"sagittal_mm": float("nan")}):
            with self.assertRaises(ValueError):
                evaluate(frames, facts, view, _params(**bad))


if __name__ == "__main__":
    unittest.main()
