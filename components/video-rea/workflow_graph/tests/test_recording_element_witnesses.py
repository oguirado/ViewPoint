# SPDX-License-Identifier: AGPL-3.0-only
"""Independently reopen element selector witnesses for a generated private MP4."""

import json
from pathlib import Path

from segment.ocr import ENG_SHA256, TESSDATA

import test_caret_receipt as caret
import test_lointake_committed as fixture
from test_recording_policy_pipeline import (
    AFTER_GAP_PANEL, HOME_BUTTON, KEPT_PERIOD, MP4_CUT_BASE, MP4_CUTS, MP4_PARENT_BASE, MP4_SIZE,
    MP4RecordingPipeline, NO_OCR, SETTINGS_PANEL, bgra_sha256, mp4_screen, parent_pts,
)
from test_timeline_annotation import (
    CLOCK, GRAPH, MANIFEST, PARKED, REPORT, SURFACE, Refused, at, canonical, clock_rows, digest,
    framehash, png_rgb, same, stamped,
)


UNIT = "RECORDING_ELEMENT_WITNESSES_B28"
RECEIPT = SURFACE / f"{UNIT}.json"
PINS = {
    "UNIT_RESULT.json": {
        "sha256": "ebbde87408f5a88112b91739f6ff95061a54f4463b19887a47e5a1df47b8c81d",
    },
    "MP4_CARET_TIMELINE_B27.json": {
        "sha256": "5ec2e437c045fd0ef76b5ebc73b4376a4eb70981a294cd88761b9d08ebddfe99",
        "record_pointer": "/successor_receipts/CARET_RECEIPT_READBACK_B27",
        "record_sha256": "180c2eaa01e379810991fbff43664c23a8f070ab51688785f764324d28eb2dd1",
    },
    "tests/test_recording_policy_pipeline.py": {
        "sha256": "aacc4479aee805a918d1102ab127ec852a64fc76bdcfb4c2160f726c69589a48",
    },
    "tests/test_caret_receipt.py": {
        "sha256": "09369e21b74d0ee881d6cbde58ecf5d2a566572c8cf953a191e1c84d01fb50d4",
    },
}


