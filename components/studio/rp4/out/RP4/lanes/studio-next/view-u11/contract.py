"""File, frame and input identities for SN-VIEW-U11."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
BASE = LANES / "view-u10"
SOURCE = BASE / "take.mp4"
TAKE = ROOT / "take.blend"
VIDEO = ROOT / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
SHEET = ROOT / "contact-sheet.png"
KEY = ROOT / "KEY_operator.json"
PORT = ROOT / "PORT.md"
CUTS = LANES / "view-u4/CUTS.json"
CUES = LANES / "sound/CUES.json"
STRATEGY = RP4 / "w_strat_next_1202/ASTRA_NEXT_STRATEGY.md"
CHAIN = RP4 / "tools/unit_chain2.sh"
UNITS = RP4 / "out/RP4/RP4_UNITS.jsonl"
PACK = RP4 / "w_unit_sn_view_u11"
PACK_PINS = {
    PACK / "ctx.md": "c3b92c1bb535ed85aeb86a7df3f7f93d1fc124caea229843813f7594233df08b",
    PACK / "wave/oneshot-inputs/task.md": "197e7dad300d6fc6b7a22772b995e211f1acc47e21754ca8a106fb92a30bbc03",
}
INCUMBENTS = ("view-u10", "view-u9", "view-u8b", "view-u6")
ARTIFACTS = (TAKE, VIDEO, SHEET, REVIEW, KEY, PORT)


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
CONTACT, CONTACT_CAMERA = next((f, name) for f, name in MARKERS if name.endswith("· Contact"))
SOUND = read(CUES)
IGNITION, = (cue["picture_event_frame"] for cue in SOUND["cues"] if "picture_event_frame" in cue)
LANDING = SOUND["hop_landing_frame"]
FPS, WIDTH, HEIGHT, LAST = SOUND["fps"], 1920, 1080, 288
FRAMES = tuple(range(REACTION, LAST + 1))
DEPART, ARRIVE = REACTION + 3, REACTION + 11
SHEET_FRAMES = (REACTION, DEPART, REACTION+5, REACTION+7, REACTION+9, ARRIVE,
                256, 259, LANDING, 274, 280, LAST)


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
