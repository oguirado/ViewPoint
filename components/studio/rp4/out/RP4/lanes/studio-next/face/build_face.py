"""Build the face and the Reaction performance on the frozen Cine2 scene."""
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent
SCENE = bpy.context.scene
ARM = SCENE.objects["Armature"]
HEAD = ARM.pose.bones["bone_5"]
UP = Vector((0, 0, 1))
FRONT = Vector((-.951, -.309, 0)).normalized()
RIGHT = FRONT.cross(UP)
CENTER = Vector((0, .006, 1.338))
SIDES = ("Right", "Left")
EYES = tuple(f"FACE | {side} eye" for side in SIDES)
RIG = HEAD.bone.matrix_local


def mix_keys(owner, path, channel, keys):
    for frame, value in keys:
        setattr(owner, channel, value)
        owner.keyframe_insert(path, frame=frame)


def smooth(x):
    x = max(0, min(1, x))
    return x*x*(3 - 2*x)


def bell(frame, start, peak, end):
    return smooth((frame-start)/(peak-start)) * (1-smooth((frame-peak)/(end-peak)))


def enamel(name, color, roughness, metallic=0, emission=0):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Coat Weight"].default_value = .25
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = emission
    return material


def anchor_head(obj, rest_location):
    bpy.context.view_layer.update()
    obj.parent = ARM
    obj.parent_type = "BONE"
    obj.parent_bone = HEAD.name
    # Blender's bone-parent origin is the tail. Calibrate it from the evaluated parent.
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    deform = ARM.matrix_world @ HEAD.matrix @ RIG.inverted()
    obj.matrix_parent_inverse = obj.matrix_world.inverted() @ deform
    obj.location = rest_location


def rounded_rectangle(width, height, radius):
    result = []
    for x, y, angle in ((1,1,0), (-1,1,90), (-1,-1,180), (1,-1,270)):
        for i in range(12):
            theta = math.radians(angle + i*90/11)
            result.append((x*(width-radius) + radius*math.cos(theta),
                           y*(height-radius) + radius*math.sin(theta)))
    return result


def surface(x, z):
    # Follow the dome across the entire visor, including the depth of its cheeks.
    return .405 - 1.16*x*x - .49*z - .65*z*z


def panel(name, center_x, center_z, profile, materials, curved):
    vertices = []
    loops = []
    for width, height, radius, depth, _ in profile:
        points = rounded_rectangle(width, height, radius)
        loops.append(list(range(len(vertices), len(vertices) + len(points))))
        for x, z in points:
            normal_depth = surface(center_x+x, center_z+z) if curved else surface(center_x, center_z)
            vertices.append(RIGHT*x + UP*z + FRONT*(depth + normal_depth - surface(center_x, center_z)))
    faces = [tuple(reversed(loops[0]))]
    indexes = [0]
    for outer, inner, spec in zip(loops, loops[1:], profile):
        for i in range(len(outer)):
            k = (i+1) % len(outer)
            faces.append((outer[i], outer[k], inner[k], inner[i]))
            indexes.append(spec[-1])
    polygons = loops[-1]
    for factor in (.66,.33):
        previous = polygons
        width, height, radius, depth, index = profile[-1]
        ring = []
        for x,z in rounded_rectangle(width*factor,height*factor,radius*factor):
            ring.append(len(vertices))
            d = surface(center_x+x,center_z+z) if curved else surface(center_x,center_z)
            vertices.append(RIGHT*x + UP*z + FRONT*(depth+d-surface(center_x,center_z)))
        for i in range(len(previous)):
            k = (i+1) % len(previous)
            faces.append((previous[i],previous[k],ring[k],ring[i]))
            indexes.append(index)
        polygons = ring
    center_index = len(vertices)
    vertices.append(FRONT*profile[-1][3])
    for i, v in enumerate(polygons):
        faces.append((v,polygons[(i+1)%len(polygons)],center_index))
        indexes.append(profile[-1][-1])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [tuple(reversed(face)) for face in faces])
    for material in materials:
        mesh.materials.append(material)
    for poly, index in zip(mesh.polygons, indexes):
        poly.material_index = index
        poly.use_smooth = len(poly.vertices) == 4
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    SCENE.collection.objects.link(obj)
    obj["front_center_vertex"] = center_index
    anchor_head(obj, CENTER + RIGHT*center_x + UP*center_z + FRONT*surface(center_x, center_z))
    return obj


