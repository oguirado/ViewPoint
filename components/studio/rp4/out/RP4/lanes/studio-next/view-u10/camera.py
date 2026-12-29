"""Static Reaction camera solved from evaluated rig and CRT geometry."""
from dataclasses import dataclass, replace
from math import copysign, radians, sqrt
from statistics import median
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector

from contract import FRAMES, LANES, REACTION, REACTION_CAMERA
from scope import GIB, available, closed_window

sys.path[:0] = [str(LANES / lane) for lane in ("view-u1b", "view-u2", "view-u4")]
from cut_rules import AXIS_MIN_M, DIRECTION_MIN_PX, signed_axis
from face_axis import SHOULDERS as SHOULDER_BONES, mesh_points
from rig_contract import ARMATURE, DOME, ROOT_BONE, VISOR
from scene_adapter import capture
from view import Optics, Raster, View, look_pose

SCREEN = "CRT Screen"
BODY = "GemDroid Studio"
SHOULDER_PARTS = ("Right shoulder outer sleeve", "Right shoulder socket journal",
                  "Right shoulder sleeve trunnion")
UP = Vector((0, 0, 1))
APERTURE = 16.0
FRAME_MARGIN = 42.0


def checkpoint():
    import json
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("Blender checkpoint refused")


def midpoint(vectors):
    return Vector(tuple(median(point[i] for point in vectors) for i in range(3)))


def projected_bounds(view, xyz):
    transform = np.asarray(view.view_matrix, dtype=float)
    points = xyz @ transform[:3, :3].T + transform[:3, 3]
    depth = -points[:, 2]
    if np.min(depth) <= view.optics.near_m:
        raise ValueError("the measured subject is behind or clipped by the camera")
    matrix = view.projection_matrix
    u = (1 + matrix[0][0]*points[:, 0]/depth - matrix[0][2]) * view.raster.width / 2
    v = (1 - matrix[1][1]*points[:, 1]/depth + matrix[1][2]) * view.raster.height / 2
    return [float(np.min(u)), float(np.min(v)), float(np.max(u)), float(np.max(v))]


def axis_side(sample, position):
    return signed_axis({"axis_root": sample["root"], "play_world": sample["crt"],
                        "camera_world": position})


def screen_delta(view, sample):
    a = view.view_matrix @ sample["head"]
    b = view.view_matrix @ sample["crt"]
    # Project the CRT direction onto the tangent plane at the visor. This
    # remains a signed picture direction when the CRT is outside/behind camera.
    if -a.z <= view.optics.near_m:
        raise ValueError("visor lies outside the camera depth")
    return (b.x - a.x*b.z/a.z) * view.projection_matrix[0][0]*view.raster.width / (-2*a.z)


def surface_hit(scene, graph, position, point):
    vector = point - position
    found, location, _, _, obj, _ = scene.ray_cast(graph, position, vector.normalized(),
                                                 distance=vector.length + 0.02)
    return (obj.name, (location-point).length) if found else (None, float("inf"))


def best_eyes(scene, graph, position, sample):
    return [label for label, point in sample["eyes"].items()
            if surface_hit(scene, graph, position, point)[0] == label]


def visible_shoulder(scene, graph, view, row, stride=1):
    surfaces = [(BODY, points) for points in row["shoulder"]] + list(row["shoulder_parts"].items())
    position = view.world_from_camera.translation
    visible = []
    for label, vertices in surfaces:
        for coords in vertices[::stride]:
            point = Vector(coords)
            image = view.project(point)
            if image.status == "in_frame":
                name, offset = surface_hit(scene, graph, position, point)
                if name == label and offset < .045:
                    visible.append(image.pixel)
    return visible


def horizontal_span(points):
    return max(point[0] for point in points) - min(point[0] for point in points) if points else 0.0


@dataclass
class Camera:
    pose: object
    optics: Optics
    focus: float
    aperture: float
    use_dof: bool

    def view(self, raster):
        view = View.build(REACTION_CAMERA, self.pose, self.optics, raster)
        if not isinstance(view, View):
            raise ValueError(f"unresolved Reaction projection: {view}")
        return view

    def apply(self, obj):
        obj.animation_data_clear()
        obj.data.animation_data_clear()
        obj.matrix_world = self.pose
        obj.data.lens = self.optics.lens_mm
        obj.data.shift_x = self.optics.shift_x
        obj.data.shift_y = self.optics.shift_y
        obj.data.dof.use_dof = self.use_dof
        obj.data.dof.focus_object = None
        obj.data.dof.focus_distance = self.focus
        obj.data.dof.aperture_fstop = self.aperture


