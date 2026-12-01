# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixtures for the `contact_reads` mask-distance detector.

Every number the detector reports is recomputed here from the scene definition and
never from the detector.  CTX_RV_fixtures.md:116 freezes the pair this unit owns:
a 24x24 cap patch at cols 388-411 / rows 228-251, 576 px, centroid exactly
(400.000, 240.000); a 20x20 hand at cols 368-387 in frame 215; a nearest
pixel-centre gap of 1.0 px against a 1.5 px contact tolerance; and a -60 mm cap
displacement, cited there as 10.971 px at 3.5 m.

The rest of the rig is this unit's own [TARGET], chosen so that the cited row is
reproduced exactly: an 800x480 panel whose principal point is (400.0, 240.0), a
640 px focal length and a shot camera 3.5 m in front of the PLAY cap looking along
+Y with +Z up, giving 640 / 3.5 = 182.857143 px/m at the cap.  The cited 10.971 px
then falls out of 0.060 m at that scale as 10.971429 px, and a cap at the world
origin lands on the principal point with the cited 576 px and centroid.  The
0.02 m travel floor and the 2.0 px tolerance are [TARGET] values of this unit and
not of the cited row, which carries the 1.0 px / 1.5 px gap, the
`tip_travel_past_face_mm` pair and the 13.0 px / -60.0 mm negative; every
caller-facing test below moves them.

At the contact frame the cap is at the world origin, so it projects to the
principal point and its patch is exactly cols 388-411 / rows 228-251 with centroid
(400.0, 240.0) and 576 px.  The frozen hand patch is cols 368-387 / rows 230-249,
so the nearest *occupied* pixel centres of the two masks are one apart: the cited
1.0 px "touching" value against a 1.5 px tolerance (CTX_RV_fixtures.md:116).
Retracting the hand by 12 px gives the cited 13.0 px gap.

The declared cap displacement is 60 mm along world +X: from (-0.060, 0, 0) to
(0, 0, 0), which is 10.971429 px at the cap's depth.  The before frame is 203, the
cited cut frame that opens the contact shot, and the contact frame is 215, the cited
`hand_contact_frame` (CTX_RV_inputs3d.md:134); the delayed-touch control uses 216.

Masks, not boxes
----------------
The predecessor of this unit measured the gap between the two bounding boxes and
therefore passed a C-shaped hand whose only pixels near the cap were 8.06 px away
(RV_DECLARED_CONTACT_DISPLACEMENT_BRB-pre/PRE_REVIEW.txt, blocking 1).  A closed C
occupies exactly the frozen patch's box (368,230,388,250) and reads 1.0 px, while
the open C occupies (368,210,388,261) -- still 1.0 px from the cap's box by the
rejected metric -- and reads 8.062258 px between (387, 259) and (388, 251), so the
two metrics are forced apart.  A ring whose box *contains* the whole cap reads
7.0 px, so overlapping boxes never establish contact either.  The pre-review's
own two masks are replayed as well -- its C (61 px, box (368,210,388,252)) reads
18.027756 px and its 17 px ring reads 17.0 px, both inside a box that abuts or
contains the cap's box, so the defect the review probed is closed on its own
geometry and not only on this unit's.

One clause at a time
--------------------
Each compared clause has a scene where it, and only it, can decide, so a clause
cannot be neutered with the suite green:
`test_displacement_residual_fails_alone` fails on 2.971429 px of residual while
both cap-position errors stay inside 2.0 px, `test_cap_position_fails_alone` fails
on 2.971429 and 3.0 px of position while the residual stays at 0.028571 px, and
`test_displacement_residual_reads_the_vertical_axis` /
`test_cap_position_reads_the_vertical_axis` pin the y term of each.  Two sample
points either side of a clause leave its tolerance free to be rescaled, so
`test_cap_clauses_turn_within_a_billionth_of_their_value` and
`test_touch_and_travel_clauses_turn_within_a_billionth_of_their_value` bracket the
boundary itself: the verdict flips within 1e-9 of the measured value, which is what
makes a tolerance rebased by 1.001, 1.1, 1.5, +0.5 px or a ratio rounded to six
decimals die instead of passing.  The
caller's own `tolerance_px`, `contact_gap_px` and `min_travel_m` each flip a
decision in the same scene, and a measured failure outranks an unobservable
frame.

Occlusion limit, recorded
-------------------------
The cap landmark is the centroid of the cap's *visible* pixels, so a hand painted
over the cap moves it: covering 2 of the cap's 24 columns leaves 0.820896 px and
still passes, covering 8 leaves 3.076923 px and refuses although the touch still
reads 1.0 px, and painting the cap last returns 0.0 px.  The cited pair does not
occlude and the lane carries no cap matte, so the limit is recorded rather than
modelled (`test_a_hand_over_the_cap_moves_the_cap_landmark`).

`pixels_of` returns the painted lattice and `box_gap` is the rejected metric, so
every expectation below is derived twice: once from the scene definition and once
from the pixels the detector had to read.
"""

import contextlib
from dataclasses import dataclass
from math import hypot
from pathlib import Path
import sys
import types
import unittest

import numpy as np

import review.contact_pixels as package
from review.contact_pixels.contact_reads import (
    CAP_FACT,
    CROSSCHECK_KEYS,
    DEFAULT_CONTACT_GAP_PX,
    DEFAULT_MIN_TRAVEL_M,
    DEFAULT_TOLERANCE_PX,
    EVIDENCE_KEYS,
    LIVE_PARKED,
    MAX_REGION_PX,
    MIN_REGION_PX,
    OFFLINE_SEAT,
    RESULT_KEYS,
)

MODULE = "review.contact_pixels.contact_reads"
TEST_MODULE = "review.contact_pixels.test_contact_pixels"

PANEL = (800, 480)
RASTER = (PANEL[1], PANEL[0])
PRINCIPAL = (400.0, 240.0)
FOCAL = 640.0
DEPTH = 3.5
CAP_AT_CONTACT = (0.0, 0.0, 0.0)
CAP_BEFORE = (-0.060, 0.0, 0.0)
CAP_SIZE = 24
CAP_BOX = (388, 228, 412, 252)
CAP_BEFORE_BOX = (377, 228, 401, 252)
HAND_BOX = (368, 230, 388, 250)
HAND_RETRACTED_BOX = (356, 230, 376, 250)
HAND_CORNER_BOX = (384, 224, 388, 228)
HAND_FAR_CORNER_BOX = (383, 223, 387, 227)
GIANT_BOXES = ((0, 252, 800, 480), (0, 0, 200, 480), (600, 0, 800, 480))
HAND_RGB = (235, 206, 168)
CAP_RGB = (241, 76, 32)
BACKGROUND = (12, 12, 12)
BEFORE_FRAME = 203
CONTACT_FRAME = 215
NEXT_FRAME = 216
TRAVEL_M = 0.060
GAP_PX = 1.5
MIN_TRAVEL_M = 0.020
TOLERANCE_PX = 2.0
PAN_M = 0.200

TOUCHING_C_BOXES = ((368, 230, 370, 250), (370, 230, 388, 232), (370, 248, 388, 250))
OPEN_C_BOXES = ((368, 210, 370, 261), (370, 210, 388, 212), (370, 259, 388, 261))
RING_BOXES = ((376, 216, 424, 222), (376, 258, 424, 264),
              (376, 222, 382, 258), (418, 222, 424, 258))
SPLIT_BOXES = ((368, 230, 376, 250), (380, 230, 388, 250))
#: The pre-review's own C: col 368 rows 210-251 plus row 210 cols 368-387, 61 px.
PRE_REVIEW_C_BOXES = ((368, 210, 369, 252), (369, 210, 388, 211))
#: The pre-review's own ring: four 4 px bars with 17 px clearance inside, 960 px.
PRE_REVIEW_RING_BOXES = ((368, 208, 372, 272), (428, 208, 432, 272),
                         (372, 208, 428, 212), (372, 268, 428, 272))
#: Residual-only scene: the two cap patches sit 1.971429 px and 1.0 px off their projections.
RESIDUAL_BEFORE_BOX = (379, 228, 403, 252)
RESIDUAL_CONTACT_BOX = (387, 228, 411, 252)
RESIDUAL_HAND_BOX = (367, 230, 387, 250)
#: Position-only scene: the two cap patches sit 2.971429 px and 3.0 px off, residual 0.028571.
POSITION_BEFORE_BOX = (380, 228, 404, 252)
POSITION_CONTACT_BOX = (391, 228, 415, 252)
POSITION_HAND_BOX = (371, 230, 391, 250)
#: Vertical residual scene: -1 px then +1 px on y, so only the residual's y term decides.
SHIFTED_BEFORE_BOX = (377, 227, 401, 251)
SHIFTED_CONTACT_BOX = (388, 229, 412, 253)
SHIFTED_HAND_BOX = (368, 229, 388, 249)
#: Vertical position scene: the cap patch sits 7.0 px low, in one frame or in both.
LOW_CAP_BOX = (388, 235, 412, 259)
LOW_BEFORE_BOX = (377, 235, 401, 259)
LOW_HAND_BOX = (368, 237, 388, 257)
#: A hand 2 px short of the cap: outside the declared 1.5 px, inside a 1.5x widened 2.25 px.
SHORT_HAND_BOX = (368, 230, 387, 250)
#: A hand drawn over the cap's left columns, which hides part of the cap tag.
OCCLUDING_HAND = (380, 230, 396, 250)
THIN_TRAVEL_M = 0.010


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


def kind():
    """Resolve the module under test late, so a swapped mutant decides these tests."""
    return package.contact_reads


class Camera:
    """A pinhole shot view answering `(pixel, depth_m, status)`, as the adapter does."""

    def __init__(self, origin, forward=(0.0, 1.0, 0.0), film=PANEL, crop=None,
                 focal_px=FOCAL, principal=PRINCIPAL, near_m=0.008, far_m=1000.0):
        self.origin = origin
        self.forward = forward
        self.film = film
        self.crop = crop
        self.focal_px = focal_px
        self.principal = principal
        self.near_m = near_m
        self.far_m = far_m

    @property
    def bounds(self):
        return self.crop if self.crop is not None else (0, 0, self.film[0], self.film[1])

    def project(self, point):
        across = point[0] - self.origin[0]
        up = point[2] - self.origin[2]
        depth = (point[1] - self.origin[1]) * self.forward[1]
        if depth <= 0:
            return (None, depth, "behind")
        if not self.near_m <= depth <= self.far_m:
            return (None, depth, "clipped_depth")
        x0, y0, x1, y1 = self.bounds
        pixel = (self.principal[0] + self.focal_px * across / depth - x0,
                 self.principal[1] - self.focal_px * up / depth - y0)
        if not (0.0 <= pixel[0] < x1 - x0 and 0.0 <= pixel[1] < y1 - y0):
            return (None, depth, "outside_crop")
        return (pixel, depth, "in_frame")

    def pixel(self, point):
        pixel, _, status = self.project(point)
        assert status == "in_frame", status
        return pixel


class RecordCamera(Camera):
    """The same pinhole view answering an attribute record instead of a triple."""

    def project(self, point):
        pixel, depth, status = super().project(point)
        return Projection(pixel, depth, status)


class Blind:
    """A calibrated view record that states no projection at all."""

    status = "resolved"


class Exploding:
    """A `view(n, name)` callable that raises, as a broken view module would."""

    def __call__(self, number, name):
        raise KeyError(f"no shot for frame {number}")


class Raising:
    """A calibrated view whose `project` raises the exception it was built with."""

    status = "resolved"

    def __init__(self, error):
        self.error = error

    def project(self, point):
        raise self.error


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


def contact_camera():
    """The calibrated shot view: 3.5 m in front of the cap, looking along +Y."""
    return Camera(origin=(0.0, -DEPTH, 0.0))


def panned_camera(offset=PAN_M):
    """The same view after a lateral pan of `offset` metres: the image moves, not the cap."""
    return Camera(origin=(offset, -DEPTH, 0.0))


def behind_camera():
    """A shot view looking away from the cap, so its anchor has negative depth."""
    return Camera(origin=(0.0, -DEPTH, 0.0), forward=(0.0, -1.0, 0.0))


def box_at(size, centre):
    """A square half-open box centred as close to `centre` as the pixel lattice allows."""
    x0 = int(round(centre[0] - size / 2))
    y0 = int(round(centre[1] - size / 2))
    return (x0, y0, x0 + size, y0 + size)


def paint(blocks, shape=RASTER):
    """Paint half-open rectangles onto a fresh RGB8 frame."""
    height, width = shape
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    rgb[:, :] = BACKGROUND
    for colour, box in blocks:
        x0, y0, x1, y1 = box
        rgb[y0:y1, x0:x1] = colour
    return rgb


def pixels_of(rgb, colour):
    """The painted lattice of one colour, as `(row, column)` tuples."""
    mask = np.all(rgb == np.asarray(colour, dtype=np.uint8), axis=2)
    return {(int(row), int(column)) for row, column in zip(*np.nonzero(mask))}


def visited_centroid(rgb, colour):
    """The centroid of a colour's *visible* pixels, as the detector has to report it."""
    pixels = pixels_of(rgb, colour)
    return (sum(column for _, column in pixels) / len(pixels) + 0.5,
            sum(row for row, _ in pixels) / len(pixels) + 0.5)


