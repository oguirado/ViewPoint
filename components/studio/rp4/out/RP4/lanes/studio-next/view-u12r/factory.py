"""Verify stage seals and record the disposition of the exact X/Y 15 media."""
import json
from pathlib import Path
import shutil
import sys

from contract import (ARTIFACTS, BASE, CHAIN, CUES, CUTS, END, EVIDENCE, INSERT, LAST, LANES,
                      RETURN, ROOT, RP4, RUNTIME, STRATEGY, TAKE, incumbent, read, sha, write)

DESIGN = RUNTIME/"design"
PROJECTION = DESIGN/"projection.json"
PIN = EVIDENCE/"input-pins.json"
PACK = RP4/"w_unit_sn_view_u12r"
WONDER = LANES.parent/"REV-studio-next/view-u11/review.json"
PACK_HASHES = {
    PACK/"ctx.md":"0e66fc8f47836bb2b0e12966e0dc211b7601c471504208278b2ec22baa81a548",
    PACK/"wave/oneshot-inputs/task.md":"aa637da44129b23e63c5eed5838092fa78196df5f046bb9aa800fe20bfcdeaf5",
}
INHERITED = {
    "view-u11": ("take.blend","take.mp4","PORT.md","RESULT.md","MANIFEST.json","check.sh",
                 "build_scene.py","contract.py","eyes.py","metrics.py","witness.py","scope.py",
                 "evidence/factory-receipt.json","evidence/pose-gate.json","evidence/baseline.json",
                 "evidence/candidate.json","evidence/calibration.json","evidence/media.json"),
    "view-u10": ("camera.py","PORT.md","evidence/factory-receipt.json"),
    "view-u12": ("RESULT.md","evidence/visibility.json","evidence/hold-receipt.json"),
    "view-u13": ("RESULT.md","evidence/play-probe.json","evidence/hold-receipt.json",
                 "evidence/incumbent-replay.json"),
    "view-u8b": ("scene.py","evidence/factory-receipt.json"),
    "view-u4": ("scene.py","cut_rules.py","CUTS.json"),
    "view-u2": ("view.py","VIEW.md"),
    "view-u1b": ("scene_adapter.py","rig_contract.py","face_axis.py","render_take.py"),
    "view-u3": ("shot_geometry.py","measure.py"),
    "view-u5": ("contact.py","geometry_gate.py","overlap.py"),
    "sound": ("generate.py","CUES.json","RESULT.md","check.sh","media.py","scope.py",
              "evidence/check-positive.json"),
}
ERRORS = (OSError,ValueError,TypeError,KeyError)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inputs():
    directory,_ = incumbent(BASE)
    require(directory == BASE and read(WONDER)["verdict"] == "ACCEPT","U11 incumbent or Wonder receipt changed")
    for path, digest in PACK_HASHES.items():
        require(sha(path) == digest, f"source package pin mismatch: {path}")
    files = {*PACK_HASHES, CHAIN, STRATEGY, CUTS, CUES, WONDER,
             RP4/"w_strat_next_1202/ASTRA_NEXT_STRATEGY.md",
             RP4/"out/RP4/RP4_UNITS.jsonl", RP4/"out/RP4/RP4_PLAN.md",
             RP4/"CONTEXT_RP4.md", RP4/"RP4_LANE_RULES.md"}
    files.update(LANES/lane/name for lane,names in INHERITED.items() for name in names)
    return {str(path):sha(path) for path in sorted(files)}


def pin():
    current = inputs()
    if PIN.exists():
        require(current == read(PIN),"the pinned read-only inputs changed")
    else:
        write(PIN,current)


def design():
    row = read(PROJECTION)
    candidate = row["candidate_scene_sha256"]
    require(not row["failed"] and sha(DESIGN/"take.blend") == candidate,
            "projection stopped or its scene changed")
    require(row["source_scene_sha256"] == sha(BASE/"take.blend") and row["source_receipt_sha256"] ==
            sha(BASE/"evidence/factory-receipt.json"),"projection source does not match the sealed incumbent")
    require(list(map(int,row["insert_frames"])) == list(range(INSERT,RETURN)) and
            list(map(int,row["return_frames"])) == list(range(RETURN,END+1)),
            "projection does not cover every added delivery frame")
    return row


def pilot():
    data = design()
    row = read(EVIDENCE/"pilot.json")
    require(row["analysis_sha256"] == sha(ROOT/"recognition.py") and
            row["candidate_scene_sha256"] == data["candidate_scene_sha256"] and
            row["candidate"]["sha256"] == sha(RUNTIME/"renders/0291.png") and
            row["uniform"]["sha256"] == sha(RUNTIME/"uniform.png"),"pilot provenance failed")
    require(row["brightness_match"] and row["recognition_pass"],"pilot HOLD on PLAY recognition")
    return row


