"""Headless import, contact and clay-prefix contrasts against pinned lane inputs."""
import hashlib
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retarget import (FRAMES, PRESS, Interaction, append, assembly_structure, attach_actor, load_builder, require)
from perf_paths import LAYOUT, OUTPUT, ROOT, digest, layout_config, read


def snapshot(path, mode):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    scene = bpy.context.scene
    require(scene["curve_stage"] == mode, "clay_prefix_wrong_scene")
    objects = sorted(scene.objects, key=lambda obj: obj.name)
    require(scene.camera.name == "CAM_M" and scene.render.resolution_x == 640
            and scene.render.resolution_y == 360, "clay_prefix_camera_or_resolution")
    screen = scene.objects["CRT Screen"].active_material.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    topology = [(obj.name, obj.type, obj.hide_render, obj.data.name if obj.data else None,
                 [slot.material.name if slot.material else None for slot in obj.material_slots]) for obj in objects]
    values = [topology, list(scene.world.color), scene.camera.data.lens, scene.view_settings.view_transform]
    for frame in range(1, 175):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        values.append([screen.default_value, [[round(value, 7) for row in obj.evaluated_get(deps).matrix_world for value in row]
                                              for obj in objects]])
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def clay_prefix():
    clay = ROOT / "layout-replay"
    tech = read(clay / "technical.json")
    paths = {"final": clay/"take.blend", "miss": clay/"miss.blend"}
    pins = {mode: digest(path) for mode, path in paths.items()}
    require(all(tech["artifacts"][paths[mode].name] == sha for mode, sha in pins.items()), "clay_scene_digest_mismatch")
    measured = {mode: snapshot(path, mode) for mode, path in paths.items()}
    require(measured["final"] == measured["miss"], "clay_prefix_evaluated_poses_differ")
    return {"frames": [1, 174], "scene_sha256": pins, "evaluated_states_sha256": measured["final"]}


def observe_rejection(action, reason):
    try:
        action()
    except RuntimeError as error:
        require(str(error) == reason, f"unexpected_fixture_rejection: {error}")
        return reason
    raise RuntimeError(f"fixture_accepted: {reason}")


def joint_fixture(scene):
    joint = ROOT.parent/"joint-prototype"
    asset, meta = joint/"GemDroid-template.blend", joint/"ASSEMBLY.json"
    sha = digest(asset)
    files = {row["path"]: row["sha256"] for row in read(joint/"MANIFEST.json")["files"]}
    require(files[asset.name] == sha and files[meta.name] == digest(meta), "prototype_fixture_pin_mismatch")
    with bpy.data.libraries.load(str(asset)) as (source, target):
        require("Armature" in source.objects, "fixture_armature_ausente")
    # Library inspection gives the producer's armature name. Read the bone roster from the
    # producer's rig datablock before exercising the actual attach path in a fresh scene.
    rig = append(asset, "objects", "Armature")
    bones = {bone.name: None for bone in rig.pose.bones}
    bpy.data.objects.remove(rig, do_unlink=True)
    proof = {"assembly": str(asset), "assembly_metadata": str(meta), "assembly_sha256": sha,
             "triangles": read(joint/"evidence/audit-positive.json")["asset_triangles"]}
    collection, rig, metadata, structure = attach_actor(scene, proof, {"armature": "Armature", "bones": bones})
    helper = next(obj for obj in collection.all_objects if obj.name.startswith("Motion | bone_"))
    check = lambda: assembly_structure(collection, rig, metadata)
    constraint = helper.constraints[0]
    target = constraint.target
    constraint.target = None
    rejected_target = observe_rejection(check, "unexpected_assembly_follow_target")
    constraint.target = target
    helper.parent = rig
    rejected_parent = observe_rejection(check, "unexpected_assembly_follow_helper")
    helper.parent = None
    require(check() == structure, "fixture_restore_failed")
    return {"assembly_sha256": sha, "metadata_sha256": digest(meta), **structure,
            "observed": [rejected_target, rejected_parent], "qualification": "AUSENTE"}


def contact_fixture(builder, meta, lateral):
    scene = builder.build_scene()
    scene.camera = append(LAYOUT/"layout_pkg.blend", "objects", "CAM_M")
    scene.collection.objects.link(scene.camera)
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    bpy.ops.mesh.primitive_cube_add(size=.035)
    glove = bpy.context.object
    rest = Vector(meta["button"]["rest_contact_world_m"])
    axis = Vector(meta["button"]["axis_world"])
    for frame in FRAMES:
        if frame in PRESS:
            depth = min(1, (frame-191)/4, (204-frame)/4)*meta["button"]["travel_m"]
        else:
            depth = -.035
        glove.location = rest+axis*(depth-.0175)+Vector((lateral, 0, 0))
        glove.keyframe_insert("location", frame=frame)
    interaction = Interaction(scene, builder, meta, glove, axis*.0175)
    interaction.bake()
    evidence = interaction.readback()
    interaction.check_physical(evidence, "miss" if lateral else "final")
    if not lateral:
        interaction.check_visibility(evidence)
        evidence["covered_control"] = interaction.covered_cap_control()
    return evidence


def main():
    mode, = sys.argv[sys.argv.index("--")+1:]
    if mode == "prefix":
        result = clay_prefix()
    elif mode == "fixture":
        layout, _ = layout_config()
        source = layout["production_set"]
        stage = ROOT.parent/"layout"
        script, meta = (stage/source["source_script"], stage/source["source_metadata"])
        require(digest(script) == source["source_script_sha256"] and digest(meta) == source["source_metadata_sha256"],
                "fixture_set_pin_mismatch")
        builder = load_builder(script)
        prototype = joint_fixture(builder.build_scene())
        result = {"prototype_import": prototype, "centred_glove": contact_fixture(builder, read(meta), 0),
                  "displaced_glove": contact_fixture(builder, read(meta), .155)}
    else:
        raise RuntimeError("unknown_fixture")
    (OUTPUT/"evidence"/f"{mode}.json").write_text(json.dumps({"status": "PASS", **result}, indent=2, sort_keys=True)+"\n")


main()
