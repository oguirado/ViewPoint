"""Render a front orthographic rest-pose calibration using the production mesh."""
import hashlib
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from face_axis import rest_geometry
from render_take import software_renderer, checkpoint
from rig_contract import ARMATURE, DOME, EYES, FACE_MESHES, JEWELS

SIZE = 768
ORTHO_SCALE_M = 1.05


def camera_for_rest(scene):
    center, forward, _, up, visor, _ = rest_geometry(scene)
    camera = bpy.data.objects.new("U1B neutral front camera", bpy.data.cameras.new("U1B front ortho"))
    scene.collection.objects.link(camera)
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = ORTHO_SCALE_M
    camera.location = center + 3.2 * forward
    camera.rotation_euler = (-forward).to_track_quat("-Z", "Y").to_euler()
    for marker in scene.timeline_markers:
        if marker.camera is not None:
            marker.camera = camera
    scene.camera = camera
    bpy.context.view_layer.update()
    return center, visor, camera


def coordinates(scene, point, camera):
    px = world_to_camera_view(scene, camera, point)
    return [px.x * SIZE, (1 - px.y) * SIZE]


def main():
    checkpoint()
    scene = bpy.context.scene
    scene.frame_set(1)
    scene.objects[ARMATURE].data.pose_position = "REST"
    bpy.context.view_layer.update()
    center, visor, camera = camera_for_rest(scene)
    keep = {DOME, *FACE_MESHES, *JEWELS, *(obj for _, obj in EYES.values())}
    for obj in scene.objects:
        if obj.type not in {"LIGHT", "CAMERA", "ARMATURE"} and obj.name not in keep:
            obj.hide_render = True
    render = scene.render
    render.resolution_x = render.resolution_y = SIZE
    render.resolution_percentage = 100
    render.filepath = str(ROOT / "front-calibration.png")
    scene.eevee.use_motion_blur = False
    tree = scene.node_tree
    output = tree.nodes["VIEW | coverage output"]
    output.base_path = str(ROOT / ".runtime")
    for slot in output.file_slots:
        slot.path = f"front-{slot.path}"
    bpy.ops.render.render(write_still=True)
    renderer = software_renderer()
    mapping = {}
    for file in [Path(render.filepath), *sorted((ROOT / ".runtime").glob("front-*-0001.png"))]:
        mapping[str(file.relative_to(ROOT))] = hashlib.sha256(file.read_bytes()).hexdigest()
    (ROOT / "evidence" / "front-render.json").write_text(json.dumps({
        "scene_sha256": hashlib.sha256(Path(bpy.data.filepath).read_bytes()).hexdigest(),
        "renderer": renderer, "size_px": [SIZE, SIZE], "ortho_scale_m": ORTHO_SCALE_M,
        "rest_head_yaw_deg": 0.0, "visor_xy_px": coordinates(scene, visor, camera),
        "dome_center_projection_px": coordinates(scene, center, camera), "files": mapping,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
