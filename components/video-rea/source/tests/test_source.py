# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import redirect_stderr
from dataclasses import replace
from fractions import Fraction
import hashlib
from importlib import import_module
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from source import FrameBlock, FrameQueue, ingest, media, open_frame_source
from source.__main__ import main
from source.proc import ChildError, require_namespace, run_child
from source.records import CONTRACTS, Contracts, canonical

INGEST = import_module("source.ingest")
FFMPEG = "/usr/bin/ffmpeg"
FFPROBE = "/usr/bin/ffprobe"
FIXTURE_NAMESPACE_REQUIRED = "recorded-media fixture requires source/tests/run_scoped.sh"
LONG_COUNT = 1202
LONG_FRAME_BYTES = 32 * 24 * 3
COARSE_PERIOD = 2000
COARSE_ORDINALS = [*range(0, LONG_COUNT, 60), LONG_COUNT - 1]

ENGINE = Path(__file__).resolve().parents[3] / "vision-engine"
sys.path.insert(0, str(ENGINE))
from visioncore.frame import validate_manifest
from visioncore.pipeline import ManifestSource


def load(directory, name):
    return json.loads((directory / name).read_bytes())


def fixture_namespace_configured():
    return "AF_PROC_BACKEND" in os.environ or "AF_PROC_PIDNS_PROC" in os.environ


