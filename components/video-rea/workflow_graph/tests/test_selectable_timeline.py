# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise timeline, screen and element discovery against the independently pinned fixture bank."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import test_timeline_readback as readback
from test_timeline_annotation import (
    ANNOTATION, ARTIFACTS, BANK, CUTS, GRAPH, MANIFEST, PARKED, REPORT, Refused, SURFACE,
    bgra_digest, canonical, digest, framehash, png_rgb, read_json, reopen,
)
from test_workflow_graph import module


class SelectableTimelineTests(unittest.TestCase):
    cli = staticmethod(readback.TimelineReadbackTests.cli)

    @staticmethod
    def inputs(manifests):
        return [path for path, _ in manifests] + [arg for _, pin in manifests for arg in ("--pin", pin)]

    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(cls.enterClassContext(TemporaryDirectory(dir=SURFACE)))
        cls.out = cls.scratch / "delivery"
        annotation_bytes = ANNOTATION.read_bytes()
        if digest(annotation_bytes) != readback.ANNOTATION_PIN:
            raise AssertionError("timeline annotation pin changed")
        cls.annotation = json.loads(annotation_bytes)
        cls.verified = reopen(BANK, cls.annotation)
        cls.manifests = [(BANK / cut / MANIFEST, pin) for cut, pin in zip(CUTS, readback.PINS, strict=True)]
        publication = cls.cli(*cls.inputs(cls.manifests), "--out", cls.out)
        if publication.returncode:
            raise AssertionError(publication.stderr)
        cls.graph_path = cls.out / GRAPH
        cls.graph_bytes = cls.graph_path.read_bytes()

    def setUp(self):
        self.addCleanup(self.assert_delivery_unchanged)

    def assert_delivery_unchanged(self):
        self.assertEqual(list(self.out.iterdir()), [self.graph_path])
        self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)

    def run_cli(self, *flags, out=None, manifests=None):
        return self.cli(*self.inputs(self.manifests if manifests is None else manifests),
                        "--out", self.out if out is None else out, *flags)

    def selected(self, *flags):
        result = self.run_cli(*flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["graph_sha256"], digest(self.graph_bytes))
        self.assertEqual((receipt["origin"], receipt["visibility"]), ("fixture", "private"))
        self.assertIs(receipt["promotion"], False)
        return receipt

    def assert_refused(self, result, diagnostic, status=1):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(diagnostic, result.stderr)

    def read_screens_independently(self, receipt):
        reports = []
        for name in CUTS:
            data = (BANK / name / REPORT).read_bytes()
            pin = self.annotation["sources"][f"{name}/{REPORT}"]
            self.assertEqual(digest(data), pin)
            reports.append((f"af://sha256/{pin}", json.loads(data)["frames"]))

        expected, frames = {}, {}
        for occurrence, cut, index, _, _, _, screen_id in self.annotation["occurrences"]:
            name = CUTS[cut]
            ref, report_frames = reports[cut]
            frame = report_frames[index]
            self.assertEqual(frame["screen"]["screen_id"], screen_id)
            sha256 = digest(canonical(frame["screen"]))
            if sha256 not in expected:
                expected[sha256] = {
                    "screen_id": screen_id, "sha256": sha256, "occurrence_ids": [],
                    "manifest": {"path": str(BANK / name / MANIFEST),
                                 "sha256": self.annotation["sources"][f"{name}/{MANIFEST}"]},
                    "inventory": {"path": str(BANK / name / REPORT), "ref": ref,
                                  "pointer": f"/frames/{index}/screen"},
                }
            expected[sha256]["occurrence_ids"].append(occurrence)
            frames[occurrence] = frame

        readback.ordered(receipt["screens"], list(expected.values()), "screens")
        return frames

    def test_full_screen_inventory_and_each_occurrence_reopen(self):
        receipt = self.selected("--screens")
        self.assertEqual(receipt["graph_sha256"], "40e16d8a4c69e9bfaac7afe56712f7b76bf5f6fb1307960578c13dd4b22ed949")
        self.assertEqual(set(receipt), {"origin", "visibility", "promotion", "action", "graph_sha256", "screens"})
        self.assertEqual(receipt["action"], "unknown")
        frames = self.read_screens_independently(receipt)
        for record in receipt["screens"]:
            for index, occurrence in enumerate(record["occurrence_ids"]):
                with self.subTest(occurrence=occurrence):
                    selected = self.selected("--occurrence", occurrence)
                    self.assertEqual(selected["occurrence"]["id"], occurrence)
                    self.assertEqual(selected["screen"], frames[occurrence]["screen"])
                    self.assertEqual(selected["elements"], frames[occurrence]["elements"])
                    self.assertEqual(selected["screen"]["screen_id"], record["screen_id"])
                    self.assertEqual(digest(canonical(selected["screen"])), record["sha256"])
                    if index == 0:
                        self.assertEqual(selected["manifest"], record["manifest"])
                        self.assertEqual({**selected["inventory"],
                                          "pointer": selected["inventory"]["pointer"] + "/screen"},
                                         record["inventory"])

    def test_screen_inventory_rejects_substituted_screen_reference(self):
        for victim, donor in (("sample-4", "sample-5"), ("sample-2", "sample-8")):
            with self.subTest(victim=victim, donor=donor):
                receipt = self.selected("--screens")
                screens = receipt["screens"]
                index, target = next((i, row) for i, row in enumerate(screens) if victim in row["occurrence_ids"])
                other = next(row for row in screens if donor in row["occurrence_ids"])
                self.assertEqual(target["screen_id"], other["screen_id"])
                self.assertNotEqual(target["sha256"], other["sha256"])
                target["inventory"] = other["inventory"]
                with self.assertRaisesRegex(Refused, f"screens/{index}/inventory/"):
                    self.read_screens_independently(receipt)

    def test_screen_inventory_keeps_equal_pixels_separate_and_respects_the_gap(self):
        receipt = self.selected("--screens")
        records = {occurrence: row for row in receipt["screens"] for occurrence in row["occurrence_ids"]}
        before, first, second = ("sample-3", "sample-4", "sample-5")
        self.assertIsNot(records[first], records[second])
        self.assertEqual(records[first]["occurrence_ids"], [first])
        self.assertEqual(records[second]["occurrence_ids"], [second])
        selections = [self.selected("--occurrence", occurrence) for occurrence in (first, second)]
        first_selection, second_selection = selections
        self.assertEqual(first_selection["png"], second_selection["png"])
        self.assertIsNone(first_selection["occurrence"]["prev"])
        self.assertEqual(second_selection["occurrence"]["prev"], first)
        self.assertEqual([row["action"] for row in selections], ["unknown", "unknown"])
        self.assert_refused(self.run_cli("--transition", before, first), "no verified transition")

    def test_screen_inventory_refuses_missing_or_changed_delivery(self):
        out = self.scratch / "screen-missing-delivery"
        self.assert_refused(self.run_cli("--screens", out=out), "[Errno 2]")
        self.assertFalse(out.exists())

        out.mkdir()
        graph = json.loads(self.graph_bytes)
        first, second, *_ = graph["inventory_reports"]
        first["ref"] = second["ref"]
        modified = canonical(graph)
        saved = out / GRAPH
        saved.write_bytes(modified)
        self.assert_refused(self.run_cli("--screens", out=out), "workflow graph disagrees with replay")
        self.assertEqual(saved.read_bytes(), modified)
        self.assertEqual(list(out.iterdir()), [saved])

    def read_elements_independently(self, receipt):
        reports = []
        for cut in CUTS:
            path = BANK / cut / REPORT
            data = path.read_bytes()
            pin = self.annotation["sources"][f"{cut}/{REPORT}"]
            self.assertEqual(digest(data), pin)
            reports.append((path, f"af://sha256/{pin}", json.loads(data)["frames"]))

        occurrences = receipt["occurrences"]
        readback.same(len(occurrences), len(self.annotation["occurrences"]), "occurrences")
        for index, (found, annotated) in enumerate(zip(occurrences, self.annotation["occurrences"], strict=True)):
            occurrence, cut, local_index, *_ = annotated
            path, ref, frames = reports[cut]
            frame = frames[local_index]
            frame_pointer = f"/frames/{local_index}"
            manifest_path = BANK / CUTS[cut] / MANIFEST
            expected = {
                "occurrence_id": occurrence, "session": self.annotation["session"], "epoch": self.annotation["epoch"],
                "manifest": {"path": str(manifest_path),
                             "sha256": self.annotation["sources"][f"{CUTS[cut]}/{MANIFEST}"]},
                "inventory": {"path": str(path), "ref": ref, "pointer": frame_pointer},
                "degraded_reasons": frame["screen"]["degraded_reasons"],
            }
            elements = []
            for ordinal, item in enumerate(frame["elements"]):
                record = item["record"]
                elements.append({
                    "bbox": record["bbox"], "kind": record["kind"], "text": record["text"],
                    "degraded_reason": record["degraded_reason"], "ocr_reason": item["ocr_reason"],
                    "pointer": f"{frame_pointer}/elements/{ordinal}",
                })

            coordinate = f"occurrences/{index}"
            readback.fields(found, expected, coordinate)
            readback.ordered(readback.member(found, "elements", f"{coordinate}/elements"),
                             elements, f"{coordinate}/elements")
            readback.same(found, {**expected, "elements": elements}, coordinate)

    def test_full_element_inventory_matches_every_sealed_report_row(self):
        receipt = self.selected("--elements")
        self.assertEqual(set(receipt), {"origin", "visibility", "promotion", "action", "graph_sha256", "occurrences"})
        self.assertEqual(receipt["action"], "unknown")
        self.read_elements_independently(receipt)

        reversed_result = self.run_cli("--elements", manifests=list(reversed(self.manifests)))
        self.assertEqual(reversed_result.returncode, 0, reversed_result.stderr)
        self.assertEqual(json.loads(reversed_result.stdout), receipt)

    def test_equal_pixel_element_inventories_reopen_separately(self):
        first, second = self.selected("--elements")["occurrences"][4:6]
        self.assertEqual([row["occurrence_id"] for row in (first, second)], ["sample-4", "sample-5"])
        _, _, pixels = framehash((BANK / "pixels.framehash").read_bytes())
        self.assertEqual(pixels[4][2], pixels[5][2])
        self.assertEqual(len(first["elements"]), len(second["elements"]))

        for group in (first, second):
            with self.subTest(occurrence=group["occurrence_id"]):
                selection = self.selected("--occurrence", group["occurrence_id"])
                ref = group["inventory"]
                report_bytes = Path(ref["path"]).read_bytes()
                self.assertEqual(ref["ref"], f"af://sha256/{digest(report_bytes)}")
                frame_index = selection["occurrence"]["witness"]["frame"]
                native = json.loads(report_bytes)["frames"][frame_index]["elements"]
                self.assertEqual(selection["occurrence"]["id"], group["occurrence_id"])
                self.assertEqual(selection["manifest"], group["manifest"])
                self.assertEqual(selection["inventory"], ref)
                self.assertEqual(selection["elements"], native)
                self.assertEqual([row["pointer"] for row in group["elements"]],
                                 [f"{ref['pointer']}/elements/{index}" for index in range(len(native))])
        self.assertNotEqual(first["inventory"]["pointer"], second["inventory"]["pointer"])

    def test_element_reader_refuses_equal_pixel_pointer_substitution(self):
        receipt = self.selected("--elements")
        self.read_elements_independently(receipt)
        first, second = receipt["occurrences"][4:6]
        target, donor = first["elements"][0], second["elements"][0]
        content = {key: value for key, value in target.items() if key != "pointer"}
        self.assertEqual(content, {key: value for key, value in donor.items() if key != "pointer"})
        self.assertNotEqual(target["pointer"], donor["pointer"])
        target["pointer"] = donor["pointer"]
        self.assertEqual(canonical(target), canonical({**content, "pointer": donor["pointer"]}))
        with self.assertRaisesRegex(Refused, r"^occurrences/4/elements/0/pointer:"):
            self.read_elements_independently(receipt)

    def test_elements_keeps_empty_inventories(self):
        bank = self.scratch / "empty-elements"
        shutil.copytree(BANK, bank)
        cut = bank / CUTS[0]
        w1 = cut / "w1"
        scope_path = w1 / "ui-state-fixture.json"
        scope = read_json(scope_path)
        size = read_json(cut / REPORT)["reference_size"]
        width, height = size
        scope["masks"] = [[0, 0, width, height]]
        scope_bytes = canonical(scope)
        scope_path.write_bytes(scope_bytes)
        gui = cut / "empty-gui"
        module("segment", w1 / "frames.manifest.json", "--out", gui,
               "--fixture-scope-sha256", digest(scope_bytes), "--tessdata-dir", bank / "no-tessdata")
        report_bytes = (gui / Path(REPORT).name).read_bytes()
        report = json.loads(report_bytes)
        self.assertTrue(report["frames"])
        self.assertTrue(all(frame["elements"] == [] for frame in report["frames"]))
        (cut / REPORT).write_bytes(report_bytes)

        path = cut / MANIFEST
        manifest = read_json(path)
        manifest["inventory"] = f"af://sha256/{digest(report_bytes)}"
        black = bgra_digest(width, height, bytes(width * height * 3))
        state = digest(canonical([manifest["session"], manifest["epoch"], scope["masks"], size, black]))
        for sample in manifest["samples"]:
            sample["state"] = state
        manifest_bytes = canonical(manifest)
        path.write_bytes(manifest_bytes)
        pin = digest(manifest_bytes)
        out = self.scratch / "empty-element-delivery"
        manifests = [(path, pin)]
        published = self.run_cli(out=out, manifests=manifests)
        self.assertEqual(published.returncode, 0, published.stderr)

        result = self.run_cli("--elements", out=out, manifests=manifests)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["occurrences"], [
            {"occurrence_id": sample["id"], "session": manifest["session"], "epoch": manifest["epoch"],
             "manifest": {"path": str(path), "sha256": pin},
             "inventory": {"path": str(cut / REPORT), "ref": manifest["inventory"], "pointer": f"/frames/{index}"},
             "degraded_reasons": frame["screen"]["degraded_reasons"], "elements": []}
            for index, (sample, frame) in enumerate(zip(manifest["samples"], report["frames"], strict=True))
        ])

    def test_elements_refuses_missing_or_changed_saved_graph(self):
        out = self.scratch / "element-delivery"
        self.assert_refused(self.run_cli("--elements", out=out), "[Errno 2]")
        self.assertFalse(out.exists())
        out.mkdir()
        self.assert_refused(self.run_cli("--elements", out=out), "[Errno 2]")
        self.assertEqual(list(out.iterdir()), [])

        graph = json.loads(self.graph_bytes)
        first, second = graph["occurrences"][4:6]
        self.assertEqual(first["frame_sha256"], second["frame_sha256"])
        first["witness"] = second["witness"]
        saved = out / GRAPH
        modified = canonical(graph)
        saved.write_bytes(modified)
        self.assert_refused(self.run_cli("--elements", out=out), "workflow graph disagrees with replay")
        self.assertEqual(saved.read_bytes(), modified)
        self.assertEqual(list(out.iterdir()), [saved])

    def test_full_timeline_matches_independent_annotation(self):
        receipt = self.selected("--timeline")
        expected = []
        for occurrence, cut, frame, parent, pts, _, screen_id in self.annotation["occurrences"]:
            name = CUTS[cut]
            manifest, pin = self.manifests[cut]
            self.assertEqual(pin, self.annotation["sources"][f"{name}/{MANIFEST}"])
            report_path = BANK / name / REPORT
            report_pin = self.annotation["sources"][f"{name}/{REPORT}"]
            screen = read_json(report_path)["frames"][frame]["screen"]
            expected.append({
                "id": occurrence, "parent_ordinal": parent, "pts": pts, "time_base": self.annotation["time_base"],
                "session": self.annotation["session"], "epoch": self.annotation["epoch"],
                "screen_ref": {"screen_id": screen_id, "sha256": digest(canonical(screen)),
                               "manifest": {"path": str(manifest), "sha256": pin},
                               "inventory": {"path": str(report_path), "ref": f"af://sha256/{report_pin}",
                                             "pointer": f"/frames/{frame}/screen"}},
            })
        self.assertEqual(canonical(receipt["occurrences"]), canonical(expected))
        self.assertEqual(receipt["starts_or_gaps"], self.annotation["starts"])
        self.assertEqual(receipt["transitions"], [
            {"before": edge["before"], "after": edge["after"]} for edge in self.verified["transitions"]
        ])
        self.assertEqual(receipt["action"], self.annotation["action"])
        self.assertEqual(receipt["action"], "unknown")

    def test_equal_pixels_are_independently_selectable(self):
        rows = self.selected("--timeline")["occurrences"]
        first, second = rows[4:6]
        self.assertEqual((first["id"], second["id"]), ("sample-4", "sample-5"))
        _, _, pixels = framehash((BANK / "pixels.framehash").read_bytes())
        self.assertEqual(pixels[4][2], pixels[5][2])
        selections = [self.selected("--occurrence", row["id"]) for row in (first, second)]
        self.assertEqual(selections[0]["png"], selections[1]["png"])
        for row, selection in zip((first, second), selections, strict=True):
            for key in ("id", "parent_ordinal", "pts", "time_base"):
                self.assertEqual(row[key], selection["occurrence"][key])
            self.assertEqual(row["screen_ref"]["manifest"], selection["manifest"])
            self.assertEqual(row["screen_ref"]["inventory"]["pointer"], selection["inventory"]["pointer"] + "/screen")
        self.assertNotEqual(first["parent_ordinal"], second["parent_ordinal"])
        self.assertNotEqual(first["pts"], second["pts"])

    def test_transition_pair_reopens_its_boundary(self):
        pairs = [(edge["before"], edge["after"]) for edge in self.selected("--timeline")["transitions"]]
        self.assertIn(("sample-5", "sample-6"), pairs)
        before, after = pairs[pairs.index(("sample-5", "sample-6"))]
        selection = self.selected("--transition", before, after)
        native_path = BANK / "cut-1" / REPORT
        record = read_json(native_path)["boundaries"][0]
        self.assertEqual(selection["boundary"], {"path": str(native_path), "pointer": "/boundaries/0",
                                                  "sha256": digest(canonical(record)), "record": record})
        self.assertEqual(selection["witnesses"]["before"]["occurrence"]["id"], before)
        self.assertEqual(selection["witnesses"]["after"]["occurrence"]["id"], after)
        self.assertEqual(selection["transition"]["action"], "unknown")

    def test_chain_start_after_gap_has_no_incoming_transition(self):
        receipt = self.selected("--timeline")
        gap = self.annotation["gap"]
        rows = receipt["occurrences"]
        before, after = (rows[gap[side]]["id"] for side in ("before", "after"))
        self.assertEqual((before, after), ("sample-3", "sample-4"))
        self.assertIn(after, receipt["starts_or_gaps"])
        self.assertFalse(any(edge["after"] == after for edge in receipt["transitions"]))
        self.assert_refused(self.run_cli("--transition", before, after), "no verified transition")

    def test_reused_screen_id_has_distinct_sources_across_cuts(self):
        rows = self.selected("--timeline")["occurrences"]
        refs = [rows[index]["screen_ref"] for index in (2, 8)]
        self.assertEqual([ref["screen_id"] for ref in refs], ["segment-0", "segment-0"])
        self.assertEqual([ref["manifest"]["sha256"] for ref in refs], [readback.PINS[0], readback.PINS[2]])
        self.assertEqual([ref["inventory"]["ref"] for ref in refs], [
            f"af://sha256/{self.annotation['sources'][f'{CUTS[i]}/{REPORT}']}" for i in (0, 2)
        ])
        self.assertNotEqual(refs[0]["inventory"]["path"], refs[1]["inventory"]["path"])

    def test_removed_repeat_refuses_and_preserves_saved_bytes(self):
        out = self.scratch / "removed-repeat"
        out.mkdir()
        graph = json.loads(self.graph_bytes)
        self.assertEqual(graph["occurrences"].pop(4)["id"], "sample-4")
        modified = canonical(graph)
        saved = out / GRAPH
        saved.write_bytes(modified)
        self.assert_refused(self.run_cli("--timeline", out=out), "workflow graph disagrees with replay")
        self.assertEqual(saved.read_bytes(), modified)
        self.assertEqual(list(out.iterdir()), [saved])

    def test_missing_delivery_is_not_created_by_lookup(self):
        out = self.scratch / "missing-delivery"
        self.assert_refused(self.run_cli("--timeline", out=out), "[Errno 2]")
        self.assertFalse(out.exists())

    def test_live_flag_and_repinned_live_manifest_refuse(self):
        cut = self.scratch / "live-cut"
        cut.mkdir()
        manifest = read_json(self.manifests[0][0])
        manifest["origin"] = "live"
        data = canonical(manifest)
        path = cut / MANIFEST
        path.write_bytes(data)
        for flag in ("--timeline", "--screens", "--elements"):
            with self.subTest(flag=flag):
                self.assert_refused(self.run_cli(flag, "--live"), PARKED, status=3)
                self.assert_refused(self.run_cli(flag, manifests=[(path, digest(data))]), PARKED)

    def replay_another_epoch(self, bank, id_prefix):
        bank.mkdir()
        for clock in ("parent.tsv", "kept.tsv", "pixels.framehash"):
            shutil.copyfile(BANK / clock, bank / clock)
        cut = bank / "another-cut"
        shutil.copytree(BANK / CUTS[0], cut)
        path = cut / MANIFEST
        manifest = read_json(path)
        manifest["epoch"] += 1
        manifest["id"] = cut.name
        for sample, annotated in zip(manifest["samples"], self.annotation["occurrences"][:4], strict=True):
            png = self.annotation["pixels"][annotated[5]]["png"]
            width, height, rgb = png_rgb((cut / ARTIFACTS / f"{png}.png").read_bytes(), png)
            masks = self.annotation["mask"]
            sample["state"] = digest(canonical([manifest["session"], manifest["epoch"], masks, [width, height],
                                               bgra_digest(width, height, rgb, masks)]))
            sample["witness"]["segment"] = cut.name
            sample["id"] = id_prefix + sample["id"]
            if sample["prev"] is not None:
                sample["prev"] = id_prefix + sample["prev"]
        path.write_bytes(canonical(manifest))
        return path, digest(path.read_bytes())

    def test_ambiguous_occurrence_ids_refuse_discovery(self):
        manifests = [self.manifests[0], self.replay_another_epoch(self.scratch / "another-epoch", "")]
        out = self.scratch / "ambiguous-delivery"
        publication = self.run_cli(out=out, manifests=manifests)
        self.assertEqual(publication.returncode, 0, publication.stderr)
        self.assert_refused(self.run_cli("--occurrence", "sample-0", out=out, manifests=manifests), "ambiguous occurrence")
        self.assert_refused(self.run_cli("--timeline", out=out, manifests=manifests), "ambiguous occurrence")
        self.assert_refused(self.run_cli("--screens", out=out, manifests=manifests), "ambiguous occurrence")

    def test_identical_screen_records_share_the_first_witness_in_replay_order(self):
        alternate = self.replay_another_epoch(self.scratch / "screen-another-epoch", "later-")
        manifests = [alternate, self.manifests[0]]
        out = self.scratch / "grouped-screen-delivery"
        publication = self.run_cli(out=out, manifests=manifests)
        self.assertEqual(publication.returncode, 0, publication.stderr)
        result = self.run_cli("--screens", out=out, manifests=manifests)
        self.assertEqual(result.returncode, 0, result.stderr)

        report = read_json(BANK / CUTS[0] / REPORT)
        occurrences = [(row[0], row[2]) for row in self.annotation["occurrences"] if row[1] == 0]
        self.assertEqual(json.loads(result.stdout)["screens"], [{
            "screen_id": report["frames"][index]["screen"]["screen_id"],
            "sha256": digest(canonical(report["frames"][index]["screen"])),
            "manifest": {"path": str(self.manifests[0][0]), "sha256": self.manifests[0][1]},
            "inventory": {"path": str(BANK / CUTS[0] / REPORT),
                          "ref": f"af://sha256/{self.annotation['sources'][f'{CUTS[0]}/{REPORT}']}",
                          "pointer": f"/frames/{index}/screen"},
            "occurrence_ids": [occurrence, "later-" + occurrence],
        } for occurrence, index in occurrences])
