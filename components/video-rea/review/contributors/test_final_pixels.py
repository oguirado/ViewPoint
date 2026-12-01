# SPDX-License-Identifier: AGPL-3.0-only
"""Positive oracles and negative contrasts for final-composite pixel ownership.

The 640x360 rig is the shared fixture of the review lane: a 24 px head disc of
1804 px, a 12x12 visor at cols 314-325 and rows 174-185, and two 8 px lens discs
at x = 306 and x = 334.  The interior patch (310,170,330,190) is 400 px that lie
inside the head disc, so a colour-matched foreign card there leaves the beauty
raster and the visible-character pass untouched and is only visible in the
contributor pass.  The card at (100,40,110,50) is 100 px outside the silhouette.
"""

import hashlib
import json
import struct
import unittest

import numpy

from review.contributors import plate_free as detector
from review.media import validate


WIDTH, HEIGHT = 640, 360
BACKGROUND = (12, 14, 18)
HEAD = (90, 96, 110)
VISOR = (30, 180, 200)
EYE_RIGHT = (200, 40, 60)
EYE_LEFT = (60, 200, 80)
HEAD_ID, VISOR_ID, EYE_RIGHT_ID, EYE_LEFT_ID = 1, 2, 3, 4
PLATE_ID = 9
ALLOWED = [HEAD_ID, VISOR_ID, EYE_RIGHT_ID, EYE_LEFT_ID]
QUESTION = {"id": "plate_free", "allowed_ids": ALLOWED}
PATCH_BOX = (310, 170, 330, 190)
CARD_BOX = (100, 40, 110, 50)
#: The six keys `rea.review.result.v0` gives `$defs.evidence`, read off the schema.
CONTRACT_EVIDENCE_KEYS = {"frame", "bbox", "metric", "value", "threshold", "image"}

SMALL_WIDTH, SMALL_HEIGHT = 32, 20
SMALL_BACKGROUND = (12, 14, 18)
SMALL_CHARACTER = (200, 90, 40)
SMALL_ID = 1
SMALL_BOX = (5, 6, 9, 9)
SMALL_CARD_BOX = (14, 10, 18, 14)
SMALL_QUESTION = {"id": "plate_free", "allowed_ids": [SMALL_ID, 2]}
PLAIN_QUESTION = {"id": "plate_free", "allowed_ids": [SMALL_ID]}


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
    """Draw layers into a beauty raster, a contributor index and a coverage pass."""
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


def box_pixels(box):
    return [(x, y) for y in range(box[1], box[3]) for x in range(box[0], box[2])]


def bindings(ordinal, width, height, roles=None, overrides=None):
    """Return the pass bindings of one final frame, with per-role overrides."""
    roles = tuple(roles or (detector.BEAUTY_ROLE, detector.VISIBLE_ROLE, detector.INDEX_ROLE))
    overrides = dict(overrides or {})
    records = {}
    for role in roles:
        record = {
            "frame": ordinal, "stage": "final", "raster": (width, height),
            "composite": f"owned-composite-{ordinal}", "source": f"fixture:{ordinal}:{role}",
            "export": "cryptomatte" if role == detector.WEIGHTS_ROLE else role,
        }
        record.update(overrides.get(role, {}))
        records[(ordinal, role)] = record
    return records


def beauty_digest(beauty):
    """Return the documented digest of an RGB raster: row-major channel bytes."""
    payload = bytearray()
    for row in beauty:
        for pixel in row:
            payload += bytes(pixel)
    return hashlib.sha256(bytes(payload)).hexdigest()


def mask_digest(mask):
    """Return the documented digest of a single-channel pass."""
    if isinstance(mask, numpy.ndarray):
        mask = mask.reshape(mask.shape[:2]).tolist()
    flat = [value for row in mask for value in row]
    if max(flat) <= 255:
        payload = bytes(flat)
    else:
        payload = b"".join(struct.pack("<Q", value) for value in flat)
    return hashlib.sha256(payload).hexdigest()


def weight_digest(weights):
    """Return the documented digest of a Cryptomatte weights pass."""
    payload = bytearray()
    for identifier in sorted(weights):
        payload += struct.pack("<Q", identifier)
        for row in weights[identifier]:
            for weight in row:
                payload += struct.pack("<d", weight)
    return hashlib.sha256(bytes(payload)).hexdigest()


