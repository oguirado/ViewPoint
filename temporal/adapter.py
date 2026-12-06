# SPDX-License-Identifier: AGPL-3.0-only
"""Motion-compensated gross-defect screen for decoded Studio video."""

import argparse
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import io
from itertools import combinations
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types

import av
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "components/vision-engine"))
from visioncore import cite, gop, ids, layout, params

CONTROLS = Path(__file__).with_name("controls.json")
RUNS = Path(__file__).with_name("runs")
CORPUS = (Path.home() / "Documentos/vp3d-prodgpu/ab")
SHOT = ROOT / "components/studio/production/adapter/episode_shot.py"
CHECK_ID = "render.flicker"
METRICS = ("flicker", "transition")
CONTAINERS = {".mp4": "mov", ".mov": "mov", ".mkv": "matroska"}
MIN_REFERENCE_SAMPLES = 256


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_controls():
    raw = CONTROLS.read_bytes()
    config = json.loads(raw)
    require(config["schema"] == "viewpoint.temporal-controls/v1", "unknown controls schema")
    return config, hashlib.sha256(raw).hexdigest()


def write_json(path, value, *, exclusive=False):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, allow_nan=False, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            if exclusive:
                path.hardlink_to(temp)
            else:
                temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def nonblind_path(path):
    path = Path(path)
    require(all("blind" not in part.casefold() for part in path.parts), "blind media is outside this screen")
    resolved = path.resolve(strict=True)
    require(all("blind" not in part.casefold() for part in resolved.parts), "blind media is outside this screen")
    return resolved


def corpus_path(path):
    resolved = nonblind_path(CORPUS / path)
    require(resolved.is_relative_to(CORPUS), "input escapes the reference corpus")
    return resolved


@contextmanager
def pinned_movie(path, expected):
    resolved = nonblind_path(path)
    require(resolved.is_file() and resolved.suffix.lower() in CONTAINERS, "expected a local movie file")
    with resolved.open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() == expected, "movie digest mismatch")
        source.seek(0)
        yield source, CONTAINERS[resolved.suffix.lower()]
        source.seek(0)
        require(hashlib.file_digest(source, "sha256").hexdigest() == expected, "movie changed during decode")


def decode(source, container):
    source.seek(0)
    options = {"enable_drefs": "0"} if container == "mov" else {}
    with av.open(source, format=container, options=options) as movie:
        require(len(movie.streams.video) == 1, "expected exactly one picture stream")
        video = movie.streams.video[0]
        video.codec_context.thread_count = 2
        yield from movie.decode(video)


@dataclass
class Frame:
    rgb: np.ndarray
    gray: np.ndarray
    texture: np.ndarray
    pts: int
    time_base: str
    key: bool


def cut_plan(source, container, policy, declared):
    thumbs = [
        cv2.resize(frame.to_ndarray(format="rgb24"), (96, 54), interpolation=cv2.INTER_AREA).astype(np.int16)
        for frame in decode(source, container)
    ]
    n = len(thumbs)
    require(n >= 5 and all(type(i) is int and 0 < i < n for i in declared), "invalid cut or too few decoded frames")

    def dirty(a, b):
        changed = np.max(np.abs(thumbs[a] - thumbs[b]), axis=2) > policy["cut_delta_rgb8"]
        return gop.dirty_ppm_of(int(changed.sum()), changed.size)

    changes = [0] + [dirty(i - 1, i) for i in range(1, n)]
    # A short global flash returns to its prior image. Keep the whole pulse in the same scene.
    for i, change in enumerate(changes.copy()):
        if change < policy["cut_dirty_ppm"]:
            continue
        for end in range(i + 1, min(i + 3, n)):
            if changes[end] >= policy["cut_dirty_ppm"] and dirty(i - 1, end) <= policy["flash_return_ppm"]:
                changes[i] = changes[end] = 0
                break
    for i in declared:
        changes[i] = 1_000_000
    cut_params = dict(params.PARAMS, CUT_PPM_1F=policy["cut_dirty_ppm"], CUT_PPM_2F=1_000_001)
    return gop.plan_gops(changes, cut_params), n


