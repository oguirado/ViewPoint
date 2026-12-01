"""Verify evaluated bindings, compositor lineage, cue timing and protected performance."""
import hashlib
import json
from math import degrees, radians
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from rig_contract import (
    ARMATURE, ANTENNAS, COVERAGE_OUTPUTS, DOME, DOME_AOV, EYES, EYE_CUE, EYE_LIMIT,
    FACE_MESHES, FRONT, HEAD, HEAD_CUE, HEAD_LIMIT, HOLD, HOLD_ERROR, JEWELS, MASK_GROUPS,
    NECK, RELEASE, ROOT_BONE, TORSO, TORSO_CUE, TORSO_LIMIT, UP, VISOR, flatten, rotation_angle,
)
from scene_adapter import capture, serialise

CUTS = {
    1: "CINE A · Notice",
    55: "CINE B · Approach",
    203: "CINE C · Contact",
    222: "CINE D · Ignition",
    240: "CINE E · Reaction",
}
BODY_SKIN = {
    "GemDroid Studio": {f"bone_{index}" for index in range(22)},
    "Left ankle gaiter": {"bone_19", "bone_20"},
    "Right ankle gaiter": {"bone_15", "bone_16"},
    "Continuous right forearm shell": {"bone_8"},
    "Continuous right hand and cuff": {"bone_9"},
    DOME: {HEAD},
    NECK: {"bone_1", HEAD},
    **{name: {HEAD} for name in (*ANTENNAS, *JEWELS)},
}
RIGID = {
    "Right shoulder socket journal": "bone_1",
    "Right shoulder sleeve trunnion": "bone_7",
    "Right shoulder outer sleeve": "bone_1",
    "Right shoulder inner spindle": "bone_7",
    "Right forearm wrist socket": "bone_8",
    "Right hand wrist hub": "bone_9",
    "Right wrist outer sleeve": "bone_8",
    "Right wrist inner spindle": "bone_9",
    **{name: HEAD for name in FACE_MESHES},
    **{name: bone for bone, name in EYES.values()},
}
ROOM = {
    "Floor", "Back wall", "Left wall", "Back skirting", "Left skirting", "Back rail",
    "Wall seam", "Wall seam.001", "Wall seam.002", "Wall seam.003", "Stand deck",
    "Stand lower shelf", "Stand upright", "Stand upright.001", "Stand upright.002",
    "Stand upright.003", "Stand foot", "Stand foot.001", "Stand foot.002",
    "Stand foot.003", "CRT cabinet", "CRT rear housing", "CRT front trim", "CRT glass gasket",
    "CRT Screen", "Speaker slot", "Speaker slot.001", "Speaker slot.002", "Speaker slot.003",
    "Speaker slot.004", "Speaker slot.005", "CRT fascia lettering", "CRT tuner",
    "Button enclosure", "Button collar", "PLAY Button", "PLAY triangle",
}
ORIGINAL_PBR = {"base-color", "metallic-roughness", "normal"}
PLATE = ROOT / "evidence" / "fixtures" / "face-notice-0029.png"
EPS = 2e-5


class Rejected(Exception):
    def __init__(self, check, detail):
        super().__init__(detail)
        self.check = check


def require(test, check, detail):
    if not test:
        raise Rejected(check, detail)


def matrix_error(left, right):
    if len(left) != len(right):
        raise ValueError("matrix dimension mismatch")
    return max(abs(a - b) for a, b in zip(left, right))


def upstream(node):
    stack = [node]
    seen = set()
    while stack:
        current = stack.pop()
        if current not in seen:
            seen.add(current)
            stack.extend(link.from_node for socket in current.inputs for link in socket.links)
    return seen


def surface_objects(scene):
    for obj in scene.objects:
        if obj.hide_render or all(collection.hide_render for collection in obj.users_collection):
            continue
        if obj.type in {"ARMATURE", "CAMERA", "LIGHT"}:
            continue
        if obj.name == "Television" and obj.type == "EMPTY" and obj.empty_display_type != "IMAGE":
            continue
        yield obj


def shader_images(tree):
    for node in tree.nodes:
        if node.type in {"TEX_IMAGE", "TEX_ENVIRONMENT"} and node.image:
            yield node.image
        if node.type == "GROUP" and node.node_tree:
            yield from shader_images(node.node_tree)


def texture_digest(image):
    return hashlib.sha256(image.packed_file.data).hexdigest()


