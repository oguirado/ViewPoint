# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the final-composite contracts through owned fixture witnesses."""

from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import tempfile
import zlib

from review.contributors import plate_free
from review.contributors.test_final_pixels import (
    CARD_BOX, PATCH_BOX, QUESTION, SMALL_BOX, SMALL_QUESTION, ContributorCase,
    Passes, Unreadable, UntouchableView, beauty_digest, bindings, composite,
    copy_plane, document, mask_digest, questions, rig, small_scene, weight_digest,
)
from review.inputs.adapter import InputRefused, load_inputs
from review.media.validate import check_result

BEAUTY = "beauty"
VISIBLE = "visible-character"
INDEX = "contributor-index"
WEIGHTS = "contributor-weights"


def png(rows, *, level=-1):
    def chunk(kind, raw):
        body = kind + raw
        return struct.pack(">I", len(raw)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 0, 0, 0, 0)
    scanlines = b"".join(b"\0" + bytes(row) for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(scanlines, level)) + chunk(b"IEND", b""))


def paint(rows, box, value):
    result = copy_plane(rows)
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        result[y][x0:x1] = [value] * (x1 - x0)
    return result


class FixtureTests(ContributorCase):
    @classmethod
    def setUpClass(cls):
        cls.beauty, cls.index, cls.visible = composite(rig())

    def fixture(self, beauty, visible, index, *, overrides=None, alias=None,
                bare_role=None, crop=None, include_records=True, absolute_sources=False,
                visible_compression=-1):
        scratch = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(scratch.cleanup)
        lane = Path(scratch.name)
        (lane / "facts").mkdir()
        width, height = len(beauty[0]), len(beauty)
        gate = (width, height, None) if crop is None else crop
        shared = {"frame": 1, "composite": "owned-delivery", "stage": "final",
                  "raster": [width, height]}
        if crop is not None:
            shared.update(film_raster=list(gate[:2]), crop=list(gate[2]))
        records = {BEAUTY: dict(shared, sha256=beauty_digest(beauty))}
        passes = {}
        for role, rows in ((VISIBLE, visible), (INDEX, index)):
            if rows is None:
                continue
            path = lane / f"{role}.png"
            if role == INDEX and alias:
                original = lane / f"{VISIBLE}.png"
                if alias == "same":
                    path = original
                elif alias == "symlink":
                    path.symlink_to(original.name)
                else:
                    os.link(original, path)
                raw = path.read_bytes()
            else:
                raw = png(rows, level=visible_compression if role == VISIBLE else -1)
                path.write_bytes(raw)
            digest = sha256(raw).hexdigest()
            source = str(path) if absolute_sources else path.name
            records[role] = dict(shared, sha256=digest, source=source, export=role)
            passes[role] = {1: path if role == bare_role else (path, digest)}
        for role, fields in (overrides or {}).items():
            records[role].update(fields)
        frame = {"frame": 1}
        if include_records:
            frame["final_composite"] = records
        (lane / "facts/0001.json").write_text(json.dumps(frame), encoding="utf-8")
        facts, _ = load_inputs(lane, None, {1: gate}, passes=passes, fixture=True)
        return facts, records

    def metric(self, result, name, value, box):
        row = self.entry(result, f"final_composite_{name}")
        self.assertEqual((row["value"], row["bbox"]), (value, list(box)))

    def test_geometry_only_passes_with_fixture_file_pins_and_contract_evidence(self):
        facts, records = self.fixture(self.beauty, self.visible, self.index)
        result = self.single(self.beauty, facts)
        self.assertEqual(result["verdict"], "pass")
        for role in (VISIBLE, INDEX):
            source = str(facts.lane / records[role]["source"])
            self.assertEqual(facts.pins[source], records[role]["sha256"])
        self.metric(result, "denominator_px", 1804, (296, 156, 344, 204))
        self.metric(result, "offending_px", 0, (296, 156, 344, 204))
        self.assertEqual(check_result(document(result), questions())["verdict"], "pass")

    def test_colour_matched_foreign_card_fails_inside_silhouette(self):
        facts, _ = self.fixture(self.beauty, self.visible, paint(self.index, PATCH_BOX, 9))
        result = self.single(self.beauty, facts, dict(QUESTION, max_foreign_fraction=1))
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "foreign_px", 400, PATCH_BOX)
        self.metric(result, "offending_px", 400, PATCH_BOX)
        self.metric(result, "denominator_px", 1804, (296, 156, 344, 204))
        self.assertEqual(check_result(document(result), questions())["verdict"], "fail")

    def test_allowed_id_card_fails_outside_visible_coverage(self):
        facts, _ = self.fixture(self.beauty, self.visible, paint(self.index, CARD_BOX, 1))
        params = dict(QUESTION, max_uncovered_fraction=1, max_outside_fraction=1)
        result = self.single(self.beauty, facts, params)
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "outside_px", 100, CARD_BOX)
        self.metric(result, "denominator_px", 1904, (100, 40, 344, 204))
        self.assertAlmostEqual(self.value(result, "final_composite_outside_fraction"), 100 / 1904)

    def test_fully_head_labelled_raster_fails(self):
        full = (0, 0, 640, 360)
        facts, _ = self.fixture(self.beauty, self.visible, paint(self.index, full, 1))
        result = self.single(self.beauty, facts)
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "offending_px", 228596, full)
        self.metric(result, "denominator_px", 230400, full)

    def test_crop_local_witness_and_mismatched_equal_extent_crop(self):
        beauty, index, visible = small_scene()
        offender = (5, 6, 6, 7)
        index = paint(index, offender, 0)
        crop = (64, 40, (12, 9, 44, 29))
        facts, _ = self.fixture(beauty, visible, index, crop=crop)
        result = self.single(beauty, facts, SMALL_QUESTION)
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "uncovered_px", 1, offender)
        self.metric(result, "denominator_px", 12, SMALL_BOX)
        facts, _ = self.fixture(beauty, visible, index, crop=crop,
                                overrides={INDEX: {"crop": [11, 9, 43, 29]}})
        self.assert_unknown(beauty, facts, "another raster crop")

    def test_binding_reader_rejects_invalid_shared_crop_geometry(self):
        beauty, index, visible = small_scene()
        for crop, film, reason in (
            ([100, 100, 101, 101], [32, 20], "outside the full film raster"),
            ("abc", [32, 20], "half-open crop"),
            ([0, 0, 32, 19], [64, 40], "crop extent"),
            ([0, 0, 32, 20], None, "requires a full film raster"),
            (None, [-32, 20], "positive full film raster"),
            (None, [32, 0], "positive full film raster"),
            (None, [64, 40], "uncropped raster"),
        ):
            with self.subTest(crop=crop, film=film):
                geometry = {"crop": crop, "film_raster": film}
                bound = bindings(1, 32, 20, overrides=dict.fromkeys(
                    (BEAUTY, VISIBLE, INDEX), geometry
                ))
                reader = Passes({1: visible}, {1: index}, bound=bound)
                self.assert_unknown(beauty, reader, reason)

    def test_binding_reader_compares_crop_coordinates_after_normalizing(self):
        beauty, index, visible = small_scene()
        geometry = {"crop": [12, 9, 44, 29], "film_raster": [64, 40]}
        bound = bindings(1, 32, 20, overrides={
            BEAUTY: geometry,
            VISIBLE: {"crop": (12, 9, 44, 29), "film_raster": (64, 40)},
            INDEX: geometry,
        })
        reader = Passes({1: visible}, {1: index}, bound=bound)
        with self.subTest("same crop"):
            self.assertEqual(self.single(beauty, reader, SMALL_QUESTION)["verdict"], "pass")
        with self.subTest("shifted crop of equal extent"):
            reader.bindings[1, INDEX]["crop"] = [11, 9, 43, 29]
            self.assert_unknown(beauty, reader, "another raster crop")

    def assert_unknown(self, beauty, facts, reason, *, params=SMALL_QUESTION):
        result = self.single(beauty, facts, params)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn(reason, result["reason"])
        return result

    def test_same_file_and_links_cannot_be_both_witnesses(self):
        beauty, index, _ = small_scene()
        for alias in ("same", "symlink", "hardlink"):
            with self.subTest(alias=alias):
                facts, _ = self.fixture(beauty, index, index, alias=alias)
                self.assert_unknown(beauty, facts, "reuse the same source")

    def test_byte_copy_in_distinct_file_cannot_be_both_witnesses(self):
        beauty, index, _ = small_scene()
        facts, records = self.fixture(beauty, index, index, absolute_sources=True)
        self.assertFalse(Path(records[VISIBLE]["source"]).samefile(records[INDEX]["source"]))
        self.assertEqual(records[VISIBLE]["sha256"], records[INDEX]["sha256"])
        self.assert_unknown(beauty, facts, "reuse the same source payload")

    def test_reencoded_copy_of_the_contributor_plane_cannot_be_coverage(self):
        beauty, index, _ = small_scene()
        facts, records = self.fixture(beauty, index, index, visible_compression=0)
        self.assertNotEqual(records[VISIBLE]["sha256"], records[INDEX]["sha256"])
        self.assert_unknown(beauty, facts, "decode to the same raster")

    def test_visible_witness_without_export_provenance_cannot_pass(self):
        beauty, index, visible = small_scene()
        facts, _ = self.fixture(beauty, visible, index, overrides={VISIBLE: {"export": None}})
        self.assert_unknown(beauty, facts, "independent generation cannot be established")

    def test_contributor_derived_coverage_cannot_attest_visibility(self):
        full = (0, 0, len(self.beauty[0]), len(self.beauty))
        for box in (PATCH_BOX, CARD_BOX, full):
            with self.subTest(box=box):
                index = paint(self.index, box, 9 if box == PATCH_BOX else 1)
                derived = [[255 if identifier else 0 for identifier in row] for row in index]
                facts, records = self.fixture(
                    self.beauty, derived, index, overrides={VISIBLE: {"export": INDEX}},
                )
                self.assertNotEqual(records[VISIBLE]["sha256"], records[INDEX]["sha256"])
                self.assert_unknown(
                    self.beauty, facts, "visible-character pass declares export", params=QUESTION,
                )

    def test_binding_reader_cannot_substitute_existing_paths_for_witnesses(self):
        beauty, index, visible = small_scene()
        bound = bindings(1, 32, 20, overrides={
            VISIBLE: {"source": str(Path(plate_free.__file__).resolve(strict=True))},
            INDEX: {"source": str(Path(__file__).resolve(strict=True))},
        })
        for label, coverage in (("distinct payloads", visible), ("same payload", index)):
            with self.subTest(label):
                reader = Passes({1: coverage}, {1: index}, bound=bound)
                self.assert_unknown(beauty, reader, "no verified role-to-file provenance")

    def test_binding_reader_cannot_relabel_the_same_fixture_payload(self):
        beauty, index, _ = small_scene()
        reader = Passes({1: index}, {1: copy_plane(index)}, bound=bindings(1, 32, 20))
        self.assert_unknown(beauty, reader, "reuse the same source")

    def test_cross_composite_frame_and_raster_do_not_pass(self):
        beauty, index, visible = small_scene()
        for fields, reason in (
            ({"composite": "other-take"}, "different final composite"),
            ({"frame": 2}, "bound to frame 2"),
            ({"raster": [32, 19]}, "bound to raster (32, 19)"),
        ):
            with self.subTest(fields=fields):
                facts, _ = self.fixture(beauty, visible, index, overrides={INDEX: fields})
                self.assert_unknown(beauty, facts, reason)

    def test_missing_provenance_and_unverified_pins_do_not_pass(self):
        beauty, index, visible = small_scene()
        for fields, reason in (
            ({"composite": None}, "missing its composite identity"),
            ({"source": None}, "missing its pinned source"),
            ({"sha256": None}, "does not carry a lowercase sha256 digest"),
        ):
            with self.subTest(fields=fields):
                facts, _ = self.fixture(beauty, visible, index, overrides={VISIBLE: fields})
                self.assert_unknown(beauty, facts, reason)
        facts, _ = self.fixture(beauty, visible, index, bare_role=VISIBLE)
        self.assert_unknown(beauty, facts, "no matching independently pinned fixture file")
        facts, _ = self.fixture(beauty, visible, index, include_records=False)
        self.assert_unknown(beauty, facts, "provenance is absent from the pinned frame facts")

    def test_role_pin_must_match_exact_file_after_both_paths_were_read(self):
        beauty, index, _ = small_scene()
        facts, _ = self.fixture(
            beauty, index, index, overrides={INDEX: {"source": f"{VISIBLE}.png"}},
        )
        facts.mask(1, VISIBLE)
        facts.mask(1, INDEX)
        self.assert_unknown(beauty, facts, "no matching independently pinned fixture file")

    def test_tampered_png_refuses(self):
        beauty, index, visible = small_scene()
        facts, _ = self.fixture(beauty, visible, index)
        (facts.lane / f"{INDEX}.png").write_bytes(png(paint(index, SMALL_BOX, 9)))
        with self.assertRaisesRegex(InputRefused, "pass_hash_mismatch"):
            self.single(beauty, facts, SMALL_QUESTION)

    def test_saved_render_stage_is_preserved(self):
        beauty, index, visible = small_scene()
        facts, records = self.fixture(
            beauty, visible, index, overrides={INDEX: {"stage": "saved-3d-render"}},
        )
        self.assert_unknown(beauty, facts, "bound to stage 'saved-3d-render'")
        self.assertEqual(facts[1]["final_composite"][INDEX], records[INDEX])

    def test_replaced_beauty_cannot_use_old_witnesses(self):
        beauty, index, visible = small_scene()
        facts, _ = self.fixture(beauty, visible, index)
        changed = paint(beauty, (0, 0, 1, 1), (255, 0, 0))
        self.assert_unknown(changed, facts, "beauty pass payload does not match the digest")

    def test_empty_coverage_fails_with_contributions_and_is_unknown_without(self):
        beauty, index, visible = small_scene()
        full = (0, 0, len(beauty[0]), len(beauty))
        blank = paint(visible, full, 0)
        facts, _ = self.fixture(beauty, blank, index)
        result = self.single(beauty, facts, SMALL_QUESTION)
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "outside_px", 12, SMALL_BOX)
        facts, _ = self.fixture(beauty, blank, blank)
        result = self.assert_unknown(beauty, facts, "attribution claim is empty")
        self.metric(result, "denominator_px", 0, full)

    def test_blank_index_fails_against_nonempty_coverage(self):
        beauty, index, visible = small_scene()
        blank = paint(index, (0, 0, len(beauty[0]), len(beauty)), 0)
        facts, _ = self.fixture(beauty, visible, blank)
        params = dict(SMALL_QUESTION, max_uncovered_fraction=1)
        result = self.single(beauty, facts, params)
        self.assertEqual(result["verdict"], "fail")
        self.metric(result, "uncovered_px", 12, SMALL_BOX)

    def test_beauty_only_has_inspection_but_no_attribution_count(self):
        beauty, _, _ = small_scene()
        facts, _ = self.fixture(beauty, None, None)
        result = self.assert_unknown(beauty, facts, "visible-character pass is not bound")
        self.assertEqual([row["metric"] for row in result["evidence"]],
                         ["final_composite_inspected_px"])

    def test_live_refusal_precedes_reads_and_offline_fixture_still_passes(self):
        live_fields = ("media", "capture", "device", "live", "url", "stream", "session", "capsule")
        for fields in ({"origin": "live"}, {"origin": None}, *({key: None} for key in live_fields)):
            with self.subTest(fields=fields):
                with self.assertRaisesRegex(plate_free.Refused, "^LIVE_EXECUTION_PARKED$"):
                    plate_free.evaluate(Unreadable(), UntouchableView(), UntouchableView(),
                                        dict(QUESTION, **fields))
        beauty, index, visible = small_scene()
        facts, _ = self.fixture(beauty, visible, index)
        self.assertEqual(self.single(beauty, facts, SMALL_QUESTION)["verdict"], "pass")