def questions(ordinal=1, identifier="plate_free"):
    """Return the one-question `rea.review.questions.v0` document of the rig."""
    return {
        "schema": "rea.review.questions.v0",
        "questions": [
            {
                "id": identifier,
                "kind": "plate_free",
                "shots": ["S01"],
                "frames": [ordinal, ordinal],
                "subject": "hero",
                "params": {},
            }
        ],
    }


def document(result, ordinal=1):
    """Wrap one result in the `rea.review.result.v0` document the contract reads."""
    return {
        "schema": "rea.review.result.v0",
        "level": "quick",
        "verdict": validate.aggregate([result["verdict"]]),
        "inputs": {
            "media_sha256": "0" * 64,
            "facts_sha256": None,
            "questions_sha256": "1" * 64,
            "frames": [ordinal, ordinal, 1],
        },
        "tools": [{"name": "video-rea", "version": "0.0.0", "commit": "2" * 40}],
        "results": [result],
    }


class Passes:
    """Three passes of one final frame, with deliberate gaps and overrides."""

    def __init__(self, visible, index=None, weights=None, bound=None):
        self.visible = dict(visible)
        self.index = dict(index or {})
        self.weight_rows = dict(weights or {})
        self.bindings = {key: dict(record) for key, record in (bound or {}).items()}
        for (ordinal, role), record in self.bindings.items():
            if "sha256" in record:
                continue
            if role in (detector.VISIBLE_ROLE, detector.INDEX_ROLE):
                plane = self.mask(ordinal, role)
                record["sha256"] = mask_digest(plane) if plane is not None else "0" * 64
            elif role == detector.WEIGHTS_ROLE:
                weights = self.weight_rows.get(ordinal)
                record["sha256"] = weight_digest(weights) if weights else "0" * 64

    def pin_beauty(self, frames):
        for ordinal, beauty in frames:
            record = self.bindings.get((ordinal, detector.BEAUTY_ROLE))
            if record is not None and "sha256" not in record:
                record["sha256"] = beauty_digest(beauty)

    def mask(self, ordinal, role):
        if role == detector.VISIBLE_ROLE:
            return self.visible.get(ordinal)
        if role == detector.INDEX_ROLE:
            return self.index.get(ordinal) if self.index else None
        raise LookupError(role)

    def weights(self, ordinal):
        if not self.weight_rows:
            raise LookupError(detector.WEIGHTS_ROLE)
        return self.weight_rows.get(ordinal)

    def binding(self, ordinal, role):
        return self.bindings.get((ordinal, role))


class Bare:
    """Facts that expose only mask(ordinal, role), so no pass is bound."""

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
        raise AssertionError(f"final-composite ownership consulted view.{name}")


class Unreadable:
    """Frames that fail loudly if the unit reads them before refusing the seat."""

    def __iter__(self):
        raise AssertionError("frames were read before the live refusal")

    def __len__(self):
        raise AssertionError("frames were read before the live refusal")


class ContributorCase(unittest.TestCase):
    def evaluate(self, frames, facts, params=QUESTION):
        if isinstance(facts, Passes):
            facts.pin_beauty(frames)
        return detector.evaluate(frames, facts, None, params)

    def single(self, beauty, facts, params=QUESTION, ordinal=1):
        return self.evaluate([(ordinal, beauty)], facts, params)

    def entry(self, result, metric, frame=None):
        for item in result["evidence"]:
            if item["metric"] == metric and (frame is None or item["frame"] == frame):
                return item
        self.fail(f"no {metric} evidence in {result['evidence']}")

    def value(self, result, metric, frame=None):
        return self.entry(result, metric, frame)["value"]

    def boxes(self, result, metric):
        return [item["bbox"] for item in result["evidence"] if item["metric"] == metric]


