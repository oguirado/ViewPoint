"""Measure the authored motion and replay the inherited contact and picture contracts."""
import hashlib
import math
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import BASE, CONTROLS, CUT, END, EVIDENCE, PLANT, ROOT, RUNTIME, START, TAKE, U1B, U2, U3, U5, U6, read, sha, verify_inherited, write
from motion import checkpoint, reopen, seek
from timing import calibrate, delivery_failures, failures, reach_order, score

for directory in (U6, U1B, U2, U3, U5):
    sys.path.insert(0, str(directory))
from face_axis import ArmWitness
from rig_contract import EYE_CUE, HOLD, HOLD_ERROR, cap_location
from scene_adapter import capture
from shot_geometry import FILM, View, cast, sample
from stride import SoleSampler
import scene as u5_scene
from replay import summarize


def px(view, point):
    projected = view.project(point)
    if projected.pixel is None or projected.depth_m <= 0:
        raise ValueError(f"{view.name}: cannot project {point}")
    return Vector(projected.pixel)


def seen(view, point):
    return view.project(point).status == "in_frame"


def rig_at(scene, graph):
    return scene.objects["Armature"].evaluated_get(graph)


def head(rig, index):
    return rig.matrix_world @ rig.pose.bones[f"bone_{index}"].head


def motion_rows(scene):
    graph = seek(scene, PLANT)
    fixed_view = View.from_object(scene.camera, graph, FILM)
    graph = seek(scene, CUT)
    contact_view = View.from_object(scene.camera, graph, FILM)
    result = {}
    for frame in range(START, 216):
        graph = seek(scene, frame)
        rig = rig_at(scene, graph)
        actual = View.from_object(scene.camera, graph, FILM)
        pelvis, chest, shoulder, elbow, wrist = (head(rig, n) for n in (0, 3, 7, 8, 9))
        cabinet = scene.objects["CRT cabinet"].evaluated_get(graph).matrix_world.translation
        cap = cap_location(scene, graph)
        root_marker = pelvis.copy()
        root_marker.z = .95
        fixed_cabinet = px(fixed_view, cabinet)
        actual_cabinet = px(actual, cabinet)
        try:
            wrist_contact = px(contact_view, wrist) - px(contact_view, cap)
        except ValueError:
            wrist_contact = None
        result[str(frame)] = {
            "root_fixed_px": list(px(fixed_view, root_marker) - fixed_cabinet),
            "root_world_xy_m": list(pelvis.xy),
            "chest_fixed_px": list(px(fixed_view, chest) - fixed_cabinet),
            "chest_crop_px": list(px(actual, chest)),
            "chest_to_set_crop_px": list(px(actual, chest) - actual_cabinet),
            "shoulder_crop_px": list(px(actual, shoulder)),
            "shoulder_to_chest_crop_px": list(px(actual, shoulder) - px(actual, chest)),
            "elbow_crop_px": list(px(actual, elbow)),
            "wrist_crop_px": list(px(actual, wrist)),
            "wrist_to_play_crop_px": list(px(actual, wrist) - px(actual, cap)),
            "wrist_to_play_contact_view_px": list(wrist_contact) if wrist_contact is not None else None,
            "wrist_to_shoulder_height_mm": (wrist.z - shoulder.z)*1000,
            "in_crop": {name: seen(actual, point) for name, point in
                        (("chest", chest), ("shoulder", shoulder), ("elbow", elbow), ("wrist", wrist))},
        }
    return result


def protected(scene):
    digest = hashlib.sha256()
    for step in (*range(4, START*4 + 1), *range(END*4, 288*4 + 1)):
        if step % 128 == 0:
            checkpoint()
        graph = seek(scene, step/4)
        rig = rig_at(scene, graph)
        camera = scene.camera.evaluated_get(graph)
        matrices = [rig.matrix_world @ bone.matrix for bone in rig.pose.bones]
        matrices.extend(scene.objects[name].evaluated_get(graph).matrix_world for name in (
            "PLAY Button", "CRT Screen", "Right antenna | rounded star", "Left antenna | rounded star"))
        matrices.append(camera.matrix_world)
        for matrix in matrices:
            digest.update(struct.pack("<16f", *(x for row in matrix for x in row)))
        data = camera.data
        digest.update(struct.pack("<5f", data.lens, data.shift_x, data.shift_y,
                                  data.dof.focus_distance, data.dof.aperture_fstop))
    return digest.hexdigest()


