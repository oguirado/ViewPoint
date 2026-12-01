"""Package raw renders, preserve their ID coverage, and seal the REA manifests."""
import shutil

from PIL import Image

from common import FRAMES, ROOT, SCENE, SOURCE, SUBJECTS, VARIANTS, VIEW
from common import canonical, digest, read_json, write_json
from measure import LABELS, MIN_ID_COVERAGE, face_region, id_raster, isolated_beauty
from measure import observed, posed_geometry, raster_mask, read_png

COVERAGE_OBJECTS = {
    "visor": "FACE | curved instrument visor",
    "eye-right": "FACE | Right eye",
    "eye-left": "FACE | Left eye",
    "dome": "Dome | continuous enameled shell",
}
MEDIA_TYPE = {".png": "image/png", ".json": "application/json"}
COLORS = {0: (0, 0, 0), 1: (220, 25, 30), 2: (25, 210, 80),
          3: (30, 95, 220), 4: (220, 170, 45)}


def expected_id_map():
    return {
        "schema": "rp4.sn-view-neg.object-index/v1", "background_index": 0,
        "source": "Blender CryptoObject, exact named object coverage",
        "labels": {str(index): {"object": COVERAGE_OBJECTS[name], "role": name,
                                "display_rgb": list(COLORS[index])} for name, index in LABELS.items()},
        "minimum_coverage_u16": MIN_ID_COVERAGE,
        "id_encoding": "PNG palette index, maximum coverage wins, lower index breaks ties",
    }


def save_ids(path, ids):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.fromarray(ids).convert("P")
    palette = [channel for index in range(256) for channel in COLORS.get(index, (0, 0, 0))]
    image.putpalette(palette)
    image.save(path)


def write_seal(path, data):
    if path.suffix != ".json":
        raise ValueError(f"invalid seal path {path}")
    pending = path.with_suffix(".pending")
    pending.write_bytes(canonical(data).rstrip(b"\n"))
    pending.replace(path)


def member(path, role, occurrence=None):
    entry = {"ref": {"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path),
                     "media_type": MEDIA_TYPE[path.suffix]}, "role": role}
    if occurrence is not None:
        entry.update({name: occurrence[name] for name in ("frame", "ordinal", "camera_id")})
    return entry


def sample_paths(base, key):
    label = f"{key:04d}"
    return {
        "beauty": base / "frames" / f"{label}.png",
        "object_id": base / "passes" / f"{label}.png",
        "facts": base / "facts" / f"{label}.json",
        "camera": base / "camera" / f"{label}.json",
        "render_record": base / "render-records" / f"{label}.json",
        **({"raw_beauty": base / "raw-frames" / f"{label}.png"} if VARIANTS[base.name] else {}),
        **{f"coverage_{name}": base / "coverage" / f"{name}-{label}.png" for name in SUBJECTS},
    }


def occurrence_for(source_hash, camera, key, time_base):
    native = key or 1
    return {"source_sha256": source_hash, "stream": "delivery" if key else "orthographic",
            "ordinal": native - 1 if key else 0, "frame": native, "pts": native - 1,
            "time_base": time_base, "camera_id": camera["camera_id"]}


def record_beauty(paths, raw_digest, masks, key):
    beauty = paths["beauty"]
    if "raw_beauty" not in paths:
        if digest(beauty) != raw_digest:
            raise ValueError(f"{beauty} does not match the render receipt")
        return
    raw = paths["raw_beauty"]
    if not raw.is_file() or digest(raw) != raw_digest:
        if digest(beauty) != raw_digest:
            raise ValueError(f"raw beauty unavailable for {beauty}")
        raw.parent.mkdir(parents=True, exist_ok=True)
        pending = raw.with_suffix(".pending")
        shutil.copyfile(beauty, pending)
        if digest(pending) != raw_digest:
            raise ValueError(f"raw beauty changed during assembly for {beauty}")
        pending.replace(raw)
    clean = sample_paths(ROOT / "positive", key)
    region = face_region(raster_mask(clean["coverage_face-region"]), masks["face-region"])
    result = isolated_beauty(read_png(clean["beauty"]), read_png(raw), region)
    pending = beauty.with_suffix(".pending")
    Image.fromarray(result).save(pending, format="PNG")
    pending.replace(beauty)


