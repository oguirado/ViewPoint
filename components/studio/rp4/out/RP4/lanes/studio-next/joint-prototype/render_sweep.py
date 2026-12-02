"""Capture equal-setting CPU evidence of the incumbent and articulated SET."""
from hashlib import file_digest, sha256
import json
from math import cos, radians, sin
from pathlib import Path
import sys
from time import monotonic

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parent
OUT = ROOT/"evidence/renders"
OUT.mkdir(exist_ok=True)
REG = json.loads((ROOT/"TOLERANCES.json").read_text())
AUDIT = json.loads((ROOT/"evidence/audit-positive.json").read_text())
SCENE = bpy.context.scene
RIG = bpy.data.objects["Armature"]
SET_CAMERA = SCENE.camera
SET_LIGHTS = [o.name for o in SCENE.objects if o.type == "LIGHT"]
META = json.loads(SCENE["sn_b_joint"])
ASSEMBLY = bpy.data.collections[META["collection"]]
BASE = [bpy.data.objects[n] for n in META["incumbent_objects"]]
DIAG_HIDE = [o for o in SCENE.objects if o.name in ("Back wall","Left wall","Back rail",
                                                    "Back skirting","Left skirting","Television")
             or o.name.startswith(("Wall seam","Stand ","CRT ","Button ","PLAY "))]
DATA = bpy.data.cameras.new("Diagnostic orthographic camera")
CAMERA = bpy.data.objects.new(DATA.name, DATA)
SCENE.collection.objects.link(CAMERA)
DATA.type = "ORTHO"
DATA.clip_end = 30
SCENE.render.resolution_x, SCENE.render.resolution_y = 512, 288
SCENE.render.resolution_percentage = 100
SCENE.render.threads_mode, SCENE.render.threads = "FIXED", 4
SCENE.eevee.taa_render_samples = 2
SCENE.render.image_settings.file_format = "PNG"
SCENE.render.image_settings.color_mode = "RGB"
VERSIONS = ("incumbent", "articulated")


def ram():
    line = next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))
    return int(line.split()[1])/1024**2


def switch(version):
    ASSEMBLY.hide_render = version == "incumbent"
    for obj in BASE:
        obj.hide_render = version != "incumbent"


def render(name, details):
    if ram() < 20:
        raise RuntimeError("RAM checkpoint during CPU sweep")
    target = OUT/f"{name}.png"
    prior = PREVIOUS.get(target.name)
    if (prior and target.is_file() and sha256(target.read_bytes()).hexdigest() == prior["sha256"] and
            all(prior.get(key) == value for key,value in details.items())):
        ENTRIES.append(prior)
        return
    SCENE.render.filepath = str(target)
    t = monotonic()
    bpy.ops.render.render(write_still=True)
    if not target.is_file():
        raise RuntimeError(f"render missing {target}")
    detail = {"file": str(target.relative_to(ROOT)), "sha256": sha256(target.read_bytes()).hexdigest(),
              "seconds": monotonic()-t, **details}
    ENTRIES.append(detail)
    (OUT/"RENDERS.partial.json").write_text(json.dumps({"candidate_sha256":candidate_sha,
        "entries":ENTRIES}, indent=2, sort_keys=True)+"\n")


def world_look(yaw, pitch, focus):
    a, e = radians(yaw), radians(pitch)
    d = Vector((cos(e)*cos(a), cos(e)*sin(a), sin(e)))
    CAMERA.location = focus+d*4.5
    CAMERA.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()


def frame_at(position):
    frame = int(position)
    sub = position-frame
    SCENE.frame_set(frame, subframe=sub)


def lip_gaps(joint):
    socket, ball = (bpy.data.objects[joint[k]] for k in ("socket", "ball"))
    ball.data.calc_loop_triangles()
    tree = BVHTree.FromPolygons([ball.matrix_world @ v.co for v in ball.data.vertices],
                               [tuple(t.vertices) for t in ball.data.loop_triangles], all_triangles=True)
    axis = Vector(joint["mouth_axis_local"]).normalized()
    race_radius = joint["ball_radius_m"]+joint["race_clearance_m"]
    race = [v.co for v in socket.data.vertices if abs(v.co.length-race_radius)<.00001]
    depth = max(p.dot(axis) for p in race)
    gaps = []
    for vertex in race:
        if abs(vertex.dot(axis)-depth) > .00001:
            continue
        point = socket.matrix_world @ vertex
        direction = (ball.matrix_world.translation-point).normalized()
        hit, _, _, _ = tree.ray_cast(point,direction,.003)
        if hit is None:
            raise RuntimeError(f"calibrated lip ray missed the ball: {joint['name']}")
        gaps.append(point-hit)
    return gaps


