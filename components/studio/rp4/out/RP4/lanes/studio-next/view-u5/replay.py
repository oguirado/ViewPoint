"""Freshly reopen every checkpoint and run named Blender geometry contrasts."""
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
from mathutils import Vector

import contact
from geometry_gate import COLLAR, evaluate, hand_sample, distal_indices
from inputs import EVIDENCE, ROOT, STAGES, read, sha, verify_u4, write
import overlap
from scene import FILM, View, antenna_pass, antenna_summary, continuity, geometry_gate, record


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    return bpy.context.scene


def world_offset(scene, obj, time, world):
    graph = contact.seek(scene, time)
    parent = obj.parent.evaluated_get(graph)
    bone = parent.pose.bones["bone_9"]
    deform = parent.matrix_world @ bone.matrix @ bone.bone.matrix_local.inverted()
    to_world = (deform @ obj.matrix_parent_inverse).to_3x3()
    return to_world.inverted() @ Vector(world)


def timed_offsets(scene, offsets):
    hand = scene.objects[contact.HAND]
    for time, displacement in offsets:
        hand.delta_location = world_offset(scene, hand, time, displacement)
        hand.keyframe_insert(data_path="delta_location", frame=time)
    curves = hand.animation_data.action.fcurves
    for curve in curves:
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
        curve.update()
    return curves


def tunnel(scene, reference):
    # The only keyed poses are unchanged. Free Bezier handles create a hidden
    # excursion between the two keyed poses.
    first, last = 224, 225
    hand = scene.objects[contact.HAND]
    curves = timed_offsets(scene, ((first, (0, 0, 0)), (last, (0, 0, 0))))
    offset = world_offset(scene, hand, first, (0, .057, 0))
    for curve in curves:
        a, b = curve.keyframe_points
        a.interpolation = "BEZIER"
        a.handle_right_type = b.handle_left_type = "FREE"
        a.handle_right = (first+1/3, offset[curve.array_index])
        b.handle_left = (last-1/3, offset[curve.array_index])
        curve.update()
    result = evaluate(scene, reference, list(range(first*8, last*8+1)), protected=False)
    keyed = [row for row in result["samples"] if float(row["frame"]).is_integer()]
    witness = [row for row in result["samples"] if contact.CAP in row["bvh_intersections"]
               and not float(row["frame"]).is_integer()]
    clear = all(row["first_feature"] == contact.CAP
                and 0 <= row["gap_mm"] <= 1.35 and not row["bvh_intersections"] for row in keyed)
    result["observed_rejection"] = (clear and bool(witness)
                                    and "between_keys_penetration" in result["failures"])
    return result


def bezel(scene, reference):
    # Move the planted pad from the cap onto the exposed collar at the left.
    frame = 220
    graph = contact.seek(scene, frame)
    sample = hand_sample(scene, graph, distal_indices(scene))
    amount = (.065 - sample["tip_mm"][0]/1000, .1526 - sample["tip_mm"][1]/1000, -.030)
    timed_offsets(scene, ((frame, amount),))
    result = evaluate(scene, reference, [frame*8], protected=False)
    row = result["samples"][0]
    result["observed_rejection"] = (row["first_feature"] == COLLAR
                                    and "wrong_contact_feature" in result["failures"]
                                    and abs(row["gap_mm"]) < 1.5)
    return result


def slide(scene, reference):
    # Keep the cap-contact normals and the overlap pass while drifting the pad.
    timed_offsets(scene, ((215, (0, 0, 0)), (221, (-.012, 0, 0)), (228, (0, 0, 0))))
    result = evaluate(scene, reference, list(range(215*8, 228*8+1)), protected=False)
    motion = antenna_summary(geometry_gate.antenna_metrics(scene, View, FILM))
    result["antenna_pass"] = antenna_pass(motion)
    result["observed_rejection"] = result["failures"] == ["tangential_slip"] and result["antenna_pass"]
    return result


def rigid(scene, reference):
    overlap.rigid_control(scene)
    result = record(scene, "polish", reference)
    result["observed_rejection"] = result["failures"] == ["rigid_or_unsettled_antenna"]
    result.pop("samples")
    return result


def summarize(row):
    rows = row["samples"]
    plant = [v for v in rows if "slip_mm" in v and v["gap_mm"] is not None]
    return {"failures": row["failures"], "sample_count": len(rows),
            "fractional_samples": sum(not float(v["frame"]).is_integer() for v in rows),
            "gap_mm_range": [min(v["gap_mm"] for v in plant), max(v["gap_mm"] for v in plant)],
            "slip_mm_max": max(v["slip_mm"] for v in plant),
            "triangle_overlap_pairs": sum(sum(v["bvh_intersections"].values()) for v in rows),
            **{name: row[name] for name in ("joint_max_rotation_delta_deg", "joint_max_local_translation_delta_mm",
                                            "ignition", "plant_integer_frames", "locked_max_delta", "markers")},
            **({"antenna": row["antenna"]} if "antenna" in row else {})}


def main():
    mode, = sys.argv[sys.argv.index("--") + 1:]
    verify_u4()
    reference = read(EVIDENCE / "reference.json")
    if mode == "positive":
        stages = []
        for stage in STAGES:
            original = read(EVIDENCE / f"{stage}.json")
            checkpoint = original["checkpoint"]
            path = ROOT / checkpoint["path"]
            if sha(path) != checkpoint["sha256"]:
                raise ValueError(f"{stage} checkpoint digest mismatch")
            row = record(open_scene(path), stage, reference)
            rollup = summarize(row)
            if rollup != summarize(original) or row["failures"]:
                write(EVIDENCE / f"{stage}-replay-failed.json", row)
                raise ValueError(f"{stage} did not replay.")
            stages.append({"stage": stage, "checkpoint": checkpoint, **rollup})
        cut = continuity()
        write(EVIDENCE / "continuity.json", cut)
        if cut["failures"]:
            raise ValueError(f"U4 continuity failed: {cut['failures']}")
        write(EVIDENCE / "positive-scene.json", {"stages": stages,
              "reference_sha256": sha(EVIDENCE / "reference.json"),
              "continuity_sha256": sha(EVIDENCE / "continuity.json"), "rc": 0})
    elif mode == "negative":
        cases = {}
        for name, fn in (("bezel_instead_of_cap", bezel), ("between_key_tunnel", tunnel),
                         ("sliding_polish", slide), ("rigid_antenna", rigid)):
            scene = open_scene(ROOT / "take.blend")
            cases[name] = fn(scene, reference)
        bad = [name for name, row in cases.items() if not row["observed_rejection"]]
        write(EVIDENCE / "negative-scene.json", {"cases": cases, "missing_rejections": bad,
              "checkpoint_sha256": sha(ROOT / "take.blend"),
              "reference_sha256": sha(EVIDENCE / "reference.json"), "rc": 2 if bad else 1})
        if bad:
            raise ValueError(f"negative controls did not discriminate: {bad}")
    else:
        raise ValueError(f"unknown replay mode: {mode}")


if __name__ == "__main__":
    main()
