"""Gate the evaluated staging, real renders, synchronized views and negative controls."""
import hashlib
import json
import math
from pathlib import Path
import stat
import subprocess
import sys

import numpy as np
from PIL import Image

from package_media import (ENV, LOCKED, ROOT, RUNTIME, STUDY, STUDY_FIRST, STUDY_LAST,
                           U1B, load, sha, sources, study_layout)

CAP = {"PLAY Button", "PLAY triangle"}
FRAME_COUNT = 288
WIDTH, HEIGHT = 1920, 1080
TRANSFER_START, TRANSFER_END = 190, 197
MIN_CLEARANCE = .12
ROOM = {"headroom_share": [.28, .54], "antenna_headroom_share": [.04, .28],
        "lead_room_share": [.34, .78]}
THRESHOLDS = {
    "minimum_joint_eye_area_px2": {"Notice": 300, "Approach": 850},
    "minimum_joint_eye_frame_share": .95,
    "maximum_pre_transfer_face_angle_deg": 55,
    "room_share": ROOM,
    "minimum_axis_margin_m": .03,
    "minimum_near_clearance_m": MIN_CLEARANCE,
    "maximum_pre_transfer_near_coc_px": .65,
    "maximum_post_transfer_play_coc_px": .18,
    "minimum_post_transfer_near_coc_px": 2.8,
    "maximum_eye_area_relative_error": .25,
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def eyes_pass(row, threshold, mattes=None):
    if min(eye["visible_px2"] for eye in row["eyes"].values()) < threshold:
        return False
    if mattes is not None and min(mattes.values()) < threshold:
        return False
    return True


def coverage(rows, thresholds=THRESHOLDS["minimum_joint_eye_area_px2"], matte=None):
    output = {}
    for shot, bounds in (("Notice", (1, 54)), ("Approach", (55, 202))):
        selected = rows[bounds[0] - 1:bounds[1]]
        counts = {side: sum(eye_row["eyes"][side]["visible_px2"] >= thresholds[shot]
                            and (matte is None or matte[eye_row["frame"]][side] >= thresholds[shot])
                            for eye_row in selected) for side in ("Left", "Right")}
        passing = sum(eyes_pass(row, thresholds[shot],
                                None if matte is None else matte[row["frame"]]) for row in selected)
        output[shot] = {"per_eye_pass_frames": counts, "both_pass_frames": passing, "frames": len(selected),
                        "minimum_area_px2": thresholds[shot], "share": passing / len(selected)}
    return output


def in_range(value, minimum, maximum):
    return minimum <= value <= maximum


def edge_violated(row):
    return row["prop_blocked_px2"] > .01


def axis_violated(signed):
    return signed > -THRESHOLDS["minimum_axis_margin_m"]


def near_violated(row):
    return row["clearance_m"] < MIN_CLEARANCE - 1e-8


def early_focus_violated(circle_px):
    return circle_px > THRESHOLDS["maximum_pre_transfer_near_coc_px"]


def rgb(path):
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))


