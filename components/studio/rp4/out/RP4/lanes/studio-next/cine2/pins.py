"""Freeze the externally supplied edit, source receipts and planning inputs."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
RP4 = ROOT.parents[2]
CINE = ROOT.parent / "cine"
FROZEN = ROOT.parent / "incumbent/frozen/takes/run-i58fatf1"
PINS = ROOT / "evidence/input-pins.json"
PATHS = [
    *[CINE / name for name in ("RESULT.md", "SHOTS.json", "build_cine.py", "render_cine.py",
                              "take.blend", "take.mp4", "contact-sheet.png", "MANIFEST.json",
                              "evidence/check-positive.json", "evidence/check-negative.json",
                              "evidence/delivery-graphics.json", "evidence/software-benchmark-frames.jsonl")],
    FROZEN / "receipt.json",
    *[FROZEN / stage / "receipt.json" for stage in ("intake_geo", "intake_pbr", "look_lod",
                                                   "motion", "render", "rig")],
    FROZEN / "render/take.blend",
    RP4 / "RP4_PLAN.md",
    RP4 / "RP4_UNITS.jsonl",
    RP4.parent.parent / "CONTEXT_RP4.md",
]


def hash_files():
    result = {}
    for path in PATHS:
        with path.open("rb") as stream:
            result[str(path.resolve())] = {"bytes": path.stat().st_size,
                                           "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
    return result


if __name__ == "__main__":
    current = hash_files()
    if sys.argv[1:] == ["capture"] and not PINS.exists():
        PINS.write_text(json.dumps(current, indent=2) + "\n")
    else:
        initial = json.loads(PINS.read_text())
        if current != initial:
            changed = [path for path in initial if initial.get(path) != current.get(path)]
            raise RuntimeError(f"Pinned inputs changed: {changed}")
    print(json.dumps({"verified": len(current), "unchanged": True}))
