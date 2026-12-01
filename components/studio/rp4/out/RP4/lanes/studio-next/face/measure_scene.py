"""Sample Cine2 and the delivered scene through their evaluated Blender geometry."""
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
SIDES = ("Right","Left")
EYES = tuple(f"FACE | {side} eye" for side in SIDES)
REACTION = range(240,289)
PRE_CUT = range(1,240)
EPS = .000002
HEAD_CENTER = Vector((0,.006,1.338))
UP = Vector((0,0,1))
FRONT = Vector((-.951,-.309,0)).normalized()
HAND_FRAMES = range(213,222)


def matrix_sample(matrix):
    return [float(cell) for row in matrix for cell in row]


def standard(scene, arm):
    camera = scene.camera
    camera_data = camera.data
    focus = camera_data.dof
    crt = scene.objects["CRT Screen"].active_material.node_tree.nodes["Principled BSDF"]
    return {
        "camera": camera.name,
        "camera_values": matrix_sample(camera.matrix_world) + [
            camera_data.lens, camera_data.sensor_width, camera_data.sensor_height,
            camera_data.shift_x, camera_data.shift_y, float(focus.use_dof),
            focus.focus_distance, focus.aperture_fstop,
        ],
        "rig": matrix_sample(arm.matrix_world),
        "bones": {bone.name: matrix_sample(bone.matrix) for bone in arm.pose.bones},
        "cap": matrix_sample(scene.objects["PLAY Button"].matrix_world),
        "crt": crt.inputs["Emission Strength"].default_value,
        "practicals": {o.name: matrix_sample(o.matrix_world) + [o.data.energy, *o.data.color]
                       for o in scene.objects if o.type == "LIGHT"},
    }


def max_delta(a,b):
    if len(a) != len(b):
        raise ValueError("comparison shape mismatch")
    return max(abs(x-y) for x,y in zip(a,b))


def center_of(obj, depsgraph, indices):
    evaluated = obj.evaluated_get(depsgraph)
    points = [evaluated.data.vertices[i].co for i in indices]
    local = sum(points,Vector((0,0,0)))/len(points)
    return evaluated.matrix_world @ local


def visible_surface(scene, depsgraph, camera, obj):
    # Aim through the evaluated centre of the front cap, including its smile shape key.
    indices = (obj["front_center_vertex"],)
    point = center_of(obj,depsgraph,indices)
    projected = world_to_camera_view(scene,camera,point)
    inside = 0 < projected.x < 1 and 0 < projected.y < 1 and projected.z > camera.data.clip_start
    origin = camera.matrix_world.translation.copy()
    ray = (point-origin).normalized()
    blocker = None
    hit_eye = False
    if inside:
        distance = (point-origin).length+.012
        while distance > 0:
            hit, at, _, _, hit_obj, _ = scene.ray_cast(depsgraph,origin,ray,distance=distance)
            if not hit:
                break
            hit_eye = hit_obj.original == obj
            if hit_eye or not hit_obj.hide_render:
                blocker = hit_obj.name
                break
            shift = (at-origin).length + .0001
            origin += shift*ray
            distance -= shift
    return {"xy_px": [round(projected.x*1920,2),round((1-projected.y)*1080,2)],
            "inside_frame": inside, "first_render_hit": blocker, "visible": inside and hit_eye}


def hand_contact(scene, depsgraph):
    hand = scene.objects["Continuous right hand and cuff"]
    moved = hand.evaluated_get(depsgraph)
    tip = max((moved.matrix_world @ moved.data.vertices[v.index].co).y
              for v in hand.data.vertices if v.co.z < .60)
    cap = scene.objects["PLAY Button"]
    face = min((cap.matrix_world @ v.co).y for v in cap.data.vertices)
    return {"tip_y_m":tip,"cap_face_y_m":face,"tip_travel_past_face_mm":(tip-face)*1000}


