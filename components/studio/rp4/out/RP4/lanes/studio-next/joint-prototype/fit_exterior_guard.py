"""Fit the inner and outer labyrinth cover to the measured spherical surfaces."""
import json
from math import acos, cos, radians, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from assembly_revision import ASSEMBLY_KEY, outward


def seat_guard(joint):
    crown_name = joint.get("weather_crown")
    if not crown_name:
        return
    socket = bpy.data.objects[joint["socket"]]
    crown = bpy.data.objects[crown_name]
    axis = Vector(joint["stem_axis_local"]).normalized()
    points = list(crown.data.vertices)
    angles = [acos(max(-1., min(1., v.co.normalized().dot(axis)))) for v in points]
    current = max(angles)
    limit = radians(167. - joint["max_fitted_swing_deg"])
    target = max(current, limit) if joint["ball_radius_m"] < .025 else current
    for vertex, theta in zip(points, angles):
        unit = vertex.co.normalized()
        across = unit - axis*unit.dot(axis)
        if across.length < 1e-7:
            continue
        chosen = theta*target/current
        vertex.co = (axis*cos(chosen) + across.normalized()*sin(chosen))*vertex.co.length
    crown.data.update()
    min_vertex = min(v.co.length for v in points)
    crown.data.calc_loop_triangles()
    plane_bounds = []
    for tri in crown.data.loop_triangles:
        coordinates = [points[i].co for i in tri.vertices]
        if max(v.length for v in coordinates) > min_vertex + 1e-6:
            continue
        direction = (coordinates[1] - coordinates[0]).cross(coordinates[2] - coordinates[0])
        if direction.length > 1e-8:
            plane_bounds.append(abs(direction.normalized().dot(coordinates[0])))
    if not plane_bounds:
        raise RuntimeError(f"no continuous interior on labyrinth cover: {crown_name}")
    inner = joint["ball_radius_m"] + joint["race_clearance_m"]
    existing = inner + joint["socket_thickness_m"]
    gap = min(plane_bounds) - existing
    # Retain running allowance under all relative rotations of concentric surfaces.
    pad = max(0., gap - .0012)
    for vertex in socket.data.vertices:
        if vertex.co.length > inner + 1e-5:
            vertex.co = vertex.co.normalized()*(vertex.co.length + pad)
    socket.data.update()
    outward(socket)
    outward(crown)
    joint["socket_thickness_m"] += pad
    joint["labyrinth_exterior_radial_adjustment_m"] = pad
    joint["labyrinth_clearance_lower_bound_m"] = gap - pad
    print("LABYRINTH", joint["name"], f"housing increase={pad*1000:.3f} mm",
          f"lower radial allowance={(gap-pad)*1000:.3f} mm", flush=True)


if __name__ == "__main__":
    destination = Path(sys.argv[sys.argv.index("--")+1]).resolve()
    if not destination.is_relative_to(ROOT / "evidence"):
        raise RuntimeError("destination outside lane")
    scene = bpy.context.scene
    metadata = json.loads(scene[ASSEMBLY_KEY])
    for row in metadata["joints"]:
        seat_guard(row)
    scene[ASSEMBLY_KEY] = json.dumps(metadata, sort_keys=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(destination))
    destination.with_suffix(".assembly.json").write_text(json.dumps(metadata, sort_keys=True, indent=2)+"\n")
