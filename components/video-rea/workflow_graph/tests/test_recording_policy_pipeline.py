# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the private recording pipeline from newly generated media."""

from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
import unittest

from test_private_recording import MASK, POLICY_SCHEMA, RecordingCLI
from test_timeline_annotation import CLOCK, GRAPH, REPORT, SEGMENT_SCHEMA, SURFACE, canonical, digest, png_rgb


SIZE = (96, 64)
PIXEL_COUNT = SIZE[0] * SIZE[1]
TIME_BASE = {"numerator": 1, "denominator": 1000}
START_PTS = 1000
PARENT_PERIOD = 100
KEPT_PERIOD = 2 * PARENT_PERIOD
COLORS = (
    (18, 47, 103), (18, 47, 103), (128, 31, 68),
    (45, 154, 28), (45, 154, 28), (236, 160, 21),
    (36, 42, 193), (36, 42, 193), (190, 91, 143),
)
CUT_RANGES = ((0, 3, False), (3, 6, False), (6, 9, True))
PRIVATE = {"origin": "recording", "visibility": "private", "promotion": False}


def bgra(color):
    red, green, blue = color
    return bytes((blue, green, red, 255)) * PIXEL_COUNT


def parent_pts(parent):
    return START_PTS + parent * PARENT_PERIOD


class RecordingPolicyPipeline(RecordingCLI):
    def ingest_cut(self, clip, w1):
        # Ingest requires the process backend inherited from the scoped runner.
        emitted = subprocess.run(
            [sys.executable, "-B", "-m", "source", clip, "--out", w1, "--keyframe-period", str(KEPT_PERIOD)],
            cwd=SURFACE.parent, text=True, capture_output=True, timeout=30, umask=0o077,
        )
        self.assertEqual(emitted.returncode, 0, emitted.stderr)

    def publish_policy(self, clock_pins, cuts):
        designation = {**PRIVATE, "scope": "owned_synthetic_fixture", "session": "generated-recording",
                       "private_root": str(self.private), "privacy_epoch": 17, "masks": [MASK],
                       "clock": clock_pins, "cuts": cuts}
        designation_path = self.private / "owner-designation.json"
        designation_path.touch(mode=0o600)
        self.state.touch(mode=0o600)
        designation_pin = self.write(designation_path, designation)
        state_pin = self.write(self.state, {"privacy_epoch": designation["privacy_epoch"]})
        controls = self.private / "controls"
        self.assertFalse(controls.exists())
        receipt = self.success(self.cli(
            "workflow_graph.recording_policy", self.source, "--designation", designation_path,
            "--designation-sha256", designation_pin, "--current-state", self.state, "--out", controls,
        ))
        self.policy_path = controls / "recording_policy.json"
        policy_bytes = self.policy_path.read_bytes()
        self.policy = json.loads(policy_bytes)
        self.pin = receipt["recording_policy_sha256"]
        self.assertEqual(self.pin, digest(policy_bytes))
        self.assertEqual(self.policy, {"schema": POLICY_SCHEMA, **designation, "privacy_state": str(self.state)})
        self.assertEqual(receipt, json.loads((controls / "pins.json").read_bytes()))
        self.assertEqual(receipt["designation_sha256"], designation_pin)
        self.assertEqual(receipt["privacy_state_sha256"], state_pin)
        self.assertEqual((controls / "privacy_state.json").read_bytes(), self.state.read_bytes())

    def assert_private(self, record):
        self.assertEqual({key: record[key] for key in PRIVATE}, PRIVATE)
        self.assertIs(record["promotion"], False)

    def assert_live_routes_parked(self):
        absent = self.private / "live-output"
        for module, code in (("workflow_graph.recording_policy", 3), ("segment", 1),
                             ("workflow_graph.compose", 3), ("workflow_graph", 3)):
            with self.subTest(module=module):
                self.refused(self.cli(module, "--live", "--out", absent), "LIVE_EXECUTION_PARKED", code)
                self.assertFalse(absent.exists())


