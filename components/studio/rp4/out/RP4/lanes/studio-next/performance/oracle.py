"""Measure reopened scene geometry, animation and matched miss."""
import json
import math
import os
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import LAYOUT_PINS, OUTPUT, layout_config

AUTHORED_STANCES = {"L": [(1, 4), (22, 44), (62, 84), (102, 124), (141, 288)],
           "R": [(1, 24), (42, 64), (82, 104), (122, 288)]}
CONTACT = range(191, 205)
SETTLE = range(149, 167)
FLOOR_BAND_M = .002
MIN_SUPPORT_AREA_M2 = .015
EVENT_FRAMES = (1, 22, 42, 62, 82, 102, 122, 141, 149, 158, 166, 177,
                187, 190, 191, 195, 198, 201, 204, 205, 212, 220, 237, 288)


def require(predicate, reason):
    if not predicate:
        raise RuntimeError(reason)


def support_margin(feet, point):
    plane = [(v.x, v.y) for v in feet]

    def cross(o, a, b):
        return (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0])

    def chain(values):
        result = []
        for vertex in values:
            while len(result) >= 2 and cross(result[-2], result[-1], vertex) <= 0:
                result.pop()
            result.append(vertex)
        return result[:-1]

    hull = chain(sorted(plane)) + chain(sorted(plane, reverse=True))
    return min(cross(a, b, point[:2]) / math.dist(a, b) for a, b in zip(hull, hull[1:]+hull[:1]))


def tuple_rounded(value):
    return [round(float(part), 7) for part in value]


def world_mesh(obj, depsgraph):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        local = [vertex.co.copy() for vertex in mesh.vertices]
        world = [evaluated.matrix_world @ point for point in local]
        return local, world, [tuple(t.vertices) for t in mesh.loop_triangles]
    finally:
        evaluated.to_mesh_clear()


def clip_height(poly, level, sign):
    clipped = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        a_in, b_in = sign*(a.z-level) >= 0, sign*(b.z-level) >= 0
        if a_in:
            clipped.append(a)
        if a_in != b_in:
            clipped.append(a.lerp(b, (level-a.z)/(b.z-a.z)))
    return clipped


def measure_sole(obj, depsgraph, floor_z):
    local, vertices, triangles = world_mesh(obj, depsgraph)
    bottom = min(v.z for v in local)
    foot_base = [world for v, world in zip(local, vertices) if v.z <= bottom + 1e-6]
    floor_error = max(abs(v.z - floor_z) for v in foot_base)
    area, support = 0.0, []
    for indices in triangles:
        a, b, c = (vertices[index] for index in indices)
        if (b-a).cross(c-a).z >= -1e-10:
            continue
        band = clip_height([a,b,c], floor_z-FLOOR_BAND_M, 1)
        band = clip_height(band, floor_z+FLOOR_BAND_M, -1)
        if len(band) < 3:
            continue
        twice_area = sum(x.x*y.y - x.y*y.x for x, y in zip(band, band[1:]+band[:1]))
        area += abs(twice_area) / 2
        support.extend(band)
    return floor_error, min(v.z for v in vertices)-floor_z, area, support, foot_base