class Alignment:
    def __init__(self, width, height, policy):
        scale = policy["analysis_scale"]
        tile, self.columns, self.rows = layout.grid_params(width, height)
        require(tile % scale == 0, "analysis scale must divide the vision-engine tile")
        self.tile = tile
        self.step = tile // scale
        self.size = ((width + scale - 1) // scale, (height + scale - 1) // scale)
        require(min(self.size) >= 32, "decoded picture too small for optical flow")
        y, x = np.indices(self.size[::-1], dtype=np.float32)
        self.grid = np.stack((x, y), axis=-1)
        self.y0 = np.arange(0, self.size[1], self.step)
        self.x0 = np.arange(0, self.size[0], self.step)
        self.tile_area = self.sum_tiles(np.ones(self.size[::-1], np.int32))
        self.flow_size = tuple(max(16, d // policy["flow_scale"]) for d in self.size)
        self.policy = policy

    def frame(self, decoded):
        reduced = cv2.resize(decoded.to_ndarray(format="rgb24"), self.size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(reduced, cv2.COLOR_RGB2GRAY)
        texture = gray.astype(np.float32) - cv2.GaussianBlur(gray, (7, 7), 0).astype(np.float32)
        return Frame(reduced.astype(np.float32), gray, texture, decoded.pts, str(decoded.time_base), decoded.key_frame)

    def motion(self, a, b):
        left = cv2.resize(a.gray, self.flow_size, interpolation=cv2.INTER_AREA)
        right = cv2.resize(b.gray, self.flow_size, interpolation=cv2.INTER_AREA)
        displacement = cv2.calcOpticalFlowFarneback(
            left, right, None, pyr_scale=0.5, levels=4, winsize=29, iterations=4, poly_n=7,
            poly_sigma=1.5, flags=0
        )
        displacement = cv2.resize(displacement, self.size)
        displacement *= np.array(self.size, np.float32) / self.flow_size
        return displacement

    @staticmethod
    def warp(value, coords):
        return cv2.remap(value, coords, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    def visible(self, a, b, flow, inverse):
        coords = self.grid + flow
        w, h = self.size
        in_bounds = ((coords[..., 0] >= 0) & (coords[..., 0] < w - 1)
                     & (coords[..., 1] >= 0) & (coords[..., 1] < h - 1))
        roundtrip = flow + self.warp(inverse, coords)
        consistent = np.sum(roundtrip ** 2, axis=2) <= self.policy["roundtrip_px"] ** 2
        warped_texture = self.warp(b.texture, coords)
        # A gain change can preserve the sign and geometry of local contrast.
        contrast = np.maximum(np.abs(a.texture), np.abs(warped_texture))
        texture_ok = np.abs(a.texture - warped_texture) <= self.policy["structure_error_rgb8"] + contrast / 2
        return (in_bounds & consistent & texture_ok).astype(np.float32)

    def edge(self, left, right):
        forward, backward = self.motion(left, right), self.motion(right, left)
        return ((forward, self.visible(left, right, forward, backward)),
                (backward, self.visible(right, left, backward, forward)))

    def residual(self, frames, edges, start, stop):
        direction = 1 if stop > start else -1
        coords = self.grid
        valid = np.ones(self.size[::-1], dtype=bool)
        for i in range(start, stop, direction):
            flow, visible = edges[min(i, i + direction)][direction < 0]
            valid &= self.warp(visible, coords) >= 0.999
            coords = coords + self.warp(flow, coords)
        return frames[start].rgb - self.warp(frames[stop].rgb, coords), valid

    def sum_tiles(self, values):
        return np.add.reduceat(np.add.reduceat(values, self.y0, axis=0), self.x0, axis=1)

    def metric(self, values, valid):
        counts = self.sum_tiles(valid.astype(np.int32))
        sums = self.sum_tiles(np.where(valid, values, 0).astype(np.float64))
        scores = np.full(counts.shape, np.nan)
        np.divide(sums, counts, out=scores, where=counts >= self.tile_area * self.policy["tile_valid_fraction"])
        return {
            "scores": scores, "valid": int(valid.sum()), "pixels": valid.size,
            "sum": float(sums.sum()), "eligible_tiles": int(np.isfinite(scores).sum()),
        }

    def measure(self, frames, edges, index, left, right, contact):
        neighbors = range(max(left, index - 2), min(right, index + 3))
        residuals = {i: self.residual(frames, edges, index, i) for i in neighbors if i != index}
        scores = {}
        if index - 1 in residuals:
            delta, valid = residuals[index - 1]
            scores["transition"] = self.metric(np.mean(np.abs(delta), axis=2), valid)
        if len(residuals) >= 3:
            # Third strongest same-sign RGB deviation. Two neighbors alone can be the pulse itself.
            valid = np.stack([mask for _, mask in residuals.values()])
            signed = np.stack([np.where(mask[..., None], delta, 0) for delta, mask in residuals.values()])
            high = np.partition(signed, -3, axis=0)[-3]
            low = np.partition(signed, 2, axis=0)[2]
            pulse = np.maximum(np.maximum(high, -low), 0).mean(axis=2)
            scores["flicker"] = self.metric(pulse, valid.sum(axis=0) >= 3)
        coverage = None
        if contact is not None:
            x0, y0, x1, y1 = contact
            scale = self.policy["analysis_scale"]
            prior = residuals.get(index - 1)
            coverage = 0.0 if prior is None else float(prior[1][
                y0 // scale:(y1 + scale - 1) // scale, x0 // scale:(x1 + scale - 1) // scale
            ].mean())
        return scores, coverage


def measure_movie(source, container, policy, cuts=(), contacts=None, *, suppress_cut_reset=False):
    """Keep only the frames and flow fields needed for the centered temporal window."""
    cv2.setNumThreads(2)
    require(cite.is_vision_check(CHECK_ID), "screen check is missing from vision-engine")
    plan, count = cut_plan(source, container, policy, cuts)
    cut_indices = {row["start"] for row in plan if row["cut"]}
    reset_indices = set() if suppress_cut_reset else cut_indices
    contacts = {} if contacts is None else contacts
    check_points = [0, *sorted(reset_indices), count]
    iterator = decode(source, container)
    first = next(iterator)
    width, height = first.width, first.height
    align = Alignment(width, height, policy)
    for i, (x0, y0, x1, y1) in contacts.items():
        require(0 <= i < count and 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height, "invalid contact binding")
    frames = {0: align.frame(first)}
    edges = {}
    candidates = []
    window = deque(zip(check_points, check_points[1:]))
    last_pts = None
    for i in range(count):
        left, right = window[0]
        if i >= right:
            window.popleft()
            left, right = window[0]
        for j in range(max(frames) + 1, min(count, i + 3)):
            frame = next(iterator)
            require((frame.width, frame.height) == (width, height), "picture changes dimensions")
            frames[j] = align.frame(frame)
            if j not in reset_indices:
                edges[j - 1] = align.edge(frames[j - 1], frames[j])
        frame = frames[i]
        require(frame.pts is not None and (last_pts is None or frame.pts > last_pts), "non-monotone decoded PTS")
        last_pts = frame.pts
        metrics, coverage = align.measure(frames, edges, i, left, right, contacts.get(i))
        candidates.append({"frame": i, "pts": frame.pts, "time_base": frame.time_base, "key": frame.key,
                           "cut": i in cut_indices, "metrics": metrics, "contact_coverage": coverage})
        frames.pop(i - 2, None)
        edges.pop(i - 2, None)
    require(next(iterator, None) is None and candidates[0]["key"], "incomplete decoded GOP roster")
    return width, height, plan, candidates


def read_render_receipt(entry):
    movie = corpus_path(entry["file"])
    raw = corpus_path(movie.with_name("receipt.json")).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == entry["render_receipt_sha256"], "render receipt digest mismatch")
    receipt = json.loads(raw)
    require(receipt["files"][movie.name] == entry["sha256"] and receipt["decoded"]["count"] == entry["count"],
            "render receipt does not bind the movie and its frame count")
    return movie, receipt


def check_decoded_roster(rows, receipt):
    require([row["pts"] for row in rows] == receipt["decoded"]["pts"]
            and {row["time_base"] for row in rows} == {str(Fraction(*receipt["decoded"]["time_base"]))},
            "decoded timestamps differ from the render receipt")


def evaluate_reference(entry, policy, binding):
    movie, receipt = binding
    with pinned_movie(movie, entry["sha256"]) as (source, container):
        result = measure_movie(source, container, policy)
    check_decoded_roster(result[3], receipt)
    return result


def finite_peak(array):
    data = array[np.isfinite(array)]
    require(data.size > 0, "A/A stratum has no comparable tiles")
    return float(data.max())


def toolchain():
    return {
        "adapter_sha256": digest(Path(__file__)),
        "vision_sha256": {name: digest(ROOT / f"components/vision-engine/visioncore/{name}.py")
                          for name in ("gop", "cite", "ids", "layout", "params")},
        "opencv": cv2.__version__, "numpy": np.__version__, "pyav": av.__version__,
        "libav": {name: list(version) for name, version in av.library_versions.items()},
    }


def calibration(config, controls_sha):
    entries = config["calibration"]
    require(len(entries) >= 3, "at least three independent cold references are required")
    require(all(config["clean"]["sha256"] != entry["sha256"] for entry in entries), "held-out media used in A/A")
    bindings = [read_render_receipt(entry) for entry in entries]
    captures = []
    for entry, (_, receipt) in zip(entries, bindings):
        require(receipt["schema"] == "vp3d.a5d-reference/v1", "expected an A5D cold-render receipt")
        require(receipt["samples"] >= MIN_REFERENCE_SAMPLES and receipt["started_ns"] < receipt["finished_ns"],
                "A/A needs converged cold renders with a recorded execution interval")
        first = entry["source_first"]
        require(receipt["frames"] == list(range(first, first + entry["count"])), "A/A source frame roster mismatch")
        captures.append({key: receipt[key] for key in
                         ("cold_cache", "samples", "scene_sha256", "shot_sha256", "worker_sha256", "started_ns")}
                        | {"cgroup": receipt["scope"]["cgroup"]})
    for field in ("cold_cache", "cgroup", "started_ns"):
        require(all(row[field] for row in captures) and len({row[field] for row in captures}) == len(entries),
                f"A/A replays must have distinct {field} bindings")
    for field in ("samples", "scene_sha256", "shot_sha256", "worker_sha256"):
        require(len({row[field] for row in captures}) == 1, f"A/A replays disagree on {field}")
    policy = config["policy"]
    measures = [evaluate_reference(entry, policy, binding) for entry, binding in zip(entries, bindings)]
    require(len({m[:2] for m in measures}) == 1, "A/A mixes picture geometries")
    rows = [{entry["source_first"] + row["frame"]: row for row in result[3]}
            for entry, result in zip(entries, measures)]
    common = sorted(set.intersection(*(set(replay) for replay in rows)))
    require(len(common) >= 5, "A/A references need a shared centered measurement window")
    limits = {}
    for kind in METRICS:
        indexed = [{i: row["metrics"][kind]["scores"] for i, row in replay.items() if kind in row["metrics"]}
                   for replay in rows]
        peaks = [finite_peak(np.concatenate([a.ravel() for a in replay.values()])) for replay in indexed]
        spread = []
        for a, b in combinations(indexed, 2):
            comparable = [np.abs(a[i] - b[i]).ravel() for i in common if i in a and i in b]
            require(comparable, "A/A replays have no shared metric samples")
            spread.append(finite_peak(np.concatenate(comparable)))
        limits[kind] = {"peak_by_replay_rgb8": peaks, "peak_pairwise_spread_rgb8": spread,
                        "limit_rgb8": max(peaks) + max(spread) * policy["envelope_spread_weight"]
                        + policy["envelope_padding_rgb8"]}
    return {"schema": "viewpoint.temporal-envelope/v1", "controls_sha256": controls_sha, "toolchain": toolchain(),
             "policy": policy, "replays": entries, "captures": captures, "common_source_frames": common,
            "dimensions": list(measures[0][:2]), "metrics": limits}


def locate(frame, index, width, height):
    y, x = map(int, index)
    tile, _, _ = layout.grid_params(width, height)
    return {"tile": [x, y], "rect_px": [x * tile, y * tile, min((x + 1) * tile, width), min((y + 1) * tile, height)],
            "field": ids.field_id(frame, layout.morton(x, y), width, height)}


def summarize(measurement, envelope, media_sha, *, source_first=None):
    width, height, plan, measured = measurement
    require([width, height] == envelope["dimensions"], "movie geometry has no calibrated A/A envelope")
    policy = envelope["policy"]
    key_starts = [row["frame"] for row in measured if row["key"]]
    report = {"schema": "viewpoint.temporal-screen/v1", "check_id": CHECK_ID, "purpose": "gross_defect_screen",
              "movie_sha256": media_sha, "grid": layout.grid_ident(width, height), "controls_sha256": envelope["controls_sha256"],
              "limits_rgb8": {kind: row["limit_rgb8"] for kind, row in envelope["metrics"].items()},
              "frames": [], "encoded_gops": [], "analysis_gops": [], "contact_holds": []}
    ineligible = []
    actual = plan_index = 0
    for data in measured:
        i = data["frame"]
        if actual + 1 < len(key_starts) and i == key_starts[actual + 1]:
            actual += 1
        if plan_index + 1 < len(plan) and i == plan[plan_index + 1]["start"]:
            plan_index += 1
        row = {key: data[key] for key in ("frame", "pts", "time_base", "cut", "contact_coverage")}
        row.update(encoded_gop=ids.gop_id(actual), analysis_gop=ids.gop_id(plan_index), metrics={}, findings=[],
                   unconfirmed_transitions=[])
        if source_first is not None:
            row["source_frame"] = source_first + i
        for kind, metric in data["metrics"].items():
            values = metric["scores"]
            valid_fraction = metric["valid"] / metric["pixels"]
            stats = {"eligible_tiles": metric["eligible_tiles"], "valid_pixels": metric["valid"],
                     "valid_fraction": round(valid_fraction, 6), "sum_rgb8": round(metric["sum"], 6),
                     "mean_rgb8": round(metric["sum"] / metric["valid"], 6) if metric["valid"] else None,
                     "peak_tile": None}
            row["metrics"][kind] = stats
            if metric["eligible_tiles"]:
                index = np.unravel_index(np.nanargmax(values), values.shape)
                stats["peak_tile"] = {**locate(i, index, width, height), "rgb8": round(float(values[index]), 6)}
                for hit in np.argwhere(values > report["limits_rgb8"][kind]):
                    row["findings"].append({"kind": kind, **locate(i, hit, width, height),
                                            "rgb8": round(float(values[tuple(hit)]), 6)})
            if valid_fraction < policy["frame_valid_fraction"] or not metric["eligible_tiles"]:
                ineligible.append({"frame": i, "metric": kind})
        if data["contact_coverage"] is not None and data["contact_coverage"] < policy["contact_valid_fraction"]:
            report["contact_holds"].append(i)
        report["frames"].append(row)
    # A one-sided transition can be a reveal or a residual at a motion boundary.
    # Centered pulses stand on their own. Boiling requires a repeat in consecutive transitions.
    transitions = [{tuple(hit["tile"]) for hit in row["findings"] if hit["kind"] == "transition"}
                   for row in report["frames"]]
    for i, row in enumerate(report["frames"]):
        adjacent = set().union(*transitions[max(0, i - 1):i], *transitions[i + 1:i + 2])
        row["findings"], raw = [], row["findings"]
        for hit in raw:
            target = "findings" if hit["kind"] == "flicker" or tuple(hit["tile"]) in adjacent else "unconfirmed_transitions"
            row[target].append(hit)
    for group, starts in (("encoded", key_starts), ("analysis", [row["start"] for row in plan])):
        for number, (start, end) in enumerate(zip(starts, [*starts[1:], len(measured)])):
            frames = report["frames"][start:end]
            summary = {"gop": ids.gop_id(number), "start": start, "end_exclusive": end,
                       "cuts": [row["frame"] for row in frames if row["cut"]], "metrics": {},
                       "findings": [{**finding, "frame": row["frame"]} for row in frames for finding in row["findings"]]}
            for kind in METRICS:
                stats = [row["metrics"][kind] for row in frames if kind in row["metrics"]]
                samples = sum(stat["valid_pixels"] for stat in stats)
                peaks = [stat["peak_tile"] for stat in stats if stat["peak_tile"] is not None]
                summary["metrics"][kind] = {"scored_frames": len(stats), "valid_pixels": samples,
                    "mean_rgb8": round(sum(stat["sum_rgb8"] for stat in stats) / samples, 6) if samples else None,
                    "peak_tile": max(peaks, key=lambda peak: peak["rgb8"], default=None)}
            report[group + "_gops"].append(summary)
    report["coverage_holds"] = ineligible
    any_findings = any(row["findings"] for row in report["frames"])
    measured_kinds = {kind for row in report["frames"] for kind in row["metrics"]}
    if report["contact_holds"]:
        report["status"] = "HOLD_CONTACT"
    elif ineligible or measured_kinds != set(METRICS):
        report["status"] = "HOLD_COVERAGE"
    elif any_findings:
        report["status"] = "HOLD_TEMPORAL"
    else:
        report["status"] = "PASS"
    return report


def screen_file(movie, expected, envelope, cuts=(), contacts=None):
    try:
        with pinned_movie(movie, expected) as (source, container):
            measurement = measure_movie(source, container, envelope["policy"], cuts, contacts)
    except (av.FFmpegError, cv2.error, StopIteration) as exc:
        raise ValueError(f"unable to measure the decoded picture: {exc}") from exc
    return summarize(measurement, envelope, expected)


def fixture_movie(config, clean_movie, kind):
    """Make encoded controls from the held-out decoded picture entirely in memory."""
    clean, spec = config["clean"], config["fixture"]
    data = io.BytesIO()
    with pinned_movie(clean_movie, clean["sha256"]) as (source, container):
        with av.open(data, mode="w", format="mp4") as out:
            interval = spec["encoded_key_interval"]
            stream = out.add_stream("libx264rgb", rate=spec["fps"], options={
                "crf": "0", "preset": "ultrafast", "x264-params": f"keyint={interval}:min-keyint={interval}:scenecut=0"
            })
            for i, frame in enumerate(decode(source, container)):
                if not i:
                    stream.width, stream.height, stream.pix_fmt = frame.width, frame.height, "rgb24"
                rgb = frame.to_ndarray(format="rgb24")
                if kind == "flicker" and i in spec["flicker"]["frame_indices"]:
                    tile, _, _ = layout.grid_params(frame.width, frame.height)
                    x, y = spec["flicker"]["tile"]
                    roi = rgb[y * tile:(y + 1) * tile, x * tile:(x + 1) * tile]
                    roi[:] = np.minimum(roi.astype(np.int16) + spec["flicker"]["lift_rgb8"], 255)
                elif kind == "cut" and i >= spec["cut"]["frame_index"]:
                    rgb = cv2.rotate(rgb, cv2.ROTATE_180)
                elif kind == "contact" and i == spec["occluded_contact"]["frame_index"]:
                    occluder = spec["occluded_contact"]
                    x0, y0, x1, y1 = occluder["rect_px"]
                    y, x = np.indices((y1 - y0, x1 - x0))
                    cell = occluder["cutout_cell_px"]
                    rgb[y0:y1, x0:x1] = (((x // cell + y // cell) % 2) * 255).astype(np.uint8)[..., None]
                for packet in stream.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)
    data.seek(0)
    return data


def matches_flicker(report, fixture):
    hits = {(row["frame"], row["encoded_gop"], tuple(hit["tile"]))
            for row in report["frames"] for hit in row["findings"] if hit["kind"] == "flicker"}
    expected = {(i, fixture["encoded_gop"], tuple(fixture["tile"])) for i in fixture["frame_indices"]}
    return hits == expected


def check_default(directory):
    """Exercise the normal CLI path with a missing settings file and stand-ins for Blender imports."""
    missing = directory / "absent-default-settings.json"
    modules = {name: types.ModuleType(name) for name in ("bpy", "bpy_extras.object_utils", "mathutils")}
    modules["bpy_extras.object_utils"].world_to_camera_view = object()
    modules["mathutils"].Vector = object()
    originals = {name: sys.modules.get(name) for name in modules}
    argv = sys.argv
    sys.modules.update(modules)
    sys.argv = [str(SHOT), "--", str(missing)]
    try:
        try:
            runpy.run_path(str(SHOT), run_name="__main__")
        except FileNotFoundError as exc:
            return Path(exc.filename) == missing
        return False
    finally:
        sys.argv = argv
        for name, value in originals.items():
            if value is None:
                sys.modules.pop(name)
            else:
                sys.modules[name] = value


def check_studio(entry, binding, envelope_path, report_path):
    movie, receipt = binding
    process = subprocess.run(
        [sys.executable, "-B", "-P", str(SHOT), "--temporal-screen", str(movie),
         "--movie-sha256", entry["sha256"], "--envelope", str(envelope_path), "--envelope-sha256",
         digest(envelope_path), "--out", str(report_path)], text=True, capture_output=True, check=False
    )
    require(process.returncode == 0 and process.stdout.strip() == "PASS",
            f"Studio opt-in hook failed: {process.stdout} {process.stderr}")
    report = json.loads(report_path.read_bytes())
    require(report["status"] == "PASS" and report["movie_sha256"] == entry["sha256"]
            and report["envelope_sha256"] == digest(envelope_path), "Studio report does not bind its inputs")
    check_decoded_roster(report["frames"], receipt)
    return report


def check(mode):
    config, controls_sha = read_controls()
    RUNS.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=mode + "-", dir=RUNS))
    envelope = calibration(config, controls_sha)
    envelope_path = directory / "envelope.json"
    write_json(envelope_path, envelope)
    clean = config["clean"]
    clean_binding = read_render_receipt(clean)
    fixture = config["fixture"]
    contact = fixture["occluded_contact"]
    contacts = {contact["frame_index"]: contact["rect_px"]}

    def control(kind, *, broken_cut=False, points=None, control_envelope=envelope):
        data = fixture_movie(config, clean_binding[0], kind)
        movie_sha = hashlib.file_digest(data, "sha256").hexdigest()
        measured = measure_movie(data, "mov", envelope["policy"], contacts=points, suppress_cut_reset=broken_cut)
        report = summarize(measured, control_envelope, movie_sha, source_first=clean["source_first"])
        write_json(directory / f"{kind}.json", report)
        return report

    def cut_pass(report):
        i = fixture["cut"]["frame_index"]
        row = report["frames"][i]
        return row["cut"] and not row["metrics"] and not row["findings"] and report["status"] == "PASS"

    if mode == "missed-flicker":
        # Disable pulse detection on the same planted media by raising its limit to the RGB8 maximum.
        muted = envelope | {"metrics": envelope["metrics"] | {
            "flicker": envelope["metrics"]["flicker"] | {"limit_rgb8": np.iinfo(np.uint8).max}}}
        report = control("flicker", control_envelope=muted)
        i = fixture["flicker"]["frame_indices"][0]
        require(report["frames"][i]["metrics"]["flicker"]["peak_tile"]["rgb8"]
                > envelope["metrics"]["flicker"]["limit_rgb8"], "negative flicker lacks a measured pulse")
        status = "PASS" if matches_flicker(report, fixture["flicker"]) else "HOLD_COVERAGE"
    elif mode == "cut-rejected":
        report = control("cut", broken_cut=True)
        row = report["frames"][fixture["cut"]["frame_index"]]
        require(row["cut"] and "transition" in row["metrics"], "negative cut lacks a cross-boundary measurement")
        status = "PASS" if cut_pass(report) else "HOLD_CUT"
    elif mode == "occluded-contact":
        report = control("contact", points=contacts)
        status = "HOLD_CONTACT" if report["status"] == "HOLD_CONTACT" and report["contact_holds"] == list(contacts) else "PASS"

    if mode != "positive":
        write_json(directory / "check.json", {"status": status, "mode": mode, "screen_status": report["status"],
                                              "movie_sha256": report["movie_sha256"],
                                              "envelope_sha256": digest(envelope_path)})
        return status

    heldout = summarize(evaluate_reference(clean, envelope["policy"], clean_binding), envelope, clean["sha256"],
                        source_first=clean["source_first"])
    write_json(directory / "clean.json", heldout)
    flicker = control("flicker")
    cut = control("cut")
    visible = control("unoccluded", points=contacts)
    hidden = control("contact", points=contacts)
    require(heldout["status"] == "PASS" and not any(row["cut"] for row in heldout["frames"]),
            f"clean motion failed: {directory}")
    require(flicker["status"] == "HOLD_TEMPORAL" and matches_flicker(flicker, fixture["flicker"]),
            f"incorrect flicker localization: {directory}")
    require(cut_pass(cut), f"hard cut failed: {directory}")
    require(visible["status"] == "PASS" and hidden["status"] == "HOLD_CONTACT"
            and hidden["contact_holds"] == list(contacts), f"contact control: {directory}")
    require(check_default(directory), "the Studio hook is active by default")
    joined = directory / "studio-hook.json"
    live = check_studio(clean, clean_binding, envelope_path, joined)
    require(live["frames"] == [
        {key: value for key, value in row.items() if key != "source_frame"} for row in heldout["frames"]
    ], "Studio hook did not consume the same decoded final movie")
    oidn = config["oidn"]
    oidn_path = directory / "oidn-4.json"
    check_studio(oidn, read_render_receipt(oidn), envelope_path, oidn_path)
    write_json(directory / "check.json", {"status": "PASS", "hook_default_off": True, "hook_opt_in": True,
                                          "controls_sha256": controls_sha, "envelope_sha256": digest(envelope_path),
                                          "studio_hook_sha256": digest(joined), "oidn_report_sha256": digest(oidn_path),
                                          "oidn_render_receipt_sha256": oidn["render_receipt_sha256"]})
    print(f"Evidence {directory}")
    return "PASS"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("positive", "missed-flicker", "cut-rejected", "occluded-contact"))
    args = parser.parse_args()
    try:
        outcome = check(args.mode)
    except (OSError, ValueError, RuntimeError, cv2.error, av.FFmpegError) as exc:
        print(f"Temporal check failed: {exc}", file=sys.stderr)
        sys.exit(1)
    print(outcome)
    sys.exit(0 if outcome == "PASS" else 1)
