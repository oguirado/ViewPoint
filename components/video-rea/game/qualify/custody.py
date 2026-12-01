# SPDX-License-Identifier: AGPL-3.0-only
"""Consume owner-issued phase verification and seal fixture predictions."""
from hashlib import sha256
from pathlib import Path

from factory.re_factory.kernel import canonical_s, decode_json, publish, validate_envelope
from factory.re_factory.kernel.profiles import is_sha256, sha256_strict

GATES = ("G2", "G3A", "G3B")
LIVE = "LIVE_EXECUTION_PARKED: live gate AUSENTE"
PREDICTIONS = "predictions.json"
REPORT = "rea.rf-v.replay_predictions/v1"


def fixture_only(origin):
    if origin != "fixture":
        raise ValueError(LIVE)


def _pinned(path, expected):
    if not is_sha256(expected):
        raise ValueError("independently supplied SHA-256 pin required")
    path = Path(path).absolute()
    if not path.is_file() or path.resolve(strict=True) != path:
        raise ValueError("pinned evidence AUSENTE or path is noncanonical")
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError("pinned evidence digest mismatch")
    return data


def reopen_release(verification_path, runner_verification_sha256):
    """Read the authenticated output of the existing custody phase verifier.

    The trusted runner must supply a pin for that verification independently
    of the candidate. A policy digest alone, including a self-reported one,
    gives no evidence of release or of the P/CONTRACT/G1B dependencies.
    """
    if verification_path is None or runner_verification_sha256 is None:
        raise ValueError("released ORACLE-F digest AUSENTE")
    row = decode_json(_pinned(verification_path, runner_verification_sha256), profile="S")
    if type(row) is not dict:
        raise ValueError("owner-verified ORACLE-F release required")
    pins = ("policy_sha256", "policy_canonical_sha256", "release_sha256", "parent_p_sha256",
            "scorer_sha256", "pilot_receipt_sha256", "extension_sha256", "fixtures_sha256",
            "candidate_manifest_sha256")
    dependencies = row.get("dependencies_sha256", {})
    tree = row.get("git_tree", "")
    if (row.get("schema") != "rea.custody.phase_verification/v1" or row.get("phase") != "F"
            or row.get("status") != "PASS" or any(not is_sha256(row.get(key)) for key in pins)
            or row["parent_p_sha256"] == row["policy_sha256"]
            or not isinstance(tree, str) or len(tree) != 40 or any(c not in "0123456789abcdef" for c in tree)
            or not isinstance(dependencies, dict) or not {"CONTRACT", "G1B"} <= dependencies.keys()
            or any(not is_sha256(value) for value in dependencies.values())
            or any(type(row.get(key)) is not int for key in ("S", "F", "U", "K", "M"))
            or row["F"] != 0 or row["U"] != 0 or row["S"] <= 0 or not row["K"] == row["M"] > 0):
        raise ValueError("owner-verified ORACLE-F release required")
    return row


def gate_dispositions(*, origin, verification_path=None, runner_verification_sha256=None):
    """Read the phase release prerequisite without executing a scorer."""
    if origin != "fixture":
        return {gate: {"status": "INCOMPLETE", "rc": 3, "reason": LIVE,
                       "origin": origin, "promotion": False} for gate in GATES}
    try:
        release = reopen_release(verification_path, runner_verification_sha256)
    except (OSError, ValueError) as error:
        return {gate: {"status": "INCOMPLETE", "rc": 3, "reason": str(error),
                       "origin": "fixture", "promotion": False} for gate in GATES}
    return {gate: {"status": "INCOMPLETE", "rc": 3, "reason": "independent candidate score AUSENTE",
                   "origin": "fixture", "promotion": False,
                   "oracle_f_release_sha256": release["release_sha256"]} for gate in GATES}


def _seed_check(train, heldout):
    commitments = [*train, *heldout]
    if (not train or not heldout or any(not is_sha256(seed) for seed in commitments)
            or len(commitments) != len(set(commitments))):
        raise ValueError("absent, invalid or shared fixture seed")


def _contains_canary(value, canary):
    if isinstance(value, str):
        return canary in value
    if isinstance(value, dict):
        return any(_contains_canary(key, canary) or _contains_canary(item, canary)
                   for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_canary(item, canary) for item in value)
    return False