class GeneratedRecordingPipelineTests(RecordingPolicyPipeline):
    def setUp(self):
        super().setUp()
        clock_pins = self.write_owner_clock()
        cuts = self.generate_w1()
        self.publish_policy(clock_pins, cuts)
        for cut in cuts:
            with self.subTest(cut=cut["id"]):
                self.assertFalse((self.source / cut["id"] / REPORT).exists())
        self.assertFalse(self.bank.exists())
        self.assertFalse(self.output.exists())
        self.prepare_bank(audited=True)
        self.graph_receipt = self.success(self.graph())
        self.graph_path = self.output / GRAPH
        self.graph_bytes = self.graph_path.read_bytes()
        self.assertEqual(self.graph_receipt["sha256"], digest(self.graph_bytes))

    def write_owner_clock(self):
        """Pin the source schedule and raw pixels before producing any W1 evidence."""
        parents = "".join(f"{i}\t{i}\t{parent_pts(i)}\t1/1000\n" for i in range(2 * len(COLORS)))
        kept = "".join(f"{i}\t{2 * i}\t{parent_pts(2 * i)}\t1/1000\n" for i in range(len(COLORS)))
        frames = "".join(
            f"0, {2 * i}, {2 * i}, 1, {PIXEL_COUNT * 4}, {digest(bgra(color))}\n"
            for i, color in enumerate(COLORS)
        )
        header = ("#format: frame checksums\n#version: 2\n#hash: SHA256\n#tb 0: 1/10\n"
                  f"#codec_id 0: rawvideo\n#dimensions 0: {SIZE[0]}x{SIZE[1]}\n")
        pins = {}
        for name, rows in (("parent.tsv", parents), ("kept.tsv", kept), ("pixels.framehash", header + frames)):
            data = rows.encode("ascii")
            (self.source / name).write_bytes(data)
            pins[name] = digest(data)
        return pins

    def ffmpeg(self, output, *args, input_bytes=None):
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", *args, "-c:v", "ffv1", "-pix_fmt", "bgra",
             "-fps_mode", "passthrough", "-threads", "1", output],
            input=input_bytes, capture_output=True, timeout=30, umask=0o077,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())

    def generate_w1(self):
        parent = self.private / "parent.mkv"
        # Odd parent frames are present in the clip and deliberately omitted from the kept clock.
        omitted = bgra((73, 211, 178))
        self.ffmpeg(parent, "-f", "rawvideo", "-pixel_format", "bgra", "-video_size", f"{SIZE[0]}x{SIZE[1]}",
                    "-framerate", "10", "-i", "pipe:0", "-vf", "setpts=PTS+10",
                    input_bytes=b"".join(bgra(color) + omitted for color in COLORS))
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=time_base:frame=pts", "-of", "json", parent],
            text=True, capture_output=True, timeout=30,
        )
        clock = self.success(probe)
        self.assertEqual(clock["streams"], [{"time_base": "1/1000"}])
        self.assertEqual([row["pts"] for row in clock["frames"]],
                         [parent_pts(i) for i in range(2 * len(COLORS))])

        cuts = []
        for ordinal, (first, stop, gap) in enumerate(CUT_RANGES):
            name = f"cut-{ordinal}"
            cut = self.source / name
            cut.mkdir(mode=0o700)
            clip = cut / "cut.mkv"
            select = f"select='between(n,{2 * first},{2 * stop - 1})*not(mod(n,2))',setpts=PTS-STARTPTS"
            self.ffmpeg(clip, "-i", parent, "-vf", select)
            w1 = cut / "w1"
            self.ingest_cut(clip, w1)
            cuts.append({"id": name, "first": first, "stop": stop, "gap_before": gap,
                         "clip_sha256": digest(clip.read_bytes()),
                         "refs_sha256": digest((w1 / "refs.json").read_bytes())})
        return cuts

    def assert_visual_witness(self, witness, position, cut_index, frame_index):
        manifest_path, manifest_pin = self.manifests[cut_index]
        self.assertEqual(witness["manifest"], {"path": str(manifest_path), "sha256": manifest_pin})
        inventory = witness["inventory"]
        report_path = manifest_path.parent / REPORT
        self.assertEqual(inventory["path"], str(report_path))
        self.assertEqual(inventory["pointer"], f"/frames/{frame_index}")
        report_bytes = report_path.read_bytes()
        self.assertEqual(inventory["ref"], f"af://sha256/{digest(report_bytes)}")
        report = json.loads(report_bytes)
        frame = report["frames"][frame_index]
        self.assertEqual(frame["source"]["pts_ticks"], frame_index * KEPT_PERIOD)
        self.assertEqual(frame["source"]["png_sha256"], witness["png"]["sha256"])
        self.assertEqual(witness["screen"], frame["screen"])
        self.assertEqual(witness["elements"], frame["elements"])
        png = Path(witness["png"]["path"])
        self.assertEqual(png, manifest_path.parent / "w1/artifacts" / f'{witness["png"]["sha256"]}.png')
        data = png.read_bytes()
        self.assertEqual(digest(data), witness["png"]["sha256"])
        width, height, rgb = png_rgb(data, str(png))
        self.assertEqual((width, height), SIZE)
        self.assertEqual(rgb, bytes(COLORS[position]) * PIXEL_COUNT)
        self.assertEqual(witness["occurrence"]["id"], f"sample-{position}")
        self.assertEqual(witness["occurrence"]["pts"], parent_pts(2 * position))

    def test_reopens_committed_graph_and_both_transition_witnesses(self):
        ranges = json.loads(self.ranges.read_bytes())
        self.assertEqual(ranges["schema"], "rea.workflow_graph.cut_ranges/v1")
        self.assert_private(ranges)
        self.assertEqual(digest(self.ranges.read_bytes()), self.ranges_pin)
        self.assertEqual(json.loads((self.bank / "pins.json").read_bytes())["cut_ranges_sha256"], self.ranges_pin)
        for cut, (path, pin) in zip(ranges["cuts"], self.manifests, strict=True):
            manifest_bytes = path.read_bytes()
            self.assertEqual(digest(manifest_bytes), pin)
            manifest = json.loads(manifest_bytes)
            self.assertEqual(manifest["schema"], SEGMENT_SCHEMA)
            self.assert_private(manifest)
            self.assertEqual(manifest["recording_policy_sha256"], self.pin)
            report = (path.parent / REPORT).read_bytes()
            self.assertEqual(report, (self.source / cut["id"] / REPORT).read_bytes())
            self.assertEqual(digest(report), cut["segmentation_sha256"])
            self.assertEqual(manifest["inventory"], f'af://sha256/{cut["segmentation_sha256"]}')
            self.assert_private(json.loads(report))

        before = self.graph_path.stat()
        self.assertEqual(self.success(self.graph("--self-check")), self.graph_receipt)
        after = self.graph_path.stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)
        graph = json.loads(self.graph_bytes)
        self.assert_profile(graph)
        self.assert_profile(self.graph_receipt)
        self.assertEqual([row["id"] for row in graph["occurrences"]], [f"sample-{i}" for i in range(len(COLORS))])
        for i, row in enumerate(graph["occurrences"]):
            self.assertEqual((row["parent_ordinal"], row["pts"], row["time_base"]),
                             (2 * i, parent_pts(2 * i), TIME_BASE))
        first, repeat = graph["occurrences"][:2]
        for key in ("state", "frame_sha256"):
            self.assertEqual(first[key], repeat[key])
        self.assertNotEqual(first["witness"], repeat["witness"])
        self.assertEqual(repeat["prev"], first["id"])

        selected = self.success(self.graph("--transition", "sample-2", "sample-3"))
        self.assert_profile(selected)
        self.assertEqual(selected["graph_sha256"], self.graph_receipt["sha256"])
        self.assertEqual(selected["transition"]["scope"], "between_cuts")
        self.assert_visual_witness(selected["witnesses"]["before"], 2, 0, 2)
        self.assert_visual_witness(selected["witnesses"]["after"], 3, 1, 0)

        self.assertEqual(graph["starts_or_gaps"], ["sample-0", "sample-6"])
        self.assertIsNone(graph["occurrences"][6]["prev"])
        self.assertNotEqual(graph["occurrences"][5]["state"], graph["occurrences"][6]["state"])
        self.assertEqual(graph["occurrences"][6]["pts"] - graph["occurrences"][5]["pts"], KEPT_PERIOD)
        self.assertNotIn(("sample-5", "sample-6"), {(row["before"], row["after"]) for row in graph["transitions"]})
        self.refused(self.graph("--transition", "sample-5", "sample-6"),
                     "no verified transition for 'sample-5' -> 'sample-6'")

    def test_refuses_repinned_pts_shift_on_an_equal_pixel_occurrence(self):
        path, old_pin = self.manifests[0]
        manifest_bytes = path.read_bytes()
        self.assertEqual(digest(manifest_bytes), old_pin)
        manifest = json.loads(manifest_bytes)
        report_bytes = (path.parent / REPORT).read_bytes()
        first, repeat = json.loads(report_bytes)["frames"][:2]
        png_pin = first["source"]["png_sha256"]
        self.assertEqual(png_pin, repeat["source"]["png_sha256"])
        png = path.parent / "w1/artifacts" / f"{png_pin}.png"
        self.assertEqual(digest(png.read_bytes()), png_pin)

        shifted = deepcopy(manifest)
        shifted["samples"][1]["pts"] += 1
        shifted_pin = self.write(path, shifted)
        self.assertNotEqual(shifted_pin, old_pin)
        try:
            result = self.graph("--self-check", manifests=[(path, shifted_pin), *self.manifests[1:]])
            reason = "original PTS or retained ordinal mismatch"
            self.refused(result, reason)
            self.assertEqual(result.stderr, f"workflow graph refused: {reason}\n")
            self.assertEqual((path.parent / REPORT).read_bytes(), report_bytes)
            self.assertEqual(digest(png.read_bytes()), png_pin)
            self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)
        finally:
            path.write_bytes(manifest_bytes)
        self.assertEqual(self.success(self.graph("--self-check")), self.graph_receipt)

    def test_live_routes_refuse_before_reading_or_publishing(self):
        self.assert_live_routes_parked()