def cap_offset(frames, index, camera, anchor):
    """The unrounded cap-position error of one painted frame, read off the lattice."""
    seen = visited_centroid(frames[index][1], CAP_RGB)
    pixel = camera.pixel(anchor)
    return hypot(seen[0] - pixel[0], seen[1] - pixel[1])


def cap_slip(frames, camera, before, contact):
    """The unrounded displacement residual of the painted pair, read off the lattice."""
    seen_before = visited_centroid(frames[0][1], CAP_RGB)
    seen_contact = visited_centroid(frames[1][1], CAP_RGB)
    pixel_before = camera.pixel(before)
    pixel_contact = camera.pixel(contact)
    return hypot((seen_contact[0] - seen_before[0]) - (pixel_contact[0] - pixel_before[0]),
                 (seen_contact[1] - seen_before[1]) - (pixel_contact[1] - pixel_before[1]))


def box_gap(first, second):
    """The rejected metric: the gap between two half-open boxes, in px."""
    across = max(0, max(second[0] - (first[2] - 1), first[0] - (second[2] - 1)))
    down = max(0, max(second[1] - (first[3] - 1), first[1] - (second[3] - 1)))
    return float(hypot(across, down))


def lattice_box(pixels):
    """The half-open box a painted lattice occupies."""
    return (min(column for _, column in pixels), min(row for row, _ in pixels),
            max(column for _, column in pixels) + 1, max(row for row, _ in pixels) + 1)


def seeded_lattice(generator):
    """A seeded random `(row, column)` lattice, as the two-tag fixture would paint it."""
    count = int(generator.integers(1, 24))
    return sorted({(int(row), int(column))
                   for row, column in zip(generator.integers(0, 24, count),
                                          generator.integers(0, 24, count))})


def disjoint(first, second):
    """Two lattices with no shared pixel, because two tags never occupy one pixel."""
    taken = set(first)
    kept = [pixel for pixel in second if pixel not in taken]
    return first, (kept or [(0, 23)])


def brute_force(first, second):
    """Independent nearest-pair oracle: every pair of the full matrix, no shared code."""
    one = np.array(sorted(first), dtype=np.int64)
    two = np.array(sorted(second), dtype=np.int64)
    rows = one[:, 0][:, None] - two[:, 0][None, :]
    columns = one[:, 1][:, None] - two[:, 1][None, :]
    squared = rows * rows + columns * columns
    index = divmod(int(squared.argmin()), two.shape[0])
    return (round(float(np.sqrt(squared[index])), 12),
            tuple(int(item) for item in one[index[0]]),
            tuple(int(item) for item in two[index[1]]))


def shot(camera, anchor, hand=None, cap=True, shape=RASTER, cap_box=None):
    """One declared frame: the cap where its anchor projects, and the hand boxes.

    The cap is painted first and every hand box after it, so a hand that overlaps
    the cap hides those cap pixels exactly as a real occlusion would.
    """
    blocks = []
    if cap:
        box = box_at(CAP_SIZE, camera.pixel(anchor)) if cap_box is None else cap_box
        blocks.append((CAP_RGB, box))
    for box in (hand or ()):
        blocks.append((HAND_RGB, box))
    return paint(blocks, shape)


def facts(anchors):
    """The per-frame facts; only `play_cap_position_m` is read, the rest is the lane shape."""
    return Facts({number: {"frame": number,
                           "seconds": round((number - 1) / 24.0, 6),
                           "camera": "U1 | Contact",
                           "world_from_bone": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
                           CAP_FACT: list(anchor)}
                  for number, anchor in anchors.items()})


def question(**overrides):
    """The [TARGET] fixture question, overridable per test."""
    params = {"id": "contact_reads", "before_frame": BEFORE_FRAME,
              "contact_frame": CONTACT_FRAME, "hand_rgb": list(HAND_RGB),
              "cap_rgb": list(CAP_RGB), "contact_gap_px": GAP_PX,
              "min_travel_m": MIN_TRAVEL_M, "tolerance_px": TOLERANCE_PX}
    params.update(overrides)
    return params


def declared(before=CAP_BEFORE, contact=CAP_AT_CONTACT, hand=(HAND_BOX,),
             before_camera=None, contact_camera_=None, shape=RASTER, cap_contact=True,
             before_box=None, contact_box=None):
    """The declared pair under a static camera, with the cap painted at each anchor.

    `before_box` / `contact_box` paint the cap somewhere other than its own
    projection, which is how a cap that sits off its declared position is staged.
    """
    before_camera = before_camera or contact_camera()
    contact_camera_ = contact_camera_ or before_camera
    frames = [(BEFORE_FRAME, shot(before_camera, before, None, True, shape, before_box)),
              (CONTACT_FRAME, shot(contact_camera_, contact, hand, cap_contact, shape,
                                   contact_box))]
    anchors = {BEFORE_FRAME: before, CONTACT_FRAME: contact}
    return frames, facts(anchors), World({BEFORE_FRAME: before_camera,
                                          CONTACT_FRAME: contact_camera_})


def rows_of(result):
    """The evidence rows keyed by `(frame, metric)`, so both frames stay distinct."""
    return {(row["frame"], row["metric"]): row for row in result["evidence"]}


def values_of(result):
    """The reported metric values, keyed by metric."""
    return {row["metric"]: row["value"] for row in result["evidence"]}


def crosses_of(result):
    """The facts crosscheck rows keyed by their own fact name."""
    return {row["fact"]: row for row in result["facts_crosscheck"]}


class Base(unittest.TestCase):
    """Shared assertion: the contract shape of one result row."""

    def assert_contract(self, result, shape=RASTER):
        """Every row carries exactly the contract's keys and a real, half-open box."""
        self.assertEqual(tuple(sorted(result)), tuple(sorted(RESULT_KEYS)))
        self.assertIn(result["verdict"], ("pass", "fail", "unknown"))
        self.assertEqual(result["id"], "contact_reads")
        self.assertTrue(result["reason"])
        self.assertIsInstance(result["confidence"], float)
        for row in result["evidence"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(EVIDENCE_KEYS)))
            x0, y0, x1, y1 = row["bbox"]
            self.assertGreaterEqual(row["frame"], 1)
            self.assertLess(x0, x1)
            self.assertLess(y0, y1)
            self.assertGreaterEqual(x0, 0)
            self.assertGreaterEqual(y0, 0)
            self.assertLessEqual(x1, shape[1])
            self.assertLessEqual(y1, shape[0])
            self.assertEqual(row["image"], "")
            self.assertIsInstance(row["value"], float)
            self.assertIsInstance(row["threshold"], float)
        for row in result["facts_crosscheck"]:
            self.assertEqual(tuple(sorted(row)), tuple(sorted(CROSSCHECK_KEYS)))
            self.assertEqual(len(row["projected_px"]), 2)
            self.assertEqual(len(row["observed_px"]), 2)


