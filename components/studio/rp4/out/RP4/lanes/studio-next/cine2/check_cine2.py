"""Gate the delivered edit and reject the two specified negative controls."""
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image

from image_metrics import (EDGE_POLYGONS, GAP_POLYGONS, WALL_FRAME, dark_gap_pixels,
                           edge_raggedness, flat_wall_noise)
from package_cine import sha

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT.parent / "cine" / "take.mp4"
CANDIDATE = ROOT / "take.mp4"
SPEC = ROOT.parent / "cine" / "SHOTS.json"
EVIDENCE = ROOT / "evidence"
SMALL = (160, 90)
RESOLUTION = (1920, 1080)
FPS = 24
FRAME_COUNT = 288
CUT_THRESHOLD = 32.0
MAX_GAP_PIXELS = 8_000
MAX_GAP_RATIO = 0.20
MAX_EDGE_RATIO = 0.80
MAX_NOISE_RATIO = 0.95
CONTROL = EVIDENCE / "single-sample-frame0251.png"

cv2.setNumThreads(4)


def stdout(args):
    done = subprocess.run(args, cwd=ROOT, capture_output=True)
    if done.returncode:
        err = done.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"{args[0]} returned {done.returncode}: {err}")
    return done.stdout


def probe(video, n_frames):
    result = json.loads(stdout(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                "-show_frames", "-show_streams", "-show_entries",
                                "frame=best_effort_timestamp:"
                                "stream=width,height,r_frame_rate,time_base,nb_frames",
                                "-of", "json", str(video)]))
    stream, = result["streams"]
    shape = (stream["width"], stream["height"])
    pts = [int(frame["best_effort_timestamp"]) for frame in result["frames"]]
    if not pts:
        raise RuntimeError(f"Missing decoded timecodes for {video.name}")
    step = Fraction(stream["time_base"])
    ok = (shape == RESOLUTION and Fraction(stream["r_frame_rate"]) == FPS
          and len(pts) == n_frames == int(stream["nb_frames"]) and pts[0] == 0
          and all(i * step == Fraction(frame, FPS) for frame, i in enumerate(pts)))
    return {"resolution": shape, "fps": stream["r_frame_rate"], "frames": len(pts),
            "every_decoded_timestamp_exact": ok}


