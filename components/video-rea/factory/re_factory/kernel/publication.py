# SPDX-License-Identifier: AGPL-3.0-only
"""Publish complete artifact directories through one same-filesystem rename."""

import ctypes
import errno
import os
import shutil
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path

from .profiles import MAX_JSON_BYTES, KernelError, canonical_s
from .records import validate_envelope

RECEIPT_NAME = "receipt.json"
_AT_FDCWD = -100
_RENAME_NOREPLACE = 1


class _PublicationDurabilityUnknown(KernelError):
    def __init__(self, path, destination, parent_stat, bundle_stat, files):
        super().__init__("publication_durability_unknown", path)
        self._destination = destination
        self._parent_stat = parent_stat
        self._bundle_stat = bundle_stat
        self._files = files


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_file(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _rename_directory(source, target):
    # Plain POSIX rename can replace an empty directory created by another writer.
    try:
        renameat2 = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError as error:
        raise OSError(errno.ENOSYS, "renameat2 is unavailable") from error
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                          ctypes.c_char_p, ctypes.c_uint)
    renameat2.restype = ctypes.c_int
    if renameat2(_AT_FDCWD, os.fsencode(source), _AT_FDCWD, os.fsencode(target),
                 _RENAME_NOREPLACE) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def _publication_inputs(artifacts, receipt):
    validate_envelope(receipt)
    if receipt["kind"] != "result":
        raise KernelError("schema_mismatch", "$/kind")
    receipt_bytes = canonical_s(receipt)
    if len(receipt_bytes) > MAX_JSON_BYTES:
        raise KernelError("json_size_limit", "$/receipt")

    files = dict(artifacts)
    for name, data in files.items():
        if (type(name) is not str or name in ("", ".", "..", RECEIPT_NAME)
                or "/" in name or "\x00" in name or type(data) is not bytes):
            raise KernelError("invalid_artifact")
    return files, receipt_bytes


def publish(destination, artifacts, receipt):
    """Stage named byte payloads, write the receipt last, then publish the directory.

    The destination is immutable and its parent must already exist. An
    interrupted writer can leave a hidden staging directory for cleanup.
    For fixtures, retain a publication_durability_unknown error for readback.
    """
    destination = Path(destination)
    if not destination.name or destination.is_symlink() or destination.exists():
        raise KernelError("publication_conflict", str(destination), rc=5)
    files, receipt_bytes = _publication_inputs(artifacts, receipt)
    staging = None
    try:
        readback_destination = destination.absolute()
        staging = Path(tempfile.mkdtemp(prefix=".re-publish-", dir=destination.parent))
        for name in sorted(files):
            _write_file(staging / name, files[name])
        _write_file(staging / RECEIPT_NAME, receipt_bytes)
        _sync_dir(staging)
        parent_stat = staging.parent.stat()
        bundle_stat = staging.stat()
        _rename_directory(staging, destination)
        staging = None
    except OSError as error:
        if error.errno in (errno.EEXIST, errno.ENOTEMPTY):
            raise KernelError("publication_conflict", str(destination), rc=5) from error
        raise KernelError("publication_failed", str(destination)) from error
    finally:
        if staging is not None:
            shutil.rmtree(staging)

    try:
        _sync_dir(destination.parent)
    except OSError as error:
        try:
            visible_stat = readback_destination.lstat()
        except OSError:
            visible_stat = None
        if visible_stat is None or not os.path.samestat(bundle_stat, visible_stat):
            raise KernelError("publication_durability_unknown", str(destination)) from error
        raise _PublicationDurabilityUnknown(
            str(destination), readback_destination, parent_stat, visible_stat,
            {**files, RECEIPT_NAME: receipt_bytes},
        ) from error
    return destination


def _file_matches(bundle_fd, name, data):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(name, flags, dir_fd=bundle_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size != len(data):
            return False
        expected = memoryview(data)
        chunk_size = 64 * 1024
        with os.fdopen(fd, "rb", closefd=False) as source:
            for offset in range(0, len(expected), chunk_size):
                chunk = expected[offset:offset + chunk_size]
                if source.read(len(chunk)) != chunk:
                    return False
            return not source.read(1) and os.fstat(fd).st_ctime_ns == before.st_ctime_ns
    finally:
        os.close(fd)


def _same_destination(destination, parent_fd, parent_stat, bundle_stat):
    named_bundle = os.stat(destination.name, dir_fd=parent_fd, follow_symlinks=False)
    return (os.path.samestat(parent_stat, destination.parent.stat())
            and os.path.samestat(bundle_stat, named_bundle)
            and bundle_stat.st_ctime_ns == named_bundle.st_ctime_ns)


def reconcile_fixture_publication(failure, artifacts, receipt, *, origin):
    """Reopen the fixture named by a post-rename failure and sync its parent.

    Pass the exception from publish and the original artifacts and result
    receipt. The caller must keep the fixture immutable. Success returns the
    absolute destination path. A failed retry carries the same readback inputs.
    """
    if type(origin) is not str or origin != "fixture":
        raise KernelError("LIVE_EXECUTION_PARKED", "$/origin", rc=3)
    if not isinstance(failure, _PublicationDurabilityUnknown):
        raise KernelError("publication_reconciliation_unbound")

    destination = failure._destination
    mismatch = KernelError("publication_reconciliation_mismatch", str(destination), rc=5)
    files, receipt_bytes = _publication_inputs(artifacts, receipt)
    files[RECEIPT_NAME] = receipt_bytes
    if files != failure._files:
        raise mismatch

    flags = os.O_RDONLY | os.O_DIRECTORY
    with ExitStack() as handles:
        try:
            parent_fd = os.open(destination.parent, flags)
            handles.callback(os.close, parent_fd)
            parent_stat = os.fstat(parent_fd)
            if not os.path.samestat(parent_stat, failure._parent_stat):
                raise mismatch

            bundle_fd = os.open(destination.name, flags | os.O_NOFOLLOW, dir_fd=parent_fd)
            handles.callback(os.close, bundle_fd)
            bundle_stat = os.fstat(bundle_fd)
            if not os.path.samestat(bundle_stat, failure._bundle_stat):
                raise mismatch
            if set(os.listdir(bundle_fd)) != files.keys():
                raise mismatch
            if not all(_file_matches(bundle_fd, name, data) for name, data in files.items()):
                raise mismatch
            if (bundle_stat.st_ctime_ns != failure._bundle_stat.st_ctime_ns
                    or not _same_destination(destination, parent_fd, parent_stat, bundle_stat)):
                raise mismatch

            try:
                os.fsync(parent_fd)
            except OSError as error:
                raise _PublicationDurabilityUnknown(
                    failure.path, destination, failure._parent_stat, failure._bundle_stat, failure._files,
                ) from error
            if not _same_destination(destination, parent_fd, parent_stat, bundle_stat):
                raise mismatch
        except OSError as error:
            raise mismatch from error
    return destination
