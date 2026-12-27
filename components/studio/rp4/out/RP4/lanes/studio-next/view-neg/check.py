"""Reopen the sealed fixtures and check occurrence, projection, geometry and pixels."""
from copy import deepcopy
import json
from math import cos, radians, sin
import sys

import numpy as np

from assemble import digest_bytes, expected_id_map, member, occurrence_for, sample_paths
from common import DIMENSIONS, FRAMES, ROOT, SCENE, SOURCE, SUBJECTS, VARIANTS, VIEW
from common import canonical, digest, read_json
from measure import EYE_LIMIT_MM, FRONT_LIMIT_PX, LABELS, MAX_REGION_FRACTION, OUTSIDE_MAX_CODE
from measure import MIN_ID_COVERAGE, VISOR_LIMIT_DEG, coords, face_region, id_raster, isolated_beauty
from measure import neutral_geometry, observed, outside_difference
from measure import normalized, posed_geometry, project, raster_mask, read_png, vector


class Rejected(ValueError):
    def __init__(self, check, detail):
        super().__init__(detail)
        self.check = check


def require(condition, check, detail):
    if not condition:
        raise Rejected(check, detail)


def near(actual, expected, tolerance):
    return np.allclose(actual, expected, atol=tolerance, rtol=0, equal_nan=False)


def camera_join(camera, facts, occurrence, key):
    camera_name = occurrence["camera_id"]
    expected_type = "PERSP" if key else "ORTHO"
    optics = camera["optics"]
    fact_view = facts["camera"]
    raster = camera["raster"]
    check = "occurrence.camera_binding"
    require(camera["camera_id"] == fact_view["object"] == camera_name
            and camera["frame"] == occurrence["frame"] == facts["frame"]
            and camera["sample_key"] == key and optics["type"] == expected_type,
            check, f"frame, stream or camera identity disagrees at {key:04d}")
    require(near(camera["world_from_camera"], fact_view["world_from_camera"], 2e-5),
            check, f"evaluated world-from-camera disagrees at {key:04d}")
    require(near([optics["lens_mm"], optics["sensor_width_mm"], optics["sensor_height_mm"],
                  optics["shift_x"], optics["shift_y"]],
                 [fact_view["lens_mm"], *fact_view["sensor_mm"], *fact_view["shift_xy"]], 2e-5)
            and optics["sensor_fit"] == fact_view["sensor_fit"], check, "intrinsics disagree")
    require((raster["width"], raster["height"]) == DIMENSIONS and raster["crop"] == [0, 0, *DIMENSIONS],
            check, "camera crop does not bind to delivery raster")
    view = np.asarray(camera["view_matrix"]).reshape(4, 4)
    pose = np.asarray(camera["world_from_camera"]).reshape(4, 4)
    require(near(view @ pose, np.eye(4), 2e-5), check, "view matrix is not the camera inverse")
    for eye in facts["eyes"].values():
        pixel = project(camera, eye["lens_landmark_m"])
        require(near(pixel, np.asarray(eye["lens_center_image_xy"]) * DIMENSIONS, .005),
                check, "serialized camera does not reproduce the adapter projection")


def geometry_check(facts, variant, report):
    check = "occurrence.defect_binding"
    neutral = neutral_geometry(facts)
    posed = posed_geometry(facts)
    flags = {"face_axis.visor_forward": neutral["visor_angle_deg"] >= VISOR_LIMIT_DEG,
             "face_axis.eye_mirror": neutral["eye_mirror_mm"] > EYE_LIMIT_MM}
    failures = [name for name, bad in flags.items() if bad]
    require(failures == ([VARIANTS[variant]] if VARIANTS[variant] else []), check,
            f"{variant} semantic failures are {failures}")
    require(report["defect"] == (variant if failures else None)
            and report["check"] == (failures[0] if failures else None) and report["variant"] == variant,
            check, f"{variant} declares an occurrence inconsistent with the measured defect")
    if variant == "visor_rotated_toward_arm":
        require(abs(neutral["visor_signed_deg"] - 30.) <= .01, check, "turn is not 30 degrees")
    if variant == "asymmetric_eye_centres":
        require(abs(neutral["eye_mirror_mm"] - 12.) <= .01, check, "offset is not 12 mm")
    require((posed["visor_angle_deg"] >= VISOR_LIMIT_DEG) == flags["face_axis.visor_forward"]
            and (posed["eye_mirror_mm"] > EYE_LIMIT_MM) == flags["face_axis.eye_mirror"],
            check, "posed landmarks do not reproduce the neutral fixture verdict")
    return neutral, posed


