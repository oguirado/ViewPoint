"""Measure the local UAL asset and transfer its walk offsets through rest space."""
import bpy
import numpy as np
from mathutils import Quaternion, Vector

from assets import action_digest
from common import ARCHIVE, BASE, GLB, ROOT, RUNTIME, SOURCE_ACTION, EVIDENCE, read, sha, write

from bones import CHAINS, MAP


def rest_map(source, target):
    rows, basis = {}, {}
    axes = tuple(Vector(axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    for src, dst in MAP.items():
        a, b = source.data.bones[src], target.data.bones[dst]
        qa, qb = a.matrix_local.to_quaternion(), b.matrix_local.to_quaternion()
        bridge = qb.inverted() @ qa
        error = max(((qb @ bridge @ axis) - (qa @ axis)).length for axis in axes)
        previous = MAP.get(a.parent.name) if a.parent else None
        if error > 1e-5 or a.length <= 0 or b.length <= 0:
            raise ValueError(f"unverified rest basis or segment length for {src}")
        if previous and (not b.parent or b.parent.name != previous):
            raise ValueError(f"binding hierarchy mismatch for {src}")
        source_length = (source.matrix_world.to_3x3() @ (a.tail_local - a.head_local)).length
        target_length = (target.matrix_world.to_3x3() @ (b.tail_local - b.head_local)).length
        basis[dst] = bridge
        rows[src] = {"target": dst, "source_parent": a.parent.name if a.parent else None,
                     "target_parent": b.parent.name if b.parent else None,
                     "source_rest": [list(r) for r in a.matrix_local], "target_rest": [list(r) for r in b.matrix_local],
                     "source_axis_to_target_quaternion_wxyz": list(bridge),
                     "source_length_m": source_length, "target_length_m": target_length,
                     "length_ratio": target_length / source_length, "axis_round_trip_error": error}
    return rows, basis


def load_reference(scene):
    target = scene.objects["Armature"]
    objects, actions = set(bpy.data.objects), set(bpy.data.actions)
    result = bpy.ops.import_scene.gltf(filepath=str(GLB))
    if "FINISHED" not in result:
        raise ValueError("UAL import did not complete")
    source, = [obj for obj in set(bpy.data.objects) - objects if obj.type == "ARMATURE"]
    action, = [a for a in set(bpy.data.actions) - actions if a.name.startswith(SOURCE_ACTION + "_")]
    source.animation_data.use_nla = False
    source.animation_data.action = action
    mapping, basis = rest_map(source, target)
    witness = EVIDENCE / "rest-map.json"
    rest = read(witness)
    discrepancy = max(float(np.max(np.abs(np.asarray(row[matrix]) - rest["bindings"][name][matrix])))
                      for name, row in mapping.items() for matrix in ("source_rest", "target_rest"))
    if rest["action_sha256"] != action_digest() or discrepancy > 1e-5:
        raise ValueError(f"Blender rest matrices did not replay the verified binding: {discrepancy}")
    first, last = map(float, action.frame_range)
    if first != 0 or last < 16:
        raise ValueError(f"unexpected walk cycle interval {action.frame_range}")
    count = int((last - first) * 4)
    rotations = {dst: [] for dst in MAP.values()}
    controls = {side: [] for side in CHAINS}
    for i in range(count):
        scene.frame_set(i // 4, subframe=(i % 4) / 4)
        bones = source.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
        for src, dst in MAP.items():
            rotations[dst].append(bones[src].rotation_quaternion.copy())
        for side, (suffix, _, _) in CHAINS.items():
            heel, ball = (bones[f"{part}_{suffix}"].head.copy() for part in ("foot", "ball"))
            controls[side].append((heel - bones["pelvis"].head, min(heel.z, ball.z)))
    landing = {}
    for side, samples in controls.items():
        ground = np.quantile([height for _, height in samples], .43)
        # Native model faces -Y. Select the leading position among low samples.
        landing[side] = min((i for i, (_, height) in enumerate(samples) if height <= ground),
                            key=lambda i: samples[i][0].y)
    native = rest["native_walk_cycle"]
    for side, index in landing.items():
        expected = native["feet"][side]["landing_quarter_frame"]
        delta = min((expected-index) % count, (index-expected) % count)
        if delta > 2:
            raise ValueError(f"{side}: imported landing disagrees with native source by {delta/4} frames")
    separation = (landing["left"] - landing["right"]) % count
    if not .30 <= separation / count <= .70:
        raise ValueError(f"walk contacts are not alternating: {landing} of {count}")
    retargeted = {}
    for name, frames in rotations.items():
        mean = np.array([list(r if r.dot(frames[0]) >= 0 else -r) for r in frames]).mean(axis=0)
        neutral = Quaternion(mean).normalized()
        bridge = basis[name]
        retargeted[name] = [bridge @ (neutral.inverted() @ r) @ bridge.inverted() for r in frames]
    write(ROOT / "BONEMAP.json", {
        **rest, "binding_status": "FACTORY_REPLAYED", "rest_map_sha256": sha(witness),
        "factory_rest_matrix_max_error": discrepancy,
        "archive": str(ARCHIVE), "archive_sha256": sha(ARCHIVE),
        "member": str(GLB.relative_to(RUNTIME / "assets")), "member_sha256": sha(GLB),
        "action_name": SOURCE_ACTION, "blender_action": action.name, "action_sha256": action_digest(),
        "action_hash_basis": "canonical GLB action and referenced sampler accessor data",
        "source_frame_interval": [first, last], "source_quarter_frame_landing": landing,
        "target_scene_sha256": sha(BASE), "source_armature": source.name, "target_armature": target.name,
        "bindings": mapping, "mapped_segments": len(mapping),
        "unmapped_target_channels": "oculars and U5 antenna overlap retained",
        "translation_fit": "U5 route and landing coordinates, UAL swing curvature scaled by leg length ratio",
        "source_foot_proof": {side: {"landing_source_frame": landing[side]/4,
                                    "height_range_m": [min(h for _, h in samples), max(h for _, h in samples)]}
                              for side, samples in controls.items()},
        "mediapipe_pose_reference": "AUSENTE",
    })
    return retargeted, controls, landing, count, mapping
