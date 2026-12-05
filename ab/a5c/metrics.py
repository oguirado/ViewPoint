# SPDX-License-Identifier: AGPL-3.0-only
"""Windowed RGB8 comparisons, pass measurements and diagnostic crops."""
import re
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from capture import AB, M, PREREG, R, RUN, START, prior
from denoise import read_pfm
from filters import A5, COLD, windows

A5B = AB / "a5b" / "runs"
REPAIRED = A5B / "ocio-repair"
BASELINES = {"a2": prior.REFERENCE, "aa2": A5 / "aa/prod-gpu/cold",
             "aa3": A5B / "ref-03/prod-gpu/cold"}
BASELINE_PAIRS = (("a2", "aa2"), ("a2", "aa3"), ("aa2", "aa3"))
RETAINED_PAIRS = (*BASELINE_PAIRS, ("a2", "s48-native"),
                  *(("a2", f"s{s}-guided") for s in (4, 8, 16)), ("a2", "aa-bypass"), ("s48-native", "aa-bypass"))
ABLATION_PAIRS = (("a2", "s48-guided"), ("a2", "s48-bare"),
                  ("a2", "s16-bare"), ("a2", "s16-clean"),
                  ("s48-native", "s48-guided"), ("s48-native", "s48-bare"),
                  ("s16-guided", "s16-bare"), ("s16-guided", "s16-clean"))
RANGE_PAIRS = tuple((ref, f"s{samples}-clamp") for samples, refs in (
    (16, ("a2", "s16-guided", "s256-native")), (48, ("a2", "s48-guided", "s256-native")),
    (256, ("s256-native", "s256-guided"))) for ref in refs)
SCENE_PAIRS = (("s48-native", "s48-bare"), ("dof-off-native", "dof-off"),
               ("crt-lights-held-native", "crt-lights-held"))
CAMERA_PAIRS = (("s48-native", "s48-bare"), ("camera-held-native", "camera-held"))
HIGH_PAIRS = tuple(("s256-native", label) for label in (
    "a2", "s48-native", "s4-guided", "s8-guided", "s16-guided", "s16-bare", "s16-clean",
    "s48-guided", "s48-bare", "s256-guided", "s256-bare", "s256-clean"))


def confirm(path, digest):
    M.require(M.digest(path) == digest, "HOLD_EVIDENCE", str(path))
    return path


def png_sources(phase, frames):
    receipt = phase / "receipt.json"
    rec = M.read(receipt)
    rows = {row["frame"]: row for row in rec["frames"]}
    return {f: confirm(phase / "frames" / f"{f:04d}.png", rows[f]["sha256"]) for f in frames}


def repaired_sources(phase, frames):
    manifest = M.read(phase / "receipt.json")
    post = M.read(confirm(phase / "post.json", manifest["files"]["post.json"]))
    rows = {row["frame"]: row for row in post["frames"]}
    return {f: confirm(phase / "frames" / f"{f:04d}.png", rows[f]["png_sha256"]) for f in frames}


