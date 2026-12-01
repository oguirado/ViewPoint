# SPDX-License-Identifier: AGPL-3.0-only
"""Score the frozen public D4 oracle assignments against reopened replays.

The ambiguity control expects an explicit reconstruction refusal and a
completed original that matches the entire assigned tape. The crossing
control expects a completed replay pair with a witnessed difference at an
assigned occurrence. The remaining branches expect completed matches.
"""
from pathlib import Path

from factory.re_factory.kernel import canonical_s

from . import public_bank
from .custody import LIVE
from .indexed_occurrence_readback import _index_bytes, _source_index
from .modality import (
    ABSTAIN, MODALITIES, SIDES, _assignments, _label, _original_tape_difference, _read, _sequence, _shape,
)

SCHEMA = "rea.game.critical_oracle_score/v1"
INVENTORY_SCHEMA = "rea.game.critical_oracle_inventory/v1"
INVENTORY = Path(__file__).with_name("critical_oracle_inventory.json")
INVENTORY_SHA256 = "8bc7e284be9f8b878e547b03d52ac4332ca3a35df3889976b54fe91c046ea3fe"
ORACLE_CLASSES = {"match", "mismatch", "refusal"}
OTHER_MINIMUM_PERCENT = 95
ABSENT = "AUSENTE"


def _branch(fixture):
    return fixture["family"], fixture["case_id"], fixture["arm"]


def _freeze_inventory():
    document = _read(INVENTORY, INVENTORY_SHA256)
    _shape(document, ("schema", "origin", "promotion", "public_bank_sha256", "oracles"), "oracle inventory")
    if (document["schema"] != INVENTORY_SCHEMA or document["origin"] != "fixture"
            or document["promotion"] is not False or document["public_bank_sha256"] != public_bank.INVENTORY_SHA256):
        raise ValueError("oracle inventory must bind the pinned public bank")

    frozen = {}
    for row in _sequence(document["oracles"]):
        _shape(row, ("fixture", "critical", "expected"), "oracle")
        fixture = row["fixture"]
        _shape(fixture, ("family", "case_id", "arm"), "oracle fixture")
        if (not all(_label(value) for value in fixture.values()) or type(row["critical"]) is not bool
                or not isinstance(row["expected"], str) or row["expected"] not in ORACLE_CLASSES):
            raise ValueError("invalid frozen oracle classification")
        branch = _branch(fixture)
        if branch in frozen:
            raise ValueError("duplicate oracle branch")
        frozen[branch] = row

    bank = _read(public_bank.INVENTORY, public_bank.INVENTORY_SHA256)
    branches = {(row["family"], row["case_id"], row["branch"]) for row in bank["branches"]}
    if frozen.keys() != branches or set(bank["required_modalities"]) != MODALITIES.keys():
        raise ValueError("oracle inventory does not cover the pinned public bank")
    if {row["critical"] for row in frozen.values()} != {True, False}:
        raise ValueError("empty critical or other oracle stratum")
    return frozen


def _witnessed_mismatch(identity, issue, journals):
    field = issue["field"]
    if field in {"missing_replay", "missing_occurrence", "unexpected_occurrence", "terminal"}:
        return False
    if "side" not in issue:
        return issue["expected"] != issue["observed"]

    # A sided divergence can come from comparing one journal to the tape or
    # to another stream in the same journal. Verify the values on both sides.
    if field.startswith("presentation."):
        coordinate = field.removeprefix("presentation.")
        original, reconstruction = (issue["observed_presentations"][side][coordinate] for side in SIDES)
        return original != reconstruction

    observations = [next(row for row in journals[side][identity]["occurrences"] if row["tick"] == issue["tick"])
                    for side in SIDES]
    if field == "wender_action":
        original, reconstruction = (
            next((action for action in row["actions"] if action["step"] == issue["step"]), None)
            for row in observations)
        return original != reconstruction
    if field == "same_build_effect_conflict":
        original, reconstruction = (tuple(row[stream]["effect_sha256"] for stream in MODALITIES["joined"])
                                    for row in observations)
        return original != reconstruction
    return False


def _oracle_row(oracle, case, assignments, journals, unavailable):
    row = {**oracle, "assignment_id": ABSENT, "observed": ABSENT,
           "terminals": dict.fromkeys(SIDES, ABSENT), "first_divergence": ABSENT}
    if case is None:
        return {**row, "unresolved_reason": unavailable}

    identity, result = case
    terminals = result["terminals"]
    incomplete_sides = result["incomplete_completed_sides"]
    row.update(assignment_id=identity, terminals=terminals, first_divergence=result["first_divergence"],
               verified_prefix_occurrences=result["verified_prefix_occurrences"], indexed_verdict=result["verdict"])
    actual = tuple(terminals[side] for side in SIDES)
    verdict = result["verdict"]
    if "missing_replay" in actual:
        row["unresolved_reason"] = "replay_terminal_AUSENTE"
    elif incomplete_sides:
        row["unresolved_reason"] = f"completed tick coverage AUSENTE for {', '.join(incomplete_sides)}"
    elif actual == ("completed", "completed") and verdict in {"match", "mismatch"}:
        if verdict == "match" or _witnessed_mismatch(identity, row["first_divergence"], journals):
            row["observed"] = verdict
        else:
            row["unresolved_reason"] = "no witnessed journal difference at the first assigned divergence"
    elif actual == ("completed", "refused") and verdict == ABSTAIN:
        issue = _original_tape_difference(assignments[identity], journals["original"][identity])
        if issue is None:
            row["observed"] = "refusal"
        else:
            row["original_tape_divergence"] = issue
            row["unresolved_reason"] = "completed original disagrees with its assigned tape"
    else:
        row["unresolved_reason"] = "no resolved classification from the indexed verdict and terminals"
    return row


