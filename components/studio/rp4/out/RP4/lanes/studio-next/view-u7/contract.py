"""Shared paths and immutable frame conventions for SN-VIEW-U7."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
U6, U5, U4, U3, U2, U1B, SOUND = (
    LANES / name for name in ("view-u6", "view-u5", "view-u4", "view-u3", "view-u2", "view-u1b", "sound"))
STRATEGY = RP4 / "w_strat_next_1201" / "ASTRA_NEXT_STRATEGY.md"
RUNTIME, EVIDENCE = ROOT / ".runtime", ROOT / "evidence"
BASE, TAKE = U6 / "take.blend", ROOT / "take.blend"
START, PLANT, CUT = 148, 172, 203
END = 201
APPROACH = (55, CUT - 1)
EDIT_FRAMES = range(START + 1, END)
REVIEW_START, REVIEW_END = START, 221
BEATS = (164, 172, 179, 185, 192, 198)
CONTROLS = ("coast", "early-wrist")
ARTIFACTS = ("take.blend", "take.mp4", "contact-sheet.png", "REVIEW_blind.mp4", "KEY_operator.json")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def input_pins():
    sources = {
        U6: ("RESULT.md", "MANIFEST.json", "BONEMAP.json", "retarget.py", "stride.py", "run.sh",
             "take.blend", "take.mp4", "evidence/factory-receipt.json", "evidence/picture-sources.json",
             "evidence/scene-check.json"),
        U5: ("LAYERS.json", "contact.py", "overlap.py", "geometry_gate.py", "scene.py", "inputs.py",
             "evidence/reference.json", "evidence/continuity.json"),
        U4: ("CUTS.json", "cut_rules.py", "scene.py"),
        U3: ("shot_geometry.py", "evidence/check-positive.json"),
        U1B: ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
        U2: ("view.py", "VIEW.md"),
        SOUND: ("CUES.json", "evidence/sole-trace.json"),
        STRATEGY.parent: (STRATEGY.name,),
        RP4: ("tools/unit_chain2.sh", "CONTEXT_RP4.md"),
        RP4 / "out" / "RP4": ("RP4_PLAN.md", "RP4_UNITS.jsonl"),
    }
    return {str(folder / name): sha(folder / name) for folder, names in sources.items() for name in names}


def verify_inherited():
    receipt = read(U6 / "evidence" / "factory-receipt.json")
    manifest = read(U6 / "MANIFEST.json")
    if receipt["rc"] != 0 or receipt["status"] != "PASS_TECHNICAL" or manifest["status"] != "PASS_TECHNICAL":
        raise ValueError("the provisional U6 incumbent has no successful factory receipt")
    for name in ("take.blend", "take.mp4", "BONEMAP.json"):
        if sha(U6 / name) != receipt["candidate_artifacts"][name]:
            raise ValueError(f"U6 factory receipt does not bind {name}")
    for name in ("retarget.py", "stride.py", "run.sh", "evidence/picture-sources.json", "evidence/scene-check.json"):
        if sha(U6 / name) != manifest["files"][name]:
            raise ValueError(f"U6 manifest does not bind {name}")
    cues = read(SOUND / "CUES.json")
    if (cues["fps"] != 24 or cues["sample_rate"] != 48000
            or [(row["frame"], row["foot"]) for row in cues["foot_contacts"][-2:]] != [(146, "right"), (PLANT, "left")]):
        raise ValueError("final support and Foley pins changed")
    if read(U5 / "LAYERS.json")["protected_events"] != {
            "contact": 215, "crt_ignition": 219, "last_planted_frame": 228}:
        raise ValueError("U5 protected contact events changed")
    cuts = read(U4 / "CUTS.json")
    if [row[0] for row in cuts["markers"]] != [1, 55, CUT, 222, 240]:
        raise ValueError("U4 cut markers changed")
    return cuts
