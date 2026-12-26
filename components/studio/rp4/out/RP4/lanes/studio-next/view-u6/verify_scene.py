"""Reopen the authored scenes and replay support, hero-view, and inherited contracts."""
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import APPROACH, BASE, BEATS, END, EVIDENCE, ROOT, RUNTIME, SOUND, START, STOP, TAKE, U1B, U2, U3, U5, WINDOWS, read, sha, verify_inherited, write
from retarget import CHAINS
from stride import SoleSampler, checkpoint, reopen, seek

for directory in (U1B, U2, U3, U5):
    sys.path.insert(0, str(directory))
from face_axis import ArmWitness
from rig_contract import EYE_CUE, HOLD, HOLD_ERROR
from scene_adapter import capture
from shot_geometry import FILM, View, cast, sample
import scene as u5_scene
from replay import summarize

THRESHOLDS = read(U3 / "evidence" / "check-positive.json")["thresholds"]
CUES = read(SOUND / "CUES.json")["foot_contacts"]
TRACE = read(SOUND / "evidence" / "sole-trace.json")["frames"]
METRICS = ("chest_load_px", "shoulder_roll_px", "free_arm_answer_px")


def world(scene, graph, name):
    rig = scene.objects["Armature"].evaluated_get(graph)
    return rig.matrix_world @ rig.pose.bones[name].head


def project(view, point):
    projected = view.project(point)
    if projected.pixel is None or projected.depth_m <= 0:
        raise ValueError(f"unprojectable hero landmark: {point}")
    return Vector(projected.pixel)


def hero(scene):
    result = []
    for frame, (_, side) in zip(BEATS, WINDOWS, strict=True):
        graph = seek(scene, frame)
        view = View.from_object(scene.camera, graph, FILM)
        pelvis = world(scene, graph, "bone_0")
        chest = world(scene, graph, "bone_3")
        pivot = Vector((pelvis.x, pelvis.y, chest.z))
        sign = 1 if side == "left" else -1
        lateral = (project(view, pivot + Vector((0, .1*sign, 0))) - project(view, pivot)).normalized()
        shoulders, elbows = {}, {}
        for arm_side, (_, arm, _) in CHAINS.items():
            shoulders[arm_side] = project(view, world(scene, graph, f"bone_{arm[1]}"))
            elbows[arm_side] = project(view, world(scene, graph, f"bone_{arm[2]}"))
        free = "left" if side == "right" else "right"
        load = (project(view, chest) - project(view, pivot)).dot(lateral)
        answer = (elbows[side].y - shoulders[side].y) - (elbows[free].y - shoulders[free].y)
        result.append({"frame": frame, "support": side, "chest_load_px": load,
                       "shoulder_roll_px": shoulders[side].y - shoulders[free].y,
                       "free_arm_answer_px": answer,
                       "landmarks_px": {"chest": list(project(view, chest)),
                                        "left_shoulder": list(shoulders["left"]),
                                        "right_shoulder": list(shoulders["right"]),
                                        "left_elbow": list(elbows["left"]),
                                        "right_elbow": list(elbows["right"])}})
    return result


def support(scene):
    sampler = SoleSampler(scene.objects["GemDroid Studio"])
    rows = {}
    ranges = []
    for cue in CUES:
        first, side = cue["frame"], cue["foot"]
        following = next((row for row in CUES if row["foot"] == side and row["frame"] > first), None)
        last = min(APPROACH[1], following["swing_start"] - 1) if following else APPROACH[1]
        ranges.append((side, first, last))
    for step in range((CUES[0]["swing_start"] - 1)*8, (APPROACH[1]+1)*8 - 7):
        if step % 160 == 0:
            checkpoint()
        t = step/8
        graph = seek(scene, t)
        rows[t] = sampler.sample(graph)
    stands = []
    for side, first, last in ranges:
        anchor = np.array(rows[first][side]["xy_m"])
        samples = [(t, r[side]) for t, r in rows.items() if first <= t <= last]
        travel = [(t, 1000*np.linalg.norm(np.array(sole["xy_m"])-anchor)) for t, sole in samples]
        cue_error = 1000*np.linalg.norm(anchor - np.array(TRACE[first-1][side]["xy_m"]))
        t, peak = max(travel, key=lambda pair: pair[1])
        stands.append({"side": side, "touchdown_frame": first, "last_planted_frame": last,
                       "max_travel_mm": float(peak), "max_travel_frame": t,
                       "touchdown_route_error_mm": float(cue_error),
                       "touchdown_sole_z_mm": 1000*rows[first][side]["z_m"],
                       "prior_sole_z_mm": 1000*rows[first-1][side]["z_m"]})
    return {"stances": stands, "samples": len(rows),
            "floor_penetration_mm": max(0, -1000*min(r[s]["z_m"] for r in rows.values() for s in CHAINS)),
            "max_travel_mm": max(x["max_travel_mm"] for x in stands),
            "soles": rows}


