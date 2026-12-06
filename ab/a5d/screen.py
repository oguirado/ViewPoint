# SPDX-License-Identifier: AGPL-3.0-only
"""Measure the unchanged encoded delivery headlessly on a declared source-frame roster."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import time

import numpy as np

from reference import M, R, RUN, prior
from denoise import read_pfm

a4 = prior.metrics
TILES = {
    "grid": [8, 6], "black_rgb8": 2, "black_reference_mean_rgb8": 16,
    "black_fraction": 0.99, "firefly_level_rgb8": 240,
    "firefly_surround_jump_rgb8": 96, "firefly_reference_jump_rgb8": 96,
    "firefly_fraction": 0.001,
}
SSIM_MARGIN = 0.12
TEMPORAL_MULTIPLIER = 5
TEMPORAL_MARGIN = 2.0


def decoded(folder, receipt, frames, shot, scratch):
    clip = folder / "take.mp4"
    M.require(M.digest(clip) == receipt["files"]["take.mp4"], "HOLD_PAIR", "encoded clip digest")
    readback, frame_hashes, raw = M.decode(clip, scratch, shot, frames, R.capture, keep_pixels=True)
    M.require(readback == receipt["decoded"] and frame_hashes == receipt["frame_digests"],
              "HOLD_PAIR", "decoded frame, clock and audio digests")
    return clip, raw, frames


def ssim_rows(left, right, frames, scratch):
    stats = scratch / "ssim.log"
    filters = []
    for index, (_, _, roster) in enumerate((left, right)):
        start = roster.index(frames[0])
        M.require(roster[start:start + len(frames)] == frames, "HOLD_COVERAGE", "contiguous source ordinals")
        filters.append(f"[{index}:v]trim=start_frame={start}:end_frame={start + len(frames)},"
                       f"setpts=PTS-STARTPTS[v{index}]")
    filters.append(f"[v0][v1]ssim=stats_file={stats}:shortest=1:repeatlast=0")
    R.capture(M.MEDIA + ["-threads", "2", "-i", str(left[0]), "-threads", "2", "-i", str(right[0]),
                         "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                         "-an", "-f", "null", "-"], scratch, [left[0].parent, right[0].parent])
    result = []
    for line in stats.read_text().splitlines():
        fields = dict(part.split(":", 1) for part in line.split() if ":" in part)
        score = float(fields["All"])
        M.require(int(fields["n"]) == len(result) + 1 and -1 <= score <= 1,
                  "HOLD_COVERAGE", "SSIM score sequence")
        result.append(score)
    M.require(len(result) == len(frames), "HOLD_COVERAGE", "SSIM frame count")
    return result


def tile_flags(left, right, rules):
    width, height = left.shape[1], left.shape[0]
    columns, rows = rules["grid"]
    tile_width, tile_height = width // columns, height // rows
    area = tile_width * tile_height

    def count(array):
        return array.reshape(rows, tile_height, columns, tile_width).sum(axis=(1, 3))

    reference = left.max(axis=2)
    observed = right.max(axis=2)
    near_black = count(observed <= rules["black_rgb8"]) / area
    dark = (near_black >= rules["black_fraction"]) & (count(reference) / area >= rules["black_reference_mean_rgb8"])
    neighbours = np.maximum.reduce((observed[:-2, 1:-1], observed[2:, 1:-1],
                                    observed[1:-1, :-2], observed[1:-1, 2:]))
    spikes = np.zeros_like(observed, dtype=bool)
    centre = observed[1:-1, 1:-1]
    spikes[1:-1, 1:-1] = (
        (centre >= rules["firefly_level_rgb8"])
        & (centre - neighbours >= rules["firefly_surround_jump_rgb8"])
        & (centre - reference[1:-1, 1:-1] >= rules["firefly_reference_jump_rgb8"])
    )
    counts = count(spikes)
    # A single isolated hot pixel under H.264 is insufficient to flag a tile.
    return {"black": [[int(x), int(y)] for y, x in np.argwhere(dark)],
            "fireflies": [[int(x), int(y), int(counts[y, x])]
                          for y, x in np.argwhere(counts >= math.ceil(area * rules["firefly_fraction"]))]}


def finite_pfm(folder, frame, width, height):
    if folder is None:
        return None  # The A2 operand has integer PNG and decoded RGB8 only.
    try:
        read_pfm(folder / f"{frame:04d}" / "filtered.pfm", width, height, M.require)
    except (M.Hold, OSError, ValueError):
        return False
    return True


def compare(left, right, frames, shot, scratch, *, rules=None, pfms=None):
    width, height = shot["resolution"]
    size = width * height * 3

    def image(stream):
        data = stream.read(size)
        M.require(len(data) == size, "HOLD_COVERAGE", "incomplete decoded RGB frame")
        return np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3).astype(np.int16)

    rows = []
    previous_delta = None
    with TemporaryDirectory(prefix="ssim-", dir=scratch) as work:
        scores = ssim_rows(left, right, frames, Path(work))
    with left[1].open("rb") as a, right[1].open("rb") as b:
        a.seek(left[2].index(frames[0]) * size)
        b.seek(right[2].index(frames[0]) * size)
        for frame, score in zip(frames, scores, strict=True):
            reference, candidate = image(a), image(b)
            delta = candidate - reference
            absolute = np.abs(delta)
            temporal = None if previous_delta is None else np.abs(delta - previous_delta)
            previous_delta = delta
            row = {
                "frame": frame, "ssim": score, "rgb8_mae": float(absolute.mean()),
                "temporal_rgb8_mae": None if temporal is None else float(temporal.mean()),
                "spatial_tiles": a4.hot_regions(absolute),
                "temporal_tiles": [] if temporal is None else a4.hot_regions(temporal),
            }
            if rules is not None:
                row["tiles"] = tile_flags(reference, candidate, rules)
                row["linear_pfm_finite"] = finite_pfm(pfms, frame, width, height)
            rows.append(row)
    return rows


def summary(rows):
    result = a4.metric_summary(rows)
    for name in ("spatial_tiles", "temporal_tiles"):
        result[f"{name}_mae_max"] = max((tile["mae"] for row in rows for tile in row[name]), default=0.0)
    return result


def measure_envelope(references, shot):
    pairs = []
    with TemporaryDirectory(prefix="floor-", dir=RUN) as scratch:
        scratch = Path(scratch)
        operands = [decoded(folder, receipt, witness["frames"], shot, scratch)
                    for folder, receipt, witness in references]
        for (i, left), (j, right) in combinations(enumerate(operands), 2):
            rows = compare(left, right, sorted(set(left[2]) & set(right[2])), shot, scratch)
            pairs.append({"receipt_sha256": [references[index][2]["receipt_sha256"] for index in (i, j)],
                          "compared_ns": time.time_ns(), "frames": rows, "summary": summary(rows)})
    return pairs


def bounds(pairs):
    return {key: (min if key.startswith("ssim") else max)(pair["summary"][key] for pair in pairs)
            for key in pairs[0]["summary"]}


def prereg_document(envelope, envelope_sha):
    limits = envelope["limits"]
    return {
        "schema": "vp3d.a5d-prereg/v1", "shot_sha256": prior.SHOT_SHA,
        "envelope_sha256": envelope_sha, "reference_samples": 256,
        "reference_frames": envelope["replays"][0]["frames"],
        "floor_frames": envelope["common_frames"], "envelope_n": envelope["n"],
        "margin": {"ssim_absolute": SSIM_MARGIN, "temporal_multiplier": TEMPORAL_MULTIPLIER,
                   "temporal_extra_rgb8_mae": TEMPORAL_MARGIN},
        "limits": {"ssim_min": max(0.0, limits["ssim_min"] - SSIM_MARGIN),
                   "temporal_rgb8_mae_max": TEMPORAL_MULTIPLIER * limits["temporal_rgb8_mae_max"] + TEMPORAL_MARGIN},
        "derivation": (
            "Take the worst value across all cold A/A pairs on their common source frames after normal delivery "
            "encode and decode. Use A5B's 0.12 absolute SSIM denoiser allowance and fivefold temporal allowance. "
            "Add two RGB8 MAE levels to the temporal bound for smoothing and quantization when replay drift is "
            "near zero. Apply to every delivery frame and consecutive transition. Reuse A5B's black and "
            "firefly predicates on the 8x6 delivery grid. Require finite filtered PFM at every OIDN frame. "
            "A2 has only integer decoded RGB8 at this boundary. Apply the same decoded limits to A2 and OIDN. "
            "The screen only flags gross defects. REA and the operator judge visibility and preference."
        ),
        "tile_rules": TILES,
        "selection": "Lowest verified warm A5 wall seconds per footage second among passing OIDN arms.",
    }


def failures(rows, policy):
    limits = policy["limits"]
    return {
        "ssim_frames": [row["frame"] for row in rows if row["ssim"] < limits["ssim_min"]],
        "temporal_frames": [row["frame"] for row in rows[1:]
                            if row["temporal_rgb8_mae"] > limits["temporal_rgb8_mae_max"]],
        "nonfinite_frames": [row["frame"] for row in rows if row["linear_pfm_finite"] is False],
        "black_frames": [row["frame"] for row in rows if row["tiles"]["black"]],
        "firefly_frames": [row["frame"] for row in rows if row["tiles"]["fireflies"]],
    }
