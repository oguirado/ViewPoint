"""Measure and select the adjoining GemDroid views through the calibrated U2 interface."""
from collections import Counter
from dataclasses import replace
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
EVIDENCE = ROOT / "evidence"
sys.path.insert(0, str(ROOT.parent / "view-u3"))
from shot_geometry import (FILM, View, axis_distance, axial_depth, bbox, capture_performance, cast,
                           circle_of_confusion, ease, look_pose, mesh_geometry, near_shell, root_position)
from measure import screen_surface
from render_take import software_renderer
from scope import available, closed_window, GIB

sys.path.insert(0, str(ROOT))
from cut_rules import CAP, CAP_MESHES, FRAMING, POLICY, WINDOWS, evaluate, framing_failures, signed_axis

SCENE = bpy.context.scene
HAND = "Continuous right hand and cuff"
WRIST = "bone_9"
CONTACT = tuple(range(203, 222))
ANCHOR_FRAMES = (203, 207, 211, 215, 219, 221)
ENTRY_FILM_Y = 770.
CUT_NAMES = {"notice_approach": ("Notice", "Approach"), "approach_contact": ("Approach", "Contact")}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def checkpoint(next_command):
    if closed_window() or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if closed_window() else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if closed_window() else "MemAvailable >= 20 GiB",
                          "next_command": next_command}), flush=True)
        raise RuntimeError("CPU checkpoint refused")


def snapshot(frame):
    row = capture_performance(SCENE, frame)
    graph = bpy.context.evaluated_depsgraph_get()
    view = View.from_object(SCENE.camera, graph, FILM)
    if not isinstance(view, View):
        raise ValueError(f"{frame}: U2 camera unresolved: {view}")
    return row, graph, view


def visible(scene, graph, view, point):
    projected = view.project(point)
    if projected.status != "in_frame":
        return {"px": projected.pixel, "status": projected.status, "first_hit": None}
    name, depth = cast(scene, graph, view, projected.pixel)
    return {"px": projected.pixel, "status": projected.status, "first_hit": name, "first_hit_depth_m": depth}


