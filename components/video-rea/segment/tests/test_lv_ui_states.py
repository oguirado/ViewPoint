# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from segment.__main__ import LocalSink, main
from segment.geometry import Detection
from segment.inputs import DirectoryInputs, FIXTURE_SCOPE, MANIFEST, locator
from segment.provider import REPORT, element, reopen_fixture, segment
from source.ingest import ingest_timeline_files
from source.records import canonical, digest


VIEWPORT = (320, 200)
TIMES = (10, 20, 30, 40, 50, 60, 70, 70, 100, 110)
MASK = (200, 4, 100, 40)
HOME_BUTTON = (24, 50, 38, 30)
SETTINGS_PANEL = (112, 66, 178, 115)


def rectangle(image, box, fill):
    x, y, width, height = box
    ImageDraw.Draw(image).rectangle((x, y, x + width - 1, y + height - 1), fill=fill)


def fixture_frames():
    home = Image.new("RGB", VIEWPORT, (230, 238, 243))
    rectangle(home, HOME_BUTTON, (32, 60, 91))
    caret, masked, pointer_a, pointer_b, settings = (home.copy() for _ in range(5))
    rectangle(caret, (96, 85, 1, 18), (16, 24, 31))
    rectangle(masked, MASK, (23, 17, 46))
    ImageDraw.Draw(masked).text((217, 14), "MASKED TEXT", fill="white")
    for image, (x, y) in ((pointer_a, (100, 34)), (pointer_b, (77, 88))):
        ImageDraw.Draw(image).polygon(((x, y), (x + 1, y + 15), (x + 5, y + 10), (x + 9, y + 10)),
                                     fill=(254, 254, 252), outline=(16, 24, 31))
    rectangle(settings, SETTINGS_PANEL, (21, 87, 119))
    return home, caret, home, masked, pointer_a, pointer_b, settings, settings, settings, settings


def fixture_recording(root, images):
    frames, events = [], []
    identity = {"capsule_id": "synthetic-ui", "incarnation": "fixture"}
    for index, (frame, time_ms) in enumerate(zip(images, TIMES, strict=True)):
        stamp = time_ms * 1_000_000
        path = root / f"frame-{index}.png"
        frame.save(path, format="PNG")
        frames.append(path)
        events.append({
            **identity, "mono_ns": stamp, "source": "cdp", "op": "observe",
            "frame": {"width": VIEWPORT[0], "height": VIEWPORT[1], "frame_kind": "cdp_png",
                      "captured_mono_ns": stamp, "frame_sha256": digest(path.read_bytes()),
                      "ram_ref": "ram:fixture", "witness": {"cdp_target_id": "fixture",
                                                            "ax_sha256": "0" * 64}},
        })
    events[8:8] = [
        {**identity, "mono_ns": tick * 1_000_000, "source": "channel", "gap": True,
         "op": f"privacy_gap_{edge}"}
        for tick, edge in ((80, "start"), (100, "end"))
    ]
    timeline = root / "timeline.json"
    data = canonical({"schema": "rec.timeline/v1", "events": events})
    timeline.write_bytes(data)
    return ingest_timeline_files(timeline, root / "admitted", expected_sha256=digest(data),
                                 files=frames, mode="off")


class UIStateFixtureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.use_recording(self.root, fixture_frames(), MASK)

    def use_recording(self, directory, images, mask):
        directory.mkdir(exist_ok=True)
        self.recording = fixture_recording(directory, images)
        self.inputs = DirectoryInputs(self.recording / MANIFEST)
        self.missing_tessdata = self.root / "no-tessdata"
        self.scope = {"origin": "fixture", "visibility": "private", "promotion": False,
                      "refs_sha256": digest(self.inputs.read("refs.json")), "masks": [list(mask)]}
        self.pin = self.seal_scope()

    def seal_scope(self):
        data = canonical(self.scope)
        (self.recording / FIXTURE_SCOPE).write_bytes(data)
        return digest(data)

    def options(self, pin):
        return {"op": "rea.segment", "fixture_scope_sha256": pin, "tessdata_dir": self.missing_tessdata}

    def publish(self):
        destination = self.root / "report"
        receipt = segment(self.options(self.pin), self.inputs, LocalSink(destination, private=True))
        data = (destination / REPORT).read_bytes()
        report = reopen_fixture(DirectoryInputs(self.recording / MANIFEST), self.pin, data,
                                receipt["receipt"]["sha256"], self.missing_tessdata)
        return report

    def reject_forgery(self, report):
        forged = canonical(report)
        with self.assertRaisesRegex(ValueError, "disagrees with replay"):
            reopen_fixture(self.inputs, self.pin, forged, digest(forged), self.missing_tessdata)

    def assert_visible(self, frame, annotated):
        regions = [box for row in frame["elements"] for box in row["visible_regions"]]
        # The detector may include the outline just outside the authored fill.
        x, y, width, height = annotated
        expected = (x, y, x + width, y + height)
        for x, y, width, height in regions:
            actual = (x, y, x + width, y + height)
            if all(abs(a - b) <= 1 for a, b in zip(actual, expected, strict=True)):
                return
        self.fail(f"no region within one pixel of {annotated}: {regions}")

    def test_cli_report_reopens_to_annotated_screens_and_transition(self):
        destination = self.root / "private-cli"
        status = StringIO()
        with redirect_stdout(status):
            self.assertEqual(main([str(self.recording / MANIFEST), "--out", str(destination),
                                   "--fixture-scope-sha256", self.pin,
                                   "--tessdata-dir", str(self.missing_tessdata)]), 0)
        data = (destination / REPORT).read_bytes()
        response = json.loads(status.getvalue())
        self.assertEqual(response["receipt"], {"path": REPORT, "sha256": digest(data)})
        self.assertEqual(response["artifact_refs"][0]["locator"], locator(digest(data)))
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o700)
        report = reopen_fixture(self.inputs, self.pin, data, digest(data), self.missing_tessdata)
        self.assertEqual((report["origin"], report["visibility"], report["promotion"], report["status"]),
                         ("fixture", "private", False, "fixture_candidate"))
        rows = report["frames"]
        self.assertEqual([row["source"]["pts_ticks"] for row in rows], [t * 1_000_000 for t in TIMES])
        self.assertEqual([row["screen"]["screen_id"] for row in rows],
                         ["segment-0"] * 6 + ["segment-1"] * 2 + ["segment-2"] * 2)
        self.assert_visible(rows[0], HOME_BUTTON)
        self.assert_visible(rows[6], SETTINGS_PANEL)
        transition, = report["boundaries"]
        observed = transition["transition"]
        self.assertEqual((observed["schema"], observed["from_screen"], observed["to_screen"]),
                         ("rea.transition/v1", "segment-0", "segment-1"))
        self.assertEqual([transition[label]["occurrence"] for label in ("before", "after")], [5, 6])
        self.assertEqual(observed["before"], rows[5]["source"]["provenance"])
        self.assertEqual(observed["after"], rows[6]["source"]["provenance"])
        self.assertIsNone(observed["trigger"])
        self.assertFalse(observed["action_refs"])

    def test_caret_pointer_and_masked_pixel_changes_create_no_transition(self):
        report = self.publish()
        rows = report["frames"]
        for index in range(1, 6):
            self.assertFalse(rows[index]["change"]["boundary"], index)
        self.assertGreater(rows[1]["change"]["changed_pixels"], 0)
        self.assertGreater(rows[5]["change"]["changed_pixels"], 0)
        self.assertEqual(rows[3]["change"]["changed_pixels"], 0)
        self.assertNotEqual(rows[2]["source"]["rgb_sha256"], rows[3]["source"]["rgb_sha256"])

    def test_removed_repeat_and_shifted_pts_refuse_even_with_forged_report_hash(self):
        report = self.publish()
        self.assertEqual([row["source"]["occurrence"] for row in report["frames"]], list(range(len(TIMES))))
        rows = report["frames"]
        self.assertEqual(rows[7]["source"]["duplicate_of"], 6)
        self.assertEqual(rows[7]["source"]["pts_ticks"], rows[6]["source"]["pts_ticks"])
        rows[7]["source"]["pts_ticks"] += 1
        self.reject_forgery(report)
        del rows[7]
        self.reject_forgery(report)

    def test_mask_and_missing_ocr_are_explicit_and_guessed_text_refuses(self):
        report = self.publish()
        self.assertEqual(report["unavailable_regions"], [{"bbox": list(MASK), "reason": "privacy_mask"}])
        self.assertEqual(report["ocr"]["reason"], "tessdata_absent")
        frame = report["frames"][3]
        self.assertEqual(frame["screen"]["degraded_reasons"], ["tessdata_absent", "privacy_mask"])
        self.assertEqual(frame["surfaces"]["foreground"],
                         [[0, 0, 320, 4], [0, 44, 320, 156], [0, 4, 200, 40], [300, 4, 20, 40]])
        self.assertTrue(frame["elements"])
        self.assertTrue(all(row["record"]["text"] is None for row in frame["elements"]))
        guessed = frame["elements"][0]
        guessed["record"].update(text="MASKED TEXT", bbox=list(MASK))
        guessed["visible_regions"] = [list(MASK)]
        guessed["sha256"] = digest(canonical(guessed["record"]))
        frame["screen"]["element_sha256"][0] = guessed["sha256"]
        self.reject_forgery(report)

    def test_ocr_receives_no_crop_with_padding_into_mask(self):
        ocr = Mock()
        fixture_ocr = Mock()
        row = Detection("text", (180, 10, 20, 20), "foreground", (185, 11, 15, 12))
        rgb = Mock(shape=(200, 320, 3))
        record = element(row, {"provenance": {}, "occurrence": 0}, ocr, rgb, (MASK,), fixture_ocr=fixture_ocr)
        ocr.read.assert_not_called()
        fixture_ocr.read.assert_not_called()
        self.assertIsNone(record["record"]["text"])
        self.assertEqual(record["ocr_reason"], "privacy_mask")

    def test_ocr_timeout_reopens_after_engine_recovers(self):
        images = tuple(frame.copy() for frame in fixture_frames())
        for frame in images:
            ImageDraw.Draw(frame).text((29, 58), "Open", fill="white")
        self.use_recording(self.root / "with-ink", images, MASK)
        ocr = Mock(reason=None, engine="libtesseract", calls=0, hits=0, timeouts=0)

        def first_read_times_out(_rgb, detection):
            if detection.ink is None:
                return None, "no_visible_ink"
            ocr.calls += 1
            if ocr.calls == 1:
                ocr.timeouts += 1
                return None, "ocr_timeout"
            return "Open", None

        ocr.read.side_effect = first_read_times_out
        destination = self.root / "report"
        with patch("segment.provider.open_ocr", return_value=nullcontext(ocr)):
            receipt = segment(self.options(self.pin), self.inputs, LocalSink(destination, private=True))
        data = (destination / REPORT).read_bytes()
        recovered = Mock(reason=None, engine="libtesseract", calls=ocr.calls, hits=0, timeouts=0)
        recovered.read.return_value = "Open", None
        with patch("segment.provider.open_ocr", return_value=nullcontext(recovered)) as open_recovered:
            report = reopen_fixture(self.inputs, self.pin, data, receipt["receipt"]["sha256"],
                                    self.missing_tessdata)
        open_recovered.assert_not_called()
        self.assertEqual(report["ocr"]["timeouts"], 1)
        frame = report["frames"][0]
        self.assertIsNone(report["ocr"]["reason"])
        self.assertEqual(frame["screen"]["degraded_reasons"], ["ocr_timeout", "privacy_mask"])
        failed, = [row for row in frame["elements"] if row["ocr_reason"] == "ocr_timeout"]
        self.assertIsNone(failed["record"]["text"])
        self.assertTrue(any(row["record"]["text"] == "Open" for row in report["frames"][1]["elements"]))
        observations = report["ocr"]["observations"]
        self.assertEqual(observations[0]["occurrence"], 0)
        self.assertEqual(observations[0]["element_id"], failed["record"]["element_id"])
        self.assertEqual(observations[0]["reason"], "ocr_timeout")
        x, y, width, height = failed["ink_bbox"]
        self.assertEqual(observations[0]["crop_bbox"], [x - 2, y - 2, width + 4, height + 4])
        successful = next(row for row in report["frames"][1]["elements"] if row["record"]["text"] == "Open")
        successful["record"]["text"] = "Forged"
        successful["sha256"] = digest(canonical(successful["record"]))
        screen_hashes = report["frames"][1]["screen"]["element_sha256"]
        screen_hashes[report["frames"][1]["elements"].index(successful)] = successful["sha256"]
        self.reject_forgery(report)
        for key, value in (("occurrence", 1), ("crop_bbox", list(MASK))):
            with self.subTest(binding=key):
                forged = json.loads(data)
                forged["ocr"]["observations"][0][key] = value
                self.reject_forgery(forged)

    def test_mask_crossing_dialog_edge_preserves_foreground_and_parent(self):
        dialog_box = (92, 62, 170, 105)
        edge_mask = (245, 52, 30, 35)
        backdrop = fixture_frames()[0]
        dialog = backdrop.point(lambda channel: channel // 2)
        rectangle(dialog, dialog_box, (246, 249, 250))
        rectangle(dialog, edge_mask, (192, 46, 45))
        self.use_recording(self.root / "with-dialog", (backdrop,) * 6 + (dialog,) * 4, edge_mask)
        report = self.publish()
        frame = report["frames"][6]
        foreground = [[92, 87, 170, 80], [92, 62, 153, 25]]
        parent = [[0, 0, 320, 52], [0, 52, 245, 10], [275, 52, 45, 10], [0, 167, 320, 33],
                  [0, 62, 92, 105], [262, 87, 58, 80], [275, 62, 45, 25]]
        self.assertEqual(frame["surfaces"]["foreground"], foreground)
        self.assertEqual(frame["surfaces"]["parent"], parent)
        dialog_row, = [row for row in frame["elements"] if row["record"]["kind"] == "dialog"]
        self.assertEqual(dialog_row["visible_regions"], foreground)
        self.assertEqual(dialog_row["layer"], "foreground")
        self.assert_visible({"elements": [row for row in frame["elements"] if row["layer"] == "parent"]},
                            HOME_BUTTON)
        dialog_row["visible_regions"] = [list(dialog_box)]
        self.reject_forgery(report)

    def test_equal_pixels_across_hold_get_distinct_states_and_no_edge(self):
        report = self.publish()
        before, after = report["frames"][7:9]
        self.assertEqual(before["source"]["png_sha256"], after["source"]["png_sha256"])
        self.assertEqual(after["source"]["duplicate_of"], 6)
        owner_gaps = [gap for gap in report["clock_gaps"] if gap["kind"] == "owner_gap"]
        self.assertEqual([gap["event"] for gap in owner_gaps], ["privacy_gap_start", "privacy_gap_end"])
        self.assertEqual(after["source"]["pts_ticks"], owner_gaps[1]["pts"])
        self.assertEqual(after["change"], {"owner_gap": True, "boundary": False})
        self.assertNotEqual(before["screen"]["screen_id"], after["screen"]["screen_id"])
        self.assertNotIn(8, [boundary["after"]["occurrence"] for boundary in report["boundaries"]])
        after["screen"]["screen_id"] = before["screen"]["screen_id"]
        after["change"]["owner_gap"] = False
        self.reject_forgery(report)

    def test_unpaired_hold_and_frame_in_hold_refuse_before_publication(self):
        clock_path = self.recording / "clock.json"
        refs_path = self.recording / "refs.json"
        original_clock = clock_path.read_bytes()
        for delta, message in ((None, "unpaired owner hold"), (1, "intersects owner hold")):
            with self.subTest(message=message):
                clock = json.loads(original_clock)
                if delta is None:
                    clock["gaps"].pop(1)
                else:
                    clock["gaps"][1]["pts"] += delta
                payload = canonical(clock)
                clock_path.write_bytes(payload)
                refs = json.loads(refs_path.read_bytes())
                refs["clock.json"] = locator(digest(payload))
                updated_refs = canonical(refs)
                refs_path.write_bytes(updated_refs)
                self.scope["refs_sha256"] = digest(updated_refs)
                sink = Mock()
                with self.assertRaisesRegex(ValueError, message):
                    segment(self.options(self.seal_scope()), self.inputs, sink)
                sink.write.assert_not_called()

    def test_wrong_scope_recording_pin_and_out_of_bounds_mask_refuse(self):
        sink = Mock()
        with self.assertRaisesRegex(ValueError, "scope pin mismatch"):
            segment(self.options("0" * 64), self.inputs, sink)
        with self.assertRaisesRegex(ValueError, "requires a SHA-256 pin"):
            segment(self.options(None), self.inputs, sink)
        refs = self.recording / "refs.json"
        refs.write_bytes(refs.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "recording pin mismatch"):
            segment(self.options(self.pin), self.inputs, sink)
        self.scope["refs_sha256"] = digest(refs.read_bytes())
        self.scope["masks"] = [[319, 0, 2, 3]]
        with self.assertRaisesRegex(ValueError, "mask geometry"):
            segment(self.options(self.seal_scope()), self.inputs, sink)
        sink.write.assert_not_called()

    def test_scope_pin_omission_refuses_at_cli_and_provider_before_reading_frames(self):
        sink = Mock()
        destination = self.root / "unpinned"
        status = StringIO()
        options = {"op": "rea.segment", "tessdata_dir": self.missing_tessdata}
        with (patch("segment.inputs.Image.open") as decode, patch("segment.provider.open_ocr") as ocr,
              patch.object(LocalSink, "write") as publish):
            with self.subTest(entry_point="provider"), self.assertRaisesRegex(ValueError, "requires a SHA-256 pin"):
                segment(options, self.inputs, sink)
            with self.subTest(entry_point="cli"):
                with redirect_stderr(status), self.assertRaises(SystemExit) as refused:
                    main([str(self.recording / MANIFEST), "--out", str(destination)])
                self.assertEqual(refused.exception.code, 1)
                self.assertIn("requires a SHA-256 pin", status.getvalue())
        decode.assert_not_called()
        ocr.assert_not_called()
        sink.write.assert_not_called()
        publish.assert_not_called()
        self.assertFalse(destination.exists())

    def test_live_refuses_before_touching_recording_or_sink(self):
        inputs, sink = Mock(), Mock()
        with self.assertRaisesRegex(ValueError, "^LIVE_EXECUTION_PARKED$"):
            segment({"op": "rea.live.tap"}, inputs, sink)
        inputs.read.assert_not_called()
        sink.write.assert_not_called()
        self.scope["origin"] = "live"
        with self.assertRaisesRegex(ValueError, "^LIVE_EXECUTION_PARKED$"):
            segment(self.options(self.seal_scope()), self.inputs, sink)
        sink.write.assert_not_called()
        status = StringIO()
        with redirect_stderr(status), self.assertRaises(SystemExit) as refused:
            main(["--live"])
        self.assertEqual(refused.exception.code, 1)
        self.assertEqual(status.getvalue(), "segment refused: LIVE_EXECUTION_PARKED\n")
