# SPDX-License-Identifier: AGPL-3.0-only
"""Public controls for the `eye_symmetry` review check: one positive and one negative per rule."""

import copy
import math
import unittest

import numpy as np

from review.eye_symmetry.detector import (
    CROSSCHECK_KEYS,
    EVIDENCE_KEYS,
    KIND,
    RESULT_KEYS,
    VERDICTS,
    evaluate,
)

# Shared rig of the synthetic fixtures: 640x360, 36 mm lens on a 36x24 sensor, camera at
# (0, -3.2, 1.2) looking along +Y with +Z up, so one metre spans 200 px at 3.2 m.
WIDTH, HEIGHT = 640, 360
FOCAL_PX = 36.0 * WIDTH / 36.0
_ROWS = np.arange(HEIGHT)[:, None] + 0.5
_COLS = np.arange(WIDTH)[None, :] + 0.5
_CACHE = {}

REST = {
    "schema": "rp4.sn-view-u1b.rest/v1",
    "up_world": [0.0, 0.0, 1.0],
    "forward_world": [0.0, 1.0, 0.0],
    # The neutral plane. A posed check must not use it as the posed plane.
    "sagittal_normal_world": [1.0, 0.0, 0.0],
    "center_m": [0.0, 0.0, 1.2],
    "eye_mirror_error_mm": 4.214684851089403e-05,
}


def camera(distance=3.2):
    """World-from-camera of the shared rig, row-major, columns multiply points."""
    return [1.0, 0.0, 0.0, 0.0,
            0.0, 0.0, -1.0, -distance,
            0.0, 1.0, 0.0, 1.2,
            0.0, 0.0, 0.0, 1.0]


def shot(distance=3.2, **overrides):
    """Calibrated shot of the shared rig, as `view(n, 'shot')` returns it."""
    value = {"world_from_camera": camera(distance), "lens_mm": 36.0,
             "sensor_mm": [36.0, 24.0], "sensor_fit": "AUTO", "shift_xy": [0.0, 0.0],
             "near": 0.1, "far": 100.0, "width": WIDTH, "height": HEIGHT}
    value.update(overrides)
    return value


def project(point, distance=3.2):
    """Independent projection of the shared rig, written from the rig, not from the check."""
    depth = point[1] + distance
    return (0.5 * WIDTH + FOCAL_PX * point[0] / depth,
            0.5 * HEIGHT - FOCAL_PX * (point[2] - 1.2) / depth)


def disc(centre_x, centre_y=180.0, radius=8.0):
    """Eye mask: pixel centres within `radius` of the drawing centre, the lane's rule."""
    key = (round(centre_x, 6), round(centre_y, 6), radius)
    if key not in _CACHE:
        _CACHE[key] = ((_COLS - centre_x) ** 2 + (_ROWS - centre_y) ** 2 <= radius * radius)
    return _CACHE[key]


class DelegatedShot:
    """A shot shaped like `review/inputs/adapter.py`'s `View`, not like a mapping.

    The adapter's `view(n, "shot")` returns an object whose `project(world)` gives
    `(crop-local pixel | None, depth_m, status)`: the pixel comes first, and a pixel is only
    present for `in_frame` (`view-u1b` statuses: behind, clipped_depth, outside_crop,
    in_frame).  Nothing reads `depth_m`, so it only has to be plausible.
    """

    def __init__(self, distance=3.2, status="in_frame"):
        self.distance = distance
        self.status = status

    def project(self, world):
        pixel = project(tuple(world), self.distance)
        depth = -1.0 if self.status == "behind" else self.distance
        return (pixel if self.status == "in_frame" else None), depth, self.status


class RaisingShot:
    """A calibrated shot whose projection blows up, as a caller's matrix can."""

    def project(self, world):
        raise RuntimeError("the serialized gate maps this point to a non-finite pixel")


def adapter_view(distance=3.2, crop=None, *, near=0.1, far=100.0):
    """The accepted adapter's own `View` for the shared rig, built from a view record.

    `review/inputs/adapter.py` (commit ea188efcc4) is read-only here: this is the object
    `view(n, "shot")` returns on the house surface, so the check has to accept it as it is.
    Its gate is the shared rig's: `pixel = (0.5*W + F*x/d, 0.5*H - F*y/d)` in camera space.
    """
    from review.inputs.adapter import View

    world_from_camera = np.asarray(camera(distance), dtype=float).reshape(4, 4)
    projection = np.array([
        [2.0 * FOCAL_PX / WIDTH, 0.0, 0.0, 0.0],
        [0.0, 2.0 * FOCAL_PX / HEIGHT, 0.0, 0.0],
        [0.0, 0.0, -(far + near) / (far - near), -2.0 * far * near / (far - near)],
        [0.0, 0.0, -1.0, 0.0]])
    record = {"camera": "CINE B",
              "world_from_camera": world_from_camera.reshape(-1).tolist(),
              "view_matrix": np.linalg.inv(world_from_camera).reshape(-1).tolist(),
              "projection_matrix": projection.reshape(-1).tolist(),
              "raster": {"width": WIDTH, "height": HEIGHT, "crop": crop},
              "optics": {"near_m": near, "far_m": far}}
    return View.from_record(record, where="shared rig")


def mask_summary(mask):
    """Independent area, centroid and half-open box of a mask."""
    rows, columns = np.nonzero(mask)
    return (int(rows.size),
            (float((columns + 0.5).mean()), float((rows + 0.5).mean())),
            [int(columns.min()), int(rows.min()), int(columns.max()) + 1, int(rows.max()) + 1])


def frame():
    """A real uint8 HxWx3 raster. The check reads geometry from the mask, not from colour."""
    return np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)


