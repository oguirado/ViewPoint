"""Project first, then append cameras and a CRT phosphor pattern to the verified scene."""
import itertools
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import (END, EVIDENCE, HEIGHT, INSERT, INSERT_NAME, LANES, LAST, RETURN, RETURN_NAME,
                      SCREEN, TRIANGLE, WIDTH, CUTS, cues, incumbent, read, sha, write)
from scope import GIB, available, closed_window

sys.path[:0] = [str(LANES / part) for part in ("view-u1b", "view-u2", "view-u5")]
from contact import CAP, HAND, PAD
from rig_contract import VISOR, cap_location
from view import Optics, Raster, View, look_pose, study_camera

FRONT = Vector((0, -1, 0))
MODE = "U12R | uniform control"
GATE = "U12R | reveal level"
CAP_OBJECTS = {CAP, "PLAY triangle"}


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("scope checkpoint refused")


def plane(obj):
    xyz = [tuple(p) for p in obj.bound_box]
    low = tuple(min(p[i] for p in xyz) for i in range(3))
    high = tuple(max(p[i] for p in xyz) for i in range(3))
    normal = (obj.matrix_world.to_3x3().inverted().transposed() @ FRONT).normalized()

    def point(u, v):
        return obj.matrix_world @ Vector((low[0] + u * (high[0]-low[0]), low[1],
                                         low[2] + v * (high[2]-low[2])))
    return point, normal


def raster_view(camera, position, aim, lens, raster):
    camera.data.lens = lens
    return View.build(camera.name, look_pose(position, aim), Optics.from_camera(camera.data), raster)


def surface(scene, graph, eye, point, slack=.012):
    offset = point - eye
    hit, actual, normal, _, obj, _ = scene.ray_cast(graph, eye, offset.normalized(),
                                                    distance=offset.length + slack)
    return (obj.name, (point-actual).length, normal) if hit else (None, None, None)


def measure_insert(scene, graph, view, point, normal):
    eye = view.world_from_camera.translation
    vertices = [Vector(xy) for xy in TRIANGLE]
    rim = [vertices[n].lerp(vertices[(n+1) % 3], t/20) for n in range(3) for t in range(21)]
    # The outer guard band needs to land on front phosphor too, beyond every edge.
    center = sum(vertices, Vector((0, 0))) / 3
    guard = [center + (p-center)*1.25 for p in rim]
    projections = [view.project(point(*uv)) for uv in vertices]
    clear = 0
    for uv in (*rim, *guard):
        world = point(*uv)
        name, distance, face = surface(scene, graph, eye, world)
        clear += (view.project(world).status == "in_frame" and name == SCREEN and
                  distance <= .003 and face.dot(normal) >= .985)
    pixels = [q.pixel for q in projections]
    if any(p is None for p in pixels):
        return {"pass": False, "outline_samples": 0}
    xs, ys = zip(*pixels)
    rect = [min(xs), min(ys), max(xs), max(ys)]
    size = [rect[2]-rect[0], rect[3]-rect[1]]
    margin = min(rect[0], rect[1], WIDTH-rect[2], HEIGHT-rect[3])
    return {"pass": (clear == len(rim)+len(guard) and size[0] >= 440 and size[1] >= 230
                     and margin >= 60 and pixels[2][0] > max(xs[:2])),
            "vertices_px": pixels, "bounds_px": rect, "size_px": size, "crop_margin_px": margin,
            "outline_and_guard_clear": clear, "outline_and_guard_total": len(rim)+len(guard),
            "camera_front_distance_m": normal.dot(eye-point(.5,.5))}


