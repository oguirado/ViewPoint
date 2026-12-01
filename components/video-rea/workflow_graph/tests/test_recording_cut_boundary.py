# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen a private recording transition whose endpoints belong to different MP4 cuts."""

import json
from shutil import copytree

import test_lointake_committed as fixture
from test_recording_policy_pipeline import (
    HOME_BUTTON, KEPT_PERIOD, MP4_CUT_BASE, MP4_PARENT_BASE, MP4_SIZE, MP4RecordingPipeline,
    SETTINGS_PANEL, bgra_sha256, mp4_screen, parent_pts,
)
from test_timeline_annotation import (
    CLOCK, GRAPH, MANIFEST, REPORT, SEGMENT_SCHEMA, SURFACE, canonical, clock_rows, digest,
    framehash, png_rgb, stamped,
)


UNIT = "RECORDING_CUT_BOUNDARY_B29"
RECEIPT = SURFACE / f"{UNIT}.json"
ACCEPTED_FIXTURE_SHA256 = "40e16d8a4c69e9bfaac7afe56712f7b76bf5f6fb1307960578c13dd4b22ed949"
PREDECESSOR_PINS = {
    "UNIT_RESULT.json": "ebbde87408f5a88112b91739f6ff95061a54f4463b19887a47e5a1df47b8c81d",
    "MP4_CARET_TIMELINE_B27.json": "5ec2e437c045fd0ef76b5ebc73b4376a4eb70981a294cd88761b9d08ebddfe99",
    "tests/test_recording_policy_pipeline.py": "aacc4479aee805a918d1102ab127ec852a64fc76bdcfb4c2160f726c69589a48",
    "tests/test_caret_receipt.py": "09369e21b74d0ee881d6cbde58ecf5d2a566572c8cf953a191e1c84d01fb50d4",
}
PAIR = ("sample-1", "sample-2")
EDGE = {"kind": "visual_change", "scope": "between_cuts", "boundary": None, "action": "unknown"}


