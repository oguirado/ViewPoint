"""Build layout_pkg.blend from the same arrays the search used (run: blender -b --factory-startup --python this).

Collections: SN_SET (static SET + floor + room), SN_CAP (moving cap + glyph), SN_PROXY (dimensioned
robot with the frozen stub motion baked per frame), SN_LIGHTS, SN_CAMERAS (delivered), SN_CONTROLS.
Every proxy object carries `sn_part` (mask class) and `sn_role`; cameras carry no animation data.
"""
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

LEAF = Path(__file__).resolve().parent
sys.path.insert(0, str(LEAF))
import snlayout_model as M  # noqa: E402

OUT = Path(sys.argv[sys.argv.index("--") + 1]).resolve() if "--" in sys.argv else LEAF / "layout_pkg.blend"
MOVING = ("Glove", "Forearm", "Upper arm", "Leg", "Boot", "Torso", "Dome", "PLAY cap", "PLAY glyph")
CLAY = {  # part -> (rgb, roughness); values are linear albedo
    "bg_floor": ((0.20, 0.20, 0.21), 0.92), "bg_wall": ((0.34, 0.37, 0.41), 0.95), "set": ((0.30, 0.31, 0.33), 0.55),
    "screen": ((0.012, 0.016, 0.018), 0.25), "body": ((0.70, 0.70, 0.68), 0.62), "arm": ((0.50, 0.50, 0.49), 0.62),
    "hand": ((0.38, 0.37, 0.36), 0.66), "cap": ((0.78, 0.55, 0.21), 0.52), "glyph": ((0.02, 0.02, 0.02), 0.5),
}


def load(path):
    return json.loads((LEAF / path).read_text())


def principled(name, rgb, roughness):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*rgb, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    return mat