def sample_shot(scene):
    rows = {}
    camera = scene.objects[REACTION_CAMERA]
    if (camera.parent or camera.constraints or camera.data.users != 1
            or sorted(m.frame for m in scene.timeline_markers if m.camera == camera) != [REACTION]):
        raise ValueError("expected an independent camera serving only the Reaction marker")
    raster = Raster.from_scene(scene)
    body = scene.objects[BODY]
    groups = {name: body.vertex_groups[name].index for name in (*SHOULDER_BONES, "bone_7", "bone_11")}
    indices = [[], []]
    for vertex in body.data.vertices:
        weights = {group.group: group.weight for group in vertex.groups}
        for i, (joint, upper_arm) in enumerate(zip(SHOULDER_BONES, ("bone_7", "bone_11"), strict=True)):
            anchor = scene.objects[ARMATURE].data.bones[upper_arm].head_local
            weight = weights.get(groups[joint], 0) + weights.get(groups[upper_arm], 0)
            if weight > .45 and (vertex.co-anchor).length < .25:
                indices[i].append(vertex.index)
    if min(map(len, indices)) < 12:
        raise ValueError(f"unresolved skinned shoulder regions: {list(map(len, indices))}")
    for frame in FRAMES:
        if frame % 16 == 0:
            checkpoint()
        facts = capture(scene, frame)
        if scene.camera != camera:
            raise ValueError("Reaction camera marker mismatch")
        graph = bpy.context.evaluated_depsgraph_get()
        rig = scene.objects[ARMATURE].evaluated_get(graph)
        root = rig.matrix_world @ rig.pose.bones[ROOT_BONE].head
        visor = np.asarray(mesh_points(scene.objects[VISOR], graph), dtype=float)
        dome = np.asarray(mesh_points(scene.objects[DOME], graph)[::17], dtype=float)
        skinned = body.evaluated_get(graph)
        shoulder = [np.asarray([skinned.matrix_world @ skinned.data.vertices[j].co
                                for j in points[::max(1, len(points)//48)]], dtype=float) for points in indices]
        shoulder_parts = {name: np.asarray(mesh_points(scene.objects[name], graph)[::8], dtype=float)
                          for name in SHOULDER_PARTS}
        eyes = {eye["mesh"]: Vector(eye["lens_landmark_m"]) for eye in facts["eyes"].values()}
        eye_mesh = {name: np.asarray(mesh_points(scene.objects[name], graph), dtype=float) for name in eyes}
        old = View.from_object(camera, graph, raster)
        rows[frame] = {"root": root, "head": Vector(facts["face_axis"]["visor_landmark_m"]),
                       "crt": scene.objects[SCREEN].evaluated_get(graph).matrix_world.translation.copy(),
                       "forward": Vector(facts["face_axis"]["head_forward_world"]),
                       "eyes": eyes, "eye_mesh": eye_mesh, "visor": visor, "dome": dome,
                       "shoulder": shoulder, "shoulder_parts": shoulder_parts, "old": old}
    return rows, raster


def bounds_area(bounds):
    return (bounds[2]-bounds[0])*(bounds[3]-bounds[1])


def visor_size(view, row):
    x0, y0, x1, y1 = projected_bounds(view, row["visor"])
    return x1-x0, y1-y0


def visor_area(view, row):
    return bounds_area(projected_bounds(view, row["visor"]))


def compose(rows, position, center, raster, matched_area=None):
    original = next(iter(rows.values()))["old"].optics
    optics = replace(original, lens_mm=36.0, shift_x=0.0, shift_y=0.0)
    pose = look_pose(position, center)
    view = View.build(REACTION_CAMERA, pose, optics, raster)
    # Envelope across the continuous shot, with the shoulder's top third
    # retained and the dome crown protected.
    essential = []
    depths = []
    for row in rows.values():
        face = projected_bounds(view, row["visor"])
        dome = projected_bounds(view, row["dome"])
        nearer = min(row["shoulder"],
                     key=lambda points: (Vector(np.mean(points, axis=0))-position).length)
        shoulder = projected_bounds(view, nearer)
        shoulder_top = shoulder[1] + (shoulder[3]-shoulder[1]) * 0.17
        shoulder_middle = (shoulder[0]+shoulder[2]) / 2
        essential.append((min(face[0], shoulder_middle),
                          min(dome[1], face[1]), max(face[2], shoulder_middle),
                          max(face[3], shoulder_top)))
        depths.extend(-(view.view_matrix @ point).z for point in row["eyes"].values())
    left = min(box[0] for box in essential)
    right = max(box[2] for box in essential)
    top = min(box[1] for box in essential)
    bottom = max(box[3] for box in essential)
    limit = min((raster.width-2*FRAME_MARGIN)/(right-left),
                (raster.height-2*FRAME_MARGIN)/(bottom-top))
    scale = (min(limit, 3.9) if matched_area is None else
             sqrt(matched_area / median(bounds_area(projected_bounds(view, row["visor"]))
                                        for row in rows.values())))
    # Center the head/shoulder envelope and leave a little room toward CRT.
    shift_x = scale * ((left+right)/2 - raster.width/2) / raster.width
    shift_y = -scale * ((top+bottom)/2 - raster.height/2) / raster.width
    optics = replace(optics, lens_mm=optics.lens_mm*scale, shift_x=shift_x, shift_y=shift_y)
    return Camera(pose, optics, median(depths), APERTURE, True)


def solve(scene, rows, raster):
    center = midpoint([row["head"] for row in rows.values()])
    root = midpoint([row["root"] for row in rows.values()])
    target = midpoint([row["crt"] for row in rows.values()])
    line = target-root
    line.z = 0
    line.normalize()
    old_sign = copysign(1, axis_side(rows[REACTION], rows[REACTION]["old"].world_from_camera.translation))
    old_direction = copysign(1, screen_delta(rows[REACTION]["old"], rows[REACTION]))
    options = []
    for distance in (1.1, 1.45, 1.85, 2.35, 3.0):
        for rotation in (5, 9, 14, 21, 30, 42):
            for lift in (.16, .32, .48):
                offset = Quaternion(UP, radians(old_sign * rotation)) @ line
                position = root + distance*offset
                position.z = center.z + lift
                if any(old_sign*axis_side(row, position) < AXIS_MIN_M for row in rows.values()):
                    continue
                try:
                    camera = compose(rows, position, center, raster)
                except ValueError:
                    continue
                view = camera.view(raster)
                if any(old_direction*screen_delta(view, row) < DIRECTION_MIN_PX for row in rows.values()):
                    continue
                gain = median(visor_area(view, row) / visor_area(row["old"], row)
                              for row in rows.values())
                options.append({"camera": camera, "gain": gain, "distance": distance,
                                "rotation_deg": rotation, "lift_m": lift, "hit_counts": []})
    if not options:
        raise ValueError("no camera could preserve the inherited screen direction")
    for frame, row in rows.items():
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        for option in options:
            position = option["camera"].pose.translation
            option["hit_counts"].append(len(best_eyes(scene, graph, position, row)))
    def quality(option):
        return (sum(n > 0 for n in option["hit_counts"]), option["gain"] >= 2.0,
                sum(option["hit_counts"]), option["gain"], -option["rotation_deg"])
    options.sort(key=quality, reverse=True)
    for option in options:
        trial = option["camera"].view(raster)
        spans = []
        # Test the cut, pose extrema and then every intervening frame.
        frames = sorted(rows, key=lambda frame: ((frame-REACTION) % 6, frame))
        for frame in frames:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            span = horizontal_span(visible_shoulder(scene, graph, trial, rows[frame], stride=2))
            spans.append(span)
            if span < 28:
                break
        option["minimum_shoulder_span_px"] = min(spans)
        if len(spans) == len(rows) and min(spans) >= 28:
            diagnostics = [{k: v for k, v in result.items() if k != "camera"}
                           for result in options[:12]]
            return option["camera"], diagnostics, (root, line, center)
    raise ValueError("the same-side camera search found no continuous shoulder coverage")


def reverse_camera(rows, raster, candidate, axis):
    root, line, center = axis
    offset = candidate.pose.translation - root
    horizontal = Vector((offset.x, offset.y, 0))
    reflected = root + (2*line*horizontal.dot(line) - horizontal)
    reflected.z = candidate.pose.translation.z
    target_area = median(visor_area(candidate.view(raster), row) for row in rows.values())
    return compose(rows, reflected, center, raster, target_area)
