# SPDX-License-Identifier: AGPL-3.0-only
"""Join V1 frame, event and track evidence without interpolating gaps."""
from fractions import Fraction

from factory.re_factory.kernel.profiles import sha256_rea_pin
from .physics import Q


def state_observations(case):
    """Index model-visible state by the exact V1 occurrence and track ID."""
    observations = {}
    file_pins = {}
    for row in case["occurrences"]:
        index, clock = row["frame_index"], row["clock"]
        base = clock["time_base"]
        if (index in observations or clock["pts_ticks"] != row["pts_ticks"]
                or sha256_rea_pin(row["transform"]).sha256 != clock["transform_sha256"]
                or base != case["time_base"]):
            raise ValueError("occurrence, camera or PTS differs from the V1 binding")
        file_pins[index] = row["file_sha256"]
        observations[index] = {"clock": clock,
                               "pts": Fraction(row["pts_ticks"] * base["numerator"], base["denominator"]),
                               "positions": {}, "events": []}
    for sample in case["trajectories"]:
        frame = observations.get(sample["frame_index"])
        track = sample["track_id"]
        if frame is None or frame["clock"] != sample["clock"] or track in frame["positions"]:
            raise ValueError("trajectory is detached from its occurrence")
        if (sample["position_status"] == "observed" and sample["continuity"] == "within_epoch"
                and sample["occlusion"] == "visible"):
            center = tuple(Fraction(value) * Q for value in sample["center_px"])
            if len(center) != 2 or any(value.denominator != 1 for value in center):
                raise ValueError("track center is not Q16.16 representable")
            frame["positions"][track] = {"status": "observed", "screen_q16": [int(v) for v in center]}
        else:
            frame["positions"][track] = {"status": "occluded", "screen_q16": None}
    for event in case["events"]:
        witness = event["witness"]
        index = witness["occurrence"]["frame_index"]
        if (index not in observations or witness["clock"] != observations[index]["clock"]
                or witness["occurrence"]["frame_sha256"] != file_pins[index]
                or witness["occurrence"] != event["record"]["provenance"]):
            raise ValueError("event witness is detached from its occurrence")
        observations[index]["events"].append(event["transition"])
    return observations