MP4_SIZE = (320, 200)
MP4_CUTS = ((0, 3, False), (3, 5, True))
MP4_PARENT_BASE, MP4_CUT_BASE = Fraction(1, 1000), Fraction(1, 2000)
HOME_BUTTON = (24, 50, 38, 30)
SETTINGS_PANEL = (112, 66, 178, 115)
AFTER_GAP_PANEL = (32, 96, 152, 72)
NO_OCR = "ocr_disabled_private_recording"
MP4_UNIT = "MP4_RECORDED_TRANSITION_B20"
ACCEPTED_RESULT_SHA256 = "6dc9aa99faeac3f922f5a66819878cd24ed30265d40589e49e02b59c291ca60c"
B20_RESULT_SHA256 = "ebbde87408f5a88112b91739f6ff95061a54f4463b19887a47e5a1df47b8c81d"
CARET = (39, 61, 2, 6)
# Parent decode ordinal, parent PTS, and cut PTS in their respective time bases.
CARET_SCHEDULE = ((0, 1000, 0), (2, 1200, 400), (4, 1400, 800))


def paint_rgb(raster, box, color):
    x, y, width, height = box
    for row in range(y, y + height):
        start = (row * MP4_SIZE[0] + x) * 3
        raster[start:start + width * 3] = bytes(color) * width


def mp4_screen(box, color):
    raster = bytearray(bytes((230, 238, 243)) * (MP4_SIZE[0] * MP4_SIZE[1]))
    paint_rgb(raster, MASK, (23, 17, 46))
    paint_rgb(raster, box, color)
    return bytes(raster)