def record_sample(record, paths, occurrence):
    key, native = record["key"], record["frame"]
    stage = ROOT / ".runtime" / record["variant"] / f"{key:04d}"
    for name in SUBJECTS:
        path = paths[f"coverage_{name}"]
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stage / f"{name}-{native:04d}.png", path)
    masks = {name: raster_mask(paths[f"coverage_{name}"]) for name in SUBJECTS}
    record_beauty(paths, record["file_sha256"]["beauty"], masks, key)
    ids = id_raster(masks)
    save_ids(paths["object_id"], ids)
    write_json(paths["render_record"], record)
    facts = read_json(paths["facts"])
    return {
        "sample_key": key, "occurrence": occurrence,
        "evaluated_pose": {"world_from_bone_sha256": digest_bytes(canonical(facts["world_from_bone"])),
                           "non_ocular_pose_sha256": digest_bytes(canonical({
                               bone: transform for bone, transform in facts["world_from_bone"].items()
                               if not bone.startswith("VIEW | ")}))},
        "measurements": posed_geometry(facts),
        "landmarks": {name: dict(record["landmarks"][name],
                                 **observed(ids, masks, record["landmarks"][name]["projected_px"], name))
                      for name in LABELS},
        "members": {role: path.relative_to(ROOT).as_posix() for role, path in paths.items()},
    }


def digest_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def assemble_variant(variant, axis_check):
    base = ROOT / variant
    stage = ROOT / ".runtime" / variant
    render_records = [read_json(stage / f"{key:04d}/render.json") for key in FRAMES]
    cameras = [read_json(sample_paths(base, key)["camera"]) for key in FRAMES]
    timeline = {
        "schema": "rp4.sn-view-neg.source/v1", "variant": variant,
        "beauty_mode": "face_region_composite" if axis_check else "blender_render",
        "scene_parent_sha256": digest(SCENE), "view_py_sha256": digest(VIEW),
        "scene_adapter_sha256": digest(SOURCE / "scene_adapter.py"),
        "projection_code_sha256": digest(ROOT / "render.py"),
        "mutation_source_sha256": digest(SOURCE / "scene_gate.py"),
        "time_base": render_records[0]["time_base"],
        "samples": [{"sample_key": key, "stream": "delivery" if key else "orthographic",
                     "frame": key or 1, "camera_id": camera["camera_id"]}
                    for key, camera in zip(FRAMES, cameras)],
    }
    if axis_check:
        timeline["background_manifest_sha256"] = digest(ROOT / "positive" / "input-manifest.json")
    timeline_path = base / "source.json"
    write_seal(timeline_path, timeline)
    source_hash = digest(timeline_path)
    id_map = base / "id-map.json"
    write_json(id_map, expected_id_map())
    rows = []
    members = [member(timeline_path, "source"), member(id_map, "object_id_mapping")]
    for key, record, camera in zip(FRAMES, render_records, cameras):
        paths = sample_paths(base, key)
        occurrence = occurrence_for(source_hash, camera, key, timeline["time_base"])
        rows.append(record_sample(record, paths, occurrence))
        members.extend(member(path, role, occurrence) for role, path in paths.items())
    occurrence_path = base / "occurrence.json"
    write_json(occurrence_path, {
        "schema": "rp4.sn-view-neg.occurrences/v1", "variant": variant,
        "defect": variant if axis_check else None, "check": axis_check,
        "scene_parent_sha256": timeline["scene_parent_sha256"],
        "mutation": {"rest_world_transform": render_records[0]["rest_mutation_matrix"],
                     "neutral_geometry": render_records[0]["rest_geometry"]},
        "samples": rows,
    })
    members.append(member(occurrence_path, "mutation_occurrence"))
    write_seal(base / "input-manifest.json", {
        "schema": "vp.vision.input_manifest/v1",
        "members": sorted(members, key=lambda row: row["ref"]["path"]),
    })


if __name__ == "__main__":
    for name, check in VARIANTS.items():
        assemble_variant(name, check)
