# @module {"id":"wa.act.protected_dispatch","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}
"""Durable custody at an input crossing. The journal stores metadata only."""

from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


_CAPTURE_FIELDS = (
    "baseline_capture_id", "baseline_producer_seq", "capture_id", "producer_seq",
    "core_generation", "observed_at_mono_ns", "boot_id", "transport_sha256",
    "raw_stride", "canonical_rgb24_sha256",
)


# @anchor:wa.act.protected_dispatch.DispatchBlocked
class DispatchBlocked(RuntimeError):
    """An unfinished send or previously spent attempt holds custody."""


# @anchor:wa.act.protected_dispatch.capture_binding
def capture_binding(before=None, after=None):
    """Copy binding data supplied by the producer, leaving unproven fields null."""
    before, after = before or {}, after or {}
    result = {key: after.get(key) for key in _CAPTURE_FIELDS}
    result["baseline_capture_id"] = before.get("capture_id")
    result["baseline_producer_seq"] = before.get("producer_seq")
    result["observed_at_mono_ns"] = after.get("observed_at_mono_ns", after.get("capture_mono_ns"))
    result["canonical_rgb24_sha256"] = after.get("canonical_rgb24_sha256", after.get("sha256_rgb24"))
    return result


def _attempt_token(attempt_token):
    if attempt_token is not None and (
        not isinstance(attempt_token, str) or re.fullmatch(r"[0-9a-f]{32}", attempt_token) is None
    ):
        raise ValueError("invalid attempt_token")
    return uuid4().hex if attempt_token is None else attempt_token


def _journal_path():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    directory = os.environ.get("WENDER_DISPATCH_STATE_DIR") or state / "wender" / "dispatch"
    return Path(directory) / "attempts.sqlite3"


def _connect(path):
    if not path.parent.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    os.close(fd)
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA synchronous=EXTRA")
        db.execute("CREATE TABLE IF NOT EXISTS attempts"
                   " (token TEXT PRIMARY KEY, scope TEXT, pending INTEGER, receipt TEXT)")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_pending_attempt"
                   " ON attempts(scope) WHERE pending = 1")
        return db
    except BaseException:
        db.close()
        raise


# @anchor:wa.act.protected_dispatch.ProtectedDispatch
class ProtectedDispatch:
    """Persist an attempt and spend authorization before its sole logical send."""

    def __init__(self, scope, *, attempt_token=None, baseline=None):
        self.attempt_token = _attempt_token(attempt_token)
        self._scope = hashlib.sha256(scope.encode()).hexdigest()
        self._baseline = baseline
        self._forwarded = False
        self.delivery = "not_sent"
        self.effect = self.goal = "unknown"
        self._binding = capture_binding(baseline)
        self._path = _journal_path()

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.forwarded
    @property
    def forwarded(self):
        return self._forwarded

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.receipt
    def receipt(self):
        return dict(self._binding, attempt_token=self.attempt_token, delivery=self.delivery,
                    effect=self.effect, goal=self.goal,
                    next_action="reconcile_readonly" if self.effect == "uncertain" or self.delivery == "uncertain" else None)

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.forward
    def forward(self, send, *, consume_focus=None):
        if self._forwarded:
            raise DispatchBlocked("attempt already crossed")
        self.effect = "uncertain"
        self.delivery = "uncertain"
        with closing(_connect(self._path)) as db, db:
            try:
                db.execute("INSERT INTO attempts VALUES (?, ?, 1, ?)",
                           (self.attempt_token, self._scope, json.dumps(self.receipt())))
            except sqlite3.IntegrityError as exc:
                raise DispatchBlocked("reconcile_readonly: existing attempt holds custody") from exc
        try:
            if consume_focus is not None:
                consume_focus()
        except BaseException:
            self.delivery, self.effect = "not_sent", "unknown"
            self._record(pending=False)
            raise
        self._forwarded = True
        result = send()
        self.delivery = "acknowledged"
        self._record(pending=True)
        return result

    def _record(self, *, pending):
        with closing(_connect(self._path)) as db, db:
            db.execute("UPDATE attempts SET pending = ?, receipt = ? WHERE token = ?",
                       (pending, json.dumps(self.receipt()), self.attempt_token))

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.refuse_before_input
    def refuse_before_input(self):
        """Release the reservation after the transport proves input was never attempted."""
        if not self._forwarded:
            raise DispatchBlocked("attempt did not cross")
        with closing(_connect(self._path)) as db, db:
            removed = db.execute("DELETE FROM attempts WHERE token = ? AND scope = ? AND pending = 1",
                                 (self.attempt_token, self._scope))
            if removed.rowcount != 1:
                raise DispatchBlocked("attempt no longer holds custody")
        self.delivery, self.effect = "not_sent", "unknown"
        return self.receipt()

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.handoff
    def handoff(self):
        """Acknowledge delivery to an existing semantic verification owner."""
        if self.delivery != "acknowledged":
            raise DispatchBlocked("reconcile_readonly: delivery uncertain")
        self.effect = "unknown"
        self._record(pending=False)

    # @anchor:wa.act.protected_dispatch.ProtectedDispatch.reconcile_readonly
    def reconcile_readonly(self, observe):
        """The observer supplies effect and goal evidence without dispatch authority."""
        if not self._forwarded:
            raise DispatchBlocked("attempt did not cross")
        verified, goal, post = observe()
        self._binding = capture_binding(self._baseline, post)
        self.effect = "verified" if verified is True else "uncertain"
        self.goal = goal if verified is True else "unknown"
        # A lost reply can conceal an unfinished sequence of protocol writes.
        self._record(pending=self.delivery != "acknowledged" or self.effect != "verified")
        return self.receipt()