def facts_of(number, *, left, right, plane=(0.0, 0.0, 1.2), forward=(0.0, 1.0, 0.0),
             up=(0.0, 0.0, 1.0), normal=None, rest=None, drop=()):
    """Per-frame facts shaped like `rp4.sn-view-u1b.frame/v1`."""
    eyes = {
        "Right": {"bone": "VIEW | Right ocular", "mesh": "FACE | Right eye",
                  "position_m": list(right), "lens_landmark_m": list(right),
                  "axis_world": [0.0, 1.0, 0.0], "aim_error_deg": 0.0},
        "Left": {"bone": "VIEW | Left ocular", "mesh": "FACE | Left eye",
                 "position_m": list(left), "lens_landmark_m": list(left),
                 "axis_world": [0.0, 1.0, 0.0], "aim_error_deg": 0.0},
    }
    face_axis = {"visor_landmark_m": list(plane), "head_forward_world": list(forward),
                 "body_forward_world": list(forward), "head_relative_yaw_deg": 0.0}
    if up is not None:
        face_axis["head_up_world"] = list(up)
    if normal is not None:
        face_axis["sagittal_normal_world"] = list(normal)
    document = {"schema": "rp4.sn-view-u1b.frame/v1", "frame": number, "seconds": 0.0,
                "camera": {"object": "CINE B", "world_from_camera": camera(),
                           "lens_mm": 36.0, "sensor_mm": [36.0, 24.0],
                           "sensor_fit": "AUTO", "shift_xy": [0.0, 0.0]},
                "eyes": eyes, "face_axis": face_axis,
                "play_cap_position_m": [0.0, 0.4, 0.9]}
    for key in drop:
        document.pop(key, None)
        face_axis.pop(key, None)
    return document


class Fixture:
    """The four inputs of `evaluate`, assembled once per test."""

    def __init__(self, *, number=1, left=(-0.070, 0.0, 1.2), right=(0.070, 0.0, 1.2),
                 distance=3.2, masks=None, shot_value=None, rest=None, facts=None,
                 frames=None):
        self.number = number
        self.left = left
        self.right = right
        self.facts_document = facts if facts is not None else facts_of(
            number, left=left, right=right,
            plane=(0.0, 0.0, 1.2), forward=(0.0, 1.0, 0.0))
        if masks is None:
            masks = {(number, "eye-left"): disc(*project(left, distance)),
                     (number, "eye-right"): disc(*project(right, distance))}
        self.masks = masks
        self.rest = REST if rest is None else rest
        self.frames = [(number, frame())] if frames is None else frames
        self.shot = shot(distance) if shot_value is None else shot_value

    def facts(self):
        document = self.facts_document
        number = self.number
        masks = dict(self.masks)
        rest = copy.deepcopy(self.rest)

        class Facts:
            rest_reads = 0

            def __getitem__(self, key):
                # Keyed on the frame: the section says `facts[n]`, so another key is absent.
                if key != number:
                    raise KeyError(key)
                return document

            @property
            def rest(self):
                self.rest_reads += 1
                return rest

            def mask(self, key, side):
                return masks[(key, side)]

        return Facts()

    def view(self):
        value = self.shot
        number = self.number

        class View:
            def __call__(self, key, what):
                if key != number:
                    raise KeyError(key)
                if what != "shot":
                    raise KeyError(what)
                return value

        return View()

    def params(self, **overrides):
        value = {"id": "eye_symmetry", "frames": [self.number], "subject": "hero"}
        value.update(overrides)
        return value

    def evaluate(self, **overrides):
        return evaluate(self.frames, self.facts(), self.view(),
                        {"id": "eye_symmetry", "frames": [self.number], **overrides})


def twelve_mm_fixture():
    """One eye 12 mm off the mirror, honest facts, equal visible areas.

    At 2.56 m the shared rig spans 250 px per metre, so 12 mm is exactly 3 px and both eye
    centres stay on a rasterisable half pixel, which keeps both masks equal.
    """
    distance = 2.56
    left = (-0.058, 0.0, 1.2)
    right = (0.070, 0.0, 1.2)
    masks = {(1, "eye-left"): disc(*project(left, distance)),
             (1, "eye-right"): disc(*project(right, distance))}
    return Fixture(left=left, right=right, distance=distance, masks=masks)


def metrics(result):
    return {entry["metric"]: entry for entry in result["evidence"]}


def residual(result, fact):
    for entry in result["facts_crosscheck"]:
        if entry["fact"] == fact:
            return entry
    raise AssertionError("no %r crosscheck" % fact)


def oblique_fixture():
    yaw, pitch, roll = (math.radians(angle) for angle in (35.0, -12.0, 7.0))
    ry = np.array([[math.cos(yaw), 0.0, math.sin(yaw)], [0.0, 1.0, 0.0],
                   [-math.sin(yaw), 0.0, math.cos(yaw)]])
    rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(pitch), -math.sin(pitch)],
                   [0.0, math.sin(pitch), math.cos(pitch)]])
    rz = np.array([[math.cos(roll), -math.sin(roll), 0.0],
                   [math.sin(roll), math.cos(roll), 0.0], [0.0, 0.0, 1.0]])
    lateral, forward, up = (rz @ ry @ rx).T
    pivot = np.array([0.060, 0.020, 1.240])
    left = tuple(pivot - 0.070 * lateral)
    right = tuple(pivot + 0.070 * lateral)
    document = facts_of(1, left=left, right=right, plane=tuple(pivot),
                        forward=tuple(forward), up=tuple(up))
    return Fixture(left=left, right=right, facts=document)


