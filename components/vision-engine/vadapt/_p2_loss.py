# @module {"id":"va.p2_loss","layer":4,"owner":"ARCH","deps":[],"book":"HB-VC-s2-change"}
"""Append vqa.lv-p2-sidecar/v1 JSONL to VE_P2_LOSS_PATH, configured at process start.

Each completed describe has one record. Missing stages have no observed
counts. Stale counts cover regular crop_N.png files when crop_dir is supplied.

With VE_DIFF_STAGE_PATH also set, flush and shutdown write cumulative
diff_stage_sink snapshots. Read the last snapshot for each (pid, epoch).
"""

from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import cache, wraps
import json
import os
import re
import stat
import time

sidecar_path = os.environ.get("VE_P2_LOSS_PATH")
_counts = ContextVar("p2_loss_counts", default=None)
_blocked_path = None
_crop_name = re.compile(r"crop_(0|[1-9][0-9]*)\.png")


@cache
def _epoch(pid):
    return time.time_ns()


def _same_file(left, right):
    if os.path.realpath(left) == os.path.realpath(right):
        return True
    with suppress(FileNotFoundError):
        return os.path.samefile(left, right)
    return False


def protect_outputs(marks_out, crop_dir):
    """Disable the configured sidecar if it aliases a product artifact."""
    global _blocked_path
    path = sidecar_path
    if not path or path == _blocked_path or (marks_out is None and crop_dir is None):
        return
    try:
        if marks_out is not None and _same_file(path, marks_out):
            _blocked_path = path
            return
        if crop_dir is not None:
            parent = os.path.realpath(crop_dir)
            resolved = os.path.realpath(path)
            unresolved = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
            if any(os.path.dirname(candidate) == parent and _crop_name.fullmatch(os.path.basename(candidate))
                   for candidate in (resolved, unresolved)):
                _blocked_path = path
                return
            with suppress(FileNotFoundError):
                if os.stat(path).st_nlink > 1 and any(
                        _same_file(path, candidate.path)
                        for candidate in _crop_entries(crop_dir)):
                    _blocked_path = path
    except (OSError, ValueError):
        _blocked_path = path


def _append(path, kind, *, stage_path=None, **fields):
    # Sidecar failures must not change replies or either kind of output.
    with suppress(ImportError, OSError, ValueError):
        import fcntl

        if path == _blocked_path or (stage_path and _same_file(path, stage_path)):
            return
        pid = os.getpid()
        data = (json.dumps(dict(schema="vqa.lv-p2-sidecar/v1", kind=kind, pid=pid,
                                epoch=_epoch(pid), **fields),
                           sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path, flags, 0o600), "wb", buffering=0) as stream:
            info = os.fstat(stream.fileno())
            if path == _blocked_path or not stat.S_ISREG(info.st_mode):
                return
            if stage_path:
                with suppress(FileNotFoundError):
                    if os.path.samestat(info, os.stat(stage_path)):
                        return
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            end = os.lseek(stream.fileno(), 0, os.SEEK_END)
            if stream.write(data) != len(data):
                stream.truncate(end)


def _crop_entries(directory):
    with os.scandir(directory) as entries:
        yield from (entry for entry in entries if _crop_name.fullmatch(entry.name))


@contextmanager
def suspended():
    if not collecting():
        yield
        return
    token = _counts.set(None)
    try:
        yield
    finally:
        _counts.reset(token)


def collecting():
    return _counts.get() is not None


def count(stage, eligible, emitted):
    counts = _counts.get()
    if counts is not None:
        totals = counts.setdefault(stage, dict(eligible=0, emitted=0, dropped=0))
        totals["eligible"] += eligible
        totals["emitted"] += emitted
        totals["dropped"] += eligible - emitted


def measure_describe(describe):
    @wraps(describe)
    def measured(*args, **kwargs):
        if not sidecar_path:
            return describe(*args, **kwargs)
        counts = {}
        token = _counts.set(counts)
        try:
            result = describe(*args, **kwargs)
        finally:
            _counts.reset(token)
        fields = {}
        if "crop_pngs" in result:
            try:
                written = {os.path.basename(name) for name in result["crop_pngs"]}
                fields["stale_crop_files"] = sum(
                    entry.name not in written and entry.is_file(follow_symlinks=False)
                    for entry in _crop_entries(result["crop_dir"]))
            except OSError:
                fields["stale_crop_scan_errors"] = 1
        _append(sidecar_path, "describe", stage_path=os.environ.get("VE_DIFF_STAGE_PATH"),
                counts=counts, capped_describe=int(any(row["dropped"] > 0 for row in counts.values())),
                **fields)
        return result

    return measured


def sink_snapshot(path, *, attempted, written, dropped, rotations, rotation_failures,
                  rollback_failures):
    if sidecar_path:
        _append(sidecar_path, "diff_stage_sink", stage_path=path, attempted=attempted,
                written=written, dropped=dropped, rotations=rotations,
                rotation_failures=rotation_failures, rollback_failures=rollback_failures)
