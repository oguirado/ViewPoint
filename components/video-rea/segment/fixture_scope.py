# SPDX-License-Identifier: AGPL-3.0-only
"""Admission and unavailable evidence for the private UI-state fixture."""
from bisect import bisect_right
import json

from source.records import canonical, digest

from .geometry import crop, inside, visible_boxes
from .inputs import FIXTURE_SCOPE, HEX, read, require


LIVE_PARKED = "LIVE_EXECUTION_PARKED"


def load_scope(reader, expected_sha256):
    if expected_sha256 is None:
        # Provider readers may expose missing names as a mapping or a filesystem.
        try:
            reader(FIXTURE_SCOPE)
        except FileNotFoundError:
            return None
        except KeyError as error:
            if error.args == (FIXTURE_SCOPE,):
                return None
            raise
        raise ValueError("fixture scope requires a SHA-256 pin")
    require(isinstance(expected_sha256, str) and HEX.fullmatch(expected_sha256),
            "fixture scope requires a SHA-256 pin")
    data = read(reader, FIXTURE_SCOPE)
    require(digest(data) == expected_sha256, "fixture scope pin mismatch")
    scope = json.loads(data)
    require(isinstance(scope, dict) and
            scope.keys() == {"origin", "visibility", "promotion", "refs_sha256", "masks"},
            "invalid fixture scope fields")
    require(scope["origin"] == "fixture" and scope["visibility"] == "private"
            and scope["promotion"] is False, LIVE_PARKED)
    require(canonical(scope) == data, "fixture scope requires canonical JSON")
    require(isinstance(scope["refs_sha256"], str) and HEX.fullmatch(scope["refs_sha256"]),
            "invalid fixture recording pin")
    return scope


def mask_boxes(value, width, height):
    raster = (0, 0, width, height)
    require(isinstance(value, list), "invalid fixture masks")
    for box in value:
        require(isinstance(box, list) and len(box) == 4 and all(type(v) is int for v in box)
                and min(box[2:]) > 0 and inside(box, raster), "invalid fixture mask geometry")
    return tuple(map(tuple, value))


def redact(rgb, masks):
    if not masks:
        return rgb
    result = rgb.copy()
    for box in masks:
        crop(result, box)[:] = 0
    return result


def visible_parts(boxes, masks):
    for mask in masks:
        boxes = [part for box in boxes for part in visible_boxes(box, mask)]
    return boxes


class OwnerHolds:
    def __init__(self, gaps, occurrences):
        require(isinstance(gaps, list), "invalid recording gaps")
        active, intervals = {}, []
        previous = None
        for gap in gaps:
            require(isinstance(gap, dict), "invalid recording gap")
            if gap.get("kind") != "owner_gap":
                continue
            pts, event = gap.get("pts"), gap.get("event")
            require(type(pts) is int and (previous is None or pts >= previous)
                    and isinstance(event, str), "invalid owner hold")
            reason, _, edge = event.rpartition("_gap_")
            require(reason in {"privacy", "human", "sleep"}, "invalid owner hold")
            if edge == "start" and reason not in active:
                active[reason] = pts
            elif edge == "end" and reason in active:
                intervals.append((active.pop(reason), pts))
            else:
                raise ValueError("unpaired owner hold")
            previous = pts
        require(not active, "unpaired owner hold")

        merged = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(end, merged[-1][1])
            else:
                merged.append([start, end])
        starts = [start for start, _ in merged]
        self.ends = [end for _, end in merged]
        instants = {start for start, end in intervals if start == end}
        for row in occurrences:
            pts = row.get("pts")
            require(type(pts) is int, "invalid fixture presentation clock")
            index = bisect_right(starts, pts) - 1
            require(pts not in instants and (index < 0 or self.ends[index] <= pts),
                    "fixture frame intersects owner hold")

    def separates(self, before, after):
        return bisect_right(self.ends, before) != bisect_right(self.ends, after)
