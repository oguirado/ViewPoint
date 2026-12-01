"""Verify rest axes and lengths from the pinned GLB, Blender SDNA and scoped probe."""
import re
import struct
import subprocess

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from assets import action_digest, read_glb
from bones import MAP
from common import ARCHIVE, BASE, EVIDENCE, GLB, ROOT, RUNTIME, SOURCE_ACTION, read, sha, verify_inherited, write

X90 = np.array(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def words(data, offset):
    count, = struct.unpack_from("<I", data, offset)
    values = []
    offset += 4
    for _ in range(count):
        end = data.index(b"\0", offset)
        values.append(data[offset:end].decode())
        offset = end + 1
    return values, (offset+3)//4*4


def bone_layout(dna):
    if dna[:8] != b"SDNANAME":
        raise ValueError("unrecognized Blender SDNA schema")
    names, p = words(dna, 8)
    if dna[p:p+4] != b"TYPE":
        raise ValueError("SDNA TYPE marker missing")
    types, p = words(dna, p+4)
    if dna[p:p+4] != b"TLEN":
        raise ValueError("SDNA TLEN marker missing")
    lengths = struct.unpack_from(f"<{len(types)}H", dna, p+4)
    p = (p+4+len(types)*2+3)//4*4
    if dna[p:p+4] != b"STRC":
        raise ValueError("SDNA STRC marker missing")
    count, = struct.unpack_from("<I", dna, p+4)
    p += 8
    for index in range(count):
        type_index, n = struct.unpack_from("<HH", dna, p)
        p += 4
        if types[type_index] != "Bone":
            p += n*4
            continue
        fields = {}
        offset = 0
        for _ in range(n):
            t, member = struct.unpack_from("<HH", dna, p)
            p += 4
            name = names[member]
            fields[name] = offset
            extent = int(np.prod([int(x) for x in re.findall(r"\[(\d+)\]", name)], dtype=int))
            offset += extent * (8 if "*" in name else lengths[t])
        if offset != lengths[type_index]:
            raise ValueError("Bone SDNA layout does not match the serialized size")
        return index, offset, fields
    raise ValueError("Bone schema is absent")


def target_bones():
    raw = subprocess.check_output(["zstd", "-dc", str(BASE)])
    if raw[:12] != b"BLENDER-v400":
        raise ValueError("expected pinned little-endian Blender 4.00 scene")
    blocks = []
    p = 12
    while p+24 <= len(raw):
        kind, size, address, index, n = struct.unpack_from("<4sIQII", raw, p)
        data = memoryview(raw)[p+24:p+24+size]
        blocks.append((kind, address, index, n, data))
        if kind == b"ENDB":
            break
        p += 24+size
    if blocks[-1][0] != b"ENDB":
        raise ValueError("Blender scene is truncated")
    dna, = [bytes(block[4]) for block in blocks if block[0] == b"DNA1"]
    bone_index, stride, fields = bone_layout(dna)
    bones = {}
    for _, address, index, n, data in blocks:
        if index != bone_index:
            continue
        if len(data) != n*stride:
            raise ValueError("unexpected Bone data block size")
        for i in range(n):
            item = data[i*stride:(i+1)*stride]
            name = bytes(item[fields["name[64]"]:fields["name[64]"]+64]).split(b"\0", 1)[0].decode()
            matrix = np.ndarray((4, 4), dtype="<f4", buffer=item, offset=fields["arm_mat[4][4]"]).T.copy()
            head = np.ndarray(3, dtype="<f4", buffer=item, offset=fields["arm_head[3]"]).copy()
            tail = np.ndarray(3, dtype="<f4", buffer=item, offset=fields["arm_tail[3]"]).copy()
            parent, = struct.unpack_from("<Q", item, fields["*parent"])
            bones[address+i*stride] = (name, parent, matrix, head, tail)
    return {name: (bones[parent][0] if parent else None, matrix, head, tail)
            for name, parent, matrix, head, tail in bones.values()}


def source_bones():
    doc, binary = read_glb()
    skin, = doc["skins"]
    indices = skin["joints"]
    parents = {child: i for i, node in enumerate(doc["nodes"]) for child in node.get("children", [])}
    accessor = doc["accessors"][skin["inverseBindMatrices"]]
    view = doc["bufferViews"][accessor["bufferView"]]
    if (accessor["type"], accessor["componentType"], accessor["count"]) != ("MAT4", 5126, len(indices)):
        raise ValueError("unexpected UAL bind accessor")
    offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    stride = view.get("byteStride", 64)
    binds = np.ndarray((len(indices), 4, 4), dtype="<f4", buffer=binary, offset=offset,
                       strides=(stride, 16, 4)).transpose(0, 2, 1)
    # Blender's BLENDER heuristic appends X+90° to the Z-up inverse bind pose.
    matrices = X90 @ np.linalg.inv(binds.astype(np.float64)) @ X90.T @ X90
    return {doc["nodes"][i]["name"]: (doc["nodes"][parents[i]]["name"] if parents.get(i) in indices else None,
                                      matrix)
            for i, matrix in zip(indices, matrices, strict=True)}


def native_walk():
    document, binary = read_glb()
    action, = [item for item in document["animations"] if item["name"] == SOURCE_ACTION]
    widths = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}

    def values(index):
        accessor = document["accessors"][index]
        view = document["bufferViews"][accessor["bufferView"]]
        width = widths[accessor["type"]]
        if accessor["componentType"] != 5126:
            raise ValueError("UAL walk requires float samplers")
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return np.ndarray((accessor["count"], width), dtype="<f4", buffer=binary, offset=offset,
                          strides=(view.get("byteStride", width*4), 4))

    input_id, = {s["input"] for s in action["samplers"]}
    keys = values(input_id)[:, 0]
    count = round((keys[-1] - keys[0])*96)
    times = keys[0] + np.arange(count)/96
    samples = {}
    for channel in action["channels"]:
        target = channel["target"]
        sampler = action["samplers"][channel["sampler"]]
        if sampler.get("interpolation", "LINEAR") != "LINEAR":
            raise ValueError("UAL walk interpolation changed")
        property_name = target["path"]
        output = values(sampler["output"])
        if property_name == "rotation":
            fitted = Slerp(keys, Rotation.from_quat(output))(times).as_matrix()
        else:
            fitted = np.stack([np.interp(times, keys, output[:, j]) for j in range(output.shape[1])], axis=1)
        samples.setdefault(target["node"], {})[property_name] = fitted
    positions = {}

    def visit(index, parent):
        node = document["nodes"][index]
        animation = samples.get(index, {})
        local = np.tile(np.eye(4), (count, 1, 1))
        local[:, :3, 3] = animation.get("translation", node.get("translation", (0, 0, 0)))
        default_rot = Rotation.from_quat(node.get("rotation", (0, 0, 0, 1))).as_matrix()
        scale = np.asarray(animation.get("scale", node.get("scale", (1, 1, 1))))
        local[:, :3, :3] = animation.get("rotation", default_rot) * scale[..., None, :]
        world = parent @ local
        positions[node["name"]] = world[:, :3, 3]
        for child in node.get("children", ()):
            visit(child, world)

    for index in document["scenes"][document.get("scene", 0)]["nodes"]:
        visit(index, np.eye(4))
    phase = {}
    for side, side_key in (("right", "r"), ("left", "l")):
        heel, ball = (positions[f"{part}_{side_key}"] for part in ("foot", "ball"))
        height = np.minimum(heel[:, 1], ball[:, 1])
        forward = heel[:, 2] - positions["pelvis"][:, 2]
        low = np.flatnonzero(height <= np.quantile(height, .43))
        tip = int(low[np.argmax(forward[low])])
        phase[side] = {"landing_quarter_frame": tip, "landing_frame": tip/4,
                       "source_height_range_m": [float(np.min(height)), float(np.max(height))]}
    distance = (phase["left"]["landing_quarter_frame"] - phase["right"]["landing_quarter_frame"]) % count
    if not .30 <= distance/count <= .70:
        raise ValueError("independent native-action contacts do not alternate")
    return {"period_frames": count/4, "samples_per_frame": 4, "source_keys": len(keys), "feet": phase}


