"""Render the production scene on CPU and sample the exact evaluated state."""
from fractions import Fraction
import json
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DIMENSIONS, FRAMES, ROOT, SCENE, SOURCE, SUBJECTS, VARIANTS, VIEW
from common import canonical, digest, write_json
from hashlib import sha256
from scope import GIB, available, closed_window

sys.path.insert(0, str(SOURCE))
from face_axis import ArmWitness, landmark, measure_rest, mesh_points, move_in_rest, rest_geometry
from rig_contract import ARMATURE, DOME, EYES, FACE_MESHES, HEAD, JEWELS, VISOR, flatten
from scene_adapter import capture
from scene_gate import shift_eye, yaw_visor
from render_take import software_renderer

sys.path.insert(0, str(VIEW.parent))
from view import Optics, Raster, Unresolved, View


class OrthographicOptics(Optics):
    """Use Blender's calibrated ortho matrix with U2's aperture and pixel mapping."""

    def __init__(self, base, matrix):
        super().__init__(**vars(base))
        object.__setattr__(self, "matrix", matrix)

    def projection(self, film):
        return self.matrix


def checkpoint():
    memory = available()
    night = closed_window()
    if night or memory < 20 * GIB:
        print(json.dumps({
            "reason": "Toro window" if night else "RAM checkpoint",
            "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
            "next_command": ["python3", "scope.py", "render", "../view-u1b/take.blend",
                             "--python", "render.py"],
        }), flush=True)
        raise RuntimeError("render checkpoint refused")
    return memory


def move_ocular_bones(scene, sides, correction):
    rig = scene.objects[ARMATURE]
    local = rig.matrix_world.inverted() @ correction @ rig.matrix_world
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for side in sides:
            bone = rig.data.edit_bones[EYES[side][0]]
            bone.transform(local)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


def prepare_variant(scene, variant):
    rig = scene.objects[ARMATURE]
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    center, forward, lateral, up, _, _ = rest_geometry(scene)
    transform = Matrix.Identity(4)
    if variant == "visor_rotated_toward_arm":
        _, transform = yaw_visor(scene)
        for name in FACE_MESHES:
            move_in_rest(scene.objects[name], transform)
        move_ocular_bones(scene, EYES, transform)
    elif variant == "asymmetric_eye_centres":
        _, transform = shift_eye(scene)
        move_ocular_bones(scene, ("Right",), transform)
    bpy.context.view_layer.update()
    measured = measure_rest(scene)
    rest_head = (rig.matrix_world @ rig.data.bones[HEAD].matrix_local).copy()
    rig.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    return (center, forward, lateral, up, rest_head), measured, flatten(transform)


def head_delta(scene, graph, rest_head):
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    return rig.matrix_world @ rig.pose.bones[HEAD].matrix @ rest_head.inverted()


def front_camera(scene, basis):
    graph = bpy.context.evaluated_depsgraph_get()
    center, forward, _, up, rest_head = basis
    delta = head_delta(scene, graph, rest_head)
    center = delta @ center
    forward = (delta.to_3x3() @ forward).normalized()
    up = (delta.to_3x3() @ up).normalized()
    right = up.cross(forward).normalized()
    up = forward.cross(right).normalized()
    data = bpy.data.cameras.new("SN-VIEW-NEG | same-pose orthographic")
    data.type = "ORTHO"
    data.ortho_scale = 1.40
    camera = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(camera)
    pose = Matrix((right, up, forward)).transposed().to_4x4()
    pose.translation = center + 3.2 * forward
    camera.matrix_world = pose
    return camera


def mask_outputs(scene, directory):
    tree = scene.node_tree
    original = tree.nodes["VIEW | coverage output"]
    original.mute = True
    original.base_path = str(directory)
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.base_path = str(directory)
    output.format.file_format = "PNG"
    output.format.color_mode = "BW"
    output.format.color_depth = "16"
    output.file_slots.remove(output.inputs[0])
    groups = {
        "visor": (VISOR,),
        "eye-right": (EYES["Right"][1],),
        "eye-left": (EYES["Left"][1],),
        "dome": (DOME,),
        "face-region": (*FACE_MESHES, *JEWELS, *(name for _, name in EYES.values())),
    }
    nodes = [output]
    for key, names in groups.items():
        node = tree.nodes.new("CompositorNodeCryptomatteV2")
        nodes.append(node)
        node.layer_name = f"{scene.view_layers[0].name}.CryptoObject"
        node.matte_id = ",".join(names)
        output.file_slots.new(f"{key}-")
        tree.links.new(node.outputs["Matte"], output.inputs[-1])
    return nodes


