# SPDX-License-Identifier: AGPL-3.0-only
"""Reduce independently pinned public replay journals against a frozen assignment tape.

Each assignment fixes a fixture coordinate, a modality, two reset receipts, and
an ordered tape of ticks and Wender steps. Only visual arms carry presentation
coordinates. Only binary arms carry build bindings and binary byte extents.
Journals are separate, role-bound records of the resets, terminals and
observed occurrences. The reader opens only the three supplied JSON records.
"""
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from stat import S_ISREG

from factory.re_factory.kernel import decode_json
from factory.re_factory.kernel.profiles import MAX_JSON_BYTES, is_sha256

from .custody import _contains_canary, fixture_only

ASSIGNMENT_SCHEMA = "rea.game.modality_assignment/v1"
JOURNAL_SCHEMA = "rea.game.modality_journal/v1"
RESULT_SCHEMA = "rea.game.modality_result/v1"
SIDES = ("original", "reconstruction")
MODALITIES = {
    "vision-only": ("vision",),
    "binary-only": ("binary",),
    "joined": ("vision", "binary"),
}
TERMINALS = {"completed", "failed", "refused", "timeout", "unknown", "cancelled", "missing_replay"}
PRESENTATION = ("frame_index", "pts_ticks", "duration_ticks", "time_base")
ABSTAIN = "abstain"


def _shape(row, fields, context):
    if type(row) is not dict:
        raise ValueError(f"{context}: expected an object")
    unexpected = row.keys() - set(fields)
    if unexpected:
        raise ValueError(f"{context}: unexpected fields {', '.join(sorted(unexpected))}")
    if set(fields) - row.keys():
        raise ValueError(f"{context}: missing required fields")


def _label(value):
    return isinstance(value, str) and bool(value.strip())


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _sequence(rows, *, by=None):
    if not isinstance(rows, list):
        raise ValueError("expected an ordered array")
    if by is None:
        return rows
    previous = -1
    for row in rows:
        if type(row) is not dict or not _integer(row.get(by)) or row[by] <= previous:
            raise ValueError(f"expected unique increasing {by} coordinates")
        previous = row[by]
    return rows


def _presentation(row):
    _shape(row, PRESENTATION, "presentation")
    base = row["time_base"]
    _shape(base, ("numerator", "denominator"), "time_base")
    if (not _integer(row["frame_index"]) or type(row["pts_ticks"]) is not int
            or (row["duration_ticks"] is not None and not _integer(row["duration_ticks"], 1))
            or not all(_integer(value, 1) for value in base.values())):
        raise ValueError("invalid presentation coordinates")


def _actions(rows):
    for row in _sequence(rows, by="step"):
        _shape(row, ("step", "action_sha256"), "Wender action")
        if not is_sha256(row["action_sha256"]):
            raise ValueError("invalid Wender action digest")


def _vision(row):
    _shape(row, ("presentation", "rgb_sha256", "widget", "effect_sha256"), "vision evidence")
    _presentation(row["presentation"])
    if not all(is_sha256(row[key]) for key in ("rgb_sha256", "effect_sha256")):
        raise ValueError("invalid vision evidence digest")
    widget = row["widget"]
    if widget is not None:
        _shape(widget, ("id", "bbox_px"), "widget")
        box = widget["bbox_px"]
        if (not _label(widget["id"]) or not isinstance(box, list) or len(box) != 4
                or not all(_integer(value, int(index >= 2)) for index, value in enumerate(box))):
            raise ValueError("invalid widget identity or bounds")


def _binary(row, build):
    _shape(row, ("build_sha256", "offset", "length", "effect_sha256"), "binary evidence")
    if row["build_sha256"] != build:
        raise ValueError("binary evidence build does not bind the assigned reset")
    if (not is_sha256(row["effect_sha256"]) or not _integer(row["offset"])
            or not _integer(row["length"], 1)):
        raise ValueError("invalid binary extent or effect digest")


def _read(path, pin):
    if not is_sha256(pin):
        raise ValueError("independently supplied SHA-256 pin required")
    path = Path(path)
    if not S_ISREG(path.stat().st_mode):
        raise ValueError("pinned public fixture input is not a regular file")
    with path.open("rb") as source:
        raw = source.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("pinned public fixture exceeds the JSON size limit")
    if sha256(raw).hexdigest() != pin:
        raise ValueError("pinned public fixture digest mismatch")
    return decode_json(raw, profile="S")


