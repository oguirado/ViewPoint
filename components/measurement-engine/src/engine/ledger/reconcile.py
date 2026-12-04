"""Reconcile independently sealed terminals with append-only lessons and delivery."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sqlite3
from typing import Protocol

from engine.ledger.sources import (
    canonical, canonical_path, checked, contract, digest, inventory, is_digest,
    key, parse, read_sources, require, strings,
)

LESSON_SCHEMA = "viewpoint.ledger.lesson.v1"
ACK_SCHEMA = "viewpoint.ledger.ack.v1"
INDEX_SCHEMA = "viewpoint.ledger.index.v1"


def _utc():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _writer(directory):
    """Fence the whole pass including receiver calls. Each phase commits separately."""
    directory = canonical_path(directory)
    directory.mkdir(mode=0o700, exist_ok=True)
    require(directory.stat().st_uid == os.geteuid(), "store_owner_mismatch")
    lock_path = directory / "writer.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield directory
    finally:
        os.close(fd)


@contextmanager
def _database(directory, filename):
    db_path = directory / filename
    for suffix in ("", "-journal", "-wal", "-shm"):
        canonical_path(directory / (filename + suffix))
    db = sqlite3.connect(db_path)
    try:
        db.execute("PRAGMA synchronous=FULL")
        yield db
    finally:
        db.close()


class Journal:
    """Primary durable receipts. No cursor or mutable delivery state is authoritative."""

    def __init__(self, db):
        self.db = db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS receipt (
                      kind TEXT NOT NULL, id TEXT NOT NULL, body BLOB NOT NULL,
                      sha256 TEXT NOT NULL, committed_at TEXT NOT NULL, PRIMARY KEY(kind,id))""")

    def get(self, kind, identity):
        row = self.db.execute(
            "SELECT body,sha256,committed_at FROM receipt WHERE kind=? AND id=?", (kind, identity)
        ).fetchone()
        return self.decode(row) if row is not None else None

    @staticmethod
    def decode(row):
        body, seal, at = row
        require(digest(body) == seal and canonical(parse(body)) == body, "journal_seal_mismatch")
        return {"sha256": seal, "committed_at": at, "body": parse(body)}

    def put(self, kind, identity, body):
        return self.put_many([(kind, identity, body)])[0]

    def put_many(self, records):
        receipts = []
        with self.db:
            for kind, identity, record in records:
                body = canonical(record)
                seal = digest(body)
                self.db.execute("INSERT OR IGNORE INTO receipt VALUES (?,?,?,?,?)",
                                (kind, identity, body, seal, _utc()))
                stored = self.get(kind, identity)
                require(stored["sha256"] == seal, "immutable_" + kind + "_conflict")
                receipts.append(stored)
        return receipts

    def all(self, kind):
        return {identity: self.decode((body, seal, at)) for identity, body, seal, at in
                self.db.execute("SELECT id,body,sha256,committed_at FROM receipt "
                                "WHERE kind=? ORDER BY id", (kind,))}


class Receiver(Protocol):
    """Authority for one front and route.

    readback returns an authoritative committed ACK or None. An idempotent receiver
    fences every effect by action_key and commits it atomically with readback.
    """

    idempotent: bool
    front: str
    route: str

    def readback(self, action_key): ...
    def apply(self, intent): ...