def unit(vector):
    length = np.linalg.norm(vector)
    if length <= 0:
        raise ValueError("zero-length bone axis")
    return vector / length


def matrix_check(matrix, head, tail):
    basis = matrix[:3, :3]
    return float(max(np.max(np.abs(matrix[:3, 3]-head)), np.linalg.norm(unit(tail-head)-unit(basis[:, 1])),
                     np.max(np.abs(basis.T @ basis-np.eye(3))), abs(np.linalg.det(basis)-1)))


def main():
    verify_inherited()
    probe = read(EVIDENCE / "probe.json")
    probe_receipt = read(EVIDENCE / "probe-1-scope.json")
    if probe_receipt["rc"] != 0 or str(BASE) not in probe_receipt["command"]:
        raise ValueError("accepted rig probe receipt is missing")
    source, target = source_bones(), target_bones()
    scoped_source = probe["sources"][0]["bones"]
    scoped_target = probe["target"]["bones"]
    source_scale = np.array(probe["sources"][0]["matrix"])[:3, :3]
    target_scale = np.array(probe["target"]["matrix"])[:3, :3]
    rows = {}
    max_error = 0.
    for src, dst in MAP.items():
        parent, a = source[src]
        dst_parent, b, head, tail = target[dst]
        source_head = np.array(scoped_source[src]["head"])
        source_tail = np.array(scoped_source[src]["tail"])
        errors = [matrix_check(a, source_head, source_tail), matrix_check(b, head, tail),
                  float(np.max(np.abs(head-scoped_target[dst]["head"]))),
                  float(np.max(np.abs(tail-scoped_target[dst]["tail"])))]
        if (parent != scoped_source[src]["parent"] or dst_parent != scoped_target[dst]["parent"]
                or MAP.get(parent) != dst_parent or max(errors) > 1e-5):
            raise ValueError(f"unverified rest basis or segment homology for {src}")
        bridge = Rotation.from_matrix(b[:3, :3]).inv() * Rotation.from_matrix(a[:3, :3])
        q = bridge.as_quat()
        src_length = np.linalg.norm(source_scale @ (source_tail-source_head))
        dst_length = np.linalg.norm(target_scale @ (tail-head))
        max_error = max(max_error, *errors)
        rows[src] = {"target": dst, "source_parent": parent, "target_parent": dst_parent,
                     "source_rest": a.tolist(), "target_rest": b.tolist(),
                     "source_axis_to_target_quaternion_wxyz": [q[3], *q[:3]],
                     "source_length_m": src_length, "target_length_m": dst_length,
                     "length_ratio": dst_length/src_length, "axis_and_head_witness_error": max(errors)}
    row = {
        "schema": "rp4.sn-view-u6.bonemap/v1", "binding_status": "REST_VERIFIED",
        "asset_license": "CC0 1.0 [CITED]", "archive": str(ARCHIVE), "archive_sha256": sha(ARCHIVE),
        "member": str(GLB.relative_to(RUNTIME/"assets")), "member_sha256": sha(GLB),
        "action_name": SOURCE_ACTION, "action_sha256": action_digest(),
        "action_hash_basis": "canonical GLB action and referenced sampler accessor data",
        "source_armature": probe["sources"][0]["object"], "target_armature": probe["target"]["object"],
        "target_scene_sha256": sha(BASE), "source_rest_provenance": "GLB inverse binds and Blender import basis",
        "target_rest_provenance": "armature-space Bone matrix in the pinned U5 SDNA",
        "blender_witness_sha256": sha(EVIDENCE / "probe.json"),
        "blender_witness_script_sha256": sha(ROOT / "probe.py"),
        "blender_witness_scope_sha256": sha(EVIDENCE / "probe-1-scope.json"),
        "bindings": rows, "mapped_segments": len(rows), "max_axis_and_head_witness_error": max_error,
        "native_walk_cycle": native_walk(), "mediapipe_pose_reference": "AUSENTE",
    }
    witness = EVIDENCE / "rest-map.json"
    write(witness, row)
    output = ROOT / "BONEMAP.json"
    existing = read(output) if output.is_file() else {}
    if existing.get("rest_map_sha256") != sha(witness):
        write(output, row)


if __name__ == "__main__":
    main()
