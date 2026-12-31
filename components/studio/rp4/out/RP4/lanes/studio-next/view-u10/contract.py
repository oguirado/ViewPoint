"""Inputs, frame markers and artifact paths for SN-VIEW-U10."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
TAKE = ROOT / "take.blend"
BASE = LANES / "view-u9"
SOURCE = BASE / "take.mp4"
VIDEO = ROOT / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
SHEET = ROOT / "contact-sheet.png"
KEY = ROOT / "KEY_operator.json"
PORT = ROOT / "PORT.md"
CUTS = LANES / "view-u4/CUTS.json"
CUES = LANES / "sound/CUES.json"
STRATEGY = RP4 / "w_strat_next_1202/ASTRA_NEXT_STRATEGY.md"
PACK = RP4 / "w_unit_sn_view_u10"
PACK_PINS = {
    PACK / "ctx.md": "13d9248e22e14b7b58423be28694ed960353ddb9022c3ff60249fd3d98726f04",
    PACK / "wave/oneshot-inputs/task.md": "318e1db95153ac2740f27f9be7aae5284c4df07832d99d0c80efdaa4b71542d3",
}
INCUMBENTS = ("view-u9", "view-u8b", "view-u6")


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


MARKERS = read(CUTS)["markers"]
REACTION, REACTION_CAMERA = MARKERS[-1]
CONTACT, CONTACT_CAMERA = next((frame, name) for frame, name in MARKERS if name.endswith("· Contact"))
SOUND = read(CUES)
IGNITION, = (cue["picture_event_frame"] for cue in SOUND["cues"] if "picture_event_frame" in cue)
LANDING = SOUND["hop_landing_frame"]
FPS, WIDTH, HEIGHT, LAST = SOUND["fps"], 1920, 1080, 288
FRAMES = tuple(range(REACTION, LAST + 1))
SHEET_FRAMES = (REACTION, 244, 247, 252, 256, 259, 263, LANDING, 270, 274, 280, LAST)
ARTIFACTS = (TAKE, VIDEO, SHEET, REVIEW, KEY, PORT)
def verified_incumbent(lane):
    if lane not in INCUMBENTS:
        raise ValueError(f"unlisted incumbent: {lane}")
    directory = LANES / lane
    receipt = read(directory / "evidence/factory-receipt.json")
    if (receipt["status"], receipt["rc"]) != ("PASS_TECHNICAL", 0):
        raise ValueError(f"{lane} factory receipt did not pass")
    for artifact in ("take.blend", "take.mp4"):
        if sha(directory / artifact) != receipt["candidate_artifacts"][artifact]:
            raise ValueError(f"{lane} factory hash mismatch: {artifact}")
    return directory
