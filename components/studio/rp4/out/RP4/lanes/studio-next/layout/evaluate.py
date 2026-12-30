"""Numpy evaluation of (motion, camera) pairs through the software rasteriser (search tool).

The reported package numbers come from Cycles masks of the delivered .blend (measure.py);
this module only explores the design space quickly.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import idmetrics  # noqa: E402
import raster  # noqa: E402
from snlayout_model import (ARM, BG, BODY, CAP, CAP_AXIS, CAP_REST, CAP_TRAVEL,  # noqa: E402
                            HAND, H_PX, ID_COLOUR, LEFT, RIGHT, SCREEN, W_PX, camera_matrix, make_motion, project,
                            scene_primitives, soup, unit)

SOLO_PARTS = (HAND, CAP, SCREEN, ARM, BODY)
TV_CORNERS = np.array([[x, y, z] for x in (0.035, 1.599) for y in (0.167, 1.24) for z in (0.0, 1.453)])


def soup_for(motion, frame):
    return soup(scene_primitives(motion, frame))


def view(data, cam, w, h, solo_parts=SOLO_PARTS):
    verts, faces, parts, owner, ref = data
    img = raster.render_ids(verts, faces, parts, cam, w, h)
    solo = {p: raster.render_ids(verts, faces, parts, cam, w, h, select=(parts == p) & ref, cull=False) for p in solo_parts}
    return img, solo


def to_png_rgb(img, shade=0.0, depth=None):
    lut = np.zeros((8, 3))
    for part, colour in ID_COLOUR.items():
        lut[part] = colour
    rgb = lut[img]
    if shade and depth is not None:
        near, far = np.percentile(depth[img > 0], [2, 98]) if (img > 0).any() else (0, 1)
        factor = 1 - shade * np.clip((depth - near) / max(far - near, 1e-6), 0, 1)
        rgb = rgb * factor[..., None]
    return (np.clip(rgb, 0, 1) * 255).astype(np.uint8)


def save_png(img, path):
    from PIL import Image
    Image.fromarray(to_png_rgb(img)).save(path)


def stroke_metrics(cam, w=W_PX, h=H_PX):
    """World stroke, the component seen side-on, and its projected length in pixels."""
    view_dir = unit(cam["pos"] - CAP_REST)
    perp = float(np.linalg.norm(CAP_AXIS - np.dot(CAP_AXIS, view_dir) * view_dir))
    (u0, v0, _), (u1, v1, _) = (project(cam, p[None, :], w, h) for p in (CAP_REST, CAP_REST + CAP_AXIS * CAP_TRAVEL))
    normal = np.array([0.0, -1.0, 0.0])
    screen_centre = np.array([0.935, 0.311, 1.157])
    horizontal = unit(np.concatenate([cam["pos"][:2] - screen_centre[:2], [0.0]]))
    return {"stroke_travel_mm": round(CAP_TRAVEL * 1000, 3),
            "view_angle_off_cap_axis_deg": round(float(np.degrees(np.arccos(min(abs(float(np.dot(CAP_AXIS, view_dir))), 1.0)))), 2),
            "stroke_projection_factor": round(perp, 4),
            "stroke_visible_mm": round(CAP_TRAVEL * perp * 1000, 2),
            "stroke_px": [w, h, round(float(np.hypot(u1[0] - u0[0], v1[0] - v0[0])), 3)],
            "azimuth_off_tv_normal_deg": round(float(np.degrees(np.arccos(min(abs(float(np.dot(normal, horizontal))), 1.0)))), 2),
            "screen_width_factor": round(abs(float(np.dot(normal, horizontal))), 4),
            "distance_to_cap_m": round(float(np.linalg.norm(cam["pos"] - CAP_REST)), 3)}


def framing(cam, data):
    verts, faces, parts, owner, ref = data
    rv = verts[np.unique(faces[np.isin(parts, [BODY, ARM, HAND])])]
    u, v, _ = project(cam, rv, W_PX, H_PX)
    tu, tv, _ = project(cam, TV_CORNERS, W_PX, H_PX)
    return {"robot_bbox": [round(float(x), 1) for x in (u.min(), v.min(), u.max(), v.max())],
            "tv_bbox": [round(float(x), 1) for x in (tu.min(), tv.min(), tu.max(), tv.max())]}


def evaluate(motion, cam, frames, w=W_PX, h=H_PX, with_framing=True, verbose=False):
    result = {"stroke": stroke_metrics(cam, w, h), "frames": {}}
    for frame in frames:
        t0 = time.time()
        data = soup_for(motion, frame)
        img, solo = view(data, cam, w, h)
        m = idmetrics.frame_metrics(img, solo)
        if with_framing:
            m["framing"] = framing(cam, data)
        m["seconds"] = round(time.time() - t0, 2)
        result["frames"][str(frame)] = m
        if verbose:
            print(frame, {k: (m[k]["visible_frac"], m[k]["visible_px"], m[k]["outline_bg_frac"]) for k in ("hand", "cap", "screen")},
                  "gap", m["hand_cap_distance_px"], m["seconds"], flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theta", type=float, default=50)
    ap.add_argument("--elev", type=float, default=12)
    ap.add_argument("--dist", type=float, default=4.2)
    ap.add_argument("--lens", type=float, default=40)
    ap.add_argument("--target", type=float, nargs=3, default=[-0.05, 0.25, 0.95])
    ap.add_argument("--frames", type=int, nargs="+", default=[150, 160, 162, 163, 169, 176, 180])
    ap.add_argument("--w", type=int, default=640)
    ap.add_argument("--out", default="work/view.png")
    ap.add_argument("--yaw", type=float, default=None)
    ap.add_argument("--bearing", type=float, default=None)
    ap.add_argument("--arm", default=None)
    args = ap.parse_args()
    over = {}
    if args.yaw is not None: over["plant_yaw"] = args.yaw
    if args.bearing is not None: over["shoulder_bearing_deg"] = args.bearing
    if args.arm is not None: over["arm"] = args.arm
    motion = make_motion(**over)
    cam = camera_matrix(args.target, args.theta, args.elev, args.dist, args.lens)
    w, h = args.w, args.w * 9 // 16
    res = evaluate(motion, cam, args.frames, w, h, verbose=True)
    print(json.dumps(res["stroke"]))
    print(json.dumps({f: res["frames"][f]["framing"] for f in map(str, args.frames)}))
    for frame in args.frames:
        img, _ = view(soup_for(motion, frame), cam, w, h, solo_parts=())
        save_png(img, args.out.replace(".png", f"_{frame:03d}.png"))
    print("saved", args.out)


if __name__ == "__main__":
    main()
