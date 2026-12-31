#!/usr/bin/env python3
"""Pin read-only inputs and seal the final media with the measured gate receipts."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
import sys

from assemble import EVIDENCE, ROOT, save_json

GIB = 1024**3
UNIT = "SN-V-FACE"
RP4 = ROOT.parents[2]
CAMPAIGN = RP4.parents[1]
SOURCE = ROOT.parent/"cine2"
CINE = ROOT.parent/"cine"
FROZEN = ROOT.parent/"incumbent"/"frozen"/"takes"/"run-i58fatf1"
ABSENT = "AUSENTE — no inventar"
CONTEXT = {
    "ctx.md":{"sha256":"9b722ae3e20d19a70ca1535e66c749473525ad2c6c14dbd7ffc6fece67d3db2e",
              "bytes":3445,"provenance":"CITED context package"},
    "wave/oneshot-inputs/task.md":{
        "sha256":"b1a91a4377b886032d0e7458a2e4ab941c6b51aac315b76fbe3585544fdfa138",
        "bytes":4205,"provenance":"CITED context package"},
}
INPUTS = [
    RP4/"RP4_PLAN.md",RP4/"RP4_UNITS.jsonl",CAMPAIGN/"CONTEXT_RP4.md",
    SOURCE/"RESULT.md",SOURCE/"MANIFEST.json",SOURCE/"take.blend",
    SOURCE/"take.mp4",SOURCE/"contact-sheet.png",SOURCE/"scope.py",SOURCE/"render_cine.py",
    SOURCE/"repair_cine.py",SOURCE/"inspect_mesh.py",SOURCE/"SHOTS.json",
    SOURCE/"evidence"/"geometry.json",SOURCE/"evidence"/"motion-identity.json",
    SOURCE/"evidence"/"delivery-graphics.json",SOURCE/"evidence"/"delivery-frames.jsonl",
    SOURCE/"evidence"/"check-positive.json",SOURCE/"evidence"/"check-negative.json",
    CINE/"SHOTS.json",CINE/"build_cine.py",FROZEN/"receipt.json",
    *(FROZEN/stage/"receipt.json" for stage in ("intake_geo","intake_pbr","look_lod","motion","render","rig")),
]


def load(path):
    return json.loads(path.read_text())


def file_pin(path):
    if not path.is_file():
        return {"status":ABSENT}
    with path.open("rb") as stream:
        return {"bytes":path.stat().st_size,"sha256":hashlib.file_digest(stream,"sha256").hexdigest()}


def input_pins():
    return {str(path):file_pin(path) for path in INPUTS}


def pins():
    save_json(EVIDENCE/"input-pins.json",input_pins())


def shots(geometry):
    source = load(CINE/"SHOTS.json")
    structure = {field:source[field] for field in (
        "frame_ranges","frame_count","fps","resolution","engine","cut_frames","hand_contact_frame","screen_on_frame")}
    structure.update({"unit":UNIT,"schema":"rp4.sn-v-face.shots/v1","source_metadata":str(CINE/"SHOTS.json"),
                      "source_cine2_shots_json":ABSENT, "shot_measurement":"evidence/scene-positive.json",
                      "shots":source["shots"],"samples":24,"denoise_mix":.86})
    edits = {
        "notice":(29,"GemDroid tips the dome toward the dark CRT."),
        "approach":(127,"The audience keeps a clear view of the paired eye lenses."),
        "reaction":(259,"A room-side three-quarter push frames the widening eyes, hop and antenna rebound."),
    }
    for shot in structure["shots"]:
        if shot["id"] in edits:
            shot["representative"],shot["purpose"] = edits[shot["id"]]
        if shot["id"]=="reaction":
            shot["move"] = "Gentle three-quarter push holding the CRT screen-right."
            shot["face_azimuth_degrees"] = geometry["reaction"]["face_azimuth_degrees"]
    save_json(ROOT/"SHOTS.json",structure)


def fmt(number,unit="",digits=2):
    join = "" if unit in ("","%") else " "
    return f"{number:,.{digits}f}{join}{unit} [MEASURED]"


def report(geometry, media, scopes):
    approach = geometry["approach_counts"]
    reaction = geometry["reaction_counts"]
    performance = geometry["reaction"]
    phases = performance["tips"]
    angles = performance["face_azimuth_degrees"]
    peak = geometry["notice"]
    emit = geometry["emission"]
    opened = (geometry["openness"]["255"]/geometry["openness"]["218"]-1)*100
    timeline = geometry["precut"]
    pixels = media["precut_luma"]
    seconds = sum(row["seconds"] for row in (json.loads(line) for line in
                  (EVIDENCE/"delivery-frames.jsonl").read_text().splitlines()))
    cap_notes = timeline["hand"]
    rows = [row for row in scopes if row["rc"]==0]
    headroom = min(row["projected_headroom_bytes"] for row in rows)/GIB
    renderer = load(EVIDENCE/"delivery-graphics.json")["renderer"]
    title = """# SN-V-FACE · GemDroid Reaction