class RecordingCutBoundaryTests(MP4RecordingPipeline):
    def setUp(self):
        super().setUp()
        self.receipt = json.loads(RECEIPT.read_bytes())
        self.assertEqual(self.receipt["unit"], UNIT)

    def generate_cuts(self):
        home = mp4_screen(HOME_BUTTON, (32, 60, 91))
        panel = mp4_screen(SETTINGS_PANEL, (21, 87, 119))
        omitted = bytes((73, 211, 178)) * (MP4_SIZE[0] * MP4_SIZE[1])
        authored = (home, omitted, home, omitted, panel, omitted, panel, omitted)
        self.kept = (0, 2, 4, 6)
        parent = self.private / "parent.mp4"
        self.encode_mp4(
            parent, MP4_PARENT_BASE, "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size",
            f"{MP4_SIZE[0]}x{MP4_SIZE[1]}", "-framerate", "10", "-i", "pipe:0",
            "-vf", "setpts=PTS+10", input_bytes=b"".join(authored),
        )
        base, self.pts, self.frames = self.read_mp4(
            parent, MP4_PARENT_BASE, tuple(parent_pts(i) for i in range(len(authored))),
        )
        self.assertEqual(self.frames, authored)
        self.clock_pins = self.write_mp4_clock(base, self.pts, self.frames, self.kept)

        cuts = []
        for ordinal, (first, stop) in enumerate(((0, 2), (2, 4))):
            cut = self.source / f"cut-{ordinal}"
            cut.mkdir(mode=0o700)
            clip = cut / "cut.mp4"
            selected = self.kept[first:stop]
            select = f"select='eq(n,{selected[0]})+eq(n,{selected[1]})',setpts=PTS-STARTPTS"
            self.encode_mp4(clip, MP4_CUT_BASE, "-i", parent, "-vf", select)
            cut_base, cut_pts, cut_pixels = self.read_mp4(clip, MP4_CUT_BASE, (0, KEPT_PERIOD * 2))
            self.assertEqual(cut_pixels, tuple(self.frames[i] for i in selected))
            self.assertEqual(tuple(tick * cut_base for tick in cut_pts),
                             tuple((self.pts[i] - self.pts[selected[0]]) * base for i in selected))
            self.ingest_cut(clip, cut / "w1")
            cuts.append({"id": cut.name, "first": first, "stop": stop, "gap_before": False,
                         "clip_sha256": digest(clip.read_bytes()),
                         "refs_sha256": digest((cut / "w1/refs.json").read_bytes())})
        return cuts

    def publish_arm(self, cuts):
        self.publish_policy(self.clock_pins, cuts)
        self.prepare_bank(audited=True)
        self.assertFalse(self.output.exists())
        receipt = self.success(self.graph(audited=True))
        self.assert_profile(receipt)
        path = self.output / GRAPH
        data = path.read_bytes()
        self.assertEqual(receipt["sha256"], digest(data))
        graph = json.loads(data)
        self.assert_profile(graph)
        self.assertEqual([row["id"] for row in graph["occurrences"]],
                         [f"sample-{i}" for i in range(len(self.kept))])
        return path, data, graph

    def lookup(self, *args):
        return self.graph(*args, manifests=list(reversed(self.manifests)), audited=True)

    def assert_lookup(self, result, graph_bytes):
        response = self.success(result)
        self.assert_profile(response)
        self.assertEqual(response["graph_sha256"], digest(graph_bytes))
        self.assertEqual(response["action"], "unknown")
        return response

    def reopen_endpoint(self, ordinal, frame_index, position, timeline_row, witness):
        cut = self.bank / f"cut-{ordinal}"
        manifest_path, pin = self.manifests[ordinal]
        self.assertEqual(manifest_path, cut / MANIFEST)
        manifest_bytes = manifest_path.read_bytes()
        self.assertEqual(digest(manifest_bytes), pin)
        manifest = json.loads(manifest_bytes)
        self.assert_private(manifest)
        self.assertEqual((manifest["schema"], manifest["id"], manifest["ordinal"], manifest["clock"]),
                         (SEGMENT_SCHEMA, cut.name, ordinal, self.clock_pins))

        sources = {name: (cut.parent / name).read_bytes() for name in CLOCK}
        self.assertEqual({name: digest(raw) for name, raw in sources.items()}, manifest["clock"])
        parent_rows = clock_rows(sources["parent.tsv"], "parent.tsv")
        kept_rows = clock_rows(sources["kept.tsv"], "kept.tsv")
        pixel_base, dimensions, pixel_rows = framehash(sources["pixels.framehash"])
        kept_ordinal, parent, pts, time_base = kept_rows[position]
        self.assertEqual((kept_ordinal, parent, pts, time_base),
                         (position, self.kept[position], self.pts[self.kept[position]], MP4_PARENT_BASE))
        self.assertEqual(parent_rows[parent], (parent, parent, pts, time_base))
        tick, size, pixel_sha = pixel_rows[position]
        self.assertEqual(tick * pixel_base, (pts - kept_rows[0][2]) * time_base)
        self.assertEqual((dimensions, size), (MP4_SIZE, MP4_SIZE[0] * MP4_SIZE[1] * 4))

        report_path = cut / REPORT
        report_bytes = report_path.read_bytes()
        report_pin = digest(report_bytes)
        self.assertEqual(report_pin, self.range_record["cuts"][ordinal]["segmentation_sha256"])
        self.assertEqual(manifest["inventory"], f"af://sha256/{report_pin}")
        report = json.loads(report_bytes)
        frame = report["frames"][frame_index]
        source = frame["source"]
        self.assertEqual(source["occurrence"], frame_index)
        self.assertEqual(stamped(report["time_base"]), MP4_CUT_BASE)
        self.assertEqual(source["pts_ticks"] * MP4_CUT_BASE,
                         (pts - kept_rows[self.policy["cuts"][ordinal]["first"]][2]) * time_base)

        png_pin = source["png_sha256"]
        png = cut / "w1/artifacts" / f"{png_pin}.png"
        png_bytes = png.read_bytes()
        self.assertEqual(digest(png_bytes), png_pin)
        width, height, rgb = png_rgb(png_bytes, str(png))
        self.assertEqual((width, height, rgb), (*MP4_SIZE, self.frames[parent]))
        self.assertEqual(bgra_sha256(rgb), pixel_sha)

        sample = manifest["samples"][frame_index]
        self.assertEqual((sample["id"], sample["parent_ordinal"], sample["pts"], stamped(sample["time_base"])),
                         (f"sample-{position}", parent, pts, time_base))
        self.assertEqual(sample["witness"], {"segment": cut.name, "frame": frame_index})
        self.assertEqual({key: witness["occurrence"][key] for key in sample}, sample)
        self.assertEqual(witness["occurrence"]["frame_sha256"], png_pin)
        manifest_ref = {"path": str(manifest_path), "sha256": pin}
        inventory_ref = {"path": str(report_path), "ref": manifest["inventory"], "pointer": f"/frames/{frame_index}"}
        self.assertEqual(witness["manifest"], manifest_ref)
        self.assertEqual(witness["inventory"], inventory_ref)
        self.assertEqual(witness["png"], {"path": str(png), "sha256": png_pin})
        self.assertEqual(witness["screen"], frame["screen"])
        self.assertEqual({key: timeline_row[key] for key in ("id", "parent_ordinal", "pts", "time_base")},
                         {key: sample[key] for key in ("id", "parent_ordinal", "pts", "time_base")})
        self.assertEqual(timeline_row["screen_ref"], {
            "manifest": manifest_ref, "inventory": {**inventory_ref, "pointer": f"/frames/{frame_index}/screen"},
            "screen_id": frame["screen"]["screen_id"], "sha256": digest(canonical(frame["screen"])),
        })
        return sample, pixel_sha

    def test_consecutive_cuts_and_explicit_gap_use_the_same_retained_media(self):
        self.assertEqual(self.receipt["oracle"], {"pair": list(PAIR), **EDGE})
        cuts = self.generate_cuts()
        gap = self.private / "gap"
        gap.mkdir(mode=0o700)
        copytree(self.source, gap / "closed")  # Copy before any GUI output is created.
        for relative in (*CLOCK, *(f"{cut['id']}/{member}" for cut in cuts for member in ("cut.mp4", "w1/refs.json"))):
            self.assertEqual((gap / "closed" / relative).read_bytes(), (self.source / relative).read_bytes())

        path, data, graph = self.publish_arm(cuts)
        timeline = self.assert_lookup(self.lookup("--timeline"), data)
        pair, = timeline["transitions"]
        self.assertEqual(pair, dict(zip(("before", "after"), PAIR, strict=True)))
        edge, = graph["transitions"]
        self.assertEqual({key: edge[key] for key in pair}, pair)
        transition = self.assert_lookup(self.lookup("--transition", *PAIR), data)
        self.assertEqual(transition["transition"], edge)
        self.assertEqual({**{key: edge[key] for key in EDGE if key != "boundary"},
                          "boundary": transition["boundary"]}, EDGE)
        self.assertNotIn("inventory_boundary_sha256", edge["witness"])
        before, before_pixels = self.reopen_endpoint(
            0, 1, 1, timeline["occurrences"][1], transition["witnesses"]["before"],
        )
        after, after_pixels = self.reopen_endpoint(
            1, 0, 2, timeline["occurrences"][2], transition["witnesses"]["after"],
        )
        self.assertEqual(after["prev"], before["id"])
        self.assertEqual(after["pts"] - before["pts"], KEPT_PERIOD)
        self.assertNotEqual(before["state"], after["state"])
        self.assertNotEqual(before_pixels, after_pixels)
        self.assertEqual(path.read_bytes(), data)

        self.private = gap
        self.source, self.bank, self.output = (gap / name for name in ("closed", "bank", "graph"))
        self.state, self.ranges = gap / "privacy.json", gap / "cut-ranges.json"
        gap_path, gap_data, gap_graph = self.publish_arm([cuts[0], {**cuts[1], "gap_before": True}])
        gap_timeline = self.assert_lookup(self.lookup("--timeline"), gap_data)
        self.assertEqual(gap_graph["transitions"], [], "explicit gap emitted a forbidden edge")
        self.assertEqual(gap_timeline["transitions"], [])
        self.assertEqual(gap_timeline["starts_or_gaps"], ["sample-0", PAIR[1]])
        for ordinal, position, index, sample, pixels in (
            (0, 1, 1, before, before_pixels), (1, 2, 0, {**after, "prev": None}, after_pixels),
        ):
            with self.subTest(occurrence=sample["id"]):
                lookup = self.assert_lookup(self.lookup("--occurrence", sample["id"]), gap_data)
                self.assertEqual(self.reopen_endpoint(ordinal, index, position, gap_timeline["occurrences"][position],
                                                     lookup), (sample, pixels))
        self.refused(self.lookup("--transition", *PAIR), "no verified transition for 'sample-1' -> 'sample-2'")
        self.assertEqual(gap_path.read_bytes(), gap_data)
        self.assertEqual(path.read_bytes(), data)

    def test_live_routes_and_selectors_are_parked(self):
        self.assert_live_routes_parked()
        for selector in (("--timeline",), ("--transition", *PAIR), ("--occurrence", PAIR[0])):
            with self.subTest(selector=selector):
                self.refused(self.cli("workflow_graph", *selector, "--live", "--out", self.output),
                             "LIVE_EXECUTION_PARKED", 3)
                self.assertFalse(self.output.exists())

    def test_preserves_accepted_fixture_graph_and_predecessor_pins(self):
        self.assertEqual(self.receipt["predecessor_pins"], PREDECESSOR_PINS)
        self.assertEqual(self.receipt["accepted_fixture_graph_sha256"], ACCEPTED_FIXTURE_SHA256)
        for relative, pin in PREDECESSOR_PINS.items():
            with self.subTest(path=relative):
                self.assertEqual(digest((SURFACE / relative).read_bytes()), pin)
        manifests = [(fixture.FIXTURE / cut / MANIFEST, pin)
                     for cut, pin in zip(fixture.CUTS, fixture.PINS, strict=True)]
        args = {"manifests": manifests, "authority": [], "out": self.scratch / "fixture-graph"}
        self.assertEqual(self.success(self.graph(**args)), fixture.GENUINE)
        path = args["out"] / GRAPH
        data = path.read_bytes()
        self.assertEqual(digest(data), ACCEPTED_FIXTURE_SHA256)
        timeline = self.success(self.graph("--timeline", **args))
        self.assertEqual((timeline["graph_sha256"], timeline["origin"], timeline["visibility"], timeline["action"]),
                         (ACCEPTED_FIXTURE_SHA256, "fixture", "private", "unknown"))
        self.assertIs(timeline["promotion"], False)
        self.assertEqual(path.read_bytes(), data)