def _score_arm(rows):
    counts = {}
    for critical, name in ((True, "critical"), (False, "other")):
        assigned = [row for row in rows if row["critical"] is critical]
        counts[name] = {
            "numerator": sum(row["observed"] == row["expected"] for row in assigned),
            "assigned_denominator": len(assigned),
            "unresolved": sum(row["observed"] == ABSENT for row in assigned),
        }
    critical, other = counts["critical"], counts["other"]
    if not critical["assigned_denominator"] or not other["assigned_denominator"]:
        raise ValueError("empty critical or other oracle stratum")
    unresolved = [{"fixture": row["fixture"], "assignment_id": row["assignment_id"],
                   "reason": row["unresolved_reason"]} for row in rows if row["observed"] == ABSENT]
    false_equivalences = sum(row["critical"] and row["observed"] == "match" and row["expected"] != "match"
                             for row in rows)
    if (false_equivalences
            or critical["numerator"] + critical["unresolved"] < critical["assigned_denominator"]
            or (other["numerator"] + other["unresolved"]) * 100 < OTHER_MINIMUM_PERCENT * other["assigned_denominator"]):
        status = "FAIL"
    else:
        status = "INCOMPLETE" if unresolved else "PASS"
    return {"status": status, **counts, "numerator": critical["numerator"] + other["numerator"],
            "assigned_denominator": len(rows), "critical_false_equivalences": false_equivalences,
            "unresolved_rows": unresolved, "oracles": rows}


def qualify_critical_oracles(assignment, original, reconstruction, index, *, origin, canary, heldout=False):
    """Verify a separately pinned index against the public bank and score its cases."""
    report = {"schema": SCHEMA, "reducer": "D4_REDUCER", "origin": "fixture", "promotion": False,
              "G15": ABSENT, "heldout_scoring": ABSENT, "medicion_gain": ABSENT}
    if origin != "fixture" or heldout:
        reason = LIVE if origin != "fixture" else "held-out custody inputs are outside public oracle qualification"
        return {**report, "status": "INCOMPLETE", "reason": reason}

    try:
        inventory = _freeze_inventory()
    except (OSError, ValueError) as error:
        return {**report, "status": "FAIL", "reason": f"oracle inventory: {error}"}

    report.update(inventory_sha256=INVENTORY_SHA256, public_bank_sha256=public_bank.INVENTORY_SHA256,
                  other_minimum_percent=OTHER_MINIMUM_PERCENT)
    cases, assignments, journals = {}, {}, {}
    reason = None
    status = None
    try:
        try:
            bank = public_bank.read_public_bank(assignment, original, reconstruction, origin=origin, canary=canary)
        except public_bank.BankRefusal as error:
            if error.offense is not None:
                report["bank_offense"] = error.offense
            if str(error) != "replay_terminal_AUSENTE":
                raise
            # The bank refuses omission. The independently rebuilt index can
            # still identify every omitted replay and score the remaining rows.
        else:
            report["bank_coverage"] = bank["coverage"]

        supplied = _read(*index)
        expected, journals = _source_index(
            assignment, original, reconstruction, origin=origin, canary=canary)
        if canonical_s(supplied) != _index_bytes(expected):
            raise ValueError("occurrence index does not match the pinned assignment and journals")
        assignments = _assignments(_read(*assignment))
        report.update(index_sha256=index[1], input_sha256=supplied["input_sha256"])
        cases = {(_branch(case["fixture"]), case["modality"]): (identity, case)
                 for identity, case in supplied["cases"].items()}
    except public_bank.BankRefusal as error:
        status, reason = error.status, str(error)
    except FileNotFoundError:
        status, reason = "INCOMPLETE", "pinned occurrence index or journal AUSENTE"
    except (OSError, ValueError) as error:
        status, reason = "FAIL", str(error)

    arms = {arm: _score_arm([_oracle_row(oracle, cases.get((branch, arm)), assignments, journals, reason)
                            for branch, oracle in inventory.items()]) for arm in MODALITIES}
    dispositions = {result["status"] for result in arms.values()}
    report.update(status=status or next(value for value in ("FAIL", "INCOMPLETE", "PASS") if value in dispositions),
                  arms=arms)
    if reason is not None:
        report["reason"] = reason
    return report
