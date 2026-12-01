# SPDX-License-Identifier: AGPL-3.0-only
"""Positive oracles and negative contrasts for the plate_free review kind.

The 640x360 rig reproduces the shared fixture of the review lane: a 24 px head
disc of 1804 px, a 12x12 visor at cols 314-325 and rows 174-185, and two 8 px
lens discs at x = 306 and x = 334.  The negative plate is the 110x110 box
(265,125,375,235) that covers the head and stands 49 px proud of the visor box.

Two further negatives probe the contributor index's word: a 100 px card carrying
an allowed id at (100,40)-(110,50) on that rig, and a 4x4 card on the 32x20 crop.
Neither is claimed by the visible-character pass, so neither may be certified as
evaluated character geometry.  ``params`` that describe live or captured material
are refused before the first read.
"""

import json
import unittest

import numpy

from review.plate_free import detector


WIDTH, HEIGHT = 640, 360
BACKGROUND = (12, 14, 18)
HEAD = (90, 96, 110)
VISOR = (30, 180, 200)
EYE_RIGHT = (200, 40, 60)
EYE_LEFT = (60, 200, 80)
HEAD_ID, VISOR_ID, EYE_RIGHT_ID, EYE_LEFT_ID = 1, 2, 3, 4
PLATE_ID = 9
PLATE_BOX = (265, 125, 375, 235)
ALLOWED = [HEAD_ID, VISOR_ID, EYE_RIGHT_ID, EYE_LEFT_ID]
QUESTION = {"id": "plate_free", "allowed_ids": ALLOWED}

SMALL_WIDTH, SMALL_HEIGHT = 32, 20
SMALL_BACKGROUND = (12, 14, 18)
SMALL_CHARACTER = (200, 90, 40)
SMALL_ID = 1
SMALL_BOX = (5, 6, 9, 9)


def rig():
    """Return the shared rig layers as (object id, colour, pixels) in draw order."""
    layers = [(HEAD_ID, HEAD, circle(WIDTH, HEIGHT, 320.0, 180.0, 24.0))]
    layers.append((VISOR_ID, VISOR, {(x, y) for y in range(174, 186) for x in range(314, 326)}))
    layers.append((EYE_RIGHT_ID, EYE_RIGHT, circle(WIDTH, HEIGHT, 306.0, 180.0, 8.0)))
    layers.append((EYE_LEFT_ID, EYE_LEFT, circle(WIDTH, HEIGHT, 334.0, 180.0, 8.0)))
    return layers


def circle(width, height, centre_x, centre_y, radius):
    """Return the pixel centres inside a disc, as the shared rig draws them."""
    return {
        (x, y)
        for y in range(height)
        for x in range(width)
        if (x + 0.5 - centre_x) ** 2 + (y + 0.5 - centre_y) ** 2 <= radius * radius
    }


def composite(layers, width=WIDTH, height=HEIGHT, background=BACKGROUND):
    """Draw layers into a beauty raster, a contributor index and a character pass."""
    beauty = [[background] * width for _ in range(height)]
    index = [[0] * width for _ in range(height)]
    visible = [[0] * width for _ in range(height)]
    for identifier, colour, pixels in layers:
        for x, y in pixels:
            beauty[y][x] = colour
            index[y][x] = identifier
            visible[y][x] = 255
    return beauty, index, visible


def small_scene(box=SMALL_BOX, identifier=SMALL_ID, colour=SMALL_CHARACTER):
    """Return a 32x20 composite with one hard-edged character bar."""
    layers = [(identifier, colour, {(x, y) for y in range(box[1], box[3])
                                  for x in range(box[0], box[2])})]
    return composite(layers, SMALL_WIDTH, SMALL_HEIGHT, SMALL_BACKGROUND)


def copy_plane(plane):
    return [row[:] for row in plane]