def scores(rows):
    return {metric: float(np.mean([row[metric] for row in rows])) for metric in METRICS}


def thresholds(incumbent, frozen, stance, slide):
    a, b = scores(incumbent), scores(frozen)
    distance = slide["max_travel_mm"] - stance["max_travel_mm"]
    if distance <= 8:
        raise ValueError("the planted-sole calibration control has insufficient displacement")
    values = {name: max(a[name], b[name]) + max(1, .2*abs(a[name] - b[name])) for name in METRICS}
    return {"schema": "rp4.sn-view-u6.calibration/v1", "hero_min_px": values,
            "hero_incumbent": a, "hero_frozen_incumbent": b,
            "support_max_travel_mm": stance["max_travel_mm"] + min(2, distance/5),
            "max_floor_penetration_mm": stance["floor_penetration_mm"] + .75,
            "max_touchdown_route_error_mm": max(x["touchdown_route_error_mm"] for x in stance["stances"]) + .75,
            "incumbent_support_travel_mm": stance["max_travel_mm"],
            "sliding_control_travel_mm": slide["max_travel_mm"],
            "beats": list(BEATS), "method": "upper bounds from incumbent and frozen control plus measured separation",
            "source_scene_sha256": sha(BASE)}


def motion_failures(hero_rows, stance, policy, incumbent):
    failures = []
    if stance["max_travel_mm"] > policy["support_max_travel_mm"]:
        failures.append("support_slide")
    if stance["floor_penetration_mm"] > policy["max_floor_penetration_mm"]:
        failures.append("sole_floor_penetration")
    if any(max(abs(row["touchdown_sole_z_mm"]), row["touchdown_route_error_mm"])
           > policy["max_touchdown_route_error_mm"] or row["prior_sole_z_mm"] <= .5 for row in stance["stances"]):
        failures.append("foley_touchdown")
    values = scores(hero_rows)
    alternating = all(c["chest_load_px"] > b["chest_load_px"] for c, b in zip(hero_rows, incumbent, strict=True))
    if not alternating or any(values[m] < policy["hero_min_px"][m] for m in METRICS):
        failures.append("hero_view_motion")
    return failures


def protected(scene):
    """Fingerprint exact world poses on the unedited ranges, including subframes."""
    from hashlib import sha256
    import struct

    digest = sha256()
    for step in [*range(4, START*4 + 1), *range((END+1)*4, 288*4+1)]:
        graph = seek(scene, step/4)
        rig = scene.objects["Armature"].evaluated_get(graph)
        camera = scene.camera.evaluated_get(graph)
        matrices = [rig.matrix_world @ b.matrix for b in rig.pose.bones]
        matrices += [camera.matrix_world]
        for name in ("PLAY Button", "CRT Screen", "Right antenna | rounded star", "Left antenna | rounded star"):
            matrices.append(scene.objects[name].evaluated_get(graph).matrix_world)
        for matrix in matrices:
            digest.update(struct.pack("<16f", *(x for row in matrix for x in row)))
        data = camera.data
        digest.update(struct.pack("<5f", data.lens, data.shift_x, data.shift_y,
                                  data.dof.focus_distance, data.dof.aperture_fstop))
    return digest.hexdigest()


