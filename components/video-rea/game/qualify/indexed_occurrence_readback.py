# SPDX-License-Identifier: AGPL-3.0-only
"""Build and reopen a verifier-owned index of public modality occurrences."""
from bisect import bisect_left
from hashlib import sha256

from factory.re_factory.kernel import MAX_JSON_BYTES, canonical_s

from .custody import fixture_only
from .modality import SIDES, _assignments, _bank_status, _compare, _integer, _journal, _label, _read

INDEX_SCHEMA = "rea.game.modality_occurrence_index/v1"


def _source_index(assignment, original, reconstruction, *, origin, canary):
    """Return the index and reopened journals."""
    fixture_only(origin)
    if not _label(canary):
        raise ValueError("independent public fixture truth canary required")

    assignment_pin = assignment[1]
    assignments = _assignments(_read(*assignment))
    sources = dict(zip(SIDES, (original, reconstruction), strict=True))
    journals = {side: _journal(_read(*source), side, assignments, assignment_pin, canary)
                for side, source in sources.items()}
    cases = {}
    for identity, assigned in assignments.items():
        replays = {side: journal.get(identity) for side, journal in journals.items()}
        ticks = {side: [row["tick"] for row in replay["occurrences"]] if replay else []
                 for side, replay in replays.items()}
        assigned_ticks = [row["tick"] for row in assigned["occurrences"]]
        timeline = set(assigned_ticks).union(*ticks.values())
        boundaries = [{"tick": tick, "offsets": {side: bisect_left(rows, tick) for side, rows in ticks.items()}}
                      for tick in sorted(timeline)]
        boundaries.append({"tick": None, "offsets": {side: len(rows) for side, rows in ticks.items()}})

        cases[identity] = {
            "fixture": assigned["fixture"], "modality": assigned["modality"], "resets": assigned["resets"],
            "replay_present": {side: replay is not None for side, replay in replays.items()},
            "boundaries": boundaries,
            **_compare(assigned, replays),
        }
    return {
        "schema": INDEX_SCHEMA, "origin": "fixture", "promotion": False,
        "input_sha256": {"assignment": assignment_pin, **{side: source[1] for side, source in sources.items()}},
        "cases": cases,
    }, journals


def _index_bytes(index):
    raw = canonical_s(index)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("public occurrence index exceeds the JSON size limit")
    return raw


def build_occurrence_index(assignment, original, reconstruction, *, origin, canary):
    """Return the index and the raw SHA-256 of its canonical profile-S JSON bytes."""
    index, _ = _source_index(assignment, original, reconstruction, origin=origin, canary=canary)
    raw = _index_bytes(index)
    return {"index": index, "index_sha256": sha256(raw).hexdigest()}


def qualify_indexed_occurrences(assignment, original, reconstruction, index, assignment_id, boundary, *, origin, canary):
    """Qualify the rebuilt bank and read a selected zero-based boundary, including the end."""
    expected, journals = _source_index(assignment, original, reconstruction, origin=origin, canary=canary)
    supplied = _read(*index)
    # A self-consistent digest authenticates bytes only. Rebuild the complete
    # table against the independent pins, including unrequested branches.
    if canonical_s(supplied) != canonical_s(expected):
        raise ValueError("occurrence index does not match the pinned assignment and journals")

    cases = expected["cases"]
    if not _label(assignment_id) or assignment_id not in cases:
        raise ValueError("unknown indexed assignment")
    case = cases[assignment_id]
    if not _integer(boundary) or boundary >= len(case["boundaries"]):
        raise ValueError("indexed boundary is out of range")

    position = case["boundaries"][boundary]
    before, after = {}, {}
    for side, journal in journals.items():
        replay = journal.get(assignment_id)
        rows = replay["occurrences"] if replay else []
        offset = position["offsets"][side]
        before[side], after[side] = rows[:offset], rows[offset:]
    readback = {
        "assignment_id": assignment_id, "fixture": case["fixture"], "modality": case["modality"],
        "index_sha256": index[1], "input_sha256": expected["input_sha256"],
        "boundary": {"ordinal": boundary, **position},
        "resets": {side: case["resets"][side] if case["replay_present"][side] else None for side in SIDES},
        "replay_present": case["replay_present"], "terminals": case["terminals"],
        "incomplete_completed_sides": case["incomplete_completed_sides"],
        "verdict": case["verdict"], "first_divergence": case["first_divergence"],
        "verified_prefix_occurrences": case["verified_prefix_occurrences"],
        "occurrences_before_boundary": before, "occurrences_from_boundary": after,
    }
    return {"status": _bank_status(cases.values()), "indexed_readback": readback}


def read_indexed_occurrences(assignment, original, reconstruction, index, assignment_id, boundary, *, origin, canary):
    """Return one branch's readback, including offsets, divergence and coverage."""
    return qualify_indexed_occurrences(
        assignment, original, reconstruction, index, assignment_id, boundary, origin=origin, canary=canary
    )["indexed_readback"]