def bgra_sha256(rgb):
    bgra_bytes = bytearray(b"\xff" * (len(rgb) // 3 * 4))
    bgra_bytes[0::4] = rgb[2::3]
    bgra_bytes[1::4] = rgb[1::3]
    bgra_bytes[2::4] = rgb[0::3]
    return digest(bgra_bytes)


class MP4RecordingPipeline(RecordingPolicyPipeline):
    def media(self, binary, *args, input_bytes=None):
        result = subprocess.run([binary, *args], input=input_bytes, capture_output=True, timeout=30, umask=0o077)
        self.assertEqual(result.returncode, 0, f"{binary}: {result.stderr.decode(errors='replace')}")
        return result.stdout

    def encode_mp4(self, output, base, *args, input_bytes=None):
        self.media(
            "/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1", *args,
            "-map", "0:v:0", "-c:v", "libx264rgb", "-pix_fmt", "rgb24", "-qp", "0",
            "-g", "1", "-bf", "0", "-fps_mode", "passthrough", "-threads", "1",
            "-enc_time_base", str(base), "-video_track_timescale", str(base.denominator),
            "-f", "mp4", output, input_bytes=input_bytes,
        )

    def read_mp4(self, path, expected_base, expected_pts):
        probe = json.loads(self.media(
            "/usr/bin/ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
            "format=format_name:stream=codec_name,time_base,width,height:frame=key_frame,pict_type,pts",
            "-of", "json", path,
        ))
        self.assertIn("mp4", probe["format"]["format_name"].split(","))
        stream, = probe["streams"]
        self.assertEqual(stream["codec_name"], "h264")
        self.assertEqual((stream["width"], stream["height"]), MP4_SIZE)
        base = Fraction(stream["time_base"])
        self.assertEqual(base, expected_base)
        pts = tuple(frame["pts"] for frame in probe["frames"])
        self.assertTrue(all(type(tick) is int for tick in pts))
        self.assertEqual(pts, expected_pts)
        self.assertTrue(all(f["key_frame"] == 1 and f["pict_type"] == "I" for f in probe["frames"]))
        raw = self.media(
            "/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:v:0",
            "-filter_threads", "1", "-vf", "sws_flags=bicubic;format=rgb24",
            "-fps_mode", "passthrough", "-threads", "1", "-c:v", "rawvideo", "-f", "rawvideo", "pipe:1",
        )
        stride = MP4_SIZE[0] * MP4_SIZE[1] * 3
        self.assertEqual(len(raw), len(pts) * stride)
        frames = tuple(raw[offset:offset + stride] for offset in range(0, len(raw), stride))
        return base, pts, frames

    def write_mp4_clock(self, base, pts, frames, kept):
        parents = "".join(f"{i}\t{i}\t{tick}\t{base}\n" for i, tick in enumerate(pts))
        retained = "".join(f"{i}\t{ordinal}\t{pts[ordinal]}\t{base}\n" for i, ordinal in enumerate(kept))
        header = (f"#format: frame checksums\n#version: 2\n#hash: SHA256\n#tb 0: {base}\n"
                  f"#codec_id 0: rawvideo\n#dimensions 0: {MP4_SIZE[0]}x{MP4_SIZE[1]}\n")
        rows = []
        for ordinal in kept:
            tick = pts[ordinal] - pts[kept[0]]
            size = MP4_SIZE[0] * MP4_SIZE[1] * 4
            rows.append(f"0, {tick}, {tick}, {KEPT_PERIOD}, {size}, {bgra_sha256(frames[ordinal])}\n")
        pins = {}
        for name, content in zip(CLOCK, (parents, retained, header + "".join(rows)), strict=True):
            data = content.encode("ascii")
            (self.source / name).write_bytes(data)
            pins[name] = digest(data)
        return pins

    def assert_endpoint(self, witness, row, report, report_ref, frame_index, local_pts, rgb, box):
        manifest, pin = self.manifests[0]
        self.assertEqual(witness["manifest"], {"path": str(manifest), "sha256": pin})
        self.assertEqual(digest(manifest.read_bytes()), pin)
        self.assertEqual(witness["occurrence"], row)
        self.assertEqual(witness["inventory"], {
            "path": str(manifest.parent / REPORT), "ref": report_ref, "pointer": f"/frames/{frame_index}",
        })
        frame = report["frames"][frame_index]
        source = frame["source"]
        self.assertEqual(source["occurrence"], frame_index)
        self.assertEqual(source["pts_ticks"], local_pts)
        self.assertEqual(source["provenance"]["pts_ms"], frame_index * KEPT_PERIOD)
        png_sha = source["png_sha256"]
        png = manifest.parent / "w1/artifacts" / f"{png_sha}.png"
        self.assertEqual(witness["png"], {"path": str(png), "sha256": png_sha})
        self.assertEqual(row["frame_sha256"], png_sha)
        png_bytes = png.read_bytes()
        self.assertEqual(digest(png_bytes), png_sha)
        self.assertEqual(png_rgb(png_bytes, str(png)), (*MP4_SIZE, rgb))
        masked = bytearray(rgb)
        paint_rgb(masked, MASK, (0, 0, 0))
        self.assertEqual(frame["masked_rgb_sha256"], digest(masked))
        for key in ("screen", "elements", "surfaces"):
            self.assertEqual(witness[key], frame[key])
        self.assertEqual(witness["ocr_reason"], NO_OCR)
        self.assertIn(NO_OCR, witness["screen"]["degraded_reasons"])
        # A detected region must match the independent rectangle, allowing its one-pixel outline.
        x, y, width, height = box
        expected = (x, y, x + width, y + height)
        regions = []
        for element in witness["elements"]:
            self.assertIsNone(element["record"]["text"])
            ex, ey, ew, eh = element["record"]["bbox"]
            actual = (ex, ey, ex + ew, ey + eh)
            if all(abs(a - b) <= 1 for a, b in zip(actual, expected, strict=True)):
                regions.append(element)
        self.assertTrue(regions, f"missing geometry {box}: {witness['elements']}")
        for element in regions:
            self.assertEqual(element["ocr_reason"], NO_OCR)
        return source


class MP4RecordedTransitionTests(MP4RecordingPipeline):
    def test_mp4_recording_reopens_native_boundary_and_refuses_false_occurrences(self):
        # Freeze the shape change, exact repeat and declared gap independently of segmentation.
        for x, _, width, _ in (HOME_BUTTON, SETTINGS_PANEL):
            self.assertLessEqual(MASK[0] + MASK[2], x)
            self.assertLessEqual(x + width, MP4_SIZE[0])
        home = mp4_screen(HOME_BUTTON, (32, 60, 91))
        settings = mp4_screen(SETTINGS_PANEL, (21, 87, 119))
        after_gap = mp4_screen(AFTER_GAP_PANEL, (86, 39, 62))
        retained = (home, home, settings, after_gap, after_gap)
        omitted = bytes((73, 211, 178)) * (MP4_SIZE[0] * MP4_SIZE[1])
        authored = tuple(frame for rgb in retained for frame in (rgb, omitted))
        kept = tuple(range(0, len(authored), 2))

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
        clock_pins = self.write_mp4_clock(base, pts, frames, kept)

        cuts = []
        cut_ticks = []
        for index, (first, stop, gap) in enumerate(MP4_CUTS):
            name = f"cut-{index}"
            cut = self.source / name
            cut.mkdir(mode=0o700)
            clip = cut / "cut.mp4"
            select = f"select='between(n,{kept[first]},{kept[stop - 1]})*not(mod(n,2))',setpts=PTS-STARTPTS"
            self.encode_mp4(clip, MP4_CUT_BASE, "-i", parent, "-vf", select)
            expected_pts = tuple(i * KEPT_PERIOD * 2 for i in range(stop - first))
            cut_base, local_pts, cut_frames = self.read_mp4(clip, MP4_CUT_BASE, expected_pts)
            selected_parents = kept[first:stop]
            self.assertEqual(cut_frames, tuple(frames[i] for i in selected_parents))
            self.assertEqual(tuple(tick * cut_base for tick in local_pts),
                             tuple((pts[i] - pts[kept[first]]) * base for i in selected_parents))
            cut_ticks.append(local_pts)
            self.ingest_cut(clip, cut / "w1")
            cuts.append({"id": name, "first": first, "stop": stop, "gap_before": gap,
                         "clip_sha256": digest(clip.read_bytes()),
                         "refs_sha256": digest((cut / "w1/refs.json").read_bytes())})
        self.publish_policy(clock_pins, cuts)
        self.prepare_bank(audited=True)
        receipt = self.success(self.graph(audited=True))
        self.assert_profile(receipt)
        graph_path = self.output / GRAPH
        graph_bytes = graph_path.read_bytes()
        self.assertEqual(receipt["sha256"], digest(graph_bytes))
        self.assertEqual(self.success(self.graph("--self-check", audited=True)), receipt)
        graph = json.loads(graph_bytes)
        self.assert_profile(graph)
        rows = graph["occurrences"]
        self.assertEqual([(row["id"], row["parent_ordinal"], row["pts"], row["time_base"]) for row in rows],
                         [(f"sample-{i}", ordinal, pts[ordinal], TIME_BASE) for i, ordinal in enumerate(kept)])
        first, repeat, changed, gap_start, _ = rows
        self.assertEqual((first["state"], first["frame_sha256"]), (repeat["state"], repeat["frame_sha256"]))
        self.assertNotEqual(first["witness"], repeat["witness"])
        self.assertEqual(repeat["prev"], first["id"])
        self.assertEqual(graph["starts_or_gaps"], [first["id"], gap_start["id"]])
        self.assertIsNone(gap_start["prev"])
        self.assertNotEqual(changed["state"], gap_start["state"])
        self.assertEqual(gap_start["pts"] - changed["pts"], KEPT_PERIOD)
        self.assertEqual([(edge["before"], edge["after"]) for edge in graph["transitions"]],
                         [("sample-1", "sample-2")])

        # Each lookup launches a fresh process and reopens the published graph and its carriers.
        result = self.success(self.graph("--transition", "sample-1", "sample-2", audited=True))
        self.assert_profile(result)
        self.assertEqual(result["graph_sha256"], receipt["sha256"])
        self.assertEqual(result["action"], "unknown")
        edge = result["transition"]
        self.assertEqual(edge, graph["transitions"][0])
        self.assertEqual((edge["scope"], edge["kind"], edge["action"]),
                         ("within_cut", "inventory_boundary", "unknown"))
        for name, pin in clock_pins.items():
            self.assertEqual(digest((self.bank / name).read_bytes()), pin)
        manifest, manifest_pin = self.manifests[0]
        manifest_bytes = manifest.read_bytes()
        self.assertEqual(digest(manifest_bytes), manifest_pin)
        segment_record = json.loads(manifest_bytes)
        self.assert_private(segment_record)
        self.assertEqual(segment_record["schema"], SEGMENT_SCHEMA)
        self.assertEqual(segment_record["clock"], clock_pins)
        self.assertEqual(segment_record["recording_policy_sha256"], self.pin)
        report_path = manifest.parent / REPORT
        report_bytes = report_path.read_bytes()
        self.assertEqual(report_bytes, (self.source / cuts[0]["id"] / REPORT).read_bytes())
        report_pin = digest(report_bytes)
        self.assertEqual(report_pin, self.range_record["cuts"][0]["segmentation_sha256"])
        report_ref = f"af://sha256/{report_pin}"
        self.assertEqual(segment_record["inventory"], report_ref)
        report = json.loads(report_bytes)
        self.assert_private(report)
        self.assertEqual(report["recording_policy_sha256"], self.pin)
        self.assertEqual(report["time_base"], {"numerator": 1, "denominator": 2000})
        self.assertEqual(report["ocr"], {"engine": None, "reason": NO_OCR, "reads": 0, "cache_hits": 0, "timeouts": 0})
        self.assertNotEqual(report["frames"][1]["screen"]["screen_id"], report["frames"][2]["screen"]["screen_id"])
        native, = report["boundaries"]
        boundary_pin = digest(canonical(native))
        self.assertEqual(edge["witness"]["inventory_boundary_sha256"], boundary_pin)
        self.assertEqual(result["boundary"], {
            "path": str(report_path), "pointer": "/boundaries/0", "sha256": boundary_pin, "record": native,
        })
        self.assertIsNone(native["transition"]["trigger"])
        self.assertEqual(native["transition"]["action_refs"], [])
        for side, index, box in (("before", 1, HOME_BUTTON), ("after", 2, SETTINGS_PANEL)):
            with self.subTest(endpoint=side):
                source = self.assert_endpoint(result["witnesses"][side], rows[index], report, report_ref,
                                              index, cut_ticks[0][index], retained[index], box)
                self.assertEqual(native[side], source)
                self.assertEqual(native["transition"][side], source["provenance"])

        with self.subTest(contrast="shifted PTS on equal pixels"):
            shifted = deepcopy(segment_record)
            shifted["samples"][1]["pts"] += 1
            shifted_pin = self.write(manifest, shifted)
            self.assertNotEqual(shifted_pin, manifest_pin)
            try:
                refusal = self.graph("--transition", "sample-1", "sample-2",
                                     manifests=[(manifest, shifted_pin), *self.manifests[1:]], audited=True)
                self.refused(refusal, "original PTS or retained ordinal mismatch")
                self.assertEqual(refusal.stderr, "workflow graph refused: original PTS or retained ordinal mismatch\n")
                self.assertEqual(report_path.read_bytes(), report_bytes)
            finally:
                manifest.write_bytes(manifest_bytes)
        with self.subTest(contrast="cross-gap selection"):
            self.refused(self.graph("--transition", "sample-2", "sample-3", audited=True),
                         "no verified transition for 'sample-2' -> 'sample-3'")
        self.assertEqual(self.success(self.graph("--self-check", audited=True)), receipt)
        self.assertEqual(graph_path.read_bytes(), graph_bytes)
        self.assert_live_routes_parked()


class MP4CaretTimelineTests(MP4RecordingPipeline):
    def setUp(self):
        super().setUp()
        self.ordinals, self.parent_ticks, self.cut_ticks = zip(*CARET_SCHEDULE, strict=True)
        panel = mp4_screen(HOME_BUTTON, (60, 60, 60))
        blink = bytearray(panel)
        paint_rgb(blink, CARET, (245, 245, 245))
        self.retained = (panel, bytes(blink), mp4_screen(SETTINGS_PANEL, (21, 87, 119)))
        omitted = bytes((73, 211, 178)) * (MP4_SIZE[0] * MP4_SIZE[1])
        authored = tuple(frame for rgb in self.retained for frame in (rgb, omitted))

        parent = self.private / "caret-parent.mp4"
        self.encode_mp4(
            parent, MP4_PARENT_BASE, "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size",
            f"{MP4_SIZE[0]}x{MP4_SIZE[1]}", "-framerate", "10", "-i", "pipe:0",
            "-vf", "setpts=PTS+10", input_bytes=b"".join(authored),
        )
        base, pts, decoded = self.read_mp4(
            parent, MP4_PARENT_BASE, tuple(parent_pts(i) for i in range(len(authored))),
        )
        self.assertEqual(decoded, authored)
        self.assertEqual(tuple(pts[i] for i in self.ordinals), self.parent_ticks)
        self.clock_pins = self.write_mp4_clock(base, pts, authored, self.ordinals)

        cut = self.source / "cut-0"
        cut.mkdir(mode=0o700)
        clip = cut / "cut.mp4"
        self.encode_mp4(clip, MP4_CUT_BASE, "-i", parent, "-vf", "select='not(mod(n,2))',setpts=PTS-STARTPTS")
        cut_base, local_pts, self.cut_pixels = self.read_mp4(clip, MP4_CUT_BASE, self.cut_ticks)
        self.assertEqual(self.cut_pixels, self.retained)
        self.assertEqual(tuple(i * cut_base for i in local_pts),
                         tuple((pts[i] - pts[0]) * base for i in self.ordinals))
        self.ingest_cut(clip, cut / "w1")
        self.publish_policy(self.clock_pins, [{
            "id": cut.name, "first": 0, "stop": len(self.retained), "gap_before": False,
            "clip_sha256": digest(clip.read_bytes()), "refs_sha256": digest((cut / "w1/refs.json").read_bytes()),
        }])
        self.prepare_bank(audited=True)
        self.receipt = self.success(self.graph())
        ((self.manifest, self.manifest_pin),) = self.manifests
        self.report_path = self.manifest.parent / REPORT

    def test_caret_and_panel_change_have_distinct_ordered_witnesses(self):
        x, y, width, height = CARET
        self.assertEqual((width, height), (2, 6))
        mask_x, _, mask_width, _ = MASK
        self.assertGreaterEqual(x, mask_x + mask_width)
        before, blink, _ = self.cut_pixels
        changed = [i for i in range(0, len(before), 3) if before[i:i + 3] != blink[i:i + 3]]
        self.assertEqual(changed, [(row * MP4_SIZE[0] + col) * 3
                                   for row in range(y, y + height) for col in range(x, x + width)])
        for i in changed:
            # Both colors are neutral gray, so their RGB channel value is their luma.
            self.assertEqual(before[i:i + 3], bytes((60, 60, 60)))
            self.assertEqual(blink[i:i + 3], bytes((245, 245, 245)))
            self.assertGreater(blink[i] - before[i], 23)

        for name, sha256 in self.clock_pins.items():
            self.assertEqual(digest((self.bank / name).read_bytes()), sha256)
        kept = (self.bank / "kept.tsv").read_text(encoding="ascii").splitlines()
        self.assertEqual([row.split() for row in kept],
                         [[str(i), str(parent), str(pts), "1/1000"]
                          for i, (parent, pts, _) in enumerate(CARET_SCHEDULE)])
        framehash = (self.bank / "pixels.framehash").read_text(encoding="ascii").splitlines()
        self.assertIn("#tb 0: 1/1000", framehash)
        self.assertEqual(
            [[value.strip() for value in row.split(",")] for row in framehash if not row.startswith("#")],
            [["0", str(pts - self.parent_ticks[0]), str(pts - self.parent_ticks[0]), str(KEPT_PERIOD),
              str(MP4_SIZE[0] * MP4_SIZE[1] * 4), bgra_sha256(rgb)]
             for pts, rgb in zip(self.parent_ticks, self.retained, strict=True)],
        )

        segment_bytes = self.manifest.read_bytes()
        self.assertEqual(digest(segment_bytes), self.manifest_pin)
        segment = json.loads(segment_bytes)
        self.assert_private(segment)
        self.assertEqual(segment["schema"], SEGMENT_SCHEMA)
        self.assertEqual(segment["clock"], self.clock_pins)
        self.assertEqual(segment["recording_policy_sha256"], self.pin)
        report_bytes = self.report_path.read_bytes()
        self.assertEqual(report_bytes, (self.source / "cut-0" / REPORT).read_bytes())
        report_pin = digest(report_bytes)
        self.assertEqual(report_pin, self.range_record["cuts"][0]["segmentation_sha256"])
        report_ref = f"af://sha256/{report_pin}"
        self.assertEqual(segment["inventory"], report_ref)
        report = json.loads(report_bytes)
        self.assert_private(report)
        self.assertEqual(report["schema"], "rea.segmentation/v1")
        self.assertEqual(report["recording_policy_sha256"], self.pin)
        self.assertEqual(report["time_base"], {"numerator": 1, "denominator": 2000})
        self.assertEqual(report["ocr"], {"engine": None, "reason": NO_OCR, "reads": 0, "cache_hits": 0, "timeouts": 0})
        first, caret, panel = report["frames"]
        self.assertEqual([row["screen"]["screen_id"] for row in (first, caret, panel)],
                         ["segment-0", "segment-0", "segment-1"])
        self.assertEqual(caret["change"]["changed_pixels"], len(changed))
        self.assertIs(caret["change"]["boundary"], False)
        self.assertIs(panel["change"]["boundary"], True)
        native, = report["boundaries"]
        self.assertEqual((native["before"], native["after"]), (caret["source"], panel["source"]))
        self.assertIsNone(native["transition"]["trigger"])
        self.assertEqual(native["transition"]["action_refs"], [])
        boundary_pin = digest(canonical(native))

        graph_bytes = (self.output / GRAPH).read_bytes()
        graph = json.loads(graph_bytes)
        self.assert_profile(self.receipt)
        self.assert_profile(graph)
        self.assertEqual(self.receipt["sha256"], digest(graph_bytes))
        self.assertEqual(self.success(self.graph("--self-check")), self.receipt)
        rows = graph["occurrences"]
        ids = ("sample-0", "sample-1", "sample-2")
        self.assertEqual([row["id"] for row in rows], list(ids))
        self.assertEqual([row["prev"] for row in rows], [None, *ids[:2]])
        self.assertEqual(graph["starts_or_gaps"], [ids[0]])
        for i, (row, sample) in enumerate(zip(rows, segment["samples"], strict=True)):
            self.assertEqual({key: row[key] for key in sample}, sample)
            self.assertEqual((row["parent_ordinal"], row["pts"], row["time_base"]),
                             (self.ordinals[i], self.parent_ticks[i], TIME_BASE))

        edges = graph["transitions"]
        pairs = list(zip(ids[:-1], ids[1:], strict=True))
        self.assertEqual([(edge["before"], edge["after"]) for edge in edges], pairs)
        self.assertEqual([edge["kind"] for edge in edges], ["visual_change", "inventory_boundary"])
        self.assertNotIn("inventory_boundary_sha256", edges[0]["witness"])
        self.assertEqual(edges[1]["witness"]["inventory_boundary_sha256"], boundary_pin)
        witnesses = {}
        for i, (edge, pair) in enumerate(zip(edges, pairs, strict=True)):
            with self.subTest(edge=pair):
                lookup = self.success(self.graph("--transition", *pair))
                self.assert_profile(lookup)
                self.assertEqual((lookup["graph_sha256"], lookup["action"]), (self.receipt["sha256"], "unknown"))
                self.assertEqual(lookup["transition"], edge)
                self.assertEqual((edge["scope"], edge["action"]), ("within_cut", "unknown"))
                expected_boundary = None if i == 0 else {
                    "path": str(self.report_path), "pointer": "/boundaries/0", "sha256": boundary_pin, "record": native,
                }
                self.assertEqual(lookup["boundary"], expected_boundary)
                for side, j in (("before", i), ("after", i + 1)):
                    witness = lookup["witnesses"][side]
                    self.assertEqual(edge["witness"][side], rows[j]["witness"])
                    self.assertEqual(edge["witness"][f"{side}_sha256"], rows[j]["frame_sha256"])
                    box = SETTINGS_PANEL if j == 2 else HOME_BUTTON
                    source = self.assert_endpoint(witness, rows[j], report, report_ref, j, self.cut_ticks[j],
                                                  self.retained[j], box)
                    if expected_boundary is not None:
                        self.assertEqual(native["transition"][side], source["provenance"])
                    self.assertEqual(witnesses.setdefault(j, witness), witness)

        timeline = self.success(self.graph("--timeline"))
        self.assert_profile(timeline)
        self.assertEqual((timeline["graph_sha256"], timeline["action"]), (self.receipt["sha256"], "unknown"))
        self.assertEqual(timeline["starts_or_gaps"], [ids[0]])
        self.assertEqual(timeline["transitions"], [{"before": before, "after": after} for before, after in pairs])
        for i, (row, entry) in enumerate(zip(rows, timeline["occurrences"], strict=True)):
            frame = report["frames"][i]
            self.assertEqual(entry, {
                **{key: row[key] for key in ("id", "session", "epoch", "parent_ordinal", "pts", "time_base")},
                "screen_ref": {"screen_id": frame["screen"]["screen_id"], "sha256": digest(canonical(frame["screen"])),
                               "manifest": {"path": str(self.manifest), "sha256": self.manifest_pin},
                               "inventory": {"path": str(self.report_path), "ref": report_ref,
                                             "pointer": f"/frames/{i}/screen"}},
            })
            occurrence = self.success(self.graph("--occurrence", ids[i]))
            self.assert_profile(occurrence)
            self.assertEqual((occurrence["graph_sha256"], occurrence["action"]), (self.receipt["sha256"], "unknown"))
            witness = witnesses[i]
            self.assertEqual({key: occurrence[key] for key in witness}, witness)
        self.assert_live_routes_parked()

    def test_deleted_caret_refuses_compose_and_graph_with_original_parent_clock(self):
        source = copytree(self.source, self.private / "omitted-source")
        bank = copytree(self.bank, self.private / "omitted-bank")
        first, _, last = (self.bank / "kept.tsv").read_text(encoding="ascii").splitlines()
        _, parent, pts, base = last.split()
        kept = f"{first}\n1\t{parent}\t{pts}\t{base}\n".encode("ascii")
        for root in (source, bank):
            (root / "kept.tsv").write_bytes(kept)
            for name in ("parent.tsv", "pixels.framehash"):
                self.assertEqual(digest((root / name).read_bytes()), self.clock_pins[name])

        # Re-pin the shortened table so both readers reach the independent framehash check.
        clock = {**self.clock_pins, "kept.tsv": digest(kept)}
        policy_path = self.private / "omitted-policy.json"
        policy_path.touch(mode=0o600)
        policy_pin = self.write(policy_path, {**self.policy, "clock": clock})
        authority = ["--recording-policy", policy_path, "--policy-sha256", policy_pin, "--privacy-state", self.state]
        ranges = self.private / "omitted-ranges.json"
        ranges_pin = self.write(ranges, {**self.range_record, "clock": clock, "recording_policy_sha256": policy_pin})
        manifest = bank / self.manifest.relative_to(self.bank)
        segment = json.loads(manifest.read_bytes())
        del segment["samples"][1]
        segment["samples"][1]["prev"] = "sample-0"
        manifest_pin = self.write(manifest, {**segment, "clock": clock, "recording_policy_sha256": policy_pin})

        reason = "retained pixel and clock counts disagree"
        composed = self.private / "omitted-composition"
        result = self.cli("workflow_graph.compose", source, "--cut-ranges", ranges, "--pin", ranges_pin,
                          "--out", composed, *authority)
        self.refused(result, reason)
        self.assertEqual(result.stderr, f"workflow graph compose refused: {reason}\n")
        self.assertFalse(composed.exists())
        output = self.private / "omitted-graph"
        result = self.graph(authority=authority, manifests=[(manifest, manifest_pin)], out=output)
        self.refused(result, reason)
        self.assertEqual(result.stderr, f"workflow graph refused: {reason}\n")
        self.assertFalse(output.exists())
        self.assertEqual(self.success(self.graph("--self-check")), self.receipt)

    def test_resealed_boundary_omission_refuses_no_ocr_replay(self):
        bank = copytree(self.bank, self.private / "boundaryless-bank")
        manifest = bank / self.manifest.relative_to(self.bank)
        path = bank / self.report_path.relative_to(self.bank)
        report = json.loads(path.read_bytes())
        native, = report["boundaries"]
        self.assertEqual(native["after"], report["frames"][2]["source"])
        self.assertIs(report["frames"][2]["change"]["boundary"], True)
        report_pin = self.write(path, {**report, "boundaries": []})
        segment = json.loads(manifest.read_bytes())
        manifest_pin = self.write(manifest, {**segment, "inventory": f"af://sha256/{report_pin}"})
        output = self.private / "boundaryless-graph"
        result = self.graph(manifests=[(manifest, manifest_pin)], out=output)
        reason = "recording report disagrees with no-OCR replay"
        self.refused(result, reason)
        self.assertEqual(result.stderr, f"workflow graph refused: {reason}\n")
        self.assertFalse(output.exists())
        self.assertEqual(self.success(self.graph("--self-check")), self.receipt)


class MP4ReceiptTests(unittest.TestCase):
    @staticmethod
    def encoded(record):
        return (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    def document(self):
        data = (SURFACE / "UNIT_RESULT.json").read_bytes()
        document = json.loads(data)
        self.assertEqual(self.encoded(document), data)
        return document

    def test_receipt_preserves_accepted_b20_bytes(self):
        data = (SURFACE / "UNIT_RESULT.json").read_bytes()
        self.assertEqual(digest(data), B20_RESULT_SHA256)

    def test_receipt_preserves_full_accepted_result(self):
        document = self.document()
        receipt = document["successor_receipts"].pop(MP4_UNIT)
        self.assertEqual(receipt["unit"], MP4_UNIT)
        self.assertEqual(digest(self.encoded(document)), ACCEPTED_RESULT_SHA256)
