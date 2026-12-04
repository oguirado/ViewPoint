"""Durable positive and negative ledger controls, run only inside unshare -Urpf."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from engine.ledger.reconcile import FixtureReceiver, LESSON_SCHEMA, reconcile
from engine.ledger.sources import SOURCE_SCHEMA, TERMINAL_SCHEMA, canonical, digest, key
from engine.trials.pairs import Seal, publish

NAMESPACE = "fixture-viewpoint"
FRONT = "fixture-front"
OWNER = "fixture-owner"
ROUTE = "local-readback"


def save(path, value):
    data = canonical(value)
    path.write_bytes(data)
    return digest(data)


def load(path):
    return json.loads(path.read_bytes())


def blocked():
    return {"schema": TERMINAL_SCHEMA, "id": "old-blocked", "attempt": "attempt-stop",
            "predecessor": None, "status": "BLOCKED", "exposures": 0, "reason": "RAM_FLOOR",
            "cut_or_intent": "registered-stop-intent", "product_decision": None, "ab_run": False,
            "paired_bounds": None}


def success():
    return {**blocked(), "id": "new-success", "attempt": "attempt-retry",
            "predecessor": "attempt-stop", "status": "COMPLETED", "exposures": 2,
            "reason": "paired benefit and guards certified", "cut_or_intent": "sealed-pair",
            "product_decision": "INTEGRATE", "ab_run": True, "paired_bounds": ["21/100", "23/100"]}


def lesson(terminal):
    integrate = terminal["product_decision"] == "INTEGRATE"
    return {"schema": LESSON_SCHEMA, "terminal_key": key(NAMESPACE, terminal["id"]),
            "terminal_seal": digest(canonical(terminal)), "parent": None,
            "reviewer": "fixture-reviewer", "policy_revision": "fixture-policy-1",
            "cut_or_intent": terminal["cut_or_intent"], "expected": "admission and complete paired evidence",
            "observed": "paired bound above zero" if integrate else "admission refused before exposure",
            "broken_assumption": "none observed" if integrate else "RAM floor",
            "failure_class": "clean_pair" if integrate else "admission", "action": "record scoped follow-up",
            "owner": OWNER, "front": FRONT, "reopen": "next admitted attempt",
            "disposition": "INTEGRATE" if integrate else "OPTIMISE",
            "followups": [{"route": ROUTE, "action": "front-note",
                           "operation": "consume" if integrate else "acknowledge", "max_dispatches": 3}]}


def ordinary(case, command):
    manifest = case / "source.json"
    return [sys.executable, "-m", "engine.ledger.reconcile", command,
            "--store", str(case / "ledger"), "--sources", str(manifest),
            "--sources-sha256", digest(manifest.read_bytes()),
            "--fixture-receiver", str(case / "receiver"), FRONT, ROUTE]


def run_command(args, expected=0):
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    assert result.returncode == expected, (args, result.returncode, result.stdout, result.stderr)
    return json.loads(result.stdout) if result.stdout else {}


def verify(case, index_name, rc=0):
    args = [sys.executable, "-m", "engine.ledger.verify", "recovery",
            str(case / index_name), str(case / "source.json"),
            digest((case / "source.json").read_bytes()), str(case / "ledger/ledger.sqlite3"),
            str(case / "receiver/receiver.sqlite3")]
    return run_command(args, rc)


def crash(case, phase):
    return run_command([sys.executable, "-m", __spec__.name, "child", str(case), phase],
                       -signal.SIGKILL)


def child(case, phase):
    # The caller verifies that this process is inside a new user/PID namespace.
    reviews = load(case / "reviews.json")
    if phase == "after_terminal":
        publish(case / "terminals", Seal(canonical(blocked())))
        os.kill(os.getpid(), signal.SIGKILL)

    def checkpoint(actual):
        if actual == phase:
            os.kill(os.getpid(), signal.SIGKILL)

    reconcile(case / "ledger", case / "source.json", digest((case / "source.json").read_bytes()),
              reviews=reviews, receivers=[FixtureReceiver(case / "receiver", FRONT, ROUTE)],
              checkpoint=checkpoint)
    raise AssertionError("checkpoint was not reached")


def _isolated():
    return os.environ.get("LEDGER_PARENT_PID_NS") not in {None, os.readlink("/proc/self/ns/pid")} and (
        os.environ.get("LEDGER_PARENT_USER_NS") not in {None, os.readlink("/proc/self/ns/user")}
    )


def fixture(root, campaign):
    assert _isolated(), "kill tests require unshare -Urpf"
    root.mkdir()
    (root / "terminals").mkdir()
    # This file witnesses synthetic publication. It never claims Decision ownership.
    proof = root / "base-publication-fixture.json"
    proof_seal = save(proof, {"kind": "synthetic", "terminal_projection": TERMINAL_SCHEMA})
    manifest = root / "source.json"
    save(manifest, {"schema": SOURCE_SCHEMA, "base_publication": {
        "kind": "fixture", "path": str(proof), "sha256": proof_seal}, "archives": [{
            "directory": str(root / "terminals"), "namespace": NAMESPACE, "front": FRONT, "owner": OWNER,
        }]})
    reviews_path = root / "reviews.json"
    save(reviews_path, [lesson(success())])
    publish(root / "terminals", Seal(canonical(success())))
    command = ordinary(root, "reconcile")
    def with_reviews():
        return command + ["--reviews", str(reviews_path), "--reviews-sha256",
                          digest(reviews_path.read_bytes())]

    newer_only = run_command(with_reviews())
    assert len(newer_only["terminals"]) == 1 and not newer_only["pending"]
    crash(root, "after_terminal")
    with_gap = run_command(command)
    assert len(with_gap["terminals"]) == 2 and len(with_gap["pending"]) == 1
    assert with_gap["pending"][0]["identity"] == key(NAMESPACE, blocked()["id"])
    save(root / "OLDER_GAP.json", with_gap)
    gap_verified = verify(root, "OLDER_GAP.json")
    lost = deepcopy(with_gap)
    lost["pending"] = []
    save(root / "NEGATIVE_LOST_GAP.json", lost)
    gap_negative = verify(root, "NEGATIVE_LOST_GAP.json", 2)
    assert gap_negative["diagnosis"] == "older_gap_missing"

    forged = {**lesson(blocked()), "disposition": "INTEGRATE"}
    save(reviews_path, [forged])
    negative_ab = run_command(with_reviews(), 2)
    assert negative_ab["reason"] == "integrate_unrun_ab"
    forged_terminal = {**blocked(), "id": "planted", "product_decision": "INTEGRATE"}
    planted = publish(root / "terminals", Seal(canonical(forged_terminal)))
    try:
        negative_verifier_ab = verify(root, "OLDER_GAP.json", 2)
        assert negative_verifier_ab["diagnosis"] == "integrate_unrun_ab"
    finally:
        planted.rename(root / "NEGATIVE_UNRUN_TERMINAL.json")

    save(reviews_path, [lesson(blocked()), lesson(success())])
    crash(root, "after_lesson")
    lesson_gap = run_command(command + ["--defer"])
    assert [item["reason"] for item in lesson_gap["pending"]] == ["delivery_deferred"]
    save(root / "DEFERRED.json", lesson_gap)
    deferred_verified = verify(root, "DEFERRED.json")

    crash(root, "after_receiver_effect")
    with ThreadPoolExecutor(max_workers=2) as callers:
        completed = list(callers.map(run_command, [command, command]))
    assert completed[0] == completed[1] and not completed[0]["pending"]
    save(root / "RECOVERED.json", completed[0])
    recovery = verify(root, "RECOVERED.json")
    assert recovery["terminals"] == recovery["lessons"] == recovery["destination_effects"] == 2

    correction = {**lesson(success()), "parent": digest(canonical(lesson(success()))),
                  "observed": "replayed the exact paired cut",
                  "followups": [{"route": ROUTE, "action": "correction", "operation": "correct", "max_dispatches": 3}]}
    save(reviews_path, [correction])
    revised = run_command(with_reviews())
    save(root / "REVISED.json", revised)
    revision = verify(root, "REVISED.json")
    assert revision["lessons"] == revision["destination_effects"] == 3

    missing = root / "terminals" / (digest(canonical(blocked())) + ".json")
    retained = missing.with_suffix(".retained")
    missing.rename(retained)
    try:
        source_negative = run_command(command, 2)
        assert source_negative["reason"] == "older_terminal_gap_lost"
    finally:
        retained.rename(missing)

    from engine.ledger import reconcile as entry
    historical_path = root / "INVENTORY.json"
    historical = run_command([sys.executable, "-m", entry.__spec__.name, "inventory",
                              "--campaign", str(campaign)])
    save(historical_path, historical)
    historical_verify = [sys.executable, "-m", "engine.ledger.verify", "inventory",
                         str(historical_path), str(campaign / "VERDICTS.jsonl"),
                         "b0a2d03141210ee998af74c24808e954dcc65577f55be29922871e94c957807b", "52"]
    inventory_receipt = run_command(historical_verify)
    lost_historical = deepcopy(historical)
    lost_historical["gaps"] = [gap for gap in historical["gaps"]
                               if gap["class"] != "lv08_checkpoint_bytes_absent"]
    save(root / "NEGATIVE_INVENTORY_GAP.json", lost_historical)
    historical_verify[4] = str(root / "NEGATIVE_INVENTORY_GAP.json")
    historical_negative = run_command(historical_verify, 2)
    assert historical_negative["diagnosis"] == "older_gap_missing"

    # A fresh store records an ambiguous, non-idempotent dispatch only once.
    class UncertainReceiver:
        front, route, idempotent = FRONT, ROUTE, False

        def __init__(self):
            self.calls = 0

        def readback(self, action_key):
            return None

        def apply(self, intent):
            self.calls += 1
            raise TimeoutError("reply lost")

    uncertain = UncertainReceiver()
    ambiguous_store = root / "ambiguous"
    for i in range(2):
        ambiguous = reconcile(ambiguous_store, manifest, digest(manifest.read_bytes()),
                              reviews=[lesson(success())], receivers=[uncertain])
        assert len(ambiguous["pending"]) == 2
    assert uncertain.calls == 1
    save(root / "AMBIGUOUS.json", ambiguous)

    receipts = {"schema": "viewpoint.ledger.fixture-receipt.v1",
                "crashes": {"after_terminal": "SIGKILL", "after_lesson": "SIGKILL",
                            "after_receiver_effect": "SIGKILL"},
                "inventory": inventory_receipt, "older_gap": gap_verified,
                "negative_lost_gap": gap_negative, "negative_historical_gap": historical_negative,
                "negative_unrun_ab": negative_ab, "negative_verifier_unrun_ab": negative_verifier_ab,
                "negative_source_removal": source_negative,
                "deferred": deferred_verified, "recovered": recovery, "linked_revision": revision,
                "ambiguous_receiver_calls": uncertain.calls}
    print(json.dumps(receipts, sort_keys=True))
    save(root / "FIXTURE_RECEIPT.json", receipts)


def native(root, producer):
    """Use the Decision owner's CLI to produce the native receipts in fixture custody."""
    root.mkdir()
    for directory in ("archive", "reports", "trials"):
        (root / directory).mkdir(mode=0o700)
    decision = [sys.executable, "-m", "engine.report.decision", "--archive", str(root / "archive"),
                "--reports", str(root / "reports"), "--trials", str(root / "trials"),
                "--max-cut-bytes", "1000000", "--disk-reserve-bytes", "1"]

    def invoke(command, request=None):
        result = subprocess.run(decision + [command], cwd=producer, capture_output=True,
                                input=canonical(request) if request else None)
        assert result.returncode == 0, (command, result.stderr)
        return json.loads(result.stdout)

    scope = {"question_id": "Q-TORO-3", "cell": "ledger-native-fixture", "version": "v1",
             "front": FRONT, "owner": OWNER, "next_check": "recover independent acquisition witness"}
    first = invoke("register-attempt", {**scope, "attempt": "native-stop"})
    open_intent = invoke("register-attempt", {**scope, "attempt": "native-open"})
    value = invoke("publish", {"question_id": scope["question_id"],
                               "policy": "viewpoint.decision.attempt.v1",
                               "publication": {"intent_id": first["intent_id"], "status": "BLOCKED",
                                               "reason": "RAM_FLOOR", "exposures": 0,
                                               "observed": {"scope": "fixture"}}})
    proof = invoke("attempts")
    assert not proof["issues"] and len(proof["pending"]) == len(proof["sealed"]) == 1
    assert proof["sealed"][0]["terminal_id"] == value["terminal_id"]
    save(root / "ATTEMPTS.json", proof)
    save(root / "VALUE.json", value)
    manifest = root / "source.json"
    manifest_seal = save(manifest, {"schema": SOURCE_SCHEMA, "base_publication": {
        "kind": "producer", "path": str(root / "ATTEMPTS.json"),
        "sha256": digest((root / "ATTEMPTS.json").read_bytes())}, "archives": [{
            "directory": str(root / "reports/terminals"), "intents": str(root / "reports/intents"),
            "outcomes": str(root / "reports/outcomes"), "namespace": NAMESPACE,
            "front": FRONT, "owner": OWNER,
        }]})
    run = [sys.executable, "-m", "engine.ledger.reconcile", "reconcile", "--store",
           str(root / "ledger"), "--sources", str(manifest), "--sources-sha256", manifest_seal]
    output = run_command(run)
    assert len(output["registered_intents"]) == 2 and len(output["terminals"]) == 1
    assert {item["reason"] for item in output["pending"]} == {"review_pending", "exposure_unresolved"}
    assert next(item for item in output["pending"] if item["reason"] == "exposure_unresolved")[
        "source_seal"] == open_intent["intent_id"]
    save(root / "NATIVE_INDEX.json", output)
    receipt = run_command([sys.executable, "-m", "engine.ledger.verify", "recovery",
                           str(root / "NATIVE_INDEX.json"), str(manifest), manifest_seal,
                           str(root / "ledger/ledger.sqlite3"), "-"])
    absent = root / "reports/intents" / (open_intent["intent_id"] + ".json")
    moved = absent.with_suffix(".retained")
    absent.rename(moved)
    try:
        negative = run_command(run, 2)
        assert negative["reason"] == "older_intent_gap_lost"
    finally:
        moved.rename(absent)
    result = {"source": str(producer), "publication_receipt": output["base_publication"],
              "terminal": value["terminal_id"], "open_intent": open_intent["intent_id"],
              "verification": receipt, "negative": negative}
    save(root / "NATIVE_RECEIPT.json", result)
    print(json.dumps(result, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("case", type=Path)
    run.add_argument("campaign", type=Path)
    bridge = commands.add_parser("native")
    bridge.add_argument("case", type=Path)
    bridge.add_argument("producer", type=Path)
    fork = commands.add_parser("child")
    fork.add_argument("case", type=Path)
    fork.add_argument("phase")
    args = parser.parse_args()
    if args.command == "child":
        assert _isolated()
        child(args.case, args.phase)
    elif args.command == "native":
        native(args.case, args.producer)
    else:
        fixture(args.case, args.campaign)


if __name__ == "__main__":
    main()