# @anchor:wa.act.protected_dispatch.RequestJournal
class RequestJournal:
    """Bind a host request to one attempt in the same custody domain as A5.

    read_effect(request_id, attempt_token, baseline) reads an independent
    application counter for that binding. It must work after sender restart.
    Only the inserting caller ever receives the physical send callback.
    """

    def __init__(self, scope, request_id, *, attempt_token=None):
        if not isinstance(request_id, str) or not request_id.strip():
            raise DispatchBlocked("missing request_id")
        self._scope = hashlib.sha256(scope.encode()).hexdigest()
        self._path = _journal_path()
        self._requested_token = attempt_token
        self.request_id = request_id

    def _find(self, db, effective):
        row = db.execute(
            "SELECT r.effective, a.scope, a.receipt FROM dispatch_requests r "
            "JOIN attempts a ON a.token = r.token WHERE r.request_id = ?", (self.request_id,)
        ).fetchone()
        if row is None:
            return None
        if row[0] != effective or row[1] != self._scope:
            raise DispatchBlocked("REQUEST_ID_CONFLICT")
        return json.loads(row[2])

    def _counter(self, read_effect, receipt, baseline):
        # Pass a fresh copy. An external reader cannot change the journal binding.
        value = read_effect(self.request_id, receipt["attempt_token"], deepcopy(baseline))
        if type(value) is not int or value < 0:
            raise DispatchBlocked("independent counter unavailable")
        return value

    # @anchor:wa.act.protected_dispatch.RequestJournal.reconcile_readonly
    def reconcile_readonly(self, read_effect):
        """Recover from disk with only receiver, request ID and an independent reader.

        This entry has no transport, grant or RGB frame, and opens SQLite read-only.
        An ambiguous crossing remains fenced even if the receiver reports one effect.
        """
        if self._path.is_symlink():
            raise DispatchBlocked("original attempt unavailable")
        uri = self._path.absolute().as_uri() + "?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True)) as db:
                row = db.execute("SELECT r.baseline, a.receipt FROM dispatch_requests r "
                                 "JOIN attempts a ON a.token=r.token WHERE r.request_id=? AND a.scope=?",
                                 (self.request_id, self._scope)).fetchone()
        except sqlite3.Error as exc:
            raise DispatchBlocked("original attempt journal unreadable") from exc
        if row is None:
            raise DispatchBlocked("original attempt unavailable")
        baseline, receipt = map(json.loads, row)
        if receipt["status"] != "UNCERTAIN_OUTCOME":
            return receipt
        try:
            count = self._counter(read_effect, receipt, baseline)
        except Exception:
            count = None
        exactly_one = count is not None and count == baseline["counter"] + 1
        return dict(receipt, counter_after=count, effect="verified" if exactly_one else "uncertain")

    def _replay(self, receipt, read_effect):
        if receipt["status"] == "UNCERTAIN_OUTCOME":
            return self.reconcile_readonly(read_effect)
        return receipt

    # @anchor:wa.act.protected_dispatch.RequestJournal.dispatch
    def dispatch(self, effective, baseline, read_effect, send):
        encoded = json.dumps(effective, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with closing(_connect(self._path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS dispatch_requests "
                       "(request_id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, "
                       "effective TEXT NOT NULL, baseline TEXT NOT NULL)")
            found = self._find(db, encoded)
            if found is not None:
                return self._replay(found, read_effect)

            baseline = dict(baseline)
            with db:
                db.execute("BEGIN IMMEDIATE")
                found = self._find(db, encoded)
                if found is None:
                    if db.execute("SELECT 1 FROM attempts WHERE scope=? AND pending=1",
                                  (self._scope,)).fetchone():
                        raise DispatchBlocked("existing attempt holds custody")
                    receipt = dict(request_id=self.request_id, attempt_token=_attempt_token(self._requested_token),
                                   status="UNCERTAIN_OUTCOME", delivery="uncertain", effect="uncertain",
                                   goal="unknown", ok=0, verified=0, counter_after=None, next_action="reconcile_readonly",
                                   error="UNCERTAIN_OUTCOME")
                    baseline["counter"] = self._counter(read_effect, receipt, baseline)
                    receipt["counter_before"] = baseline["counter"]
                    try:
                        db.execute("INSERT INTO attempts(token,scope,pending,receipt) VALUES (?,?,1,?)",
                                   (receipt["attempt_token"], self._scope, json.dumps(receipt)))
                        db.execute("INSERT INTO dispatch_requests VALUES (?,?,?,?)",
                                   (self.request_id, receipt["attempt_token"], encoded, json.dumps(baseline)))
                    except sqlite3.IntegrityError as exc:
                        raise DispatchBlocked("existing attempt holds custody") from exc
            if found is not None:
                return self._replay(found, read_effect)

            crossed = False

            def cross(operation):
                nonlocal crossed
                crossed = True
                return operation()

            try:
                send(cross)
                if not crossed:
                    raise DispatchBlocked("no input submitted")
                receipt["delivery"] = "acknowledged"
            except Exception as exc:
                if not crossed:
                    receipt.update(status="NOT_SENT", delivery="not_sent", effect="unknown",
                                   next_action=None, error="NOT_SENT", cause=type(exc).__name__)
            if crossed:
                observation = self.reconcile_readonly(read_effect)
                receipt.update(counter_after=observation["counter_after"], effect=observation["effect"])
                if receipt["delivery"] == "acknowledged" and receipt["effect"] == "verified":
                    receipt.update(status="ACKNOWLEDGED", ok=1, verified=1, error=None, next_action=None)
            with db:
                db.execute("UPDATE attempts SET pending = ?, receipt = ? WHERE token = ?",
                           (receipt["status"] == "UNCERTAIN_OUTCOME", json.dumps(receipt),
                            receipt["attempt_token"]))
            return receipt
