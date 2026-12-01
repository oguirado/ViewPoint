# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen recorded Wender routing and vision-engine C2 evidence."""

from hashlib import sha256
from pathlib import PurePosixPath

from ..kernel import KernelError, decode_json

# Wender act/actor.py and perceive/vision_bridge.py
PATHS = ("api", "ax", "coordinates")
MARK_KINDS = frozenset({"button", "tab", "field", "row", "icon", "text", "unknown"})
MAX_DESCRIPTION_BYTES = 8 * 2**20


def verify_route(action, readback):
    """Verify the recorded path choice against the paths observed by Wender."""
    available = set(readback["available_paths"])
    preferred = next(path for path in PATHS if path in available)
    if readback["path"] != preferred:
        raise KernelError("actuation_path_order", "$/steps/path", rc=5)
    if action["irreversible"] and (
        preferred == "coordinates" or readback["match_level"] not in ("L0", "L1")
        or not readback["unique_match"]
    ):
        raise KernelError("irreversible_action_refused", "$/steps/path", rc=5)


def rectangle(row, width, height):
    """Read a nonempty device-pixel rectangle wholly within a frame."""
    if type(row) is dict:
        box = tuple(row.get(key) for key in ("x", "y", "w", "h"))
        if all(type(value) is int for value in box):
            x, y, w, h = box
            if 0 <= x < x + w <= width and 0 <= y < y + h <= height:
                return box
    raise KernelError("invalid_frame_rectangle", "$/vision")


def _entries(record, key, limit):
    values = record.get(key)
    if type(values) is not list or len(values) > limit:
        raise KernelError("invalid_vision_entries", "$/vision/" + key)
    return values


def _score(entry):
    value = entry.get("score")
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise KernelError("invalid_vision_score", "$/vision/score")
    return value


def reopen_vision(text, frame):
    """Check a recorded C2 reply against the rehashed RGB24 occurrence."""
    raw = text.encode("utf-8")
    if len(raw) > MAX_DESCRIPTION_BYTES:
        raise KernelError("vision_description_limit", "$/vision", rc=6)
    description = decode_json(raw, profile="R")
    if type(description) is not dict or description.get("schema") != "ve.cu_describe/v1":
        raise KernelError("invalid_vision_schema", "$/vision/schema")
    for field in ("frame_sha256", "width", "height"):
        value = description.get(field)
        if type(value) is not type(frame[field]) or value != frame[field]:
            raise KernelError("vision_frame_mismatch", "$/vision/" + field, rc=5)
    if "changed" not in description or type(description["changed"]) not in (bool, type(None)):
        raise KernelError("invalid_vision_change", "$/vision/changed")
    timing = description.get("timing_us")
    if type(timing) is not int or timing < 0:
        raise KernelError("invalid_vision_timing", "$/vision/timing_us")

    width, height = frame["width"], frame["height"]
    regions = _entries(description, "changed_regions", 16)
    scores = []
    for region in regions:
        rectangle(region, width, height)
        scores.append(_score(region))
    if scores != sorted(scores, reverse=True):
        raise KernelError("invalid_vision_region_order", "$/vision/changed_regions")
    crops = _entries(description, "crops", 8)
    for crop in crops:
        rectangle(crop, width, height)
        if crop.get("reason") not in ("changed", "salient"):
            raise KernelError("invalid_vision_crop", "$/vision/crops")

    marks = []
    if "marks" in description or "marks_png" in description:
        marks = _entries(description, "marks", 24)
        destination = description.get("marks_png")
        if type(destination) is not str:
            raise KernelError("invalid_vision_marks_path", "$/vision/marks_png")
        path = PurePosixPath(destination)
        if path.parts[:4] != ("/", "dev", "shm", "vqa-cu") or len(path.parts) < 5 or ".." in path.parts:
            raise KernelError("invalid_vision_marks_path", "$/vision/marks_png")
        for index, mark in enumerate(marks, 1):
            rectangle(mark, width, height)
            _score(mark)
            kind = mark.get("kind")
            if (
                type(mark.get("id")) is not int or mark["id"] != index
                or type(kind) is not str or kind not in MARK_KINDS
            ):
                raise KernelError("invalid_vision_mark", "$/vision/marks")
    return {
        "sha256": sha256(raw).hexdigest(),
        "regions": len(regions),
        "crops": len(crops),
        "marks": len(marks),
        "timing_us": timing,
    }
