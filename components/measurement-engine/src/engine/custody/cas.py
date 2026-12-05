"""Content-addressed evidence and an independently verifiable verdict manifest."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import tempfile

from engine.custody.archive import (
    ArchiveError,
    _check_directory,
    _checked_digest,
    _create_directory,
    _custody_file,
    _digest,
    _json,
    _opaque,
    _open_export,
    _parse,
    _safe_path,
    _sync_dir,
)


MANIFEST_SCHEMA = "viewpoint.evidence.cas.v1"


class CASError(ArchiveError):
    """An evidence failure with the IDs of all affected verdicts."""

    def __init__(self, reason, verdict_ids=(), *, details=()):
        self.reason = reason
        self.verdict_ids = tuple(sorted(set(verdict_ids)))
        message = reason
        if self.verdict_ids:
            message += f" [verdicts: {', '.join(self.verdict_ids)}]"
        if details:
            message += f" ({'; '.join(details)})"
        super().__init__(message)


def _replace_durable(path, data):
    """Publish a complete file and sync its directory entry."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as pending:
        staged = Path(pending.name)
        try:
            pending.write(data)
            pending.flush()
            os.fsync(pending.fileno())
            os.replace(staged, path)
            _sync_dir(path.parent)
        finally:
            staged.unlink(missing_ok=True)


def _manifest_bytes(manifest):
    if (type(manifest) is not dict or manifest.keys() != {"schema", "verdicts"}
            or manifest["schema"] != MANIFEST_SCHEMA or type(manifest["verdicts"]) is not dict
            or not manifest["verdicts"]):
        raise CASError("invalid_manifest")
    for verdict_id, binding in manifest["verdicts"].items():
        if not _opaque(verdict_id):
            raise CASError("invalid_verdict_id")
        if (type(binding) is not dict or binding.keys() != {"operand_digests", "recompute_spec"}
                or type(binding["operand_digests"]) is not list or not binding["operand_digests"]
                or type(binding["recompute_spec"]) is not dict):
            raise CASError("invalid_binding", (verdict_id,))
        try:
            for digest in binding["operand_digests"]:
                _checked_digest(digest)
            spec = binding["recompute_spec"]
            if _parse(_json(spec)) != spec:
                raise ValueError("spec must round-trip as JSON")
        except (TypeError, ValueError, RecursionError) as exc:
            raise CASError("invalid_binding", (verdict_id,)) from exc
    return _json(manifest)


