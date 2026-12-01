"""Measure the camera, preserved scene channels and inherited RP4 predicates."""
import hashlib
import importlib.util
import json
import math
from statistics import median
import sys

import bpy
from mathutils import Vector

from camera import (FRAME_MARGIN, axis_side, best_eyes, checkpoint, horizontal_span, projected_bounds,
                    screen_delta, visible_shoulder)
from contract import CONTACT, CUTS, FRAMES, IGNITION, LANDING, LANES, LAST, MARKERS, REACTION, SOUND, read

sys.path.insert(0, str(LANES / "view-u5"))
from face_axis import EYE_MIRROR_LIMIT_MM, VISOR_LIMIT_DEG, measure_rest
from geometry_gate import distal_indices, emission, hand_sample
from overlap import NAME, SIDES, STAR, STEM, object_name
from rig_contract import HOLD, HOLD_ERROR, flatten
from scene_adapter import capture
from view import Raster, View

LIGHT = "U8 | CRT phosphor spill"
CONTACT_FRAMES = (203, 215, 218, IGNITION, 228, 229, 232, 236, 239, REACTION)


def camera_facts(camera):
    data = camera.data
    dof = data.dof
    return [camera.name, *flatten(camera.matrix_world), data.lens, data.sensor_width, data.sensor_height,
            data.sensor_fit, data.shift_x, data.shift_y, data.clip_start, data.clip_end,
            dof.use_dof, dof.focus_distance, dof.aperture_fstop]


def measure_shot(scene, geometry):
    output = {}
    raster = Raster.from_scene(scene)
    for frame, row in geometry.items():
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(graph)
        view = View.from_object(scene.camera, graph, raster)
        position = view.world_from_camera.translation
        face = projected_bounds(view, row["visor"])
        dof = camera.data.dof
        focal = camera.data.lens / 1000
        eye_rows = {}
        visible = best_eyes(scene, graph, position, row)
        for label, point in row["eyes"].items():
            center = view.project(point)
            depth = center.depth_m
            blur = (raster.width / (camera.data.sensor_width/1000) * focal**2 *
                    abs(depth-dof.focus_distance) /
                    (dof.aperture_fstop*depth*(dof.focus_distance-focal))) if dof.use_dof else 0
            eye_rows[label] = {"xy": center.pixel, "visible": label in visible and center.status == "in_frame",
                               "box_px": projected_bounds(view, row["eye_mesh"][label]), "blur_px": blur}
        shoulder_boxes = [projected_bounds(view, points) for points in row["shoulder"]]
        shoulder_samples = visible_shoulder(scene, graph, view, row)
        crt_head = row["crt"] - row["head"]
        output[frame] = {"visor_box_px": face, "visor_area_px2": (face[2]-face[0])*(face[3]-face[1]),
                         "visor_height_px": face[3]-face[1], "eyes": eye_rows,
                         "camera_crt_axis_m": axis_side(row, position),
                         "crt_screen_direction_px": screen_delta(view, row),
                         "head_to_crt_deg": math.degrees(row["forward"].angle(crt_head)),
                         "shoulder_boxes_px": shoulder_boxes, "visible_shoulder_samples": len(shoulder_samples),
                         "visible_shoulder_span_px": horizontal_span(shoulder_samples)}
    return output


