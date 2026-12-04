"""Unit and CLI tests for vadapt.vserve persistent C2 JSON-lines server."""
import contextlib
import errno
import hashlib
import io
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
from unittest import mock
import zlib

import numpy as np

from vadapt import cu_describe, ramws, rtring, vserve
from visioncore.errors import RC_CLASSES, VqaError


def make_png(width=96, height=80, rect=None, color=b"\xff\xff\xff", rects=()):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    pixels = bytearray(width * height * 3)
    for x, y, w, h in ((rect,) if rect else ()) + tuple(rects):
        for row in range(y, y + h):
            offset = (row * width + x) * 3
            pixels[offset:offset + w * 3] = color * w
    raw = b"".join(b"\0" + pixels[y * width * 3:(y + 1) * width * 3] for y in range(height))
    encoded = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw))
               + chunk(b"IEND", b""))
    return encoded, bytes(pixels)


@contextlib.contextmanager
def ram_png(data):
    fd = os.memfd_create("vserve-test-png")
    try:
        os.write(fd, data)
        yield fd, "/proc/self/fd/%d" % fd
    finally:
        os.close(fd)


class BoundedInput(io.BytesIO):
    """Stream wrapper verifying that no read/readline exceeds the configured bound."""

    def __init__(self, value, maximum):
        super().__init__(value)
        self.maximum = maximum
        self.calls = []

    def _check(self, size):
        if type(size) is not int or not 0 < size <= self.maximum:
            raise AssertionError("control input attempted an unbounded or oversized read: %r" % (size,))
        self.calls.append(size)

    def readline(self, size=-1):
        self._check(size)
        return super().readline(size)

    def read(self, size=-1):
        self._check(size)
        return super().read(size)