class PositiveTests(unittest.TestCase):
    def test_axis_aligned_mirror_passes(self):
        fixture = Fixture()
        result = fixture.evaluate()
        self.assertEqual(result["id"], "eye_symmetry")
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(set(metrics(result)),
                         {"eye_mask_area_px", "eye_mirror_mm", "eye_mirror_rest_mm", "eye_mirror_px"})
        areas = [entry for entry in result["evidence"] if entry["metric"] == "eye_mask_area_px"]
        self.assertEqual([entry["value"] for entry in areas], [208.0, 208.0])
        self.assertEqual([entry["threshold"] for entry in areas], [100.0, 100.0])
        boxes = [entry["bbox"] for entry in areas]
        self.assertEqual(boxes[0], [0, 0, 16, 16])
        self.assertEqual(boxes[1], [28, 0, 44, 16])
        self.assertEqual(residual(result, "lens_centroid_mirror_px_reverse")["error_px"], 0.0)
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)
        self.assertAlmostEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0, places=9)
        self.assertAlmostEqual(metrics(result)["eye_mirror_px"]["value"], 0.0, places=9)
        self.assertEqual(metrics(result)["eye_mirror_mm"]["threshold"], 1.0)
        self.assertEqual(metrics(result)["eye_mirror_px"]["threshold"], 1.0)
        self.assertIn("within", result["reason"])

    def test_oblique_mirrored_eyes_pass(self):
        fixture = oblique_fixture()
        left, right = fixture.left, fixture.right
        pivot = fixture.facts_document["face_axis"]["visor_landmark_m"]
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "pass")
        self.assertLessEqual(metrics(result)["eye_mirror_mm"]["value"], 1e-9)
        self.assertLessEqual(metrics(result)["eye_mirror_px"]["value"], 0.5)
        # A hardcoded X flip, or the rest plane through the world origin, is not the posed plane.
        def mirror(point, origin, normal):
            normal = np.asarray(normal, dtype=float)
            normal = normal / np.linalg.norm(normal)
            offset = float(np.dot(np.asarray(point) - np.asarray(origin), normal))
            return tuple(np.asarray(point) - 2.0 * offset * normal)
        x_flip_mm = 1000.0 * float(np.linalg.norm(
            np.asarray(mirror(left, pivot, (1.0, 0.0, 0.0))) - np.asarray(right)))
        rest_flip_mm = 1000.0 * float(np.linalg.norm(
            np.asarray(mirror(left, (0.0, 0.0, 1.2), (1.0, 0.0, 0.0))) - np.asarray(right)))
        self.assertGreater(x_flip_mm, 5.0)
        self.assertGreater(rest_flip_mm, 5.0)

    def test_caller_view_projection_passes(self):
        def delegated(point):
            return {"px": list(project(tuple(point))), "status": "in_frame"}
        fixture = Fixture(shot_value=shot(project=delegated))
        result = fixture.evaluate(origin="fixture")
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)

    def test_thresholds_are_echoed_from_params(self):
        fixture = twelve_mm_fixture()
        result = fixture.evaluate(mirror_mm=13.0, tolerance_px=3.5)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 12.0)
        self.assertEqual(metrics(result)["eye_mirror_mm"]["threshold"], 13.0)
        self.assertEqual(metrics(result)["eye_mirror_px"]["threshold"], 3.5)
        self.assertGreaterEqual(result["confidence"], 0.0)
        self.assertLess(result["confidence"], 1.0)

    def test_rest_baseline_is_read_once_and_reported_as_evidence(self):
        for baseline in (REST["eye_mirror_error_mm"], 2.0):
            with self.subTest(baseline=baseline):
                fixture = Fixture(rest={**REST, "eye_mirror_error_mm": baseline})
                facts = fixture.facts()
                result = evaluate(fixture.frames, facts, fixture.view(),
                                  fixture.params(mirror_mm=0.75))
                self.assertEqual(facts.rest_reads, 1)
                self.assertEqual(result["verdict"], "pass")
                rows = metrics(result)
                self.assertEqual(rows["eye_mirror_mm"]["value"], 0.0)
                self.assertEqual(rows["eye_mirror_rest_mm"], {
                    "frame": 1, "bbox": [0, 0, 44, 16], "metric": "eye_mirror_rest_mm",
                    "value": baseline, "threshold": 0.75, "image": "",
                })
                self.assertEqual(len(result["facts_crosscheck"]), 2)

    def test_nested_question_params_are_honoured(self):
        fixture = twelve_mm_fixture()
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(),
                          {"id": "eye_symmetry", "frames": [1],
                           "params": {"mirror_mm": 13.0, "tolerance_px": 3.5}})
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(metrics(result)["eye_mirror_mm"]["threshold"], 13.0)
        self.assertEqual(metrics(result)["eye_mirror_px"]["threshold"], 3.5)

    def test_first_supplied_frame_is_used_without_a_request(self):
        fixture = Fixture(number=3)
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(),
                          {"id": "eye_symmetry"})
        self.assertEqual(result["verdict"], "pass")

    def test_plain_python_raster_and_masks_pass(self):
        small = [(1, [[[0, 0, 0] for _ in range(64)] for _ in range(36)])]
        masks = {(1, "eye-left"): [[(x - 20) ** 2 + (y - 18) ** 2 <= 4
                                    for x in range(64)] for y in range(36)],
                 (1, "eye-right"): [[(x - 44) ** 2 + (y - 18) ** 2 <= 4
                                     for x in range(64)] for y in range(36)]}
        document = facts_of(1, left=(-0.070, 0.0, 1.2), right=(0.070, 0.0, 1.2))
        fixture = Fixture(facts=document, masks=masks, frames=small,
                          shot_value={"project": lambda point: (32.0 + point[0] / 0.07 * 12.0,
                                                               18.0),
                                      "width": 64, "height": 36})
        result = fixture.evaluate(min_eye_area_px=1.0)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(metrics(result)["eye_mask_area_px"]["value"], 13.0)

    def test_uint8_uint16_and_index_pass_values_pass(self):
        # The adapter hands over decoded pass values undecoded: the lane's eye mattes are
        # L-mode 8-bit 0/255 (view-u1b/media.py:305 binarises them with `> 10`), a bound index
        # pass codes the eye as 1..4, and a wider pass may be uint16. All three carry 208 px.
        for label, kind, ink in (("uint8 0/255", np.uint8, 255),
                                 ("uint16 0/255", np.uint16, 255),
                                 ("index 0/2", np.uint8, 2)):
            with self.subTest(label):
                masks = {(1, "eye-left"): disc(306.0, 180.0).astype(kind) * ink,
                         (1, "eye-right"): disc(334.0, 180.0).astype(kind) * ink}
                result = Fixture(masks=masks).evaluate()
                self.assertEqual(result["verdict"], "pass")
                self.assertEqual(result["confidence"], 1.0)
                areas = [entry["value"] for entry in result["evidence"]
                         if entry["metric"] == "eye_mask_area_px"]
                self.assertEqual(areas, [208.0, 208.0])
                self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
                self.assertEqual(metrics(result)["eye_mirror_px"]["value"], 0.0)

    def test_delegated_view_module_shape_passes(self):
        # The house surface: view(n, "shot") returns an object with project(world) ->
        # (pixel, depth_m, status), pixel first.
        fixture = Fixture(shot_value=DelegatedShot())
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(residual(result, "lens_centroid_mirror_px_reverse")["error_px"], 0.0)
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)
        self.assertEqual(metrics(result)["eye_mirror_px"]["value"], 0.0)

    def test_delegated_numpy_pixel_pair_passes(self):
        def delegated(point):
            return {"px": np.asarray(project(tuple(point)), dtype=float), "status": "in_frame"}
        fixture = Fixture(shot_value={"project": delegated})
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)

    def test_vertical_offset_is_measured_not_centred(self):
        # Both eyes 5 cm above the camera height project to y = 170, so the vertical axis of
        # the matrix projection is observable: a fixture on the centre line would hide a flip.
        left, right = (-0.070, 0.0, 1.25), (0.070, 0.0, 1.25)
        masks = {(1, "eye-left"): disc(*project(left)),
                 (1, "eye-right"): disc(*project(right))}
        self.assertEqual(project(left), (306.0, 170.0))
        self.assertEqual(project(right), (334.0, 170.0))
        self.assertEqual(mask_summary(masks[(1, "eye-right")])[1], (334.0, 170.0))
        fixture = Fixture(left=left, right=right, masks=masks,
                          facts=facts_of(1, left=left, right=right, plane=(0.0, 0.0, 1.25)))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
        self.assertEqual(metrics(result)["eye_mirror_px"]["value"], 0.0)
        self.assertEqual(residual(result, "lens_centroid_mirror_px_reverse")["observed_px"],
                         [306.0, 170.0])
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["observed_px"],
                         [334.0, 170.0])
        self.assertEqual([entry["value"] for entry in result["evidence"]
                          if entry["metric"] == "eye_mask_area_px"], [208.0, 208.0])


