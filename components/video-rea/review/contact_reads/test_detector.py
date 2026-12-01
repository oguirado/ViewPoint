# SPDX-License-Identifier: AGPL-3.0-only
"""Public synthetic controls for the `contact_reads` review detector.

Every number the detector reports is recomputed here from the scene definition and
never from the detector.  The scene is the contract's [TARGET] fixture: an 800x480
panel whose principal point is (400.0, 240.0), a 640 px focal length, a shot camera
3.5 m in front of the PLAY cap looking along +Y with +Z up, so 640 / 3.5 =
182.857143 px/m at the cap, a 24x24 cap patch and a 20x20 hand patch.

At the contact frame the cap is at the world origin, so it projects to the
principal point and its patch is exactly cols 388-411 / rows 228-251 with centroid
(400.0, 240.0) and 576 px.  The hand patch is cols 368-387 / rows 230-249, so the
nearest pixel centres of the two patches are one apart: the cited 1.0 px "touching"
value against a 1.5 px tolerance (CTX_RV_fixtures.md:116).  Retracting the hand by
12 px gives the cited 13.0 px gap.

The touch is measured between occupied pixels, so the suite also paints regions whose
boxes lie about them: a ring around the cap (its box contains the cap's box, its
pixels are 7.0 px away), a C whose box abuts the cap's box while its pixels are
hypot(1, 18) = 18.027756 px away, an occluding hand, and a flat colour that covers
the whole frame (a surface, refused rather than measured).  `nearest_centres` below
recomputes each of those distances from the painted pixel lists, so no expected gap
comes from the detector.

The declared cap displacement is 60 mm along world +X: from (-0.060, 0, 0) to
(0, 0, 0), which is 10.971429 px at the cap's depth.  The before frame is 203, the
cited cut frame that opens the contact shot, and the contact frame is 215, the cited
`hand_contact_frame` (CTX_RV_inputs3d.md:134); the delayed-touch control uses 216.

The camera may also pan 200 mm for the before frame.  Then the cap really appears
352.457143 px from where it lands at contact, and only a projection through each
frame's *own* view keeps the residual at 0.457143 px.  One camera for both anchors
would leave 37.028571 px, so the accounting is load bearing.
"""

from dataclasses import dataclass, replace
import json
from math import hypot, nextafter
import unittest
from unittest.mock import patch

import numpy as np

from review.contact_reads import detector
from review.contact_reads.detector import (
    CAP_FACT,
    CROSSCHECK_KEYS,
    DEFAULT_CONTACT_GAP_PX,
    DEFAULT_MIN_TRAVEL_M,
    DEFAULT_TOLERANCE_PX,
    EVIDENCE_KEYS,
    LIVE_PARKED,
    MIN_REGION_PX,
    OFFLINE_SEAT,
    RESULT_KEYS,
    evaluate,
    refuse_live,
)
from review.media import validate
from review.pose_residuals.geometry import Refused

PANEL = (800, 480)
RASTER = (PANEL[1], PANEL[0])
PRINCIPAL = (400.0, 240.0)
FOCAL = 640.0
DEPTH = 3.5
CAP_AT_CONTACT = (0.0, 0.0, 0.0)
CAP_BEFORE = (-0.060, 0.0, 0.0)
CAP_SIZE = 24
HAND_SIZE = 20
HAND_BOX = (368, 230, 388, 250)
HAND_RETRACTED_BOX = (356, 230, 376, 250)
HAND_ABOVE_BOX = (368, 208, 388, 228)
HAND_DIAGONAL_BOX = (368, 190, 388, 210)
HAND_RGB = (235, 206, 168)
CAP_RGB = (241, 76, 32)
BACKGROUND = (12, 12, 12)
RING_OUTER = (374, 214, 426, 266)
RING_INNER = (382, 222, 418, 258)
C_BAR = (365, 228, 370, 272)
C_FOOT = (365, 271, 388, 272)
C_STUB = (387, 269, 388, 272)
OCCLUDING_HAND = (382, 228, 394, 252)
RESIDUAL_BEFORE_BOX = (379, 228, 402, 252)
RESIDUAL_CONTACT_BOX = (387, 228, 410, 252)
RESIDUAL_HAND_BOX = (367, 230, 387, 250)
RESIDUAL_BEFORE_ANCHOR = (-0.04390625, 0.0, 0.0)
RESIDUAL_CONTACT_ANCHOR = (-0.01640625, 0.0, 0.0)
SHORT_TRAVEL_ANCHOR = (-0.010, 0.0, 0.0)
WRONG_CONTACT_ANCHOR = (0.020, 0.0, 0.0)
BEFORE_FRAME = 203
CONTACT_FRAME = 215
NEXT_FRAME = 216
TRAVEL_M = 0.060
GAP_PX = 1.5
MIN_TRAVEL_M = 0.020
TOLERANCE_PX = 2.0
PAN_M = 0.200


@dataclass(frozen=True)
class Projection:
    """The attribute-style projection record a calibrated view may return."""

    pixel: tuple | None
    depth_m: float
    status: str


@dataclass(frozen=True)
class Unresolved:
    """The record for a view the calibration could not resolve."""

    reason: str
    status: str = "unresolved"


class Camera:
    """A pinhole shot view answering `(pixel, depth_m, status)`, as the adapter does."""

    def __init__(self, origin, right, up, forward, focal_px=FOCAL, principal=PRINCIPAL,
                 film=PANEL, crop=None, near_m=0.008, far_m=1000.0):
        self.origin = origin
        self.right = right
        self.up = up
        self.forward = forward
        self.focal_px = focal_px
        self.principal = principal
        self.film = film
        self.crop = crop
        self.near_m = near_m
        self.far_m = far_m
        self.world_from_camera = tuple(
            (right[row], up[row], forward[row], origin[row]) for row in range(3)
        ) + ((0.0, 0.0, 0.0, 1.0),)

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
            return (None, depth, "behind")
        if not self.near_m <= depth <= self.far_m:
            return (None, depth, "clipped_depth")
        x0, y0, _, _ = self.bounds
        pixel = (self.principal[0] + self.focal_px * across / depth - x0,
                 self.principal[1] - self.focal_px * up / depth - y0)
        width, height = self.size
        if not (0.0 <= pixel[0] < width and 0.0 <= pixel[1] < height):
            return (None, depth, "outside_crop")
        return (pixel, depth, "in_frame")


class RecordCamera(Camera):
    """The same pinhole view answering an attribute record instead of a triple."""

    def project(self, point):
        pixel, depth, status = super().project(point)
        return Projection(pixel, depth, status)


class World:
    """The `view(n, name)` callable: per-frame calibrated views, and a call log."""

    def __init__(self, shots):
        self.shots = shots
        self.calls = []

    def __call__(self, number, name):
        self.calls.append((number, name))
        return self.shots.get(number)


class Facts(dict):
    """A facts mapping that fails loudly if a matte role is ever consulted."""

    def mask(self, number, role):
        raise AssertionError(f"a matte role was consulted: {role} at frame {number}")


def _dot(left, right):
    return sum(left[index] * right[index] for index in range(3))


def contact_camera(crop=None):
    """The calibrated shot view: 3.5 m in front of the cap, looking along +Y."""
    return Camera(origin=(0.0, -DEPTH, 0.0), right=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                  forward=(0.0, 1.0, 0.0), crop=crop)