def emission(name, colour, strength=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.remove(tree.nodes["Principled BSDF"])
    node = tree.nodes.new("ShaderNodeEmission")
    node.inputs["Color"].default_value = (*colour, 1.0)
    node.inputs["Strength"].default_value = strength
    tree.links.new(node.outputs["Emission"], tree.nodes["Material Output"].inputs["Surface"])
    return mat


def collection(name, parent=None):
    coll = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(coll)
    return coll


def add_object(prim, coll, mats, moving):
    mesh = bpy.data.meshes.new(prim.name)
    mesh.from_pydata([tuple(v) for v in prim.verts], [], [tuple(int(i) for i in f) for f in prim.faces])
    mesh.update()
    if prim.smooth:
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    obj = bpy.data.objects.new(prim.name, mesh)
    coll.objects.link(obj)
    world = Matrix([list(row) for row in prim.matrix])
    obj.matrix_world = world
    obj.rotation_mode = "QUATERNION"
    for mat in mats:
        mesh.materials.append(mat)
    if prim.bevel:
        bevel = obj.modifiers.new("Edge radius", "BEVEL")
        bevel.width = prim.bevel
        bevel.segments = 3
        bevel.limit_method = "ANGLE"
        bevel.angle_limit = math.radians(40)
    role = prim.role or ("floor" if prim.name == "Floor" else "wall" if "wall" in prim.name or "skirting" in prim.name else "set")
    obj["sn_part"] = M.PART_NAME[prim.part]
    obj["sn_role"] = ("glyph" if prim.name == "PLAY glyph" else prim.role or role)
    obj["sn_moving"] = moving
    obj["sn_triangles"] = len(prim.faces)
    return obj


def clay_key(prim):
    if prim.name == "PLAY glyph":
        return "glyph"
    if prim.name in ("Floor",):
        return "bg_floor"
    if "wall" in prim.name or "skirting" in prim.name:
        return "bg_wall"
    return M.PART_NAME[prim.part]


def area_light(name, coll, position, target, power, size, tint):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.shape = "DISK"
    data.size = size
    data.color = tint
    try:                                   # Eevee-legacy contact shadows; no-op where the RNA lacks it
        data.use_contact_shadow = True
        data.contact_shadow_distance = 0.35
        data.contact_shadow_bias = 0.02
        data.contact_shadow_thickness = 0.06
    except AttributeError:
        pass
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    obj.location = position
    obj.rotation_euler = (Vector(target) - Vector(position)).to_track_quat("-Z", "Y").to_euler()
    return obj


def camera_object(spec, coll):
    data = bpy.data.cameras.new(spec["name"])
    data.lens = spec["lens"]
    data.sensor_width = M.SENSOR_MM
    data.sensor_fit = "HORIZONTAL"
    data.clip_start, data.clip_end = 0.06, 60.0
    data.dof.use_dof = False
    obj = bpy.data.objects.new(spec["name"], data)
    coll.objects.link(obj)
    cam = M.camera_from_spec(spec) if hasattr(M, "camera_from_spec") else None
    if cam is None:
        import sweep
        cam = sweep.camera_from_spec(spec)
    pos, rot = cam["pos"], cam["rot"]
    obj.location = tuple(float(v) for v in pos)
    quat = Matrix([list(r) for r in rot]).to_quaternion()
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = quat
    obj["sn_theta_deg"] = spec.get("theta")
    obj["sn_elev_deg"] = spec.get("elev")
    obj["sn_frozen"] = True
    return obj


def bake(prims_by_frame, objects):
    """Dense per-frame keys: location + quaternion (rigid parts only)."""
    previous = {}
    for frame, prims in sorted(prims_by_frame.items()):
        for prim in prims:
            obj = objects.get(prim.name)
            if obj is None or not obj["sn_moving"]:
                continue
            world = Matrix([list(row) for row in prim.matrix])
            quat = world.to_quaternion()
            old = previous.get(prim.name)
            if old is not None and quat.dot(old) < 0:
                quat = -quat
            previous[prim.name] = quat
            obj.location = world.to_translation()
            obj.rotation_quaternion = quat
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_quaternion", frame=frame)
    for obj in objects.values():
        if obj.animation_data and obj.animation_data.action:
            for curve in obj.animation_data.action.fcurves:
                for key in curve.keyframe_points:
                    key.interpolation = "LINEAR"


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    cameras = load("CAMERAS.json")
    motion = load("metrics/FROZEN_MOTION.json")["motion"]
    motion["name"] = "PERF_STUB_v1_frozen"

    mats = {key: principled(f"SN clay {key}", *value) for key, value in CLAY.items()}
    screen = mats["screen"]
    shader = screen.node_tree.nodes["Principled BSDF"]
    shader.inputs["Emission Color"].default_value = (0.25, 0.90, 0.62, 1.0)
    strength = shader.inputs["Emission Strength"]
    for frame, value in ((1, 0.0), (motion["screen_on"] - 1, 0.0), (motion["screen_on"], 1.8), (M.LAST_FRAME, 1.8)):
        strength.default_value = value
        strength.keyframe_insert("default_value", frame=frame)
    for curve in screen.node_tree.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "CONSTANT"
    for part, colour in M.ID_COLOUR.items():
        mats[f"id_{M.PART_NAME[part]}"] = emission(f"SN id {M.PART_NAME[part]}", colour)
        mats[f"id_{M.PART_NAME[part]}"].use_fake_user = True

    colls = {name: collection(name) for name in ("SN_SET", "SN_CAP", "SN_PROXY", "SN_LIGHTS", "SN_CAMERAS", "SN_CONTROLS")}
    static = M.build_set()
    objects = {}
    for prim in static:
        coll = colls["SN_SET"]
        add_object(prim, coll, [mats[clay_key(prim)]], False)
        objects[prim.name] = bpy.data.objects[prim.name]
    frames = range(1, M.LAST_FRAME + 1)
    prims_by_frame = {}
    for frame in frames:
        pose = M.motion_pose(motion, frame)
        prims_by_frame[frame] = M.cap_primitives(M.cap_travel_at(motion, frame)) + M.robot_primitives(pose)
    for prim in prims_by_frame[1]:
        coll = colls["SN_CAP"] if prim.name.startswith("PLAY") else colls["SN_PROXY"]
        add_object(prim, coll, [mats[clay_key(prim)]], True)
        objects[prim.name] = bpy.data.objects[prim.name]
    bake(prims_by_frame, objects)

    # light rig fixed to the master azimuth: key 30 deg left of camera, fill 30 deg right, rim behind
    theta = cameras["delivered"]["CAM_M"]["theta"]
    focus = (0.15, 0.05, 0.95)

    def orbit(azimuth, elev, dist):
        t, e = math.radians(azimuth), math.radians(elev)
        return (focus[0] + dist * math.sin(t) * math.cos(e), focus[1] - dist * math.cos(t) * math.cos(e), focus[2] + dist * math.sin(e))

    area_light("SN Key | warm", colls["SN_LIGHTS"], orbit(theta - 30, 50, 4.2), focus, 620.0, 1.0, (1.0, 0.87, 0.72))
    area_light("SN Fill | cool", colls["SN_LIGHTS"], orbit(theta + 36, 22, 4.6), focus, 170.0, 2.6, (0.74, 0.84, 1.0))
    area_light("SN Rim | rear", colls["SN_LIGHTS"], orbit(theta + 148, 46, 4.0), focus, 330.0, 1.3, (0.64, 0.84, 1.0))
    world = bpy.data.worlds.new("SN world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.36, 0.42, 0.50, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.10
    scene.world = world

    for name, spec in cameras["delivered"].items():
        camera_object(spec, colls["SN_CAMERAS"])
    for name, spec in cameras["controls"].items():
        obj = camera_object(dict(spec, name=name), colls["SN_CONTROLS"])
        obj["sn_frozen"] = not ("fixed" in spec and not spec["fixed"])
        obj.hide_render = True
        obj.hide_viewport = True
    scene.camera = bpy.data.objects["CAM_M"]

    scene.frame_start, scene.frame_end = 1, M.LAST_FRAME
    scene.render.fps, scene.render.fps_base = M.FPS, 1.0
    scene.render.resolution_x, scene.render.resolution_y = M.W_PX, M.H_PX
    scene.render.resolution_percentage = 100
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 256            # this Blender build has no OpenImageDenoiser; clean by sample count
    scene.cycles.use_denoising = False
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.cycles.max_bounces = 6
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.eevee.taa_render_samples = 64
    try:
        scene.eevee.use_gtao = True
        scene.eevee.gtao_distance = 0.18
        scene.eevee.use_soft_shadows = True
    except AttributeError:
        pass
    for name, frame in M.MARKERS.items():
        scene.timeline_markers.new(name, frame=frame)
    scene["sn_layout_schema"] = "rp4.sn-layout/v1"
    scene["sn_unit"] = "SN-C-LAYOUT"
    scene["sn_frozen_motion"] = motion["name"]
    scene["sn_gates_sha256"] = load("CAMERAS.json")["gates_sha256"]
    scene["sn_contact_point"] = list(motion["contact_point"])
    scene["sn_cap_rest"] = list(map(float, M.CAP_REST))
    scene["sn_cap_axis"] = list(map(float, M.CAP_AXIS))
    scene["sn_cap_travel_m"] = M.CAP_TRAVEL
    scene["sn_motion"] = json.dumps(motion, sort_keys=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), compress=False)
    tri = sum(int(o["sn_triangles"]) for o in objects.values() if "sn_triangles" in o)
    print(json.dumps({"built": str(OUT), "objects": len(objects), "triangles": tri,
                      "keyed_objects": sum(1 for o in objects.values() if o.animation_data and o.animation_data.action)}))


if __name__ == "__main__":
    main()