class Passes:
    """Two passes of one composite, with the pinned file names when supplied."""

    def __init__(self, visible, index, paths=None, pins=None):
        self.visible = dict(visible)
        self.index = dict(index)
        self.paths = dict(paths or {})
        self.pins = dict(pins or {})
        if self.paths:
            # A resolver exists only when this double is handed file names, as
            # review.inputs.adapter.Facts exposes none at all.
            self.mask_path = self._resolve

    def mask(self, ordinal, role):
        if role == detector.VISIBLE_ROLE:
            return self.visible.get(ordinal)
        if role == detector.INDEX_ROLE:
            return self.index.get(ordinal)
        raise LookupError(role)

    def _resolve(self, ordinal, role):
        return self.paths.get((ordinal, role))


class Unnamed:
    """Facts whose resolver names no file for either role, and carry no pins."""

    pins = {}

    def __init__(self, visible, index):
        self.visible = visible
        self.index = index

    def mask(self, ordinal, role):
        if role == detector.VISIBLE_ROLE:
            return self.visible.get(ordinal)
        return self.index.get(ordinal)

    def mask_path(self, ordinal, role):
        return None


class UntouchableFacts:
    """Facts that fail loudly if the live refusal ever reaches for a pass."""

    def __getattribute__(self, name):
        raise AssertionError(f"plate_free read facts.{name} before refusing the live path")


class Bare:
    """Facts that expose only mask(ordinal, role), without pin metadata."""

    def __init__(self, visible, index):
        self.visible = visible
        self.index = index

    def mask(self, ordinal, role):
        if role == detector.VISIBLE_ROLE:
            return self.visible.get(ordinal)
        return self.index.get(ordinal)


class UntouchableView:
    """A view module that fails loudly if plate_free ever projects a landmark."""

    def __getattr__(self, name):
        raise AssertionError(f"plate_free consulted view.{name}")


class PlateFreeCase(unittest.TestCase):
    def evaluate(self, frames, facts, params=QUESTION):
        return detector.evaluate(frames, facts, None, params)

    def single(self, beauty, index, visible, params=QUESTION, ordinal=1):
        passes = Passes({ordinal: visible}, {ordinal: index})
        return self.evaluate([(ordinal, beauty)], passes, params)

    def value(self, result, metric, frame=None):
        for entry in result["evidence"]:
            if entry["metric"] == metric and (frame is None or entry["frame"] == frame):
                return entry["value"]
        self.fail(f"no {metric} evidence in {result['evidence']}")

    def boxes(self, result, metric):
        return [
            entry["bbox"] for entry in result["evidence"] if entry["metric"] == metric
        ]