def choose_insert(scene, graph, camera, raster, point, normal, look):
    origin = point(.5, .5)
    right = (point(1,.5)-point(0,.5)).normalized()
    up = (point(.5,1)-point(.5,0)).normalized()
    rows = []
    for side, rise, distance, lens in itertools.product((.10, .23, .36), (.10, .02), (1.07, 1.27), (41, 47, 54)):
        # Keep the CRT's actor-facing side in view and avoid reversing the reaction cut's axis.
        toward_actor = 1 if (look-origin).dot(right) > 0 else -1
        position = origin + right*side*toward_actor + up*rise + normal*distance
        view = raster_view(camera, position, origin, lens, raster)
        facts = measure_insert(scene, graph, view, point, normal)
        rows.append((facts, position, origin, lens))
    passed = [r for r in rows if r[0]["pass"]]
    if not passed:
        return None, [r[0] for r in rows]
    return max(passed, key=lambda r: r[0]["size_px"][0] - .12*abs(r[0]["crop_margin_px"]-140)), [r[0] for r in rows]


def hand_points(scene, graph):
    hand = scene.objects[HAND].evaluated_get(graph)
    source = scene.objects[HAND].data
    if len(hand.data.vertices) != len(source.vertices):
        raise ValueError("the evaluated hand did not preserve the inherited contact pad topology")
    return hand.matrix_world @ hand.data.vertices[PAD].co, [
        hand.matrix_world @ hand.data.vertices[v.index].co for v in source.vertices if v.co.z < .60]


def measure_return(scene, graph, view, cap, pad, distal, face):
    eye = view.world_from_camera.translation
    projection = {name: view.project(location) for name, location in
                  (("cap", cap), ("pad", pad), ("visor", face))}
    if any(p.status != "in_frame" for p in projection.values()):
        return {"pass": False, **{k: vars(p) for k, p in projection.items()}}
    cap_hit = surface(scene, graph, eye, cap)[0]
    pad_hit, pad_error, _ = surface(scene, graph, eye, pad)
    face_hit = surface(scene, graph, eye, face, .09)[0]
    seen = 0
    for point in distal[::3]:
        if view.project(point).status == "in_frame":
            name, depth, _ = surface(scene, graph, eye, point)
            seen += name == HAND and depth <= .024
    gap = math.dist(projection["cap"].pixel, projection["pad"].pixel)
    margin = min(min(x,y,WIDTH-x,HEIGHT-y) for x,y in (p.pixel for p in projection.values()))
    return {"pass": cap_hit in CAP_OBJECTS and pad_hit == HAND
                    and face_hit == VISOR and seen >= 8 and gap >= 130 and margin >= 80,
            **{k: vars(p) for k, p in projection.items()},
            "hand_surface_samples": seen, "hand_samples_total": len(distal[::3]),
            "cap_first_hit": cap_hit, "pad_first_hit": pad_hit, "pad_hit_error_m": pad_error,
            "visor_first_hit": face_hit, "pad_cap_distance_px": gap, "minimum_crop_margin_px": margin}


def choose_return(scene, graph, camera, raster, cap, pad, distal, face, rear):
    center = (cap + pad + face) / 3
    offset = rear - center
    rows = []
    for retreat, lateral, depth, raise_z, lens in itertools.product(
            (1, 1.25, 1.45), (-3.9, -3.2, -2.6, -2.0, -1.2, -.55, 0, .60),
            (-2.35,-1.8,-1.2,-.6,0), (-.64, -.32, 0, .38), (31, 37, 45, 54)):
        position = center + offset*retreat + Vector((lateral,depth,raise_z))
        # Confirm both camera positions stay on the same actor/CRT axis side.
        axis = cap - face
        if axis.cross(position-face).z * axis.cross(rear-face).z <= 0:
            continue
        view = raster_view(camera, position, center, lens, raster)
        facts = measure_return(scene, graph, view, cap, pad, distal, face)
        rows.append((facts, position, center, lens))
    passed = [r for r in rows if r[0]["pass"]]
    if not passed:
        return None, [r[0] for r in rows]
    return max(passed, key=lambda r: min(r[0]["pad_cap_distance_px"], 620) +
               .28*r[0]["minimum_crop_margin_px"] + min(r[0]["hand_surface_samples"],35) +
               (35 if r[0]["visor_first_hit"] == VISOR else 0)), [r[0] for r in rows]