class TestVServeUnit(unittest.TestCase):
    def setUp(self):
        self.assertIn(ramws.is_ram_fs("/dev/shm"), ramws.RAM_FS)
        self.shm_dir = Path(tempfile.mkdtemp(prefix="vserve_ut_", dir="/dev/shm"))
        self.cu_root = Path("/dev/shm/vqa-cu")
        self.cu_root.mkdir(exist_ok=True)
        self.cu_dir = Path(tempfile.mkdtemp(prefix="vserve_cu_", dir=self.cu_root))

    def tearDown(self):
        shutil.rmtree(self.shm_dir, ignore_errors=True)
        shutil.rmtree(self.cu_dir, ignore_errors=True)

    def test_diff_stage_rows_by_describe_path(self):
        prev_png, prev_rgb = make_png()
        cur_png, cur_rgb = make_png(rect=(16, 16, 32, 32))
        cur_raw = self.shm_dir / "current.rgb"
        cur_raw.write_bytes(cur_rgb)
        lease = "a" * 32
        generation = 1
        with contextlib.ExitStack() as stack:
            _, prev_path = stack.enter_context(ram_png(prev_png))
            _, cur_path = stack.enter_context(ram_png(cur_png))
            workspace = stack.enter_context(ramws.open_run(
                "stamp", "case", 1 << 20, tool="vserve_unit", root=self.shm_dir,
                statvfs=lambda _: SimpleNamespace(f_bavail=ramws.FREE_MIN + (1 << 20), f_frsize=1),
            ))
            ring = stack.enter_context(rtring.RingWriter(workspace, 2, 96, 80))
            with ring.path.open("r+b") as stream:
                os.pwrite(stream.fileno(), struct.pack("<Q", generation), rtring._GENERATION_OFF)
            for rgb in (prev_rgb, cur_rgb):
                ring.publish(np.frombuffer(rgb, dtype=np.uint8).reshape(80, 96, 3))
            ref = dict(path=str(ring.path), lease=lease, generation=generation)
            raw = dict(path=str(cur_raw), width=96, height=80)
            cases = (
                ("png", {"frame": cur_path}, {"prev": prev_path}),
                ("raw", {"frame_raw": raw}, {"prev_raw": raw}),
                ("leased_ring", {"ring": dict(ref, index=1)}, {"prev_ring": dict(ref, index=0)}),
                ("session_prev", {"frame": cur_path, "session_id": "stamp"}, {"use_session_prev": True}),
            )
            for transport, current, previous in cases:
                for enabled, has_prev in ((True, True), (True, False), (False, True)):
                    with self.subTest(transport=transport, enabled=enabled, has_prev=has_prev):
                        stage_file = self.shm_dir / "stages.jsonl"
                        stage_file.unlink(missing_ok=True)
                        mark_file = self.cu_dir / "marks.png"
                        mark_file.unlink(missing_ok=True)
                        expected_rows = int(enabled and has_prev)

                        def read_stages():
                            cu_describe._flush_diff_stages(stage_file)
                            if not stage_file.exists():
                                return []
                            return [json.loads(line) for line in stage_file.read_text().splitlines()]

                        def annotate_marks(_frame, marks, **_kwargs):
                            self.assertEqual(len(read_stages()), expected_rows)
                            return marks

                        with (
                            mock.patch.object(cu_describe, "_DIFF_STAGE_PATH", stage_file if enabled else None),
                            mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()),
                            mock.patch.object(cu_describe, "ocr_annotate_marks", side_effect=annotate_marks) as png_ocr,
                            mock.patch.object(vserve, "ocr_annotate_marks", side_effect=annotate_marks) as rgb_ocr,
                        ):
                            engine = vserve.VServeEngine(ring_binding=(str(ring.path), lease))
                            if transport == "session_prev":
                                prime = engine.handle(dict(request_id=1, frame=prev_path, session_id="stamp"))
                                self.assertIsNone(prime["changed"])
                                self.assertEqual(read_stages(), [])
                            request = dict(request_id=2, marks_out=str(mark_file), ocr_marks=True, **current)
                            if has_prev:
                                request.update(previous)
                            result = engine.handle(request)
                            engine.close()
                            self.assertIs(result["changed"], (transport != "raw") if has_prev else None)
                            self.assertEqual(png_ocr.call_count + rgb_ocr.call_count, 1)
                            rows = read_stages()
                            self.assertEqual([row["stage"] for row in rows], ["diff_result_ready"] * expected_rows)
                            self.assertEqual(stage_file.exists(), bool(expected_rows))

    def test_diff_stage_sink_failures_and_recovery(self):
        class TrackingBuffer(bytearray):
            peak = 0

            def extend(self, record):
                super().extend(record)
                self.peak = max(self.peak, len(self))

        png, rgb = make_png(width=16, height=16)
        raw_path = self.shm_dir / "current.rgb"
        raw_path.write_bytes(rgb)
        raw = dict(path=str(raw_path), width=16, height=16)
        with ram_png(png) as (_, png_path):
            cases = (
                ("read_only", {"frame": png_path, "prev": png_path}),
                ("enospc", {"frame_raw": raw, "prev_raw": raw}),
            )
            for failure, frames in cases:
                with self.subTest(failure=failure):
                    directory = self.shm_dir / failure
                    directory.mkdir(mode=0o500 if failure == "read_only" else 0o700)
                    stage_file = directory / "stages.jsonl"
                    request = (json.dumps(dict(request_id=1, **frames)) + "\n").encode()
                    buffer = TrackingBuffer()
                    now = 10
                    os_open, os_write = os.open, os.write
                    attempts = []
                    failing = True

                    def open_sink(name, flags, *args, **kwargs):
                        if name == stage_file.name:
                            attempts.append("open")
                            if failing and failure == "read_only":
                                raise PermissionError(errno.EACCES, "read-only directory")
                        return os_open(name, flags, *args, **kwargs)

                    def write_sink(fd, data):
                        if failing and failure == "enospc":
                            raise OSError(errno.ENOSPC, "disk full")
                        return os_write(fd, data)

                    with (
                        mock.patch.object(cu_describe, "_DIFF_STAGE_PATH", stage_file),
                        mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", buffer),
                        mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
                        mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
                        mock.patch.object(cu_describe.time, "monotonic", side_effect=lambda: now),
                        mock.patch.object(os, "open", side_effect=open_sink),
                        mock.patch.object(os, "write", side_effect=write_sink),
                    ):
                        def serve(count):
                            out = io.StringIO()
                            vserve.serve(vserve.VServeEngine(), io.BytesIO(request * count), out)
                            replies = [json.loads(line) for line in out.getvalue().splitlines()]
                            self.assertEqual(len(replies), count)
                            self.assertEqual({reply["code"] for reply in replies}, {"OK"})
                            self.assertEqual({reply["result"]["changed"] for reply in replies}, {False})

                        serve(10_000)
                        self.assertEqual(len(attempts), 1)
                        self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 10_000)
                        self.assertFalse(buffer)
                        self.assertGreaterEqual(buffer.peak, cu_describe._DIFF_STAGE_BATCH)
                        self.assertLess(buffer.peak, cu_describe._DIFF_STAGE_BATCH + 1024)
                        if stage_file.exists():
                            self.assertEqual(stage_file.read_bytes(), b"")

                        directory.chmod(0o700)
                        failing = False
                        now += 2
                        serve(1)
                        self.assertEqual(len(attempts), 1)
                        cu_describe._flush_diff_stages(stage_file)
                        self.assertEqual(len(attempts), 2)
                        self.assertFalse(buffer)
                        self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 10_000)
                        rows = [json.loads(line) for line in stage_file.read_bytes().splitlines()]
                        self.assertEqual([row["stage"] for row in rows], ["diff_result_ready"])

    def test_diff_stage_partial_write_preserves_whole_rows(self):
        class TrackingBuffer(bytearray):
            peak = 0
            record_size = 0

            def extend(self, record):
                super().extend(record)
                self.peak = max(self.peak, len(self))
                self.record_size = max(self.record_size, len(record))

        _, rgb = make_png(width=16, height=16)
        frame = self.shm_dir / "partial.rgb"
        frame.write_bytes(rgb)
        raw = dict(path=str(frame), width=16, height=16)
        request = (json.dumps(dict(request_id=1, frame_raw=raw, prev_raw=raw)) + "\n").encode()
        seed = b'{"seed":true}\n'
        for transient in (False, True):
            with self.subTest(transient=transient), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "stages.jsonl"
                path.write_bytes(seed)
                now = 10
                failing = True
                attempts = []
                buffer = TrackingBuffer()

                os_write = os.write

                def write_sink(fd, data):
                    attempts.append(failing)
                    if not failing:
                        return os_write(fd, data)
                    lines = data.splitlines(keepends=True)
                    self.assertGreater(len(lines), 12)
                    prefix = b"".join(lines[:12]) + lines[12][:11]
                    self.assertEqual(os_write(fd, prefix), len(prefix))
                    if transient:
                        raise OSError(errno.ENOSPC, "disk full after a partial append")
                    return len(prefix)

                def serve(count):
                    out = io.StringIO()
                    vserve.serve(vserve.VServeEngine(), io.BytesIO(request * count), out)
                    replies = [json.loads(line) for line in out.getvalue().splitlines()]
                    self.assertEqual(len(replies), count)
                    self.assertTrue(all(reply["code"] == "OK" for reply in replies))

                with (
                    mock.patch.object(cu_describe, "_DIFF_STAGE_PATH", path),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", buffer),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_ROLLBACK_FAILURES", 0),
                    mock.patch.object(cu_describe.time, "monotonic", side_effect=lambda: now),
                    mock.patch.object(os, "write", side_effect=write_sink),
                ):
                    serve(2_000)
                    self.assertEqual(path.read_bytes(), seed)
                    self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 2_000)
                    self.assertEqual(attempts, [True])
                    now += 2
                    failing = not transient
                    serve(2_000)
                    cu_describe._flush_diff_stages(path)

                    data = path.read_bytes()
                    self.assertTrue(data.startswith(seed))
                    self.assertTrue(data.endswith(b"\n"))
                    rows = [json.loads(line) for line in data.splitlines()[1:]]
                    self.assertEqual(len(rows), 2_000 if transient else 0)
                    self.assertTrue(all(row["stage"] == "diff_result_ready" for row in rows))
                    self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 4_000 - len(rows))
                    self.assertEqual(attempts.count(True), 1 if transient else 2)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROLLBACK_FAILURES, 0)
                    self.assertFalse(buffer)
                    self.assertGreaterEqual(buffer.peak, cu_describe._DIFF_STAGE_BATCH)
                    self.assertLess(buffer.peak, cu_describe._DIFF_STAGE_BATCH + buffer.record_size)

    def test_diff_stage_rollback_failure_rotates_torn_tail(self):
        first = b'{"row":1}\n'
        second = b'{"row":2}\n'
        third = b'{"row":3}\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stages.jsonl"
            path.write_bytes(third)

            os_write = os.write

            def write_sink(fd, _):
                return os_write(fd, first + prefix)

            with (
                mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()) as buffer,
                mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
                mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
                mock.patch.object(cu_describe, "_DIFF_STAGE_ROLLBACK_FAILURES", 0),
                mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATIONS", 0),
                mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATION_FAILURES", 0),
            ):
                for number, prefix in enumerate((second[:5], second[:-1], b""), start=1):
                    buffer.extend(first + second)
                    with (
                        mock.patch.object(os, "write", side_effect=write_sink),
                        mock.patch.object(cu_describe.os, "ftruncate", side_effect=OSError(errno.EIO, "truncate")),
                    ):
                        cu_describe._flush_diff_stages(path)
                    self.assertFalse(path.exists())
                    self.assertEqual(Path(f"{path}.partial.{number}").read_bytes(), third + first + prefix)
                    self.assertEqual(Path(f"{path}.partial.1").read_bytes(), third + first + second[:5])
                    self.assertFalse(buffer)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROLLBACK_FAILURES, number)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, number)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATION_FAILURES, 0)
                    self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 2 * number)

                    buffer.extend(third)
                    cu_describe._flush_diff_stages(path)
                    self.assertEqual(path.read_bytes(), third)
                    self.assertEqual([json.loads(line) for line in path.read_bytes().splitlines()], [{"row": 3}])

    def test_diff_stage_rotation_failure_cools_down_and_retries(self):
        from vnative.adapters import _rename

        rgb = np.zeros((16, 16, 3), dtype=np.uint8)
        for prefix in (b'{"schema":', b""):
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "stages.jsonl"
                archive = Path(f"{path}.partial.1")
                competing_archive = Path(f"{path}.partial.2")
                pending = path.with_name(f".{path.name}.pending")
                seed = b'{"seed":true}\n'
                path.write_bytes(seed)
                damaged = seed + prefix
                now = 10
                os_write = os.write
                rename_noreplace = _rename.rename_noreplace

                def assert_clean_snapshot():
                    live = path.read_bytes()
                    self.assertEqual(live, seed)
                    self.assertEqual([json.loads(line) for line in live.splitlines()], [{"seed": True}])

                def short_write(fd, _):
                    written = os_write(fd, prefix)
                    self.assertEqual(path.read_bytes(), damaged)
                    return written

                def rename(dir_fd, source, target):
                    self.assertIsNone(getattr(cu_describe._DIFF_STAGE_SINK, "fd", None))
                    assert_clean_snapshot()
                    if now == 10:
                        raise PermissionError(errno.EACCES, "rename refused")
                    if target.endswith(b".1"):
                        # An archive appeared after the name scan.
                        archive.write_bytes(b"existing evidence")
                    return rename_noreplace(dir_fd, source, target)

                def describe():
                    self.assertIs(cu_describe.describe(rgb, rgb)["changed"], False)

                with (
                    mock.patch.object(cu_describe, "_DIFF_STAGE_PATH", path),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_BATCH", 1),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()) as buffer,
                    mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_ROLLBACK_FAILURES", 0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATIONS", 0),
                    mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATION_FAILURES", 0),
                    mock.patch.object(cu_describe.time, "monotonic", side_effect=lambda: now),
                    mock.patch.object(_rename, "rename_noreplace", side_effect=rename) as move,
                ):
                    with (
                        mock.patch.object(os, "write", side_effect=short_write) as sink,
                        mock.patch.object(cu_describe.os, "ftruncate", side_effect=OSError(errno.EIO, "truncate")),
                    ):
                        describe()
                        assert_clean_snapshot()
                        for now in (10.001, 10.5, 10.999):
                            describe()
                            assert_clean_snapshot()
                        self.assertEqual(sink.call_count, 1)
                    self.assertEqual(move.call_count, 1)
                    self.assertEqual(pending.read_bytes(), damaged)
                    self.assertFalse(archive.exists())
                    self.assertFalse(buffer)
                    self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 4)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROLLBACK_FAILURES, 1)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATION_FAILURES, 1)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, 0)

                    now = 11
                    describe()
                    self.assertEqual(move.call_count, 3)
                    self.assertEqual(archive.read_bytes(), b"existing evidence")
                    self.assertEqual(competing_archive.read_bytes(), damaged)
                    live = [json.loads(line) for line in path.read_bytes().splitlines()]
                    self.assertEqual([row["stage"] for row in live], ["diff_result_ready"])
                    self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 4)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROLLBACK_FAILURES, 1)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, 1)
                    self.assertEqual(cu_describe._DIFF_STAGE_ROTATION_FAILURES, 1)
                    self.assertEqual(cu_describe._DIFF_STAGE_RETRY_AT, 0.0)
                    self.assertFalse(pending.exists())

    def test_diff_stage_recovers_if_live_retirement_fails_after_archive(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()) as buffer,
            mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATIONS", 0),
        ):
            path = Path(directory) / "stages.jsonl"
            pending = path.with_name(f".{path.name}.pending")
            archive = Path(f"{path}.partial.1")
            seed = b'{"seed":true}\n'
            damaged = seed + b'{"torn":'
            new_row = b'{"new":true}\n'
            path.write_bytes(seed)
            pending.write_bytes(damaged)
            unlink = os.unlink

            def refuse_live(name, **kwargs):
                if name == path.name:
                    raise PermissionError(errno.EACCES, "live retirement refused")
                unlink(name, **kwargs)

            buffer.extend(new_row)
            with mock.patch.object(cu_describe.os, "unlink", side_effect=refuse_live):
                cu_describe._flush_diff_stages(path)
            self.assertEqual(path.read_bytes(), seed)
            self.assertEqual(archive.read_bytes(), damaged)
            self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, 1)
            self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 1)

            buffer.extend(new_row)
            cu_describe._flush_diff_stages(path)
            self.assertEqual(path.read_bytes(), new_row)
            self.assertEqual(archive.read_bytes(), damaged)
            self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, 1)
            self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 1)
            self.assertCountEqual(Path(directory).iterdir(), [path, archive])

    def test_diff_stage_oversize_append_uses_one_write_and_rolls_back(self):
        seed = b'{"seed":true}\n'
        row = json.dumps({"payload": "x" * 8192}).encode() + b"\n"
        os_write, os_fsync = os.write, os.fsync
        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()) as buffer,
            mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
        ):
            path = Path(directory) / "stages.jsonl"
            path.write_bytes(seed)
            with path.open("rb") as reader, mock.patch.object(os, "fsync", wraps=os_fsync) as sync:
                buffer.extend(row)
                with mock.patch.object(os, "write", wraps=os_write) as write:
                    cu_describe._flush_diff_stages(path)
                write.assert_called_once()
                fd = write.call_args.args[0]
                self.assertEqual(path.read_bytes(), seed + row)
                sync.assert_not_called()

                def short_write(same_fd, data):
                    self.assertEqual(same_fd, fd)
                    self.assertEqual(bytes(data), row)
                    result = os_write(same_fd, data[:4097])
                    self.assertEqual(reader.read(), seed + row + row[:4097])
                    return result

                buffer.extend(row)
                with mock.patch.object(os, "write", side_effect=short_write) as write:
                    cu_describe._flush_diff_stages(path)
                write.assert_called_once()
                sync.assert_called_once_with(fd)
                self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 1)
                self.assertEqual(path.read_bytes(), seed + row)
                reader.seek(0)
                self.assertEqual(reader.read(), seed + row)

    def test_diff_stage_cached_writer_tracks_peer_appends_and_rotation(self):
        first = b'{"row":1}\n'
        second = b'{"row":2}\n'
        os_write = os.write
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stages.jsonl"
            writer = cu_describe._DiffStageSink(path)
            peer = cu_describe._DiffStageSink(path)
            self.addCleanup(writer.close)
            self.addCleanup(peer.close)
            writer.append(first)
            peer.append(second)
            with mock.patch.object(os, "write", side_effect=lambda fd, data: os_write(fd, data[:5])):
                with self.assertRaises(OSError):
                    writer.append(first)
            self.assertEqual(path.read_bytes(), first + second)
            with (
                mock.patch.object(os, "write", side_effect=lambda fd, data: os_write(fd, data[:5])),
                mock.patch.object(os, "ftruncate", side_effect=OSError(errno.EIO, "truncate")),
                mock.patch.object(cu_describe, "_DIFF_STAGE_ROLLBACK_FAILURES", 0),
                mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATIONS", 0),
            ):
                self.assertFalse(peer.append(second))
            peer.append(first)
            writer.append(second)
            self.assertEqual(path.read_bytes(), first + second)
            self.assertEqual(Path(f"{path}.partial.1").read_bytes(), first + second + second[:5])

    def test_diff_stage_open_repairs_tail_in_place_and_retries_truncate_failure(self):
        from vnative.adapters import _rename

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()) as buffer,
            mock.patch.object(cu_describe, "_DIFF_STAGE_RETRY_AT", 0.0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_DROPPED", 0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATIONS", 0),
            mock.patch.object(cu_describe, "_DIFF_STAGE_ROTATION_FAILURES", 0),
        ):
            path = Path(directory) / "stages.jsonl"
            seed = b'{"seed":true}\n{"completed":true}\n'
            damaged = seed + b'{"torn":"' + b"x" * 16384
            new_row = b'{"new":true}\n'
            path.write_bytes(damaged)
            inode = path.stat().st_ino
            buffer.extend(new_row)
            with (
                mock.patch.object(os, "ftruncate", side_effect=OSError(errno.EIO, "truncate refused")),
                mock.patch.object(os, "write", wraps=os.write) as write,
            ):
                cu_describe._flush_diff_stages(path)
                write.assert_not_called()
            self.assertEqual(path.read_bytes(), damaged)
            self.assertEqual(path.stat().st_ino, inode)
            self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 1)

            with mock.patch.object(_rename, "rename_noreplace", side_effect=AssertionError("unexpected rotation")):
                writer = cu_describe._DiffStageSink(path)
            try:
                self.assertEqual(path.read_bytes(), seed)
                self.assertEqual(os.fstat(writer.fd).st_ino, inode)
                with mock.patch.object(os, "open", side_effect=AssertionError("unexpected lazy open")):
                    self.assertTrue(writer.append(new_row))
            finally:
                writer.close()
            self.assertEqual(path.read_bytes(), seed + new_row)
            self.assertEqual(path.stat().st_ino, inode)
            self.assertFalse(Path(f"{path}.partial.1").exists())
            self.assertEqual(cu_describe._DIFF_STAGE_ROTATIONS, 0)
            self.assertEqual(cu_describe._DIFF_STAGE_ROTATION_FAILURES, 0)
            self.assertEqual(cu_describe._DIFF_STAGE_DROPPED, 1)

    def test_diff_stage_configured_import_opens_append_fd_and_repairs_tail(self):
        seed = b'{"seed":true}\n{"completed":true}\n'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stages.jsonl"
            path.write_bytes(seed + b'{"torn":')
            inode = path.stat().st_ino
            probe = '''
import fcntl
import os
from pathlib import Path

from vadapt import cu_describe

path = Path(os.environ["VE_DIFF_STAGE_PATH"])
sink = cu_describe._DIFF_STAGE_SINK
assert sink is not None and sink.fd is not None
assert fcntl.fcntl(sink.fd, fcntl.F_GETFL) & os.O_APPEND
assert os.fstat(sink.fd).st_ino == path.stat().st_ino
'''
            subprocess.run(
                [sys.executable, "-B", "-c", probe],
                env={**os.environ, "VE_DIFF_STAGE_PATH": str(path)},
                capture_output=True, check=True, timeout=30,
            )
            self.assertEqual(path.read_bytes(), seed)
            self.assertEqual(path.stat().st_ino, inode)

    def test_load_png_bytes_reads_chunks_past_reported_size(self):
        chunk = io.DEFAULT_BUFFER_SIZE
        png, _ = make_png(16, 16)
        data = png.ljust(2 * chunk + 8, b"\0")
        for reported_size, first_read in ((0, chunk), (chunk + 2, chunk + 3)):
            with self.subTest(reported_size=reported_size):
                stream = BoundedInput(data, first_read)
                with mock.patch.object(vserve, "open", return_value=stream, create=True), \
                        mock.patch.object(stream, "fileno", return_value=42), \
                        mock.patch.object(vserve.os, "fstat",
                                          return_value=SimpleNamespace(st_size=reported_size)):
                    self.assertEqual(vserve._load_png_bytes("frame.png", 4 * chunk), data)
                self.assertEqual(stream.calls, [first_read, chunk, chunk])

    def test_load_png_bytes_reads_at_most_cap_plus_one(self):
        chunk = io.DEFAULT_BUFFER_SIZE
        cap = 2 * chunk + 17
        png, _ = make_png(16, 16)
        for actual_size in (cap, cap + 1, cap + chunk):
            with self.subTest(actual_size=actual_size):
                data = png.ljust(actual_size, b"\0")
                stream = BoundedInput(data, chunk)
                with mock.patch.object(vserve, "open", return_value=stream, create=True), \
                        mock.patch.object(stream, "fileno", return_value=42), \
                        mock.patch.object(vserve.os, "fstat",
                                          return_value=SimpleNamespace(st_size=0)):
                    if actual_size == cap:
                        self.assertEqual(vserve._load_png_bytes("frame.png", cap), data)
                    else:
                        with self.assertRaises(VqaError) as raised:
                            vserve._load_png_bytes("frame.png", cap)
                        self.assertEqual(raised.exception.code, "E_BUDGET")
                        self.assertEqual(raised.exception.detail, {
                            "cap": "max_frame_bytes", "limit": cap, "bytes": cap + 1,
                        })
                self.assertEqual(stream.calls, [chunk, chunk, 18])

    def run_serve(self, raw_bytes, *, max_control_line_bytes=512, max_frame_bytes=1 << 20, max_sessions=4):
        engine = vserve.VServeEngine(
            max_control_line_bytes=max_control_line_bytes,
            max_frame_bytes=max_frame_bytes,
            max_sessions=max_sessions,
        )
        bound = min(max_control_line_bytes + 1, 65536)
        stream = BoundedInput(raw_bytes, max_control_line_bytes + 1)
        out = io.StringIO()
        cleanup = vserve.serve(engine, stream, out, max_control_line_bytes=max_control_line_bytes)
        lines = out.getvalue().splitlines()
        replies = [json.loads(line) for line in lines]
        for line, reply in zip(lines, replies):
            self.assertEqual(
                set(reply),
                {"code", "detail", "ok", "op", "rc", "request_id", "result", "schema"},
            )
            self.assertEqual(reply["schema"], "ve.vserve.reply/v1")
            self.assertEqual(line, json.dumps(reply, sort_keys=True, separators=(",", ":"), allow_nan=False))
            self.assertIn(reply["rc"], RC_CLASSES)
            self.assertNotEqual(reply["rc"], 1)
        self.assertTrue(all(c <= bound or c == max_control_line_bytes + 1 for c in stream.calls))
        self.assertTrue(engine.closed)
        return engine, replies, cleanup

    def test_oversize_line_refused(self):
        """M1 target: oversize control lines are drained in bounded chunks and refused with E_BUDGET/rc 6."""
        valid = json.dumps({"request_id": 9, "op": "hello"}, separators=(",", ":")).encode("utf-8") + b"\n"
        oversized = b'{"request_id":1,"op":"hello","pad":"' + (b"x" * 4096) + b'"}\n'
        _, replies, _ = self.run_serve(oversized + valid, max_control_line_bytes=128)
        self.assertEqual(len(replies), 2)
        self.assertIs(replies[0]["ok"], False)
        self.assertEqual(replies[0]["code"], "E_BUDGET")
        self.assertEqual(replies[0]["rc"], 6)
        self.assertIsNone(replies[0]["request_id"])
        self.assertEqual(replies[0]["detail"]["cap"], "max_control_line_bytes")
        self.assertIs(replies[1]["ok"], True)
        self.assertEqual(replies[1]["code"], "OK")
        self.assertEqual(replies[1]["rc"], 0)
        self.assertEqual(replies[1]["request_id"], 9)

        # Exact byte boundary (includes trailing LF).
        _, exact_replies, _ = self.run_serve(valid, max_control_line_bytes=len(valid))
        _, over_replies, _ = self.run_serve(valid, max_control_line_bytes=len(valid) - 1)
        self.assertEqual(exact_replies[0]["code"], "OK")
        self.assertEqual(exact_replies[0]["rc"], 0)
        self.assertEqual(over_replies[0]["code"], "E_BUDGET")
        self.assertEqual(over_replies[0]["rc"], 6)

        # Oversized unterminated final line is also refused with E_BUDGET/rc 6.
        _, unterm_replies, _ = self.run_serve(b"a" * 300, max_control_line_bytes=64)
        self.assertEqual(len(unterm_replies), 1)
        self.assertEqual(unterm_replies[0]["code"], "E_BUDGET")
        self.assertEqual(unterm_replies[0]["rc"], 6)

    def test_never_rc1(self):
        """M2 target: bad control lines, bad frames, and bad CLI flags never produce rc 1."""
        frame_png, _ = make_png(96, 80)
        diff_png, _ = make_png(48, 40)
        bad_lines = [
            b"\xff\xfe\n",
            b"{\n",
            b"[]\n",
            b"null\n",
            b"123\n",
            b"\n",
            b'{"request_id":1,"request_id":2,"op":"hello"}\n',
            b'{"request_id":NaN,"op":"hello"}\n',
            b'{"request_id":Infinity,"op":"hello"}\n',
            b'{"request_id":0,"op":"hello"}\n',
            b'{"request_id":-5,"op":"hello"}\n',
            b'{"request_id":true,"op":"hello"}\n',
            b'{"request_id":"","op":"hello"}\n',
            b'{"op":"hello"}\n',
            b'{"request_id":1,"op":"unknown_op"}\n',
            b'{"request_id":1,"op":"hello","extra":1}\n',
            b'{"request_id":1,"op":"describe"}\n',
            b'{"request_id":1,"op":"describe","frame":"/proc/self/fd/999999"}\n',
            b'{"request_id":1,"op":"describe","frame_raw":"/tmp/not_shm.rgb,16,16"}\n',
            b'{"request_id":1,"op":"describe","frame_raw":"/dev/shm/../tmp/escape.rgb,16,16"}\n',
            b'{"request_id":1,"op":"open_session","session_id":"../bad"}\n',
        ]
        with ram_png(b"not a png") as (_, bad_png_path), \
                ram_png(frame_png) as (_, f_path), \
                ram_png(diff_png) as (_, d_path):
            bad_lines.append(
                json.dumps({"request_id": 20, "op": "describe", "frame": bad_png_path}).encode("utf-8") + b"\n"
            )
            bad_lines.append(
                json.dumps({"request_id": 21, "op": "describe", "frame": f_path, "prev": d_path}).encode("utf-8") + b"\n"
            )
            _, replies, _ = self.run_serve(b"".join(bad_lines), max_control_line_bytes=512)

        self.assertEqual(len(replies), len(bad_lines))
        for reply in replies:
            self.assertIs(reply["ok"], False, reply)
            self.assertNotEqual(reply["code"], "OK")
            self.assertIn(reply["rc"], (2, 3, 4, 5, 6), reply)
            self.assertNotEqual(reply["rc"], 1, reply)

        # CLI bad options must return 2 (never 1) and emit canonical JSON error.
        bad_Read_argvs = [
            ["--unknown", "1"],
            ["--max-control-line-bytes", "0"],
            ["--max-frame-bytes", "-4"],
            ["--max-sessions", "1.5"],
            ["--max-sessions"],
            ["--max-sessions", "2", "--max-sessions", "3"],
            ["positional"],
        ]
        for argv in bad_Read_argvs:
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                rc = vserve.main(argv, stdin=io.BytesIO(b""), stdout=out, stderr=err)
                self.assertEqual(rc, 2)
                self.assertNotEqual(rc, 1)
                self.assertEqual(out.getvalue(), "")
                err_obj = json.loads(err.getvalue())
                self.assertEqual(err_obj["code"], "E_USAGE")
                self.assertEqual(err_obj["rc"], 2)

        # Subprocess CLI verification for bad flag and clean session.
        proc = subprocess.run(
            [sys.executable, "-m", "vadapt.vserve", "--max-frame-bytes", "0"],
            input=b"", capture_output=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertNotEqual(proc.returncode, 1)

    def test_reply_echoes_request_id(self):
        """M3 target: every reply echoes request_id and C2 describe output matches cu_describe."""
        base_png, base_rgb = make_png(96, 80)
        moved_png, moved_rgb = make_png(96, 80, rect=(24, 24, 24, 16))
        raw_path = self.shm_dir / "moved.rgb"
        raw_path.write_bytes(moved_rgb)

        with ram_png(base_png) as (fd_base, path_base), ram_png(moved_png) as (fd_moved, path_moved):
            reqs = [
                {"request_id": 101, "op": "hello"},
                {"request_id": "req-describe-1", "op": "describe", "frame": path_moved, "prev": path_base},
                {"request_id": 202, "frame_raw": f"{raw_path},96,80", "prev": path_base},
                {"request_id": "req-err-404", "op": "describe", "frame": "/proc/self/fd/999999"},
                {"request_id": 303, "op": "status"},
            ]
            payload = b"".join(json.dumps(r, separators=(",", ":")).encode("utf-8") + b"\n" for r in reqs)
            _, replies, _ = self.run_serve(payload, max_control_line_bytes=1024, max_frame_bytes=1 << 20)

            self.assertEqual([r["request_id"] for r in replies], [101, "req-describe-1", 202, "req-err-404", 303])
            self.assertTrue(replies[0]["ok"])
            self.assertIn("frame_raw", replies[0]["result"]["capabilities"])

            direct = cu_describe.describe(path_moved, path_base)
            served_png = dict(replies[1]["result"])
            served_raw = dict(replies[2]["result"])
            for d in (direct, served_png, served_raw):
                self.assertIsInstance(d.pop("timing_us"), int)
            self.assertEqual(served_png, direct)
            self.assertEqual(served_raw, direct)
            self.assertEqual(served_raw["frame_sha256"], hashlib.sha256(moved_rgb).hexdigest())

            # Error reply on valid envelope still echoes request_id.
            self.assertFalse(replies[3]["ok"])
            self.assertEqual(replies[3]["request_id"], "req-err-404")
            self.assertEqual(replies[3]["code"], "E_IO")
            self.assertEqual(replies[3]["rc"], 2)

            # Subprocess end-to-end check with pass_fds.
            proc = subprocess.run(
                [sys.executable, "-m", "vadapt.vserve",
                 "--max-control-line-bytes", "1024",
                 "--max-frame-bytes", str(1 << 20),
                 "--max-sessions", "4"],
                input=json.dumps({"request_id": 777, "op": "describe", "frame": path_moved, "prev": path_base}).encode("utf-8") + b"\n",
                capture_output=True,
                pass_fds=(fd_base, fd_moved),
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            sub_reply = json.loads(proc.stdout.decode("utf-8").strip())
            self.assertEqual(sub_reply["request_id"], 777)
            self.assertTrue(sub_reply["ok"])
            self.assertEqual(sub_reply["result"]["frame_sha256"], direct["frame_sha256"])

    def test_frame_bytes_cap_refused(self):
        """M4 target: frames exceeding max_frame_bytes are refused with E_BUDGET/rc 6 and preserve caller outputs."""
        small_png, small_rgb = make_png(32, 32)
        large_png, large_rgb = make_png(96, 80)
        raw_large = self.shm_dir / "large.rgb"
        raw_large.write_bytes(large_rgb)
        padded_png = small_png + (b"\x00" * 4096)
        marks_sentinel = self.cu_dir / "marks.png"
        marks_sentinel.write_bytes(b"sentinel-bytes")

        cap = len(small_rgb)  # 32 * 32 * 3 = 3072 bytes; 96 * 80 * 3 = 23040 > cap
        with ram_png(small_png) as (_, small_path), \
                ram_png(large_png) as (_, large_path), \
                ram_png(padded_png) as (_, padded_path):
            reqs = [
                {"request_id": 1, "op": "describe", "frame": small_path},
                {"request_id": 2, "op": "describe", "frame": large_path, "marks_out": str(marks_sentinel)},
                {"request_id": 3, "op": "describe", "frame": small_path, "prev": large_path},
                {"request_id": 4, "op": "describe", "frame_raw": f"{raw_large},96,80"},
                {"request_id": 5, "op": "describe", "frame": padded_path},
            ]
            payload = b"".join(json.dumps(r, separators=(",", ":")).encode("utf-8") + b"\n" for r in reqs)
            _, replies, _ = self.run_serve(payload, max_control_line_bytes=1024, max_frame_bytes=cap)

        self.assertTrue(replies[0]["ok"])
        self.assertEqual(replies[0]["rc"], 0)
        for idx in (1, 2, 3, 4):
            self.assertFalse(replies[idx]["ok"], replies[idx])
            self.assertEqual(replies[idx]["code"], "E_BUDGET")
            self.assertEqual(replies[idx]["rc"], 6)
            self.assertEqual(replies[idx]["detail"]["cap"], "max_frame_bytes")
        # Caller-owned marks_out file must be byte-identical after refusal.
        self.assertEqual(marks_sentinel.read_bytes(), b"sentinel-bytes")

    def test_max_sessions_cap_and_lifecycle(self):
        """M5 target: max_sessions refuses excess sessions with E_BUDGET/rc 6 and supports session prev/reap."""
        f0_png, _ = make_png(64, 64)
        f1_png, _ = make_png(64, 64, rect=(16, 16, 16, 16))
        with ram_png(f0_png) as (_, p0), ram_png(f1_png) as (_, p1):
            reqs = [
                {"request_id": 1, "op": "describe", "session_id": "s1", "frame": p0},
                {"request_id": 2, "op": "describe", "session_id": "s1", "frame": p1, "use_session_prev": True},
                {"request_id": 3, "op": "open_session", "session_id": "s2"},
                {"request_id": 4, "op": "open_session", "session_id": "s3"},
                {"request_id": 5, "op": "describe", "session_id": "s3", "frame": p0},
                {"request_id": 6, "op": "close_session", "session_id": "s2"},
                {"request_id": 7, "op": "open_session", "session_id": "s3"},
                {"request_id": 8, "op": "reap"},
                {"request_id": 9, "op": "status"},
            ]
            payload = b"".join(json.dumps(r, separators=(",", ":")).encode("utf-8") + b"\n" for r in reqs)
            engine, replies, cleanup = self.run_serve(
                payload, max_control_line_bytes=1024, max_frame_bytes=1 << 20, max_sessions=2
            )

        self.assertTrue(replies[0]["ok"])
        self.assertIsNone(replies[0]["result"]["changed"])
        self.assertTrue(replies[1]["ok"])
        self.assertIs(replies[1]["result"]["changed"], True)
        self.assertTrue(replies[2]["ok"])
        self.assertEqual(replies[2]["result"]["active_sessions"], 2)

        # 3rd session (requests 4 and 5) refused with E_BUDGET / rc 6.
        self.assertFalse(replies[3]["ok"])
        self.assertEqual(replies[3]["code"], "E_BUDGET")
        self.assertEqual(replies[3]["rc"], 6)
        self.assertEqual(replies[3]["detail"]["cap"], "max_sessions")
        self.assertFalse(replies[4]["ok"])
        self.assertEqual(replies[4]["code"], "E_BUDGET")
        self.assertEqual(replies[4]["rc"], 6)

        # Closing s2 frees a slot so s3 succeeds; reap clears all sessions.
        self.assertTrue(replies[5]["ok"])
        self.assertTrue(replies[5]["result"]["closed"])
        self.assertTrue(replies[6]["ok"])
        self.assertEqual(replies[6]["result"]["active_sessions"], 2)
        self.assertTrue(replies[7]["ok"])
        self.assertEqual(replies[7]["result"]["reaped"], ["s1", "s3"])
        self.assertEqual(replies[8]["result"]["active_sessions"], 0)
        self.assertEqual(replies[8]["result"]["session_bytes"], 0)
        self.assertEqual(engine.session_bytes(), 0)
        self.assertEqual(cleanup["active_sessions"], 0)


if __name__ == "__main__":
    unittest.main()