class PublishedRigTests(PlateFreeCase):
    @classmethod
    def setUpClass(cls):
        cls.layers = rig()
        cls.beauty, cls.index, cls.visible = composite(cls.layers)

    def clean(self):
        return copy_plane(self.beauty), copy_plane(self.index), copy_plane(self.visible)

    def test_hard_edged_character_passes_with_published_counts(self):
        beauty, index, visible = self.clean()
        result = self.single(beauty, index, visible)
        self.assertEqual(
            set(result),
            {"id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason"},
        )
        self.assertEqual(result["id"], "plate_free")
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(self.value(result, "visible_character_px"), 1804)
        self.assertEqual(self.value(result, "exposed_px"), 1804)
        self.assertEqual(self.value(result, "uncovered_fraction"), 0.0)
        self.assertEqual(self.value(result, "uncovered_px"), 0)
        self.assertEqual(self.value(result, "foreign_px"), 0)
        self.assertEqual(self.value(result, "outside_px"), 0)
        self.assertEqual(self.value(result, "covered_px"), 1804)
        self.assertEqual(
            self.value(result, "covered_px"), self.value(result, "visible_character_px")
        )
        self.assertEqual(self.boxes(result, "visible_character_px"), [[296, 156, 344, 204]])
        for entry in result["evidence"]:
            self.assertEqual(
                set(entry), {"frame", "bbox", "metric", "value", "threshold", "image"}
            )
            self.assertEqual(entry["frame"], 1)
            self.assertEqual(entry["image"], "")
            if entry["metric"] == "uncovered_fraction":
                self.assertEqual(entry["threshold"], 0.0)
            else:
                self.assertEqual(entry["threshold"], 0)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_published_rig_holds_the_shared_fixture_geometry(self):
        counts = {identifier: len(pixels) for identifier, _, pixels in self.layers}
        self.assertEqual(counts[HEAD_ID], 1804)
        self.assertEqual(counts[VISOR_ID], 144)
        self.assertEqual(counts[EYE_RIGHT_ID], 208)
        self.assertEqual(counts[EYE_LEFT_ID], 208)
        union = set()
        for _, _, pixels in self.layers:
            union |= pixels
        self.assertEqual(len(union), 1804)
        self.assertEqual(self.beauty[180][320], VISOR)
        beauty, index, visible = self.clean()
        result = self.single(beauty, index, visible)
        self.assertEqual(self.value(result, "visible_character_px"), len(union))

    def test_colour_matched_plate_inside_unchanged_silhouette_fails(self):
        beauty, index, visible = self.clean()
        plated_beauty = copy_plane(beauty)
        plated_index = copy_plane(index)
        covered = 0
        for y in range(PLATE_BOX[1], PLATE_BOX[3]):
            for x in range(PLATE_BOX[0], PLATE_BOX[2]):
                if index[y][x] != 0:
                    plated_beauty[y][x] = beauty[y][x]
                    plated_index[y][x] = PLATE_ID
                    covered += 1
        self.assertEqual(covered, 1804)
        self.assertEqual(plated_beauty, beauty)
        result = self.single(plated_beauty, plated_index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "foreign_px"), 1804)
        self.assertEqual(self.value(result, "uncovered_px"), 0)
        self.assertEqual(self.value(result, "uncovered_fraction"), 1.0)
        first = self.boxes(result, "first_offending_px")
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0][2] - first[0][0], 1)
        self.assertEqual(first[0][3] - first[0][1], 1)

    def test_foreign_bitmap_plate_with_geometry_only_index_fails(self):
        beauty, index, visible = self.clean()
        plated_beauty = copy_plane(beauty)
        for y in range(PLATE_BOX[1], PLATE_BOX[3]):
            for x in range(PLATE_BOX[0], PLATE_BOX[2]):
                plated_beauty[y][x] = HEAD
        area = (PLATE_BOX[2] - PLATE_BOX[0]) * (PLATE_BOX[3] - PLATE_BOX[1])
        self.assertEqual(area, 12100)
        self.assertLess(area / (WIDTH * HEIGHT), 0.13)
        result = self.single(plated_beauty, index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "exposed_px"), 12100)
        self.assertEqual(self.value(result, "uncovered_px"), 10296)
        self.assertEqual(self.value(result, "foreign_px"), 0)
        self.assertAlmostEqual(self.value(result, "uncovered_fraction"), 0.85091, delta=1e-5)
        self.assertEqual(self.boxes(result, "first_offending_px"), [[265, 125, 266, 126]])
        self.assertEqual(self.boxes(result, "uncovered_px"), [[265, 125, 375, 235]])

    def test_allowed_id_outside_the_character_pass_fails(self):
        beauty, index, visible = self.clean()
        carded_index = copy_plane(index)
        for y in range(40, 50):
            for x in range(100, 110):
                carded_index[y][x] = HEAD_ID
        result = self.single(beauty, carded_index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "visible_character_px"), 1804)
        self.assertEqual(self.value(result, "covered_px"), 1804)
        self.assertEqual(self.value(result, "exposed_px"), 1904)
        self.assertEqual(self.value(result, "outside_px"), 100)
        self.assertEqual(self.value(result, "uncovered_px"), 0)
        self.assertEqual(self.value(result, "foreign_px"), 0)
        self.assertAlmostEqual(self.value(result, "uncovered_fraction"), 100 / 1904, delta=1e-9)
        self.assertEqual(self.boxes(result, "outside_px"), [[100, 40, 110, 50]])
        self.assertEqual(self.boxes(result, "first_offending_px"), [[100, 40, 101, 41]])
        self.assertIn("100 allowed-id outside", result["reason"])

    def test_allowed_id_card_on_the_beauty_also_fails(self):
        beauty, index, visible = self.clean()
        carded_beauty = copy_plane(beauty)
        carded_index = copy_plane(index)
        for y in range(40, 50):
            for x in range(100, 110):
                carded_beauty[y][x] = (255, 0, 255)
                carded_index[y][x] = HEAD_ID
        result = self.single(carded_beauty, carded_index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "outside_px"), 100)
        self.assertEqual(self.value(result, "exposed_px"), 1904)

    def test_one_uncovered_pixel_fails(self):
        beauty, index, visible = self.clean()
        index[180][320] = 0
        result = self.single(beauty, index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "uncovered_px"), 1)
        self.assertEqual(self.value(result, "foreign_px"), 0)
        self.assertAlmostEqual(self.value(result, "uncovered_fraction"), 1 / 1804, delta=1e-9)
        self.assertEqual(self.boxes(result, "first_offending_px"), [[320, 180, 321, 181]])

    def test_background_matched_plate_outside_the_silhouette_fails(self):
        beauty, index, visible = self.clean()
        plated_beauty = copy_plane(beauty)
        plated_index = copy_plane(index)
        for y in range(40, 70):
            for x in range(100, 130):
                plated_beauty[y][x] = BACKGROUND
                plated_index[y][x] = PLATE_ID
        self.assertEqual(plated_beauty, beauty)
        result = self.single(plated_beauty, plated_index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "foreign_px"), 900)
        self.assertEqual(self.value(result, "uncovered_px"), 0)
        self.assertEqual(self.value(result, "exposed_px"), 2704)