class PublishedRigTests(ContributorCase):
    @classmethod
    def setUpClass(cls):
        cls.layers = rig()
        cls.beauty, cls.index, cls.visible = composite(cls.layers)

    def clean(self):
        return copy_plane(self.beauty), copy_plane(self.index), copy_plane(self.visible)

    def test_geometry_only_composite_passes_with_published_counts(self):
        beauty, index, visible = self.clean()
        result = self.single(beauty, Passes({1: visible}, {1: index},
                                            bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(tuple(result), detector.RESULT_KEYS)
        self.assertEqual(result["id"], "plate_free")
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(result["facts_crosscheck"], [])
        self.assertEqual(self.value(result, "final_composite_visible_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_attributed_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 0)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)
        self.assertEqual(self.value(result, "final_composite_outside_px"), 0)
        self.assertEqual(self.value(result, "final_composite_uncovered_fraction"), 0.0)
        self.assertEqual(self.boxes(result, "final_composite_visible_px"), [[296, 156, 344, 204]])
        self.assertEqual(self.value(result, "final_composite_denominator_px"), 1804)
        self.assertEqual(self.boxes(result, "final_composite_denominator_px"),
                         [[296, 156, 344, 204]])
        for item in result["evidence"]:
            self.assertEqual(set(item), CONTRACT_EVIDENCE_KEYS)
            self.assertEqual(item["frame"], 1)
            self.assertEqual(item["image"], "")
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
        self.assertEqual(len(box_pixels(PATCH_BOX)), 400)
        self.assertTrue(union.issuperset(box_pixels(PATCH_BOX)))
        self.assertFalse(union.intersection(box_pixels(CARD_BOX)))

    def test_colour_matched_foreign_card_inside_unchanged_silhouette_fails(self):
        beauty, index, visible = self.clean()
        plated_beauty = copy_plane(beauty)
        plated_index = copy_plane(index)
        for x, y in box_pixels(PATCH_BOX):
            plated_index[y][x] = PLATE_ID
        self.assertEqual(plated_beauty, beauty)
        clean = self.single(beauty, Passes({1: visible}, {1: index},
                                           bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(clean["verdict"], "pass")
        result = self.single(plated_beauty, Passes({1: visible}, {1: plated_index},
                                                   bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["confidence"], 1.0)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 400)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 0)
        self.assertEqual(self.value(result, "final_composite_outside_px"), 0)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1804)
        self.assertAlmostEqual(
            self.value(result, "final_composite_foreign_fraction"), 400 / 1804, places=6
        )
        self.assertEqual(self.boxes(result, "final_composite_foreign_px"),
                         [[310, 170, 330, 190]])
        first = self.entry(result, "final_composite_first_offending_px")
        self.assertEqual(first["bbox"], [310, 170, 311, 171])
        self.assertEqual(first["value"], 1)
        self.assertEqual(self.value(result, "final_composite_denominator_px"), 1804)
        self.assertIn("400", result["reason"])
        self.assertIn("1804", result["reason"])
        self.assertIn("(310, 170)", result["reason"])

    def test_allowed_character_id_outside_witnessed_coverage_fails(self):
        beauty, index, visible = self.clean()
        indexed = copy_plane(index)
        for x, y in box_pixels(CARD_BOX):
            indexed[y][x] = HEAD_ID
        self.assertEqual(self.clean()[0], beauty)
        result = self.single(beauty, Passes({1: visible}, {1: indexed},
                                            bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_outside_px"), 100)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 0)
        self.assertEqual(self.value(result, "final_composite_visible_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1904)
        self.assertEqual(self.boxes(result, "final_composite_outside_px"),
                         [[100, 40, 110, 50]])
        self.assertEqual(self.entry(result, "final_composite_first_offending_px")["bbox"],
                         [100, 40, 101, 41])
        self.assertIn("outside witnessed coverage", result["reason"])

    def test_foreign_id_outside_the_silhouette_fails(self):
        beauty, index, visible = self.clean()
        spilled = copy_plane(index)
        for x, y in box_pixels(CARD_BOX):
            spilled[y][x] = PLATE_ID
        result = self.single(beauty, Passes({1: visible}, {1: spilled},
                                            bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 100)
        self.assertEqual(self.value(result, "final_composite_outside_px"), 0)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1904)
        self.assertEqual(self.boxes(result, "final_composite_foreign_px"),
                         [[100, 40, 110, 50]])

    def test_one_uncovered_pixel_fails(self):
        beauty, index, visible = self.clean()
        holed = copy_plane(index)
        holed[180][320] = 0
        result = self.single(beauty, Passes({1: visible}, {1: holed},
                                            bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 1)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1804)
        self.assertAlmostEqual(
            self.value(result, "final_composite_uncovered_fraction"), 1 / 1804, places=7
        )
        self.assertEqual(self.boxes(result, "final_composite_uncovered_px"),
                         [[320, 180, 321, 181]])
        self.assertEqual(self.value(result, "final_composite_denominator_px"), 1804)

    def test_fully_uncovered_subject_fails(self):
        beauty, index, visible = self.clean()
        blank = [[0] * WIDTH for _ in range(HEIGHT)]
        result = self.single(beauty, Passes({1: visible}, {1: blank},
                                            bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_visible_px"), 1804)
        self.assertEqual(self.value(result, "final_composite_uncovered_fraction"), 1.0)
        self.assertEqual(self.boxes(result, "final_composite_visible_px"),
                         [[296, 156, 344, 204]])

    def test_declared_digests_certify_the_bound_passes(self):
        beauty, index, visible = self.clean()
        digests = {
            detector.BEAUTY_ROLE: beauty_digest(beauty),
            detector.VISIBLE_ROLE: mask_digest(visible),
            detector.INDEX_ROLE: mask_digest(index),
        }
        bound = bindings(1, WIDTH, HEIGHT,
                         overrides={role: {"sha256": digest} for role, digest in digests.items()})
        result = self.single(beauty, Passes({1: visible}, {1: index}, bound=bound))
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 1804)

    def test_replaced_beauty_raster_breaks_its_declared_digest(self):
        beauty, index, visible = self.clean()
        replaced = copy_plane(beauty)
        replaced[0][0] = (13, 14, 18)
        bound = bindings(1, WIDTH, HEIGHT,
                         overrides={detector.BEAUTY_ROLE: {"sha256": beauty_digest(beauty)}})
        independently_pinned = self.single(
            replaced, Passes({1: visible}, {1: index}, bound=bindings(1, WIDTH, HEIGHT)),
        )
        self.assertEqual(independently_pinned["verdict"], "pass")
        result = self.single(replaced, Passes({1: visible}, {1: index}, bound=bound))
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual(result["confidence"], 0.0)
        self.assertIn("digest", result["reason"])

    def test_stale_contributor_pass_breaks_its_declared_digest(self):
        beauty, index, visible = self.clean()
        stale = copy_plane(index)
        stale[5][5] = HEAD_ID
        bound = bindings(1, WIDTH, HEIGHT,
                         overrides={detector.INDEX_ROLE: {"sha256": mask_digest(index)}})
        independently_pinned = self.single(
            beauty, Passes({1: visible}, {1: stale}, bound=bindings(1, WIDTH, HEIGHT)),
        )
        self.assertEqual(independently_pinned["verdict"], "fail")
        result = self.single(beauty, Passes({1: visible}, {1: stale}, bound=bound))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("digest", result["reason"])

    def test_unknown_when_the_beauty_digest_is_not_a_sha256(self):
        beauty, index, visible = self.clean()
        bound = bindings(1, WIDTH, HEIGHT,
                         overrides={detector.BEAUTY_ROLE: {"sha256": "not-a-digest"}})
        result = self.single(beauty, Passes({1: visible}, {1: index}, bound=bound))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("sha256", result["reason"])

    def test_record_is_the_document_the_accepted_contract_reads(self):
        beauty, index, visible = self.clean()
        passing = self.single(beauty, Passes({1: visible}, {1: index},
                                             bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(validate.check_result(document(passing), questions()),
                         {"verdict": "pass", "results": {"plate_free": "pass"}})
        plated = copy_plane(index)
        for x, y in box_pixels(PATCH_BOX):
            plated[y][x] = PLATE_ID
        failing = self.single(beauty, Passes({1: visible}, {1: plated},
                                             bound=bindings(1, WIDTH, HEIGHT)))
        self.assertEqual(failing["verdict"], "fail")
        self.assertEqual(validate.check_result(document(failing), questions()),
                         {"verdict": "fail", "results": {"plate_free": "fail"}})


class BindingTests(ContributorCase):
    def setUp(self):
        self.beauty, self.index, self.visible = small_scene()

    def run_with(self, bound, params=PLAIN_QUESTION, visible=None, index=None,
                 weights=None):
        passes = Passes({1: self.visible if visible is None else visible},
                        {1: self.index if index is None else index},
                        weights=weights, bound=bound)
        return self.single(self.beauty, passes, params)

    def test_small_rig_passes(self):
        result = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT))
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_visible_px"), 12)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 12)

    def test_unknown_when_a_pass_names_another_frame(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         overrides={detector.VISIBLE_ROLE: {"frame": 2}})
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("aliased", result["reason"])
        self.assertIn("frame 2", result["reason"])

    def test_unknown_when_a_pass_was_rendered_before_the_composite(self):
        for stage in ("pre-composite", "geometry", "beauty", ""):
            with self.subTest(stage=stage):
                bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                                 overrides={detector.INDEX_ROLE: {"stage": stage}})
                result = self.run_with(bound)
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("stage", result["reason"])

    def test_unknown_when_a_pass_names_another_raster(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         overrides={detector.BEAUTY_ROLE: {"raster": (SMALL_WIDTH, 19)}})
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("share no raster", result["reason"])

    def test_unknown_when_the_beauty_is_not_bound(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         roles=(detector.VISIBLE_ROLE, detector.INDEX_ROLE))
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("beauty pass is not bound", result["reason"])

    def test_unknown_when_the_contributor_pass_is_not_bound(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         roles=(detector.BEAUTY_ROLE, detector.VISIBLE_ROLE))
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no contributor pass", result["reason"])

    def test_unknown_when_the_contributor_pass_is_absent(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT)
        passes = Passes({1: self.visible}, {}, bound=bound)
        result = self.single(self.beauty, passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("contributor-index pass is absent", result["reason"])

    def test_unknown_when_the_coverage_pass_is_absent(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT)
        passes = Passes({}, {1: self.index}, bound=bound)
        result = self.single(self.beauty, passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("visible-character pass is absent", result["reason"])

    def test_unknown_when_facts_expose_no_binding(self):
        result = self.single(self.beauty, Bare({1: self.visible}, {1: self.index}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("no binding(ordinal, role)", result["reason"])

    def test_unknown_when_a_binding_omits_a_field(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT)
        del bound[(1, detector.INDEX_ROLE)]["raster"]
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("omits raster", result["reason"])

    def test_unknown_when_a_binding_frame_is_not_an_ordinal(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         overrides={detector.VISIBLE_ROLE: {"frame": "1"}})
        result = self.run_with(bound)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("integer ordinal", result["reason"])

    def test_unknown_when_both_contributor_forms_are_bound(self):
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         roles=(detector.BEAUTY_ROLE, detector.VISIBLE_ROLE,
                                detector.INDEX_ROLE, detector.WEIGHTS_ROLE))
        result = self.run_with(bound, weights={1: {SMALL_ID: [[1.0] * SMALL_WIDTH
                                                             for _ in range(SMALL_HEIGHT)]}})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("ambiguous", result["reason"])

    def test_unknown_when_the_subject_is_empty(self):
        blank_index = [[0] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        blank_visible = [[0] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        result = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                               visible=blank_visible, index=blank_index)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("empty", result["reason"])

    def test_unknown_when_allowed_ids_is_absent(self):
        result = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                               params={"id": "plate_free"})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("allowed_ids", result["reason"])

    def test_unknown_when_allowed_ids_is_empty(self):
        result = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                               params={"id": "plate_free", "allowed_ids": []})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("allowed_ids", result["reason"])

    def test_ordinals_are_reported_for_every_sampled_frame(self):
        bound = {}
        for ordinal in (3, 7):
            bound.update(bindings(ordinal, SMALL_WIDTH, SMALL_HEIGHT))
        passes = Passes({3: self.visible, 7: self.visible},
                        {3: self.index, 7: self.index}, bound=bound)
        result = self.evaluate([(3, self.beauty), (7, self.beauty)], passes)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual({item["frame"] for item in result["evidence"]}, {3, 7})
        self.assertIn("frames 3-7 (2)", result["reason"])

    def test_fail_dominates_unknown_and_pass(self):
        beauty, index, visible = small_scene()
        fail_index = copy_plane(index)
        fail_index[6][5] = PLATE_ID
        bound = {}
        for ordinal in (1, 2, 3):
            bound.update(bindings(ordinal, SMALL_WIDTH, SMALL_HEIGHT))
        passes = Passes({1: visible, 2: visible, 3: visible},
                        {1: index, 3: fail_index}, bound=bound)
        result = self.evaluate([(1, beauty), (2, beauty), (3, beauty)], passes)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_foreign_px", frame=3), 1)
        self.assertIn("frame 3", result["reason"])

    def test_crop_local_half_open_boxes(self):
        index = copy_plane(self.index)
        index[6][5] = 0
        result = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT), index=index)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.boxes(result, "final_composite_visible_px"), [[5, 6, 9, 9]])
        self.assertEqual(self.boxes(result, "final_composite_uncovered_px"), [[5, 6, 6, 7]])
        self.assertEqual(self.value(result, "final_composite_denominator_px"), 12)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 1)
        self.assertEqual(self.entry(result, "final_composite_inspected_px")["value"],
                         SMALL_WIDTH * SMALL_HEIGHT)

    def test_thresholds_are_echoed_and_compared_exactly(self):
        index = copy_plane(self.index)
        index[6][5] = 0
        allowed = self.run_with(
            bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
            params=dict(PLAIN_QUESTION, max_uncovered_fraction=0.084),
            index=index,
        )
        self.assertEqual(allowed["verdict"], "pass")
        self.assertAlmostEqual(self.value(allowed, "final_composite_uncovered_fraction"),
                               1 / 12, places=7)
        self.assertEqual(self.entry(allowed, "final_composite_uncovered_fraction")["threshold"],
                         0.084)
        strict = self.run_with(
            bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
            params=dict(PLAIN_QUESTION, max_uncovered_fraction=0.083),
            index=index,
        )
        self.assertEqual(strict["verdict"], "fail")
        self.assertIn("0.08300", strict["reason"])

    def test_coverage_min_and_background_id_are_honoured(self):
        covered = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                                params=dict(PLAIN_QUESTION, coverage_min=11))
        self.assertEqual(covered["verdict"], "pass")
        self.assertEqual(self.value(covered, "final_composite_visible_px"), 12)
        quiet = [[5] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        blank = [[0] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]
        filtered = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                                 params=dict(PLAIN_QUESTION, coverage_min=11),
                                 visible=quiet, index=blank)
        self.assertEqual(filtered["verdict"], "unknown")
        self.assertIn("empty", filtered["reason"])
        shifted = [[SMALL_ID if value else 7 for value in row] for row in self.index]
        background = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT),
                                   params=dict(PLAIN_QUESTION, background_id=7), index=shifted)
        self.assertEqual(background["verdict"], "pass")

    def test_numpy_uint8_triplets_match_nested_lists(self):
        packed_visible = numpy.array(self.visible, dtype=numpy.uint8)
        packed_index = numpy.array(self.index, dtype=numpy.uint8)
        plain = self.run_with(bindings(1, SMALL_WIDTH, SMALL_HEIGHT))
        packed = self.single(
            numpy.array(self.beauty, dtype=numpy.uint8),
            Passes({1: packed_visible}, {1: packed_index},
                   bound=bindings(1, SMALL_WIDTH, SMALL_HEIGHT)),
        )
        self.assertEqual(json.dumps(packed), json.dumps(plain))

    def test_singleton_channel_pass_is_accepted(self):
        packed_visible = numpy.array(self.visible, dtype=numpy.uint8).reshape(
            SMALL_HEIGHT, SMALL_WIDTH, 1)
        result = self.single(
            self.beauty,
            Passes({1: packed_visible}, {1: self.index},
                   bound=bindings(1, SMALL_WIDTH, SMALL_HEIGHT)),
        )
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_visible_px"), 12)

    def test_view_module_is_never_consulted(self):
        passes = Passes({1: self.visible}, {1: self.index},
                        bound=bindings(1, SMALL_WIDTH, SMALL_HEIGHT))
        passes.pin_beauty([(1, self.beauty)])
        result = detector.evaluate([(1, self.beauty)], passes, UntouchableView(), PLAIN_QUESTION)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["facts_crosscheck"], [])


class WeightTests(ContributorCase):
    def setUp(self):
        self.beauty, self.index, self.visible = small_scene()
        self.bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                              roles=(detector.BEAUTY_ROLE, detector.VISIBLE_ROLE,
                                     detector.WEIGHTS_ROLE))

    def plane(self, value):
        return [[value] * SMALL_WIDTH for _ in range(SMALL_HEIGHT)]

    def scatter(self, value):
        """Return a weights plane that claims only the hard-edged character bar."""
        plane = self.plane(0.0)
        for x, y in box_pixels(SMALL_BOX):
            plane[y][x] = value
        return plane

    def outside(self, value):
        """Return a weights plane that claims only a box outside the character bar."""
        plane = self.plane(0.0)
        for x, y in box_pixels(SMALL_CARD_BOX):
            plane[y][x] = value
        return plane

    def weights(self, mapping):
        return {1: mapping}

    def run_with(self, mapping, params=SMALL_QUESTION, bound=None):
        passes = Passes({1: self.visible}, weights=self.weights(mapping),
                        bound=self.bound if bound is None else bound)
        return self.single(self.beauty, passes, params)

    def test_cryptomatte_weights_attribute_multi_id_pixels(self):
        result = self.run_with({SMALL_ID: self.scatter(0.5), 2: self.scatter(0.5)})
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_visible_px"), 12)
        self.assertEqual(self.value(result, "final_composite_attributed_px"), 12)

    def test_cryptomatte_foreign_contributor_fails(self):
        result = self.run_with({SMALL_ID: self.scatter(0.5), PLATE_ID: self.scatter(0.5)})
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 12)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 12)
        self.assertEqual(self.boxes(result, "final_composite_foreign_px"), [[5, 6, 9, 9]])

    def test_cryptomatte_allowed_weight_outside_witnessed_coverage_fails(self):
        result = self.run_with({SMALL_ID: self.scatter(1.0), 2: self.outside(1.0)})
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_outside_px"), 16)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 0)
        self.assertEqual(self.value(result, "final_composite_visible_px"), 12)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 28)
        self.assertEqual(self.boxes(result, "final_composite_outside_px"),
                         [[14, 10, 18, 14]])
        self.assertEqual(self.entry(result, "final_composite_first_offending_px")["bbox"],
                         [14, 10, 15, 11])

    def test_cryptomatte_foreign_weight_outside_the_silhouette_fails(self):
        result = self.run_with({SMALL_ID: self.scatter(1.0), PLATE_ID: self.outside(1.0)})
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 16)
        self.assertEqual(self.value(result, "final_composite_outside_px"), 0)
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 0)
        self.assertEqual(self.value(result, "final_composite_visible_px"), 12)
        self.assertEqual(self.value(result, "final_composite_exposed_px"), 28)
        self.assertEqual(self.boxes(result, "final_composite_foreign_px"),
                         [[14, 10, 18, 14]])
        self.assertEqual(self.entry(result, "final_composite_first_offending_px")["bbox"],
                         [14, 10, 15, 11])

    def test_cryptomatte_residual_coverage_is_uncovered(self):
        result = self.run_with({SMALL_ID: self.scatter(0.75)})
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 12)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)

    def test_background_weight_is_not_a_contributor_claim(self):
        result = self.run_with({0: self.plane(0.9), SMALL_ID: self.scatter(1.0)})
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_outside_px"), 0)
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 0)

    def test_unknown_when_weights_are_not_normalised(self):
        result = self.run_with({SMALL_ID: self.plane(0.7), 2: self.plane(0.7)})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("normalised", result["reason"])

    def test_unknown_when_a_weight_lies_outside_the_unit_interval(self):
        result = self.run_with({SMALL_ID: self.plane(1.5)})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("unusable", result["reason"])

    def test_unknown_when_the_weights_pass_is_absent(self):
        passes = Passes({1: self.visible}, bound=self.bound)
        result = self.single(self.beauty, passes)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("contributor-weights pass is absent", result["reason"])

    def test_weights_digest_binds_the_pass(self):
        mapping = {SMALL_ID: self.scatter(0.5), 2: self.scatter(0.5)}
        payload = weight_digest(mapping)
        bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         roles=(detector.BEAUTY_ROLE, detector.VISIBLE_ROLE,
                                detector.WEIGHTS_ROLE),
                         overrides={detector.WEIGHTS_ROLE: {"sha256": payload}})
        verified = self.run_with(mapping, bound=bound)
        self.assertEqual(verified["verdict"], "pass")
        stale = bindings(1, SMALL_WIDTH, SMALL_HEIGHT,
                         roles=(detector.BEAUTY_ROLE, detector.VISIBLE_ROLE,
                                detector.WEIGHTS_ROLE),
                         overrides={detector.WEIGHTS_ROLE: {"sha256": "0" * 64}})
        refused = self.run_with(mapping, bound=stale)
        self.assertEqual(refused["verdict"], "unknown")
        self.assertIn("digest", refused["reason"])