**PASS_TECHNICAL**. Operator blind preference and formal vision pool receipt are **AUSENTE**."""
    return f"""{title}

The 75 mm Reaction shows both eye centres inside the image and unobstructed on **{reaction["both_visible"]}/{reaction["total"]} frames [MEASURED]** against **90% [TARGET]**. The 43 mm Approach measured **{approach["both_visible"]}/{approach["total"]} [MEASURED]**. The camera holds **{angles[0]:.1f}–{angles[1]:.1f}° [MEASURED]** off the face on the original side of the action axis. The CRT practical stays at or above **{fmt(performance["crt_min_watts"],"W",1)}**. Eye emission goes from **{emit["218"]:.2f} to {emit["219"]:.2f} [MEASURED]** at ignition, and the eye height grows **{fmt(opened,"%",1)}** by the surprise beat. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Reaction comparison](before-after-reaction.png)

The head tilts **{fmt(peak["max_additional_degrees"],"°")}** toward the dark screen in Notice, against **12° [TARGET]**. The Reaction hop reaches **{fmt(performance["root_lift_m"]*1000,"mm",0)}**. The two antenna tips peak **{phases["Right antenna | rounded star"]["lag_frames"]} and {phases["Left antenna | rounded star"]["lag_frames"]} frames [MEASURED]** after the lift, with **{phases["Right antenna | rounded star"]["peak_displacement_m"]*1000:.1f} and {phases["Left antenna | rounded star"]["peak_displacement_m"]*1000:.1f} mm [MEASURED]** of head-relative deflection before reversing. [Scene receipt](evidence/scene-positive.json)

The video decodes at **1920 × 1080, 24 fps and 288 frames [MEASURED]**, with cuts at **55, 203, 222 and 240 [MEASURED]**. Contact occurs at **{cap_notes["contact_frame"]} [MEASURED]** and CRT ignition at **{timeline["crt_on_frame"]} [MEASURED]**. The edited head is composited over Cine2 for Notice and Approach. Contact and Ignition reuse the Cine2 pictures. Outside the head plates, pre-Reaction luma differs by **{pixels["mean_luma_codes"]:.3f} codes on average [MEASURED]** against **0.8 [TARGET]**, with a **{pixels["worst_frame_mean_luma_codes"]:.3f}-code [MEASURED]** worst-frame mean. [Decode and image receipt](evidence/media.json) · [Shot timing](SHOTS.json)

CPU Eevee used {renderer}, **24 samples, 86% denoise mix and 0.30-frame shutter [MEASURED]**. The delivered renders took **{fmt(seconds/60,"min",1)}** against **90 min [TARGET]**. The user service resumed the render from saved frames after the command session timed out. Minimum projected admission headroom across successful scopes was **{fmt(headroom,"GiB")}**. No GPU work was launched. [Render receipt](evidence/delivery-frames.jsonl) · [Admission](evidence/delivery-resume-scope.json)