class EvidenceCAS:
    """Use a private store root whose parent exists.

    Keep the manifest returned by bind independently of the store. Verification
    requires that snapshot and checks the restored manifest head against it.
    """

    def __init__(self, root):
        try:
            self.root = _safe_path(Path(root).absolute())
            resolved = self.root.resolve()
        except ArchiveError as exc:
            raise CASError(str(exc)) from exc
        except (OSError, RuntimeError) as exc:
            raise CASError("unsafe_cas_layout") from exc
        if self.root == self.root.parent or resolved != self.root:
            raise CASError("unsafe_cas_layout")
        self.objects = self.root / "objects"
        self.head = self.root / "manifest.json"

    @contextmanager
    def _writer(self, *, verdict_ids=()):
        try:
            _create_directory(self.root)
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                _sync_dir(self.root.parent)
                yield
            finally:
                os.close(fd)
        except CASError:
            raise
        except ArchiveError as exc:
            raise CASError(str(exc), verdict_ids) from exc
        except OSError as exc:
            raise CASError("cas_write_failed", verdict_ids) from exc

    def put(self, source):
        """Store raw bytes or the contents of an approved regular file."""
        if isinstance(source, bytes):
            data = source
        else:
            try:
                with _open_export(Path(source).absolute()) as (stream, info):
                    data = stream.read()
                    after = os.fstat(stream.fileno())
            except ArchiveError as exc:
                raise CASError(str(exc)) from exc
            except OSError as exc:
                raise CASError("source_unavailable") from exc
            if (len(data) != info.st_size or after.st_size != info.st_size
                    or after.st_mtime_ns != info.st_mtime_ns):
                raise CASError("source_changed_during_put")
        digest = _digest(data)
        path = self.objects / digest[:2] / digest[2:]
        with self._writer():
            _create_directory(self.objects)
            _create_directory(path.parent)
            _sync_dir(self.root)
            _sync_dir(self.objects)
            if os.path.lexists(path):
                self.get(digest)
                _sync_dir(path.parent)
            else:
                _replace_durable(path, data)
        return digest

    def get(self, digest):
        """Return the raw operand after checking its SHA-256."""
        try:
            _checked_digest(digest)
        except ArchiveError as exc:
            raise CASError("invalid_digest") from exc
        shard = self.objects / digest[:2]
        try:
            for directory in (self.root, self.objects, shard):
                _check_directory(directory)
            with _custody_file(shard / digest[2:], "missing_object") as stream:
                data = stream.read()
        except FileNotFoundError as exc:
            raise CASError("missing_object", details=(digest,)) from exc
        except (ArchiveError, OSError) as exc:
            reason = "missing_object" if str(exc) == "missing_object" else "object_unavailable"
            raise CASError(reason, details=(digest,)) from exc
        if _digest(data) != digest:
            raise CASError("object_digest_mismatch", details=(digest,))
        return data

    def _read_head(self):
        if not os.path.lexists(self.root):
            raise CASError("missing_manifest_head")
        try:
            _check_directory(self.root)
            with _custody_file(self.head, "missing_manifest_head") as stream:
                manifest = _parse(stream.read())
            _manifest_bytes(manifest)
            return manifest
        except (ArchiveError, OSError) as exc:
            reason = "missing_manifest_head" if str(exc) == "missing_manifest_head" else "invalid_manifest_head"
            raise CASError(reason) from exc

    def bind(self, verdict_id, operand_digests, recompute_spec):
        """Publish an immutable verdict binding and return the full manifest.

        Operand digests are ordered. The recompute spec is a JSON object with
        the parameters a caller-supplied reducer needs.
        """
        if not _opaque(verdict_id):
            raise CASError("invalid_verdict_id")
        if isinstance(operand_digests, (str, bytes)) or not isinstance(operand_digests, (list, tuple)):
            raise CASError("invalid_binding", (verdict_id,))
        update = {"schema": MANIFEST_SCHEMA, "verdicts": {verdict_id: {
            "operand_digests": list(operand_digests), "recompute_spec": recompute_spec,
        }}}
        update = _parse(_manifest_bytes(update))
        binding = update["verdicts"][verdict_id]
        with self._writer(verdict_ids=(verdict_id,)):
            try:
                manifest = self._read_head()
            except CASError as exc:
                if exc.reason != "missing_manifest_head":
                    raise CASError(exc.reason, (verdict_id,)) from exc
                manifest = {"schema": MANIFEST_SCHEMA, "verdicts": {}}
            verdicts = manifest["verdicts"]
            if verdict_id in verdicts and _json(verdicts[verdict_id]) != _json(binding):
                raise CASError("verdict_binding_conflict", (verdict_id,))
            self._read_operands(update["verdicts"], retain=False)
            if verdict_id not in verdicts:
                verdicts[verdict_id] = binding
                _replace_durable(self.head, _json(manifest))
            else:
                _sync_dir(self.root)
        return manifest

    def _read_operands(self, verdicts, *, retain):
        users = {}
        for verdict_id, binding in verdicts.items():
            for digest in binding["operand_digests"]:
                users.setdefault(digest, set()).add(verdict_id)
        data, affected, failures = {}, set(), {}
        for digest, verdict_ids in users.items():
            try:
                operand = self.get(digest)
            except CASError as exc:
                affected.update(verdict_ids)
                failures[digest] = exc.reason
            else:
                if retain:
                    data[digest] = operand
        if failures:
            reasons = set(failures.values())
            reason = reasons.pop() if len(reasons) == 1 else "invalid_operands"
            raise CASError(reason, affected, details=(
                f"{digest} {failures[digest]}" for digest in sorted(failures)
            ))
        return data

    def _verify_head(self, manifest):
        pinned = _parse(_manifest_bytes(manifest))["verdicts"]
        try:
            local = self._read_head()["verdicts"]
        except CASError as exc:
            raise CASError(exc.reason, pinned) from exc
        affected = [
            verdict_id for verdict_id in pinned.keys() | local.keys()
            if _json(pinned.get(verdict_id)) != _json(local.get(verdict_id))
        ]
        if affected:
            raise CASError("stale_manifest_head", affected)
        return pinned

    def verify(self, manifest):
        """Return True when the pinned head and every operand verify."""
        self._read_operands(self._verify_head(manifest), retain=False)
        return True

    def recompute(self, manifest, reducer):
        """Return verdict_id -> reducer(spec, tuple_of_operand_bytes)."""
        verdicts = self._verify_head(manifest)
        data = self._read_operands(verdicts, retain=True)
        results = {}
        for verdict_id, binding in verdicts.items():
            operands = tuple(data[digest] for digest in binding["operand_digests"])
            try:
                results[verdict_id] = reducer(binding["recompute_spec"], operands)
            except Exception as exc:
                raise CASError("reducer_failed", (verdict_id,)) from exc
        return results