def geometry_check(data):
    rows = data["frames"]
    require([r["frame"] for r in rows] == list(range(1, 203)), "incomplete U2 oracle")
    require([r["frame"] for r in data["untouched"]] == list(range(203, 289)),
            "incomplete adjoining shot oracle")
    require([cut for cut, _ in data["cuts"]] == [1, 55, 203, 222, 240], "incorrect cuts")
    require(max(data["max_bone_matrix_delta"], data["max_eye_fact_delta"],
                data["max_untouched_camera_delta"]) <= 1e-6, "source performance or later camera drift")
    require(all(v["share"] >= THRESHOLDS["minimum_joint_eye_frame_share"]
                for v in coverage(rows).values()), "U2 visible eye-patch area failed")
    for row in rows:
        f = row["frame"]
        for field, interval in ROOM.items():
            require(in_range(row[field], *interval), f"{field} at frame {f}: {row[field]}")
        x0, y0, x1, y1 = row["visor_bbox_px"]
        require(0 < x0 < x1 < WIDTH and 0 < y0 < y1 < HEIGHT, f"visor clipping at frame {f}")
        require(not near_violated(row["near_shell"]), f"near plane invasion at frame {f}")
        if f <= TRANSFER_START:
            eye = row["eyes"][row["nearer_eye"]]
            require(not edge_violated(eye) and eye["center_first_hit"] == f"FACE | {row['nearer_eye']} eye",
                    f"foreground eye occlusion at frame {f}")
            require(not early_focus_violated(row["blur_eye_px"][row["nearer_eye"]]),
                    f"near-eye blur at frame {f}")
            require(row["head_facing_angle_deg"] <= THRESHOLDS["maximum_pre_transfer_face_angle_deg"],
                    f"face not front three-quarter at frame {f}")
        if f >= TRANSFER_END:
            require(row["play_status"] == "in_frame" and row["play_first_hit"] in CAP,
                    f"PLAY visibility failed at frame {f}")
            require(row["blur_play_px"] <= THRESHOLDS["maximum_post_transfer_play_coc_px"]
                    and row["blur_eye_px"][row["nearer_eye"]] >= THRESHOLDS["minimum_post_transfer_near_coc_px"]
                    and abs(row["play_depth_m"] - row["play_first_hit_depth_m"]) < .014,
                    f"PLAY focus surface at frame {f}")
    for row in rows + data["untouched"]:
        for axis in ("action_side_fixed_m", "action_side_instant_m", "tv_axis_fixed_m", "tv_axis_instant_m"):
            require(not axis_violated(row[axis]), f"{axis} conflict at {row['frame']}")
    require(data["rail_peak_speed_m_per_s"]["1"] < .24 and data["rail_peak_speed_m_per_s"]["55"] < .60
            and data["rail_peak_rotation_deg_per_s"]["55"] < 15, "camera rail continuity")
    notice = rows[:54]
    require(all(r["dark_screen"]["first_hit"] == "CRT Screen" for r in notice),
            "CRT glass centre missed in Notice")
    require(all(0 < r["dark_screen"]["bbox_px"][0] < r["dark_screen"]["bbox_px"][2] < WIDTH
                and 0 < r["dark_screen"]["bbox_px"][1] < r["dark_screen"]["bbox_px"][3] < HEIGHT
                for r in notice), "CRT clipped in Notice")
    early, pivot = notice[0], min(notice, key=lambda r: r["dark_screen"]["head_to_screen_xy_deg"])
    screen_turn = early["dark_screen"]["head_to_screen_xy_deg"] - pivot["dark_screen"]["head_to_screen_xy_deg"]
    screen_yaw = pivot["dark_screen"]["head_forward_xy_deg"] - early["dark_screen"]["head_forward_xy_deg"]
    pixel_change = pivot["projected_head_direction_px"][0] - early["projected_head_direction_px"][0]
    require(screen_turn > 5 and screen_yaw > 5 and pixel_change > 9, "Notice gaze turn is not projected")
    continuity = load(U1B / "evidence" / "gate-positive-scene.json")["checks"]["continuity"]
    require(continuity["cut_frames"] == [55, 203, 222, 240] and continuity["contact_frame"] == 215
            and continuity["ignition_frame"] == 219, "protected contact/ignition source cue receipt")
    return {"start_frame": early["frame"], "pivot_frame": pivot["frame"],
            "head_to_screen_angle_reduction_deg": screen_turn, "head_yaw_change_deg": screen_yaw,
            "projected_bearing_change_px": pixel_change}


def edge_width(image, xy):
    """Estimate the render's supersampled 10–90% slanted-edge rise in pixels."""
    x, y = xy
    left, top = int(x) - 25, int(y) - 30
    patch = image[top:top + 61, left:left + 51, 0].astype(np.float64)
    yy, xx = np.indices(patch.shape)
    distance = xx + left + .5 - x - .22 * (yy + top + .5 - y)
    lo = np.median(patch[(distance > -15) & (distance < -8)])
    hi = np.median(patch[(distance < 15) & (distance > 8)])
    require(hi - lo > 100, f"focus chart lacks edge contrast at {xy}")
    bins = np.linspace(-8, 8, 129)
    weight, _ = np.histogram(distance, bins)
    signal, _ = np.histogram(distance, bins, weights=(patch - lo) / (hi - lo))
    brightness = np.maximum.accumulate(signal[weight > 0] / weight[weight > 0])
    coordinate = ((bins[:-1] + bins[1:]) / 2)[weight > 0]
    return float(np.interp(.9, brightness, coordinate) - np.interp(.1, brightness, coordinate))