def _assignments(document):
    _shape(document, ("schema", "origin", "assignments"), "assignment manifest")
    if document["schema"] != ASSIGNMENT_SCHEMA or document["origin"] != "fixture":
        raise ValueError("public modality assignment manifest required")
    assignments, namespaces, reset_pins = {}, set(), set()
    for row in _sequence(document["assignments"]):
        arm = row.get("modality") if type(row) is dict else None
        if not isinstance(arm, str) or arm not in MODALITIES:
            raise ValueError("unknown modality arm")
        streams = MODALITIES[arm]
        fields = ("assignment_id", "modality", "fixture", "resets", "occurrences")
        _shape(row, (*fields, "builds") if "binary" in streams else fields, f"{arm} assignment")
        identity = row["assignment_id"]
        if not _label(identity) or identity in assignments:
            raise ValueError("invalid or duplicate assignment identity")
        fixture = row["fixture"]
        _shape(fixture, ("family", "case_id", "arm"), "public fixture coordinate")
        if (fixture["family"] not in ("WIDE", "synth_game")
                or not all(_label(fixture[key]) for key in ("case_id", "arm"))):
            raise ValueError("expected a WIDE or synth_game fixture coordinate")
        if "binary" in streams:
            _shape(row["builds"], SIDES, "assigned builds")
            if not all(is_sha256(pin) for pin in row["builds"].values()):
                raise ValueError("invalid assigned build digest")

        _shape(row["resets"], SIDES, "assigned resets")
        for reset in row["resets"].values():
            _shape(reset, ("namespace", "generation", "reset_sha256", "state_sha256"), "reset")
            namespace, pin = reset["namespace"], reset["reset_sha256"]
            if (not _label(namespace) or namespace in namespaces or not is_sha256(pin)
                    or pin in reset_pins or not _integer(reset["generation"])
                    or not is_sha256(reset["state_sha256"])):
                raise ValueError("independent resets and namespaces required for each assigned replay")
            namespaces.add(namespace)
            reset_pins.add(pin)
        if row["resets"]["original"]["state_sha256"] != row["resets"]["reconstruction"]["state_sha256"]:
            raise ValueError("assigned resets start from different fixture states")

        tape = _sequence(row["occurrences"], by="tick")
        if not tape:
            raise ValueError("empty assigned occurrence tape")
        last_step = -1
        last_frame = -1
        for occurrence in tape:
            fields = ("tick", "actions")
            _shape(occurrence, (*fields, "presentation") if "vision" in streams else fields, f"{arm} tape")
            _actions(occurrence["actions"])
            for action in occurrence["actions"]:
                if action["step"] <= last_step:
                    raise ValueError("Wender steps must increase across the tape")
                last_step = action["step"]
            if "vision" in streams:
                _presentation(occurrence["presentation"])
                frame = occurrence["presentation"]["frame_index"]
                if frame <= last_frame:
                    raise ValueError("presentation occurrences must be ordered by frame_index")
                last_frame = frame
        assignments[identity] = row
    if not assignments:
        raise ValueError("empty assignment denominator")
    return assignments


def _journal(document, side, assignments, assignment_pin, canary):
    if side == "reconstruction" and _contains_canary(document, canary):
        raise ValueError("fixture truth canary in reconstruction prediction")
    _shape(document, ("schema", "origin", "side", "assignment_sha256", "replays"), f"{side} journal")
    if (document["schema"] != JOURNAL_SCHEMA or document["origin"] != "fixture"
            or document["side"] != side or document["assignment_sha256"] != assignment_pin):
        raise ValueError(f"{side} journal does not bind the assigned side and manifest")
    replays = {}
    for row in _sequence(document["replays"]):
        _shape(row, ("assignment_id", "reset", "terminal", "occurrences"), f"{side} replay")
        identity = row["assignment_id"]
        if not _label(identity) or identity not in assignments or identity in replays:
            raise ValueError(f"{side}: foreign or duplicate replay assignment")
        assigned = assignments[identity]
        _shape(row["reset"], assigned["resets"][side], f"{side} reset")
        if not _integer(row["reset"]["generation"]) or row["reset"] != assigned["resets"][side]:
            raise ValueError(f"{side} replay reset does not match the frozen assignment")
        terminal = row["terminal"]
        if not isinstance(terminal, str) or terminal not in TERMINALS:
            raise ValueError(f"{side}: invalid or unrecorded replay terminal")
        occurrences = _sequence(row["occurrences"], by="tick")
        if terminal == "missing_replay" and occurrences:
            raise ValueError(f"{side}: missing replay carries occurrences")
        arm = assigned["modality"]
        streams = MODALITIES[arm]
        for occurrence in occurrences:
            _shape(occurrence, ("tick", "actions", "event_t_us", *streams), f"{arm} {side} occurrence")
            _actions(occurrence["actions"])
            if occurrence["event_t_us"] is not None and not _integer(occurrence["event_t_us"]):
                raise ValueError("invalid event_t_us")
            if "vision" in streams:
                _vision(occurrence["vision"])
            if "binary" in streams:
                _binary(occurrence["binary"], assigned["builds"][side])
        replays[identity] = row
    return replays