def decode(video, *, frames=None, size=RESOLUTION):
    size_x, size_y = size
    filters = []
    if frames is not None:
        keep = "+".join(f"eq(n\\,{i-1})" for i in frames)
        filters.append(f"select={keep}")
    if size != RESOLUTION:
        filters.append(f"scale={size_x}:{size_y}:flags=area")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "4", "-i", str(video)]
    if filters:
        command.extend(["-vf", ",".join(filters)])
    command.extend(["-map", "0:v:0", "-fps_mode", "passthrough", "-threads", "4",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    raw = np.frombuffer(stdout(command), dtype=np.uint8)
    frame_size = size_x * size_y * 3
    if not raw.size or raw.size % frame_size:
        raise RuntimeError(f"Incomplete decode for {video.name}")
    decoded = raw.reshape(-1, size_y, size_x, 3)
    if frames is None:
        return decoded
    if len(decoded) != len(frames):
        raise RuntimeError(f"Expected {len(frames)} decoded frames in {video.name}")
    return dict(zip(frames, decoded))


def find_cuts(frames):
    pixels = frames.astype(np.float32)
    deltas = np.abs(pixels[1:] - pixels[:-1]).mean(axis=(1, 2, 3))
    cuts = [i + 2 for i, delta in enumerate(deltas) if delta >= CUT_THRESHOLD]
    return {"cut_frames": cuts, "cut_deltas": [float(deltas[f-2]) for f in cuts],
            "peak_other_delta": max(float(d) for i, d in enumerate(deltas, 2) if i not in cuts)}


def gate_gap(original, candidate):
    rows = {}
    for frame in GAP_POLYGONS:
        before = dark_gap_pixels(original[frame], frame)
        after = dark_gap_pixels(candidate[frame], frame)
        if before < MAX_GAP_PIXELS:
            raise RuntimeError(f"Unproven open-slot control on frame {frame}")
        rows[frame] = {"before_pixels": before, "after_pixels": after,
                       "reduction": 1 - after / before,
                       "pass": after < MAX_GAP_PIXELS and after <= before * MAX_GAP_RATIO}
    return {"pass": all(row["pass"] for row in rows.values()), "frames": rows,
            "max_pixels_per_frame": MAX_GAP_PIXELS, "minimum_fraction_removed": 1 - MAX_GAP_RATIO}


def gate_edges(original, candidate):
    rows = {}
    for frame in EDGE_POLYGONS:
        before = edge_raggedness(original[frame], frame)
        after = edge_raggedness(candidate[frame], frame)
        if before <= 0:
            raise RuntimeError(f"Unproven torn-rim control on frame {frame}")
        rows[frame] = {"before": before, "after": after, "reduction": 1 - after / before,
                       "pass": after <= before * MAX_EDGE_RATIO}
    return {"pass": all(row["pass"] for row in rows.values()), "frames": rows,
            "minimum_reduction": 1 - MAX_EDGE_RATIO}


def gate_noise(original, candidate):
    before = flat_wall_noise(original)
    after = flat_wall_noise(candidate)
    if before <= 0:
        raise RuntimeError("Original wall residual is missing or zero")
    return {"pass": after < before * MAX_NOISE_RATIO, "baseline_rms": before,
            "tested_rms": after, "reduction": 1 - after / before,
            "maximum_ratio": MAX_NOISE_RATIO}


def render_proof(spec):
    rows = [json.loads(line) for line in (EVIDENCE / "delivery-frames.jsonl").read_text().splitlines()]
    rows.sort(key=lambda row: row["frame"])
    expected_cameras = [shot["camera"] for shot in spec["shots"]
                        for _ in range(shot["frames"][0], shot["frames"][1] + 1)]
    motion = json.loads((EVIDENCE / "motion-identity.json").read_text())
    graphics = json.loads((EVIDENCE / "delivery-graphics.json").read_text())
    check = (
        [r["frame"] for r in rows] == list(range(1, FRAME_COUNT + 1))
        and [r["camera"] for r in rows] == expected_cameras
        and all(r["motion_blur"] and r["depth_of_field"] and r["eevee_samples"] > 12 for r in rows)
        and motion == {"signature_equal": True, "frames": FRAME_COUNT, "cut_frames": spec["cut_frames"]}
        and graphics["driver"] == "llvmpipe" and not graphics["graphics_devices"]
    )
    return {"pass": check, "renders": len(rows), "samples": sorted({r["eevee_samples"] for r in rows}),
            "motion_identity": motion, "renderer": graphics["renderer"]}


def blind_proof(small):
    review_path = ROOT / "REVIEW_blind.mp4"
    meta = probe(review_path, 2 * FRAME_COUNT)
    review = decode(review_path, size=SMALL)
    key = (ROOT / "KEY_operator.json")
    assignments = json.loads(key.read_text())["assignments"]
    paths = {}
    if set(assignments) != {"X", "Y"}:
        raise RuntimeError("Unexpected blind review labels")
    for code in "XY":
        record = assignments[code]
        path = (ROOT / record["path"]).resolve()
        if path not in small or record["sha256"] != sha(path):
            raise RuntimeError("A blind review input does not match its pin")
        paths[code] = path
    peaks = []
    aligned = set(paths.values()) == set(small) and len(review) == 2 * FRAME_COUNT
    if aligned:
        for i, code in enumerate("XY"):
            segment = review[i*FRAME_COUNT:(i+1)*FRAME_COUNT, 14:, :, :]
            source = small[paths[code]][:, 14:, :, :]
            delta = np.abs(segment.astype(np.int16) - source.astype(np.int16))
            peaks.append(float(delta.mean(axis=(1, 2, 3)).max()))
    # Publish a single maximum to avoid disclosing which segment matches either source.
    peak = max(peaks) if peaks else None
    return {"pass": aligned and meta["every_decoded_timestamp_exact"] and peak < 3
            and key.stat().st_mode & 0o777 == 0o600,
            "frames": len(review), "max_frame_mean_absolute_rgb_delta_outside_title": peak}


def positive():
    spec = json.loads(SPEC.read_text())
    base_probe = probe(BASELINE, FRAME_COUNT)
    new_probe = probe(CANDIDATE, FRAME_COUNT)
    source_small = decode(BASELINE, size=SMALL)
    target_small = decode(CANDIDATE, size=SMALL)
    base_cut = find_cuts(source_small)
    new_cut = find_cuts(target_small)
    timelines = (
        base_probe["every_decoded_timestamp_exact"] and new_probe["every_decoded_timestamp_exact"]
        and len(source_small) == FRAME_COUNT == len(target_small)
        and base_cut["cut_frames"] == new_cut["cut_frames"] == spec["cut_frames"]
    )
    frames = sorted(set(GAP_POLYGONS) | set(EDGE_POLYGONS) | {WALL_FRAME})
    ref = decode(BASELINE, frames=frames)
    new = decode(CANDIDATE, frames=frames)
    gap = gate_gap(ref, new)
    edges = gate_edges(ref, new)
    noise = gate_noise(ref[WALL_FRAME], new[WALL_FRAME])
    render = render_proof(spec)
    blind = blind_proof({BASELINE.resolve(): source_small, CANDIDATE.resolve(): target_small})
    ok = timelines and all(section["pass"] for section in (gap, edges, noise, render, blind))
    return (0 if ok else 1), {"verdict": "PASS" if ok else "REJECT",
                               "timeline": {"pass": timelines, "baseline": base_probe,
                                            "candidate": new_probe, "baseline_cuts": base_cut,
                                            "candidate_cuts": new_cut},
                               "gap": gap, "edge": edges, "wall_noise": noise,
                               "render": render, "blind": blind}


def negative():
    frames = sorted(set(GAP_POLYGONS) | {WALL_FRAME})
    original = decode(BASELINE, frames=frames)
    gap = gate_gap(original, original)
    logs = [json.loads(line) for line in (EVIDENCE / "noise-control-frames.jsonl").read_text().splitlines()]
    if (len(logs) != 1 or logs[0]["frame"] != WALL_FRAME or logs[0]["eevee_samples"] != 1
            or logs[0]["denoise_mix"] != 0):
        raise RuntimeError("Missing single-sample render witness")
    with Image.open(CONTROL) as still:
        if still.size != RESOLUTION:
            raise RuntimeError("Single-sample control must use the original pixel dimensions")
        image = np.array(still.convert("RGB"))
    noise = gate_noise(original[WALL_FRAME], image)
    intended = not gap["pass"] and not noise["pass"]
    return (1 if intended else 2), {"verdict": "EXPECTED_REJECTIONS" if intended else "DEAD_NEGATIVE",
                                    "source_take_on_gap_check": gap,
                                    "single_sample_control_on_noise_check": noise}


def main():
    mode = sys.argv[1:] or ["positive"]
    try:
        if mode not in (["positive"], ["negative"]):
            raise ValueError("usage: ./check.sh [positive|negative]")
        rc, result = (positive if mode == ["positive"] else negative)()
    except Exception as error:
        rc, result = 2, {"verdict": "HARNESS_ERROR",
                          "reason": f"{type(error).__name__}: {error}",
                          "retry_when": "expected input files and decoders are available",
                          "next_command": ["./check.sh", "negative" if mode == ["negative"] else "positive"]}
    print(json.dumps({"rc": rc, **result}, indent=2))
    return rc


if __name__ == "__main__":
    sys.exit(main())