class FixtureReceiver:
    """Local test front. The effect is the insertion into the independent receiver DB."""

    idempotent = True

    def __init__(self, root, front, route):
        self.root = canonical_path(root)
        self.front = front
        self.route = route

    @contextmanager
    def _db(self):
        with _writer(self.root) as directory, _database(directory, "receiver.sqlite3") as db:
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS effect (
                              action_key TEXT PRIMARY KEY, receipt BLOB NOT NULL)""")
            yield db

    def readback(self, action_key):
        with self._db() as db:
            row = db.execute("SELECT receipt FROM effect WHERE action_key=?", (action_key,)).fetchone()
            return parse(row[0]) if row else None

    def apply(self, intent):
        receipt = {"schema": ACK_SCHEMA, "action_key": intent["action_key"],
                   "terminal_key": intent["terminal_key"], "terminal_seal": intent["terminal_seal"],
                   "lesson_sha256": intent["lesson_sha256"], "front": self.front,
                   "route": self.route, "disposition": intent["disposition"],
                   "effect_reference": key("fixture-effect", intent["action_key"])}
        with self._db() as db, db:
            body = canonical(receipt)
            db.execute("INSERT OR IGNORE INTO effect VALUES (?,?)", (intent["action_key"], body))
            stored = db.execute("SELECT receipt FROM effect WHERE action_key=?",
                                (intent["action_key"],)).fetchone()[0]
            require(stored == body, "receiver_action_conflict")


def _validate_lesson(lesson, logical_key, terminal):
    contract(lesson, LESSON_SCHEMA,
             "terminal_key terminal_seal parent reviewer policy_revision cut_or_intent expected "
             "observed broken_assumption failure_class action owner reopen front disposition followups")
    require(lesson["terminal_key"] == logical_key and lesson["terminal_seal"] == terminal["seal"],
            "lesson_terminal_binding_mismatch")
    require(lesson["parent"] is None or is_digest(lesson["parent"]), "invalid_lesson_parent")
    require(lesson["owner"] == terminal["owner"] and lesson["front"] == terminal["front"] and
            lesson["cut_or_intent"] == terminal["cut_or_intent"], "lesson_authority_mismatch")
    require(strings(*(lesson[name] for name in (
        "reviewer", "policy_revision", "expected", "observed", "broken_assumption",
        "failure_class", "action", "reopen",
    ))), "lesson_diagnosis_incomplete")
    require(lesson["disposition"] in {"INTEGRATE", "OPTIMISE", "DISCARD"}, "invalid_disposition")
    if lesson["disposition"] == "INTEGRATE":
        require(terminal["ab_run"] is True and terminal["product_decision"] == "INTEGRATE",
                "integrate_unrun_ab" if terminal["ab_run"] is not True else "integrate_unearned")
    followups = lesson["followups"]
    require(isinstance(followups, list) and followups, "receiving_front_missing")
    seen = set()
    for followup in followups:
        require(isinstance(followup, dict) and set(followup) ==
                {"route", "action", "operation", "max_dispatches"}, "invalid_followup_fields")
        budget = followup["max_dispatches"]
        require(strings(followup["route"], followup["action"], followup["operation"]) and
                type(budget) is int and budget > 0, "invalid_followup_or_budget")
        require(followup["operation"] in {"acknowledge", "consume", "correct"},
                "unknown_followup_operation")
        require(terminal["status"] not in {"BLOCKED", "SAFETY_STOP"} or
                followup["operation"] == "acknowledge", "stopped_terminal_grants_effect")
        destination = (followup["route"], followup["action"])
        require(destination not in seen, "duplicate_followup")
        seen.add(destination)


def _followups(lesson_receipt):
    lesson = lesson_receipt["body"]
    seal = lesson_receipt["sha256"]
    for followup in lesson["followups"]:
        action_key = key(lesson["terminal_key"], seal, lesson["front"],
                         followup["route"], followup["action"])
        yield {"action_key": action_key, "terminal_key": lesson["terminal_key"],
               "terminal_seal": lesson["terminal_seal"], "lesson_sha256": seal,
               "front": lesson["front"], "disposition": lesson["disposition"], **followup}


def _verify_ack(ack, intent):
    fields = "action_key terminal_key terminal_seal lesson_sha256 front route disposition"
    contract(ack, ACK_SCHEMA, fields + " effect_reference")
    require(all(ack[field] == intent[field] for field in fields.split()) and
            strings(ack["effect_reference"]), "receiver_ack_binding_mismatch")


def _pending(journal, identity, *, terminal, phase, reason, next_step):
    body = {"terminal_key": terminal["key"], "source_seal": terminal["seal"],
            "phase": phase, "reason": reason, "owner": terminal["owner"], "next": next_step}
    receipt = journal.put("pending", key(identity, reason), body)
    opened = datetime.fromisoformat(receipt["committed_at"])
    return {"identity": identity, **body, "first_recorded": receipt["committed_at"],
            "age_seconds": max(0, int((datetime.now(timezone.utc) - opened).total_seconds())),
            "receipt_sha256": receipt["sha256"]}


def _deliver(journal, intent, terminal, receivers, defer, checkpoint, *, superseded):
    action_key = intent["action_key"]
    journal.put("intent", action_key, intent)
    checkpoint("after_intent")
    ack = journal.get("ack", action_key)
    if ack is not None:
        _verify_ack(ack["body"], intent)
        return None
    receiver = receivers.get((intent["front"], intent["route"]))
    if receiver is None or defer:
        reason = "delivery_deferred" if defer else "receiver_authority_absent"
    else:
        try:
            recovered = receiver.readback(action_key)
            if recovered is None:
                if superseded:
                    return _pending(journal, action_key, terminal=terminal, phase="delivery",
                                    reason="superseded_followup",
                                    next_step="Recover readback or a front correction for the older action.")
                budget = intent["max_dispatches"]
                dispatches = 0
                while dispatches < budget and journal.get("dispatch", key(action_key, dispatches)):
                    dispatches += 1
                if dispatches == budget:
                    return _pending(journal, action_key, terminal=terminal, phase="standby",
                                    reason="dispatch_budget_exhausted",
                                    next_step="Recover destination readback or obtain a linked review.")
                if dispatches == 0 or receiver.idempotent is True:
                    journal.put("dispatch", key(action_key, dispatches), {
                        "action_key": action_key, "index": dispatches,
                    })
                    receiver.apply(intent)
                    checkpoint("after_receiver_effect")
                    recovered = receiver.readback(action_key)
            if recovered is not None:
                _verify_ack(recovered, intent)
                journal.put("ack", action_key, recovered)
                return None
            reason = "receiver_outcome_unverified"
        except OSError:
            reason = "receiver_unavailable"
        except ValueError:
            reason = "receiver_ack_conflict"
    return _pending(journal, action_key, terminal=terminal, phase="delivery", reason=reason,
                    next_step="Recover authoritative destination readback or a fenced retry.")


def _append_reviews(journal, terminals, reviews):
    for review in reviews:
        require(isinstance(review, dict) and is_digest(review.get("terminal_key")), "invalid_review_key")
        logical_key = review["terminal_key"]
        terminal = terminals.get(logical_key)
        require(terminal is not None, "review_terminal_absent_or_conflicted")
        _validate_lesson(review, logical_key, terminal)
        seal = digest(canonical(review))
        slot = key(logical_key, review["parent"])
        old = journal.get("lesson_slot", slot)
        if old is not None and old["body"]["lesson_sha256"] != seal:
            journal.put("conflict", key("lesson", slot, seal), {
                "terminal_key": logical_key, "reason": "lesson_revision_conflict",
                "existing": old["body"]["lesson_sha256"], "incoming": seal, "review": review,
            })
            continue
        if review["parent"] is not None:
            parent = journal.get("lesson", review["parent"])
            require(parent and parent["body"]["terminal_key"] == logical_key,
                    "lesson_parent_missing_or_foreign")
        journal.put_many([
            ("lesson", seal, review),
            ("lesson_slot", slot, {"lesson_sha256": seal}),
        ])


def reconcile(store, manifest_path, manifest_sha256, *, reviews=(), receivers=(), defer=False,
              checkpoint=lambda phase: None):
    """Recover source gaps, reviews and acknowledgments at the ordinary ledger entry."""
    store = canonical_path(store)
    for receiver in receivers:
        require(not isinstance(receiver, FixtureReceiver) or not (
            store.is_relative_to(receiver.root) or receiver.root.is_relative_to(store)
        ), "writer_surface_overlap")
    receiver_map = {(receiver.front, receiver.route): receiver for receiver in receivers}
    require(len(receiver_map) == len(receivers), "duplicate_receiver_authority")
    with _writer(store), _database(store, "ledger.sqlite3") as db:
        manifest, claims, intents = read_sources(manifest_path, manifest_sha256, forbidden=(
            store, *(receiver.root for receiver in receivers if isinstance(receiver, FixtureReceiver)),
        ))
        require(manifest["base_publication"]["kind"] == "fixture" or
                not any(isinstance(item, FixtureReceiver) for item in receivers),
                "fixture_receiver_cannot_ack_producer")
        journal = Journal(db)
        for registration in manifest["archives"]:
            journal.put("archive", registration["namespace"], registration)
        require(set(journal.all("archive")) == {item["namespace"] for item in manifest["archives"]},
                "older_archive_registration_missing")
        previous = journal.all("terminal")
        current = {terminal["seal"] + ":" + identity for identity, terminals in claims.items()
                   for terminal in terminals}
        require(set(previous) <= current, "older_terminal_gap_lost")
        pending, terminals, index = [], {}, {}
        by_attempt = {}
        for records in claims.values():
            for record in records:
                if record["attempt"] is not None:
                    by_attempt.setdefault((record["namespace"], record["attempt"]), []).append(record["seal"])
        for identity, records in sorted(claims.items()):
            for terminal in records:
                journal.put("terminal", terminal["seal"] + ":" + identity, terminal)
            record = records[0]
            peers = by_attempt.get((record["namespace"], record["attempt"]), [])
            if len(records) == 1 and len(peers) <= 1:
                terminals[identity] = record
                continue
            seals = sorted({entry["seal"] for entry in records} | set(peers))
            reason = "terminal_identity_conflict" if len(records) > 1 else "terminal_attempt_conflict"
            journal.put("conflict", key(identity, *seals), {
                "terminal_key": identity, "reason": reason, "seals": seals,
            })
            index[identity] = {"terminal_seals": sorted(entry["seal"] for entry in records),
                               "conflicting_seals": seals, "lessons": [], "actions": {}}
            pending.append(_pending(journal, identity, terminal={**record, "key": identity},
                                    phase="custody", reason=reason,
                                    next_step="Resolve the immutable claims with the publisher."))
        previous_intents = journal.all("registration")
        require(set(previous_intents) <= set(intents), "older_intent_gap_lost")
        covered_intents = {(term["namespace"], term["cut_or_intent"])
                           for records in claims.values() for term in records}
        for identity, intent in intents.items():
            journal.put("registration", identity, intent)
            if (intent["namespace"], intent["seal"]) not in covered_intents:
                pending.append(_pending(journal, identity, terminal={**intent, "key": identity},
                                        phase="acquisition", reason="exposure_unresolved",
                                        next_step=intent["next_check"]))
        _append_reviews(journal, terminals, reviews)
        lessons, conflicts = journal.all("lesson"), journal.all("conflict")
        attempts = {}
        superseded = set()
        for seal, receipt in lessons.items():
            body = receipt["body"]
            attempts.setdefault(body["terminal_key"], []).append(seal)
            superseded.add(body["parent"])
        conflicted = {record["body"]["terminal_key"] for record in conflicts.values()}
        checkpoint("after_lesson")
        for identity, terminal in sorted(terminals.items()):
            entry = index[identity] = {"terminal_seal": terminal["seal"], "attempt": terminal["attempt"],
                                       "predecessor": terminal["predecessor"], "lessons": [],
                                       "actions": {}}
            terminal = {**terminal, "key": identity}
            if identity in conflicted or identity not in attempts:
                reason = "lesson_revision_conflict" if identity in conflicted else "review_pending"
                pending.append(_pending(journal, identity, terminal=terminal, phase="lesson",
                                        reason=reason, next_step="Recover an independent linked review."))
                continue
            for seal in attempts[identity]:
                entry["lessons"].append(seal)
                for intent in _followups(lessons[seal]):
                    result = _deliver(journal, intent, terminal, receiver_map, defer, checkpoint,
                                      superseded=seal in superseded)
                    action_key = intent["action_key"]
                    ack = journal.get("ack", action_key)
                    entry["actions"][action_key] = ack["sha256"] if ack else None
                    if result:
                        pending.append(result)
        return {"schema": INDEX_SCHEMA, "sources_sha256": manifest_sha256,
                "base_publication": manifest["base_publication"], "terminals": index,
                "registered_intents": {identity: intent["seal"] for identity, intent in intents.items()},
                "pending": pending, "conflicts": conflicts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    historical = commands.add_parser("inventory")
    historical.add_argument("--campaign", type=Path, required=True)
    historical.add_argument("--rows", type=int, default=52)
    replay = commands.add_parser("reconcile")
    replay.add_argument("--store", type=Path, required=True)
    replay.add_argument("--sources", type=Path, required=True)
    replay.add_argument("--sources-sha256", required=True)
    replay.add_argument("--reviews", type=Path)
    replay.add_argument("--reviews-sha256")
    replay.add_argument("--fixture-receiver", nargs=3, action="append", default=[])
    replay.add_argument("--defer", action="store_true", help="record pending, including during PARADA")
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            output = inventory(args.campaign, args.rows)
        else:
            require(bool(args.reviews) == bool(args.reviews_sha256), "review_digest_required")
            reviews = parse(checked(canonical_path(args.reviews), args.reviews_sha256)) if args.reviews else []
            require(isinstance(reviews, list), "review_list_required")
            receivers = [FixtureReceiver(*item) for item in args.fixture_receiver]
            output = reconcile(args.store, args.sources, args.sources_sha256, reviews=reviews,
                               receivers=receivers, defer=args.defer)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.DatabaseError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 2
    print(json.dumps(output, sort_keys=True, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