def soles(scene):
    sampler = SoleSampler(scene.objects["GemDroid Studio"])
    rows = {}
    for step in range(START*8, END*8 + 1):
        if step % 128 == 0:
            checkpoint()
        rows[str(step)] = sampler.sample(seek(scene, step/8))
    return rows


def sole_gate(baseline, candidate):
    max_drift, max_floor = 0., 0.
    for step, pair in candidate.items():
        for side, current in pair.items():
            inherited = baseline[step][side]
            drift = math.dist((*current["xy_m"], current["z_m"]), (*inherited["xy_m"], inherited["z_m"]))
            max_drift = max(max_drift, 1000*drift)
            max_floor = max(max_floor, -1000*current["z_m"])
    before, landed = (1000*candidate[str(frame*8)]["left"]["z_m"] for frame in (PLANT-1, PLANT))
    if max_drift > .05 or max_floor > .50 or before <= .5 or abs(landed) > .5:
        raise ValueError(f"Foley or retained sole geometry changed: {max_drift}, {max_floor}, {before}, {landed}")
    return {"sole_delta_to_u6_mm": max_drift, "floor_penetration_mm": max_floor,
            "preceding_sole_z_mm": before, "plant_sole_z_mm": landed,
            "sample_count": len(candidate), "final_left_footfall": PLANT}