def make_smile():
    name = "FACE | smile phosphor"
    material = enamel(name, (.08,.74,.92), .38, .05, 1.12)
    points = []
    faces = []
    steps = 40
    for side in (-1,1):
        for i in range(steps+1):
            t = -1+2*i/steps
            x = .048*t
            z = -.052+.023*t*t+side*.006*math.sqrt(max(0,1-t*t))
            points.append(RIGHT*x + UP*z + FRONT*(surface(x,z)-surface(0,0)+.057))
    for i in range(steps):
        faces.append((i,steps+1+i,steps+2+i,i+1))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points,[],faces)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name,mesh)
    SCENE.collection.objects.link(obj)
    anchor_head(obj,CENTER+FRONT*surface(0,0))
    # An output on the same dark display, only in the Reaction.
    for frame,scale in ((1,0),(247,0),(253,.12),(258,.86),(261,1),(269,1),(277,.70),(288,.60)):
        obj.scale = (scale,scale,1)
        obj.keyframe_insert("scale",frame=frame)


def make_face():
    frame = enamel("FACE | graphite ceramic frame", (.015,.044,.052), .26, .52)
    bevel = enamel("FACE | anodized teal bevel", (.027,.182,.183), .30, .69)
    glass = enamel("FACE | dark instrument glass", (.006,.015,.023), .28, .23)
    well = enamel("FACE | eye recess", (.009,.079,.093), .30, .38)
    lens = enamel("FACE | aqua phosphor", (.075,.69,.88), .28, .14, .75)
    panel("FACE | curved instrument visor", 0, 0, [
        (.238,.105,.056,-.018,0), (.247,.109,.061,.017,0),
        (.244,.107,.060,.028,1), (.234,.097,.053,.037,1),
        (.220,.085,.047,.039,2), (.212,.079,.044,.038,2),
    ], [frame,bevel,glass], True)
    for sign, name in zip((-1,1), EYES):
        x = sign*.104
        panel(name + " recess", x, .008, [
            (.042,.049,.028,.037,0), (.040,.047,.027,.047,0),
            (.035,.042,.026,.050,0),
        ], [well], True)
        eye = panel(name, x, .008, [
            (.030,.036,.028,.049,0), (.033,.039,.031,.057,0),
            (.030,.036,.029,.064,0),
        ], [lens], True)
        for f, openness in ((1,.88),(218,.88),(219,.97),(233,1.08),(240,1.09),
                            (248,1.10),(254,1.27),(258,1.31),(261,.88),(265,.53),
                            (268,.60),(274,1.07),(288,1.00)):
            eye.scale = (1, 1, openness)
            eye.keyframe_insert("scale", frame=f)
        # A grin passes through the eyes on the landing. The arc is anchored to the same lens.
        eye.shape_key_add(name="Neutral")
        smile = eye.shape_key_add(name="Joy")
        for item in smile.data:
            u = item.co.dot(RIGHT)
            z = item.co.z
            item.co += UP*(.015 - .023*(u/.033)**2 - .11*z)
        mix_keys(smile, "value", "value", [(1,0),(258,0),(265,1),(270,1),(277,0),(288,0)])
    make_smile()
    shader = lens.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    for f, strength in ((1,.75),(218,.75),(219,1.18),(227,1.32),(240,1.36),
                        (248,1.52),(255,2.70),(262,2.54),(274,1.96),(288,1.80)):
        shader.default_value = strength
        shader.keyframe_insert("default_value", frame=f)


def pose_snapshot():
    source = {}
    for frame in list(range(1,55)) + list(range(240,289)):
        SCENE.frame_set(frame)
        source[frame] = (HEAD.rotation_quaternion.copy(), HEAD.matrix.copy())
    return source