def panned_camera(offset=PAN_M):
    """The same view after a lateral pan of `offset` metres: the cap moves, not the cap."""
    return Camera(origin=(offset, -DEPTH, 0.0), right=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                  forward=(0.0, 1.0, 0.0))


def behind_camera():
    """A shot view looking away from the cap, so its anchor has negative depth."""
    return Camera(origin=(0.0, -DEPTH, 0.0), right=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                  forward=(0.0, -1.0, 0.0))


def box_at(size, centre):
    """A square half-open box centred as close to `centre` as the pixel lattice allows."""
    x0 = int(round(centre[0] - size / 2))
    y0 = int(round(centre[1] - size / 2))
    return (x0, y0, x0 + size, y0 + size)


def projected(camera, anchor):
    """Where the declared anchor lands in this frame's own view, under either record."""
    result = camera.project(anchor)
    pixel = result.pixel if hasattr(result, "pixel") else result[0]
    status = result.status if hasattr(result, "status") else result[2]
    assert status == "in_frame", status
    return pixel


def box_pixels(box):
    """The `(row, column)` pixels of a half-open box."""
    x0, y0, x1, y1 = box
    return [(row, column) for row in range(y0, y1) for column in range(x0, x1)]


def subtract_pixels(pixels, hole):
    """The pixels of `pixels` that fall outside the half-open box `hole`."""
    x0, y0, x1, y1 = hole
    return [pixel for pixel in pixels
            if not (x0 <= pixel[1] < x1 and y0 <= pixel[0] < y1)]


def bbox_of(pixels):
    """The half-open bbox of a pixel list."""
    rows = [row for row, _ in pixels]
    columns = [column for _, column in pixels]
    return (min(columns), min(rows), max(columns) + 1, max(rows) + 1)


def nearest_centres(left, right):
    """The nearest pixel-centre distance between two pixel lists, computed directly."""
    first = np.asarray(left, dtype=np.float64) + 0.5
    second = np.asarray(right, dtype=np.float64) + 0.5
    return float(min(np.sqrt(((row - second) ** 2).sum(axis=1)).min() for row in first))


def paint_pixels(shape, blocks):
    """Paint `(colour, [(row, column), ...])` pixel lists onto a fresh RGB8 frame."""
    height, width = shape
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    rgb[:, :] = BACKGROUND
    for colour, pixels in blocks:
        for row, column in pixels:
            rgb[row, column] = colour
    return rgb


def paint(shape, blocks):
    """Paint half-open rectangles onto a fresh RGB8 frame."""
    return paint_pixels(shape, [(colour, box_pixels(box)) for colour, box in blocks])


def frame(camera=contact_camera(), anchor=CAP_AT_CONTACT, hand_box=HAND_BOX,
          shape=RASTER, hand_pixels=None):
    """One shot frame: the cap where its anchor projects, and the hand beside it.

    `hand_pixels` paints an arbitrary hand region instead of `hand_box`, which is how
    the ring, C-shaped, occluding and surface controls are built.
    """
    blocks = [(CAP_RGB, box_pixels(box_at(CAP_SIZE, projected(camera, anchor))))]
    if hand_pixels is not None:
        blocks.append((HAND_RGB, hand_pixels))
    elif hand_box is not None:
        blocks.append((HAND_RGB, box_pixels(hand_box)))
    return paint_pixels(shape, blocks)


def facts_for(anchors):
    """The per-frame facts; only `play_cap_position_m` is read, the rest is the lane shape."""
    return {number: {"frame": number,
                     "seconds": round((number - 1) / 24.0, 6),
                     "camera": "U1 | Contact",
                     "world_from_bone": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
                     CAP_FACT: list(anchor)}
            for number, anchor in anchors.items()}


def question(**overrides):
    """The [TARGET] fixture question, overridable per test."""
    params = {"id": "contact_reads", "before_frame": BEFORE_FRAME,
              "contact_frame": CONTACT_FRAME, "hand_rgb": list(HAND_RGB),
              "cap_rgb": list(CAP_RGB), "contact_gap_px": GAP_PX,
              "min_travel_m": MIN_TRAVEL_M, "tolerance_px": TOLERANCE_PX}
    params.update(overrides)
    return params


def pixel_question(**overrides):
    """Use the brief's pixel thresholds without the legacy names."""
    params = question()
    for key in ("contact_gap_px", "min_travel_m", "tolerance_px"):
        del params[key]
    params.update(gap_px=GAP_PX, displacement_tolerance_px=TOLERANCE_PX, min_travel_px=8.0)
    params.update(overrides)
    return params


def moving_fixture(anchor_before, anchor_contact):
    """The two declared frames under a static camera, with the cap at each anchor."""
    camera = contact_camera()
    frames = [(BEFORE_FRAME, frame(camera, anchor_before, hand_box=None)),
              (CONTACT_FRAME, frame(camera, anchor_contact))]
    return frames, facts_for({BEFORE_FRAME: anchor_before, CONTACT_FRAME: anchor_contact}), \
        World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})


def values_of(result, frame_number=None):
    """The reported metric values, optionally restricted to one cited frame."""
    return {row["metric"]: row["value"] for row in result["evidence"]
            if frame_number is None or row["frame"] == frame_number}


def rows_of(result):
    """The evidence rows keyed by `(frame, metric)`, so both frames stay distinct."""
    return {(row["frame"], row["metric"]): row for row in result["evidence"]}


def crosses_of(result):
    """The facts crosscheck rows keyed by their own fact name."""
    return {row["fact"]: row for row in result["facts_crosscheck"]}


