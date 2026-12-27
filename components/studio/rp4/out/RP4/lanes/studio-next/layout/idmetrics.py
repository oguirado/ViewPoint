"""Metrics on ID images (part classes). Shared by the rasteriser search and the Cycles masks."""
import math

import numpy as np

from snlayout_model import ARM, BG, BODY, CAP, HAND, PART_NAME, SCREEN

ROBOT_CLASSES = (BODY, ARM, HAND)


def _shift(img, dx, dy, fill):
    out = np.full_like(img, fill)
    h, w = img.shape
    xs0, xs1 = max(dx, 0), min(w + dx, w)
    ys0, ys1 = max(dy, 0), min(h + dy, h)
    out[ys0:ys1, xs0:xs1] = img[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
    return out


def dilate(mask):
    m = mask.astype(bool)
    return m | _shift(m, 1, 0, False) | _shift(m, -1, 0, False) | _shift(m, 0, 1, False) | _shift(m, 0, -1, False)


def erode(mask):
    m = mask.astype(bool)
    return m & _shift(m, 1, 0, False) & _shift(m, -1, 0, False) & _shift(m, 0, 1, False) & _shift(m, 0, -1, False)


def bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]


def part_metrics(img, solo, part):
    vis = img == part
    count = int(vis.sum())
    alone = int((solo == part).sum())
    boundary = vis & ~erode(vis)
    edge = int(boundary.sum())
    on_bg = int((boundary & dilate(img == BG)).sum())
    return {"visible_px": count, "solo_px": alone,
            "visible_frac": round(count / alone, 4) if alone else 0.0,
            "outline_px": edge, "outline_bg_frac": round(on_bg / edge, 4) if edge else 0.0,
            "bbox": bbox(vis)}


def min_distance(mask_a, mask_b):
    """Minimum pixel-center distance, with overlap and edge adjacency scored as touch."""
    mask_a, mask_b = np.asarray(mask_a, dtype=bool), np.asarray(mask_b, dtype=bool)
    if not mask_a.any() or not mask_b.any():
        return None
    if (dilate(mask_a) & mask_b).any():
        return 0.0

    # An interior pixel can step toward the other mask, so a nearest pair lies on the boundaries.
    ya, xa = np.nonzero(mask_a & ~erode(mask_a))
    yb, xb = np.nonzero(mask_b & ~erode(mask_b))
    best = np.inf
    block = 256
    for a in range(0, len(xa), block):
        for b in range(0, len(xb), block):
            dx = xa[a:a + block, None] - xb[None, b:b + block]
            dy = ya[a:a + block, None] - yb[None, b:b + block]
            best = min(best, (dx * dx + dy * dy).min())
            if best == 2:  # Diagonally neighboring pixels are the nearest after the touch check.
                return math.sqrt(best)
    return math.sqrt(best)


def frame_metrics(img, solo, parts=(HAND, CAP, SCREEN, ARM, BODY)):
    """`solo` maps a part to an ID image of that part rendered with its own attached occluders.

    Parts absent from `solo` get pixel count and bbox only.
    """
    out = {}
    for p in parts:
        if p in solo:
            out[PART_NAME[p]] = part_metrics(img, solo[p], p)
        else:
            mask = img == p
            out[PART_NAME[p]] = {"visible_px": int(mask.sum()), "bbox": bbox(mask)}
    out["hand_cap_distance_px"] = min_distance(img == HAND, img == CAP)
    for part in (HAND, ARM, BODY):
        out[f"cap_covered_by_{PART_NAME[part]}_px"] = int(((solo[CAP] == CAP) & (img == part)).sum())
    out["screen_covered_by_robot_px"] = int(((solo[SCREEN] == SCREEN) & np.isin(img, list(ROBOT_CLASSES))).sum())
    out["robot_bbox"] = bbox(np.isin(img, list(ROBOT_CLASSES)))
    return out
