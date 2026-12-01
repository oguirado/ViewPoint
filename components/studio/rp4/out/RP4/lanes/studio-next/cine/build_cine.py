"""Build the full-look edit from the frozen Eevee take and the keyed STOP action."""
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent
INCUMBENT = ROOT / "../incumbent/frozen/takes/run-i58fatf1/render/take.blend"
STOP = ROOT / "../performance/stop/take.blend"
FIRST, LAST, FPS = 1, 288, 24
LEAD = 24
CONTACT = 191 + LEAD
POWER = 195 + LEAD
SCALE = .92
Z = Vector((0, 0, 1))
FLIP = Quaternion(Z, math.pi)
SHIFT = Vector((-.46, -.12, 0))
SHOTS = [
    dict(id="notice", frames=[1, 54], camera="CINE A · Notice", focal_mm=32,
         f_stop=6.3, representative=36, move="Low, slow slide alongside the approach axis",
         purpose="Place GemDroid and the unlit CRT in the same frame. A tilt motivates the approach."),
    dict(id="approach", frames=[55, 202], camera="CINE B · Approach", focal_mm=43,
         f_stop=5.6, representative=127, move="Parallel track with a short drift into the planted stance",
         purpose="Follow the walk through the brake and anticipation. Cut into the rising hand."),
    dict(id="contact", frames=[203, 221], camera="CINE C · Contact", focal_mm=63,
         f_stop=5.6, representative=219, move="Short inward slide, settled over the press",
         purpose="See the hand contact and the amber PLAY cap travel into its dark bezel."),
    dict(id="ignition", frames=[222, 239], camera="CINE D · Ignition", focal_mm=52,
         f_stop=4.5, representative=232, move="Slow creep toward the tube glass",
         purpose="Follow the hand action to the CRT as its first scan grows into a warm signal."),
    dict(id="reaction", frames=[240, 288], camera="CINE E · Reaction", focal_mm=75,
         f_stop=4.8, representative=251, move="Gentle closing push with a tracked eye-line",
         purpose="Let the CRT spill roll across the visor and antennas as the head lifts and settles."),
]


def smooth(a, b, frame):
    t = max(0, min(1, (frame - a) / (b - a)))
    return t * t * (3 - 2 * t)


def pulse(a, b, c, d, frame):
    return smooth(a, b, frame) * (1 - smooth(c, d, frame))


def clear_marker_cameras(scene):
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)


def stop_samples():
    bpy.ops.wm.open_mainfile(filepath=str(STOP.resolve()))
    scene = bpy.context.scene
    names = ["GemDroid | pelvis", "GemDroid | torso", "GemDroid | head gimbal",
             "PLAY cap", "Hand contact witness"]
    for side in "LR":
        names.extend(f"{side} | {part}" for part in (
            "upper arm", "forearm", "hand", "upper leg", "lower leg", "boot sole"))
    result = {}
    screen = scene.objects["CRT Screen"].active_material.node_tree.nodes["Principled BSDF"]
    for frame in range(1, LAST - LEAD + 1):
        scene.frame_set(frame)
        result[frame] = {name: scene.objects[name].matrix_world.copy() for name in names}
        result[frame]["emission"] = screen.inputs["Emission Strength"].default_value
    assert result[194]["emission"] == 0 and result[195]["emission"] > 0
    assert abs(result[195]["PLAY cap"].translation.y - result[191]["PLAY cap"].translation.y - .038) < 1e-5
    return result


def orientation(rest, before, after, base):
    return (base @ before).rotation_difference(after) @ base @ rest


def aim(base, start, end, base_start, base_end, rest):
    return orientation(rest, base_end - base_start, end - start, base)


def solve_joint(start, end, pole, first_length, second_length):
    ray = end - start
    distance = ray.length
    direction = ray.normalized()
    length = max(abs(first_length - second_length) + .0001,
                 min(distance, first_length + second_length - .0001))
    axis = pole - start
    axis -= direction * direction.dot(axis)
    if axis.length < 1e-5:
        axis = Z.cross(direction)
    axial = (first_length**2 - second_length**2 + length**2) / (2 * length)
    side = math.sqrt(max(0, first_length**2 - axial**2))
    return start + direction * axial + axis.normalized() * side, start + direction * length