class CryptomatteTests(ContributorCase):
    def setUp(self):
        self.beauty, _, self.visible = small_scene()
        self.width, self.height = len(self.beauty[0]), len(self.beauty)

    def weights_result(self, weights, *, params=SMALL_QUESTION, **overrides):
        bound = bindings(1, self.width, self.height, roles=(BEAUTY, VISIBLE, WEIGHTS),
                         overrides={WEIGHTS: overrides})
        reader = Passes({1: self.visible}, weights={1: weights}, bound=bound)
        return self.single(self.beauty, reader, params)

    def plane(self, weight, box=SMALL_BOX):
        return paint([[0.0] * self.width for _ in range(self.height)], box, weight)

    def test_cryptomatte_pins_sorted_ids_and_refuses_relabelled_planes(self):
        weights = {2: self.plane(0.75), 1: self.plane(0.25)}
        digest = weight_digest(weights)
        result = self.weights_result(weights, sha256=digest)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_denominator_px"), 12)
        result = self.weights_result({3: weights[2], 1: weights[1]}, sha256=digest)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("does not match the digest", result["reason"])

    def test_cryptomatte_foreign_and_outside_weights_fail_independently(self):
        weights = {1: self.plane(0.75), 9: self.plane(0.25),
                   2: self.plane(0.0000001, box=(0, 0, 1, 1))}
        result = self.weights_result(weights)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_foreign_px"), 12)
        self.assertEqual(self.value(result, "final_composite_outside_px"), 1)
        self.assertEqual(self.value(result, "final_composite_offending_px"), 13)

    def test_cryptomatte_bad_normalisation_and_missing_source_do_not_pass(self):
        result = self.weights_result({1: self.plane(0.75), 2: self.plane(0.75)})
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("not a normalised Cryptomatte read", result["reason"])
        result = self.weights_result({1: self.plane(1.0)}, source=None)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("missing its pinned source", result["reason"])
        result = self.weights_result({1: self.plane(1.0)}, source=f"fixture:1:{VISIBLE}")
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("reuse the same source", result["reason"])

    def test_weights_with_an_index_export_cannot_attest_contributors(self):
        result = self.weights_result({1: self.plane(1.0)}, export=INDEX)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("contributor-weights pass declares export", result["reason"])

    def test_highest_coverage_tolerance_does_not_normalise_overweight_pixels(self):
        params = dict(SMALL_QUESTION, weight_tolerance=1.0)
        for weight in (0.75, 0.50005):
            with self.subTest(weight=weight):
                result = self.weights_result({1: self.plane(weight), 2: self.plane(weight)},
                                             params=params)
                self.assertEqual(result["verdict"], "unknown")
                self.assertIn("not a normalised Cryptomatte read", result["reason"])

    def test_highest_coverage_tolerance_does_not_erase_uncovered_pixels(self):
        params = dict(SMALL_QUESTION, weight_tolerance=1.0)
        result = self.weights_result({1: self.plane(1e-6)}, params=params)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(self.value(result, "final_composite_uncovered_px"), 12)

    def test_index_digest_uses_little_endian_for_uint64_ids(self):
        identifier = 259
        index = paint([[0] * self.width for _ in range(self.height)], SMALL_BOX, identifier)
        bound = bindings(1, self.width, self.height, overrides={INDEX: {"sha256": mask_digest(index)}})
        reader = Passes({1: self.visible}, {1: index}, bound=bound)
        params = dict(SMALL_QUESTION, allowed_ids=[identifier])
        result = self.single(self.beauty, reader, params)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(self.value(result, "final_composite_offending_px"), 0)
        wrong_bytes = b"".join(struct.pack(">Q", value) for row in index for value in row)
        reader.bindings[1, INDEX]["sha256"] = sha256(wrong_bytes).hexdigest()
        result = self.single(self.beauty, reader, params)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("does not match the digest", result["reason"])
