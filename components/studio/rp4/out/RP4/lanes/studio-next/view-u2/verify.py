"""Run the real-render oracle and check the synchronized delivery."""
import json
from math import isfinite
import os
from pathlib import Path
import subprocess
import sys

try:
    import numpy as np
    from PIL import Image

    from assemble import (ENV, EVIDENCE, FIRST, FPS, LAST, Layout, PANEL_SIZE, PANEL_X, PANEL_Y,
                          RETICLE, ROOT, SIZE, SOURCE_AUDIO_RATE, STUDY, U1, hero_path, reticle_xy,
                          sha, sources)
except ImportError as error:
    print(json.dumps({"reason": str(error), "retry_when": "gate dependency is available",
                      "next_command": ["./check.sh", *sys.argv[1:]], "rc": 2}))
    sys.exit(2)


PIXEL_LIMIT = .35
RAY_LIMIT_MM = 1.5
MATRIX_LIMIT = 2e-5
POSE_LIMIT = 1e-6
PANEL_RGB_LIMIT = 5
CAP_OBJECTS = {"PLAY Button", "PLAY triangle"}
HOLD = range(174, 194)
EXPECTED_DEPTH = {"behind": "behind", "near": "clipped_depth", "far": "clipped_depth",
                  "outside_crop": "outside_crop", "sampled_depth": "occluded",
                  "edge_ray": "unresolved"}
NEGATIVE_NAMES = {"eye_mount", "stale_pose", "film_gate"}


def load(path):
    return json.loads(path.read_text())


def stop_if(condition, message):
    if condition:
        raise ValueError(message)


