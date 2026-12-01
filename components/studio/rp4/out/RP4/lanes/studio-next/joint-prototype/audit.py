"""Reopen an authored SET and measure actual geometry and baked motion."""
from collections import Counter
from hashlib import file_digest, sha256
from itertools import combinations
import json
from math import acos, asin, cos, degrees, pi, radians, sin
from pathlib import Path
from struct import pack
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fit_scope import stop_surfaces

REG = json.loads((ROOT / "TOLERANCES.json").read_text())
LIM = REG["limits_target"]
FROZEN = ROOT.parent/"incumbent/frozen/takes/run-mck55gvf"
ARGS = sys.argv[sys.argv.index("--")+1:]
MODE = ARGS[0]
with open(bpy.data.filepath,"rb") as handle:
    CANDIDATE_SHA = file_digest(handle,"sha256").hexdigest()
OUT = Path(ARGS[1]).resolve() if len(ARGS)>1 else ROOT / "evidence"
SCENE = bpy.context.scene
META = json.loads(SCENE["sn_b_joint"])
PARTS = bpy.data.collections[META["collection"]]
RIG = bpy.data.objects["Armature"]


def world_data(scene, rig):
    lights = sorted((o for o in scene.objects if o.type == "LIGHT"), key=lambda o: o.name)
    cap, screen, floor = (bpy.data.objects[name] for name in ("PLAY Button","CRT Screen","Floor"))
    items = [scene.camera, *lights, cap, screen, floor]
    state = [item.name for item in items]
    values = [scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base,
              scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
              scene.unit_settings.scale_length, scene.camera.data.lens, scene.camera.data.clip_start,
              scene.camera.data.clip_end, scene.camera.data.shift_x, scene.camera.data.shift_y,
              scene.camera.data.sensor_width]
    for item in items:
        values.extend(v for row in item.matrix_world for v in row)
        if item.type == "LIGHT":
            values.extend((item.data.energy, *item.data.color,
                           getattr(item.data,"size",0), getattr(item.data,"size_y",0)))
    values.extend(v for bone in rig.pose.bones for row in rig.matrix_world @ bone.matrix for v in row)
    for material in [cap.active_material, screen.active_material]:
        state.append(material.name)
        for node in material.node_tree.nodes:
            for socket in node.inputs:
                if hasattr(socket, "default_value"):
                    value = socket.default_value
                    if isinstance(value, (float, int)):
                        values.append(value)
                    elif hasattr(value, "__len__"):
                        values.extend(value)
    return state, values


