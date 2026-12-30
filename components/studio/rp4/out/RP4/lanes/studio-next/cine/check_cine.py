"""Audit the actual encoded picture, its scene readback, and the blind assembly."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
CONTROLS = EVIDENCE / "controls"
INCUMBENT = ROOT / "../incumbent/frozen/takes/run-i58fatf1/render/take.mp4"
CUT_MINIMUM = 8.0
CAP_CHANGED_MINIMUM = 8000
CAP_NET_MINIMUM = 2000
FACE_TEMPORAL_MINIMUM = 8.0
FACE_PRACTICAL_MINIMUM = 12.0
CUT_GRID = (18, 32)


class Rejected(Exception):
    def __init__(self, reason, evidence):
        self.reason = reason
        self.evidence = evidence
        super().__init__(reason)


def require(condition, reason, **details):
    if not condition:
        raise Rejected(reason, details)


def read_json(path):
    return json.loads(path.read_text())


def ffprobe(path):
    argv = ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-show_chapters",
            "-show_frames", "-show_entries",
            "frame=best_effort_timestamp:stream=index,codec_type,codec_name,width,height,r_frame_rate,"
            "avg_frame_rate,time_base,nb_frames:format=duration:format_tags=title,comment:"
            "chapter=id", "-of", "json", str(path)]
    result = subprocess.run(argv, capture_output=True, check=False)
    require(result.returncode == 0, "ffprobe", detail=result.stderr.decode(errors="replace").strip())
    return json.loads(result.stdout)


def rectangle(bounds, width, height):
    left, top, right, bottom = bounds
    return (max(0, int(left)), max(0, int(top)),
            min(width, int(right + 1)), min(height, int(bottom + 1)))


def luma(rgb):
    return rgb[..., 0] * .2126 + rgb[..., 1] * .7152 + rgb[..., 2] * .0722


def inspect_video(path, spec):
    if not path.is_file():
        raise FileNotFoundError(path)
    width, height = spec["resolution"]
    expected, fps = spec["frame_count"], spec["fps"]
    metadata = ffprobe(path)
    tracks = metadata["streams"]
    require(len(tracks) == 1 and tracks[0]["codec_type"] == "video", "video_tracks",
            count=len(tracks))
    video = tracks[0]
    require((video["width"], video["height"], video["codec_name"]) == (width, height, "h264")
            and Fraction(video["r_frame_rate"]) == fps and Fraction(video["avg_frame_rate"]) == fps,
            "video_format", stream=video)
    wanted = set(map(int, spec["regions"]))
    frames = {}
    cut_scores = {}
    previous = None
    pixel_lo, pixel_hi, count = 255, 0, 0
    argv = ["ffmpeg", "-hide_banner", "-v", "error", "-nostdin", "-xerror", "-err_detect", "explode",
            "-threads", "4", "-i", str(path), "-map", "0:v:0", "-an", "-fps_mode", "passthrough",
            "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1"]
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        size = width * height * 3
        while raw := proc.stdout.read(size):
            count += 1
            require(len(raw) == size, "partial_frame", frame=count, bytes=len(raw))
            pixels = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
            low, high = int(pixels.min()), int(pixels.max())
            require(high > 5 and low < 250, "flat_black_or_white", frame=count, min=low, max=high)
            pixel_lo, pixel_hi = min(pixel_lo, low), max(pixel_hi, high)
            rows = height * (2 * np.arange(CUT_GRID[0]) + 1) // (2 * CUT_GRID[0])
            cols = width * (2 * np.arange(CUT_GRID[1]) + 1) // (2 * CUT_GRID[1])
            grid = luma(pixels[rows[:, None], cols])
            if previous is not None:
                cut_scores[count] = float(np.abs(grid - previous).mean())
            previous = grid
            if count in wanted:
                frames[count] = pixels.copy()
        error = proc.stderr.read().decode(errors="replace")
        require(proc.wait() == 0, "decoder_error", error=error.strip())
    ticks = [int(frame["best_effort_timestamp"]) for frame in metadata["frames"]]
    require(count == expected and len(ticks) == expected, "frame_count",
            actual=count, timestamp_count=len(ticks), expected=expected)
    time_base = Fraction(video["time_base"])
    require(all(tick * time_base == Fraction(index, fps) for index, tick in enumerate(ticks)),
            "frame_timestamps", first=ticks[0], last=ticks[-1], time_base=str(time_base))
    return {"frames": frames, "cuts": cut_scores, "count": count, "pixel_bounds": [pixel_lo, pixel_hi],
            "pts_step": str(Fraction(1, fps)), "duration_s": float(Fraction(count, fps))}


def verify_cut_track(clip, spec):
    declared = spec["cut_frames"]
    differences = clip["cuts"]
    events = [frame for frame, value in differences.items() if value >= CUT_MINIMUM]
    scored = {str(frame): round(differences[frame], 3) for frame in declared}
    require(all(frame in events for frame in declared), "camera_cuts", declared=declared,
            scores=scored, minimum=CUT_MINIMUM)
    intra = max(value for frame, value in differences.items() if frame not in declared)
    return {"cut_differences": scored, "max_intra_shot_difference": round(intra, 3),
            "minimum_cut_difference": CUT_MINIMUM}


def load_trace(mode):
    path = EVIDENCE / f"{mode}-frames.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def verify_scene(spec):
    trace = load_trace("delivery")
    expected = spec["frame_count"]
    shots = spec["shots"]
    require([row["frame"] for row in trace] == list(range(1, expected + 1)),
            "scene_readback_frames")
    camera_names = [shot["camera"] for shot in shots]
    require(len(camera_names) >= 4 and len(camera_names) == len(set(camera_names)), "camera_count")
    coverage = [n for shot in shots for n in range(shot["frames"][0], shot["frames"][1] + 1)]
    require(coverage == list(range(1, expected + 1)), "shot_ranges")
    changes = [current["frame"] for before, current in zip(trace, trace[1:])
               if before["camera"] != current["camera"]]
    require(changes == spec["cut_frames"] == [shot["frames"][0] for shot in shots[1:]], "scene_cuts",
            observed=changes)
    for shot in shots:
        first, last = shot["frames"]
        require(all(row["camera"] == shot["camera"] and row["focal_mm"] == shot["focal_mm"]
                    and row["position"][1] < -.60 for row in trace[first - 1:last]), "scene_camera",
                shot=shot["id"])
    first_light = next(row["frame"] for row in trace if row["screen_emission"] > 0)
    first_spill = next(row["frame"] for row in trace if row["practical_watts"] > 0)
    require(first_light == first_spill == spec["screen_on_frame"], "screen_cue",
            screen=first_light, spill=first_spill)
    witnesses = spec["press_witness"]
    pre = witnesses[str(spec["hand_contact_frame"] - 1)]
    touch = witnesses[str(spec["hand_contact_frame"])]
    bottom = witnesses[str(first_light)]
    stroke = bottom["cap_plane_y"] - touch["cap_plane_y"]
    error = max(abs(touch["tip"][1] - touch["cap_plane_y"]),
                abs(bottom["tip"][1] - bottom["cap_plane_y"]))
    require(.0379 <= stroke <= .0381 and error <= .002
            and pre["cap_plane_y"] - pre["tip"][1] >= .015, "press_contact_geometry",
            cap_stroke_m=stroke, contact_error_m=error)
    graphics = read_json(EVIDENCE / "delivery-graphics.json")
    require(graphics["graphics_devices"] == [] and "llvmpipe" in graphics["renderer"].lower(),
            "software_renderer", readback=graphics)
    return {"cameras": camera_names, "scene_cuts": changes, "screen_on_frame": first_light,
            "hand_contact_frame": spec["hand_contact_frame"], "samples": spec["samples"],
            "denoise_mix": spec["denoise_mix"], "cap_stroke_m": round(stroke, 5), "tip_plane_max_error_m": round(error, 5),
            "renderer": graphics["renderer"]}


def crop(frames, frame, bounds):
    height, width, _ = frames[frame].shape
    x0, y0, x1, y1 = rectangle(bounds, width, height)
    if not (x1 - x0 > 6 and y1 - y0 > 6):
        raise ValueError(f"Empty measurement region on frame {frame}")
    return frames[frame][y0:y1, x0:x1]


def verify_cap(clip, spec):
    up, down = spec["hand_contact_frame"] - 1, spec["screen_on_frame"]
    points = [spec["regions"][str(n)]["cap_px"] for n in (up, down)]
    bounds = [min(p[0] for p in points), min(p[1] for p in points),
              max(p[2] for p in points), max(p[3] for p in points)]
    masks = []
    for frame in (up, down):
        rgb = crop(clip["frames"], frame, bounds).astype(np.int16)
        r, g, b = np.moveaxis(rgb, 2, 0)
        masks.append((r > 45) & (r > 1.02 * g) & (g > 1.16 * b) & (r - b > 19))
    before, after = masks
    gained = int(np.count_nonzero(~before & after))
    lost = int(np.count_nonzero(before & ~after))
    changed = gained + lost
    result = {"frames": [up, down], "amber_cap_area_px": [int(np.count_nonzero(m)) for m in masks],
              "changed_area_px": changed, "entered_px": gained, "exited_px": lost,
              "net_area_change_px": abs(gained - lost), "minimum_net_area_change_px": CAP_NET_MINIMUM,
              "minimum_changed_area_px": CAP_CHANGED_MINIMUM, "pixel_roi": bounds}
    require(changed >= CAP_CHANGED_MINIMUM and abs(gained - lost) >= CAP_NET_MINIMUM
            and min(lost, gained) >= CAP_CHANGED_MINIMUM / 8,
            "cap_depression", **result)
    return result


def verify_reaction(clip, dark_clip, spec):
    first = spec["shots"][-1]["frames"][0]
    comparison = 251
    regions = spec["regions"]
    pixels = [crop(clip["frames"], frame, regions[str(frame)]["face_px"])
              for frame in (first, comparison)]
    baseline = crop(dark_clip["frames"], comparison, regions[str(comparison)]["face_px"])
    before, after = [float(luma(region).mean()) for region in pixels]
    dark = float(luma(baseline).mean())
    temporal, practical = after - before, after - dark
    result = {"frames": [first, comparison], "face_luma_before_warm_ramp": round(before, 3),
              "face_luma_after_warm_ramp": round(after, 3), "face_luma_without_practical": round(dark, 3),
              "temporal_rise": round(temporal, 3), "matched_practical_rise": round(practical, 3),
              "minimum_temporal_rise": FACE_TEMPORAL_MINIMUM, "minimum_matched_rise": FACE_PRACTICAL_MINIMUM,
              "units": "Rec.709 RGB8 luma levels"}
    require(temporal >= FACE_TEMPORAL_MINIMUM and practical >= FACE_PRACTICAL_MINIMUM,
            "reaction_light", **result)
    return result


def small_decode(path):
    argv = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "4", "-i", str(path),
            "-map", "0:v:0", "-an", "-vf", "scale=96:54:flags=area,format=gray",
            "-threads", "1", "-f", "rawvideo", "pipe:1"]
    decoded = subprocess.run(argv, capture_output=True, check=False)
    require(decoded.returncode == 0, "review_decode", path=path.name)
    return np.frombuffer(decoded.stdout, np.uint8).astype(np.int16).reshape(-1, 54, 96)


def verify_review(spec):
    review = ROOT / "REVIEW_blind.mp4"
    data = ffprobe(review)
    tracks = data["streams"]
    review_picture = small_decode(review)
    count = spec["frame_count"]
    require(len(tracks) == 1 and tracks[0]["codec_name"] == "h264"
            and [tracks[0]["width"], tracks[0]["height"]] == spec["resolution"]
            and Fraction(tracks[0]["r_frame_rate"]) == spec["fps"]
            and int(tracks[0]["nb_frames"]) == len(review_picture) == count * 2,
            "review_format_count")
    require(not data.get("chapters") and not data["format"].get("tags"), "review_metadata")
    key = read_json(ROOT / "KEY_operator.json")["assignments"]
    known = {"run-i58fatf1": INCUMBENT, "SN-V-CINE": ROOT / "take.mp4"}
    require(set(key) == {"X", "Y"} and {row["take"] for row in key.values()} == set(known),
            "review_operator_key")
    means = []
    for index, label in enumerate(("X", "Y")):
        path = known[key[label]["take"]]
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        require(digest == key[label]["sha256"], "review_source_pin")
        reference = small_decode(path)
        candidate = review_picture[index * count:(index + 1) * count]
        require(len(reference) == count, "review_source_length")
        delta = np.abs(reference - candidate).astype(np.float64)
        # Ignore the upper-left label area when matching source frames.
        delta[:, :7, :8] = 0
        mean = float(delta.mean())
        peak = float(delta.mean(axis=(1, 2)).max())
        require(mean <= 2.8 and peak <= 8, "review_source_picture", mean=mean, peak=peak)
        means.append(mean)
    return {"frames": len(review_picture), "picture_matches": len(means),
            "max_mean_source_delta": round(max(means), 3)}


def positive(spec):
    clip = inspect_video(ROOT / "take.mp4", spec)
    cuts = verify_cut_track(clip, spec)
    scene = verify_scene(spec)
    cap = verify_cap(clip, spec)
    dark_clip = inspect_video(CONTROLS / "flat-reaction.mp4", spec)
    dark_trace = load_trace("dark")
    first, last = spec["shots"][-1]["frames"]
    require([row["frame"] for row in dark_trace] == list(range(first, last + 1))
            and all(row["practical_watts"] == 0 for row in dark_trace), "matched_light_control")
    reaction = verify_reaction(clip, dark_clip, spec)
    review = verify_review(spec)
    return {"status": "PASS", "frames": clip["count"], "pts_step": clip["pts_step"],
            "duration_s": clip["duration_s"], "format": "1920x1080 H.264 24 fps",
            "pixel_bounds": clip["pixel_bounds"], "cuts": cuts, "scene": scene, "cap": cap,
            "reaction": reaction, "blind_review": review}


def negative(spec):
    findings = {}
    controls = {"single-camera": "camera_cuts", "flat-reaction": "reaction_light",
                "dropped-frame": "frame_count"}
    for name, expected in controls.items():
        try:
            clip = inspect_video(CONTROLS / f"{name}.mp4", spec)
            verify_cut_track(clip, spec)
            if name == "flat-reaction":
                verify_reaction(clip, clip, spec)
        except Rejected as error:
            if error.reason != expected:
                raise RuntimeError(f"{name}: required {expected}, got {error.reason}") from error
            findings[name] = {"reason": error.reason, **error.evidence}
        else:
            raise RuntimeError(f"{name} unexpectedly passed")
    return {"status": "REJECTED_AS_EXPECTED", "controls": findings}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("positive", "negative"):
        print(json.dumps({"status": "HARNESS_ERROR", "reason": "expected positive or negative"}))
        return 2
    try:
        spec = read_json(ROOT / "SHOTS.json")
        if sys.argv[1] == "positive":
            report, code = positive(spec), 0
        else:
            report, code = negative(spec), 1
    except Rejected as error:
        report, code = {"status": "REJECTED", "reason": error.reason, **error.evidence}, 1
    except Exception as error:
        report, code = {"status": "HARNESS_ERROR", "reason": str(error)}, 2
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