def _report(predictions, *, freeze_sha256, train_seeds, heldout_seeds):
    if (type(predictions) is not dict or not predictions
            or any(not isinstance(key, str) or not key for key in predictions)
            or not is_sha256(freeze_sha256)):
        raise ValueError("frozen design and nonempty predictions required")
    _seed_check(train_seeds, heldout_seeds)
    return {"schema": REPORT, "origin": "fixture", "promotion": False,
            "freeze_sha256": freeze_sha256, "train_seeds": list(train_seeds),
            "heldout_seeds": list(heldout_seeds), "predictions": predictions}


def _receipt(report_sha256, freeze_sha256, revision):
    return {"schema": "re.stage.fixture-replay-predictions/v1", "kind": "result",
            "slot": "rf-v-replay", "request_id": "RF-V/V2/fixture-predictions",
            "provider_revision": revision, "status": "INCOMPLETE", "rc": 3,
            "receipts": [{"schema": REPORT, "path": PREDICTIONS, "profile": "S",
                          "digest_method": "sha256_strict", "sha256": report_sha256}],
            "context": {"freeze_sha256": freeze_sha256},
            "metrics": {}, "absence_reasons": {}}


def seal_predictions(destination, predictions, *, origin, freeze_sha256, revision,
                     train_seeds, heldout_seeds, canary):
    fixture_only(origin)
    if not isinstance(canary, str) or not canary or _contains_canary(predictions, canary):
        raise ValueError("missing canary or binary canary leakage")
    report = _report(predictions, freeze_sha256=freeze_sha256, train_seeds=train_seeds,
                     heldout_seeds=heldout_seeds)
    data = canonical_s(report)
    receipt = _receipt(sha256(data).hexdigest(), freeze_sha256, revision)
    publish(destination, {PREDICTIONS: data}, receipt)
    return sha256_strict(receipt).sha256


def reopen_predictions(directory, receipt_pin, freeze_sha256, canary):
    if not isinstance(canary, str) or not canary:
        raise ValueError("missing custody canary")
    directory = Path(directory)
    receipt = decode_json(_pinned(directory / "receipt.json", receipt_pin), profile="S")
    validate_envelope(receipt)
    links = receipt["receipts"]
    if len(links) != 1:
        raise ValueError("missing unique prediction receipt link")
    pin = links[0]["sha256"]
    if receipt != _receipt(pin, freeze_sha256, receipt["provider_revision"]):
        raise ValueError("prediction receipt does not bind the frozen design")
    report = decode_json(_pinned(directory / PREDICTIONS, pin), profile="S")
    if report != _report(report["predictions"], freeze_sha256=freeze_sha256,
                         train_seeds=report["train_seeds"], heldout_seeds=report["heldout_seeds"]):
        raise ValueError("prediction scope or design drift")
    if _contains_canary(report["predictions"], canary):
        raise ValueError("binary canary leakage")
    return report


def score_sealed_fixture(directory, *, receipt_pin, freeze_sha256, canary, regenerate_truth, score):
    """Exercise custody order locally with fixture-owner callbacks.

    Product release and custodian isolation belong to the independent runner.
    This interface regenerates local fixture truth only after successful disk
    readback of the exact receipt and predictions. It emits a diagnostic.
    """
    predictions = reopen_predictions(directory, receipt_pin, freeze_sha256, canary)["predictions"]
    truth = regenerate_truth()
    if type(truth) is not dict or set(truth) != set(predictions):
        raise ValueError("missing or substituted held-out case")
    return {"origin": "fixture", "promotion": False, "scores": score(predictions, truth)}


def score_gated_fixture(gate, directory, *, origin, verification_path, runner_verification_sha256,
                        receipt_pin, freeze_sha256, canary, regenerate_truth, score):
    """Invoke an independent fixture scorer only after its phase is released.

    The runner controls the verifier output, pin and scorer. The result is
    fixture score evidence for the gate, subject to its independent acceptance.
    """
    fixture_only(origin)
    if gate not in GATES:
        raise ValueError("unknown RF-V gate")
    release = reopen_release(verification_path, runner_verification_sha256)
    result = score_sealed_fixture(directory, receipt_pin=receipt_pin, freeze_sha256=freeze_sha256,
                                  canary=canary, regenerate_truth=regenerate_truth, score=score)
    return {**result, "gate": gate, "oracle_f_release_sha256": release["release_sha256"],
            "scorer_sha256": release["scorer_sha256"]}