def measure_focus(directory):
    trained = {}
    for row in load(directory / "renders.json"):
        files = row["files"]
        require(row["scene_sha256"] == sha(ROOT / "take.blend") and "llvmpipe" in row["renderer"].lower()
                and all(sha(directory / path) == digest for path, digest in files.items()),
                f"focus witness receipt mismatch {row['case']}")
        sharp, blurred = [rgb(directory / f"{row['case']}-{suffix}.png")
                          for suffix in ("reference", "dof")]
        for target in row["targets"].values():
            target["reference_edge_10_90_px"] = edge_width(sharp, target["pixel"])
            target["rendered_edge_10_90_px"] = edge_width(blurred, target["pixel"])
            target["edge_spread_increase_px"] = (target["rendered_edge_10_90_px"] -
                                                  target["reference_edge_10_90_px"])
        trained[row["case"]] = {key: value for key, value in row.items() if key != "files"}
    return trained


def focus_verdict(positive):
    require(set(positive) == {"notice-face", "approach-face", "play-acquired", "play-hold"},
            "incomplete production focus calibration")
    for case, row in positive.items():
        targets = row["targets"]
        protected = "near-eye" if case.endswith("face") else "play"
        near_blur = targets[protected]["edge_spread_increase_px"]
        require(-.25 <= near_blur <= .65, f"rendered focal surface blur in {case}: {near_blur}")
        if case.startswith("play"):
            eye_blur = targets["near-eye"]["edge_spread_increase_px"]
            require(eye_blur > 1., f"rendered focus transfer absent in {case}: {eye_blur}")
        if case == "approach-face":
            play_blur = targets["play"]["edge_spread_increase_px"]
            require(play_blur > 1., f"PLAY already sharp before focus transfer: {play_blur}")


def matte_and_screen(rows, beauty):
    digest = sha(ROOT / "take.blend")
    code_digest = sha(ROOT / "render.py")
    measurement, high_error = {}, 0.
    dark = []
    for row in rows:
        f = row["frame"]
        receipt = load(RUNTIME / "delivery" / f"{f:04d}.json")
        require(receipt["scene_sha256"] == digest and receipt["render_code_sha256"] == code_digest
                and receipt["samples"] == 24 and "llvmpipe" in receipt["renderer"].lower()
                and receipt["motion_blur"] is True
                and abs(receipt["shutter_frames"] - .30) < 1e-6
                and receipt["view"] == row["view"], f"delivery frame optics lineage at {f}")
        measurement[f] = {}
        for side, eye in row["eyes"].items():
            mask = RUNTIME / "mattes" / f"eye-{side.lower()}-{f:04d}.png"
            require(sha(mask) == receipt["files"][str(mask.relative_to(ROOT))],
                    f"eye-matte digest at frame {f} {side}")
            with Image.open(mask) as im:
                arr = np.asarray(im.convert("L"))
            require(arr.shape == (HEIGHT, WIDTH), f"eye-matte raster at frame {f}")
            area = int(np.count_nonzero(arr >= 128))
            measurement[f][side] = area
            expected = eye["visible_px2"]
            ratio_error = abs(area - expected) / expected
            high_error = max(high_error, ratio_error)
            require(ratio_error <= THRESHOLDS["maximum_eye_area_relative_error"],
                    f"ray and raster eye patch disagree at {f} {side}: {expected:.1f} vs {area}")
            if side == row["nearer_eye"] and f <= TRANSFER_START:
                x, y = map(int, eye["center_px"])
                require(arr[y, x] >= 128, f"near-eye centre missing in render at frame {f}")
        if f < 55:
            x, y = map(int, row["dark_screen"]["screen_px"])
            patch = rgb(beauty[f - 1])[y - 5:y + 6, x - 5:x + 6]
            luma = float(np.mean(patch @ np.array([.2126, .7152, .0722])))
            dark.append(luma)
            require(luma <= 82, f"Notice screen is not dark in render at {f}: {luma}")
    return measurement, high_error, max(dark)


def ffprobe(path, *args):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", *args, "-of", "json", str(path)], env=ENV))