def fingerprint(scene):
    locked = hashlib.sha256()
    earlier = hashlib.sha256()
    lights, contact = {}, {}
    samples, hold, acquired = {}, [], None
    indices = distal_indices(scene)
    markers = [[m.frame, m.camera.name] for m in sorted(scene.timeline_markers, key=lambda mark: mark.frame)]
    if markers != MARKERS:
        raise ValueError(f"U4 camera marker contract failed: {markers}")
    objects = sorted(scene.objects, key=lambda obj: obj.name)
    shape_keys = [obj for obj in objects if obj.type == "MESH" and obj.data.shape_keys]
    camera_objects = [obj for obj in objects if obj.type == "CAMERA" and obj.name != MARKERS[-1][1]]
    for frame in range(1, LAST+1):
        if frame % 16 == 0:
            checkpoint()
        for subframe in (0.0, 0.5):
            scene.frame_set(frame, subframe=subframe)
            graph = bpy.context.evaluated_depsgraph_get()
            if frame < REACTION:
                earlier.update(json.dumps(camera_facts(scene.camera.evaluated_get(graph))).encode())
            objs = []
            for obj in objects:
                if obj.type == "CAMERA":
                    continue
                ev = obj.evaluated_get(graph)
                row = [obj.name, *flatten(ev.matrix_world), ev.hide_render, ev.hide_viewport]
                if ev.type == "LIGHT":
                    row.extend([ev.data.type, ev.data.energy, *ev.data.color, ev.data.use_shadow])
                if ev.type == "ARMATURE":
                    row.extend([bone.name, *flatten(bone.matrix), *flatten(bone.matrix_basis)]
                               for bone in ev.pose.bones)
                objs.append(row)
            channels = [[obj.name, *[(key.name, key.value)
                         for key in obj.evaluated_get(graph).data.shape_keys.key_blocks]]
                        for obj in shape_keys]
            locked.update(json.dumps([frame, subframe, objs, channels, emission(scene),
                                       [camera_facts(obj.evaluated_get(graph)) for obj in camera_objects]],
                                      allow_nan=False, separators=(",", ":")).encode())
            if subframe:
                continue
            lights[frame] = [emission(scene), scene.objects[LIGHT].evaluated_get(graph).data.energy
                             if LIGHT in scene.objects else None]
            if frame in CONTACT_FRAMES:
                contact[frame] = hand_sample(scene, graph, indices)
            if 149 <= frame <= HOLD[1]:
                facts = capture(scene, frame)
                error = max(eye["aim_error_deg"] for eye in facts["eyes"].values())
                if acquired is None and error < HOLD_ERROR:
                    acquired = frame
                if frame >= HOLD[0]:
                    hold.append(error)
            if frame in FRAMES:
                samples[frame] = {side: [scene.objects[object_name(side, part)].evaluated_get(graph).
                                         data.shape_keys.key_blocks[NAME].value for part in (STEM, STAR)]
                                  for side in SIDES}
    first_emission = next(frame for frame, values in lights.items() if values[0] > 0)
    first_light = next((frame for frame, values in lights.items() if values[1] is not None and values[1] > 0), None)
    if first_emission != IGNITION or (LIGHT in scene.objects and first_light != IGNITION):
        raise ValueError("the inherited CRT ignition frame disagrees with the sound cue")
    if len(hold) != HOLD[1]-HOLD[0]+1 or max(hold) >= HOLD_ERROR or acquired is None:
        raise ValueError("the inherited U1B PLAY gaze acquisition or hold failed")
    if any(row["first_feature"] != "PLAY Button" and row["first_feature"] != "PLAY triangle"
           for frame, row in contact.items() if IGNITION <= frame <= 228):
        raise ValueError("the preserved contact misses the PLAY cap")
    if any(row["bvh_intersections"] for row in contact.values()):
        raise ValueError("preserved hand intersects the set")
    rebounds = {}
    for side in SIDES:
        curve = {frame: values[side][1] for frame, values in samples.items()}
        peak = max(curve, key=curve.get)
        if any(abs(values[side][0]-values[side][1]) > 1e-5 for values in samples.values()):
            raise ValueError("preserved antenna stem and tip separate")
        rebounds[side] = min((frame for frame in curve if frame > peak), key=curve.get)
    foley_rebounds = [cue["frame"] for cue in SOUND["cues"] if cue["stem"] == "foley"
                      and ("right tip's first rebound" in cue["description"] or
                           "answering vibration at the left tip" in cue["description"])]
    if sorted(rebounds.values()) != sorted(foley_rebounds):
        raise ValueError("inherited antenna geometry and sound cue frames disagree")
    return {"world_and_earlier_cameras_sha256": locked.hexdigest(),
            "before_reaction_active_camera_sha256": earlier.hexdigest(), "markers": markers,
            "contact": contact, "first_crt_emission_frame": first_emission,
            "first_crt_spill_frame": first_light, "gaze_acquisition_frame": acquired,
            "max_gaze_hold_error_deg": max(hold), "antenna_rebounds": rebounds}