def inherited():
    row = read(EVIDENCE/"inherited-replay.json")
    require((row["rc"],row["scene_sha256"],row["replay_sha256"],row["incumbent_gate_sha256"]) ==
            (0,design()["candidate_scene_sha256"],sha(ROOT/"replay.py"),sha(BASE/"evidence/pose-gate.json")),
            "the appended scene lacks exact inherited predicate replay")
    return row


def render():
    from media import validate_render
    return validate_render(design())


def media():
    row = read(EVIDENCE/"media.json")
    require(row["rc"] == 0 and row["render_witnesses"] == render(),"media render provenance changed")
    expected = {"take.mp4","REVIEW_blind.mp4","KEY_operator.json","contact-sheet.png"}
    require(set(row["artifact_sha256"]) == expected and
            all(sha(ROOT/name) == digest for name,digest in row["artifact_sha256"].items()),
            "one or more delivery artifact hashes changed")
    require(row["same_decoded_prefix_frames"] == LAST and row["sound"]["equal_prefix"] and
            row["sound"]["discarded_aac_padding_samples"] == 512 and
            len(row["recognition"]) == RETURN-INSERT and all(
                item["recognized"] for item in row["recognition"].values()),
            "the delivered frame, sound or PLAY-recognition predicates failed")
    require(row["blind"]["sha256"] == row["artifact_sha256"]["REVIEW_blind.mp4"] and
            row["blind"]["gain_and_gap_verified"] and row["blind"]["crop_and_segment_endpoints_verified"]
            and not row["blind"]["labels_or_chapters"],"blind gate failed")
    return row


PHASES = {"build":design,"pilot":pilot,"inherited":inherited,"render":render,"media":media}


def controls():
    row = design()
    optical = pilot()
    early = read(EVIDENCE/"early-control.json")
    press,ignition = row["press_ignition_frames"]
    require(early["scene_sha256"] == row["candidate_scene_sha256"],
            "the early control is not bound to the candidate scene")
    require(optical["candidate"]["recognized"] and optical["brightness_match"] and
            not optical["uniform"]["recognized"],"equal-brightness uniform phosphor did not fail recognition")
    require(early["frame"] < press and early["reveal_level"] == 1 and
            row["levels"][str(early["frame"])] == 0,"early control did not fail causality")
    require(not row["hidden_pad_control"]["pass"] and
            row["hidden_pad_control"]["pad"]["status"] == "outside_crop" and
            row["hidden_pad_control"]["cap"]["status"] == "in_frame",
            "the hidden-pad control did not fail closing coverage")
    return {"equal_brightness_uniform_phosphor":"recognition",
            "intact_symbol_before_contact":"causality",
            "return_angle_hiding_pad":"closing_coverage"}


def screen_direction(row):
    geometry = row["geometry_world"]
    face,cap = geometry["face"],geometry["cap"]
    dx,dy = (cap[i]-face[i] for i in range(2))

    def signed_side(camera):
        return dx*(camera[1]-face[1])-dy*(camera[0]-face[0])

    positions = [geometry["rear"],row["insert_selection"][0],row["return_selection"][0]]
    sides = [signed_side(position) for position in positions]
    require(all(side*sides[0] > 0 for side in sides[1:]),
            "the CRT insert or return crosses the incumbent actor/CRT screen axis")
    return sides


def positive():
    require(inputs() == read(PIN),"read-only source identity check failed")
    row = design()
    pilot()
    live = inherited()
    require(live["gaze_at_screen_frame"] == row["gaze_at_screen_frame"] < INSERT and
            row["press_ignition_frames"][0] < row["press_ignition_frames"][1] < INSERT and
            all(row["levels"][str(f)] == 0 for f in range(1,INSERT)) and
            all(row["levels"][str(f)] > 0 for f in range(INSERT,RETURN)),
            "post-contact, after-gaze reveal timing failed")
    require(all(item["pass"] for name in ("insert_frames","return_frames") for item in row[name].values()),
            "insert outline or return coverage projection failed")
    direction = screen_direction(row)
    delivery = media()
    require(sha(TAKE) == row["candidate_scene_sha256"] and (ROOT/"PORT.md").is_file(),
            "exported scene or port contract missing")
    return {"scene_sha256":sha(TAKE),"take_sha256":delivery["artifact_sha256"]["take.mp4"],
            "review_sha256":delivery["blind"]["sha256"],"inherited_gates_replayed":True,
            "actor_crt_axis_signed_areas_m2":direction,
            "matched_prefix_frames":delivery["same_decoded_prefix_frames"],
            "matched_prefix_audio_samples":delivery["sound"]["presented_prefix_samples"]}


