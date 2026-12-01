"""Blender entry point for a qualified Wave B winner replaying the clay take."""
import importlib.util
import json
import math
import os
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oracle import AUTHORED_STANCES, measure_sole, support_margin, world_mesh
from perf_paths import LAYOUT, OUTPUT, ROOT, digest, read
from qualified import CLAY_SCENES
from scope import available, night

FRAMES = range(1, 289)
PRESS = range(191, 205)
SETTLE = range(149, 167)
SIGHT_FRAMES = (190, 195, 204, 212)


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def load_builder(path):
    spec = importlib.util.spec_from_file_location("performance_e2e_set", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def append(path, kind, name):
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        require(name in getattr(source, kind), f"missing_{kind}: {name}")
        setattr(target, kind, [name])
    result, = getattr(target, kind)
    require(result is not None, f"failed_to_append: {name}")
    return result


def sampled_motion(mode, calibration, scene_sha):
    source = ROOT / "layout-replay" / CLAY_SCENES[mode]
    require(digest(source) == scene_sha, "frozen_motion_source_changed_after_admission")
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    require(digest(source) == scene_sha, "frozen_motion_source_changed_after_admission")
    scene = bpy.context.scene
    require(scene.camera.name == "CAM_M" and scene["curve_stage"] == mode, "wrong_frozen_motion_source")
    maps = {}
    for bone, mapping in calibration["bones"].items():
        driver = scene.objects[mapping["driver"]]
        transform = Matrix(mapping["driver_to_bone"])
        require(len(transform) == 4 and tuple(transform[3]) == (0,0,0,1) and
                all(abs(value-1) < 1e-5 for value in transform.to_scale()) and
                abs(transform.to_3x3().determinant()-1) < 1e-5, "retarget_requires_rigid_calibration")
        maps[bone] = driver, transform
    samples = {}
    fixed = scene.camera.matrix_world.copy()
    for frame in FRAMES:
        scene.frame_set(frame)
        samples[frame] = {name: obj.matrix_world @ offset for name, (obj, offset) in maps.items()}
    return samples, fixed


def assembly_structure(collection, rig, metadata):
    require(metadata["schema"] == "sn-b-joint.assembly.v1", "unexpected_assembly_schema")
    objects = {obj.name: obj for obj in collection.all_objects}
    meshes = [obj for obj in objects.values() if obj.type == "MESH"]
    require(meshes and all(type(obj.get("bone_id")) is int for obj in meshes), "unexpected_assembly_mesh_binding")
    bones = {bone.name for bone in rig.pose.bones}
    follows = {f"Motion | bone_{obj['bone_id']}": f"bone_{obj['bone_id']}" for obj in meshes}
    soles, suspension = metadata["soles"], metadata["sole_suspension"]
    require(set(soles) == set(suspension) == {"L", "R"} and
            len({entry["plate"] for entry in suspension.values()}) == 2 and
            len(set(soles.values())) == 2, "unexpected_assembly_suspension_roster")
    plates = {entry["plate"] for entry in suspension.values()}
    require(set(objects) == {obj.name for obj in meshes} | follows.keys() | plates |
            ({rig.name} if rig.name in objects else set()), "unexpected_assembly_objects")
    for name, bone in follows.items():
        helper = objects[name]
        require(helper.type == "EMPTY" and helper.parent is None and not helper.animation_data and
                len(helper.constraints) == 1, "unexpected_assembly_follow_helper")
        constraint = helper.constraints[0]
        require(bone in bones and constraint.type == "COPY_TRANSFORMS" and constraint.target == rig and
                constraint.subtarget == bone and constraint.target_space == constraint.owner_space == "WORLD" and
                constraint.mix_mode == "REPLACE" and constraint.influence == 1 and not constraint.mute,
                "unexpected_assembly_follow_target")
    sole_plates = {}
    for side, entry in suspension.items():
        plate, sole = objects[entry["plate"]], objects[soles[side]]
        require(plate.type == "EMPTY" and not plate.constraints and
                plate.parent == objects.get(f"Motion | bone_{entry['bone']}") and plate.parent is not None and
                sole.type == "MESH" and sole["bone_id"] == entry["bone"] and
                plate.get("translation_limit_mm") == 3.0 and plate.get("tilt_limit_deg") == 2.0,
                "unexpected_assembly_suspension_binding")
        sole_plates[sole.name] = plate
    for obj in meshes:
        require(obj.parent == sole_plates.get(obj.name, objects[f"Motion | bone_{obj['bone_id']}"]) and
                not obj.constraints and not obj.animation_data, "unexpected_assembly_mesh_parent")
    triangles = 0
    for obj in meshes:
        obj.data.calc_loop_triangles()
        triangles += len(obj.data.loop_triangles)
    return {"meshes": len(meshes), "follow_helpers": len(follows), "sole_plates": len(plates),
            "triangles": triangles}


def attach_actor(scene, proof, calibration):
    metadata = read(Path(proof["assembly_metadata"]))
    require(digest(Path(proof["assembly"])) == proof["assembly_sha256"], "assembly_changed_after_admission")
    collection = append(proof["assembly"], "collections", metadata["collection"])
    scene.collection.children.link(collection)
    rig = bpy.data.objects.get(calibration["armature"])
    require(rig is not None and rig.type == "ARMATURE" and rig.parent is None and
            set(calibration["bones"]) == {bone.name for bone in rig.pose.bones}, "retarget_bone_roster")
    require(not rig.constraints and all(not bone.constraints for bone in rig.pose.bones),
            "unexpected_assembly_constraints")
    report = assembly_structure(collection, rig, metadata)
    require(0 < report["triangles"] <= 32000, "qualified_mesh_over_triangle_limit")
    require(report["triangles"] == proof["triangles"], "qualified_triangle_attestation_mismatch")
    if rig.name not in scene.objects:
        scene.collection.objects.link(rig)
    rig.animation_data_clear()
    return collection, rig, metadata, report


def animate_actor(scene, rig, samples):
    def generation(bone):
        count = 0
        while bone.parent:
            count += 1
            bone = bone.parent
        return count

    bones = sorted(rig.pose.bones, key=generation)
    inverse = rig.matrix_world.inverted()
    for frame, targets in samples.items():
        scene.frame_set(frame)
        for bone in bones:
            bone.rotation_mode = "QUATERNION"
            previous = bone.rotation_quaternion.copy()
            bone.matrix = inverse @ targets[bone.name]
            if previous.dot(bone.rotation_quaternion) < 0:
                bone.rotation_quaternion = -bone.rotation_quaternion
            bpy.context.view_layer.update()
            for channel in ("location", "rotation_quaternion", "scale"):
                bone.keyframe_insert(channel, frame=frame)
        require(all((rig.matrix_world @ bone.head - targets[bone.name].translation).length < .001 for bone in bones),
                "retarget_pivot_error_over_1mm")
    for curve in rig.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"


def align_soles(scene, metadata):
    deps = bpy.context.evaluated_depsgraph_get()
    _, floor, _ = world_mesh(scene.objects["Floor"], deps)
    floor_z = max(vertex.z for vertex in floor)
    maxima = {}
    for side, entry in metadata["sole_suspension"].items():
        plate, sole = scene.objects[entry["plate"]], scene.objects[metadata["soles"][side]]
        plate.animation_data_clear()
        plate.rotation_mode = "QUATERNION"
        _, vertices, _ = world_mesh(sole, deps)
        sole_to_plate = plate.matrix_world.inverted()
        sole_z = min((sole_to_plate @ vertex).z for vertex in vertices)
        translation_limit = plate["translation_limit_mm"]/1000
        tilt_limit = math.radians(plate["tilt_limit_deg"])
        max_shift = max_tilt = 0.
        for frame in FRAMES:
            scene.frame_set(frame)
            matrix = plate.parent.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
            plate.location = (0, 0, 0)
            plate.rotation_quaternion = (1, 0, 0, 0)
            if any(lo <= frame <= hi for lo, hi in AUTHORED_STANCES[side]):
                forward = matrix.to_3x3() @ Vector((0, 1, 0))
                forward.z = 0
                require(forward.length > .001, "qualified_sole_forward_degenerate")
                forward.normalize()
                up = Vector((0, 0, 1))
                upright = Matrix((forward.cross(up).normalized(), forward, up)).transposed().to_quaternion()
                angle = matrix.to_quaternion().rotation_difference(upright)
                if angle.w < 0:
                    angle.negate()
                goal = matrix.inverted() @ Vector((matrix.translation.x, matrix.translation.y, floor_z-sole_z+.000008))
                max_shift = max(max_shift, goal.length)
                max_tilt = max(max_tilt, angle.angle)
                plate.location = goal if goal.length <= translation_limit else goal.normalized()*translation_limit
                if angle.angle > tilt_limit:
                    angle = Quaternion(angle.axis, tilt_limit)
                plate.rotation_quaternion = angle
            for channel in ("location", "rotation_quaternion"):
                plate.keyframe_insert(channel, frame=frame)
        for curve in plate.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
        maxima[side] = {"unbounded_shift_m": max_shift, "unbounded_tilt_deg": math.degrees(max_tilt),
                        "translation_limit_m": translation_limit, "tilt_limit_deg": plate["tilt_limit_deg"]}
    return maxima


class Interaction:
    """Use the evaluated glove surface to drive the cap and its latching switch."""

    def __init__(self, scene, builder, set_meta, glove, witness):
        self.scene, self.glove, self.witness = scene, glove, Vector(witness)
        button, screen = set_meta["button"], set_meta["screen"]
        self.button = scene.objects[button["object"]]
        self.emission = builder.emission_input(scene.objects[screen["object"]])
        self.axis = Vector(button["axis_world"])
        self.rest = Vector(button["rest_contact_world_m"])
        self.stroke = button["travel_m"]
        self.off, self.on = screen["off_emission_strength"], screen["on_emission_strength"]
        self.scene.frame_set(1)
        self.local_rest = self.button.location.copy()
        self.button.animation_data_clear()
        self.emission.id_data.animation_data_clear()
        self.emission.default_value = self.off
        self.local_axis = self.button.parent.matrix_world.to_3x3().inverted() @ self.axis
        self.across = self.axis.cross(Vector((0, 0, 1))).normalized()
        self.up = self.across.cross(self.axis).normalized()
        _, vertices, _ = world_mesh(self.button, bpy.context.evaluated_depsgraph_get())
        self.front = min((vertex-self.rest).dot(self.axis) for vertex in vertices)
        require(abs(self.front) < .001, "production_cap_rest_registration")
        self.radius = max(abs((vertex-self.rest).dot(self.across)) for vertex in vertices)

    def contact(self, deps):
        glove = self.glove.evaluated_get(deps)
        inverse = glove.matrix_world.inverted()
        tip = glove.matrix_world @ self.witness
        origin = self.rest + self.axis*(self.stroke+.005)
        hit, point, _, _ = glove.ray_cast(inverse @ origin, inverse.to_3x3() @ -self.axis,
                                         distance=self.stroke+.008, depsgraph=deps)
        if not hit:
            return False, 0., (tip-self.rest).length
        surface = glove.matrix_world @ point
        depth = (surface-self.rest).dot(self.axis)
        gap = (tip-surface).length
        touching = -.001 <= depth <= self.stroke+.001 and gap <= .001
        return touching, min(self.stroke, max(0., depth)) if touching else 0., gap if touching else (tip-self.rest).length

    def bake(self):
        states = []
        powered = False
        for frame in FRAMES:
            self.scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            touching, depth, _ = self.contact(deps)
            powered |= touching and depth >= self.stroke-.001
            states.append((depth, powered))
        for frame, (depth, powered) in zip(FRAMES, states):
            self.button.location = self.local_rest + self.local_axis*depth
            self.button.keyframe_insert("location", frame=frame)
            self.emission.default_value = self.on if powered else self.off
            self.emission.keyframe_insert("default_value", frame=frame)
        for owner, interpolation in ((self.button, "LINEAR"), (self.emission.id_data, "CONSTANT")):
            for curve in owner.animation_data.action.fcurves:
                for key in curve.keyframe_points:
                    key.interpolation = interpolation

    def cap_visibility(self, deps, depth):
        centre = self.rest + self.axis*depth
        camera = self.scene.camera
        eye = camera.matrix_world.translation
        visible = 0
        for index in range(8):
            angle = index*math.tau/8
            point = centre + .73*self.radius*(math.cos(angle)*self.across + math.sin(angle)*self.up)
            uv = world_to_camera_view(self.scene, camera, point)
            ray = point-eye
            hit, _, _, _, obj, _ = self.scene.ray_cast(deps, eye, ray.normalized(), distance=ray.length+.012)
            visible += bool(hit and obj == self.button and uv.z > 0 and 0 < uv.x < 1 and 0 < uv.y < 1)
        uv = world_to_camera_view(self.scene, camera, centre)
        return {"cap_travel_m": depth, "cap_visible_samples": visible, "cap_uv": list(uv[:2])}

    def readback(self):
        powered, touches, depths, gaps, events = [], [], [], [], {}
        for frame in FRAMES:
            self.scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            touching, expected, gap = self.contact(deps)
            _, vertices, _ = world_mesh(self.button, deps)
            depth = min((vertex-self.rest).dot(self.axis) for vertex in vertices) - self.front
            require(abs(depth-expected) < .0001, f"qualified_cap_not_driven_by_contact_at_{frame}")
            if touching:
                touches.append(frame)
            if self.emission.default_value > self.off+.01:
                powered.append(frame)
            if frame in (*SIGHT_FRAMES, 205):
                events[str(frame)] = self.cap_visibility(deps, depth)
            gaps.append(gap)
            depths.append(depth)
        a, b = (events[str(frame)]["cap_uv"] for frame in (190, 195))
        width, height = self.scene.render.resolution_x, self.scene.render.resolution_y
        travel_px = math.hypot((a[0]-b[0])*width, (a[1]-b[1])*height)
        return {"events": events, "contact_scene_frames": touches,
                "first_lit_scene_frame": powered[0] if powered else None,
                "powered_scene_frames": powered, "max_cap_travel_m": max(depths),
                "release_gap_m": gaps[204], "miss_min_gap_m": min(gaps[f-1] for f in PRESS),
                "projected_travel_px": travel_px}

    def check_physical(self, evidence, mode):
        if mode == "miss":
            require(not evidence["powered_scene_frames"] and not evidence["contact_scene_frames"]
                    and evidence["miss_min_gap_m"] > .125 and evidence["max_cap_travel_m"] < .001,
                    "qualified_miss_pressed_or_lit")
            return
        require(evidence["powered_scene_frames"] == list(range(195, 289)) and
                evidence["contact_scene_frames"] == list(PRESS) and evidence["release_gap_m"] > .024 and
                abs(evidence["events"]["195"]["cap_travel_m"]-self.stroke) <= .001 and
                abs(evidence["events"]["204"]["cap_travel_m"]) <= .001, "qualified_hit_contact_or_timing_failed")

    @staticmethod
    def check_visibility(evidence):
        require(all(evidence["events"][str(frame)]["cap_visible_samples"] >= 2 for frame in SIGHT_FRAMES),
                "qualified_press_occluded")
        require(evidence["projected_travel_px"] > 3, "qualified_press_travel_not_visible")

    def covered_cap_control(self):
        eye = self.scene.camera.matrix_world.translation
        ray = self.rest-eye
        bpy.ops.mesh.primitive_cube_add(size=.31, location=eye+.83*ray)
        block = bpy.context.object
        try:
            evidence = self.readback()
            self.check_physical(evidence, "final")
            require(evidence["events"]["195"]["cap_visible_samples"] == 0, "covered_cap_control_did_not_cover_cap")
            try:
                self.check_visibility(evidence)
            except RuntimeError as error:
                if str(error) != "qualified_press_occluded":
                    raise
                return {**evidence, "status": "REFUSED", "reason": str(error)}
            raise RuntimeError("qualified_covered_cap_control_accepted")
        finally:
            mesh = block.data
            bpy.data.objects.remove(block, do_unlink=True)
            bpy.data.meshes.remove(mesh)


def measure(scene, collection, rig, metadata, calibration, screen_center):
    floor = scene.objects["Floor"]
    require(not floor.animation_data, "qualified_floor_not_fixed")
    _, floor_vertices, _ = world_mesh(floor, bpy.context.evaluated_depsgraph_get())
    floor_z = max(vertex.z for vertex in floor_vertices)
    sole_series = {side: [] for side in "LR"}
    support = []
    camera = scene.camera

    for frame in FRAMES:
        if frame % 12 == 1:
            require(not night() and available() >= 20*(1 << 30), "qualified_replay_admission_lost")
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        patches = []
        for side in "LR":
            sole = scene.objects[metadata["soles"][side]]
            require(sole in list(collection.all_objects), "qualified_sole_not_in_assembly")
            error, clearance, area, patch, _ = measure_sole(sole, deps, floor_z)
            location = sole.matrix_world.translation
            sole_series[side].append({"index": frame-1, "position_xy_m": list(location.xy),
                                      "floor_error_m": error, "clearance_m": clearance, "contact_area_m2": area})
            patches.extend(patch)
        if frame in SETTLE:
            body = rig.matrix_world @ rig.pose.bones[calibration["support_proxy_bone"]].head
            support.append(support_margin(patches, body) if len(patches) >= 3 else -1)
    require(min(support) > .05, "qualified_support_margin")
    for side in "LR":
        for lo, hi in AUTHORED_STANCES[side]:
            check = sole_series[side][lo-1:hi]
            require(all(row["floor_error_m"] <= .010 and row["contact_area_m2"] > .015 and
                        math.dist(row["position_xy_m"], check[0]["position_xy_m"]) <= .010 for row in check),
                    "qualified_authored_stance_gate")
    uv = world_to_camera_view(scene, camera, Vector(screen_center))
    return {"camera": camera.name, "screen_uv": list(uv[:2]),
            "min_support_margin_m": min(support), "evaluated_soles_by_frame": sole_series,
            "independent_stance": "AUSENTE"}


def main():
    mode, = sys.argv[sys.argv.index("--")+1:]
    proof = read(OUTPUT / "binding.json")
    require(os.nice(0) == int(os.environ["PERF_PARENT_NICE"]), "blender_niceness_mismatch")
    for name in ("assembly_metadata", "retarget", "stage_script", "stage_metadata"):
        require(digest(Path(proof[name])) == proof[name+"_sha256"], f"{name}_changed_after_admission")
    calibration = read(Path(proof["retarget"]))
    scene_sha = proof["clay_scene_sha256"][CLAY_SCENES[mode]]
    samples, fixed = sampled_motion(mode, calibration, scene_sha)
    builder = load_builder(proof["stage_script"])
    scene = builder.build_scene()
    set_meta = read(Path(proof["stage_metadata"]))
    scene.camera = append(LAYOUT / "layout_pkg.blend", "objects", "CAM_M")
    scene.collection.objects.link(scene.camera)
    bpy.context.view_layer.update()
    require(max(abs(a-b) for x,y in zip(fixed, scene.camera.matrix_world) for a,b in zip(x,y)) < 1e-5,
            "qualified_camera_changed")
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 10
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene["curve_stage"] = mode
    scene["qualified_assembly_sha256"] = proof["assembly_sha256"]
    collection, rig, metadata, structure = attach_actor(scene, proof, calibration)
    animate_actor(scene, rig, samples)
    suspension = align_soles(scene, metadata)
    glove = scene.objects[calibration["glove"]["object"]]
    require(glove in list(collection.all_objects) and glove.type == "MESH", "qualified_glove_not_in_assembly")
    interaction = Interaction(scene, builder, set_meta, glove, calibration["glove"]["contact_point_local"])
    interaction.bake()
    out = interaction.readback()
    interaction.check_physical(out, mode)
    if mode == "final":
        interaction.check_visibility(out)
        covered = interaction.covered_cap_control()
        (OUTPUT / "evidence" / "qualified_covered.json").write_text(json.dumps(covered, sort_keys=True, indent=2)+"\n")
    out.update(measure(scene, collection, rig, metadata, calibration, builder.SCREEN_CENTER),
               assembly_structure=structure, sole_suspension=suspension)
    out.update(mode=mode, status="PASS", assembly_sha256=proof["assembly_sha256"],
               clay_movie_sha256=proof["clay_movie_sha256"], clay_scene_sha256=scene_sha)
    (OUTPUT / "evidence" / f"qualified_{mode}.json").write_text(json.dumps(out, sort_keys=True, indent=2)+"\n")
    scene.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT / ("take.blend" if mode == "final" else "miss.blend")), compress=True)


if __name__ == "__main__":
    main()