def check_provenance(scene, source_textures):
    tree = scene.node_tree
    nodes = tree.nodes
    require(scene.use_nodes and scene.render.use_compositing and not scene.render.use_sequencer,
            "provenance.beauty", "final picture must use the scene compositor with sequencer disabled")
    contributors = upstream(nodes["Composite"])
    require(all(node.type not in {"IMAGE", "MOVIECLIP", "MASK", "GROUP"} for node in contributors),
            "provenance.compositor_plate", "the beauty graph consumes an image, clip, mask or opaque group")
    links = {(link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.identifier)
             for link in tree.links if link.to_node in contributors}
    require({node.bl_idname for node in contributors} == {
                "CompositorNodeRLayers", "CompositorNodeDenoise",
                "CompositorNodeMixRGB", "CompositorNodeComposite"}
            and len(contributors) == 4 and len(links) == 5,
            "provenance.beauty", "unexpected contributor to final beauty")
    require(nodes["Render Layers"].scene in (None, scene)
            and abs(nodes["Mix"].inputs[0].default_value - .86) < 1e-5,
            "provenance.beauty", "changed source render layer or denoise blend")

    visible = {obj.name for obj in surface_objects(scene)}
    require(visible == ROOM | BODY_SKIN.keys() | RIGID.keys(),
            "provenance.inventory", f"visible geometry changed: {sorted(visible ^ (ROOM | BODY_SKIN.keys() | RIGID.keys()))}")
    checked_textures = {}
    for obj in surface_objects(scene):
        permitted = ORIGINAL_PBR if obj.name == "GemDroid Studio" else set()
        for material_slot in obj.material_slots:
            material = material_slot.material
            if material and material.use_nodes:
                for image in shader_images(material.node_tree):
                    require(image.name in permitted and image.source == "FILE" and image.packed_file,
                            "provenance.image_card", f"{obj.name} uses image {image.name}")
                    if image.name not in checked_textures:
                        checked_textures[image.name] = texture_digest(image)
                    require(checked_textures[image.name] == source_textures[image.name],
                            "provenance.source_texture", f"{image.name} differs from Face")
        require(obj.type in {"MESH", "FONT"}, "provenance.image_card",
                f"{obj.name} uses unsupported drawable type {obj.type}")
    require(len(scene.view_layers) == 1 and scene.view_layers[0].use_pass_cryptomatte_object,
            "provenance.coverage", "object Cryptomatte unavailable")
    output = nodes["VIEW | coverage output"]
    require([slot.path for slot in output.file_slots] == [f"{name}-" for name in COVERAGE_OUTPUTS],
            "provenance.coverage", "coverage outputs differ from contract")
    for index, (group, objects) in enumerate(MASK_GROUPS.items()):
        link, = output.inputs[index].links
        node = link.from_node
        require(node.bl_idname == "CompositorNodeCryptomatteV2"
                and link.from_socket.name == "Matte" and node.scene in (None, scene)
                and node.layer_name == f"{scene.view_layers[0].name}.CryptoObject"
                and {part.strip() for part in node.matte_id.split(",")} == set(objects),
                "provenance.coverage", f"invalid Cryptomatte source for {group}")
    link, = output.inputs[-1].links
    require(link.from_node == nodes["Render Layers"] and link.from_socket.name == DOME_AOV,
            "provenance.coverage", "independent dome coverage uses wrong source")
    return {"visible_actor_meshes": len(BODY_SKIN) + len(RIGID), "coverage_groups": list(COVERAGE_OUTPUTS)}