class FrozenPair(Base):
    """The owned pair this unit freezes: same boxes, frames, anchors and travel as BRB."""

    def test_visible_edge_contact_with_declared_travel_passes(self):
        """The shipped positive oracle: touching masks and a 60 mm cap displacement."""
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "pass")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertEqual(values["hand_region_px"], 400.0)
        self.assertEqual(values["cap_region_px"], 576.0)
        self.assertAlmostEqual(result["confidence"], 1.0 - 1.0 / GAP_PX, places=6)
        self.assertIn("the contact reads at frame 215", result["reason"])
        self.assertIn("1.000000 px hand-to-cap gap between hand pixel (387, 230) and cap"
                      " pixel (388, 230) against 1.5 px", result["reason"])
        self.assertIn("0.060000 m declared cap displacement against 0.02 m", result["reason"])
        self.assertIn("0.028571 px displacement residual against 2.0 px", result["reason"])
        self.assert_contract(result)

    def test_the_frozen_pair_keeps_the_brb_numbers(self):
        """Same boxes, frame numbers, projected positions and travel as the BRB fixture."""
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, fact_map, world, question())
        rows = rows_of(result)
        self.assertEqual(rows[(BEFORE_FRAME, "cap_region_px")]["bbox"], list(CAP_BEFORE_BOX))
        self.assertEqual(rows[(CONTACT_FRAME, "cap_region_px")]["bbox"], list(CAP_BOX))
        self.assertEqual(rows[(CONTACT_FRAME, "hand_region_px")]["bbox"], list(HAND_BOX))
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               0.028571, places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"],
                               0.0, places=6)
        crosses = crosses_of(result)
        self.assertEqual(sorted(crosses), sorted([f"{CAP_FACT}@f203", f"{CAP_FACT}@f215",
                                                  "cap_displacement_px@f203->f215"]))
        self.assertEqual(crosses[f"{CAP_FACT}@f203"]["projected_px"], [389.028571, 240.0])
        self.assertEqual(crosses[f"{CAP_FACT}@f203"]["observed_px"], [389.0, 240.0])
        self.assertEqual(crosses[f"{CAP_FACT}@f215"]["projected_px"], [400.0, 240.0])
        self.assertEqual(crosses[f"{CAP_FACT}@f215"]["observed_px"], [400.0, 240.0])
        self.assertAlmostEqual(crosses["cap_displacement_px@f203->f215"]["projected_px"][0],
                               10.971429, places=6)
        self.assertAlmostEqual(crosses["cap_displacement_px@f203->f215"]["observed_px"][0],
                               11.0, places=6)
        self.assertEqual({row["frame"] for row in result["evidence"]},
                         {BEFORE_FRAME, CONTACT_FRAME})

    def test_camera_motion_is_accounted_for(self):
        """A 200 mm pan moves the cap 48 px; only a per-frame projection survives it."""
        before, contact = panned_camera(), contact_camera()
        frames, fact_map, _ = declared(before_camera=before, contact_camera_=contact)
        world = World({BEFORE_FRAME: before, CONTACT_FRAME: contact})
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "pass")
        values = values_of(result)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.457143, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        observed = 400.0 - 352.0
        camera_only = contact.pixel(CAP_BEFORE)[0] - before.pixel(CAP_BEFORE)[0]
        self.assertAlmostEqual(abs(observed - camera_only), 11.428571, places=6)
        self.assertGreater(abs(observed - camera_only), TOLERANCE_PX)
        one_camera = observed - (contact.pixel(CAP_AT_CONTACT)[0] - contact.pixel(CAP_BEFORE)[0])
        self.assertAlmostEqual(observed, 48.0, places=6)
        self.assertAlmostEqual(one_camera, 37.028571, places=6)
        self.assertGreater(abs(one_camera), TOLERANCE_PX)
        self.assertAlmostEqual(observed - values["cap_displacement_residual_px"], 47.542857,
                               places=6)

    def test_tolerances_are_echoed(self):
        """Every compared threshold is echoed, and the defaults are this unit's [TARGET] ones."""
        frames, fact_map, world = declared()
        defaults = kind().evaluate(frames, fact_map, world,
                                   {"id": "contact_reads", "before_frame": BEFORE_FRAME,
                                    "contact_frame": CONTACT_FRAME,
                                    "hand_rgb": list(HAND_RGB), "cap_rgb": list(CAP_RGB)})
        self.assertEqual(defaults["verdict"], "pass")
        self.assertAlmostEqual(values_of(defaults)["hand_cap_gap_px"], 1.0, places=6)
        self.assertEqual(rows_of(defaults)[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"],
                         DEFAULT_CONTACT_GAP_PX)
        self.assertEqual(rows_of(defaults)[(CONTACT_FRAME, "cap_travel_m")]["threshold"],
                         DEFAULT_MIN_TRAVEL_M)
        self.assertEqual(rows_of(defaults)[(BEFORE_FRAME, "cap_position_error_px")]["threshold"],
                         DEFAULT_TOLERANCE_PX)
        wide = kind().evaluate(frames, fact_map, world,
                               question(contact_gap_px=9.0, min_travel_m=0.005,
                                        tolerance_px=6.5))
        self.assertEqual(rows_of(wide)[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"], 9.0)
        self.assertEqual(rows_of(wide)[(CONTACT_FRAME, "cap_travel_m")]["threshold"], 0.005)
        self.assertEqual(crosses_of(wide)[f"{CAP_FACT}@f215"]["tolerance_px"], 6.5)

    def test_crop_local_half_open_bbox(self):
        """Under a delivery crop every box and pixel is crop-local, not film coordinate."""
        crop = (300, 200, 500, 400)
        shape = (200, 200)
        camera = Camera(origin=(0.0, -DEPTH, 0.0), crop=crop)
        frames = [(BEFORE_FRAME, shot(camera, CAP_BEFORE, None, True, shape)),
                  (CONTACT_FRAME, shot(camera, CAP_AT_CONTACT, ((68, 30, 88, 50),), True, shape))]
        result = kind().evaluate(frames, facts({BEFORE_FRAME: CAP_BEFORE,
                                                CONTACT_FRAME: CAP_AT_CONTACT}),
                                 World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}),
                                 question())
        self.assertEqual(result["verdict"], "pass")
        rows = rows_of(result)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_region_px")]["bbox"], [88, 28, 112, 52])
        self.assertEqual(rows[(CONTACT_FRAME, "hand_region_px")]["bbox"], [68, 30, 88, 50])
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "hand_cap_gap_px")]["value"], 1.0, places=6)
        self.assertEqual(crosses_of(result)[f"{CAP_FACT}@f215"]["projected_px"], [100.0, 40.0])
        self.assert_contract(result, shape)

    def test_frame_selection_and_duplicates(self):
        """Only the declared frames are resolved, extras are ignored, duplicates raise."""
        frames, fact_map, _ = declared()
        camera = Camera(origin=(0.4, -DEPTH, 0.0))
        world = World({BEFORE_FRAME: contact_camera(), CONTACT_FRAME: contact_camera(),
                       BEFORE_FRAME + 4: camera})
        extra = list(frames) + [(BEFORE_FRAME + 4, shot(camera, (0.4, 0.0, 0.0), None))]
        result = kind().evaluate(extra, fact_map, world, question())
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(world.calls, [(BEFORE_FRAME, "shot"), (CONTACT_FRAME, "shot")])
        with self.assertRaises(ValueError):
            kind().evaluate(list(frames) + [frames[0]], fact_map, world, question())

    def test_determinism(self):
        """Two calls on the same frames, facts and views return equal result rows."""
        frames, fact_map, world = declared()
        self.assertEqual(kind().evaluate(frames, fact_map, world, question()),
                         kind().evaluate(frames, fact_map, world, question()))


