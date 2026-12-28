"""Inputs and paths shared by the layout replay tools."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAYOUT = ROOT / "layout-input"
OUTPUT = ROOT / os.environ.get("PERF_STAGE", "layout-replay")
if OUTPUT.parent != ROOT or OUTPUT.is_symlink() or OUTPUT.name in {"review", "evidence", ".runtime"}:
    raise RuntimeError("invalid_performance_output")
LAYOUT_PINS = {
    "MANIFEST.json": "0459ce42fd4720e053d9fb52d49459a7878cbcdd5b20ed5c9116b665ac3f9627",
    "LAYOUT.json": "a9d313bd96d1eca125cbda4b13d461979423f87d0f26d046ca44fa8cae73b7a6",
    "MOTION_CONTRACT.json": "3b7d0cc2fe23d12a79c72106742fdab1cbe4c2c32118bcb4031452e1b7e446b7",
    "layout_pkg.blend": "23c6960322ae457767dc19b24ee06c6dba69a71a5282383197a97506df73d997",
    "GATES.json": "a75e078004debe5637f0252d21db4ad6960f991a6cd53faaf7f380e01f72ae4e",
}

# The layout owner revised the sidecars for the production E2E-SET interface.
# Keep the earlier manifest that certifies the identical rehearsal Blender file.
LAYOUT_SIDECARS = {
    "LAYOUT.json": "9e6d6ca531f5a0c6412be5c79e2e23fcc854852185a292637308f935d5228070",
    "MOTION_CONTRACT.json": "c704c41473f21b02faf376ca543de0a4c74bef321c672f553f408b115b1a7abc",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def retained_review_receipt(review):
    if review == ROOT / "layout-replay" / "review":
        archived = review / "receipt-1668a1fc288bae8a.json"
        if archived.is_file():
            return archived
    return review / "receipt.json"


def layout_config():
    upstream = read(LAYOUT / "MANIFEST.json")
    if upstream["unit"] != "SN-C-LAYOUT" or not upstream["positive_pass"]:
        raise RuntimeError("independent_layout_gate_unverified")
    for name, sha in LAYOUT_PINS.items():
        path = LAYOUT / name
        if digest(path) != LAYOUT_SIDECARS.get(name, sha) or (name != "MANIFEST.json" and upstream["files"][name]["sha256"] != sha):
            raise RuntimeError(f"layout_pin_mismatch: {name}")
    layout, contract = read(LAYOUT / "LAYOUT.json"), read(LAYOUT / "MOTION_CONTRACT.json")
    rehearsal = contract["proxy_rehearsal"]
    cap = layout["set"]["cap_mechanism"]
    targets = rehearsal["targets"]
    if (rehearsal["scene"] != "layout_pkg.blend" or targets["cap_rest_face_centre_m"] != cap["rest_face_centre_m"]
            or targets["cap_axis"] != cap["axis"] or abs(targets["cap_travel_m"]*1000-cap["travel_mm"]) > 1e-8):
        raise RuntimeError("rehearsal_contract_geometry_mismatch")
    return layout, {**contract, "targets": targets}