def sources(stage, frames):
    result = {label: png_sources(phase, frames) for label, phase in BASELINES.items()}
    for spp in (4, 8, 16):
        result[f"s{spp}-guided"] = repaired_sources(REPAIRED / f"arm-{spp}", frames)
    result["aa-bypass"] = repaired_sources(REPAIRED / "control", frames)
    control = A5 / "control48-cold/cold"
    native_receipt = confirm(A5B / "color-diagnosis" / "receipt.json",
                             "536e3c186754b40c8632e3c0e073939d53cb8e6778727017e962bc97b4aac3aa")
    rows = {row["frame"]: row for row in M.read(native_receipt)["same_render_pngs"]}
    result["s48-native"] = {f: confirm(control / "frames" / f"{f:04d}" / "native.png",
                                       rows[f]["native_sha256"]) for f in frames}
    if stage == "base":
        return result
    stages = {"ablation": ("retained",), "all": ("retained", "high"),
              "range": ("retained", "high", "range"), "scene": ("retained", "scene-control"),
              "camera": ("retained", "camera-control")}
    for part in stages[stage]:
        folder = RUN / f"filter-{part}"
        receipt = M.read(folder / "receipt.json")
        for label, info in receipt["arms"].items():
            root = folder / label
            post = M.read(confirm(root / "post.json", info["files"]["post.json"]))
            result[label] = {row["frame"]: confirm(root / "frames" / f'{row["frame"]:04d}.png', row["png_sha256"])
                             for row in post["frames"]}
    if stage in ("scene", "camera"):
        root = RUN / ("scene-control" if stage == "scene" else "camera-control")
        receipt = M.read(root / "receipt.json")
        for variant, arm in receipt["arms"].items():
            result[f"{variant}-native"] = {f: confirm(root / variant / f"frames/{f:04d}/native.png",
                                                      arm["files"][f"frames/{f:04d}/native.png"])
                                            for f in receipt["frames"]}
    if stage in ("all", "range"):
        rec = M.read(COLD / "receipt.json")
        result["s256-native"] = {f: confirm(COLD / f"frames/{f:04d}/native.png",
                                          rec["files"][f"frames/{f:04d}/native.png"]) for f in windows()["event"]}
    return result


def rgb(path):
    with Image.open(path) as image:
        M.require(image.size == (1920, 1080), "HOLD_EVIDENCE", f"PNG size {path}")
        return np.asarray(image.convert("RGB"), dtype=np.int16)


def rgb_ssim(ref, candidate, input_first, count):
    command = [*M.MEDIA, "-threads", "2", "-start_number", str(input_first), "-i", str(ref),
               "-threads", "2", "-start_number", str(input_first), "-i", str(candidate),
               "-filter_complex_threads", "2", "-filter_complex",
               "[0:v]format=gbrp[a];[1:v]format=gbrp[b];[a][b]ssim=stats_file=-:shortest=1:repeatlast=0",
               "-an", "-frames:v", str(count), "-f", "null", "-"]
    output = subprocess.run(command, capture_output=True, check=True, text=True, timeout=60).stdout
    scores = [float(score) for score in re.findall(r" All:([0-9.]+)", output)]
    M.require(len(scores) == count and all(0 <= score <= 1 for score in scores),
              "HOLD_EVIDENCE", "complete FFmpeg SSIM rows")
    return scores


def crop(array, xyxy):
    x0, y0, x1, y1 = xyxy
    return array[y0:y1, x0:x1]


def signal(array):
    image = Image.fromarray(array.astype(np.uint8))
    means = array.mean(axis=(0, 1))
    low = np.asarray(image.filter(ImageFilter.GaussianBlur(radius=3)), dtype=np.int16)
    return {"rgb8_mean": means.tolist(), "detail_mae_vs_local_blur": float(np.abs(array - low).mean())}


def montage(target, labels, frame, tile, ref, candidate, absolute):
    assets = [crop(array, tile) for array in (ref, candidate, np.minimum(absolute * 4, 255))]
    images = [Image.fromarray(np.ascontiguousarray(array, dtype=np.uint8)) for array in assets]
    w, h = images[0].size
    canvas = Image.new("RGB", (w * 3, h + 24), "#292929")
    draw = ImageDraw.Draw(canvas)
    for i, (image, name) in enumerate(zip(images, (*labels, "absolute error ×4"), strict=True)):
        canvas.paste(image, (i * w, 24))
        draw.text((i * w + 5, 5), f"{frame}  {name}", fill="white")
    canvas.save(target)


def window_rows(rows):
    # Transitions belong to the window only when both constituent frames are
    # inside it. In particular 254→255 is reported separately by upstream.
    return [{**row, "temporal_rgb8_mae": None, "regions_temporal": []} if i == 0 else row
            for i, row in enumerate(rows)]


