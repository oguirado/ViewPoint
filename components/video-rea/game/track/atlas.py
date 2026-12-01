# SPDX-License-Identifier: AGPL-3.0-only
"""Build a witnessed sprite atlas from identified, aligned texels."""
from dataclasses import dataclass
from io import BytesIO
from itertools import combinations
from math import isfinite

from PIL import Image

from contracts.ext.verify import canonical_digest
from source.records import digest


def matte_texel(samples, *, tau, tolerance):
    """Solve two or more aligned (linear RGB composite, background) observations."""
    if not 0 < tau <= 1 or not 0 <= tolerance < tau:
        raise ValueError("invalid matte calibration")
    samples = tuple(samples)
    if not all(len(pair) == 2 and all(len(rgb) == 3 and all(isfinite(v) and 0 <= v <= 1 for v in rgb)
                                      for rgb in pair) for pair in samples):
        raise ValueError("invalid linear RGB witness")
    differences = [(abs(a[1][channel] - b[1][channel]), channel, a, b)
                   for a, b in combinations(samples, 2) for channel in range(3)]
    best = max(differences, default=None, key=lambda item: item[0])
    if best is None or best[0] < tau:
        return None
    _, c, (ca, ba), (cb, bb) = best
    transparency = (ca[c] - cb[c]) / (ba[c] - bb[c])
    if not 0 <= transparency <= 1:
        return None
    alpha = 1 - transparency
    residual = tuple(a - transparency * b for a, b in zip(ca, ba, strict=True))
    if not all(abs(o - (r + transparency * b)) <= tolerance
               for composite, background in samples
               for o, r, b in zip(composite, residual, background, strict=True)):
        return None
    if alpha == 0:
        return (0, 0, 0, 0) if max(map(abs, residual)) <= tolerance else None
    foreground = tuple(r / alpha for r in residual)
    if any(value < -tolerance or value > 1 + tolerance for value in foreground):
        return None
    return (*[min(1, max(0, value)) for value in foreground], alpha)


def dwell_ticks(occurrences):
    """Collect exact observed PTS spans between adjacent delivered occurrences."""
    dwell = []
    for (index, tick), (next_index, next_tick) in zip(occurrences, occurrences[1:]):
        if index >= next_index or tick > next_tick:
            raise ValueError("unordered pose occurrences")
        if next_index == index + 1 and tick < next_tick:
            dwell.append(next_tick - tick)
    return dwell


@dataclass(frozen=True)
class Pose:
    track: dict
    size: tuple[int, int]
    texel_observations: tuple
    pivot_px: tuple | None
    dwell_pts_ticks: tuple[int, ...]
    witnesses: tuple[dict, ...]


def _contains(outer, inner):
    x, y, w, h = outer
    u, v, a, b = inner
    return x <= u and y <= v and u + a <= x + w and v + b <= y + h


def _remaining(rect, used):
    x, y, w, h = rect
    u, v, a, b = used
    if u >= x + w or v >= y + h or u + a <= x or v + b <= y:
        return [rect]
    strips = ((x, y, u - x, h), (u + a, y, x + w - u - a, h),
              (x, y, w, v - y), (x, v + b, w, y + h - v - b))
    return [strip for strip in strips if min(strip[2:]) > 0]


def _place(empty, width, height):
    choices = [(min(w - width, h - height), max(w - width, h - height), y, x)
               for x, y, w, h in empty if width <= w and height <= h]
    if not choices:
        raise ValueError("atlas capacity exhausted")
    _, _, y, x = min(choices)
    used = x, y, width, height
    fragments = set(piece for rect in empty for piece in _remaining(rect, used))
    empty[:] = sorted(rect for rect in fragments
                      if not any(other != rect and _contains(other, rect) for other in fragments))
    return used


def _rgba(texel):
    if texel is None:
        return (0, 0, 0, 0)
    if len(texel) != 4 or not all(isfinite(value) and 0 <= value <= 1 for value in texel):
        raise ValueError("invalid identified atlas texel")
    # RGB is linear here. Encode to the PNG color space for raster consumers.
    rgb = [12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in texel[:3]]
    return tuple(round(value * 255) for value in (*rgb, texel[3]))