def verified_paths(base, key, observation):
    paths = sample_paths(base, key)
    expected = {role: path.relative_to(ROOT).as_posix() for role, path in paths.items()}
    require(observation["members"] == expected, "manifest.member_binding", f"path mismatch at {key:04d}")
    for path in paths.values():
        require(path.is_file() and not path.is_symlink() and path.resolve() == path,
                "manifest.member_binding", f"invalid member {path}")
    return paths


def load_sample(base, variant, key, observation, report, timeline_hash, time_base):
    paths = verified_paths(base, key, observation)
    facts, camera, raw = (read_json(paths[role]) for role in ("facts", "camera", "render_record"))
    occurrence = occurrence_for(timeline_hash, camera, key, time_base)
    require(observation["occurrence"] == occurrence and observation["sample_key"] == key
            and raw["camera_id"] == camera["camera_id"] and raw["key"] == key
            and raw["variant"] == variant and raw["frame"] == (key or 1),
            "occurrence.sample_binding", f"bad occurrence at {key:04d}")
    camera_join(camera, facts, occurrence, key)
    neutral, posed = geometry_check(facts, variant, report)
    require(near(list(posed.values()), [observation["measurements"][name] for name in posed], 1e-7)
            and raw["rest_geometry"] == report["mutation"]["neutral_geometry"]
            and raw["rest_mutation_matrix"] == report["mutation"]["rest_world_transform"]
            and raw["scene_sha256"] == report["scene_parent_sha256"]
            and raw["rest_geometry"] == facts["face_axis"]["neutral"],
            "occurrence.defect_binding", f"bad mutation receipt at {key:04d}")
    pose_sha = digest_bytes(canonical(facts["world_from_bone"]))
    require(observation["evaluated_pose"]["world_from_bone_sha256"] == pose_sha,
            "occurrence.pose_binding", f"bad pose digest at {key:04d}")
    original_roles = ("beauty", "facts", "camera", *(f"coverage_{name}" for name in SUBJECTS))
    originals = dict(paths, beauty=paths.get("raw_beauty", paths["beauty"]))
    require(raw["file_sha256"] == {role: digest(originals[role]) for role in original_roles},
            "manifest.render_binding", f"rendered evidence digest mismatch at {key:04d}")
    masks = {name: raster_mask(paths[f"coverage_{name}"]) for name in SUBJECTS}
    ids = read_png(paths["object_id"], "P")
    require(np.array_equal(ids, id_raster(masks)), "pixel.object_id", f"ID pass inconsistent at {key:04d}")
    world = {"visor": facts["face_axis"]["visor_landmark_m"], "dome": facts["face_axis"]["head_center_m"],
             **{f"eye-{side.lower()}": eye["lens_landmark_m"] for side, eye in facts["eyes"].items()}}
    require(set(observation["landmarks"]) == set(LABELS), "pixel.landmark", "missing landmarks")
    residuals = {}
    for name in LABELS:
        point = observation["landmarks"][name]
        where = project(camera, world[name])
        rendered = raw["landmarks"][name]
        require(point["world_m"] == world[name] and near(point["projected_px"], where, .005),
                "pixel.landmark", f"bad landmark projection {name} at {key:04d}")
        require(all(point[field] == value for field, value in rendered.items())
                and 0 <= rendered["blender_projection_residual_px"] <= .005,
                "pixel.landmark", f"bad render landmark calibration {name} at {key:04d}")
        observation_from_id = observed(ids, masks, point["projected_px"], name)
        require(all(point[field] == value for field, value in observation_from_id.items()),
                "pixel.landmark", f"bad ID-pass centroid {name} at {key:04d}")
        left, top, right, bottom = point["projected_bbox_px"]
        require(left - 1 <= where[0] <= right + 1 and top - 1 <= where[1] <= bottom + 1,
                "pixel.landmark", f"projected {name} outside its mesh bounds at {key:04d}")
        if point["bbox_px"] is not None:
            x0, y0, x1, y1 = point["bbox_px"]
            require(left - 1 <= x0 and top - 1 <= y0 and right + 1 >= x1 and bottom + 1 >= y1,
                    "pixel.landmark", f"ID footprint for {name} outside projected mesh at {key:04d}")
        if name == "dome":
            continue
        residual, limit = point["support_residual_px"], point["limit_px"]
        require((residual is None and key != 0) or (residual is not None and residual <= limit), "pixel.landmark",
                 f"{variant} {key:04d} {name} support centroid residual {residual} px, limit {limit} px")
        residuals[name] = residual
    front_offset = None
    if key == 0:
        bounds = coords(masks["dome"] >= MIN_ID_COVERAGE)
        require(bounds is not None, "pixel.front_silhouette", f"{variant} has no orthographic dome")
        x0, _, x1, _ = bounds["bbox_px"]
        front_offset = abs(observation["landmarks"]["visor"]["projected_px"][0] - (x0 + x1) / 2)
        require((front_offset > FRONT_LIMIT_PX) == (variant == "visor_rotated_toward_arm"),
                "pixel.front_silhouette", f"{variant} orthographic visor offset {front_offset} px")
    return {"paths": paths, "facts": facts, "camera": camera, "pose_sha": pose_sha, "raw": raw,
            "occurrence": occurrence, "neutral": neutral, "posed": posed,
            "residuals": residuals, "front_offset": front_offset}