def compare(target, label, left, right, roster, frames):
    tag = f"{label}_{left}_vs_{right}"
    left_root, right_root = target / "input" / label / left, target / "input" / label / right
    scores = rgb_ssim(left_root / "%04d.png", right_root / "%04d.png", frames[0], len(frames))
    rows, previous = [], None
    for frame, score in zip(frames, scores, strict=True):
        base, cand = rgb(roster[left][frame]), rgb(roster[right][frame])
        delta = cand - base
        spatial = np.abs(delta)
        temporal = np.abs(delta - previous) if previous is not None else None
        hottest = prior.metrics.hot_regions(spatial)
        tile = hottest[0]["xyxy"] if hottest else [0, 0, 240, 180]
        rows.append({"frame": frame, "ssim": score, "rgb8_mae": float(spatial.mean()),
                     "regions_rgb8": hottest, "temporal_rgb8_mae": float(temporal.mean()) if temporal is not None else None,
                     "regions_temporal": prior.metrics.hot_regions(temporal) if temporal is not None else [],
                     "top_tile_signal": {"reference": signal(crop(base, tile)), "candidate": signal(crop(cand, tile))}})
        previous = delta
    peak = max(rows, key=lambda row: row["rgb8_mae"])
    frame = peak["frame"]
    tile = peak["regions_rgb8"][0]["xyxy"] if peak["regions_rgb8"] else [0, 0, 240, 180]
    base, cand = rgb(roster[left][frame]), rgb(roster[right][frame])
    png = target / "crops" / f"{tag}_{frame}.png"
    montage(png, (left, right), frame, tile, base, cand, np.abs(cand - base))
    return {"rows": rows, "summary": prior.metrics.metric_summary(rows),
            "crop": {"path": str(png.relative_to(RUN)), "sha256": M.digest(png), "xyxy": tile, "frame": frame}}


def encoded_windows(window_map):
    sources = {"a5b-a4spp": M.read(REPAIRED / "screen.json")["arms"]["4"]["frames"],
               "a5b-a8spp": M.read(REPAIRED / "screen.json")["arms"]["8"]["frames"],
               "a5b-a16spp": M.read(REPAIRED / "screen.json")["arms"]["16"]["frames"]}
    for index, pair in enumerate(M.read(A5B / "envelope.json")["pairs"], 1):
        sources[f"a/a-{index}"] = pair["frames"]
    return {arm: {window: {"rows": (rows := window_rows([row for row in full if row["frame"] in frames])),
                           "summary": prior.metrics.metric_summary(rows)}
                  for window, frames in window_map.items()} for arm, full in sources.items()}


def shifted_error(a, b):
    # Compare same-pass guide details across sample counts. Native inversion is
    # positive evidence only if both agree on the source frame, sample and pass.
    return {name: float(np.abs(a[4:-4, 4:-4] - view).mean()) for name, view in {
        "native": b[4:-4, 4:-4], "vertical_flip": b[::-1][4:-4, 4:-4],
        "horizontal_flip": b[:, ::-1][4:-4, 4:-4], "down4": b[:-8, 4:-4],
        "up4": b[8:, 4:-4], "right4": b[4:-4, :-8], "left4": b[4:-4, 8:],
    }.items()}


def pass_folders(samples, frame):
    if samples == 256:
        return RUN / "passes-high" / f"{frame:04d}"
    root = "control48-cold/cold" if samples == 48 else f"cuda-{samples}/warm"
    return A5 / root / "frames" / f"{frame:04d}"