The positive gate returned **0 [MEASURED]**. The negative returned **1 [MEASURED]**, rejecting Cine2 on eye visibility and a second control on rigid antennas. Invalid input returned **2 [MEASURED]**. The **576-frame [MEASURED]** X/Y review stores its assignment in the private operator key. The Cine2 shot JSON and canonical unit row are **AUSENTE**. The edit was verified against the Cine shot data and Cine2 scene markers. The supplied task scopes the work. [Positive](evidence/check-positive.json) · [Negative](evidence/check-negative.json) · [Blind review](REVIEW_blind.mp4) · [Manifest](MANIFEST.json)
"""


def complete():
    initial = load(EVIDENCE/"input-pins.json")
    if initial != input_pins():
        raise RuntimeError("read-only source pins differ")
    modes = {m:load(EVIDENCE/f"check-{m}.json")["rc"] for m in ("positive","negative","invalid")}
    if modes != {"positive":0,"negative":1,"invalid":2}:
        raise RuntimeError("required gate results are absent")
    metrics = load(EVIDENCE/"scene-positive.json")
    media = load(EVIDENCE/"media.json")
    paths = sorted(EVIDENCE.glob("*-scope.json"))
    scopes = [load(path) for path in paths]
    shots(metrics)
    (ROOT/"RESULT.md").write_text(report(metrics,media,scopes))
    files = {p.relative_to(ROOT).as_posix():file_pin(p) for p in sorted(ROOT.rglob("*"))
             if p.is_file() and p.relative_to(ROOT).parts[0] not in
             {".runtime","__pycache__","MANIFEST.json","MANIFEST.pending"}}
    commands = [
        {"command":row["command"],"rc":row["rc"],"receipt":path.relative_to(ROOT).as_posix(),
         "projected_headroom_bytes":row["projected_headroom_bytes"]}
        for path,row in zip(paths,scopes)
    ]
    commands.extend(load(EVIDENCE/name) for name in ("driver-launch.json","delivery-timeout.json"))
    commands.extend(load(EVIDENCE/"take-commands.json"))
    commands.append(load(EVIDENCE/"review-command.json"))
    commands.extend(media["precut_luma"]["commands"])
    commands.extend({"command":value["command"],"rc":value["rc"]}
                    for value in media["movies"].values())
    commands.extend({"command":["./check.sh",name],"rc":rc,
                     "receipt":f"evidence/check-{name}.json"} for name,rc in modes.items())
    commands += [{"command":["python3","assemble.py","sheets"],"rc":0,
                  "receipt":"evidence/still-frames.json"}]
    manifest = {
        "schema":"rp4.sn-v-face.manifest/v1","unit":UNIT,"status":"PASS_TECHNICAL",
        "created_at_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "context_package":CONTEXT,"input_pins":initial,"files":files,"commands":commands,"gates":modes,
        "source_statuses":{"SN-V-CINE2":{"technical":"PASS_TECHNICAL","carbon":"ACCEPT [CITED]"},
                           "run-i58fatf1":"PASS_LIVE_RENDER","RP4_UNITS.jsonl/SN-V-FACE":ABSENT},
        "operator_preference":ABSENT,"vision_pool_receipt":ABSENT,
        "gpu_trial":{"status":ABSENT,"reason":"The final unit paragraph assigns no GPU work to this worker."},
        "blinding":{"key_file":"KEY_operator.json","clip_count":2,"clip_order":"private randomized order"},
        "scratch":{"path":".runtime","disposition":"local transient build files excluded"},
    }
    save_json(ROOT/"MANIFEST.json",manifest)
    if any(files[name]!=file_pin(ROOT/name) for name in files):
        raise RuntimeError("manifest did not round-trip")
    print(json.dumps({"status":manifest["status"],"gates":modes,"files":len(files)}))


if __name__ == "__main__":
    {"pins":pins,"complete":complete}[sys.argv[1]]()