def build_motion(scene, source):
    arm = scene.objects["Armature"]
    mesh = scene.objects["GemDroid Studio"]
    scene.frame_set(163)
    contact_rotation = arm.pose.bones["bone_9"].matrix.to_quaternion()
    contact_x = arm.pose.bones["bone_9"].head.x
    original_wrist_z = arm.pose.bones["bone_9"].head.z
    arm.animation_data_clear()
    cap = scene.objects["PLAY Button"]
    cap.animation_data_clear()
    scene.frame_set(1)
    cap.location.y = .126 - scene.objects["Television"].matrix_world.translation.y
    cap_rest = cap.location.copy()
    bpy.context.view_layer.update()
    cap_plane = min((cap.matrix_world @ Vector(point)).y for point in cap.bound_box)
    rest = {int(bone.name.split("_")[1]): bone.matrix_local.copy() for bone in arm.data.bones}
    heads = {index: matrix.translation for index, matrix in rest.items()}
    rotations = {index: matrix.to_quaternion() for index, matrix in rest.items()}
    arm.scale = (SCALE,) * 3

    vertices = [vertex.co.copy() for vertex in mesh.data.vertices
                if any(group.group == 9 and group.weight > .99 for group in vertex.groups)]
    if not vertices:
        raise RuntimeError("No fully weighted press-hand surface")
    contact_offsets = [contact_rotation @ rotations[9].inverted() @ (point - heads[9]) * SCALE
                       for point in vertices]
    forward = max(contact_offsets, key=lambda p: p.y)
    wrist_reference = Vector((contact_x + .018, cap_plane - forward.y + .0007, original_wrist_z + .009))
    clay_reference = source[191]["R | hand"].translation
    clay_contact_q = source[191]["R | hand"].to_quaternion()
    wrist_roll = clay_contact_q.inverted() @ contact_rotation
    camera_targets = {}
    witness = {}
    previous_quaternion = {}

    for frame in range(FIRST, LAST + 1):
        source_frame = max(1, frame - LEAD)
        pose = source[source_frame]
        clay_pelvis = pose["GemDroid | pelvis"].translation
        torso_q = pose["GemDroid | torso"].to_quaternion() @ FLIP
        head_q = pose["GemDroid | head gimbal"].to_quaternion() @ FLIP
        lean = pulse(154, 171, 181, 190, source_frame)
        torso_q = Quaternion(torso_q @ Vector((1, 0, 0)), math.radians(8) * lean) @ torso_q
        notice = pulse(7, 21, 31, 54, frame)
        delight = pulse(247, 261, 264, 279, frame)
        settle = pulse(268, 274, 275, 285, frame)
        head_q = head_q @ Quaternion(Vector((0, 1, 0)), math.radians(17 * notice + 9 * delight - 4 * settle))
        head_q = head_q @ Quaternion(Vector((1, 0, 0)), math.radians(-7 * notice + 12 * delight))
        pelvis = clay_pelvis + SHIFT
        pelvis.z = .358 + .90 * (clay_pelvis.z - .304)

        def body_point(index):
            return pelvis + torso_q @ ((heads[index] - heads[0]) * SCALE)

        target = {index: (body_point(index), torso_q @ rotations[index]) for index in range(5)}
        neck = body_point(4)
        target[5] = (neck + head_q @ ((heads[5] - heads[4]) * SCALE) + Vector((0, 0, .025 * delight)),
                     head_q @ rotations[5])
        face = neck + head_q @ Vector((0, -.36, .19)) * SCALE
        camera_targets[frame] = (pelvis.copy(), face.copy(), head_q.copy(), neck.copy())

        for side, indices in (("R", (6, 7, 8, 9)), ("L", (10, 11, 12, 13))):
            anchor, upper, fore, hand = indices
            clay_shoulder = pose[f"{side} | upper arm"].translation
            clay_elbow = pose[f"{side} | forearm"].translation
            clay_wrist = pose[f"{side} | hand"].translation
            shoulder = body_point(upper)
            hanging = shoulder + (clay_wrist - clay_shoulder) * 1.22
            hanging.z -= .030
            clay_pole = shoulder + (clay_elbow - clay_shoulder) * 1.25
            wrist = hanging
            press_weight = pulse(155, 182, 205, 226, source_frame) if side == "R" else 0
            if side == "R":
                press = wrist_reference + clay_wrist - clay_reference
                wrist = hanging.lerp(press, press_weight)
            upper_length = (heads[fore] - heads[upper]).length * SCALE
            fore_length = (heads[hand] - heads[fore]).length * SCALE
            if side == "R":
                clay_pole += Vector((.05, -.08, -.035)) * (1 - press_weight)
                clay_pole += Vector((.09, -.11, -.08)) * press_weight
            elbow, actual_wrist = solve_joint(shoulder, wrist, clay_pole, upper_length, fore_length)
            upper_q = aim(torso_q, shoulder, elbow, heads[upper], heads[fore], rotations[upper])
            fore_q = aim(torso_q, elbow, actual_wrist, heads[fore], heads[hand], rotations[fore])
            down = orientation(rotations[hand], Vector((0, 0, -1)),
                               actual_wrist - elbow, torso_q)
            hand_q = down
            if side == "R":
                optical_press = pose["R | hand"].to_quaternion() @ wrist_roll
                hand_q = down.slerp(optical_press, press_weight)
                if source_frame in (190, 191, 192, 194, 195, 198, 204):
                    tip = actual_wrist + hand_q @ contact_rotation.inverted() @ forward
                    witness[frame] = {"source_frame": source_frame, "wrist": list(actual_wrist),
                                      "tip": list(tip), "cap_plane_y": cap_plane + pose["PLAY cap"].translation.y - .1,
                                      "wrist_ik_residual_m": (actual_wrist - wrist).length}
            target[anchor] = (body_point(anchor), torso_q @ rotations[anchor])
            target[upper] = (shoulder, upper_q)
            target[fore] = (elbow, fore_q)
            target[hand] = (actual_wrist, hand_q)

        for side, indices in (("R", (14, 15, 16, 17)), ("L", (18, 19, 20, 21))):
            upper, lower, foot, toe = indices
            sole = pose[f"{side} | boot sole"]
            foot_q = sole.to_quaternion() @ FLIP
            lateral = -.038 if side == "R" else .038
            ankle = SHIFT + sole.translation + foot_q @ Vector((lateral, 0, heads[foot].z * SCALE))
            hip = body_point(upper)
            clay_knee = pose[f"{side} | lower leg"].translation + SHIFT
            knee, _ = solve_joint(hip, ankle, clay_knee,
                                  (heads[lower] - heads[upper]).length * SCALE,
                                  (heads[foot] - heads[lower]).length * SCALE)
            target[upper] = (hip, aim(torso_q, hip, knee, heads[upper], heads[lower], rotations[upper]))
            target[lower] = (knee, aim(torso_q, knee, ankle, heads[lower], heads[foot], rotations[lower]))
            target[foot] = (ankle, foot_q @ rotations[foot])
            target[toe] = (ankle + foot_q @ ((heads[toe] - heads[foot]) * SCALE), foot_q @ rotations[toe])

        world = {index: Matrix.Translation(point / SCALE) @ rotation.to_matrix().to_4x4()
                 for index, (point, rotation) in target.items()}
        for index in range(22):
            bone = arm.pose.bones[f"bone_{index}"]
            parent = bone.parent
            if parent:
                parent_index = int(parent.name.split("_")[1])
                bone.matrix_basis = bone.bone.convert_local_to_pose(
                    world[index], rest[index], parent_matrix=world[parent_index],
                    parent_matrix_local=rest[parent_index], invert=True)
            else:
                bone.matrix_basis = bone.bone.convert_local_to_pose(world[index], rest[index], invert=True)
            quat = bone.rotation_quaternion.copy()
            if index in previous_quaternion and quat.dot(previous_quaternion[index]) < 0:
                bone.rotation_quaternion = -quat
            previous_quaternion[index] = bone.rotation_quaternion.copy()
            bone.keyframe_insert("location", frame=frame, group=bone.name)
            bone.keyframe_insert("rotation_quaternion", frame=frame, group=bone.name)
        cap.location = cap_rest
        cap.location.y += pose["PLAY cap"].translation.y - .1
        cap.keyframe_insert("location", frame=frame)
    for animated in (arm, cap):
        for curve in animated.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
    return camera_targets, witness