class MaskDistance(Base):
    """The metric: nearest occupied pixel centres, never the bounding-box gap."""

    def test_abutting_masks_read_one_pixel(self):
        """Two masks whose nearest pixels abut read the cited 1.0 px."""
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, fact_map, world, question())
        contact = frames[1][1]
        hand = pixels_of(contact, HAND_RGB)
        cap = pixels_of(contact, CAP_RGB)
        distance, hand_pixel, cap_pixel = brute_force(hand, cap)
        self.assertAlmostEqual(distance, 1.0, places=9)
        self.assertEqual((hand_pixel[1], hand_pixel[0]), (387, 230))
        self.assertEqual((cap_pixel[1], cap_pixel[0]), (388, 230))
        rows = rows_of(result)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "hand_cap_gap_px")]["value"], 1.0, places=6)
        self.assertEqual(rows[(CONTACT_FRAME, "hand_witness_px")]["bbox"], [387, 230, 388, 231])
        self.assertEqual(rows[(CONTACT_FRAME, "cap_witness_px")]["bbox"], [388, 230, 389, 231])
        self.assertEqual(len(hand), 400)
        self.assertEqual(len(cap), 576)

    def test_corner_and_diagonal_adjacency(self):
        """A one-pixel diagonal reads 1.414214 px and passes; a two-pixel one fails."""
        near_frames, near_facts, near_world = declared(hand=(HAND_CORNER_BOX,))
        near = kind().evaluate(near_frames, near_facts, near_world, question())
        self.assertEqual(near["verdict"], "pass")
        self.assertAlmostEqual(values_of(near)["hand_cap_gap_px"], 1.414214, places=6)
        far_frames, far_facts, far_world = declared(hand=(HAND_FAR_CORNER_BOX,))
        far = kind().evaluate(far_frames, far_facts, far_world, question())
        self.assertEqual(far["verdict"], "fail")
        self.assertAlmostEqual(values_of(far)["hand_cap_gap_px"], 2.828427, places=6)

    def test_same_boxes_different_masks_disagree(self):
        """Identical boxes, frames, anchors and travel: the closed C passes, the open C fails."""
        closed_frames, closed_facts, closed_world = declared(hand=TOUCHING_C_BOXES)
        closed = kind().evaluate(closed_frames, closed_facts, closed_world, question())
        self.assertEqual(closed["verdict"], "pass")
        self.assertAlmostEqual(values_of(closed)["hand_cap_gap_px"], 1.0, places=6)
        self.assertEqual(values_of(closed)["hand_region_px"], 112.0)
        self.assertEqual(rows_of(closed)[(CONTACT_FRAME, "hand_region_px")]["bbox"],
                         list(HAND_BOX))
        frames, fact_map, world = declared(hand=OPEN_C_BOXES)
        open_ = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(open_["verdict"], "fail")
        self.assertAlmostEqual(values_of(open_)["hand_cap_gap_px"], 8.062258, places=6)
        self.assertIn("the contact does not read at frame 215", open_["reason"])
        self.assertIn("the nearest occupied hand pixel (387, 259) is 8.062258 px from the"
                      " nearest cap pixel (388, 251) at frame 215 against 1.5 px",
                      open_["reason"])
        self.assertEqual(rows_of(open_)[(CONTACT_FRAME, "hand_region_px")]["bbox"],
                         [368, 210, 388, 261])
        self.assertEqual(values_of(open_)["cap_travel_m"], TRAVEL_M)
        self.assert_contract(open_)

    def test_the_pre_review_false_pass_is_closed(self):
        """The probed C sits in a box 1.0 px from the cap, yet its pixels are 8.062258 px away."""
        frames, fact_map, world = declared(hand=OPEN_C_BOXES)
        result = kind().evaluate(frames, fact_map, world, question())
        hand = pixels_of(frames[1][1], HAND_RGB)
        cap = pixels_of(frames[1][1], CAP_RGB)
        hand_box, cap_box = lattice_box(hand), lattice_box(cap)
        self.assertEqual(hand_box, (368, 210, 388, 261))
        self.assertEqual(cap_box, CAP_BOX)
        self.assertAlmostEqual(box_gap(hand_box, cap_box), 1.0, places=9)
        self.assertLessEqual(box_gap(hand_box, cap_box), GAP_PX)
        self.assertEqual(len(hand), 174)
        self.assertEqual(result["verdict"], "fail")
        self.assertGreater(values_of(result)["hand_cap_gap_px"], GAP_PX)
        distance, hand_pixel, cap_pixel = brute_force(hand, cap)
        self.assertAlmostEqual(distance, 8.062258, places=6)
        self.assertEqual((hand_pixel[1], hand_pixel[0]), (387, 259))
        self.assertEqual((cap_pixel[1], cap_pixel[0]), (388, 251))

    def test_the_pre_review_masks_are_refused_on_their_own_geometry(self):
        """The pre-review's own C (18.027756 px) and ring (17.0 px) both fail here.

        Its C is col 368 rows 210-251 plus row 210 cols 368-387, box (368,210,388,252),
        which abuts the cap's box at 1.0 px; its ring is four 4 px bars whose box
        contains the cap, 17 px clear of it on every side, so the box metric reads
        0.0 px.  Both refuse on the pixels.
        """
        for label, boxes, gap, box, count, witness in (
                ("pre-review C", PRE_REVIEW_C_BOXES, 18.027756, (368, 210, 388, 252), 61,
                 (387, 210)),
                ("pre-review ring", PRE_REVIEW_RING_BOXES, 17.0, (368, 208, 432, 272), 960,
                 (388, 211))):
            with self.subTest(mask=label):
                frames, fact_map, world = declared(hand=boxes)
                result = kind().evaluate(frames, fact_map, world, question())
                hand = pixels_of(frames[1][1], HAND_RGB)
                cap = pixels_of(frames[1][1], CAP_RGB)
                distance, hand_pixel, cap_pixel = brute_force(hand, cap)
                self.assertEqual(len(hand), count)
                self.assertEqual(lattice_box(hand), box)
                self.assertLessEqual(lattice_box(hand)[0], CAP_BOX[0])
                self.assertLessEqual(box_gap(lattice_box(hand), CAP_BOX), 1.0)
                self.assertAlmostEqual(distance, gap, places=6)
                self.assertEqual((hand_pixel[1], hand_pixel[0]), witness)
                self.assertEqual(result["verdict"], "fail")
                self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], gap, places=6)
                rows = rows_of(result)
                self.assertEqual(rows[(CONTACT_FRAME, "hand_witness_px")]["bbox"],
                                 [hand_pixel[1], hand_pixel[0], hand_pixel[1] + 1,
                                  hand_pixel[0] + 1])
                self.assertEqual(rows[(CONTACT_FRAME, "cap_witness_px")]["bbox"],
                                 [cap_pixel[1], cap_pixel[0], cap_pixel[1] + 1,
                                  cap_pixel[0] + 1])
                self.assert_contract(result)

    def test_overlapping_boxes_are_not_contact(self):
        """A ring whose box contains the cap is 7.0 px away: overlapping boxes prove nothing."""
        frames, fact_map, world = declared(hand=RING_BOXES)
        result = kind().evaluate(frames, fact_map, world, question())
        hand = pixels_of(frames[1][1], HAND_RGB)
        cap = pixels_of(frames[1][1], CAP_RGB)
        hand_box = lattice_box(hand)
        self.assertEqual(hand_box, (376, 216, 424, 264))
        self.assertEqual(len(hand), 1008)
        self.assertLessEqual(box_gap(hand_box, CAP_BOX), 0.0)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], 7.0, places=6)
        distance, hand_pixel, cap_pixel = brute_force(hand, cap)
        self.assertAlmostEqual(distance, 7.0, places=9)
        rows = rows_of(result)
        self.assertEqual(rows[(CONTACT_FRAME, "hand_witness_px")]["bbox"],
                         [hand_pixel[1], hand_pixel[0], hand_pixel[1] + 1, hand_pixel[0] + 1])
        self.assertEqual(rows[(CONTACT_FRAME, "cap_witness_px")]["bbox"],
                         [cap_pixel[1], cap_pixel[0], cap_pixel[1] + 1, cap_pixel[0] + 1])

    def test_witness_pixels_are_the_nearest_pair(self):
        """Every reported witness is the brute-force nearest pair, for four masks."""
        for label, hand_boxes in (("closed C", TOUCHING_C_BOXES), ("open C", OPEN_C_BOXES),
                                  ("ring", RING_BOXES), ("corner", (HAND_CORNER_BOX,))):
            with self.subTest(hand=label):
                frames, fact_map, world = declared(hand=hand_boxes)
                result = kind().evaluate(frames, fact_map, world, question())
                hand = pixels_of(frames[1][1], HAND_RGB)
                cap = pixels_of(frames[1][1], CAP_RGB)
                distance, hand_pixel, cap_pixel = brute_force(hand, cap)
                rows = rows_of(result)
                self.assertAlmostEqual(rows[(CONTACT_FRAME, "hand_cap_gap_px")]["value"],
                                       distance, places=6)
                self.assertEqual(rows[(CONTACT_FRAME, "hand_witness_px")]["bbox"],
                                 [hand_pixel[1], hand_pixel[0], hand_pixel[1] + 1,
                                  hand_pixel[0] + 1])
                self.assertEqual(rows[(CONTACT_FRAME, "cap_witness_px")]["bbox"],
                                 [cap_pixel[1], cap_pixel[0], cap_pixel[1] + 1,
                                  cap_pixel[0] + 1])

    def test_bounded_window_keeps_the_metric(self):
        """A window around both marks measures the same 1.0 px and cites its own area."""
        window = (360, 210, 420, 260)
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, fact_map, world, question(search_roi=list(window)))
        self.assertEqual(result["verdict"], "pass")
        rows = rows_of(result)
        self.assertEqual(rows[(CONTACT_FRAME, "hand_cap_window_px")]["bbox"], list(window))
        self.assertEqual(rows[(CONTACT_FRAME, "hand_cap_window_px")]["value"], 3000.0)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "hand_cap_gap_px")]["value"], 1.0, places=6)

    def test_bounded_window_that_excludes_the_hand_is_unknown(self):
        """A window that cannot see the hand refuses; it never reports a short gap."""
        frames, fact_map, world = declared(hand=(HAND_RETRACTED_BOX,))
        unwindowed = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(unwindowed["verdict"], "fail")
        self.assertAlmostEqual(values_of(unwindowed)["hand_cap_gap_px"], 13.0, places=6)
        result = kind().evaluate(frames, fact_map, world,
                                 question(search_roi=[376, 210, 430, 270]))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("hand region AUSENTE", result["reason"])
        self.assertIn("hand_rgb", result["reason"])

    def test_bounded_window_that_clips_a_mark_is_unknown(self):
        """A window whose edge cuts the cap refuses instead of measuring the visible part."""
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, fact_map, world,
                                 question(search_roi=[390, 220, 420, 260]))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("clips it", result["reason"])

    def test_pruned_search_equals_brute_force(self):
        """A seeded property check: sixty random mask pairs agree with the brute-force pair."""
        generator = np.random.default_rng(20261201)
        for trial in range(60):
            first, second = disjoint(seeded_lattice(generator), seeded_lattice(generator))
            with self.subTest(trial=trial):
                distance, first_pixel, second_pixel = kind().nearest_pair_points(first, second)
                expected, expected_first, expected_second = brute_force(first, second)
                self.assertAlmostEqual(distance, expected, places=9)
                self.assertEqual((first_pixel, second_pixel),
                                 (expected_first, expected_second))

    def test_nearest_pair_contract(self):
        """The exported metric: exact distance, canonical tie-break and two guards."""
        metric = kind().nearest_pair_points
        self.assertEqual(metric(np.array([[5, 5]]), np.array([[5, 6]])), (1.0, (5, 5), (5, 6)))
        self.assertEqual(metric(np.array([[0, 0], [0, 1]]), np.array([[0, 2], [0, 3]])),
                         (1.0, (0, 1), (0, 2)))
        with self.assertRaises(ValueError):
            metric(np.zeros((0, 2), dtype=int), np.array([[0, 0]]))
        with self.assertRaises(ValueError):
            metric(np.array([[0, 0]]), np.zeros((0, 2), dtype=int))
        self.assertGreater(kind().PAIR_CHUNK, 0)


