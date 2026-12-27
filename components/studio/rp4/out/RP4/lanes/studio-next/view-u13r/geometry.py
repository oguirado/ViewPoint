"""Measure the cut in camera pixels and physical cap space before rendering."""
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.geometry import convex_hull_2d

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
sys.path[:0] = [str(ROOT), str(LANES/"view-u1b"), str(LANES/"view-u2")]
from scope import GIB, available, closed_window
from phrase import CAP, HAND, PAD, PHASES, REQUIRED, bake, make_phrase, seek
from rig_contract import cap_location
from view import Raster, View, look_pose

PLAY = {CAP, "PLAY triangle"}
BODY = "GemDroid Studio"
TORSO = {"bone_1", "bone_2", "bone_3", "bone_4"}
RETURN = "CINE G · Return to PLAY"
MIN_GAP = .025
MIN_HAND_SEEN = 15
MIN_TRAVEL = 220
MIN_SEPARATION = 24


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("geometry checkpoint refused")


def hit_name(scene, graph, eye, point, slack):
    ray = point - eye
    hit, actual, _, _, obj, _ = scene.ray_cast(graph, eye, ray.normalized(), distance=ray.length+slack)
    return (obj.name, (point-actual).length) if hit else (None, None)


def hull(points):
    vectors = [Vector(point) for point in points]
    return [vectors[index] for index in convex_hull_2d(vectors)]


def signed_distance(point, polygon):
    point = Vector(point)
    edges = list(zip(polygon, polygon[1:] + polygon[:1]))
    cross = [(b-a).cross(point-a) for a,b in edges]
    outside = min(cross) < 0 < max(cross)
    distances = []
    for a,b in edges:
        edge = b-a
        u = max(0., min(1., (point-a).dot(edge) / edge.length_squared))
        distances.append((point - a - u*edge).length)
    return min(distances) * (1 if outside else -1)


def measure(scene, graph, view, baseline_cap):
    hand_src = scene.objects[HAND]
    hand = hand_src.evaluated_get(graph)
    distal = [v.index for v in hand_src.data.vertices if v.co.z < .60]
    points = [hand.matrix_world @ v.co for v in hand.data.vertices]
    pad = points[PAD]
    cap = cap_location(scene, graph)
    cap_obj = scene.objects[CAP].evaluated_get(graph)
    axis = cap_obj.matrix_world.to_3x3().col[2].normalized()
    fronts = [(cap_obj.matrix_world @ v.co).dot(axis) for v in cap_obj.data.vertices]
    triangle = scene.objects["PLAY triangle"].evaluated_get(graph)
    fronts += [(triangle.matrix_world @ v.co).dot(axis) for v in triangle.data.vertices]
    clear = min(fronts) - max(point.dot(axis) for point in points)
    projections = [view.project(points[index]) for index in distal[::3]]
    eye = view.world_from_camera.translation
    hits = [hit_name(scene, graph, eye, points[index], .012) if p.status == "in_frame" else (None, None)
            for index,p in zip(distal[::3],projections,strict=True)]
    seen = [p.pixel for p,(name,error) in zip(projections,hits,strict=True) if name == HAND and error <= .024]
    torso_hits = sum(name == BODY for name,_ in hits)
    body_src = scene.objects[BODY]
    body = body_src.evaluated_get(graph)
    groups = {g.index for g in body_src.vertex_groups if g.name in TORSO}
    torso_indices = [v.index for v in list(body_src.data.vertices)[::2]
                     if sum(g.weight for g in v.groups if g.group in groups) >= .65]
    silhouette = hull([p.pixel for i in torso_indices
                       if (p := view.project(body.matrix_world @ body.data.vertices[i].co)).pixel is not None])
    pad_p = view.project(pad)
    cap_p = view.project(cap)
    cap_hit, _ = hit_name(scene, graph, eye, cap, .012)
    margin = min((min(x,y,1920-x,1080-y) for x,y in seen), default=0.)
    return {"pad_world_m": list(pad), "pad_px": pad_p.pixel, "cap_px": cap_p.pixel,
            "cap_visible": cap_p.status == "in_frame" and cap_hit in PLAY,
            "pad_in_crop": pad_p.status == "in_frame", "visible_distal_samples": len(seen),
            "torso_first_hits": torso_hits, "hand_crop_margin_px": margin,
            "pad_torso_gap_px": signed_distance(pad_p.pixel,silhouette) if pad_p.pixel else None,
            "distal_torso_gap_px": min((signed_distance(p,silhouette) for p in seen), default=None),
            "clearance_m": clear, "cap_displacement_m": (cap-baseline_cap).length}


