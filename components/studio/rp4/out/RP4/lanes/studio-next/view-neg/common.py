"""Frame keys, artifact paths and byte pins shared by the producer and gate."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STUDIO = ROOT.parent
SOURCE = STUDIO / "view-u1b"
VIEW = STUDIO / "view-u2" / "view.py"
SCENE = SOURCE / "take.blend"
VARIANTS = {
    "positive": None,
    "visor_rotated_toward_arm": "face_axis.visor_forward",
    "asymmetric_eye_centres": "face_axis.eye_mirror",
}
DELIVERY = (1, 29, 127, 145, 181, 240, 259)
FRAMES = (0, *DELIVERY)
SUBJECTS = ("visor", "eye-right", "eye-left", "dome", "face-region")
DIMENSIONS = (1920, 1080)


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_bytes(canonical(value))
    pending.replace(path)


def read_json(path):
    return json.loads(path.read_bytes())