def max_delta(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        stop_if(a.keys() != b.keys(), "snapshot fields changed")
        return max((max_delta(a[key], b[key]) for key in a), default=0)
    if isinstance(a, list) and isinstance(b, list):
        stop_if(len(a) != len(b), "snapshot vector length changed")
        return max((max_delta(x, y) for x, y in zip(a, b)), default=0)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        diff = abs(a - b)
        stop_if(not isfinite(diff), "non-finite snapshot component")
        return diff
    stop_if(a != b, "snapshot labels disagree")
    return 0


def check_inputs():
    pins = load(EVIDENCE / "input-pins.json")
    for path, info in pins["files"].items():
        stop_if(sha(Path(path)) != info["sha256"], f"input digest mismatch: {path}")
    upstream = load(U1 / "MANIFEST.json")
    for name in ("take.blend", "take.mp4", "evidence/render-frames.jsonl", "scene_adapter.py",
                 "rig_contract.py", "render_take.py", "scope.py"):
        expected = upstream["files"][name]["sha256"]
        stop_if(expected != pins["files"][str(U1 / name)]["sha256"],
                f"U1 upstream manifest disagrees for {name}")
    return pins


def check_calibration(directory, mode, scene_digest):
    row = load(directory / "calibration-source.json")
    stop_if(row["mode"] != mode or row["scene_sha256"] != scene_digest, "calibration source mismatch")
    stop_if(row["snapshots_sha256"] != sha(directory / "snapshots.jsonl"), "snapshot digest mismatch")
    stop_if(len(row["fixtures"]) != 10 or len(row["seek"]) != 12, "incomplete calibration coverage")
    defects = []
    mount = row["mount"]
    if not mount["accepted"]:
        defects.append(dict(check="eye_mount", frame=mount["frame"], test=mount["mount"],
                            expected=mount["intended_bone"], actual=mount["tested_parent"],
                            forward_vector_error=mount["forward_vector_error"]))
    for sample in row["seek"]:
        if not sample["accepted"]:
            defects.append(dict(check="stale_pose", frame=sample["frame"],
                                actual_pose_frame=sample["pose_source_frame"],
                                maximum_delta=sample["max_component_delta"]))
    cases = []
    for fixture in row["fixtures"]:
        stop_if(sha(directory / fixture["png"]) != fixture["png_sha256"], f"fixture digest mismatch {fixture['id']}")
        stop_if("llvmpipe" not in fixture["renderer"].lower(), "fixture not rendered on CPU")
        stop_if(len(fixture["markers"]) != 6, f"missing fiducial {fixture['id']}")
        stop_if(any(fixture["depth_tests"][name] != status for name, status in EXPECTED_DEPTH.items()) or
                abs(1 - fixture["depth_tests"]["center_ray_dot"]) >= MATRIX_LIMIT or
                fixture["unsupported_optics"]["status"] != "unresolved", f"projection domain {fixture['id']}")
        distances = [m["inverse_ray_distance_mm"] for m in fixture["markers"]]
        pixels = [m["reprojection_error_px"] for m in fixture["markers"]]
        stop_if(not all(isfinite(v) and v >= 0 for v in pixels + distances) or
                any(m["inverse_ray_parameter_m"] <= 0 for m in fixture["markers"]), "invalid fiducial witness")
        report = dict(case=fixture["name"], id=fixture["id"], frame=fixture["frame"],
                      max_reprojection_px=max(pixels), max_inverse_ray_mm=max(distances),
                      projection_matrix_delta=fixture["blender_projection_delta"])
        cases.append(report)
        if (max(pixels) >= PIXEL_LIMIT or max(distances) >= RAY_LIMIT_MM
                or fixture["blender_projection_delta"] >= MATRIX_LIMIT):
            defects.append(dict(check="film_gate", expected=fixture["optics"]["sensor_fit"],
                                actual=fixture["tested_sensor_fit"], **report))
    return {
        "fiducials": sum(len(f["markers"]) for f in row["fixtures"]), "cases": cases, "mount": mount,
        "max_reprojection_px": max(c["max_reprojection_px"] for c in cases),
        "max_inverse_ray_mm": max(c["max_inverse_ray_mm"] for c in cases),
        "max_projection_delta": max(c["projection_matrix_delta"] for c in cases),
        "max_seek_delta": max(s["max_component_delta"] for s in row["seek"]), "seek": row["seek"],
        "thresholds": {"reprojection_px": PIXEL_LIMIT, "ray_distance_mm": RAY_LIMIT_MM,
                       "projection_matrix_delta": MATRIX_LIMIT, "pose_matrix_delta": POSE_LIMIT},
        "defects": defects,
    }


def matte_witness(frame, sample):
    image_path = STUDY / f"play-{frame:04d}.png"
    with Image.open(image_path) as image:
        mask = np.asarray(image.convert("L"))
    gaze = sample["gaze"]
    x, y = gaze["reticle_px"]
    stop_if(not (0 <= x < mask.shape[1] and 0 <= y < mask.shape[0]), f"reticle outside raster: {frame}")
    center_coverage = int(mask[int(y), int(x)])
    stop_if(center_coverage < 250 or gaze["first_hit"] not in CAP_OBJECTS
            or gaze["target_status"] != "in_frame", f"PLAY cap miss at {frame}")
    off_y, off_x = np.where(mask < 230)
    stop_if(not len(off_y), f"vacuous full-frame cap matte at {frame}")
    margin = float(np.min(np.hypot(off_x + .5 - x, off_y + .5 - y)))
    target_px = gaze["target_projection_px"]
    target_offset = float(np.hypot(x - target_px[0], y - target_px[1]))
    return dict(frame=frame, mask_code=center_coverage, margin_render_px=margin,
                target_offset_render_px=target_offset, first_hit=gaze["first_hit"],
                eye_png_sha256=sample["files"][f"eye-{frame:04d}.png"],
                cap_matte_sha256=sample["files"][image_path.name])


def check_audio(movie):
    start, end = ((FIRST - 1) * SOURCE_AUDIO_RATE // FPS, LAST * SOURCE_AUDIO_RATE // FPS)
    command = ["ffmpeg", "-v", "error", "-nostdin"]
    suffix = ["-map", "0:a:0", "-f", "f32le", "pipe:1"]
    source = subprocess.check_output(command + ["-i", str(U1 / "take.mp4"), "-af",
                                    f"atrim=start_sample={start}:end_sample={end}"] + suffix, env=ENV)
    actual = subprocess.check_output(command + ["-i", str(movie)] + suffix, env=ENV)
    reference = np.frombuffer(source, dtype="<f4").reshape(-1, 2)
    observed = np.frombuffer(actual, dtype="<f4").reshape(-1, 2)
    stop_if(len(reference) != end - start or not end - start <= len(observed) <= end - start + 1023,
            "unexpected decoded audio length")
    actual_pcm = observed[:len(reference)]
    denominator = np.linalg.norm(reference) * np.linalg.norm(actual_pcm)
    stop_if(denominator <= 0, "degenerate audio source")
    correlation = float(np.sum(reference * actual_pcm) / denominator)
    stop_if(not isfinite(correlation) or correlation < .99, "audio excerpt mismatch")
    return dict(source_sample_range=[start, end], decoded_samples=len(observed),
                alignment_correlation=correlation, sample_rate=SOURCE_AUDIO_RATE)


def check_media(directory, scene_digest):
    snapshots = [json.loads(line) for line in (directory / "snapshots.jsonl").open()]
    stop_if([row["frame"] for row in snapshots] != list(range(1, 289)), "incomplete snapshot range")
    movie = ROOT / "VIEWS_study.mp4"
    info = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(movie)], env=ENV))
    video, audio = info["streams"]
    stop_if((video["codec_type"], video["width"], video["height"], video["r_frame_rate"],
             video["nb_frames"], audio["codec_type"], audio["sample_rate"]) !=
            ("video", *SIZE, f"{FPS}/1", str(LAST - FIRST + 1), "audio", str(SOURCE_AUDIO_RATE)),
            "delivery stream contract failed")
    timing = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
         "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(movie)], env=ENV))["frames"]
    stop_if(len(timing) != LAST - FIRST + 1 or any(
            abs(float(t["best_effort_timestamp_time"]) - idx / FPS) > 1e-6 for idx, t in enumerate(timing)),
            "delivery timestamp mismatch")

    receipts = sources()
    hold, measurements = [], []
    layout = Layout()
    frame_bytes = SIZE[0] * SIZE[1] * 3
    command = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "4", "-i", str(movie),
               "-map", "0:v:0", "-filter_threads", "4", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, env=ENV) as job:
        try:
            for frame in range(FIRST, LAST + 1):
                pixels = job.stdout.read(frame_bytes)
                stop_if(len(pixels) != frame_bytes, f"missing delivery frame {frame}")
                sample = load(STUDY / f"frame-{frame:04d}.json")
                oracle = snapshots[frame - 1]
                stop_if(sample["frame"] != frame or sample["scene_sha256"] != scene_digest or
                        receipts[frame]["scene_sha256"] != scene_digest or
                        sample["camera"]["object"] != receipts[frame]["camera"] or
                        "llvmpipe" not in sample["cpu_renderer"].lower(), f"frame lineage {frame}")
                for name, digest in sample["code_sha256"].items():
                    stop_if(sha(ROOT / name) != digest, f"frame producer digest mismatch: {name}")
                for name, digest in sample["files"].items():
                    stop_if(sha(STUDY / name) != digest, f"frame image digest mismatch: {name}")
                pose = {
                    field: max_delta(sample[field], oracle[field])
                    for field in ("seconds", "camera", "world_from_bone", "play_cap_position_m", "views")
                }
                stop_if(max(pose.values()) > POSE_LIMIT, f"snapshot mismatch at {frame}: {pose}")
                decoded = np.frombuffer(pixels, dtype=np.uint8).reshape((SIZE[1], SIZE[0], 3))
                expected = np.asarray(layout.frame(frame, hero_path(frame, receipts), STUDY))
                y_slice = slice(PANEL_Y, PANEL_Y + PANEL_SIZE[1])
                errors = []
                for x in PANEL_X:
                    x_slice = slice(x, x + PANEL_SIZE[0])
                    a, b = decoded[y_slice, x_slice], expected[y_slice, x_slice]
                    errors.append(float(np.mean(np.abs(a.astype(np.int16) - b))))
                stop_if(max(errors) >= PANEL_RGB_LIMIT, f"decoded panel alignment {frame}: {errors}")
                cx, cy = reticle_xy(sample)
                roi = np.s_[cy - 18:cy + 19, cx - 18:cx + 19]
                ink = np.all(expected[roi] == RETICLE, axis=2)
                color_error = np.max(np.abs(decoded[roi][ink].astype(np.int16) - RETICLE), axis=1)
                visible = float(np.mean(color_error <= 55))
                stop_if(np.count_nonzero(ink) < 100 or visible < .60, f"delivery reticle mismatch {frame}")
                if frame in HOLD:
                    hold.append({**matte_witness(frame, sample), "delivery_reticle_xy": [cx, cy],
                                 "reticle_visible_fraction": visible})
                measurements.append(dict(frame=frame, panel_mean_rgb_error=errors,
                                         maximum_snapshot_delta=max(pose.values()), reticle_visible_fraction=visible))
            stop_if(bool(job.stdout.read(1)), "unexpected trailing delivery frame")
        finally:
            job.stdout.close()
        stop_if(job.wait() != 0, "decoder failed")
    return {
        "frames": measurements, "size": SIZE, "fps": FPS, "frame_range": [FIRST, LAST],
        "hold_frames": hold, "max_panel_error_rgb_codes": max(max(r["panel_mean_rgb_error"]) for r in measurements),
        "max_snapshot_delta": max(r["maximum_snapshot_delta"] for r in measurements),
        "min_cap_margin_render_px": min(h["margin_render_px"] for h in hold),
        "max_hold_target_offset_px": max(h["target_offset_render_px"] for h in hold),
        "audio": check_audio(movie), "clip_sha256": sha(movie),
    }


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("positive", "negative"):
        print(json.dumps({"reason": "invalid gate mode", "retry_when": "mode supplied",
                          "next_command": ["./check.sh", "positive"]}))
        return 2
    mode = sys.argv[1]
    directory = ROOT / ".runtime" / "checks" / f"{mode}-{os.getpid()}"
    directory.mkdir(parents=True, exist_ok=False)
    command = ["python3", "scope.py", f"check-{mode}", str(U1 / "take.blend"),
               "--python", "calibrate.py", "--", mode, str(directory)]
    try:
        pins = check_inputs()
        scene_digest = pins["files"][str(U1 / "take.blend")]["sha256"]
        process = subprocess.run(command, cwd=ROOT, env={**ENV, "RP4_CHECK_EVIDENCE": str(directory)})
        stop_if(process.returncode != 0, f"Blender calibration rc {process.returncode}; see {directory}")
        calibration = check_calibration(directory, mode, scene_digest)
        defects = calibration["defects"]
        receipt = {"mode": mode, "calibration": calibration, "blender_scope_command": command,
                   "blender_scope_rc": process.returncode}
        if mode == "positive":
            if defects:
                receipt.update(rc=2, verdict="positive_failed")
            else:
                receipt.update(rc=0, verdict="pass", media=check_media(directory, scene_digest))
        else:
            discriminating = (len(defects) == 3 and {r["check"] for r in defects} == NEGATIVE_NAMES
                              and any(r["check"] == "eye_mount" and r["actual"] == "bone_5" for r in defects)
                              and any(r["check"] == "stale_pose" and r["frame"] == 160 and
                                      r["actual_pose_frame"] == 159 for r in defects)
                              and any(r["check"] == "film_gate" and r["expected"] == "VERTICAL" and
                                      r["actual"] == "HORIZONTAL" for r in defects))
            receipt.update(rc=1 if discriminating else 2,
                           verdict="expected_rejections" if discriminating else "negative_failed")
        (directory / "gate.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps({"rc": receipt["rc"], "verdict": receipt["verdict"], "defects": defects,
                          "receipt": str(directory / "gate.json")}, ensure_ascii=False))
        return receipt["rc"]
    except Exception as error:
        refusal = {"reason": str(error), "retry_when": "reported gate dependency is satisfied",
                   "next_command": ["./check.sh", mode], "rc": 2}
        (directory / "gate.json").write_text(json.dumps(refusal, indent=2) + "\n")
        print(json.dumps(refusal))
        return 2


if __name__ == "__main__":
    sys.exit(main())
