"""Bake the two authored rails into a local copy of the locked performance."""
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shot_geometry import (CUTS, RAILS, ROOT, capture_performance, focus_for,
                           virtual_camera)

scene = bpy.context.scene
markers = sorted((m.frame, m.camera) for m in scene.timeline_markers if m.camera)
if tuple(frame for frame, _ in markers) != CUTS:
    raise RuntimeError("U1b cut markers changed")
for start, camera in markers:
    if start not in RAILS:
        continue
    config = RAILS[start]
    if camera.data.users != 1 or camera.constraints or camera.parent:
        raise RuntimeError(f"camera animation is not independently writable: {camera.name}")
    camera.animation_data_clear()
    camera.data.animation_data_clear()
    camera.rotation_mode = "QUATERNION"
    camera.data.lens = config["lens_mm"]
    camera.data.shift_x = camera.data.shift_y = 0
    camera.data.dof.use_dof = True
    camera.data.dof.focus_object = None
    camera.data.dof.aperture_fstop = config["fstop"]
    poses = []
    for frame in range(start, config["end"] + 1):
        row = capture_performance(scene, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        view = virtual_camera(camera, graph, frame, start)
        _, _, _, distance = focus_for(frame, start, view, row)
        pose = view.world_from_camera
        orientation = pose.to_quaternion()
        if poses and orientation.dot(poses[-1][2]) < 0:
            orientation.negate()
        poses.append((frame, pose.translation, orientation, distance))
    for frame, position, orientation, distance in poses:
        camera.location = position
        camera.rotation_quaternion = orientation
        camera.data.dof.focus_distance = distance
        for attribute in ("location", "rotation_quaternion"):
            camera.keyframe_insert(data_path=attribute, frame=frame, group="U3 camera rail")
        camera.data.keyframe_insert(data_path="dof.focus_distance", frame=frame, group="U3 focus")
    for action in (camera.animation_data.action, camera.data.animation_data.action):
        for curve in action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"

# Preserve the production compositing chain. Only the two required eye
# mattes are exported for the changed shots. Nothing writes into U1b.
output = scene.node_tree.nodes["VIEW | coverage output"]
for slot, socket in reversed(list(zip(output.file_slots, output.inputs))):
    if slot.path not in ("eye-right-", "eye-left-"):
        output.file_slots.remove(socket)
output.base_path = "//.runtime/mattes/"
scene.render.filepath = "//.runtime/beauty/"
scene.frame_set(1)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "take.blend"), compress=True)
