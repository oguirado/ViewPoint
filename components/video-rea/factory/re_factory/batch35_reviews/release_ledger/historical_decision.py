# SPDX-License-Identifier: AGPL-3.0-only
"""One historical release decision, run by a fresh interpreter inside one root.

This script is the executable half of the ledger. It is copied into a disposable
root built from one revision's tracked blobs and run there, so the release module
it imports is that revision's bytes and never the worker checkout's. Its whole
input is the root and one case file; its whole output is one JSON object on
stdout.

Three scenarios share one evidence set:

* `explicit_seat_no_receipt` offers the frozen policy with only `reviewer_family`
  replaced by the Gemini seat, and offers no receipt.
* `default_policy_no_receipt` offers the same evidence with no policy at all.
* `explicit_seat_with_receipt` offers the same policy and the same review, and
  also offers a receipt bound to that review, candidate and adjudication.

The difference between the first and the third scenario is the receipt and
nothing else, which is what lets the ledger attribute a released record to the
receipt rather than to a different decision.

Nothing here publishes, captures or boots. The receipt is a synthetic fixture
under a relative coordinate, `origin=fixture` and `promotion=False`, and it is
never read from custody because the two revisions replayed here have no custody
reader.
"""

import hashlib
import json
import os
import pathlib
import sys

import contracts
from jsonschema import Draft202012Validator

from contracts.pins import canonical_digest
from contracts.loop9.verify import ContractError, decode_json, raw_digest
from contracts.loop9.release import verify_release as subject


SCENARIOS = ("explicit_seat_no_receipt", "default_policy_no_receipt",
             "explicit_seat_with_receipt")


def plain(policy):
    """A policy as JSON, with the frozen tuple spelled as a list."""
    return {name: (list(value) if isinstance(value, tuple) else value)
            for name, value in policy.items()}


