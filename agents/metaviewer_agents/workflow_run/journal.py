"""Append-only run journal: one writer, chained records, fsynced appends.

A journal is one directory holding one run. It carries:

* ``run`` - the pinned revision, the canonical graph the run executes, the
  resolved inputs and the asset pins, taken as the journal's own snapshot.
* ``preimage`` - the closed approval preimage of one approval, bound to the
  pinned run, revision and nodes.
* ``binding`` - the activation the service fixed for one approval before the
  token was granted: the approval, its effect, the checkpoint reservation and
  the exact edit activation. Q3 makes a consumed token "bound to the unique
  approval and edit activations", and the activation the sender receives is
  chosen by the service, not by the caller of ``append_consumption``. Recording
  it here is what stops an authorized token from claiming the approved edit at
  whatever activation a later call names: the first consumption and every replay
  read the same durable key.
* ``claim`` - the durable dispatch claim ``(run_id, node_id, activation)`` with
  its distinct ``attempt_id``, written *before* any handoff. The verified edit
  is the one activation that never carries a standalone claim: it is claimed by
  the consumption that won it, so its dispatch cannot outrun its approval.
* ``commit`` - the contract's ``Commit{version, receipt, control_edges,
  deliveries}``, one per activation and observation, unchanged. A completion of a
  checkpoint is admitted only once the service's verifier has decoded its qualified
  receipt, and a completion of the verified edit only once it reads back against
  the token that won its claim, because those are the two facts that open a port
  the run has not proved. The published ``Commit`` stays exactly that shape: the
  frame beside it also carries the entry decision the record was admitted on, so
  every reader folds the same answer without decoding the evidence again. That
  member is a one-way upgrade of the frame: this reader accepts ``{kind, commit}``
  and ``{kind, commit, entry}``, and a revision that predates the decision refuses
  any journal carrying a commit record rather than mis-reading it, so a run
  written here cannot be downgraded. A record written before the decision was
  persisted carries none, and is decoded again by the rule that wrote it - it is
  the one shape whose answer is a property of the reader, because no record states
  it.
* ``acknowledgement`` - one committed destination acknowledged with the durable
  insertion that recorded it, keyed by producer ``step_key`` and destination.
* ``determination`` - the authoritative statement that one recorded attempt never
  entered the sender, which is the only thing that reopens an effect key. It
  carries the preserved bytes, but it is recorded only when the integrating
  service's verifier reads them as non-entry: the library does not guess what an
  executor's admission record means.
* ``authorization`` - the single-use approval token in any state but ``consumed``.
  One approved effect carries exactly one token ID: two tokens over the same
  digest would each be consumable once and would each claim the approved edit.
* ``consumption`` - the token consumed *and* the edit dispatch claim it wins, in
  one record, so a crash cannot separate them. It is refused until the reserved
  checkpoint has persisted its qualified receipt and the service's verifier
  reads that receipt as the approved effect (Q3), and the effect it names reaches
  one activation only.
* ``recovery`` - the truncation audit of a torn tail, written after the prefix
  has been durably adopted.

Framing is this library's, because the contract publishes the commit body and
not the journal's line format: each line is a JSON object ``{seq, prev, body,
sha256}`` whose ``sha256`` is taken over the canonical form of ``{seq, prev,
body}``. The chain makes a removed, reordered or edited record visible; the
digest makes an edited one refusable; the append is fsynced before the caller
hears about it, so nothing may act on a record a crash could retract.

One bound covers a record and every copy taken out of it. A body is taken into
the journal's canonical form and checked against that bound *before* the frame is
written, and every read hands back a copy taken under the same bound, so a write
the journal accepted is one its own readers can adopt. A copy bound below the
framing bound would let an append fsync a record the projection then declines to
reproduce, which is a journal no later open can use.

Replay is fail-closed and never repairs silently. A short last line is a torn
tail: it was never fsynced as a complete record, so the reader stops at the last
complete record, reports the dropped bytes, refuses to append, and waits for an
explicit ``recover()`` that truncates to the committed prefix and records what
it dropped. A *complete* record that fails its own digest or chain is not a
crash artifact but a rewritten journal: the journal refuses to open at all.

The validated prefix is made durable before it is exposed: ``open()`` fsyncs the
journal and its directory, so a record a crashed writer left visible is either
adopted by that sync or refused, never reported as durable without one. The
recovery audit survives its own crash through an intent file that is published by
an atomic rename of a fully fsynced temporary, and is removed only after the
audit it describes has been fsynced. A journal that records a consumption or a
determination cannot be replayed without the same verifier: adopting either
record unverified would expose a claim the evidence never established.
"""

from __future__ import annotations

import errno
import fcntl
import os
import stat
import threading

from pathlib import Path

from .canonical import (
    EFFECT_PREIMAGE_MEMBERS,
    MAX_RECORD_BYTES,
    CanonicalError,
    canonical_digest,
    detached,
    effect_sha256,
    is_digest,
    is_generation,
    is_id,
    jcs_bytes,
    sha256_hex,
    step_key as derive_step_key,
    strict_json,
    text_sha256,
)
from .errors import Refusal
from .projection import project_state, reconciliation_flag, unbound_keys
from .records import (
    ACKNOWLEDGEMENT_FIELDS,
    CONSUMPTION,
    DETERMINATION_FIELDS,
    ENTERED,
    EXECUTOR_EVIDENCE,
    ENTRY_EVIDENCE,
    NEVER_ENTERED,
    check_acknowledgement,
    check_authorization,
    check_commit,
    check_determination,
    check_preimage,
    check_witness,
    commit_successor_problems,
    raise_first,
    receipt_advance_problems,
)
from .revision import check_start_inputs, node_kind, pin_revision, split_port
from .verifier import EFFECT_WITNESS_FIELDS
from .verifier import require as require_verifier

__all__ = [
    "BINDING_FIELDS",
    "BODY_KINDS",
    "Journal",
    "MAX_JOURNAL_BYTES",
    "MAX_RECORD_BYTES",
    "RECOVERY_INTENT",
    "RECOVERY_RESERVE_BYTES",
    "Snapshot",
    "frame_digest",
]

# The bound the guest command journal already uses for one run of evidence.
MAX_JOURNAL_BYTES = 8 << 20
# Headroom kept free so the recovery audit always fits after a torn tail.
RECOVERY_RESERVE_BYTES = 4096

BODY_KINDS = ("run", "preimage", "binding", "claim", "commit", "acknowledgement",
              "determination", "entry_qualification", "authorization", "consumption", "recovery")
ENTRY_QUALIFICATION_FIELDS = {"step_key", "node_id", "activation", "attempt_id",
                              "evidence_sha256"}

# The activation binding the service records before it grants an approval token.
BINDING_FIELDS = ("activation", "approval_id", "checkpoint_ref", "effect_sha256",
                  "expected_binding_generation", "node_id", "slot_id", "step_key")

GENESIS = "0" * 64

RECOVERY_INTENT = "recovery.intent"
INTENT_FIELDS = ("dropped_bytes", "dropped_sha256", "from_head")


def frame_digest(seq, prev, body) -> str:
    """The digest a journal line publishes over its own framing."""
    return canonical_digest({"seq": seq, "prev": prev, "body": body})


def _assets(graph):
    """The script asset pins of a graph, ordered by asset ID."""
    pins = {}
    for node in graph["nodes"]:
        if node.get("kind") == "script":
            pins[node["asset_id"]] = node["sha256"]
    return [{"asset_id": name, "sha256": pins[name]} for name in sorted(pins)]


def _destination_key(destination):
    """One destination's identity inside its commit, as a stable string."""
    return canonical_digest(destination)


class _Private:
    """Descriptor helpers that keep the evidence a private single-link file."""

    @staticmethod
    def directory(path):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise Refusal("FORBIDDEN", "%s is not a directory" % path)
        if info.st_uid != os.getuid():
            raise Refusal("FORBIDDEN", "%s is not owned by this user" % path)
        if stat.S_IMODE(info.st_mode) != 0o700:
            raise Refusal("FORBIDDEN", "%s must be a 0700 directory" % path)

    @staticmethod
    def file(descriptor, label):
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise Refusal("FORBIDDEN", "%s must be an owned regular file" % label)
        if info.st_nlink != 1:
            raise Refusal("FORBIDDEN", "%s must be a single-link file" % label)
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise Refusal("FORBIDDEN", "%s must be a 0600 file" % label)


class Snapshot:
    """One detached view of everything a fold reads, taken under the lock.

    The journal's derived maps are its own: they decide whether a token may be
    consumed twice and whether a destination is outstanding. A reader that held
    the live map could change the answer, so every read outside the writing
    methods goes through this object, whose members are owned copies.
    """

    __slots__ = ("records", "run", "graph", "inputs", "assets", "observations", "claims",
                 "determinations", "preimages", "bindings", "acknowledgements", "authorizations",
                 "by_attempt", "commits_by_key", "unresolved", "unbound", "latest",
                 "entry_verdicts", "legacy_entries")


