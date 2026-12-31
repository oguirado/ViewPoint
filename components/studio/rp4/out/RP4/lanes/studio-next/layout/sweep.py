"""Two-phase layout sweep on the dimensioned proxy.

Phase 1 freezes the master camera and sweeps motions (the performance unit chooses motion under
a frozen camera). Phase 2 freezes the winning motion and sweeps cameras. Thresholds come from
GATES.json, which was written and hashed before either sweep ran.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import idmetrics  # noqa: E402
from contact import cap_face, contact_clearance
import raster  # noqa: E402
from snlayout_model import (ARM, BG, BODY, CAP, CAP_AXIS, CAP_REST, CAP_TRAVEL, HAND, H_PX,  # noqa: E402
                            SCREEN, W_PX, camera_direct, camera_matrix, cap_travel_at, project, soup, unit)

LEAF = Path(__file__).resolve().parent
SCALE = W_PX * H_PX
MAX_LIMITS = {"overlap_window_frames", "contact_touch_mm"}
CAMERA_ONLY = {"stroke_travel_mm", "stroke_visible_mm", "stroke_px", "stroke_projection_factor", "screen_width_factor"}
TV_POINTS = np.array([[x, y, z] for x in (0.035, 1.599) for y in (0.167, 1.24) for z in (0.0, 1.453)]
                     + [[x, y, z] for x in (0.01, 0.43) for y in (0.10, 0.364) for z in (0.84, 1.26)])


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def groups_for(motion, prims):
    side = motion["arm"]
    names = {HAND: (f"Glove {side}", f"Glove {side} wrist", f"Forearm {side}"),
             CAP: ("PLAY cap", "PLAY glyph", "PLAY housing"), SCREEN: ("CRT Screen",)}
    lookup = {p.name: i for i, p in enumerate(prims)}
    return {part: [lookup[n] for n in group] for part, group in names.items()}


class Frame:
    def __init__(self, motion, frame):
        from snlayout_model import build_set, cap_primitives, motion_pose, robot_primitives
        pose = motion_pose(motion, frame)
        prims = build_set() + cap_primitives(cap_travel_at(motion, frame)) + robot_primitives(pose)
        self.data = soup(prims)
        self.groups = groups_for(motion, prims)
        side = motion["arm"]
        glove = [p for p in prims if p.name in (f"Glove {side}", f"Glove {side} wrist")]
        cap = next(p for p in prims if p.name == "PLAY cap")
        axis = unit(CAP_AXIS)
        self.contact = contact_clearance(cap_face(cap.world(), cap.faces, axis),
                                         np.concatenate([p.world()[p.faces] for p in glove]), axis)
        self.reach = pose.reach.get(side)


def measured_frames(motion):
    f = motion
    return sorted(set(range(f["antic_frame"] - 1, f["contact"] + 1))
                  | {f["bottomed"], f["hold_end"], f["release"], f["release"] + 3, f["settle"]})


def view(frame, cam, w, h):
    verts, faces, parts, owner, ref = frame.data
    img = raster.render_ids(verts, faces, parts, cam, w, h)
    solo = {}
    for part, owners in frame.groups.items():
        r = raster.render_ids(verts, faces, parts, cam, w, h, select=np.isin(owner, owners))
        solo[part] = np.where(r == part, part, 0)
    return img, solo


def stroke_metrics(cam, w=W_PX, h=H_PX):
    view_dir = unit(cam["pos"] - CAP_REST)
    perp = float(np.linalg.norm(CAP_AXIS - np.dot(CAP_AXIS, view_dir) * view_dir))
    (u0, v0, _), (u1, v1, _) = (project(cam, p[None, :], w, h) for p in (CAP_REST, CAP_REST + CAP_AXIS * CAP_TRAVEL))
    normal = np.array([0.0, -1.0, 0.0])
    centre = np.array([0.935, 0.311, 1.157])
    horizontal = unit(np.concatenate([cam["pos"][:2] - centre[:2], [0.0]]))
    return {"stroke_travel_mm": round(CAP_TRAVEL * 1000, 3),
            "view_angle_off_cap_axis_deg": round(float(np.degrees(np.arccos(min(abs(float(np.dot(CAP_AXIS, view_dir))), 1.0)))), 2),
            "stroke_projection_factor": round(perp, 4),
            "stroke_visible_mm": round(CAP_TRAVEL * perp * 1000, 2),
            "stroke_px": round(float(np.hypot(u1[0] - u0[0], v1[0] - v0[0])) * (W_PX / w), 3),
            "azimuth_off_tv_normal_deg": round(float(np.degrees(np.arccos(min(abs(float(np.dot(normal, horizontal))), 1.0)))), 2),
            "screen_width_factor": round(abs(float(np.dot(normal, horizontal))), 4),
            "distance_to_cap_m": round(float(np.linalg.norm(cam["pos"] - CAP_REST)), 3)}


def framing(cam, frame, w, h):
    verts, faces, parts, owner, ref = frame.data
    rv = verts[np.unique(faces[np.isin(parts, [BODY, ARM, HAND])])]
    u, v, _ = project(cam, rv, w, h)
    tu, tv, _ = project(cam, TV_POINTS, w, h)
    k = W_PX / w
    return {"robot_bbox": [round(float(x) * k, 1) for x in (u.min(), v.min(), u.max(), v.max())],
            "tv_bbox": [round(float(x) * k, 1) for x in (tu.min(), tv.min(), tu.max(), tv.max())]}


def measure(motion, cam, frames=None, w=960, h=540, cache=None, with_refs=True):
    frames = frames or measured_frames(motion)
    cache = {} if cache is None else cache
    scale = (w * h) / SCALE
    result = {"stroke": stroke_metrics(cam, w, h), "frames": {}}
    for frame_no in frames:
        if frame_no not in cache:
            cache[frame_no] = Frame(motion, frame_no)
        frame = cache[frame_no]
        img, solo = view(frame, cam, w, h)
        m = idmetrics.frame_metrics(img, solo) if with_refs else {"robot_bbox": idmetrics.bbox(np.isin(img, [BODY, ARM, HAND]))}
        m["framing"] = framing(cam, frame, w, h)
        m.update(frame.contact)
        m["reach"] = frame.reach
        m["px_scale"] = round(scale, 4)
        result["frames"][str(frame_no)] = m
    return result


def beats(motion):
    return {"anticipation": motion["antic_frame"], "impact": motion["bottomed"], "release": motion["release"]}


def load_gates():
    return json.loads((LEAF / "GATES.json").read_text())


def gate(result, motion, gates=None, camera_fixed=True, w=960, h=540):
    g = (gates or load_gates())["tags"]
    k = (w * h) / SCALE                      # pixel-count scale relative to 1920x1080
    s = W_PX / w                             # length scale
    fr = result["frames"]
    bt = beats(motion)
    checks = {}

    def add(name, value, ok, limit):
        checks[name] = {"value": value, "pass": bool(ok), "limit": limit}

    st = result["stroke"]
    add("stroke_travel_mm", st["stroke_travel_mm"], st["stroke_travel_mm"] >= g["stroke_travel_mm_min"]["value"], g["stroke_travel_mm_min"]["value"])
    add("stroke_visible_mm", st["stroke_visible_mm"], st["stroke_visible_mm"] >= g["stroke_visible_mm_min"]["value"], g["stroke_visible_mm_min"]["value"])
    add("stroke_px", st["stroke_px"], st["stroke_px"] >= g["stroke_px_min"]["value"], g["stroke_px_min"]["value"])
    add("stroke_projection_factor", st["stroke_projection_factor"], st["stroke_projection_factor"] >= g["stroke_projection_factor_min"]["value"], g["stroke_projection_factor_min"]["value"])
    add("screen_width_factor", st["screen_width_factor"], st["screen_width_factor"] >= g["screen_width_factor_min"]["value"], g["screen_width_factor_min"]["value"])
    for beat, frame_no in bt.items():
        m = fr[str(frame_no)]
        hand, cap, screen = m["hand"], m["cap"], m["screen"]
        add(f"hand_visible_{beat}", hand["visible_frac"], hand["visible_frac"] >= g["hand_visible_frac_min"]["value"], g["hand_visible_frac_min"]["value"])
        lim = g["cap_visible_frac_min"]["value"][beat]
        add(f"cap_visible_{beat}", cap["visible_frac"], cap["visible_frac"] >= lim, lim)
        add(f"screen_visible_{beat}", screen["visible_frac"], screen["visible_frac"] >= g["screen_visible_frac_min"]["value"], g["screen_visible_frac_min"]["value"])
        px = g["min_visible_px"]["value"]
        add(f"hand_px_{beat}", hand["visible_px"], hand["visible_px"] >= px["hand"] * k, px["hand"] * k)
        cap_lim = px["cap_impact"] if beat == "impact" else px["cap"]
        add(f"cap_px_{beat}", cap["visible_px"], cap["visible_px"] >= cap_lim * k, cap_lim * k)
        add(f"screen_px_{beat}", screen["visible_px"], screen["visible_px"] >= px["screen"] * k, px["screen"] * k)
        rb, tb = m["framing"]["robot_bbox"], m["framing"]["tv_bbox"]
        rm, tm = g["framing_robot_margin_frac_min"]["value"], g["framing_tv_margin_frac_min"]["value"]
        rob = (rb[0] >= rm * W_PX and rb[1] >= rm * H_PX and rb[2] <= (1 - rm) * W_PX and rb[3] <= (1 - rm) * H_PX)
        tv = (tb[0] >= tm * W_PX and tb[1] >= tm * H_PX and tb[2] <= (1 - tm) * W_PX and tb[3] <= (1 - tm) * H_PX)
        add(f"robot_in_frame_{beat}", rb, rob, rm)
        add(f"tv_in_frame_{beat}", tb, tv, tm)
    # gap before contact
    f_antic, f_c = motion["antic_frame"], motion["contact"]
    seq = {f: fr[str(f)]["hand_cap_distance_px"] for f in range(f_antic, f_c + 1) if str(f) in fr}
    scaled = {f: (None if d is None else d * s) for f, d in seq.items()}
    first = next((f for f in sorted(scaled) if scaled[f] is not None and scaled[f] <= 0.5), None)
    unknown = any(v is None for v in scaled.values())
    add("gap_anticipation_px", scaled.get(f_antic), (scaled.get(f_antic) or 0) >= g["gap_anticipation_px_min"]["value"], g["gap_anticipation_px_min"]["value"])
    run = [scaled[f] for f in sorted(scaled) if first is None or f < first]
    tol = g["gap_monotone_frames_min"]["tolerance_px"]
    mono = len(run) >= g["gap_monotone_frames_min"]["value"] and all(a is not None and b is not None and b <= a + tol for a, b in zip(run, run[1:]))
    add("gap_monotone_frames", len(run), mono, g["gap_monotone_frames_min"]["value"])
    window = None if first is None else f_c - first
    add("overlap_window_frames", window, window is not None and window <= g["overlap_window_frames_max"]["value"], g["overlap_window_frames_max"]["value"])
    clear = {f: fr[str(f)]["clearance_mm"] for f in sorted(seq) if f < f_c and str(f) in fr}
    worst = min(clear.values()) if clear else None
    add("precontact_clearance_mm", worst, worst is not None and worst >= g["precontact_clearance_mm_min"]["value"], g["precontact_clearance_mm_min"]["value"])
    contact = fr[str(f_c)]
    touch = contact["cap_face_gap_mm"]
    tolerance = g["contact_touch_tolerance_mm"]["value"]
    add("contact_touch_mm", touch,
        touch is not None and touch <= tolerance and abs(contact["clearance_mm"]) <= tolerance, tolerance)
    add("gap_masks_present", unknown, not unknown, "all hand/cap masks non-empty")
    # release separation
    f_r = motion["release"]
    add("release_clearance_mm", fr[str(f_r)]["clearance_mm"], fr[str(f_r)]["clearance_mm"] >= g["release_clearance_mm_min"]["value"], g["release_clearance_mm_min"]["value"])
    rel_gap = fr[str(f_r)]["hand_cap_distance_px"]
    rel_gap = None if rel_gap is None else rel_gap * s
    add("release_gap_px", rel_gap, rel_gap is not None and rel_gap >= g["release_gap_px_min"]["value"], g["release_gap_px_min"]["value"])
    # negative space around the acting hand
    for beat in ("anticipation", "release"):
        lim = g["hand_outline_bg_frac_min"]["value"][beat]
        val = fr[str(bt[beat])]["hand"]["outline_bg_frac"]
        add(f"hand_outline_bg_{beat}", val, val >= lim, lim)
    add("camera_fixed", camera_fixed, camera_fixed == g["camera_fixed"]["value"], g["camera_fixed"]["value"])
    failed = [k for k, v in checks.items() if not v["pass"]]
    margins = []
    for name, c in checks.items():
        v, lim = c["value"], c["limit"]
        numeric = isinstance(v, (int, float)) and not isinstance(v, bool) and isinstance(lim, (int, float)) and lim > 0
        if numeric and name not in CAMERA_ONLY and not (name.startswith(("hand_visible", "cap_visible", "screen_visible")) and v >= 0.999):
            margins.append(((lim - v) if name in MAX_LIMITS else (v - lim)) / lim)
    return {"pass": not failed, "failed": failed, "checks": checks, "min_margin": round(min(margins), 4) if margins else None,
            "report": {"first_overlap_frame": first,
                       "cap_outline_bg_frac": {b: fr[str(f)]["cap"]["outline_bg_frac"] for b, f in bt.items()},
                       "hand_outline_bg_frac": {b: fr[str(f)]["hand"]["outline_bg_frac"] for b, f in bt.items()},
                       "gap_px": {str(f): v for f, v in scaled.items()}}}


def subject_points(motion, frames, cache):
    pts = [TV_POINTS]
    for f in frames:
        if f not in cache:
            cache[f] = Frame(motion, f)
        verts, faces, parts, owner, ref = cache[f].data
        pts.append(verts[np.unique(faces[np.isin(parts, [BODY, ARM, HAND])])])
    return np.vstack(pts)


def fit_camera(motion, theta, elev, lens, cache=None, margin=0.07, name="CAM"):
    """Distance and target so robot (at the beats) + TV fit with `margin` on every side."""
    cache = {} if cache is None else cache
    pts = subject_points(motion, beats(motion).values(), cache)
    target, dist = np.array([-0.05, 0.25, 0.9]), 5.6
    cam = None
    for _ in range(25):
        cam = camera_matrix(target, theta, elev, dist, lens)
        u, v, z = project(cam, pts, W_PX, H_PX)
        x0, x1, y0, y1 = u.min() / W_PX, u.max() / W_PX, v.min() / H_PX, v.max() / H_PX
        need = max((x1 - x0) / (1 - 2 * margin), (y1 - y0) / (1 - 2 * margin))
        dist *= need
        cam = camera_matrix(target, theta, elev, dist, lens)
        u, v, z = project(cam, pts, W_PX, H_PX)
        cx, cy, depth = (u.min() + u.max()) / 2, (v.min() + v.max()) / 2, float(np.median(z))
        f_px = lens / 18.0 * (W_PX / 2)
        right, up = cam["rot"][:, 0], cam["rot"][:, 1]
        target = target + right * ((cx - W_PX / 2) / f_px * depth) + up * ((H_PX / 2 - cy) / f_px * depth)
    u, v, z = project(cam, pts, W_PX, H_PX)
    return {"name": name, "theta": theta, "elev": elev, "dist": round(dist, 4), "lens": lens,
            "target": [round(float(t), 4) for t in target],
            "fit_margins_frac": [round(float(u.min() / W_PX), 4), round(float(v.min() / H_PX), 4),
                                 round(float(1 - u.max() / W_PX), 4), round(float(1 - v.max() / H_PX), 4)]}


def camera_from_spec(spec):
    if "pos" in spec:
        return camera_direct(spec["pos"], spec["euler"], spec["lens"], spec["name"])
    return camera_matrix(spec["target"], spec["theta"], spec["elev"], spec["dist"], spec["lens"])


def compact(entry, result, verdict, w, h):
    bt = beats(entry["motion"])
    row = {"name": entry["name"], "kind": entry.get("kind", "candidate"), "pass": verdict["pass"],
           "failed": verdict["failed"],
           "stroke_px": result["stroke"]["stroke_px"], "stroke_visible_mm": result["stroke"]["stroke_visible_mm"],
           "stroke_factor": result["stroke"]["stroke_projection_factor"], "screen_width_factor": result["stroke"]["screen_width_factor"],
           "beats": {}}
    for b, f in bt.items():
        m = result["frames"][str(f)]
        row["beats"][b] = {"frame": f, "hand": m["hand"]["visible_frac"], "cap": m["cap"]["visible_frac"],
                           "screen": m["screen"]["visible_frac"], "hand_bg": m["hand"]["outline_bg_frac"],
                           "cap_bg": m["cap"]["outline_bg_frac"], "gap": None if m["hand_cap_distance_px"] is None else round(m["hand_cap_distance_px"] * W_PX / w, 2)}
    row.update({k: verdict["checks"][k]["value"] for k in ("gap_anticipation_px", "gap_monotone_frames", "overlap_window_frames", "precontact_clearance_mm")})
    row["first_overlap_frame"] = verdict["report"]["first_overlap_frame"]
    row["min_margin"] = verdict["min_margin"]
    return row


def phase1(master_spec, motions, w, h):
    cam = camera_from_spec(master_spec)
    rows, full = [], {}
    for entry in motions:
        t0 = time.time()
        cache = {}
        res = measure(entry["motion"], cam, w=w, h=h, cache=cache)
        verdict = gate(res, entry["motion"], w=w, h=h)
        rows.append(compact(entry, res, verdict, w, h) | {"seconds": round(time.time() - t0, 1)})
        full[entry["name"]] = {"motion": entry["motion"], "verdict": verdict}
    passing = sorted((r for r in rows if r["pass"] and r["kind"] == "candidate"),
                     key=lambda r: (-(r["min_margin"] or -1), r["overlap_window_frames"]))
    winner = passing[0]["name"] if passing else None
    return {"frozen_camera": master_spec, "frozen_camera_sha256": digest(master_spec), "sweep_resolution": [w, h],
            "winner": winner, "rows": rows, "verdicts": full}


def phase2(frozen_motion, specs, w, h):
    cache = {}
    rows, full = [], {}
    for spec in specs:
        t0 = time.time()
        cam = camera_from_spec(spec)
        res = measure(frozen_motion, cam, w=w, h=h, cache=cache)
        verdict = gate(res, frozen_motion, w=w, h=h, camera_fixed=spec.get("fixed", True))
        row = compact({"name": spec["name"], "kind": spec.get("kind", "candidate"), "motion": frozen_motion}, res, verdict, w, h)
        row.update({"theta": spec.get("theta"), "elev": spec.get("elev"), "lens": spec["lens"], "dist": spec.get("dist"),
                    "fit_margins_frac": spec.get("fit_margins_frac"), "seconds": round(time.time() - t0, 1)})
        rows.append(row)
        full[spec["name"]] = {"spec": spec, "verdict": verdict}
    return {"frozen_motion": frozen_motion, "frozen_motion_sha256": digest(frozen_motion), "sweep_resolution": [w, h],
            "rows": rows, "verdicts": full}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["phase1", "phase2"])
    ap.add_argument("--w", type=int, default=960)
    ap.add_argument("--out", required=True)
    ap.add_argument("--master", default=None, help="JSON spec of the frozen master camera (phase 1)")
    ap.add_argument("--motion", default=None, help="JSON file of the frozen motion (phase 2)")
    ap.add_argument("--cams", default=None, help="JSON list of camera specs (phase 2)")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    h = args.w * 9 // 16
    import candidates
    if args.phase == "phase1":
        master = json.loads(Path(args.master).read_text()) if args.master else candidates.master_spec()
        motions = candidates.phase1_motions()
        if args.limit:
            motions = motions[:args.limit]
        out = phase1(master, motions, args.w, h)
    else:
        motion = json.loads(Path(args.motion).read_text())["motion"]
        specs = json.loads(Path(args.cams).read_text()) if args.cams else candidates.phase2_cameras(motion)
        if args.limit:
            specs = specs[:args.limit]
        out = phase2(motion, specs, args.w, h)
    out["gates_sha256"] = hashlib.sha256((LEAF / "GATES.json").read_bytes()).hexdigest()
    Path(args.out).write_text(json.dumps(out, indent=1, sort_keys=True))
    for row in out["rows"]:
        print(("PASS" if row["pass"] else "FAIL"), row["name"], row["failed"][:6], "stroke_px", row["stroke_px"],
              {b: (v["hand"], v["cap"], v["screen"]) for b, v in row["beats"].items()}, flush=True)


if __name__ == "__main__":
    main()