class ParameterTests(ContributorCase):
    def setUp(self):
        self.beauty, self.index, self.visible = small_scene()
        self.bound = bindings(1, SMALL_WIDTH, SMALL_HEIGHT)

    def test_question_parameters_are_refused(self):
        passes = Passes({1: self.visible}, {1: self.index}, bound=self.bound)
        cases = [
            None,
            {},
            {"id": "", "allowed_ids": [SMALL_ID]},
            {"id": 7, "allowed_ids": [SMALL_ID]},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "max_uncovered_fraction": -0.1},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "max_uncovered_fraction": 1.5},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "max_uncovered_fraction": "0"},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "max_foreign_fraction": 2},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "max_outside_fraction": True},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "coverage_min": 0},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "coverage_min": "1"},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "background_id": -1},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "weight_tolerance": 1.5},
            {"id": "plate_free", "allowed_ids": [SMALL_ID], "weight_tolerance": -0.1},
            {"id": "plate_free", "allowed_ids": [0]},
            {"id": "plate_free", "allowed_ids": ["1"]},
            {"id": "plate_free", "allowed_ids": 7},
        ]
        for params in cases:
            with self.subTest(params=params):
                with self.assertRaises(ValueError):
                    detector.evaluate([(1, self.beauty)], passes, None, params)

    def test_frame_pairs_are_refused(self):
        passes = Passes({1: self.visible}, {1: self.index}, bound=self.bound)
        cases = [
            [],
            None,
            5,
            [(0, self.beauty)],
            [(1, self.beauty), (1, self.beauty)],
            [(2, self.beauty), (1, self.beauty)],
            [(1,)],
            [(1, [[0, 0, 0]])],
            [(1, None)],
        ]
        for frames in cases:
            with self.subTest(frames=frames):
                with self.assertRaises(ValueError):
                    detector.evaluate(frames, passes, None, QUESTION)

    def test_malformed_passes_are_reported_as_unknown(self):
        short = [[0] * (SMALL_WIDTH - 1) for _ in range(SMALL_HEIGHT)]
        result = self.single(self.beauty,
                             Passes({1: self.visible}, {1: short}, bound=self.bound),
                             PLAIN_QUESTION)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("unusable", result["reason"])