def gate(rows, first, last):
    stop = first + PHASES[0]
    leave = stop + PHASES[1]
    rest = leave + PHASES[2]
    start, peak, end = [rows[t] for t in (first,stop,rest)]
    travel = (math.dist(start["pad_px"],peak["pad_px"])
              if start["pad_px"] and peak["pad_px"] else 0.)
    distances = [math.dist(rows[t]["pad_px"],rows[t]["cap_px"]) for t in (first,stop,rest)
                 if rows[t]["pad_px"] and rows[t]["cap_px"]]
    dwell = [rows[t] for t in rows if stop <= t <= leave]
    motion_t = sorted(rows)
    def speeds(a, b):
        times = [t for t in motion_t if a <= t <= b]
        return [math.dist(rows[t]["pad_world_m"],rows[u]["pad_world_m"])/(u-t)
                for t,u in zip(times,times[1:])]
    reach = speeds(first,stop)
    withdraw = speeds(leave,rest)
    peak_speed = max(reach+withdraw)
    dwell_motion = max(math.dist(peak["pad_world_m"],r["pad_world_m"]) for r in dwell)
    rest_error = max(math.dist(start["pad_world_m"],r["pad_world_m"]) for t,r in rows.items() if t >= rest)
    clearance = min(r["clearance_m"] for r in rows.values())
    cap_delta = max(r["cap_displacement_m"] for r in rows.values())
    min_seen = min(r["visible_distal_samples"] for r in rows.values())
    peak_gap = min(r["distal_torso_gap_px"] if r["distal_torso_gap_px"] is not None else -1.
                   for r in dwell)
    all_visible = all(r["cap_visible"] and r["pad_in_crop"] and r["hand_crop_margin_px"] >= 8
                      for r in rows.values())
    visibility = all_visible and min_seen >= MIN_HAND_SEEN and peak_gap >= MIN_SEPARATION
    timing = (last-first >= REQUIRED and dwell_motion < .002 and rest_error < .002
              and peak_speed < .105 and max(reach[0],reach[-1],withdraw[0],withdraw[-1]) < .02)
    choreography = len(distances) == 3 and travel >= MIN_TRAVEL and distances[0]-distances[1] >= 180 and abs(distances[2]-distances[0]) < 3
    return {"failed": [name for name, ok in (
                ("visibility",visibility), ("timing",timing), ("blocking",choreography),
                ("contact",clearance >= MIN_GAP and cap_delta <= .0001)) if not ok],
            "required_intervals": REQUIRED, "available_intervals": last-first,
            "phase_intervals": dict(zip(("reach","pause","withdraw","settle"),PHASES,strict=True)),
            "boundaries": [first,stop,leave,rest,last], "travel_px":travel, "pad_cap_distances_px":distances,
            "minimum_pause_hand_torso_gap_px":peak_gap, "minimum_clearance_m":clearance,
            "max_cap_displacement_m":cap_delta, "max_pause_pad_drift_m":dwell_motion,
            "max_settle_pad_drift_m":rest_error, "min_visible_distal_samples":min_seen,
            "peak_speed_m_per_frame":peak_speed, "edge_speed_m_per_frame":[reach[0],reach[-1],withdraw[0],withdraw[-1]], "all_frames_keep_hand_and_cap_in_crop":all_visible}


def write(path, data):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
    pending.replace(path)


def project(camera, graph, raster, pose=None):
    if pose is None:
        view = View.from_object(camera, graph, raster)
    else:
        original = View.from_object(camera, graph, raster)
        view = View.build("torso occlusion control", pose, original.optics, raster)
    if not isinstance(view, View):
        raise ValueError(view.reason)
    return view


def control_visibility(scene, camera, raster, rows, boundaries, baseline_cap):
    first, stop, leave, rest, last = boundaries
    graph = seek(scene, stop)
    centre = scene.objects["Armature"].evaluated_get(graph).matrix_world @ (
        scene.objects["Armature"].evaluated_get(graph).pose.bones["bone_2"].head)
    pad = Vector(rows[stop]["pad_world_m"])
    baseline = camera.matrix_world.translation.copy()
    toward = (centre-pad).normalized()
    lateral = Vector((0,0,1)).cross(toward).normalized()
    for rise in (0., .3, -.3, .65):
        for shift in (0., .3, -.3, .65, -.65, 1., -1.):
            eye = centre + toward * (baseline-centre).length + lateral*shift + Vector((0,0,rise))
            pose = look_pose(eye, (centre + baseline_cap + pad)/3)
            row = measure(scene, graph, project(camera,graph,raster,pose), baseline_cap)
            if row["torso_first_hits"] >= MIN_HAND_SEEN and row["visible_distal_samples"] < MIN_HAND_SEEN:
                check = {t: measure(scene, g, project(camera,g,raster,pose), baseline_cap)
                         for t in (first,stop,leave,rest,last) if (g := seek(scene,t)) is not None}
                match = max(math.dist(rows[t]["pad_world_m"],r["pad_world_m"]) for t,r in check.items())
                failed = ["visibility"] if match < 1e-6 and min(r["visible_distal_samples"] for r in check.values()) < MIN_HAND_SEEN else []
                return {"failed":failed,"camera_world_m":list(eye),"peak":row,"matched_pad_motion_max_error_m":match,
                        "same_timing":True,"clearance_m":min(r["clearance_m"] for r in check.values())}
    return {"failed":[],"reason":"no independent occlusion contrast found"}


