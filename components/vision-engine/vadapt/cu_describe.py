# @module {"id":"va.cu_describe","layer":4,"owner":"ARCH","deps":["vc.decode","vc.errors","va.cu_regions","va.cu_marks","va.cu_ocr","va.mesh_select","va.p2_loss"],"book":"HB-VC-s2-change"}
"""C2 PNG/raw/ring pair description. Optional RAM-only marks; stdout is one canonical JSON line.

[TARGET, unit decision] Raw RGB (`--frame-raw <shm-path>,<w>,<h>`), seqlock ring (`--ring <path>,<index>`),
and uint8[H,W,3] array inputs; expected gain [TARGET]: remove 2x PNG zlib round-trips per tick.
Masks use nonnegative origins and positive extents, clipped to the frame; crops use changed regions only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys
import time
import zlib
import numpy as np
from visioncore.decode import png
from visioncore.errors import VqaError
from vnative.adapters.cu_regions import pair_regions, pair_regions_plus
from vadapt import _p2_loss, ramws, rtring
from vadapt.cu_ocr import annotate_marks as ocr_annotate_marks
from vadapt.cu_marks import CROP_LIMIT, candidates, validate_ram_path, write_crops, write_marks
def _rect(text):
    try:
        x, y, w, h = map(int, text.split(','))
        if x < 0 or y < 0 or w <= 0 or h <= 0:
            raise ValueError
        return x, y, w, h
    except ValueError:
        raise argparse.ArgumentTypeError('mask must be x,y,w,h with x,y >= 0 and w,h > 0') from None
@_p2_loss.measure_describe
def describe(frame=None, prev=None, masks=(), marks_out=None, *, s4_attrs=False, marks_extra=False, crop_dir=None, ocr_marks=False, tessdata_dir=None, frame_raw=None, prev_raw=None, ring=None, prev_ring=None, mesh=None):  # @anchor:va.cu_describe.describe
    """Decode PNGs and return C2 data; elapsed time includes decoding and hashing."""
    if mesh is not None and masks:
        raise ValueError("mesh requires pre-redacted frames")
    if ocr_marks and marks_out is None:
        raise ValueError('--ocr-marks requires --marks-out')
    start = time.perf_counter_ns()
    if marks_out is not None:
        validate_ram_path(marks_out)
    if crop_dir is not None:
        validate_ram_path(crop_dir, is_dir=True)
    _p2_loss.protect_outputs(marks_out, crop_dir)
    current = _resolve_frame(frame, frame_raw, ring, 'frame')
    height, width, _ = current.shape
    digest = hashlib.sha256(current.tobytes()).hexdigest()
    found = []
    s4_adjacency = []
    if prev is not None or prev_raw is not None or prev_ring is not None:
        previous = _resolve_frame(prev, prev_raw, prev_ring, 'prev')
        if previous.shape != current.shape:
            raise ValueError('frame and prev dimensions differ')
        compared = current.copy() if masks else current
        for x, y, w, h in masks:
            compared[y:y+h, x:x+w] = previous[y:y+h, x:x+w]
        if s4_attrs:
            records, raw_adj = pair_regions_plus(previous, compared)
            s4_adjacency = [[str(a), str(b), int(c)] for a, b, c in raw_adj]
        else:
            records = pair_regions(previous, compared)
        dirty_tiles = sum(rec['n_tiles'] for rec in records)
        for rec in records:
            x, y, w, h = (int(v) for v in rec['bbox_px'])
            # Score is the region's share of dirty tiles; ties use raster order.
            entry = dict(x=x, y=y, w=w, h=h, score=float(rec['n_tiles']) / dirty_tiles)
            if s4_attrs:
                entry['s4'] = dict(
                    group=str(rec['group']), cls=str(rec['cls']), kind=str(rec['kind']),
                    mv=[int(v) for v in rec['mv']], edge_ppm=int(rec['edge_ppm']),
                    r_max=int(rec['r_max']), n_tiles=int(rec['n_tiles']),
                    shade_only=bool(rec['shade_only']))
            found.append(entry)
    found.sort(key=lambda r: (-r['score'], r['y'], r['x'], r['h'], r['w']))
    eligible = len(found)
    found = found[:16]
    crops = [dict(x=r['x'], y=r['y'], w=r['w'], h=r['h'], reason='changed') for r in found[:CROP_LIMIT]]
    result = dict(schema='ve.cu_describe/v1', frame_sha256=digest, width=int(width), height=int(height),
                changed=None if (prev is None and prev_raw is None and prev_ring is None) else bool(found),
                changed_regions=found, crops=crops,
                timing_us=(time.perf_counter_ns() - start) // 1000)
    if result["changed"] is not None:
        _p2_loss.count("changed_regions", eligible, len(found))
        _p2_loss.count("crops", len(found), len(crops))
    if s4_attrs:
        result['s4_adjacency'] = s4_adjacency
    if _DIFF_STAGE_PATH and result["changed"] is not None:
        _stamp_diff_result_ready(_DIFF_STAGE_PATH)
    if crop_dir is not None:
        result.update(crop_dir=str(crop_dir), crop_pngs=write_crops(crop_dir, current, crops))
        result['timing_us'] = (time.perf_counter_ns() - start) // 1000
    if marks_out is not None:
        marks = candidates(current, extra=bool(marks_extra or s4_attrs))
        write_marks(marks_out, current, marks)
        if ocr_marks:
            marks = ocr_annotate_marks(current, marks, tessdata_dir=tessdata_dir, clean_sha256=digest)
        result.update(marks=marks, marks_png=str(marks_out))
        result['timing_us'] = (time.perf_counter_ns() - start) // 1000
    if mesh is not None:
        from vadapt.mesh_select import refine

        with _p2_loss.suspended():
            result["mesh"] = refine(current, previous if result["changed"] is not None else None,
                                    result["changed_regions"], **mesh)
    return result


def main(argv=None):  # @anchor:va.cu_describe.main
    """Exit 0 on C2 success; invalid arguments and invalid PNGs exit 2."""
    parser = argparse.ArgumentParser(description=__doc__)
    frame_group = parser.add_mutually_exclusive_group(required=True)
    frame_group.add_argument('--frame')
    frame_group.add_argument('--frame-raw')
    frame_group.add_argument('--ring')
    prev_group = parser.add_mutually_exclusive_group()
    prev_group.add_argument('--prev')
    prev_group.add_argument('--prev-raw')
    prev_group.add_argument('--prev-ring')
    parser.add_argument('--s4-attrs', action='store_true')
    parser.add_argument('--marks-extra', action='store_true')
    parser.add_argument('--crop-dir')
    parser.add_argument('--marks-out')
    parser.add_argument('--ocr-marks', action='store_true')
    parser.add_argument('--mask', nargs='+', action='extend', type=_rect, default=[])
    parser.add_argument('--json', action='store_true', required=True)
    args = parser.parse_args(argv)
    try:
        result = describe(args.frame, args.prev, args.mask, args.marks_out,
                          s4_attrs=args.s4_attrs, marks_extra=args.marks_extra,
                          crop_dir=args.crop_dir, ocr_marks=args.ocr_marks,
                          frame_raw=args.frame_raw, prev_raw=args.prev_raw,
                          ring=args.ring, prev_ring=args.prev_ring)
    except (VqaError, OSError, ValueError, struct.error, zlib.error) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(',', ':'), allow_nan=False))
    return 0


class _RawDescribeError(VqaError, ValueError):
    """Typed C2 input error carrying both VqaError code/rc and ValueError compatibility."""


def _is_decimal_int(text):
    if not isinstance(text, str) or not text:
        return False
    return text.isdigit() or (text[0] == '-' and len(text) > 1 and text[1:].isdigit())


def _check_shm_path(raw_path, field='frame_raw'):
    if type(raw_path) is not str or not raw_path or '\0' in raw_path or not os.path.isabs(raw_path):
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(raw_path), 'reason': 'absolute /dev/shm path required'})
    resolved = Path(raw_path).resolve()
    if '..' in raw_path.split('/') or '.' in raw_path.split('/') or not raw_path.startswith('/dev/shm/') or not resolved.is_relative_to('/dev/shm') or resolved == Path('/dev/shm'):
        raise _RawDescribeError('E_IO', {'field': field, 'path': raw_path, 'reason': '/dev/shm confinement or path traversal refused'})
    if os.path.islink(raw_path) or any(p.is_symlink() for p in Path(raw_path).parents if str(p).startswith('/dev/shm/')):
        raise _RawDescribeError('E_IO', {'field': field, 'path': raw_path, 'reason': 'symlink refused'})
    if ramws.is_ram_fs(resolved) not in ramws.RAM_FS:
        raise _RawDescribeError('E_IO', {'field': field, 'path': raw_path, 'reason': 'path must reside on verified /dev/shm tmpfs'})
    return resolved


def _coerce_rgb(arr):
    if not isinstance(arr, np.ndarray):
        raise _RawDescribeError('E_VC_FRAME_SHAPE', {'reason': 'expected numpy.ndarray'})
    if arr.dtype != np.uint8 or arr.ndim != 3 or arr.shape[2] != 3:
        raise _RawDescribeError('E_VC_FRAME_SHAPE', {'reason': 'expected uint8[H,W,3] array'})
    height, width, _ = arr.shape
    if not (1 <= int(width) <= 8192 and 1 <= int(height) <= 8192):
        raise _RawDescribeError('E_VC_FRAME_SHAPE', {'reason': f'dimensions {width}x{height} out of 1..8192'})
    return arr if arr.flags.c_contiguous else np.ascontiguousarray(arr)


def _load_raw_rgb(spec, *, field='frame_raw'):
    """Load an exact-sized uint8[H,W,3] raw RGB24 frame from a confined /dev/shm file."""
    if isinstance(spec, str):
        parts = spec.rsplit(',', 2)
        if len(parts) != 3 or not (_is_decimal_int(parts[1]) and _is_decimal_int(parts[2])):
            raise _RawDescribeError('E_USAGE', {'field': field, 'reason': 'expected <shm-path>,<w>,<h>'})
        raw_path, width, height = parts[0], int(parts[1]), int(parts[2])
    elif isinstance(spec, (tuple, list)) and len(spec) == 3:
        raw_path, width, height = spec
    elif isinstance(spec, dict):
        raw_path = spec.get('path', spec.get('frame_raw'))
        width = spec.get('width', spec.get('w'))
        height = spec.get('height', spec.get('h'))
    else:
        raise _RawDescribeError('E_USAGE', {'field': field, 'reason': 'expected <shm-path>,<w>,<h>'})
    if type(width) is not int or type(height) is not int or not (1 <= width <= 8192 and 1 <= height <= 8192):
        raise _RawDescribeError('E_VC_FRAME_SHAPE', {'field': field, 'reason': 'width and height must be ints in 1..8192'})
    _check_shm_path(raw_path, field=field)
    want = width * height * 3
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0)
    try:
        fd = os.open(raw_path, flags)
    except OSError as exc:
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(raw_path), 'reason': str(exc)[:80]}) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise _RawDescribeError('E_IO', {'field': field, 'path': str(raw_path), 'reason': 'regular file required'})
        if st.st_size != want:
            raise _RawDescribeError('E_VC_FRAME_SIZE', {'field': field, 'path': str(raw_path), 'bytes': int(st.st_size), 'expected': want})
        chunks, remaining = [], want
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        buf = b''.join(chunks)
    except OSError as exc:
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(raw_path), 'reason': str(exc)[:80]}) from None
    finally:
        os.close(fd)
    if len(buf) != want:
        raise _RawDescribeError('E_VC_FRAME_SIZE', {'field': field, 'path': str(raw_path), 'bytes': len(buf), 'expected': want})
    return np.frombuffer(buf, dtype=np.uint8).copy().reshape(height, width, 3)


def _load_ring_rgb(spec, *, field='ring'):
    """Read a seqlock-verified uint8[H,W,3] RGB24 slot from a /dev/shm RingReader."""
    if isinstance(spec, str):
        parts = spec.rsplit(',', 1)
        if len(parts) != 2 or not _is_decimal_int(parts[1]):
            raise _RawDescribeError('E_USAGE', {'field': field, 'reason': 'expected <ring-path>,<index>'})
        ring_path, index = parts[0], int(parts[1])
    elif isinstance(spec, (tuple, list)) and len(spec) == 2:
        ring_path, index = spec
    elif isinstance(spec, dict):
        ring_path = spec.get('path', spec.get('ring'))
        index = spec.get('index')
    else:
        raise _RawDescribeError('E_USAGE', {'field': field, 'reason': 'expected <ring-path>,<index>'})
    if type(index) is not int or not (0 <= index < (1 << 63)):
        raise _RawDescribeError('E_USAGE', {'field': field, 'reason': 'ring index must be a non-negative integer'})
    _check_shm_path(ring_path, field=field)
    try:
        st = os.lstat(ring_path)
    except OSError as exc:
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(ring_path), 'reason': str(exc)[:80]}) from None
    if not stat.S_ISREG(st.st_mode):
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(ring_path), 'reason': 'regular file required'})
    try:
        reader = rtring.RingReader(ring_path, root='/dev/shm', verify=True)
    except (OSError, ValueError, struct.error, ramws.RamError) as exc:
        raise _RawDescribeError('E_IO', {'field': field, 'path': str(ring_path), 'reason': str(exc)[:80]}) from None
    frame_slot = None
    try:
        width, height = int(reader.width), int(reader.height)
        if not (1 <= width <= 8192 and 1 <= height <= 8192):
            raise _RawDescribeError('E_VC_FRAME_SHAPE', {'field': field, 'path': str(ring_path), 'width': width, 'height': height})
        if int(reader.slot_bytes) != width * height * 3:
            raise _RawDescribeError('E_VC_FRAME_SIZE', {'field': field, 'path': str(ring_path), 'bytes': int(reader.slot_bytes), 'expected': width * height * 3})
        frame_slot = reader.acquire(index)
        if frame_slot is None:
            raise _RawDescribeError('E_STALE', {'field': field, 'path': str(ring_path), 'index': index})
        rgb = np.array(frame_slot.view, dtype=np.uint8, copy=True)
        valid = frame_slot.valid()
        del frame_slot
        frame_slot = None
        if not valid:
            raise _RawDescribeError('E_STALE', {'field': field, 'path': str(ring_path), 'index': index})
        return rgb
    finally:
        frame_slot = None
        reader.close()


def _resolve_frame(src, src_raw, src_ring, label):
    present = sum(x is not None for x in (src, src_raw, src_ring))
    if present == 0:
        raise _RawDescribeError('E_USAGE', {'field': label, 'reason': f'missing {label} input'})
    if present > 1:
        raise _RawDescribeError('E_USAGE', {'field': label, 'reason': f'mutually exclusive {label} inputs'})
    if src_raw is not None:
        return _load_raw_rgb(src_raw, field=f'{label}_raw')
    if src_ring is not None:
        return _load_ring_rgb(src_ring, field='ring' if label == 'frame' else 'prev_ring')
    if isinstance(src, np.ndarray):
        return _coerce_rgb(src)
    if isinstance(src, rtring.Frame):
        if not src.valid():
            raise _RawDescribeError('E_STALE', {'field': label, 'reason': 'ring frame view is stale'})
        rgb = np.array(src.view, dtype=np.uint8, copy=True)
        if not src.valid():
            raise _RawDescribeError('E_STALE', {'field': label, 'reason': 'ring frame overwritten during read'})
        return _coerce_rgb(rgb)
    if isinstance(src, dict):
        if 'index' in src or 'ring' in src:
            return _load_ring_rgb(src, field='ring' if label == 'frame' else 'prev_ring')
        return _load_raw_rgb(src, field=f'{label}_raw')
    if isinstance(src, str) and ',' in src and not os.path.exists(src):
        parts3 = src.rsplit(',', 2)
        if len(parts3) == 3 and _is_decimal_int(parts3[1]) and _is_decimal_int(parts3[2]):
            return _load_raw_rgb(src, field=f'{label}_raw')
        parts2 = src.rsplit(',', 1)
        if len(parts2) == 2 and _is_decimal_int(parts2[1]):
            return _load_ring_rgb(src, field='ring' if label == 'frame' else 'prev_ring')
    return png(src)


import atexit
from contextlib import suppress
from contextvars import ContextVar
import fcntl
from functools import cache
from io import DEFAULT_BUFFER_SIZE
import threading

from vnative.adapters._rename import watch_directory

_DIFF_STAGE_PATH = os.environ.get("VE_DIFF_STAGE_PATH")
_DIFF_STAGE_JOIN = ContextVar("diff_stage_join", default=None)
_DIFF_STAGE_BUFFER = bytearray()
_DIFF_STAGE_LOCK = threading.Lock()
_DIFF_STAGE_THREAD = threading.local()
_DIFF_STAGE_BATCH = 64 * 1024
_DIFF_STAGE_DROPPED = 0
_DIFF_STAGE_ATTEMPTED = 0
_DIFF_STAGE_WRITTEN = 0
_DIFF_STAGE_RETRY_AT = 0.0
_DIFF_STAGE_ROLLBACK_FAILURES = 0
_DIFF_STAGE_ROTATIONS = 0
_DIFF_STAGE_ROTATION_FAILURES = 0
_DIFF_STAGE_SINK = None


def _rotate_diff_stage_sink(path, dir_fd, source):
    from vnative.adapters._rename import rename_noreplace

    global _DIFF_STAGE_ROTATIONS, _DIFF_STAGE_ROTATION_FAILURES

    prefix = os.fsencode(path.name) + b".partial."
    source = os.fsencode(source)
    try:
        number = 0
        with os.scandir(dir_fd) as entries:
            for entry in entries:
                name = os.fsencode(entry.name)
                if name.startswith(prefix) and name[len(prefix):].isdigit():
                    number = max(number, int(name[len(prefix):]))
        while True:
            number += 1
            target = prefix + str(number).encode("ascii")
            try:
                rename_noreplace(dir_fd, source, target)
            except FileExistsError:
                continue
            break
    except (OSError, ValueError):
        _DIFF_STAGE_ROTATION_FAILURES += 1
        raise
    _DIFF_STAGE_ROTATIONS += 1


def _recover_diff_stage_sink(path, dir_fd):
    pending = f".{path.name}.pending"
    retiring = f".{path.name}.retiring"
    try:
        pending_info = os.stat(pending, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(pending_info.st_mode):
            raise OSError("diff-stage recovery requires a regular file")
        with suppress(FileNotFoundError):
            current = os.stat(path.name, dir_fd=dir_fd, follow_symlinks=False)
            if os.path.samestat(current, pending_info):
                # Recovery was interrupted after linking the damaged inode.
                os.unlink(path.name, dir_fd=dir_fd)
            else:
                with suppress(FileExistsError):
                    os.link(path.name, retiring, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
        _rotate_diff_stage_sink(path, dir_fd, pending)
    with suppress(FileNotFoundError):
        previous = os.stat(retiring, dir_fd=dir_fd, follow_symlinks=False)
        with suppress(FileNotFoundError):
            current = os.stat(path.name, dir_fd=dir_fd, follow_symlinks=False)
            if os.path.samestat(current, previous):
                os.unlink(path.name, dir_fd=dir_fd)
        os.unlink(retiring, dir_fd=dir_fd)


class _DiffStageSink:
    def __init__(self, path):
        self.key = os.fspath(path)
        self.path = Path(path)
        self.fd = None
        self.offset = 0
        self.dir_fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.watch = watch_directory(self.dir_fd)
        except (OSError, ValueError):
            os.close(self.dir_fd)
            raise
        try:
            fcntl.flock(self.dir_fd, fcntl.LOCK_EX)
            try:
                self.open_file()
            finally:
                fcntl.flock(self.dir_fd, fcntl.LOCK_UN)
        except (OSError, ValueError):
            with suppress(OSError, ValueError):
                self.close()
            raise

    def close_file(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            os.close(fd)

    def close(self):
        try:
            self.close_file()
        finally:
            try:
                os.close(self.watch)
            finally:
                os.close(self.dir_fd)

    def names_changed(self):
        # Invalidate on any structural event, including a queue overflow.
        try:
            os.read(self.watch, 65536)
        except BlockingIOError:
            return False
        while True:
            try:
                os.read(self.watch, 65536)
            except BlockingIOError:
                return True

    def open_file(self):
        self.close_file()
        path, dir_fd = self.path, self.dir_fd
        _recover_diff_stage_sink(path, dir_fd)
        with suppress(FileNotFoundError):
            os.unlink(f".{path.name}.repair", dir_fd=dir_fd)
        flags = os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
        self.fd = os.open(path.name, flags, 0o666, dir_fd=dir_fd)
        info = os.fstat(self.fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("diff-stage sink requires a regular file")
        self.offset = self.repair_tail(info.st_size)
        self.names_changed()

    def repair_tail(self, end):
        fd = self.fd
        if not end or os.pread(fd, 1, end - 1) == b"\n":
            return end

        # A process can die after publishing complete rows and a fragment.
        # Keep those rows and the live inode, reading backwards in bounded chunks.
        boundary = end - 1
        while boundary:
            start = max(0, boundary - DEFAULT_BUFFER_SIZE)
            data = os.pread(fd, boundary - start, start)
            if len(data) != boundary - start:
                raise OSError("short diff-stage tail read")
            newline = data.rfind(b"\n")
            if newline >= 0:
                boundary = start + newline + 1
                break
            boundary = start
        os.ftruncate(fd, boundary)
        os.fsync(fd)
        return boundary

    def quarantine(self, offset):
        path, dir_fd = self.path, self.dir_fd
        names = dict(src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        pending = f".{path.name}.pending"
        repair = f".{path.name}.repair"
        try:
            if offset:
                mode = stat.S_IMODE(os.fstat(self.fd).st_mode)
                with suppress(FileNotFoundError):
                    os.unlink(repair, dir_fd=dir_fd)
                target = os.open(repair, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=dir_fd)
                try:
                    os.fchmod(target, mode)
                    copied = 0
                    while copied < offset:
                        sent = os.sendfile(target, self.fd, copied, offset - copied)
                        if not sent:
                            raise OSError("short diff-stage repair")
                        copied += sent
                finally:
                    os.close(target)
                os.link(path.name, pending, follow_symlinks=False, **names)
                os.replace(repair, path.name, **names)
            else:
                os.replace(path.name, pending, **names)
        except OSError:
            if not offset:
                raise
            # A full filesystem can prevent rebuilding the clean prefix.
            # Remove the damaged inode from the public name before cooldown.
            with suppress(OSError):
                os.unlink(repair, dir_fd=dir_fd)
            os.replace(path.name, pending, **names)
        finally:
            self.close_file()
        _recover_diff_stage_sink(path, dir_fd)

    def append(self, batch):
        global _DIFF_STAGE_ROLLBACK_FAILURES

        if self.fd is None or self.names_changed():
            self.open_file()
        fd = self.fd
        # A cooperating process can append between flushes. Keep its clean
        # bytes when rolling back our own write.
        end = os.lseek(fd, 0, os.SEEK_END)
        if end != self.offset:
            self.offset = self.repair_tail(end)
        try:
            # A batch is already serialized, including its final newline.
            # Use one write even beyond PIPE_BUF. A short regular-file write
            # can be read before rollback, so readers needing a clean snapshot
            # must take a shared lock on the same directory.
            size = len(batch)
            if os.write(fd, batch) != size:
                raise OSError("short diff-stage write")
        except (OSError, ValueError):
            try:
                os.ftruncate(fd, self.offset)
                os.fsync(fd)
            except (OSError, ValueError):
                _DIFF_STAGE_ROLLBACK_FAILURES += 1
                self.quarantine(self.offset)
                return False
            raise
        self.offset += size
        return True


def _discard_diff_stage_sink():
    global _DIFF_STAGE_SINK

    sink, _DIFF_STAGE_SINK = _DIFF_STAGE_SINK, None
    if sink is not None:
        with suppress(OSError, ValueError):
            sink.close()


def _prepare_diff_stage_sink(path):
    global _DIFF_STAGE_SINK

    key = os.fspath(path)
    sink = _DIFF_STAGE_SINK
    if sink is None or sink.key != key:
        _discard_diff_stage_sink()
        sink = _DIFF_STAGE_SINK = _DiffStageSink(key)
    return sink


def _snapshot_diff_stages(path):
    _p2_loss.sink_snapshot(path, attempted=_DIFF_STAGE_ATTEMPTED, written=_DIFF_STAGE_WRITTEN,
                           dropped=_DIFF_STAGE_DROPPED, rotations=_DIFF_STAGE_ROTATIONS,
                           rotation_failures=_DIFF_STAGE_ROTATION_FAILURES,
                           rollback_failures=_DIFF_STAGE_ROLLBACK_FAILURES)


def _write_diff_stages(path):
    global _DIFF_STAGE_DROPPED, _DIFF_STAGE_RETRY_AT, _DIFF_STAGE_WRITTEN

    accounting = bool(_p2_loss.sidecar_path)
    if not _DIFF_STAGE_BUFFER:
        if accounting:
            _snapshot_diff_stages(path)
        return
    appended = False
    try:
        sink = _prepare_diff_stage_sink(path)
        fcntl.flock(sink.dir_fd, fcntl.LOCK_EX)
        try:
            appended = sink.append(_DIFF_STAGE_BUFFER)
        finally:
            fcntl.flock(sink.dir_fd, fcntl.LOCK_UN)
    except (OSError, ValueError):
        _discard_diff_stage_sink()
        _DIFF_STAGE_RETRY_AT = time.monotonic() + 1
    else:
        _DIFF_STAGE_RETRY_AT = 0.0
    finally:
        if not appended:
            _DIFF_STAGE_DROPPED += _DIFF_STAGE_BUFFER.count(b"\n")
        elif accounting:
            _DIFF_STAGE_WRITTEN += _DIFF_STAGE_BUFFER.count(b"\n")
        _DIFF_STAGE_BUFFER.clear()
        if accounting:
            _snapshot_diff_stages(path)


def _flush_diff_stages(path):
    with _DIFF_STAGE_LOCK:
        _write_diff_stages(path)


def _close_diff_stages(path):
    with _DIFF_STAGE_LOCK:
        _write_diff_stages(path)
        sink = _DIFF_STAGE_SINK
        if sink is not None:
            try:
                with suppress(OSError, ValueError):
                    if sink.fd is not None:
                        os.fsync(sink.fd)
                    os.fsync(sink.dir_fd)
            finally:
                _discard_diff_stage_sink()


def _reset_diff_stages_after_fork():
    global _DIFF_STAGE_LOCK, _DIFF_STAGE_DROPPED, _DIFF_STAGE_RETRY_AT, _DIFF_STAGE_ROLLBACK_FAILURES
    global _DIFF_STAGE_ROTATIONS, _DIFF_STAGE_ROTATION_FAILURES
    global _DIFF_STAGE_ATTEMPTED, _DIFF_STAGE_WRITTEN
    _DIFF_STAGE_LOCK = threading.Lock()
    _DIFF_STAGE_BUFFER.clear()
    _DIFF_STAGE_THREAD.__dict__.clear()
    _p2_loss._epoch.cache_clear()
    _DIFF_STAGE_DROPPED = 0
    _DIFF_STAGE_ATTEMPTED = 0
    _DIFF_STAGE_WRITTEN = 0
    _DIFF_STAGE_RETRY_AT = 0.0
    _DIFF_STAGE_ROLLBACK_FAILURES = 0
    _DIFF_STAGE_ROTATIONS = 0
    _DIFF_STAGE_ROTATION_FAILURES = 0
    _discard_diff_stage_sink()


if _DIFF_STAGE_PATH:
    with suppress(OSError, ValueError):
        _prepare_diff_stage_sink(_DIFF_STAGE_PATH)
    atexit.register(_close_diff_stages, _DIFF_STAGE_PATH)
    os.register_at_fork(after_in_child=_reset_diff_stages_after_fork)


@cache
def _boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


def _stamp_diff_result_ready(path):
    global _DIFF_STAGE_DROPPED, _DIFF_STAGE_ATTEMPTED
    ready = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
    ids = getattr(_DIFF_STAGE_THREAD, "ids", None)
    if ids is None:
        pid, _, tid = os.readlink("/proc/thread-self").split("/")
        ids = _DIFF_STAGE_THREAD.ids = (int(pid), int(tid))
    pid, tid = ids
    join = _DIFF_STAGE_JOIN.get() or os.environ.get("VE_DIFF_STAGE_JOIN_ID")
    row = dict(
        schema="toro.external.stage/v1", stage="diff_result_ready", role="capture",
        join_id=join or f"{pid}/{tid}/{ready}", pid=pid, tid=tid,
        start_ns=ready, end_ns=ready, status="ok", bytes=None,
        boot_id=_boot_id(), time_namespace_id=os.readlink("/proc/self/ns/time"),
    )
    record = (json.dumps(row, separators=(",", ":")) + "\n").encode("ascii")
    with _DIFF_STAGE_LOCK:
        if _p2_loss.sidecar_path:
            _DIFF_STAGE_ATTEMPTED += 1
        if _DIFF_STAGE_RETRY_AT and time.monotonic() < _DIFF_STAGE_RETRY_AT:
            _DIFF_STAGE_DROPPED += 1
            return
        _DIFF_STAGE_BUFFER.extend(record)
        if len(_DIFF_STAGE_BUFFER) >= _DIFF_STAGE_BATCH:
            _write_diff_stages(path)


if __name__ == '__main__':
    sys.exit(main())