def scene_samples(path, rigid=False):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    scene = bpy.context.scene
    arm = scene.objects["Armature"]
    head = arm.pose.bones["bone_5"]
    nodes = []
    for eye in EYES:
        o = scene.objects.get(eye)
        if o:
            nodes.append(o)
    antennae = [scene.objects[f"{side} antenna | rounded star"] for side in SIDES]
    if rigid:
        for obj in antennae + [scene.objects[f"{side} antenna | machined stem"] for side in SIDES]:
            keys = obj.data.shape_keys
            keys.animation_data_clear()
            keys.key_blocks["Follow-through"].value = 0
    frames = {}
    for frame in range(1,289):
        scene.frame_set(frame)
        if frame in PRE_CUT:
            frames[frame] = standard(scene,arm)
        elif frame in REACTION:
            frames[frame] = {"camera":scene.camera.name}
        if frame in range(1,55) or frame in REACTION:
            frames[frame]["head_rotation"] = head.matrix.to_quaternion()
            deform = arm.matrix_world @ head.matrix @ head.bone.matrix_local.inverted()
            head_center = deform @ HEAD_CENTER
            screen = scene.objects["CRT Screen"].matrix_world.translation
            axis = screen-head_center
            axis.z = 0
            head_up = (deform.to_3x3() @ UP).normalized()
            frames[frame]["screenward_tilt"] = head_up.dot(axis.normalized())
        if frame in HAND_FRAMES:
            frames[frame]["hand"] = hand_contact(scene,bpy.context.evaluated_depsgraph_get())
        if frame < 203 or frame in REACTION:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            frames[frame]["eyes"] = {o.name: visible_surface(scene,depsgraph,scene.camera,o) for o in nodes}
        if frame in (218,219,228,240,255,263,288) and nodes:
            frames[frame]["eye_emission"] = nodes[0].active_material.node_tree.nodes[
                "Principled BSDF"].inputs["Emission Strength"].default_value
            frames[frame]["eye_openness"] = nodes[0].scale.z
        if frame in REACTION:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            inv = deform.inverted()
            tips = {}
            for obj in antennae:
                points = range(len(obj.data.vertices))
                tips[obj.name] = inv @ center_of(obj,depsgraph,points)
            from_head = scene.camera.matrix_world.translation-head_center
            angle = None
            if nodes:
                face = scene.objects["FACE | curved instrument visor"]
                normal = face.matrix_world.to_3x3() @ FRONT
                normal.z = 0
                front_to_camera = scene.camera.matrix_world.translation-face.matrix_world.translation
                front_to_camera.z = 0
                angle = math.degrees(normal.angle(front_to_camera))
            tip_projection = [world_to_camera_view(scene,scene.camera,deform @ t) for t in tips.values()]
            frames[frame].update({"tips_local": tips, "root_z":arm.location.z,
                                  "angle_to_face_degrees":angle,
                                  "top_tip_clearance_px":1080*min(1-p.y for p in tip_projection),
                                  "head_z":head_center.z,
                                  "room_side_m": axis.normalized().cross(from_head).z,
                                  "focal_mm":scene.camera.data.lens,
                                  "warm_crt_w": scene.objects["CINE · CRT practical"].data.energy})
    return frames