class SmallRigTests(PlateFreeCase):
    def clean(self):
        return small_scene()

    def test_view_module_is_never_consulted(self):
        beauty, index, visible = self.clean()
        result = detector.evaluate(
            [(1, beauty)], Passes({1: visible}, {1: index}), UntouchableView(), QUESTION
        )
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["facts_crosscheck"], [])

    def test_crop_local_half_open_boxes(self):
        beauty, index, visible = self.clean()
        index[6][5] = 0
        result = self.single(beauty, index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.boxes(result, "visible_character_px"), [[5, 6, 9, 9]])
        self.assertEqual(self.boxes(result, "exposed_px"), [[5, 6, 9, 9]])
        self.assertEqual(self.boxes(result, "uncovered_px"), [[5, 6, 6, 7]])
        self.assertEqual(self.boxes(result, "uncovered_fraction"), [[5, 6, 6, 7]])
        self.assertEqual(self.boxes(result, "first_offending_px"), [[5, 6, 6, 7]])
        self.assertEqual(self.value(result, "uncovered_fraction"), 1 / 12)

    def test_numpy_uint8_triplets_match_nested_lists(self):
        beauty, index, visible = self.clean()
        index[6][5] = 0
        nested = self.single(beauty, index, visible)
        packed = Passes(
            {1: numpy.array(visible, dtype=numpy.uint8)},
            {1: numpy.array(index, dtype=numpy.uint8)},
        )
        result = self.evaluate([(1, numpy.array(beauty, dtype=numpy.uint8))], packed)
        self.assertEqual(result, nested)

    def test_singleton_channel_pass_is_accepted(self):
        beauty, index, visible = self.clean()
        packed = Passes(
            {1: numpy.array(visible, dtype=numpy.uint8)[:, :, None]},
            {1: numpy.array(index, dtype=numpy.uint8)},
        )
        result = self.evaluate([(1, numpy.array(beauty, dtype=numpy.uint8))], packed)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "visible_character_px"), 12)

    def test_wide_singleton_channel_pass_is_accepted(self):
        beauty, index, visible = self.clean()
        packed = Passes(
            {1: visible},
            {1: numpy.array(index, dtype=numpy.uint16)[:, :, None]},
        )
        result = self.evaluate([(1, numpy.array(beauty, dtype=numpy.uint8))], packed)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "covered_px"), 12)

    def test_background_rgb_and_channel_tolerance_are_honoured(self):
        beauty, index, visible = self.clean()
        for y in range(2, 4):
            for x in range(20, 22):
                beauty[y][x] = (SMALL_BACKGROUND[0] + 2, SMALL_BACKGROUND[1], SMALL_BACKGROUND[2])
        params = dict(QUESTION, background_rgb=SMALL_BACKGROUND)
        strict = self.single(beauty, index, visible, dict(params, channel_tolerance=0))
        self.assertEqual(strict["verdict"], "fail")
        self.assertEqual(self.value(strict, "uncovered_px"), 4)
        lenient = self.single(beauty, index, visible, dict(params, channel_tolerance=2))
        self.assertEqual(lenient["verdict"], "pass")
        self.assertEqual(self.value(lenient, "uncovered_px"), 0)

    def test_ordinals_are_reported_for_every_sampled_frame(self):
        beauty, index, visible = self.clean()
        passes = Passes({n: visible for n in (3, 7, 9)}, {n: index for n in (3, 7, 9)})
        result = self.evaluate([(3, beauty), (7, beauty), (9, beauty)], passes)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(sorted({entry["frame"] for entry in result["evidence"]}), [3, 7, 9])
        self.assertIn("3-9", result["reason"])

    def test_fail_dominates_unknown_and_pass(self):
        beauty, index, visible = self.clean()
        plated = copy_plane(index)
        plated[6][5] = PLATE_ID
        passes = Passes({1: visible, 2: visible}, {2: plated})
        result = self.evaluate([(1, beauty), (2, beauty)], passes)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "foreign_px", frame=2), 1)

    def test_unknown_when_the_contributor_index_is_absent(self):
        beauty, index, visible = self.clean()
        passes = Passes({1: visible}, {})
        result = self.evaluate([(1, beauty)], passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertIn("contributor-index", result["reason"])
        self.assertEqual(self.boxes(result, "inspected_px"), [[0, 0, SMALL_WIDTH, SMALL_HEIGHT]])

    def test_unknown_when_the_character_pass_is_absent(self):
        beauty, index, visible = self.clean()
        result = self.evaluate([(1, beauty)], Passes({}, {1: index}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("visible-character", result["reason"])

    def test_unknown_when_the_subject_is_empty(self):
        beauty, index, _ = self.clean()
        empty = [[0] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        result = self.single(beauty, index, empty)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("empty", result["reason"])

    def test_unknown_when_only_the_beauty_raster_is_supplied(self):
        beauty, _, _ = self.clean()
        result = self.evaluate([(1, beauty)], None)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("mask", result["reason"])

    def test_unknown_when_allowed_ids_is_absent(self):
        beauty, index, visible = self.clean()
        result = self.single(beauty, index, visible, {"id": "plate_free"})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("allowed_ids", result["reason"])
        self.assertEqual(self.boxes(result, "inspected_px"), [[0, 0, SMALL_WIDTH, SMALL_HEIGHT]])

    def test_unknown_when_allowed_ids_is_empty(self):
        beauty, index, visible = self.clean()
        result = self.single(beauty, index, visible, {"id": "plate_free", "allowed_ids": []})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("allowed_ids", result["reason"])

    def test_all_uncovered_index_fails_instead_of_unknown(self):
        beauty, _, visible = self.clean()
        blank = [[0] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        result = self.single(beauty, blank, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "visible_character_px"), 12)
        self.assertEqual(self.value(result, "covered_px"), 0)
        self.assertEqual(self.value(result, "uncovered_px"), 12)
        self.assertEqual(self.value(result, "uncovered_fraction"), 1.0)
        self.assertEqual(self.boxes(result, "first_offending_px"), [[5, 6, 6, 7]])

    def test_matte_claimed_pixel_without_a_contributor_is_uncovered(self):
        beauty, index, visible = self.clean()
        for y in range(6, 8):
            for x in range(5, 7):
                beauty[y][x] = SMALL_BACKGROUND
                index[y][x] = 0
        result = self.single(beauty, index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "uncovered_px"), 4)
        self.assertEqual(self.value(result, "exposed_px"), 12)
        self.assertEqual(self.value(result, "uncovered_fraction"), 1 / 3)
        self.assertEqual(self.boxes(result, "first_offending_px"), [[5, 6, 6, 7]])

    def test_unknown_when_a_pass_misses_the_frame_shape(self):
        beauty, index, visible = self.clean()
        short = [row[:-1] for row in index]
        result = self.single(beauty, short, visible)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("unusable", result["reason"])
        self.assertEqual(self.boxes(result, "inspected_px"), [[0, 0, SMALL_WIDTH, SMALL_HEIGHT]])

    def test_unknown_when_both_roles_share_one_digest(self):
        beauty, index, visible = self.clean()
        passes = Passes(
            {1: visible},
            {1: index},
            paths={
                (1, detector.VISIBLE_ROLE): "visible.png",
                (1, detector.INDEX_ROLE): "index.png",
            },
            pins={"visible.png": "a" * 64, "index.png": "a" * 64},
        )
        result = self.evaluate([(1, beauty)], passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("share one digest", result["reason"])

    def test_unknown_when_one_role_names_no_file(self):
        beauty, index, visible = self.clean()
        passes = Passes(
            {1: visible},
            {1: index},
            paths={(1, detector.VISIBLE_ROLE): "visible.png"},
            pins={"visible.png": "a" * 64},
        )
        result = self.evaluate([(1, beauty)], passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("contributor-index pass names no file", result["reason"])

    def test_unknown_when_no_role_names_a_file(self):
        beauty, index, visible = self.clean()
        result = self.evaluate([(1, beauty)], Unnamed({1: visible}, {1: index}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("names no file", result["reason"])

    def test_unknown_when_both_roles_share_one_pinned_pass(self):
        beauty, index, visible = self.clean()
        passes = Passes(
            {1: visible},
            {1: index},
            paths={(1, detector.VISIBLE_ROLE): "pass.png", (1, detector.INDEX_ROLE): "pass.png"},
            pins={"pass.png": "a" * 64},
        )
        result = self.evaluate([(1, beauty)], passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("one pinned pass", result["reason"])

    def test_unknown_when_a_pass_is_unpinned(self):
        beauty, index, visible = self.clean()
        passes = Passes(
            {1: visible},
            {1: index},
            paths={
                (1, detector.VISIBLE_ROLE): "visible.png",
                (1, detector.INDEX_ROLE): "index.png",
            },
            pins={"visible.png": "a" * 64},
        )
        result = self.evaluate([(1, beauty)], passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("index.png", result["reason"])

    def test_separately_pinned_passes_pass(self):
        beauty, index, visible = self.clean()
        passes = Passes(
            {1: visible},
            {1: index},
            paths={
                (1, detector.VISIBLE_ROLE): "visible.png",
                (1, detector.INDEX_ROLE): "index.png",
            },
            pins={"visible.png": "a" * 64, "index.png": "b" * 64},
        )
        pinned = self.evaluate([(1, beauty)], passes)
        self.assertEqual(pinned["verdict"], "pass")
        bare = self.evaluate([(1, beauty)], Bare({1: visible}, {1: index}))
        self.assertEqual(bare["verdict"], "pass")

    def test_threshold_is_echoed_and_compared_exactly(self):
        beauty, index, visible = self.clean()
        for x, y in ((5, 6), (6, 6), (7, 6)):
            index[y][x] = 0
        equal = self.single(beauty, index, visible, dict(QUESTION, max_uncovered_fraction=0.25))
        self.assertEqual(equal["verdict"], "pass")
        self.assertEqual(self.value(equal, "uncovered_fraction"), 0.25)
        strict = self.single(beauty, index, visible, dict(QUESTION, max_uncovered_fraction=0.2))
        self.assertEqual(strict["verdict"], "fail")
        self.assertEqual(self.value(strict, "uncovered_fraction"), 0.25)
        self.assertIn("0.2", strict["reason"])

    def test_small_allowed_id_card_outside_the_pass_fails(self):
        beauty, index, visible = self.clean()
        carded_index = copy_plane(index)
        for y in range(2, 6):
            for x in range(20, 24):
                carded_index[y][x] = SMALL_ID
        result = self.single(beauty, carded_index, visible)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "visible_character_px"), 12)
        self.assertEqual(self.value(result, "covered_px"), 12)
        self.assertEqual(self.value(result, "outside_px"), 16)
        self.assertEqual(self.value(result, "exposed_px"), 28)
        self.assertEqual(self.value(result, "uncovered_px"), 0)
        self.assertEqual(self.value(result, "uncovered_fraction"), 16 / 28)
        self.assertEqual(self.boxes(result, "outside_px"), [[20, 2, 24, 6]])
        self.assertEqual(self.boxes(result, "first_offending_px"), [[20, 2, 21, 3]])

    def test_question_parameters_are_refused(self):
        beauty, index, visible = self.clean()
        cases = [
            None,
            {},
            {"id": "", "allowed_ids": ALLOWED},
            {"id": 7, "allowed_ids": ALLOWED},
            {"id": "plate_free", "allowed_ids": ALLOWED, "max_uncovered_fraction": -0.1},
            {"id": "plate_free", "allowed_ids": ALLOWED, "max_uncovered_fraction": 1.5},
            {"id": "plate_free", "allowed_ids": ALLOWED, "max_uncovered_fraction": "0"},
            {"id": "plate_free", "allowed_ids": ALLOWED, "channel_tolerance": 256},
            {"id": "plate_free", "allowed_ids": ALLOWED, "channel_tolerance": -1},
            {"id": "plate_free", "allowed_ids": ALLOWED, "background_id": -1},
            {"id": "plate_free", "allowed_ids": [0]},
            {"id": "plate_free", "allowed_ids": ["1"]},
            {"id": "plate_free", "allowed_ids": ALLOWED, "background_rgb": (1, 2)},
        ]
        for params in cases:
            with self.subTest(params=params):
                with self.assertRaises(ValueError):
                    self.single(beauty, index, visible, params)

    def test_frame_pairs_are_refused(self):
        beauty, index, visible = self.clean()
        passes = Passes({1: visible}, {1: index})
        cases = [
            [],
            [(0, beauty)],
            [(2, beauty), (1, beauty)],
            [(1,)],
            [(1, [[0, 0, 0]])],
            [(1, None)],
        ]
        for frames in cases:
            with self.subTest(frames=frames):
                with self.assertRaises(ValueError):
                    self.evaluate(frames, passes)


class RefusedPathTests(PlateFreeCase):
    """The live path is refused before the first frame or pass is read."""

    def clean(self):
        return small_scene()

    def test_live_origin_and_capture_documents_are_refused(self):
        cases = [
            dict(QUESTION, origin="live"),
            dict(QUESTION, origin=None),
            dict(QUESTION, origin="capture"),
            dict(QUESTION, capture="/dev/video0", live=True),
            dict(QUESTION, media="take.mp4", capsule="fc-1"),
        ]
        for params in cases:
            with self.subTest(params=params):
                with self.assertRaises(detector.Refused) as raised:
                    detector.evaluate([], UntouchableFacts(), None, params)
                self.assertEqual(str(raised.exception), detector.LIVE_PARKED)
                self.assertEqual(detector.LIVE_PARKED, "LIVE_EXECUTION_PARKED")

    def test_every_live_key_is_refused(self):
        for name in ("media", "capture", "device", "live", "url", "stream", "session", "capsule"):
            with self.subTest(key=name):
                with self.assertRaises(detector.Refused) as raised:
                    detector.evaluate([], UntouchableFacts(), None, dict(QUESTION, **{name: 1}))
                self.assertEqual(str(raised.exception), "LIVE_EXECUTION_PARKED")

    def test_refusal_precedes_frame_validation(self):
        beauty, index, visible = self.clean()
        with self.assertRaises(detector.Refused):
            detector.evaluate(
                [(0, beauty)], UntouchableFacts(), None, dict(QUESTION, origin="live")
            )
        with self.assertRaises(detector.Refused):
            detector.evaluate([(1, beauty)], UntouchableFacts(), None, dict(QUESTION, url="rtsp://x"))

    def test_refusal_is_wireable_as_a_distinct_error(self):
        self.assertTrue(issubclass(detector.Refused, RuntimeError))
        with self.assertRaises(RuntimeError):
            detector.evaluate([], UntouchableFacts(), None, dict(QUESTION, origin="live"))

    def test_fixture_origin_is_accepted(self):
        beauty, index, visible = self.clean()
        for params in (dict(QUESTION, origin="fixture"), QUESTION):
            with self.subTest(params=params):
                result = self.single(beauty, index, visible, params)
                self.assertEqual(result["verdict"], "pass")
                self.assertEqual(self.value(result, "covered_px"), 12)


if __name__ == "__main__":
    unittest.main()