def load_variant(variant):
    base = ROOT / variant
    timeline_path, id_map, report_path = (base / name for name in ("source.json", "id-map.json", "occurrence.json"))
    timeline, report = read_json(timeline_path), read_json(report_path)
    timeline_hash = digest(timeline_path)
    require(timeline["scene_parent_sha256"] == report["scene_parent_sha256"] == digest(SCENE)
            and timeline["view_py_sha256"] == digest(VIEW)
            and timeline["mutation_source_sha256"] == digest(SOURCE / "scene_gate.py")
            and timeline["scene_adapter_sha256"] == digest(SOURCE / "scene_adapter.py")
            and timeline["projection_code_sha256"] == digest(ROOT / "render.py")
             and timeline["beauty_mode"] == ("face_region_composite" if VARIANTS[variant] else "blender_render")
            and timeline["variant"] == variant and read_json(id_map) == expected_id_map(),
            "manifest.input_pins", f"{variant} has unexpected input pins")
    if VARIANTS[variant]:
        require(timeline["background_manifest_sha256"] == digest(ROOT / "positive" / "input-manifest.json"),
                "manifest.input_pins", f"{variant} has a different composite background")
    require([row["sample_key"] for row in report["samples"]] == list(FRAMES),
            "occurrence.sample_binding", f"{variant} is missing required samples")
    rows = {key: load_sample(base, variant, key, observation, report, timeline_hash, timeline["time_base"])
            for key, observation in zip(FRAMES, report["samples"])}
    require(timeline["samples"] == [dict(sample_key=key, **{name: rows[key]["occurrence"][name]
                                                           for name in ("stream", "frame", "camera_id")})
                                     for key in FRAMES]
            and rows[0]["pose_sha"] == rows[1]["pose_sha"],
            "occurrence.pose_binding", "orthographic witness does not share the delivery pose")
    delivery = [row["residuals"] for key, row in rows.items() if key != 0]
    require(any(row["visor"] is not None for row in delivery), "pixel.landmark",
            f"{variant} has no delivery sample with a directly observed visor landmark")
    if variant != "visor_rotated_toward_arm":
        require(any(row["eye-left"] is not None and row["eye-right"] is not None for row in delivery),
                "pixel.landmark", f"{variant} has no delivery sample with both eyes directly observed")
    expected = [member(timeline_path, "source"), member(id_map, "object_id_mapping"),
                member(report_path, "mutation_occurrence")]
    for row in rows.values():
        expected.extend(member(path, role, row["occurrence"]) for role, path in row["paths"].items())
    seal = {"schema": "vp.vision.input_manifest/v1", "members": sorted(expected, key=lambda x: x["ref"]["path"])}
    require((base / "input-manifest.json").read_bytes() == canonical(seal).rstrip(b"\n"),
            "manifest.member_binding", f"{variant} seal does not match artifact bytes")
    return report, rows