def readback(mode, observed=None):
    scene = bpy.context.scene
    camera = scene.camera
    objects = scene.objects
    layout, contract = layout_config()
    cfg = layout["cameras"][contract["frozen_camera"]]
    require(scene["layout_blend_sha256"] == LAYOUT_PINS["layout_pkg.blend"]
            and scene["layout_contract_sha256"] == LAYOUT_PINS["MOTION_CONTRACT.json"], "layout_scene_pin_mismatch")
    require(camera and camera.name == cfg["blend_object"] and not camera.animation_data
            and not camera.data.animation_data, "fixed_camera_mismatch")
    camera_q = camera.matrix_world.to_quaternion()
    pin_q = Quaternion(cfg["rotation_quaternion_wxyz"])
    require(math.dist(camera.matrix_world.translation, cfg["location_m"]) < 1e-5 and
            min(math.dist(camera_q, pin_q), math.dist(camera_q, -pin_q)) < 1e-5, "camera_pin_mismatch")
    require(camera.data.lens == cfg["lens_mm"] and camera.data.sensor_width == cfg["sensor_width_mm"],
            "camera_intrinsics_mismatch")
    require((scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base,
             scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
             scene.render.engine, scene["curve_stage"]) == (1, 288, 24, 1, 640, 360, 100, "BLENDER_EEVEE", mode),
            "reopened_clock_or_engine_mismatch")
    require(all(image.source == "GENERATED" for image in bpy.data.images), "scene_has_image_texture")
    interp, keyframes, curve_count = set(), set(), 0
    for obj in objects:
        if not obj.animation_data:
            continue
        for curve in obj.animation_data.action.fcurves:
            curve_count += 1
            interp.update(key.interpolation for key in curve.keyframe_points)
            keyframes.update(int(key.co.x) for key in curve.keyframe_points)
    require(interp == ({"CONSTANT"} if mode == "blocking" else {"BEZIER"}), "wrong_curve_interpolation")
    require(1 < len(keyframes) < 100 if mode == "blocking" else len(keyframes) == 288, "wrong_key_frame_roster")
    result = {"mode": mode, "active_camera": camera.name, "lens_mm": camera.data.lens,
              "location_m": tuple_rounded(camera.location), "rotation_euler_rad": tuple_rounded(camera.rotation_euler),
              "resolution": [640, 360], "fps": 24, "frame_range": [1, 288], "engine": scene.render.engine,
              "transform_fcurves": curve_count, "keyed_frames": len(keyframes), "interpolation": sorted(interp),
              "max_joint_overreach_m": scene["max_unreachable_m"]}
    if mode == "blocking":
        return result

    cap, pad = objects["PLAY Cap | front plane"], objects["Hand contact witness"]
    head, belly, pelvis = (objects[name] for name in ("GemDroid | head gimbal", "Belly shell", "GemDroid | pelvis"))
    floor = objects["Floor"]
    require(floor in list(bpy.data.collections["SN_SET"].objects) and not floor.animation_data, "wrong_layout_floor")
    dep = bpy.context.evaluated_depsgraph_get()
    _, floor_vertices, _ = world_mesh(floor, dep)
    floor_z = max(p.z for p in floor_vertices)
    require(abs(floor_z-contract["targets"]["floor_plane_z_m"]) < 1e-6, "floor_reference_mismatch")
    screen = objects["CRT Screen"]
    node = screen.active_material.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    axis, cap_rest = Vector(scene["cap_axis"]), Vector(scene["cap_rest_m"])
    cap_side = Vector((axis.y, -axis.x, 0)).normalized()
    actual_cap = objects["PLAY cap"]
    moving = bpy.data.collections["SN_CAP"].objects
    require(actual_cap in list(moving) and actual_cap.parent == cap and not actual_cap.animation_data
            and objects["PLAY glyph"].parent == cap, "wrong_layout_cap")
    target = Vector(contract["targets"]["glove_contact_point_m"])
    travel = contract["targets"]["cap_travel_m"]
    require(math.dist(axis, contract["targets"]["cap_axis"]) < 1e-7 and
            math.dist(cap_rest, contract["targets"]["cap_rest_face_centre_m"]) < 1e-6, "cap_registration_mismatch")
    stance_first, peak = {}, {}
    floor_error = slide = 0.0
    support, tip_rays, staged_margin, joint_gaps = [], [], [], []
    rows, powered, depressed, skin_distance = {}, [], [], []
    miss_clearance, sole_series = [], {"L": [], "R": []}
    settle_areas = []
    cameras = [objects[name] for name in layout["cameras"]]
    camera_comparison = {cam.name: {"minimum_boot_rays": {"L": 99, "R": 99}, "events": {},
                                      "framing_margin_min": 1.0} for cam in cameras}
    for frame in range(1, 289):
        scene.frame_set(frame)
        dep = bpy.context.evaluated_depsgraph_get()
        if frame in EVENT_FRAMES:
            def project(p):
                u, v, z = world_to_camera_view(scene, camera, p)
                return u, v, z

        cap_pos = cap.matrix_world.translation
        press = (cap_pos-cap_rest).dot(axis)
        pad_pos = pad.matrix_world.translation
        contact_point = target + axis*press
        gap = (pad_pos - contact_point).length
        if frame in CONTACT:
            _, cap_vertices, _ = world_mesh(actual_cap, dep)
            require(abs(min(v.dot(axis) for v in cap_vertices) - cap_pos.dot(axis)) < 1e-6,
                    "evaluated_cap_face_drift")
            _, pad_vertices, _ = world_mesh(objects["R pressure pad"], dep)
            pad_tip = max(v.dot(axis) for v in pad_vertices)
            require(abs(pad_tip - pad_pos.dot(axis)) < .001, "contact_witness_not_on_evaluated_pad")
            if gap < .002:
                visible, hit, _, _ = actual_cap.ray_cast(
                    actual_cap.matrix_world.inverted() @ (pad_pos-axis*.005),
                    actual_cap.matrix_world.inverted().to_3x3() @ axis, distance=.010, depsgraph=dep)
                require(visible and (actual_cap.matrix_world @ hit - pad_pos).length < .001,
                        "contact_witness_not_on_evaluated_cap")
        if frame in CONTACT:
            miss_clearance.append(gap)
        if press > 1e-6:
            depressed.append(frame)
            skin_distance.append(gap)
        if node.default_value > 0.01:
            powered.append(frame)
        row = {"cap_travel_m": round(press, 7), "contact_gap_m": round(gap, 7), "screen_strength": node.default_value,
               "hip_height_m": round(pelvis.location.z, 7)}
        sole_corners = []
        for side in ("L", "R"):
            boot = objects[f"{side} | boot sole"]
            matrix = boot.matrix_world
            sole = objects[f"{side} flat sole"]
            error, clearance, area, contact_points, patch = measure_sole(sole, dep, floor_z)
            now = matrix.translation
            sole_series[side].append({
                "index": frame - 1, "position_xy_m": tuple_rounded(now.xy),
                "floor_error_m": round(error, 7), "clearance_m": round(clearance, 7),
                "contact_area_m2": round(area, 8),
            })
            starts = [lo for lo, hi in AUTHORED_STANCES[side] if lo <= frame <= hi]
            if starts:
                key = (side, starts[0])
                stance_first.setdefault(key, now.copy())
                floor_error = max(floor_error, error)
                slide = max(slide, math.dist(now.xy, stance_first[key].xy))
                sole_corners.extend(contact_points)
                if frame in SETTLE:
                    settle_areas.append(area)
            else:
                prior = max(hi for lo, hi in AUTHORED_STANCES[side] if hi < frame)
                key = (side, prior)
                peak[key] = max(peak.get(key, 0), clearance)
            if frame in EVENT_FRAMES:
                row[side + "_sole_uv"] = tuple_rounded(project(now)[:2])
                tracked = [*patch, matrix @ Vector((0, 0, .111))]
                staged_margin.extend(min(u, 1-u, v, 1-v) for u, v, _ in (project(p) for p in tracked))
            if frame in SETTLE:
                for view in cameras:
                    visible = 0
                    eye = view.matrix_world.translation
                    for x in (-.047, -.023, 0, .023, .047):
                        for y in (-.052, -.026, 0, .026, .052):
                            point = matrix @ Vector((x, y, .068))
                            ray = point-eye
                            hit, _, _, _, obj, _ = scene.ray_cast(dep, eye, ray.normalized(), distance=ray.length+.02)
                            visible += bool(hit and obj.parent == boot)
                    probe = camera_comparison[view.name]["minimum_boot_rays"]
                    probe[side] = min(probe[side], visible)
                    if view == camera:
                        tip_rays.append(visible)
            for upper, lower, length in (("upper leg","lower leg", .165), ("lower leg", None, .157),
                                         ("upper arm", "forearm", .219), ("forearm","hand", .182)):
                transform = objects[f"{side} | {upper}"].matrix_world
                distal = (objects[f"{side} | {lower}"].matrix_world.translation if lower
                          else matrix @ Vector((0, -.020, .069)))
                joint_gaps.append((transform @ Vector((0, 0, length)) - distal).length)
        if frame in SETTLE:
            point = (belly.matrix_world.translation*.65 + head.matrix_world.translation*.35)
            support.append(support_margin(sole_corners, point) if len(sole_corners) >= 3 else -1.0)
        if frame in EVENT_FRAMES:
            cap_uv, screen_uv = project(cap_pos), project(Vector(layout["set"]["television_and_stand"]["screen_centre_m"]))
            row["cap_uv"], row["screen_uv"] = tuple_rounded(cap_uv[:2]), tuple_rounded(screen_uv[:2])
            row["pad_uv"] = tuple_rounded(project(pad.matrix_world.translation)[:2])
            row["head_aim_error_degrees"] = round(math.degrees(
                (head.matrix_world.to_quaternion() @ Vector((0,1,0))).angle(
                    (Vector(layout["set"]["television_and_stand"]["screen_centre_m"]) - head.location).normalized())), 5)
            for view in cameras:
                eye = view.matrix_world.translation
                def visible_samples(points, allowed):
                    visible = 0
                    for point in points:
                        ray = point - eye
                        hit, _, _, _, obj, _ = scene.ray_cast(dep, eye, ray.normalized(), distance=ray.length+.019)
                        visible += bool(hit and obj in allowed)
                    return visible

                cap_points = [cap_pos + cap_side*x + Vector((0,0,z)) + axis*.004
                              for x,z in ((-.11,.065), (.11,.065), (0,.13), (-.11,-.066), (.11,-.066), (0,-.132))]
                screen_point = Vector(layout["set"]["television_and_stand"]["screen_centre_m"])
                hand = objects["R | hand"]
                hand_points = [hand.matrix_world @ Vector((x, y, z))
                               for x in (-.035, 0, .035) for y in (-.024, 0, .024) for z in (.038, .055, .061)]
                bounds = world_to_camera_view(scene, view, cap_pos)
                record = camera_comparison[view.name]
                record["events"][str(frame)] = {
                    "cap_uv": tuple_rounded(bounds[:2]), "cap_rays": visible_samples(cap_points, {actual_cap}),
                    "hand_rays": visible_samples(hand_points, {objects["R pressure pad"], objects["R wrist socket"]}),
                    "screen_rays": visible_samples([screen_point], {screen}),
                }
                tracked = [screen_point, cap_pos, head.matrix_world @ Vector((0, 0, .429))]
                for side in ("L", "R"):
                    tracked.append(objects[f"{side} | boot sole"].matrix_world.translation)
                projected = [world_to_camera_view(scene, view, point) for point in tracked]
                frame_margin = min(min(u, 1-u, v, 1-v) for u, v, _ in projected)
                record["framing_margin_min"] = min(record["framing_margin_min"], frame_margin)
            row["cap_clear_samples"] = camera_comparison[camera.name]["events"][str(frame)]["cap_rays"]
            rows[str(frame)] = row

    print(json.dumps({"support_min": min(support), "boot_visibility_min": min(tip_rays),
                      "joint_gap_max": max(joint_gaps), "cap_visibility": [rows[str(f)]["cap_clear_samples"] for f in (190, 195, 204, 212)],
                      "pressed": depressed, "first_lit": powered[0] if powered else None,
                      "miss_clearance_min": min(miss_clearance), "settle": rows["158"],
                      "aim212": rows["212"]["head_aim_error_degrees"], "aim237": rows["237"]["head_aim_error_degrees"]}), flush=True)
    if observed is not None:
        observed.update(max_stance_floor_error_m=floor_error, max_stance_slide_m=slide,
                        min_support_area_each_m2=min(settle_areas), min_support_margin_m=min(support))
    require(floor_error <= .010 and slide <= .010, "stance_error_over_1cm")
    require(len(peak) == 7 and min(peak.values()) > .040, "missing_swing_clearance")
    require(min(settle_areas) > MIN_SUPPORT_AREA_M2, "support_area_below_minimum")
    require(min(support) > .050, "tip_balanced_stop")
    require(rows["141"]["hip_height_m"]-rows["149"]["hip_height_m"] > .020, "missing_weight_settle")
    require(max(joint_gaps) < .006, "disconnected_joint")
    require(min(staged_margin) > .025, "master_crops_action")
    require(rows["237"]["head_aim_error_degrees"] < 3 and rows["212"]["head_aim_error_degrees"] > 12,
            "missing_reaction_look")
    if mode == "final":
        require(depressed == list(range(192,204)) and powered == list(range(195,289)), "activation_order")
        require(abs(rows["195"]["cap_travel_m"]-travel) < 1e-6 and max(skin_distance) < .001,
                "press_without_contact")
        require(rows["205"]["contact_gap_m"] > .024 and rows["205"]["cap_travel_m"] == 0,
                "missing_press_release")
        require(min(rows[str(f)]["cap_clear_samples"] for f in (190, 195, 204, 212)) >= 2,
                "master_hides_entire_cap")
        view = camera_comparison[camera.name]
        print(json.dumps({name: {str(f): data["events"][str(f)] for f in (190, 195, 204, 212)}
                          for name, data in camera_comparison.items()}), flush=True)
        require(min(view["minimum_boot_rays"].values()) >= 2, "master_hides_boot_support")
        require(all(view["events"][str(f)]["hand_rays"] >= 2 and view["events"][str(f)]["screen_rays"] == 1
                    for f in (190, 195, 204, 212)), "master_hides_hand_or_screen")
    else:
        require(not depressed and not powered and min(miss_clearance) > .125, "false_crt_or_contact_on_miss")
    rest = rows["191"]["cap_uv"]
    bottom = rows["195"]["cap_uv"]
    cap_pixels = math.dist((rest[0]*640, rest[1]*360), (bottom[0]*640, bottom[1]*360))
    for record in camera_comparison.values():
        a, b = (record["events"][str(frame)]["cap_uv"] for frame in (191,195))
        record["stroke_pixels_at_640x360"] = math.dist((a[0]*640, a[1]*360), (b[0]*640, b[1]*360))
    result.update({"camera_comparison_same_motion": camera_comparison, "max_stance_floor_error_m": floor_error, "max_stance_slide_m": slide, "min_swing_peak_m": min(peak.values()),
                   "min_support_area_each_m2": min(settle_areas), "support_floor_band_m": FLOOR_BAND_M,
                   "min_support_margin_m": min(support), "evaluated_soles_by_frame": sole_series,
                   "stance_source": "authored sampling plan; independent annotation gated separately",
                   "layout_sha256": LAYOUT_PINS["layout_pkg.blend"],
                   "max_joint_gap_m": max(joint_gaps), "floor_z_m": floor_z, "min_frame_margin": min(staged_margin),
                   "visible_boot_probe_count_min": min(tip_rays), "visible_boot_probe_count_max": max(tip_rays),
                   "stances_1_based": AUTHORED_STANCES, "cap_displacement_pixels": cap_pixels,
                   "depressed_frames_1_based": depressed, "first_powered_frame_1_based": powered[0] if powered else None,
                   "powered_frame_count": len(powered), "max_contact_gap_m_while_pressed": max(skin_distance) if skin_distance else None,
                   "min_pad_gap_m_at_intended_press": min(miss_clearance), "events_1_based": rows})
    return result


