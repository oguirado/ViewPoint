# SPDX-License-Identifier: AGPL-3.0-only
"""Owned fixtures for numbered media sampling and the two review schemas.

Everything here is authored in a temporary directory: 16x12 RGB frames with one
marker pixel at (3, 2), a picture lane of numbered PNGs and a lossless H.264 MP4
built from the same frames.  No lane on disk, no capture and no network is read.

The container half runs where the component's bounded decoder can run at all:
``source.media`` refuses to spawn a child outside the scoped PID namespace
(source/proc.py:30-50).  When this process is not already inside one, the case
descends through ``unshare`` exactly as ``source/tests/run_scoped.sh`` does and
returns the measured numbers; the assertions then run against those numbers, so a
green run means ffmpeg really decoded the fixture.  Nothing is skipped.
"""
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from review.media import sample, validate

COMPONENT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
FFMPEG = "/usr/bin/ffmpeg"
UNSHARE = shutil.which("unshare") or ""
SCOPED = "--scoped"
SCOPED_TIMEOUT = 45
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
WIDTH, HEIGHT = 16, 12
MARK = (3, 2)
#: Authored frames: (background, marker).  Frame 3 repeats frame 2 exactly.
FRAMES = [((255, 0, 0), (255, 255, 255)),
          ((0, 255, 0), (0, 0, 0)),
          ((0, 255, 0), (0, 0, 0)),
          ((0, 0, 255), (255, 255, 0))]
CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


def _chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def _filter(line, previous, kind, bpp):
    """Apply one PNG scanline filter to `line`; `previous` is the row above."""
    out = bytearray(len(line))
    for index, value in enumerate(line):
        left = line[index - bpp] if index >= bpp else 0
        above = previous[index]
        corner = previous[index - bpp] if index >= bpp else 0
        if kind == 0:
            predictor = 0
        elif kind == 1:
            predictor = left
        elif kind == 2:
            predictor = above
        elif kind == 3:
            predictor = (left + above) >> 1
        else:
            estimate = left + above - corner
            pa, pb, pc = (abs(estimate - left), abs(estimate - above), abs(estimate - corner))
            predictor = left if (pa <= pb and pa <= pc) else (above if pb <= pc else corner)
        out[index] = (value - predictor) & 0xFF
    return bytes(out)


def write_png(path, width, height, pixel, *, depth=8, colour=2, filter_type=0, extra=b""):
    """Write an owned PNG; `pixel(x, y)` returns one sample per channel."""
    path.parent.mkdir(parents=True, exist_ok=True)
    channels = CHANNELS[colour]
    sample_bytes = depth // 8
    bpp = channels * sample_bytes
    stride = width * bpp
    raw = bytearray()
    previous = bytes(stride)
    for y in range(height):
        line = bytearray()
        for x in range(width):
            for value in pixel(x, y):
                line += int(value).to_bytes(sample_bytes, "big")
        raw.append(filter_type)
        raw += _filter(bytes(line), previous, filter_type, bpp)
        previous = bytes(line)
    body = (PNG_SIGNATURE
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, colour, 0, 0, 0))
            + extra + _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _chunk(b"IEND", b""))
    path.write_bytes(body)
    return path


def png_bytes(width, height, pixel, **keywords):
    """Return PNG bytes without touching the filesystem."""
    with tempfile.TemporaryDirectory(dir=TEST_DIR) as name:
        return write_png(Path(name, "one.png"), width, height, pixel, **keywords).read_bytes()


def authored(x, y, frame):
    """Return the authored RGB triplet of frame `frame` (zero-based) at (x, y)."""
    background, marker = FRAMES[frame]
    return marker if (x, y) == MARK else background


def build_lane(root, filters=None, **keywords):
    """Author a one-based picture lane of the four owned frames."""
    root.mkdir(parents=True, exist_ok=True)
    for index in range(len(FRAMES)):
        kind = 0 if filters is None else filters[index]
        write_png(root / f"{index + 1:04d}.png", WIDTH, HEIGHT,
                  lambda x, y, i=index: authored(x, y, i), filter_type=kind, **keywords)
    return root


def write_gate(root, boxes):
    gate = {"schema": "rea.review.media.gate.v0", "film": [WIDTH, HEIGHT],
            "frames": [{"frame": n, "box": box} for n, box in boxes.items()]}
    (root / "gate.json").write_bytes(json.dumps(gate).encode())
    return gate


def triplet(pixels, x, y, width=WIDTH):
    """Return one RGB triplet from packed bytes."""
    start = (y * width + x) * 3
    return tuple(pixels[start:start + 3])


def encode_movie(sequence, destination, preset, comment):
    """Encode the authored PNG sequence losslessly; same pixels, chosen bytes."""
    done = subprocess.run([FFMPEG, "-y", "-v", "error", "-framerate", "10",
                           "-i", str(sequence / "f%d.png"), "-fps_mode", "passthrough",
                           "-c:v", "libx264rgb", "-qp", "0", "-preset", preset,
                           "-metadata", f"comment={comment}", str(destination)],
                          capture_output=True, timeout=60)
    if done.returncode != 0:
        raise AssertionError(f"ffmpeg could not author {destination.name}: "
                             f"{done.stderr.decode('utf-8', 'replace')[-400:]}")
    return destination


def namespaced():
    return "AF_PROC_BACKEND" in os.environ and "AF_PROC_PIDNS_PROC" in os.environ


