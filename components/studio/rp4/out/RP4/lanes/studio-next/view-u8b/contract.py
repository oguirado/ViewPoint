"""Paths, protected events, and immutable inputs for the U8B factory."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
U6, U8, U5, U4, U2, U1B, SOUND = (
    LANES / name for name in ("view-u6", "view-u8", "view-u5", "view-u4", "view-u2", "view-u1b", "sound")
)
STRATEGY = RP4 / "w_strat_next_1201" / "ASTRA_NEXT_STRATEGY.md"
GOAL = RP4 / "w_visible" / "goal_view_u8b.md"
DECISION = RP4.parent / "resume1123" / "quotes" / "operator_blind_1201.txt"
PACK = RP4 / "w_unit_sn_view_u8b"
U8_CODE = ("run.sh", "check.sh", "audit.py", "scope.py", "probe.py", "contract.py",
           "scene.py", "render.py", "measurements.py", "media.py", "verify.py")
RUNTIME, EVIDENCE = ROOT / ".runtime", ROOT / "evidence"
BASE, SOURCE, TAKE = U6 / "take.blend", U6 / "take.mp4", ROOT / "take.blend"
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
    U6: ("RESULT.md", "MANIFEST.json", "run.sh", "stride.py", "verify_scene.py", "render.py", "scope.py",
         "take.blend", "take.mp4", "evidence/factory-receipt.json", "evidence/scene-check.json",
         "evidence/picture-sources.json", "evidence/media.json"),
    U8: (*U8_CODE, "RESULT.md", "MANIFEST.json", "take.blend", "take.mp4",
         "evidence/factory-receipt.json", "evidence/build.json", "evidence/lighting.json"),
    U5: ("LAYERS.json", "overlap.py", "geometry_gate.py", "contact.py"),
    U4: ("CUTS.json", "cut_rules.py"),
    U2: ("view.py", "VIEW.md"),
    U1B: ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
    SOUND: ("CUES.json",),
    STRATEGY.parent: (STRATEGY.name,),
    GOAL.parent: (GOAL.name,),
    DECISION.parent: (DECISION.name,),
    PACK: ("ctx.md", "wave/oneshot-inputs/task.md"),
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
    for folder in (U6, U8):
        receipt = read(folder / "evidence/factory-receipt.json")
        manifest = read(folder / "MANIFEST.json")
        if receipt["rc"] != 0 or receipt["status"] != "PASS_TECHNICAL" or manifest["status"] != "PASS_TECHNICAL":
            raise ValueError(f"{folder.name} needs a successful factory receipt")
        for name in ("take.blend", "take.mp4"):
            if sha(folder / name) != receipt["candidate_artifacts"][name]:
                raise ValueError(f"{folder.name} receipt does not bind {name}")
        for name in SOURCES[folder]:
            if name != "MANIFEST.json" and sha(folder / name) != manifest["files"][name]:
                raise ValueError(f"{folder.name} manifest does not bind {name}")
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