class RecordingElementWitnessTests(MP4RecordingPipeline):
    def setUp(self):
        self.unit_receipt = json.loads(RECEIPT.read_bytes())
        self.assertEqual(self.unit_receipt["unit"], UNIT)
        super().setUp()

    def segment(self, name, *extra, **kwargs):
        return super().segment(name, "--tessdata-dir", self.tessdata, *extra, **kwargs)

    def publish_mp4_graph(self):
        candidates = (TESSDATA, Path("/usr/share/tesseract-ocr/5/tessdata"))
        self.tessdata = next((directory for directory in candidates
                              if (directory / "eng.traineddata").is_file()
                              and digest((directory / "eng.traineddata").read_bytes()) == ENG_SHA256), None)
        self.assertIsNotNone(self.tessdata, "pinned English tessdata is required for the OCR control")

        home = mp4_screen(HOME_BUTTON, (32, 60, 91))
        panel = mp4_screen(SETTINGS_PANEL, (21, 87, 119))
        after_gap = mp4_screen(AFTER_GAP_PANEL, (86, 39, 62))
        omitted = bytes((73, 211, 178)) * (MP4_SIZE[0] * MP4_SIZE[1])
        authored = tuple(frame for kept in (home, home, panel, after_gap, after_gap)
                         for frame in (kept, omitted))
        retained = tuple(range(0, len(authored), 2))
        parent = self.private / "parent.mp4"
        self.encode_mp4(
            parent, MP4_PARENT_BASE, "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size",
            f"{MP4_SIZE[0]}x{MP4_SIZE[1]}", "-framerate", "10", "-i", "pipe:0",
            "-vf", "setpts=PTS+10", input_bytes=b"".join(authored),
        )
        base, pts, frames = self.read_mp4(
            parent, MP4_PARENT_BASE, tuple(parent_pts(i) for i in range(len(authored))),
        )
        self.assertEqual(frames, authored)
        self.clock_pins = self.write_mp4_clock(base, pts, frames, retained)

        cuts = []
        for ordinal, (first, stop, gap) in enumerate(MP4_CUTS):
            cut = self.source / f"cut-{ordinal}"
            cut.mkdir(mode=0o700)
            clip = cut / "cut.mp4"
            selected = retained[first:stop]
            select = f"select='between(n,{selected[0]},{selected[-1]})*not(mod(n,2))',setpts=PTS-STARTPTS"
            self.encode_mp4(clip, MP4_CUT_BASE, "-i", parent, "-vf", select)
            cut_base, cut_pts, pixels = self.read_mp4(
                clip, MP4_CUT_BASE, tuple(i * KEPT_PERIOD * 2 for i in range(stop - first)),
            )
            self.assertEqual(pixels, tuple(frames[i] for i in selected))
            self.assertEqual(tuple(tick * cut_base for tick in cut_pts),
                             tuple((pts[i] - pts[selected[0]]) * base for i in selected))
            self.ingest_cut(clip, cut / "w1")
            cuts.append({"id": cut.name, "first": first, "stop": stop, "gap_before": gap,
                         "clip_sha256": digest(clip.read_bytes()),
                         "refs_sha256": digest((cut / "w1/refs.json").read_bytes())})
        self.publish_policy(self.clock_pins, cuts)
        # The inherited audited launcher asserts zero open_ocr and OCRProcess calls in each subprocess.
        self.prepare_bank(audited=True)
        self.assert_profile(self.success(self.graph(audited=True)))

    def sealed_occurrences(self):
        """Join the parent clock, retained pixels and sealed frame coordinates without the graph."""
        sources = {name: (self.bank / name).read_bytes() for name in CLOCK}
        self.assertEqual({name: digest(data) for name, data in sources.items()}, self.clock_pins)
        parents = clock_rows(sources["parent.tsv"], "parent.tsv")
        retained = clock_rows(sources["kept.tsv"], "kept.tsv")
        pixel_base, size, pixels = framehash(sources["pixels.framehash"])
        self.assertEqual(size, MP4_SIZE)
        first_tick = retained[0][2] * retained[0][3]
        width, height = size

        occurrences = []
        for ordinal, (path, pin) in enumerate(self.manifests):
            data = path.read_bytes()
            self.assertEqual(digest(data), pin)
            manifest = json.loads(data)
            self.assert_private(manifest)
            self.assertEqual((path.name, manifest["schema"], manifest["ordinal"], manifest["clock"]),
                             (MANIFEST, "vp.live_observe.segment/v1", ordinal, self.clock_pins))
            report_path = path.parent / REPORT
            report_bytes = report_path.read_bytes()
            report_pin = digest(report_bytes)
            self.assertEqual(report_pin, self.range_record["cuts"][ordinal]["segmentation_sha256"])
            ref = f"af://sha256/{report_pin}"
            self.assertEqual(manifest["inventory"], ref)
            report = json.loads(report_bytes)
            self.assert_private(report)
            self.assertEqual(report["ocr"],
                             {"engine": None, "reason": NO_OCR, "reads": 0, "cache_hits": 0, "timeouts": 0})
            first_sample = manifest["samples"][0]
            cut_start = first_sample["pts"] * stamped(first_sample["time_base"])

            for index, (sample, frame) in enumerate(zip(manifest["samples"], report["frames"], strict=True)):
                position = len(occurrences)
                _, parent, pts, base = retained[position]
                local_tick, byte_count, pixel_sha = pixels[position]
                occurrence = f"sample-{position}"
                same(list(parents[parent]), [parent, parent, pts, base], f"{occurrence}/parent.tsv")
                same([sample["id"], sample["parent_ordinal"], sample["pts"], stamped(sample["time_base"])],
                     [occurrence, parent, pts, base], f"{occurrence}/kept.tsv")
                self.assertEqual(local_tick * pixel_base, pts * base - first_tick, occurrence)
                self.assertEqual(byte_count, width * height * 4, occurrence)
                same(frame["source"]["occurrence"], index, f"{occurrence}/frame_index")
                source = frame["source"]
                self.assertEqual(source["pts_ticks"] * stamped(report["time_base"]),
                                 pts * base - cut_start, occurrence)
                self.assertIn(NO_OCR, frame["screen"]["degraded_reasons"], occurrence)

                png_sha = source["png_sha256"]
                png = path.parent / "w1/artifacts" / f"{png_sha}.png"
                png_bytes = png.read_bytes()
                self.assertEqual(digest(png_bytes), png_sha, occurrence)
                png_width, png_height, rgb = png_rgb(png_bytes, occurrence)
                self.assertEqual((png_width, png_height, bgra_sha256(rgb)), (*size, pixel_sha), occurrence)
                occurrences.append(({
                    "occurrence_id": occurrence, "session": manifest["session"], "epoch": manifest["epoch"],
                    "manifest": {"path": str(path), "sha256": pin},
                    "inventory": {"path": str(report_path), "ref": ref, "pointer": f"/frames/{index}"},
                    "degraded_reasons": frame["screen"]["degraded_reasons"],
                }, report, pixel_sha))
        self.assertEqual(len(occurrences), len(retained))
        self.assertEqual(len(occurrences), len(pixels))
        return occurrences

    def check_elements(self, response, sealed):
        same(len(response["occurrences"]), len(sealed), "occurrences/length")
        for row, (expected, report, _) in zip(response["occurrences"], sealed, strict=True):
            coordinate = f"occurrences/{expected['occurrence_id']}"
            same({key: value for key, value in row.items() if key != "elements"}, expected, coordinate)
            pointer = row["inventory"]["pointer"]
            frame = at(report, pointer, f"{coordinate}/inventory/pointer")
            same(len(row["elements"]), len(frame["elements"]), f"{coordinate}/elements/length")
            self.assertTrue(frame["elements"], f"{coordinate}: no visible element in the generated fixture")
            for i, item in enumerate(row["elements"]):
                element = f"{coordinate}/elements/{i}"
                same(item["pointer"], f"{pointer}/elements/{i}", f"{element}/pointer")
                sealed_item = at(report, item["pointer"], element)
                record = sealed_item["record"]
                same(record["text"], None, f"{element}/sealed/text")
                same(sealed_item["ocr_reason"], NO_OCR, f"{element}/sealed/ocr_reason")
                same(item, {
                    **{key: record[key] for key in ("bbox", "kind", "text", "degraded_reason")},
                    "ocr_reason": NO_OCR, "pointer": f"{pointer}/elements/{i}",
                }, element)

    def test_pins_reopen_the_accepted_receipts_and_test_modules(self):
        same(self.unit_receipt["pins"], PINS, "pins")
        for name, pin in PINS.items():
            self.assertEqual(digest((SURFACE / name).read_bytes()), pin["sha256"], name)
        name = "MP4_CARET_TIMELINE_B27.json"
        record = caret.check_receipt((SURFACE / name).read_bytes())
        pin = PINS[name]
        self.assertEqual(digest(canonical(at(record, pin["record_pointer"], name))), pin["record_sha256"])

    def test_elements_reopen_all_private_mp4_occurrences_and_preserve_fixture_graph(self):
        self.publish_mp4_graph()
        graph_path = self.output / GRAPH
        data = graph_path.read_bytes()
        result = self.graph("--elements", manifests=list(reversed(self.manifests)), audited=True)
        response = self.success(result)
        self.assertEqual(result.stderr, "")
        self.assert_profile(response)
        self.assertEqual(response["action"], "unknown")
        self.assertEqual(response["graph_sha256"], digest(data))
        self.check_elements(response, self.sealed_occurrences())
        self.assertEqual(graph_path.read_bytes(), data)

        manifests = [(fixture.FIXTURE / cut / MANIFEST, pin)
                     for cut, pin in zip(fixture.CUTS, fixture.PINS, strict=True)]
        output = self.scratch / "fixture-graph"
        args = {"manifests": manifests, "authority": [], "out": output}
        self.assertEqual(self.success(self.graph(**args)), fixture.GENUINE)
        path = output / GRAPH
        fixture_bytes = path.read_bytes()
        self.assertEqual(digest(fixture_bytes), fixture.GENUINE["sha256"])
        lookup = self.success(self.graph("--elements", **args))
        self.assertEqual((lookup["graph_sha256"], lookup["origin"], lookup["visibility"], lookup["action"]),
                         (fixture.GENUINE["sha256"], "fixture", "private", "unknown"))
        self.assertIs(lookup["promotion"], False)
        self.assertEqual(path.read_bytes(), fixture_bytes)

    def test_saved_response_rejects_both_pointers_from_the_preceding_equal_pixel_occurrence(self):
        self.publish_mp4_graph()
        sealed = self.sealed_occurrences()
        response = self.success(self.graph("--elements", audited=True))
        saved = self.private / "elements.json"
        self.write(saved, response)
        altered = json.loads(saved.read_bytes())
        self.check_elements(altered, sealed)
        first, repeat = altered["occurrences"][:2]
        self.assertEqual(sealed[0][2], sealed[1][2])
        for previous, current in ((first["inventory"], repeat["inventory"]),
                                  (first["elements"][0], repeat["elements"][0])):
            self.assertNotEqual(previous["pointer"], current["pointer"])
            self.assertEqual({key: value for key, value in previous.items() if key != "pointer"},
                             {key: value for key, value in current.items() if key != "pointer"})
            current["pointer"] = previous["pointer"]
        self.write(saved, altered)
        with self.assertRaisesRegex(Refused, r"^occurrences/sample-1/inventory/pointer:"):
            self.check_elements(json.loads(saved.read_bytes()), sealed)

        repeat["inventory"]["pointer"] = sealed[1][0]["inventory"]["pointer"]
        self.write(saved, altered)
        with self.assertRaisesRegex(Refused, r"^occurrences/sample-1/elements/0/pointer:"):
            self.check_elements(json.loads(saved.read_bytes()), sealed)

    def test_elements_refuses_a_changed_saved_workflow_graph_witness(self):
        self.publish_mp4_graph()
        self.success(self.graph("--elements", audited=True))
        path = self.output / GRAPH
        graph = json.loads(path.read_bytes())
        first, repeat = graph["occurrences"][:2]
        self.assertEqual(first["frame_sha256"], repeat["frame_sha256"])
        self.assertNotEqual(first["witness"], repeat["witness"])
        repeat["witness"] = first["witness"]
        modified = canonical(graph)
        path.write_bytes(modified)
        result = self.graph("--elements", audited=True)
        self.refused(result, "workflow graph disagrees with replay")
        self.assertEqual(result.stderr, "workflow graph refused: workflow graph disagrees with replay\n")
        self.assertEqual(path.read_bytes(), modified)

    def test_live_elements_refuses_before_opening_or_publishing(self):
        absent = self.private / "live-graph"
        result = self.cli("workflow_graph", "--elements", "--live", "--out", absent, audited=True)
        self.refused(result, PARKED, 3)
        self.assertEqual(result.stderr, f"workflow graph refused: {PARKED}\n")
        self.assertFalse(absent.exists())