def control_contact(scene, camera, raster, baseline_cap, peak, stroke, peak_reference):
    graph = seek(scene, peak)
    cap = scene.objects[CAP]
    triangle = scene.objects["PLAY triangle"]
    matrices = {obj.name: obj.matrix_world.copy() for obj in (cap,triangle)}
    for obj in (cap,triangle):
        if obj.parent != cap:
            matrix = matrices[obj.name].copy()
            matrix.translation += stroke
            obj.matrix_world = matrix
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    row = measure(scene,graph,project(camera,graph,raster),baseline_cap)
    for obj in (cap,triangle):
        if obj.parent != cap:
            obj.matrix_world = matrices[obj.name]
    bpy.context.view_layer.update()
    arm_same = math.dist(row["pad_world_m"],peak_reference["pad_world_m"]) < 1e-6
    visible = row["cap_visible"] and row["visible_distal_samples"] >= MIN_HAND_SEEN and row["distal_torso_gap_px"] >= MIN_SEPARATION
    failures = ["contact"] if row["cap_displacement_m"] > .0001 and arm_same and visible else []
    return {"failed":failures,"same_arm":arm_same,"row":row,"stroke_world_m":list(stroke)}


def main():
    checkpoint()
    scene = bpy.context.scene
    marker, = [m for m in scene.timeline_markers if m.camera and m.camera.name == RETURN]
    first, last = marker.frame, scene.frame_end
    out = Path(sys.argv[sys.argv.index("--")+1])
    if last-first < REQUIRED:
        write(out/"preflight.json", {"failed":["timing"],"required_intervals":REQUIRED,"available_intervals":last-first})
        return
    graph = seek(scene,first)
    baseline_cap = cap_location(scene,graph)
    cap_samples = [(f,cap_location(scene,seek(scene,f))) for f in range(208,236)]
    down = max(cap_samples, key=lambda row: (row[1]-baseline_cap).length)
    stroke = down[1]-baseline_cap
    geometry = tuple(float(v) for v in sys.argv[sys.argv.index("--")+2:])
    channel_rows, reference = make_phrase(scene,first,last,marker.camera,215,*geometry)
    bake(scene,channel_rows,first)
    raster = Raster.from_scene(scene)
    rows = {}
    for tick in range(first*4,last*4+1):
        if tick % 24 == 0:
            checkpoint()
        time = tick/4
        graph = seek(scene,time)
        rows[time] = measure(scene,graph,project(marker.camera,graph,raster),baseline_cap)
    stats = gate(rows,first,last)
    result = {"source":str(Path(bpy.data.filepath).resolve()),"reference":reference,
              "rest_cap_world_m":list(baseline_cap), "incumbent_stroke_frame":down[0],
              "incumbent_stroke_world_m":list(stroke),"stats":stats,"samples":rows}
    write(out/"preflight.json",result)
    print(json.dumps(stats),flush=True)
    if stats["failed"]:
        return
    seek(scene,first)
    bpy.context.preferences.filepaths.save_version = 0
    scene_path = out/"take.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(scene_path), compress=True, relative_remap=False)
    for prefix,path in (("source_scene",Path(result["source"])),("candidate_scene",scene_path)):
        with path.open("rb") as stream:
            result[f"{prefix}_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    write(out/"preflight.json",result)
    visibility = control_visibility(scene,marker.camera,raster,rows,stats["boundaries"],baseline_cap)
    contact = control_contact(scene,marker.camera,raster,baseline_cap,stats["boundaries"][1],
                              stroke,rows[stats["boundaries"][1]])
    controls = {"visibility":visibility,"contact":contact}
    write(out/"controls.json",controls)
    print(json.dumps({key: row["failed"] for key,row in controls.items()}),flush=True)


if __name__ == "__main__":
    main()