class NegativeTests(unittest.TestCase):
    def test_twelve_mm_eye_offset_fails_and_reopens_both_residuals(self):
        fixture = twelve_mm_fixture()
        left_area, left_centroid, left_box = mask_summary(fixture.masks[(1, "eye-left")])
        right_area, right_centroid, right_box = mask_summary(fixture.masks[(1, "eye-right")])
        # Honest facts: the moved eye's own landmark projects onto its own observed centroid.
        self.assertLessEqual(abs(left_centroid[0] - project(fixture.left, 2.56)[0]), 1e-9)
        self.assertEqual(left_area, right_area)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(len(result["facts_crosscheck"]), 2)
        rows = metrics(result)
        mirror_mm = rows["eye_mirror_mm"]
        mirror_px = rows["eye_mirror_px"]
        self.assertEqual(mirror_mm["value"], 12.0)
        self.assertIn("eye_mirror_rest_mm", rows)
        self.assertEqual(rows["eye_mirror_rest_mm"]["value"], REST["eye_mirror_error_mm"])
        self.assertEqual(mirror_px["value"], 3.0)
        self.assertEqual(mirror_mm["threshold"], 1.0)
        self.assertEqual(mirror_px["threshold"], 1.0)
        for fact, observed in (("lens_centroid_mirror_px", right_centroid),
                               ("lens_centroid_mirror_px_reverse", left_centroid)):
            row = residual(result, fact)
            self.assertEqual(row["error_px"], 3.0)
            self.assertEqual(row["observed_px"], list(observed))
        self.assertIn("12.000 mm", result["reason"])
        self.assertIn("3.000 px", result["reason"])
        areas = [entry["value"] for entry in result["evidence"]
                 if entry["metric"] == "eye_mask_area_px"]
        self.assertEqual(areas, [float(left_area), float(right_area)])
        x0, y0 = min(left_box[0], right_box[0]), min(left_box[1], right_box[1])
        self.assertEqual([entry["bbox"] for entry in result["evidence"]
                          if entry["metric"] == "eye_mask_area_px"],
                         [[x - x0, y - y0, x_end - x0, y_end - y0]
                          for x, y, x_end, y_end in (left_box, right_box)])
        self.assertGreater(result["confidence"], 0.9)

    def test_millimetre_gate_fails_alone(self):
        right = (0.070, 0.0015, 1.2)
        fixture = Fixture(right=right)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "fail")
        self.assertGreater(metrics(result)["eye_mirror_mm"]["value"], 1.0)
        self.assertLess(residual(result, "lens_centroid_mirror_px")["error_px"], 1.0)

    def test_pixel_gate_fails_alone_with_a_tight_tolerance(self):
        right = (0.0709, 0.0, 1.2)
        fixture = Fixture(right=right)
        result = fixture.evaluate(tolerance_px=0.1)
        self.assertEqual(result["verdict"], "fail")
        self.assertLess(metrics(result)["eye_mirror_mm"]["value"], 1.0)
        self.assertGreater(residual(result, "lens_centroid_mirror_px")["error_px"], 0.1)

    def test_missing_eye_is_unknown(self):
        fixture = Fixture()
        document = fixture.facts_document
        del document["eyes"]["Left"]
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(), fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("eye-left", result["reason"])
        self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
        self.assertEqual(result["evidence"][0]["value"], 640.0 * 360.0)
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, 640, 360])

    def test_eye_without_a_lens_landmark_is_unknown(self):
        fixture = Fixture()
        entry = fixture.facts_document["eyes"]["Right"]
        entry.pop("lens_landmark_m")
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(), fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("lens_landmark_m", result["reason"])

    def test_missing_posed_plane_is_unknown(self):
        fixture = Fixture()
        axis = fixture.facts_document["face_axis"]
        axis.pop("head_forward_world")
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(),
                          fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("posed sagittal plane", result["reason"])

    def test_missing_or_malformed_rest_baseline_is_unknown(self):
        for rest in (None, {}, {"eye_mirror_error_mm": None}, {"eye_mirror_error_mm": True},
                     {"eye_mirror_error_mm": -1.0}, {"eye_mirror_error_mm": math.nan},
                     {"eye_mirror_error_mm": math.inf}, {"eye_mirror_error_mm": "0.0"},
                     {"eye_mirror_error_mm": 10 ** 400}):
            with self.subTest(rest=rest):
                fixture = Fixture()
                fixture.rest = rest
                result = fixture.evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("eye_mirror_error_mm", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
                self.assertEqual(result["evidence"][0]["bbox"], [0, 0, 44, 16])
                self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
                self.assertNotIn("eye_mirror_rest_mm", metrics(result))

    def test_degenerate_posed_plane_is_unknown(self):
        fixture = Fixture()
        fixture.facts_document["face_axis"]["head_forward_world"] = [0.0, 0.0, 1.0]
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(), fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("degenerate", result["reason"])

    def test_oblique_pose_without_head_up_is_unknown(self):
        fixture = oblique_fixture()
        axis = fixture.facts_document["face_axis"]
        up = axis.pop("head_up_world")
        for neutral_frame_up in (False, True):
            with self.subTest(neutral_frame_up=neutral_frame_up):
                if neutral_frame_up:
                    fixture.facts_document["up_world"] = REST["up_world"]
                result = fixture.evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("posed sagittal plane", result["reason"])
                self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
                self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH, HEIGHT])
        # A recorded normal resolves the same pose without head_up_world.
        axis["sagittal_normal_world"] = np.cross(axis["head_forward_world"], up).tolist()
        self.assertEqual(fixture.evaluate()["verdict"], "pass")

    def test_non_in_frame_is_unknown(self):
        # The head plane sits 1.5 m away from both eyes, so the reflection lands at x=3.07 m,
        # which projects to 934 px, outside the 640 px raster: the measurement is not inspectable.
        fixture = Fixture(facts=facts_of(1, left=(-0.070, 0.0, 1.2), right=(0.070, 0.0, 1.2),
                                         plane=(1.5, 0.0, 1.2)))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("non_in_frame", result["reason"])
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, 640, 360])

    def test_original_left_landmark_outside_crop_is_unknown(self):
        fixture = Fixture()
        left = (-1.7, 0.0, 1.2)
        fixture.facts_document["eyes"]["Left"]["lens_landmark_m"] = list(left)
        # The plane still reflects left onto the in-frame right landmark.
        fixture.facts_document["face_axis"]["visor_landmark_m"] = [-0.815, 0.0, 1.2]
        self.assertLess(project(left)[0], 0.0)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("the left lens landmark is non_in_frame:", result["reason"])
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH, HEIGHT])
        self.assertEqual(result["facts_crosscheck"], [])

    def test_empty_eye_mask_is_unknown_and_keeps_the_opened_residual(self):
        fixture = Fixture()
        fixture.masks[(1, "eye-right")] = np.zeros((HEIGHT, WIDTH), dtype=bool)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("eye-right mask", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
        self.assertEqual(metrics(result)["eye_mirror_mm"]["threshold"], 1.0)
        self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, 16, 16])

    def test_absent_mask_is_unknown(self):
        fixture = twelve_mm_fixture()
        del fixture.masks[(1, "eye-left")]
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("the eye-left mask is absent", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 12.0)
        self.assertEqual(metrics(result)["eye_mirror_mm"]["threshold"], 1.0)

    def test_mask_below_the_floor_is_unknown_until_the_floor_is_lowered(self):
        fixture = Fixture()
        fixture.masks[(1, "eye-right")] = disc(*project(fixture.right), radius=1.6)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("below the 100 px floor", result["reason"])
        lowered = fixture.evaluate(min_eye_area_px=1.0)
        self.assertEqual(lowered["verdict"], "pass")

    def test_missing_frame_is_unknown(self):
        fixture = Fixture(number=2)
        result = evaluate(fixture.frames, fixture.facts(), fixture.view(),
                          {"id": "eye_symmetry", "frames": [1]})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("frame 1", result["reason"])
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, 0, 0])
        self.assertEqual(result["evidence"][0]["value"], 0.0)

    def test_missing_view_is_unknown(self):
        fixture = Fixture()
        result = evaluate(fixture.frames, fixture.facts(), lambda key, what: None,
                          fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no calibrated shot", result["reason"])

    def test_raising_view_is_unknown(self):
        fixture = Fixture()

        def view(key, what):
            raise KeyError(key)
        result = evaluate(fixture.frames, fixture.facts(), view, fixture.params())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no calibrated shot", result["reason"])

    def test_view_raster_mismatch_is_unknown(self):
        fixture = Fixture(shot_value=shot(width=1280, height=720))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("does not match", result["reason"])

    def test_lens_shift_is_refused(self):
        fixture = Fixture(shot_value=shot(shift_xy=[0.1, 0.0]))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("lens shift", result["reason"])

    def test_shot_without_a_camera_is_unknown(self):
        fixture = Fixture(shot_value={"lens_mm": 36.0, "sensor_mm": [36.0, 24.0]})
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("world_from_camera", result["reason"])

    def test_non_positive_depth_is_unknown(self):
        fixture = Fixture()
        behind = (-0.070, -4.0, 1.2)
        fixture.facts_document["eyes"]["Left"]["lens_landmark_m"] = list(behind)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("behind the camera", result["reason"])

    def test_zero_valued_uint8_mask_is_empty_and_unknown(self):
        # A present, full-size pass that covers nothing is empty, not a symmetric pair.
        fixture = Fixture(masks={(1, "eye-left"): disc(306.0, 180.0).astype(np.uint8) * 255,
                                 (1, "eye-right"): np.zeros((HEIGHT, WIDTH), dtype=np.uint8)})
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("the eye-right mask is empty", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
        self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
        self.assertEqual([entry["value"] for entry in result["evidence"]
                          if entry["metric"] == "eye_mask_area_px"], [208.0])

    def test_empty_cropped_masks_have_no_area_or_centroids(self):
        for shape, reason in (((16, 16), "is empty"), ((16, 16, 1), "is not a mask grid")):
            with self.subTest(shape=shape):
                empty = np.zeros(shape, dtype=np.uint8)
                masks = {(1, "eye-left"): {"mask": empty, "x0": 298, "y0": 172},
                         (1, "eye-right"): {"mask": empty, "x0": 326, "y0": 172}}
                result = Fixture(masks=masks).evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("the eye-left mask " + reason, result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
                self.assertNotIn("eye_mask_area_px", metrics(result))

    def test_ragged_cropped_mask_is_unknown(self):
        grid = [[1] * 16 for _ in range(16)]
        grid[-1].pop()
        fixture = Fixture()
        fixture.masks[(1, "eye-left")] = {"mask": grid, "x0": 298, "y0": 172}
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("the eye-left mask is not a mask grid", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual([row["value"] for row in result["evidence"]
                          if row["metric"] == "eye_mask_area_px"], [208.0])

    def test_displaced_eye_mask_fails_the_pixel_gate_only(self):
        # Symmetric, equal-area facts: the right mask alone is drawn 2 px off the projection
        # of its own landmark, so only the observed-centroid residual can see the defect.
        masks = {(1, "eye-left"): disc(306.0, 180.0),
                 (1, "eye-right"): disc(336.0, 180.0)}
        fixture = Fixture(masks=masks)
        observed_area, observed_centroid, _ = mask_summary(masks[(1, "eye-right")])
        projected = project(fixture.right)
        self.assertEqual(projected, (334.0, 180.0))
        self.assertEqual(observed_centroid, (336.0, 180.0))
        self.assertEqual(observed_area, 208)
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "fail")
        mirror_mm = metrics(result)["eye_mirror_mm"]
        mirror_px = metrics(result)["eye_mirror_px"]
        self.assertEqual(mirror_mm["value"], 0.0)
        self.assertEqual(mirror_px["value"], 2.0)
        self.assertLessEqual(mirror_mm["value"], mirror_mm["threshold"])
        self.assertGreater(mirror_px["value"], mirror_px["threshold"])
        # The pixel residual is the projection against the mask centroid, not two projections.
        row = residual(result, "lens_centroid_mirror_px")
        self.assertEqual(row["error_px"], 2.0)
        self.assertEqual(row["observed_px"], list(observed_centroid))
        self.assertNotEqual(row["observed_px"], list(projected))
        self.assertEqual(residual(result, "lens_centroid_mirror_px_reverse")["error_px"], 0.0)
        self.assertEqual([entry["value"] for entry in result["evidence"]
                          if entry["metric"] == "eye_mask_area_px"], [208.0, 208.0])
        self.assertIn("0.000 mm", result["reason"])
        self.assertIn("2.000 px", result["reason"])

    def test_displaced_or_duplicated_left_mask_fails_the_pixel_gate(self):
        for centre, error in ((308.0, 2.0), (334.0, 28.0)):
            with self.subTest(centre=centre):
                fixture = Fixture()
                fixture.masks[(1, "eye-left")] = disc(centre)
                result = fixture.evaluate()
                self.assertEqual(result["verdict"], "fail")
                self.assertEqual(metrics(result)["eye_mirror_mm"]["value"], 0.0)
                self.assertEqual(metrics(result)["eye_mirror_px"]["value"], error)
                self.assertEqual([entry["value"] for entry in result["evidence"]
                                  if entry["metric"] == "eye_mask_area_px"], [208.0, 208.0])
                row = residual(result, "lens_centroid_mirror_px_reverse")
                self.assertEqual(row["projected_px"], [306.0, 180.0])
                self.assertEqual(row["observed_px"], [centre, 180.0])
                self.assertEqual(row["error_px"], error)
                self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)

    def assert_delegated_status_refusal(self, status):
        fixture = Fixture(shot_value=DelegatedShot(status=status))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("non_in_frame", result["reason"])
        self.assertIn(status, result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH, HEIGHT])

    def test_delegated_behind_is_unknown(self):
        self.assert_delegated_status_refusal("behind")

    def test_delegated_outside_crop_is_unknown(self):
        self.assert_delegated_status_refusal("outside_crop")

    def test_delegated_clipped_depth_is_unknown(self):
        self.assert_delegated_status_refusal("clipped_depth")

    def test_delegated_noncanonical_status_is_unknown_even_with_pixel(self):
        def delegated(point):
            return {"px": project(point), "status": "visible"}

        result = Fixture(shot_value={"project": delegated}).evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("non_in_frame", result["reason"])
        self.assertIn("visible", result["reason"])

    def test_delegated_null_status_is_unknown_even_with_pixel(self):
        for make_result in (lambda pixel: (pixel, 3.2, None),
                            lambda pixel: (*pixel, None),
                            lambda pixel: {"px": pixel, "status": None}):
            with self.subTest(result=make_result((306.0, 180.0))):
                def delegated(point):
                    return make_result(project(point))

                result = Fixture(shot_value={"project": delegated}).evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("non_in_frame", result["reason"])
                self.assertIn("None", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])
                self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH, HEIGHT])

        legacy = Fixture(shot_value={"project": lambda point: (project(point), 3.2)}).evaluate()
        self.assertEqual(legacy["verdict"], "pass")
        self.assertEqual(residual(legacy, "lens_centroid_mirror_px")["error_px"], 0.0)

    def test_delegated_projection_failure_is_unknown(self):
        fixture = Fixture(shot_value=RaisingShot())
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("rejected the world point", result["reason"])

    def test_delegated_malformed_pixel_is_unknown(self):
        for malformed in ({"x": 1.0, "y": 2.0}, [334.0, math.inf]):
            with self.subTest(malformed=malformed):
                def delegated(point):
                    return {"px": malformed, "status": "in_frame"}
                result = Fixture(shot_value={"project": delegated}).evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertEqual(result["facts_crosscheck"], [])

    def test_delegated_three_component_pixels_are_unknown(self):
        def mapping(point):
            return {"px": [*project(point), 3.2], "status": "in_frame"}

        def triple(point):
            return ([*project(point), 3.2], 3.2, "in_frame")

        for delegated in (mapping, triple):
            with self.subTest(shape=delegated.__name__):
                result = Fixture(shot_value={"project": delegated}).evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertEqual(result["facts_crosscheck"], [])

    def test_pixel_aspect_other_than_one_is_refused(self):
        fixture = Fixture(shot_value=shot(pixel_aspect=2.0))
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("pixel aspect", result["reason"])
        # A shot-level refusal is not dressed up as a landmark failure.
        self.assertNotIn("landmark is", result["reason"])

    def test_two_frame_stream_is_keyed_on_the_requested_frame(self):
        # Frame 2 is symmetric, frame 1 is 12 mm off: a check that asks for the wrong key
        # gets the wrong verdict or no facts at all.
        documents = {1: facts_of(1, left=(-0.058, 0.0, 1.2), right=(0.070, 0.0, 1.2)),
                     2: facts_of(2, left=(-0.070, 0.0, 1.2), right=(0.070, 0.0, 1.2))}
        masks = {(frame, side): disc(*project(documents[frame]["eyes"][key]["lens_landmark_m"]))
                 for frame in (1, 2)
                 for side, key in (("eye-left", "Left"), ("eye-right", "Right"))}
        shots = {1: shot(), 2: shot()}
        frames = [(1, frame()), (2, frame())]

        class Facts:
            def __getitem__(self, key):
                return documents[key]

            @property
            def rest(self):
                return REST

            def mask(self, key, side):
                return masks[(key, side)]

        class View:
            def __call__(self, key, what):
                if what != "shot":
                    raise KeyError(what)
                return shots[key]

        second = evaluate(frames, Facts(), View(), {"id": "eye_symmetry", "frames": [2]})
        self.assertEqual(second["verdict"], "pass")
        self.assertEqual({entry["frame"] for entry in second["evidence"]}, {2})
        first = evaluate(frames, Facts(), View(), {"id": "eye_symmetry", "frames": [1]})
        self.assertEqual(first["verdict"], "fail")
        self.assertEqual({entry["frame"] for entry in first["evidence"]}, {1})