def picture_regressions(scene):
    limits = read(U3 / "evidence" / "check-positive.json")["thresholds"]
    arm = ArmWitness(scene)
    first, max_hold, near_blur, cap_blur = None, 0., 0., 0.
    pair_count, clearance = 0, math.inf
    origin = Vector(capture(scene, 1)["world_from_bone"]["bone_0"][3:12:4])
    for frame in range(START, CUT):
        if frame % 16 == 0:
            checkpoint()
        facts = capture(scene, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(graph)
        dof = camera.data.dof
        view = View.from_object(scene.camera, graph, FILM)
        entry = sample(scene, graph, view, facts, dof.focus_distance, dof.aperture_fstop, origin, with_near=False)
        pair_count += all(row["visible_px2"] >= limits["minimum_joint_eye_area_px2"]["Approach"]
                          for row in entry["eyes"].values())
        near = entry["nearer_eye"]
        if frame <= 190:
            near_blur = max(near_blur, entry["blur_eye_px"][near])
            if entry["eyes"][near]["center_first_hit"] != facts["eyes"][near]["mesh"]:
                raise ValueError(f"near eye occlusion at {frame}")
        if frame >= 197:
            cap_blur = max(cap_blur, entry["blur_play_px"])
            if cast(scene, graph, view, entry["play_px"])[0] not in ("PLAY Button", "PLAY triangle"):
                raise ValueError(f"lost late PLAY visibility at {frame}")
        aim = max(eye["aim_error_deg"] for eye in facts["eyes"].values())
        if EYE_CUE <= frame <= HOLD[1] and aim < HOLD_ERROR and first is None:
            first = frame
        if HOLD[0] <= frame <= HOLD[1]:
            max_hold = max(max_hold, aim)
        if START < frame < END:
            sides = arm.sample(graph, rig_at(scene, graph))
            clearance = min(clearance, *(v["lower_bound_mm"] for v in sides.values()))
    incumbent = read(U6 / "evidence" / "scene-check.json")["regressions"]
    if (first != incumbent["first_play_acquisition_frame"] or max_hold >= HOLD_ERROR or clearance <= 50
            or near_blur > limits["maximum_pre_transfer_near_coc_px"]
            or cap_blur > limits["maximum_post_transfer_play_coc_px"]
            or pair_count / (CUT-START) < limits["minimum_joint_eye_frame_share"]):
        raise ValueError(f"face, focus, gaze or eye coverage regression: {first}, {max_hold}, "
                         f"{clearance}, {near_blur}, {cap_blur}, {pair_count}")
    return {"first_play_acquisition_frame": first, "max_gaze_hold_error_deg": max_hold,
            "max_near_eye_blur_px": near_blur, "max_post_transfer_play_blur_px": cap_blur,
            "joint_eye_frames": [pair_count, CUT-START], "min_visor_arm_clearance_mm": clearance}


def contact_gate(scene, baseline, cuts):
    continuity = u5_scene.continuity()
    if continuity["failures"] or continuity["derived"] != cuts["derived"]:
        raise ValueError(f"U4 cut predicates changed: {continuity['failures']}")
    for frame in range(START+1, END):
        graph = seek(scene, frame)
        current = u5_scene.geometry_gate.fingerprint(scene, graph)
        before = baseline["locked"][str(frame)]
        if len(current) != len(before):
            raise ValueError("the U5 fingerprint channel layout changed")
        rig = scene.objects["Armature"]
        finish = len(current) - 20*sum(obj.type == "LIGHT" for obj in scene.objects)
        begin = finish - 16*sum(bone.name not in u5_scene.contact.ARM for bone in rig.pose.bones)
        baseline["locked"][str(frame)] = before[:begin] + current[begin:finish] + before[finish:]
    baseline["locals"] = read(U5 / "evidence" / "reference.json")["locals"]
    result = u5_scene.record(scene, "polish", baseline)
    if result["failures"]:
        raise ValueError(f"U5 contact, ignition or overlap changed: {result['failures']}")
    evidence = summarize(result)
    evidence["pad_path"] = [{key: row[key] for key in ("frame", "first_feature", "gap_mm", "pad_tangent_mm")}
                            for row in result["samples"]]
    return {"cut_predicates": continuity["derived"], "wrist_motion_px": continuity["wrist_motion_px"],
            "contact": evidence}


def main():
    cuts = verify_inherited()
    build = read(EVIDENCE / "build.json")
    scene = reopen(BASE)
    reference = u5_scene.geometry_gate.reference(scene)
    baseline_bones = protected(scene)
    baseline_soles = soles(scene)
    incumbent = motion_rows(scene)
    contrasts = {}
    for name in CONTROLS:
        path = RUNTIME / f"{name}.blend"
        if sha(path) != build["scenes"][name]["sha256"]:
            raise ValueError(f"{name} control scene hash mismatch")
        scene = reopen(path)
        if protected(scene) != baseline_bones:
            raise ValueError(f"{name} altered a protected pose")
        contrasts[name] = motion_rows(scene)
    policy = calibrate(incumbent, contrasts)
    write(EVIDENCE / "timing-calibration.json", policy)
    if sha(TAKE) != build["scenes"]["candidate"]["sha256"]:
        raise ValueError("candidate scene hash mismatch")
    scene = reopen(TAKE)
    if protected(scene) != baseline_bones:
        raise ValueError("candidate altered a protected pose")
    candidate = motion_rows(scene)
    rejects = {name: failures(rows, policy) for name, rows in contrasts.items()}
    violations = delivery_failures(candidate, policy)
    write(EVIDENCE / "timing.json", {"incumbent": incumbent, "controls": contrasts,
          "candidate": candidate, "candidate_score": score(candidate) | reach_order(candidate, policy["wrist_lift_height_mm"]), "control_failures": rejects, "candidate_failures": violations})
    if violations or rejects != {"coast": ["root_coast_stop"], "early-wrist": ["wrist_before_weight"]}:
        raise ValueError(f"timing discriminant failed: candidate {violations}, contrasts {rejects}")
    support = sole_gate(baseline_soles, soles(scene))
    face = picture_regressions(scene)
    contact = contact_gate(scene, reference, cuts)
    write(EVIDENCE / "scene-check.json", {"rc": 0, "source_sha256": sha(BASE), "candidate_sha256": sha(TAKE),
          "timing_calibration_sha256": sha(EVIDENCE / "timing-calibration.json"),
          "timing_witness_sha256": sha(EVIDENCE / "timing.json"),
          "protected_pose_sha256": baseline_bones, "support": support, "face": face, **contact})
    print("Scene timing, footfall, face, gaze, cut direction and contact replay passed.", flush=True)


if __name__ == "__main__":
    main()