def inherited_cuts(scene):
    # This is the same executable sampler U5 uses when replaying U4.
    spec = importlib.util.spec_from_file_location("u10_u4_scene", LANES / "view-u4/scene.py")
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    if source.SCENE != scene or source.capture_performance is not capture:
        raise ValueError("U4 replay opened a different scene or face adapter")
    cut = source.evaluate(source.observations())
    if cut["derived"] != read(CUTS)["derived"]:
        raise ValueError("live U4 cut replay failed")
    framing, reach, _, _ = source.measure_contact()
    motion = source.relative_motion(reach)
    if any(row["failures"] for row in framing) or motion < source.FRAMING["minimum_wrist_travel_px"]:
        raise ValueError("live U4 contact framing failed")
    return {"predicates": cut["derived"], "contact_wrist_motion_px": motion}


def inherited_face(scene):
    result = measure_rest(scene)
    if (result["neutral_visor_angle_deg"] >= VISOR_LIMIT_DEG
            or result["eye_mirror_error_mm"] >= EYE_MIRROR_LIMIT_MM):
        raise ValueError("U1B face seating or eye symmetry failed")
    return result


def last_shot_direction(scene, samples):
    frame = REACTION-1
    facts = capture(scene, frame)
    graph = bpy.context.evaluated_depsgraph_get()
    view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
    row = samples[REACTION].copy()
    row["root"] = Vector(facts["world_from_bone"]["bone_0"][3:12:4])
    row["head"] = Vector(facts["face_axis"]["visor_landmark_m"])
    row["crt"] = scene.objects["CRT Screen"].evaluated_get(graph).matrix_world.translation
    try:
        dx = screen_delta(view, row)
    except ValueError:
        dx = None
    return {"frame": frame, "axis_m": axis_side(row, view.world_from_camera.translation),
            "projected_crt_direction_px": dx}


def score_shot(shot, base, policy):
    first = str(REACTION)
    gains = [shot[f]["visor_area_px2"]/base[f]["visor_area_px2"] for f in base]
    axis = [policy["axis_sign"]*row["camera_crt_axis_m"] for row in shot.values()]
    screen = [policy["screen_sign"]*row["crt_screen_direction_px"] for row in shot.values()]
    frame_gain = shot[first]["visor_area_px2"]/base[first]["visor_area_px2"]
    passing_scale = median(gains) >= policy["area_gain_median"] and frame_gain >= policy["area_gain_at_cut"]
    passing_direction = min(axis) >= policy["axis_clearance_m"] and min(screen) >= policy["screen_clearance_px"]
    failures = [name for name, passed in (("shot_scale", passing_scale),
                 ("screen_direction", passing_direction)) if not passed]
    return {"failures": failures, "median_visor_gain": median(gains), "cut_visor_gain": frame_gain,
            "minimum_axis_m": min(axis), "minimum_screen_dx_px": min(screen),
            "median_visor_area_px2": median(row["visor_area_px2"] for row in shot.values()),
            "median_visor_height_px": median(row["visor_height_px"] for row in shot.values())}


def composition(shot, raster):
    frames = list(shot.values())
    minimum_margin = min(min(b[0], b[1], raster.width-b[2], raster.height-b[3])
                         for b in (row["visor_box_px"] for row in frames))
    counts = [sum(e["visible"] and e["blur_px"] <= 3.5 for e in row["eyes"].values()) for row in frames]
    shoulder = [row["visible_shoulder_span_px"] for row in frames]
    maximum_blur = max(e["blur_px"] for row in frames for e in row["eyes"].values() if e["visible"])
    failures = []
    if minimum_margin < FRAME_MARGIN/2:
        failures.append("visor_crop")
    if min(counts) < 1:
        failures.append("readable_eye_coverage")
    if min(shoulder) < 24:
        failures.append("visible_shoulder")
    return {"failures": failures, "minimum_visor_margin_px": minimum_margin,
            "frames_with_one_or_more_readable_eyes": sum(c > 0 for c in counts),
            "frames_with_both_readable_eyes": sum(c > 1 for c in counts),
            "maximum_visible_eye_blur_px": maximum_blur, "minimum_visible_shoulder_span_px": min(shoulder)}