def _difference(field, expected, observed, *, side=None, **details):
    return {"field": field, "expected": expected, "observed": observed,
            **({"side": side} if side else {}), **details}


def _action_difference(expected, observed, side):
    for wanted, found in zip_longest(expected, observed):
        if wanted != found:
            steps = [row["step"] for row in (wanted, found) if row is not None]
            step = min(steps)
            return _difference("wender_action",
                               wanted if wanted and wanted["step"] == step else None,
                               found if found and found["step"] == step else None,
                               side=side, step=step)
    return None


def _assigned_occurrence_difference(scheduled, observed, streams, side):
    if "vision" in streams:
        for field in PRESENTATION:
            wanted = scheduled["presentation"][field]
            value = observed["vision"]["presentation"][field]
            if wanted != value:
                return _difference(f"presentation.{field}", wanted, value, side=side)
    return _action_difference(scheduled["actions"], observed["actions"], side)


def _original_tape_difference(assignment, original):
    """Check the completed original's entire tape across a reconstruction refusal."""
    streams = MODALITIES[assignment["modality"]]
    for scheduled, observed in zip_longest(assignment["occurrences"], original["occurrences"]):
        expected_tick = scheduled["tick"] if scheduled is not None else None
        observed_tick = observed["tick"] if observed is not None else None
        if expected_tick != observed_tick:
            return _difference("tick", expected_tick, observed_tick, side="original")
        issue = _assigned_occurrence_difference(scheduled, observed, streams, "original")
        if issue:
            return {"tick": expected_tick, **issue}
    return None


def _occurrence_difference(scheduled, original, reconstruction, streams):
    for side, observed in zip(SIDES, (original, reconstruction), strict=True):
        issue = _assigned_occurrence_difference(scheduled, observed, streams, side)
        if issue:
            return issue
        if streams == MODALITIES["joined"]:
            vision, binary = observed["vision"], observed["binary"]
            if vision["effect_sha256"] != binary["effect_sha256"]:
                return _difference("same_build_effect_conflict", vision["effect_sha256"],
                                   binary["effect_sha256"], side=side, binary_evidence=binary)

    if original["event_t_us"] != reconstruction["event_t_us"]:
        return _difference("event_t_us", original["event_t_us"], reconstruction["event_t_us"])
    if "vision" in streams:
        a, b = original["vision"], reconstruction["vision"]
        if a["rgb_sha256"] != b["rgb_sha256"]:
            return _difference("vision.rgb_sha256", a["rgb_sha256"], b["rgb_sha256"])
        if a["widget"] != b["widget"]:
            if a["widget"] is None or b["widget"] is None:
                return _difference("vision.widget", a["widget"], b["widget"])
            field = "id" if a["widget"]["id"] != b["widget"]["id"] else "bbox_px"
            return _difference(f"vision.widget.{field}", a["widget"][field], b["widget"][field])
    for stream in streams:
        a, b = original[stream]["effect_sha256"], reconstruction[stream]["effect_sha256"]
        if a != b:
            return _difference(f"{stream}.effect_sha256", a, b)
    return None


def _incomplete_completed_sides(assigned_ticks, replay_ticks, terminals):
    """Check full tick coverage independently of the comparator's prefix."""
    return [side for side in SIDES
            if terminals[side] == "completed" and replay_ticks[side] != assigned_ticks]


