# SPDX-License-Identifier: AGPL-3.0-only
"""Read back public presentation occurrences through the V2 replay reader."""
from collections import defaultdict

from factory.re_factory.kernel import load_json, sha256_rea_pin, sha256_strict
from game.replay.simulator import first_divergence

from .custody import fixture_only

V1_RECEIPT_SHA256 = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"
PUBLIC_SCHEDULE_SHA256 = "804d30018a39ca449539aacc8fe4c974591b88e2567e0105eb29389ffba22d23"
OCCURRENCE_FIELDS = ("frame_index", "pts_ticks", "duration_ticks", "file_sha256", "rgb_sha256")


def case_key(row):
    resolution = row["resolution_px"]
    if (not isinstance(resolution, list) or len(resolution) != 2
            or any(type(value) is not int or value <= 0 for value in resolution)
            or any(not isinstance(row[name], str) or not row[name]
                   for name in ("family", "case_id", "arm"))):
        raise ValueError("invalid family, resolution or case scope")
    return (row["family"], *resolution, row["case_id"], row["arm"])


def reopen_schedule(prep, visual, *, origin):
    """Derive the schedule from pinned v1prep and S2 recordings before replay."""
    fixture_only(origin)
    from contracts.ext.verify import decode
    from game.scene.fixture_inputs import public_recordings, reopen_public

    evidence = reopen_public(prep, visual)
    recordings, _ = public_recordings(evidence)
    schedule = {}
    for recording in recordings:
        source = decode(recording.source_bytes)
        key = case_key({**source, "resolution_px": recording.resolution})
        if key in schedule or not source["occurrences"]:
            raise ValueError("duplicate or empty public case schedule")
        schedule[key] = source
    inventory = [{"resolution_px": list(key[1:3]), "source": schedule[key]} for key in sorted(schedule)]
    if not inventory or sha256_strict(inventory).sha256 != PUBLIC_SCHEDULE_SHA256:
        raise ValueError("public case schedule pin mismatch")
    return schedule, evidence.pins


def read_replay_input(path, *, origin):
    """Read a JSON array of case coordinates and their public replay traces."""
    fixture_only(origin)
    if path is None:
        return {}
    rows = load_json(path, profile="S")
    if not isinstance(rows, list):
        raise ValueError("public replay input must be an array of cases")
    traces = {}
    for row in rows:
        if not isinstance(row, dict) or not {"family", "resolution_px", "case_id", "arm", "trace"} <= row.keys():
            raise ValueError("public replay case coordinates and trace required")
        key = case_key(row)
        if key in traces:
            raise ValueError("duplicate public replay case")
        traces[key] = row["trace"]
    return traces


def public_replay_trace(case, *, event_rows=None):
    """Project public observations onto V2's ordered state/digest readback shape.

    Here each tick indexes a presentation occurrence. The event digest binds
    the ordered frame events, including those at the first occurrence. A
    caller with a separate witness failure may supply the reopened event rows.
    """
    events, trajectories, unresolved = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in case["events"] if event_rows is None else event_rows:
        events[row["witness"]["occurrence"]["frame_index"]].append(row)
    for row in case["trajectories"]:
        trajectories[row["frame_index"]].append(row)
    for row in case["unresolved"]:
        unresolved[row["frame_index"]].append(row)

    source_rows = case["source_manifest"]["occurrences"]
    states = []
    for tick, row in enumerate(case["occurrences"]):
        index = row["frame_index"]
        states.append({
            "tick": tick, "terminal": None,
            "occurrence": {**{field: row[field] for field in OCCURRENCE_FIELDS},
                           "time_base": dict(case["time_base"])},
            "source_occurrence": sha256_strict(source_rows[tick]).sha256 if tick < len(source_rows) else None,
            "observations": sha256_rea_pin(row).sha256,
            "events": sha256_rea_pin(events[index]).sha256,
            "trajectories": sha256_rea_pin(trajectories[index]).sha256,
            "unresolved": sha256_rea_pin(unresolved[index]).sha256,
            "world_scale": sha256_rea_pin(case["world_scale"]).sha256,
        })
    return {"reset_sha256": sha256_strict(list(case_key(case))).sha256,
            "actions_sha256": sha256_strict([]).sha256, "terminal": None,
            "states": states, "state_digests": [sha256_strict(row).sha256 for row in states], "events": []}


def bind_reference(source, row, trace):
    """Verify all V1 occurrence coordinates against the separately pinned schedule."""
    occurrences = [state["occurrence"] for state in trace["states"]]
    base = {"numerator": source["time_base"][0], "denominator": source["time_base"][1]}
    scheduled = [{**dict(zip(OCCURRENCE_FIELDS, entry, strict=True)), "time_base": base}
                 for entry in source["occurrences"]]
    if (sha256_strict(occurrences) != sha256_strict(scheduled)
            or sha256_strict(row["source_manifest"]) != sha256_strict(source)
            or row["world_scale"] != {"status": "AUSENTE", "value": None}):
        raise ValueError("V1 prediction does not bind the public case schedule")


def occurrence_difference(expected, supplied):
    """Return the first V2 failure with its scheduled presentation coordinates."""
    states = expected["states"]
    if supplied is None:
        return {"tick": 0, "field": "missing_replay", "occurrence": states[0]["occurrence"]}
    try:
        if (supplied.keys() != expected.keys()
                or any(not isinstance(supplied[name], list) for name in ("states", "state_digests", "events"))):
            raise ValueError("invalid public replay trace shape")
        difference = first_divergence(expected, supplied)
        if difference is None:
            return None
        tick, field = difference["tick"], difference["field"]
        wanted = states[tick] if tick < len(states) else {}
        actual = supplied["states"][tick] if tick < len(supplied["states"]) else {}
        occurrence = wanted.get("occurrence")
        observed = actual.get("occurrence") if isinstance(actual, dict) else None
        if field in ("state", "tick_coverage"):
            if occurrence is None:
                field = "unexpected_occurrence"
            elif observed is None or observed["frame_index"] > occurrence["frame_index"]:
                field = "missing_occurrence"
            elif observed != occurrence:
                field = next((name for name in (*OCCURRENCE_FIELDS, "time_base")
                              if observed.get(name) != occurrence[name]), "occurrence")
            elif field == "state":
                field = next((name for name in ("source_occurrence", "observations", "events", "trajectories",
                                                "unresolved", "world_scale")
                              if actual.get(name) != wanted[name]), field)
        return {"tick": tick, "field": field, "occurrence": occurrence, "observed_occurrence": observed}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {"tick": 0, "field": "invalid_replay", "occurrence": states[0]["occurrence"]}