def require_fixture_namespace():
    if not fixture_namespace_configured():
        raise unittest.SkipTest(FIXTURE_NAMESPACE_REQUIRED)
    require_namespace()


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not fixture_namespace_configured():
            # A setUpClass skip happens before unittest starts any assigned cases.
            return
        require_namespace()
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.movie = cls.root / "fixture.mkv"
        # Independent authored presentation times, including a repeated image.
        for i, color in enumerate(["red", "green", "green", "blue"]):
            Image.new("RGB", (64, 48), color).save(cls.root / f"frame{i}.png")
        run_child([FFMPEG, "-v", "error", "-framerate", "25", "-i",
                   str(cls.root / "frame%d.png"), "-vf",
                   "setpts='if(eq(N,0),0,if(eq(N,1),2,if(eq(N,2),9,10)))'",
                   "-fps_mode", "passthrough", "-c:v", "ffv1", str(cls.movie)])
        cls.out = cls.root / "admitted"
        ingest(cls.movie, cls.out, sample_ms=200)
        cls.long_movie = cls.root / "low-motion.mp4"
        run_child([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=red:s=32x24:r=30000/1001",
                   "-vf", "drawbox=x=16:y=8:w=12:h=12:color=blue:t=fill:enable='gte(n,580)'",
                   "-frames:v", str(LONG_COUNT), "-c:v", "libx264", "-qp", "0", "-threads", "1",
                   "-video_track_timescale", "30000", str(cls.long_movie)])

    def setUp(self):
        if not fixture_namespace_configured():
            self.skipTest(FIXTURE_NAMESPACE_REQUIRED)

    def test_independent_vfr_join_and_sampling(self):
        m = validate_manifest(load(self.out, "frames.manifest.json"))
        self.assertEqual([f["t_us"] for f in m["frames"]], [0, 80000, 360000, 400000])
        raw = run_child([FFMPEG, "-v", "error", "-i", str(self.movie), "-fps_mode",
                         "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
        actual = list(ManifestSource(self.out / "frames.manifest.json"))
        self.assertEqual(b"".join(f.rgb.tobytes() for f in actual), raw)
        records = load(self.out, "frames.json")
        for row, record in zip(m["frames"], records, strict=True):
            digest = hashlib.sha256((self.out / row["file"]).read_bytes()).hexdigest()
            self.assertEqual(row["file_sha256"], digest)
            self.assertEqual(record["provenance"]["frame_sha256"], digest)
        source = load(self.out, "video_source.json")
        self.assertEqual(source["provenance"], {"video_sha256": hashlib.sha256(self.movie.read_bytes()).hexdigest(),
                                                "byte_size": self.movie.stat().st_size})
        self.assertEqual(source["pts_source"], "pts")
        self.assertIs(source["vfr"], True)
        aggregate = load(self.out, "keyframes.json")
        self.assertEqual(aggregate["derived_from"], [hashlib.sha256((self.out / "frames.json").read_bytes()).hexdigest()])
        selected = aggregate["keyframes"]
        self.assertEqual(aggregate["evidence"], [f["provenance"] for f in selected])
        self.assertEqual([s["provenance"]["frame_index"] for s in selected], list(range(4)))
        self.assertIn("before-change", selected[0]["reason"])
        self.assertIn("after-change", selected[-1]["reason"])
        self.assertIn("periodic", selected[2]["reason"])
        self.assertIn("endpoint", selected[-1]["reason"])
        clock = load(self.out, "clock.json")
        self.assertTrue(clock["irregular_pts"])
        self.assertEqual(clock["gaps"][0]["after_index"], 2)
        self.assertEqual(clock["occurrences"][2]["duplicate_of"], 1)
        decoder = run_child([FFMPEG, "-version"]).decode().splitlines()[0]
        self.assertEqual(clock["decoder"], decoder)

    def test_sampling_skips_static_frames_and_reanchors(self):
        directory = self.root / "sampling-fixture"
        directory.mkdir()
        for i, color in enumerate(["red"] * 5 + ["green"] * 2 + ["blue"]):
            Image.new("RGB", (64, 48), color).save(directory / f"in{i}.png")
        movie = directory / "static-run.mkv"
        run_child([FFMPEG, "-v", "error", "-framerate", "25", "-i", str(directory / "in%d.png"),
                   "-vf", "setpts='if(lt(N,3),N,if(lt(N,5),N+3,if(eq(N,5),9,N+6)))'",
                   "-fps_mode", "passthrough", "-c:v", "ffv1", str(movie)])
        out = ingest(movie, directory / "admitted", sample_ms=200)
        manifest = load(out, "frames.manifest.json")
        self.assertEqual([f["t_us"] for f in manifest["frames"]],
                         [0, 40000, 80000, 240000, 280000, 360000, 480000, 520000])
        selected = load(out, "keyframes.json")["keyframes"]
        self.assertEqual([(f["provenance"]["frame_index"], f["reason"]) for f in selected],
                         [(0, "endpoint, periodic"), (3, "periodic"), (4, "before-change"),
                          (5, "after-change"), (6, "periodic, before-change"),
                          (7, "endpoint, after-change")])

    def test_resume_and_mutations(self):
        ingest(self.movie, self.out, sample_ms=200, resume=True)
        for name, field in [("file_sha256", "frame hashes"), ("t_us", "nominal FPS")]:
            with self.subTest(field=field):
                path = self.out / "frames.manifest.json"
                old = path.read_bytes()
                m = json.loads(old)
                if name == "t_us":
                    for i, f in enumerate(m["frames"]):
                        f[name] = i * 40000
                else:
                    a, b = m["frames"][:2]
                    a[name], b[name] = b[name], a[name]
                # Serialize identically to production so whitespace is not the contrast.
                from source.records import canonical
                path.write_bytes(canonical(m))
                try:
                    with self.assertRaisesRegex(ValueError, "resume"):
                        ingest(self.movie, self.out, sample_ms=200, resume=True)
                finally:
                    path.write_bytes(old)
        swapped = self.root / "swapped.mkv"
        run_child([FFMPEG, "-v", "error", "-i", str(self.movie), "-map", "0:v", "-c",
                   "copy", "-metadata", "title=other", str(swapped)])
        with self.assertRaisesRegex(ValueError, "resume"):
            ingest(swapped, self.out, sample_ms=200, resume=True)

    def test_resume_reopens_legacy_dense_recording(self):
        legacy = self.root / "legacy-dense"
        shutil.copytree(self.out, legacy)
        manifest = load(legacy, "frames.manifest.json")
        # The prior writer emitted exactly these row fields.
        fields = ("i", "t_us", "file", "sha256", "file_sha256")
        manifest["frames"] = [{field: row[field] for field in fields} for row in manifest["frames"]]
        legacy_manifest = canonical(manifest)
        (legacy / "frames.manifest.json").write_bytes(legacy_manifest)
        refs = load(legacy, "refs.json")
        refs["frames.manifest.json"] = "af://sha256/" + hashlib.sha256(legacy_manifest).hexdigest()
        (legacy / "refs.json").write_bytes(canonical(refs))

        def tree(directory):
            return {p.relative_to(directory): p.read_bytes() if p.is_file() else None
                    for p in directory.rglob("*")}

        before = tree(legacy)
        self.assertEqual(ingest(self.movie, legacy, resume=True), legacy)
        result = subprocess.run([sys.executable, "-B", "-m", "source", str(self.movie),
                                 "--out", str(legacy), "--resume"], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(tree(legacy), before)

        shifted = self.root / "legacy-shifted"
        shutil.copytree(legacy, shifted)
        clock = load(shifted, "clock.json")
        self.assertEqual(clock["occurrences"][1]["rgb_sha256"], clock["occurrences"][2]["rgb_sha256"])
        clock["occurrences"][2]["pts"] += 1
        shifted_clock = canonical(clock)
        (shifted / "clock.json").write_bytes(shifted_clock)
        refs["clock.json"] = "af://sha256/" + hashlib.sha256(shifted_clock).hexdigest()
        (shifted / "refs.json").write_bytes(canonical(refs))
        shifted_before = tree(shifted)
        with self.assertRaisesRegex(ValueError, "resume witness mismatch: clock.json"):
            ingest(self.movie, shifted, resume=True)
        self.assertEqual(tree(shifted), shifted_before)

    def test_resume_rejects_extra_file_and_symlink(self):
        unexpected = self.out / "foreign"
        expected = self.out / "frames.json"
        for artifact, create in (
            (unexpected, lambda: unexpected.write_bytes(b"uncited bytes")),
            (unexpected, lambda: unexpected.symlink_to(expected)),
        ):
            create()
            try:
                with self.assertRaisesRegex(ValueError, "unexpected artifact"):
                    ingest(self.movie, self.out, resume=True)
            finally:
                artifact.unlink()
        backup = self.root / "frames-backup.json"
        expected.replace(backup)
        try:
            expected.symlink_to(backup)
            with self.assertRaisesRegex(ValueError, "unexpected artifact"):
                ingest(self.movie, self.out, resume=True)
        finally:
            expected.unlink()
            backup.replace(expected)

    def test_cli_modes_and_missing_backend(self):
        for mode in ("off", "observe", "on"):
            with self.subTest(mode=mode), patch.dict(os.environ, {"VIEWPOINT_TORO": mode}):
                out = self.root / mode
                run_child([sys.executable, "-B", "-m", "source", str(self.movie), "--out", str(out)])
                self.assertEqual(load(out, "frames.manifest.json"), load(self.out, "frames.manifest.json"))
                clock = load(out, "clock.json")
                self.assertEqual(clock["toro_mode"], mode)
                self.assertEqual(bool(clock["fallback_reason"]), mode == "on")

    def test_sampled_cli_matches_dense_and_resumes(self):
        dense, coarse = self.root / "long-dense", self.root / "long-coarse"
        module = [sys.executable, "-B", "-m", "source", str(self.long_movie), "--out"]
        caps = ["--max-frames", str(len(COARSE_ORDINALS)),
                "--max-decoded-bytes", str(len(COARSE_ORDINALS) * LONG_FRAME_BYTES)]
        args = [*module, str(coarse), "--sample", str(COARSE_PERIOD), *caps]
        run_child([*module, str(dense)])
        run_child(args)
        dense_frames = load(dense, "frames.json")
        dense_clock = load(dense, "clock.json")
        dense_manifest = load(dense, "frames.manifest.json")
        self.assertEqual(dense_clock["frame_count"], LONG_COUNT)
        self.assertEqual(dense_clock["time_base"], {"numerator": 1, "denominator": 30000})
        self.assertEqual([f["render_index"] for f in dense_manifest["frames"]], list(range(LONG_COUNT)))
        self.assertEqual(load(coarse, "frames.json"), [dense_frames[i] for i in COARSE_ORDINALS])
        self.assertEqual(load(coarse, "keyframes.json")["evidence"],
                         [dense_frames[i]["provenance"] for i in COARSE_ORDINALS])
        clock = load(coarse, "clock.json")
        source = load(coarse, "video_source.json")
        self.assertIs(source["vfr"], False)
        self.assertEqual((source["frame_count"], clock["frame_count"]), (len(COARSE_ORDINALS),) * 2)
        self.assertEqual([(row["frame_index"], row["pts"]) for row in clock["occurrences"]],
                         [(i, i * 1001) for i in COARSE_ORDINALS])
        self.assertEqual([row for row in clock["gaps"] if row["kind"] == "skipped_range"],
                         [{"kind": "skipped_range", "first_index": a + 1, "last_index": b - 1}
                          for a, b in zip(COARSE_ORDINALS, COARSE_ORDINALS[1:]) if b > a + 1])
        by_rgb = {}
        manifest = validate_manifest(load(coarse, "frames.manifest.json"))
        self.assertEqual(manifest["count"], len(COARSE_ORDINALS))
        for j, (i, row, occurrence) in enumerate(zip(COARSE_ORDINALS, manifest["frames"],
                                                     clock["occurrences"], strict=True)):
            self.assertEqual(row, {**dense_manifest["frames"][i], "i": j})
            self.assertEqual(occurrence, {**dense_clock["occurrences"][i],
                                          "duplicate_of": by_rgb.get(row["sha256"])})
            self.assertEqual((coarse / row["file"]).read_bytes(), (dense / row["file"]).read_bytes())
            by_rgb.setdefault(row["sha256"], i)
        self.assertEqual(len(by_rgb), 2)
        self.assertEqual(dense_clock["occurrences"][-1]["duplicate_of"], 580)
        self.assertEqual(clock["occurrences"][-1]["duplicate_of"], 600)
        before = {p.relative_to(coarse): p.read_bytes() for p in coarse.rglob("*") if p.is_file()}
        run_child([*args, "--resume"])
        with self.assertRaisesRegex(ChildError, "resume (witness mismatch|contains unexpected artifact)"):
            run_child([*module, str(coarse), "--sample", "100000", "--resume", *caps])
        self.assertEqual({p.relative_to(coarse): p.read_bytes() for p in coarse.rglob("*") if p.is_file()}, before)

    def test_sampled_rgb_pipe_and_predecode_refusals(self):
        raw_rgb = bytearray()
        starts = []
        probe_limits = []

        def spy(argv, **kwargs):
            if "-show_entries" in argv and "compact=p=0:nk=0" in argv:
                probe_limits.append(kwargs["max_stdout"])
            if argv[-1] == "pipe:1":
                starts.append(argv)
                self.assertEqual(kwargs["max_stdout"], extent)
                script = Path(argv[argv.index("-filter_script:v") + 1]).read_text()
                self.assertRegex(script, r";select=.*?,format=rgb24,showinfo$")
                sink = kwargs["on_stdout"]

                def count(chunk):
                    raw_rgb.extend(chunk)
                    sink(chunk)

                kwargs["on_stdout"] = count
            return run_child(argv, **kwargs)

        extent = len(COARSE_ORDINALS) * LONG_FRAME_BYTES
        with patch.object(media, "run_child", side_effect=spy):
            out = self.root / "coarse-spy"
            self.assertEqual(main([str(self.long_movie), "--out", str(out), "--sample", str(COARSE_PERIOD),
                                   "--max-decoded-bytes", str(extent)]), 0)
            self.assertEqual(len(starts), 1)
            self.assertEqual(len(probe_limits), 2)
            self.assertTrue(all(limit > 8 << 20 for limit in probe_limits))
            ref = run_child([FFMPEG, "-v", "error", "-i", str(self.long_movie), "-fps_mode", "passthrough",
                             "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
            self.assertEqual(len(raw_rgb), extent)
            self.assertEqual(raw_rgb, b"".join(ref[i * LONG_FRAME_BYTES:(i + 1) * LONG_FRAME_BYTES]
                                              for i in COARSE_ORDINALS))
            for period, cap, limit, refusal in (
                (200, "--max-decoded-bytes", extent, "DECODED_BYTES_LIMIT"),
                (COARSE_PERIOD, "--max-frames", len(COARSE_ORDINALS) - 1, "FRAME_COUNT_LIMIT"),
            ):
                with self.subTest(refusal=refusal), redirect_stderr(StringIO()) as err:
                    denied = self.root / refusal
                    starts.clear()
                    self.assertEqual(main([str(self.long_movie), "--out", str(denied),
                                           "--sample", str(period), cap, str(limit)]), 1)
                    self.assertIn(refusal, err.getvalue())
                    self.assertEqual(starts, [])
                    self.assertFalse(denied.exists())

    def test_sampled_cli_rejects_nonpositive_and_raised_caps(self):
        with patch.object(media, "run_child") as child:
            for flag, maximum in (("--max-frames", media.MAX_FRAMES),
                                  ("--max-decoded-bytes", media.MAX_DECODED)):
                for value in (0, -1, maximum + 1):
                    out = self.root / "invalid-caps"
                    with self.subTest(flag=flag, value=value), redirect_stderr(StringIO()) as err:
                        with self.assertRaises(SystemExit) as result:
                            main([str(self.movie), "--out", str(out), "--sample", "200", flag, str(value)])
                        self.assertEqual(result.exception.code, 2)
                        self.assertIn("cannot raise" if value > maximum else "positive integer", err.getvalue())
                    self.assertFalse(out.exists())
            child.assert_not_called()

    def test_sampled_decode_refuses_shifted_pts_with_equal_rgb(self):
        def shift(argv, **kwargs):
            if argv[-1] != "pipe:1":
                return run_child(argv, **kwargs)
            self.assertIn("-filter_script:v", argv)
            log, rgb = bytearray(), bytearray()
            sink = kwargs.pop("on_stderr")
            pixels = kwargs.pop("on_stdout")

            def witness(chunk):
                rgb.extend(chunk[:2 * LONG_FRAME_BYTES - len(rgb)])
                pixels(chunk)

            result = run_child(argv, on_stderr=log.extend, on_stdout=witness, **kwargs)
            self.assertEqual(len(rgb), 2 * LONG_FRAME_BYTES)
            self.assertEqual(rgb[:LONG_FRAME_BYTES], rgb[LONG_FRAME_BYTES:])
            self.assertIn(b"pts:  60060", log)
            sink(log.replace(b"pts:  60060", b"pts:  60061", 1))
            return result

        out = self.root / "shifted-sampled-pts"
        with patch.object(media, "run_child", side_effect=shift), redirect_stderr(StringIO()) as err:
            self.assertEqual(main([str(self.long_movie), "--out", str(out), "--sample", str(COARSE_PERIOD)]), 1)
        self.assertIn("decoder pixel/PTS witness mismatch", err.getvalue())
        self.assertFalse(out.exists())

    def test_sampled_keeps_periodic_final_once(self):
        movie = self.root / "periodic-final.mkv"
        run_child([FFMPEG, "-v", "error", "-i", str(self.movie), "-frames:v", "3", "-c", "copy", str(movie)])
        out = self.root / "periodic-final"
        self.assertEqual(main([str(movie), "--out", str(out), "--sample", "200", "--max-frames", "2"]), 0)
        clock = load(out, "clock.json")
        self.assertEqual([(r["frame_index"], r["pts"]) for r in clock["occurrences"]], [(0, 0), (2, 360)])
        self.assertEqual([row["reason"] for row in load(out, "keyframes.json")["keyframes"]],
                         ["endpoint, periodic", "endpoint, periodic"])

    def test_sampled_validates_unretained_packets_pts_and_geometry(self):
        for section, old, new, error in (
            ("frame=", b"pts=80", b"pts=N/A", "presentation timestamp"),
            ("frame=", b"pts=80|width=64", b"pts=80|width=65", "stream or geometry epoch changed"),
            ("packet=", b"dts=80", b"dts=81", "incomplete container packet/frame PTS join"),
        ):
            def corrupt(argv, **kwargs):
                self.assertNotEqual(argv[-1], "pipe:1")
                if any(part.startswith(section) for part in argv):
                    data = bytearray()
                    sink = kwargs.pop("on_stdout")
                    result = run_child(argv, on_stdout=data.extend, **kwargs)
                    self.assertIn(old, data)
                    sink(data.replace(old, new, 1))
                    return result
                return run_child(argv, **kwargs)

            with self.subTest(error=error), patch.object(media, "run_child", side_effect=corrupt), \
                    redirect_stderr(StringIO()) as err:
                out = self.root / "corrupt-unretained"
                self.assertEqual(main([str(self.movie), "--out", str(out), "--sample", "1000",
                                       "--max-frames", "2"]), 1)
                self.assertIn(error, err.getvalue())
                self.assertFalse(out.exists())

    def test_metadata_row_bound_includes_discarded_packets(self):
        def feed(_path, _options, *, output, on_stdout):
            packet = b"stream_index=0|pts=1|dts=1|flags=KD_\n"
            on_stdout(packet * 3)
            self.fail("metadata probe consumed rows beyond its budget")

        with patch.object(media, "MAX_PROBE_ROWS", 2), patch.object(media, "_probe", side_effect=feed):
            with self.assertRaisesRegex(ValueError, "PROBE_ROW_LIMIT"):
                media._probe_rows(self.movie, 0, None, "packet=stream_index,pts,dts,flags", packets=True)

    def test_ambiguous_stream_is_unpublished(self):
        path = self.root / "ambiguous.mkv"
        run_child([FFMPEG, "-v", "error", "-i", str(self.movie), "-map", "0:v",
                   "-map", "0:v", "-c", "copy", str(path)])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            ingest(path, self.root / "ambiguous")
        self.assertFalse((self.root / "ambiguous").exists())

    def test_b_frames_preserve_presentation_order(self):
        movie = self.root / "reordered.mp4"
        run_child([FFMPEG, "-v", "error", "-i", str(self.movie), "-fps_mode", "passthrough",
                   "-enc_time_base", "1:1000", "-video_track_timescale", "1000", "-threads", "1",
                   "-c:v", "libx264", "-x264-params", "bframes=2:b-adapt=0:scenecut=0",
                   str(movie)])
        packets = json.loads(run_child([FFPROBE, "-v", "error", "-select_streams", "v",
                                       "-show_entries", "packet=pts", "-of", "json", str(movie)]))
        decode_order = [p["pts"] for p in packets["packets"]]
        self.assertNotEqual(decode_order, sorted(decode_order))
        destination = self.root / "reordered"
        ingest(movie, destination)
        clock = load(destination, "clock.json")
        self.assertEqual([r["pts"] for r in clock["occurrences"]], sorted(decode_order))
        self.assertEqual(sorted(decode_order), [0, 80, 360, 400])
        legacy_rgb = run_child([FFMPEG, "-v", "error", "-i", str(movie), "-filter_threads", "1",
                                "-sws_flags", "bicubic", "-vf", "format=rgb24", "-threads", "1",
                                "-fps_mode", "passthrough", "-c:v", "rawvideo", "-pix_fmt", "rgb24",
                                "-f", "rawvideo", "pipe:1"])
        manifest_rgb = b"".join(f.rgb.tobytes() for f in ManifestSource(destination / "frames.manifest.json"))
        self.assertEqual(manifest_rgb, legacy_rgb)
        sampled = self.root / "sampled-reordered"
        self.assertEqual(main([str(movie), "--out", str(sampled), "--sample", "200"]), 0)
        rows = load(sampled, "clock.json")["occurrences"]
        self.assertEqual([(row["frame_index"], row["pts"]) for row in rows],
                         [(0, 0), (2, 360), (3, 400)])
        stride = 64 * 48 * 3
        sampled_rgb = b"".join(f.rgb.tobytes() for f in ManifestSource(sampled / "frames.manifest.json"))
        self.assertEqual(sampled_rgb, legacy_rgb[:stride] + legacy_rgb[2 * stride:])

    def _mp4_edit_list(self, name):
        master = self.root / f"{name}-long-gop.mp4"
        clip = self.root / f"{name}-edit-list.mp4"
        run_child([FFMPEG, "-v", "error", "-f", "lavfi", "-i",
                   "testsrc2=size=64x48:rate=10:duration=1", "-f", "lavfi", "-i",
                   "sine=sample_rate=48000:duration=1", "-c:v", "libx264", "-g", "10",
                   "-bf", "0", "-threads", "1", "-c:a", "aac", str(master)])
        run_child([FFMPEG, "-v", "error", "-ss", "0.3", "-i", str(master), "-c", "copy", str(clip)])
        return clip

    def test_mp4_edit_list_discards_preroll_with_interleaved_audio(self):
        clip = self._mp4_edit_list("valid")
        probe = json.loads(run_child([FFPROBE, "-v", "error", "-select_streams", "v",
                                     "-show_entries", "stream=nb_frames:packet=pts,flags",
                                     "-of", "json", str(clip)]))
        packets = probe["packets"]
        visible = [packet["pts"] for packet in packets if "D" not in packet["flags"]]
        self.assertLess(len(visible), len(packets))
        self.assertEqual(int(probe["streams"][0]["nb_frames"]), len(packets))
        with patch.object(media, "MAX_FRAMES", len(visible)):
            out = ingest(clip, self.root / "preroll")
        clock = load(out, "clock.json")
        self.assertEqual([f["pts"] for f in clock["occurrences"]], visible)

    def test_sampled_mp4_preroll_with_dts_but_missing_pts_is_refused(self):
        clip = self._mp4_edit_list("missing-pts")
        out = self.root / "preroll-missing-pts"

        def corrupt(argv, **kwargs):
            self.assertNotEqual(argv[-1], "pipe:1", "rawvideo started with missing preroll PTS")
            if "packet=stream_index,pts,dts,flags" not in argv:
                return run_child(argv, **kwargs)
            data = bytearray()
            sink = kwargs.pop("on_stdout")
            result = run_child(argv, on_stdout=data.extend, **kwargs)
            rows = bytes(data).split(b"\n")
            for index, row in enumerate(rows):
                fields = row.split(b"|")
                flags = next((field for field in fields if field.startswith(b"flags=")), b"")
                if b"D" in flags:
                    pts = next(field for field in fields if field.startswith(b"pts="))
                    int(next(field for field in fields if field.startswith(b"dts="))[4:])
                    int(pts[4:])
                    fields.remove(pts)
                    rows[index] = b"|".join(fields)
                    break
            else:
                self.fail("fixture has no discarded MP4 packet")
            sink(b"\n".join(rows))
            return result

        with patch.object(media, "run_child", side_effect=corrupt), redirect_stderr(StringIO()) as err:
            self.assertEqual(main([str(clip), "--out", str(out), "--sample", "400"]), 1)
        self.assertIn("missing discarded packet PTS", err.getvalue())
        self.assertFalse(out.exists())

    def probe_fixture(self):
        return media.probe(self.movie, hashlib.sha256(self.movie.read_bytes()).hexdigest(),
                           self.movie.stat().st_size)

    def test_incomplete_decoder_join_fails(self):
        track = self.probe_fixture()
        for ticks in [track.pts + [450], [0, 40, 80, 120]]:
            with self.subTest(ticks=ticks), self.assertRaisesRegex(ValueError, "join|mismatch"):
                media.decode(self.movie, replace(track, pts=ticks), lambda i, pixels: None)

    def test_extra_decoder_frame_fails(self):
        track = self.probe_fixture()
        with self.assertRaisesRegex(ValueError, "extra decoded pixels"):
            media.decode(self.movie, replace(track, pts=track.pts[:-1]), lambda i, pixels: None)

    def test_decoder_rejects_checksum_alone(self):
        track = self.probe_fixture()

        def corrupt_rgb(argv, *, on_stdout, **kwargs):
            first = True

            def send(chunk):
                nonlocal first
                if first:
                    chunk = bytes([chunk[0] ^ 1]) + chunk[1:]
                    first = False
                on_stdout(chunk)

            return run_child(argv, on_stdout=send, **kwargs)

        with patch("source.media.run_child", side_effect=corrupt_rgb):
            with self.assertRaisesRegex(ValueError, "decoder pixel/PTS witness mismatch"):
                media.decode(self.movie, track, lambda i, pixels: None)

    def test_packet_pts_cannot_be_filled_from_frame_times(self):
        from source.media import check_packet_pts
        expected = [10, 10, 80]
        complete = [{"pts": tick, "stream_index": 1} for tick in [80, 10, 10]]
        check_packet_pts(complete, 1, expected)
        check_packet_pts([{"pts": -10, "stream_index": 1, "flags": "KD"}, *complete], 1, expected)
        blocks = [{"dts": tick, "stream_index": 1} for tick in expected]
        preroll = {"dts": -10, "stream_index": 1, "flags": "KD"}
        self.assertEqual(check_packet_pts([preroll, *blocks], 1, expected, ffv1_block_time=True),
                         "matroska_ffv1_block_timestamp_as_dts")
        unsorted_dts = [{"dts": tick, "stream_index": 1} for tick in [80, 10, 10]]
        with self.assertRaisesRegex(ValueError, "join"):
            check_packet_pts(unsorted_dts, 1, expected, ffv1_block_time=True)
        with self.assertRaisesRegex(ValueError, "missing"):
            check_packet_pts(unsorted_dts, 1, expected)
        for invalid in [complete[:-1], [*complete[:-1], {"stream_index": 1}],
                        [*complete[:-1], {"stream_index": 1, "pts": 80}]]:
            with self.assertRaisesRegex(ValueError, "PTS"):
                check_packet_pts(invalid, 1, expected)

    def test_storage_limits_count_cumulative_png_bytes_and_every_json(self):
        sizes = [p.stat().st_size for p in (self.out / "artifacts").iterdir()]
        total = sum(p.stat().st_size for p in self.out.rglob("*") if p.is_file())
        self.assertLess(max(sizes), sum(sizes) - 1)
        for budget, message in [(sum(sizes) - 1, r"artifacts/.*\.png"), (total - 1, r"refs\.json")]:
            out = self.root / f"storage-limited-{budget}"
            with self.subTest(budget=budget), patch("source.ingest.MAX_ARTIFACT_BYTES", budget):
                with self.assertRaisesRegex(ValueError, f"^FRAME_STORAGE_LIMIT:.*{message}"):
                    ingest(self.movie, out)
                self.assertFalse(out.exists())
        out = self.root / "storage-exact"
        with patch("source.ingest.MAX_ARTIFACT_BYTES", total):
            ingest(self.movie, out)
        self.assertEqual(sum(p.stat().st_size for p in out.rglob("*") if p.is_file()), total)

    def test_resource_codes_and_no_publication(self):
        for setting, limit, code in [
            ("MAX_INPUT", 1, "INPUT_BYTES_LIMIT"),
            ("MAX_FRAMES", 1, "FRAME_COUNT_LIMIT"),
            ("MAX_FRAME", 1, "FRAME_BYTES_LIMIT"),
            ("MAX_DECODED", 64 * 48 * 3 * 2, "DECODED_BYTES_LIMIT"),
        ]:
            with self.subTest(setting=setting), patch.object(media, setting, limit):
                out = self.root / "limited"
                with self.assertRaisesRegex(ValueError, f"^{code}:"):
                    ingest(self.movie, out)
                self.assertFalse(out.exists())

    def test_packet_limit_precedes_frame_decode(self):
        with patch.object(media, "MAX_FRAMES", 2), patch.object(media, "run_child", wraps=run_child) as child:
            with self.assertRaisesRegex(ValueError, "FRAME_COUNT_LIMIT"):
                self.probe_fixture()
        args = [call.args[0] for call in child.call_args_list]
        self.assertTrue(any(any(part.startswith("packet=") for part in cmd) for cmd in args))
        self.assertFalse(any(any(part.startswith("frame=") for part in cmd) for cmd in args))

    def test_packet_probe_stops_on_first_over_limit_row(self):
        def feed(_path, _options, *, output, on_stdout):
            packet = b"stream_index=0|pts=1|dts=1|flags=K__\n"
            on_stdout(packet * 2)
            self.fail("packet probe consumed rows beyond the limit")

        with patch.object(media, "MAX_FRAMES", 1), patch.object(media, "_probe", side_effect=feed):
            with self.assertRaisesRegex(ValueError, "FRAME_COUNT_LIMIT"):
                media._probe_rows(self.movie, 0, (64, 48), "packet=stream_index,pts,dts,flags", packets=True)

    def test_declared_count_checked_before_demux(self):
        probe = media._probe

        def declare_oversized(path, options, **kwargs):
            self.assertTrue(any(option.startswith("stream=index") for option in options))
            result = probe(path, options, **kwargs)
            result["streams"][0]["nb_frames"] = str(media.MAX_FRAMES + 1)
            return result

        with patch.object(media, "_probe", side_effect=declare_oversized):
            with self.assertRaisesRegex(ValueError, "FRAME_COUNT_LIMIT"):
                self.probe_fixture()

    def test_frame_probe_rejects_extra_or_truncated_metadata_rows(self):
        def probe_rows(extra):
            def feed(_path, _options, *, output, on_stdout):
                self.assertEqual(output, "compact=p=0:nk=0")
                row = b"stream_index=0|pts=0|width=64|height=48\n"
                on_stdout(row[:11])
                on_stdout(row[11:] + extra)
            return feed

        row = b"stream_index=0|pts=1|width=64|height=48\n"
        with patch.object(media, "MAX_FRAMES", 1):
            for extra, error in ((row, "FRAME_COUNT_LIMIT"), (row[:-1], "truncated metadata row")):
                with self.subTest(error=error), patch.object(media, "_probe", side_effect=probe_rows(extra)):
                    with self.assertRaisesRegex(ValueError, error):
                        media._probe_rows(self.movie, 0, (64, 48), "frame=pts,width,height,stream_index")

    def test_snapshot_refuses_nonregular_and_changed_source(self):
        target = self.root / "snapshot-target"
        fifo = self.root / "source-fifo"
        os.mkfifo(fifo)
        output = self.root / "fifo-import"
        staged_before = set(self.root.glob(".rea-*"))
        with patch("source.proc.subprocess.Popen") as spawn:
            with self.assertRaisesRegex(ValueError, "nonempty regular file"):
                ingest(fifo, output)
        spawn.assert_not_called()
        self.assertFalse(output.exists())
        self.assertEqual(set(self.root.glob(".rea-*")), staged_before)

        plausible_size = SimpleNamespace(st_mode=fifo.stat().st_mode, st_size=1)
        with patch.object(media.os, "fstat", return_value=plausible_size):
            with self.assertRaisesRegex(ValueError, "regular file"):
                media.snapshot(fifo, target)
        self.assertFalse(target.exists())
        true_fstat = os.fstat
        calls = 0

        def changed_mtime(fd):
            nonlocal calls
            calls += 1
            info = true_fstat(fd)
            if calls == 1:
                return info
            return SimpleNamespace(st_mtime_ns=info.st_mtime_ns + 1)

        with patch.object(media.os, "fstat", side_effect=changed_mtime):
            with self.assertRaisesRegex(ValueError, "changed during admission"):
                media.snapshot(self.movie, target)

    def test_optional_probe_metadata_uses_observed_frame_count(self):
        probe = media._probe
        for missing in ("N/A", None):
            def replace_metadata(path, options, **kwargs):
                result = probe(path, options, **kwargs)
                if result is not None and "streams" in result:
                    result["streams"][0]["nb_frames"] = missing
                    result["format"]["duration"] = missing
                return result

            with self.subTest(missing=missing), patch.object(media, "_probe", side_effect=replace_metadata):
                path = ingest(self.movie, self.root / f"missing-{str(missing).replace('/', '')}")
            source = load(path, "video_source.json")
            self.assertEqual(source["frame_count"], 4)
            self.assertEqual(source["duration_ms"],
                             {"value": None, "reason": "source does not declare a duration"})

    def test_attached_picture_and_incorrect_declared_count_are_refused(self):
        probe = media._probe
        for attached, count, error in [(1, None, "ambiguous"), (0, "6", "incomplete container frame count")]:
            def replace_metadata(path, options, **kwargs):
                result = probe(path, options, **kwargs)
                if result is not None and "streams" in result:
                    result["streams"][0]["disposition"]["attached_pic"] = attached
                    result["streams"][0]["nb_frames"] = count
                return result

            with self.subTest(error=error), patch.object(media, "_probe", side_effect=replace_metadata):
                with self.assertRaisesRegex(ValueError, error):
                    self.probe_fixture()

    def test_decoder_arguments_pin_rgb_conversion(self):
        track = self.probe_fixture()
        with patch.object(media, "run_child", wraps=run_child) as child:
            media.decode(self.movie, track, lambda i, pixels: None)
        argv = child.call_args.args[0]
        self.assertEqual(argv[argv.index("-pix_fmt") + 1], "rgb24")
        self.assertEqual([argv[i + 1] for i, arg in enumerate(argv) if arg == "-threads"], ["1", "1"])
        self.assertEqual(argv[argv.index("-filter_threads") + 1], "1")
        self.assertEqual(argv[argv.index("-vf") + 1], "sws_flags=bicubic;format=rgb24,showinfo")

    def test_failed_decode_is_unpublished(self):
        bad = self.root / "bad.mkv"
        bad.write_bytes(b"truncated")
        with self.assertRaisesRegex(ValueError, "decode"):
            ingest(bad, self.root / "failed")
        self.assertFalse((self.root / "failed").exists())


def block(epoch, text):
    return FrameBlock(text.encode().ljust(3, b" "), 0, 0, 1, 1, epoch, False)


class SeamTests(unittest.TestCase):
    def assert_child_retired(self, pid):
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
        self.assertFalse(Path(f"/proc/{pid}").exists(), f"child {pid} is still in procfs")

    def test_release_and_expired_epoch(self):
        released = []
        q = FrameQueue(mode="on")
        epoch = q.epoch
        q.offer(epoch, block(epoch, "a"), lambda: released.append("a"))
        with q.borrow(epoch) as frame:
            self.assertEqual(frame().pixels, b"a  ")
            q.offer(epoch, block(epoch, "b"), lambda: released.append("b"))
            with self.assertRaises(BufferError):
                q.offer(epoch, block(epoch, "c"), lambda: released.append("c"))
            q.expire()
            with self.assertRaisesRegex(ValueError, "epoch"):
                frame()
        self.assertCountEqual(released, ["a", "b", "c"])
        with self.assertRaisesRegex(ValueError, "epoch"):
            q.offer(epoch, block(epoch, "d"), lambda: released.append("d"))
        self.assertEqual(released.count("d"), 1)

    def test_namespace_timeout_and_output_limits(self):
        require_fixture_namespace()
        popen = subprocess.Popen
        children = []

        def watch(*args, **kwargs):
            child = popen(*args, **kwargs)
            children.append(child)
            return child

        cases = (
            ("import time;time.sleep(10)", {"timeout": 0.1}, "^CHILD_TIMEOUT:"),
            ("import os,time;os.close(1);os.close(2);time.sleep(5)",
             {"timeout": 0.5}, "^CHILD_TIMEOUT:"),
            ("import os,time;os.write(1, b'12345');time.sleep(5)",
             {"max_stdout": 4}, "^CHILD_OUTPUT_LIMIT:.*stdout"),
            ("import os,time;os.write(2, b'12345');time.sleep(5)",
             {"max_stderr": 4}, "^CHILD_OUTPUT_LIMIT:.*stderr"),
        )
        for script, limits, error in cases:
            with self.subTest(limits=limits), patch("source.proc.subprocess.Popen", side_effect=watch):
                try:
                    with self.assertRaisesRegex(ChildError, error):
                        run_child([sys.executable, "-B", "-c", script], **limits)
                    self.assertEqual(len(children), 1)
                    self.assert_child_retired(children[0].pid)
                finally:
                    for child in children:
                        if child.poll() is None:
                            child.kill()
                            child.wait()
                    children.clear()

    def test_namespace_requires_fd9_pid_chain_and_different_inode(self):
        namespace = {"AF_PROC_BACKEND": "pidns", "AF_PROC_PIDNS_PROC": "/proc/1/fd/9"}
        for evidence in ({}, {**namespace, "AF_PROC_PIDNS_PROC": "/proc"}):
            with self.subTest(evidence=evidence), patch.dict(os.environ, evidence, clear=True), \
                    patch("source.proc.subprocess.Popen") as spawn:
                with self.assertRaisesRegex(ChildError, "namespace"):
                    run_child(["true"])
                spawn.assert_not_called()

        pid = os.getpid()
        with patch.dict(os.environ, namespace), patch("source.proc.subprocess.Popen") as spawn:
            for outer in ((pid,), (pid + 1, pid + 2)):
                with self.subTest(outer=outer), patch("source.proc._namespace_pids",
                                                      side_effect=[(pid,), outer]) as pids:
                    with self.assertRaisesRegex(ChildError, "namespace"):
                        run_child(["true"])
                    self.assertEqual(pids.call_count, 2)
            with patch("source.proc._namespace_pids", side_effect=[(pid,), (pid + 1, pid)]), \
                    patch("source.proc.os.stat", return_value=SimpleNamespace(st_ino=42)) as stat:
                with self.assertRaisesRegex(ChildError, "namespace"):
                    run_child(["true"])
                self.assertEqual(stat.call_count, 2)
            spawn.assert_not_called()

    def test_toro_mode_provider_and_open_failure(self):
        backend = object()
        provider = Mock(return_value=backend)
        self.assertIs(open_frame_source("on", latest=True, toro_open=provider), backend)
        provider.assert_called_once_with(latest=True)
        provider.reset_mock()
        for mode in ("off", "observe"):
            self.assertEqual(open_frame_source(mode, toro_open=provider).mode, mode)
        with self.assertRaisesRegex(ValueError, "invalid Toro mode"):
            open_frame_source("invalid", toro_open=provider)
        provider.assert_not_called()

        def missing(**_options):
            raise OSError("backend refused")

        fallback = open_frame_source("on", latest=True, toro_open=missing)
        self.assertIsInstance(fallback, FrameQueue)
        self.assertTrue(fallback.latest)
        self.assertEqual(fallback.fallback_reason, "Toro open failed: backend refused")
        fallback = open_frame_source("on", toro_open=lambda **_options: None)
        self.assertEqual(fallback.fallback_reason, "Toro backend unavailable")

    def test_noncallable_release_cannot_queue_a_frame(self):
        q = FrameQueue()
        with self.assertRaisesRegex(TypeError, "release must be callable"):
            q.offer(q.epoch, block(q.epoch, "x"), None)
        with self.assertRaisesRegex(BufferError, "unavailable"):
            with q.borrow(q.epoch):
                self.fail("invalid offer occupied the waiting slot")

    def test_active_borrow_and_pixel_format_are_checked(self):
        q = FrameQueue()
        done = []
        with self.assertRaisesRegex(ValueError, "RGB"):
            q.offer(q.epoch, replace(block(q.epoch, "x"), pixel_format="bgr24"),
                    lambda: done.append("bad"))
        q.offer(q.epoch, block(q.epoch, "a"), lambda: done.append("a"))
        with q.borrow(q.epoch):
            q.offer(q.epoch, block(q.epoch, "b"), lambda: done.append("b"))
            with self.assertRaisesRegex(BufferError, "unavailable"):
                with q.borrow(q.epoch):
                    self.fail("an active borrow was displaced")
        with q.borrow(q.epoch) as read:
            self.assertEqual(read().pixels, b"b  ")
        self.assertEqual(done, ["bad", "a", "b"])

    def test_latest_releases_and_consumer_exception(self):
        q = FrameQueue(mode="observe", latest=True)
        settled = []
        for label in ("old", "new"):
            q.offer(q.epoch, block(q.epoch, label), lambda item=label: settled.append(item))
        self.assertEqual(settled, ["old"])
        with self.assertRaises(ArithmeticError):
            with q.borrow(q.epoch) as read:
                self.assertEqual(read().pixels, b"new")
                raise ArithmeticError()
        q.expire()
        q.expire()
        self.assertEqual(settled, ["old", "new"])
        with self.assertRaises(ValueError):
            read()

    def test_only_owned_child_reaped(self):
        require_fixture_namespace()
        # A real, harmless child reports its PID and group before it times out.
        reported = bytearray()
        parent_group = os.getpgrp()
        script = ("import os,signal,time;"
                  "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                  "print(os.getpid(), os.getpgrp(), flush=True);"
                  "time.sleep(1.2);print('survived', flush=True)")
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "survived"
            script += ";open(__import__('sys').argv[1], 'x').close()"
            sibling_script = "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"
            with subprocess.Popen([sys.executable, "-B", "-c", sibling_script],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as sibling:
                with patch("source.proc.os.killpg", side_effect=AssertionError("group signal attempted")):
                    with self.assertRaisesRegex(ChildError, "timeout"):
                        run_child([sys.executable, "-B", "-c", script, str(marker)],
                                  timeout=0.5, on_stdout=reported.extend)
                pid, group = map(int, reported.split())
                self.assertEqual(pid, group)
                self.assertNotEqual(group, parent_group)
                self.assert_child_retired(pid)
                self.assertIsNone(sibling.poll())
                self.assertEqual(sibling.communicate(b"alive", timeout=5)[0], b"alive")
                self.assertEqual(sibling.returncode, 0)
                self.assert_child_retired(sibling.pid)
                self.assertFalse(marker.exists())
        self.assertEqual(os.getpgrp(), parent_group)

    def test_foreign_block_and_bad_extent_release(self):
        q = FrameQueue()
        foreign = FrameQueue()
        released = []
        with self.assertRaisesRegex(ValueError, "epoch"):
            q.offer(q.epoch, block(foreign.epoch, "old"), lambda: released.append("foreign"))
        with self.assertRaisesRegex(ValueError, "extent"):
            q.offer(q.epoch, block(q.epoch, "oversized"), lambda: released.append("size"))
        self.assertEqual(released, ["foreign", "size"])


class RecordTests(unittest.TestCase):
    def test_owner_cli_sample_sets_period_and_retains_dense_occurrences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths, events = [], []
            for i in range(3):
                stamp = i * 10_000_000
                png = root / f"owner-{i}.png"
                Image.new("RGB", (16, 16), "red").save(png)
                paths.append(str(png))
                events.append({"mono_ns": stamp, "capsule_id": "capsule", "incarnation": "instance",
                               "source": "cdp", "op": "observe",
                               "frame": {"width": 16, "height": 16, "frame_kind": "cdp_png",
                                         "captured_mono_ns": stamp,
                                         "frame_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                                         "ram_ref": "ram:slot", "witness": {
                                             "cdp_target_id": "target", "ax_sha256": "a" * 64}}})
            timeline = canonical({"schema": "rec.timeline/v1", "events": events})
            path, out = root / "timeline.json", root / "owner"
            path.write_bytes(timeline)
            self.assertEqual(main([str(path), "--out", str(out), "--sample", "100", "--timeline-sha256",
                                   hashlib.sha256(timeline).hexdigest(), "--frame-files", *paths]), 0)
            clock = load(out, "clock.json")
            self.assertEqual(clock["sample_period_ms"], 100)
            self.assertEqual([row["frame_index"] for row in clock["occurrences"]], [0, 1, 2])
            self.assertEqual([(row["i"], row["render_index"])
                              for row in load(out, "frames.manifest.json")["frames"]],
                             [(0, 0), (1, 1), (2, 2)])

    def test_contract_pin_mismatch_refuses_import(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for name in ("frame", "video_source", "keyframe_set"):
                filename = f"rea.{name}_v1.schema.json"
                (path / filename).write_bytes((CONTRACTS / filename).read_bytes())
            pins = load(CONTRACTS, "PINS.json")
            pins["files"]["rea.frame_v1.schema.json"] = "0" * 64
            (path / "PINS.json").write_text(json.dumps(pins))
            with patch("source.records.CONTRACTS", path):
                with self.assertRaisesRegex(ValueError, "contract pin mismatch: frame"):
                    Contracts()

    def test_negative_origin_and_repeated_pts_are_preserved(self):
        cases = [
            ([-40, -40, -40], [0, 0, 0], {"value": None, "reason":
             "insufficient distinct presentation times for cadence"}),
            ([-40, -40, 0], [0, 0, 40000], {"value": None, "reason":
             "insufficient distinct presentation times for cadence"}),
        ]
        for pts, times, vfr in cases:
            with self.subTest(pts=pts), tempfile.TemporaryDirectory() as directory:
                track = media.Track("file", "video/mp4", 0, Fraction(1, 1000), 1, 1, pts,
                                    "h264", "mov", "pts", None, "test", "a" * 64, 1, "packet_pts")
                path = Path(directory)
                record = INGEST.Recording(path, track, Contracts(), FrameQueue(), 200)
                for i in range(len(pts)):
                    record.accept(i, b"rgb")
                record.finish()
                self.assertIs(load(path, "clock.json")["irregular_pts"], True)
                self.assertEqual(load(path, "video_source.json")["vfr"], vfr)
                manifest = load(path, "frames.manifest.json")
                self.assertEqual(manifest["provenance"]["origin_pts"], pts[0])
                self.assertEqual([f["t_us"] for f in manifest["frames"]], times)
