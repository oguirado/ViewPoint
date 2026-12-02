"""Measure the evaluated PLAY cap in the retained delivery camera."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from scope import GIB, available, closed_window

LANES = ROOT.parent
sys.path[:0] = [str(LANES / lane) for lane in ("view-u1b", "view-u2", "view-u5")]
from rig_contract import cap_location
from contact import CAP, HAND, PAD
from view import Raster, View

PLAY = (CAP, "PLAY triangle")
GRID_STEP = 4


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def closing_span(scene):
    script = LANES / "view-u9/acting.py"
    tree = ast.parse(script.read_text(), filename=str(script))
    curve, = (ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "RECOIL"
                      for target in node.targets))
    start, value = curve[-2]
    end, end_value = curve[-1]
    if value != end_value or end != scene.frame_end:
        raise ValueError("U9's terminal acting plateau disagrees with the retained scene")
    return [start, end]


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("projection checkpoint refused")


def footprint(obj, graph, view):
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        projections = [view.project(evaluated.matrix_world @ vertex.co) for vertex in mesh.vertices]
    finally:
        evaluated.to_mesh_clear()
    pixels = [projection.pixel for projection in projections if projection.pixel is not None]
    if len(pixels) != len(projections) or not pixels:
        raise ValueError(f"{obj.name} crosses a depth plane or has no evaluated surface")
    xs, ys = zip(*pixels)
    return {"bounds_px": [min(xs), min(ys), max(xs), max(ys)],
            "depth_range_m": [min(p.depth_m for p in projections),
                              max(p.depth_m for p in projections)],
            "vertex_status": dict(Counter(p.status for p in projections))}


def inspect_frame(scene, raster, frame):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    view = View.from_object(scene.camera, graph, raster)
    if not isinstance(view, View):
        raise ValueError(view.reason)
    geometry = {name: footprint(scene.objects[name], graph, view) for name in PLAY}
    left = min(g["bounds_px"][0] for g in geometry.values())
    top = min(g["bounds_px"][1] for g in geometry.values())
    right = max(g["bounds_px"][2] for g in geometry.values())
    bottom = max(g["bounds_px"][3] for g in geometry.values())
    width, height = raster.size
    overlap = max(0, min(width, right)-max(0, left)) * max(0, min(height, bottom)-max(0, top))
    hits = Counter()
    samples = 0
    if overlap:
        for y in range(max(0, int(top)), min(height, int(bottom) + 1), GRID_STEP):
            for x in range(max(0, int(left)), min(width, int(right) + 1), GRID_STEP):
                ray = view.ray((x + .5, y + .5))
                hit, _, _, _, obj, _ = scene.ray_cast(graph, ray.origin, ray.direction,
                                                      distance=view.optics.far_m)
                samples += 1
                hits[obj.name if hit else "no hit"] += 1
    cap = cap_location(scene, graph)
    hand_source = scene.objects[HAND]
    hand = hand_source.evaluated_get(graph)
    distal_indices = [vertex.index for vertex in hand_source.data.vertices if vertex.co.z < .60]
    if PAD not in distal_indices or len(hand.data.vertices) != len(hand_source.data.vertices):
        raise ValueError("the evaluated hand did not preserve the inherited distal topology")
    distal_points = [hand.matrix_world @ hand.data.vertices[index].co for index in distal_indices]
    pad = hand.matrix_world @ hand.data.vertices[PAD].co
    origin = view.world_from_camera.translation
    y = height - 1e-4
    bottom_normal = view.ray((1e-4, y)).direction.cross(
        view.ray((width - 1e-4, y)).direction).normalized()
    if bottom_normal.dot(view.ray((width/2, height/2)).direction) < 0:
        bottom_normal.negate()
    distal_pixels = [view.project(point).pixel for point in distal_points]
    cap_projection, pad_projection = view.project(cap), view.project(pad)
    if overlap:
        direction = cap - view.world_from_camera.translation
        hit, _, _, _, obj, _ = scene.ray_cast(graph, view.world_from_camera.translation,
                                              direction.normalized(), distance=direction.length + .01)
        center_first_hit = obj.name if hit else None
    else:
        center_first_hit = None
    return {"camera": scene.camera.name, "geometry": geometry,
            "footprint_px": [left, top, right, bottom], "crop_overlap_px2": overlap,
            "cap_center": vars(cap_projection), "cap_center_first_hit": center_first_hit,
            "play_first_hit_samples": sum(hits[name] for name in PLAY),
            "grid_tests": samples, "grid_first_hits": dict(hits),
            "right_pad": vars(pad_projection), "right_pad_to_cap_m": (cap-pad).length,
            "right_pad_world_m": list(pad),
            "pad_below_crop_m": max(0, -bottom_normal.dot(pad-origin)),
            "nearest_distal_point_below_crop_m": max(
                0, min(-bottom_normal.dot(point-origin) for point in distal_points)),
            "minimum_distal_y_px": min(pixel[1] for pixel in distal_pixels if pixel is not None)}


def main():
    source = Path(bpy.data.filepath).resolve()
    incumbent = LANES / "view-u11"
    receipt = incumbent / "evidence/factory-receipt.json"
    frozen = read(receipt)
    scene_sha = digest(source)
    if source != incumbent / "take.blend" or (frozen["status"], frozen["rc"],
            frozen["candidate_artifacts"]["take.blend"]) != ("PASS_TECHNICAL", 0, scene_sha):
        raise ValueError("scene does not match the incumbent factory receipt")
    scene = bpy.context.scene
    markers = [[m.frame, m.camera.name] for m in sorted(scene.timeline_markers, key=lambda m: m.frame)
               if m.camera is not None]
    cuts = read(LANES / "view-u4/CUTS.json")
    cues = read(LANES / "sound/CUES.json")
    raster = Raster.from_scene(scene)
    if (markers != cuts["markers"] or (scene.render.fps, scene.render.fps_base) != (cues["fps"], 1.)
            or (scene.frame_start, scene.frame_end, raster.size) != (1, 288, (1920, 1080))):
        raise ValueError("scene delivery disagrees with the inherited cuts, cues or framing")
    reaction, _ = markers[-1]
    contact, _ = markers[-3]
    hold = closing_span(scene)
    if not reaction <= hold[0] < hold[1]:
        raise ValueError("the final acting plateau falls outside Reaction")
    frames = range(contact, scene.frame_end + 1)
    records = {}
    for frame in frames:
        if len(records) % 8 == 0:
            checkpoint()
        records[str(frame)] = inspect_frame(scene, raster, frame)
    report = {"schema": "rp4.sn-view-u13.play-probe/v1", "scene": str(source),
              "scene_sha256": scene_sha, "receipt_sha256": digest(receipt),
              "probe_sha256": digest(Path(__file__)),
              "sources": {name: digest(LANES / name) for name in (
                  "view-u9/acting.py", "view-u4/CUTS.json", "sound/CUES.json",
                  "view-u2/view.py", "view-u1b/rig_contract.py", "view-u5/contact.py")},
              "fps": scene.render.fps, "raster": raster.size, "markers": markers,
              "reaction_frames": [reaction, scene.frame_end], "closing_hold": hold,
              "grid_step_px": GRID_STEP, "rows": records}
    pending = ROOT / "evidence/play-probe.pending"
    pending.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    pending.replace(ROOT / "evidence/play-probe.json")


if __name__ == "__main__":
    main()
