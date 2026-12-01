# SPDX-License-Identifier: AGPL-3.0-only
"""Fit public simulation-tick anchors against a reopened V1 fixture."""
from dataclasses import dataclass
from fractions import Fraction
import re

from game.scene.fixture_v1 import verify_prediction_seal

from .clock import infer_clock


@dataclass(frozen=True)
class FixtureOccurrence:
    receipt_sha256: str
    case_id: str
    arm: str
    frame_index: int
    file_sha256: str
    pts_ticks: int
    time_base: Fraction

    def __post_init__(self):
        if type(self.frame_index) is not int or type(self.pts_ticks) is not int:
            raise ValueError("fixture occurrence index and PTS must be integers")
        if not isinstance(self.time_base, Fraction) or self.time_base <= 0:
            raise ValueError("positive rational fixture time base required")


@dataclass(frozen=True)
class TickAnchor:
    occurrence: FixtureOccurrence
    tick: int


def _reopen_occurrences(destination, receipt_sha256, case_id, arm):
    report = verify_prediction_seal(destination, receipt_sha256)
    try:
        cases = [case for case in report["predictions"]
                 if (case["case_id"], case["arm"]) == (case_id, arm)]
        if len(cases) != 1:
            raise ValueError("expected one V1 fixture case with the selected case ID and arm")
        case, = cases
        manifest = case["source_manifest"]
        base = case["time_base"]
        numerator, denominator = base["numerator"], base["denominator"]
        if (type(numerator) is not int or type(denominator) is not int
                or numerator <= 0 or denominator <= 0
                or manifest["time_base"] != [numerator, denominator]
                or (manifest["case_id"], manifest["arm"], manifest["family"])
                != (case_id, arm, case["family"])):
            raise ValueError("V1 source manifest case or time base mismatch")
        time_base = Fraction(numerator, denominator)
        if not case["occurrences"] or len(case["occurrences"]) != len(manifest["occurrences"]):
            raise ValueError("V1 occurrence spine is empty or incomplete")

        occurrences = []
        for index, (row, source) in enumerate(zip(case["occurrences"], manifest["occurrences"],
                                                  strict=True)):
            occurrence = FixtureOccurrence(receipt_sha256, case_id, arm, row["frame_index"],
                                           row["file_sha256"], row["pts_ticks"], time_base)
            if occurrence.frame_index != index:
                raise ValueError("V1 fixture clock requires a dense occurrence spine from reset")
            clock = row["clock"]
            if (not re.fullmatch(r"[0-9a-f]{64}", occurrence.file_sha256)
                    or clock["pts_ticks"] != occurrence.pts_ticks or clock["time_base"] != base
                    or source != [index, occurrence.pts_ticks, row["duration_ticks"],
                                  occurrence.file_sha256, row["rgb_sha256"]]):
                raise ValueError("V1 occurrence spine differs from its source manifest or clock")
            occurrences.append(occurrence)
        return occurrences
    except (KeyError, TypeError) as error:
        raise ValueError("malformed V1 occurrence spine") from error


def infer_fixture_clock(destination, receipt_sha256, *, case_id, arm, origin,
                        presentation, anchors, candidates):
    """Reopen a pinned V1 case and return the fitted clock and occurrence-bound rows.

    Presentation effects follow the reopened frame order from reset. Each key
    in anchors declares a frame index and each TickAnchor names its independently
    witnessed occurrence. The slot and occurrence must agree even when frames
    have the same PTS and bytes.
    """
    if origin != "offline_fixture":
        raise ValueError("LIVE_EXECUTION_PARKED: live gate AUSENTE")
    occurrences = _reopen_occurrences(destination, receipt_sha256, case_id, arm)
    ticks = {}
    for index, anchor in anchors.items():
        if (type(index) is not int or not 0 <= index < len(occurrences)
                or not isinstance(anchor, TickAnchor)
                or type(anchor.occurrence) is not FixtureOccurrence
                or anchor.occurrence != occurrences[index]):
            raise ValueError("simulation tick anchor does not bind its V1 fixture occurrence")
        ticks[index] = anchor.tick
    clock, rows = infer_clock([occurrence.pts_ticks for occurrence in occurrences],
                              occurrences[0].time_base, presentation, ticks, candidates)
    return clock, [dict(row, occurrence=occurrence)
                   for occurrence, row in zip(occurrences, rows, strict=True)]