def check_streams(path, frame_count):
    info = ffprobe(path, "-show_streams")
    require(len(info["streams"]) == 2, f"unexpected streams in {path.name}")
    video, audio = info["streams"]
    require((video["codec_type"], video["width"], video["height"], video["r_frame_rate"],
             int(video["nb_frames"]), audio["codec_type"], audio["sample_rate"]) ==
            ("video", WIDTH, HEIGHT, "24/1", frame_count, "audio", "48000"),
            f"stream contract {path.name}")
    frames = ffprobe(path, "-select_streams", "v:0", "-show_frames", "-show_entries",
                     "frame=best_effort_timestamp_time,key_frame")["frames"]
    require(len(frames) == frame_count and all(
        abs(float(row["best_effort_timestamp_time"]) - i / 24) <= 1e-6 for i, row in enumerate(frames)),
        f"frame timestamps {path.name}")
    return video, audio, [i + 1 for i, row in enumerate(frames) if row["key_frame"]]


def audio_packets(path):
    return ffprobe(path, "-select_streams", "a:0", "-show_packets", "-show_data_hash", "sha256",
                   "-show_entries", "packet=pts,duration,data_hash")["packets"]


def pcm(path):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
                                    "-map", "0:a:0", "-f", "s16le", "pipe:1"], env=ENV)


def decoded_video(path):
    launch = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "4", "-i", str(path),
              "-map", "0:v:0", "-filter_threads", "2", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    with subprocess.Popen(launch, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV) as process:
        while pixels := process.stdout.read(WIDTH * HEIGHT * 3):
            require(len(pixels) == WIDTH * HEIGHT * 3, f"partial video frame {path.name}")
            yield np.frombuffer(pixels, dtype=np.uint8).reshape((HEIGHT, WIDTH, 3))
        require(process.wait() == 0, f"video decode failed for {path.name}")


def mae(decoded, expected):
    return float(np.mean(np.abs(decoded.astype(np.int16) - expected)))


def take_and_review(beauty):
    take = ROOT / "take.mp4"
    review = ROOT / "REVIEW_blind.mp4"
    _, take_audio, keyframes = check_streams(take, FRAME_COUNT)
    _, review_audio, review_keys = check_streams(review, FRAME_COUNT * 2)
    require(set((1, 55, 203, 222, 240)).issubset(keyframes), "cut keyframes absent")
    require(289 in review_keys, "blind clips do not have a seek point at the comparison cut")
    packets = audio_packets(LOCKED)
    require(packets and all(p["data_hash"].startswith("SHA256:") for p in packets)
            and audio_packets(take) == packets and take_audio["codec_name"] == "aac", "locked AAC differs")
    expected = pcm(LOCKED)[:576000 * take_audio["channels"] * 2]
    require(review_audio["channels"] == take_audio["channels"] and pcm(review) == expected + expected,
            "blind review does not duplicate the same locked PCM samples")
    require(stat.S_IMODE((ROOT / "KEY_operator.json").stat().st_mode) == 0o600, "blind key mode")
    key = load(ROOT / "KEY_operator.json")
    require(set(key) == {"X", "Y", "nonce"} and {key["X"], key["Y"]} == {"view-u1b", "view-u3"},
            "blind key format")
    anchor_frames = {1, 29, 181, 197, 288}
    review_max_error = 0.
    for index, picture in enumerate(decoded_video(review)):
        frame = index % FRAME_COUNT + 1
        if frame not in anchor_frames:
            continue
        label = "X" if index < FRAME_COUNT else "Y"
        reference = (beauty[frame - 1] if key[label] == "view-u3"
                     else U1B / ".runtime" / "beauty" / f"{frame:04d}.png")
        region = np.s_[:975:3, ::3]
        difference = mae(picture[region], rgb(reference)[region])
        require(difference < 6, f"blind review picture mismatch at encoded frame {index + 1}")
        review_max_error = max(review_max_error, difference)
    require(index + 1 == FRAME_COUNT * 2, "incomplete blind video decode")
    high_error = 0.
    decoded = decoded_video(take)
    for count, (picture, reference) in enumerate(zip(decoded, beauty, strict=True), 1):
        error = mae(picture[::2, ::2], rgb(reference)[::2, ::2])
        require(error < 6, f"take encoded wrong frame at {count}: {error}")
        high_error = max(high_error, error)
    require(count == FRAME_COUNT, "incomplete hero video decode")
    return {"take_frames": count, "locked_aac_packets": len(packets), "cut_keyframes": keyframes,
            "take_max_subsampled_rgb_mae": high_error,
            "review_frames": FRAME_COUNT * 2, "review_compared_source_frames": 2 * len(anchor_frames),
            "review_max_subsampled_rgb_mae_without_labels": review_max_error,
            "review_identical_pcm_samples_per_channel": 576000,
            "locked_pcm_segment_sha256": hashlib.sha256(expected).hexdigest()}


