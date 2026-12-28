"""Pinned inputs, edit bounds, and atomic evidence for SN-VIEW-U6."""
import hashlib
import json
from math import dist
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
U5 = LANES / "view-u5"
U4 = LANES / "view-u4"
U3 = LANES / "view-u3"
U2 = LANES / "view-u2"
U1B = LANES / "view-u1b"
STOP = LANES / "performance" / "stop"
SOUND = LANES / "sound"
ASSETS = RP4 / "assets_dl" / "quaternius-ual"
ARCHIVE = ASSETS / "UAL_Standard.zip"
STRATEGY = RP4 / "w_strat_next_1201" / "ASTRA_NEXT_STRATEGY.md"
RUNTIME = ROOT / ".runtime"
EVIDENCE = ROOT / "evidence"
GLB = RUNTIME / "assets" / "Universal Animation Library[Standard]" / "Unreal-Godot" / "UAL1_Standard.glb"
BASE = U5 / "take.blend"
TAKE = ROOT / "take.blend"
START, END = 57, 144
FPS, WIDTH, HEIGHT = 24, 1920, 1080
WINDOWS = ((66, "right"), (86, "left"), (106, "right"), (126, "left"))
BEATS = tuple(frame + 10 for frame, _ in WINDOWS)
APPROACH = (55, 202)
SOURCE_ACTION = "Walk_Loop"
EDIT_FRAMES = range(START + 1, END)
FILES = ("take.blend", "take.mp4", "contact-sheet.png", "BONEMAP.json", "REVIEW_blind.mp4",
         "KEY_operator.json")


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
        U5: ("RESULT.md", "MANIFEST.json", "LAYERS.json", "scene.py", "run.sh", "take.blend", "take.mp4",
             "geometry_gate.py", "contact.py", "overlap.py", "inputs.py", "audit.py", "scope.py", "evidence/reference.json",
             "evidence/check-positive.json", "evidence/check-negative.json", "evidence/continuity.json",
             "evidence/picture-sources.json"),
        U4: ("CUTS.json", "cut_rules.py", "scene.py", "MANIFEST.json"),
        U3: ("shot_geometry.py", "measure.py", "verify.py", "take.blend", "evidence/check-positive.json"),
        U2: ("view.py", "VIEW.md"),
        U1B: ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
        SOUND: ("CUES.json", "evidence/sole-trace.json"),
        STOP: ("take.blend", "evidence/stop_hit.json", "evidence/technical.json",
               "evidence/BINDING.sha256", "evidence/check-positive.json"),
        ASSETS: ("UAL_Standard.zip", "PROVENANCE.txt"),
        STRATEGY.parent: (STRATEGY.name,),
        RP4 / "out" / "RP4": ("RP4_UNITS.jsonl", "RP4_PLAN.md"),
        RP4: ("CONTEXT_RP4.md", "tools/unit_chain2.sh"),
    }
    return {str(root / name): sha(root / name) for root, names in sources.items() for name in names}


def verify_inherited():
    manifest = read(U5 / "MANIFEST.json")
    if manifest["status"] != "PASS_TECHNICAL":
        raise ValueError("the provisional U5 incumbent lacks its technical pass")
    for path in (BASE, U5 / "take.mp4", U5 / "scene.py", U5 / "run.sh", U5 / "LAYERS.json",
                 U5 / "evidence" / "reference.json"):
        if sha(path) != manifest["files"][str(path.relative_to(U5))]:
            raise ValueError(f"U5 input digest changed: {path}")
    if sha(ARCHIVE) not in (ASSETS / "PROVENANCE.txt").read_text():
        raise ValueError("UAL digest differs from its CC0 provenance receipt")
    cut = read(U4 / "CUTS.json")
    if sha(U4 / "CUTS.json") != read(U4 / "MANIFEST.json")["files"]["CUTS.json"]:
        raise ValueError("U4 cut contract digest changed")
    if read(U5 / "LAYERS.json")["protected_events"] != {
            "contact": 215, "crt_ignition": 219, "last_planted_frame": 228}:
        raise ValueError("protected events do not match U5")
    return cut


def foley_contract():
    cues_path, sole_path = SOUND / "CUES.json", SOUND / "evidence" / "sole-trace.json"
    sound = read(cues_path)
    trace = read(sole_path)["frames"]
    contacts = sound["foot_contacts"]
    expected = ((46, "left"), *WINDOWS, (146, "right"), (172, "left"))
    if ([row["frame"] for row in trace] != list(range(1, 289))
            or tuple((row["frame"], row["foot"]) for row in contacts) != expected
            or sound["fps"] != FPS or sound["sample_rate"] % FPS):
        raise ValueError("the locked Foley frame clock is inconsistent")
    phase = []
    previous = {}
    for cue in contacts:
        side, frame = cue["foot"], cue["frame"]
        before, touch = (trace[f-1][side] for f in (frame-1, frame))
        sample = (frame-1) * (sound["sample_rate"]//FPS)
        hits = [row for row in sound["cues"] if row["stem"] == "foley"
                and row["sample"] == sample and side in row["description"].casefold()]
        if (len(hits) != 1 or before["sole_z_m"] != cue["previous_sole_z_m"]
                or touch["sole_z_m"] != cue["sole_z_m"] or before["sole_z_m"] <= .0005
                or abs(touch["sole_z_m"]) > .0005):
            raise ValueError(f"{side}: Foley touchdown does not match the recorded sole at frame {frame}")
        position = touch["xy_m"]
        phase.append({"side": side, "frame": frame, "sample": sample,
                      "swing_lift_frame": cue["swing_start"], "route_contact_xy_m": position,
                      "distance_from_prior_same_side_contact_m":
                          dist(previous[side], position) if side in previous else "AUSENTE"})
        previous[side] = position
    return {"schema": "rp4.sn-view-u6.foley-fit/v1", "rc": 0, "source_cues_sha256": sha(cues_path),
            "source_sole_trace_sha256": sha(sole_path), "locked_foley": phase,
            "repeat_stride_boundaries": [START, END], "protected_final_plant_frame": expected[-1][0]}
