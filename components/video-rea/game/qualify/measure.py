# SPDX-License-Identifier: AGPL-3.0-only
"""Observation and replay quality guards keyed by family and resolution."""
from collections import Counter, defaultdict

from factory.re_factory.kernel import decode_json
from factory.re_factory.kernel.profiles import is_sha256, sha256_rea_pin
from game.replay.rule_witnesses import reopen_event
from game.replay.simulator import first_divergence

from .custody import fixture_only
from .replay_coverage import (OCCURRENCE_FIELDS, PUBLIC_SCHEDULE_SHA256, V1_RECEIPT_SHA256, bind_reference,
                              case_key, occurrence_difference, public_replay_trace, reopen_schedule)

CELLS = ("Q-REA-4", "Q-REA-6", "Q-REA-7")
FIELDS = ("occurrences", "events", "trajectories", "unresolved", "tracks")


def _index(rows, *, allow_empty_occurrences=False):
    result = {}
    for row in rows:
        key = case_key(row)
        if not allow_empty_occurrences and not row["occurrences"]:
            raise ValueError("empty observation occurrence scope")
        if key in result:
            raise ValueError("duplicate scheduled observation")
        result[key] = row
    return result


def _counts(row):
    detected = Counter(d["role"] for occ in row["occurrences"] for d in occ["detections"])
    associated = Counter(sample["role"] for sample in row["trajectories"])
    return {"occurrences": len(row["occurrences"]), "events": len(row["events"]),
            "trajectory_samples": len(row["trajectories"]), "unresolved": len(row["unresolved"]),
            "roles": {role: {"detected": detected[role], "associated": associated[role]}
                      for role in sorted(detected.keys() | associated.keys())}}


def _track_closure_verified(row, catalog):
    if not row["tracks"]:
        return True
    records = row.get("records")
    if not isinstance(records, dict):
        return False
    try:
        for track in row["tracks"]:
            catalog.validate_closure("rea.game.sprite_track/v1", track, records)
    except (TypeError, ValueError):
        return False
    return True


def _reopen_event_witnesses(wanted, offered, source, catalog):
    """Return reopened events in offered order and the earliest scheduled witness failure."""
    if not offered["events"]:
        return [], None
    scheduled = {row["frame_index"]: (tick, row) for tick, row in enumerate(wanted["occurrences"])}
    source_sha256 = sha256_rea_pin(source).sha256
    verified = []
    first = None
    for event_index, event in enumerate(offered["events"]):
        position = None
        try:
            index = event["record"]["provenance"]["frame_index"]
            if type(index) is not int:
                raise ValueError("event frame index must be an integer")
            position = scheduled[index]
            _, occurrence = position
            witness = reopen_event(offered, event, occurrence, source_sha256).witness
            records = offered["records"]
            for field, schema in (("frame", "rea.frame/v1"), ("recording", "rea.video_source/v1")):
                link = witness[field]
                if link.keys() != {"schema", "sha256"} or link["schema"] != schema:
                    raise ValueError("invalid typed event witness reference")
                catalog.validate(schema, records[link["sha256"]])
            if sha256_rea_pin(witness["clock"]) != sha256_rea_pin(occurrence["clock"]):
                raise ValueError("event witness clock differs from the scheduled clock")
            _check_preceding_witness(event["preceding_witness"], witness, scheduled.get(index - 1), records, catalog)
        except (KeyError, TypeError, ValueError):
            if position is None and event_index < len(wanted["events"]):
                # Use the reference event's coordinate when offered provenance is unreadable.
                index = wanted["events"][event_index]["record"]["provenance"]["frame_index"]
                position = scheduled[index]
            tick, occurrence = position if position is not None else (len(scheduled), None)
            if first is None or tick < first["tick"]:
                coordinate = None if occurrence is None else {
                    **{field: occurrence[field] for field in OCCURRENCE_FIELDS}, "time_base": wanted["time_base"]}
                first = {"tick": tick, "field": "event_witness", "event_index": event_index,
                         "transition": event.get("transition") if isinstance(event, dict) else None,
                         "occurrence": coordinate}
        else:
            verified.append(event)
    return verified, first


