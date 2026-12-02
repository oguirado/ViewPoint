"""Run the normal and deliberately invalid unit checks with the required exit codes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
EXPECTED_NEGATIVES = {
    "view_u1_original": "face_axis.visor_forward",
    "visor_rotated_toward_arm": "face_axis.visor_forward",
    "asymmetric_eye_centres": "face_axis.eye_mirror",
}


def emit(result):
    print(json.dumps(result, ensure_ascii=False))
    return result["rc"]


def read_json(path):
    return json.loads(path.read_text())


def check(mode, directory):
    env = dict(os.environ, RP4_CHECK_EVIDENCE=str(directory))
    scene_command = [
        "python3", "scope.py", "check-scene", "../face/take.blend",
        "--python", "scene_gate.py", "--", mode, str(directory / "scene.json"),
    ]
    scene_run = subprocess.run(scene_command, cwd=ROOT, env=env, stdout=sys.stderr)
    result = {"mode": mode, "evidence": str(directory.relative_to(ROOT))}
    if scene_run.returncode:
        return emit(dict(result, status="HARNESS_ERROR", rc=2, subprocess_rc=scene_run.returncode))
    scene = read_json(directory / "scene.json")
    if mode == "negative":
        expected = scene.get("checks", {}).get("negative_controls", [])
        reports = {row["fixture"]: row["check"] for row in expected if row["status"] == "REJECT"}
        if (scene["status"] == "NEGATIVES_REJECTED" and len(expected) == len(EXPECTED_NEGATIVES)
                and reports == EXPECTED_NEGATIVES):
            return emit(dict(result, status="NEGATIVES_REJECTED", rc=1, controls=reports))
        return emit(dict(result, status="HARNESS_ERROR", rc=2, scene=scene))
    if scene["status"] != "PASS":
        return emit(dict(result, status="REJECT", rc=1, scene=scene))
    media_command = ["bash", "with-vision.sh", "python3", "scope.py", "check-media",
                     "--exec", "python3", "media.py", "verify"]
    media_run = subprocess.run(media_command, cwd=ROOT, env=env, stdout=sys.stderr)
    media_path = directory / "media.json"
    if media_run.returncode not in (0, 1) or not media_path.is_file():
        return emit(dict(result, status="HARNESS_ERROR", rc=2, subprocess_rc=media_run.returncode))
    media = read_json(media_path)
    if media_run.returncode == 1 or media["status"] != "PASS":
        return emit(dict(result, status="REJECT", rc=1, media=media))
    return emit(dict(result, status="PASS", rc=0,
                     frames=scene["checks"]["facts_replayed"], aac_packets=media["aac_packets_identical"]))


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"positive", "negative"}:
        return emit({"status": "HARNESS_ERROR", "rc": 2, "detail": "usage: ./check.sh positive|negative"})
    try:
        base = RUNTIME / "checks"
        base.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix=f"{sys.argv[1]}-", dir=base))
        return check(sys.argv[1], directory)
    except (OSError, ValueError, KeyError) as exc:
        return emit({"status": "HARNESS_ERROR", "rc": 2, "detail": str(exc)})


if __name__ == "__main__":
    sys.exit(main())