def aim_at(obj, location, target):
    obj.location = location
    obj.rotation_euler = (target - location).to_track_quat("-Z", "Y").to_euler()


def camera_path(shot, frame, targets):
    first, last = shot["frames"]
    t = smooth(first, last, frame)
    root, face, head_q, neck = targets[frame]
    if shot["id"] == "notice":
        location = Vector((-2.48 + .27 * t, -3.98 + .32 * t, 1.35))
        target = Vector((-.38 + .23 * t, .12, .85))
        focus = Vector((-.65, -.10, .86))
    elif shot["id"] == "approach":
        # Move along the ground track. The slight overshoot opens room for the rising hand.
        center = targets[min(last, frame + 8)][0]
        location = Vector((center.x + 1.14, -3.34 + .24 * t, 1.25 + .08 * t))
        target = Vector((center.x + .23 + .19 * t, center.y + .12, .99 + .03 * t))
        focus = Vector((root.x + .08, root.y, .86))
    elif shot["id"] == "contact":
        t = smooth(first, first + 8, frame)
        location = Vector((1.03 - .032 * t, -.76 + .031 * t, 1.17 - .010 * t))
        target = Vector((.147, .103, .938))
        focus = Vector((.22, .116, .942))
    elif shot["id"] == "ignition":
        location = Vector((1.46 - .055 * t, -1.62 + .12 * t, 1.30))
        target = Vector((.90, .32, 1.12))
        focus = Vector((.93, .285, 1.15))
    else:
        location = Vector((2.10 - .15 * t, -1.31 + .16 * t, 1.44 - .025 * t))
        target = neck + head_q @ Vector((.015, -.092, .20)) * SCALE + Vector((0, 0, .010))
        focus = face
    return location, target, focus