def study_sources(rows):
    hold_margin, hold_offsets = [], []
    source_digest = sha(ROOT / "take.blend")
    render_digest = sha(ROOT / "render.py")
    for frame in range(STUDY_FIRST, STUDY_LAST + 1):
        row = load(STUDY / f"frame-{frame:04d}.json")
        hero = row["camera"]["object"]
        require(row["frame"] == frame and row["scene_sha256"] == source_digest
                and row["render_code_sha256"] == render_digest and "llvmpipe" in row["renderer"].lower()
                and row["views"][hero] == rows[frame - 1]["view"],
                f"study and hero pose differ at {frame}")
        source = load(U1B / "facts" / f"{frame:04d}.json")
        require(source["world_from_bone"] == row["world_from_bone"], f"study rig pose drift at {frame}")
        require(all(sha(ROOT / name) == digest for name, digest in row["files"].items()),
                f"study image digest at {frame}")
        if 174 <= frame <= 193:
            with Image.open(STUDY / f"play-{frame:04d}.png") as im:
                matte = np.asarray(im.convert("L"))
            x, y = row["gaze"]["reticle_px"]
            require(row["gaze"]["first_hit"] in CAP and row["gaze"]["target_status"] == "in_frame"
                    and matte[int(y), int(x)] >= 230, f"ocular reticle missed PLAY at {frame}")
            off_y, off_x = np.where(matte < 230)
            hold_margin.append(float(np.min(np.hypot(off_x + .5 - x, off_y + .5 - y))))
            target_x, target_y = row["gaze"]["target_projection_px"]
            hold_offsets.append(math.hypot(target_x - x, target_y - y))
    require(len(hold_margin) == 20 and min(hold_margin) > 0 and max(hold_offsets) < .02,
            "study PLAY hold projection or rendered matte")
    return {"frames": STUDY_LAST - STUDY_FIRST + 1,
            "play_hold_frames": len(hold_margin), "play_hold_matte_min_edge_px": min(hold_margin),
            "play_hold_center_max_error_px": max(hold_offsets)}


def study_check(beauty, rows):
    sources_report = study_sources(rows)
    movie = ROOT / "VIEWS_study.mp4"
    _, audio, _ = check_streams(movie, sources_report["frames"])
    start, end = (STUDY_FIRST - 1) * 2000, STUDY_LAST * 2000
    stride = audio["channels"] * 2
    expected_sound = np.frombuffer(pcm(LOCKED)[start * stride:end * stride], dtype="<i2").astype(np.float64)
    delivered_sound = np.frombuffer(pcm(movie), dtype="<i2").astype(np.float64)
    require(len(expected_sound) <= len(delivered_sound) <= len(expected_sound) + 1023 * audio["channels"],
            "study audio extent")
    delivered_sound = delivered_sound[:len(expected_sound)]
    norm = np.linalg.norm(expected_sound) * np.linalg.norm(delivered_sound)
    correlation = float(np.dot(expected_sound, delivered_sound) / norm) if norm > 0 else None
    require(correlation is not None and correlation >= .99, "study audio synchronization")
    high_mae = [0.] * 3
    layout = study_layout()
    for frame, decoded in zip(range(STUDY_FIRST, STUDY_LAST + 1), decoded_video(movie), strict=True):
        expected = np.asarray(layout.frame(frame, beauty[frame - 1], STUDY))
        for i, x in enumerate((32, 656, 1280)):
            region = np.s_[230:806:2, x:x + 608:2]
            err = mae(decoded[region], expected[region])
            require(err < 5, f"study stream panel {i} at {frame}: {err}")
            high_mae[i] = max(high_mae[i], err)
    return sources_report | {"panels_max_subsampled_rgb_mae": high_mae,
                             "audio_source_sample_range": [start, end], "audio_correlation": correlation}


