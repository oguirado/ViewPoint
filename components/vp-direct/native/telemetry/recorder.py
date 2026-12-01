# SPDX-License-Identifier: AGPL-3.0-only
"""Python scope entry and asynchronous export for the native observation recorder."""

from contextlib import ExitStack
import ctypes as c
import json
import os
from pathlib import Path
import re
import stat
import threading
import time
import weakref


SESSION_ENV = "TORO_TELEMETRIA_SESSION_ID"
OPERATIONS = ("observe", "receipt", "refuse")
AMOUNTS = ("logical_bytes", "copy_bytes", "dram_bytes", "nvme_bytes", "wait_ns")
DROP_FIELDS = ("ring_drops", "unregistered_drops", "invalid_drops")
SESSION_PATTERN = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
SHA_PATTERN = r"(?:[a-f0-9]{40}|[a-f0-9]{64})"


class _Event(c.Structure):
    _fields_ = [(name, c.c_uint64) for name in ("timestamp_ns", "sequence", "reference")]
    _fields_ += [("boundary", c.c_uint32)]


class _Counts(c.Structure):
    names = ("calls", "admitted", *DROP_FIELDS, "complete_scopes", "unclosed_scopes")
    _fields_ = [(name, c.c_uint64) for name in names]


class Recorder:
    def __init__(self, library):
        self.library = native = c.PyDLL(str(Path(library).resolve()))
        pointer = c.c_void_p
        for name, result, args in (
            ("compiled_in", c.c_int, ()),
            ("create", pointer, (c.c_size_t,)),
            ("begin", c.c_uint64, (pointer,)),
            ("end", c.c_int, (pointer, c.c_uint64, c.c_uint)),
            ("stop", c.c_int, (pointer,)),
            ("read", c.c_size_t, (pointer, c.POINTER(_Event), c.c_size_t)),
            ("account", c.c_int, (pointer, c.POINTER(_Counts))),
            ("destroy", None, (pointer,)),
        ):
            function = getattr(native, "vp_probe_" + name)
            function.restype = result
            function.argtypes = args

    @property
    def compiled_in(self):
        return bool(self.library.vp_probe_compiled_in())

    def dormant(self):
        return Probe(self.library, None)


class Probe:
    def __init__(self, native, handle, cpus=None, *, owns_handle=False):
        self.native = native
        self.handle = handle
        self._cpus = cpus
        if owns_handle:
            # A method already in flight retains self even when Capture revokes it.
            # Free only after both the consumer and every such caller release it.
            weakref.finalize(self, native.vp_probe_destroy, handle).atexit = False

    def begin(self):
        return self.native.vp_probe_begin(self.handle)

    def end(self, reference, *, accepted):
        if reference:
            return bool(self.native.vp_probe_end(self.handle, reference, 1 if accepted else 2))
        return False

    def stop(self):
        if self._cpus is not None and os.sched_getaffinity(0) != self._cpus:
            raise ValueError("producer cpuset mismatch")
        if not self.native.vp_probe_stop(self.handle):
            raise RuntimeError("producer stop refused")

    def _account(self):
        counts = _Counts()
        if not self.native.vp_probe_account(self.handle, c.byref(counts)):
            raise RuntimeError("open producer")
        result = {name: getattr(counts, name) for name in counts.names}
        result["drops"] = sum(result[field] for field in DROP_FIELDS)
        return result


def _private_sink(directory_fd, name):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    return os.fdopen(os.open(name, flags, 0o600, dir_fd=directory_fd), "w", encoding="ascii")


def _jsonl(stream, value):
    stream.write(json.dumps(value, separators=(",", ":")) + "\n")