def build_cameras(scene, targets):
    clear_marker_cameras(scene)
    previous = scene.camera
    for shot in SHOTS:
        data = bpy.data.cameras.new(shot["camera"])
        obj = bpy.data.objects.new(shot["camera"], data)
        scene.collection.objects.link(obj)
        data.lens = shot["focal_mm"]
        data.sensor_width = 36
        data.clip_start = .04
        data.dof.use_dof = True
        data.dof.aperture_fstop = shot["f_stop"]
        data.dof.aperture_blades = 8
        scene.timeline_markers.new(shot["id"], frame=shot["frames"][0]).camera = obj
        for frame in range(shot["frames"][0], shot["frames"][1] + 1):
            location, target, focus = camera_path(shot, frame, targets)
            aim_at(obj, location, target)
            data.dof.focus_distance = (focus - location).dot((target - location).normalized())
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
            data.keyframe_insert("dof.focus_distance", frame=frame)
    scene.camera = scene.objects[SHOTS[0]["camera"]]
    if previous is not None:
        bpy.data.objects.remove(previous, do_unlink=True)


def area(scene, name, location, target, color, watts, size, height=None):
    light = bpy.data.lights.new(name, "AREA")
    light.color = color
    light.energy = watts
    light.shape = "RECTANGLE" if height else "DISK"
    light.size = size
    if height:
        light.size_y = height
    obj = bpy.data.objects.new(name, light)
    scene.collection.objects.link(obj)
    aim_at(obj, Vector(location), Vector(target))
    return obj