def make_view(scene, graph):
    raster = Raster.from_scene(scene)
    camera = scene.camera.evaluated_get(graph)
    if camera.data.type == "ORTHO":
        matrix = camera.calc_matrix_camera(graph, x=raster.width, y=raster.height,
                                           scale_x=raster.pixel_aspect_x, scale_y=raster.pixel_aspect_y)
        optics = OrthographicOptics(Optics.from_camera(camera.data), matrix)
        view = View.build(camera.name, camera.matrix_world, optics, raster)
    else:
        view = View.from_object(scene.camera, graph, raster)
    if isinstance(view, Unresolved):
        raise ValueError(view.reason)
    return view


def projection(view, scene, graph, name, world=None):
    obj = scene.objects[name]
    point = landmark(obj, graph) if world is None else world
    pixel = view.project(point).pixel
    if pixel is None:
        raise ValueError(f"unprojectable landmark {name}")
    measured = view.project(point)
    native = world_to_camera_view(scene, scene.camera.evaluated_get(graph), point)
    reference = (native.x * DIMENSIONS[0], (1 - native.y) * DIMENSIONS[1])
    error = (Vector(pixel) - Vector(reference)).length
    if error > .005:
        raise ValueError(f"projection disagreement {name}: {error} px")
    points = [view.project(p).pixel for p in mesh_points(obj, graph)]
    points = [xy for xy in points if xy is not None]
    x, y = zip(*points)
    return {
        "object": name, "world_m": list(point), "projected_px": pixel,
        "depth_m": measured.depth_m, "projection_status": measured.status,
        "projected_bbox_px": [min(x), min(y), max(x), max(y)],
        "blender_projection_residual_px": error,
    }


def state(scene, native, key, basis, rest, witness):
    current = capture(scene, native, witness)
    graph = bpy.context.evaluated_depsgraph_get()
    view = make_view(scene, graph)
    camera = view.to_record()
    camera.update(camera_id=view.name, frame=native, sample_key=key, schema="rp4.sn-view-neg.camera/v1")
    camera["raster"]["crop"] = view.raster.bounds
    matrix = view.projection_matrix
    w, h = view.raster.size
    if view.optics.type == "ORTHO":
        camera["optics"]["ortho_scale_m"] = scene.camera.data.ortho_scale
        cx, cy = (1 + matrix[0][3]) * w / 2, (1 - matrix[1][3]) * h / 2
        unit = "pixels_per_meter"
    else:
        cx, cy = (1 - matrix[0][2]) * w / 2, (1 + matrix[1][2]) * h / 2
        unit = "pixels"
    camera["intrinsics"] = {"scale_xy": [matrix[0][0] * w / 2, matrix[1][1] * h / 2],
                            "principal_px": [cx, cy], "scale_unit": unit}
    center, forward, lateral, up, rest_head = basis
    delta = head_delta(scene, graph, rest_head)
    center = delta @ center
    points = {"visor": projection(view, scene, graph, VISOR),
              "dome": projection(view, scene, graph, DOME, center)}
    for side, (_, name) in EYES.items():
        points[f"eye-{side.lower()}"] = projection(view, scene, graph, name)
    current["face_axis"].update(
        neutral=rest, head_center_m=list(center),
        head_up_world=list((delta.to_3x3() @ up).normalized()),
        head_sagittal_normal_world=list((delta.to_3x3() @ lateral).normalized()),
        head_rest_forward_transported_world=list((delta.to_3x3() @ forward).normalized()),
    )
    return current, camera, points