class Capture:
    """Register on each producer thread, start the consumer, then stop and join producers.

    A capture directory must be fresh, private and owned by the current user.
    Finish returns emitter accounting only after both sinks close successfully.
    """

    def __init__(self, recorder, directory, git_sha, *, toro_session, capacity=4096):
        session = os.environ.get(SESSION_ENV, "")
        if not re.fullmatch(SESSION_PATTERN, session) or not re.fullmatch(SHA_PATTERN, git_sha):
            raise ValueError("missing or invalid capture identity")
        if not recorder.compiled_in:
            raise ValueError("recorder compiled out")
        if not (2 <= capacity <= 65536 and capacity & (capacity - 1) == 0):
            raise ValueError("invalid ring capacity")
        cpus = os.sched_getaffinity(0)
        if not cpus:
            raise ValueError("missing emitter cpuset")
        if type(toro_session) is not int or not 0 < toro_session < (1 << 64):
            raise ValueError("missing registered Toro session")
        self._toro_session = toro_session
        self._native = recorder.library
        self._directory = directory
        self._capacity = capacity
        self._cpus = cpus
        self._common = dict(schema="toro.telemetria/v1", session_id=session,
                            process_id=os.getpid(), git_sha=git_sha,
                            cpuset=",".join(map(str, sorted(cpus))))
        self._producers = {}
        self._lock = threading.RLock()
        self._sequence = {}
        self._finish = threading.Event()
        self._worker = None
        self._accounts = None
        self._closed = False
        self._error = None

    def __enter__(self):
        return self

    def register(self):
        with self._lock:
            if self._worker is not None or self._closed:
                raise RuntimeError("registration closed")
            thread = threading.get_native_id()
            if thread in self._producers or len(self._producers) >= 32:
                raise ValueError("producer already registered or roster full")
            if os.sched_getaffinity(0) != self._cpus:
                raise ValueError("producer cpuset mismatch")
            handle = self._native.vp_probe_create(self._capacity)
            if not handle:
                raise MemoryError("ring allocation failed")
            try:
                probe = Probe(self._native, handle, self._cpus, owns_handle=True)
            except Exception:
                self._native.vp_probe_destroy(handle)
                raise
            self._producers[thread] = probe
            return probe

    def start(self):
        with self._lock:
            if self._closed or self._worker is not None or not self._producers:
                raise RuntimeError("capture already started or missing producer")
            worker = threading.Thread(target=self._export, name="vp-telemetry-export")
            self._worker = worker
            try:
                worker.start()
            except RuntimeError:
                self._worker = None
                raise

    def _export(self):
        try:
            with ExitStack() as close:
                fd = os.open(self._directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
                close.callback(os.close, fd)
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
                    raise ValueError("capture directory is not private and owned")
                rows = close.enter_context(_private_sink(fd, "events.jsonl"))
                causes = close.enter_context(_private_sink(fd, "causes.jsonl"))
                batch = (_Event * 64)()
                stopping = self._finish.is_set()
                while not stopping:
                    self._drain(rows, causes, batch)
                    stopping = self._finish.wait(0.01)
                accounts = {str(thread): probe._account() for thread, probe in self._producers.items()}
                if os.sched_getaffinity(0) != self._cpus:
                    raise ValueError("exporter cpuset mismatch")
                while self._drain(rows, causes, batch):
                    pass
                # Earlier sweeps have already removed their rows from the rings.
                # The consumer tracks their totals separately from producer accounting.
                totals = {field: sum(account[field] for account in accounts.values())
                          for field in (*DROP_FIELDS, "unclosed_scopes")}
                count = sum(self._sequence.values())
                if any(self._sequence.get(int(thread), 0) != account["admitted"]
                       for thread, account in accounts.items()):
                    raise ValueError("producer and exporter counts differ")
                _jsonl(rows, dict(self._common, kind="checkpoint",
                                   timestamp_ns=time.clock_gettime_ns(time.CLOCK_MONOTONIC),
                                   final=totals["unclosed_scopes"] == 0, record_count=count,
                                   **{field: totals[field] for field in DROP_FIELDS}))
            self._accounts = accounts
        except Exception as error:
            # Export frames can keep producers alive after capture abandonment.
            self._error = error.with_traceback(None)

    def _drain(self, rows, causes, batch):
        total = 0
        for thread, probe in self._producers.items():
            count = self._native.vp_probe_read(probe.handle, batch, len(batch))
            for index in range(count):
                event = batch[index]
                if event.sequence != self._sequence.get(thread, 0) + 1:
                    raise ValueError("exporter sequence gap")
                payload = dict(thread=thread, sequence=event.sequence,
                               toro_session=self._toro_session,
                               lane=None, generation=None, reference=event.reference,
                               component="viewpoint", operation=OPERATIONS[event.boundary],
                               status=0, source=None, destination=None, hash="absent",
                               **dict.fromkeys(AMOUNTS))
                _jsonl(rows, dict(self._common, kind="event", timestamp_ns=event.timestamp_ns,
                                   **payload))
                for field in AMOUNTS:
                    _jsonl(causes, dict(session_id=self._common["session_id"],
                                       process_id=self._common["process_id"], thread=thread,
                                       sequence=event.sequence, field=field, cause="unavailable"))
                self._sequence[thread] = event.sequence
            total += count
        return total

    def finish(self):
        with self._lock:
            if self._worker is None:
                raise RuntimeError("capture did not start")
            self._finish.set()
            self._worker.join()
            if self._error is not None:
                raise RuntimeError("capture export failed") from self._error
            return dict(session_id=self._common["session_id"], toro_session=self._toro_session,
                        clock_domain="CLOCK_MONOTONIC",
                        emitters={str(self._common["process_id"]): {
                            "git_sha": self._common["git_sha"], "cpuset": self._common["cpuset"],
                            "components": ["viewpoint"], "producers": self._accounts,
                        }})

    def __exit__(self, error_type, *_):
        with self._lock:
            self._closed = True
            try:
                if self._worker is not None:
                    if error_type is None and self._accounts is None:
                        self.finish()
                    elif error_type is not None:
                        self._finish.set()
                        self._worker.join()
            finally:
                # The worker's target also holds Capture until it returns. If
                # interrupted during join, keep its roster intact for that drain.
                if self._worker is None or not self._worker.is_alive():
                    for probe in self._producers.values():
                        probe.handle = None
                    self._producers.clear()