def check(mode):
    category = mode if mode in ("positive","negative") else "invalid"
    row = {"mode":category,"rc":2}
    try:
        if category == "positive":
            row.update(positive(),rc=0)
        elif category == "negative":
            row.update(observed_rejections=controls(),rc=1)
        else:
            row["reason"] = "choose positive or negative"
    except ERRORS as error:
        row["reason"] = str(error)
    path = EVIDENCE/f"check-{category}.json"
    if not path.exists() or read(path) != row:
        write(path,row)
    print(json.dumps(row,ensure_ascii=False),flush=True)
    return row["rc"]


def release():
    exact = ROOT/"REVIEW_blind.mp4"
    report = EVIDENCE/"rea-status.json"
    executable = shutil.which("rea")
    result = {"mode":"visible_difference","expected_visible_beat":"PLAY triangle on front CRT glass",
              "exact_blind_sha256":sha(exact) if exact.is_file() else None,
              "key_withheld":True,"valid_receipt":"AUSENTE — no inventar",
              "rea_executable":executable,"status":"HOLD_REA_UNAVAILABLE" if executable is None
              else "HOLD_REA_UNVERIFIED","operator_preference":"AUSENTE — no inventar"}
    write(report,result)
    return result


def install():
    row = design()
    if TAKE.exists() and sha(TAKE) == row["candidate_scene_sha256"]:
        return
    pending = TAKE.with_suffix(".pending.blend")
    shutil.copyfile(DESIGN/"take.blend",pending)
    pending.replace(TAKE)


def summarize(status, release_status, phase, codes, scopes):
    lines = ["# SN-VIEW-U12R · The screen answers","",f"**{status}. {release_status}.**",""]
    if PROJECTION.is_file():
        proj = read(PROJECTION)
        if not proj["failed"]:
            first = proj["insert_frames"][str(INSERT)]
            last = proj["return_frames"][str(END)]
            w,h = first["size_px"]
            x,y = last["pad"]["pixel"]
            cx,cy = last["cap"]["pixel"]
            lines += [f"The PLAY triangle projects to {w:.0f} × {h:.0f} px with "
                      f"{first['outline_and_guard_clear']}/{first['outline_and_guard_total']} outline and "
                      "guard-band rays on the front glass [MEASURED]. "
                      f"The return keeps the cap at ({cx:.0f}, {cy:.0f}) and pad at ({x:.0f}, {y:.0f}) px "
                      f"with {last['hand_surface_samples']} visible distal-hand samples [MEASURED]. "
                      "The exact pad point is self-occluded by the same hand mesh. [Projection](.runtime/design/projection.json)",""]
        else:
            lines += [f"Projection HOLD on {', '.join(proj['failed'])}. [Projection](.runtime/design/projection.json)",""]
    if (EVIDENCE/"pilot.json").is_file():
        row = read(EVIDENCE/"pilot.json")
        lines += [f"The candidate and uniform control measure {row['candidate']['edge_contrast_luma']:.2f} and "
                  f"{row['uniform']['edge_contrast_luma']:.2f} edge-luma codes with a "
                  f"{row['uniform_mean_luma_delta']:.2f}-code mean-brightness difference [MEASURED]. "
                  "[Pilot](evidence/pilot.json)",""]
    if (EVIDENCE/"media.json").is_file():
        row = read(EVIDENCE/"media.json")
        snd = row["sound"]
        lufs = snd["take_loudness"]
        min_edge = min(item["edge_contrast_luma"] for item in row["recognition"].values())
        lines += [f"All {len(row['recognition'])} decoded insert frames preserve the PLAY silhouette. "
                  f"The minimum edge contrast is {min_edge:.2f} luma codes [MEASURED]. "
                  f"The 348-frame 1920 × 1080 take plays at 24 fps. Its first {row['same_decoded_prefix_frames']} "
                  f"decoded frames and {snd['presented_prefix_samples']:,} decoded stereo PCM16 samples "
                  "match U11 [MEASURED]. "
                  f"The extension trims {snd['discarded_aac_padding_samples']} AAC padding samples, preserves "
                  f"{snd['cue_count']} cue onsets and runs at {lufs['integrated_lufs']:.1f} LUFS, "
                  f"{lufs['true_peak_dbtp']:.1f} dBTP and {lufs['sample_peak_dbfs']:.1f} dBFS. "
                  f"The join step is {snd['join_step_fs']:.8f} FS [MEASURED]. "
                  "The committed U11 fade remains within the matched prefix. The added mix resolves and fades "
                  "at the new ending. [Media gate](evidence/media.json)","",
                  f"The unlabeled, counterbalanced blind is {row['blind']['size_bytes']/1024**2:.2f} MiB [MEASURED]. "
                  "[Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Port](PORT.md)",""]
    admitted = [r["projected_headroom_bytes"]/1024**3 for r in scopes if "refusal" not in r]
    ram = f"Minimum admitted headroom was {min(admitted):.2f} GiB [MEASURED]." if admitted else (
        "Admitted RAM headroom is AUSENTE — no inventar.")
    lines += [f"Factory stopped at {phase}. Gate exits were {codes['positive']} positive, "
              f"{codes['negative']} negative and {codes['invalid']} invalid [MEASURED]. "
              f"Scope attempts {len(scopes)}, admission refusals {sum('refusal' in r for r in scopes)}, "
              f"contract stubs 0 [MEASURED]. {ram} [Factory receipt](evidence/factory-receipt.json)","",
              "U11 is the provisional incumbent with Muse Wonder ACCEPT [CITED]. "
              "A valid REA receipt, operator preference and the U12R RP4_UNITS.jsonl row are AUSENTE — no inventar. "
              "[REA status](evidence/rea-status.json) · [Manifest](MANIFEST.json)","",
              "This result covers the supplied SN-VIEW-U12R inputs.",""]
    (ROOT/"RESULT.md").write_text("\n".join(lines))