def main():
    mode, output = sys.argv[sys.argv.index("--")+1:]
    baseline = scene_samples((ROOT/"../cine2/take.blend").resolve())
    candidate = baseline if mode == "cine2" else scene_samples(ROOT/"take.blend", mode == "rigid")
    cuts = [f for f in range(2,289) if candidate[f]["camera"] != candidate[f-1]["camera"]]
    prep = 0
    movement = 0
    head_outside_notice = 0
    notice = {}
    for f in PRE_CUT:
        row, source = candidate[f],baseline[f]
        if row["camera"] != source["camera"] or row["practicals"].keys() != source["practicals"].keys():
            raise RuntimeError(f"precut camera or light inventory differs at frame {f}")
        prep = max(prep, *(max_delta(row[k],source[k]) for k in ("camera_values","rig","cap")),
                   *(max_delta(vals,source["practicals"][k]) for k,vals in row["practicals"].items()),
                   abs(row["crt"]-source["crt"]))
        for bone, matrix in row["bones"].items():
            if bone == "bone_5":
                if f >= 55 or f <= 8 or f >= 51:
                    head_outside_notice = max(head_outside_notice,max_delta(matrix,source["bones"][bone]))
            else:
                movement = max(movement,max_delta(matrix,source["bones"][bone]))
        if f < 55:
            angle = row["head_rotation"].rotation_difference(source["head_rotation"]).angle
            notice[f] = math.degrees(min(angle,2*math.pi-angle))
    notice_peak = max(notice,key=notice.get)
    both = lambda row: len(row["eyes"]) == 2 and all(v["visible"] for v in row["eyes"].values())
    lift_frame = max(REACTION,key=lambda f: candidate[f]["root_z"])
    head_lift = candidate[lift_frame]["root_z"] - baseline[lift_frame]["root_z"]
    tip_results = {}
    for anchor, neutral in candidate[240]["tips_local"].items():
        offsets = {f: (candidate[f]["tips_local"][anchor] - neutral) for f in REACTION}
        peak = max(REACTION,key=lambda f: offsets[f].length)
        peak_offset = offsets[peak].length
        # The first landing rebound reverses the tip deflection after the lift.
        opposite = min(offsets[f].dot(offsets[peak].normalized()) for f in REACTION) if peak_offset else 0
        tip_results[anchor] = {
            "peak_frame":peak, "lag_frames":peak-lift_frame, "peak_displacement_m":peak_offset,
            "opposite_displacement_m":opposite,
            "trace_mm":{f: [round(v*1000,5) for v in offset] for f,offset in offsets.items()},
        }
    eye_rows = {f:candidate[f]["eyes"] for f in REACTION}
    angles = [candidate[f]["angle_to_face_degrees"] for f in REACTION
              if candidate[f]["angle_to_face_degrees"] is not None]
    hand_frame = next((f for f in HAND_FRAMES if candidate[f]["hand"]["tip_travel_past_face_mm"]>=0),None)
    hand_delta = max(abs(candidate[f]["hand"]["tip_travel_past_face_mm"]
                         - baseline[f]["hand"]["tip_travel_past_face_mm"]) for f in HAND_FRAMES)
    more_screenward = candidate[notice_peak]["screenward_tilt"] - baseline[notice_peak]["screenward_tilt"]
    metrics = {
        "mode":mode, "cuts":cuts, "reaction_counts":{"both_visible":sum(both(candidate[f]) for f in REACTION),
                                                     "total":len(REACTION)},
        "reaction_pixels":eye_rows,
        "approach_counts":{"both_visible":sum(both(candidate[f]) for f in range(55,203)),"total":148},
        "approach_witness":{f:candidate[f]["eyes"] for f in (55,85,127,166,195,202)},
        "emission":{f:candidate[f].get("eye_emission") for f in (218,219,228,240,255,263,288)},
        "openness":{f:candidate[f].get("eye_openness") for f in (218,219,228,240,255,263,288)},
        "notice":{"peak_frame":notice_peak,"max_additional_degrees":notice[notice_peak],
                  "screenward_component_gain":more_screenward,"trace_degrees":notice},
        "precut":{"camera_root_light_cap_max_delta":prep,"other_bones_max_delta":movement,
                  "other_head_frames_max_delta":head_outside_notice,
                  "tolerance":EPS,"hand":{"contact_frame":hand_frame,"contact_residual_mm":hand_delta,
                  "trace":{f:candidate[f]["hand"] for f in HAND_FRAMES}},
                  "press_cap_y":{f:candidate[f]["cap"][7] for f in (214,215,216,218,219,221)},
                  "crt_gain":{f:candidate[f]["crt"] for f in (218,219)},
                  "crt_on_frame":next(f for f in PRE_CUT if candidate[f]["crt"]>0)},
        "reaction":{"root_peak_frame":lift_frame,"root_lift_m":head_lift,"tips":tip_results,
                    "camera_room_side_max_m":max(candidate[f]["room_side_m"] for f in REACTION),
                    "crt_min_watts":min(candidate[f]["warm_crt_w"] for f in REACTION),
                    "face_azimuth_degrees":[min(angles),max(angles)] if angles else None,
                    "min_top_tip_clearance_px":min(candidate[f]["top_tip_clearance_px"] for f in REACTION),
                    "focal_mm":sorted(set(candidate[f]["focal_mm"] for f in REACTION))},
    }
    Path(output).write_text(json.dumps(metrics,indent=2)+"\n")
    print(json.dumps({"mode": mode, **metrics["reaction_counts"], "approach":metrics["approach_counts"],
                      "maximum_notice_angle":notice[notice_peak], "precut_delta":prep,
                      "other_bones_delta":movement,"camera_room_side":metrics["reaction"]["camera_room_side_max_m"],
                      "tip_peaks":{k:(v["peak_frame"],v["peak_displacement_m"]) for k,v in tip_results.items()}}))
    

if __name__ == "__main__":
    main()