def set_camera(camera, choice):
    _, position, aim, lens = choice
    camera.matrix_world = look_pose(position, aim)
    camera.data.lens = lens
    camera.data.dof.use_dof = False


def phosphor(scene):
    tree = scene.objects[SCREEN].active_material.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes["Principled BSDF"]
    strength = bsdf.inputs["Emission Strength"]
    if strength.is_linked or not bsdf.inputs["Emission Color"].is_linked:
        raise ValueError("incumbent CRT phosphor socket or U8B spill source changed")
    old = bsdf.inputs["Emission Color"].links[0].from_socket

    def operand(socket, value):
        if isinstance(value, (float, int)):
            socket.default_value = value
        else:
            links.new(value, socket)

    def math_node(op, a, b):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        operand(node.inputs[0], a)
        operand(node.inputs[1], b)
        return node.outputs[0]

    coords = nodes.new("ShaderNodeTexCoord")
    separate = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coords.outputs["Generated"], separate.inputs[0])
    x, y, z = [separate.outputs[n] for n in ("X", "Y", "Z")]
    left, top, tip = TRIANGLE
    slope = (tip[1]-left[1])/(tip[0]-left[0])
    delta = math_node("MULTIPLY", math_node("SUBTRACT", x, left[0]), slope)
    lower = math_node("ADD", left[1], delta)
    upper = math_node("SUBTRACT", top[1], delta)
    mask = math_node("MULTIPLY", math_node("GREATER_THAN", x, left[0]),
                     math_node("MULTIPLY", math_node("GREATER_THAN", z, lower),
                               math_node("LESS_THAN", z, upper)))
    front = math_node("LESS_THAN", y, .018)
    uniform = nodes.new("ShaderNodeValue")
    uniform.name = MODE
    uniform.outputs[0].default_value = 0
    masked = math_node("ADD", math_node("MULTIPLY", mask, math_node("SUBTRACT", 1, uniform.outputs[0])),
                       math_node("MULTIPLY", .135, uniform.outputs[0]))
    gate = nodes.new("ShaderNodeValue")
    gate.name = GATE
    level = gate.outputs[0]
    for frame, value in ((1,0), (LAST,0), (INSERT,.86), (INSERT+2,1), (END,1)):
        level.default_value = value
        level.keyframe_insert("default_value", frame=frame)
    for curve in tree.animation_data.action.fcurves:
        if curve.data_path == level.path_from_id("default_value"):
            for key in curve.keyframe_points:
                key.interpolation = "CONSTANT" if key.co.x <= LAST else "LINEAR"
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "ADD"
    mix.use_clamp = False
    links.new(math_node("MULTIPLY", level, math_node("MULTIPLY", front, masked)), mix.inputs[0])
    links.new(old, mix.inputs[1])
    mix.inputs[2].default_value = (.20, 2.25, 1.50, 1)
    links.new(mix.outputs[0], bsdf.inputs["Emission Color"])
    return level


