"""Replay the frozen and authored GemDroid assets on identical pose and camera inputs."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from pose_oracle import common  # noqa: E402
from prepare import FIT_SELECTION, HIST_IDS, HIST_SELECTION, RIG  # noqa: E402


def validate_selection(selection):
    expected = FIT_SELECTION + HIST_IDS
    actual = [row["pose_id"] for row in selection["poses"]]
    missing = [pose for pose in expected if pose not in actual]
    if missing:
        raise common.Refusal("registered_pose_missing:" + ",".join(missing))
    if (actual != expected or selection["quick_samples"] != FIT_SELECTION
            or selection["historical_requested_set_frames"] != HIST_SELECTION):
        raise common.Refusal("registered_pose_roster_changed")
    for row in selection["poses"]:
        pose = ROOT / row["path"]
        if not pose.is_file():
            raise common.Refusal("registered_pose_missing:" + row["pose_id"])
        if common.sha256(pose) != row["sha256"]:
            raise common.Refusal("registered_pose_changed:" + row["pose_id"])
        if common.load_json(pose)["pose_id"] != row["pose_id"]:
            raise common.Refusal("registered_pose_identity_changed:" + row["pose_id"])


def main():
    selection = common.load_json(ROOT / "fixtures/selection.json")
    source = common.load_json(ROOT / "evidence/candidate-source.json")
    validate_selection(selection)
    args = sys.argv[1:]
    profile = args[0] if len(args) == 1 else "selected"
    if profile not in ("selected", "historical", "full") or len(args) > 1:
        raise common.Refusal("usage: ./compare.sh [selected|historical|full]")
    poses = (",".join(str(ROOT / p["path"]) for p in selection["poses"]) if profile == "selected"
             else str(ROOT / "fixtures" / ("historical" if profile == "historical" else "sweep-full") / "sweep.json"))
    out = ROOT / "evidence" / f"compare-{profile}.json"
    if profile in ("selected", "full"):
        cameras = ROOT / "fixtures/cameras.sampled.json"
    else:
        cameras = ROOT / "fixtures/cameras.heldout.json"
    command = [str(ROOT / "oracle"), "compare", "--candidate", str(ROOT / source["file"]),
               "--candidate-map", str(ROOT / "fixtures/joints.candidate.json"),
               "--incumbent", str(RIG), "--incumbent-map", str(ROOT / "fixtures/joints.incumbent.json"),
               "--contract", str(ROOT / "fixtures/contract.json"), "--cameras", str(cameras),
               "--poses", poses, "--reference", str(ROOT / "fixtures/registration.incumbent.json"),
               "--jobs", "4", "--out", str(out)]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    common.dump_json(out.with_suffix(".command.json"),
                     {"argv": command, "rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
    return result.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (common.Refusal, OSError, ValueError, KeyError) as error:
        refusal = error if isinstance(error, common.Refusal) else common.Refusal(str(error))
        print(json.dumps(refusal.payload(["./compare.sh", "selected"])))
        raise SystemExit(2)
