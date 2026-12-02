"""End-to-end positive and failure-class controls for the Blender pose oracle."""
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from pose_oracle import common  # noqa: E402
from pose_oracle import historical  # noqa: E402
from compare import validate_selection  # noqa: E402
from panel import registration_gate  # noqa: E402

CONTROLS = ROOT / "controls/current"
REFERENCE = ROOT / "controls/registration.synth.json"
POSES = CONTROLS / "sweep-synth"
POSITIVE = ["neutral", "hinge-s+0-w-45", "hinge-s-45-w+45", "hinge-s+45-w-45"]
NEGATIVES = [
    ("eccentric_pivot", "hinge-s+0-w+45", "pivot_shifted"),
    ("socket_open_shell", "neutral", "socket_exposed"),
    ("seated", "tip-base", "sole_contact_insufficient"),
    ("fork_shortened", "neutral", "fork_tip_damaged"),
]


def execute(mode, records, work):
    def run(variant, names, out_name, classification=None, native=False):
        names = ",".join(str(POSES / f"{name}.pose.json") for name in names)
        output = work / f"{out_name}.json"
        rig = CONTROLS / (f"native_{variant}.blend" if native else f"synth_{variant}.glb")
        map_file = CONTROLS / ("joints.synth.seated.json" if variant == "seated" else "joints.synth.json")
        if native:
            map_file = CONTROLS / "joints.synth.json"
        command = [str(ROOT / "oracle"), "measure", "--rig", str(rig), "--map", str(map_file),
                   "--contract", str(ROOT / "fixtures/contract.json"),
                   "--cameras", str(CONTROLS / ("cameras.native.json" if native else "cameras.synth.json")),
                   "--poses", names, "--expect-sha256", common.sha256(rig),
                   "--jobs", "2", "--out", str(output)]
        if not native:
            command.extend(["--reference", str(REFERENCE)])
        result = subprocess.run(command, text=True, capture_output=True, env=common.child_env(work), check=False)
        record = {"argv": command, "rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
        records.append(record)
        if result.returncode not in (0, 1) or not output.is_file():
            try:
                payload = json.loads(result.stdout)
            except ValueError:
                payload = {}
            raise common.Refusal(payload.get("reason", "measure_harness_error"),
                                 payload.get("retry_when", common.RETRY_PRECONDITION))
        report = common.load_json(output)
        observed = report["rejected_classes"]
        record.update({"observed": observed, "required": classification, "report": str(output),
                       "admission": report["admission"]})
        record["nice"] = {"caller": os.nice(0), "blender": report["scope"]["nice"]}
        if any((shard.get("scope") or {}).get("nice") != record["nice"]["caller"]
               for shard in report["shards"]):
            raise common.Refusal("niceness_not_inherited:" + out_name)
        if classification:
            if result.returncode != 1 or classification not in observed:
                raise common.Refusal(f"negative_control_escaped:{out_name}:{classification}")
        elif result.returncode != 0 or observed or len(report["poses"]) != len(names.split(",")):
            raise common.Refusal(f"positive_control_rejected:{out_name}:" + ",".join(observed))
        return report["poses"][0]

    if mode == "positive":
        validate_selection(common.load_json(ROOT / "fixtures/selection.json"))
        baseline = run("seated", ["neutral"], "native_seated", native=True)
        if baseline["bearing_fit"]["left_shoulder"]["surface_status"] != "PASS":
            raise common.Refusal("seated_native_bearing_unverified")
        neutral = run("seated_closed", POSITIVE, "seated_closed")
        support = neutral.get("support_margin_m", math.nan)
        if not (math.isfinite(support) and neutral["soles"]["base"]["contact_area_m2"] > 0):
            raise common.Refusal("planted_neutral_support_unverified")
        records[-1]["neutral_support_margin_m"] = support
        registration_gate.verify_positive(work, records)
    else:
        for variant, pose, cls in NEGATIVES:
            run(variant, [pose], cls, cls)
        slit = run("slit", ["neutral"], "background_slit", "seam_see_through", native=True)
        if (slit["interior"]["worst_px"] != 0
                or not any(f["class"] == "seam_see_through" and f["where"] == "left_shoulder"
                           for f in slit["failures"])):
            raise common.Refusal("slit_control_lacks_isolated_background_seam")
        dirty = run("displaced", ["neutral"], "bearing_displaced", "bearing_clearance_out_of_range", native=True)
        surfaces = dirty["bearing_fit"]["left_shoulder"]
        if surfaces["object_origin_offset_m"] > 1e-6 or surfaces.get("center_offset_m", 0) < 0.0019:
            raise common.Refusal("bearing_control_did_not_isolate_surface_movement")
        verify_negative_selection(records)
        verify_historical_locations(records)
        verify_failed_readback(work, records)
        registration_gate.verify_negative(work, records)


def verify_failed_readback(work, records):
    joint_map = common.load_json(CONTROLS / "joints.synth.json")
    rigs = {role: CONTROLS / file for role, file in
            (("incumbent", "native_seated.blend"), ("candidate", "native_readback_locked.blend"))}
    out = work / "failed-readback.json"
    contract = ROOT / "fixtures/contract.json"
    pose = POSES / "hinge-s+45-w-45.pose.json"
    command = [str(ROOT / "oracle"), "compare", "--controls", "--contract", str(contract),
               "--cameras", str(CONTROLS / "cameras.native.json"), "--poses", str(pose),
               "--jobs", "1", "--out", str(out)]
    for role, rig in rigs.items():
        map_file = work / f"{role}.readback-map.json"
        common.dump_json(map_file, {**joint_map, "asset": {"file_sha256": common.sha256(rig)}})
        command.extend([f"--{role}", str(rig), f"--{role}-map", str(map_file)])
    result = subprocess.run(command, text=True, capture_output=True, env=common.child_env(work), check=False)
    record = {"argv": command, "rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    records.append(record)
    refusal = json.loads(result.stdout)
    if result.returncode != 2 or refusal.get("reason") != "unmatched_inputs" or not out.is_file():
        raise common.Refusal("failed_readback_control_not_refused")
    report = common.load_json(out)
    poses = {role: common.load_json(out.with_name(f"{out.stem}.{role}.json"))["poses"][0] for role in rigs}
    tolerance = common.load_json(contract)["tolerances"]["fk_readback_m"]["value"]
    if (report["matched"] or report["matched_motion"] or report["comparator"] != "unmatched_inputs"
            or any(pose["joints_not_commanded"] for pose in poses.values())
            or not 0 <= poses["incumbent"]["fk"]["readback_m"] <= tolerance
            or not poses["candidate"]["fk"]["readback_m"] > tolerance
            or "pose_not_reproduced" not in report["candidate"]["classes"]):
        raise common.Refusal("failed_readback_control_did_not_isolate_resolved_joint")
    record.update({"report": str(out), "admission": report["admission"], "tolerance_m": tolerance,
                   "fk": {role: pose["fk"] for role, pose in poses.items()}})


def verify_negative_selection(records):
    selection = common.load_json(ROOT / "fixtures/selection.json")
    dropped = selection["poses"].pop()["pose_id"]
    try:
        validate_selection(selection)
    except common.Refusal as error:
        if error.reason == "registered_pose_missing:" + dropped:
            records.append({"argv": ["compare.validate_selection", "drop", dropped], "rc": 2,
                            "reason": error.reason})
            return
        raise
    raise common.Refusal("missing_history_control_escaped")


def verify_historical_locations(records):
    pose = {"pose_id": "location-control", "verdict": "REJECT"}
    judge = {"cited": ["ankle_gap", "press_obscured"], "movie_frame": 0, "failure_index_sha256": "control"}
    for location, expected in (("head", "NOT_CORROBORATED"), ("left_ankle", "CORROBORATED")):
        pose["failures"] = [{"class": "joint_gap_visible", "where": location, "value": 0.01}]
        rows = historical.corroborate(judge, pose, {})
        if [row["status"] for row in rows] != [expected, "UNVERIFIED"]:
            raise common.Refusal("historical_location_control_escaped")
    records.append({"argv": ["historical.corroborate", "head", "left_ankle", "press_obscured"], "rc": 0})


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("positive", "negative"):
        raise common.Refusal("usage: ./check.sh positive|negative")
    mode = sys.argv[1]
    target = ROOT / "evidence" / "gate" / mode
    target.mkdir(parents=True, exist_ok=True)
    # A separate directory per invocation prevents concurrent receipts from mixing.
    work = Path(tempfile.mkdtemp(prefix="run-", dir=target))
    records = []
    try:
        execute(mode, records, work)
        rc = int(mode == "negative")
        status = "PASS" if rc == 0 else "REJECTED_AS_EXPECTED"
        print(json.dumps({"mode": mode, "status": status, "rc": rc, "commands": len(records),
                          "receipt": str(work / "receipt.json")}))
    except (common.Refusal, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        rc, status = 2, "HARNESS_ERROR"
        refusal = error if isinstance(error, common.Refusal) else common.Refusal(str(error))
        print(json.dumps(refusal.payload(["./check.sh", mode])))
    common.dump_json(work / "receipt.json", {"mode": mode, "status": status, "rc": rc, "commands": records})
    return rc


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (common.Refusal, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        error = error if isinstance(error, common.Refusal) else common.Refusal(str(error))
        print(json.dumps(error.payload(["./check.sh", "positive"])))
        raise SystemExit(2)