def front_points(vertices):
    boundary = min(point.y for point in vertices)
    front = [point for point in vertices if point.y < boundary + .016]
    center = sum(front, Vector()) / len(front)
    # Interior samples survive the bezel edge and a one-ray hand occlusion.
    return [center, *(center.lerp(point, .57) for point in front[::max(1, len(front) // 12)])]


def geometry(row, graph, hand=False):
    data = {"row": row, "cap": Vector(row["play_cap_position_m"])}
    _, data["cap_vertices"] = mesh_geometry(SCENE, graph, CAP)
    data["cap_points"] = front_points(data["cap_vertices"])
    if hand:
        original = SCENE.objects[HAND]
        obj = original.evaluated_get(graph)
        mesh = obj.to_mesh()
        try:
            points = [obj.matrix_world @ vertex.co for vertex in mesh.vertices]
            indices = [v.index for v in original.data.vertices if v.co.z < .60]
            if len(points) != len(original.data.vertices) or not indices:
                raise RuntimeError("hand surface no longer matches U1b witness")
            data["tip"] = max((points[i] for i in indices), key=lambda point: point.y)
            data["hand_points"] = list(itertools.islice(points, 0, None, max(1, len(points)//48)))
            data["hand_points"].append(data["tip"])
        finally:
            obj.to_mesh_clear()
    return data


def observation(view, graph, pack, target, early=False):
    row, cap = pack["row"], pack["cap"]
    camera = view.world_from_camera.translation
    wrist = row["world_from_bone"][WRIST][3:12:4]
    hand = view.project(wrist)
    play = visible(SCENE, graph, view, cap)
    result = {
        "frame": row["frame"], "camera": view.name, "editorial_target": target,
        "axis_root": root_position(row), "camera_world": list(camera), "play_world": list(cap),
        "play_px": play["px"], "play_hit": play["first_hit"],
        "play_visible": play["first_hit"] in CAP_MESHES,
        "wrist_px": hand.pixel, "wrist_status": hand.status,
        "max_eye_to_play_deg": max(eye["aim_error_deg"] for eye in row["eyes"].values()),
        "ocular_error_deg": {side: eye["aim_error_deg"] for side, eye in row["eyes"].items()},
        "ocular_stage": "released_to_reach" if row["frame"] >= 198 else "acquisition",
    }
    result["action_side_m"] = signed_axis(result)
    result["fixed_action_side_m"] = axis_distance(AXIS_START, cap, camera)
    result["reach_to_play_dx_px"] = play["px"][0] - hand.pixel[0] if play["px"] and hand.pixel else None
    if "tip" in pack:
        result["finger_tip"] = visible(SCENE, graph, view, pack["tip"])
    if early:
        center, verts = screen_surface(graph)
        origin = Vector(row["face_axis"]["visor_landmark_m"])
        head = Vector(row["face_axis"]["head_forward_world"])
        projected_origin = view.project(origin)
        projected_head = view.project(origin + .25 * head)
        crt = visible(SCENE, graph, view, center)
        _, *points = front_points(verts)
        witnesses = [crt] + [visible(SCENE, graph, view, p) for p in points]
        result.update(
            crt_center=crt, crt_visible=any(p["first_hit"] == "CRT Screen" for p in witnesses),
            crt_visible_samples=[p["px"] for p in witnesses if p["first_hit"] == "CRT Screen"],
            head_to_crt_xy_deg=math.degrees(head.xy.angle((center - origin).xy)),
            head_toward_crt_dx_px=crt["px"][0]-projected_origin.pixel[0] if crt["px"] else None,
            projected_head_dx_px=projected_head.pixel[0]-projected_origin.pixel[0],
            eye_to_play_dx_px=play["px"][0]-projected_origin.pixel[0] if play["px"] else None,
        )
    return result


def candidate_view(base, cap, frame, candidate):
    x, y, z, lens, film_x, *vertical_placement = candidate
    film_y = vertical_placement[0] if vertical_placement else ENTRY_FILM_Y
    position = Vector((x, y, z))
    t = ease(frame, CONTACT[0], CONTACT[-1])
    position = position.lerp(cap, .05 * t)
    # Small inward movement. Film shift matches the outgoing U2 control position
    # while leaving space below and to the side for the reaching hand.
    pose = look_pose(position, cap)
    optics = replace(base.optics, lens_mm=lens, shift_x=0., shift_y=0.)
    view = View.build(base.name, pose, optics, FILM)
    px, py = view.project(cap).pixel
    shift_x = (px - film_x) / FILM.width
    shift_y = (film_y - py) / FILM.width
    return View.build(base.name, pose, replace(optics, shift_x=shift_x, shift_y=shift_y), FILM)


def contact_framing(view, graph, pack, focus, fstop, full=False):
    cap = view.project(pack["cap"])
    tip = view.project(pack["tip"])
    hand = [view.project(p) for p in pack["hand_points"]]
    bounds = bbox([view.project(p) for p in pack["cap_vertices"]])
    hits = [visible(SCENE, graph, view, p) for p in pack["cap_points"]]
    result = {
        "frame": pack["row"]["frame"],
        "play_bbox_px": bounds,
        "play_visible_samples": sum(value["first_hit"] in CAP_MESHES for value in hits),
        "play_center": visible(SCENE, graph, view, pack["cap"]),
        "hand_in_frame_samples": sum(point.status == "in_frame" for point in hand),
        "hand_visible_samples": 0,
        "hand_tip_px": tip.pixel,
        "wrist_status": view.project(pack["row"]["world_from_bone"][WRIST][3:12:4]).status,
        "play_coc_px": circle_of_confusion(view, cap.depth_m, focus, fstop),
        "tip_coc_px": circle_of_confusion(view, tip.depth_m, focus, fstop),
        "near_shell": near_shell(SCENE, graph, view) if full else None,
    }
    sample_points = (p for p, projected in zip(pack["hand_points"], hand, strict=True)
                     if projected.status == "in_frame")
    for point in sample_points:
        p = visible(SCENE, graph, view, point)
        if p["first_hit"] == HAND:
            result["hand_visible_samples"] += 1
            if result["hand_visible_samples"] >= FRAMING["hand_minimum_in_frame_samples"]:
                break
    return result



def observations(override=None):
    records = {}
    for key, (cut, out, incoming, target) in WINDOWS.items():
        record = {"incoming_frame": cut, "shots": CUT_NAMES[key], "axis_reset": None}
        records[key] = record
        for label, numbers in (("out", out), ("in", incoming), ("play_acquisition", range(190, 194) if cut == 203 else ())):
            result = []
            for frame in numbers:
                row, graph, native = snapshot(frame)
                pack = geometry(row, graph, hand=key == "approach_contact")
                view = (candidate_view(native, pack["cap"], frame, override)
                        if override is not None and frame in CONTACT else native)
                result.append(observation(view, graph, pack, target, early=cut == 55))
            if result:
                record[label] = result
    return records


def measure_contact(candidate=None, numbers=CONTACT, full=True):
    framing, reach, anchors, view_records = [], [], [], []
    for frame in numbers:
        row, graph, base = snapshot(frame)
        pack = geometry(row, graph, hand=True)
        view = candidate_view(base, pack["cap"], frame, candidate) if candidate is not None else base
        dof = SCENE.camera.evaluated_get(graph).data.dof
        focus = axial_depth(view, pack["cap"]) if candidate is not None else dof.focus_distance
        fstop = 8. if candidate is not None else dof.aperture_fstop
        record = contact_framing(view, graph, pack, focus, fstop, full=full)
        record["failures"] = framing_failures(record, check_near=full)
        framing.append(record)
        look = observation(view, graph, pack, CAP)
        reach.append(look)
        anchors.append((frame, view.world_from_camera.copy(), view.optics, focus, fstop))
        view_records.append({"frame": frame, "view": view.to_record(), "focus_m": focus, "fstop": fstop})
    return framing, reach, anchors, view_records


def relative_motion(rows):
    by_frame = {row["frame"]: row for row in rows}
    return by_frame[203]["reach_to_play_dx_px"] - by_frame[207]["reach_to_play_dx_px"]


def select(outgoing, reverse=False):
    row, graph, base = snapshot(203)
    pack = geometry(row, graph, hand=True)
    if reverse:
        # The measured opposite-side sightlines clear the enclosure above or below.
        # Sample that arc around PLAY, then apply the same framing gate as production.
        cap_x, cap_y = pack["cap"][:2]
        polar = itertools.product((.30, .42, .55, .72, .95, 1.25, 1.6, 2.),
                                  (145, 155, 165, 175, 185, 195, 200, 205),
                                  (.36, .50, .64, 1.62, 1.8, 2., 2.25, 2.55),
                                  (24., 32., 40., 48., 55.), (520., 640., 700.))
        positions = ((cap_x + r * math.cos(math.radians(azimuth)),
                      cap_y + r * math.sin(math.radians(azimuth)), z, lens, 780., film_y)
                     for r, azimuth, z, lens, film_y in polar)
    else:
        positions = itertools.product((.72, .9, 1.08, .62, 1.24, 1.38),
                                      (-.43, -.57, -.7, -.83, -.95, -1.10),
                                      (1.10, 1.24, 1.02), (55., 48., 63.), (1135.,))
    margin = POLICY["minimum_axis_distance_m"]
    direction = -1 if reverse else 1
    ranked = []
    rejected = Counter()
    for candidate in positions:
        view = candidate_view(base, pack["cap"], 203, candidate)
        proof = observation(view, graph, pack, CAP)
        # Production stays on the inherited side. The independent single-shot
        # predicate never uses either screen direction or camera side.
        if proof["action_side_m"] * direction >= -margin:
            rejected["action axis"] += 1
            continue
        reach = proof["reach_to_play_dx_px"]
        if reach is None or direction * reach < 22:
            rejected["projected reach"] += 1
            continue
        if not proof["play_visible"]:
            rejected["PLAY sightline"] += 1
            continue
        if not reverse and proof["fixed_action_side_m"] > -margin:
            continue
        quick = contact_framing(view, graph, pack, axial_depth(view, pack["cap"]), 8.)
        failures = framing_failures(quick, check_near=False)
        if failures:
            rejected.update(failures)
            continue
        target = proof["play_px"]
        cut_gap = math.dist(outgoing["play_px"], target)
        bbox_width = quick["play_bbox_px"][2] - quick["play_bbox_px"][0]
        tip = quick["hand_tip_px"]
        score = cut_gap + abs(bbox_width - 190) * .32 + abs(tip[1] - 930.) * .22
        ranked.append((score, candidate))

    print(f"candidate preflight reverse={reverse}: {len(ranked)} choices, rejections {dict(rejected)}", flush=True)
    for _, candidate in sorted(ranked):
        framing, rows, _, _ = measure_contact(candidate, ANCHOR_FRAMES, full=False)
        motion = relative_motion(rows)
        if (any(record["failures"] for record in framing)
                or direction * motion <= FRAMING["minimum_wrist_travel_px"]):
            continue
        final = measure_contact(candidate)
        framing, rows, _, _ = final
        if any(record["failures"] for record in framing):
            continue
        cut = rows[:5]
        if all(r["action_side_m"] * direction < -margin and
               direction * r["reach_to_play_dx_px"] >= POLICY["minimum_projected_direction_px"] for r in cut):
            print(f"selected reverse={reverse}: {candidate}, travel {motion:.2f} px", flush=True)
            return candidate, final
    raise RuntimeError(f"No contact candidate passes framing and authored cut constraints; reverse={reverse}")


def bake(anchors):
    cam = SCENE.camera
    if cam.name != "CINE C · Contact":
        raise RuntimeError("expected Contact edit camera")
    if cam.constraints or cam.parent or cam.data.users != 1:
        raise RuntimeError("Contact camera is not independently writable")
    cam.animation_data_clear()
    cam.data.animation_data_clear()
    cam.rotation_mode = "QUATERNION"
    previous = None
    for frame, pose, optics, focus, fstop in anchors:
        rotation = pose.to_quaternion()
        if previous is not None and rotation.dot(previous) < 0:
            rotation.negate()
        previous = rotation
        cam.location = pose.translation
        cam.rotation_quaternion = rotation
        cam.data.lens = optics.lens_mm
        cam.data.shift_x, cam.data.shift_y = optics.shift_x, optics.shift_y
        cam.data.dof.use_dof = True
        cam.data.dof.focus_object = None
        cam.data.dof.focus_distance = focus
        cam.data.dof.aperture_fstop = fstop
        for path in ("location", "rotation_quaternion"):
            cam.keyframe_insert(data_path=path, frame=frame, group="Contact dolly")
        for path in ("shift_x", "shift_y", "dof.focus_distance"):
            cam.data.keyframe_insert(data_path=path, frame=frame, group="Contact lens")
    for animation in (cam.animation_data, cam.data.animation_data):
        for curve in animation.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def source_performance():
    view_violations = []
    max_bone, max_eye = 0., 0.
    pinned_geometry = json.loads((ROOT.parent / "view-u3/evidence/geometry.json").read_text())
    for frame in range(1, 289):
        now, _, view = snapshot(frame)
        then = json.loads((ROOT.parent / "view-u1b/facts" / f"{frame:04d}.json").read_text())
        for key in then["world_from_bone"]:
            max_bone = max(max_bone, max(abs(a - b) for a, b in zip(
                now["world_from_bone"][key], then["world_from_bone"][key], strict=True)))
        for side in then["eyes"]:
            max_eye = max(max_eye, max(abs(a - b) for a, b in zip(
                now["eyes"][side]["axis_world"], then["eyes"][side]["axis_world"], strict=True)))
        if frame not in CONTACT:
            expected = (pinned_geometry["frames"][frame - 1]["view"] if frame <= 202 else then["camera"])
            channel = "world_from_camera"
            if max(abs(a - b) for a, b in zip(view.to_record()[channel], expected[channel], strict=True)) > 1e-6:
                view_violations.append(frame)
            optics = view.optics
            expected_lens = expected["optics"]["lens_mm"] if frame <= 202 else expected["lens_mm"]
            expected_shift = ((expected["optics"]["shift_x"], expected["optics"]["shift_y"]) if frame <= 202
                              else expected["shift_xy"])
            if max(abs(optics.lens_mm - expected_lens),
                   abs(optics.shift_x - expected_shift[0]), abs(optics.shift_y - expected_shift[1])) > 1e-6:
                view_violations.append(frame)
    if max(max_bone, max_eye) > 1e-6 or view_violations:
        raise RuntimeError("rig or adjoining unedited camera drift")
    return {"frames": 288, "max_bone_matrix_delta": max_bone, "max_ocular_axis_delta": max_eye,
            "changed_unedited_poses": view_violations}



def write_reverse(outgoing):
    negative, neg = select(outgoing, reverse=True)
    negative_cuts = observations(negative)
    write(EVIDENCE / "reverse-angle.json", {
        "candidate": negative, "framing": neg[0], "contact_observations": neg[1],
        "views": neg[3], "cuts": negative_cuts, "rules_result": evaluate(negative_cuts),
        "wrist_motion_px": relative_motion(neg[1]),
    })

def main():
    mode, *args = sys.argv[sys.argv.index("--") + 1:]
    cap = SCENE.objects[CAP]
    for name in sorted(CAP_MESHES):
        obj = SCENE.objects[name]
        if obj.type != "MESH" or (name != CAP and obj.parent != cap):
            raise RuntimeError(f"PLAY cap mesh contract differs: {name}")
    if mode in {"solve", "production"}:
        base = observations()
        write(EVIDENCE / "u3-cut-observations.json", base)
        outgoing = base["approach_contact"]["out"][-1]
        positive, pos = select(outgoing)
        SCENE.frame_set(221)
        bake(pos[2])
        result = observations()
        framing, reach, _, views = measure_contact()
        if any(row["failures"] for row in framing):
            raise RuntimeError("baked camera differs from candidate framing")
        rules = evaluate(result)
        if any(value["verdict"] != "continuous" for value in rules["derived"].values()):
            write(EVIDENCE / "unresolved-candidate.json", {"cuts": result, "rules": rules})
            raise RuntimeError(f"authored cuts rejected: {rules['derived']}")
        proof = source_performance()
        markers = sorted((m.frame, m.camera.name) for m in SCENE.timeline_markers if m.camera)
        if [f for f, _ in markers] != [1, 55, 203, 222, 240]:
            raise RuntimeError("source cut markers changed")
        SCENE.render.filepath = "//.runtime/beauty/"
        SCENE.node_tree.nodes["VIEW | coverage output"].base_path = "//.runtime/mattes/"
        SCENE.frame_set(1)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "take.blend"), compress=True)
        write(ROOT / "CUTS.json", {
            "schema": "rp4.sn-view-u4.cuts/v1", "unit": "SN-VIEW-U4",
            "value_tags": {"measurements": "MEASURED", "policy": "TARGET", "framing_policy": "TARGET"},
            "scene_sha256": sha(ROOT / "take.blend"), "projection_api": str(ROOT.parent / "view-u2/view.py"),
            "cut_table": result, **rules, "policy": POLICY, "framing_policy": FRAMING,
            "contact": {"candidate": positive, "framing": framing, "observations": reach, "views": views,
                        "wrist_motion_px": relative_motion(reach)},
            "performance": proof, "markers": markers,
        })
        if mode == "production":
            try:
                write_reverse(outgoing)
            finally:
                render_delivery(CONTACT)
    elif mode == "reverse":
        current = observations()
        write_reverse(current["approach_contact"]["out"][-1])
    elif mode == "render":
        numbers = [int(f) for f in args] if args else CONTACT
        render_delivery(numbers)
    else:
        raise ValueError(f"unknown scene mode: {mode}")


def render_delivery(numbers):
    target = ROOT / "take.blend"
    scene_sha = sha(target)
    cmd = ["python3", "scope.py", "delivery", "take.blend", "--python", "scene.py", "--", "render"]
    if not numbers or set(numbers) - set(CONTACT):
        raise ValueError("render only the changed Contact shot")
    SCENE.render.use_sequencer = False
    SCENE.render.resolution_percentage = 100
    SCENE.render.threads_mode = "FIXED"
    SCENE.render.threads = 16
    SCENE.render.image_settings.file_format = "PNG"
    SCENE.render.image_settings.color_mode = "RGB"
    SCENE.render.image_settings.compression = 12
    SCENE.eevee.taa_render_samples = 24
    renderer = None
    beauty = RUNTIME / "beauty"
    receipts = EVIDENCE / "render"
    beauty.mkdir(parents=True, exist_ok=True)
    receipts.mkdir(parents=True, exist_ok=True)
    # The file output is diagnostic only. The original compositing path still
    # drives the Composite node and the actual delivery.
    SCENE.node_tree.nodes["VIEW | coverage output"].mute = True
    for frame in numbers:
        checkpoint(cmd)
        path = beauty / f"{frame:04d}.png"
        receipt = receipts / f"{frame:04d}.json"
        if path.exists() and receipt.exists():
            prior = json.loads(receipt.read_text())
            if prior["scene_sha256"] == scene_sha and prior["sha256"] == sha(path):
                continue
        started = time.monotonic()
        _, _, view = snapshot(frame)
        temporary = path.with_name(path.stem + ".pending.png")
        SCENE.render.filepath = str(temporary)
        bpy.ops.render.render(write_still=True)
        if renderer is None:
            renderer = software_renderer()
        temporary.replace(path)
        write(receipt, {"frame": frame, "sha256": sha(path), "scene_sha256": scene_sha,
                        "view": view.to_record(), "renderer": renderer,
                        "samples": SCENE.eevee.taa_render_samples, "elapsed_s": time.monotonic() - started})
        print(f"U4 frame {frame}: {time.monotonic() - started:.2f} s", flush=True)


AXIS_START = root_position(snapshot(1)[0])
if __name__ == "__main__":
    main()