def append(scene, output, gaze_frame):
    checkpoint()
    directory, receipt = incumbent(Path(bpy.data.filepath).parent)
    old_markers = [[m.frame,m.camera.name] for m in sorted(scene.timeline_markers,key=lambda m:m.frame)]
    if (scene.frame_start, scene.frame_end) != (1,LAST) or old_markers != read(CUTS)["markers"]:
        raise ValueError("incumbent cut timeline differs from the inherited contract")
    raster = Raster.from_scene(scene)
    if raster.size != (WIDTH,HEIGHT):
        raise ValueError("incumbent delivery crop changed")
    scene.frame_set(LAST)
    graph = bpy.context.evaluated_depsgraph_get()
    rear = scene.camera.evaluated_get(graph).matrix_world.translation.copy()
    face_obj = scene.objects[VISOR].evaluated_get(graph)
    face = face_obj.matrix_world @ (sum((Vector(p) for p in face_obj.bound_box), Vector()) / 8)
    point, normal = plane(scene.objects[SCREEN].evaluated_get(graph))
    cap = cap_location(scene, graph)
    pad, distal = hand_points(scene, graph)
    insert = study_camera(scene, INSERT_NAME, 47, .02)
    returning = study_camera(scene, RETURN_NAME, 45, .05)
    graph = bpy.context.evaluated_depsgraph_get()
    answer, insert_survey = choose_insert(scene, graph, insert, raster, point, normal, face)
    closing, return_survey = choose_return(scene, graph, returning, raster, cap, pad, distal, face, rear)
    data = {"geometry_world": {"rear": list(rear), "face": list(face), "cap": list(cap), "pad": list(pad)}, "source_scene_sha256": sha(directory/"take.blend"), "source_receipt_sha256": receipt,
            "insert_survey": insert_survey, "return_survey": return_survey,
            "failed": [name for name, row in (("insert_outline",answer),("return_coverage",closing)) if row is None]}
    evidence = output.parent / "projection.json"
    if data["failed"]:
        write(evidence, data)
        raise ValueError(f"projection HOLD: {data['failed']}")
    hidden = View.from_object(scene.camera, graph, raster)
    data["hidden_pad_control"] = measure_return(scene, graph, hidden, cap, pad, distal, face)
    data["insert_selection"] = [list(answer[1]), list(answer[2]), answer[3]]
    data["return_selection"] = [list(closing[1]), list(closing[2]), closing[3]]
    set_camera(insert, answer)
    set_camera(returning, closing)
    for frame, camera in ((INSERT,insert),(RETURN,returning)):
        scene.timeline_markers.new(camera.name, frame=frame).camera = camera
    level = phosphor(scene)
    scene.frame_end = END
    source_cues, press, ignition = cues()
    data["press_ignition_frames"] = [press, ignition]
    data["gaze_at_screen_frame"] = gaze_frame
    data["levels"] = {}
    data["insert_frames"], data["return_frames"] = {}, {}
    for frame in range(1, END+1):
        if frame % 12 == 0:
            checkpoint()
        scene.frame_set(frame)
        data["levels"][frame] = float(level.default_value)
        if frame < INSERT:
            continue
        graph = bpy.context.evaluated_depsgraph_get()
        view = View.from_object(scene.camera, graph, raster)
        if frame < RETURN:
            point, normal = plane(scene.objects[SCREEN].evaluated_get(graph))
            data["insert_frames"][frame] = measure_insert(scene, graph, view, point, normal)
        else:
            cap = cap_location(scene, graph)
            pad, distal = hand_points(scene, graph)
            data["return_frames"][frame] = measure_return(scene, graph, view, cap, pad, distal, face)
    data["failed"] = [name for name, rows in (("insert_outline",data["insert_frames"]),
                                              ("return_coverage",data["return_frames"]))
                      if not all(row["pass"] for row in rows.values())]
    data["raster"] = raster.size
    data["fps"] = source_cues["fps"]
    write(evidence, data)
    if data["failed"]:
        raise ValueError(f"projection HOLD: {data['failed']}")
    scene.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    data["candidate_scene_sha256"] = sha(output)
    write(evidence, data)


if __name__ == "__main__":
    arguments = sys.argv[sys.argv.index("--")+1:]
    destination = Path(arguments[0]).resolve()
    if (Path(__file__).resolve().parent not in destination.parents or destination.suffix != ".blend"):
        raise ValueError("port output must be a Blender file in this lane")
    landing = 251  # U11's sealed ARRIVE marker, independently replayed before publication.
    if len(arguments) == 2:
        gaze = read(Path(arguments[1]).resolve())
        if not gaze["valid_terminal_crt_hold"] or gaze["source_scene_sha256"] != sha(Path(bpy.data.filepath)):
            raise ValueError("a port needs a valid gaze witness on the retained scene")
        landing = gaze["gaze_at_screen_frame"]
    elif Path(bpy.data.filepath).parent.name != "view-u11":
        raise ValueError("a port needs a terminal gaze witness for the selected incumbent")
    append(bpy.context.scene, destination, landing)
