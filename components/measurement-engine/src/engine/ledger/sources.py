"""Read-only input custody for ledger reconciliation and historical inventory."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re

from engine.report.decision import TERMINAL_SCHEMA as INCUMBENT_SCHEMA
from engine.trials.pairs import read as read_seal

PREFIXES = {
    52: "b0a2d03141210ee998af74c24808e954dcc65577f55be29922871e94c957807b",
    53: "fb078063e407fd1adb436c43c591e3bb3eee4ef40bc55de84136978357042fcb",
    55: "ba5d47a9b6c1acf4a7bef1086ef54f94e484a3b8b9853eca7f7b90b962011914",
}
SOURCE_SCHEMA = "viewpoint.ledger.source.v1"
INTENT_SCHEMA = "viewpoint.decision.intent.v1"
OUTCOME_SCHEMA = "viewpoint.decision.outcome.v1"
TERMINAL_SCHEMA = "viewpoint.ledger.terminal-input.v1"
MISSING = "AUSENTE — no inventar"
RECOVERY_OWNER = "Medicion"
DIGEST = re.compile(r"[0-9a-f]{64}")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def key(*parts):
    return digest(canonical(parts))


def unique_object(items):
    result = {}
    for name, value in items:
        require(name not in result, "duplicate_json_field")
        result[name] = value
    return result


def parse(data):
    record = json.loads(data, object_pairs_hook=unique_object)
    canonical(record)
    return record


def contract(record, schema, fields):
    require(isinstance(record, dict) and record.get("schema") == schema,
            "unsupported_schema")
    require(set(record) == {"schema", *fields.split()}, "unknown_or_missing_fields")


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def strings(*values):
    return all(isinstance(value, str) and bool(value.strip()) for value in values)


def regular(path):
    return path.is_file() and not path.is_symlink()


def canonical_path(path):
    entered = Path(os.path.abspath(path))
    require(entered == entered.resolve(), "path_alias")
    return entered


def resolve_relative(root, locator):
    relative = Path(locator)
    require(not relative.is_absolute() and ".." not in relative.parts, "path_escape")
    return canonical_path(root / relative)


def checked(path, expected):
    require(is_digest(expected), "missing_source_digest")
    require(regular(path), "source_file_absent_or_aliased")
    payload = path.read_bytes()
    require(digest(payload) == expected, "source_digest_mismatch")
    return payload


def terminal_projection(record, seal):
    if record.get("schema") == INCUMBENT_SCHEMA:
        contract(record, INCUMBENT_SCHEMA,
                 "question_id cell version disposition witnesses custody_value_id")
        require(record["disposition"] == "SAFETY_STOP" and record["witnesses"],
                "invalid_incumbent_safety_stop")
        return {"id": seal, "attempt": None, "predecessor": None, "status": "SAFETY_STOP",
                "exposures": None, "reason": "witnessed incumbent safety stop",
                "cut_or_intent": record["custody_value_id"], "product_decision": None,
                "ab_run": None, "paired_bounds": None}
    contract(record, TERMINAL_SCHEMA,
             "id attempt predecessor status exposures reason cut_or_intent product_decision "
             "ab_run paired_bounds")
    require(strings(record["id"], record["attempt"], record["status"], record["reason"],
                    record["cut_or_intent"]), "terminal_identity_or_diagnosis_missing")
    require(record["predecessor"] is None or strings(record["predecessor"]),
            "invalid_predecessor")
    require(record["predecessor"] != record["attempt"], "self_predecessor")
    exposures = record["exposures"]
    require(exposures is None or type(exposures) is int and exposures >= 0, "invalid_exposures")
    require(type(record["ab_run"]) is bool, "ab_execution_unknown")
    if not record["ab_run"]:
        require(record["product_decision"] != "INTEGRATE" and record["paired_bounds"] is None,
                "integrate_unrun_ab")
    if record["status"] == "BLOCKED":
        require(exposures == 0 and record["product_decision"] is None and not record["ab_run"],
                "blocked_terminal_grants_effect")
    if record["product_decision"] == "INTEGRATE":
        require(exposures and record["paired_bounds"] is not None, "integration_evidence_missing")
    return {name: value for name, value in record.items() if name != "schema"}


def read_sources(manifest_path, manifest_digest, *, forbidden=()):
    """Read producer-owned seals. Missing, invalid, or aliased custody fails closed."""
    manifest_path = canonical_path(manifest_path)
    manifest = parse(checked(manifest_path, manifest_digest))
    contract(manifest, SOURCE_SCHEMA, "archives base_publication")
    require(isinstance(manifest["archives"], list) and manifest["archives"],
            "terminal_archives_absent")
    proof = manifest["base_publication"]
    require(isinstance(proof, dict) and set(proof) == {"path", "sha256", "kind"},
            "base_publication_receipt_absent")
    require(proof["kind"] in {"producer", "fixture"}, "unknown_publication_provenance")
    proof_path = canonical_path(proof["path"])
    require(not any(proof_path.is_relative_to(root) for root in forbidden), "source_writer_overlap")
    checked(proof_path, proof["sha256"])
    claims, intents, namespaces, paths = {}, {}, set(), set()
    for source in manifest["archives"]:
        require(isinstance(source, dict) and set(source) in (
            {"namespace", "directory", "front", "owner"},
            {"namespace", "directory", "front", "owner", "intents", "outcomes"},
        ), "invalid_archive_registration")
        namespace, front, owner = (source[name] for name in ("namespace", "front", "owner"))
        require(strings(namespace, front, owner), "invalid_archive_authority")
        directory = canonical_path(source["directory"])
        require(not any(directory.is_relative_to(root) or root.is_relative_to(directory)
                        for root in forbidden), "source_writer_overlap")
        require(directory.is_dir(), "terminal_archive_absent")
        require(namespace not in namespaces and not any(
            directory.is_relative_to(path) or path.is_relative_to(directory) for path in paths
        ), "duplicate_terminal_archive")
        namespaces.add(namespace)
        paths.add(directory)
        native = {}
        if "intents" in source:
            native = _native_intents(source, directory, forbidden)
            for seal_id, intent in native.items():
                intents[key(namespace, "intent", seal_id)] = {
                    **intent, "path": str(Path(source["intents"]) / (seal_id + ".json")),
                    "namespace": namespace, "seal": seal_id,
                }
        for path in sorted(directory.glob("*.json")):
            seal = read_seal(directory, path.stem)
            record = seal.record()
            terminal = terminal_projection(record, seal.digest)
            terminal_front, terminal_owner = front, owner
            if "intents" in source and record["schema"] == TERMINAL_SCHEMA:
                registered = _check_native_terminal(source["outcomes"], native, terminal)
                terminal_front, terminal_owner = registered["front"], registered["owner"]
            elif proof["kind"] == "producer":
                require(record["schema"] == INCUMBENT_SCHEMA, "native_attempt_receipts_absent")
            logical_key = key(namespace, terminal["id"])
            claims.setdefault(logical_key, []).append({
                **terminal, "namespace": namespace, "front": terminal_front, "owner": terminal_owner,
                "seal": seal.digest, "path": str(path),
            })
    return manifest, claims, intents


def _native_intents(source, terminals, forbidden):
    paths = [canonical_path(source[name]) for name in ("intents", "outcomes")]
    require(all(path.parent == terminals.parent and path not in (terminals, *forbidden) and
                not any(path.is_relative_to(root) or root.is_relative_to(path) for root in forbidden)
                for path in paths) and paths[0] != paths[1], "native_archive_overlap")
    require(all(path.is_dir() for path in paths), "native_attempt_archive_absent")
    intents, attempts = {}, set()
    for path in sorted(paths[0].glob("*.json")):
        record = read_seal(paths[0], path.stem).record()
        contract(record, INTENT_SCHEMA, "question_id attempt cell version front owner next_check predecessor")
        require(strings(*(record[field] for field in (
            "question_id", "attempt", "cell", "version", "front", "owner", "next_check",
        ))), "invalid_registered_intent")
        require(record["attempt"] not in attempts, "conflicting_registered_attempt")
        attempts.add(record["attempt"])
        intents[path.stem] = record
    for seal, record in intents.items():
        parent = record["predecessor"]
        require(parent is None or (is_digest(parent) and parent in intents and parent != seal),
                "intent_predecessor_absent")
        if parent is not None:
            require(all(record[field] == intents[parent][field] for field in
                        ("front", "cell", "question_id")), "intent_predecessor_scope_mismatch")
    return intents


def _check_native_terminal(outcomes, intents, terminal):
    intent = intents.get(terminal["cut_or_intent"])
    require(intent is not None and intent["attempt"] == terminal["attempt"],
            "terminal_intent_missing_or_mismatched")
    parent = intent["predecessor"]
    require(terminal["predecessor"] == (intents[parent]["attempt"] if parent else None),
            "terminal_retry_lineage_mismatch")
    outcome = read_seal(outcomes, terminal["id"]).record()
    contract(outcome, OUTCOME_SCHEMA, "policy request result diagnosis")
    require(outcome["request"]["intent_id"] == terminal["cut_or_intent"] and
            outcome["request"]["status"] == terminal["status"] and
            outcome["diagnosis"]["predicate"] == terminal["reason"], "outcome_terminal_mismatch")
    if terminal["status"] == "BLOCKED":
        require(outcome["request"]["exposures"] == 0 and outcome["request"]["observed"] and
                outcome["result"] is None, "blocked_outcome_unwitnessed")
    return intent


def _evidence(root, locator):
    path = resolve_relative(root, locator)
    if regular(path):
        return {"path": locator, "sha256": digest(path.read_bytes()), "status": "PRESENT"}
    return {"path": locator, "sha256": None, "status": MISSING, "owner": RECOVERY_OWNER,
            "next": "Recover the original sealed file from source custody."}


def _result_path(row):
    primary, alias = row.get("result"), row.get("result_path")
    require(primary is None or alias is None or primary == alias, "result_alias_conflict")
    return alias if primary is None else primary


def inventory(root, rows=52):
    """Inventory every pinned row; attach overlays instead of changing old dispositions."""
    root = canonical_path(root)
    require(rows in PREFIXES, "unsupported_historical_cut")
    lines = (root / "VERDICTS.jsonl").read_bytes().splitlines(keepends=True)[:rows]
    prefix = b"".join(lines)
    require(len(lines) == rows and digest(prefix) == PREFIXES[rows], "historical_prefix_mismatch")
    entries, episodes, supplied, gaps = [], {}, {}, []
    offset = 0
    for line, raw in enumerate(lines, 1):
        record = parse(raw)
        value = record.get("value_id")
        require(strings(value), "historical_value_id_absent")
        row_key = key(PREFIXES[rows], line)
        locator = _result_path(record)
        episode = {"key": row_key, "line": line, "offset": offset, "length": len(raw),
                   "row_sha256": digest(raw), "historical": record, "result": None,
                   "related": list(episodes.get(value, [])), "evidence": []}
        offset += len(raw)
        episodes.setdefault(value, []).append(row_key)
        if locator is not None:
            if locator not in supplied:
                supplied[locator] = _evidence(root, locator)
            episode["result"] = {**supplied[locator], "binding": "MUTABLE_POINTER"}
        if isinstance(record.get("review_path"), str):
            episode["evidence"].append(_evidence(root, record["review_path"]))
        if episode["result"] is None or episode["result"]["status"] != "PRESENT":
            gaps.append({"key": row_key, "line": line, "class": "historical_result_locator_absent"
                         if locator is None else "historical_result_unavailable",
                         "owner": RECOVERY_OWNER, "status": MISSING,
                         "next": "Recover the exact historical result or link an overlay by coordinate."})
        entries.append(episode)
    _annotate_witnesses(root, entries, gaps)
    return {"schema": "viewpoint.ledger.inventory.v1", "source": str(root / "VERDICTS.jsonl"),
            "prefix": {"rows": rows, "bytes": len(prefix), "sha256": PREFIXES[rows]},
            "rows": entries, "gaps": gaps}


def _annotate_witnesses(root, entries, gaps):
    checkpoint, completion = entries[8], entries[24]
    require(checkpoint["result"]["path"] == completion["result"]["path"], "lv08_pointer_split_missing")
    checkpoint["result"]["binding"] = "REUSED_POINTER_LATEST_ONLY"
    gaps.append({"key": checkpoint["key"], "line": 9, "class": "lv08_checkpoint_bytes_absent",
                 "owner": RECOVERY_OWNER, "status": MISSING,
                 "next": "Recover the interrupted checkpoint seal independently of the current result."})
    completion["evidence"].append(_evidence(root, "w95q/out/lv08r/REPORT.md"))
    if completion["result"]["status"] == "PRESENT":
        locator = completion["result"]["path"]
        data = parse(checked(resolve_relative(root, locator), completion["result"]["sha256"]))
        require(data["value_id"] == completion["historical"]["value_id"] and
                data["disposition"] == "INTEGRATE", "lv08_completion_mismatch")
        completion["result"].update(binding="CURRENT_COMPLETION", arms={
            unit: {arm: data["measurements"][unit][arm] for arm in names}
            for unit, names in (("aa", ("A", "B")), ("l0", ("F0", "F1")), ("l1", ("F0", "F1")))
        })
    for index, release, expected in ((43, "v0.2.3-rc8", "TAG-OK"),
                                     (44, "v0.2.4-rc7", "HOLD / NO-TAG")):
        entry = entries[index]
        entry["release"] = release
        if entry["result"]["status"] == "PRESENT":
            locator = entry["result"]["path"]
            data = parse(checked(resolve_relative(root, locator), entry["result"]["sha256"]))
            arm = data["lines"][release]
            require(data["disposition"] == "SPLIT" and arm["disposition"] == expected, "sb8_split_lost")
            entry["result"].update(binding="RELEASE_PROJECTION", selector=["lines", release], arm=arm)
    for line, locator in ((44, "w173s/out/sb8/CHECK_RECEIPT.json"),
                          (46, "w173s/astra/REVIEW.md"),
                          (52, "quotes/operator_1127_decisions_compute.txt"),
                          (9, "w95q/out/lv08r/REPORT.md")):
        entries[line - 1]["evidence"].append(_evidence(root, locator))
    entry = entries[48]
    if entry["result"]["status"] == "PRESENT":
        locator = entry["result"]["path"]
        data = parse(checked(resolve_relative(root, locator), entry["result"]["sha256"]))
        require(data["timing"] is None and entry["historical"]["disposition"] == "INSUFFICIENT",
                "integrate_unrun_ab")
        entry["result"].update(binding="UNRUN_AB", paired_bounds=None)
