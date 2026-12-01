"""Measure fixed mounting continuity and intersections of adjacent armor."""
from collections import defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fit_scope import body_mount_pairs, registered_pairs

scene = bpy.context.scene
spec = json.loads(scene["sn_b_joint"])
collection = bpy.data.collections[spec["collection"]]
joints = {row["name"]:row for row in spec["joints"]}
geometries = {}
for obj in collection.objects:
    if obj.type == "MESH":
        obj.data.calc_loop_triangles()
        geometries[obj.name] = ([v.co.copy() for v in obj.data.vertices],
                                 [tuple(t.vertices) for t in obj.data.loop_triangles])


def bvh(name, transform=None):
    if transform is None:
        transform = bpy.data.objects[name].matrix_world
    points, tris = geometries[name]
    return BVHTree.FromPolygons([transform@point for point in points],tris, all_triangles=True)


def contains(source, tree, transform=None):
    points, _ = geometries[source]
    xform = bpy.data.objects[source].matrix_world if transform is None else transform
    direction = Vector((.917,.311,.249)).normalized()
    for v in points[::max(1,len(points)//64)]:
        point = xform@v
        near, normal, _, _ = tree.find_nearest(point)
        if (point-near).dot(normal) >= -1e-5:
            continue
        origin, hits = point,0
        for _ in range(100):
            hit, _, _, _ = tree.ray_cast(origin,direction)
            if hit is None:
                break
            origin = hit+direction*1e-5
            hits += 1
        if hits % 2:
            return True
    return False


def contact(a, b, trees):
    for name in (a,b):
        if name not in trees:
            trees[name] = bvh(name)
    return bool(trees[a].overlap(trees[b]))


def mount_contact(mount, carrier, trees, mount_transform=None):
    if mount_transform is not None:
        trees[mount] = bvh(mount, mount_transform)
    crosses = contact(mount, carrier, trees)
    enclosed = not crosses and (contains(mount, trees[carrier], mount_transform)
                                or contains(carrier, trees[mount]))
    return {"surface_intersection":crosses,"containment":enclosed,"engaged":crosses or enclosed}


def detach_mount(joint_name, row):
    mount, carrier = row["mount"],row["carrier"]
    sample = row["first_engaged_pose"]
    if sample is None:
        return None
    scene.frame_set(int(sample), subframe=sample%1)
    obj = bpy.data.objects[mount]
    carrier_obj = bpy.data.objects[carrier]
    original = obj.matrix_world.copy()
    # Move the whole mount beyond the torso's world-X envelope at this pose.
    torso_max = max((carrier_obj.matrix_world @ v).x for v in geometries[carrier][0])
    mount_min = min((original @ v).x for v in geometries[mount][0])
    altered = original.copy()
    altered.translation.x += max(0, torso_max-mount_min) + .1
    engaged = mount_contact(mount, carrier, {}, altered)["engaged"]
    return {"set_pose":sample,"intact_engaged":mount_contact(mount,carrier,{})["engaged"],
            "translation_mm":1000*(altered.translation.x-original.translation.x),
            "observed_rejections":[] if engaged else [f"{joint_name}:detached_body_mount"]}


fixed, moving = registered_pairs(spec)


def in_boot_coordinates(name, boot):
    points, triangles = geometries[name]
    transform = boot.matrix_world.inverted() @ bpy.data.objects[name].matrix_world
    return BVHTree.FromPolygons([transform @ point for point in points], triangles, all_triangles=True)


def vertical_intervals(tree, x, y):
    origin = Vector((x,y,-.30))
    direction = Vector((0,0,1))
    heights = []
    for _ in range(16):
        point, _, _, _ = tree.ray_cast(origin, direction)
        if point is None:
            break
        heights.append(point.z)
        origin = point + direction*.000001
    if len(heights) % 2:
        raise RuntimeError("sole attachment ray hit an unpaired surface")
    return list(zip(heights[::2], heights[1::2]))


def engagement(side, boot, upper_tree):
    sole = in_boot_coordinates(spec["soles"][side], boot)
    x = -.037 if side == "R" else .030
    result = {}
    for label, y in (("heel", -.055), ("forefoot", .075)):
        depths = []
        for offset in (-.025,0,.025):
            a = vertical_intervals(upper_tree, x+offset, y)
            b = vertical_intervals(sole, x+offset, y)
            depths.append(1000*max((min(hi,j)-max(lo,i) for lo,hi in a for i,j in b), default=0))
        result[label] = min(depths)
    return result

scene.frame_set(1)
trees = {}
contact_at_rest = []
for a,b in fixed:
    contact_at_rest.append({"A":a,"B":b,**mount_contact(a,b,trees)})
intersections = defaultdict(list)
body = {joint:{"mount":mount,"carrier":carrier,"first_engaged_pose":None,
               "engaged_samples":0,"surface_intersection_samples":0,
               "containment_samples":0,"disengaged_poses":[]}
        for joint,(mount,carrier) in body_mount_pairs().items()}
travel = {}
for side in ("R","L"):
    boot = bpy.data.objects[f"{side}.boot | armored upper"]
    travel[side] = {"boot":boot, "tree":in_boot_coordinates(boot.name, boot),
                    "min_engagement_mm":{"heel":[1e9,None],"forefoot":[1e9,None]},
                    "max_travel_mm":[-1,None], "max_tilt_deg":[-1,None], "failures":[]}
for i in range(1149):
    frame, sub = i//4+1, (i%4)/4
    scene.frame_set(frame, subframe=sub)
    trees = {}
    for a,b in moving:
        if contact(a,b,trees):
            intersections[a+" / "+b].append(frame+sub)
    for row in body.values():
        engagement_state = mount_contact(row["mount"],row["carrier"],trees)
        if engagement_state["engaged"]:
            row["engaged_samples"] += 1
            if row["first_engaged_pose"] is None:
                row["first_engaged_pose"] = frame+sub
        else:
            row["disengaged_poses"].append(frame+sub)
        for witness in ("surface_intersection","containment"):
            row[f"{witness}_samples"] += engagement_state[witness]
    for side, row in travel.items():
        plate = bpy.data.objects[spec["sole_suspension"][side]["plate"]]
        row["max_travel_mm"] = max(row["max_travel_mm"],[1000*plate.location.length,frame+sub])
        row["max_tilt_deg"] = max(row["max_tilt_deg"],
                                 [57.29577951308232*plate.rotation_quaternion.angle,frame+sub])
        result = engagement(side,row["boot"],row["tree"])
        for patch, depth in result.items():
            row["min_engagement_mm"][patch] = min(row["min_engagement_mm"][patch],[depth,frame+sub])
        if min(result.values()) < .10:
            row["failures"].append(frame+sub)
for joint_name,row in body.items():
    row["detached_control"] = detach_mount(joint_name,row)
for side, row in travel.items():
    sole = bpy.data.objects[spec["soles"][side]]
    scene.frame_set(int(row["max_travel_mm"][1]), subframe=row["max_travel_mm"][1]%1)
    sole.location.z -= .020
    bpy.context.view_layer.update()
    row["disconnected_control_mm"] = engagement(side,row.pop("boot"),row.pop("tree"))
    sole.location.z += .020
with open(bpy.data.filepath, "rb") as f:
    kind = file_digest(f,"sha256").hexdigest()
with (ROOT/"fit_scope.py").open("rb") as f:
    scope_digest = file_digest(f,"sha256").hexdigest()
result = {"measurement_tag":"[MEASURED]", "candidate_sha256":kind, "fixed_mount_checks":contact_at_rest,
          "pose_samples":1149, "moving_pair_scope":moving, "moving_pair_intersections":dict(intersections),
          "sole_dynamic_attachment":travel, "body_mounts":body,
          "fit_scope_sha256":scope_digest,
          "basis":"Triangle-surface intersections of selected adjacent rigid exteriors. Thin caps and intentionally fixed, overlapping component interfaces are excluded from the moving tests."}
args = sys.argv[sys.argv.index("--")+1:]
output = Path(args[1]) if args else ROOT/"evidence"
(output/"exterior-fit.json").write_text(json.dumps(result, sort_keys=True, indent=2)+"\n")