def check_bindings(scene):
    rig = scene.objects[ARMATURE]
    require([obj for obj in scene.objects if obj.type == "ARMATURE"] == [rig],
            "binding.one_rig", "multiple armatures in production scene")
    for name, drivers in BODY_SKIN.items():
        obj = scene.objects[name]
        modifiers = [m for m in obj.modifiers if m.type == "ARMATURE" and m.show_render]
        require(len(modifiers) == 1 and modifiers[0].object == rig and modifiers[0].use_vertex_groups,
                "binding.skin", f"{name} lacks a render-enabled armature binding")
        weighted = set()
        for point in obj.data.vertices:
            influences = {obj.vertex_groups[group.group].name for group in point.groups if group.weight > 0}
            require(bool(influences) and influences <= drivers, "binding.skin",
                    f"{name} vertex {point.index} has weights {sorted(influences)}")
            weighted.update(influences)
        require(weighted and all(rig.data.bones[name].use_deform for name in weighted),
                "binding.skin", f"{name} does not target deform bones")
    for name, driver in RIGID.items():
        anchor = scene.objects[name]
        while anchor.parent and anchor.parent != rig:
            anchor = anchor.parent
        check = "binding.right_eye_driver" if name == EYES["Right"][1] else "binding.rigid"
        require(anchor.parent == rig and anchor.parent_type == "BONE" and anchor.parent_bone == driver,
                check, f"{name} expected {driver} but found {anchor.parent_bone}")
    for bone, _ in EYES.values():
        require(rig.pose.bones[bone].parent == rig.pose.bones[HEAD], "binding.eye_hierarchy",
                f"{bone} is not a child of {HEAD}")