def verify_mutation(positive, adverse, variant, key):
    face = positive["facts"]["face_axis"]
    case_face = adverse["facts"]["face_axis"]
    center = vector(face["head_center_m"])
    axis = normalized(vector(face["head_up_world"]))
    angle = radians(30)
    sideward = .012 * normalized(vector(face["head_sagittal_normal_world"]))
    check = "occurrence.mutation_geometry"

    def turn(direction):
        value = vector(direction)
        return value * cos(angle) + np.cross(axis, value) * sin(angle) + axis * axis.dot(value) * (1 - cos(angle))

    visor = vector(face["visor_landmark_m"])
    if variant == "visor_rotated_toward_arm":
        visor = center + turn(visor - center)
    require(near(case_face["visor_landmark_m"], visor, .0001), check, "unexpected posed visor displacement")
    for side, original in positive["facts"]["eyes"].items():
        actual = adverse["facts"]["eyes"][side]
        lens = vector(original["lens_landmark_m"])
        axis_world = vector(original["axis_world"])
        shifted_eye = variant == "visor_rotated_toward_arm" or side == "Right"
        if variant == "visor_rotated_toward_arm":
            lens = center + turn(lens - center)
            axis_world = turn(axis_world)
        elif side == "Right":
            lens += sideward
        require(near(actual["lens_landmark_m"], lens, .0001), check, f"unexpected posed {side} eye centre")
        # The delivery pose can re-evaluate the ocular rotation after the rest-space
        # mutation. Bind the reported axis to local +Y of the evaluated ocular bone.
        for sample, eye in ((positive, original), (adverse, actual)):
            bone = np.asarray(sample["facts"]["world_from_bone"][original["bone"]]).reshape(4, 4)
            require(eye["bone"] == original["bone"] and eye["mesh"] == original["mesh"]
                    and near(eye["position_m"], bone[:3, 3], 2e-5)
                    and near(eye["axis_world"], normalized(bone[:3, 1]), 2e-5),
                    check, f"unbound evaluated {side} eye axis")
        if key == 0 or not shifted_eye:
            require(near(actual["axis_world"], axis_world, .0001), check, f"unexpected {side} eye axis")