def turn_head(source):
    camera = SCENE.objects["CINE E · Reaction"]
    camera.rotation_mode = "QUATERNION"
    # Replace only the Reaction camera's animation.
    camera.animation_data_clear()
    camera.data.animation_data_clear()
    screen = SCENE.objects["CRT Screen"]
    for frame, (rotation, pose) in source.items():
        SCENE.frame_set(frame)
        deform = ARM.matrix_world @ pose @ RIG.inverted()
        if frame < 55:
            pulse = bell(frame, 8, 29, 51)
            if pulse == 0:
                continue
            look = screen.matrix_world.translation - deform @ CENTER
            look.z = 0
            pitch_axis = UP.cross(look.normalized())
            roll_axis = look.normalized()
            inverse = (ARM.matrix_world @ pose).to_quaternion().inverted()
            change = Quaternion(inverse @ pitch_axis, math.radians(9)*pulse)
            change = change @ Quaternion(inverse @ roll_axis, math.radians(10)*pulse)
        else:
            crouch = bell(frame, 243, 250, 255)
            lift = bell(frame, 251, 259, 267)
            landing = bell(frame, 263, 268, 276)
            rebound = bell(frame, 268, 274, 283)
            ARM.location.z = -.026*crouch + .106*lift - .034*landing + .024*rebound
            ARM.keyframe_insert("location", frame=frame)
            glance = 1-smooth((frame-240)/13)
            change = Quaternion(RIG.to_quaternion().inverted() @ UP,
                                math.radians(12*glance - 5*lift))
            change = change @ Quaternion(RIG.to_quaternion().inverted() @ RIGHT,
                                            math.radians(4*crouch - 9*lift + 4*landing))
        HEAD.rotation_quaternion = rotation @ change
        HEAD.keyframe_insert("rotation_quaternion", frame=frame)
        bpy.context.view_layer.update()
        # Pivot around the lower gimbal seat so an extra tilt does not raise the shell off the neck.
        anchor = RIG.inverted() @ Vector((0,.003,1.171))
        adjusted = HEAD.matrix.copy()
        adjusted.translation += (pose @ anchor) - (adjusted @ anchor)
        HEAD.location = ARM.convert_space(pose_bone=HEAD, matrix=adjusted,
                                         from_space="POSE", to_space="LOCAL").translation
        HEAD.keyframe_insert("location", frame=frame)
    ARM.location.z = 0
    ARM.keyframe_insert("location", frame=239)
    for frame in range(240,289):
        SCENE.frame_set(frame)
        motion = smooth((frame-240)/48)
        deform = ARM.matrix_world @ HEAD.matrix @ RIG.inverted()
        gaze_point = deform @ (CENTER + FRONT*.432)
        normal = (deform.to_3x3() @ FRONT).normalized()
        normal.z = 0
        # Stay room-side of the character/CRT axis and preserve the screen-right eyeline.
        azimuth = math.radians(-34 + 6*motion)
        horizontal = Quaternion(UP, azimuth) @ normal.normalized()
        distance = 3.29 - .31*motion
        base_height = 1.275 + .026*motion
        camera.location = Vector((gaze_point.x,gaze_point.y,base_height)) + horizontal*distance
        target = Vector((gaze_point.x,gaze_point.y,1.275 + .026*motion + .22*(gaze_point.z-1.19)))
        target += UP.cross(horizontal)*.105
        pointing = (target-camera.location).normalized()
        camera.rotation_quaternion = pointing.to_track_quat("-Z","Y")
        camera.data.dof.focus_distance = (gaze_point-camera.location).dot(pointing)
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_quaternion", frame=frame)
        camera.data.keyframe_insert("dof.focus_distance", frame=frame)


def bend_antennae():
    for sign, side in zip((-1,1), SIDES):
        origin = Vector((sign*.218,.006,1.532))
        axis = Vector((sign*.44,.018,.898)).normalized()
        spring = Quaternion(FRONT, math.radians(16*sign)) @ Quaternion(RIGHT, math.radians(12))
        for part in ("machined stem","rounded star"):
            obj = SCENE.objects[f"{side} antenna | {part}"]
            obj.shape_key_add(name="Rest")
            flex = obj.shape_key_add(name="Follow-through")
            flex.slider_min = -1
            for point in flex.data:
                offset = point.co-origin
                fraction = max(0, min(1, (offset.dot(axis)-.023)/.19))
                point.co += (spring @ offset-offset)*(fraction**1.4)
            d = 0 if side == "Right" else 1
            mix_keys(flex, "value", "value", [
                (1,0),(240,0),(252,-.08),(257,-.70),(260+d,-.48),
                (263+d,.94),(266+d,.62),(270+d,-.63),(274+d,.36),
                (278+d,-.19),(284,.045),(288,0),
            ])


def main():
    source = pose_snapshot()
    SCENE.frame_set(1)
    make_face()
    bend_antennae()
    turn_head(source)
    SCENE.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    SCENE.render.filepath = "//.runtime/frames/"
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/"take.blend"), compress=True)


if __name__ == "__main__":
    main()