class Journal:
    """One run's append-only journal, held by exactly one writer."""

    def __init__(self, root, dirfd, lockfd, fd, verifier=None):
        self.root = root
        self.dirfd = dirfd
        self.lockfd = lockfd
        self.fd = fd
        self.verifier = verifier
        self.closed = False
        self.poisoned = False
        self.adopted = False
        self.mutex = threading.RLock()
        self._records = []
        self.head = GENESIS
        self.torn = None
        self.pending_recovery = None
        self._settled_intent = False
        self._run = None
        self._graph = None
        self._inputs = {}
        self._assets = []
        self._preimages = {}
        self._bindings = {}
        self._claims = {}
        self._unresolved = {}
        self._by_attempt = {}
        self._latest = {}
        self._commits = []
        self._commits_by_key = {}
        self._acknowledgements = {}
        self._determinations = {}
        self._authorizations = {}
        # One effect carries one token and reaches one activation: the maps below
        # are what makes a second token over the same approved effect refusable
        # even though each token is single-use on its own.
        self._effect_tokens = {}
        self._effect_activations = {}
        # The step keys each attempt id is recorded under. An attempt id is the
        # identity of one dispatch, so a second key claiming the same id is
        # refused rather than recorded: every binding built from an attempt id
        # would otherwise be ambiguous between two activations (`_claim_of`).
        # A journal written before that rule may carry the ambiguity already, so
        # the map keeps every key instead of the last one read: replay order must
        # not decide which of two recorded claims answers as the dispatch.
        self._attempt_keys = {}
        # The approvals a replayed journal recorded without the activation
        # binding the service fixes before it grants a token: readable history,
        # no longer writable history (see `_check_authorization_binding`).
        self._unbound = {}
        # What the service's decoder proved about one attempt's entry, computed
        # once when its record is validated and read by every later decision
        # (`_entry_verdict`). The kind of an executor record says nothing, so a
        # reader that re-derived this from labels could disagree with the writer.
        self._entry = {}
        self._legacy_entry = {}
        self._entry_qualifications = {}
        # Set while one record is being validated under the writer lock, so a
        # decoder cannot write through the code that is deciding its record.
        self._validating = False
        self._replaying = False

    # -- opening -------------------------------------------------------

    @classmethod
    def create(cls, root, verifier=None):
        """Create a private run directory (``0700``) and open its journal.

        The new directory's own entry is fsynced in its parent before the journal
        is opened, so a crash cannot leave a pinned run whose directory is not
        durable.
        """
        path = Path(root)
        parent = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                         | os.O_CLOEXEC)
        try:
            os.mkdir(path, 0o700)
            os.chmod(path, 0o700)
            os.fsync(parent)
        finally:
            os.close(parent)
        return cls.open(path, verifier=verifier)

    @classmethod
    def open(cls, root, verifier=None):
        """Open the journal at ``root``, replaying it into memory.

        ``verifier`` is the integrating service's qualified-evidence decoder
        (``verifier.Verifier``). It is needed at open because a journal that
        records a consumption or a determination cannot be replayed without it:
        adopting either record unverified would expose a claim the evidence
        never established, so replay refuses instead.
        """
        path = Path(root)
        if not path.is_absolute():
            raise Refusal("FORBIDDEN", "the journal path is absolute")
        resolved = path.resolve(strict=True)
        if str(resolved) != str(path):
            raise Refusal("FORBIDDEN", "the journal path is canonical")
        _Private.directory(path)
        dirfd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        lockfd = fd = None
        try:
            lockfd = os.open("owner.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                             0o600, dir_fd=dirfd)
            _Private.file(lockfd, "owner.lock")
            try:
                fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN):
                    raise Refusal("BUSY", "another writer holds the run journal lock at %s"
                                  % path) from None
                raise
            fd = os.open("journal.jsonl",
                         os.O_CREAT | os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=dirfd)
            _Private.file(fd, "journal.jsonl")
            journal = cls(path, dirfd, lockfd, fd, verifier=verifier)
            journal._replay()
            journal._adopt()
            return journal
        except BaseException:
            for descriptor in (fd, lockfd, dirfd):
                if descriptor is not None:
                    try:
                        os.close(descriptor)
                    except OSError:
                        continue
            raise

    def _adopt(self):
        """Make the validated prefix durable before exposing it as durable.

        A record a crashed writer left complete but unsynced is readable; reading
        it is not proof that it survived. The two syncs below are that proof, and
        a failure refuses the open rather than reporting an unproved prefix.

        A recovery intent whose audit is already in the adopted prefix is
        cleared *after* those syncs, never before them: an intent removed for an
        audit a crash then lost would leave neither the torn tail nor its record.
        """
        try:
            os.fsync(self.fd)
            os.fsync(self.dirfd)
        except OSError as exc:
            self.poisoned = True
            raise Refusal("UNCERTAIN_OUTCOME",
                          "the validated prefix of %d record(s) could not be durably adopted: %s"
                          % (len(self._records), exc)) from None
        self.adopted = True
        if self._settled_intent:
            self._settled_intent = False
            self._clear_intent()

    # -- replay --------------------------------------------------------

    def _read_all(self):
        size = os.fstat(self.fd).st_size
        if size > MAX_JOURNAL_BYTES:
            raise Refusal("FORBIDDEN", "the run journal is %d bytes, over the %d byte bound"
                          % (size, MAX_JOURNAL_BYTES))
        os.lseek(self.fd, 0, os.SEEK_SET)
        chunks = []
        remaining = size
        while remaining:
            chunk = os.read(self.fd, min(remaining, 1 << 16))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _replay(self):
        payload = self._read_all()
        if payload:
            if not payload.endswith(b"\n"):
                cut = payload.rfind(b"\n") + 1
                tail = payload[cut:]
                self.torn = {"offset": cut, "bytes": len(tail), "sha256": sha256_hex(tail)}
                payload = payload[:cut]
            lines = payload.split(b"\n")
            if lines and lines[-1] == b"":
                lines.pop()
            expected_seq = 1
            for raw in lines:
                if len(raw) > MAX_RECORD_BYTES:
                    raise Refusal("FORBIDDEN", "a journal record at seq %d is %d bytes, over the %d byte bound"
                                  % (expected_seq, len(raw), MAX_RECORD_BYTES))
                record = self._read_record(raw, expected_seq)
                self._admit(record)
                expected_seq += 1
        self.pending_recovery, self._settled_intent = self._read_intent()

    def _read_record(self, raw, expected_seq):
        try:
            record = strict_json(raw, limit=MAX_RECORD_BYTES)
        except CanonicalError as exc:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record %d is not readable: %s; the committed prefix ends at %d"
                          % (expected_seq, exc, expected_seq - 1)) from None
        if not isinstance(record, dict) or set(record) != {"seq", "prev", "body", "sha256"}:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record %d is not a framed record; the committed prefix ends at %d"
                          % (expected_seq, expected_seq - 1))
        if type(record["seq"]) is not int or record["seq"] != expected_seq:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record at seq %d is numbered %r; the committed prefix ends at %d"
                          % (expected_seq, record["seq"], expected_seq - 1))
        if record["prev"] != self.head:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record %d does not chain from %s; the committed prefix ends at %d"
                          % (expected_seq, self.head, expected_seq - 1))
        try:
            digest = frame_digest(record["seq"], record["prev"], record["body"])
        except CanonicalError as exc:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record %d has no canonical form: %s" % (expected_seq, exc)) from None
        if record["sha256"] != digest:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "journal record %d fails its own digest; the journal was rewritten and is "
                          "not repaired" % expected_seq)
        return record

    def _read_intent(self):
        """The recovery intent a crashed ``recover()`` left behind, if any.

        Returns ``(intent, settled)``. ``settled`` is true when the prefix
        already carries the audit this intent asked for; the caller clears the
        intent only once that prefix has been fsynced, because clearing it
        earlier would discard the only record of bytes a crash could still lose.
        """
        try:
            descriptor = os.open(RECOVERY_INTENT, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 dir_fd=self.dirfd)
        except FileNotFoundError:
            return None, False
        try:
            _Private.file(descriptor, RECOVERY_INTENT)
            payload = b""
            while len(payload) <= 4096:
                chunk = os.read(descriptor, 4096)
                if not chunk:
                    break
                payload += chunk
        finally:
            os.close(descriptor)
        try:
            intent = strict_json(payload, limit=4096)
        except CanonicalError as exc:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "the recovery intent is not readable: %s" % exc) from None
        if not isinstance(intent, dict) or set(intent) != set(INTENT_FIELDS):
            raise Refusal("UNCERTAIN_OUTCOME", "the recovery intent is not a truncation audit")
        if type(intent["dropped_bytes"]) is not int or intent["dropped_bytes"] <= 0:
            raise Refusal("UNCERTAIN_OUTCOME", "the recovery intent drops a positive byte count")
        if not is_digest(intent["dropped_sha256"]) or not is_digest(intent["from_head"]):
            raise Refusal("UNCERTAIN_OUTCOME", "the recovery intent carries digests")
        heads = [record["sha256"] for record in self._records]
        if intent["from_head"] != GENESIS and intent["from_head"] not in heads:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "the recovery intent names a chain head this journal does not carry")
        audited = [record for record in self._records
                   if record["body"].get("kind") == "recovery"
                   and record["body"].get("from_head") == intent["from_head"]]
        if audited:
            # The audit landed before the crash: the intent has served its
            # purpose, and keeping it would make the journal wait for a second
            # audit of bytes that are already recorded as dropped. It is cleared
            # by `_adopt`, after the prefix carrying that audit is fsynced.
            return None, True
        return intent, False

    # -- derived state -------------------------------------------------

    def _admit(self, record):
        """Validate one record against the state the prefix established."""
        body = record["body"]
        kind = body.get("kind") if isinstance(body, dict) else None
        if kind not in BODY_KINDS:
            raise Refusal("UNCERTAIN_OUTCOME", "journal record %d carries an unknown body kind %r"
                          % (record["seq"], kind))
        try:
            self._replaying = True
            derived = self._validate(body)
        except Refusal as exc:
            raise Refusal("UNCERTAIN_OUTCOME", "journal record %d is inconsistent: %s"
                          % (record["seq"], exc.reason)) from None
        finally:
            self._replaying = False
        self._apply(body, record, derived)
        self._records.append(record)
        self.head = record["sha256"]

    def _validate(self, body):
        """Validate one body with every write path fenced off for its duration.

        The record checks call the service's decoder, which is not this library's
        code: it runs under the writer lock and its answer decides the record, so
        a decoder that wrote through it would validate a second record against a
        state the first is about to change. The flag makes that write a typed
        refusal instead, which is what keeps the journal a sequence of records a
        single writer validated against the state it read.

        What a check derives from that decoder - the entry verdict of a commit -
        is returned rather than stored, so a record that is then refused leaves no
        derived state behind and a record that is applied carries the answer the
        same validation computed.
        """
        self._fenced()
        self._validating = True
        try:
            return self._check_body(body)
        finally:
            self._validating = False

    def _fenced(self):
        """Refuse a write that would land while a record is being validated."""
        if self._validating:
            raise Refusal("FORBIDDEN",
                          "the journal is validating a record under its writer lock; a decoder "
                          "cannot write to the journal that is deciding its record")

    def _check_body(self, body):
        kind = body["kind"]
        if kind == "run":
            if set(body) != {"kind", "run_id", "graph", "revision", "inputs", "assets"}:
                raise Refusal("FORBIDDEN", "a run record pins run_id, graph, revision, inputs "
                                           "and assets")
            if self._run is not None:
                raise Refusal("FORBIDDEN", "the journal already pins run %s" % self._run["run_id"])
            if not is_id(body["run_id"]):
                raise Refusal("FORBIDDEN", "the run record names an Id")
            expected = pin_revision(body["graph"])
            if body["revision"] != expected:
                raise Refusal("FORBIDDEN", "the run record pins %r, the graph digests to %r"
                              % (body["revision"], expected))
            check_start_inputs(body["graph"], body["inputs"])
            if body["assets"] != _assets(body["graph"]):
                raise Refusal("FORBIDDEN",
                              "the run record pins the script assets of the graph it executes")
            return
        if self._run is None:
            raise Refusal("FORBIDDEN", "the first record of a journal is the run it executes")
        if kind == "recovery":
            if set(body) != {"kind", "dropped_bytes", "dropped_sha256", "from_head"}:
                raise Refusal("FORBIDDEN", "a recovery record audits the dropped bytes")
            if type(body["dropped_bytes"]) is not int or body["dropped_bytes"] <= 0:
                raise Refusal("FORBIDDEN", "a recovery record drops a positive byte count")
            if not is_digest(body["dropped_sha256"]) or not is_digest(body["from_head"]):
                raise Refusal("FORBIDDEN", "a recovery record carries digests")
            if body["from_head"] != self.head:
                raise Refusal("FORBIDDEN", "the recovery record names another chain head")
            return
        if kind == "preimage":
            if set(body) != {"kind", "preimage"}:
                raise Refusal("FORBIDDEN", "a preimage record carries one preimage")
            raise_first(check_preimage(body["preimage"]))
            self._check_preimage_binding(body["preimage"])
            digest = self._preimage_digest(body["preimage"])
            if digest in self._preimages:
                raise Refusal("FORBIDDEN", "the preimage %s is already recorded" % digest)
            return
        if kind == "binding":
            if set(body) != {"kind", "binding"}:
                raise Refusal("FORBIDDEN", "a binding record carries one activation binding")
            self._check_binding(body["binding"])
            return
        if kind == "claim":
            if set(body) != {"kind", "run_id", "node_id", "activation", "step_key", "attempt_id"}:
                raise Refusal("FORBIDDEN", "a claim record carries the key and its attempt")
            if body["run_id"] != self._run["run_id"]:
                raise Refusal("FORBIDDEN", "the claim names another run")
            if body["step_key"] != derive_step_key(body["run_id"], body["node_id"], body["activation"]):
                raise Refusal("FORBIDDEN", "the claim does not carry the key of its own triple")
            self._check_consumable_claim(body)
            known = self._claims.get(body["step_key"], [])
            if any(claim["attempt_id"] == body["attempt_id"] for claim in known):
                raise Refusal("FORBIDDEN", "attempt %s is already claimed" % body["attempt_id"])
            self._check_unfenced(body["step_key"])
            self._check_new_work()
            return
        if kind == "commit":
            if set(body) not in ({"kind", "commit"}, {"kind", "commit", "entry"}):
                raise Refusal("FORBIDDEN",
                              "a commit record carries one Commit and the entry decision it was "
                              "admitted on")
            verdict = self._check_commit_record(body["commit"])
            if not self._replaying:
                return verdict
            return self._recorded_entry(body, body["commit"]["receipt"])
        if kind == "acknowledgement":
            if set(body) != {"kind"} | set(ACKNOWLEDGEMENT_FIELDS):
                raise Refusal("FORBIDDEN", "an acknowledgement record carries one insertion")
            payload = {name: body[name] for name in ACKNOWLEDGEMENT_FIELDS}
            raise_first(check_acknowledgement(payload))
            self._check_acknowledgement(payload)
            return
        if kind == "determination":
            if set(body) != {"kind"} | set(DETERMINATION_FIELDS):
                raise Refusal("FORBIDDEN", "a determination record carries one attempt")
            payload = {name: body[name] for name in DETERMINATION_FIELDS}
            raise_first(check_determination(payload))
            self._check_determination(payload)
            return
        if kind == "entry_qualification":
            self._check_entry_qualification(body)
            return
        if kind == "authorization":
            if set(body) != {"kind", "authorization"}:
                raise Refusal("FORBIDDEN", "an authorization record carries one token")
            authorization = body["authorization"]
            raise_first(check_authorization(authorization))
            if authorization["state"] == "consumed":
                raise Refusal("FORBIDDEN",
                              "a consumed token is recorded together with the dispatch claim it won")
            self._check_authorization_binding(authorization)
            if authorization["state"] == "pending":
                self._check_new_work()
            return
        if kind == "consumption":
            if set(body) != {"kind", "authorization", "claim"}:
                raise Refusal("FORBIDDEN", "a consumption record carries the token and its claim")
            self._check_consumption(body["authorization"], body["claim"])
            self._check_new_work()
            return
        raise Refusal("FORBIDDEN", "unknown journal body %r" % (kind,))

    # -- record checks -------------------------------------------------

    def _check_preimage_binding(self, preimage):
        """The preimage must describe the pinned run, revision and nodes.

        A preimage from another run or revision is a different effect. The
        approval, checkpoint and edit it names must be the pinned graph's own
        nodes, of the rows the correlation requires, and the fixture must be the
        one its edit node declares.
        """
        if preimage["run_id"] != self._run["run_id"]:
            raise Refusal("FORBIDDEN", "the preimage names another run")
        if preimage["revision_sha256"] != self._run["revision"]["revision_sha256"]:
            raise Refusal("FORBIDDEN", "the preimage names another revision")
        nodes = {node.get("id"): node for node in self._graph["nodes"]}
        # `checkpoint_ref` is the reservation the service holds for the named
        # checkpoint activation, not a node identifier: the pinned graph already
        # binds the edit to a checkpoint node, and the mapping from a reservation
        # to that node is ABSENT in the pack, so only its Id form is checkable.
        for member, expected in (("approval_node_id", "approval"),
                                 ("edit_node_id", "computer-use:verified_edit")):
            node = nodes.get(preimage[member])
            if node is None or node_kind(node) != expected:
                raise Refusal("FORBIDDEN",
                              "the preimage names %s as its %s, which the pinned graph does not "
                              "carry" % (preimage[member], expected))
        edit = nodes[preimage["edit_node_id"]]
        if preimage["fixture_ref"] != edit.get("fixture_ref"):
            raise Refusal("FORBIDDEN",
                          "the preimage names another fixture than the edit node declares")

    def _check_binding(self, binding):
        """The activation the service fixed for one approval, and nothing else.

        Q3 makes consumption "bound to the unique approval and edit activations".
        The actor that picks an activation is the scheduler, so the journal cannot
        derive the number; what it can do is refuse to accept a *different* one
        later. The record is therefore checked against the preimage it was bound
        from: the same run, revision, edit node, reservation, slot and generation,
        and the one step key those facts produce at the recorded activation.
        """
        if not isinstance(binding, dict) or set(binding) != set(BINDING_FIELDS):
            raise Refusal("FORBIDDEN", "an activation binding carries exactly %s"
                          % ", ".join(BINDING_FIELDS))
        for member in ("approval_id", "checkpoint_ref", "node_id", "slot_id"):
            if not is_id(binding[member]):
                raise Refusal("FORBIDDEN", "the binding's %s is an Id" % member)
        for member in ("effect_sha256", "step_key"):
            if not is_digest(binding[member]):
                raise Refusal("FORBIDDEN", "the binding's %s is a Digest" % member)
        if not is_generation(binding["expected_binding_generation"]):
            raise Refusal("FORBIDDEN", "the binding's expected_binding_generation is a Generation")
        if type(binding["activation"]) is not int or binding["activation"] < 0:
            raise Refusal("FORBIDDEN", "the binding names a non-negative activation")
        node = {item.get("id"): item for item in self._graph["nodes"]}.get(binding["node_id"])
        if node is None or node_kind(node) != "computer-use:verified_edit":
            raise Refusal("FORBIDDEN",
                          "the binding names %s as its edit, which the pinned graph does not carry"
                          % (binding["node_id"],))
        if binding["step_key"] != derive_step_key(self._run["run_id"], binding["node_id"],
                                                  binding["activation"]):
            raise Refusal("FORBIDDEN", "the binding does not carry the key of the activation it "
                                       "names")
        preimage = self._preimages.get(binding["effect_sha256"])
        if preimage is None:
            raise Refusal("FORBIDDEN",
                          "the binding names effect %s, whose preimage is not recorded"
                          % binding["effect_sha256"])
        if preimage["run_id"] != self._run["run_id"] \
                or preimage["revision_sha256"] != self._run["revision"]["revision_sha256"]:
            raise Refusal("FORBIDDEN",
                          "the recorded preimage of effect %s belongs to another run or revision"
                          % binding["effect_sha256"])
        for member in ("checkpoint_ref", "slot_id", "expected_binding_generation"):
            if preimage[member] != binding[member]:
                raise Refusal("FORBIDDEN",
                              "the binding names %s %r, the approved preimage records %r"
                              % (member, binding[member], preimage[member]))
        if preimage["edit_node_id"] != binding["node_id"]:
            raise Refusal("FORBIDDEN",
                          "the binding names edit %s, the approved preimage names %s"
                          % (binding["node_id"], preimage["edit_node_id"]))
        if binding["approval_id"] in self._bindings:
            raise Refusal("FORBIDDEN",
                          "approval %s already has a bound edit activation"
                          % (binding["approval_id"],))
        # A binding recorded *after* the token exists fills a hole the history
        # left; it may not name another effect than the one that token carries.
        # Accepting one would lift the fence on an effect no token authorised and
        # then refuse the consumption for ever, because a binding never moves
        # again. The activation the effect was dispatched at is the second half of
        # the same repair: replay reads the token's own claim as the activation, so
        # the repair has to name the same step key or the two disagree for ever.
        token = self._authorizations.get(binding["approval_id"])
        if token is not None and token["effect_sha256"] != binding["effect_sha256"]:
            raise Refusal("FORBIDDEN",
                          "approval %s is carried by effect %s; its binding cannot name %s"
                          % (binding["approval_id"], token["effect_sha256"],
                             binding["effect_sha256"]))
        if token is not None and token["state"] == "consumed" \
                and token["step_key"] != binding["step_key"]:
            raise Refusal("FORBIDDEN",
                          "approval %s was consumed at another activation, and the claim its "
                          "token already won is the one the binding has to name"
                          % (binding["approval_id"],))

    def _check_authorization_binding(self, authorization):
        """The token must describe one effect, under one approval, in this run.

        A token is single-use on its own, and that is not enough: two token IDs
        granted over the same approved effect would each be consumable once and
        would each claim the same edit at a different activation. Q3 reserves one
        approval, one checkpoint reservation and one edit activation per effect,
        so the digest the approval was granted over carries exactly one token ID
        for the whole life of the run.
        """
        if authorization["run_id"] != self._run["run_id"]:
            raise Refusal("FORBIDDEN", "the authorization names another run")
        preimage = self._preimages.get(authorization["effect_sha256"])
        if preimage is None:
            raise Refusal("FORBIDDEN",
                          "the authorization names effect %s, whose preimage is not recorded"
                          % authorization["effect_sha256"])
        # Admission binds every preimage to this run and revision, including
        # during replay. The token can only reference an admitted preimage.
        granted_to = self._effect_tokens.get(authorization["effect_sha256"])
        if granted_to is not None and granted_to != authorization["approval_id"]:
            raise Refusal("FORBIDDEN",
                          "effect %s is already carried by approval %s; one approved effect "
                          "carries one token" % (authorization["effect_sha256"], granted_to))
        binding = self._bindings.get(authorization["approval_id"])
        if binding is None:
            if not self._replaying:
                raise Refusal("FORBIDDEN",
                              "approval %s has no bound edit activation; the service fixes the "
                              "approval, its checkpoint reservation and the exact edit activation "
                              "before the token is granted" % (authorization["approval_id"],))
            # A journal the parent library wrote records the token without the
            # binding the service fixes before granting it. Refusing the record
            # would make every durable run of that revision unreadable; adopting
            # it read-only keeps the history and fences what it can no longer
            # prove - the approval stays in `_unbound` (see `_apply`), no dispatch
            # is admitted for it, and the run is never reported as reconciled
            # until the binding or the guest-effect witness is recorded.
        elif binding["effect_sha256"] != authorization["effect_sha256"]:
            raise Refusal("FORBIDDEN",
                          "approval %s is bound to effect %s, the token names %s"
                          % (authorization["approval_id"], binding["effect_sha256"],
                             authorization["effect_sha256"]))
        earlier = self._authorizations.get(authorization["approval_id"])
        if earlier is not None:
            if earlier["effect_sha256"] != authorization["effect_sha256"]:
                raise Refusal("FORBIDDEN", "approval %s was granted for another effect"
                              % authorization["approval_id"])
            allowed = set(CONSUMPTION[earlier["state"]].values())
            if authorization["state"] not in allowed:
                raise Refusal("FORBIDDEN", "a %s approval token may not become %s"
                              % (earlier["state"], authorization["state"]))
        elif authorization["state"] != "pending":
            raise Refusal("FORBIDDEN", "a token opens pending, not %s" % authorization["state"])

    def _check_consumption(self, authorization, claim):
        """The token and the edit dispatch claim it wins, in one record.

        Q3 makes consumption and the winning claim one act, and it puts the
        checkpoint in front of both: the matching ``checkpoint`` must persist a
        qualified receipt bound to the reservation, run, revision, slot and
        generation before the edit is offered, and the digest is recomputed *from
        the resolved edit* rather than from the admitted preimage. The resolved
        edit is read through the service's verifier because the qualified receipt
        format is ABSENT here; without one this refuses ``HOLD`` and the token
        stays ``authorized``.
        """
        raise_first(check_authorization(authorization))
        if authorization["state"] != "consumed":
            raise Refusal("FORBIDDEN", "a consumption record consumes the token")
        token = self._authorizations.get(authorization["approval_id"])
        if token is None:
            raise Refusal("FORBIDDEN", "approval %s is not recorded in this run"
                          % authorization["approval_id"])
        if token["state"] != "authorized":
            raise Refusal("FORBIDDEN", "approval %s is %s; only an authorized token is consumed once"
                          % (authorization["approval_id"], token["state"]))
        self._check_authorization_binding(authorization)
        preimage = self._preimages[token["effect_sha256"]]
        if set(claim) != {"run_id", "node_id", "activation", "step_key", "attempt_id"}:
            raise Refusal("FORBIDDEN", "a consumption carries the claim it wins")
        if claim["run_id"] != self._run["run_id"]:
            raise Refusal("FORBIDDEN", "the consumed claim names another run")
        if claim["step_key"] != derive_step_key(claim["run_id"], claim["node_id"],
                                                claim["activation"]):
            raise Refusal("FORBIDDEN", "the consumed claim does not carry the key of its own triple")
        if claim["node_id"] != preimage["edit_node_id"]:
            raise Refusal("FORBIDDEN", "the approved edit is %s, the claim belongs to %s"
                          % (preimage["edit_node_id"], claim["node_id"]))
        binding = self._bindings.get(token["approval_id"])
        if binding is None:
            if not self._replaying:
                raise Refusal("FORBIDDEN",
                              "approval %s has no bound edit activation, so no claim can be the "
                              "one its token wins" % (token["approval_id"],))
            # The parent library recorded a consumption and the claim it won
            # without the activation the service had bound. The token's own claim
            # is then the only durable statement of the activation, and the two
            # members that say it is that claim are checked immediately below;
            # the approval stays fenced in `_unbound` until the binding, or a
            # guest-effect witness of the approved edit, is recorded.
        elif claim["step_key"] != binding["step_key"]:
            raise Refusal("FORBIDDEN",
                          "the approved edit is bound to activation %s of %s; the claim names "
                          "activation %s" % (binding["activation"], binding["node_id"],
                                             claim["activation"]))
        if authorization["step_key"] != claim["step_key"] \
                or authorization["attempt_id"] != claim["attempt_id"]:
            raise Refusal("FORBIDDEN",
                          "the consumed token carries the claim it won, not another activation")
        checkpoint = self._verified_checkpoint(preimage)
        resolved = self._resolved_edit(preimage, checkpoint)
        recomputed = effect_sha256(resolved)
        if recomputed != token["effect_sha256"]:
            raise Refusal("FORBIDDEN",
                          "the resolved edit hashes to %s, the authorized effect is %s"
                          % (recomputed, token["effect_sha256"]))
        if any(item["attempt_id"] == claim["attempt_id"]
               for item in self._claims.get(claim["step_key"], [])):
            raise Refusal("FORBIDDEN", "attempt %s is already claimed" % claim["attempt_id"])
        bound = self._effect_activations.get(token["effect_sha256"])
        if bound is not None and bound != claim["step_key"]:
            raise Refusal("FORBIDDEN",
                          "effect %s reaches one activation, and it was consumed at another one"
                          % token["effect_sha256"])
        self._check_unfenced(claim["step_key"])

    def _check_consumable_claim(self, body):
        """A verified edit is claimed by its consumption, never on its own.

        The edit enters the sender only under the token that won it, so a claim
        record for an edit activation is refused: allowing one would dispatch the
        effect while the approval stayed ``authorized``, and replay would then
        hold a ``done`` edit whose authorization was never consumed.

        The one claim that is not a fresh authorization is the recovery of a claim
        the service has verified never entered the sender. That attempt's token
        stays ``consumed`` and single-use - it is never spent twice - and the
        replacement attempt takes the same effect key under the same token, which
        is what lets the approved edit be dispatched again instead of leaving the
        run unable to finish the effect it was authorized to apply.
        """
        nodes = {node.get("id"): node for node in self._graph["nodes"]}
        node = nodes.get(body["node_id"])
        if node is None or node_kind(node) != "computer-use:verified_edit":
            return
        token = self._consumed_token(body["step_key"])
        if token is None:
            raise Refusal("FORBIDDEN",
                          "a verified edit is claimed only by the approval consumption that wins "
                          "it, after the checkpoint it consumes is verified")
        if (body["step_key"], token["attempt_id"]) not in self._determinations:
            raise Refusal("FORBIDDEN",
                          "the approved edit is claimed by its consumption; a second claim of "
                          "the same effect needs the service to determine that the winning "
                          "attempt never entered the sender")

    def _checkpoint_node_for(self, edit_node_id):
        """The checkpoint node whose result the approved edit consumes."""
        for edge in self._graph["edges"]:
            target_id, port = split_port(edge["to"])
            if target_id == edit_node_id and port == "checkpoint":
                return split_port(edge["from"])[0]
        return None

    def _approval_node_for(self, checkpoint_node_id):
        """The approval the checkpoint starts from, when the graph binds one."""
        for edge in self._graph["edges"]:
            target_id, port = split_port(edge["to"])
            if target_id == checkpoint_node_id and port == "start":
                source_id, source_port = split_port(edge["from"])
                if source_port == "approved":
                    return source_id
        return None

    def _verified_checkpoint(self, preimage):
        """The durable ``done`` checkpoint bound to the reserved activation.

        Q3 reserves an immutable ``checkpoint_ref`` for one checkpoint
        activation and requires that activation to persist a qualified receipt
        bound to the reservation, run, revision, slot and generation before the
        edit consumes it. The reservation mapping is ABSENT, so the match is
        made on the reference the receipt itself carries, and a generation that
        moved is the ``STALE_BINDING`` the contract names.
        """
        node_id = self._checkpoint_node_for(preimage["edit_node_id"])
        if node_id is None:
            raise Refusal("FORBIDDEN",
                          "the pinned graph binds no checkpoint to the approved edit")
        approval = self._approval_node_for(node_id)
        if approval is not None and approval != preimage["approval_node_id"]:
            raise Refusal("FORBIDDEN",
                          "the checkpoint %s starts from approval %s, the preimage names %s"
                          % (node_id, approval, preimage["approval_node_id"]))
        candidates = [entry for entry in self._commits
                      if entry["commit"]["receipt"]["node_id"] == node_id
                      and entry["commit"]["receipt"]["status"] == "done"
                      and entry["commit"]["receipt"]["checkpoint_ref"]
                      == preimage["checkpoint_ref"]]
        if not candidates:
            raise Refusal("HOLD",
                          "checkpoint %s has not persisted the qualified receipt of reservation %s, "
                          "so the edit is not offered" % (node_id, preimage["checkpoint_ref"]))
        receipt = candidates[-1]["commit"]["receipt"]
        if receipt["slot_id"] != preimage["slot_id"]:
            raise Refusal("HOLD",
                          "checkpoint %s verified slot %s, the approval reserves %s"
                          % (node_id, receipt["slot_id"], preimage["slot_id"]))
        if receipt["binding_generation"] != preimage["expected_binding_generation"]:
            raise Refusal("STALE_BINDING",
                          "checkpoint %s verified generation %s, the approval expects %s"
                          % (node_id, receipt["binding_generation"],
                             preimage["expected_binding_generation"]))
        if receipt["revision_sha256"] != preimage["revision_sha256"]:
            raise Refusal("FORBIDDEN",
                          "checkpoint %s verified another revision than the approval pins" % node_id)
        return {"node_id": node_id, "entry": candidates[-1], "receipt": receipt}

    def _resolved_edit(self, preimage, checkpoint):
        """The preimage the qualified checkpoint receipt establishes.

        The service decodes the receipt bytes; the library decides whether what
        they establish is the effect the operator authorized. Every member is
        compared before the digest is taken, so the refusal names the fact that
        moved rather than only the two digests that differ.
        """
        receipt = checkpoint["receipt"]
        evidence = [item for item in receipt["evidence"] if isinstance(item, dict)
                    and item.get("kind") == "checkpoint"]
        if not evidence:
            raise Refusal("HOLD",
                          "checkpoint %s carries no preserved receipt to verify"
                          % checkpoint["node_id"])
        verifier = require_verifier(self.verifier, "consuming an approval token")
        claim = self._claim_of(receipt["step_key"], receipt["attempt_id"])
        binding = {
            "run_id": self._run["run_id"],
            "revision_sha256": self._run["revision"]["revision_sha256"],
            "checkpoint_node_id": checkpoint["node_id"],
            "node_id": checkpoint["node_id"],
            "activation": claim["activation"] if claim is not None else None,
            "step_key": claim["step_key"] if claim is not None else None,
            "attempt_id": receipt["attempt_id"],
            "evidence_sha256": evidence[0]["sha256"],
        }
        resolved = self._decoded(verifier.checkpoint_preimage, evidence[0], binding,
                                 "the qualified-receipt decoder")
        if resolved is None:
            raise Refusal("HOLD",
                          "the service could not verify the qualified receipt of checkpoint %s"
                          % checkpoint["node_id"])
        if check_preimage(resolved):
            raise Refusal("FORBIDDEN",
                          "the resolved edit is not an approval preimage; the receipt decoded "
                          "into a value the closed preimage does not admit")
        for member in EFFECT_PREIMAGE_MEMBERS:
            if resolved[member] != preimage[member]:
                raise Refusal("FORBIDDEN",
                              "the resolved edit names another %s than the approval was granted "
                              "over" % member)
        return resolved

    def _decoded(self, method, item, binding, what):
        """Ask the service's verifier about one preserved item, safely.

        The verifier decodes a format the pack leaves ABSENT, so it is not this
        library's code: it receives detached copies of the evidence and the
        binding, and the answer it returns is copied out before anything compares,
        frames or replays it. A decoder that rewrites what it was handed therefore
        changes nothing this journal persists, and one that answers with a value
        no record can carry earns a typed refusal instead of a serializer error at
        the boundary.

        Neither diagnostic repeats the decoder's: an exception it raises is its
        own message about bytes this library does not read, and a value of the
        wrong shape names members taken from those same bytes. A public reason is
        not the place to publish either, so both are fixed text and the refusal
        leaves the journal exactly as it was.
        """
        try:
            answer = method(detached(item), detached(binding))
        except Exception:
            raise Refusal("FORBIDDEN", "%s could not read that evidence" % what) from None
        if answer is None or isinstance(answer, bool):
            return answer
        try:
            return detached(answer)
        except CanonicalError:
            raise Refusal("FORBIDDEN",
                          "%s answered a value that is not a statement" % what) from None

    def _claim_of(self, step_key, attempt_id):
        """The durable claim a receipt names, under the key the receipt carries.

        The lookup is keyed by the step key and not by the node. An attempt id is
        the identity of one dispatch, and a scan by node answers with whichever
        activation of that node happened to append its claim first, so a binding
        built from that answer would describe another activation's claim.
        """
        for claim in self._claims.get(step_key, ()):
            if claim["attempt_id"] == attempt_id:
                return claim
        return None

    def _check_unfenced(self, step_key):
        """Refuse a fresh claim while the key is fenced, applied or unresolved."""
        blocker = self._attempt_blocker(step_key)
        if blocker is None:
            return
        if self._by_attempt.get((step_key, blocker["attempt_id"])) is not None:
            raise Refusal("FORBIDDEN",
                          "step key %s has a recorded attempt %s; an effect key is applied at "
                          "most once" % (step_key, blocker["attempt_id"]))
        raise Refusal("FORBIDDEN",
                      "step key %s has an unresolved attempt %s; reconcile it before "
                      "another dispatch" % (step_key, blocker["attempt_id"]))

    def _check_new_work(self):
        # Older writers could append after a terminal publication. Retain their
        # history for audit while fencing new dispatches under this writer.
        if self._replaying or self._unresolved or not self._latest:
            return
        # This admission check holds the mutex. It can fold the live maps without
        # copying every frame and every acknowledgement before each new claim.
        view = Snapshot()
        view.run = self._run
        view.graph = self._graph
        view.observations = self._active_observations()
        view.unresolved = self._unresolved
        view.unbound = self._unbound
        view.entry_verdicts = self._entry
        view.authorizations = self._authorizations
        view.preimages = self._preimages
        view.acknowledgements = self._acknowledgements
        view.by_attempt = self._by_attempt
        if project_state(view)["state"] in ("failed", "done", "stopped"):
            raise Refusal("FORBIDDEN", "the run is terminal and cannot start new work")

    def _attempt_blocker(self, step_key):
        """The attempt still fencing one effect key, or ``None``.

        A recorded attempt fences its key from its claim until authoritative
        non-entry evidence is recorded for it. A missing acknowledgement, a
        failed receipt and a lost reply are all "may have entered": none of them
        reopens the key, and only a persisted determination does.
        """
        claims = self._claims.get(step_key)
        if not claims:
            return None
        latest = claims[-1]
        if (step_key, latest["attempt_id"]) in self._determinations:
            return None
        return latest

    def _check_commit_record(self, commit):
        """Check one commit and answer what its own evidence proves about entry.

        The answer is taken here, under the write fence, because it is the one
        judgement about these bytes this library makes: a decoder that reads them
        could write, and a fold that re-derived the answer from the record's
        labels could reach the other one.
        """
        raise_first(check_commit(commit, self._graph, self.run_record()))
        receipt = commit["receipt"]
        if receipt["run_id"] != self._run["run_id"]:
            raise Refusal("FORBIDDEN", "the commit names another run")
        attempt = receipt["attempt_id"]
        if attempt is not None:
            claim = [item for item in self._claims.get(receipt["step_key"], [])
                     if item["attempt_id"] == attempt]
            if not claim:
                raise Refusal("FORBIDDEN",
                              "the receipt names attempt %s, which was never claimed under %s"
                              % (attempt, receipt["step_key"]))
            if claim[0]["node_id"] != receipt["node_id"]:
                raise Refusal("FORBIDDEN", "the attempts of one step key belong to one node")
            # The claim this receipt names exists only because the consumption
            # that won it created it (see `_check_consumable_claim`), so a
            # dispatched edit can never be observed without its consumed token.
        if (receipt["step_key"], attempt) in self._determinations:
            raise Refusal("FORBIDDEN",
                          "attempt %s of %s was determined never to have entered the sender"
                          % (attempt, receipt["step_key"]))
        earlier = self._prior_observation(receipt)
        if earlier is None:
            self._advance(None, commit)
        elif _same_payload(earlier["commit"], commit):
            raise Refusal("REQUEST_ID_CONFLICT",
                          "attempt %s of %s is already committed with this payload"
                          % (attempt, receipt["step_key"]))
        else:
            self._advance(earlier["commit"], commit)
        if earlier is None or (
                earlier["commit"]["receipt"]["status"] != receipt["status"]):
            self._check_new_work()
        # The evidence a completion carries is checked after the chain it
        # advances, so a replay of an accepted payload is still the conflict it
        # is rather than a complaint about the evidence it already published.
        self._check_completion_binding(commit)
        if self._replaying:
            return self._label_entry(receipt)
        return self._entry_verdict(receipt)

    def _entry_verdict(self, receipt):
        """What one receipt's retained evidence proves about the attempt's entry.

        ``ENTERED`` when the record establishes the attempt reached the sender,
        ``NEVER_ENTERED`` when it establishes the opposite, and ``None`` when it
        establishes neither - which is not the same answer as either. Both other
        answers are read: the determination gate refuses only on ``ENTERED``
        (``_check_determination``) and the fold settles a failure only on it
        (``projection._failure_disposition``), so ``None`` is what leaves an
        effect key reopenable by the evidence the service verifies.

        Two of the three evidence kinds decide by being retained: a guest-effect
        witness and a qualified checkpoint receipt exist only because the sender
        ran the attempt. The executor's record is the exception the round-six
        finding is about: it is both the admission record and the refusal record,
        so its label says nothing and its bytes have to be decoded. A decoder that
        answers ``None``, or a journal with no decoder installed, leaves the
        question open rather than answering it by default.

        This is the judgement a record is *admitted* on, and the journal stores
        it with the record (``_recorded_entry``). Replay reads that decision
        instead of asking a decoder again: a second reader with its own decoder
        would otherwise publish another run off the same head.
        """
        if receipt["answer"] is not None:
            return ENTERED
        verdict = None
        for item in receipt["evidence"]:
            if not isinstance(item, dict):
                continue
            if item.get("kind") in ENTRY_EVIDENCE:
                return ENTERED
            if item.get("kind") not in EXECUTOR_EVIDENCE:
                continue
            decided = self._retained_verdict(receipt, item)
            if decided == ENTERED:
                return ENTERED
            if decided == NEVER_ENTERED:
                verdict = NEVER_ENTERED
        return verdict

    def _label_entry(self, receipt):
        """What one record's own members establish about entry, without decoding.

        A commit written before the decision was persisted carries none, and its
        reader may use only these two arms: a verified answer, and the kinds that
        exist only because the sender ran the attempt. A decoder's later reading
        of the executor's bytes is exactly the reader-local answer the durable
        decision removes, so it is not consulted here.
        """
        if receipt["answer"] is not None:
            return ENTERED
        kinds = {item.get("kind") for item in receipt["evidence"] if isinstance(item, dict)}
        return ENTERED if kinds & set(ENTRY_EVIDENCE) else None

    def _recorded_entry(self, body, receipt):
        """The entry decision a replayed commit carries, or what its bytes prove.

        A decision was taken once, under the writer lock, and stored with the
        record: reading it back is what makes an absent decoder, another decoder
        or a decoder that cannot read the bytes reconstruct the same run.

        A pre-decision frame can still be decoded for the reconciliation fence.
        Its verifier-dependent verdict is kept apart from the durable verdict
        until the service appends a qualification.

        A record that carries the decision still states it: one that decides
        ``never entered`` while its own evidence only exists because the sender
        ran the attempt is refused as the inconsistency it is, and a decision no
        reader can name is refused instead of published as an open question.
        """
        if "entry" not in body:
            try:
                return self._entry_verdict(receipt)
            except Refusal:
                # The decoder may be incompatible with historical bytes.
                # Preserve the frame and let reconciliation request a verifier.
                return self._label_entry(receipt)
        recorded = body["entry"]
        if recorded is not None and recorded not in (ENTERED, NEVER_ENTERED):
            raise Refusal("FORBIDDEN",
                          "a commit record carries an entry decision this journal cannot read")
        if self._label_entry(receipt) == ENTERED and recorded != ENTERED:
            raise Refusal("FORBIDDEN",
                          "a commit record whose own evidence places its attempt in the sender "
                          "carries the contrary entry decision")
        return recorded

    def _retained_verdict(self, receipt, item):
        """Ask the service's decoder what one retained item says about entry."""
        if self.verifier is None:
            # No decoder is installed, so nothing about these bytes is established
            # here. That is not proof of entry and not proof of its absence.
            return None
        claim = self._claim_of(receipt["step_key"], receipt["attempt_id"])
        binding = {
            "run_id": self._run["run_id"],
            "revision_sha256": self._run["revision"]["revision_sha256"],
            "node_id": receipt["node_id"],
            "activation": claim["activation"] if claim is not None else None,
            "step_key": receipt["step_key"],
            "attempt_id": receipt["attempt_id"],
            "evidence_sha256": item.get("sha256"),
        }
        answer = self._decoded(self.verifier.never_entered, item, binding,
                               "the non-entry decoder")
        if answer is True:
            return NEVER_ENTERED
        if answer is False:
            return ENTERED
        return None

    def _check_completion_binding(self, commit):
        """The qualified evidence a completion carries, before its ports open.

        Two completions publish a fact the pack leaves the integrating service to
        decode, and neither may be admitted on the receipt's own say-so:

        * a ``checkpoint`` publishes the reservation, slot and generation the
          approved edit consumes. Its preserved receipt is decoded here and bound
          to this activation, this run, this revision, this slot, this generation
          and the graph's own approval and edit before either port is committed,
          so ``done`` and ``checkpoint`` never become visible on bytes nothing
          verified. A service that cannot decode them leaves the activation in
          ``HOLD`` instead.
        * a ``verified_edit`` publishes the text the operator authorized. Its
          completion is read back against the token that won its claim: the same
          reservation, slot and generation, a guest-effect witness the service
          decodes into the approved effect, the dispatch it belongs to and the
          approved text, and the approved text as the answer it exposes.
        """
        receipt = commit["receipt"]
        node = {item.get("id"): item for item in self._graph["nodes"]}.get(receipt["node_id"])
        if node is None:
            return
        kind = node_kind(node)
        if kind == "checkpoint":
            if receipt["status"] == "done":
                self._qualified_checkpoint(receipt)
            return
        if kind == "computer-use:verified_edit":
            if receipt["status"] == "done" or receipt["answer"] is not None:
                self._check_edit_completion(receipt)

    def _qualified_checkpoint(self, receipt):
        """Decode one checkpoint's preserved receipt and bind it to its facts."""
        node_id = receipt["node_id"]
        evidence = [item for item in receipt["evidence"]
                    if isinstance(item, dict) and item.get("kind") == "checkpoint"]
        if not evidence:
            raise Refusal("HOLD",
                          "checkpoint %s carries no preserved receipt to qualify" % node_id)
        verifier = require_verifier(self.verifier, "admitting a verified checkpoint")
        claim = self._claim_of(receipt["step_key"], receipt["attempt_id"])
        binding = {
            "run_id": self._run["run_id"],
            "revision_sha256": self._run["revision"]["revision_sha256"],
            "checkpoint_node_id": node_id,
            "node_id": node_id,
            "activation": claim["activation"] if claim is not None else None,
            "step_key": receipt["step_key"],
            "attempt_id": receipt["attempt_id"],
            "evidence_sha256": evidence[0]["sha256"],
        }
        resolved = self._decoded(verifier.checkpoint_preimage, evidence[0], binding,
                                 "the qualified-receipt decoder")
        if resolved is None:
            raise Refusal("HOLD",
                          "the service could not qualify the receipt of checkpoint %s, so its "
                          "ports stay closed" % node_id)
        if check_preimage(resolved):
            # The members that failed the check came out of the decoded receipt,
            # so the reason named here is a fixed one: a member name is a value
            # the payload chooses, and a public diagnostic does not publish it.
            raise Refusal("FORBIDDEN",
                          "the qualified receipt of checkpoint %s is not an approval preimage"
                          % node_id)
        edit = self._edit_node_for(node_id)
        approval = self._approval_node_for(node_id)
        if edit is None or approval is None:
            raise Refusal("FORBIDDEN",
                          "checkpoint %s verifies an effect no approved edit of the pinned graph "
                          "consumes" % node_id)
        expected = {
            "run_id": self._run["run_id"],
            "revision_sha256": self._run["revision"]["revision_sha256"],
            "checkpoint_ref": receipt["checkpoint_ref"],
            "slot_id": receipt["slot_id"],
            "expected_binding_generation": receipt["binding_generation"],
            "approval_node_id": approval,
            "edit_node_id": edit,
            "fixture_ref": self._node_of(edit).get("fixture_ref"),
        }
        for member in ("run_id", "revision_sha256", "checkpoint_ref", "slot_id",
                       "expected_binding_generation", "approval_node_id", "edit_node_id",
                       "fixture_ref"):
            if resolved[member] != expected[member]:
                raise Refusal("FORBIDDEN",
                              "the qualified receipt of checkpoint %s verifies %s %r; the "
                              "activation recorded %r" % (node_id, member, resolved[member],
                                                          expected[member]))

    def _check_edit_completion(self, receipt):
        """Read one edit completion back against the token that won its claim.

        The token names the approved effect, so the completion must describe the
        same reservation, slot and generation, carry a witness the service decodes
        into that effect and the dispatch it belongs to, and answer with the text
        the operator authorized. Anything else is a completion of another effect
        than the one the run was permitted to apply, whether it is observed for the
        first time or replayed.
        """
        token = self._consumed_token(receipt["step_key"])
        if token is None:
            raise Refusal("FORBIDDEN",
                          "the edit completion of %s has no consumed approval: the effect is "
                          "claimed only by the token that wins it" % receipt["step_key"])
        preimage = self._preimages.get(token["effect_sha256"])
        if preimage is None:
            raise Refusal("FORBIDDEN",
                          "the consumed token of %s names effect %s, whose preimage is not "
                          "recorded" % (receipt["step_key"], token["effect_sha256"]))
        for member, carried in (("checkpoint_ref", receipt["checkpoint_ref"]),
                                ("slot_id", receipt["slot_id"]),
                                ("expected_binding_generation", receipt["binding_generation"])):
            if carried != preimage[member]:
                raise Refusal("FORBIDDEN",
                              "the edit completion carries %s %r, the approval reserved %r"
                              % (member, carried, preimage[member]))
        witnesses = [item for item in receipt["evidence"]
                     if isinstance(item, dict) and item.get("kind") == "effect"]
        if not witnesses:
            raise Refusal("FORBIDDEN",
                          "the edit completion carries no effect witness, so no guest effect is "
                          "claimed to have happened")
        self._qualified_witness(receipt, token, preimage, witnesses)
        answer = receipt["answer"]
        if answer is not None:
            try:
                digest = text_sha256(answer["value"])
            except (CanonicalError, KeyError):
                raise Refusal("FORBIDDEN",
                              "the edit answer carries no text to digest") from None
            if digest != preimage["text_sha256"]:
                raise Refusal("FORBIDDEN",
                              "the edit completion answers with text the approval did not "
                              "authorize")

    def _qualified_witness(self, receipt, token, preimage, witnesses):
        """Decode the guest-effect witness and bind it to the effect it proves.

        Q14 admits a ``done`` verified edit "after verified guest effect", and the
        witness payload's format is ABSENT, so the library cannot read those bytes
        itself. What it can do is refuse to call anything else a completion:

        * a digest is not a witness. The canonical approval preimage hashes to the
          approved ``effect_sha256``, so accepting bytes by their digest accepts
          the authorization the operator granted as proof that the effect landed.
          The service decodes the witness and answers with the facts it
          establishes, and every one of them has to be this effect's;
        * the facts are the approved effect, the text it applies, and the dispatch
          the completion claims - the attempt, the reservation, the slot and the
          generation - so a witness of another attempt or another reservation is
          refused instead of credited;
        * a witness the service cannot decode leaves the completion unqualified.
          That is ``HOLD``, not a published ``done``: the record belongs in
          ``reconciliation_required/withheld`` until evidence resolves it.
        """
        verifier = require_verifier(self.verifier, "completing the approved edit")
        claim = self._claim_of(receipt["step_key"], receipt["attempt_id"])
        expected = {
            "effect_sha256": token["effect_sha256"],
            "text_sha256": preimage["text_sha256"],
            "attempt_id": receipt["attempt_id"],
            "checkpoint_ref": receipt["checkpoint_ref"],
            "slot_id": receipt["slot_id"],
            "binding_generation": receipt["binding_generation"],
        }
        for item in witnesses:
            binding = {
                "run_id": self._run["run_id"],
                "revision_sha256": self._run["revision"]["revision_sha256"],
                "node_id": receipt["node_id"],
                "step_key": receipt["step_key"],
                "attempt_id": receipt["attempt_id"],
                "activation": claim["activation"] if claim is not None else None,
                "evidence_sha256": item["sha256"] if isinstance(item.get("sha256"), str) else None,
                "checkpoint_ref": receipt["checkpoint_ref"],
                "slot_id": receipt["slot_id"],
                "binding_generation": receipt["binding_generation"],
            }
            statement = self._decoded(verifier.effect_witness, item, binding,
                                      "the guest-effect witness decoder")
            if statement is None:
                continue
            if check_witness(statement):
                # A statement is a decoded payload: its members are values the
                # evidence chooses, so the refusal names none of them.
                raise Refusal("FORBIDDEN",
                              "the decoded guest-effect witness is not the closed statement Q14 "
                              "requires")
            for member in EFFECT_WITNESS_FIELDS:
                if statement[member] != expected[member]:
                    raise Refusal("FORBIDDEN",
                                  "the guest-effect witness establishes %s %r; the consumed "
                                  "approval and its completion name %r"
                                  % (member, statement[member], expected[member]))
            return
        raise Refusal("HOLD",
                      "the service could not qualify any effect witness of %s, so the completion "
                      "is not a done edit: record reconciliation_required/withheld until evidence "
                      "resolves it" % receipt["step_key"])

    def _consumed_token(self, step_key):
        """The consumed token whose claim carries one step key, or ``None``."""
        for token in self._authorizations.values():
            if token["state"] == "consumed" and token["step_key"] == step_key:
                return token
        return None

    def _node_of(self, node_id):
        for node in self._graph["nodes"]:
            if node.get("id") == node_id:
                return node
        return {}

    def _edit_node_for(self, checkpoint_node_id):
        """The verified edit whose ``checkpoint`` port consumes this checkpoint."""
        for edge in self._graph["edges"]:
            target_id, port = split_port(edge["to"])
            if port == "checkpoint" and split_port(edge["from"])[0] == checkpoint_node_id:
                return target_id
        return None

    def _prior_observation(self, receipt):
        """The observation this commit advances, or ``None`` for a fresh chain.

        An attempt advances only its own chain. Once the recorded attempt is
        determined never to have entered the sender, its key is free: the next
        attempt opens a new chain with its own registration, and the replaced
        attempt's records stay in the journal as the evidence that it failed.
        """
        previous = self._latest.get(receipt["step_key"])
        if previous is None:
            return None
        prior_attempt = previous["commit"]["receipt"]["attempt_id"]
        if (receipt["step_key"], prior_attempt) in self._determinations:
            return None
        return previous

    def _advance(self, earlier, commit):
        """The transition one commit makes, or the refusal that forbids it."""
        receipt = commit["receipt"]
        if earlier is None:
            problems = receipt_advance_problems(None, receipt)
            if problems:
                code, detail = problems[0]
                raise Refusal("REQUEST_ID_CONFLICT",
                              "the first observation of %s is not its registration: %s: %s"
                              % (receipt["step_key"], code, detail))
            if receipt["delivery"] == "delivered":
                raise Refusal("REQUEST_ID_CONFLICT",
                              "a delivered receipt names the acknowledgements of the destinations "
                              "its pending observation recorded")
            return
        problems = list(receipt_advance_problems(earlier["receipt"], receipt))
        acknowledged = self._acknowledged(commit["receipt"]["step_key"])
        problems.extend(commit_successor_problems(earlier, commit, acknowledged))
        problems.extend(self._delivery_succession(earlier, commit))
        if problems:
            code, detail = problems[0]
            raise Refusal("REQUEST_ID_CONFLICT",
                          "attempt %s of %s is committed with another payload: %s: %s"
                          % (receipt["attempt_id"], receipt["step_key"], code, detail))

    def _acknowledged(self, producer_step_key):
        """The committed destinations of one producer that carry an insertion."""
        return {tuple(sorted(record["destination"].items()))
                for (key, _), record in self._acknowledgements.items()
                if key == producer_step_key}

    def _delivery_succession(self, earlier, commit):
        """A delivery advances only from a pending observation it can account for.

        This is the second read of the same rule, at the point where the
        *succession* rather than the commit is what is wrong: a receipt that
        reports ``delivered`` over an observation that never recorded a pending
        destination names acknowledgements nothing recorded. Counted insertions
        are the commit's own check (``records.commit_successor_problems``): by the
        time a receipt can report ``delivered`` it carries no destination, so the
        destinations it leaves behind are read there and only the existence of a
        pending observation is readable here.
        """
        receipt = commit["receipt"]
        if receipt["delivery"] != "delivered":
            return []
        if earlier["receipt"]["delivery"] != "pending":
            return [("delivered-unproven",
                     "a delivered receipt names the acknowledgements of the destinations its "
                     "pending observation recorded")]
        return []

    def _check_acknowledgement(self, payload):
        """Bind one acknowledgement to the producer's committed destination."""
        producer = payload["producer_step_key"]
        entries = self._commits_by_key.get(producer)
        if not entries:
            raise Refusal("FORBIDDEN",
                          "the acknowledged destination belongs to a producer with no commit")
        entry = entries[-1]
        receipt = entry["commit"]["receipt"]
        if payload["producer_attempt_id"] != receipt["attempt_id"]:
            raise Refusal("FORBIDDEN",
                          "the acknowledgement names attempt %r, the producer committed %r"
                          % (payload["producer_attempt_id"], receipt["attempt_id"]))
        destination = payload["destination"]
        key = (producer, _destination_key(destination))
        if key in self._acknowledgements:
            raise Refusal("FORBIDDEN", "the destination is already acknowledged")
        if _destination_key(destination) not in {_destination_key(item)
                                                 for item in entry["commit"]["deliveries"]}:
            raise Refusal("FORBIDDEN",
                          "the acknowledgement settles a destination the producer did not commit")
        if receipt["delivery"] != "pending":
            raise Refusal("FORBIDDEN",
                          "the producer reports %s; only a pending destination is acknowledged"
                          % receipt["delivery"])
        if "destination_step_key" in destination:
            nodes = {node.get("id"): node for node in self._graph["nodes"]}
            target_id, _ = split_port(destination["destination_port"])
            if target_id not in nodes:
                raise Refusal("FORBIDDEN", "the acknowledged destination names no node")
            expected = derive_step_key(self._run["run_id"], target_id, payload["activation"])
            if destination["destination_step_key"] != expected:
                raise Refusal("FORBIDDEN",
                              "the acknowledgement does not carry the step key of the destination "
                              "activation it names")
        else:
            published = destination["output_node_id"]
            expected = derive_step_key(self._run["run_id"], published, payload["activation"])
            if producer != expected:
                raise Refusal("FORBIDDEN",
                              "the publication acknowledgement does not belong to the output "
                              "activation it names")

    def _check_determination(self, payload):
        """Only authoritative non-entry evidence reopens a fenced effect key."""
        key = payload["step_key"]
        claims = [item for item in self._claims.get(key, [])
                  if item["attempt_id"] == payload["attempt_id"]]
        if not claims:
            raise Refusal("FORBIDDEN",
                          "the determination names an attempt that was never claimed")
        claim = claims[0]
        if claim["node_id"] != payload["node_id"] or claim["activation"] != payload["activation"]:
            raise Refusal("FORBIDDEN", "the determination names another activation")
        if key != derive_step_key(self._run["run_id"], claim["node_id"], claim["activation"]):
            raise Refusal("FORBIDDEN", "the determination does not carry the key of its own triple")
        if (key, payload["attempt_id"]) in self._determinations:
            raise Refusal("FORBIDDEN", "the attempt is already determined")
        if self.entry_reading(key, payload["attempt_id"]) == ENTERED:
            raise Refusal("FORBIDDEN",
                          "attempt %s retained evidence that places it in the sender, so no "
                          "record may determine that it did not" % payload["attempt_id"])
        self._verified_nonentry(payload, claim)

    def entry_reading(self, step_key, attempt_id):
        """Read all available entry proof without publishing a new decision."""
        if not is_digest(step_key) or (attempt_id is not None and not is_id(attempt_id)):
            raise Refusal("FORBIDDEN", "an entry reading names a step key and an attempt")
        with self.mutex:
            key = (step_key, attempt_id)
            stored = _stronger_entry(self._entry.get(key), self._legacy_entry.get(key))
            entry = self._by_attempt.get(key)
            if stored == ENTERED or entry is None:
                return stored
            validating = self._validating
            self._validating = True
            try:
                return _stronger_entry(stored, self._entry_verdict(entry["commit"]["receipt"]))
            finally:
                self._validating = validating

    def _check_entry_qualification(self, body):
        if set(body) != {"kind"} | ENTRY_QUALIFICATION_FIELDS:
            raise Refusal("FORBIDDEN", "an entry qualification names one retained evidence digest")
        step_key, attempt_id = body["step_key"], body["attempt_id"]
        if not is_digest(step_key) or not is_id(attempt_id) or not is_digest(body["evidence_sha256"]):
            raise Refusal("FORBIDDEN", "entry qualification requires a step key, attempt and digest")
        self._check_step_key_members(body["node_id"], body["activation"])
        claims = self._claims.get(step_key, ())
        if (not claims or claims[-1]["attempt_id"] != attempt_id
                or claims[-1]["node_id"] != body["node_id"]
                or claims[-1]["activation"] != body["activation"]):
            raise Refusal("FORBIDDEN", "entry qualification does not name the current activation")
        key = (step_key, attempt_id)
        if key in self._determinations or self._entry.get(key) == NEVER_ENTERED:
            raise Refusal("FORBIDDEN", "the attempt already carries a contrary entry decision")
        if key in self._entry_qualifications:
            raise Refusal("FORBIDDEN", "the attempt already carries an entry qualification")
        entry = self._by_attempt.get(key)
        if entry is None:
            raise Refusal("FORBIDDEN", "entry qualification requires a committed receipt")
        receipt = entry["commit"]["receipt"]
        evidence = next((item for item in receipt["evidence"]
                         if item["sha256"] == body["evidence_sha256"]
                         and item["kind"] in EXECUTOR_EVIDENCE), None)
        if evidence is None:
            raise Refusal("FORBIDDEN", "entry qualification requires retained executor evidence")
        # The writer qualifies these exact bytes under the append lock. Replay
        # adopts the recorded decision after checking its claim and evidence.
        if self._replaying:
            return
        require_verifier(self.verifier, "qualifying a retained entry decision")
        decoded = self._retained_verdict(receipt, evidence)
        if decoded == NEVER_ENTERED:
            raise Refusal("FORBIDDEN", "the retained evidence proves non-entry")
        if decoded != ENTERED:
            raise Refusal("HOLD", "the service could not qualify the retained entry evidence")

    def _verified_nonentry(self, payload, claim):
        """The service's authoritative answer that this attempt never entered.

        What the attempt retained was already read (`_entry_verdict`): evidence
        that proves entry refuses the determination outright, and an item that
        proves nothing cannot settle it either. So the question is decided by the
        bytes the determination carries. The service decodes them, the library
        binds them to this run, node, activation and attempt, and only a verified
        ``never entered`` reopens the key. A decoder that guessed would turn an
        executor record that reads ``entered and applied`` into a licence to
        dispatch again.
        """
        verifier = require_verifier(self.verifier,
                                    "recording that an attempt never entered the sender")
        evidence = payload["evidence"]
        binding = {
            "run_id": self._run["run_id"],
            "revision_sha256": self._run["revision"]["revision_sha256"],
            "node_id": payload["node_id"],
            "activation": payload["activation"],
            "step_key": payload["step_key"],
            "attempt_id": payload["attempt_id"],
            "evidence_sha256": evidence["sha256"],
        }
        verdict = self._decoded(verifier.never_entered, evidence, binding,
                                "the non-entry decoder")
        if verdict is None:
            raise Refusal("HOLD",
                          "the service could not verify that attempt %s never entered the sender"
                          % payload["attempt_id"])
        if verdict is not True:
            raise Refusal("FORBIDDEN",
                          "the authoritative evidence shows attempt %s reached the sender, so its "
                          "effect key stays applied" % payload["attempt_id"])

    def _preimage_digest(self, preimage):
        return effect_sha256(preimage)

    def run_record(self):
        """The ``Run`` the journal's own records establish, for record checks.

        It is the same record the fold publishes, from the same predicate: a
        reader that answered this question with its own copy of the rule would
        publish a flag the fold contradicts on the same durable bytes, and a
        commit would be checked against a run no caller can ever be shown.
        """
        with self.mutex:
            # Read the live entries rather than `observations()`: this runs once
            # per commit under the writer lock, only reads, and copying every
            # observation it looks at would make replay quadratic in the journal.
            receipts = [entry["commit"]["receipt"] for entry in self._active_observations()]
            return {
                "run_id": self._run["run_id"],
                "revision": detached(self._run["revision"]),
                "state": "running",
                "reconciliation_required": reconciliation_flag(
                    self._unresolved, self._unbound, receipts, self._entry),
                "approvals": [],
                "outputs": {},
            }

    def _apply(self, body, record, derived=None):
        kind = body["kind"]
        if kind == "run":
            self._run = {"run_id": body["run_id"], "revision": detached(body["revision"])}
            self._graph = detached(body["graph"])
            self._inputs = detached(body["inputs"])
            self._assets = detached(body["assets"])
            return
        if kind == "recovery":
            return
        if kind == "preimage":
            self._preimages[self._preimage_digest(body["preimage"])] = detached(body["preimage"])
            return
        if kind == "binding":
            self._bindings[body["binding"]["approval_id"]] = detached(body["binding"])
            self._unbound.pop(body["binding"]["approval_id"], None)
            return
        if kind == "claim":
            self._apply_claim(body, record)
            return
        if kind == "commit":
            commit = body["commit"]
            receipt = commit["receipt"]
            entry = {"commit": detached(commit), "seq": record["seq"]}
            self._by_attempt[(receipt["step_key"], receipt["attempt_id"])] = entry
            self._latest[receipt["step_key"]] = entry
            self._commits_by_key.setdefault(receipt["step_key"], []).append(entry)
            self._commits.append(entry)
            key = (receipt["step_key"], receipt["attempt_id"])
            if "entry" not in body:
                self._legacy_entry[key] = _stronger_entry(self._legacy_entry.get(key), derived)
                derived = self._label_entry(receipt)
            self._entry[key] = _stronger_entry(self._entry.get(key), derived)
            attempt = receipt["attempt_id"]
            if attempt is not None:
                if receipt["status"] in ("running", "reconciliation_required"):
                    self._unresolved[receipt["step_key"]] = attempt
                elif self._unresolved.get(receipt["step_key"]) == attempt:
                    self._unresolved.pop(receipt["step_key"], None)
            return
        if kind == "acknowledgement":
            destination = body["destination"]
            self._acknowledgements[(body["producer_step_key"], _destination_key(destination))] = {
                "producer_step_key": body["producer_step_key"],
                "producer_attempt_id": body["producer_attempt_id"],
                "destination": detached(destination),
                "activation": body["activation"],
                "evidence": detached(body["evidence"]),
                "seq": record["seq"],
            }
            return
        if kind == "determination":
            self._determinations[(body["step_key"], body["attempt_id"])] = {
                "step_key": body["step_key"],
                "node_id": body["node_id"],
                "activation": body["activation"],
                "attempt_id": body["attempt_id"],
                "evidence": detached(body["evidence"]),
                "seq": record["seq"],
            }
            if self._unresolved.get(body["step_key"]) == body["attempt_id"]:
                self._unresolved.pop(body["step_key"], None)
            return
        if kind == "entry_qualification":
            key = (body["step_key"], body["attempt_id"])
            self._entry_qualifications[key] = record["seq"]
            self._entry[key] = ENTERED
            return
        if kind == "authorization":
            authorization = body["authorization"]
            self._authorizations[authorization["approval_id"]] = dict(
                detached(authorization), seq=record["seq"])
            self._effect_tokens.setdefault(authorization["effect_sha256"],
                                           authorization["approval_id"])
            if authorization["approval_id"] not in self._bindings:
                self._unbound.setdefault(authorization["approval_id"], None)
            return
        if kind == "consumption":
            self._apply_claim(body["claim"], record)
            authorization = body["authorization"]
            self._authorizations[authorization["approval_id"]] = dict(
                detached(authorization), seq=record["seq"])
            self._effect_tokens.setdefault(authorization["effect_sha256"],
                                           authorization["approval_id"])
            self._effect_activations[authorization["effect_sha256"]] = body["claim"]["step_key"]
            if authorization["approval_id"] not in self._bindings:
                self._unbound[authorization["approval_id"]] = body["claim"]["step_key"]

    def _apply_claim(self, body, record):
        claim = {name: body[name] for name in
                 ("run_id", "node_id", "activation", "step_key", "attempt_id")}
        claim["seq"] = record["seq"]
        self._claims.setdefault(body["step_key"], []).append(claim)
        self._attempt_keys.setdefault(body["attempt_id"], set()).add(body["step_key"])
        self._unresolved[body["step_key"]] = body["attempt_id"]

    def _check_attempt_owner(self, step_key, attempt_id):
        """Refuse an attempt id that already names another effect key.

        One attempt id names one dispatch, so a live claim under a second key is
        refused before it is recorded. A history written before that rule may
        already carry the same id under two keys, and replay order cannot decide
        which of them is the dispatch: every key is refused - the recorded ones and
        a third alike - because a successful answer for any would hand off a
        dispatch the id cannot be shown to belong to. The recorded claims stay
        readable through ``claim_record``, and only the determination the service
        verifies for one of them reopens that key.
        """
        owner = self._attempt_keys.get(attempt_id)
        if not owner or owner == {step_key}:
            return
        if len(owner) > 1:
            raise Refusal("FORBIDDEN",
                          "attempt %s is recorded under %d effect keys of this history, so it "
                          "cannot be read as the dispatch of either; the recorded claims stay "
                          "readable through claim_record, and a key one of them fences reopens "
                          "only through the determination the service verifies for that attempt"
                          % (attempt_id, len(owner)))
        raise Refusal("FORBIDDEN",
                      "attempt %s is already the dispatch of step key %s; one attempt id "
                      "names one dispatch, so it may not claim another key"
                      % (attempt_id, sorted(owner)[0]))

    def _check_step_key_members(self, node_id, activation):
        """Type the two members a step key is derived from.

        ``derive_step_key`` raises ``CanonicalError`` - a ``ValueError`` this
        module publishes under no code at all - for a node that is not an Id or an
        activation that is not a non-negative integer. A caller that catches
        ``Refusal``, the only error these calls document, would meet a host error
        instead of the refusal the record earns, so both members are typed here
        before the key is derived.
        """
        if not is_id(node_id):
            # The supplied value is never repeated: it may be anything at all.
            raise Refusal("FORBIDDEN", "a step key names a node by an Id")
        if type(activation) is not int or activation < 0:
            raise Refusal("FORBIDDEN", "a step key names a non-negative activation")

    # -- public reads --------------------------------------------------

    @property
    def records(self):
        """The framed records this journal holds, as detached copies."""
        with self.mutex:
            return [detached(record) for record in self._records]

    @property
    def run(self):
        with self.mutex:
            return detached(self._run) if self._run is not None else None

    @property
    def graph(self):
        with self.mutex:
            return detached(self._graph) if self._graph is not None else None

    @property
    def inputs(self):
        with self.mutex:
            return detached(self._inputs)

    @property
    def assets(self):
        with self.mutex:
            return detached(self._assets)

    @property
    def claims(self):
        """The durable claims, keyed by step key, as owned copies."""
        with self.mutex:
            return {key: [detached(claim) for claim in value]
                    for key, value in self._claims.items()}

    @property
    def preimages(self):
        """The recorded preimages, keyed by their effect digest, as copies."""
        with self.mutex:
            return {key: detached(value) for key, value in self._preimages.items()}

    @property
    def authorizations(self):
        """The single-use tokens, keyed by approval, as copies.

        The live map is what enforces ``consumed`` exactly once; handing it out
        would let a caller change a token's state and consume it twice.
        """
        with self.mutex:
            return {key: detached(value) for key, value in self._authorizations.items()}

    @property
    def bindings(self):
        """The activation each approval is bound to, keyed by approval, as copies."""
        with self.mutex:
            return {key: detached(value) for key, value in self._bindings.items()}

    @property
    def acknowledgements(self):
        with self.mutex:
            return {key: detached(value) for key, value in self._acknowledgements.items()}

    @property
    def determinations(self):
        with self.mutex:
            return {key: detached(value) for key, value in self._determinations.items()}

    @property
    def unresolved(self):
        with self.mutex:
            return dict(self._unresolved)

    @property
    def latest(self):
        with self.mutex:
            return {key: detached(value) for key, value in self._latest.items()}

    @property
    def commits_by_key(self):
        with self.mutex:
            return {key: [detached(entry) for entry in value]
                    for key, value in self._commits_by_key.items()}

    @property
    def by_attempt(self):
        with self.mutex:
            return {key: detached(value) for key, value in self._by_attempt.items()}

    def observations(self):
        """The latest committed observation of each activation, in chain order.

        A receipt may advance a status and a delivery, so one activation can own
        several commits; a fold reads the last one, while the earlier observations
        stay in the journal as the evidence that they happened. An attempt the
        service determined never to have entered the sender is superseded: its
        records remain as the audit of what failed, and the fold reads the attempt
        that replaced it, because nothing is terminal merely because a replaced
        attempt said so.
        """
        with self.mutex:
            return [detached(entry) for entry in self._active_observations()]

    def _active_observations(self):
        return sorted((entry for entry in self._latest.values()
                       if (entry["commit"]["receipt"]["step_key"],
                           entry["commit"]["receipt"]["attempt_id"])
                       not in self._determinations),
                      key=lambda item: item["seq"])

    def snapshot(self):
        """Every derived member a fold reads, detached and taken under one lock.

        A fold that read each map separately could see a token consumed between
        two of its reads and derive an answer no single state ever held. One
        acquisition, one set of copies: the fold and the plan always describe one
        durable state.
        """
        with self.mutex:
            view = Snapshot()
            view.records = [detached(record) for record in self._records]
            view.run = detached(self._run) if self._run is not None else None
            view.graph = detached(self._graph) if self._graph is not None else None
            view.inputs = detached(self._inputs)
            view.assets = detached(self._assets)
            view.observations = [detached(entry) for entry in self._active_observations()]
            view.claims = {key: [detached(claim) for claim in value]
                           for key, value in self._claims.items()}
            view.determinations = {key: detached(value)
                                   for key, value in self._determinations.items()}
            view.preimages = {key: detached(value) for key, value in self._preimages.items()}
            view.bindings = {key: detached(value) for key, value in self._bindings.items()}
            view.acknowledgements = {key: detached(value)
                                     for key, value in self._acknowledgements.items()}
            view.authorizations = {key: detached(value)
                                   for key, value in self._authorizations.items()}
            view.by_attempt = {key: detached(value) for key, value in self._by_attempt.items()}
            view.commits_by_key = {key: [detached(entry) for entry in value]
                                   for key, value in self._commits_by_key.items()}
            view.unresolved = dict(self._unresolved)
            view.unbound = dict(self._unbound)
            view.latest = {key: detached(value) for key, value in self._latest.items()}
            view.entry_verdicts = dict(self._entry)
            view.legacy_entries = frozenset(self._legacy_entry)
            return view

    # -- writing -------------------------------------------------------

    def _writable(self, *, recovering=False):
        if self.closed or self.poisoned:
            raise Refusal("FORBIDDEN", "the run journal is closed or poisoned")
        if self.torn is not None and not recovering:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "the journal carries a torn tail of %d bytes; adopt the committed prefix "
                          "with recover() before appending" % self.torn["bytes"])
        if self.pending_recovery is not None and not recovering:
            raise Refusal("UNCERTAIN_OUTCOME",
                          "a recovery audit of %d dropped byte(s) is outstanding; complete it with "
                          "recover() before appending" % self.pending_recovery["dropped_bytes"])

    def _append(self, body, *, recovering=False):
        """Frame, fsync and admit one body; the caller gets a detached record.

        The body is taken into the journal's own canonical form *before* the
        frame is written, so every fallible step of taking ownership - the
        canonical form, the record bound, the derived state - happens on the
        caller's side of the durable write. A copy taken after the fsync could
        fail on a record that is already published, which would leave a journal
        no later reader can adopt.

        The returned record is a copy for the same reason: the frame this handle
        keeps is what replay and every later fold read, so a caller that edited
        the object it was handed could invalidate the chain it published.
        """
        with self.mutex:
            self._writable(recovering=recovering)
            try:
                body = detached(body, limit=MAX_RECORD_BYTES)
            except CanonicalError as exc:
                raise Refusal("FORBIDDEN",
                              "the record has no canonical form within its %d byte bound: %s"
                              % (MAX_RECORD_BYTES, exc)) from None
            derived = self._validate(body)
            if body.get("kind") == "commit":
                # The decision this record was admitted on travels with the
                # record, taken before the frame exists so it is part of the
                # digest: a reader that re-derived it from its own decoder
                # answered the same head with another run.
                receipt = body["commit"]["receipt"]
                key = (receipt["step_key"], receipt["attempt_id"])
                derived = _stronger_entry(self._entry.get(key), derived)
                body["entry"] = derived
            record = {"seq": len(self._records) + 1, "prev": self.head, "body": body}
            record["sha256"] = frame_digest(record["seq"], record["prev"], record["body"])
            try:
                raw = _encode(record)
            except CanonicalError as exc:
                raise Refusal("FORBIDDEN", "the record has no canonical form: %s" % exc) from None
            if len(raw) > MAX_RECORD_BYTES:
                raise Refusal("FORBIDDEN", "the record is %d bytes, over the %d byte bound"
                              % (len(raw), MAX_RECORD_BYTES))
            frame = raw + b"\n"
            size = os.fstat(self.fd).st_size
            # Ordinary records leave the recovery reserve free; the recovery
            # audit itself is what the reserve is held for, so it may use it.
            bound = MAX_JOURNAL_BYTES if recovering else MAX_JOURNAL_BYTES - RECOVERY_RESERVE_BYTES
            if size + len(frame) > bound:
                raise Refusal("FORBIDDEN",
                              "the journal would pass its %d byte bound, leaving no room for a "
                              "recovery audit" % MAX_JOURNAL_BYTES)
            try:
                _write_all(self.fd, frame)
                os.fsync(self.fd)
                os.fsync(self.dirfd)
                self._apply(body, record, derived)
                self._records.append(record)
                self.head = record["sha256"]
            except BaseException:
                self.poisoned = True
                raise
            return detached(record)

    def open_run(self, run_id, graph, inputs):
        """Pin the revision, the canonical graph, the inputs and the asset pins.

        The pin is taken over a copy: the revision, the assets and the frame must
        all describe the one graph the journal keeps, not the object the caller
        still holds and may change while the record is being made.
        """
        with self.mutex:
            if not is_id(run_id):
                raise Refusal("FORBIDDEN", "a run is named by an Id")
            try:
                owned = detached(graph, limit=MAX_RECORD_BYTES)
            except CanonicalError as exc:
                raise Refusal("FORBIDDEN", "the graph has no canonical form: %s" % exc) from None
            pinned = pin_revision(owned)
            # The declared key set and the type of every supplied value are decided
            # before the record is taken into its canonical form. An undeclared key
            # can hold anything at all, and a serializer diagnostic would publish
            # the path or the value of a private input; refusing on the key set
            # first means the canonical form only ever sees declared, typed values.
            check_start_inputs(owned, inputs)
            return self._append({"kind": "run", "run_id": run_id, "graph": owned,
                                 "revision": pinned, "inputs": inputs,
                                 "assets": _assets(owned)})

    def append_preimage(self, preimage):
        return self._append({"kind": "preimage", "preimage": preimage})

    def append_binding(self, approval_id, effect_sha256, activation):
        """Record the activation the service fixed for one approval, before it grants it.

        Q3 binds consumption to "the unique approval and edit activations" and puts
        the checkpoint reservation in front of the approval. The activation number
        is the service's choice; the journal's part is to make that choice durable
        before the token exists, so the claim a consumption wins can be checked
        against it instead of defining it.
        """
        with self.mutex:
            if self._run is None:
                raise Refusal("FORBIDDEN", "a binding is recorded after the run is pinned")
            if not is_id(approval_id):
                raise Refusal("FORBIDDEN", "an approval is named by an Id")
            if not is_digest(effect_sha256):
                raise Refusal("FORBIDDEN", "a binding names the approved effect digest")
            if type(activation) is not int or activation < 0:
                raise Refusal("FORBIDDEN", "a binding names a non-negative activation")
            preimage = self._preimages.get(effect_sha256)
            if preimage is None:
                raise Refusal("NOT_FOUND",
                              "effect %s has no recorded preimage, so no activation can bind it"
                              % (effect_sha256,))
            binding = {
                "activation": activation,
                "approval_id": approval_id,
                "checkpoint_ref": preimage["checkpoint_ref"],
                "effect_sha256": effect_sha256,
                "expected_binding_generation": preimage["expected_binding_generation"],
                "node_id": preimage["edit_node_id"],
                "slot_id": preimage["slot_id"],
                "step_key": derive_step_key(self._run["run_id"], preimage["edit_node_id"],
                                            activation),
            }
            return self._append({"kind": "binding", "binding": binding})

    def append_claim(self, node_id, activation, attempt_id):
        """Claim the effect key of one activation before any handoff.

        A claim that is already durable is answered as the record it is, but only
        while it is *the* attempt this key is fenced by. Once a later attempt has
        claimed the same key - which only a verified non-entry makes possible - the
        earlier attempt is history, and a caller that reads its old success as
        permission to continue would hand off the attempt the run replaced. That
        read is ``claim_record``; this call is the dispatch decision and refuses.
        """
        with self.mutex:
            if self._run is None:
                raise Refusal("FORBIDDEN", "a claim is recorded after the run is pinned")
            if not is_id(attempt_id):
                raise Refusal("FORBIDDEN", "an attempt is named by an Id")
            self._check_step_key_members(node_id, activation)
            key = derive_step_key(self._run["run_id"], node_id, activation)
            self._check_attempt_owner(key, attempt_id)
            approval_id = self._unbound_approval(key)
            if approval_id is not None:
                # A replayed history may record a token the service never bound.
                # Its claim is durable and stays readable, but which activation
                # the approved effect was granted for is established by nothing in
                # the journal, so neither the recorded claim nor a replacement may
                # come back as a dispatch decision: the answer to both is the
                # binding the service owes (`append_binding`) or the verified
                # completion of the attempt the token already claimed.
                raise Refusal("HOLD",
                              "approval %s has no bound edit activation, so no attempt of step "
                              "key %s may be dispatched; record its binding, or the completion "
                              "the service verified for the claim it already won"
                              % (approval_id, key))
            known = [claim for claim in self._claims.get(key, [])
                     if claim["attempt_id"] == attempt_id]
            if known:
                latest = self._claims[key][-1]
                if latest["attempt_id"] != attempt_id:
                    raise Refusal("FORBIDDEN",
                                  "attempt %s of %s was superseded by attempt %s; reconcile the "
                                  "key before any handoff, and read the replaced attempt with "
                                  "claim_record rather than dispatching it again"
                                  % (attempt_id, key, latest["attempt_id"]))
                if (key, attempt_id) in self._determinations:
                    raise Refusal("FORBIDDEN",
                                  "attempt %s of %s was determined never to have entered the "
                                  "sender, so it is not dispatched again; claim a new attempt "
                                  "under the same key" % (attempt_id, key))
                observation = self._by_attempt.get((key, attempt_id))
                if observation is not None:
                    status = observation["commit"]["receipt"]["status"]
                    if status in ("done", "stopped", "skipped") or (
                            status == "failed" and self._entry.get((key, attempt_id)) == ENTERED):
                        raise Refusal("FORBIDDEN",
                                      "the attempt is settled; read its original claim with "
                                      "claim_record and do not dispatch it again")
                    if status in ("failed", "reconciliation_required"):
                        raise Refusal("HOLD", "reconcile the observed attempt before any handoff")
                return {"record": detached(self._records[known[0]["seq"] - 1]),
                        "appended": False}
            body = {"kind": "claim", "run_id": self._run["run_id"], "node_id": node_id,
                    "activation": activation, "step_key": key, "attempt_id": attempt_id}
            return {"record": self._append(body), "appended": True}

    def _unbound_approval(self, step_key):
        """The unbound approval that fences one effect key, or ``None``.

        The same rule the fold publishes (`projection.unbound_keys`): an approval
        whose recorded claim names this key stays fenced until the service's
        binding, or a verified ``done`` receipt of that claim, establishes it.
        """
        if not self._unbound:
            # The common case: nothing is waiting for a binding, so no receipt is
            # read at all. This runs on every claim, and a scan of the journal's
            # observations before answering "nothing to fence" is work the answer
            # does not need.
            return None
        receipts = [entry["commit"]["receipt"] for entry in self._active_observations()]
        if step_key not in unbound_keys(self._unbound, receipts):
            return None
        for approval_id, fenced in self._unbound.items():
            if fenced == step_key:
                return approval_id
        return None

    def claim_record(self, node_id, activation, attempt_id):
        """One recorded claim, as a read: it grants no dispatch and no continuation.

        An audit, a replay and a reconciliation all need to look at the attempt the
        run replaced. None of them may act on it, so the read that answers them is
        separate from ``append_claim``, whose answer is a dispatch decision.
        """
        with self.mutex:
            if self._run is None:
                raise Refusal("FORBIDDEN", "a claim is read after the run is pinned")
            self._check_step_key_members(node_id, activation)
            key = derive_step_key(self._run["run_id"], node_id, activation)
            for claim in self._claims.get(key, []):
                if claim["attempt_id"] == attempt_id:
                    return detached(self._records[claim["seq"] - 1])
            return None

    def append_commit(self, commit):
        """Commit one activation; the same commit replayed is a no-op.

        A later observation of the same attempt is not a second commit: the
        receipt may advance a status along the table, keep its claim and append
        evidence, and the journal refuses every other difference.
        """
        with self.mutex:
            if not isinstance(commit, dict) or not isinstance(commit.get("receipt"), dict):
                raise Refusal("FORBIDDEN", "a commit carries a receipt")
            receipt = commit["receipt"]
            # The replay lookup only runs on members that are the shape they are
            # used as: a JSON array in `step_key` is not a dictionary key, and
            # indexing it would raise a TypeError instead of the typed refusal
            # the record itself earns.
            key, attempt = receipt.get("step_key"), receipt.get("attempt_id")
            if is_digest(key) and (attempt is None or is_id(attempt)):
                known = self._by_attempt.get((key, attempt))
                latest = self._latest.get(key)
                if known is not None and latest is not None and latest["seq"] == known["seq"] \
                        and _same_payload(known["commit"], commit):
                    # The same payload is a replay only while it is still the
                    # newest observation of its chain. Once a determination
                    # replaced the attempt, an identical registration is the
                    # first record of the new chain and is appended as one.
                    return {"record": detached(self._records[known["seq"] - 1]),
                            "appended": False}
            return {"record": self._append({"kind": "commit", "commit": commit}),
                    "appended": True}

    def append_acknowledgement(self, producer_step_key, producer_attempt_id, destination,
                               activation, evidence):
        """Acknowledge one committed destination with its durable insertion."""
        with self.mutex:
            record = self._append({"kind": "acknowledgement",
                                   "producer_step_key": producer_step_key,
                                   "producer_attempt_id": producer_attempt_id,
                                   "destination": destination, "activation": activation,
                                   "evidence": evidence})
            return {"record": record, "appended": True}

    def append_determination(self, step_key, node_id, activation, attempt_id, evidence):
        """Persist the authoritative statement that an attempt never entered."""
        with self.mutex:
            record = self._append({"kind": "determination", "step_key": step_key,
                                   "node_id": node_id, "activation": activation,
                                   "attempt_id": attempt_id, "evidence": evidence})
            return {"record": record, "appended": True}

    def append_entry_qualification(self, step_key, node_id, activation, attempt_id, evidence_sha256):
        """Persist proof of entry using bytes already retained by the attempt."""
        body = {"kind": "entry_qualification", "step_key": step_key, "node_id": node_id,
                "activation": activation, "attempt_id": attempt_id,
                "evidence_sha256": evidence_sha256}
        with self.mutex:
            self._fenced()
            self._check_step_key_members(node_id, activation)
            if is_digest(step_key) and is_id(attempt_id):
                seq = self._entry_qualifications.get((step_key, attempt_id))
                if seq is not None and self._records[seq - 1]["body"] == body:
                    return {"record": detached(self._records[seq - 1]), "appended": False}
            return {"record": self._append(body), "appended": True}

    def append_authorization(self, authorization):
        """Record one token transition that is not a consumption."""
        with self.mutex:
            return self._append({"kind": "authorization", "authorization": authorization})

    def append_consumption(self, approval_id, node_id, activation, attempt_id):
        """Consume the approval and claim the approved edit, in one record."""
        with self.mutex:
            token = self._authorizations.get(approval_id)
            if token is None:
                raise Refusal("NOT_FOUND", "approval %s is not recorded in this run"
                              % (approval_id,))
            # The attempt id is the one member this call indexes derived state by,
            # so it is typed before any lookup: a member of the wrong type is a
            # refusal about the record, never a host error out of the map.
            if not is_id(attempt_id):
                raise Refusal("FORBIDDEN", "a consumed token carries the claim it won")
            self._check_step_key_members(node_id, activation)
            key = derive_step_key(self._run["run_id"], node_id, activation)
            self._check_attempt_owner(key, attempt_id)
            authorization = {"run_id": token["run_id"], "approval_id": approval_id,
                             "effect_sha256": token["effect_sha256"], "state": "consumed",
                             "step_key": key, "attempt_id": attempt_id}
            claim = {"run_id": self._run["run_id"], "node_id": node_id,
                     "activation": activation, "step_key": key, "attempt_id": attempt_id}
            record = self._append({"kind": "consumption", "authorization": authorization,
                                   "claim": claim})
            return {"record": record, "appended": True}

    def recover(self):
        """Adopt the committed prefix and record what was dropped.

        Only a torn tail is recoverable: it is the one state a crash at the write
        boundary produces, and the record it truncated was never acknowledged.
        The intent is fsynced before the truncation, the truncation is fsynced
        before the audit is appended, and the audit is fsynced before the intent
        is removed, so a crash at any point leaves either the torn tail or the
        outstanding audit to complete - never neither.

        A journal whose *first* record was torn is refused instead: the run was
        never pinned, so there is no run to audit the truncation into, and the
        directory is discarded rather than adopted.
        """
        with self.mutex:
            self._fenced()
            self._writable(recovering=True)
            if self.torn is None and self.pending_recovery is None:
                raise Refusal("FORBIDDEN", "the journal carries no torn tail to adopt")
            if self._run is None:
                raise Refusal("FORBIDDEN",
                              "the torn records precede the run pin, so there is no run to audit "
                              "the truncation into; the directory is not adopted")
            intent = self.pending_recovery or self._write_intent(self.torn)
            if self.torn is not None:
                try:
                    os.ftruncate(self.fd, self.torn["offset"])
                    os.fsync(self.fd)
                    os.fsync(self.dirfd)
                except BaseException:
                    self.poisoned = True
                    raise
                self.torn = None
            record = self._append({"kind": "recovery",
                                   "dropped_bytes": intent["dropped_bytes"],
                                   "dropped_sha256": intent["dropped_sha256"],
                                   "from_head": intent["from_head"]}, recovering=True)
            self.pending_recovery = None
            self._clear_intent()
            return record

    def _write_intent(self, dropped):
        """Publish one truncation audit before the bytes it describes go away.

        The intent is written to a temporary name, fsynced, and only then
        renamed onto ``recovery.intent``: a name that appears already carries
        the bytes it promises. A short write to the temporary file leaves the
        previous intent - or none - intact, instead of a truncated intent that
        would make every later open refuse.
        """
        intent = {"dropped_bytes": dropped["bytes"], "dropped_sha256": dropped["sha256"],
                  "from_head": self.head}
        payload = _encode(intent)
        temporary = RECOVERY_INTENT + ".new"
        try:
            descriptor = os.open(temporary,
                                 os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW
                                 | os.O_CLOEXEC,
                                 0o600, dir_fd=self.dirfd)
        except FileExistsError:
            os.unlink(temporary, dir_fd=self.dirfd)
            descriptor = os.open(temporary,
                                 os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW
                                 | os.O_CLOEXEC,
                                 0o600, dir_fd=self.dirfd)
        try:
            _Private.file(descriptor, temporary)
            _write_all(descriptor, payload)
            os.fsync(descriptor)
        except BaseException:
            self.poisoned = True
            try:
                os.unlink(temporary, dir_fd=self.dirfd)
            except OSError:
                pass
            raise
        finally:
            os.close(descriptor)
        os.rename(temporary, RECOVERY_INTENT, src_dir_fd=self.dirfd, dst_dir_fd=self.dirfd)
        os.fsync(self.dirfd)
        self.pending_recovery = intent
        return intent

    def _clear_intent(self):
        try:
            os.unlink(RECOVERY_INTENT, dir_fd=self.dirfd)
        except FileNotFoundError:
            return
        os.fsync(self.dirfd)

    # -- lifecycle -----------------------------------------------------

    def close(self):
        with self.mutex:
            self._fenced()
            if self.closed:
                return
            self.closed = True
            for label, descriptor in (("journal.jsonl", self.fd), ("owner.lock", self.lockfd)):
                if descriptor is None:
                    continue
                try:
                    if label == "owner.lock":
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                finally:
                    os.close(descriptor)
            if self.dirfd is not None:
                os.close(self.dirfd)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()
        return False

    def __iter__(self):
        return iter(self.records)


def _stronger_entry(stored, derived):
    if stored == ENTERED or derived is None:
        return stored
    return derived


def _encode(value):
    return jcs_bytes(value)


def _same_payload(left, right):
    """Whether two commits are the same payload, without raising on a bad one.

    A commit that has no canonical form is not a replay of anything: it is refused
    by the record checks that run next, with the typed refusal its malformed
    member earns, rather than surfacing a serialization error at the boundary.
    """
    try:
        return _encode(left) == _encode(right)
    except CanonicalError:
        return False


def _write_all(descriptor, payload):
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise Refusal("FORBIDDEN", "the journal write was short")
        view = view[written:]
