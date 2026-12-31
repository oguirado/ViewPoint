"""File and timing contract for SN-VIEW-U9."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
BASE = LANES / "view-u8b"
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
TAKE = ROOT / "take.blend"
SOURCE = BASE / "take.mp4"
VIDEO = ROOT / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
SHEET = ROOT / "contact-sheet.png"
KEY = ROOT / "KEY_operator.json"
FPS, WIDTH, HEIGHT, LAST = 24, 1920, 1080, 288
IGNITION, LAST_PLANTED, REACTION, LANDING = 219, 228, 240, 266
FRAMES = tuple(range(REACTION, LAST + 1))
POSE_FRAMES = tuple(range(210, LAST + 1))
MASK_FRAMES = (240, 244, 246, 248, 250, 256, 263, 266, 270, 274, 278, 282, 288)
SHEET_FRAMES = (219, 222, 229, 239, 240, 244, 248, 256, 263, 266, 270, 276, 282, 288)
ARTIFACTS = (TAKE, VIDEO, SHEET, REVIEW, KEY)
EXTERNAL = {
    "view-u8b": ("RESULT.md", "MANIFEST.json", "take.blend", "take.mp4",
                 "audit.py", "scope.py", "render.py", "media.py", "evidence/factory-receipt.json",
                 "evidence/lighting.json"),
    "view-u6": ("RESULT.md", "take.blend", "take.mp4", "evidence/factory-receipt.json",
                "evidence/scene-check.json", "assets.py", "bones.py", "common.py", "retarget.py", "stride.py"),
    "view-u5": ("LAYERS.json", "overlap.py", "contact.py", "geometry_gate.py"),
    "view-u4": ("CUTS.json", "cut_rules.py"),
    "view-u1b": ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
    "view-u2": ("view.py", "VIEW.md"),
    "sound": ("CUES.json", "evidence/sole-trace.json"),
}
PACK = RP4 / "w_unit_sn_view_u9"
PACK_PINS = {
    PACK / "ctx.md": "84710149bc5839786eab088f9d4fc4e97b8bce629a649436d0d5e71d6779ddd6",
    PACK / "wave/oneshot-inputs/task.md": "0b877a27becf92a642b444397bd83feefc0911d142e79ef47351b31d89e3b6a9",
}
STRATEGY = RP4 / "w_strat_next_1201" / "ASTRA_NEXT_STRATEGY.md"
POLICY_INPUTS = (*PACK_PINS, STRATEGY, RP4 / "CONTEXT_RP4.md",
                 RP4 / "out/RP4/RP4_PLAN.md", RP4 / "out/RP4/RP4_UNITS.jsonl",
                 RP4 / "tools/unit_chain2.sh")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def verify_inputs():
    if "PASS_TECHNICAL" not in (BASE / "RESULT.md").read_text() or not SOURCE.is_file():
        raise ValueError("the U8B incumbent is unavailable")
    for path, digest in PACK_PINS.items():
        if sha(path) != digest:
            raise ValueError(f"source pack pin mismatch: {path}")
    paths = [LANES / lane / entry for lane, entries in EXTERNAL.items() for entry in entries]
    pins = {str(path): sha(path) for path in (*paths, *POLICY_INPUTS)}
    for lane in (BASE, LANES / "view-u6"):
        receipt = read(lane / "evidence/factory-receipt.json")
        if receipt["status"] != "PASS_TECHNICAL" or receipt["rc"] != 0:
            raise ValueError(f"{lane.name} lacks successful factory evidence")
        for artifact in ("take.blend", "take.mp4"):
            if pins[str(lane / artifact)] != receipt["candidate_artifacts"][artifact]:
                raise ValueError(f"{lane.name} factory pin mismatch: {artifact}")
    layers = read(LANES / "view-u5/LAYERS.json")["protected_events"]
    cuts = read(LANES / "view-u4/CUTS.json")
    cues = read(LANES / "sound/CUES.json")
    if (layers["crt_ignition"], layers["last_planted_frame"], cuts["markers"][-1][0],
        cues["hop_landing_frame"], cues["fps"], cues["sample_rate"]) != (
            IGNITION, LAST_PLANTED, REACTION, LANDING, FPS, 48000):
        raise ValueError("incumbent timing contract mismatch")
    if [cue["picture_event_frame"] for cue in cues["cues"] if "picture_event_frame" in cue] != [IGNITION]:
        raise ValueError("ignition cue pin mismatch")
    return pins