def scope_render(poses):
    SCENE.camera = CAMERA
    SCENE.render.resolution_x, SCENE.render.resolution_y = 540, 540
    for obj in DIAG_HIDE:
        obj.hide_render = True
    yaw = REG["sweep_target"]["azimuth_degrees"]
    pitch = REG["sweep_target"]["elevation_degrees"]
    for f, joint_name in poses:
        frame_at(f)
        joint = next((row for row in META["joints"] if row["name"] == joint_name), None)
        if joint is None:
            root = RIG.matrix_world @ RIG.pose.bones["bone_0"].head
            focus, gaps, DATA.ortho_scale = Vector((root.x,root.y,.92)), [], 2.20
        else:
            focus = bpy.data.objects[joint["socket"]].matrix_world.translation.copy()
            gaps = lip_gaps(joint)
            DATA.ortho_scale = max(.20,joint["ball_radius_m"]*5.5)
        name = f"{int(f):03d}_{int(round((f-int(f))*100)):02d}_{joint_name or 'full'}"
        for version in VERSIONS:
            switch(version)
            for i, (a,e) in enumerate(zip(yaw,pitch),1):
                world_look(a,e,focus)
                bpy.context.view_layer.update()
                direction = (CAMERA.location-focus).normalized()
                proj = [1000*(gap-direction*gap.dot(direction)).length for gap in gaps]
                metric = {"lip_ray_count":len(proj),"max_projected_lip_gap_mm":max(proj)} if (
                    proj and version == "articulated") else {}
                render(f"sweep_{name}_{i}_{version}",
                       {"kind":"sweep", "set_frame":f, "route":version, "angle":i,
                        "azimuth_deg":a,"elevation_deg":e,"joint":joint_name,"ortho_m": DATA.ortho_scale,
                        "mm_per_px": 1000*DATA.ortho_scale/SCENE.render.resolution_x,
                        "focus_m":list(focus), "camera_matrix":[list(row) for row in CAMERA.matrix_world], **metric})
    return [o.name for o in DIAG_HIDE]


ENTRIES = []
with open(bpy.data.filepath, "rb") as stream:
    candidate_sha = file_digest(stream, "sha256").hexdigest()
partial = OUT/"RENDERS.partial.json"
cache = partial if partial.exists() else OUT/"RENDERS.json"
saved = json.loads(cache.read_text()) if cache.exists() else {}
PREVIOUS = {Path(entry["file"]).name:entry for entry in saved["entries"]} if (
    saved.get("candidate_sha256") == candidate_sha) else {}
anchors = sorted({*REG["sweep_target"]["set_frames_inclusive"],
                  *REG["sweep_target"]["archived_failure_set_frames"]})
for version in VERSIONS:
    switch(version)
    for f in anchors:
        frame_at(f)
        render(f"set_{f:03d}_{version}", {"kind":"matched_set","set_frame":f,"route":version})

poses = [(f,None) for f in REG["sweep_target"]["mandatory_diagnostic_frames"]]
poses += sorted({(stats[metric][1], name)
                 for name, stats in AUDIT["joints"].items()
                 for metric in ("min_stem_clearance_mm", "max_swing_deg")})
hidden = scope_render(poses)
(OUT/"RENDERS.json").write_text(json.dumps({
    "schema":"sn-b-joint.matched-renders.v1", "measurement_tag":"[MEASURED]",
    "entries":ENTRIES,"candidate_sha256":candidate_sha,"camera":SET_CAMERA.name,"lighting":SET_LIGHTS,"engine":SCENE.render.engine,
    "archived_camera_lights_unchanged_in_set":True,
    "sweep_set_occluders_hidden":hidden,"sweep_poses":poses,"set_anchor_frames":anchors,
    "render_seconds":sum(e["seconds"] for e in ENTRIES)
}, indent=2, sort_keys=True)+"\n")
partial.unlink(missing_ok=True)