def build_atlas(poses, *, size, deepest_mip, tau, tolerance):
    """Pack aligned poses with observed dwell; unknown alpha stays explicitly unknown."""
    if (len(size) != 2 or any(type(n) is not int or n <= 0 for n in size)
            or type(deepest_mip) is not int or not 0 <= deepest_mip < min(size).bit_length()):
        raise ValueError("invalid atlas bounds")
    padding = 1 << deepest_mip
    unique = {}
    witnesses = {}
    for pose in poses:
        w, h = pose.size
        unique_witnesses = {canonical_digest(row) for row in pose.witnesses}
        if (type(w) is not int or type(h) is not int or w <= 0 or h <= 0
                or len(pose.texel_observations) != w * h
                or len(unique_witnesses) != len(pose.witnesses) or len(unique_witnesses) < 2
                or any(len(samples) not in (0, len(unique_witnesses)) for samples in pose.texel_observations)
                or not pose.dwell_pts_ticks or any(type(t) is not int or t <= 0 for t in pose.dwell_pts_ticks)
                or (pose.pivot_px is not None and
                    (len(pose.pivot_px) != 2 or not 0 <= pose.pivot_px[0] < w or not 0 <= pose.pivot_px[1] < h))):
            raise ValueError("atlas pose lacks witnessed texels, dwell or a valid pivot")
        texels = tuple(matte_texel(samples, tau=tau, tolerance=tolerance)
                       for samples in pose.texel_observations)
        if all(texel is None for texel in texels):
            raise ValueError("atlas pose lacks identified alpha")
        crop = bytes(channel for texel in texels for channel in _rgba(texel))
        unknown = bytes(texel is None for texel in texels)
        crop_sha = digest(crop)
        key = (canonical_digest(pose.track), pose.size, crop_sha, digest(unknown), pose.pivot_px)
        if key not in unique:
            unique[key] = pose, crop, [], sum(unknown)
        unique[key][2].extend(pose.dwell_pts_ticks)
        for witness in pose.witnesses:
            witnesses[canonical_digest(witness)] = witness
    if not unique:
        raise ValueError("atlas requires a witnessed pose")

    sheet = Image.new("RGBA", size)
    empty = [(0, 0, *size)]
    regions = []
    for key, (pose, crop, dwell, unknown_count) in unique.items():
        w, h = pose.size
        x, y, pw, ph = _place(empty, w + 2 * padding, h + 2 * padding)
        source = Image.frombytes("RGBA", pose.size, crop)
        # Extend the nearest edge texel through every padding pixel, including corners.
        pad = Image.new("RGBA", (pw, ph))
        pad.putdata([source.getpixel((min(w - 1, max(0, u - padding)), min(h - 1, max(0, v - padding))))
                     for v in range(ph) for u in range(pw)])
        sheet.paste(pad, (x, y))
        regions.append({"id": str(len(regions)), "track": pose.track, "crop_sha256": key[2],
                        "xywh": [x + padding, y + padding, w, h], "padded_xywh": [x, y, pw, ph],
                        "pivot_px": None if pose.pivot_px is None else list(pose.pivot_px),
                        "dwell_pts_ticks": dwell, "unknown_texels": unknown_count})
    png = BytesIO()
    sheet.save(png, format="PNG")
    data = png.getvalue()
    sha = digest(data)
    return {"schema": "rea.game.sprite_atlas/v1",
            "raster": {"path": f"atlas/{sha}.png", "sha256": sha, "media_type": "image/png"},
            "size_px": list(size), "sampler": "nearest", "deepest_mip": deepest_mip,
            "extrusion_px": padding, "regions": regions,
            "composite_witnesses": list(witnesses.values())}, data


def validate_atlas_raster(atlas, data):
    """Reject changed crops, overlapping padding or extrusion across a seam."""
    if digest(data) != atlas["raster"]["sha256"]:
        raise ValueError("atlas raster digest mismatch")
    padding = atlas["extrusion_px"]
    if padding < 1 << atlas["deepest_mip"]:
        raise ValueError("insufficient mip padding")
    with Image.open(BytesIO(data), formats=["PNG"]) as sheet:
        if sheet.mode != "RGBA" or list(sheet.size) != atlas["size_px"]:
            raise ValueError("atlas raster shape mismatch")
        empty = [(0, 0, *sheet.size)]
        for region in atlas["regions"]:
            x, y, w, h = region["xywh"]
            area = tuple(region["padded_xywh"])
            if area != (x - padding, y - padding, w + 2 * padding, h + 2 * padding):
                raise ValueError("invalid atlas padding geometry")
            if not any(_contains(rect, area) for rect in empty):
                raise ValueError("atlas padding overlap or outside raster")
            empty = [piece for rect in empty for piece in _remaining(rect, area)]
            crop = sheet.crop((x, y, x + w, y + h))
            if digest(crop.tobytes()) != region["crop_sha256"]:
                raise ValueError("atlas crop digest mismatch")
            left, top, pw, ph = area
            for v in range(top, top + ph):
                for u in range(left, left + pw):
                    expected = crop.getpixel((min(w - 1, max(0, u - x)), min(h - 1, max(0, v - y))))
                    if sheet.getpixel((u, v)) != expected:
                        raise ValueError("atlas seam extrusion mismatch")
