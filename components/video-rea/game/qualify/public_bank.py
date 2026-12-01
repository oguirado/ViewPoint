# SPDX-License-Identifier: AGPL-3.0-only
"""Verify the public D4 bank, then run the accepted modality reducer."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from .custody import LIVE, gate_dispositions
from .modality import (ASSIGNMENT_SCHEMA, MODALITIES, SIDES, TERMINALS,
                       _assignments, _journal, _label, _read, _sequence, _shape)

INVENTORY = Path(__file__).with_name("public_bank_inventory.json")
INVENTORY_SHA256 = "adcb90e1e9b62cea8cf3a8163fa05e8826e614d8c4e0adf2d9e0e517161c0d02"
SCHEMA = "rea.game.public_bank_coverage/v1"
ABSENT = "AUSENTE"
INPUTS = ("assignment", *SIDES)


class BankRefusal(ValueError):
    def __init__(self, reason, *, source=None, sha256=ABSENT, coordinate=None,
                 terminals=None, status="FAIL"):
        super().__init__(reason)
        self.status = status
        self.offense = None if source is None else {
            "source": source, "sha256": sha256, "coordinate": coordinate or {},
            "actual_terminal": terminals or dict.fromkeys(SIDES, ABSENT),
        }


def _terminal(row):
    value = row.get("terminal") if isinstance(row, dict) else None
    return value if isinstance(value, str) and value in TERMINALS else ABSENT


def _reported_terminals(documents, identity):
    terminals = dict.fromkeys(SIDES, ABSENT)
    if _label(identity):
        for side in SIDES:
            rows = documents[side].get("replays") if isinstance(documents[side], dict) else None
            if isinstance(rows, list):
                offered = [row for row in rows if isinstance(row, dict) and row.get("assignment_id") == identity]
                if len(offered) == 1:
                    terminals[side] = _terminal(offered[0])
    return terminals


def _coordinate(row):
    fixture = row.get("fixture", {})
    if not isinstance(fixture, dict):
        fixture = {}
    fields = {"family": fixture.get("family"), "case_id": fixture.get("case_id"), "branch": fixture.get("arm"),
              "modality": row.get("modality"), "assignment_id": row.get("assignment_id")}
    return {key: value for key, value in fields.items() if _label(value)}


def _branch(row):
    return row["family"], row["case_id"], row["branch"]


def _branch_coordinate(branch):
    return dict(zip(("family", "case_id", "branch"), branch, strict=True))


def _open(name, source):
    try:
        return _read(*source)
    except FileNotFoundError as error:
        raise BankRefusal(f"{name} file AUSENTE", source=name, status="INCOMPLETE") from error
    except (OSError, TypeError, ValueError) as error:
        raise BankRefusal(f"{name}: {error}", source=name) from error


def _check_assignment_scope(index, inventory, refuse):
    required = inventory["required_modalities"]
    expected = {_branch(row): row for row in inventory["branches"]}
    for branch, row in expected.items():
        coordinate = _branch_coordinate(branch)
        offered = index.get(branch)
        if offered is None:
            refuse("missing_branch", coordinate)
        for modality in required:
            assigned = offered.get(modality)
            if assigned is None:
                refuse("missing_modality", {**coordinate, "modality": modality})
            tape = assigned["occurrences"]
            for tick, presentation in enumerate(row["presentations"]):
                location = {**_coordinate(assigned), "tick": tick}
                if tick >= len(tape) or tape[tick]["tick"] != tick:
                    refuse("missing_scheduled_tick", location)
                if "vision" in MODALITIES[modality]:
                    frozen = {**presentation, "time_base": row["time_base"]}
                    if tape[tick]["presentation"] != frozen:
                        refuse("changed_scheduled_presentation", {**location, "scheduled_presentation": frozen})
            if len(tape) > len(row["presentations"]):
                extra = tape[len(row["presentations"])]
                refuse("unexpected_scheduled_tick", {**_coordinate(assigned), "tick": extra["tick"]})
    for branch in sorted(index.keys() - expected.keys()):
        refuse("unexpected_branch", _coordinate(next(iter(index[branch].values()))))


def _read_assignments(documents, pins, inventory):
    document = documents["assignment"]

    def refuse(reason, coordinate):
        raise BankRefusal(reason, source="assignment", sha256=pins["assignment"], coordinate=coordinate,
                          terminals=_reported_terminals(documents, coordinate.get("assignment_id")))

    try:
        _shape(document, ("schema", "origin", "assignments"), "assignment manifest")
        if (document["schema"], document["origin"]) != (ASSIGNMENT_SCHEMA, "fixture"):
            raise ValueError("public modality assignment manifest required")
        rows = _sequence(document["assignments"])
    except ValueError as error:
        refuse(str(error), {})

    assignments, index = {}, {}
    seen_resets = {"namespace": {}, "reset_sha256": {}}
    for row in rows:
        coordinate = _coordinate(row) if isinstance(row, dict) else {}
        resets = row.get("resets") if isinstance(row, dict) else None
        if isinstance(resets, dict):
            for side in SIDES:
                reset = resets.get(side)
                if not isinstance(reset, dict):
                    continue
                for field, seen in seen_resets.items():
                    value = reset.get(field)
                    if _label(value):
                        location = {**coordinate, "side": side, "reset_sha256": reset.get("reset_sha256")}
                        if value in seen:
                            refuse("reused_reset", {**location, "reused_field": field, "first_use": seen[value]})
                        seen[value] = location
        try:
            _assignments({**document, "assignments": [row]})
        except ValueError as error:
            refuse(str(error), coordinate)
        identity = row["assignment_id"]
        if identity in assignments:
            refuse("duplicate_assignment_id", coordinate)
        branch = index.setdefault(_branch(coordinate), {})
        if row["modality"] in branch:
            refuse("duplicate_branch_modality", coordinate)
        assignments[identity] = row
        branch[row["modality"]] = row

    _check_assignment_scope(index, inventory, refuse)
    return assignments, index


def _journal_coordinate(document, side, assignments, assignment_pin, canary):
    """Narrow a reducer input refusal to a replay and, when possible, a tick."""
    rows = document.get("replays") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        return {"side": side}
    try:
        _journal({**document, "replays": []}, side, assignments, assignment_pin, canary)
    except ValueError:
        return {"side": side}

    seen = set()
    for replay_index, row in enumerate(rows):
        identity = row.get("assignment_id") if isinstance(row, dict) else None
        location = {"side": side, "replay_index": replay_index}
        if _label(identity) and identity in assignments:
            location = {"side": side, **_coordinate(assignments[identity])}
            if identity in seen:
                return location
            seen.add(identity)
        try:
            _journal({**document, "replays": [row]}, side, assignments, assignment_pin, canary)
        except ValueError:
            occurrences = row.get("occurrences") if isinstance(row, dict) else None
            if isinstance(occurrences, list):
                try:
                    _journal({**document, "replays": [{**row, "occurrences": []}]},
                             side, assignments, assignment_pin, canary)
                except ValueError:
                    return location
                for occurrence in occurrences:
                    try:
                        _journal({**document, "replays": [{**row, "occurrences": [occurrence]}]},
                                 side, assignments, assignment_pin, canary)
                    except ValueError:
                        if isinstance(occurrence, dict) and type(occurrence.get("tick")) is int:
                            location["tick"] = occurrence["tick"]
                        break
            return location
    return {"side": side}


def read_public_bank(assignment, original, reconstruction, *, origin, canary):
    """Check independent input pins, the frozen denominator and journal admission."""
    if origin != "fixture":
        raise BankRefusal(LIVE, status="INCOMPLETE")
    if not _label(canary):
        raise BankRefusal("independently supplied public fixture truth canary required")
    inventory = _open("inventory", (INVENTORY, INVENTORY_SHA256))
    sources = dict(zip(INPUTS, (assignment, original, reconstruction), strict=True))
    documents = {name: _open(name, source) for name, source in sources.items()}
    pins = {name: source[1] for name, source in sources.items()}
    assignments, branches = _read_assignments(documents, pins, inventory)
    for side in SIDES:
        document = documents[side]
        try:
            journal = _journal(document, side, assignments, pins["assignment"], canary)
        except ValueError as error:
            coordinate = _journal_coordinate(document, side, assignments, pins["assignment"], canary)
            raise BankRefusal(str(error), source=side, sha256=pins[side], coordinate=coordinate,
                              terminals=_reported_terminals(documents, coordinate.get("assignment_id"))) from error
        for missing in sorted(assignments.keys() - journal.keys()):
            raise BankRefusal("replay_terminal_AUSENTE", source=side, sha256=pins[side], status="INCOMPLETE",
                              coordinate={**_coordinate(assignments[missing]), "side": side},
                              terminals=_reported_terminals(documents, missing))

    return {
        "inventory_sha256": INVENTORY_SHA256, "source_sha256": inventory["source_sha256"], "input_sha256": pins,
        "coverage": {"branches": len(branches),
                     "assigned_by_modality": dict(Counter(row["modality"] for row in assignments.values()))},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--phase-verification")
    parser.add_argument("--runner-verification-sha256")
    parser.add_argument("--modality-canary")
    for name in INPUTS:
        parser.add_argument(f"--modality-{name}")
        parser.add_argument(f"--modality-{name}-sha256")
    args = parser.parse_args(argv)
    bank = {"schema": SCHEMA, "scaler": "D4_BANK", "origin": "fixture", "promotion": False,
            "G15": ABSENT, "ORACLE-F": ABSENT, "heldout_scoring": ABSENT}
    report = {"gates": gate_dispositions(origin=args.origin), "bank": bank}
    try:
        if args.origin != "fixture":
            raise BankRefusal(LIVE, status="INCOMPLETE")
        if args.phase_verification is not None or args.runner_verification_sha256 is not None:
            raise BankRefusal("held-out custody inputs are outside public bank qualification", status="INCOMPLETE")
        sources = [(getattr(args, f"modality_{name}"), getattr(args, f"modality_{name}_sha256")) for name in INPUTS]
        if not args.modality_canary or any(not all(source) for source in sources):
            parser.error("public bank requires pinned assignment, original and reconstruction journals and a canary")
        bank.update(read_public_bank(*sources, origin=args.origin, canary=args.modality_canary))
    except BankRefusal as error:
        bank.update(status=error.status, reason=str(error))
        if error.offense is not None:
            bank["offense"] = error.offense
    else:
        command = [sys.executable, "-B", "-m", "game.qualify", "--origin", args.origin,
                   "--require-modality", "--modality-canary", args.modality_canary]
        for name, (path, pin) in zip(INPUTS, sources, strict=True):
            command.extend((f"--modality-{name}", path, f"--modality-{name}-sha256", pin))
        output = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        if output.returncode != 3:
            bank.update(status="FAIL", reason=f"unexpected modality reducer exit {output.returncode}")
        else:
            report["modality"] = json.loads(output.stdout)["modality"]
            bank["status"] = report["modality"]["status"]
    print(json.dumps(report, sort_keys=True))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
