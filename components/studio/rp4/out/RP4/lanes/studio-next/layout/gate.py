#!/usr/bin/env python3
"""SN-C-LAYOUT gate.

  ./check.sh positive    verify package bytes, re-render Cycles ID masks on the CPU for the three
                         delivered cameras, recompute the preregistered gates -> rc 0
  ./check.sh negative    deliberate damages on scratch copies; each must be rejected -> rc 1
  anything else          -> rc 2

RAM/Toro holds exit 3. Refusals print JSON {reason, retry_when, next_command}.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import admit  # noqa: E402
import idmetrics  # noqa: E402
import sweep  # noqa: E402
from snlayout_model import (ARM, BG, BODY, CAP, HAND, H_PX, ID_COLOUR, SCREEN, W_PX, project, unit)  # noqa: E402

GIB = 1024 ** 3
BLEND = ROOT / "layout_pkg.blend"
DELIVERED = ("CAM_M", "CAM_A1", "CAM_A2")
SHOT_RANGE = (1, 288)
ENV = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
       "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none", "PATH": "/usr/bin:/bin"}
SCOPE = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
         "--expand-environment=no", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
         "-p", "MemorySwapMax=0", "--", "/usr/bin/taskset", "-c", "0-15"]


class Refused(Exception):
    pass


class Harness(Exception):
    pass


class DigestMismatch(Harness):
    pass


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def refusal(reason, mode, ram=None):
    retry = {"ram_admission_hold": "projected RAM headroom is at least 20 GiB",
             "toro_window_before_0845_europe_madrid": "outside the Toro window in Europe/Madrid"}
    payload = {"reason": reason, "retry_when": retry.get(reason, "correct the reported precondition and rerun"),
               "next_command": ["./check.sh", mode]}
    if ram is not None:
        payload["ram_admission"] = ram
    print(json.dumps(payload, sort_keys=True))


# ---- ID images ----------------------------------------------------------------------------------
_KEYS = {(int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255): part for part, (r, g, b) in ID_COLOUR.items()}


def decode_id(path, extra=None):
    """PNG -> (H, W) part ids; 0 where no class colour. Fails on any pixel that is not a class colour."""
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.int64)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    table = dict(_KEYS)
    table.update(extra or {})
    ids = np.zeros(key.shape, dtype=np.int32)
    seen = key == 0                       # black = no geometry (world strength 0 during ID renders)
    for value, part in table.items():
        hit = key == value
        ids[hit] = part
        seen |= hit
    unknown = int((~seen).sum())
    if unknown:
        raise Harness(f"id_pixel_not_a_class_colour:{Path(path).name}:{unknown}")
    return ids


def luminance(path):
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64) / 255.0
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


# ---- analysis -----------------------------------------------------------------------------------
def beat_gate(result, motion, camera_fixed=True):
    """Beat-level subset of the gates (visibility, pixels, framing, stroke, camera fixed) for camera sweeps
    that rendered only the beat and contact frames."""
    g = load(ROOT / "GATES.json")["tags"]
    fr = result["frames"]
    checks = {}

    def add(name, value, ok, limit):
        checks[name] = {"value": value, "pass": bool(ok), "limit": limit}

    st = result["stroke"]
    for key in ("stroke_travel_mm", "stroke_visible_mm", "stroke_px", "stroke_projection_factor", "screen_width_factor"):
        add(key, st[key], st[key] >= g[f"{key}_min"]["value"], g[f"{key}_min"]["value"])
    for beat, frame_no in sweep.beats(motion).items():
        if str(frame_no) not in fr:
            continue
        m = fr[str(frame_no)]
        hand, cap, screen = m["hand"], m["cap"], m["screen"]
        add(f"hand_visible_{beat}", hand["visible_frac"], hand["visible_frac"] >= g["hand_visible_frac_min"]["value"], g["hand_visible_frac_min"]["value"])
        lim = g["cap_visible_frac_min"]["value"][beat]
        add(f"cap_visible_{beat}", cap["visible_frac"], cap["visible_frac"] >= lim, lim)
        add(f"screen_visible_{beat}", screen["visible_frac"], screen["visible_frac"] >= g["screen_visible_frac_min"]["value"], g["screen_visible_frac_min"]["value"])
        px = g["min_visible_px"]["value"]
        for part, name, limit in ((hand, "hand", px["hand"]), (cap, "cap", px["cap_impact"] if beat == "impact" else px["cap"]), (screen, "screen", px["screen"])):
            add(f"{name}_px_{beat}", part["visible_px"], part["visible_px"] >= limit, limit)
        rb, tb = m["framing"]["robot_bbox"], m["framing"]["tv_bbox"]
        rm, tm = g["framing_robot_margin_frac_min"]["value"], g["framing_tv_margin_frac_min"]["value"]
        add(f"robot_in_frame_{beat}", rb, rb[0] >= rm * W_PX and rb[1] >= rm * H_PX and rb[2] <= (1 - rm) * W_PX and rb[3] <= (1 - rm) * H_PX, rm)
        add(f"tv_in_frame_{beat}", tb, tb[0] >= tm * W_PX and tb[1] >= tm * H_PX and tb[2] <= (1 - tm) * W_PX and tb[3] <= (1 - tm) * H_PX, tm)
        if beat in ("anticipation", "release"):
            lim = g["hand_outline_bg_frac_min"]["value"][beat]
            add(f"hand_outline_bg_{beat}", hand["outline_bg_frac"], hand["outline_bg_frac"] >= lim, lim)
    add("camera_fixed", camera_fixed, camera_fixed == g["camera_fixed"]["value"], g["camera_fixed"]["value"])
    failed = [k for k, v in checks.items() if not v["pass"]]
    return {"pass": not failed, "failed": failed, "checks": checks, "report": {}, "min_margin": None}


def mask_motion(log, expected=None):
    if log.get("schema") != "rp4.sn-layout-masks/v3":
        raise Harness("mask_motion_record_missing")
    motion = log["motion"]
    if log["motion_sha256"] != sweep.digest(motion) or (expected is not None and expected != motion):
        raise Harness("mask_motion_binding_mismatch")
    return motion


def camera_fixed(scan, frame_range):
    start, end = frame_range
    if (scan["first_frame"], scan["last_frame"], scan["samples"]) != (start, end, end - start + 1):
        raise Harness(f"camera_scan_incomplete:{scan['name']}")
    return scan["first_changed_frame"] is None and scan["world_max_delta"] == scan["projection_max_delta"] == 0.0


def analyze(masks_dir, motion, cams, gate_fn=None):
    masks_dir = Path(masks_dir)
    log = load(masks_dir / "masks_log.json")
    motion = mask_motion(log, motion)
    frames = log["frames"]
    if gate_fn is None and not set(sweep.measured_frames(motion)).issubset(frames):
        raise Harness("incomplete_motion_frames")
    out = {}
    for cam_name in cams:
        facts = log["cameras"][cam_name]
        cam = {"pos": np.array(facts["pos"]), "rot": np.array(facts["rot"]), "lens": facts["lens"]}
        geometry = log["geometry"][cam_name]
        if set(geometry) != {str(frame) for frame in frames}:
            raise Harness(f"camera_frame_coverage:{cam_name}")
        stroke = log["stroke"][cam_name]
        if (stroke["source"] != "evaluated_PLAY_cap_front_face"
                or stroke["frames"] != {"rest": motion["contact"], "bottomed": motion["bottomed"]}):
            raise Harness(f"cap_stroke_binding:{cam_name}")
        result = {"stroke": stroke, "frames": {}}
        directory = masks_dir / cam_name
        for frame in frames:
            img = decode_id(directory / f"{frame:03d}_composite.png")
            solo = {}
            for part, name in ((HAND, "hand"), (CAP, "cap"), (SCREEN, "screen")):
                ref = decode_id(directory / f"{frame:03d}_ref_{name}.png")
                solo[part] = np.where(ref == part, part, 0)
            m = idmetrics.frame_metrics(img, solo)
            tu, tv, _ = project(cam, sweep.TV_POINTS, W_PX, H_PX)
            m["framing"] = {"robot_bbox": log["geometry"][cam_name][str(frame)]["robot_bbox"],
                            "tv_bbox": [round(float(x), 1) for x in (tu.min(), tv.min(), tu.max(), tv.max())]}
            measured = geometry[str(frame)]
            m.update({key: measured[key] for key in ("clearance_mm", "cap_face_gap_mm", "robot_fully_in_front")})
            result["frames"][str(frame)] = m
        fixed = camera_fixed(facts, log["shot_frame_range"])
        verdict = (sweep.gate(result, motion, camera_fixed=fixed, w=W_PX, h=H_PX) if gate_fn is None
                   else gate_fn(result, motion, camera_fixed=fixed))
        out[cam_name] = {"result": result, "verdict": verdict, "camera": {k: facts[k] for k in (
            "name", "lens", "location", "rotation_euler_xyz", "rotation_quaternion", "first_frame", "last_frame",
            "samples", "first_changed_frame", "world_max_delta", "projection_max_delta")},
            "seconds": facts["seconds"], "renders": facts["renders"]}
    return out


def summary(analysis, motion):
    beats = sweep.beats(motion)
    rows = {}
    for cam_name, entry in analysis.items():
        v, checks, res = entry["verdict"], entry["verdict"]["checks"], entry["result"]
        rows[cam_name] = {
            "pass": v["pass"], "failed": v["failed"], "min_margin": v["min_margin"],
            "stroke_px": res["stroke"]["stroke_px"], "stroke_visible_mm": res["stroke"]["stroke_visible_mm"],
            "stroke_travel_mm": res["stroke"]["stroke_travel_mm"],
            "stroke_witness": {k: res["stroke"][k] for k in ("source", "frames", "world_m", "pixel_xy")},
            "stroke_projection_factor": res["stroke"]["stroke_projection_factor"],
            "screen_width_factor": res["stroke"]["screen_width_factor"],
            "view_angle_off_cap_axis_deg": res["stroke"]["view_angle_off_cap_axis_deg"],
            "azimuth_off_tv_normal_deg": res["stroke"]["azimuth_off_tv_normal_deg"],
            "hand_visible": {b: checks[f"hand_visible_{b}"]["value"] for b in beats},
            "cap_visible": {b: checks[f"cap_visible_{b}"]["value"] for b in beats},
            "screen_visible": {b: checks[f"screen_visible_{b}"]["value"] for b in beats},
            "hand_outline_bg": {b: checks[f"hand_outline_bg_{b}"]["value"] for b in ("anticipation", "release")},
            "cap_outline_bg": {b: res["frames"][str(f)]["cap"]["outline_bg_frac"] for b, f in beats.items()},
            "gap_anticipation_px": checks["gap_anticipation_px"]["value"],
            "gap_monotone_frames": checks["gap_monotone_frames"]["value"],
            "overlap_window_frames": checks["overlap_window_frames"]["value"],
            "precontact_clearance_mm": checks["precontact_clearance_mm"]["value"],
            "cap_face_gap_at_contact_mm": checks["contact_touch_mm"]["value"],
            "axial_clearance_at_contact_mm": res["frames"][str(motion["contact"])]["clearance_mm"],
            "camera_scan": entry["camera"],
            "release_clearance_mm": checks["release_clearance_mm"]["value"],
            "release_gap_px": checks["release_gap_px"]["value"],
            "gap_px": v["report"]["gap_px"],
            "visible_px": {b: {part: res["frames"][str(f)][part]["visible_px"] for part in ("hand", "cap", "screen")}
                           for b, f in beats.items()},
            "robot_bbox": {b: res["frames"][str(f)]["framing"]["robot_bbox"] for b, f in beats.items()},
            "tv_bbox": {b: res["frames"][str(f)]["framing"]["tv_bbox"] for b, f in beats.items()},
            "seconds": entry["seconds"], "renders": entry["renders"]}
    return rows


# ---- scoped execution ---------------------------------------------------------------------------
def verify_scope():
    group = admit.CGROUP / Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
    limits = {name: int((group / name).read_text()) for name in ("memory.high", "memory.max", "memory.swap.max")}
    cpus = sorted(os.sched_getaffinity(0))
    if (group.suffix != ".scope" or cpus != list(range(16))
            or limits != {"memory.high": 6 * GIB, "memory.max": 8 * GIB, "memory.swap.max": 0}):
        raise Harness(f"effective_scope_mismatch:{group}:{limits}:{cpus}:{os.nice(0)}")
    return {"cgroup": str(group), "limits_bytes": limits, "cpus": cpus, "nice": os.nice(0)}


def sandbox(argv, work):
    return ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net",
            "--bind", str(work), str(work), "--chdir", str(work), "--", *argv]


def inside(work, label, argv):
    scope = verify_scope()
    if scope["nice"] != int(os.environ["SN_LAYOUT_CALLER_NICE"]):
        raise Harness("scope_changed_caller_niceness")
    env = dict(ENV, HOME=str(work), TMPDIR=str(work), XDG_CACHE_HOME=str(work), XDG_CONFIG_HOME=str(work),
               BLENDER_USER_CONFIG=str(work), OMP_NUM_THREADS="16")
    out, err = work / f"{label}.stdout", work / f"{label}.stderr"
    with out.open("wb") as fo, err.open("wb") as fe:
        done = subprocess.run(sandbox(argv, work), cwd=work, env=env, stdout=fo, stderr=fe, check=False)
    (work / f"{label}.rc.json").write_text(json.dumps({"scope": scope, "rc": done.returncode, "argv": argv}, sort_keys=True) + "\n")
    sys.exit(done.returncode)


def run_in_scope(work, label, argv, commands):
    inner_cmd = ["/usr/bin/python3", "-I", "-B", str(ROOT / "gate.py"),
                 "--inside", str(work), label, "--", *argv]
    outer = dict(ENV, SN_LAYOUT_CALLER_NICE=str(os.nice(0)))
    for key in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
        if key in os.environ:
            outer[key] = os.environ[key]
    with (work / f"{label}.scope.stdout").open("wb") as fo, (work / f"{label}.scope.stderr").open("wb") as fe:
        done = subprocess.run(SCOPE + inner_cmd, env=outer, stdout=fo, stderr=fe, check=False, timeout=1800)
    record = load(work / f"{label}.rc.json") if (work / f"{label}.rc.json").exists() else {}
    commands.append({"label": label, "rc": done.returncode, "scope_rc": record.get("rc"), "argv": argv})
    if done.returncode != record.get("rc"):
        tail = (work / f"{label}.scope.stderr").read_text(errors="replace")[-1200:]
        raise Harness(f"{label}_rc_{done.returncode}:{tail}")
    return record


def scoped_command(work, label, argv, commands, expected_rc=0):
    admit.checkpoint()
    with (work / f"{label}.stdout").open("wb") as out, (work / f"{label}.stderr").open("wb") as err:
        done = subprocess.run(argv, cwd=work, stdout=out, stderr=err, check=False)
    commands.append({"label": label, "rc": done.returncode, "argv": argv})
    if done.returncode != expected_rc:
        tail = (work / f"{label}.stderr").read_text(errors="replace")[-1200:]
        raise Harness(f"{label}_rc_{done.returncode}:{tail}")


def blender(work, blend, script, args):
    return ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec", "-noaudio", "-t", "16", str(blend),
            "--python-exit-code", "4", "--python", str(ROOT / script), "--", *args]


# ---- contact shadows ----------------------------------------------------------------------------
def shadow_receipt(directory, frames, blend_sha):
    directory = Path(directory)
    log = load(directory / "shadow_log.json")
    if log.get("schema") != "rp4.sn-layout-shadows/v1" or log.get("blend_sha256") != blend_sha:
        raise Harness("shadow_scene_binding_mismatch")
    if log["camera"] != "CAM_M" or log["percent"] != 50:
        raise Harness("shadow_camera_or_scale_mismatch")
    if set(log["frames"]) != {str(frame) for frame in frames}:
        raise Harness("incomplete_shadow_probe_coverage")
    images = {f"{frame:03d}_{suffix}.png" for frame in frames for suffix in ("full", "norobot", "bare", "floormask")}
    if set(log["images"]) != images or any(sha(directory / name) != log["images"][name] for name in images):
        raise Harness("shadow_image_binding_mismatch")
    return log


def shadow_metrics(directory, motion, frames, blend_sha):
    """Darkening of the floor next to the soles and the stand feet, from three clay renders per frame."""
    directory = Path(directory)
    out = {}
    log = shadow_receipt(directory, frames, blend_sha)
    facts = log["camera_facts"]
    if not camera_fixed(facts, SHOT_RANGE):
        raise Harness("shadow_camera_is_animated")
    cam = {"pos": np.array(facts["pos"]), "rot": np.array(facts["rot"]), "lens": facts["lens"]}
    from snlayout_model import ROBOT, motion_pose
    for frame in frames:
        full, norobot, bare = (luminance(directory / f"{frame:03d}_{suffix}.png") for suffix in ("full", "norobot", "bare"))
        h, w = full.shape
        floor_id = decode_id(directory / f"{frame:03d}_floormask.png", extra={(188 << 16) | (188 << 8) | 188: 99})
        floor = floor_id == 99
        f_px = cam["lens"] / 18.0 * (w / 2)
        xs = (np.arange(w) + 0.5 - w / 2) / f_px
        ys = (h / 2 - np.arange(h) - 0.5) / f_px
        grid = np.stack([np.broadcast_to(xs, (h, w)), np.broadcast_to(ys[:, None], (h, w)), -np.ones((h, w))]).reshape(3, -1)
        direction = (np.asarray(cam["rot"]) @ grid).reshape(3, h, w)
        t = -cam["pos"][2] / direction[2]
        world_x = cam["pos"][0] + t * direction[0]
        world_y = cam["pos"][1] + t * direction[1]
        pose = motion_pose(motion, frame)

        def distance_to_box(cx, cy, yaw_deg, depth, width):
            a = np.radians(yaw_deg)
            lx = (world_x - cx) * np.cos(a) + (world_y - cy) * np.sin(a)
            ly = -(world_x - cx) * np.sin(a) + (world_y - cy) * np.cos(a)
            dx = np.maximum(np.abs(lx) - depth / 2, 0.0)
            dy = np.maximum(np.abs(ly) - width / 2, 0.0)
            return np.hypot(dx, dy)

        fd, fw, _ = ROBOT["boot"]
        boot = np.minimum.reduce([distance_to_box(f[0], f[1], f[2], fd, fw) for f in pose.feet.values()])
        feet = [(x, y, 0.078, 0.083) for x in (0.19, 1.4475) for y in (0.2925, 0.923)]
        stand = np.minimum.reduce([distance_to_box(foot[0], foot[1], 0.0, foot[2], foot[3]) for foot in feet])
        ring = floor & (boot > 0.005) & (boot <= 0.040)
        core = floor & (boot <= 0.015)
        near_stand = floor & (stand > 0.005) & (stand <= 0.040)
        floor_all = floor & (world_y < 1.5)

        def darkening(mask, a, b):
            n = int(mask.sum())
            if n == 0:
                return {"pixels": 0, "darkening": None}
            return {"pixels": n, "darkening": round(float(1 - (a[mask].mean() / max(b[mask].mean(), 1e-6))), 4)}

        out[str(frame)] = {"sole_ring_5_40mm": darkening(ring, full, norobot),
                           "sole_core_0_15mm": darkening(core, full, norobot),
                           "stand_feet_ring_5_40mm": darkening(near_stand, norobot, bare),
                           "floor_within_0_40m_of_soles": darkening(floor & (boot <= 0.40), full, norobot),
                           "floor_pixels": int(floor_all.sum())}
    return out


# ---- modes --------------------------------------------------------------------------------------
def check_manifest(mode, replacements=None):
    manifest = load(ROOT / "MANIFEST.json")
    if manifest.get("schema") != "rp4.sn-layout-manifest/v1" or manifest.get("unit") != "SN-C-LAYOUT":
        raise Harness("manifest_identity")
    files = manifest["files"]
    if not {"layout_pkg.blend", "GATES.json", "LAYOUT.json", "MOTION_CONTRACT.json",
            "upstream/SET.json", "upstream/set.py"}.issubset(files):
        raise Harness("manifest_required_files_missing")
    for rel, pin in files.items():
        path = (replacements or {}).get(rel, ROOT / rel)
        if not path.is_file():
            raise Harness(f"input_missing:{rel}")
        if sha(path) != pin["sha256"] or path.stat().st_size != pin["bytes"]:
            raise DigestMismatch(f"input_sha256_mismatch:{rel}")
    for rel, source in (("upstream/set.py", "e2e_set_source"), ("upstream/SET.json", "e2e_set_metadata")):
        if files[rel]["sha256"] != manifest["inputs"][source]["sha256"]:
            raise Harness(f"accepted_set_source_pin_mismatch:{rel}")
    return manifest


def blender_facts(work, label, blend, commands, args=("info",), prefix="INFO_JSON "):
    scoped_command(work, label, blender(work, blend, "measure.py", args), commands)
    text = (work / f"{label}.stdout").read_text(errors="replace")
    line = next((l for l in text.splitlines() if l.startswith(prefix)), None)
    if line is None:
        raise Harness(f"{label}_no_info")
    return json.loads(line[len(prefix):])


def measure_cameras(work, blend, cams, commands, frames=None):
    masks = work / f"masks_{len(commands)}"
    args = ["masks", "--out", str(masks), "--cams", ",".join(cams)]
    if frames:
        args += ["--frames", ",".join(str(f) for f in frames)]
    scoped_command(work, masks.name, blender(work, blend, "measure.py", args), commands)
    return masks


def set_interface():
    layout = load(ROOT / "LAYOUT.json")
    contract = load(ROOT / "MOTION_CONTRACT.json")
    canonical = load(ROOT / "upstream" / "SET.json")["button"]
    production = layout["production_set"]
    expected = {
        "cap_axis": canonical["axis_world"],
        "cap_rest_face_centre_m": canonical["rest_contact_world_m"],
        "glove_contact_point_m": canonical["rest_contact_world_m"],
        "glove_bottomed_point_m": canonical["depressed_contact_world_m"],
        "cap_travel_m": canonical["travel_m"],
        "floor_plane_z_m": 0.0,
    }
    if contract["targets"] != expected or production["targets"] != expected:
        raise Harness("production_set_interface_differs_from_accepted_E2E_SET")
    if (production["source_script_sha256"] != sha(ROOT / "upstream" / "set.py")
            or production["source_metadata_sha256"] != sha(ROOT / "upstream" / "SET.json")
            or layout["package"]["production_append_collections"] != ["SN_CAMERAS"]):
        raise Harness("production_set_provenance_or_append_boundary")
    return expected


def frozen_motion():
    motion = load(ROOT / "metrics" / "FROZEN_MOTION.json")["motion"]
    # The Blender builder uses the scene-facing name for the same selected motion.
    return motion | {"name": "PERF_STUB_v1_frozen"}


def positive(work):
    motion = frozen_motion()
    commands = []
    facts = blender_facts(work, "info", BLEND, commands)
    if facts["sn_motion"] != motion:
        raise Harness("blend_motion_differs_from_freeze")
    if facts["gpu"] != {"compute_device_type": "NONE", "scene_device": "CPU",
                        "dev_dri_present": False, "dev_nvidia_present": False}:
        raise Harness("gpu_visible_to_render_process")
    if (facts["frame_range"], facts["fps"], facts["resolution"], facts["active_camera"]) != (
            [1, 288], 24.0, [1920, 1080], "CAM_M"):
        raise Harness("package_clock_resolution_or_active_camera")
    masks = measure_cameras(work, BLEND, DELIVERED, commands)
    checkpoint = admit.checkpoint()
    analysis = analyze(masks, motion, DELIVERED)
    rows = summary(analysis, motion)
    layout = load(ROOT / "LAYOUT.json")
    shadow_frames = [facts["markers"][name] for name in
                     ("PLANT_AND_JAB", "BUTTON_BOTTOMED", "RECOVERY_AND_SCREEN")]
    shadow_dir = work / "shadows"
    blend_sha = sha(BLEND)
    scoped_command(work, "fresh_contact_shadows", blender(work, BLEND, "measure.py", [
        "shadow", "--out", str(shadow_dir), "--cam", "CAM_M", "--frames",
        ",".join(map(str, shadow_frames)), "--pct", "50",
    ]), commands)
    admit.checkpoint()
    shadows = shadow_metrics(shadow_dir, motion, shadow_frames, blend_sha)
    acceptance = layout["set"]["contact_shadows"]["acceptance"]
    shadow_rows = {}
    for frame, values in shadows.items():
        sole, stand = (values[key]["darkening"] for key in ("sole_ring_5_40mm", "stand_feet_ring_5_40mm"))
        shadow_rows[frame] = {"sole_ring_darkening": sole, "stand_feet_ring_darkening": stand,
                              "pass": sole is not None and stand is not None
                              and sole >= acceptance["sole_ring_5_40mm_darkening_min"]
                              and stand >= acceptance["stand_feet_ring_5_40mm_darkening_min"]}
    shadow_pass = all(row["pass"] for row in shadow_rows.values())
    shadow_report = {"acceptance": acceptance, "frames": shadow_rows, "pass": shadow_pass,
                     "render_receipt_sha256": sha(shadow_dir / "shadow_log.json")}
    partial = {
        "measurement_tag": "[MEASURED]", "mode": "positive", "status": "INCOMPLETE",
        "blend_sha256": blend_sha, "cameras": rows, "contact_shadows": shadow_report,
        "commands": commands,
    }
    (work / "partial.json").write_text(json.dumps(partial, sort_keys=True) + "\n")
    retimed = work / "retimed.blend"
    scoped_command(work, "retimed_fixture", blender(work, BLEND, "damage.py", ["retimed", str(retimed), "7"]), commands)
    replay = [sys.executable, "-I", "-B", str(ROOT / "tools" / "replay_motion.py"),
              "--inside", str(retimed), str(work / "retimed_replay")]
    scoped_command(work, "retimed_consumer", replay, commands)
    replay_report = load(work / "retimed_replay" / "report.json")
    replay_motion = load(work / "retimed_replay" / "masks" / "masks_log.json")["motion"]
    if (list(replay_report["cameras"]) != ["CAM_M"] or replay_motion["contact"] != motion["contact"] + 7
            or replay_report["motion_sha256"] != sweep.digest(replay_motion)):
        raise Harness("retimed_consumer_readback")
    stale = work / "unshifted_motion.json"
    stale.write_text(json.dumps(motion, sort_keys=True))
    mismatch = [sys.executable, "-I", "-B", str(ROOT / "tools" / "analyze_dir.py"),
                str(work / "retimed_replay" / "masks"), str(stale), "--cams", "CAM_M"]
    scoped_command(work, "retimed_stale_motion_contrast", mismatch, commands, expected_rc=2)
    if json.loads((work / "retimed_stale_motion_contrast.stdout").read_text())["reason"] != "mask_motion_binding_mismatch":
        raise Harness("retimed_stale_motion_control_failed_for_wrong_reason")
    passed = all(row["pass"] for row in rows.values()) and shadow_pass
    return (0 if passed else 1), {
        "measurement_tag": "[MEASURED]", "mode": "positive", "pass": passed,
        "resolution": [W_PX, H_PX], "gpu": facts["gpu"], "checkpoint": checkpoint,
        "blend_sha256": sha(BLEND), "gates_sha256": sha(ROOT / "GATES.json"),
        "cameras": rows, "checks_per_camera": {c: analysis[c]["verdict"]["checks"] for c in DELIVERED},
        "contact_shadows": shadow_report,
        "retimed_consumer": replay_report, "retimed_stale_motion_contrast": "mask_motion_binding_mismatch",
        "production_set_interface": set_interface(), "commands": commands,
    }


def negative(work):
    flipped = work / "flipped.blend"
    shutil.copyfile(BLEND, flipped)
    with flipped.open("r+b") as stream:
        first = stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0] ^ 1]))
    try:
        check_manifest("negative", {"layout_pkg.blend": flipped})
    except DigestMismatch as error:
        if str(error) != "input_sha256_mismatch:layout_pkg.blend":
            raise
    else:
        raise Harness("flipped_byte_was_accepted")
    commands = []
    observed = [{"damage": "one_flipped_byte", "rejected_by": "manifest_sha256",
                 "detail": "input_sha256_mismatch:layout_pkg.blend"}]
    for mode, delta in (("keyed_camera", "projection_max_delta"), ("parented_camera", "world_max_delta")):
        damaged = work / f"{mode}.blend"
        scoped_command(work, mode, blender(work, BLEND, "damage.py", [mode, str(damaged)]), commands)
        scans = blender_facts(work, f"{mode}_scan", damaged, commands,
                              ("camera-scan", "--cams", ",".join(DELIVERED)), "CAMERA_SCAN_JSON ")
        facts = scans["CAM_M"]
        if (camera_fixed(facts, SHOT_RANGE) or facts[delta] <= 0
                or any(not camera_fixed(scans[name], SHOT_RANGE) for name in DELIVERED[1:])
                or mode == "parented_camera" and (facts["animated_object"] or facts["animated_data"])):
            raise Harness(f"{mode}_contrast_not_isolated")
        observed.append({"damage": mode, "rejected_by": "camera_fixed", "detail": facts})
    motion = frozen_motion()
    first = motion["contact"] - 6
    controls = [
        ("early_contact", [str(first), str(motion["contact"])],
         f"SN_PROXY_holds_contact_pose_frames_{first}..{motion['contact'] - 1}",
         {"precontact_clearance_mm", "overlap_window_frames"}, ["CAM_M"]),
        ("stationary_cap", [], "PLAY_cap_frozen_at_rest",
         {"stroke_travel_mm", "stroke_visible_mm", "stroke_px"}, DELIVERED),
        ("lateral_miss", [], "glove_reaches_cap_depth_beside_face",
         {"contact_touch_mm"}, ["CAM_M"]),
    ]
    for mode, flags, label, required, cameras in controls:
        damaged = work / f"{mode}.blend"
        scoped_command(work, mode, blender(work, BLEND, "damage.py", [mode, str(damaged), *flags]), commands)
        masks = measure_cameras(work, damaged, cameras, commands)
        admit.checkpoint()
        analysis = analyze(masks, motion, cameras)
        reasons = {c: analysis[c]["verdict"]["failed"] for c in cameras}
        if mode == "lateral_miss":
            nominal = blender_facts(work, "contact_baseline", BLEND, commands, ("contact-probe",), "CONTACT_JSON ")
            witness = analysis["CAM_M"]["result"]["frames"][str(motion["contact"])]
            if (witness["clearance_mm"] != nominal["clearance_mm"] or nominal["cap_face_gap_mm"] is None
                    or nominal["cap_face_gap_mm"] > load(ROOT / "GATES.json")["tags"]["contact_touch_tolerance_mm"]["value"]
                    or witness["cap_face_gap_mm"] is not None):
                raise Harness("lateral_miss_unmatched_axial_depth_or_contact")
        for c, failed in reasons.items():
            accepted_rejection = (required <= set(failed) if mode == "stationary_cap" else bool(required & set(failed)))
            if not accepted_rejection:
                raise Harness(f"{mode}_contrast_not_rejected:{c}:{failed}")
        observed.append({"damage": label, "rejected_by": reasons,
                         "detail": {c: {k: analysis[c]["verdict"]["checks"][k]["value"] for k in sorted(required)}
                                    for c in cameras}} | ({"matched_axial_clearance_mm": nominal["clearance_mm"]}
                                                         if mode == "lateral_miss" else {}))
    return 1, {"measurement_tag": "[MEASURED]", "mode": "negative", "rejected": True,
               "observed": observed, "blend_sha256": sha(BLEND), "commands": commands}


def scoped_gate(mode, work):
    verify_scope()
    check_manifest(mode)
    rc, report = {"positive": positive, "negative": negative}[mode](work)
    (work / "result.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return rc


def main():
    argv = sys.argv[1:]
    if len(argv) >= 4 and argv[0] == "--inside":
        inside(Path(argv[1]).resolve(), argv[2], argv[argv.index("--") + 1:])
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--scoped-work", type=Path)
    args = parser.parse_args(argv)
    if args.mode not in ("positive", "negative"):
        print(json.dumps({"reason": "usage: ./check.sh positive|negative", "retry_when": "pass a known mode",
                          "next_command": ["./check.sh", "positive"]}, sort_keys=True))
        return 2
    mode = args.mode
    ram = None
    try:
        if args.scoped_work:
            return scoped_gate(mode, args.scoped_work)
        check_manifest(mode)
        ram = admit.admit()
        if ram["projected_headroom_bytes"] < admit.FLOOR:
            raise Refused("ram_admission_hold")
        with tempfile.TemporaryDirectory(prefix=".gate-", dir=ROOT) as tmp:
            work = Path(tmp)
            receipt = run_in_scope(work, f"gate_{mode}", [sys.executable, "-I", "-B", str(ROOT / "gate.py"),
                                                          mode, "--scoped-work", str(work)], [])
            if not (work / "result.json").is_file():
                child = (work / f"gate_{mode}.stdout").read_text().strip()
                if args.report:
                    partial_path = work / "partial.json"
                    partial = load(partial_path) if partial_path.is_file() else {}
                    detail = json.loads(child) if child else {"reason": "scoped_gate_no_result"}
                    args.report.write_text(json.dumps(partial | {"status": "INCOMPLETE", "scope": receipt["scope"],
                                                                  "ram_admission": ram, "refusal": detail},
                                                       indent=1, sort_keys=True) + "\n")
                if child:
                    print(child)
                else:
                    refusal(f"scoped_gate_no_result:rc_{receipt['rc']}", mode)
                return max(2, receipt["rc"])
            report = load(work / "result.json") | {"ram_admission": ram, "scope": receipt["scope"]}
            if args.report:
                shadow = report.get("contact_shadows")
                if shadow:
                    dest = args.report.parent / "shadows" / shadow["render_receipt_sha256"]
                    shutil.copytree(work / "shadows", dest, dirs_exist_ok=True)
                    shadow["render_receipt_path"] = str((dest / "shadow_log.json").resolve().relative_to(ROOT))
                args.report.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
            print(json.dumps({"mode": mode, "rc": receipt["rc"], "scope": receipt["scope"],
                              "pass": report.get("pass"), "rejected": report.get("rejected")}, sort_keys=True))
            return receipt["rc"]
    except Refused as error:
        refusal(str(error), mode, ram)
        if args.report and ram is not None:
            args.report.write_text(json.dumps({"mode": mode, "status": "HOLD", "reason": str(error),
                                               "ram_admission": ram}, indent=1, sort_keys=True) + "\n")
        return 3
    except ValueError as error:
        if str(error) in {"toro_window_before_0845_europe_madrid", "ram_checkpoint_hold"}:
            refusal(str(error), mode)
            return 3
        refusal(f"harness:{error}", mode)
        return 2
    except (Harness, OSError, KeyError, subprocess.TimeoutExpired) as error:
        refusal(f"harness:{error}", mode)
        return 2


if __name__ == "__main__":
    sys.exit(main())