def _check_preceding_witness(preceding, witness, position, records, catalog):
    if (position is None) != (preceding is None):
        raise ValueError("preceding witness does not match scheduled frame coverage")
    if preceding is None:
        return
    _, occurrence = position
    link = preceding["frame"]
    frame = records[link["sha256"]]
    catalog.validate("rea.frame/v1", frame)
    provenance = preceding["occurrence"]
    if (preceding["origin"] != "frame" or preceding["recording"] != witness["recording"]
            or preceding["lineage_sha256"] != witness["lineage_sha256"]
            or link != {"schema": "rea.frame/v1", "sha256": sha256_rea_pin(frame).sha256}
            or provenance != frame["provenance"] or provenance["label"] != "observed"
            or provenance["video_sha256"] != witness["lineage_sha256"]
            or provenance["frame_index"] != occurrence["frame_index"]
            or provenance["frame_sha256"] != occurrence["file_sha256"]
            or sha256_rea_pin(preceding["clock"]) != sha256_rea_pin(occurrence["clock"])):
        raise ValueError("preceding witness does not bind the scheduled occurrence")


def compare_observations(reference, candidate, *, origin, replay_reference=None, replay_candidate=None):
    """Compare observations and any optional simulator traces supplied by the caller."""
    fixture_only(origin)
    replays = replay_reference if replay_reference is not None else {}
    replay_offers = replay_candidate if replay_candidate is not None else {}
    return _compare(reference, candidate, replays, replay_offers)


def qualify_public_replay(v1, receipt_sha256, candidate_v1, candidate_receipt_sha256, *, origin, prep, visual,
                          replay_reference=None, replay_candidate=None):
    """Reopen both prediction receipts and score both replays on the pinned public schedule."""
    fixture_only(origin)
    if receipt_sha256 != V1_RECEIPT_SHA256:
        raise ValueError("accepted V1 public prediction receipt pin required")
    if not candidate_v1:
        raise ValueError("V1 candidate prediction directory AUSENTE")
    candidate = readback_v1(candidate_v1, candidate_receipt_sha256, origin=origin)
    schedule, pins = reopen_schedule(prep, visual, origin=origin)
    reference = readback_v1(v1, receipt_sha256, origin=origin)
    from game.scene.fixture_inputs import pinned_bytes
    from game.scene.fixture_v1 import PUBLIC_CAMERA_CASE, check_public_camera

    readback = decode_json(pinned_bytes(prep, "READBACK.json", pins["READBACK.json"]), profile="R")
    camera_reference = readback[PUBLIC_CAMERA_CASE]["reference"]
    for row in reference:
        if row["case_id"] == PUBLIC_CAMERA_CASE:
            check_public_camera(row["scene"], camera_reference[row["arm"]])
    replays = replay_reference if replay_reference is not None else {}
    replay_offers = replay_candidate if replay_candidate is not None else {}
    report = _compare(reference, candidate, replays, replay_offers, schedule=schedule)
    report["replay_required"] = True
    report["public_schedule"] = {
        "sha256": PUBLIC_SCHEDULE_SHA256,
        "source_pins": pins, "v1_receipt_sha256": receipt_sha256,
    }
    complete = all(row["oracle_verified"] == row["scheduled"] for row in report["strata"])
    report["fixture_status"] = "PASS" if complete else "FAIL"
    return report


