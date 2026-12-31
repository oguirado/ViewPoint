"""Verify sealed lane inputs and evidence, and run the geometry gate against scratch."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from math import isfinite

from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fit_scope import body_mount_pairs, registered_pairs
SCENE = ROOT/"GemDroid-template.blend"
MODE = sys.argv[1] if len(sys.argv) == 2 else "invalid"
REG = ROOT/"TOLERANCES.json"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def insist(ok, error):
    if not ok:
        raise ValueError(error)


def verify_inputs():
    pins = json_file(ROOT/"INPUT_PINS.json")
    for item in pins["files"]:
        path = (ROOT/item["path"]).resolve()
        insist(path.is_file(), f"pinned input missing: {item['path']}")
        insist(path.stat().st_size == item["bytes"] and digest(path) == item["sha256"],
               f"pinned input changed: {item['path']}")
    model = json_file(ROOT/"evidence/CANDIDATE_PIN.json")
    insist(SCENE.stat().st_size == model["bytes"] and digest(SCENE) == model["sha256"],
           "candidate blend does not match the measured bytes")
    delivered = json_file(ROOT/"MANIFEST.json")
    self_digest = delivered.pop("self_sha256_canonical_json_excluding_this_field")
    insist(self_digest == sha256(json.dumps(delivered,sort_keys=True,separators=(",",":"),
                                           ensure_ascii=True).encode()).hexdigest(), "manifest digest changed")
    insist(delivered.get("provisional") is False and delivered["unit"] == "SN-C-JOINT"
           and delivered["sources"] == pins, "final input-bound manifest is required")
    paths = set()
    for item in delivered["files"]:
        rel = Path(item["path"])
        path = (ROOT/rel).resolve()
        insist(rel not in paths and not rel.is_absolute() and path == ROOT/rel and path.is_relative_to(ROOT)
               and path.is_file() and path.stat().st_size == item["bytes"] and digest(path) == item["sha256"],
               f"delivered file changed: {rel}")
        paths.add(rel)
    required = {"check.sh","gate.py","fit_scope.py","audit.py","inspect_fit.py","render_sweep.py",
                "ASSEMBLY.json","FIT_CONTRACT.json","GemDroid-template.blend","TOLERANCES.json","INPUT_PINS.json","RESULT.md",
                "evidence/CANDIDATE_PIN.json","evidence/audit-positive.json","evidence/audit-negative.json",
                "evidence/exterior-fit.json","evidence/renders/RENDERS.json"}
    required |= {f"evidence/{label}.pipeline.json" for label in
                 ("audit-positive","audit-negative","exterior-fit","matched-render")}
    if MODE == "negative":
        required -= {"evidence/renders/RENDERS.json", "evidence/matched-render.pipeline.json"}
    insist({Path(name) for name in required} <= paths, "final manifest is missing required evidence")
    return model


def verify_receipt(label, script, output, candidate_sha, args=()):
    receipt = json_file(ROOT/"evidence"/f"{label}.pipeline.json")
    expected = ["/usr/bin/blender","-b","--factory-startup","--disable-autoexec","-noaudio",str(SCENE),
                "-t","4","--python-exit-code","3","--python",str(ROOT/script),"--",*args]
    insist(receipt["rc"] == 0 and receipt["argv"] == expected and receipt["source_sha256"] == candidate_sha
           and receipt["script_sha256"] == digest(ROOT/script) and receipt["output"] == output
           and receipt["output_sha256"] == digest(ROOT/output), f"{label} receipt does not bind its exact audit")


def verify_renders():
    p = ROOT/"evidence/renders/RENDERS.json"
    row = json_file(p)
    reg = json_file(REG)["sweep_target"]
    candidate = json_file(ROOT/"evidence/CANDIDATE_PIN.json")
    insist(row["candidate_sha256"] == candidate["sha256"], "renders belong to a different candidate")
    audit = json_file(ROOT/"evidence/audit-positive.json")
    anchors = sorted({*reg["set_frames_inclusive"], *reg["archived_failure_set_frames"]})
    poses = [(frame,None) for frame in reg["mandatory_diagnostic_frames"]]
    clearance = {(joint["min_stem_clearance_mm"][1], name) for name, joint in audit["joints"].items()}
    excursion = {(joint["max_swing_deg"][1], name) for name, joint in audit["joints"].items()}
    poses += sorted(clearance | excursion)
    indexed = {tuple(pose) for pose in row["sweep_poses"]}
    missing_poses = sorted(set(poses) - indexed, key=repr)
    insist(row["set_anchor_frames"] == anchors and row["sweep_poses"] == [list(pose) for pose in poses],
           f"render index differs from the registered matrix: missing={missing_poses}")
    verify_receipt("matched-render","render_sweep.py","evidence/renders/RENDERS.json",candidate["sha256"])
    expected_routes = {"incumbent","articulated"}
    seen = {}
    for item in row["entries"]:
        img = (ROOT/item["file"]).resolve()
        insist(img.is_relative_to(p.parent) and digest(img) == item["sha256"], f"render changed: {img}")
        with Image.open(img) as image:
            image.load()
            target = (512,288) if item["kind"]=="matched_set" else (540,540)
            insist(image.size == target and any(a != b for a,b in image.getextrema()),
                   f"render invalid or blank: {img}")
        key = (item["kind"], item["set_frame"], item.get("joint"), item.get("angle"))
        pair = seen.setdefault(key,{})
        insist(item["route"] in expected_routes and item["route"] not in pair,
               f"duplicate or unknown render route: {key}")
        pair[item["route"]] = item
    required = {("matched_set",frame,None,None) for frame in anchors}
    required |= {("sweep",frame,joint,angle) for frame,joint in poses
                 for angle in range(1,len(reg["azimuth_degrees"])+1)}
    missing = sorted(required - set(seen), key=repr)
    insist(not missing and set(seen) == required,
           f"render matrix incomplete: missing={missing}")
    gap_limit = json_file(REG)["limits_target"]["seat_clearance_max_mm"]
    for key, pair in seen.items():
        insist(set(pair) == expected_routes, f"render pair missing: {key}")
        a,b = pair["incumbent"],pair["articulated"]
        insist(a["sha256"] != b["sha256"], f"identical candidate/ incumbent pair: {key}")
        if key[0] == "sweep":
            angle = key[3]-1
            insist(a["azimuth_deg"] == b["azimuth_deg"] == reg["azimuth_degrees"][angle]
                   and a["elevation_deg"] == b["elevation_deg"] == reg["elevation_degrees"][angle]
                   and a["camera_matrix"] == b["camera_matrix"] and a["mm_per_px"] == b["mm_per_px"],
                   f"sweep projection changed across routes: {key}")
            if key[2]:
                gap = b["max_projected_lip_gap_mm"]
                insist(0 < b["mm_per_px"] <= gap_limit/2 + .1 and b["lip_ray_count"] >= 6
                       and isfinite(gap) and 0 < gap <= gap_limit,
                       f"calibrated lip separation failed: {key}")
    return {"paired_set_frames":len(row["set_anchor_frames"]),
            "paired_sweep_frames":len(poses), "sweep_angles":len(reg["azimuth_degrees"]),
            "maximum_excursion_poses":len(excursion), "minimum_clearance_poses":len(clearance),
            "decoded_pngs":len(row["entries"])}


def geometry(label, script, name, mode, candidate_sha, args=()):
    pinned = ROOT/"evidence"/name
    verify_receipt(label,script,str(pinned.relative_to(ROOT)),candidate_sha,args)
    actual = json_file(pinned)
    insist(actual["candidate_sha256"] == candidate_sha, f"{label} audit candidate changed")
    replay = os.environ.get("SN_C_JOINT_REPLAY", os.environ.get("SN_B_JOINT_REPLAY"))
    if replay != "1":
        return actual
    # Fresh Blender reads use a transient lane directory and preserve the sealed receipts.
    with tempfile.TemporaryDirectory(prefix=".gate-", dir=ROOT/"evidence") as directory:
        output = Path(directory)
        command = [sys.executable,"-IB",str(ROOT/"scoped.py"),"gate-geometry",
                   str(SCENE),str(ROOT/script),mode,str(output)]
        p = subprocess.run(command, env={**os.environ,"LC_ALL":"C.UTF-8","LANG":"C.UTF-8","TZ":"UTC"},
                           text=True, capture_output=True, check=False)
        log = output/"gate-geometry.log"
        if p.returncode:
            detail = p.stdout.strip() or p.stderr.strip()
            if detail.startswith("{"):
                try:
                    detail = json.loads(detail)["reason"]
                except (ValueError, KeyError):
                    pass
            raise ValueError(detail or (log.read_text()[-1200:] if log.exists()
                                        else "Blender geometry oracle failed"))
        result = json_file(output/name)
        insist(result == actual, f"{label} geometry audit did not reproduce")
        return result


def verify_body_mounts(fit, start, end, count):
    body = fit["body_mounts"]
    expected = body_mount_pairs()
    insist(set(body) == set(expected), "body mount coverage missing")
    contract = json_file(ROOT/"FIT_CONTRACT.json")
    insist(contract["candidate_sha256"] == fit["candidate_sha256"]
           and contract["body_mounts"] == body, "fit contract body mounts do not match the measured candidate")
    controls = {}
    for joint, (mount, carrier) in expected.items():
        row = body[joint]
        insist((row["mount"], row["carrier"]) == (mount, carrier)
               and row["engaged_samples"] == count and not row["disengaged_poses"]
               and row["first_engaged_pose"] == start
               and 0 <= row["surface_intersection_samples"] <= count
               and 0 <= row["containment_samples"] <= count
               and row["surface_intersection_samples"] + row["containment_samples"] == count,
               f"{joint} body mount disengaged during the registered motion")
        test = row["detached_control"]
        code = f"{joint}:detached_body_mount"
        insist(test["intact_engaged"] is True and start <= test["set_pose"] <= end
               and isfinite(test["translation_mm"]) and test["translation_mm"] > 0
               and test["observed_rejections"] == [code], f"{joint} detached body mount was not rejected")
        controls[joint] = {**test, "object":mount, "carrier":carrier, "expected_reason":code}
    return controls


def run():
    if MODE not in {"positive","negative"}:
        raise ValueError("invalid gate mode")
    candidate = verify_inputs()
    actual = geometry(f"audit-{MODE}","audit.py",f"audit-{MODE}.json",MODE,candidate["sha256"],(MODE,))
    reg = json_file(REG)
    limits = reg["limits_target"]
    start,end = reg["sweep_target"]["set_frames_inclusive"]
    count = (end-start)*limits["relative_motion_substeps_per_frame"]+1
    fit = geometry("exterior-fit","inspect_fit.py","exterior-fit.json",MODE,candidate["sha256"])
    insist(fit["fit_scope_sha256"] == digest(ROOT/"fit_scope.py"), "exterior audit scope changed")
    body_controls = verify_body_mounts(fit,start,end,count)
    if MODE == "negative":
        insist(actual["status"] == "REJECTED_AS_INTENDED", "negative did not observe the seeded failures")
        expected = {
            "eccentric":"R.elbow:eccentric_pivot",
            "severed":"R.wrist:disengaged_seat",
            "tipped":"R.boot:inadequate_sole_contact",
            "hollow":"R.wrist | ball:exterior_topology",
            "damaged_fork":"right:damaged_fork_tip",
            "moved_stop":"R.elbow:hard_stop_surface_bracket",
            "premature_mount_contact":"R.ankle:premature_assembled_contact",
        }
        insist(all(code in actual["rejected_controls"][key]["observed_rejections"] for key,code in expected.items()),
               "the geometry oracle missed a negative control")
        mount = actual["rejected_controls"]["premature_mount_contact"]
        insist(mount["observed_rejections"] == [expected["premature_mount_contact"]]
               and mount["witnesses"] and all(
                   any(mount["object"] in pair for pair in witness["pairs"])
                   and witness["first_contact_deg"] < witness["stem_socket_bracket"]["last_clear_deg"]
                   for witness in mount["witnesses"]),
               "the ankle mount contrast did not preserve the independent stem stop")
        insist(not actual["fixture_nominal_violations"], "negative fixture's nominal geometry failed")
        print(json.dumps({"reason":"seeded eccentric pivot, severed and hollow wrist, tipped sole, damaged fork tip, moved stop, premature ankle mount contact and detached body mounts rejected",
                          "retry_when":"unmodified GemDroid template",
                          "next_command":["./check.sh","positive"],
                          "candidate_sha256":candidate["sha256"],"controls":actual["rejected_controls"],
                          "body_mount_controls":body_controls,
                          "measurement_tag":"[MEASURED]"},sort_keys=True))
        return 1
    insist(actual["status"] == "PASS", f"positive geometry rejected: {actual['violations']}")
    insist(actual["asset_triangles"] <= limits["asset_triangles_max"] and actual["sample_count"] == count
           and actual["scene_binding"] == actual["frozen_scene_binding"], "triangle or matched-scene scope failed")
    fixed,moving = registered_pairs(json_file(ROOT/"ASSEMBLY.json"))
    insist([tuple((row["A"],row["B"])) for row in fit["fixed_mount_checks"]] == fixed and
           [tuple(pair) for pair in fit["moving_pair_scope"]] == moving and fit["pose_samples"] == count,
           "registered fixed mount or moving interface coverage missing")
    disconnected = [row for row in fit["fixed_mount_checks"] if not row["engaged"]]
    insist(not disconnected, f"fixed mounts disengaged: {disconnected}")
    insist(not fit["moving_pair_intersections"],
           f"exterior interfaces intersected: {list(fit['moving_pair_intersections'])}")
    travel = fit["sole_dynamic_attachment"]
    insist(set(travel) == {"L","R"} and all(not row["failures"] and row["max_travel_mm"][0] <= 3
           and row["max_tilt_deg"][0] <= 2 and set(row["min_engagement_mm"]) == {"heel","forefoot"}
           and all(depth[0] >= limits["minimum_hard_part_clearance_mm"] for depth in row["min_engagement_mm"].values())
           and set(row["disconnected_control_mm"]) == {"heel","forefoot"}
           and all(depth <= 0 for depth in row["disconnected_control_mm"].values()) for row in travel.values()),
           "sole attachment or disconnected control failed")
    proof = verify_renders()
    print(json.dumps({"status":"PASS", "candidate_sha256":candidate["sha256"],
                      "body_mounts":len(body_controls),"body_mount_pose_samples":count,
                      "joint_pose_samples":actual["sample_count"], **proof,
                      "measurement_tag":"[MEASURED]"},sort_keys=True))
    return 0


def main():
    try:
        return run()
    except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
        print(json.dumps({"reason":str(error),"retry_when":"geometry and sealed evidence are available",
                          "next_command":["./check.sh",MODE if MODE in ("positive","negative") else "positive"]},
                         sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