def inherited(scene):
    cuts = verify_inherited()
    result = u5_scene.continuity()
    if result["failures"] or result["derived"] != cuts["derived"]:
        raise ValueError(f"U4 predicates failed: {result['failures']}")
    reference = read(U5 / "evidence" / "reference.json")
    # U5 protect-list spans the complete edit. Authorize the new bone poses
    # only in the repeating stride, and replay every non-bone channel.
    for frame in range(START + 1, END):
        graph = seek(scene, frame)
        current = u5_scene.geometry_gate.fingerprint(scene, graph)
        before = reference["locked"][str(frame)]
        if len(current) != len(before):
            raise ValueError("the U5 fingerprint channel layout changed")
        rig = scene.objects["Armature"]
        end = len(current) - 20 * sum(obj.type == "LIGHT" for obj in scene.objects)
        begin = end - 16 * sum(b.name not in u5_scene.contact.ARM for b in rig.pose.bones)
        reference["locked"][str(frame)] = before[:begin] + current[begin:end] + before[end:]
    contact = summarize(u5_scene.record(scene, "polish", reference))
    if contact["failures"]:
        raise ValueError(f"U5 contact replay failed: {contact['failures']}")
    metrics = {}
    eye_pairs = {"Notice": [0, 0], "Approach": [0, 0]}
    max_blur, max_hold, max_late_play = 0., 0., 0.
    failures = []
    first_acquisition = None
    axis = Vector(capture(scene, 1)["world_from_bone"]["bone_0"][3:12:4])
    arm = ArmWitness(scene)
    clearance = math.inf
    for frame in range(1, 203):
        if frame % 16 == 0:
            checkpoint()
        facts = capture(scene, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(graph)
        view = View.from_object(scene.camera, graph, FILM)
        dof = camera.data.dof
        obs = sample(scene, graph, view, facts, dof.focus_distance, dof.aperture_fstop, axis, with_near=False)
        shot = "Notice" if frame < 55 else "Approach"
        min_area = THRESHOLDS["minimum_joint_eye_area_px2"][shot]
        eye_pairs[shot][0] += int(all(item["visible_px2"] >= min_area for item in obs["eyes"].values()))
        eye_pairs[shot][1] += 1
        near = obs["nearer_eye"]
        if frame <= 190:
            max_blur = max(max_blur, obs["blur_eye_px"][near])
            if obs["eyes"][near]["center_first_hit"] != facts["eyes"][near]["mesh"]:
                failures.append(f"near_eye_visibility:{frame}")
        if frame >= 197:
            max_late_play = max(max_late_play, obs["blur_play_px"])
            hit, _ = cast(scene, graph, view, obs["play_px"])
            if hit not in ("PLAY Button", "PLAY triangle"):
                failures.append(f"late_play_visibility:{frame}")
        err = max(eye["aim_error_deg"] for eye in facts["eyes"].values())
        if EYE_CUE <= frame <= HOLD[1] and err < HOLD_ERROR and first_acquisition is None:
            first_acquisition = frame
        if HOLD[0] <= frame <= HOLD[1]:
            max_hold = max(max_hold, err)
        if START < frame < END:
            sides = arm.sample(graph, scene.objects["Armature"].evaluated_get(graph))
            clearance = min(clearance, *(v["lower_bound_mm"] for v in sides.values()))
        if frame in BEATS:
            metrics[str(frame)] = {side: eye["visible_px2"] for side, eye in obs["eyes"].items()}
    if max_hold >= HOLD_ERROR or first_acquisition is None or clearance <= 50:
        failures.append("u1b_gaze_or_clearance")
    if max_blur > THRESHOLDS["maximum_pre_transfer_near_coc_px"] or max_late_play > THRESHOLDS["maximum_post_transfer_play_coc_px"]:
        failures.append("u3_focus_transfer")
    if any(n / d < THRESHOLDS["minimum_joint_eye_frame_share"] for n, d in eye_pairs.values()):
        failures.append("binocular_coverage")
    return {"failures": failures, "cut_predicates": result["derived"], "wrist_motion_px": result["wrist_motion_px"],
            "contact": contact, "eye_pair_frames": eye_pairs, "hero_eye_area_px2": metrics,
            "first_play_acquisition_frame": first_acquisition, "max_gaze_hold_error_deg": max_hold,
            "max_near_eye_blur_px": max_blur, "max_post_transfer_play_blur_px": max_late_play,
            "min_visor_arm_clearance_mm": clearance}


def compact(row):
    return {key: value for key, value in row.items() if key != "soles"}


def sole_difference(a, b):
    return max(math.dist((*sole["xy_m"], sole["z_m"]),
                         (*b[t][side]["xy_m"], b[t][side]["z_m"]))
               for t, row in a.items() for side, sole in row.items())


def main():
    incumbent = reopen(BASE)
    base_hero, base_support = hero(incumbent), support(incumbent)
    protected_base = protected(incumbent)
    frozen_incumbent = hero(reopen(RUNTIME / "frozen-incumbent.blend"))
    slide_scene = reopen(RUNTIME / "slide.blend")
    slide_hero, slide_support = hero(slide_scene), support(slide_scene)
    policy = thresholds(base_hero, frozen_incumbent, base_support, slide_support)
    write(EVIDENCE / "calibration.json", policy)
    scene = reopen(TAKE)
    candidate_hero, candidate_support = hero(scene), support(scene)
    failures = motion_failures(candidate_hero, candidate_support, policy, base_hero)
    protected_candidate = protected(scene)
    if protected_candidate != protected_base:
        failures.append("outside_stride_pose_changed")
    downstream = inherited(scene)
    failures.extend(downstream["failures"])
    frozen_scene = reopen(RUNTIME / "frozen.blend")
    frozen_hero, frozen_support = hero(frozen_scene), support(frozen_scene)
    slide = motion_failures(slide_hero, slide_support, policy, base_hero)
    frozen = motion_failures(frozen_hero, frozen_support, policy, base_hero)
    frozen_delta = sole_difference(candidate_support["soles"], frozen_support["soles"])
    stop = read(STOP / "evidence" / "stop_hit.json")
    stop_scene = sha(STOP / "take.blend")
    stop_gate = read(STOP / "evidence" / "technical.json")
    if stop["scene_sha256"] != stop_scene or stop_gate["status"] != "TECHNICAL_PASS":
        raise ValueError("the STOP keyed-motion reference lacks a passing binding")
    row = {
        "schema": "rp4.sn-view-u6.scene-check/v1", "candidate_sha256": sha(TAKE), "failures": failures,
        "protected_pose_sha256": protected_candidate, "protected_incumbent_pose_sha256": protected_base,
        "hero": {"incumbent": base_hero, "frozen_incumbent": frozen_incumbent, "candidate": candidate_hero,
                 "candidate_scores": scores(candidate_hero)},
        "support": {"incumbent": compact(base_support), "candidate": compact(candidate_support)},
        "controls": {
            "planted_sole_slide": {"failures": slide, "independent": slide_hero == candidate_hero,
                                   "hero": slide_hero, "support": compact(slide_support)},
            "frozen_upper_body": {"failures": frozen,
                                  "independent": frozen_delta <= 1e-6, "max_sole_delta_m": frozen_delta,
                                  "hero": frozen_hero, "support": compact(frozen_support)},
        },
        "regressions": downstream, "stop_reference": {"path": str(STOP / "take.blend"),
            "sha256": stop_scene, "witness_sha256": sha(STOP / "evidence" / "stop_hit.json"),
            "witness_frames": len(stop["frames"]), "role": stop["role"],
            "protected_settle": stop_gate["hit"]["stop"]["settle"]},
        "rc": 0,
    }
    write(EVIDENCE / "scene-check.json", row)
    if failures or slide != ["support_slide"] or frozen != ["hero_view_motion"] or any(
            not case["independent"] for case in row["controls"].values()):
        raise ValueError(f"walk gate: candidate={failures}; slide={slide}; frozen={frozen}")


if __name__ == "__main__":
    main()
