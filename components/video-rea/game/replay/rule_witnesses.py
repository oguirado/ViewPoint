# SPDX-License-Identifier: AGPL-3.0-only
"""Occurrence-bound evidence for public fixture rule qualification."""
from dataclasses import dataclass

from factory.re_factory.kernel import sha256_rea_pin


@dataclass(frozen=True)
class RuleOccurrence:
    witness: dict
    event_ref: dict
    effect: str
    rgb_sha256: str


def reopen_event(case, event, occurrence, source_sha256):
    """Bind a V1 event and its frame and recording to the scheduled occurrence."""
    witness = event["witness"]
    links = (witness["frame"], witness["recording"])
    frame, recording = (case["records"][link["sha256"]] for link in links)
    provenance = witness["occurrence"]
    if (any(link["schema"] != payload["schema"] or link["sha256"] != sha256_rea_pin(payload).sha256
            for link, payload in zip(links, (frame, recording), strict=True))
            or witness["origin"] != "frame"
            or [frame["width"], frame["height"]] != case["resolution_px"]
            or provenance != frame["provenance"] or provenance != event["record"]["provenance"]
            or provenance["label"] != "observed"
            or provenance["video_sha256"] != source_sha256
            or provenance["video_sha256"] != witness["lineage_sha256"]
            or provenance["video_sha256"] != recording["provenance"]["video_sha256"]
            or provenance["frame_index"] != occurrence["frame_index"]
            or provenance["frame_sha256"] != occurrence["file_sha256"]
            or witness["clock"] != occurrence["clock"]
            or witness["clock"]["pts_ticks"] != occurrence["pts_ticks"]
            or witness["clock"]["time_base"] != case["time_base"]
            or recording["time_base"] != case["time_base"]):
        raise ValueError("event witness does not bind the scheduled case occurrence")
    record = event["record"]
    event_ref = {"schema": record["schema"], "sha256": sha256_rea_pin(record).sha256}
    return RuleOccurrence(witness, event_ref, event["transition"], occurrence["rgb_sha256"])


def distinct_occurrences(rows):
    """Collapse repeat references by recording, frame index and exact clock."""
    distinct = {}
    for row in rows:
        witness = row.witness
        key = (witness["recording"]["sha256"], witness["occurrence"]["frame_index"],
               witness["clock"]["pts_ticks"])
        previous = distinct.setdefault(key, row)
        if previous != row:
            raise ValueError("ambiguous event evidence for one rule occurrence")
    return list(distinct.values())
