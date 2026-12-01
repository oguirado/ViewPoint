# SPDX-License-Identifier: AGPL-3.0-only
"""Verify CLI occurrence lookups against the independently sealed fixture bank."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import test_timeline_readback as readback
from test_timeline_annotation import (
    ANNOTATION, ARTIFACTS, BANK, CUTS, GRAPH, MANIFEST, PARKED, REPORT, SURFACE,
    canonical, digest, read_json, reopen,
)


PINS = readback.PINS


class OccurrenceInventoryTests(unittest.TestCase):
    cli = staticmethod(readback.TimelineReadbackTests.cli)

    @staticmethod
    def inputs(bank=BANK, pins=PINS):
        return [bank / cut / MANIFEST for cut in CUTS] + [arg for pin in pins for arg in ("--pin", pin)]

    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(cls.enterClassContext(TemporaryDirectory(dir=SURFACE)))
        cls.out = cls.scratch / "graph"
        annotation_bytes = ANNOTATION.read_bytes()
        if digest(annotation_bytes) != readback.ANNOTATION_PIN:
            raise AssertionError("timeline annotation pin changed")
        cls.annotation = json.loads(annotation_bytes)
        reopen(BANK, cls.annotation)
        cls.rows = {row[0]: row for row in cls.annotation["occurrences"]}
        publication = cls.cli(*cls.inputs(), "--out", cls.out)
        if publication.returncode:
            raise AssertionError(publication.stderr)
        cls.graph_path = cls.out / GRAPH
        cls.graph_bytes = cls.graph_path.read_bytes()
        cls.graph = json.loads(cls.graph_bytes)

    def setUp(self):
        self.addCleanup(self.assert_delivery_unchanged)

    def assert_delivery_unchanged(self):
        self.assertEqual(list(self.out.iterdir()), [self.graph_path])
        self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)

    def lookup(self, occurrence, *, out=None, inputs=None, flags=()):
        return self.cli(*(self.inputs() if inputs is None else inputs),
                        "--out", self.out if out is None else out, "--occurrence", occurrence, *flags)

    def assert_refused(self, result, diagnostic, status=1):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(diagnostic, result.stderr)

    def selected(self, occurrence):
        result = self.lookup(occurrence)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["graph_sha256"], digest(self.graph_bytes))
        self.assertEqual((receipt["origin"], receipt["visibility"]), ("fixture", "private"))
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["action"], self.annotation["action"])
        self.assertEqual(receipt["action"], "unknown")

        _, cut, frame_index, parent, pts, pixels, screen_id = self.rows[occurrence]
        cut_name = CUTS[cut]
        manifest_path = BANK / cut_name / MANIFEST
        manifest_bytes = manifest_path.read_bytes()
        self.assertEqual(digest(manifest_bytes), PINS[cut])
        manifest = json.loads(manifest_bytes)
        self.assertEqual(manifest["schema"], "vp.live_observe.segment/v1")
        self.assertEqual(receipt["manifest"], {"path": str(manifest_path), "sha256": PINS[cut]})
        report_path = BANK / cut_name / REPORT
        report_bytes = report_path.read_bytes()
        report_pin = self.annotation["sources"][f"{cut_name}/{REPORT}"]
        self.assertEqual(digest(report_bytes), report_pin)
        self.assertEqual(receipt["inventory"], {"path": str(report_path), "ref": manifest["inventory"],
                                                "pointer": f"/frames/{frame_index}"})
        report = json.loads(report_bytes)
        frame = report["frames"][frame_index]
        for field in ("screen", "elements", "surfaces"):
            self.assertEqual(receipt[field], frame[field], field)
        self.assertEqual(receipt["screen"]["screen_id"], screen_id)
        self.assertEqual(receipt["ocr_reason"], report["ocr"]["reason"])
        self.assertEqual(receipt["ocr_reason"], "tessdata_absent")

        png_sha = self.annotation["pixels"][pixels]["png"]
        png_path = BANK / cut_name / ARTIFACTS / f"{png_sha}.png"
        self.assertEqual(png_sha, frame["source"]["png_sha256"])
        self.assertEqual(receipt["png"], {"path": str(png_path), "sha256": png_sha})
        self.assertEqual(digest(png_path.read_bytes()), png_sha)
        row = receipt["occurrence"]
        self.assertEqual(row["id"], occurrence)
        self.assertEqual(row["witness"], {"segment": cut_name, "frame": frame_index})
        self.assertIs(type(row["parent_ordinal"]), int)
        self.assertIs(type(row["pts"]), int)
        self.assertEqual((row["parent_ordinal"], row["pts"], row["time_base"]),
                         (parent, pts, self.annotation["time_base"]))
        self.assertEqual(row, {
            **manifest["samples"][frame_index], "session": manifest["session"], "epoch": manifest["epoch"],
            "screen_id": screen_id, "screen_sha256": digest(canonical(frame["screen"])), "frame_sha256": png_sha,
        })
        return receipt

    def test_equal_pixels_have_distinct_occurrence_coordinates(self):
        first, second = self.selected("sample-4"), self.selected("sample-5")
        self.assertEqual(self.rows["sample-4"][5], self.rows["sample-5"][5])
        self.assertEqual(first["png"], second["png"])
        for field in ("id", "witness", "parent_ordinal", "pts"):
            self.assertNotEqual(first["occurrence"][field], second["occurrence"][field], field)
        self.assertNotEqual(first["inventory"]["pointer"], second["inventory"]["pointer"])

    def test_first_after_gap_is_selectable_without_a_transition(self):
        gap = self.annotation["gap"]
        before, after = (self.annotation["occurrences"][gap[side]][0] for side in ("before", "after"))
        self.assertEqual((before, after), ("sample-3", "sample-4"))
        receipt = self.selected(after)
        self.assertIsNone(receipt["occurrence"]["prev"])
        self.assertIn(after, self.graph["starts_or_gaps"])
        self.assertFalse(any(after in (edge["before"], edge["after"]) for edge in self.graph["transitions"]))
        refusal = self.cli(*self.inputs(), "--out", self.out, "--transition", before, after)
        self.assert_refused(refusal, "no verified transition")

    def test_selectable_occurrences_in_the_other_cuts(self):
        for occurrence in ("sample-0", "sample-11"):
            with self.subTest(occurrence=occurrence):
                self.selected(occurrence)

    def test_substituted_equal_pixel_occurrence_in_saved_graph_refuses(self):
        out = self.scratch / "substituted"
        out.mkdir()
        graph = json.loads(self.graph_bytes)
        first, second = graph["occurrences"][4:6]
        self.assertEqual((first["id"], second["id"]), ("sample-4", "sample-5"))
        self.assertEqual(first["frame_sha256"], second["frame_sha256"])
        for coordinate in ("witness", "parent_ordinal", "pts", "screen_sha256"):
            first[coordinate] = second[coordinate]
        changed = canonical(graph)
        self.assertNotEqual(changed, self.graph_bytes)
        (out / GRAPH).write_bytes(changed)
        self.assert_refused(self.lookup("sample-4", out=out), "workflow graph disagrees with replay")
        self.assertEqual((out / GRAPH).read_bytes(), changed)

    def test_changed_inventory_under_old_pin_refuses(self):
        bank = self.scratch / "changed-inventory"
        shutil.copytree(BANK, bank)
        path = bank / "cut-1" / REPORT
        report = read_json(path)
        report["frames"][0]["elements"].pop()
        path.write_bytes(canonical(report))
        self.assert_refused(self.lookup("sample-4", inputs=self.inputs(bank)),
                            "digest mismatch for segmentation.json")

    def test_unknown_occurrence_refuses(self):
        self.assert_refused(self.lookup("missing-sample"), "no verified occurrence")

    def test_lookup_requires_existing_delivery(self):
        out = self.scratch / "missing"
        self.assert_refused(self.lookup("sample-4", out=out), "[Errno 2]")
        self.assertFalse(out.exists())
        out.mkdir()
        self.assert_refused(self.lookup("sample-4", out=out), GRAPH)
        self.assertEqual(list(out.iterdir()), [])

    def test_live_flag_and_repinned_live_manifest_refuse(self):
        self.assert_refused(self.lookup("sample-4", flags=("--live",)), PARKED, status=3)
        bank = self.scratch / "live-origin"
        shutil.copytree(BANK, bank)
        path = bank / "cut-1" / MANIFEST
        manifest = read_json(path)
        manifest["origin"] = "live"
        data = canonical(manifest)
        path.write_bytes(data)
        pins = (PINS[0], digest(data), PINS[2])
        self.assert_refused(self.lookup("sample-4", inputs=self.inputs(bank, pins)), PARKED)
