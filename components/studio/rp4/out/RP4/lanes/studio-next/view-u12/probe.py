"""Measure delivery-frame CRT visibility on the pinned incumbent."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import bpy
from mathutils.geometry import intersect_point_tri_2d
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "view-u2"))
from view import Raster, View
from scope import GIB, available, closed_window

SCREEN = "CRT Screen"
FRONT = Vector((0, -1, 0))
SAMPLES = ((.24, .20), (.24, .80), (.76, .50), (.50, .50))
GLASS = .985


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("visibility checkpoint refused")


def inspect(scene):
    cuts = json.loads((ROOT.parent / "view-u4/CUTS.json").read_text())
    cues = json.loads((ROOT.parent / "sound/CUES.json").read_text())
    contact, ignition_shot, reaction = (marker[0] for marker in cuts["markers"][-3:])
    ignition, = (cue["picture_event_frame"] for cue in cues["cues"] if "picture_event_frame" in cue)
    source = Path(bpy.data.filepath).resolve()
    with source.open("rb") as stream:
        source_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = json.loads((source.parent / "evidence/factory-receipt.json").read_text())
    if (receipt["status"], receipt["rc"], receipt["candidate_artifacts"]["take.blend"]) != (
            "PASS_TECHNICAL", 0, source_sha):
        raise ValueError("the scene lacks the incumbent's exact technical receipt")
    raster = Raster.from_scene(scene)
    obj = scene.objects[SCREEN]
    material = obj.active_material
    tree = material.node_tree
    local_min = [min(p[i] for p in obj.bound_box) for i in range(3)]
    local_max = [max(p[i] for p in obj.bound_box) for i in range(3)]
    report = {
        "scene": str(source), "scene_sha256": source_sha,
        "probe_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "fps": scene.render.fps,
        "frames_inclusive": [contact, scene.frame_end],
        "events": {"contact_shot": contact, "ignition": ignition,
                   "ignition_shot": ignition_shot, "reaction_shot": reaction},
        "front_normal_cosine_floor": GLASS,
        "proposed_uv_vertices": SAMPLES[:3],
        "raster": raster.size, "screen": obj.name, "material": material.name,
        "matrix": [list(row) for row in obj.matrix_world],
        "dimensions": list(obj.dimensions),
        "local_bounds": [[min(p[i] for p in obj.bound_box), max(p[i] for p in obj.bound_box)]
                         for i in range(3)],
        "mesh_polygons": len(obj.data.polygons),
        "modifiers": [[m.name, m.type, m.show_render] for m in obj.modifiers],
        "normals": [[list(normal), n] for normal, n in Counter(
            tuple(round(a, 2) for a in polygon.normal) for polygon in obj.data.polygons
        ).most_common(10)],
        "nodes": {n.name: {"type": n.type, "inputs": [i.name for i in n.inputs]}
                  for n in tree.nodes},
        "links": [[l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name]
                  for l in tree.links],
        "markers": [[m.frame, m.camera.name] for m in sorted(scene.timeline_markers, key=lambda m: m.frame)],
        "frames": {},
    }
    if report["markers"] != cuts["markers"] or (scene.render.fps, scene.render.fps_base) != (cues["fps"], 1.0):
        raise ValueError("incumbent cut and sound timebases disagree")
    for f in range(contact, scene.frame_end + 1):
        if (f - contact) % 8 == 0:
            checkpoint()
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        screen = obj.evaluated_get(graph)
        view = View.from_object(scene.camera, graph, raster)
        projected = [view.project(screen.matrix_world @ Vector(p)).pixel for p in obj.bound_box]
        points = [p for p in projected if p is not None]
        normal_matrix = screen.matrix_world.to_3x3().inverted().transposed()
        front_normal = (normal_matrix @ FRONT).normalized()
        plane_origin = screen.matrix_world @ Vector((0, local_min[1], 0))
        origin = view.world_from_camera.translation
        record = {"camera": scene.camera.name, "n": 0, "front_samples": 0, "triangle_samples": 0,
                  "camera_signed_distance_from_glass_m": front_normal.dot(origin - plane_origin)}
        if points:
            xmin = max(0, int(min(x for x, _ in points)))
            xmax = min(raster.size[0], int(max(x for x, _ in points)) + 1)
            ymin = max(0, int(min(y for _, y in points)))
            ymax = min(raster.size[1], int(max(y for _, y in points)) + 1)
            step = 5
            exposed = []
            front_only = []
            front_uv = []
            triangle = []
            triangles_px = []
            top_face_hits = Counter()
            inv = screen.matrix_world.inverted()
            for u, v in SAMPLES:
                point = Vector((local_min[0] + u * (local_max[0] - local_min[0]), local_min[1],
                                local_min[2] + v * (local_max[2] - local_min[2])))
                world = screen.matrix_world @ point
                projection = view.project(world)
                direction = world - origin
                hit, actual, normal, _, target, _ = scene.ray_cast(
                    graph, origin, direction.normalized(), distance=direction.length + .002)
                triangles_px.append({"uv": [u, v], "pixel": projection.pixel, "status": projection.status,
                                     "first_hit": target.name if hit else None,
                                     "target_distance_m": round((world - actual).length, 6) if hit else None,
                                     "faces_camera": front_normal.dot(-direction) > 0,
                                     "direct_view": bool(hit and target.name == SCREEN
                                                         and normal.dot(front_normal) >= GLASS
                                                         and (world - actual).length < .002)})
            for y in range(ymin, ymax, step):
                for x in range(xmin, xmax, step):
                    ray = view.ray((x + 0.5, y + 0.5))
                    hit, point, normal, _, target, _ = scene.ray_cast(
                        graph, ray.origin, ray.direction, distance=view.optics.far_m)
                    if hit and target.name == SCREEN:
                        exposed.append((x, y))
                        top_face_hits[tuple(round(c, 1) for c in normal)] += 1
                        if normal.dot(front_normal) >= GLASS:
                            front_only.append((x, y))
                            local = inv @ point
                            u = (local.x-local_min[0])/(local_max[0]-local_min[0])
                            v = (local.z-local_min[2])/(local_max[2]-local_min[2])
                            front_uv.append((u, v))
                            if intersect_point_tri_2d(Vector((u, v)), *(Vector(p) for p in SAMPLES[:3])):
                                triangle.append((x, y))
            record["n"] = len(exposed)
            record["front_samples"] = len(front_only)
            record["triangle_samples"] = len(triangle)
            record["triangle_vertices_and_center"] = triangles_px
            record["hit_normals"] = [[list(normal), n] for normal, n in top_face_hits.most_common()]
            for label, samples in (("front_visible_bounds_px", front_only),
                                   ("front_visible_uv_bounds", front_uv),
                                   ("triangle_visible_bounds_px", triangle)):
                if samples:
                    xs, ys = zip(*samples)
                    record[label] = [min(xs), min(ys), max(xs), max(ys)]
            record["sample_step_px"] = step
            if exposed:
                xs, ys = zip(*exposed)
                record["visible_bounds_px"] = [min(xs), min(ys), max(xs), max(ys)]
                record["approx_area_px2"] = len(exposed) * step**2
        report["frames"][f] = record
    return report


if __name__ == "__main__":
    report = inspect(bpy.context.scene)
    path = ROOT / "evidence" / "visibility.json"
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(report, indent=2) + "\n")
    pending.replace(path)