def verify_rejection(control):
    scene = bpy.context.scene
    if control == "tipped":
        foot = scene.objects["L | boot sole"]
        scene.frame_set(149)
        original = foot.rotation_quaternion.copy()
        tipped = original @ Quaternion((1, 0, 0), .56)
        for curve in foot.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                if key.co.x < 141:
                    continue
                if curve.data_path == "rotation_quaternion":
                    key.co.y = tipped[curve.array_index]
                elif curve.data_path == "location" and curve.array_index == 2:
                    key.co.y = .041
            curve.update()
        scene_mode, reason = "final", "stance_error_over_1cm"
    elif control == "narrow":
        scene.objects["L flat sole"].scale.x = .16
        scene.objects["R flat sole"].scale.x = .16
        scene_mode, reason = "final", "support_area_below_minimum"
    elif control == "occluded":
        # Bolt a camera-visible occluder immediately in front of the cap without touching the motion.
        scene.frame_set(1)
        cap = scene.objects["PLAY Cap | front plane"].matrix_world.translation
        direction = (scene.camera.matrix_world.translation-cap).normalized()
        bpy.ops.mesh.primitive_cube_add(size=1, location=cap+direction*.46)
        bpy.context.object.scale = (.48, .48, .48)
        scene_mode, reason = "final", "master_hides_entire_cap"
    elif control == "false_crt":
        mat = scene.objects["CRT Screen"].active_material
        for curve in mat.node_tree.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                if key.co.x >= 195:
                    key.co.y = 1.38
            curve.update()
        scene_mode, reason = "miss", "false_crt_or_contact_on_miss"
    else:
        raise RuntimeError("unknown_scene_contrast")
    observed = {}
    try:
        readback(scene_mode, observed)
    except RuntimeError as exc:
        if str(exc) == reason:
            return {"status": "REFUSED", "reason": reason, "contrast": control, "observed": observed}
        raise RuntimeError("scene_contrast_rejected_for_unintended_reason") from exc
    raise RuntimeError("scene_contrast_passed")


def main():
    mode, = sys.argv[sys.argv.index("--")+1:]
    if os.nice(0) != int(os.environ["PERF_PARENT_NICE"]):
        raise RuntimeError("blender_niceness_mismatch")
    if mode in ("tipped", "narrow", "occluded", "false_crt"):
        measurements = verify_rejection(mode)
    else:
        measurements = readback(mode)
    measurements["niceness"] = os.nice(0)
    path = OUTPUT / "evidence" / f"scene_{mode}.json"
    path.write_text(json.dumps(measurements, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"status": measurements.get("status", "PASS"), "evidence": str(path),
                      "mode": mode}, sort_keys=True))


if __name__ == "__main__":
    main()