class ChosenClause(Base):
    """Every compared clause has a scene where it, and only it, decides the verdict."""

    def test_displacement_residual_fails_alone(self):
        """The residual decides: 2.971429 px against 2.0 while both positions stay inside 2.0."""
        frames, fact_map, world = declared(before_box=RESIDUAL_BEFORE_BOX,
                                           contact_box=RESIDUAL_CONTACT_BOX,
                                           hand=(RESIDUAL_HAND_BOX,))
        result = kind().evaluate(frames, fact_map, world, question())
        rows = rows_of(result)
        values = values_of(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               1.971429, places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 1.0,
                               places=6)
        for frame in (BEFORE_FRAME, CONTACT_FRAME):
            self.assertLessEqual(rows[(frame, "cap_position_error_px")]["value"], TOLERANCE_PX)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 2.971429, places=6)
        self.assertGreater(values["cap_displacement_residual_px"], TOLERANCE_PX)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertIn("leaves a 2.971429 px residual, against 2.0 px", result["reason"])
        self.assert_contract(result)

    def test_caller_tolerance_decides_the_residual(self):
        """The same scene passes at tolerance_px 3.0: the residual threshold is the caller's."""
        frames, fact_map, world = declared(before_box=RESIDUAL_BEFORE_BOX,
                                           contact_box=RESIDUAL_CONTACT_BOX,
                                           hand=(RESIDUAL_HAND_BOX,))
        result = kind().evaluate(frames, fact_map, world, question(tolerance_px=3.0))
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual(values_of(result)["cap_displacement_residual_px"], 2.971429,
                               places=6)
        crosses = crosses_of(result)
        self.assertEqual(crosses["cap_displacement_px@f203->f215"]["tolerance_px"], 3.0)
        self.assertEqual(crosses[f"{CAP_FACT}@f203"]["tolerance_px"], 3.0)

    def test_displacement_residual_reads_the_vertical_axis(self):
        """Opposite 1 px cap offsets leave 2.000204 px of residual on y and no position violation."""
        frames, fact_map, world = declared(before_box=SHIFTED_BEFORE_BOX,
                                           contact_box=SHIFTED_CONTACT_BOX,
                                           hand=(SHIFTED_HAND_BOX,))
        result = kind().evaluate(frames, fact_map, world, question(tolerance_px=1.5))
        rows = rows_of(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               1.000408, places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 1.0,
                               places=6)
        for frame in (BEFORE_FRAME, CONTACT_FRAME):
            self.assertLessEqual(rows[(frame, "cap_position_error_px")]["value"], 1.5)
        self.assertAlmostEqual(values_of(result)["cap_displacement_residual_px"], 2.000204,
                               places=6)
        self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], 1.0, places=6)
        self.assertIn("observed cap displacement of (11.000000, 2.000000) px against the"
                      " projected (10.971429, 0.000000) px leaves a 2.000204 px residual,"
                      " against 1.5 px", result["reason"])

    def test_cap_position_fails_alone(self):
        """The position clause decides: 2.971429 and 3.0 px while the residual stays 0.028571."""
        frames, fact_map, world = declared(before_box=POSITION_BEFORE_BOX,
                                           contact_box=POSITION_CONTACT_BOX,
                                           hand=(POSITION_HAND_BOX,))
        result = kind().evaluate(frames, fact_map, world, question())
        rows = rows_of(result)
        values = values_of(result)
        self.assertEqual(result["verdict"], "fail")
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               2.971429, places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 3.0,
                               places=6)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertLessEqual(values["cap_displacement_residual_px"], TOLERANCE_PX)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertIn("a 3.000000 px residual against 2.0 px", result["reason"])
        self.assertNotIn("displacement", result["reason"])
        self.assert_contract(result)

    def test_caller_tolerance_decides_the_cap_position(self):
        """The same scene passes at tolerance_px 4.0, so the position tolerance is the caller's."""
        frames, fact_map, world = declared(before_box=POSITION_BEFORE_BOX,
                                           contact_box=POSITION_CONTACT_BOX,
                                           hand=(POSITION_HAND_BOX,))
        result = kind().evaluate(frames, fact_map, world, question(tolerance_px=4.0))
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(crosses_of(result)[f"{CAP_FACT}@f215"]["tolerance_px"], 4.0)
        self.assertAlmostEqual(rows_of(result)[(CONTACT_FRAME, "cap_position_error_px")]["value"],
                               3.0, places=6)

    def test_cap_position_reads_the_vertical_axis(self):
        """A cap painted 7 px low fails on y alone; shifting both frames keeps the residual quiet."""
        frames, fact_map, world = declared(contact_box=LOW_CAP_BOX, hand=(LOW_HAND_BOX,))
        single = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(single["verdict"], "fail")
        self.assertAlmostEqual(rows_of(single)[(CONTACT_FRAME, "cap_position_error_px")]["value"],
                               7.0, places=6)
        frames, fact_map, world = declared(before_box=LOW_BEFORE_BOX, contact_box=LOW_CAP_BOX,
                                           hand=(LOW_HAND_BOX,))
        shifted = kind().evaluate(frames, fact_map, world, question())
        rows = rows_of(shifted)
        self.assertEqual(shifted["verdict"], "fail")
        self.assertAlmostEqual(rows[(BEFORE_FRAME, "cap_position_error_px")]["value"], 7.000058,
                               places=6)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 7.0,
                               places=6)
        self.assertAlmostEqual(values_of(shifted)["cap_displacement_residual_px"], 0.028571,
                               places=6)
        self.assertAlmostEqual(values_of(shifted)["hand_cap_gap_px"], 1.0, places=6)
        self.assertLessEqual(values_of(shifted)["cap_displacement_residual_px"], TOLERANCE_PX)

    def test_cap_clauses_turn_within_a_billionth_of_their_value(self):
        """The residual and the position clause each flip within 1e-9 of their own value.

        Two sample points either side of a clause leave its compared tolerance free to
        be rescaled, and a coarse bracket leaves a rounded or rescaled ratio inside it.
        These assertions put the boundary within a billionth of the clause's own value.
        """
        residual_scene = declared(before_box=RESIDUAL_BEFORE_BOX,
                                  contact_box=RESIDUAL_CONTACT_BOX, hand=(RESIDUAL_HAND_BOX,))
        residual = cap_slip(residual_scene[0], contact_camera(), CAP_BEFORE, CAP_AT_CONTACT)
        self.assertAlmostEqual(residual, 2.971429, places=6)
        position_scene = declared(before_box=POSITION_BEFORE_BOX,
                                  contact_box=POSITION_CONTACT_BOX, hand=(POSITION_HAND_BOX,))
        error = max(cap_offset(position_scene[0], 0, contact_camera(), CAP_BEFORE),
                    cap_offset(position_scene[0], 1, contact_camera(), CAP_AT_CONTACT))
        self.assertAlmostEqual(error, 3.0, places=9)
        for scene, value in ((residual_scene, residual), (position_scene, error)):
            for factor, verdict in ((1.0 - 1e-9, "fail"), (1.0 + 1e-9, "pass")):
                with self.subTest(value=value, factor=factor):
                    result = kind().evaluate(*scene, question(tolerance_px=value * factor))
                    self.assertEqual(result["verdict"], verdict)

    def test_touch_and_travel_clauses_turn_within_a_billionth_of_their_value(self):
        """The 13.0 px touch and the 10 mm travel each flip within 1e-9 of their own value."""
        frames, fact_map, world = declared(hand=(HAND_RETRACTED_BOX,))
        distance = brute_force(pixels_of(frames[1][1], HAND_RGB),
                               pixels_of(frames[1][1], CAP_RGB))[0]
        self.assertAlmostEqual(distance, 13.0, places=9)
        for factor, verdict in ((1.0 - 1e-9, "fail"), (1.0 + 1e-9, "pass")):
            with self.subTest(gap=factor):
                result = kind().evaluate(frames, fact_map, world,
                                         question(contact_gap_px=distance * factor))
                self.assertEqual(result["verdict"], verdict)
        frames, fact_map, world = declared(before=(-THIN_TRAVEL_M, 0.0, 0.0))
        for factor, verdict in ((1.0 - 1e-9, "pass"), (1.0 + 1e-9, "fail")):
            with self.subTest(floor=factor):
                result = kind().evaluate(frames, fact_map, world,
                                         question(min_travel_m=THIN_TRAVEL_M * factor,
                                                  tolerance_px=0.5))
                self.assertEqual(result["verdict"], verdict)

    def test_contact_tolerance_decides_the_touch(self):
        """A 2.0 px and a 13.0 px hand fail at 1.5 px and pass at the caller's own tolerance."""
        for hand, gap, tolerance in (((SHORT_HAND_BOX,), 2.0, 2.5),
                                     ((HAND_RETRACTED_BOX,), 13.0, 14.0)):
            with self.subTest(gap=gap):
                frames, fact_map, world = declared(hand=hand)
                tight = kind().evaluate(frames, fact_map, world, question())
                loose = kind().evaluate(frames, fact_map, world,
                                        question(contact_gap_px=tolerance))
                self.assertEqual(tight["verdict"], "fail")
                self.assertEqual(loose["verdict"], "pass")
                self.assertAlmostEqual(values_of(tight)["hand_cap_gap_px"], gap, places=6)
                self.assertAlmostEqual(values_of(loose)["hand_cap_gap_px"], gap, places=6)
                self.assertEqual(rows_of(tight)[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"],
                                 DEFAULT_CONTACT_GAP_PX)
                self.assertEqual(rows_of(loose)[(CONTACT_FRAME, "hand_cap_gap_px")]["threshold"],
                                 tolerance)

    def test_travel_floor_decides_the_displacement(self):
        """A 10 mm cap displacement fails the default 0.02 m floor and passes at 0.005 m."""
        frames, fact_map, world = declared(before=(-THIN_TRAVEL_M, 0.0, 0.0))
        tight = kind().evaluate(frames, fact_map, world, question(tolerance_px=0.5))
        loose = kind().evaluate(frames, fact_map, world,
                                question(min_travel_m=0.005, tolerance_px=0.5))
        self.assertEqual(tight["verdict"], "fail")
        self.assertEqual(loose["verdict"], "pass")
        self.assertAlmostEqual(values_of(tight)["cap_travel_m"], THIN_TRAVEL_M, places=9)
        self.assertAlmostEqual(values_of(loose)["cap_travel_m"], THIN_TRAVEL_M, places=9)
        self.assertEqual(rows_of(tight)[(CONTACT_FRAME, "cap_travel_m")]["threshold"],
                         DEFAULT_MIN_TRAVEL_M)
        self.assertEqual(rows_of(loose)[(CONTACT_FRAME, "cap_travel_m")]["threshold"], 0.005)
        self.assertAlmostEqual(rows_of(loose)[(BEFORE_FRAME, "cap_position_error_px")]["value"],
                               0.171429, places=6)
        self.assertAlmostEqual(values_of(loose)["cap_displacement_residual_px"], 0.171429,
                               places=6)
        self.assertAlmostEqual(values_of(loose)["hand_cap_gap_px"], 1.0, places=6)

    def test_missing_hand_keeps_the_failing_cap_evidence(self):
        """A wrong cap anchor remains measured when the hand is unavailable."""
        frames, _, world = declared(hand=())
        result = kind().evaluate(frames, facts({BEFORE_FRAME: CAP_BEFORE,
                                                CONTACT_FRAME: (0.020, 0.0, 0.0)}),
                                 world, question())
        self.assertEqual(result["verdict"], "unknown")
        rows = rows_of(result)
        self.assertIn((CONTACT_FRAME, "roi_px"), rows)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 3.657143)
        self.assertEqual(rows[(CONTACT_FRAME, "cap_displacement_residual_px")]["value"], 3.628571)
        self.assertIn("hand region AUSENTE", result["reason"])
        self.assertIn("a 3.657143 px residual against 2.0 px", result["reason"])
        self.assertIn("leaves a 3.628571 px residual, against 2.0 px", result["reason"])

    def test_missing_cap_keeps_the_failing_travel_evidence(self):
        """A missing cap on contact leaves zero declared travel as independent evidence."""
        frames, fact_map, world = declared(before=CAP_AT_CONTACT, cap_contact=False)
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(values_of(result)["cap_travel_m"], 0.0)
        self.assertIn((CONTACT_FRAME, "roi_px"), rows_of(result))
        self.assertIn("cap region AUSENTE", result["reason"])
        self.assertIn("moves 0.000000 m between frames 203 and 215 against 0.02 m",
                      result["reason"])

    def test_a_hand_over_the_cap_moves_the_cap_landmark(self):
        """Recorded limit: 2 hidden cap columns still pass, 8 refuse on the visible centroid."""
        for covered, expected, verdict in ((2, 0.820896, "pass"), (8, 3.076923, "fail")):
            with self.subTest(covered=covered):
                hand = (OCCLUDING_HAND[0], OCCLUDING_HAND[1],
                        OCCLUDING_HAND[0] + 8 + covered, OCCLUDING_HAND[3])
                frames, fact_map, world = declared(hand=(hand,))
                result = kind().evaluate(frames, fact_map, world, question())
                seen = visited_centroid(frames[1][1], CAP_RGB)
                row = rows_of(result)[(CONTACT_FRAME, "cap_position_error_px")]
                self.assertAlmostEqual(row["value"],
                                       hypot(seen[0] - PRINCIPAL[0], seen[1] - PRINCIPAL[1]),
                                       places=6)
                self.assertAlmostEqual(row["value"], expected, places=6)
                self.assertEqual(result["verdict"], verdict)
                self.assertAlmostEqual(values_of(result)["hand_cap_gap_px"], 1.0, places=6)
        order = paint([(HAND_RGB, OCCLUDING_HAND), (CAP_RGB, CAP_BOX)])
        frames = [(BEFORE_FRAME, shot(contact_camera(), CAP_BEFORE, None)),
                  (CONTACT_FRAME, order)]
        result = kind().evaluate(frames, facts({BEFORE_FRAME: CAP_BEFORE,
                                                CONTACT_FRAME: CAP_AT_CONTACT}),
                                 World({BEFORE_FRAME: contact_camera(),
                                        CONTACT_FRAME: contact_camera()}), question())
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual(rows_of(result)[(CONTACT_FRAME, "cap_position_error_px")]["value"],
                               0.0, places=6)