def add_screen_graph(scene):
    screen = scene.objects["CRT Screen"].active_material
    tree = screen.node_tree
    tree.animation_data_clear()
    links = tree.links
    nodes = tree.nodes
    shader = nodes["Principled BSDF"]
    coord = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Generated"], split.inputs[0])

    def math_node(op, a, b=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for index, value in enumerate((a, b)):
            if value is None:
                continue
            if isinstance(value, (float, int)):
                node.inputs[index].default_value = value
            else:
                links.new(value, node.inputs[index])
        return node.outputs[0]

    x, z = split.outputs["X"], split.outputs["Z"]
    dx = math_node("MULTIPLY", math_node("SUBTRACT", x, .50), 1.63)
    dz = math_node("SUBTRACT", z, .51)
    radius = math_node("SQRT", math_node("ADD", math_node("MULTIPLY", dx, dx),
                                          math_node("MULTIPLY", dz, dz)))
    falloff = math_node("MAXIMUM", math_node("SUBTRACT", 1.10, math_node("MULTIPLY", radius, 1.12)), 0)
    scans = math_node("ADD", .93, math_node("MULTIPLY", .07,
                                           math_node("COSINE", math_node("MULTIPLY", z, 920))))
    phase = nodes.new("ShaderNodeValue")
    phase.name = "CRT startup sweep position"
    distance = math_node("ABSOLUTE", math_node("SUBTRACT", z, phase.outputs[0]))
    sweep = math_node("MAXIMUM", 0, math_node("SUBTRACT", 1, math_node("MULTIPLY", distance, 15)))
    ripple_phase = nodes.new("ShaderNodeValue")
    ripple_phase.name = "Phosphor ripple phase"
    wave = math_node("COSINE", math_node("ADD", math_node("MULTIPLY", radius, 34), ripple_phase.outputs[0]))
    picture = nodes.new("ShaderNodeValue")
    picture.name = "CRT picture startup gain"
    halo = math_node("MULTIPLY", math_node("ADD", .86, math_node("MULTIPLY", .14, wave)), falloff)
    halo = math_node("MULTIPLY", halo, picture.outputs[0])
    brightness = math_node("MULTIPLY", scans, math_node("ADD", halo, math_node("MULTIPLY", sweep, 1.4)))
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1
    mix.inputs[1].default_value = (1.0, .43, .11, 1)
    links.new(brightness, mix.inputs[2])
    links.new(mix.outputs[0], shader.inputs["Emission Color"])
    base_color = shader.inputs["Base Color"]
    for link in list(base_color.links):
        links.remove(link)
    base_color.default_value = (.004, .009, .016, 1)
    shader.inputs["Roughness"].default_value = .24
    for frame, value in ((1, 0), (POWER - 1, 0), (POWER, .55), (223, .84),
                         (231, 1.33), (239, 1.60), (250, 2.25), (288, 2.12)):
        shader.inputs["Emission Strength"].default_value = value
        shader.inputs["Emission Strength"].keyframe_insert("default_value", frame=frame)
    for frame, value in ((1, .58), (POWER, .58), (223, .28), (229, .86), (238, -.19)):
        phase.outputs[0].default_value = value
        phase.outputs[0].keyframe_insert("default_value", frame=frame)
    for frame, value in ((1, 0), (POWER, .05), (223, .06), (226, .22), (231, .76), (239, 1)):
        picture.outputs[0].default_value = value
        picture.outputs[0].keyframe_insert("default_value", frame=frame)
    for frame, value in ((POWER, 0), (288, -11)):
        ripple_phase.outputs[0].default_value = value
        ripple_phase.outputs[0].keyframe_insert("default_value", frame=frame)
    for curve in tree.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    return shader


def light_scene(scene):
    key = scene.objects["Key | warm side"]
    key.name = "CINE · Cool raking key"
    key.data.color = (.48, .68, 1)
    key.data.energy = 220
    key.data.size = 2.25
    aim_at(key, Vector((-2.9, -2.1, 3.05)), Vector((-.48, -.02, .83)))
    fill = scene.objects["Fill | soft front"]
    fill.name = "CINE · Soft teal fill"
    fill.data.color = (.45, .76, .88)
    fill.data.energy = 36
    fill.data.size = 1.8
    aim_at(fill, Vector((2.25, -3.15, 2.34)), Vector((-.55, -.12, .97)))
    rim = scene.objects["Rim | rear"]
    rim.name = "CINE · Blue shoulder rim"
    rim.data.color = (.38, .64, 1)
    rim.data.energy = 251
    rim.data.size = .93
    aim_at(rim, Vector((.30, 1.55, 2.66)), Vector((-.58, -.15, .85)))
    area(scene, "CINE · Wall pool", (-2.8, .91, 2.62), (-1.25, 2.22, 1.67),
         (.20, .48, .70), 57, .91)
    background = scene.world.node_tree.nodes.get("Background")
    if background:
        background.inputs["Color"].default_value = (.11, .18, .28, 1)
        background.inputs["Strength"].default_value = .18
    practical = area(scene, "CINE · CRT practical", (.75, .257, 1.17), (-.44, -.33, 1.12),
                     (1.0, .48, .21), 0, .65, .34)
    bounce = area(scene, "CINE · CRT table spill", (.64, .224, 1.047), (.49, -.12, .71),
                  (1.0, .43, .14), 0, .37, .23)
    for frame, power in ((1, 0), (POWER - 1, 0), (POWER, 12), (224, 20),
                         (232, 21), (240, 25), (250, 122), (262, 149), (288, 146)):
        for lamp, gain in ((practical, 1), (bounce, .22)):
            lamp.data.energy = power * gain
            lamp.data.keyframe_insert("energy", frame=frame)
    add_screen_graph(scene)


def bounding_projection(scene, camera, points):
    pixels = [world_to_camera_view(scene, camera, point) for point in points]
    return [round(value, 2) for value in (
        min(point.x for point in pixels) * 1920, (1 - max(point.y for point in pixels)) * 1080,
        max(point.x for point in pixels) * 1920, (1 - min(point.y for point in pixels)) * 1080)]


def measurement_regions(scene, targets):
    samples = {}
    for frame in (210, 214, 215, 217, POWER, 221, 240, 245, 251, 260, 270, 285):
        scene.frame_set(frame)
        camera = scene.camera
        if frame >= 240:
            _, face, rotation, neck = targets[frame]
            patch = neck + rotation @ Vector((-.172, -.340, .155)) * SCALE
            region = [patch + rotation @ Vector((x, 0, z))
                      for x in (-.057, .057) for z in (-.055, .041)]
            samples[frame] = {"face_px": bounding_projection(scene, camera, region)}
        else:
            cap = scene.objects["PLAY Button"]
            samples[frame] = {"cap_px": bounding_projection(
                scene, camera, [cap.matrix_world @ Vector(point) for point in cap.bound_box])}
    return samples


def enable_denoise(scene):
    # The light blend preserves the baked color and surface detail at the lower TAA budget.
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    bpy.context.view_layer.use_pass_normal = True
    layers = tree.nodes.new("CompositorNodeRLayers")
    denoise = tree.nodes.new("CompositorNodeDenoise")
    denoise.prefilter = "FAST"
    mix = tree.nodes.new("CompositorNodeMixRGB")
    mix.inputs[0].default_value = .25
    output = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(layers.outputs["Image"], denoise.inputs["Image"])
    tree.links.new(layers.outputs["Normal"], denoise.inputs["Normal"])
    tree.links.new(layers.outputs["Image"], mix.inputs[1])
    tree.links.new(denoise.outputs["Image"], mix.inputs[2])
    tree.links.new(mix.outputs["Image"], output.inputs["Image"])


def build(samples):
    source = stop_samples()
    bpy.ops.wm.open_mainfile(filepath=str(INCUMBENT.resolve()))
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.render.fps_base = 1
    scene.frame_start, scene.frame_end = FIRST, LAST
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 22
    scene.render.film_transparent = False
    scene.render.filepath = "//.runtime/frames/"
    scene.use_nodes = False
    if samples < 64:
        enable_denoise(scene)
    targets, witness = build_motion(scene, source)
    build_cameras(scene, targets)
    light_scene(scene)
    regions = measurement_regions(scene, targets)
    scene.frame_set(1)
    scene["_source"] = "Frozen run-i58fatf1 Eevee look / STOP keyed world transforms"
    scene["_stop_source_frame"] = "max(1, timeline frame - 24)"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "take.blend"), compress=True)
    spec = {"schema": "rp4.sn-v-cine.shots/v1", "unit": "SN-V-CINE",
            "frame_count": LAST, "fps": FPS, "resolution": [1920, 1080],
            "frame_ranges": "one-based inclusive", "engine": scene.render.engine,
            "samples": samples, "denoise_mix": .25 if samples < 64 else 0, "cut_frames": [shot["frames"][0] for shot in SHOTS[1:]],
            "screen_axis": "All cameras on the room/front side of the walk and CRT axis",
            "stop_lead_in_frames": LEAD, "hand_contact_frame": CONTACT, "screen_on_frame": POWER,
            "shots": SHOTS, "regions": regions, "press_witness": witness}
    (ROOT / "SHOTS.json").write_text(json.dumps(spec, indent=2) + "\n")


if __name__ == "__main__":
    cli = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    build(int(cli[0]) if cli else 12)