def evidence(tree, expected, seat):
    """The review and the bundle, built from this root's own frozen values."""
    coordinate = dict(subject.FROZEN_COORDINATE)
    frozen = dict(subject.RELEASE_POLICY)
    nested = decode_json((expected / "loop9" / "PINS.json").read_bytes())
    schema = decode_json((expected / "loop9" / "loop9_review.schema.json").read_bytes())
    review = {
        "schema": subject.REVIEW_SCHEMA,
        "run_id": "release-ledger-replay",
        "generation": 0,
        "contract_manifest_sha256": coordinate["nested_manifest_sha256"],
        "schema_sha256": nested["files"]["loop9_review.schema.json"],
        "origin": "fixture",
        "promotion": False,
        "assignment_id": "release-ledger-replay",
        "candidate_sha256": canonical_digest(coordinate),
        "pack_sha256": "d" * 64,
        "attempt": 1,
        "author": {"id": "rea-contracts-owner", "family": "anthropic-claude",
                   "revision": "sol-6.2-xhigh"},
        "reviewer": {"id": "gemini-seat", "family": seat,
                     "revision": "google-gemini-3-pro-pinned"},
        "eligibility": {"schema": "fixture.release-policy/v1", "sha256": "c" * 64,
                        "producer": "fixture-policy"},
        "verdict": "accept",
        "reopened_evidence": [{
            "artifact": {"schema": "rea.loop9.contract_pins/v1",
                         "sha256": coordinate["nested_manifest_sha256"],
                         "producer": "rea-contracts-owner"},
            "coordinate": frozen["nested_coordinate"],
        }],
        "blocking_findings": [],
        "nonblocking_findings": [],
        "prior_review": None,
    }
    adjudication = {"id": frozen["adjudicator_id"], "family": "astra-adjudication",
                    "revision": "astra-1125", "disposition": "release"}
    bundle = {
        "schema": subject.BUNDLE_SCHEMA,
        "assignment_id": "release-ledger-replay",
        "coordinate": coordinate,
        "scoped_run": {"command_sha256": raw_digest(subject.FROZEN_RUN_COMMAND.encode("utf-8")),
                       "rc": 0, "passed": frozen["test_count"], "failed": 0,
                       "candidate_sha256": canonical_digest(coordinate)},
        "release_scope": frozen["scope"],
        "manifest_release_verdict": "release",
        "review": review,
        "adjudication": adjudication,
    }
    data = (json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return {"coordinate": coordinate, "frozen": frozen, "review": review,
            "schema": schema, "adjudication": adjudication, "bundle": data}


def receipt_for(built, bundle_sha256, coordinate):
    """A synthetic external receipt bound to this review, candidate and adjudication."""
    body = {
        "schema": subject.RECEIPT_SCHEMA,
        "coordinate": coordinate,
        "review_sha256": bundle_sha256,
        "candidate_sha256": canonical_digest(built["coordinate"]),
        "released_manifest_sha256": built["coordinate"]["nested_manifest_sha256"],
        "adjudication": {"schema": subject.ADJUDICATION_SCHEMA,
                         "sha256": canonical_digest(built["adjudication"]),
                         "producer": built["adjudication"]["id"]},
    }
    return (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv):
    tree = pathlib.Path(argv[1]).resolve()
    case = json.loads(pathlib.Path(argv[2]).read_text(encoding="utf-8"))
    contracts_root = pathlib.Path(os.path.realpath(contracts.__path__[0]))
    expected = pathlib.Path(os.path.realpath(tree / "contracts"))
    module_path = pathlib.Path(os.path.realpath(subject.__file__))
    if contracts_root != expected or module_path.parent != expected / "loop9" / "release":
        print(json.dumps({"refused": {"code": "replay_root", "detail": str(module_path)}}))
        return 3
    scenario = case["scenario"]
    if scenario not in SCENARIOS:
        print(json.dumps({"refused": {"code": "scenario", "detail": scenario}}))
        return 3
    seat = case["seat"]
    built = evidence(tree, expected, seat)
    data = built["bundle"]
    bundle_sha256 = hashlib.sha256(data).hexdigest()
    receipt = receipt_for(built, bundle_sha256, case["receipt_coordinate"])
    observation = {
        "case": case["case"],
        "scenario": scenario,
        "root": str(tree),
        "module": str(module_path),
        "module_sha256": hashlib.sha256(module_path.read_bytes()).hexdigest(),
        "package": str(contracts_root),
        "argv": list(sys.argv),
        "request": case,
        "review": dict(built["review"]["reviewer"]),
        "review_valid": next(iter(Draft202012Validator(built["schema"]).iter_errors(
            built["review"])), None) is None,
        "bundle_sha256": bundle_sha256,
        "receipt_sha256": hashlib.sha256(receipt).hexdigest(),
        "frozen_policy": plain(built["frozen"]),
        "supplied_policy": None,
    }
    manifest_root = pathlib.Path(argv[1]) / "contracts"
    arguments = {"custody_sha256": bundle_sha256, "manifest_root": manifest_root}
    recorded_arguments = dict(arguments, manifest_root=str(manifest_root))
    if scenario in ("explicit_seat_no_receipt", "explicit_seat_with_receipt"):
        policy = dict(built["frozen"])
        policy["reviewer_family"] = seat
        arguments["policy"] = policy
        observation["supplied_policy"] = plain(policy)
        recorded_arguments["policy"] = observation["supplied_policy"]
    if scenario == "explicit_seat_with_receipt":
        arguments["external_receipt_bytes"] = receipt
        arguments["external_receipt_sha256"] = hashlib.sha256(receipt).hexdigest()
        arguments["external_receipt_coordinate"] = case["receipt_coordinate"]
        recorded_arguments.update(external_receipt_bytes=receipt.decode("utf-8"),
                                  external_receipt_sha256=arguments["external_receipt_sha256"],
                                  external_receipt_coordinate=arguments["external_receipt_coordinate"])
    observation["arguments"] = sorted(arguments)
    observation["decision_arguments"] = recorded_arguments
    observation["receipt"] = ("AUSENTE" if "external_receipt_bytes" not in arguments
                              else {"coordinate": case["receipt_coordinate"],
                                    "sha256": observation["receipt_sha256"]})
    try:
        record = subject.release_decision(data, **arguments)
    except ContractError as error:
        code, _, detail = str(error).partition(": ")
        observation["refusal"] = {"code": code, "detail": detail}
    else:
        observation["record"] = record
        observation["reason_matches_blocked_reason"] = (
            record["reason"] == subject.BLOCKED_REASON)
        observation["record_mentions_seat"] = seat in json.dumps(record, sort_keys=True)
        observation["record_mentions_policy"] = "policy" in json.dumps(record, sort_keys=True)
    print(json.dumps(observation, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