def match_take(positive, adverse, variant, key):
    check = "occurrence.matched_take"
    for field in ("world_from_camera", "view_matrix", "projection_matrix"):
        require(near(positive["camera"][field], adverse["camera"][field], 2e-5), check,
                f"{variant} alters {field} at {key:04d}")
    for field in ("camera_id", "optics", "raster"):
        require(positive["camera"][field] == adverse["camera"][field], check,
                f"{variant} alters {field} at {key:04d}")
    require(near(positive["facts"]["play_cap_position_m"], adverse["facts"]["play_cap_position_m"], 2e-5),
            check, f"{variant} alters target position at {key:04d}")
    require(positive["raw"]["light_state_sha256"] == adverse["raw"]["light_state_sha256"], check,
            f"{variant} alters lighting at {key:04d}")
    for bone, transform in positive["facts"]["world_from_bone"].items():
        if not bone.startswith("VIEW | "):
            require(near(transform, adverse["facts"]["world_from_bone"][bone], 2e-5), check,
                    f"{variant} alters {bone} at {key:04d}")
    verify_mutation(positive, adverse, variant, key)
    p, a = positive["paths"], adverse["paths"]
    clean, fixture, raw = (read_png(path) for path in (p["beauty"], a["beauty"], a["raw_beauty"]))
    region = face_region(raster_mask(p["coverage_face-region"]), raster_mask(a["coverage_face-region"]))
    diff = outside_difference(clean, fixture, region)
    require(diff["excluded_fraction"] <= MAX_REGION_FRACTION
            and diff["maximum_code_difference"] <= OUTSIDE_MAX_CODE, "pixel.outside_defect_region",
            f"{variant} {key:04d} {diff}")
    raw_diff = outside_difference(clean, raw, region)
    require(np.array_equal(fixture, isolated_beauty(clean, raw, region)), "pixel.fixture_composite",
            f"{variant} {key:04d} beauty does not replay from the pinned raw renders")
    roles = ("eye-right",) if variant == "asymmetric_eye_centres" else ("visor", "eye-left", "eye-right")
    changed_objects = np.zeros(clean.shape[:2], dtype=bool)
    for role in roles:
        changed_objects |= ((raster_mask(p[f"coverage_{role}"]) >= MIN_ID_COVERAGE)
                            | (raster_mask(a[f"coverage_{role}"]) >= MIN_ID_COVERAGE))
    changed_codes = (int(np.abs(clean[changed_objects].astype(np.int16) - fixture[changed_objects]).max())
                     if changed_objects.any() else None)
    require(changed_codes is None or changed_codes > OUTSIDE_MAX_CODE, "pixel.mutation_visibility",
            f"{variant} {key:04d} visible mutated objects provide no direct pixel contrast")
    diff["maximum_raw_outside_code_difference"] = raw_diff["maximum_code_difference"]
    diff["maximum_mutation_code_difference"] = changed_codes
    return diff


def baseline():
    cases = {variant: load_variant(variant) for variant in VARIANTS}
    clean = cases["positive"][1]
    pixel = {variant: {key: match_take(clean[key], cases[variant][1][key], variant, key) for key in FRAMES}
             for variant in VARIANTS if variant != "positive"}
    return cases, pixel


def expect_rejection(check, operation):
    try:
        operation()
    except Rejected as exc:
        if exc.check != check:
            raise
        return {"check": check, "detail": str(exc), "status": "REJECT"}
    raise ValueError(f"control escaped {check}")


def negative(cases):
    variant = "visor_rotated_toward_arm"
    report, rows = cases[variant]
    mislabeled = deepcopy(report)
    mislabeled["defect"] = "asymmetric_eye_centres"
    wrong_defect = expect_rejection("occurrence.defect_binding",
                                    lambda: geometry_check(rows[1]["facts"], variant, mislabeled))
    sample, other = rows[181], rows[145]
    shifted = dict(other["camera"], frame=181, sample_key=181)
    wrong_camera = expect_rejection("occurrence.camera_binding",
                                    lambda: camera_join(shifted, sample["facts"], sample["occurrence"], 181))
    return {"wrong_defect": wrong_defect, "mismatched_camera": wrong_camera}


def emit(row):
    print(json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True))
    return row["rc"]


def main(argv):
    if len(argv) != 1 or argv[0] not in {"positive", "negative"}:
        return emit({"status": "HARNESS_ERROR", "rc": 2, "reason": "usage: ./check.sh positive|negative"})
    try:
        cases, pixel = baseline()
        if argv[0] == "negative":
            return emit({"status": "NEGATIVES_REJECTED", "rc": 1, "controls": negative(cases)})
        return emit({"status": "PASS", "rc": 0, "pixel": pixel,
                     "variants": {variant: {key: {field: row[field] for field in (
                         "neutral", "posed", "residuals", "front_offset")}
                         for key, row in rows.items()} for variant, (_, rows) in cases.items()}})
    except FileNotFoundError as exc:
        return emit({"status": "HARNESS_ERROR", "rc": 2, "reason": "AUSENTE — required rendered evidence",
                     "missing": exc.filename, "retry_when": "RAM admission passes and the render is sealed",
                     "next_command": ["python3", "scope.py", "render", "../view-u1b/take.blend",
                                      "--python", "render.py"]})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return emit({"status": "HARNESS_ERROR", "rc": 2, "reason": str(exc),
                     "check": getattr(exc, "check", None)})


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