def scoped_report(root):
    """Run the container path here, or descend into a scoped PID namespace once.

    `source.proc.require_namespace` demands a nested PID namespace whose outer
    procfs is reachable at fd 9 of namespace init, which is the descriptor
    ``source/tests/run_scoped.sh`` hands over (``9</proc``).  The same two
    conditions are established here, so the child proves the ladder rather than
    bypassing it.
    """
    root = Path(root)
    if namespaced():
        with patch.object(tempfile, "tempdir", str(root)):
            return container_report(root)
    if not UNSHARE or not Path(UNSHARE).is_file():
        raise AssertionError("the container fixture needs unshare to enter a scoped PID namespace")
    outer = os.open("/proc", os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.dup2(outer, 9)
    finally:
        os.close(outer)
    try:
        environment = dict(os.environ, PYTHONPATH=str(COMPONENT),
                           PYTHONDONTWRITEBYTECODE="1", AF_PROC_BACKEND="pidns",
                           AF_PROC_PIDNS_PROC="/proc/1/fd/9", TMPDIR=str(root))
        for name in ("PYTHONHOME", "PYTHONSTARTUP"):
            environment.pop(name, None)
        argv = [UNSHARE, "--user", "--map-root-user", "--pid", "--fork", "--mount-proc",
                "--kill-child", "--", sys.executable, "-B", "-m",
                "review.media.test_media", SCOPED, str(root)]
        done = subprocess.run(argv, env=environment, pass_fds=(9,), cwd=str(COMPONENT),
                              capture_output=True, timeout=SCOPED_TIMEOUT)
    finally:
        os.close(9)
    if done.returncode != 0:
        raise AssertionError("the scoped media child failed: "
                             f"{done.stderr.decode('utf-8', 'replace')[-1500:]}")
    return json.loads(done.stdout)


def container_report(root):
    """Report what the bounded decoder measured, from inside the namespace."""
    numbers = [2, 3, 4]
    report = {"kind": sample.media_kind(root / "a.mp4"), "media": {}, "refusals": {}}
    for name in ("a.mp4", "b.mp4"):
        media = root / name
        media_sha256, rasters = sample.media_info(media, numbers)
        frames = sample.sample(media, numbers)
        report["media"][name] = {
            "sha256": media_sha256,
            "rasters": rasters,
            "lengths": [len(pixels) for _, pixels in frames],
            "frames": [[n, sha256(pixels).hexdigest(),
                        triplet(pixels, 0, 0), triplet(pixels, *MARK),
                        triplet(pixels, WIDTH - 1, HEIGHT - 1)] for n, pixels in frames],
        }
        if name == "a.mp4":
            report["media"][name]["pixels_hex"] = [[n, pixels.hex()] for n, pixels in frames]
    for label, media, requested in (("ordinal_absent", root / "a.mp4", [9]),
                                    ("damaged_container", root / "cut.mp4", [1])):
        report["refusals"][label] = {}
        for operation in (sample.sample, sample.media_info):
            try:
                operation(media, requested)
            except sample.MediaRefused as exc:
                refusal = {"code": exc.code, "reason": exc.reason}
            else:
                raise AssertionError(f"{operation.__name__} accepted {label}")
            report["refusals"][label][operation.__name__] = refusal
    return report


class LaneTests(unittest.TestCase):
    """The numbered-PNG path: order, repeats, identity, gate and refusals."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=TEST_DIR)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lane = build_lane(self.root / "lane")
        write_gate(self.lane, dict.fromkeys(range(1, len(FRAMES) + 1)))

    def test_sample_is_ordered_one_based_and_landmarked(self):
        frames = sample.sample(self.lane, [1, 2, 4])
        self.assertEqual([n for n, _ in frames], [1, 2, 4])
        for ordinal, pixels in frames:
            self.assertIs(type(pixels), bytes)
            self.assertEqual(len(pixels), WIDTH * HEIGHT * 3)
            self.assertEqual(triplet(pixels, *MARK), FRAMES[ordinal - 1][1])
            self.assertEqual(triplet(pixels, 0, 0), FRAMES[ordinal - 1][0])
            self.assertEqual(triplet(pixels, WIDTH - 1, HEIGHT - 1), FRAMES[ordinal - 1][0])

    def test_equal_pixel_repeat_is_two_occurrences(self):
        frames = sample.sample(self.lane, [2, 3])
        self.assertEqual(len(frames), 2)
        self.assertEqual([n for n, _ in frames], [2, 3])
        self.assertEqual(frames[0][1], frames[1][1])

    def test_filters_and_16_bit_and_grey_decode(self):
        lane = build_lane(self.root / "filtered", filters=[0, 1, 2, 4])
        frames = dict(sample.sample(lane, [1, 2, 3, 4]))
        self.assertEqual(triplet(frames[2], *MARK), FRAMES[1][1])
        self.assertEqual(triplet(frames[4], *MARK), FRAMES[3][1])
        average = self.root / "average"
        write_png(average / "0001.png", 3, 2, lambda x, y: (x * 60, y * 90, 5),
                  filter_type=3)
        self.assertEqual(triplet(dict(sample.sample(average, [1]))[1], 2, 1, 3), (120, 90, 5))
        deep = self.root / "deep"
        write_png(deep / "0001.png", 2, 2,
                  lambda x, y: (0x1234 if (x, y) == (0, 0) else 0xFF00,
                               0x5678, 0x9ABC), depth=16)
        self.assertEqual(triplet(dict(sample.sample(deep, [1]))[1], 0, 0), (0x12, 0x56, 0x9A))
        grey = self.root / "grey"
        write_png(grey / "0001.png", 2, 1, lambda x, y: (200 if x else 10,), colour=0)
        self.assertEqual(triplet(dict(sample.sample(grey, [1]))[1], 1, 0), (200, 200, 200))

    def test_identity_binds_the_whole_lane(self):
        identity, rasters = sample.media_info(self.lane, [1])
        self.assertEqual(rasters, {1: (WIDTH, HEIGHT, None)})
        self.assertRegex(identity, r"^[0-9a-f]{64}$")
        self.assertEqual(identity, sample.media_info(self.lane, [4])[0])
        # Give frames 3 and 4 the same pixels in different bytes. Neither is
        # sampled, so only the bound manifest can notice the swap.
        write_png(self.lane / "0003.png", WIDTH, HEIGHT,
                  lambda x, y: authored(x, y, 3), extra=_chunk(b"tEXt", b"one\x00a"))
        write_png(self.lane / "0004.png", WIDTH, HEIGHT,
                  lambda x, y: authored(x, y, 3), extra=_chunk(b"tEXt", b"two\x00b"))
        self.assertEqual(dict(sample.sample(self.lane, [3, 4]))[3],
                         dict(sample.sample(self.lane, [3, 4]))[4])
        bound = sample.media_info(self.lane, [1, 2])[0]
        before = dict(sample.sample(self.lane, [1, 2]))
        left, right = self.lane / "0004.png", self.lane / "0003.png"
        swapped = left.read_bytes(), right.read_bytes()
        left.write_bytes(swapped[1])
        right.write_bytes(swapped[0])
        self.assertNotEqual(sample.media_info(self.lane, [1, 2])[0], bound)
        self.assertEqual(dict(sample.sample(self.lane, [1, 2])), before)
        after = dict(sample.sample(self.lane, [3, 4]))
        self.assertEqual(after[3], after[4])

    def test_png_changed_during_sampling_refuses(self):
        target = self.lane / "0002.png"
        original_read = sample._read

        def mutate_after_manifest(path):
            if path == target:
                # The replacement is another valid PNG with the same extent.
                path.write_bytes((self.lane / "0001.png").read_bytes())
            return original_read(path)

        with patch.object(sample, "_read", side_effect=mutate_after_manifest):
            with self.assertRaises(sample.MediaRefused) as caught:
                sample.sample(self.lane, [1, 2])
        self.assertEqual(caught.exception.code, "frames_changed")
        self.assertIn("0002.png", caught.exception.reason)

    def test_no_layout_refuses_view_raster(self):
        path = self.lane / "gate.json"
        path.unlink()
        for extent in ((4, 3), (WIDTH, HEIGHT)):
            with self.subTest(extent=extent):
                write_png(self.lane / "0001.png", *extent, lambda x, y: (1, 2, 3))
                with self.assertRaises(sample.MediaRefused) as caught:
                    sample.media_info(self.lane, [1])
                self.assertEqual(caught.exception.code, "crop_unverified")
                self.assertEqual(sample.sample(self.lane, [1]),
                                 ((1, b"\x01\x02\x03" * (extent[0] * extent[1])),))

    def test_gate_crop_is_reported_and_contradictions_refuse(self):
        first_crop = (4, 3, 8, 6)
        second_crop = (1, 2, 6, 6)
        write_png(self.lane / "0001.png", 4, 3, lambda x, y: (x * 10, y * 10, 7))
        write_png(self.lane / "0002.png", 5, 4, lambda x, y: (x * 20, y * 20, 8))
        path = self.lane / "gate.json"
        gate = write_gate(self.lane, {1: first_crop, 2: second_crop, 3: None, 4: None})
        identity, rasters = sample.media_info(self.lane, [1, 2, 3])
        self.assertEqual(rasters, {1: (WIDTH, HEIGHT, first_crop),
                                   2: (WIDTH, HEIGHT, second_crop),
                                   3: (WIDTH, HEIGHT, None)})
        frames = sample.sample(self.lane, [1, 2, 3])
        self.assertEqual([(n, len(pixels)) for n, pixels in frames],
                         [(1, 4 * 3 * 3), (2, 5 * 4 * 3), (3, WIDTH * HEIGHT * 3)])
        self.assertEqual(triplet(frames[0][1], 1, 1, 4), (10, 10, 7))
        self.assertEqual(triplet(frames[1][1], 1, 1, 5), (20, 20, 8))
        self.assertEqual(triplet(frames[2][1], *MARK), FRAMES[2][1])

        self.assertEqual(sample.media_info(self.lane, [1])[0], identity)
        gate["frames"][1]["box"] = [2, 3, 7, 7]
        path.write_bytes(json.dumps(gate).encode())
        self.assertNotEqual(sample.media_info(self.lane, [1])[0], identity)
        self.assertEqual(sample.media_info(self.lane, [2])[1][2], (WIDTH, HEIGHT, (2, 3, 7, 7)))
        self.assertEqual(sample.sample(self.lane, [1, 2, 3]), frames)

        gate["frames"][1]["box"] = [1, 2, 7, 6]
        path.write_bytes(json.dumps(gate).encode())
        for operation in (sample.media_info, sample.sample):
            with self.subTest(operation=operation.__name__, error="gate_mismatch"):
                with self.assertRaises(sample.MediaRefused) as caught:
                    operation(self.lane, [1, 2])
                self.assertEqual(caught.exception.code, "gate_mismatch")
                self.assertIn("frame 2", caught.exception.reason)
        del gate["frames"][1]
        path.write_bytes(json.dumps(gate).encode())
        for operation in (sample.media_info, sample.sample):
            with self.subTest(operation=operation.__name__, error="crop_absent"):
                with self.assertRaises(sample.MediaRefused) as caught:
                    operation(self.lane, [1, 2])
                self.assertEqual(caught.exception.code, "crop_absent")
                self.assertIn("frame 2", caught.exception.reason)

    def test_raster_keys_and_crops_survive_json(self):
        write_png(self.lane / "0001.png", 4, 3, lambda x, y: (1, 2, 3))
        write_gate(self.lane, {1: (4, 3, 8, 6), 2: None})
        _, rasters = sample.media_info(self.lane, [1, 2])
        serialized = json.loads(json.dumps(rasters))
        self.assertEqual(sample.rasters_from_json(serialized), rasters)
        for document in ({"01": serialized["1"]}, {"0": serialized["1"]},
                         {"1": [WIDTH, HEIGHT, [4, 3, 99, 6]]}):
            with self.subTest(document=document):
                with self.assertRaises(sample.MediaRefused) as caught:
                    sample.rasters_from_json(document)
                self.assertEqual(caught.exception.code, "raster_invalid")

    def test_invalid_frame_gate_records_refuse(self):
        path = self.lane / "gate.json"
        gate = {"schema": "rea.review.media.gate.v0", "film": [WIDTH, HEIGHT],
                "frames": [{"frame": 1, "box": None}]}
        cases = (
            ("gate_invalid", dict(gate, schema="rea.review.media.gate.v1")),
            ("gate_invalid", dict(gate, film=[0, HEIGHT])),
            ("gate_invalid", dict(gate, frames=[{"frame": True, "box": None}])),
            ("gate_invalid", dict(gate, frames=[{"frame": 1, "box": [8, 3, 4, 6]}])),
            ("gate_invalid", dict(gate, frames=[{"frame": 1, "box": [0, 0, WIDTH + 1, HEIGHT]}])),
            ("crop_duplicate", dict(gate, frames=gate["frames"] * 2)),
            ("gate_invalid", {"schema": gate["schema"], "film": gate["film"], "crop": None}),
        )
        for code, document in cases:
            with self.subTest(gate=document):
                path.write_bytes(json.dumps(document).encode())
                with self.assertRaises(sample.MediaRefused) as caught:
                    sample.media_info(self.lane, [1])
                self.assertEqual(caught.exception.code, code)
        path.unlink()
        path.mkdir()
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.media_info(self.lane, [1])
        self.assertEqual(caught.exception.code, "gate_invalid")

    def test_ordinal_refusals(self):
        cases = (("ordinal_absent", [9]), ("ordinal_absent", [1, 2, 7]),
                 ("ordinal_order", [2, 1]), ("ordinal_order", [1, 1]),
                 ("ordinal_invalid", [0]), ("ordinal_invalid", []),
                 ("ordinal_invalid", ["1"]), ("ordinal_invalid", [True]))
        for code, numbers in cases:
            with self.subTest(numbers=numbers):
                with self.assertRaises(sample.MediaRefused) as caught:
                    sample.sample(self.lane, numbers)
                self.assertEqual(caught.exception.code, code)
                with self.assertRaises(sample.MediaRefused):
                    sample.media_info(self.lane, numbers)

    def test_lane_and_png_refusals(self):
        empty = self.root / "empty"
        empty.mkdir()
        (empty / "notes.txt").write_bytes(b"not a frame")
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample(empty, [1])
        self.assertEqual(caught.exception.code, "frames_empty")
        zero = build_lane(self.root / "zero")
        write_png(zero / "0000.png", 2, 2, lambda x, y: (1, 2, 3))
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample(zero, [1])
        self.assertEqual(caught.exception.code, "frames_zero_based")
        truncated = self.root / "truncated"
        truncated.mkdir()
        (truncated / "0001.png").write_bytes(png_bytes(2, 2, lambda x, y: (9, 9, 9))[:-20])
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample(truncated, [1])
        self.assertEqual(caught.exception.code, "png_invalid")
        palette = self.root / "palette"
        palette.mkdir()
        (palette / "0001.png").write_bytes(
            PNG_SIGNATURE
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 3, 0, 0, 0))
            + _chunk(b"PLTE", b"\x00\x00\x00\xff\xff\xff")
            + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x01\x00\x01"))
            + _chunk(b"IEND", b""))
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample(palette, [1])
        self.assertEqual(caught.exception.code, "png_unsupported")

    def test_lane_resource_limits(self):
        first = self.lane / "0001.png"
        with patch.object(sample.bounded, "MAX_FRAMES", 1):
            with self.assertRaises(sample.MediaRefused) as caught:
                sample.sample(self.lane, [1])
        self.assertEqual(caught.exception.code, "frames_limit")
        with patch.object(sample.bounded, "MAX_INPUT", first.stat().st_size - 1):
            with self.assertRaises(sample.MediaRefused) as caught:
                sample.media_info(self.lane, [1])
        self.assertEqual(caught.exception.code, "media_too_large")

    def test_png_wrong_decoder_extent_refuses(self):
        with patch.object(sample, "_decode_png", return_value=b"\0"):
            with self.assertRaises(sample.MediaRefused) as caught:
                sample.sample(self.lane, [1])
        self.assertEqual(caught.exception.code, "raster_extent")

    def test_container_decoder_incomplete_and_wrong_extent_refuse(self):
        path = self.root / "fixture.mp4"
        path.touch()
        track = SimpleNamespace(pts=[0], width=WIDTH, height=HEIGHT)

        def partial_frame(_path, _track, accept, **_options):
            accept(0, b"\0")

        for code, decode in (("decode_incomplete", lambda *_args, **_options: None),
                             ("decode_extent", partial_frame)):
            with self.subTest(code=code):
                with patch.object(sample, "_staged", return_value=nullcontext((path, "", track))):
                    with patch.object(sample.bounded, "decode", side_effect=decode):
                        with self.assertRaises(sample.MediaRefused) as caught:
                            sample.sample(path, [1])
                self.assertEqual(caught.exception.code, code)

    def test_media_kind_and_live_refusals(self):
        self.assertEqual(sample.media_kind(self.lane), "frames_dir")
        single = self.root / "one.png"
        single.write_bytes(png_bytes(2, 2, lambda x, y: (1, 2, 3)))
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.media_kind(single)
        self.assertEqual(caught.exception.code, "media_kind")
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample("rtsp://example.invalid/take", [1])
        self.assertEqual(caught.exception.code, "media_not_local")
        with self.assertRaises(sample.MediaRefused) as caught:
            sample.sample(self.root / "absent.mp4", [1])
        self.assertEqual(caught.exception.code, "media_missing")
        self.assertIsNone(sample.refuse_live(sample.OFFLINE_SEAT))
        for seat, level in (("vision_pool", "quick"), ("capsule_capture", "quick"),
                            (sample.OFFLINE_SEAT, "full")):
            row = sample.refuse_live(seat, level)
            self.assertEqual(row, {"seat": seat, "literal": sample.LIVE_PARKED})
        with self.assertRaises(ValueError):
            sample.refuse_live("")


class ContainerTests(unittest.TestCase):
    """The container path, measured inside a scoped PID namespace."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=TEST_DIR)
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        sequence = root / "sequence"
        sequence.mkdir()
        for index in range(len(FRAMES)):
            write_png(sequence / f"f{index + 1}.png", WIDTH, HEIGHT,
                      lambda x, y, i=index: authored(x, y, i))
        cls.a = encode_movie(sequence, root / "a.mp4", "ultrafast", "authored-a")
        cls.b = encode_movie(sequence, root / "b.mp4", "veryslow", "authored-b")
        damaged = root / "cut.mp4"
        data = cls.a.read_bytes()
        damaged.write_bytes(data[:len(data) // 2])
        cls.root = root
        cls.report = scoped_report(root)

    def test_media_kind_is_container(self):
        self.assertEqual(self.report["kind"], "container")

    def test_occurrence_order_landmarks_and_repeats(self):
        record = self.report["media"]["a.mp4"]
        self.assertEqual([row[0] for row in record["frames"]], [2, 3, 4])
        self.assertEqual(record["lengths"], [WIDTH * HEIGHT * 3] * 3)
        for ordinal, _digest, corner, mark, far in record["frames"]:
            background, marker = (list(value) for value in FRAMES[ordinal - 1])
            self.assertEqual(corner, background)
            self.assertEqual(mark, marker)
            self.assertEqual(far, background)
        self.assertEqual(record["frames"][0][1], record["frames"][1][1])
        self.assertNotEqual(record["frames"][1][1], record["frames"][2][1])
        self.assertEqual(sample.rasters_from_json(record["rasters"]),
                         dict.fromkeys((2, 3, 4), (WIDTH, HEIGHT, None)))

    def test_numbered_pngs_and_mp4_match_byte_for_byte(self):
        lane = build_lane(self.root / "numbered-parity")
        expected = sample.sample(lane, [2, 3, 4])
        decoded = tuple((n, bytes.fromhex(pixels)) for n, pixels in
                        self.report["media"]["a.mp4"]["pixels_hex"])
        self.assertEqual(decoded, expected)

    def test_identity_is_the_finalized_bytes(self):
        a, b = self.report["media"]["a.mp4"], self.report["media"]["b.mp4"]
        self.assertEqual(a["sha256"], sha256(self.a.read_bytes()).hexdigest())
        self.assertEqual(b["sha256"], sha256(self.b.read_bytes()).hexdigest())
        self.assertNotEqual(a["sha256"], b["sha256"])
        self.assertEqual([row[1] for row in a["frames"]], [row[1] for row in b["frames"]])

    def test_container_refusals(self):
        refusals = self.report["refusals"]
        for operation in ("sample", "media_info"):
            with self.subTest(operation=operation):
                self.assertEqual(refusals["ordinal_absent"][operation]["code"], "ordinal_absent")
                damaged = refusals["damaged_container"][operation]
                self.assertEqual(damaged["code"], "container_incomplete")
                self.assertIn("finalized MOV/MP4 metadata", damaged["reason"])


def questions_document(*rows):
    return {"schema": "rea.review.questions.v0", "questions": list(rows)}


def question(identifier="plate_free", kind="plate_free", first=120, last=168, **extra):
    row = {"id": identifier, "kind": kind, "shots": ["S01"], "frames": [first, last]}
    row.update(extra)
    return row


def evidence(frame=132, bbox=(10, 20, 30, 50), value=3.1, threshold=2.0,
             metric="face_area_pct", image="evidence/face_f132.png"):
    return {"frame": frame, "bbox": list(bbox), "metric": metric, "value": value,
            "threshold": threshold, "image": image}


def crosscheck(projected=(100.0, 100.0), observed=(103.0, 104.0), tolerance=6.0, error=None):
    if error is None:
        error = (sum((o - p) ** 2 for o, p in zip(observed, projected))) ** 0.5
    return {"fact": "eye_axis_L", "projected_px": list(projected),
            "observed_px": list(observed), "error_px": error, "tolerance_px": tolerance}


def result_row(identifier, verdict="pass", rows=None, crosses=None, confidence=0.9,
               reason="one sentence"):
    row = {"id": identifier, "verdict": verdict, "confidence": confidence,
           "evidence": [evidence()] if rows is None else rows, "reason": reason}
    if crosses is not None:
        row["facts_crosscheck"] = crosses
    return row


def result_document(rows, verdict="pass", frames=(120, 168, 1), level="quick"):
    digest = "a" * 64
    return {"schema": "rea.review.result.v0", "level": level, "verdict": verdict,
            "inputs": {"media_sha256": digest, "facts_sha256": None,
                       "questions_sha256": digest, "frames": list(frames)},
            "tools": [{"name": "video-rea", "version": "0.0.0",
                       "commit": "b" * 40}],
            "results": list(rows)}


class QuestionsTests(unittest.TestCase):
    """`load_questions`: the questions schema, unique ids and inclusive ranges."""

    def test_valid_document_loads_and_digests(self):
        raw = json.dumps(questions_document(question(subject="hero", params={}))).encode()
        loaded = validate.load_questions(raw)
        self.assertEqual(loaded["questions"][0]["id"], "plate_free")
        self.assertEqual(validate.questions_digest(raw), sha256(raw).hexdigest())

    def test_empty_questions_refuse(self):
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.load_questions(json.dumps(questions_document()).encode())
        self.assertEqual(caught.exception.code, "questions_invalid")
        self.assertEqual(caught.exception.exit_code, 3)

    def test_duplicate_question_ids_refuse(self):
        base = question()
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.load_questions(json.dumps(questions_document(base, dict(base))).encode())
        self.assertEqual(caught.exception.code, "duplicate_id")

    def test_reversed_inclusive_question_range_refuses(self):
        document = questions_document(question(first=168, last=120))
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.load_questions(json.dumps(document).encode())
        self.assertEqual(caught.exception.code, "range_reversed")

    def test_question_schema_refusals(self):
        base = question()
        cases = ({"schema": "rea.review.questions.v1", "questions": [base]},
                 questions_document(dict(base, unknown=1)),
                 questions_document(dict(base, frames=[120])),
                 questions_document(dict(base, frames=[True, 168])),
                 questions_document(dict(base, shots=["S01", "S01"])),
                 questions_document(dict(base, id="trailing\n")),
                 questions_document(dict(base, kind="not_a_kind")))
        for document in cases:
            with self.subTest(document=document):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.load_questions(json.dumps(document).encode())
                self.assertEqual(caught.exception.code, "questions_invalid")

    def test_draft_kinds_refuse_at_quick_dispatch(self):
        kinds = ("face_readable", "gaze_matches_facts", "action_reads", "artefact_free",
                 "continuity_across_cut", "custom")
        for kind in kinds:
            with self.subTest(kind=kind):
                document = questions_document(question(), question("draft", kind))
                raw = json.dumps(document).encode()
                with self.assertRaises(validate.QuickRefused) as caught:
                    validate.load_questions(raw)
                self.assertEqual(caught.exception.code, "draft_kind")
                self.assertEqual(caught.exception.exit_code, 5)
                self.assertEqual(caught.exception.refusals,
                                 [{"seat": kind, "literal": "LIVE_EXECUTION_PARKED"}])
                self.assertIn(f"draft ({kind})", caught.exception.reason)

                invalid = questions_document(question("same", kind), question("same", kind))
                with self.assertRaises(validate.ContractRefused) as invalid_caught:
                    validate.load_questions(json.dumps(invalid).encode())
                self.assertEqual(invalid_caught.exception.exit_code, 3)
                self.assertEqual(invalid_caught.exception.code, "duplicate_id")

    def test_draft_cannot_be_credited_by_quick_result(self):
        questions = questions_document(question("draft", "custom"))
        document = result_document([result_row("draft")])
        for candidate in (questions, json.dumps(questions).encode()):
            with self.subTest(candidate=candidate):
                with self.assertRaises(validate.QuickRefused) as caught:
                    validate.check_result(document, candidate)
                self.assertEqual(caught.exception.code, "draft_kind")

    def test_json_hygiene(self):
        for raw in (b'{"schema":"rea.review.questions.v0","schema":"x","questions":[]}',
                    b'{"schema":"rea.review.questions.v0","questions":[{"id":"a","kind":'
                    b'"custom","shots":["S01"],"frames":[1,2],"params":{"v":NaN}}]}',
                    b'{"schema":"rea.review.questions.v0","questions":[{"id":"a","kind":'
                    b'"custom","shots":["S01"],"frames":[1,2],"params":{"v":1e400}}]}',
                    b"not json"):
            with self.subTest(raw=raw[:24]):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.load_questions(raw)
                self.assertEqual(caught.exception.code, "questions_invalid")
                self.assertTrue(caught.exception.reason)


class ResultTests(unittest.TestCase):
    """`check_result`: ids, inclusive ranges, finite numbers, crosschecks, aggregate."""

    def setUp(self):
        self.questions = validate.load_questions(json.dumps(questions_document(
            question(), question("gaze", "gaze_on_target"))).encode())

    def passing(self):
        return result_document([
            result_row("plate_free"),
            result_row("gaze", crosses=[crosscheck()]),
        ])

    def test_pass_summary(self):
        summary = validate.check_result(self.passing(), self.questions)
        self.assertEqual(summary, {"verdict": "pass",
                                   "results": {"plate_free": "pass", "gaze": "pass"}})

    def test_refused_seat_cannot_be_credited_as_pass(self):
        document = self.passing()
        document["level"] = "full"
        document["refusals"] = [sample.refuse_live("vision_pool", "full")]
        for verdict, declared in (("pass", "pass"), ("pass", "incomplete"),
                                  ("unknown", "pass")):
            with self.subTest(verdict=verdict, declared=declared):
                document["results"][0]["verdict"] = verdict
                document["verdict"] = declared
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, "refusal_credited")
                self.assertIn("vision_pool", caught.exception.reason)
                self.assertIn("LIVE_EXECUTION_PARKED", caught.exception.reason)
        for verdict, declared in (("unknown", "incomplete"), ("fail", "fail")):
            with self.subTest(verdict=verdict, declared=declared):
                document["results"][0]["verdict"] = verdict
                document["verdict"] = declared
                self.assertEqual(validate.check_result(document, self.questions),
                                 {"verdict": declared,
                                  "results": {"plate_free": verdict, "gaze": "pass"}})

    def test_boundary_frames_of_the_inclusive_range(self):
        for frame in (120, 168):
            document = self.passing()
            document["results"][0]["evidence"][0]["frame"] = frame
            self.assertEqual(validate.check_result(document, self.questions)["verdict"], "pass")
        document = self.passing()
        document["results"][0]["evidence"][0]["frame"] = 119
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(document, self.questions)
        self.assertEqual(caught.exception.code, "evidence_frame_outside_range")

    def test_aggregate_is_fail_before_incomplete_before_pass(self):
        self.assertEqual(validate.aggregate(["pass"]), "pass")
        self.assertEqual(validate.aggregate(["pass", "unknown"]), "incomplete")
        self.assertEqual(validate.aggregate(["pass", "fail", "unknown"]), "fail")
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.aggregate([])
        self.assertEqual(caught.exception.code, "results_empty")
        for verdicts, declared in ((("pass", "unknown"), "incomplete"),
                                    (("pass", "fail"), "fail")):
            document = self.passing()
            for row, verdict in zip(document["results"], verdicts):
                row["verdict"] = verdict
            document["verdict"] = declared
            self.assertEqual(validate.check_result(document, self.questions)["verdict"], declared)
            document["verdict"] = "pass"
            with self.assertRaises(validate.ContractRefused) as caught:
                validate.check_result(document, self.questions)
            self.assertEqual(caught.exception.code, "verdict_aggregate")

    def test_unknown_is_never_counted_as_pass(self):
        document = self.passing()
        document["results"][0]["verdict"] = "unknown"
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(document, self.questions)
        self.assertEqual(caught.exception.code, "verdict_aggregate")
        self.assertIn("incomplete", caught.exception.reason)

    def test_id_refusals(self):
        duplicate = self.passing()
        duplicate["results"].append(result_row("plate_free"))
        missing = self.passing()
        missing["results"].pop()
        extra = self.passing()
        extra["results"].append(result_row("unknown_question"))
        empty = self.passing()
        empty["results"] = []
        for code, document in (("duplicate_id", duplicate), ("id_mismatch", missing),
                               ("id_mismatch", extra), ("result_invalid", empty)):
            with self.subTest(code=code):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, code)

    def test_crosscheck_refusals(self):
        mismatched = self.passing()
        mismatched["results"][1]["facts_crosscheck"][0]["error_px"] = 0.0
        tolerant = self.passing()
        tolerant["results"][1]["facts_crosscheck"][0]["tolerance_px"] = 1.0
        absent = self.passing()
        absent["results"][1]["facts_crosscheck"] = []
        for code, document in (("crosscheck_error_mismatch", mismatched),
                               ("crosscheck_outside_tolerance", tolerant),
                               ("crosscheck_missing", absent)):
            with self.subTest(code=code):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, code)
        exact = self.passing()
        exact["results"][1]["facts_crosscheck"][0]["tolerance_px"] = 5.0
        self.assertEqual(validate.check_result(exact, self.questions)["verdict"], "pass")
        failing = self.passing()
        failing["results"][1]["verdict"] = "fail"
        failing["results"][1]["facts_crosscheck"] = [
            crosscheck(projected=(10.0, 10.0), observed=(40.0, 50.0), tolerance=6.0)]
        failing["verdict"] = "fail"
        self.assertEqual(validate.check_result(failing, self.questions)["verdict"], "fail")

    def test_implemented_kinds_require_crosscheck_for_projection(self):
        for kind in ("face_centred", "eye_symmetry", "plate_free", "gaze_on_target", "contact_reads"):
            with self.subTest(kind=kind):
                raw = json.dumps(questions_document(question(kind, kind))).encode()
                questions = validate.load_questions(raw)
                result = result_row(kind, crosses=[])
                document = result_document([result])
                if kind != "plate_free":
                    with self.assertRaises(validate.ContractRefused) as caught:
                        validate.check_result(document, questions)
                    self.assertEqual(caught.exception.code, "crosscheck_missing")
                    result["facts_crosscheck"] = [crosscheck()]
                self.assertEqual(validate.check_result(document, questions)["verdict"], "pass")

    def test_gaze_matches_facts_requires_crosscheck_at_full_level(self):
        kind = "gaze_matches_facts"
        questions = questions_document(question(kind, kind))
        result = result_row(kind)
        document = result_document([result], level="full")
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(document, questions)
        self.assertEqual(caught.exception.code, "crosscheck_missing")

        result["facts_crosscheck"] = [crosscheck()]
        self.assertEqual(validate.check_result(document, questions),
                         {"verdict": "pass", "results": {kind: "pass"}})

        document["level"] = "quick"
        with self.assertRaises(validate.QuickRefused) as caught:
            validate.check_result(document, questions)
        self.assertEqual(caught.exception.code, "draft_kind")

    def test_schema_refusals_report_keyword_and_dotted_instance_path(self):
        missing_root_field = self.passing()
        del missing_root_field["tools"]
        extra_root_field = self.passing()
        extra_root_field["unexpected"] = True
        no_evidence = result_row("plate_free", rows=[])
        oversize_bbox = result_row("plate_free", rows=[evidence(bbox=(10, 20, 30, 50, 60))])
        negative_bbox = result_row("plate_free", rows=[evidence(bbox=(-1, 20, 30, 50))])
        empty_metric = result_row("plate_free", rows=[evidence(metric="")])
        oversize_id = result_row("a" * 65)
        high_confidence = result_row("plate_free", confidence=2.0)
        cases = (
            (missing_root_field, "<document> (required)"),
            (extra_root_field, "<document> (additionalProperties)"),
            (result_document([no_evidence]), "results.0.evidence (minItems)"),
            (result_document([oversize_bbox]), "results.0.evidence.0.bbox (maxItems)"),
            (result_document([negative_bbox]), "results.0.evidence.0.bbox.0 (minimum)"),
            (result_document([empty_metric]), "results.0.evidence.0.metric (minLength)"),
            (result_document([oversize_id]), "results.0.id (maxLength)"),
            (result_document([high_confidence]), "results.0.confidence (maximum)"),
        )
        for document, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, "result_invalid")
                self.assertEqual(caught.exception.reason, f"review.json rejected {diagnostic}")

    def test_evidence_and_crosscheck_fields_are_exact(self):
        for field, required in (("evidence", "image"), ("facts_crosscheck", "observed_px")):
            for keyword in ("required", "additionalProperties"):
                with self.subTest(field=field, keyword=keyword):
                    document = self.passing()
                    row = document["results"][1][field][0]
                    if keyword == "required":
                        del row[required]
                    else:
                        row["unexpected"] = 0
                    with self.assertRaises(validate.ContractRefused) as caught:
                        validate.check_result(document, self.questions)
                    self.assertEqual(caught.exception.code, "result_invalid")
                    self.assertEqual(caught.exception.reason,
                                     f"review.json rejected results.1.{field}.0 ({keyword})")

    def test_nonfinite_metrics_and_derived_distance_refuse(self):
        for metric, value in (("value", float("nan")), ("threshold", float("inf"))):
            with self.subTest(metric=metric):
                document = self.passing()
                document["results"][0]["evidence"][0][metric] = value
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, "measurement_not_finite")
        document = self.passing()
        document["results"][1]["facts_crosscheck"] = [
            crosscheck(projected=(-1e308, 0), observed=(1e308, 0), error=0)]
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(document, self.questions)
        self.assertEqual(caught.exception.code, "measurement_not_finite")

    def test_crosscheck_reported_error_cannot_hide_a_tolerance_breach(self):
        document = self.passing()
        document["results"][1]["facts_crosscheck"] = [
            crosscheck(projected=(0, 0), observed=(1.0000005, 0), tolerance=1, error=1)]
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(document, self.questions)
        self.assertEqual(caught.exception.code, "crosscheck_outside_tolerance")

    def test_evidence_and_measurement_refusals(self):
        degenerate = self.passing()
        degenerate["results"][0]["evidence"][0]["bbox"] = [5, 5, 5, 9]
        escaping = self.passing()
        escaping["results"][0]["evidence"][0]["image"] = "../outside.png"
        absolute = self.passing()
        absolute["results"][0]["evidence"][0]["image"] = "/absolute/outside.png"
        bounded = self.passing()
        bounded["results"][0]["confidence"] = float("inf")
        no_evidence = self.passing()
        no_evidence["results"][0]["evidence"] = []
        for code, document in (("bbox_degenerate", degenerate),
                               ("evidence_image_escapes", escaping),
                               ("evidence_image_escapes", absolute),
                               ("result_invalid", bounded),
                               ("result_invalid", no_evidence)):
            with self.subTest(code=code):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, code)

    def test_document_level_refusals(self):
        reversed_inputs = self.passing()
        reversed_inputs["inputs"]["frames"] = [168, 120, 2]
        wrong_schema = self.passing()
        wrong_schema["schema"] = "rea.review.result.v1"
        short_digest = self.passing()
        short_digest["inputs"]["media_sha256"] = "abc"
        trailing_digest = self.passing()
        trailing_digest["inputs"]["media_sha256"] += "\n"
        bad_commit = self.passing()
        bad_commit["tools"][0]["commit"] = "main"
        for code, document in (("frames_reversed", reversed_inputs),
                               ("result_invalid", wrong_schema),
                               ("result_invalid", trailing_digest),
                               ("result_invalid", short_digest),
                               ("result_invalid", bad_commit)):
            with self.subTest(code=code):
                with self.assertRaises(validate.ContractRefused) as caught:
                    validate.check_result(document, self.questions)
                self.assertEqual(caught.exception.code, code)

    def test_raw_bytes_accepted_and_questions_are_enforced(self):
        raw = json.dumps(self.passing()).encode()
        self.assertEqual(validate.check_result(raw, self.questions)["verdict"], "pass")
        questions_raw = json.dumps(questions_document(
            question(), question("gaze", "gaze_on_target"))).encode()
        self.assertEqual(validate.check_result(raw, questions_raw)["verdict"], "pass")
        wider = questions_document(question(first=1, last=400), question("gaze", "gaze_on_target"))
        self.assertEqual(validate.check_result(self.passing(), wider)["verdict"], "pass")
        narrowed = questions_document(question(first=140, last=400),
                                      question("gaze", "gaze_on_target"))
        with self.assertRaises(validate.ContractRefused) as caught:
            validate.check_result(self.passing(), narrowed)
        self.assertEqual(caught.exception.code, "evidence_frame_outside_range")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == SCOPED:
        json.dump(container_report(Path(sys.argv[2])), sys.stdout, sort_keys=True)
        sys.stdout.write("\n")
        sys.exit(0)
    unittest.main()