def _compare(reference, candidate, replays, replay_offers, *, schedule=None):
    from game.scene.fixture_inputs import contract_catalog
    from game.scene.fixture_v1 import PUBLIC_CAMERA_CASE, camera_inventory_difference

    required = schedule is not None
    refs = _index(reference)
    offers = _index(candidate, allow_empty_occurrences=required)
    scopes = schedule.keys() if required else refs.keys()
    if not scopes or scopes != refs.keys() or offers.keys() - scopes:
        raise ValueError("foreign or incomplete measurement scope")
    replay_scope = scopes if required else replays.keys()
    if replays.keys() - scopes or replay_offers.keys() - replay_scope:
        raise ValueError("foreign replay measurement scope")
    catalog = contract_catalog()
    strata = defaultdict(list)
    for key in sorted(scopes):
        wanted = refs[key]
        offered = offers.get(key)
        source = schedule[key] if required else wanted["source_manifest"]
        if required:
            expected = public_replay_trace(wanted)
            bind_reference(source, wanted, expected)
            scheduled = [state["occurrence"] for state in expected["states"]]
        event_issue, camera_issue = None, None
        verified_events = None
        failed = []
        if offered is None:
            failed.append("missing_case")
        else:
            if (offered["world_scale"] != {"status": "AUSENTE", "value": None}
                    or wanted["world_scale"] != offered["world_scale"]):
                failed.append("unwitnessed_scale")
            for field in ("source_manifest", "time_base", *FIELDS):
                if sha256_rea_pin(wanted[field]) != sha256_rea_pin(offered[field]):
                    failed.append(field)
            if not failed and not _track_closure_verified(offered, catalog):
                failed.append("records")
            verified_events, event_issue = _reopen_event_witnesses(wanted, offered, source, catalog)
            if event_issue is not None:
                failed.append("event_witness")
            if required and key[3] == PUBLIC_CAMERA_CASE:
                camera_difference = camera_inventory_difference(wanted["scene"], offered.get("scene"))
                if camera_difference is not None:
                    tick, field = camera_difference
                    camera_issue = {"tick": tick, "field": field,
                                    "occurrence": scheduled[tick] if tick < len(scheduled) else None}
                    failed.append("camera_inventory")
        coverage, difference = {}, None
        if required:
            observation_issue = _observation_issue(expected, offered, failed, scheduled, verified_events,
                                                   event_issue, camera_issue)
            failures = {}
            for side, traces in (("reference", replays), ("candidate", replay_offers)):
                issue = occurrence_difference(expected, traces.get(key))
                if issue is not None:
                    failures[side] = issue
            if failures:
                side = min(failures, key=lambda arm: _occurrence_position(scheduled, failures[arm]))
                difference = {**failures[side], "side": side}
                failed.append("missing_replay" if any(issue["field"] == "missing_replay"
                                                       for issue in failures.values()) else "replay")
            coverage = {"scheduled_occurrences": len(scheduled), "replay_failures": failures,
                        "first_observation_divergence": observation_issue,
                        "verified_prefix_occurrences": min(
                            _occurrence_position(scheduled, issue) for issue in (difference, observation_issue))}
        elif key in replays:
            if key not in replay_offers:
                failed.append("missing_replay")
            else:
                difference = first_divergence(replays[key], replay_offers[key])
                if difference is not None:
                    failed.append("replay")
        strata[key[:3]].append({"case_id": key[3], "arm": key[4],
                                "oracle_verified": not failed, "failed_guards": failed,
                                "reference": _counts(wanted),
                                "candidate": None if offered is None else _counts(offered),
                                "first_event_witness_divergence": event_issue,
                                "first_replay_divergence": difference, **coverage})
    return {"origin": "fixture", "promotion": False, "cells": list(CELLS),
            "measure_contract": "AUSENTE", "calibrated_floor": "AUSENTE",
            "performance_disposition": "OPEN",
            "strata": [{"family": family, "resolution_px": [width, height],
                        "scheduled": len(rows), "oracle_verified": sum(row["oracle_verified"] for row in rows),
                        **({"scheduled_occurrences": sum(row["scheduled_occurrences"] for row in rows),
                            "verified_prefix_occurrences": sum(row["verified_prefix_occurrences"] for row in rows)}
                           if required else {}),
                        "cases": rows} for (family, width, height), rows in strata.items()]}


def _occurrence_position(scheduled, issue):
    """Count scheduled occurrences before an issue, including append-only failures."""
    if issue is None:
        return len(scheduled)
    if issue["occurrence"] is not None:
        return scheduled.index(issue["occurrence"])
    return min(issue["tick"], len(scheduled))


def _observation_issue(expected, offered, failures, scheduled, verified_events, *direct_issues):
    if not failures:
        return None
    issues = [issue for issue in direct_issues if issue is not None]
    if offered is not None:
        # The witness failure bounds credit for the omitted events. The remaining
        # projection can still prove an earlier difference on the pinned schedule.
        issue = occurrence_difference(expected, public_replay_trace(offered, event_rows=verified_events))
        if issue is not None:
            issues.append(issue)
    if issues:
        return min(issues, key=lambda issue: _occurrence_position(scheduled, issue))
    return {"tick": 0, "field": failures[0], "occurrence": expected["states"][0]["occurrence"]}


def readback_v1(directory, receipt_sha256, *, origin):
    """Reopen accepted V1 output through its own receipt verifier."""
    fixture_only(origin)
    if not is_sha256(receipt_sha256):
        raise ValueError("V1 prediction receipt pin AUSENTE")
    from game.scene.fixture_v1 import verify_prediction_seal
    return verify_prediction_seal(directory, receipt_sha256)["predictions"]