def pass_audit(window_map):
    result = {}
    for window, frames in window_map.items():
        rows = []
        groups = [16, 48, 256] if window == "event" else [16, 48]
        for f in frames:
            row = {"frame": f, "passes": {}}
            for kind in ("beauty", "albedo", "normal"):
                pixels = {s: read_pfm(pass_folders(s, f) / f"{kind}.pfm", 1920, 1080, M.require)
                          for s in groups}
                stats = {}
                for s, data in pixels.items():
                    info = {"minimum": float(data.min()), "maximum": float(data.max()),
                            "rgb_mean": data.mean(axis=(0, 1), dtype=np.float64).tolist(),
                            "out_of_unit_rgb_fraction": float(((data < 0) | (data > 1)).mean())}
                    if kind == "normal":
                        length = np.linalg.norm(data, axis=2)
                        info["normal_length_over_one_fraction"] = float((length > 1.00001).mean())
                        info["normal_length_mean"] = float(length.mean())
                    stats[s] = info
                row["passes"][kind] = {"statistics": stats, "same_pass_alignment": {
                    f"{s}-vs-{groups[-1]}": shifted_error(pixels[s], pixels[groups[-1]]) for s in groups[:-1]
                }}
                if kind != "beauty":
                    # Pixel-wise edge agreement with display-linear intensity is
                    # diagnostic only. A light or specular edge can lack a guide edge.
                    guide = pixels[groups[-1]]
                    beauty = read_pfm(pass_folders(groups[-1], f) / "beauty.pfm", 1920, 1080, M.require)
                    be = np.abs(np.diff(beauty, axis=0)).mean(axis=2)
                    ge = np.abs(np.diff(guide, axis=0)).mean(axis=2)
                    row["passes"][kind]["beauty_edge_corr"] = {
                        "native": float(np.corrcoef(be.ravel(), ge.ravel())[0, 1]),
                        "vertical_flip": float(np.corrcoef(be.ravel(), ge[::-1].ravel())[0, 1]),
                    }
            rows.append(row)
        result[window] = rows
    return result


def run(stage):
    started = time.time_ns()
    M.require(M.read(START)["started_ns"] < started and M.read(START)["prereg_sha256"] == M.digest(PREREG),
              "HOLD_PREREG", "sealed experiment")
    layout = windows()
    if stage in ("scene", "camera"):
        from scene_control import FRAMES
        layout = {label: [f for f in fs if f in FRAMES] for label, fs in layout.items()}
    frames = [f for segment in layout.values() for f in segment]
    roster = sources(stage, frames)
    target = RUN / f"metrics-{stage}"
    target.mkdir()
    (target / "crops").mkdir()
    (target / "input").mkdir()
    for window, window_frames in layout.items():
        for arm, paths in roster.items():
            path = target / "input" / window / arm
            path.mkdir(parents=True)
            for f in window_frames:
                if f in paths:
                    (path / f"{f:04d}.png").symlink_to(paths[f])
    pairs = {"base": RETAINED_PAIRS, "ablation": ABLATION_PAIRS, "all": HIGH_PAIRS, "range": RANGE_PAIRS, "scene": SCENE_PAIRS, "camera": CAMERA_PAIRS}[stage]
    results = {}
    for window, fs in layout.items():
        results[window] = {f"{left}_vs_{right}": compare(target, window, left, right, roster, fs)
                           for left, right in pairs if left in roster and right in roster
                           and set(fs) <= roster[left].keys() and set(fs) <= roster[right].keys()}
    report = {"prereg_sha256": M.digest(PREREG), "start_sha256": M.digest(START), "started_ns": started,
              "finished_ns": time.time_ns(), "scope": R.launch.studio_media_scope()[1],
              "windows": results, "operands": {arm: {f: {"path": str(path), "sha256": M.digest(path)}
                                                     for f, path in paths.items()} for arm, paths in roster.items()}}
    if stage == "base":
        report["encoded_windows"] = encoded_windows(layout)
    if stage == "all":
        report["passes"] = pass_audit(layout)
    prior.atomic_once(target / "receipt.json", report, 0o444)


if __name__ == "__main__":
    if sys.argv[1:] not in (["base"], ["ablation"], ["all"], ["range"], ["scene"], ["camera"]):
        raise SystemExit(2)
    run(sys.argv[1])
