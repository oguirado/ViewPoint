"""Independently check inventory coverage and recovery against source and receiver custody."""

import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sqlite3


def check(predicate, reason):
    if not predicate:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def seal(record):
    return sha(json.dumps(record, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("ascii"))


def raw_json(path):
    return json.loads(Path(path).read_bytes())


def verify_inventory(document, source, prefix_hash, count):
    lines = Path(source).read_bytes().splitlines(keepends=True)[:count]
    check(len(lines) == count and sha(b"".join(lines)) == prefix_hash, "invalid_pinned_prefix")
    check(document["prefix"] == {"rows": count, "bytes": sum(map(len, lines)), "sha256": prefix_hash},
          "inventory_prefix_mismatch")
    check(len(document["rows"]) == count, "historical_rows_lost")
    offset, seen = 0, set()
    for index, (raw, row) in enumerate(zip(lines, document["rows"]), 1):
        identity = seal([prefix_hash, index])
        check((row["line"], row["offset"], row["length"], row["row_sha256"], row["key"]) ==
              (index, offset, len(raw), sha(raw), identity), "historical_coordinate_mismatch")
        check(row["historical"] == json.loads(raw), "historical_row_rewritten")
        seen.add(identity)
        offset += len(raw)
    indexed = document["rows"]
    checkpoint, completed = indexed[8], indexed[24]
    check(checkpoint["result"]["path"] == completed["result"]["path"] and
          checkpoint["result"]["binding"] == "REUSED_POINTER_LATEST_ONLY" and
          checkpoint["key"] != completed["key"], "lv08_checkpoint_collapsed")
    check(any(gap["key"] == checkpoint["key"] and gap["class"] == "lv08_checkpoint_bytes_absent"
              for gap in document["gaps"]), "older_gap_missing")
    first, second = indexed[43], indexed[44]
    check((first["release"], second["release"]) == ("v0.2.3-rc8", "v0.2.4-rc7") and
          first["result"]["arm"]["disposition"] == "TAG-OK" and
          second["result"]["arm"]["disposition"] == "HOLD / NO-TAG", "sb8_split_lost")
    unrun = indexed[48]["result"]
    check(unrun["binding"] == "UNRUN_AB" and unrun["paired_bounds"] is None, "integrate_unrun_ab")
    for row in indexed:
        for evidence in [row["result"], *row["evidence"]]:
            if evidence is not None and evidence["status"] == "PRESENT":
                path = Path(source).parent / evidence["path"]
                check(sha(path.read_bytes()) == evidence["sha256"], "overlay_digest_mismatch")
    check(all(gap["key"] in seen and gap["owner"] and gap["next"] for gap in document["gaps"]),
          "historical_gap_undiagnosed")
    return {"rows": count, "gaps": len(document["gaps"]), "prefix_sha256": prefix_hash}


def _named(value):
    return type(value) is str and bool(value.strip())


def economics_window(rows, billed_ids, window, inventory):
    """Reconcile native billed identities and review coverage to a sealed window."""
    issues = []
    start, end = (window.get("started_at_utc"), window.get("ended_at_utc")) if type(window) is dict else (None, None)
    valid_window = type(start) is int and type(end) is int and 0 <= start < end
    if not valid_window:
        issues.append("invalid_elapsed_window")
    try:
        identities = tuple(billed_ids) if not isinstance(billed_ids, (str, bytes)) else (None,)
    except TypeError:
        identities = (None,)
    billed_ids = {identity for identity in identities if _named(identity)}
    valid_identities = all(map(_named, identities))
    attempts, receipts, conflicts = {}, {}, set()
    for event, row in rows:
        identity = event.event_id
        if identity not in billed_ids:
            continue
        native, claim = getattr(event, "native_row_digest", None), getattr(event, "claim_digest", None)
        receipt = (native, claim) if native and claim else {
            key: value for key, value in row.items()
            if key not in {"source_line", "source_byte_range", "source_digest", "ingested_at_utc"}
        }
        if receipts.setdefault(identity, receipt) != receipt:
            conflicts.add(identity)
        if (row.get("kind") == "attempt_finished" and getattr(event, "exact", True) is True
                and row.get("coverage_status") in (None, "EXACT")):
            attempts.setdefault(identity, row)
    if conflicts:
        issues.append("billed_attempt_identity_conflict")
    times = {identity: row.get("observed_at_utc") for identity, row in attempts.items() if identity not in conflicts}
    if (not valid_identities or (attempts.keys() | conflicts) != billed_ids
            or any(type(time) is not int or time < 0 for time in times.values())):
        issues.append("billed_attempt_window_membership_unverified")
    in_window = {identity for identity, time in times.items()
                 if valid_window and type(time) is int and start <= time < end}
    if type(inventory) is not dict:
        return in_window, None, [*issues, "sealed_billing_inventory_missing"]
    expected = inventory.get("billed_event_ids")
    if (type(expected) is not list or not all(map(_named, expected))
            or len(set(expected)) != len(expected)):
        issues.append("invalid_billed_attempt_inventory")
    elif set(expected) != in_window:
        issues.append("billed_attempt_window_mismatch")
    packs = inventory.get("packs")
    if type(packs) is not list:
        return in_window, None, [*issues, "sealed_pack_inventory_missing"]
    results, seen = [], set()
    for pack in packs:
        if type(pack) is not dict:
            issues.append("invalid_pack_review_inventory")
            continue
        digest, claims, decisions, verdict = (pack.get(key) for key in ("digest", "claims", "decisions", "verdict"))
        if not (type(digest) is str and len(digest) == 64 and set(digest) <= set("0123456789abcdef")
                and digest not in seen):
            issues.append("invalid_pack_review_inventory")
            continue
        seen.add(digest)
        if (type(claims) is not list or not claims or not all(map(_named, claims))
                or len(set(claims)) != len(claims) or type(decisions) is not list
                or any(type(entry) is not dict or entry.get("claim_id") not in claims
                       or entry.get("disposition") not in ("KEEP", "FIX", "DROP") for entry in decisions)
                or verdict not in (None, "READY_FOR_WORKERS", "NEEDS_RECURATION")):
            issues.append("invalid_pack_review_inventory")
            continue
        resolved = {entry["claim_id"]: entry["disposition"] for entry in decisions}
        if len(resolved) != len(decisions):
            issues.append("duplicate_carbon_claim_verdict")
            continue
        dispositions = {key: sum(resolved.get(claim) == value for claim in claims)
                        for key, value in (("KEEP", "KEEP"), ("FIX", "FIX"), ("DROP", "DROP"),
                                           ("unresolved", None))}
        if verdict is None:
            issues.append("carbon_pack_verdict_missing")
        if dispositions["unresolved"]:
            issues.append("carbon_claim_verdict_missing")
        results.append({"digest": digest, "verdict": verdict, "claims": len(claims), "counts": dispositions,
                        "shares": {key: _claim_share(count, len(claims)) for key, count in dispositions.items()}})
    return in_window, results, issues


def _claim_share(count, total):
    share = Fraction(count, total)
    if share.denominator == 1:
        return share.numerator
    return {"numerator": share.numerator, "denominator": share.denominator}


def verify_accepted_work_roster(observed, expected):
    """Check that the independently accepted work belongs to the sealed offer roster."""
    check(type(expected) is list and all(map(_named, expected))
          and len(set(expected)) == len(expected), "sealed_offered_work_roster_missing_or_invalid")
    observed = tuple(observed)
    check(all(map(_named, observed)), "accepted_work_identity_unverified")
    check(set(observed) <= set(expected), "accepted_work_outside_roster")


def _db(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def _read_journal(path):
    db = _db(path)
    try:
        receipts = {}
        for kind, identity, body, checksum in db.execute("SELECT kind,id,body,sha256 FROM receipt"):
            check(sha(body) == checksum, "journal_receipt_digest_mismatch")
            receipts.setdefault(kind, {})[identity] = (checksum, json.loads(body))
        return receipts
    finally:
        db.close()


def verify_recovery(index, manifest_path, manifest_hash, journal_path, receiver_path):
    manifest_bytes = Path(manifest_path).read_bytes()
    check(sha(manifest_bytes) == manifest_hash == index["sources_sha256"], "wrong_source_receipt")
    manifest = json.loads(manifest_bytes)
    proof = manifest["base_publication"]
    check(index["base_publication"] == proof and sha(Path(proof["path"]).read_bytes()) == proof["sha256"],
          "wrong_publication_receipt")
    expected, registered, sealed_intents, attempt_seals = {}, {}, set(), {}
    for archive in manifest["archives"]:
        if "intents" in archive:
            for path in Path(archive["intents"]).glob("*.json"):
                raw = path.read_bytes()
                check(sha(raw) == path.stem, "wrong_intent_seal")
                identity = seal([archive["namespace"], "intent", path.stem])
                registered[identity] = (archive["namespace"], path.stem, json.loads(raw))
        for path in Path(archive["directory"]).glob("*.json"):
            raw = path.read_bytes()
            terminal = json.loads(raw)
            check(seal(terminal) == sha(raw) == path.stem, "wrong_terminal_seal")
            check(terminal.get("ab_run") is not False or terminal.get("product_decision") != "INTEGRATE",
                  "integrate_unrun_ab")
            identity = seal([archive["namespace"], terminal.get("id", path.stem)])
            if terminal.get("attempt") is not None:
                attempt_seals.setdefault((archive["namespace"], terminal["attempt"]), set()).add(path.stem)
            expected.setdefault(identity, {})[path.stem] = terminal
            if terminal.get("schema") == "viewpoint.ledger.terminal-input.v1" and "intents" in archive:
                sealed_intents.add((archive["namespace"], terminal["cut_or_intent"]))
    check(index["registered_intents"] == {identity: item[1] for identity, item in registered.items()},
          "registered_intent_coverage_mismatch")
    check(set(index["terminals"]) == set(expected), "older_terminal_gap_lost")
    receipts = _read_journal(journal_path)
    check(set(receipts.get("terminal", {})) == {f"{item}:{identity}" for identity, claims in expected.items()
                                                for item in claims}, "terminal_journal_coverage_mismatch")
    pending = {item["identity"]: item for item in index["pending"]}
    check(len(pending) == len(index["pending"]), "duplicate_pending_identity")
    for identity, (namespace, source_seal, intent) in registered.items():
        if (namespace, source_seal) not in sealed_intents:
            check(identity in pending and pending[identity]["source_seal"] == source_seal and
                  pending[identity]["next"] == intent["next_check"], "registered_intent_gap_lost")
    effects = {}
    if receiver_path != "-":
        receiver = _db(receiver_path)
        try:
            effects = {action: json.loads(data) for action, data in receiver.execute(
                "SELECT action_key,receipt FROM effect"
            )}
        finally:
            receiver.close()
    settled, lesson_seals = set(), set()
    for identity, claims in expected.items():
        entry = index["terminals"][identity]
        if "terminal_seals" in entry:
            conflicts = set().union(*(items for items in attempt_seals.values() if items & set(claims)))
            conflicts.update(claims)
            check(len(conflicts) > 1 and entry["terminal_seals"] == sorted(claims) and
                  entry["conflicting_seals"] == sorted(conflicts) and identity in pending and
                  not entry["actions"], "terminal_conflict_unretained")
            continue
        source_seal, terminal = next(iter(claims.items()))
        check(entry["terminal_seal"] == source_seal, "terminal_seal_unbound")
        if terminal.get("status") == "BLOCKED":
            check(terminal["exposures"] == 0 and terminal["product_decision"] is None,
                  "blocked_terminal_grants_effect")
        check(terminal.get("ab_run") is not False or terminal["product_decision"] != "INTEGRATE",
              "integrate_unrun_ab")
        if not entry["lessons"]:
            check(identity in pending and pending[identity]["source_seal"] == source_seal,
                  "older_gap_missing")
        expected_actions = set()
        for lesson_seal in entry["lessons"]:
            lesson_seals.add(lesson_seal)
            checksum, lesson = receipts["lesson"][lesson_seal]
            check(checksum == lesson_seal and lesson["terminal_key"] == identity and
                  lesson["terminal_seal"] == source_seal, "lesson_binding_mismatch")
            if lesson["parent"] is not None:
                check(lesson["parent"] in entry["lessons"], "lesson_parent_missing")
            if terminal.get("ab_run") is not True:
                check(lesson["disposition"] != "INTEGRATE", "integrate_unrun_ab")
            for followup in lesson["followups"]:
                action = seal([identity, lesson_seal, lesson["front"], followup["route"], followup["action"]])
                expected_actions.add(action)
                intent = receipts["intent"][action][1]
                check(intent["action_key"] == action and intent["terminal_seal"] == source_seal and
                      intent["lesson_sha256"] == lesson_seal, "intent_binding_mismatch")
                ack_seal = entry["actions"][action]
                if ack_seal is None:
                    check(action in pending, "delivery_gap_missing")
                    continue
                persisted_hash, ack = receipts["ack"][action]
                check(persisted_hash == ack_seal and effects.get(action) == ack,
                      "receiver_effect_unproved")
                check(all(ack[field] == intent[field] for field in (
                    "action_key", "front", "route", "terminal_key", "terminal_seal",
                    "lesson_sha256", "disposition",
                )), "receiver_binding_mismatch")
                settled.add(action)
        check(set(entry["actions"]) == expected_actions, "followup_coverage_mismatch")
    check(set(effects) == settled, "unacknowledged_or_extra_destination_effect")
    check(set(receipts.get("lesson", {})) == lesson_seals, "lesson_coverage_mismatch")
    check(all(item["owner"] and item["next"] for item in pending.values()), "pending_undiagnosed")
    check(all(any(checksum == item["receipt_sha256"] and
                  all(body[k] == item[k] for k in body)
                  for checksum, body in receipts.get("pending", {}).values())
              for item in pending.values()), "pending_receipt_missing")
    return {"terminals": len(expected), "lessons": len(lesson_seals),
            "pending": len(pending), "destination_effects": len(effects)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    historical = commands.add_parser("inventory")
    historical.add_argument("document")
    historical.add_argument("source")
    historical.add_argument("prefix_hash")
    historical.add_argument("count", type=int)
    recovery = commands.add_parser("recovery")
    for field in ("index", "manifest", "manifest_hash", "journal", "receiver"):
        recovery.add_argument(field)
    args = parser.parse_args()
    try:
        if args.command == "inventory":
            result = verify_inventory(raw_json(args.document), args.source, args.prefix_hash, args.count)
        else:
            result = verify_recovery(raw_json(args.index), args.manifest, args.manifest_hash,
                                     args.journal, args.receiver)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.DatabaseError) as exc:
        print(json.dumps({"status": "REJECTED", "diagnosis": str(exc)}))
        return 2
    print(json.dumps({"status": "VERIFIED", **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