def sample_positions():
    subdivisions = LIM["relative_motion_substeps_per_frame"]
    return [(i // subdivisions + 1, (i % subdivisions)/subdivisions)
            for i in range((REG["sweep_target"]["set_frames_inclusive"][1]-1)*subdivisions + 1)]


def fingerprint(scene, rig, positions):
    digest = sha256()
    for frame, sub in positions:
        scene.frame_set(frame, subframe=sub)
        names, floats = world_data(scene, rig)
        digest.update(json.dumps(names).encode())
        digest.update(pack(f"<{len(floats)}d", *floats))
    return digest.hexdigest()


def topology(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    result = {"loose_edges": sum(e.is_wire for e in bm.edges),
              "boundary_edges": sum(e.is_boundary for e in bm.edges),
              "nonmanifold_edges": sum(not e.is_manifold for e in bm.edges),
              "zero_area_faces": sum(f.calc_area() < 1e-12 for f in bm.faces),
              "volume_mm3": abs(bm.calc_volume(signed=True))*1e9}
    bm.free()
    obj.data.calc_loop_triangles()
    result["triangles"] = len(obj.data.loop_triangles)
    return result


def face_planes(obj, vertex_filter):
    obj.data.calc_loop_triangles()
    vertices = [v.co.copy() for v in obj.data.vertices]
    triangles = [t.vertices for t in obj.data.loop_triangles
                 if all(vertex_filter(vertices[i]) for i in t.vertices)]
    distances = []
    for tri in triangles:
        a,b,c = [vertices[i] for i in tri]
        n = (b-a).cross(c-a)
        if n.length > 0:
            distances.append(abs(n.normalized().dot(a)))
    if not distances:
        raise RuntimeError(f"empty measured race surface: {obj.name}")
    return min(distances), max(v.length for v in vertices if vertex_filter(v))


def facet_stats():
    rows = {}
    for joint in META["joints"]:
        socket, ball = (bpy.data.objects[joint[k]] for k in ("socket", "ball"))
        radius = joint["ball_radius_m"]
        ball_min, ball_max = face_planes(ball, lambda v: True)
        cup_min, cup_max = face_planes(socket, lambda v: v.length < radius+.002)
        mouth_axis = Vector(joint["mouth_axis_local"]).normalized()
        lip = [v.co for v in socket.data.vertices if v.co.length < radius+.002]
        mouth = max(v.dot(mouth_axis) for v in lip)
        opening_radius = max((v-v.dot(mouth_axis)*mouth_axis).length for v in lip
                             if abs(v.dot(mouth_axis)-mouth)<.00001)
        retention_mm = (ball_min-opening_radius)*1000
        rows[joint["name"]] = dict(ball_min=ball_min, ball_max=ball_max, cup_min=cup_min, cup_max=cup_max,
                                   minimum_capture_margin_mm=retention_mm,
                                   max_pivot_mm=(-1, None), max_gap_mm=(-1,None),
                                   min_clearance_mm=(1e9,None), max_swing_deg=(-1,None),
                                   min_stem_clearance_mm=(1e9,None))
    return rows


def pose_joints(rows, position):
    minimum = LIM["minimum_hard_part_clearance_mm"]
    frame = position[0]+position[1]
    violations = set()
    swings = []
    for joint in META["joints"]:
        name = joint["name"]
        socket, ball = (bpy.data.objects[joint[k]] for k in ("socket", "ball"))
        parent, child = socket.matrix_world, ball.matrix_world
        offset = (parent.translation-child.translation).length*1000
        row = rows[name]
        axis = parent.to_3x3() @ Vector(joint["mouth_axis_local"])
        direction = child.to_3x3() @ Vector(joint["stem_axis_local"])
        theta = degrees(acos(max(-1., min(1., axis.normalized().dot(direction.normalized())))))
        swings.append(theta)
        stem_angle = degrees(asin(joint["stem_ratio"]))
        tangent = max(-90., min(90., joint["mouth_half_angle_deg"]-theta-stem_angle))
        clearance = row["ball_max"]*1000*np.sin(np.deg2rad(tangent))-offset
        low = (row["cup_min"]-row["ball_max"])*1000-offset
        high = (row["cup_max"]-row["ball_min"])*1000+offset
        for key, value, select in [
            ("max_pivot_mm",offset,max),("max_gap_mm",high,max),
            ("min_clearance_mm",low,min),("max_swing_deg",theta,max),
            ("min_stem_clearance_mm",clearance,min)
        ]:
            row[key] = select(row[key], (float(value), frame), key=lambda v:v[0])
        if offset > LIM["pivot_offset_max_mm"]:
            violations.add(f"{name}:eccentric_pivot")
        if low < LIM["seat_clearance_min_mm"]:
            violations.add(f"{name}:race_interference")
        if high > LIM["seat_clearance_max_mm"]:
            violations.add(f"{name}:disengaged_seat")
        if clearance < minimum:
            violations.add(f"{name}:mouth_stem_interference")
    return violations, swings


def boot_bottom(obj):
    obj.data.calc_loop_triangles()
    z = min(v.co.z for v in obj.data.vertices)
    return [[obj.data.vertices[i].co.copy() for i in tri.vertices] for tri in obj.data.loop_triangles
            if all(abs(obj.data.vertices[i].co.z-z)<1e-6 for i in tri.vertices)]


def measure_sole(obj, patch, z_floor):
    # The flat load patch area is clipped against the measured floor band.
    def clip(poly, limit, sign):
        out = []
        for a,b in zip(poly[-1:]+poly[:-1],poly):
            inside_a, inside_b = sign*(a.z-limit) <= 0, sign*(b.z-limit) <= 0
            if inside_a != inside_b:
                out.append(a.lerp(b, (limit-a.z)/(b.z-a.z)))
            if inside_b:
                out.append(b)
        return out

    def area(poly):
        if len(poly)<3:
            return 0.0
        return abs(sum(a.x*b.y-b.x*a.y for a,b in zip(poly[-1:]+poly[:-1],poly)))*.5

    world = [[obj.matrix_world @ v for v in triangle] for triangle in patch]
    band = LIM["sole_plane_band_mm"]/1000.
    full, supported = 0., 0.
    for tri in world:
        full += area(tri)
        polygon = clip(tri, z_floor+band, 1)
        supported += area(clip(polygon, z_floor-band, -1))
    return supported*1e6, supported/full if full else 0., min(v.z-z_floor for tri in world for v in tri)*1000


def first_stop_contact(angles, contacts, qualifies):
    """Refine the first sampled transition from clear to contact."""
    before = None
    for angle in angles:
        pairs = contacts(angle)
        if qualifies(pairs):
            if before is not None:
                for _ in range(6):
                    mid = (before+angle)/2
                    if qualifies(contacts(mid)):
                        angle = mid
                    else:
                        before = mid
            return {"last_clear_deg":before, "first_contact_deg":angle,
                    "pairs":contacts(angle)}
        before = angle
    return {"last_clear_deg":None, "first_contact_deg":None, "pairs":[]}


def audit_hard_stops(rows, violations, only=None):
    SCENE.frame_set(1)
    steps = 0
    for joint in META["joints"]:
        name = joint["name"]
        if only is not None and name != only:
            continue
        limit = joint["swing_hard_stop_deg"]
        socket, stem = (bpy.data.objects[joint[key]] for key in ("socket", "stem"))
        inverse = socket.matrix_world.inverted()
        pivot = inverse @ bpy.data.objects[joint["ball"]].matrix_world.translation
        axis = Vector(joint["mouth_axis_local"]).normalized()
        stem_axis = ((inverse @ stem.matrix_world).to_3x3() @ Vector(joint["stem_axis_local"])).normalized()
        basis_x = axis.orthogonal().normalized()
        basis_y = axis.cross(basis_x)
        side, label = name.split(".")
        child = {"shoulder":"upper arm | pressure shell", "elbow":"forearm | pressure shell",
                 "wrist":None, "hip":"upper leg | pressure shell", "knee":"lower leg | pressure shell",
                 "ankle":"boot | armored upper"}[label]
        fixed_names, moving_names = stop_surfaces(joint, f"{side}.{child}" if child else
                                                 f"{side}.hand | original baked glove")
        parent_parts = [bpy.data.objects[item] for item in fixed_names]
        moving_parts = [bpy.data.objects[item] for item in moving_names]

        def surface(obj, center):
            obj.data.calc_loop_triangles()
            matrix = inverse @ obj.matrix_world
            return [matrix @ v.co-center for v in obj.data.vertices], [tuple(t.vertices) for t in obj.data.loop_triangles]

        stationary = [BVHTree.FromPolygons(*surface(obj, Vector()), all_triangles=True) for obj in parent_parts]
        mobile = [surface(obj, pivot) for obj in moving_parts]

        stop_pair = [stem.name, socket.name]

        def intersects(deg, azimuth, twist):
            direction = axis*cos(radians(deg))+(basis_x*cos(azimuth)+basis_y*sin(azimuth))*sin(radians(deg))
            orient = Quaternion(direction, twist) @ stem_axis.rotation_difference(direction)
            hits = []
            for obj, (points, triangles) in zip(moving_parts, mobile):
                moved = BVHTree.FromPolygons([orient @ point+pivot for point in points], triangles,
                                             all_triangles=True)
                hits.extend([obj.name, other.name] for other, static in zip(parent_parts, stationary)
                            if static.overlap(moved))
            return hits

        probes = []
        step = LIM["max_independent_limit_step_deg"]
        grid_step = step/4
        angle_grid = sorted({*(i*grid_step for i in range(int((limit+step)/grid_step)+1)),
                             limit-step, limit, limit+step, joint["max_fitted_swing_deg"]})
        for i in range(8):
            azimuth, twist = i*pi/4, (i%2)*pi/16
            sampled = {}

            def contacts(deg):
                if deg not in sampled:
                    sampled[deg] = intersects(deg, azimuth, twist)
                return sampled[deg]

            stem_bracket = first_stop_contact(angle_grid, contacts, lambda pairs: stop_pair in pairs)
            assembled = first_stop_contact(angle_grid, contacts, bool)
            declared = contacts(limit)
            if (stem_bracket["last_clear_deg"] is None or stem_bracket["last_clear_deg"] < limit-step
                or stem_bracket["first_contact_deg"] > limit+step):
                violations[f"{name}:hard_stop_surface_bracket"] += 1
            if (assembled["pairs"] != [stop_pair] or assembled["last_clear_deg"] is None
                or assembled["last_clear_deg"] < joint["max_fitted_swing_deg"]
                or any(pair != stop_pair for pair in declared)):
                violations[f"{name}:premature_assembled_contact"] += 1
            beyond = contacts(limit+step)
            steps += len(sampled)
            probes.append({"azimuth_deg": degrees(azimuth), "twist_deg": degrees(twist),
                           **assembled, "stem_socket_bracket":stem_bracket,
                           "at_declared_stop_pairs":declared, "beyond_declared_stop_pairs":beyond})
        rows[name]["hard_stop_grid"] = {
            "declared_stop_deg":limit, "bracket_half_width_deg":step,
            "maximum_grid_spacing_deg":grid_step, "intended_stop_pair":stop_pair, "probes":probes,
            "evaluated_surfaces":[obj.name for obj in parent_parts+moving_parts],
        }
    return steps


def fork_tip_readback():
    source = bpy.data.objects["GemDroid Studio"]
    head = bpy.data.objects["GemDroid | original baked head"]
    rest = RIG.data.bones["bone_5"].matrix_local
    points = [v.co.copy() for v in source.data.vertices
              if source.vertex_groups[max(v.groups,key=lambda g:g.weight).group].name == "bone_5"]
    middle = (min(p.x for p in points)+max(p.x for p in points))/2
    head.data.calc_loop_triangles()
    tree = BVHTree.FromPolygons([v.co for v in head.data.vertices],
                               [tuple(t.vertices) for t in head.data.loop_triangles], all_triangles=True)
    tips = {}
    for side, sign in (("left",-1),("right",1)):
        half = [p for p in points if sign*(p.x-middle) > .015]
        height = max(p.z for p in half)
        landmark = [p for p in half if p.z > height-.010]
        errors = [1000*tree.find_nearest(rest.inverted() @ p)[3] for p in landmark]
        tips[side] = {"reference_points":len(landmark),"maximum_surface_error_mm":max(errors),
                      "apex_armature_rest_m":list(max(landmark,key=lambda p:p.z)),
                      "surface_tolerance_mm":LIM["fork_tip_max_error_mm"]}
    return tips


def geometric_gate():
    if not all(bpy.data.images[name].packed_file for name in META["packed_atlas"]):
        raise RuntimeError("GemDroid baked atlas is missing")
    exterior = {o.name: topology(o) for o in PARTS.objects if o.type == "MESH"}
    violations = Counter()
    for name, t in exterior.items():
        if t["nonmanifold_edges"] > LIM["open_or_nonmanifold_edges_max"] or t["volume_mm3"] <= 0:
            violations[f"{name}:exterior_topology"] += 1
    triangles = sum(t["triangles"] for t in exterior.values())
    if triangles > LIM["asset_triangles_max"]:
        violations["exterior_plus_internals_triangle_budget"] += 1
    tips = fork_tip_readback()
    for side, tip in tips.items():
        if tip["maximum_surface_error_mm"] > LIM["fork_tip_max_error_mm"]:
            violations[f"{side}:damaged_fork_tip"] += 1
    pocket = META["hip_pocket"]
    torso_ratio = exterior["GemDroid | original baked torso"]["volume_mm3"] / (
        pocket["torso_before_volume_m3"] * 1e9)
    if not .95 <= torso_ratio <= 1.00001:
        violations["fitted_torso_exterior_volume"] += 1
    rows = facet_stats()
    for name, stats in rows.items():
        if stats["minimum_capture_margin_mm"] < LIM["minimum_hard_part_clearance_mm"]:
            violations[f"{name}:open_retaining_lip"] += 1
    hard_stop_steps = audit_hard_stops(rows, violations) if MODE == "positive" else 0
    motion = json.loads((FROZEN/"motion/animation-polish-motion.json").read_text())["feet"]
    stance = {side : {f["frame"] for f in motion[key]}
              for side,key in (("R","right"), ("L","left"))}
    sole = {side:bpy.data.objects[name] for side,name in META["soles"].items()}
    patches = {side:boot_bottom(obj) for side,obj in sole.items()}
    stats = {side:{"samples":0,"minimum_contact_area_mm2":(1e9,None),"minimum_contact_fraction":1.,
                   "minimum_height_mm":(1e9,None),"maximum_height_mm":(-1e9,None)}
             for side in sole}
    floor = bpy.data.objects["Floor"]
    z_floor = max((floor.matrix_world @ v.co).z for v in floor.data.vertices)
    positions = sample_positions() if MODE == "positive" else [(145,0.)]
    digest = sha256()
    previous = None
    max_step = 0.0
    scale = 0.0
    for frame, sub in positions:
        SCENE.frame_set(frame, subframe=sub)
        pose_rejections, now = pose_joints(rows, (frame,sub))
        violations.update(pose_rejections)
        if previous is not None:
            max_step = max(max_step, max(abs(a-b) for a,b in zip(previous,now)))
        previous = now
        scale = max(scale, max(abs(v-1) for o in PARTS.objects if o.type == "EMPTY"
                               for v in o.matrix_world.to_scale()))
        names, floats = world_data(SCENE,RIG)
        digest.update(json.dumps(names).encode())
        digest.update(pack(f"<{len(floats)}d", *floats))
        for side,obj in sole.items():
            if frame not in stance[side] or (sub and frame+1 not in stance[side]):
                continue
            s = stats[side]
            area, fraction, height = measure_sole(obj, patches[side], z_floor)
            s["samples"] += 1
            s["minimum_contact_area_mm2"] = min(s["minimum_contact_area_mm2"], (area,frame+sub))
            s["minimum_contact_fraction"] = min(s["minimum_contact_fraction"], fraction)
            s["minimum_height_mm"] = min(s["minimum_height_mm"], (height,frame+sub))
            s["maximum_height_mm"] = max(s["maximum_height_mm"], (height,frame+sub))
            if area < LIM["sole_contact_area_min_mm2"] or fraction < LIM["sole_contact_fraction_min"]:
                violations[f"{side}.boot:inadequate_sole_contact"] += 1
            if height < -LIM["sole_floor_penetration_max_mm"]:
                violations[f"{side}.boot:sole_penetration"] += 1
    if any(o.hide_render for o in PARTS.objects if o.type == "MESH") or PARTS.hide_render:
        violations["candidate_exterior_hidden"] += 1
    if scale > LIM["rigid_scale_error_max"]:
        violations["transform_scale_changed"] += 1
    if not all(s["samples"] for s in stats.values()):
        raise RuntimeError("no registered stance samples")
    return {"violations":dict(violations),"sample_count":len(positions),"mesh_topology":exterior,
            "joints":rows,"floor_z_m":z_floor,"soles":stats,"rigid_scale_error":scale,
            "max_sampled_swing_step_deg":max_step,"independent_polar_stop_samples":hard_stop_steps,
            "torso_exterior_volume_retained_fraction":torso_ratio,
            "scene_binding":digest.hexdigest(),"asset_triangles":triangles, "fork_tips":tips,
            "scene_scale_length":SCENE.unit_settings.scale_length,
            "packed_atlas":{name:sha256(bpy.data.images[name].packed_file.data).hexdigest()
                            for name in META["packed_atlas"]} if MODE == "positive" else {}}


def negative_gate():
    expected = {
        "eccentric": ("R.elbow | socket", "R.elbow:eccentric_pivot"),
        "severed": ("R.wrist | ball", "R.wrist:disengaged_seat"),
        "tipped": ("R.boot | load-bearing sole", "R.boot:inadequate_sole_contact"),
        "hollow": ("R.wrist | ball", "R.wrist | ball:exterior_topology"),
        "damaged_fork": ("GemDroid | original baked head", "right:damaged_fork_tip"),
    }
    outcome = {}
    control = geometric_gate()
    for control_name,(object_name, code) in expected.items():
        obj = bpy.data.objects[object_name]
        saved = obj.matrix_basis.copy()
        mesh_saved = None
        SCENE.frame_set(145)
        if control_name == "eccentric":
            obj.location.x += REG["negative_controls"]["eccentric_pivot_mm"]/1000
        elif control_name == "severed":
            obj.location.x += REG["negative_controls"]["severed_wrist_mm"]/1000
        elif control_name == "tipped":
            obj.rotation_euler.x += np.deg2rad(REG["negative_controls"]["tipped_boot_deg"])
        elif control_name == "hollow":
            mesh_saved = obj.data
            obj.data = mesh_saved.copy()
            bm = bmesh.new()
            bm.from_mesh(obj.data)
            bmesh.ops.delete(bm, geom=list(bm.faces)[:1], context="FACES_ONLY")
            bm.to_mesh(obj.data)
            bm.free()
        else:
            mesh_saved = obj.data
            obj.data = mesh_saved.copy()
            rest = RIG.data.bones["bone_5"].matrix_local
            inv = rest.inverted()
            apex = Vector(control["fork_tips"]["right"]["apex_armature_rest_m"])
            for vertex in obj.data.vertices:
                world = rest @ vertex.co
                if (world-apex).length < .026:
                    world.z = min(world.z, apex.z-.022)
                    vertex.co = inv @ world
            obj.data.update()
        bpy.context.view_layer.update()
        altered = geometric_gate()
        obj.matrix_basis = saved
        if mesh_saved is not None:
            replaced = obj.data
            obj.data = mesh_saved
            bpy.data.meshes.remove(replaced)
        bpy.context.view_layer.update()
        if code not in altered["violations"] or code in control["violations"]:
            raise RuntimeError(f"negative control failed: {control_name}")
        outcome[control_name] = {"object":object_name,"expected_reason":code,
                                 "observed_rejections":sorted(altered["violations"].keys()-control["violations"].keys())}
    stop_name = "R.elbow"
    stop_code = f"{stop_name}:hard_stop_surface_bracket"
    baseline, damaged = Counter(), Counter()
    audit_hard_stops(facet_stats(), baseline, only=stop_name)
    rim = bpy.data.objects[f"{stop_name} | socket"]
    rim.scale *= 3
    bpy.context.view_layer.update()
    audit_hard_stops(facet_stats(), damaged, only=stop_name)
    rim.scale /= 3
    if baseline or stop_code not in damaged:
        raise RuntimeError("actual stop did not reject a moved retaining rim")
    outcome["moved_stop"] = {"object":rim.name,"expected_reason":stop_code,
                              "observed_rejections":sorted(damaged)}
    name = "R.ankle"
    mount = bpy.data.objects[f"{name} | fixed ball mount"]
    baseline, damaged = Counter(), Counter()
    audit_hard_stops(facet_stats(), baseline, only=name)
    stem_axis = next(row["stem_axis_local"] for row in META["joints"] if row["name"] == name)
    mount.location -= Vector(stem_axis)*.015
    bpy.context.view_layer.update()
    altered = facet_stats()
    audit_hard_stops(altered, damaged, only=name)
    early_code = f"{name}:premature_assembled_contact"
    grid = altered[name]["hard_stop_grid"]
    witnesses = [row for row in grid["probes"]
                 if any(mount.name in pair for pair in row["pairs"])
                 and row["stem_socket_bracket"]["last_clear_deg"] is not None
                 and row["first_contact_deg"] < row["stem_socket_bracket"]["last_clear_deg"]]
    if baseline or set(damaged) != {early_code} or not witnesses:
        raise RuntimeError(f"premature mount contrast failed with intact stem bracket: {damaged}")
    outcome["premature_mount_contact"] = {
        "object":mount.name, "translation_toward_pivot_mm":15, "expected_reason":early_code,
        "observed_rejections":sorted(damaged), "witnesses":witnesses}
    return {"status":"REJECTED_AS_INTENDED","rejected_controls":outcome,
            "fixture_nominal_violations":control["violations"]}


if MODE == "positive":
    report = geometric_gate()
    report["rest_bind"] = {bone.name:{"parent":bone.parent.name if bone.parent else None,
                                     "armature_rest_matrix":[list(row) for row in bone.matrix_local]}
                           for bone in RIG.data.bones}
    # Reopening the independent original binds the entire archived driver, not an export of the candidate.
    bpy.ops.wm.open_mainfile(filepath=str(FROZEN/"render/take.blend"))
    report["frozen_scene_binding"] = fingerprint(bpy.context.scene, bpy.data.objects["Armature"], sample_positions())
    if report["scene_binding"] != report["frozen_scene_binding"]:
        report["violations"]["matched_scene_binding_changed"] = 1
    report["status"] = "PASS" if not report["violations"] else "HOLD"
else:
    report = negative_gate()
report["candidate_sha256"] = CANDIDATE_SHA
report["measurement_tag"] = "[MEASURED]"
(OUT/f"audit-{MODE}.json").write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