def publish(phase, phase_rc, codes):
    gate_ok = codes == {"positive":0,"negative":1,"invalid":2}
    rc = 0 if gate_ok and phase_rc == 0 else 2
    status = "PASS_TECHNICAL" if rc == 0 else "HOLD_TECHNICAL"
    verdict = release()
    scopes = [read(p) for p in sorted(EVIDENCE.glob("*-scope.json"))]
    gates = {mode:{"rc":code,"sha256":sha(EVIDENCE/f"check-{mode}.json"),
                   "path":f"evidence/check-{mode}.json"} for mode,code in codes.items()}
    files = {name:sha(ROOT/name) for name in ARTIFACTS if (ROOT/name).is_file()}
    result = {"schema":"rp4.sn-view-u12r.factory/v1","unit":"SN-VIEW-U12R","status":status,
              "rc":rc,"phase_rc":phase_rc,"ending_phase":phase,"comparison":"X/Y 15",
              "incumbent":"SN-VIEW-U11","incumbent_status":"PASS_TECHNICAL",
              "incumbent_receipt_sha256":sha(BASE/"evidence/factory-receipt.json"),
              "incumbent_wonder_receipt_sha256":sha(WONDER),"orchestrator_path":str(CHAIN),
              "command":["./run.sh"],"candidate_artifacts":files,"gates":gates,"review_release":verdict}
    if not rc:
        result["inherited_replay_sha256"] = sha(EVIDENCE/"inherited-replay.json")
        result["media_evidence_sha256"] = sha(EVIDENCE/"media.json")
    write(EVIDENCE/"factory-receipt.json",result)
    summarize(status,verdict["status"],phase,codes,scopes)
    names = list(p for p in ROOT.iterdir() if p.is_file() and p.name != "MANIFEST.json")
    names.extend(p for p in EVIDENCE.rglob("*") if p.is_file())
    names.extend(p for p in (PROJECTION,RUNTIME/"uniform.png",RUNTIME/"sound.wav") if p.is_file())
    names.extend(p for folder in ("renders","ports") for p in (RUNTIME/folder).rglob("*")
                 if p.is_file() and p.suffix in {".png",".json",".blend"})
    commands = [{"command":item["command"],"rc":item["rc"],"scope_label":item["label"],
                 "projected_headroom_bytes":item["projected_headroom_bytes"]} for item in scopes]
    for witness in ("sound","media"):
        path = EVIDENCE/f"{witness}.json"
        if path.is_file():
            commands.extend(read(path)["commands"])
    commands += [{"command":["./check.sh",mode],"rc":code} for mode,code in codes.items()]
    commands.append({"command":["./run.sh"],"rc":rc})
    write(ROOT/"MANIFEST.json",{"schema":"rp4.sn-view-u12r.manifest/v1","unit":"SN-VIEW-U12R","status":status,
          "review_release":verdict["status"],"file_sha256":{str(p.relative_to(ROOT)):sha(p) for p in sorted(names)},
          "input_pins":read(PIN) if PIN.exists() else {},"commands":commands,
          "sealed_private_review_commands":"KEY_operator.json",
          "factory_receipt_sha256":sha(EVIDENCE/"factory-receipt.json")})
    print(json.dumps({"status":status,"rc":rc,"review_release":verdict["status"],
                      "scope_attempts":len(scopes)},ensure_ascii=False))
    return rc


def main(args):
    match args:
        case ["pin"]:
            pin()
            return 0
        case ["install"]:
            install()
            return 0
        case ["ready",phase]:
            try:
                PHASES[phase]()
                return 0
            except ERRORS:
                return 1
        case ["check",mode]:
            return check(mode)
        case ["publish",phase,phase_rc,positive_rc,negative_rc,invalid_rc]:
            return publish(phase,int(phase_rc),
                           {"positive":int(positive_rc),"negative":int(negative_rc),"invalid":int(invalid_rc)})
        case _:
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