class IntegrationTests(unittest.TestCase):
    """The check on the accepted adapter's own types and pass encoding, not on stubs."""

    @staticmethod
    def facts(document, masks):
        class Facts:
            def __getitem__(self, key):
                if key != 1:
                    raise KeyError(key)
                return document

            @property
            def rest(self):
                return REST

            def mask(self, key, side):
                return masks[(key, side)]

        return Facts()

    @staticmethod
    def view(shot):
        def view(key, what):
            if key != 1 or what != "shot":
                raise KeyError((key, what))
            return shot
        return view

    def test_adapter_view_and_uint8_mattes_pass(self):
        document = facts_of(1, left=(-0.070, 0.0, 1.2), right=(0.070, 0.0, 1.2))
        masks = {(1, "eye-left"): disc(306.0, 180.0).astype(np.uint8) * 255,
                 (1, "eye-right"): disc(334.0, 180.0).astype(np.uint8) * 255}
        shot = adapter_view()
        result = evaluate([(1, frame())], self.facts(document, masks), self.view(shot),
                          {"id": "eye_symmetry", "frames": [1]})
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(residual(result, "lens_centroid_mirror_px_reverse")["error_px"], 0.0)
        self.assertEqual(residual(result, "lens_centroid_mirror_px")["error_px"], 0.0)
        self.assertEqual([entry["value"] for entry in result["evidence"]
                          if entry["metric"] == "eye_mask_area_px"], [208.0, 208.0])
        # The adapter projects the same rig independently of the check.
        pixel, _, status = shot.project([0.070, 0.0, 1.2])
        self.assertEqual(status, "in_frame")
        self.assertAlmostEqual(pixel[0], 334.0, places=9)
        self.assertAlmostEqual(pixel[1], 180.0, places=9)

    def test_declared_clip_interval_matches_adapter_view(self):
        for near, far, status in ((3.3, 100.0, "clipped_depth"), (0.1, 3.0, "clipped_depth"),
                                  (3.2, 100.0, "in_frame"), (0.1, 3.2, "in_frame")):
            for make_shot in (shot, adapter_view):
                with self.subTest(near=near, far=far, shot=make_shot.__name__):
                    fixture = Fixture(shot_value=make_shot(near=near, far=far))
                    result = fixture.evaluate()
                    if status == "in_frame":
                        self.assertEqual(result["verdict"], "pass")
                        self.assertEqual(len(result["facts_crosscheck"]), 2)
                    else:
                        self.assertEqual(result["verdict"], "unknown")
                        self.assertIn("non_in_frame", result["reason"])
                        self.assertIn("clipped_depth", result["reason"])
                        self.assertEqual(result["facts_crosscheck"], [])
                        self.assertEqual(result["evidence"][0]["metric"], "inspected_roi_px")
                        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH, HEIGHT])

    def test_malformed_mapping_clip_interval_is_unknown(self):
        for overrides in ({"near": None}, {"near": True}, {"far": math.nan}, {"far": math.inf},
                          {"near": -0.5}, {"near": 3.2, "far": 3.2}):
            with self.subTest(overrides=overrides):
                result = Fixture(shot_value=shot(**overrides)).evaluate()
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("malformed depth clip interval", result["reason"])
                self.assertEqual(result["facts_crosscheck"], [])

    def test_adapter_view_raster_mismatch_is_unknown(self):
        rgb = np.zeros((HEIGHT, WIDTH + 1, 3), dtype=np.uint8)
        fixture = Fixture(shot_value=adapter_view(), frames=[(1, rgb)])
        result = fixture.evaluate()
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("raster 640x360 does not match the 641x360 frame", result["reason"])
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(result["evidence"][0]["bbox"], [0, 0, WIDTH + 1, HEIGHT])

    def test_calibrated_shots_match_cropped_frame_and_masks(self):
        crop = (298, 172, 342, 188)
        x0, y0, x1, y1 = crop
        adapter = adapter_view(crop=crop)
        self.assertEqual(adapter.project([0.070, 0.0, 1.2])[0], (36.0, 8.0))
        for label, cropped_shot in (("adapter", adapter), ("matrix", shot(crop=crop))):
            with self.subTest(shot=label):
                fixture = Fixture(shot_value=cropped_shot,
                                  frames=[(1, frame()[y0:y1, x0:x1])])
                fixture.masks = {role: mask[y0:y1, x0:x1] for role, mask in fixture.masks.items()}
                result = fixture.evaluate()
                self.assertEqual(result["verdict"], "pass")
                for fact, centre in (("lens_centroid_mirror_px", [334.0, 180.0]),
                                     ("lens_centroid_mirror_px_reverse", [306.0, 180.0])):
                    row = residual(result, fact)
                    self.assertEqual(row["projected_px"], centre)
                    self.assertEqual(row["observed_px"], centre)
                    self.assertEqual(row["error_px"], 0.0)
                self.assertEqual([entry["bbox"] for entry in result["evidence"]
                                  if entry["metric"] == "eye_mask_area_px"],
                                 [[0, 0, 16, 16], [28, 0, 44, 16]])

    def test_adapter_status_behind_is_unknown(self):
        document = facts_of(1, left=(-0.070, -4.0, 1.2), right=(0.070, -4.0, 1.2))
        masks = {(1, "eye-left"): disc(306.0, 180.0).astype(np.uint8) * 255,
                 (1, "eye-right"): disc(334.0, 180.0).astype(np.uint8) * 255}
        result = evaluate([(1, frame())], self.facts(document, masks),
                          self.view(adapter_view()), {"id": "eye_symmetry", "frames": [1]})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("non_in_frame", result["reason"])
        self.assertIn("behind", result["reason"])