def main():
    scene_hash = digest(SCENE)
    if digest(Path(bpy.data.filepath)) != scene_hash:
        raise ValueError("unexpected scene parent")
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    allowed = {int(arg) for arg in args} if args else set(FRAMES)
    if not allowed or not allowed <= set(FRAMES):
        raise ValueError("unknown frame key")
    # Render the two M1 occurrences first, followed by the other delivery samples.
    for variant in VARIANTS:
        bpy.ops.wm.open_mainfile(filepath=str(SCENE), load_ui=False, use_scripts=False)
        scene = bpy.context.scene
        if (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
            scene.render.engine, scene.render.use_border) != (*DIMENSIONS, 100, "BLENDER_EEVEE", False):
            raise ValueError("unexpected source raster or renderer")
        scene.frame_set(1)
        basis, rest, correction = prepare_variant(scene, variant)
        witness = ArmWitness(scene)
        base = ROOT / variant
        for key in FRAMES:
            if key not in allowed:
                continue
            folder = ROOT / ".runtime" / variant / f"{key:04d}"
            if (folder / "render.json").exists():
                continue
            mem = checkpoint()
            start = time.monotonic()
            native = key or 1
            scene.frame_set(native)
            original_camera = scene.camera
            markers = [marker for marker in scene.timeline_markers if marker.camera]
            marker_cameras = [marker.camera for marker in markers]
            if key == 0:
                front = front_camera(scene, basis)
                for marker in markers:
                    marker.camera = front
                scene.camera = front
            try:
                facts, camera, points = state(scene, native, key, basis, rest, witness)
                graph = bpy.context.evaluated_depsgraph_get()
                lights = {obj.name: [flatten(obj.matrix_world), obj.data.energy, list(obj.data.color)]
                          for obj in (item.evaluated_get(graph) for item in scene.objects)
                          if obj.type == "LIGHT"}
                name = f"{key:04d}"
                folder.mkdir(parents=True, exist_ok=True)
                nodes = mask_outputs(scene, folder)
                scene.render.filepath = str(folder / "beauty.png")
                bpy.ops.render.render(write_still=True)
                renderer = software_renderer()
                for subject in SUBJECTS:
                    if not (folder / f"{subject}-{native:04d}.png").is_file():
                        raise ValueError(f"missing Cryptomatte output {subject}")
                beauty = base / "frames" / f"{name}.png"
                beauty.parent.mkdir(parents=True, exist_ok=True)
                (folder / "beauty.png").replace(beauty)
                facts_path = base / "facts" / f"{name}.json"
                camera_path = base / "camera" / f"{name}.json"
                write_json(facts_path, facts)
                write_json(camera_path, camera)
                files = {"beauty": beauty, "facts": facts_path, "camera": camera_path,
                         **{f"coverage_{subject}": folder / f"{subject}-{native:04d}.png"
                            for subject in SUBJECTS}}
                write_json(folder / "render.json", {
                    "key": key, "frame": native, "renderer": renderer, "scene_sha256": scene_hash,
                    "variant": variant, "rest_geometry": rest, "rest_mutation_matrix": correction,
                    "landmarks": points, "camera_id": camera["camera_id"],
                    "render_seconds": round(time.monotonic() - start, 3), "mem_available_bytes": mem,
                    "samples": scene.eevee.taa_render_samples, "blender_version": bpy.app.version_string,
                    "file_sha256": {role: digest(path) for role, path in files.items()},
                    "light_state_sha256": sha256(canonical(lights)).hexdigest(),
                    "time_base": list((Fraction(str(scene.render.fps_base)) /
                                       scene.render.fps).as_integer_ratio()),
                    "blender_build_hash": bpy.app.build_hash.decode(),
                })
                print(f"SN-VIEW-NEG {variant} {name} complete", flush=True)
            finally:
                for marker, camera_object in zip(markers, marker_cameras):
                    marker.camera = camera_object
                scene.camera = original_camera
                if key == 0:
                    bpy.data.objects.remove(front, do_unlink=True)
                # Remove the local pass nodes and leave the production beauty graph intact.
                if 'nodes' in locals():
                    for node in nodes:
                        scene.node_tree.nodes.remove(node)
                    del nodes


if __name__ == "__main__":
    main()