class Credit(Base):
    """A touch and a displacement are separate credits, and neither is borrowed."""

    def test_retracted_hand_fails_at_the_declared_frame(self):
        """Hold the cap motion and retract the hand: only the touch clause fails."""
        frames, fact_map, world = declared(hand=(HAND_RETRACTED_BOX,))
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 13.0, places=6)
        self.assertAlmostEqual(values["cap_travel_m"], TRAVEL_M, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.028571, places=6)
        self.assertIn("13.000000 px", result["reason"])
        self.assertGreater(result["confidence"], 1.0 - 1.0 / GAP_PX)

    def test_touch_on_the_following_frame_earns_nothing(self):
        """The same hand one frame late passes at 216 and fails at the declared 215."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, shot(camera, CAP_BEFORE, None)),
                  (CONTACT_FRAME, shot(camera, CAP_AT_CONTACT, (HAND_RETRACTED_BOX,))),
                  (NEXT_FRAME, shot(camera, CAP_AT_CONTACT, (HAND_BOX,)))]
        fact_map = facts({BEFORE_FRAME: CAP_BEFORE, CONTACT_FRAME: CAP_AT_CONTACT,
                          NEXT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: camera, CONTACT_FRAME: camera, NEXT_FRAME: camera})
        early = kind().evaluate(frames, fact_map, world, question())
        late = kind().evaluate(frames, fact_map, world, question(contact_frame=NEXT_FRAME))
        self.assertEqual(early["verdict"], "fail")
        self.assertAlmostEqual(values_of(early)["hand_cap_gap_px"], 13.0, places=6)
        self.assertEqual(late["verdict"], "pass")
        self.assertAlmostEqual(values_of(late)["hand_cap_gap_px"], 1.0, places=6)

    def test_camera_motion_alone_earns_no_travel(self):
        """A still cap under a 200 mm pan moves 36.571429 px but declares 0.0 m."""
        before, contact = panned_camera(), contact_camera()
        frames = [(BEFORE_FRAME, shot(before, CAP_AT_CONTACT, None)),
                  (CONTACT_FRAME, shot(contact, CAP_AT_CONTACT, (HAND_BOX,)))]
        fact_map = facts({BEFORE_FRAME: CAP_AT_CONTACT, CONTACT_FRAME: CAP_AT_CONTACT})
        world = World({BEFORE_FRAME: before, CONTACT_FRAME: contact})
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["cap_travel_m"], 0.0, places=9)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 0.428571, places=6)
        self.assertAlmostEqual(values["hand_cap_gap_px"], 1.0, places=6)
        moved = contact.pixel(CAP_AT_CONTACT)[0] - before.pixel(CAP_AT_CONTACT)[0]
        self.assertAlmostEqual(moved, 36.571429, places=5)
        self.assertIn("moves 0.000000 m between frames 203 and 215 against 0.02 m",
                      result["reason"])

    def test_stationary_cap_pixels_cannot_confirm_declared_travel(self):
        """The observed displacement fits both projections, even when they differ."""
        before, contact = panned_camera(), contact_camera()
        world = World({BEFORE_FRAME: before, CONTACT_FRAME: contact})
        for projected_shift, painted_shift in ((0, 0), (3, 1)):
            with self.subTest(projected_shift=projected_shift):
                axial_travel = 0.060
                moved = (projected_shift * (DEPTH + axial_travel) / FOCAL,
                         axial_travel, 0.0)
                hand_box = box_at(20, (378 + painted_shift, 240))
                cap_box = box_at(CAP_SIZE, (400 + painted_shift, 240))
                frames = [(BEFORE_FRAME, shot(before, CAP_AT_CONTACT, None)),
                          (CONTACT_FRAME, shot(contact, CAP_AT_CONTACT, (hand_box,),
                                               cap_box=cap_box))]
                fact_map = facts({BEFORE_FRAME: CAP_AT_CONTACT, CONTACT_FRAME: moved})
                result = kind().evaluate(frames, fact_map, world, question())
                moving = crosses_of(result)["cap_displacement_px@f203->f215"]
                camera_only = contact.pixel(CAP_AT_CONTACT)[0] - before.pixel(CAP_AT_CONTACT)[0]
                camera_error = abs(moving["observed_px"][0] - camera_only)
                self.assertAlmostEqual(moving["projected_px"][0] - camera_only,
                                       projected_shift, places=6)
                self.assertLessEqual(moving["error_px"], TOLERANCE_PX)
                self.assertLessEqual(camera_error, TOLERANCE_PX)
                self.assertGreaterEqual(values_of(result)["cap_travel_m"], axial_travel)
                self.assertEqual(values_of(result)["hand_cap_gap_px"], 1.0)
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn(f"Camera motion alone fits within {TOLERANCE_PX} px"
                              f" (residual {camera_error:.6f} px)", result["reason"])

    def test_wrong_cap_anchor_fails_as_measurement(self):
        """Facts that put the cap 20 mm right of where it is painted are a measured fail."""
        frames, fact_map, world = declared()
        result = kind().evaluate(frames, facts({BEFORE_FRAME: CAP_BEFORE,
                                                CONTACT_FRAME: (0.020, 0.0, 0.0)}),
                                 world, question())
        self.assertEqual(result["verdict"], "fail")
        values = values_of(result)
        self.assertAlmostEqual(values["cap_position_error_px"], 3.657143, places=5)
        self.assertAlmostEqual(values["cap_displacement_residual_px"], 3.628571, places=5)
        self.assertLess(result["confidence"], 1.0)

    def test_zero_travel_floor_is_refused(self):
        """A zero floor would make the displacement clause vacuous, so it raises."""
        frames, fact_map, world = declared()
        for bad in (0.0, -0.02):
            with self.subTest(min_travel_m=bad):
                with self.assertRaises(ValueError):
                    kind().evaluate(frames, fact_map, world, question(min_travel_m=bad))

    def test_declared_order_must_advance(self):
        """A before_frame that does not precede the contact frame is a usage error."""
        frames, fact_map, world = declared()
        with self.assertRaises(ValueError):
            kind().evaluate(frames, fact_map, world, question(before_frame=CONTACT_FRAME))


class Absence(Base):
    """An unobservable input is unknown with its inspected window, never a pass."""

    def test_missing_hand_pixels_are_unknown(self):
        """A contact frame without the hand tag refuses and still cites the cap's own error."""
        frames, fact_map, world = declared(hand=())
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("hand region AUSENTE", result["reason"])
        rows = rows_of(result)
        self.assertAlmostEqual(rows[(CONTACT_FRAME, "cap_position_error_px")]["value"], 0.0,
                               places=6)
        self.assert_contract(result)

    def test_missing_cap_pixels_are_unknown(self):
        """A frame without the cap tag refuses by literal instead of assuming a cap."""
        frames, fact_map, world = declared(cap_contact=False)
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("cap region AUSENTE", result["reason"])

    def test_hidden_hand_cites_the_inspected_window(self):
        """The unknown row carries the window that was searched, half-open and in frame."""
        frames, fact_map, world = declared(hand=())
        result = kind().evaluate(frames, fact_map, world, question())
        (row,) = [item for item in result["evidence"] if item["metric"] == "roi_px"]
        self.assertEqual(row["frame"], CONTACT_FRAME)
        x0, y0, x1, y1 = row["bbox"]
        self.assertLessEqual(x0, CAP_BOX[0])
        self.assertGreaterEqual(x1, CAP_BOX[2])
        self.assertLessEqual(y0, CAP_BOX[1])
        self.assertGreaterEqual(y1, CAP_BOX[3])
        self.assertEqual(row["value"], float((x1 - x0) * (y1 - y0)))

    def test_absent_anchor_is_unknown(self):
        """Facts without play_cap_position_m at a declared frame yield unknown."""
        frames, fact_map, world = declared()
        del fact_map[CONTACT_FRAME][CAP_FACT]
        result = kind().evaluate(frames, fact_map, world, question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("anchor AUSENTE", result["reason"])
        self.assertIn("215", result["reason"])

    def test_unresolvable_target_is_unknown(self):
        """A delivery crop that leaves the cap out, and a view looking away, both refuse."""
        evaluate = kind().evaluate
        crop = (300, 200, 500, 400)
        camera = Camera(origin=(0.0, -DEPTH, 0.0), crop=crop)
        shape = (200, 200)
        outside = evaluate([(BEFORE_FRAME, shot(camera, CAP_BEFORE, None, True, shape)),
                            (CONTACT_FRAME, shot(camera, CAP_AT_CONTACT, ((68, 30, 88, 50),),
                                                 True, shape))],
                           facts({BEFORE_FRAME: CAP_BEFORE,
                                  CONTACT_FRAME: (-0.700, 0.0, 0.0)}),
                           World({BEFORE_FRAME: camera, CONTACT_FRAME: camera}), question())
        self.assertEqual(outside["verdict"], "unknown")
        self.assertIn("outside_crop", outside["reason"])
        frames, fact_map, _ = declared()
        away = World({BEFORE_FRAME: contact_camera(), CONTACT_FRAME: behind_camera()})
        behind = evaluate(frames, fact_map, away, question())
        self.assertEqual(behind["verdict"], "unknown")
        self.assertIn("behind", behind["reason"])

    def test_absent_calibration_is_unknown(self):
        """No view, an unresolved view and a view without project() each carry their literal."""
        frames, fact_map, _ = declared()
        missing = kind().evaluate(frames, fact_map, World({}), question())
        self.assertEqual(missing["verdict"], "unknown")
        self.assertIn("calibration AUSENTE", missing["reason"])
        unresolved = kind().evaluate(frames, fact_map,
                                     World({BEFORE_FRAME: Unresolved("no row"),
                                            CONTACT_FRAME: Unresolved("no row")}), question())
        self.assertEqual(unresolved["verdict"], "unknown")
        self.assertIn("unresolved", unresolved["reason"])
        blind = kind().evaluate(frames, fact_map,
                                World({BEFORE_FRAME: Blind(), CONTACT_FRAME: Blind()}), question())
        self.assertEqual(blind["verdict"], "unknown")
        self.assertIn("states no project()", blind["reason"])

    def test_a_raising_view_or_projection_is_unknown(self):
        """A view callable or a projection that raises is an absent calibration, not a crash."""
        frames, fact_map, _ = declared()
        raised = kind().evaluate(frames, fact_map, Exploding(), question())
        self.assertEqual(raised["verdict"], "unknown")
        self.assertIn("calibration AUSENTE", raised["reason"])
        self.assertIn("raised", raised["reason"])
        for error in (KeyError("no shot"), ZeroDivisionError("degenerate"),
                      RuntimeError("gone"), TypeError("wrong arity")):
            with self.subTest(error=type(error).__name__):
                world = World({BEFORE_FRAME: Raising(error), CONTACT_FRAME: Raising(error)})
                result = kind().evaluate(frames, fact_map, world, question())
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("calibration AUSENTE", result["reason"])
                self.assert_contract(result)

    def test_unsupplied_contact_frame_is_unknown(self):
        """A frame list that omits the declared contact frame refuses by name."""
        camera = contact_camera()
        frames = [(BEFORE_FRAME, shot(camera, CAP_BEFORE, None)),
                  (NEXT_FRAME, shot(camera, CAP_AT_CONTACT, (HAND_BOX,)))]
        result = kind().evaluate(frames, facts({BEFORE_FRAME: CAP_BEFORE,
                                                NEXT_FRAME: CAP_AT_CONTACT}),
                                 World({BEFORE_FRAME: camera, NEXT_FRAME: camera}), question())
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("frame 215 was not supplied", result["reason"])

    def test_ambiguous_regions_are_unknown(self):
        """Two components, a tag under the floor and a tag over the mark bound all refuse."""
        split_frames, split_facts, split_world = declared(hand=SPLIT_BOXES)
        split = kind().evaluate(split_frames, split_facts, split_world, question())
        self.assertEqual(split["verdict"], "unknown")
        self.assertIn("components", split["reason"])
        tiny_frames, tiny_facts, tiny_world = declared(hand=((380, 240, 383, 243),))
        tiny = kind().evaluate(tiny_frames, tiny_facts, tiny_world, question())
        self.assertEqual(tiny["verdict"], "unknown")
        self.assertIn("region floor", tiny["reason"])
        huge_frames, huge_facts, huge_world = declared(hand=GIANT_BOXES)
        huge = kind().evaluate(huge_frames, huge_facts, huge_world, question())
        self.assertEqual(huge["verdict"], "unknown")
        self.assertIn("bound of a mark", huge["reason"])
        self.assertGreater(len(pixels_of(huge_frames[1][1], HAND_RGB)), MAX_REGION_PX)
        self.assertGreater(len(pixels_of(huge_frames[1][1], CAP_RGB)), MIN_REGION_PX)
        equal = kind().evaluate(*declared(), question(hand_rgb=list(CAP_RGB)))
        self.assertEqual(equal["verdict"], "unknown")
        self.assertIn("ambiguous", equal["reason"])

    def test_matte_roles_are_absent(self):
        """Every declared hand or cap matte is refused by literal, never invented."""
        frames, fact_map, world = declared()
        for key in ("hand_role", "cap_role", "hand_matte", "cap_matte", "hand_mask", "cap_mask"):
            with self.subTest(key=key):
                result = kind().evaluate(frames, fact_map, world, question(**{key: "hand"}))
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("the real lane carries neither", result["reason"])

    def test_absent_frame_declarations_are_unknown(self):
        """An absent before_frame or contact_frame is named, not guessed."""
        frames, fact_map, world = declared()
        for key in ("before_frame", "contact_frame"):
            with self.subTest(key=key):
                params = question()
                del params[key]
                result = kind().evaluate(frames, fact_map, world, params)
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn(f"{key} AUSENTE", result["reason"])

class Protocol(Base):
    """Malformed protocol use raises; only a resolved absence returns a verdict."""

    def test_malformed_frames_raise(self):
        """Seven malformed frame shapes or numbers are refused before any observation."""
        frames, fact_map, world = declared()
        cases = {
            "float raster": [(215, np.zeros((4, 4, 3), dtype=np.float32))],
            "2-D raster": [(215, np.zeros((4, 4), dtype=np.uint8))],
            "zero extent": [(215, np.zeros((0, 4, 3), dtype=np.uint8))],
            "frame zero": [(0, frames[1][1])],
            "string number": [("215", frames[1][1])],
            "bare array": [frames[1][1]],
            "three items": [(215, frames[1][1], "extra")],
        }
        for label, value in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    kind().evaluate(value, fact_map, world, question())

    def test_malformed_params_raise(self):
        """Seventeen malformed parameters raise instead of deciding something else."""
        frames, fact_map, world = declared()
        cases = {
            "string": "not params",
            "empty id": question(id=""),
            "zero frame": question(contact_frame=0),
            "float frame": question(contact_frame=215.5),
            "negative frame": question(before_frame=-1),
            "string frame": question(before_frame="203"),
            "short rgb": question(hand_rgb=[1, 2]),
            "out of range rgb": question(cap_rgb=[0, 0, 256]),
            "zero gap": question(contact_gap_px=0),
            "negative travel": question(min_travel_m=-1.0),
            "string tolerance": question(tolerance_px="2.0"),
            "nan tolerance": question(tolerance_px=float("nan")),
            "short roi": question(search_roi=[0, 0, 10]),
            "string roi": question(search_roi=[0, 0, 10, "20"]),
            "degenerate roi": question(search_roi=[10, 0, 10, 20]),
            "negative roi": question(search_roi=[-1, 0, 10, 20]),
            "roi outside raster": question(search_roi=[0, 0, PANEL[0] + 1, 20]),
        }
        for label, params in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    kind().evaluate(frames, fact_map, world, params)

    def test_malformed_arguments_raise(self):
        """A non-callable view and facts that cannot be indexed raise by name."""
        frames, fact_map, world = declared()
        with self.assertRaises(ValueError):
            kind().evaluate(frames, fact_map, "not a view", question())
        with self.assertRaises(ValueError):
            kind().evaluate(frames, 7, world, question())
        with self.assertRaises(ValueError):
            kind().evaluate(frames, fact_map, world, None)

    def test_facts_may_be_a_sequence(self):
        """A one-based sequence of facts records is accepted, as the adapter delivers it."""
        frames, fact_map, world = declared()
        sequence = [None] * (CONTACT_FRAME + 1)
        sequence[BEFORE_FRAME] = dict(fact_map[BEFORE_FRAME])
        sequence[CONTACT_FRAME] = dict(fact_map[CONTACT_FRAME])
        result = kind().evaluate(frames, sequence, world, question())
        self.assertEqual(result["verdict"], "pass")


class Receipt(Base):
    """The emitted rows must survive the frozen result validator, not only this suite."""

    def assert_validated(self, result, verdict, frames):
        from review.media import validate

        questions = {"schema": "rea.review.questions.v0",
                     "questions": [{"id": "contact_reads", "kind": "contact_reads",
                                    "shots": ["S01"],
                                    "frames": [BEFORE_FRAME, CONTACT_FRAME]}]}
        document = {"schema": "rea.review.result.v0", "level": "quick", "verdict": verdict,
                    "inputs": {"media_sha256": "0" * 64, "facts_sha256": None,
                               "questions_sha256": "0" * 64, "frames": frames},
                    "tools": [{"name": "video-rea"}], "results": [result], "refusals": []}
        self.assertEqual(validate.check_result(document, questions),
                         {"verdict": verdict, "results": {"contact_reads": result["verdict"]}})
        self.assertTrue({row["frame"] for row in result["evidence"]}.issubset(frames))

    def test_frozen_pass_rows_validate(self):
        frames, fact_map, world = declared()
        frames.append((NEXT_FRAME, frames[-1][1]))
        result = kind().evaluate(frames, fact_map, world, question())
        self.assert_validated(result, "pass", [BEFORE_FRAME, CONTACT_FRAME, NEXT_FRAME])

    def test_missing_declaration_cites_the_supplied_declared_raster(self):
        frames, fact_map, world = declared()
        frames = [(1, frames[0][1]), *frames]
        for missing, witness in (("contact_frame", BEFORE_FRAME), ("before_frame", CONTACT_FRAME)):
            with self.subTest(missing=missing):
                params = question()
                del params[missing]
                result = kind().evaluate(frames, fact_map, world, params)
                self.assertIn(f"{missing} AUSENTE", result["reason"])
                self.assert_validated(result, "incomplete", [1, BEFORE_FRAME, CONTACT_FRAME])
                (row,) = result["evidence"]
                self.assertEqual(row["frame"], witness)
                self.assertEqual(row["metric"], "raster_area_px")
                self.assertEqual(row["bbox"], [0, 0, RASTER[1], RASTER[0]])
                self.assertEqual(row["value"], float(RASTER[0] * RASTER[1]))

    def test_malformed_declaration_precedes_matte_refusal(self):
        frames, fact_map, world = declared()
        for params, error in (
                (question(contact_frame="215", hand_matte="hand"), "contact_frame"),
                (question(contact_frame=None, before_frame="203", hand_matte="hand"),
                 "before_frame"),
                (question(before_frame=CONTACT_FRAME, hand_matte="hand"), "must precede")):
            with self.subTest(params=params):
                with self.assertRaisesRegex(ValueError, error):
                    kind().evaluate(frames, fact_map, world, params)

    def test_no_supplied_declared_raster_is_a_typed_refusal(self):
        from review.media import validate

        frames, fact_map, world = declared()
        for supplied, params in (([], question()), ([], question(contact_frame=None)),
                                 ([(1, frames[0][1])], question()),
                                 (frames, question(before_frame=None, contact_frame=None))):
            with self.subTest(numbers=[n for n, _ in supplied], params=params):
                with self.assertRaisesRegex(ValueError, "requires pixel evidence"):
                    kind().evaluate(supplied, fact_map, world, params)
        frames.append((NEXT_FRAME, frames[-1][1]))
        result = kind().evaluate(frames, fact_map, world, question())
        empty_evidence = dict(result, evidence=[], verdict="unknown")
        with self.assertRaisesRegex(validate.ContractRefused, r"evidence \(minItems\)"):
            self.assert_validated(empty_evidence, "incomplete",
                                  [BEFORE_FRAME, CONTACT_FRAME, NEXT_FRAME])

    def test_an_unsupplied_endpoint_is_never_an_evidence_row(self):
        frames, fact_map, world = declared()
        for supplied in frames:
            with self.subTest(number=supplied[0]):
                samples = [supplied, (NEXT_FRAME, supplied[1]), (NEXT_FRAME + 1, supplied[1])]
                result = kind().evaluate(samples, fact_map, world, question())
                self.assert_validated(result, "incomplete", [number for number, _ in samples])


class Live(Base):
    """The live path is refused by literal; this unit has no capture seat."""

    def test_live_gate_refused(self):
        """Only the offline quick seat answers None; every other seat keeps its literal."""
        self.assertIsNone(kind().refuse_live(OFFLINE_SEAT))
        for seat in ("vision_pool", "capsule_capture", "cross_family_model", "network_read"):
            with self.subTest(seat=seat):
                refusal = kind().refuse_live(seat)
                self.assertEqual(sorted(refusal), ["literal", "seat"])
                self.assertEqual(refusal["seat"], seat)
                self.assertEqual(refusal["literal"], LIVE_PARKED)
        self.assertEqual(kind().refuse_live(OFFLINE_SEAT, "full"),
                         {"seat": OFFLINE_SEAT, "literal": LIVE_PARKED})
        for seat in (None, "", 7):
            with self.subTest(seat=seat):
                with self.assertRaises(ValueError):
                    kind().refuse_live(seat)

    def test_no_capture_surface_exists(self):
        """The module exposes no capture, matte or camera-recovery route at all."""
        module = kind()
        for name in ("capture", "load_matte", "from_pixels", "recover_camera"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(module, name))
        self.assertEqual(module.MIN_REGION_PX, 16)
        self.assertEqual(module.DEFAULT_CONTACT_GAP_PX, 1.5)


class Mutants(Base):
    """Every surviving mutant of the check must change a decision recorded above."""

    CASES = (
        ("the bounding-box gap replaces the mask distance",
         "    distance, hand_pixel, cap_pixel = nearest_pair_points(contact.hand.pixels,\n"
         "                                                          contact.cap.pixels)",
         "    across = max(0, max(contact.cap.bbox[0] - (contact.hand.bbox[2] - 1),\n"
         "                        contact.hand.bbox[0] - (contact.cap.bbox[2] - 1)))\n"
         "    down = max(0, max(contact.cap.bbox[1] - (contact.hand.bbox[3] - 1),\n"
         "                      contact.hand.bbox[1] - (contact.cap.bbox[3] - 1)))\n"
         "    distance = hypot(across, down)\n"
         "    hand_pixel = (contact.hand.bbox[1], contact.hand.bbox[0])\n"
         "    cap_pixel = (contact.cap.bbox[1], contact.cap.bbox[0])",
         "boxgap", "test_the_pre_review_false_pass_is_closed"),
        ("the euclidean metric replaced by a chebyshev one",
         "    return rows * rows + columns * columns",
         "    return np.maximum(rows * rows, columns * columns)",
         "chebyshev", "test_same_boxes_different_masks_disagree"),
        ("the touch tolerance ignored",
         "    refused = distance > question.contact_gap_px",
         "    refused = False",
         "touch", "test_retracted_hand_fails_at_the_declared_frame"),
        ("the travel floor dropped",
         "    ratio = question.min_travel_m / travel if travel > 0.0 else MAX_RATIO",
         "    ratio = 0.0",
         "travel", "test_camera_motion_alone_earns_no_travel"),
        ("the per-frame camera compensation dropped",
         "    camera, refusal = _shot_camera(view, number)",
         "    camera, refusal = _shot_camera(view, question.contact_frame)",
         "camera", "test_camera_motion_is_accounted_for"),
        ("an unobservable clause counted as a pass",
         "    return _Clause(\"unknown\", 0.0, (_row(seen.number, roi, \"roi_px\", _area(roi),"
         " 1.0),), (),\n                   note, required_mask_missing)",
         "    return _Clause(\"pass\", 0.0, (_row(seen.number, roi, \"roi_px\", _area(roi),"
         " 1.0),), (),\n                   note, required_mask_missing)",
         "unknown", "test_missing_hand_pixels_are_unknown"),
        ("the bounded window ignored",
         "    if question.window is None:\n        return (0, 0, width, height)",
         "    if True:\n        return (0, 0, width, height)",
         "window", "test_bounded_window_that_excludes_the_hand_is_unknown"),
        ("a clipped mark measured anyway",
         "    if clipped is not None:\n        return None, clipped",
         "    if False:\n        return None, clipped",
         "clip", "test_bounded_window_that_clips_a_mark_is_unknown"),
        ("the region floor removed",
         "    if count < MIN_REGION_PX:",
         "    if count < 0:",
         "floor", "test_ambiguous_regions_are_unknown"),
        ("multi-component marks accepted",
         "    if len(blobs) != 1:",
         "    if not blobs:",
         "blobs", "test_ambiguous_regions_are_unknown"),
        ("the parked live path answered",
         "    return {\"seat\": seat, \"literal\": LIVE_PARKED}",
         "    return {\"seat\": seat, \"literal\": \"OK\"}",
         "live", "test_live_gate_refused"),
        ("the displacement residual neutered",
         "    ratio = residual / question.tolerance_px",
         "    ratio = 0.0",
         "residual0", "test_displacement_residual_fails_alone"),
        ("the displacement residual tolerance doubled",
         "    ratio = residual / question.tolerance_px",
         "    ratio = residual / (question.tolerance_px * 2.0)",
         "residualx2", "test_displacement_residual_fails_alone"),
        ("the displacement residual tolerance defaulted",
         "    ratio = residual / question.tolerance_px",
         "    ratio = residual / DEFAULT_TOLERANCE_PX",
         "residualdef", "test_caller_tolerance_decides_the_residual"),
        ("the displacement residual on the x axis only",
         "    residual = hypot(observed[0] - projected[0], observed[1] - projected[1])",
         "    residual = abs(observed[0] - projected[0])",
         "residualx", "test_displacement_residual_reads_the_vertical_axis"),
        ("the cap position neutered",
         "    ratio = error / question.tolerance_px",
         "    ratio = 0.0",
         "position0", "test_cap_position_fails_alone"),
        ("the cap position tolerance doubled",
         "    ratio = error / question.tolerance_px",
         "    ratio = error / (question.tolerance_px * 2.0)",
         "positionx2", "test_cap_position_fails_alone"),
        ("the cap position tolerance fivefold",
         "    ratio = error / question.tolerance_px",
         "    ratio = error / (question.tolerance_px * 5.0)",
         "positionx5", "test_cap_position_fails_alone"),
        ("the cap position tolerance defaulted",
         "    ratio = error / question.tolerance_px",
         "    ratio = error / DEFAULT_TOLERANCE_PX",
         "positiondef", "test_caller_tolerance_decides_the_cap_position"),
        ("the cap position y term dropped",
         "    error = hypot(seen.cap.centroid[0] - seen.projected[0],\n"
         "                  seen.cap.centroid[1] - seen.projected[1])",
         "    error = abs(seen.cap.centroid[0] - seen.projected[0])",
         "positiony", "test_cap_position_reads_the_vertical_axis"),
        ("the touch tolerance widened",
         "    refused = distance > question.contact_gap_px",
         "    refused = distance > question.contact_gap_px * 1.5",
         "touchx15", "test_contact_tolerance_decides_the_touch"),
        ("the touch tolerance defaulted",
         "    refused = distance > question.contact_gap_px",
         "    refused = distance > DEFAULT_CONTACT_GAP_PX",
         "touchdef", "test_contact_tolerance_decides_the_touch"),
        ("any positive travel credited",
         "    ratio = question.min_travel_m / travel if travel > 0.0 else MAX_RATIO",
         "    ratio = 0.0 if travel > 0.0 else MAX_RATIO",
         "travelany", "test_travel_floor_decides_the_displacement"),
        ("the travel floor defaulted",
         "    ratio = question.min_travel_m / travel if travel > 0.0 else MAX_RATIO",
         "    ratio = DEFAULT_MIN_TRAVEL_M / travel if travel > 0.0 else MAX_RATIO",
         "traveldef", "test_travel_floor_decides_the_displacement"),
        ("a measured failure overriding a missing required mask",
         "    if any(clause.verdict == \"unknown\" and clause.required_mask_missing for clause in clauses):\n"
         "        return \"unknown\", 0.0\n",
         "",
         "maskprecedence", "test_missing_hand_keeps_the_failing_cap_evidence"),
        ("the no-raster refusal replaced by a fabricated measurement",
         "        raise ValueError(\"rea.review.result.v0 requires pixel evidence from a supplied declared frame\")",
         "        row = _row(contact_frame or 1, (0, 0, 1, 1), \"roi_px\", 1.0, 1.0)\n"
         "        return _result(question_id, \"unknown\", 0.0, (row,), (), \"synthetic window\")",
         "fabricatedrow", "test_no_supplied_declared_raster_is_a_typed_refusal"),
        ("the rival camera-only prediction ignored",
         "    if camera_error <= question.tolerance_px:",
         "    if False:",
         "nocamerarival", "test_stationary_cap_pixels_cannot_confirm_declared_travel"),
        ("using prediction separation in place of fit to the observed pixels",
         "    if camera_error <= question.tolerance_px:",
         "    if hypot(projected[0] - camera_only[0], projected[1] - camera_only[1]) <= question.tolerance_px:",
         "rivaldistance", "test_stationary_cap_pixels_cannot_confirm_declared_travel"),
        ("the vertical component omitted from the displacement reason",
         "    note = (f\"the observed cap displacement of ({observed[0]:.6f}, {observed[1]:.6f}) px\"\n"
         "            f\" against the projected ({projected[0]:.6f}, {projected[1]:.6f}) px\"",
         "    note = (f\"the observed cap displacement of {observed[0]:.6f} px\"\n"
         "            f\" against the projected {projected[0]:.6f} px\"",
         "residualreason", "test_displacement_residual_reads_the_vertical_axis"),
        ("the projection's own exception escaping",
         "    try:\n        result = camera.project(point)\n    except Exception:",
         "    try:\n        result = camera.project(point)\n"
         "    except (TypeError, ValueError, AttributeError):",
         "projectraise", "test_a_raising_view_or_projection_is_unknown"),
        ("the view call's own exception escaping",
         "    try:\n        camera = view(number, \"shot\")\n    except Exception:",
         "    try:\n        camera = view(number, \"shot\")\n    except ZeroDivisionError:",
         "viewraise", "test_a_raising_view_or_projection_is_unknown"),
        ("the cap landmark taken from the box instead of the visible pixels",
         "    return _Mark(count, (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5),"
         " bbox, pixels), None",
         "    return _Mark(count, ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0),"
         " bbox, pixels), None",
         "boxcentre", "test_a_hand_over_the_cap_moves_the_cap_landmark"),
        ("the displacement residual tolerance rebased by a tenth",
         "    ratio = residual / question.tolerance_px",
         "    ratio = residual / (question.tolerance_px * 1.1)",
         "residualx11", "test_cap_clauses_turn_within_a_billionth_of_their_value"),
        ("the cap position tolerance rebased by a tenth",
         "    ratio = error / question.tolerance_px",
         "    ratio = error / (question.tolerance_px * 1.1)",
         "positionx11", "test_cap_clauses_turn_within_a_billionth_of_their_value"),
        ("the cap position tolerance loosened by half a pixel",
         "    ratio = error / question.tolerance_px",
         "    ratio = error / (question.tolerance_px + 0.5)",
         "positionplus", "test_cap_clauses_turn_within_a_billionth_of_their_value"),
    )

    #: Distinct fixture tests killed, measured by this fixture, one full suite run per
    #: mutant.  A test that fails twice (once per subtest) counts once.
    KILLS = {"boxgap": 8, "chebyshev": 8, "touch": 10, "travel": 4, "camera": 5,
             "unknown": 11, "window": 4, "clip": 1, "floor": 1, "blobs": 1, "live": 1,
             "residual0": 4, "residualx2": 4, "residualdef": 2, "residualx": 1,
             "position0": 4, "positionx2": 3, "positionx5": 4, "positiondef": 2,
             "positiony": 2, "touchx15": 2, "touchdef": 2, "travelany": 2,
             "traveldef": 2, "maskprecedence": 2, "fabricatedrow": 1, "nocamerarival": 1,
             "rivaldistance": 1, "residualreason": 1, "projectraise": 1, "viewraise": 1,
             "boxcentre": 1, "residualx11": 1, "positionx11": 1, "positionplus": 1}

    def module_from(self, source, name):
        """Build one mutated copy of the module in memory, with no file left behind."""
        module = types.ModuleType(f"_rv_contact_pixels_{name}")
        module.__file__ = kind().__file__
        exec(compile(source, kind().__file__, "exec"), module.__dict__)
        return module

    @contextlib.contextmanager
    def swapped(self, module):
        """Serve one mutated module to the fixtures, then restore the real one."""
        previous_module = sys.modules.get(MODULE)
        previous_attribute = getattr(package, "contact_reads", None)
        sys.modules[MODULE] = module
        package.contact_reads = module
        try:
            yield
        finally:
            if previous_module is not None:
                sys.modules[MODULE] = previous_module
            if previous_attribute is not None:
                package.contact_reads = previous_attribute

    def run_suite(self):
        """Run every fixture class except this one, and return the killed test names."""
        names = [f"{TEST_MODULE}.{label}" for label in
                 ("FrozenPair", "MaskDistance", "ChosenClause", "Credit", "Absence",
                  "Protocol", "Receipt", "Live")]
        suite = unittest.TestLoader().loadTestsFromNames(names)
        result = unittest.TestResult()
        suite.run(result)
        killed = sorted({failure[0].id().split(" ")[0].rsplit(".", 1)[-1]
                         for failure in result.failures + result.errors})
        self.assertGreater(result.testsRun, 0)
        return killed

    def test_every_mutant_is_killed_and_the_counts_match(self):
        """Each mutant changes a recorded decision, and its kill count is the cited one."""
        source = Path(kind().__file__).read_text()
        measured = {}
        for label, old, new, key, killer in self.CASES:
            with self.subTest(mutant=label):
                self.assertEqual(source.count(old), 1, f"{old!r} is not a single anchor")
                mutant = self.module_from(source.replace(old, new), key)
                with self.swapped(mutant):
                    killed = self.run_suite()
                self.assertIn(killer, killed, f"{label} survived {killer}")
                measured[key] = len(killed)
        self.assertEqual(measured, self.KILLS)


if __name__ == "__main__":
    unittest.main()