def motion_samples(scene, object_name, graph):
    mesh = scene.objects[object_name].evaluated_get(graph)
    points = mesh.data.vertices
    return [mesh.matrix_world @ points[index].co for index in (0, len(points) // 2, len(points) - 1)]


def check_perturbations(scene):
    scene.frame_set(181)
    rig = scene.objects[ARMATURE]
    graph = bpy.context.evaluated_depsgraph_get()
    head = {DOME, VISOR, *ANTENNAS, *JEWELS}
    eye_meshes = {mesh for _, mesh in EYES.values()}
    body = "GemDroid Studio"
    hand = "Continuous right hand and cuff"
    tested = {body, hand, *head, *eye_meshes, "PLAY Button"}
    moves = {ROOT_BONE: tested - {"PLAY Button"}, HEAD: head | eye_meshes,
             **{bone: {mesh} for bone, mesh in EYES.values()}}
    reported = {}
    for driver, expected_movers in moves.items():
        bone = rig.pose.bones[driver]
        previous_rotation = bone.rotation_quaternion.copy()
        previous_location = bone.location.copy()

        def world_from_driver():
            evaluated = rig.evaluated_get(graph)
            return evaluated.matrix_world @ evaluated.pose.bones[driver].matrix

        matrix_before = world_from_driver()
        points_before = {name: motion_samples(scene, name, graph) for name in sorted(tested)}
        if driver == ROOT_BONE:
            bone.location = previous_location + Vector((.035, .021, -.012))
        else:
            bone.rotation_quaternion = previous_rotation @ Quaternion(Vector((0, 0, 1)), radians(9))
        bpy.context.view_layer.update()
        delta = world_from_driver() @ matrix_before.inverted()
        residual = 0.0
        max_travel = {}
        for name, original in points_before.items():
            measured = motion_samples(scene, name, graph)
            transform = delta if name in expected_movers else Matrix.Identity(4)
            errors = [(actual - transform @ old).length for old, actual in zip(original, measured)]
            residual = max(residual, *errors)
            if name in expected_movers:
                max_travel[name] = 1000 * max((actual - old).length for old, actual in zip(original, measured))
                require(max_travel[name] > 0.5, "binding.perturbation",
                        f"{driver} does not move visible landmark {name}")
        require(residual <= EPS, "binding.perturbation",
                f"{driver} evaluated landmark residual is {1000 * residual:.6f} mm")
        reported[driver] = {"max_prediction_error_mm": 1000 * residual, "travel_mm": max_travel}
        bone.rotation_quaternion = previous_rotation
        bone.location = previous_location
        bpy.context.view_layer.update()
    return reported


def hand_gap(scene, graph):
    hand = scene.objects["Continuous right hand and cuff"].evaluated_get(graph)
    selected = [v.index for v in scene.objects[hand.name].data.vertices if v.co.z < .60]
    tip = max((hand.matrix_world @ hand.data.vertices[index].co).y for index in selected)
    cap = scene.objects["PLAY Button"].evaluated_get(graph)
    face = min((cap.matrix_world @ vertex.co).y for vertex in cap.data.vertices)
    return 1000 * (tip - face)


def locked_facts(scene, frame):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    camera = scene.camera.evaluated_get(graph)
    lens = camera.data
    cap = scene.objects["PLAY Button"].evaluated_get(graph)
    crt = scene.objects["CRT Screen"].active_material.node_tree.nodes["Principled BSDF"]
    result = {
        "camera": camera.name,
        "view": flatten(camera.matrix_world) + [lens.lens, lens.sensor_width, lens.sensor_height,
                lens.shift_x, lens.shift_y, lens.dof.focus_distance, lens.dof.aperture_fstop,
                float(lens.dof.use_dof)],
        "optics": (lens.type, lens.sensor_fit, lens.dof.focus_object.name if lens.dof.focus_object else None),
        "rig": flatten(rig.matrix_world),
        "cap": flatten(cap.matrix_world),
        "lights": {obj.name: flatten(obj.matrix_world) + [obj.data.energy, *obj.data.color]
                   for obj in scene.objects if obj.type == "LIGHT"},
        "emission": crt.inputs["Emission Strength"].default_value,
        "bones": {b.name: flatten(b.matrix) for b in rig.pose.bones
                  if not b.name.startswith("VIEW |")},
        "local": {b.name: flatten(b.matrix_basis) for b in rig.pose.bones
                  if not b.name.startswith("VIEW |")},
        "rotations": {key: rig.pose.bones[key].rotation_quaternion.copy() for key in (HEAD, TORSO)},
    }
    if frame < EYE_CUE or frame >= RELEASE:
        names = [*eye_meshes(), *ANTENNAS, "FACE | smile phosphor"]
        result["performance"] = {}
        for name in names:
            mesh = scene.objects[name].evaluated_get(graph)
            vertices = mesh.data.vertices
            result["performance"][name] = [value
                for index in (0, len(vertices) // 2, len(vertices) - 1)
                for value in mesh.matrix_world @ vertices[index].co]
    if 213 <= frame <= 221:
        result["hand_gap_mm"] = hand_gap(scene, graph)
    return result


def eye_meshes():
    return (mesh for _, mesh in EYES.values())


def check_performance(scene, baseline):
    markers = {marker.frame: marker.camera.name for marker in scene.timeline_markers if marker.camera}
    require(markers == CUTS, "continuity.camera_cuts", f"camera cuts are {markers}")
    current = {frame: locked_facts(scene, frame) for frame in range(1, 289)}
    max_locked = 0.0
    for frame, old in baseline.items():
        new = current[frame]
        require(new["camera"] == old["camera"] and new["optics"] == old["optics"],
                "continuity.camera_cuts", f"camera or lens changed at {frame}")
        for field in ("view", "rig", "cap"):
            max_locked = max(max_locked, matrix_error(new[field], old[field]))
        max_locked = max(max_locked, abs(new["emission"] - old["emission"]))
        for field in ("lights", "local"):
            for name in old[field]:
                if field == "local" and name in {HEAD, TORSO} and HEAD_CUE <= frame < RELEASE:
                    continue
                max_locked = max(max_locked, matrix_error(new[field][name], old[field][name]))
        for field in ("bones", "performance"):
            if frame < HEAD_CUE or frame >= RELEASE:
                for name in old.get(field, {}):
                    max_locked = max(max_locked, matrix_error(new[field][name], old[field][name]))
    require(max_locked <= EPS, "continuity.protected_performance", f"protected data delta {max_locked}")
    contact = next(frame for frame in range(213, 222) if current[frame]["hand_gap_mm"] >= -.1)
    ignition = next(frame for frame, state in current.items() if state["emission"] >= .05)
    require(contact == 215 and ignition == 219, "continuity.contact_ignition",
            f"contact {contact}, ignition {ignition}")
    return current, {"cut_frames": list(CUTS)[1:], "contact_frame": contact, "ignition_frame": ignition,
                     "contact_offset_mm": current[contact]["hand_gap_mm"],
                     "max_locked_numeric_delta": max_locked}


def local_eye_angles(scene, frame):
    scene.frame_set(frame)
    rig = scene.objects[ARMATURE].evaluated_get(bpy.context.evaluated_depsgraph_get())
    return {side: rotation_angle(Quaternion(), rig.pose.bones[bone].rotation_quaternion)
            for side, (bone, _) in EYES.items()}


def check_cascade(scene, baseline, current):
    eyes = {side: {} for side in EYES}
    angles = {HEAD: {}, TORSO: {}}
    for frame in range(1, 289):
        for side, angle in local_eye_angles(scene, frame).items():
            eyes[side][frame] = angle
        for bone in angles:
            angles[bone][frame] = rotation_angle(baseline[frame]["rotations"][bone],
                                                 current[frame]["rotations"][bone])
    threshold = .02
    first_eyes = {side: next((f for f, angle in values.items() if angle > threshold), None)
                  for side, values in eyes.items()}
    require(all(frame == EYE_CUE for frame in first_eyes.values()), "timing.eye_cue",
            f"observed eye cues {first_eyes}, expected {EYE_CUE}")
    first = {name: next((f for f, angle in values.items() if angle > threshold), None)
             for name, values in angles.items()}
    require(first == {HEAD: HEAD_CUE, TORSO: TORSO_CUE}, "timing.cascade",
            f"observed head and torso cues {first}")
    max_angles = {side: max(values.values()) for side, values in eyes.items()}
    max_angles.update({bone: max(values.values()) for bone, values in angles.items()})
    require(all(max_angles[side] <= EYE_LIMIT for side in EYES)
            and max_angles[HEAD] <= HEAD_LIMIT and max_angles[TORSO] <= TORSO_LIMIT,
            "gaze.limits", f"maximum joint angles exceed the authored envelope: {max_angles}")
    samples = {frame: capture(scene, frame)["eyes"] for frame in range(EYE_CUE, HOLD[1] + 1)}
    hold_error = {side: max(samples[frame][side]["aim_error_deg"] for frame in range(HOLD[0], HOLD[1] + 1))
                  for side in EYES}
    first_on_target = next(frame for frame, eyes_at_frame in samples.items()
                           if all(row["aim_error_deg"] < HOLD_ERROR for row in eyes_at_frame.values()))
    require(all(error < HOLD_ERROR for error in hold_error.values()),
            "gaze.aim", f"worst hold errors {hold_error}")
    return {
        "eye_start_frames": first_eyes, "head_start_frame": first[HEAD], "torso_start_frame": first[TORSO],
        "eye_to_head_frames": HEAD_CUE - EYE_CUE, "head_to_torso_frames": TORSO_CUE - HEAD_CUE,
        "hold_frames": list(HOLD), "max_hold_error_deg": hold_error, "max_joint_delta_deg": max_angles,
        "first_both_eyes_under_limit_frame": first_on_target,
        "joint_limits_deg": {"eyes": EYE_LIMIT, "head_offset": HEAD_LIMIT, "torso_offset": TORSO_LIMIT},
    }


def replay_plate(scene, image):
    tree = scene.node_tree
    plate = tree.nodes.new("CompositorNodeImage")
    plate.image = image
    fixture = json.loads(PLATE.with_suffix(".json").read_text())
    left, top, right, bottom = fixture["box_xyxy_px"]
    if fixture["frame"] != 29 or hashlib.sha256(PLATE.read_bytes()).hexdigest() != fixture["sha256"]:
        raise ValueError("Face plate fixture differs from its pin")
    if tuple(image.size) != (right - left, bottom - top):
        raise ValueError("Face plate dimensions differ from its render receipt")
    translate = tree.nodes.new("CompositorNodeTranslate")
    translate.inputs["X"].default_value = (left + right - 1920) / 2
    translate.inputs["Y"].default_value = (1080 - top - bottom) / 2
    tree.links.new(plate.outputs["Image"], translate.inputs["Image"])
    alpha = tree.nodes.new("CompositorNodeAlphaOver")
    composite = tree.nodes["Composite"]
    original, = composite.inputs["Image"].links
    tree.links.new(original.from_socket, alpha.inputs[1])
    tree.links.new(translate.outputs["Image"], alpha.inputs[2])
    tree.links.new(alpha.outputs["Image"], composite.inputs["Image"])
    return plate, translate, alpha


def overlay_card(scene, image):
    # A correctly bone-parented, UV-mapped control substitutes for the original visor.
    card = scene.objects[VISOR]
    old_mesh = card.data
    mesh = bpy.data.meshes.new("Face head plate plane")
    tangent = FRONT.cross(UP)
    points = [FRONT * .09 + tangent * x + UP * y
              for x, y in ((-.22, -.11), (.22, -.11), (.22, .11), (-.22, .11))]
    mesh.from_pydata(points, [], [(0, 3, 2, 1)])
    uv = mesh.uv_layers.new()
    for loop, coord in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = coord
    material = bpy.data.materials.new("Face head plate on bone-tracked card")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    material.node_tree.links.new(texture.outputs["Color"],
                                 nodes["Principled BSDF"].inputs["Base Color"])
    mesh.materials.append(material)
    card.data = mesh
    return card, old_mesh


def expect_rejection(name, operation):
    try:
        operation()
    except Rejected as exc:
        if exc.check == name:
            return {"check": exc.check, "detail": str(exc), "status": "REJECT"}
        raise RuntimeError(f"control meant for {name} rejected by {exc.check}") from exc
    raise RuntimeError(f"control escaped {name}")


def controls(scene, baseline, candidate, source_textures):
    image = bpy.data.images.load(str(PLATE), check_existing=False)
    image.pack()
    observed = []
    tree = scene.node_tree
    original = tree.nodes["Composite"].inputs["Image"].links[0].from_socket
    scene.frame_set(29)
    plate, translate, mix = replay_plate(scene, image)
    observed.append(expect_rejection("provenance.compositor_plate", lambda: check_provenance(scene, source_textures)))
    tree.nodes.remove(mix)
    tree.nodes.remove(translate)
    tree.nodes.remove(plate)
    tree.links.new(original, tree.nodes["Composite"].inputs["Image"])
    check_provenance(scene, source_textures)

    card, old_mesh = overlay_card(scene, image)
    check_bindings(scene)
    observed.append(expect_rejection("provenance.image_card", lambda: check_provenance(scene, source_textures)))
    card.data = old_mesh
    check_provenance(scene, source_textures)

    right = scene.objects[EYES["Right"][1]]
    correct_driver = right.parent_bone
    right.parent_bone = EYES["Left"][0]
    observed.append(expect_rejection("binding.right_eye_driver", lambda: check_bindings(scene)))
    right.parent_bone = correct_driver
    check_bindings(scene)

    paths = {scene.objects[ARMATURE].pose.bones[bone].path_from_id("rotation_quaternion")
             for bone, _ in EYES.values()}
    endpoints = (capture(scene, HOLD[0])["eyes"], capture(scene, RELEASE)["eyes"])
    action = scene.objects[ARMATURE].animation_data.action
    for curve in action.fcurves:
        if curve.data_path in paths:
            for key in curve.keyframe_points:
                frame = key.co.x
                if EYE_CUE - 1 <= frame < 157:
                    key.co.x += 3 * min(1.0, (157 - frame) / 8)
            curve.update()
    action.update_tag()
    require(endpoints == (capture(scene, HOLD[0])["eyes"], capture(scene, RELEASE)["eyes"]),
            "fixture.endpoint_changed", "timing mutant altered hold or final endpoint")
    observed.append(expect_rejection("timing.eye_cue", lambda: check_cascade(scene, baseline, candidate)))
    observed[-1]["hold_and_release_endpoints_unchanged"] = True
    for result, fixture in zip(observed, ("face_head_plate", "bone_tracked_image_card",
                                         "eye_bound_to_wrong_driver", "shifted_cue")):
        result["fixture"] = fixture
    return observed


def main():
    mode, output = sys.argv[sys.argv.index("--") + 1:]
    target = (ROOT / output).resolve()
    if ROOT not in target.parents or mode not in {"positive", "negative"}:
        raise ValueError("usage: scene_gate.py -- positive|negative receipt.json")
    source_textures = {name: texture_digest(bpy.data.images[name]) for name in ORIGINAL_PBR}
    baseline = {frame: locked_facts(bpy.context.scene, frame) for frame in range(1, 289)}
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "take.blend"), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    try:
        checks = {"provenance": check_provenance(scene, source_textures)}
        check_bindings(scene)
        checks["perturbations"] = check_perturbations(scene)
        candidate, checks["continuity"] = check_performance(scene, baseline)
        checks["gaze"] = check_cascade(scene, baseline, candidate)
        if mode == "positive":
            for frame in range(1, 289):
                require((ROOT / "facts" / f"{frame:04d}.json").read_text() ==
                        serialise(capture(scene, frame)), "adapter.replay", f"frame {frame} differs")
            checks["facts_replayed"] = 288
        else:
            checks["negative_controls"] = controls(scene, baseline, candidate, source_textures)
        receipt = {"status": "PASS" if mode == "positive" else "NEGATIVES_REJECTED", "checks": checks}
    except Rejected as exc:
        receipt = {"status": "REJECT", "check": exc.check, "detail": str(exc)}
    pending = target.with_suffix(".pending")
    pending.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    pending.replace(target)


if __name__ == "__main__":
    main()
