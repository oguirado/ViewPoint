# @module {"id":"va.mesh_select","layer":4,"owner":"ARCH","deps":["va.cu_marks","va.cu_ocr"],"book":"HB-VC-s2-change"}
"""Coarse-to-fine pixel evidence for caller-supplied panes."""
from collections import Counter

import numpy as np

from vadapt import cu_marks, cu_ocr

def _bounds(region):
    return tuple(region[key] for key in ("x", "y", "w", "h"))


def _pixels(rgb, box):
    x, y, w, h = box
    return rgb[y:y + h, x:x + w]


def _overlap(left, right):
    x, y, w, h = left
    a, b, c, d = right
    return x < a + c and a < x + w and y < b + d and b < y + h


def _inside(x, y, box):
    a, b, w, h = box
    return a <= x < a + w and b <= y < b + h


def _valid_box(box, frame_size):
    x, y, w, h = box
    width, height = frame_size
    return 0 <= x < x + w <= width and 0 <= y < y + h <= height


def _select(regions, current, previous, panes, preferred, scan_panes):
    dirty = [_bounds(region) for region in regions]
    ordered = sorted(scan_panes, key=lambda name: (
        name not in preferred, not any(_overlap(panes[name], box) for box in dirty), name))
    changed = [name for name in ordered
               if previous is None or any(_overlap(panes[name], box) for box in dirty)
               or not np.array_equal(_pixels(current, panes[name]), _pixels(previous, panes[name]))]
    return ordered, changed


def _scan(current, panes, changed, excluded_boxes, frame_size, padding):
    width, height = frame_size
    marks = []
    for name in changed:
        x, y, w, h = panes[name]
        left, top = max(0, x - padding), max(0, y - padding)
        area = (left, top, min(width, x + w + padding) - left,
                min(height, y + h + padding) - top)
        for mark in cu_marks.candidates(_pixels(current, area)):
            x, y, w, h = _bounds(mark)
            box = (x + left, y + top, w, h)
            cx, cy = box[0] + w // 2, box[1] + h // 2
            parent = next((key for key, pane in panes.items() if _inside(cx, cy, pane)), None)
            if parent == name and not any(_overlap(box, excluded) for excluded in excluded_boxes):
                marks.append({"box": box, "ancestor": parent, "kind": mark["kind"]})
    marks.sort(key=lambda mark: (mark["box"][1], mark["box"][0], mark["ancestor"]))
    return marks


def _read_text(current, marks, text_panel, tessdata_dir, binary, stage, frame_size):
    if text_panel is None:
        return {"status": "known_skip", "reason": "task-does-not-need-text", "text": None}
    kwargs = {"tessdata_dir": tessdata_dir, "binary": binary}
    preflight = stage("ocr_preflight", lambda: cu_ocr.preflight(**kwargs))
    if not preflight["ok"]:
        return {"status": "missing", "reason": preflight["missing_reason"], "text": None}
    mark = next((mark for mark in marks if mark["ancestor"] == text_panel), None)
    area = (0, 0, *frame_size) if mark is None else mark["box"]
    reading = stage("ocr_read", lambda: cu_ocr.run_full_frame_tsv(_pixels(current, area), **kwargs))
    if not reading["ocr_ok"]:
        return {"status": "missing", "reason": reading["missing_reason"], "text": None}
    tokens = []
    if mark:
        for word in reading["words"]:
            a, b, c, d = word["bbox_px"]
            if _inside(area[0] + a + c // 2, area[1] + b + d // 2, mark["box"]):
                tokens.append(word["text"])
    return {"status": "observed", "reason": None, "text": " ".join(tokens)}


def _encode(current, marks):
    crops = []
    for mark in marks:
        box = mark["box"]
        crops.append((box, cu_marks._encode_png(box[2], box[3], _pixels(current, box).tobytes())))
    return crops


def _run(_name, operation):
    return operation()


def refine(current, previous, regions, *, panes, padding, preferred=(), scan_panes=None, exclusions=None,
           text_panel=None, tessdata_dir=None, ocr_binary=None, stage=None):  # @anchor:va.mesh_select.refine
    """Return marks, typed OCR, coverage and in-memory PNG crops for redacted RGB frames.

    Panes map canonical ancestor names to xywh boxes in precedence order.
    Preferred panes are visited first. All panes are eligible by default.
    Padding expands each scan by a caller-supplied number of pixels.
    Exclusions map evidence names to (box, status), with status known_skip or
    missing. Supply already-redacted pixels in both frames. When provided,
    stage(name, operation) calls the operation once and returns its result.
    """
    frame_size = (current.shape[1], current.shape[0])
    preferred = frozenset(preferred)
    scan_panes = panes.keys() if scan_panes is None else frozenset(scan_panes)
    exclusions = {} if exclusions is None else exclusions
    if type(padding) is not int or padding < 0:
        raise ValueError("invalid mesh scan padding")
    if not preferred <= panes.keys() or not scan_panes <= panes.keys():
        raise ValueError("mesh references an unknown pane")
    if text_panel is not None and text_panel not in panes:
        raise ValueError("mesh references an unknown text pane")
    if panes.keys() & exclusions.keys() or not all(_valid_box(box, frame_size) for box in panes.values()):
        raise ValueError("invalid mesh pane geometry or name")
    if any(status not in ("known_skip", "missing") or not _valid_box(box, frame_size)
           for box, status in exclusions.values()):
        raise ValueError("invalid mesh exclusion")
    stage = _run if stage is None else stage
    ordered, changed = stage("crop_select", lambda: _select(
        regions, current, previous, panes, preferred, scan_panes))
    excluded_boxes = tuple(box for box, _ in exclusions.values())
    marks = stage("mark_scan", lambda: _scan(current, panes, changed, excluded_boxes, frame_size, padding))
    ocr = _read_text(current, marks, text_panel, tessdata_dir, ocr_binary, stage, frame_size)
    crops = stage("crop_encode", lambda: _encode(current, marks))
    counts = Counter(mark["ancestor"] for mark in marks)
    observed = set(ordered)
    coverage = {name: {"status": "observed", "count": counts[name]} if name in observed
                else {"status": "missing", "count": None} for name in panes}
    coverage.update({name: {"status": status, "count": None} for name, (_, status) in exclusions.items()})
    return {"marks": marks, "ocr": ocr, "coverage": coverage, "crops": crops}
