"""Durable custody for registered work-only JSONL exports.

The owner pins the approved path and row grammar for each export. Archive runs
in the close worker, outside measured operations. Its single publisher
serializes bounded cuts, and the manifest is authoritative over SQLite.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import dataclass
import errno
import fcntl
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
from zlib import crc32

from engine.contract.events import _canonical as _contract_canonical


MANIFEST_SCHEMA = "viewpoint.work.cut.v1"
VALUE_SCHEMA = "viewpoint.work.value.v1"
_LEGACY_REDUCER = "viewpoint.work.identity-count.v1"
REDUCER = "viewpoint.work.identity-count.v2"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,255}")
_TOKEN = re.compile(r"[A-Za-z0-9_/][A-Za-z0-9_.:/@+-]{0,255}")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,255}")
_FIELD_SEPARATOR = re.compile(r"[^a-z0-9]")
_FORBIDDEN = {
    "apikey", "apikeys", "authorization", "credential", "credentials", "password", "secret",
    "token", "operatortoken", "authtoken", "bearertoken", "leasesecret", "leasetoken", "targetkey",
    "prompt", "rawprompt", "privateprompt", "prompts", "argv", "rawargv", "privateargv",
    "command", "rawcommand", "commandcontent", "commandcontents", "rawcommandcontents", "rawpayload",
    "rawframe", "attachment", "attachments", "nativeattachment", "tokens", "privatekey",
    "accesstoken", "sessiontoken", "refreshtoken", "idtoken", "clientsecret", "accesskey", "authjson",
    "identityenv", "env", "rawcommandcontent", "rawcommands", "rawprompts", "privateprompts",
}
_SENSITIVE_PARTS = (
    "apikey", "authorization", "credential", "password", "secret", "privatekey", "targetkey", "operatortoken",
    "accesstoken", "authtoken", "sessiontoken", "refreshtoken", "leasetoken", "bearertoken",
    "rawprompt", "privateprompt", "rawargv", "privateargv", "rawargs", "privatecommand", "rawcommand", "commandcontent",
    "rawpayload", "rawframe", "nativeattachment",
)
_PRIVATE_NAMES = {"operator.token", "auth.json", "identity.env", ".target-key"}
_LOST_EVIDENCE = {
    "seal_missing", "seal_digest_mismatch", "parent_missing", "parent_expired",
    "object_digest_mismatch", "invalid_sealed_prefix",
}


class ArchiveError(ValueError):
    """An archive refusal that contains safe provenance only."""


class _UnsafeExport(ArchiveError):
    """A registered source could not be opened without following an unsafe path."""


class BoundedText:
    """An explicitly approved printable text field of at most 256 characters."""


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _digest(data):
    return sha256(data).hexdigest()


def _checked_digest(value):
    if not isinstance(value, str) or _DIGEST.fullmatch(value) is None:
        raise ArchiveError("invalid_digest")
    return value


def _opaque(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _token(value):
    return type(value) is str and _TOKEN.fullmatch(value) is not None


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ArchiveError("duplicate_json_key")
        result[key] = value
    return result


def _parse(data):
    def invalid_number(_):
        raise ArchiveError("invalid_json_number")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_constant=invalid_number)
    except (UnicodeError, ValueError, RecursionError):
        raise ArchiveError("invalid_json") from None


def _safe_path(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or any(
        name in _PRIVATE_NAMES or name.startswith(".env") or name.endswith((".key", ".env"))
        for name in (part.lower() for part in path.parts[1:])
    ):
        raise ArchiveError("forbidden_path")
    return path


@contextmanager
def _open_export(path):
    """Open a regular approved export without following any symlink."""
    path = _safe_path(path)
    try:
        with _parent_fd(path) as directory:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise _UnsafeExport("source_unavailable") from None
        raise ArchiveError("source_unavailable") from None
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ArchiveError("source_not_regular")
        yield source, info


@contextmanager
def _parent_fd(path):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        yield directory
    finally:
        os.close(directory)


def _field_normalized(name):
    if type(name) is not str or _FIELD.fullmatch(name) is None:
        raise ArchiveError("invalid_export_registration")
    normalized = _FIELD_SEPARATOR.sub("", name.lower())
    if normalized in _FORBIDDEN or any(part in normalized for part in _SENSITIVE_PARTS):
        raise ArchiveError("forbidden_export_field")
    if not normalized:
        raise ArchiveError("invalid_export_registration")
    return normalized


def _validate_rule(rule):
    if isinstance(rule, dict):
        names = set()
        for key, child in rule.items():
            normalized = _field_normalized(key)
            if normalized in names:
                raise ArchiveError("invalid_export_registration")
            names.add(normalized)
            _validate_rule(child)
    elif isinstance(rule, (list, tuple)):
        if not rule or (isinstance(rule, list) and len(rule) != 1):
            raise ArchiveError("invalid_export_registration")
        for child in rule:
            _validate_rule(child)
    elif rule not in (str, BoundedText, float, bool, int, type(None)):
        raise ArchiveError("invalid_export_registration")


def _safe_leaf(value, rule):
    if isinstance(rule, dict):
        return type(value) is dict and value.keys() <= rule.keys() and all(
            _safe_leaf(item, rule[key]) for key, item in value.items()
        )
    if isinstance(rule, list):
        return type(value) is list and all(_safe_leaf(item, rule[0]) for item in value)
    if isinstance(rule, tuple):
        return any(_safe_leaf(value, choice) for choice in rule)
    if rule is str:
        return _token(value)
    if rule is BoundedText:
        return type(value) is str and len(value) <= 256 and (not value or value.isprintable())
    if rule is float:
        return type(value) is float and math.isfinite(value)
    return rule in (bool, int, type(None)) and type(value) is rule


@dataclass(frozen=True)
class ExportPolicy:
    """Trusted registration with an exact path and an allowlisted row grammar.

    Use scalar types, dicts for nested field allowlists, [rule] for arrays and
    tuples of rules for alternatives. Use str for opaque tokens and BoundedText
    for individually approved printable text fields.
    Key fields must identify the immutable native row within producer/schema.
    Declare an exact_field when the native schema carries attribution grades.
    """

    path: Path
    producer: str
    native_schema: str
    fields: dict
    key_fields: tuple[str, ...]
    required: tuple[str, ...] = ()
    exact_field: str | None = None

    def validate(self, row):
        if not _safe_leaf(row, self.fields):
            raise ArchiveError("unapproved_row")
        if any(name not in row for name in (*self.required, *self.key_fields)):
            raise ArchiveError("missing_required_field")
        if any(not (_token(row[name]) or _integer(row[name])) for name in self.key_fields):
            raise ArchiveError("invalid_native_key")
        if "schema" in row and row["schema"] != self.native_schema:
            raise ArchiveError("unexpected_native_schema")


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(path, data):
    """Return the bytes written to stage an immutable object or seal."""
    written = 0
    if not os.path.lexists(path):
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-") as pending:
            written = pending.write(data)
            pending.flush()
            os.fsync(pending.fileno())
            pending.seek(0)
            if pending.read() != data:
                raise ArchiveError("staging_verification_failed")
            try:
                os.link(pending.name, path)
            except FileExistsError:
                pass
            else:
                _sync_dir(path.parent)
                return written
    try:
        with _open_export(path) as (sealed, _):
            if sealed.read(len(data) + 1) == data:
                return written
    except ArchiveError:
        pass
    raise ArchiveError("immutable_publication_conflict")


def _check_directory(path):
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ArchiveError("unsafe_archive_layout")


def _create_directory(path):
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        _check_directory(path)
    else:
        _sync_dir(path.parent)


@contextmanager
def _custody_file(path, missing):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise ArchiveError(missing) from None
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ArchiveError("unsafe_archive_layout")
        yield stream


class Archive:
    """Work archive. Use a private store root and only owner-approved exports."""

    def __init__(self, root, exports, *, max_cut_bytes, disk_reserve_bytes, on_safety_fault=None):
        if not _integer(max_cut_bytes, 1) or not _integer(disk_reserve_bytes, 1):
            raise ArchiveError("explicit_positive_limits_required")
        self.root = _safe_path(Path(root).absolute())
        if self.root == self.root.parent:
            raise ArchiveError("unsafe_archive_layout")
        self.objects = self.root / "objects" / "sha256"
        self.manifests = self.root / "manifests"
        self.values = self.root / "values"
        self.expired = self.root / "expired"
        self.index = self.root / "index.sqlite3"
        self._dirty = self.root / ".index-dirty"
        self._ready = self.root / ".index-ready"
        self._directories = (self.objects.parent, self.objects, self.manifests, self.values, self.expired)
        self._on_safety_fault = on_safety_fault
        self._exports = deepcopy(dict(exports))
        try:
            for name, policy in self._exports.items():
                if not all(map(_opaque, (name, policy.producer, policy.native_schema))):
                    raise ArchiveError("invalid_export_registration")
                _safe_path(policy.path)
                if type(policy.fields) is not dict:
                    raise ArchiveError("invalid_export_registration")
                _validate_rule(policy.fields)
                fields = (*policy.key_fields, *policy.required)
                if not policy.key_fields or not set(fields) <= policy.fields.keys():
                    raise ArchiveError("invalid_export_registration")
                if policy.exact_field is not None and policy.exact_field not in policy.fields:
                    raise ArchiveError("invalid_export_registration")
        except ArchiveError as exc:
            if str(exc) in {"forbidden_path", "forbidden_export_field"}:
                self._notify("FORBIDDEN_EVIDENCE")
            raise
        self.max_cut_bytes = max_cut_bytes
        self.disk_reserve_bytes = disk_reserve_bytes

    def _notify(self, reason):
        if self._on_safety_fault is not None:
            self._on_safety_fault(reason)

    @contextmanager
    def _locked(self, *, write=False):
        if self.root.resolve() != self.root:
            raise ArchiveError("unsafe_archive_layout")
        if write:
            self.root.mkdir(mode=0o700, exist_ok=True)
        flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY)
        try:
            fd = os.open(self.root / ".lock", flags, 0o600)
        except FileNotFoundError:
            if write:
                raise
            yield False
            return
        with os.fdopen(fd, "rb") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ArchiveError("unsafe_archive_layout")
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            if write and not os.path.lexists(self.objects.parent):
                # Order initial root publication before its contents, including
                # when another process won the mkdir race.
                _sync_dir(self.root.parent)
            for path in self._directories:
                if write:
                    _create_directory(path)
                elif os.path.lexists(path):
                    _check_directory(path)
            index_files = (self.index, self._dirty, self._ready, *(
                self.root / (self.index.name + suffix) for suffix in ("-journal", "-wal", "-shm")
            ))
            for path in index_files:
                if os.path.lexists(path) and not stat.S_ISREG(path.lstat().st_mode):
                    raise ArchiveError("unsafe_archive_layout")
            yield True

    @contextmanager
    def _db(self, path, *, create=False, read_only=False):
        mode = "ro" if read_only else "rwc" if create else "rw"
        with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db:
            if not read_only:
                db.execute("PRAGMA synchronous=FULL")
            with db:
                if create:
                    db.execute(
                        "CREATE TABLE cuts (id TEXT PRIMARY KEY, source TEXT, generation TEXT, "
                        "start INTEGER, end INTEGER, snapshot_end INTEGER, digest TEXT)"
                    )
                    db.execute("CREATE INDEX cut_digest ON cuts(digest)")
                    db.execute("CREATE UNIQUE INDEX cut_cursor ON cuts(source,generation,start,snapshot_end)")
                    db.execute("CREATE INDEX cut_latest ON cuts(source,generation,end DESC,start,snapshot_end DESC)")
                yield db

    def _index_current(self):
        return self.index.exists() and self._ready.exists() and not self._dirty.exists()

    def _mark_dirty(self):
        # The existence of this empty marker is the recovery signal.
        fd = os.open(self._dirty, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        _sync_dir(self.root)

    def _clear_dirty(self):
        # A crash that resurrects the marker only causes a safe index rebuild.
        self._dirty.unlink(missing_ok=True)

    def _ensure_index(self):
        if not self._index_current():
            self._replace_index(self._indexed_manifests())

    @contextmanager
    def _read_index(self):
        while True:
            with self._locked() as exists:
                if not exists:
                    yield None
                    return
                if self._index_current():
                    with self._db(self.index, read_only=True) as db:
                        yield db
                    return
            with self._locked(write=True):
                self._ensure_index()

    def _read_seal(self, directory, digest):
        path = directory / (_checked_digest(digest) + ".json")
        if path.is_symlink():
            raise ArchiveError("unsafe_archive_layout")
        with _custody_file(path, "seal_missing") as stream:
            data = stream.read()
        if _digest(data) != digest:
            raise ArchiveError("seal_digest_mismatch")
        seal = _parse(data)
        if not isinstance(seal, dict):
            raise ArchiveError("invalid_seal")
        try:
            canonical = _json(seal)
        except (ValueError, RecursionError):
            raise ArchiveError("invalid_seal") from None
        if canonical != data:
            raise ArchiveError("noncanonical_seal")
        return seal

    def _manifest(self, cut_id):
        manifest = self._read_seal(self.manifests, cut_id)
        if manifest.get("schema") != MANIFEST_SCHEMA:
            raise ArchiveError("unexpected_manifest_schema")
        return manifest

    def _indexed_manifests(self):
        for path in sorted(self.manifests.glob("*.json")):
            yield path.stem, self._manifest(path.stem)

    @staticmethod
    def _index_row(cut_id, cut):
        return (
            cut_id, cut["source"], cut["generation"], cut["start_offset"], cut["end_offset"],
            cut["snapshot_end"], cut["object_digest"],
        )

    def _space(self, required):
        if shutil.disk_usage(self.root).free - required < self.disk_reserve_bytes:
            raise ArchiveError("insufficient_disk_headroom")

    def _stored_object(self, digest, *, include_expired=False):
        _checked_digest(digest)
        if not include_expired and (self.expired / (digest + ".json")).exists():
            raise ArchiveError("parent_expired")
        path = self.objects / digest
        if path.is_symlink():
            raise ArchiveError("unsafe_archive_layout")
        with _custody_file(path, "parent_missing") as stream:
            data = stream.read(self.max_cut_bytes + 1)
        if len(data) > self.max_cut_bytes or _digest(data) != digest:
            raise ArchiveError("object_digest_mismatch")
        return data

    @staticmethod
    def _verify_prefix(cut, data):
        if (
            len(data) != cut["end_offset"] - cut["start_offset"]
            or f"{crc32(data):08x}" != cut["crc32"]
            or (data and not data.endswith(b"\n"))
            or data.count(b"\n") != cut["rows"]
        ):
            raise ArchiveError("invalid_sealed_prefix")

    def _cut_data(self, cut):
        data = self._stored_object(cut["object_digest"])
        self._verify_prefix(cut, data)
        return data

    def _source_policy(self, source, generation):
        policy = self._exports.get(source) if _opaque(source) else None
        if policy is None:
            raise ArchiveError("unregistered_export")
        if not _opaque(generation):
            raise ArchiveError("invalid_cursor")
        return policy

    @staticmethod
    def _latest_cut(db, source, generation):
        return db.execute(
            "SELECT id,end FROM cuts WHERE source=? AND generation=? "
            "ORDER BY end DESC,start,snapshot_end DESC LIMIT 1", (source, generation),
        ).fetchone()

    @staticmethod
    def _find_cut(db, source, generation, start, snapshot_end):
        return db.execute(
            "SELECT id FROM cuts WHERE source=? AND generation=? AND start=? AND snapshot_end=?",
            (source, generation, start, snapshot_end),
        ).fetchone()

    @staticmethod
    def _check_policy(cut, policy):
        if (
            cut["producer"] != policy.producer or cut["native_schema"] != policy.native_schema
            or cut["key_fields"] != list(policy.key_fields) or cut["exact_field"] != policy.exact_field
        ):
            raise ArchiveError("source_generation_changed")

    def cursor(self, source, generation):
        """Return the last verified cursor for an approved source generation, or None."""
        policy = self._source_policy(source, generation)
        with self._read_index() as db:
            latest = self._latest_cut(db, source, generation) if db is not None else None
            if latest is None:
                return None
            cut_id, _ = latest
            cut = self._manifest(cut_id)
            self._check_policy(cut, policy)
            self._cut_data(cut)
            return {"cut_id": cut_id, "end_offset": cut["end_offset"],
                    "next_source_line": cut["first_source_line"] + cut["rows"]}

    def publish_cut(self, source, generation, *, start_offset=0, end_offset=None, mandatory=False):
        """Seal a bounded snapshot, returning its manifest and resumable cursor.

        Offsets are bytes. end_offset bounds the offered snapshot, while the
        returned manifest's end_offset stops at the last complete JSONL row.
        Explicit retries use the sealed snapshot even after journal rotation.
        For mandatory cuts, an incomplete prefix remains in custody and the
        owner safety callback receives DATA_LOSS. Callbacks run outside the lock.
        """
        if type(mandatory) is not bool:
            raise ArchiveError("invalid_mandatory_flag")
        try:
            policy = self._source_policy(source, generation)
            if not _integer(start_offset) or (end_offset is not None and not _integer(end_offset, start_offset)):
                raise ArchiveError("invalid_cursor")
            with self._locked(write=True):
                self._ensure_index()
                with self._db(self.index) as db:
                    receipt = self._publish_cut(db, source, generation, policy, start_offset, end_offset, mandatory)
                self._clear_dirty()
            cut = receipt["manifest"]
            if mandatory and (cut["status"] != "CLOSED" or cut["rows"] == 0):
                raise ArchiveError("mandatory_cut_incomplete")
            return receipt
        except (ArchiveError, OSError, sqlite3.Error) as exc:
            forbidden = {"unregistered_export", "unapproved_row", "source_not_regular", "forbidden_path"}
            if isinstance(exc, _UnsafeExport) or (isinstance(exc, ArchiveError) and str(exc) in forbidden):
                self._notify("FORBIDDEN_EVIDENCE")
            elif mandatory:
                self._notify("DATA_LOSS")
            raise

    @staticmethod
    def _cut_receipt(cut_id, cut, publication, written=0):
        # Observed bytes describe object and manifest staging writes at the
        # application boundary. This path has no physical I/O witness.
        return {"cut_id": cut_id, "publication": publication, "manifest": cut,
                "logical_bytes": cut["end_offset"] - cut["start_offset"],
                "observed_write_bytes": written, "physical_bytes_written": None}

    def _publish_cut(self, db, source, generation, policy, start, end_offset, mandatory):
        if end_offset is not None:
            retry = self._find_cut(db, source, generation, start, end_offset)
            if retry is not None:
                cut_id, = retry
                cut = self._manifest(cut_id)
                self._check_policy(cut, policy)
                self._cut_data(cut)
                return self._cut_receipt(cut_id, cut, "existing")
        with _open_export(policy.path) as (stream, info):
            snapshot_end = info.st_size if end_offset is None else end_offset
            if not start <= snapshot_end <= info.st_size:
                raise ArchiveError("invalid_snapshot")
            if snapshot_end - start > self.max_cut_bytes:
                raise ArchiveError("cut_byte_limit")
            retry = self._find_cut(db, source, generation, start, snapshot_end)
            latest = self._latest_cut(db, source, generation)
            cut, data = self._prepare_cut(source, generation, policy, stream, info,
                                          start, snapshot_end, latest, retry)
        if mandatory and cut["status"] == "CLOSED" and cut["rows"] == 0:
            raise ArchiveError("mandatory_cut_incomplete")
        seal = _json(cut)
        cut_id = _digest(seal)
        if retry:
            if retry[0] != cut_id:
                raise ArchiveError("immutable_cut_conflict")
            self._cut_data(cut)
            return self._cut_receipt(cut_id, cut, "existing")
        if (self.expired / (cut["object_digest"] + ".json")).exists():
            raise ArchiveError("parent_expired")
        self._space(len(data) + len(seal))
        self._mark_dirty()
        written = _publish(self.objects / cut["object_digest"], data)
        written += _publish(self.manifests / (cut_id + ".json"), seal)
        self._index_cut(db, cut_id, cut)
        return self._cut_receipt(cut_id, cut, "created", written)

    def _prepare_cut(self, source, generation, policy, stream, info, start, snapshot_end, latest, retry):
        cursor = latest[1] if latest else 0
        if not retry and start != cursor:
            raise ArchiveError("source_cursor_mismatch")
        inode = [info.st_dev, info.st_ino]
        first_line = 1
        if latest:
            witness = self._manifest((retry or latest)[0])
            self._check_policy(witness, policy)
            if witness["source_identity"] != inode:
                raise ArchiveError("source_generation_changed")
            first_line = witness["first_source_line"]
            if not retry:
                first_line += witness["rows"]
                previous = os.pread(stream.fileno(), witness["end_offset"] - witness["start_offset"],
                                    witness["start_offset"])
                if _digest(previous) != witness["object_digest"]:
                    raise ArchiveError("source_prefix_changed")
        size = snapshot_end - start
        data = os.pread(stream.fileno(), size, start)
        after = os.fstat(stream.fileno())
        if len(data) != size or (after.st_mtime_ns != info.st_mtime_ns
                                and os.pread(stream.fileno(), size, start) != data):
            raise ArchiveError("source_changed_during_cut")
        end = data.rfind(b"\n") + 1
        prefix = data[:end]
        for _, row, _, _ in _lines(prefix):
            policy.validate(row)
        return {
            "schema": MANIFEST_SCHEMA, "source": source, "generation": generation,
            "source_identity": inode, "producer": policy.producer, "native_schema": policy.native_schema,
            "key_fields": list(policy.key_fields), "exact_field": policy.exact_field,
            "start_offset": start, "end_offset": start + end, "snapshot_end": snapshot_end,
            "first_source_line": first_line, "rows": prefix.count(b"\n"),
            "object_digest": _digest(prefix), "crc32": f"{crc32(prefix):08x}",
            "status": "PARTIAL" if end != size else "CLOSED",
            "reason": "partial_final_row" if end != size else None,
            "unsealed_tail_bytes": size - end,
        }, prefix

    def _index_cut(self, db, cut_id, manifest):
        db.execute("INSERT INTO cuts VALUES (?,?,?,?,?,?,?)", self._index_row(cut_id, manifest))

    def read_cut(self, cut_id):
        """Read a sealed native cut and its local and original coordinates."""
        _checked_digest(cut_id)
        with self._locked() as exists:
            if not exists:
                raise ArchiveError("seal_missing")
            cut = self._manifest(cut_id)
            return {"manifest": cut, "rows": list(self._rows(cut_id, cut, self._cut_data(cut)))}

    @staticmethod
    def _rows(cut_id, cut, data):
        for number, row, start, end in _lines(data):
            offset = cut["start_offset"]
            yield {"row": row, "coordinate": {
                "cut_id": cut_id, "digest": cut["object_digest"], "line": number,
                "source": cut["source"], "generation": cut["generation"],
                "source_line": cut["first_source_line"] + number - 1,
                "source_byte_range": [offset + start, offset + end],
            }}

    def row(self, digest, line):
        if not _integer(line, 1):
            raise ArchiveError("invalid_line")
        _checked_digest(digest)
        with self._read_index() as db:
            parents = () if db is None else db.execute(
                "SELECT id FROM cuts WHERE digest=? ORDER BY id", (digest,),
            ).fetchall()
            if not parents:
                raise ArchiveError("object_not_in_sealed_cut")
            data = self._stored_object(digest)
            matches = []
            for (cut_id,) in parents:
                cut = self._manifest(cut_id)
                if cut["object_digest"] != digest:
                    raise ArchiveError("index_mismatch")
                self._verify_prefix(cut, data)
                for entry in self._rows(cut_id, cut, data):
                    if entry["coordinate"]["line"] == line:
                        matches.append(entry)
                        break
            if not matches:
                raise ArchiveError("line_missing")
            return {"digest": digest, "line": line, "row": matches[0]["row"],
                    "coordinates": [entry["coordinate"] for entry in matches]}

    def record_expiry(self, digest):
        """Record an external retention disposition without deleting evidence."""
        _checked_digest(digest)
        with self._locked(write=True):
            self._ensure_index()
            with self._db(self.index, read_only=True) as db:
                parent = db.execute("SELECT id FROM cuts WHERE digest=?", (digest,)).fetchone()
            if not parent:
                raise ArchiveError("object_not_in_sealed_cut")
            marker = _json({"digest": digest, "reason": "parent_expired"})
            _publish(self.expired / (digest + ".json"), marker)

    def publish_value(self, cut_ids, *, where=None, exclude_inexact=False):
        """Seal a native identity count and its evidence population.

        A partial value reports counts from known evidence and withholds the
        result. Filters distinguish missing fields from explicit null values.
        Opting out of inexact attribution keeps exclusions and their coordinates
        in coverage. An immutable-key conflict still withdraws the result.
        """
        parents = sorted({_checked_digest(cut_id) for cut_id in cut_ids})
        if not parents:
            raise ArchiveError("explicit_parent_cuts_required")
        where = dict(where or {})
        if type(exclude_inexact) is not bool:
            raise ArchiveError("invalid_reducer_filter")
        for key, val in where.items():
            try:
                _field_normalized(key)
            except ArchiveError:
                raise ArchiveError("invalid_reducer_filter") from None
            if not _safe_leaf(val, (str, int, float, bool, type(None))) and not (
                type(val) is str and any(
                    _safe_leaf(val, policy.fields.get(key)) for policy in self._exports.values()
                )
            ):
                raise ArchiveError("invalid_reducer_filter")
        with self._locked(write=True):
            record = self._reduce(parents, where, exclude_inexact=exclude_inexact)
            return self._seal_value(record)

    def _seal_value(self, record):
        data = _json(record)
        value_id = _digest(data)
        self._space(len(data))
        _publish(self.values / (value_id + ".json"), data)
        return {"value_id": value_id, **record}

    def _reduce(self, parents, where, *, exclude_inexact=False, reducer=REDUCER):
        legacy = reducer == _LEGACY_REDUCER
        inputs, coordinates, issues, variants = [], [], [], {}
        for cut_id in parents:
            try:
                cut = self._manifest(cut_id)
                inputs.append({"cut_id": cut_id, "digest": cut["object_digest"]})
                if cut["status"] != "CLOSED":
                    issues.append({"cut_id": cut_id, "reason": cut["reason"]})
                data = self._cut_data(cut)
            except ArchiveError as exc:
                issues.append({"cut_id": cut_id, "reason": str(exc)})
                continue
            for entry in self._rows(cut_id, cut, data):
                row = entry["row"]
                coordinate = entry["coordinate"]
                coordinates.append(coordinate)
                parts = [row[name] for name in cut["key_fields"]]
                native_key = parts[0] if not legacy and len(parts) == 1 else parts
                key = _contract_canonical((cut["producer"], cut["native_schema"], native_key)).encode("ascii")
                copies = variants.setdefault(key, {})
                evidence = copies.setdefault(_digest(_json(row)), [])
                grade = row.get(cut["exact_field"])
                exact = cut["exact_field"] is None or grade == "EXACT"
                if not legacy:
                    exact = exact or grade == "exact" or grade is True
                evidence.append((row, coordinate, exact))
        selected, excluded, exact_count = [], [], 0
        for key, copies in sorted(variants.items()):
            if len(copies) != 1:
                conflicts = [coordinate for group in copies.values() for _, coordinate, _ in group]
                issues.append({"native_identity_sha256": _digest(key), "reason": "immutable_key_conflict",
                               "coordinates": conflicts})
                continue
            evidence = next(iter(copies.values()))
            exact_entry = next(((row, coord) for row, coord, exact in evidence if exact), None)
            if exact_entry is None:
                exclusion = {"native_identity_sha256": _digest(key), "reason": "inexact_attribution"}
                if exclude_inexact:
                    excluded.append({**exclusion, "coordinates": [coord for _, coord, _ in evidence]})
                else:
                    issues.append(exclusion)
                continue
            row, coordinate = exact_entry
            exact_count += 1
            missing = sorted(set(where) - row.keys())
            if missing:
                issues.append({"native_identity_sha256": _digest(key), "reason": "missing_filter_field",
                               "fields": missing})
                continue
            if all(_json(row[name]) == _json(val) for name, val in where.items()):
                selected.append(coordinate)
        record = {
            "schema": VALUE_SCHEMA, "reducer": reducer, "parameters": {"where": where},
            "parent_cuts": parents, "input_digests": inputs, "coordinates": coordinates,
            "status": "PARTIAL" if issues else "COMPLETE",
            "result": None if issues else len(selected), "numerator": len(selected),
            "denominator": len(variants) - len(excluded),
            "coverage": {"expected_cuts": len(parents), "read_rows": len(coordinates),
                         "exact_identities": exact_count, "issues": issues},
        }
        if not legacy:
            record["parameters"]["exclude_inexact"] = exclude_inexact
            record["selected_coordinates"] = selected
            record["coverage"].update(
                excluded_inexact_identities=len(excluded),
                excluded_inexact_rows=sum(len(item["coordinates"]) for item in excluded),
                exclusions=excluded,
            )
        return record

    def value(self, value_id, *, rows=False):
        """Read a value with optional row coordinates, checking current parents."""
        record = self.replay(value_id)
        if not rows:
            record.pop("coordinates", None)
            record.pop("selected_coordinates", None)
        return record

    def _recompute(self, recorded):
        reducer = recorded.get("reducer")
        if recorded.get("schema") != VALUE_SCHEMA or reducer not in {REDUCER, _LEGACY_REDUCER}:
            raise ArchiveError("reducer_version_unavailable")
        parameters = recorded["parameters"]
        return self._reduce(recorded["parent_cuts"], parameters["where"],
                            exclude_inexact=parameters.get("exclude_inexact", False), reducer=reducer)

    def replay(self, value_id):
        """Recompute from sealed parents. Withdraw the result on lost evidence."""
        _checked_digest(value_id)
        with self._locked() as exists:
            if not exists:
                raise ArchiveError("seal_missing")
            recorded = self._read_seal(self.values, value_id)
            current = self._recompute(recorded)
            if _json(current) != _json(recorded):
                prior_issues = {_json(issue) for issue in recorded["coverage"]["issues"]}
                if not any(
                    issue["reason"] in _LOST_EVIDENCE and _json(issue) not in prior_issues
                    for issue in current["coverage"]["issues"]
                ):
                    raise ArchiveError("replay_mismatch")
                withdrawn = {"value_id": value_id, **current, "status": "AUSENTE", "result": None,
                             "recorded_coordinates": recorded["coordinates"]}
                if "selected_coordinates" in recorded:
                    withdrawn["recorded_selected_coordinates"] = recorded["selected_coordinates"]
                return withdrawn
            return {"value_id": value_id, **current}

    def reindex(self):
        """Atomically replace the disposable index; keep unavailable cuts visible."""
        with self._locked(write=True):
            entries = list(self._indexed_manifests())
            report = self._verify_cuts(entries)
            self._replace_index(entries)
            self._report_orphan_staging(report)
            return report

    def _replace_index(self, entries):
        self._space(0)
        if self._dirty.exists():
            # A publisher can die between linking an object/seal and its directory sync.
            _sync_dir(self.objects)
            _sync_dir(self.manifests)
        else:
            self._mark_dirty()
        with tempfile.TemporaryDirectory(dir=self.root, prefix=".reindex-") as tmp:
            replacement = Path(tmp) / self.index.name
            with self._db(replacement, create=True) as db:
                db.executemany("INSERT INTO cuts VALUES (?,?,?,?,?,?,?)", (
                    self._index_row(key, cut) for key, cut in entries
                ))
            with replacement.open("rb") as stream:
                os.fsync(stream.fileno())
            for suffix in ("-journal", "-wal", "-shm"):
                (self.root / (self.index.name + suffix)).unlink(missing_ok=True)
            os.replace(replacement, self.index)
            _sync_dir(self.root)
        if not self._ready.exists():
            _publish(self._ready, b"ready\n")
        self._clear_dirty()

    def _verify_cuts(self, entries):
        issues = []
        for key, cut in entries:
            if cut["status"] != "CLOSED":
                issues.append({"cut_id": key, "reason": cut["reason"]})
            try:
                self._cut_data(cut)
            except ArchiveError as exc:
                issues.append({"cut_id": key, "reason": str(exc)})
        return {"status": "PARTIAL" if issues else "COMPLETE", "cuts": len(entries), "issues": issues}

    def _report_orphan_staging(self, report):
        for directory in (self.root, self.objects, self.manifests, self.values, self.expired):
            for _ in directory.glob(".pending-*"):
                # A staging name or its contents are not part of sealed evidence.
                report["issues"].append({"directory": str(directory.relative_to(self.root)),
                                         "reason": "orphan_staging"})
        if report["issues"]:
            report["status"] = "PARTIAL"

    def verify(self):
        with self._read_index() as db:
            if db is None:
                return self._verify_cuts([])
            entries = list(self._indexed_manifests())
            report = self._verify_cuts(entries)
            if set(db.execute("SELECT * FROM cuts")) != {self._index_row(key, cut) for key, cut in entries}:
                raise ArchiveError("index_mismatch")
            for path in sorted(self.objects.iterdir()):
                if path.name.startswith(".pending-"):
                    continue
                digest = _checked_digest(path.name)
                try:
                    self._stored_object(digest, include_expired=True)
                except ArchiveError as exc:
                    report["issues"].append({"digest": digest, "reason": str(exc)})
            for path in sorted(self.values.glob("*.json")):
                value = self._read_seal(self.values, path.stem)
                current = self._recompute(value)
                if _json(current) != _json(value):
                    report["issues"].append({"value_id": path.stem, "reason": "value_replay_mismatch"})
            self._report_orphan_staging(report)
            return report


def _lines(data):
    start = 0
    number = 1
    while (newline := data.find(b"\n", start)) >= 0:
        end = newline + 1
        yield number, _parse(data[start:newline]), start, end
        start = end
        number += 1


@dataclass(frozen=True)
class ToroBaseArchive:
    """Use Toro's own archive for a separately approved genuine base export."""

    cli: Path
    store: Path
    approved_base: Path
    approved_digest: str
    max_base_bytes: int
    disk_reserve_bytes: int = 0

    def _store_path(self):
        path = _safe_path(self.store)
        if path == path.parent or path.resolve() != path:
            raise ArchiveError("unsafe_toro_store")
        if path.exists():
            _check_directory(path)
        return path

    @staticmethod
    def _create_store_parent(store):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory = os.open(store.anchor, flags)
        try:
            for name in store.parts[1:-1]:
                try:
                    os.mkdir(name, mode=0o700, dir_fd=directory)
                except FileExistsError:
                    pass
                else:
                    os.fsync(directory)
                child = os.open(name, flags, dir_fd=directory)
                os.close(directory)
                directory = child
        except OSError:
            raise ArchiveError("unsafe_toro_store") from None
        finally:
            os.close(directory)

    def ingest_base(self):
        expected = _checked_digest(self.approved_digest)
        if not _integer(self.max_base_bytes, 1) or not _integer(self.disk_reserve_bytes):
            raise ArchiveError("explicit_positive_limits_required")
        store = self._store_path()
        with _open_export(self.approved_base) as (stream, info):
            if not 0 < info.st_size <= self.max_base_bytes:
                raise ArchiveError("base_byte_limit")
            data = stream.read(self.max_base_bytes + 1)
        if len(data) != info.st_size or _digest(data) != expected:
            raise ArchiveError("base_digest_mismatch")
        self._create_store_parent(store)
        if store.exists():
            layout = (store / "objects", store / "objects" / "sha256", store / "manifests", store / "values")
            for directory in layout:
                if os.path.lexists(directory):
                    _check_directory(directory)
        free_for_base = 2 * len(data) + self.disk_reserve_bytes
        if shutil.disk_usage(store.parent).free < free_for_base or (
            store.exists() and shutil.disk_usage(store).free < free_for_base
        ):
            raise ArchiveError("insufficient_disk_headroom")
        with tempfile.TemporaryDirectory(dir=store.parent, prefix=".toro-base-") as tmp:
            snapshot = Path(tmp) / "base.jsonl"
            snapshot.write_bytes(data)
            return self._run(store, "ingest", "--base", str(snapshot))

    def row(self, digest, line):
        if not _integer(line, 1):
            raise ArchiveError("invalid_line")
        return self._read("row", "--digest", _checked_digest(digest), "--line", str(line))

    def value(self, value_id, *, rows=False):
        extra = ("--rows",) if rows else ()
        return self._read("value", _checked_digest(value_id), *extra)

    def replay(self, value_id):
        return self._read("replay", _checked_digest(value_id))

    def verify(self):
        return self._read("verify", include_index=True)

    def reindex(self):
        """Rebuild the upstream index in a scratch copy of the approved store."""
        return self._read("reindex")

    def _read(self, *args, include_index=False):
        store = self._store_path()
        command = args[0]
        with tempfile.TemporaryDirectory(dir=store.parent, prefix=".toro-read-") as tmp:
            scratch = Path(tmp)
            with _custody_file(store / ".lock", "toro_store_unavailable") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                _check_directory(store / "objects")
                files = []
                for relative in (Path("objects/sha256"), Path("manifests"), Path("values")):
                    source = store / relative
                    _check_directory(source)
                    target = scratch / relative
                    target.mkdir(mode=0o700, parents=True)
                    for path in source.iterdir():
                        if self._needed_file(command, args, relative.name, path):
                            files.append((path, target / path.name))
                if include_index:
                    for suffix in ("", "-journal", "-wal"):
                        name = "index.sqlite3" + suffix
                        if os.path.lexists(store / name):
                            files.append((store / name, scratch / name))
                self._copy_snapshot(files, scratch)
            return self._run(scratch, *args)

    @staticmethod
    def _needed_file(command, args, directory, entry):
        if directory == "sha256":
            if command == "row":
                return entry.name == args[2]
            if entry.name.startswith(".pending-"):
                return False
            _checked_digest(entry.name)
            return True
        if entry.suffix != ".json" or (directory == "values" and command in {"row", "reindex"}):
            return False
        _checked_digest(entry.stem)
        return directory != "values" or command not in {"value", "replay"} or entry.stem == args[1]

    def _copy_snapshot(self, files, scratch):
        size = 0
        for source, _ in files:
            info = source.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ArchiveError("unsafe_toro_store")
            size += info.st_size
        if not _integer(self.disk_reserve_bytes):
            raise ArchiveError("explicit_positive_limits_required")
        if shutil.disk_usage(scratch).free < size + self.disk_reserve_bytes:
            raise ArchiveError("insufficient_disk_headroom")
        for source, target in files:
            with _custody_file(source, "toro_store_unavailable") as original, target.open("xb") as copy:
                shutil.copyfileobj(original, copy)

    def _run(self, store, *args):
        cli = _safe_path(self.cli)
        if cli.resolve() != cli or not cli.is_file():
            raise ArchiveError("toro_archive_unavailable")
        try:
            result = subprocess.run(
                [sys.executable, "-IB", str(cli), "--store", str(store), *args],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={"LC_ALL": "C.UTF-8"}, cwd=store.parent, timeout=60, check=False,
            )
        except subprocess.TimeoutExpired:
            raise ArchiveError("toro_archive_timeout") from None
        except OSError:
            raise ArchiveError("toro_archive_unavailable") from None
        if result.returncode:
            raise ArchiveError("toro_archive_refused")
        return _parse(result.stdout)
