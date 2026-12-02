"""Identity, delivery timing, and atomic evidence for SN-VIEW-U12R."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
BASE = LANES / "view-u11"
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
CUTS = LANES / "view-u4/CUTS.json"
CUES = LANES / "sound/CUES.json"
STRATEGY = RP4 / "w_strat_next_1202b/ASTRA_NEXT_STRATEGY.md"
CHAIN = RP4 / "tools/unit_chain2.sh"
TAKE = ROOT / "take.blend"
LAST, INSERT, RETURN, END = 288, 289, 313, 348
WIDTH, HEIGHT, FPS, RATE = 1920, 1080, 24, 48000
SPF = RATE // FPS
SCREEN = "CRT Screen"
INSERT_NAME = "CINE F · Screen answer"
RETURN_NAME = "CINE G · Return to PLAY"
# Sheet coordinates on the front plane. A right-facing, filled PLAY triangle.
TRIANGLE = ((.25, .24), (.25, .76), (.76, .50))
ARTIFACTS = ("take.blend", "take.mp4", "contact-sheet.png", "REVIEW_blind.mp4",
             "KEY_operator.json", "PORT.md")


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def incumbent(path):
    directory = Path(path).resolve()
    receipt = directory / "evidence/factory-receipt.json"
    data = read(receipt)
    if (data["status"], data["rc"]) != ("PASS_TECHNICAL", 0):
        raise ValueError(f"{directory.name} has no passing technical receipt")
    for artifact in ("take.blend", "take.mp4"):
        if sha(directory / artifact) != data["candidate_artifacts"][artifact]:
            raise ValueError(f"incumbent {artifact} does not match its receipt")
    return directory, sha(receipt)


def cues():
    data = read(CUES)
    press, = (r["frame"] for r in data["cues"] if "PLAY microswitch" in r["description"])
    ignition, = (r["picture_event_frame"] for r in data["cues"] if "picture_event_frame" in r)
    return data, press, ignition