class ContractTests(unittest.TestCase):
    def test_non_fixture_requests_are_refused_before_inputs(self):
        class Untouchable:
            def __iter__(self):
                raise AssertionError("read frames before refusing the request")

            def __getitem__(self, number):
                raise AssertionError("read facts before refusing the request")

            @property
            def rest(self):
                raise AssertionError("read rest facts before refusing the request")

            def mask(self, number, role):
                raise AssertionError("read masks before refusing the request")

            def __call__(self, number, role):
                raise AssertionError("read view before refusing the request")

        inputs = Untouchable()
        requests = [{"origin": "capture"}, {"id": KIND, "origin": "capture"},
                    {"id": KIND, "origin": "live"}]
        requests.extend({"id": KIND, "origin": "fixture", key: None}
                        for key in ("media", "capture", "device", "live", "url",
                                    "stream", "session"))
        for request in requests:
            with self.subTest(request=request):
                with self.assertRaisesRegex(RuntimeError, "^LIVE_EXECUTION_PARKED$"):
                    evaluate(inputs, inputs, inputs, request)

    def test_result_carries_exactly_the_contract_keys(self):
        result = Fixture().evaluate()
        self.assertEqual(tuple(sorted(result)), tuple(sorted(RESULT_KEYS)))
        self.assertIn(result["verdict"], VERDICTS)
        self.assertIsInstance(result["confidence"], float)
        self.assertGreaterEqual(result["confidence"], 0.0)
        self.assertLessEqual(result["confidence"], 1.0)
        self.assertEqual(result["reason"], result["reason"].strip())
        self.assertNotIn(". ", result["reason"])
        for entry in result["evidence"]:
            self.assertEqual(tuple(sorted(entry)), tuple(sorted(EVIDENCE_KEYS)))
            self.assertEqual(entry["image"], "")
            self.assertEqual(entry["frame"], 1)
            self.assertIsInstance(entry["value"], float)
            self.assertIsInstance(entry["threshold"], float)
            x0, y0, x1, y1 = entry["bbox"]
            for item in (x0, y0, x1, y1):
                self.assertIs(type(item), int)
            self.assertLess(x0, x1)
            self.assertLess(y0, y1)
            self.assertGreaterEqual(x0, 0)
            self.assertGreaterEqual(y0, 0)
        self.assertEqual([entry["fact"] for entry in result["facts_crosscheck"]],
                         ["lens_centroid_mirror_px", "lens_centroid_mirror_px_reverse"])
        for entry in result["facts_crosscheck"]:
            self.assertEqual(tuple(sorted(entry)), tuple(sorted(CROSSCHECK_KEYS)))
            for key in ("projected_px", "observed_px"):
                self.assertEqual(len(entry[key]), 2)
                for item in entry[key]:
                    self.assertIsInstance(item, float)
            self.assertIsInstance(entry["error_px"], float)
            self.assertIsInstance(entry["tolerance_px"], float)
        self.assertEqual(KIND, "eye_symmetry")

    def test_evidence_boxes_are_crop_local_and_half_open(self):
        fixture = Fixture()
        result = fixture.evaluate()
        _, _, left_box = mask_summary(fixture.masks[(1, "eye-left")])
        _, _, right_box = mask_summary(fixture.masks[(1, "eye-right")])
        crop = [min(left_box[0], right_box[0]), min(left_box[1], right_box[1]),
                max(left_box[2], right_box[2]), max(left_box[3], right_box[3])]
        self.assertEqual(crop, [298, 172, 342, 188])
        areas = [entry for entry in result["evidence"] if entry["metric"] == "eye_mask_area_px"]
        self.assertEqual(areas[0]["bbox"], [left_box[0] - crop[0], left_box[1] - crop[1],
                                            left_box[2] - crop[0], left_box[3] - crop[1]])
        self.assertEqual(areas[1]["bbox"], [right_box[0] - crop[0], right_box[1] - crop[1],
                                            right_box[2] - crop[0], right_box[3] - crop[1]])
        for entry in result["evidence"]:
            if entry["metric"].startswith("eye_mirror"):
                self.assertEqual(entry["bbox"],
                                 [0, 0, crop[2] - crop[0], crop[3] - crop[1]])
        # Half-open: the exclusive edge is one past the last covered column and row.
        self.assertEqual(areas[0]["bbox"][2] - areas[0]["bbox"][0], 16)
        self.assertEqual(areas[0]["bbox"][3] - areas[0]["bbox"][1], 16)

    def test_inputs_are_not_mutated_and_results_repeat(self):
        fixture = Fixture()
        document = copy.deepcopy(fixture.facts_document)
        params = fixture.params()
        first = evaluate(fixture.frames, fixture.facts(), fixture.view(), params)
        first_again = evaluate(fixture.frames, fixture.facts(), fixture.view(), params)
        self.assertEqual(first, first_again)
        self.assertEqual(document, fixture.facts_document)
        self.assertEqual(params, fixture.params())

    def test_params_without_an_id_is_refused(self):
        fixture = Fixture()
        with self.assertRaises(ValueError):
            evaluate(fixture.frames, fixture.facts(), fixture.view(), {"frames": [1]})

    def test_non_string_or_empty_id_is_refused(self):
        fixture = Fixture()
        for value in (None, 42, False, ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                fixture.evaluate(id=value)

    def test_malformed_limits_are_refused(self):
        fixture = Fixture()
        for override in ({"mirror_mm": "1.0"}, {"tolerance_px": -1.0},
                         {"mirror_mm": True}, {"tolerance_px": float("inf")}):
            with self.assertRaises(ValueError):
                fixture.evaluate(**override)

    def test_malformed_frame_requests_are_refused(self):
        fixture = Fixture()
        for requested in ([], [0], ["1"]):
            with self.assertRaises(ValueError):
                evaluate(fixture.frames, fixture.facts(), fixture.view(),
                         {"id": "eye_symmetry", "frames": requested})

    def test_frame_raster_contract_is_enforced(self):
        fixture = Fixture()
        for broken in (np.zeros((HEIGHT, WIDTH), dtype=np.uint8),
                       np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8),
                       np.zeros((HEIGHT, WIDTH, 3), dtype=np.float64),
                       [[[0, 0, 0] for _ in range(4)] for _ in range(2)][:-1] + [[]]):
            with self.assertRaises(ValueError):
                evaluate([(1, broken)], fixture.facts(), fixture.view(), fixture.params())

    def test_extra_frame_raster_dimension_is_refused(self):
        fixture = Fixture()
        broken = np.zeros((HEIGHT, WIDTH, 3, 2), dtype=np.uint8)
        with self.assertRaisesRegex(ValueError, "HxWx3"):
            evaluate([(1, broken)], fixture.facts(), fixture.view(), fixture.params())

    def test_zero_based_and_empty_streams_are_refused(self):
        fixture = Fixture()
        with self.assertRaises(ValueError):
            evaluate([(0, frame())], fixture.facts(), fixture.view(), {"id": "eye_symmetry"})
        with self.assertRaises(ValueError):
            evaluate([], fixture.facts(), fixture.view(), {"id": "eye_symmetry"})


if __name__ == "__main__":
    unittest.main()