def _first_divergence(tape, observed, streams, terminals):
    verified = 0
    for tick in sorted(tape.keys() | observed[0].keys() | observed[1].keys()):
        scheduled = tape.get(tick)
        a, b = (rows.get(tick) for rows in observed)
        verdict = "mismatch"
        if scheduled is None:
            issue = _difference("unexpected_occurrence", None, [side for side, row in zip(SIDES, (a, b))
                                                                 if row is not None])
        elif a is None or b is None:
            missing = [side for side, row in zip(SIDES, (a, b)) if row is None]
            statuses = [terminals[side] for side in missing]
            field = "missing_replay" if "missing_replay" in statuses else "missing_occurrence"
            issue = _difference(field, tick, None, missing_sides=missing)
            if "completed" not in statuses:
                verdict = ABSTAIN
        else:
            issue = _occurrence_difference(scheduled, a, b, streams)
        if issue:
            coordinates = {}
            if "vision" in streams:
                coordinates = {"scheduled_presentation": scheduled["presentation"] if scheduled else None,
                               "observed_presentations": {
                                   side: row["vision"]["presentation"] if row else None
                                   for side, row in zip(SIDES, (a, b))}}
            return verdict, verified, {"tick": tick, **coordinates, **issue}
        verified += 1
    a, b = (terminals[side] for side in SIDES)
    if a != b:
        return ABSTAIN, verified, _difference("terminal", a, b, tick=next(reversed(tape)))
    return ("match" if a == "completed" else ABSTAIN), verified, None


def _compare(assignment, replays):
    tape = {row["tick"]: row for row in assignment["occurrences"]}
    observed = [{row["tick"]: row for row in replays[side]["occurrences"]} if replays[side] else {}
                for side in SIDES]
    terminals = {side: replay["terminal"] if replay else "missing_replay" for side, replay in replays.items()}
    replay_ticks = {side: list(rows) for side, rows in zip(SIDES, observed, strict=True)}
    incomplete = _incomplete_completed_sides(list(tape), replay_ticks, terminals)
    verdict, prefix, issue = _first_divergence(tape, observed, MODALITIES[assignment["modality"]], terminals)
    return {
        "terminals": terminals,
        "incomplete_completed_sides": incomplete,
        "verdict": "mismatch" if incomplete else verdict,
        "verified_prefix_occurrences": prefix,
        "first_divergence": issue,
    }


def _bank_status(cases):
    verdicts = {case["verdict"] for case in cases}
    if "mismatch" in verdicts:
        return "FAIL"
    if ABSTAIN in verdicts:
        return "INCOMPLETE"
    return "PASS"


def qualify_public_modality(assignment, original, reconstruction, *, origin, canary):
    """Compare the three (path, raw SHA-256 pin) pairs without opening live inputs."""
    fixture_only(origin)
    if not _label(canary):
        raise ValueError("independent public fixture truth canary required")
    assignment_pin = assignment[1]
    assignments = _assignments(_read(*assignment))
    journals, readback = {}, {}
    for side, source in zip(SIDES, (original, reconstruction), strict=True):
        try:
            document = _read(*source)
        except FileNotFoundError:
            journals[side] = {}
            readback[side] = "AUSENTE"
        else:
            journals[side] = _journal(document, side, assignments, assignment_pin, canary)
            readback[side] = "reopened"

    arms = {}
    for identity, assigned in assignments.items():
        arm = assigned["modality"]
        replays = {side: journal.get(identity) for side, journal in journals.items()}
        arms.setdefault(arm, []).append({
            "assignment_id": identity, "fixture": assigned["fixture"],
            "resets": {side: replay["reset"] if replay else None for side, replay in replays.items()},
            "scheduled_occurrences": len(assigned["occurrences"]),
            **_compare(assigned, replays),
        })
    status = _bank_status(case for cases in arms.values() for case in cases)
    return {
        "schema": RESULT_SCHEMA, "reducer": "D4_REDUCER", "origin": "fixture", "promotion": False, "status": status,
        "G15": "AUSENTE", "heldout_scoring": "AUSENTE", "medicion_gain": "AUSENTE",
        "input_sha256": {"assignment": assignment_pin, "original": original[1], "reconstruction": reconstruction[1]},
        "journal_readback": readback,
        "arms": {
            arm: {"allowed_inputs": ["reset", "terminal", "tick", "actions", "event_t_us", *MODALITIES[arm]],
                  "assigned": len(cases),
                  "scheduled_occurrences": sum(case["scheduled_occurrences"] for case in cases),
                  "verified_prefix_occurrences": sum(case["verified_prefix_occurrences"] for case in cases),
                  "verdict_counts": dict(Counter(case["verdict"] for case in cases)),
                  "terminal_counts": {side: dict(Counter(case["terminals"][side] for case in cases)) for side in SIDES},
                  "cases": cases}
            for arm, cases in arms.items()
        },
    }
