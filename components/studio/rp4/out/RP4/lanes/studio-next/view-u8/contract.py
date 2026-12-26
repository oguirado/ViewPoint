"""Paths, protected events, and immutable inputs for the U8 factory."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
U7, U5, U4, U2, U1B, SOUND = (
    LANES / name for name in ("view-u7", "view-u5", "view-u4", "view-u2", "view-u1b", "sound")
)
STRATEGY = RP4 / "w_strat_next_1201" / "ASTRA_NEXT_STRATEGY.md"
RUNTIME, EVIDENCE = ROOT / ".runtime", ROOT / "evidence"
BASE, SOURCE, TAKE = U7 / "take.blend", U7 / "take.mp4", ROOT / "take.blend"
VIDEO = ROOT / "take.mp4"
ARTIFACTS = ("take.blend", "take.mp4", "contact-sheet.png", "REVIEW_blind.mp4", "KEY_operator.json")
WIDTH, HEIGHT, FPS, LAST = 1920, 1080, 24, 288
CONTACT, IGNITION, REACTION = 203, 222, 240
EVENT, EARLY = 219, 217
REVIEW_START = 212
FRAMES = tuple(range(EVENT, LAST + 1))
DIRECTION_FRAMES = (219, 221, 222, 239, 240, 250, 263)
WITNESS_FRAMES = (217, 218, 219, 221, 222, 228, 239, 240, 250, 263, 278)
EARLY_FRAMES = (217, 218, 219)
REVERSE_FRAMES = (239, 240, 250)
CALIBRATION_FRAMES = WITNESS_FRAMES
SCREEN = "CRT Screen"
LIGHT = "U8 | CRT phosphor spill"
HAND = "Continuous right hand and cuff"
CHEST = "GemDroid Studio"
ROOM = ("Back wall", "Left wall", "Floor")
ONSET_SOURCE = "Principled BSDF"
STRENGTH = "Emission Strength"
SOURCES = {
    U7: ("RESULT.md", "MANIFEST.json", "run.sh", "motion.py", "render.py", "scope.py",
         "take.blend", "take.mp4", "evidence/factory-receipt.json", "evidence/scene-check.json",
         "evidence/picture-sources.json", "evidence/media.json"),
    U5: ("LAYERS.json", "overlap.py", "geometry_gate.py", "contact.py"),
    U4: ("CUTS.json", "cut_rules.py"),
    U2: ("view.py", "VIEW.md"),
    U1B: ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
    SOUND: ("CUES.json",),
    STRATEGY.parent: (STRATEGY.name,),
    RP4: ("tools/unit_chain2.sh", "CONTEXT_RP4.md"),
    RP4 / "out" / "RP4": ("RP4_PLAN.md", "RP4_UNITS.jsonl"),
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def input_pins():
    return {str(folder / name): sha(folder / name) for folder, names in SOURCES.items() for name in names}


def verify_inherited():
    receipt = read(U7 / "evidence/factory-receipt.json")
    manifest = read(U7 / "MANIFEST.json")
    if receipt["rc"] != 0 or receipt["status"] != "PASS_TECHNICAL" or manifest["status"] != "PASS_TECHNICAL":
        raise ValueError("the U7 incumbent needs a successful factory receipt")
    for artifact in (BASE, SOURCE):
        if sha(artifact) != receipt["candidate_artifacts"][artifact.name]:
            raise ValueError(f"U7 receipt does not bind {artifact}")
    for name in ("evidence/factory-receipt.json", "evidence/scene-check.json",
                 "evidence/picture-sources.json", "evidence/media.json", "run.sh", "motion.py", "render.py"):
        if sha(U7 / name) != manifest["files"][name]:
            raise ValueError(f"U7 manifest does not bind {name}")
    events = read(U5 / "LAYERS.json")["protected_events"]
    cues = read(SOUND / "CUES.json")
    cuts = read(U4 / "CUTS.json")
    if events != {"contact": 215, "crt_ignition": EVENT, "last_planted_frame": 228}:
        raise ValueError("U5 protected events mismatch")
    if (cues["fps"] != FPS or cues["sample_rate"] != 48000
            or [row["picture_event_frame"] for row in cues["cues"] if "picture_event_frame" in row] != [EVENT]):
        raise ValueError("sound picture-event pin mismatch")
    if [row[0] for row in cuts["markers"]] != [1, 55, CONTACT, IGNITION, REACTION]:
        raise ValueError("U4 cut markers mismatch")
    return events, cuts