class ContactReadsFixture(unittest.TestCase):
    """The fixtures the contract requires to pass, and the numbers they must report."""

    def test_reused_frame_buffer_matches_list(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)

        def reusable_buffer():
            buffer = np.empty_like(frames[0][1])
            for number, rgb in frames:
                np.copyto(buffer, rgb)
                yield number, buffer

        for make_question in (question, pixel_question):
            with self.subTest(parameters=make_question.__name__):
                params = make_question()
                expected = evaluate(frames, facts, world, params)
                self.assertEqual(expected["verdict"], "pass")
                self.assertEqual(evaluate(iter(frames), facts, world, params), expected)
                self.assertEqual(evaluate(reusable_buffer(), facts, world, params), expected)

    def test_visible_touch_with_declared_travel_passes(self):
        """The shipped positive oracle: a touching hand and a 60 mm cap displacement."""
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, question())
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["id"], "contact_reads")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertEqual(values["cap_region_px"], 576.0)
        self.assertEqual(values["hand_region_px"], 400.0)
        self.assertAlmostEqual(values["cap_position_error_px"], 0.0, places=6)
        self.assertAlmostEqual(result["confidence"], 1.0 - 1.0 / GAP_PX, places=6)
        self.assertIn("the contact reads at frame 215", result["reason"])
        self.assertIn("1.000000 px hand-to-cap gap against 1.5 px", result["reason"])
        self.assertIn("0.060000 m declared cap displacement against 0.02 m", result["reason"])
        self.assertIn("0.028571 px displacement residual against 2.0 px", result["reason"])

    def test_both_declared_frames_are_cited(self):
        """The receipt must carry each frame's own projected and observed position."""
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, question())
        crosses = crosses_of(result)
        self.assertEqual(sorted(crosses), sorted([f"{CAP_FACT}@f203", f"{CAP_FACT}@f215",
                                                  "cap_displacement_px@f203->f215"]))
        self.assertEqual(crosses[f"{CAP_FACT}@f203"]["projected_px"],
                         list(projected(contact_camera(), CAP_BEFORE)))
        self.assertEqual(crosses[f"{CAP_FACT}@f203"]["observed_px"], [389.0, 240.0])
        self.assertAlmostEqual(crosses[f"{CAP_FACT}@f203"]["error_px"], 0.028571, places=6)
        self.assertEqual(crosses[f"{CAP_FACT}@f215"]["projected_px"], [400.0, 240.0])
        self.assertEqual(crosses[f"{CAP_FACT}@f215"]["observed_px"], [400.0, 240.0])
        self.assertAlmostEqual(crosses["cap_displacement_px@f203->f215"]["projected_px"][0],
                               10.971429, places=6)
        self.assertAlmostEqual(crosses["cap_displacement_px@f203->f215"]["observed_px"][0],
                               11.0, places=6)
        self.assertEqual({row["frame"] for row in result["evidence"]}, {203, 215})
        rows = rows_of(result)
        self.assertEqual(rows[(203, "cap_region_px")]["bbox"], [377, 228, 401, 252])
        self.assertEqual(rows[(215, "cap_region_px")]["bbox"], [388, 228, 412, 252])
        self.assertEqual(rows[(215, "hand_region_px")]["bbox"], [368, 230, 388, 250])

    def test_camera_motion_is_accounted_for(self):
        """A 200 mm pan moves the cap 48 px; only a per-frame projection survives it."""
        before, contact = panned_camera(), contact_camera()
        frames = [(BEFORE_FRAME, frame(before, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(contact))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: before, CONTACT_FRAME: contact}),
                          question())
        self.assertEqual(result["verdict"], "pass")
        values = values_of(result)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.457143, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        observed = 400.0 - 352.0
        one_camera = observed - (projected(contact, CAP_AT_CONTACT)[0]
                                 - projected(contact, CAP_BEFORE)[0])
        self.assertAlmostEqual(observed, 48.0, places=6)
        self.assertAlmostEqual(one_camera, 37.028571, places=6)
        self.assertGreater(abs(one_camera), TOLERANCE_PX)
        self.assertAlmostEqual(observed - values["cap_displacement_residual_px"], 47.542857,
                               places=6)

    def test_projection_record_shapes_are_both_accepted(self):
        """A `(pixel, depth, status)` triple and an attribute record must read alike."""
        camera = RecordCamera(origin=(0.0, -DEPTH, 0.0), right=(1.0, 0.0, 0.0),
                              up=(0.0, 0.0, 1.0), forward=(0.0, 1.0, 0.0))
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        record = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        triple, plain_facts, plain_world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        plain = evaluate(triple, plain_facts, plain_world, question())
        self.assertEqual(record["verdict"], "pass")
        self.assertEqual(values_of(record)["hand_cap_gap_px"], 1.0)
        self.assertEqual(crosses_of(record)[f"{CAP_FACT}@f215"]["projected_px"], [400.0, 240.0])
        self.assertEqual(record, plain)

    def test_contract_carries_exactly_the_review_keys(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, question())
        self.assertEqual(tuple(sorted(result)), tuple(sorted(RESULT_KEYS)))
        self.assertIsInstance(result["confidence"], float)
        self.assertEqual({row["frame"] for row in result["evidence"]},
                         {BEFORE_FRAME, CONTACT_FRAME})
        self.assertEqual(len(result["facts_crosscheck"]), 3)
        for row in result["evidence"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(EVIDENCE_KEYS)))
            self.assertEqual(row["image"], "")
            self.assertEqual(len(row["bbox"]), 4)
            self.assertIsInstance(row["frame"], int)
            self.assertTrue(0 <= row["bbox"][0] < row["bbox"][2] <= PANEL[0], row)
            self.assertTrue(0 <= row["bbox"][1] < row["bbox"][3] <= PANEL[1], row)
        for row in result["facts_crosscheck"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(CROSSCHECK_KEYS)))
            self.assertEqual(len(row["projected_px"]), 2)
            self.assertEqual(len(row["observed_px"]), 2)

    def test_echoes_the_declared_tolerances(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, question())
        rows = rows_of(result)
        self.assertEqual(rows[(215, "hand_cap_gap_px")]["threshold"], GAP_PX)
        self.assertEqual(rows[(215, "cap_travel_m")]["threshold"], MIN_TRAVEL_M)
        self.assertEqual(rows[(215, "cap_displacement_residual_px")]["threshold"], TOLERANCE_PX)
        self.assertEqual(crosses_of(result)[f"{CAP_FACT}@f215"]["tolerance_px"], TOLERANCE_PX)
        defaulted = evaluate(frames, facts, world,
                             question(contact_gap_px=None, min_travel_m=None, tolerance_px=None))
        defaults = {(row["frame"], row["metric"]): row["threshold"]
                    for row in defaulted["evidence"]}
        self.assertEqual(defaults[(215, "hand_cap_gap_px")], DEFAULT_CONTACT_GAP_PX)
        self.assertEqual(defaults[(215, "cap_travel_m")], DEFAULT_MIN_TRAVEL_M)
        self.assertEqual(defaults[(215, "cap_displacement_residual_px")], DEFAULT_TOLERANCE_PX)
        loosened = evaluate(frames, facts, world,
                            question(contact_gap_px=9.0, min_travel_m=0.005, tolerance_px=6.5))
        relaxed = {(row["frame"], row["metric"]): row["threshold"]
                   for row in loosened["evidence"]}
        self.assertEqual(relaxed[(215, "hand_cap_gap_px")], 9.0)
        self.assertEqual(relaxed[(215, "cap_travel_m")], 0.005)
        self.assertEqual(relaxed[(215, "cap_displacement_residual_px")], 6.5)

    def test_gap_is_the_pixel_centre_distance_on_both_axes(self):
        """Abutting patches read 1.0 px; a 12 px retraction reads 13.0 px; the axes combine."""
        camera = contact_camera()
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        self.assertEqual(HAND_BOX[2], 388)
        self.assertEqual(box_at(CAP_SIZE, projected(camera, CAP_AT_CONTACT))[0], 388)
        cases = {HAND_BOX: 1.0, HAND_RETRACTED_BOX: 13.0,
                 HAND_ABOVE_BOX: hypot(1.0, 1.0), HAND_DIAGONAL_BOX: hypot(1.0, 19.0)}
        for hand_box, expected in cases.items():
            frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                      (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=hand_box))]
            result = evaluate(frames, facts, world, question(contact_gap_px=25.0))
            self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], expected, places=6,
                                   msg=str(hand_box))
            self.assertEqual(result["verdict"], "pass", hand_box)
        self.assertAlmostEqual(cases[HAND_ABOVE_BOX], 1.414214, places=6)
        self.assertAlmostEqual(cases[HAND_DIAGONAL_BOX], 19.026298, places=6)

    def test_the_declared_gap_tolerance_decides_each_shipped_case(self):
        """At the declared 1.5 px the four shipped cases are pass, fail, pass, fail."""
        camera = contact_camera()
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        expected = {HAND_BOX: ("pass", 1.0), HAND_RETRACTED_BOX: ("fail", 13.0),
                    HAND_ABOVE_BOX: ("pass", 1.414214),
                    HAND_DIAGONAL_BOX: ("fail", 19.026298)}
        for hand_box, (verdict, gap) in expected.items():
            frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                      (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=hand_box))]
            result = evaluate(frames, facts, world, question())
            self.assertEqual(result["verdict"], verdict, hand_box)
            self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], gap, places=6,
                                   msg=str(hand_box))
            self.assertEqual(rows_of(result)[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"],
                             GAP_PX)

    def test_bbox_is_half_open_and_crop_local(self):
        """A delivery crop must report crop-local, half-open boxes."""
        crop = (300, 200, 500, 400)
        camera = Camera(origin=(0.0, -DEPTH, 0.0), right=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                        forward=(0.0, 1.0, 0.0), crop=crop)
        self.assertAlmostEqual(projected(camera, CAP_AT_CONTACT)[0], 100.0, places=9)
        self.assertAlmostEqual(projected(camera, CAP_AT_CONTACT)[1], 40.0, places=9)
        shape = (200, 200)
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None, shape=shape)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=box_at(HAND_SIZE,
                                                                              (78.0, 40.0)),
                                        shape=shape))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "pass")
        rows = rows_of(result)
        self.assertEqual(rows[(215, "cap_region_px")]["bbox"], [88, 28, 112, 52])
        self.assertEqual(rows[(215, "hand_region_px")]["bbox"], [68, 30, 88, 50])
        self.assertEqual(rows[(215, "hand_cap_gap_px")]["bbox"], [68, 28, 112, 52])
        self.assertEqual(crosses_of(result)[f"{CAP_FACT}@f215"]["projected_px"], [100.0, 40.0])
        for row in result["evidence"]:
            x0, y0, x1, y1 = row["bbox"]
            self.assertTrue(0 <= x0 < x1 <= 200 and 0 <= y0 < y1 <= 200, row)

    def test_frames_are_selected_by_number_and_extras_ignored(self):
        """Only the two declared frames are observed; order and extra frames do not matter."""
        camera = contact_camera()
        frames = [(300, paint(RASTER, [(CAP_RGB, (600, 60, 624, 84))])),
                  (CONTACT_FRAME, frame(camera)),
                  (BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        result = evaluate(frames, facts, world, question())
        minimal, plain_facts, plain_world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        self.assertEqual(result, evaluate(minimal, plain_facts, plain_world, question()))
        self.assertEqual(world.calls, [(BEFORE_FRAME, "shot"), (CONTACT_FRAME, "shot")])

    def test_facts_may_be_a_one_based_sequence(self):
        """The facts sequence is indexed by the one-based frame number itself."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        sequence = [None] * (CONTACT_FRAME + 2)
        sequence[BEFORE_FRAME] = facts_for({BEFORE_FRAME: CAP_BEFORE})[BEFORE_FRAME]
        sequence[CONTACT_FRAME] = facts_for({CONTACT_FRAME: CAP_AT_CONTACT})[CONTACT_FRAME]
        result = evaluate(frames, sequence, World({BEFORE_FRAME: camera,
                                                   CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual(values_of(result)["cap_travel_m"], TRAVEL_M, places=9)

    def test_the_detector_is_deterministic(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, pixel_question())
        self.assertEqual(values_of(result)["cap_travel_px"], 11.0)
        original = json.dumps(result, allow_nan=False).encode()
        rebuilt = evaluate(reversed(frames), facts, world, pixel_question())
        self.assertEqual(original, json.dumps(rebuilt, allow_nan=False).encode())


class NegativeContrastTests(unittest.TestCase):
    """Each negative must fail at the declared frame, for its own stated reason."""

    def test_retracted_hand_fails_at_the_declared_frame(self):
        """Cap motion held fixed, hand 12 px short: the course of the fail is the touch."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=HAND_RETRACTED_BOX))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 13.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertGreater(result["confidence"], 0.0)
        self.assertIn("the contact does not read at frame 215", result["reason"])
        self.assertIn("13.000000 px from the nearest cap pixel at frame 215 against 1.5 px",
                      result["reason"])

    def test_delayed_touch_still_fails_at_the_declared_frame(self):
        """A hand that arrives one frame late is a fail at 215 and a pass at 216."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=HAND_RETRACTED_BOX)),
                  (NEXT_FRAME, frame(camera, CAP_AT_CONTACT))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT,
                           NEXT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera, NEXT_FRAME: camera})
        early = evaluate(frames, facts, world, question())
        self.assertEqual(early["verdict"], "fail")
        self.assertAlmostEqual(values_of(early)["hand_cap_gap_px"], 13.0, places=6)
        late = evaluate(frames, facts, world, question(contact_frame=NEXT_FRAME))
        self.assertEqual(late["verdict"], "pass")
        self.assertAlmostEqual(values_of(late)["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values_of(late)["cap_travel_m"], TRAVEL_M, places=9)

    def test_camera_only_motion_earns_no_cap_travel(self):
        """A 36.571429 px jump from a 200 mm pan is not cap travel."""
        before, contact = panned_camera(), contact_camera()
        frames = [(BEFORE_FRAME, frame(before, CAP_AT_CONTACT, hand_box=None)),
                  (CONTACT_FRAME, frame(contact, CAP_AT_CONTACT))]
        facts = facts_for({BEFORE_FRAME: CAP_AT_CONTACT, CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: before, CONTACT_FRAME: contact}),
                          question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertEqual(values["cap_travel_m"], 0.0)
        self.assertLess(values["cap_displacement_residual_px"], TOLERANCE_PX)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.428571, places=6)
        jump = 400.0 - projected(before, CAP_AT_CONTACT)[0]
        self.assertAlmostEqual(jump, 36.571429, places=6)
        self.assertAlmostEqual(37.0 - jump, values["cap_displacement_residual_px"], places=6)
        self.assertGreater(jump / (FOCAL / DEPTH), MIN_TRAVEL_M)
        self.assertIn("moves 0.000000 m between frames 203 and 215 against 0.02 m",
                      result["reason"])

    def test_a_wrong_cap_anchor_fails_the_position_check(self):
        """Facts that declare the cap 20 mm to the right of where it is painted."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE,
                           CONTACT_FRAME: (0.020, 0.0, 0.0)})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(values_of(result, CONTACT_FRAME)["cap_position_error_px"],
                               3.657143, places=6)
        self.assertGreater(values_of(result)["cap_displacement_residual_px"], TOLERANCE_PX)
        self.assertIn("the contact does not read at frame 215", result["reason"])
        self.assertIn("3.657143 px residual against 2.0 px", result["reason"])

    def test_a_vacuous_travel_floor_is_refused(self):
        """A 0 mm travel with a 0 m floor would be a silent pass, so the floor must be positive."""
        frames, facts, world = moving_fixture(CAP_AT_CONTACT, CAP_AT_CONTACT)
        with self.assertRaises(ValueError):
            evaluate(frames, facts, world, question(min_travel_m=0.0))

    def test_a_ring_shaped_hand_fails_on_the_gap_its_pixels_have(self):
        """A hand around the cap is 7.0 px away, not the 0.0 its bounding box implies."""
        camera = contact_camera()
        cap_pixels = box_pixels(box_at(CAP_SIZE, projected(camera, CAP_AT_CONTACT)))
        ring = subtract_pixels(box_pixels(RING_OUTER), RING_INNER)
        self.assertEqual(len(ring), 1408)
        self.assertEqual(bbox_of(ring), RING_OUTER)
        self.assertLessEqual(bbox_of(ring)[0], bbox_of(cap_pixels)[0])
        self.assertLessEqual(bbox_of(ring)[1], bbox_of(cap_pixels)[1])
        self.assertGreaterEqual(bbox_of(ring)[2], bbox_of(cap_pixels)[2])
        self.assertGreaterEqual(bbox_of(ring)[3], bbox_of(cap_pixels)[3])
        expected = nearest_centres(ring, cap_pixels)
        self.assertEqual(expected, 7.0)
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_pixels=ring))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 7.0, places=6)
        self.assertEqual(values["hand_region_px"], float(len(ring)))
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertIn("7.000000 px from the nearest cap pixel at frame 215 against 1.5 px",
                      result["reason"])

    def test_a_c_shaped_hand_with_an_abutting_box_fails_on_its_pixels(self):
        """A C whose box abuts the cap is hypot(1, 18) px away, not the 1.0 its box implies."""
        camera = contact_camera()
        cap_pixels = box_pixels(box_at(CAP_SIZE, projected(camera, CAP_AT_CONTACT)))
        fingers = sorted(set(box_pixels(C_BAR)) | set(box_pixels(C_FOOT))
                         | set(box_pixels(C_STUB)))
        self.assertEqual(bbox_of(fingers), (365, 228, 388, 272))
        self.assertEqual(bbox_of(fingers)[2], bbox_of(cap_pixels)[0])
        self.assertLess(bbox_of(fingers)[1], bbox_of(cap_pixels)[3])
        self.assertGreater(bbox_of(fingers)[3], bbox_of(cap_pixels)[3])
        expected = nearest_centres(fingers, cap_pixels)
        self.assertAlmostEqual(expected, hypot(1.0, 18.0), places=6)
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_pixels=fingers))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 18.027756, places=6)
        self.assertEqual(values["hand_region_px"], float(len(fingers)))
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertIn("18.027756 px from the nearest cap pixel at frame 215 against 1.5 px",
                      result["reason"])

    def test_the_displacement_residual_alone_fails_the_claim(self):
        """Both anchors project inside tolerance while the displacement is 2.971429 px off."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, paint(RASTER, [(CAP_RGB, RESIDUAL_BEFORE_BOX)])),
                  (CONTACT_FRAME, paint(RASTER, [(CAP_RGB, RESIDUAL_CONTACT_BOX),
                                                 (HAND_RGB, RESIDUAL_HAND_BOX)]))]
        facts = facts_for({BEFORE_FRAME: RESIDUAL_BEFORE_ANCHOR,
                           CONTACT_FRAME: RESIDUAL_CONTACT_ANCHOR})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        rows = rows_of(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               1.471429, places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 1.5,
                               places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_displacement_residual_px")]["value"],
                               2.971429, places=6)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_displacement_residual_px")]["threshold"],
                         TOLERANCE_PX)
        values = values_of(result)
        self.assertAlmostEqual(values["cap_travel_m"], 0.0275, places=9)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(result["confidence"], 2.971429 / TOLERANCE_PX - 1.0, places=5)
        self.assertIn("a 2.971429 px residual, against 2.0 px", result["reason"])

    def test_a_touching_hand_cannot_carry_a_ten_millimetre_travel(self):
        """A 10 mm declared displacement is under the 20 mm floor, so the claim fails."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, SHORT_TRAVEL_ANCHOR, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT))]
        facts = facts_for({BEFORE_FRAME: SHORT_TRAVEL_ANCHOR,
                           CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["cap_travel_m"], 0.010, places=9)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.171429, places=6)
        self.assertIn("moves 0.010000 m between frames 203 and 215 against 0.02 m",
                      result["reason"])

    def test_hidden_hand_remains_unknown_with_a_measured_violation(self):
        """A wrong cap anchor is retained when the hidden hand prevents a verdict."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=None))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: WRONG_CONTACT_ANCHOR})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn((CONTACT_FRAME, "roi_px"), rows_of(result))
        self.assertAlmostEqual(values_of(result, CONTACT_FRAME)["cap_position_error_px"],
                               3.657143, places=6)
        self.assertIn("hand region AUSENTE", result["reason"])
        self.assertIn("measured failure", result["reason"])

    def test_an_occluding_touch_is_out_of_model_and_cannot_pass(self):
        """A hand over the cap's left 6 columns is a true 1.0 px touch and still fails.

        The cap landmark is the visible cap patch's centroid, so occlusion moves it;
        overlapping tags are out of model here and the measured verdict says so.
        """
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT,
                                        hand_pixels=box_pixels(OCCLUDING_HAND)))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertEqual(values["cap_region_px"], 432.0)
        self.assertAlmostEqual(values["cap_position_error_px"], 3.0, places=6)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 3.028571, places=6)
        self.assertIn("a 3.028571 px residual, against 2.0 px", result["reason"])


class UnknownTests(unittest.TestCase):
    """Every absence the contract names must return `unknown` with an inspected ROI."""

    def test_missing_contact_anchor_is_unknown(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        del facts[CONTACT_FRAME][CAP_FACT]
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("anchor AUSENTE", result["reason"])
        self.assertIn(f"frame {CONTACT_FRAME} carry no {CAP_FACT}", result["reason"])
        roi = rows_of(result)[(CONTACT_FRAME, "roi_px")]
        self.assertEqual(roi["bbox"], [0, 0, PANEL[0], PANEL[1]])
        self.assertEqual(roi["value"], float(PANEL[0] * PANEL[1]))

    def test_missing_before_anchor_is_unknown(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        del facts[BEFORE_FRAME][CAP_FACT]
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                          question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn(f"frame {BEFORE_FRAME} carry no {CAP_FACT}", result["reason"])

    def test_hidden_hand_is_unknown_and_cites_the_cap_roi(self):
        """The lane carries no hand matte: an absent hand tag is unknown, not a pass."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=None))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("hand region AUSENTE", result["reason"])
        roi = rows_of(result)[(CONTACT_FRAME, "roi_px")]
        self.assertEqual(roi["bbox"], [390, 230, 411, 251])
        self.assertLess(roi["value"], float(PANEL[0] * PANEL[1]))
        self.assertAlmostEqual(values_of(result, CONTACT_FRAME)["cap_position_error_px"], 0.0,
                               places=6)

    def test_target_outside_the_crop_is_unknown(self):
        camera = Camera(origin=(0.0, -DEPTH, 0.0), right=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0),
                        forward=(0.0, 1.0, 0.0), crop=(0, 0, 200, 150))
        self.assertEqual(camera.project(CAP_AT_CONTACT)[2], "outside_crop")
        shape = (150, 200)
        frames = [(BEFORE_FRAME, paint(shape, [])), (CONTACT_FRAME, paint(shape, []))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("extent AUSENTE", result["reason"])
        self.assertIn("outside_crop", result["reason"])
        self.assertEqual(rows_of(result)[(CONTACT_FRAME, "roi_px")]["bbox"], [0, 0, 200, 150])

    def test_camera_only_projection_outside_crop_is_unknown_even_with_gap(self):
        before_anchor = (-0.300, 0.0, 0.0)
        before = contact_camera()
        contact = contact_camera(crop=(350, 200, 450, 280))
        self.assertEqual(before.project(before_anchor)[2], "in_frame")
        self.assertEqual(contact.project(CAP_AT_CONTACT)[2], "in_frame")
        self.assertEqual(contact.project(before_anchor)[2], "outside_crop")
        frames = [
            (BEFORE_FRAME, frame(before, before_anchor, hand_box=None)),
            (CONTACT_FRAME, paint((80, 100), [
                (CAP_RGB, (38, 28, 62, 52)),
                (HAND_RGB, (6, 30, 26, 50)),
            ])),
        ]
        facts = facts_for({BEFORE_FRAME: before_anchor, CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: before, CONTACT_FRAME: contact}),
                          pixel_question())

        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn(f"frame {BEFORE_FRAME}'s {CAP_FACT}", result["reason"])
        self.assertIn(f"frame {CONTACT_FRAME}'s shot camera", result["reason"])
        self.assertIn("outside_crop", result["reason"])
        rows = rows_of(result)
        roi = rows[(CONTACT_FRAME, "roi_px")]
        x0, y0, x1, y1 = roi["bbox"]
        self.assertTrue(0 <= x0 < x1 <= 100 and 0 <= y0 < y1 <= 80)
        gap = rows[(CONTACT_FRAME, "hand_cap_gap_px")]
        self.assertEqual(gap["value"], 13.0)
        self.assertEqual(gap["threshold"], GAP_PX)

    def test_target_behind_the_shot_camera_is_unknown(self):
        camera = behind_camera()
        self.assertEqual(camera.project(CAP_AT_CONTACT)[2], "behind")
        frames = [(BEFORE_FRAME, paint(RASTER, [])), (CONTACT_FRAME, paint(RASTER, []))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("behind", result["reason"])

    def test_absent_view_is_unknown(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no calibrated view", result["reason"])
        unresolved = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                                 CONTACT_FRAME: CAP_AT_CONTACT}),
                              World({BEFORE_FRAME: camera,
                                     CONTACT_FRAME: Unresolved("shot camera absent")}),
                              question())
        self.assertEqual(unresolved["verdict"], "unknown")
        self.assertIn("shot camera absent", unresolved["reason"])

    def test_a_frame_without_a_calibrated_project_is_unknown(self):
        class Opaque:
            status = "resolved"

        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        result = evaluate(frames, facts, World({BEFORE_FRAME: camera, CONTACT_FRAME: Opaque()}),
                          question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("states no project()", result["reason"])

    def test_unsupplied_contact_frame_is_unknown(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn(f"frame {CONTACT_FRAME} was not supplied", result["reason"])
        self.assertEqual({row["frame"] for row in result["evidence"]}, {BEFORE_FRAME})
        self.assertEqual(rows_of(result)[(BEFORE_FRAME, "roi_px")]["bbox"],
                         [0, 0, PANEL[0], PANEL[1]])

    def test_ambiguous_regions_are_unknown(self):
        camera = contact_camera()
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera))]
        same = evaluate(frames, facts, world, question(hand_rgb=list(CAP_RGB)))
        self.assertEqual(same["verdict"], "unknown")
        self.assertIn("ambiguous", same["reason"])
        split = [(BEFORE_FRAME, frames[0][1]),
                 (CONTACT_FRAME, paint(RASTER, [(CAP_RGB, box_at(CAP_SIZE,
                                                                projected(camera,
                                                                          CAP_AT_CONTACT))),
                                               (HAND_RGB, HAND_BOX),
                                               (HAND_RGB, (100, 300, 120, 320))]))]
        two = evaluate(split, facts, world, question())
        self.assertEqual(two["verdict"], "unknown")
        self.assertIn("no single component", two["reason"])
        tiny = [(BEFORE_FRAME, frames[0][1]),
                (CONTACT_FRAME, paint(RASTER, [(CAP_RGB, box_at(CAP_SIZE,
                                                               projected(camera,
                                                                         CAP_AT_CONTACT))),
                                              (HAND_RGB, (368, 230, 371, 234))]))]
        floor = evaluate(tiny, facts, world, question())
        self.assertEqual(floor["verdict"], "unknown")
        self.assertIn(f"at least {MIN_REGION_PX} px", floor["reason"])

    def test_absent_region_tags_are_unknown(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, paint(RASTER, [(HAND_RGB, HAND_BOX)]))]
        result = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                             CONTACT_FRAME: CAP_AT_CONTACT}),
                          World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("cap region AUSENTE", result["reason"])
        missing = evaluate(frames, facts_for({BEFORE_FRAME: CAP_BEFORE,
                                              CONTACT_FRAME: CAP_AT_CONTACT}),
                           World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                           question(hand_rgb=None))
        self.assertEqual(missing["verdict"], "unknown")
        self.assertIn("hand_rgb / cap_rgb AUSENTE", missing["reason"])

    def test_matte_roles_are_absent_and_refused(self):
        """The real lane has no hand or cap matte: asking for one is refused, not invented."""
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        for key in ("hand_role", "cap_role", "hand_matte", "cap_matte", "hand_mask", "cap_mask"):
            result = evaluate(frames, facts, world, question(**{key: "hand-matte"}))
            self.assertEqual(result["verdict"], "unknown", key)
            self.assertIn("the real lane carries neither", result["reason"])
            self.assertEqual(set(rows_of(result)), {(CONTACT_FRAME, "roi_px")})
            self.assertEqual(rows_of(result)[(CONTACT_FRAME, "roi_px")]["bbox"],
                             [0, 0, PANEL[0], PANEL[1]])
        consulted = evaluate(frames, Facts(facts), world, question())
        self.assertEqual(consulted["verdict"], "pass")

    def test_absent_before_frame_declaration_is_unknown(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        result = evaluate(frames, facts, world, question(before_frame=None))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("before_frame AUSENTE", result["reason"])
        undeclared = evaluate(frames, facts, world, question(contact_frame=None))
        self.assertEqual(undeclared["verdict"], "unknown")
        self.assertIn("contact_frame AUSENTE", undeclared["reason"])

    def test_a_tag_that_covers_the_frame_is_a_surface_not_a_patch(self):
        """A flat colour filling the frame is refused, never a 0.0 px gap and a pass."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, frame(camera, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(camera, CAP_AT_CONTACT, hand_box=None))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        hand = evaluate(frames, facts, world, question(hand_rgb=list(BACKGROUND)))
        self.assertEqual(hand["verdict"], "unknown")
        self.assertIn("hand region AUSENTE", hand["reason"])
        self.assertIn("383424 px of the 384000 px frame", hand["reason"])
        self.assertIn("is a surface rather than a patch", hand["reason"])
        self.assertEqual(rows_of(hand)[(CONTACT_FRAME, "roi_px")]["bbox"], [390, 230, 411, 251])
        cap = evaluate(frames, facts, world, question(cap_rgb=list(BACKGROUND)))
        self.assertEqual(cap["verdict"], "unknown")
        self.assertIn("cap region AUSENTE", cap["reason"])
        self.assertIn("is a surface rather than a patch", cap["reason"])


class LiveGateTests(unittest.TestCase):
    """Every live gate in this unit is AUSENTE: it must be refused, never faked."""

    def test_a_live_capture_or_model_seat_is_refused_by_literal(self):
        self.assertIsNone(refuse_live(OFFLINE_SEAT, "quick"))
        for seat, level in (("vision_pool", "full"), ("capsule_capture", "quick"),
                            (OFFLINE_SEAT, "full")):
            self.assertEqual(refuse_live(seat, level), {"seat": seat, "literal": LIVE_PARKED})
            self.assertEqual(refuse_live(seat, level)["literal"], "LIVE_EXECUTION_PARKED")
        with self.assertRaises(ValueError):
            refuse_live("")

    def test_live_params_are_refused_before_any_fixture_input_is_read(self):
        def untouched():
            self.fail("live params attempted to read frame pixels")
            yield

        selectors = [{"origin": "live"}]
        selectors.extend({key: None} for key in
                         ("media", "capture", "device", "live", "url", "stream", "session"))
        for overrides in selectors:
            with self.subTest(overrides=overrides):
                with self.assertRaisesRegex(Refused, "^LIVE_EXECUTION_PARKED$"):
                    evaluate(untouched(), None, None, pixel_question(**overrides))


class FrozenResults(unittest.TestCase):
    def assert_validated(self, result, verdict, frames):
        aggregate = {"pass": "pass", "fail": "fail", "unknown": "incomplete"}[verdict]
        questions = {
            "schema": "rea.review.questions.v0",
            "questions": [{"id": result["id"], "kind": "contact_reads", "shots": ["S01"],
                           "frames": [BEFORE_FRAME, CONTACT_FRAME]}],
        }
        document = {
            "schema": "rea.review.result.v0", "level": "quick", "verdict": aggregate,
            "inputs": {"media_sha256": "0" * 64, "facts_sha256": None,
                       "questions_sha256": "0" * 64, "frames": [BEFORE_FRAME, CONTACT_FRAME, 1]},
            "tools": [{"name": "video-rea"}], "results": [result], "refusals": [],
        }
        self.assertEqual(result["verdict"], verdict)
        self.assertEqual(validate.check_result(document, questions),
                         {"verdict": aggregate, "results": {result["id"]: verdict}})
        rasters = dict(frames)
        for row in result["evidence"]:
            height, width = rasters[row["frame"]].shape[:2]
            x0, y0, x1, y1 = row["bbox"]
            self.assertTrue(0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height, row)
        return document, questions

    def test_spec_names_echo_exact_thresholds_and_pass_the_frozen_contract(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        params = pixel_question(min_travel_px=8.0000001, displacement_tolerance_px=2.0000001)
        result = evaluate(frames, facts, world, params)
        self.assert_validated(result, "pass", frames)
        rows = rows_of(result)
        self.assertEqual(rows[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"], GAP_PX)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_travel_px")]["threshold"], params["min_travel_px"])
        self.assertEqual(rows[(CONTACT_FRAME, "cap_travel_px")]["value"], 11.0)
        self.assertNotIn((CONTACT_FRAME, "cap_travel_m"), rows)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_displacement_residual_px")]["threshold"],
                         params["displacement_tolerance_px"])
        self.assertTrue(all(cross["tolerance_px"] == params["displacement_tolerance_px"]
                            for cross in result["facts_crosscheck"]))
        self.assertEqual({row["frame"] for row in result["evidence"]},
                         {BEFORE_FRAME, CONTACT_FRAME})
        self.assertEqual(0.272727, result["confidence"])

    def test_pixel_threshold_compares_scene_motion_under_camera_pan(self):
        before, contact = panned_camera(), contact_camera()
        frames = [(BEFORE_FRAME, frame(before, CAP_BEFORE, hand_box=None)),
                  (CONTACT_FRAME, frame(contact))]
        facts = facts_for({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: before, CONTACT_FRAME: contact})
        result = evaluate(frames, facts, world, pixel_question())
        self.assert_validated(result, "pass", frames)
        expected = 48.0 - (projected(contact, CAP_BEFORE)[0] - projected(before, CAP_BEFORE)[0])
        self.assertAlmostEqual(values_of(result)["cap_travel_px"], expected, places=6)
        result = evaluate(frames, facts, world, pixel_question(min_travel_px=12.0))
        self.assert_validated(result, "fail", frames)
        self.assertAlmostEqual(values_of(result)["cap_travel_px"], expected, places=6)
        self.assertIn("after camera compensation against 12.0 px", result["reason"])

    def test_pixel_floor_rejects_camera_only_observation_with_nearby_moving_facts(self):
        before, contact = panned_camera(), contact_camera()
        frames = [(BEFORE_FRAME, frame(before, CAP_AT_CONTACT, hand_box=None)),
                  (CONTACT_FRAME, frame(contact))]
        facts = facts_for({BEFORE_FRAME: (-0.005, 0.0, 0.0), CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: before, CONTACT_FRAME: contact})
        result = evaluate(frames, facts, world, pixel_question(min_travel_px=1.0))
        self.assert_validated(result, "fail", frames)
        values = values_of(result)
        self.assertAlmostEqual(values["cap_travel_px"], 0.428571, places=6)
        self.assertLess(values["cap_displacement_residual_px"], TOLERANCE_PX)
        self.assertEqual(values["hand_cap_gap_px"], 1.0)

    def test_retracted_and_one_frame_late_contact_validate_as_fail(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        retracted = [(BEFORE_FRAME, frames[0][1]),
                     (CONTACT_FRAME, frame(hand_box=HAND_RETRACTED_BOX))]
        for supplied in (retracted, [*retracted, (NEXT_FRAME, frames[1][1])]):
            with self.subTest(supplied_frames=len(supplied)):
                result = evaluate(supplied, facts, world, pixel_question())
                self.assert_validated(result, "fail", supplied)
                self.assertEqual(values_of(result)["hand_cap_gap_px"], 13.0)
                self.assertEqual(values_of(result)["cap_travel_px"], 11.0)

    def test_spec_gap_threshold_changes_the_retracted_verdict(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        frames[1] = (CONTACT_FRAME, frame(hand_box=HAND_RETRACTED_BOX))
        result = evaluate(frames, facts, world, pixel_question(gap_px=13.0))
        self.assert_validated(result, "pass", frames)
        gap = rows_of(result)[(CONTACT_FRAME, "hand_cap_gap_px")]
        self.assertEqual(gap["threshold"], gap["value"])
        self.assertEqual(gap["threshold"], 13.0)

    def test_spec_residual_threshold_at_its_measured_boundary(self):
        camera = contact_camera()
        frames = [(BEFORE_FRAME, paint(RASTER, [(CAP_RGB, RESIDUAL_BEFORE_BOX)])),
                  (CONTACT_FRAME, paint(RASTER, [(CAP_RGB, RESIDUAL_CONTACT_BOX),
                                                 (HAND_RGB, RESIDUAL_HAND_BOX)]))]
        facts = facts_for({BEFORE_FRAME: RESIDUAL_BEFORE_ANCHOR,
                           CONTACT_FRAME: RESIDUAL_CONTACT_ANCHOR})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera})
        residual = abs(8.0 - (projected(camera, RESIDUAL_CONTACT_ANCHOR)[0]
                              - projected(camera, RESIDUAL_BEFORE_ANCHOR)[0]))
        for tolerance, verdict in ((residual, "pass"), (nextafter(residual, 0), "fail")):
            with self.subTest(tolerance=tolerance):
                result = evaluate(frames, facts, world, pixel_question(
                    displacement_tolerance_px=tolerance, min_travel_px=2.0))
                self.assert_validated(result, verdict, frames)
                row = rows_of(result)[(CONTACT_FRAME, "cap_displacement_residual_px")]
                self.assertEqual(row["value"], residual)
                self.assertEqual(row["threshold"], tolerance)

    def test_unknown_uses_the_supplied_declared_roi_and_the_validator_rejects_a_decoy(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        supplied = [(1, paint((5, 6), [])), frames[1]]
        for params in (pixel_question(), pixel_question(before_frame=None),
                       pixel_question(hand_matte="missing")):
            with self.subTest(params=params):
                result = evaluate(supplied, facts, world, params)
                doc, questions = self.assert_validated(result, "unknown", supplied)
                self.assertEqual({row["frame"] for row in result["evidence"]}, {CONTACT_FRAME})
                roi = rows_of(result)[(CONTACT_FRAME, "roi_px")]
                self.assertEqual(roi["bbox"], [0, 0, *PANEL])
                if params.get("before_frame") is not None and "hand_matte" not in params:
                    self.assertEqual(values_of(result)["hand_cap_gap_px"], 1.0)
                wrong = {**result, "evidence": [{**roi, "frame": 1}]}
                with self.assertRaises(validate.ContractRefused) as refused:
                    validate.check_result({**doc, "results": [wrong]}, questions)
                self.assertEqual(refused.exception.code, "evidence_frame_outside_range")

    def test_hidden_hand_validates_as_incomplete(self):
        frames, facts, world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        frames[1] = (CONTACT_FRAME, frame(hand_box=None))
        result = evaluate(frames, facts, world, pixel_question())
        self.assert_validated(result, "unknown", frames)
        self.assertIn((CONTACT_FRAME, "roi_px"), rows_of(result))
        self.assertNotIn((CONTACT_FRAME, "hand_cap_gap_px"), rows_of(result))
        self.assertEqual(values_of(result)["cap_travel_px"], 11.0)

    def test_motion_rows_stay_inside_their_own_crop(self):
        frames, facts, _ = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)
        crop = (300, 200, 500, 400)
        camera = contact_camera(crop=crop)
        frames[1] = (CONTACT_FRAME, frame(camera, hand_box=(68, 30, 88, 50), shape=(200, 200)))
        world = World({BEFORE_FRAME: contact_camera(), CONTACT_FRAME: camera})
        result = evaluate(frames, facts, world, pixel_question())
        self.assert_validated(result, "pass", frames)
        self.assertEqual(rows_of(result)[(CONTACT_FRAME, "cap_travel_px")]["bbox"],
                         [88, 28, 112, 52])
        self.assertEqual(values_of(result)["cap_travel_px"], 11.0)


class ProtocolTests(unittest.TestCase):
    """Malformed protocol use is a caller bug and must raise, not guess."""

    def setUp(self):
        self.frames, self.facts, self.world = moving_fixture(CAP_BEFORE, CAP_AT_CONTACT)

    def test_malformed_frames_raise(self):
        camera = contact_camera()
        good = frame(camera)
        for frames in ([(CONTACT_FRAME, good.astype(np.float32))],
                       [(CONTACT_FRAME, good[:, :, 0])],
                       [(CONTACT_FRAME, np.zeros((0, 8, 3), dtype=np.uint8))],
                       [(0, good)], [("215", good)], [good],
                       [(BEFORE_FRAME, good), (BEFORE_FRAME, good)]):
            with self.assertRaises(ValueError, msg=str(len(frames))):
                evaluate(frames, self.facts, self.world, question())

    def test_an_empty_frame_list_raises(self):
        """An empty observation is malformed: frame 0 and a zero-area bbox cite nothing."""
        with self.assertRaises(ValueError):
            evaluate([], facts_for({BEFORE_FRAME: CAP_BEFORE}), World({}), question())

    def test_no_supplied_declared_raster_is_unrepresentable(self):
        with self.assertRaisesRegex(ValueError, "supplied declared frame"):
            evaluate([(1, self.frames[0][1])], self.facts, self.world, pixel_question())

    def test_spec_travel_floor_must_be_finite_and_positive(self):
        for value in (0.0, -1.0, float("nan"), float("inf"), True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "min_travel_px"):
                evaluate(self.frames, self.facts, self.world, pixel_question(min_travel_px=value))

    def test_synonymous_tolerances_must_agree_and_travel_units_remain_distinct(self):
        for conflicts in ({"contact_gap_px": 1.0}, {"tolerance_px": 1.0}):
            with self.subTest(conflicts=conflicts), self.assertRaisesRegex(ValueError, "disagree"):
                evaluate(self.frames, self.facts, self.world, pixel_question(**conflicts))
        params = pixel_question(contact_gap_px=GAP_PX, tolerance_px=TOLERANCE_PX,
                                min_travel_m=0.1)
        result = evaluate(self.frames, self.facts, self.world, params)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(values_of(result)["cap_travel_px"], 11.0)
        self.assertEqual(values_of(result)["cap_travel_m"], TRAVEL_M)

    def test_passing_clause_without_its_metric_cannot_render_a_numeric_reason(self):
        original = detector._touch_clause

        def without_gap(*args):
            clause = original(*args)
            return replace(clause, rows=tuple(row for row in clause.rows
                                              if row["metric"] != "hand_cap_gap_px"))

        with patch.object(detector, "_touch_clause", without_gap):
            with self.assertRaisesRegex(RuntimeError, "missing evidence for hand_cap_gap_px"):
                evaluate(self.frames, self.facts, self.world, pixel_question())

    def test_malformed_params_raise(self):
        for overrides in ({"contact_frame": "215"}, {"contact_frame": 0},
                          {"contact_frame": 215.0}, {"contact_frame": -3},
                          {"before_frame": CONTACT_FRAME}, {"before_frame": NEXT_FRAME},
                          {"hand_rgb": [1, 2]}, {"hand_rgb": [1, 2, 256]},
                          {"cap_rgb": "abc"}, {"contact_gap_px": 0},
                          {"min_travel_m": -1.0}, {"tolerance_px": "2"},
                          {"tolerance_px": float("nan")}, {"id": ""}):
            with self.assertRaises(ValueError, msg=str(overrides)):
                evaluate(self.frames, self.facts, self.world, question(**overrides))

    def test_missing_id_params_or_view_raise(self):
        for params in ({"before_frame": BEFORE_FRAME}, None):
            with self.assertRaises(ValueError):
                evaluate(self.frames, self.facts, self.world, params)
        with self.assertRaises(ValueError):
            evaluate(self.frames, self.facts, None, question())
        with self.assertRaises(ValueError):
            evaluate(self.frames, None, self.world, question())


if __name__ == "__main__":
    unittest.main()
