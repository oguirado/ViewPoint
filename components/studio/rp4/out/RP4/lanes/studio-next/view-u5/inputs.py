"""Paths and content receipts for the accepted lane handoff."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
U4 = ROOT.parent / "view-u4"
U3 = ROOT.parent / "view-u3"
U2 = ROOT.parent / "view-u2"
U1B = ROOT.parent / "view-u1b"
CTX = ROOT.parent / "ctx-view"
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
STAGES = ("blocking", "spline", "overlap", "polish")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def input_paths():
    return [*(U4 / f for f in ("RESULT.md", "MANIFEST.json", "CUTS.json", "scene.py", "cut_rules.py",
                              "run.sh", "scope.py", "take.blend", "take.mp4")),
            *(U4 / "evidence" / f for f in ("check-positive.json", "check-negative.json",
                                          "fix-name-audit.json", "cap-mesh-verification-scope.json",
                                          "take-encode.json")),
            *(U3 / f for f in ("shot_geometry.py", "measure.py", "take.blend")),
            *(U1B / f for f in ("face_axis.py", "rig_contract.py", "scene_adapter.py", "render_take.py",
                               "take.blend", "evidence/render-frames.jsonl")),
            U2 / "view.py",
            CTX / "ASTRA_VIEW_STRATEGY_1130.md", *sorted(CTX.glob("CTX_*.md"))]


def verify_u4():
    record = read(U4 / "MANIFEST.json")
    for f in ("take.blend", "take.mp4", "CUTS.json", "scene.py", "cut_rules.py", "run.sh"):
        if sha(U4 / f) != record["files"][f]:
            raise ValueError(f"U4 input pin mismatch: {f}")
    for path in input_paths():
        expected = record["input_pins"].get(str(path))
        if expected is not None and sha(path) != expected:
            raise ValueError(f"U4 dependency pin mismatch: {path}")
    cuts = read(U4 / "CUTS.json")
    if cuts["scene_sha256"] != record["files"]["take.blend"]:
        raise ValueError("U4 CUTS.json scene pin mismatch")
    if record["status"] != "PASS_TECHNICAL":
        raise ValueError(f"U4 is not accepted: {record['status']}")
    return cuts