class LiveRefusalTests(ContributorCase):
    def test_live_origin_is_refused_before_any_read(self):
        for origin in ("live", "capture", "delivery", None):
            with self.subTest(origin=origin):
                with self.assertRaises(detector.Refused) as raised:
                    detector.evaluate(
                        Unreadable(),
                        UntouchableView(),
                        None,
                        {"id": "plate_free", "allowed_ids": ALLOWED, "origin": origin},
                    )
                self.assertEqual(str(raised.exception), "LIVE_EXECUTION_PARKED")

    def test_capture_named_material_is_refused(self):
        passes = Passes({}, {})
        for name in ("media", "capture", "device", "live", "url", "stream", "session", "capsule"):
            with self.subTest(name=name):
                params = {"id": "plate_free", "allowed_ids": ALLOWED, name: f"value-{name}"}
                with self.assertRaises(detector.Refused) as raised:
                    detector.evaluate(Unreadable(), passes, None, params)
                self.assertEqual(str(raised.exception), detector.LIVE_PARKED)

    def test_fixture_origin_is_accepted(self):
        beauty, index, visible = small_scene()
        params = dict(PLAIN_QUESTION, origin="fixture")
        result = self.single(beauty, Passes({1: visible}, {1: index},
                                            bound=bindings(1, SMALL_WIDTH, SMALL_HEIGHT)),
                             params)
        self.assertEqual(result["verdict"], "pass")

    def test_live_refusal_is_not_a_verdict(self):
        self.assertFalse(issubclass(detector.Refused, ValueError))
        with self.assertRaises(detector.Refused):
            detector.evaluate([], None, None, {"id": "plate_free", "url": "rtsp://host/stream"})


if __name__ == "__main__":
    unittest.main()