def positive(directory):
    data = load(directory / "geometry.json")
    rows = data["frames"]
    turn = geometry_check(data)
    focus = measure_focus(ROOT / "evidence" / "focus-positive")
    focus_verdict(focus)
    beauty = sources()
    matte, worst_error, dark_luma = matte_and_screen(rows, beauty)
    binocular = coverage(rows, matte=matte)
    require(all(row["share"] >= THRESHOLDS["minimum_joint_eye_frame_share"] for row in binocular.values()),
            "verified exposure misses acceptance share")
    worst = {}
    for shot, (first, last) in {"Notice": (1, 54), "Approach": (55, 202)}.items():
        candidates = []
        for f in range(first, last + 1):
            for side in ("Right", "Left"):
                patch = rows[f - 1]["eyes"][side]
                area = patch["visible_px2"]
                pixels = matte[f][side]
                candidates.append((min(area, pixels), f, side, area, pixels))
        area_bound, f, side, predicted, pixels = min(candidates)
        worst[shot] = {"frame": f, "side": side, "u2_area_px2": predicted, "rendered_area_px2": pixels,
                       "limiting_area_px2": area_bound,
                       "blocker_depth_gap_m": rows[f - 1]["eyes"][side]["blocker_depth_gap_m"]}
    return {"status": "PASS_TECHNICAL", "rc": 0, "thresholds": THRESHOLDS,
            "coverage": binocular, "worst_exposure": worst, "notice_turn": turn,
            "max_ray_to_matte_relative_error": worst_error, "max_notice_dark_screen_luma": dark_luma,
            "focus_render_calibration": focus, "media": take_and_review(beauty),
            "study": study_check(beauty, rows)}


def negative(directory):
    source = load(directory / "profile.json")["frames"]
    require([row["frame"] for row in source] == list(range(1, 203)), "profile test missing frames")
    profile = coverage(source)
    profile_kills = [shot for shot, evidence in profile.items()
                     if evidence["share"] < THRESHOLDS["minimum_joint_eye_frame_share"]]
    require(profile_kills, "profile cameras survived the area gate")
    contrast = load(directory / "contrasts.json")
    edge = contrast["edge"]
    require(edge["base"]["center_first_hit"] == edge["expected_eye"]
            and edge["mutant"]["center_first_hit"] == edge["expected_eye"]
            and not edge_violated(edge["base"]) and edge_violated(edge["mutant"])
            and edge["mutant"]["visible_px2"] < edge["base"]["visible_px2"],
            "partial eye occlusion did not kill with an intact centre")
    corner = contrast["corner"]
    require(not near_violated(corner["base"]) and near_violated(corner["mutant"]),
            "near-frustum corner control survived")
    axis = contrast["axis"]
    require(not axis_violated(axis["base_m"]) and axis["mutant_m"] > .03 and axis_violated(axis["mutant_m"]),
            "opposite axis camera survived")
    focus = measure_focus(ROOT / "evidence" / "focus-negative")["background-focus"]
    baseline_focus = measure_focus(ROOT / "evidence" / "focus-positive")["approach-face"]
    target = focus["targets"]["near-eye"]
    baseline_target = baseline_focus["targets"]["near-eye"]
    require(early_focus_violated(target["model_circle_px"])
            and not early_focus_violated(baseline_target["model_circle_px"])
            and target["edge_spread_increase_px"] > 1
            and target["edge_spread_increase_px"] > baseline_target["edge_spread_increase_px"] + 1,
            "background focus survived rendered sharpness contrast")
    controls = {
        "u1b_profile_cameras": {"failed_shots": profile_kills, "coverage": profile},
        "near_eye_edge_centre_clear": edge,
        "background_focus": focus,
        "crossed_axis": axis,
        "near_plane_corner_prop": corner,
    }
    return {"status": "REJECTED_CONTROLS", "rc": 1, "controls": controls}


def main():
    mode, location = sys.argv[1:]
    directory = Path(location)
    try:
        if mode == "positive":
            report = positive(directory)
        elif mode == "negative":
            report = negative(directory)
        elif mode == "geometry-preflight":
            report = {"rc": 0, "notice_turn": geometry_check(load(directory / "geometry.json"))}
        elif mode == "focus-preflight":
            report = measure_focus(directory)
            if set(report) != {"background-focus"}:
                focus_verdict(report)
            report["rc"] = 0
        else:
            raise ValueError("invalid mode")
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, ValueError) as error:
        print(json.dumps({"status": "HARNESS_ERROR", "reason": str(error), "rc": 2,
                          "retry_when": "the missing input or failing assertion is resolved",
                          "next_command": ["./check.sh", mode]}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return report["rc"]


if __name__ == "__main__":
    sys.exit(main())
