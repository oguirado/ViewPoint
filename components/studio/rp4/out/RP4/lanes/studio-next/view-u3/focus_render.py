"""Render slanted-edge witnesses at the hero camera's measured surface depths."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import checkpoint, render_image, sha, software_renderer
from measure import snapshot
from shot_geometry import ROOT, cast, circle_of_confusion

SAMPLES = 48


def shader(name, intensity):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (intensity, intensity, intensity, 1)
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return material


def edge(scene, view, label, pixel, depth, materials):
    # A subpixel slanted edge permits a supersampled edge spread estimate.
    width, height = view.raster.size
    x = min(width - 49, max(49, pixel[0]))
    y = min(height - 49, max(49, pixel[1]))
    forward = -view.world_from_camera.to_3x3().col[2]

    def position(dx, dy):
        ray = view.ray((x + dx, y + dy))
        return ray.origin + ray.direction * (depth / forward.dot(ray.direction))

    for left, offsets, material in (
            (True, [(-42, -42), (-9.24, -42), (9.24, 42), (-42, 42)], materials[0]),
            (False, [(-9.24, -42), (42, -42), (42, 42), (9.24, 42)], materials[1])):
        name = f"{label} edge {'dark' if left else 'light'}"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([position(dx, dy) for dx, dy in offsets], [], [(0, 1, 2, 3)])
        mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
    return [x, y]


def background_depth(scene, graph, view):
    for y in (200, 300, 450):
        for x in (1795, 120, 1440, 960):
            name, depth = cast(scene, graph, view, (x, y))
            if name in {"Back wall", "Left wall"}:
                return {"object": name, "depth_m": depth, "pixel": [x, y]}
    raise RuntimeError("no named background surface in Approach")


def calibration_scene(source_camera, view):
    scene = bpy.data.scenes.new("U3 focus calibration")
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y = view.raster.size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 12
    scene.eevee.taa_render_samples = SAMPLES
    scene.eevee.use_motion_blur = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    data = source_camera.data.copy()
    data.animation_data_clear()
    data.dof.focus_object = None
    camera = bpy.data.objects.new("U3 focus calibration camera", data)
    scene.collection.objects.link(camera)
    camera.matrix_world = view.world_from_camera
    scene.camera = camera
    return scene, camera


def main():
    mode, directory = sys.argv[sys.argv.index("--") + 1:]
    if mode not in {"positive", "negative"}:
        raise ValueError(f"unknown calibration request {mode}")
    output = Path(directory).resolve()
    if ROOT not in output.parents:
        raise ValueError("calibration path outside the lane")
    output.mkdir(parents=True, exist_ok=True)
    source = bpy.context.scene
    modes = [(29, "notice-face"), (181, "approach-face"), (197, "play-acquired"),
             (202, "play-hold")] if mode == "positive" else [(181, "background-focus")]
    mat = shader("U3 calibration dark", .025), shader("U3 calibration light", .82)
    results, renderer = [], None
    for frame, case in modes:
        checkpoint("focus")
        row, camera, view = snapshot(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        eyes = sorted((view.project(value["lens_landmark_m"]).depth_m, side,
                       view.project(value["lens_landmark_m"]).pixel) for side, value in row["eyes"].items())
        scene, witness = calibration_scene(camera, view)
        targets = {}
        for label, (depth, side, pixel) in zip(("near-eye", "far-eye"), eyes):
            targets[label] = {"object": row["eyes"][side]["mesh"], "depth_m": depth,
                              "pixel": edge(scene, view, label, pixel, depth, mat)}
        play = view.project(row["play_cap_position_m"])
        play_first, play_depth = cast(source, graph, view, play.pixel)
        if play_first not in {"PLAY Button", "PLAY triangle"}:
            raise RuntimeError(f"PLAY witness hidden by {play_first} at frame {frame}")
        targets["play"] = {"object": play_first, "depth_m": play_depth,
                           "pixel": edge(scene, view, "play", play.pixel, play_depth, mat)}
        background = background_depth(source, graph, view) if case == "background-focus" else None
        focus = background["depth_m"] if background else camera.data.dof.focus_distance
        fstop = camera.data.dof.aperture_fstop
        for target in targets.values():
            target["model_circle_px"] = circle_of_confusion(view, target["depth_m"], focus, fstop)
        paths = []
        for label, dof in (("reference", False), ("dof", True)):
            path = output / f"{case}-{label}.png"
            witness.data.dof.use_dof = dof
            witness.data.dof.focus_distance = focus
            witness.data.dof.aperture_fstop = fstop
            bpy.context.window.scene = scene
            render_image(scene, path)
            if renderer is None:
                renderer = software_renderer()
            bpy.context.window.scene = source
            paths.append(path)
        results.append({"case": case, "frame": frame, "focus_distance_m": focus,
                        "background_surface": background, "fstop": fstop, "targets": targets,
                        "renderer": renderer, "samples": SAMPLES,
                        "scene_sha256": sha(Path(bpy.data.filepath)),
                        "files": {p.name: sha(p) for p in paths}})
        bpy.data.scenes.remove(scene)
    (output / "renders.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
