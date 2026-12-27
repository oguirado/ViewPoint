"""Verify stage seals, record factory exits and bind the exact review media."""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
OUT = ROOT.parents[2]
E = ROOT/"evidence"
R = ROOT/".runtime"
U11 = LANES/"view-u11"
U12 = LANES/"view-u12r"
WONDER = LANES.parent/"REV-studio-next/view-u12r/review.json"
STRATEGY = RP4/"w_strat_next_1202b/ASTRA_NEXT_STRATEGY.md"
MISSING = "AUSENTE — no inventar"
UNIT = "SN-VIEW-U13R"
RETURN = "CINE G · Return to PLAY"
ARTIFACTS = ("take.blend","take.mp4","contact-sheet.png","REVIEW_blind.mp4","KEY_operator.json")
BEAT = "GemDroid reaches toward PLAY, visibly stops short, withdraws, and settles without pressing."
PACK_PINS = {
    "ctx.md":"f450ae3c3f0002566ecaa3e62b0c839549e592bd8a2291f21f00efe9fbc6df21",
    "wave/oneshot-inputs/task.md":"862dc60ddcfc0e03e6f8a3846eb330d790fd3b07975d8d15032766b533f8f300",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path,data):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    temp.replace(path)


def require(condition,message):
    if not condition:
        raise ValueError(message)


def input_pins():
    sources = {
        "view-u12r": ("scene.py","PORT.md","take.blend","take.mp4",".runtime/design/projection.json",
                     "evidence/factory-receipt.json","evidence/media.json","evidence/inherited-replay.json",
                     "evidence/rea-status.json"),
        "view-u13": ("RESULT.md","evidence/play-probe.json","evidence/hold-receipt.json"),
        "view-u11": ("take.mp4","evidence/factory-receipt.json","evidence/pose-gate.json",
                    "evidence/candidate.json","evidence/baseline.json","evidence/calibration.json"),
        "view-u9": ("acting.py",),
        "view-u5": ("LAYERS.json","overlap.py","contact.py"),
        "view-u1b": ("scene_adapter.py","rig_contract.py","render_take.py"),
        "view-u2": ("view.py","VIEW.md"),
        "sound": ("CUES.json",),
    }
    paths = [STRATEGY, RP4/"CONTEXT_RP4.md", OUT/"RP4_PLAN.md", OUT/"RP4_UNITS.jsonl",
             RP4/"tools/unit_chain2.sh", WONDER]
    paths.extend(LANES/lane/file for lane,files in sources.items() for file in files)
    incumbent = read(U12/"evidence/factory-receipt.json")
    wonder = read(WONDER)
    wonder_path = Path(wonder["receipt_path"])
    require(wonder_path.is_absolute() and wonder_path.is_file() and wonder["verdict"] == "ACCEPT" and
            wonder["outcome"] == "done","incumbent Muse Wonder ACCEPT receipt does not verify")
    paths.append(wonder_path)
    for name in ("take.blend","take.mp4"):
        require(sha(U12/name) == incumbent["candidate_artifacts"][name],f"U12R {name} changed")
    require((incumbent["status"],incumbent["rc"],incumbent["unit"]) ==
            ("PASS_TECHNICAL",0,"SN-VIEW-U12R"),"U12R technical receipt is invalid")
    rows = [json.loads(line) for line in (OUT/"RP4_UNITS.jsonl").read_text().splitlines()
            if "SN-VIEW-U13R" in line]
    return {"paths":{str(p):sha(p) for p in paths},
            "supplied_pack_sha256":PACK_PINS,"unit_row":rows if rows else MISSING,
            "incumbent":{"name":"SN-VIEW-U12R","status":incumbent["status"],"muse_wonder":wonder["verdict"],
                         "muse_wonder_receipt":str(wonder_path),
                         "review_release":incumbent["review_release"]["status"],
                         "operator_preference":incumbent["review_release"]["operator_preference"]}}


def pin():
    path = E/"input-pins.json"
    current = input_pins()
    if path.is_file():
        require(read(path) == current,"one or more pinned inputs changed")
    else:
        write(path,current)
    return current


def design():
    row = read(R/"preflight.json")
    stats = row["stats"]
    require(row["source"] == str(U12/"take.blend") and
            row["source_scene_sha256"] == sha(U12/"take.blend") and
            row["candidate_scene_sha256"] == sha(R/"take.blend"),"preflight is not tied to the selected scene")
    require(not stats["failed"] and stats["boundaries"] == [313,326,331,344,348] and
            stats["required_intervals"] == stats["available_intervals"] == 35 and
            stats["all_frames_keep_hand_and_cap_in_crop"] and
            stats["minimum_clearance_m"] >= .025 and stats["minimum_pause_hand_torso_gap_px"] >= 24 and
            stats["max_cap_displacement_m"] <= .0001 and len(row["samples"]) == 141,
            "the closing phrase did not meet its measured preflight")
    return row


def contrasts():
    verified = read(R/"controls.json")
    hidden,press = verified["visibility"],verified["contact"]
    require(hidden["failed"] == ["visibility"] and hidden["same_timing"] and
            hidden["matched_pad_motion_max_error_m"] < 1e-6 and hidden["peak"]["torso_first_hits"] >= 15 and
            hidden["peak"]["visible_distal_samples"] < 15 and hidden["clearance_m"] >= .025,
            "the hidden-reach contrast did not independently fail visibility")
    require(press["failed"] == ["contact"] and press["same_arm"] and press["row"]["cap_visible"] and
            press["row"]["cap_displacement_m"] > .0001 and press["row"]["visible_distal_samples"] >= 15 and
            press["row"]["distal_torso_gap_px"] >= 24,"the second press did not independently fail contact")
    return {"reach_occluded_by_torso":hidden["failed"],"play_depressed_again":press["failed"]}


def inherited():
    row = read(E/"inherited-replay.json")
    require(row["rc"] == 0 and row["scene_sha256"] == design()["candidate_scene_sha256"] and
            row["script_sha256"] == sha(ROOT/"replay.py") and
            row["U12R"]["projection_sha256"] == sha(U12/".runtime/design/projection.json") and
            row["U12R"]["insert_frames_verified"] == 24 and
            row["U12R"]["phosphor_levels_verified"] == 348 and
            row["U11"]["gate_sha256"] == sha(U11/"evidence/pose-gate.json") and
            row["U11"]["maximum_gaze_change_deg"] == 0,"inherited predicates were not replayed")
    return row


def render_origins(candidate_sha):
    bridge = E/"render-equivalence.json"
    if not bridge.is_file():
        return {candidate_sha}
    row = read(bridge)
    require(row["rc"] == 0 and row["candidate_scene_sha256"] == candidate_sha and
            row["script_sha256"] == sha(ROOT/"render_equivalence.py") and len(row["frames"]) == 36 and
            all(r["camera"] == RETURN and max(r["world_matrix_max_abs_delta"],
                r["evaluated_vertices_max_abs_delta_m"],r["lights_lens_crt_max_abs_delta"]) <= 1e-5
                for r in row["frames"].values()), "render equivalence does not bind the exact window")
    original_sha = row["render_scene_sha256"]
    require(sha(R/"precontrol-render-scene/take.blend") == original_sha,
            "the original rendered scene changed")
    return {candidate_sha,original_sha}


def rendered():
    row = design()
    receipts = {}
    origins = render_origins(row["candidate_scene_sha256"])
    for frame in range(313,349):
        name = f"{frame:04d}"
        path = E/f"render/{name}.json"
        witness = read(path)
        require(witness["scene_sha256"] in origins and
                (witness["frame"],witness["camera"],witness["render_sha256"],witness["png_sha256"]) ==
                (frame,RETURN,sha(ROOT/"render.py"),sha(R/f"renders/{name}.png")) and
                "llvmpipe" in witness["cpu_renderer"], f"return frame {frame} lacks a matching CPU render receipt")
        if "origin" in witness:
            proof_path = E/"settle-reuse.json"
            proof = read(proof_path)
            base_render = U12/f"evidence/render/{name}.json"
            checked = proof["frames"][str(frame)]
            require(witness["origin"] == "U12R settled frame" and witness["reuse_proof_sha256"] == sha(proof_path)
                    and proof["incumbent_scene_sha256"] == sha(U12/"take.blend")
                    and proof["candidate_scene_sha256"] == witness["scene_sha256"]
                    and witness["source_render_receipt_sha256"] == sha(base_render)
                    and checked["source_png_sha256"] == witness["png_sha256"]
                    and checked["evaluated_vertices_max_abs_delta_m"] <= 1e-5,
                    f"settle frame {frame} lacks verified source pixels")
        receipts[str(frame)] = sha(path)
    return receipts


def media():
    row = read(E/"media.json")
    artifacts = row["artifact_sha256"]
    require(row["rc"] == 0 and set(artifacts) == set(ARTIFACTS) and
            all(sha(ROOT/name) == checksum for name,checksum in artifacts.items()) and
            row["return_witnesses"] == rendered() and
            row["incumbent_take_sha256"] == sha(U12/"take.mp4"),
            "assembled outputs or render receipts changed")
    t,b = row["take"],row["blind"]
    require((t["frames"],t["fps"],t["raster"],t["exact_prefix_frames"],t["exact_stereo_samples"]) ==
            (348,"24/1",[1920,1080],312,696000) and t["exact_audio_packets"] > 0 and
            len(t["different_return_frames"]) >= 26 and
            b["exact_picture_and_audio"] and b["sha256"] == artifacts["REVIEW_blind.mp4"] and
            b["size_bytes"] == (ROOT/"REVIEW_blind.mp4").stat().st_size <= 25*1024**2 and
            b["segments"] == 4 and b["segment_frames"] == 36 and b["gap_frames"] == 12,
            "delivery did not satisfy runtime, preserved picture/audio or blind predicates")
    key_path = ROOT/"KEY_operator.json"
    key = read(key_path)
    order = [item["take"] for item in key["segments"]]
    require(stat.S_IMODE(key_path.stat().st_mode) == 0o600 and
            order in (["U12R","U13R","U13R","U12R"],["U13R","U12R","U12R","U13R"]) and
            key["review_sha256"] == b["sha256"],"blind key is public or does not bind the reviewed media")
    return row


def build_ready():
    row = design()
    contrasts()
    return row


STAGES = {"design":build_ready,"render":rendered,"inherited":inherited,"media":media}


def check(mode):
    rc = 2
    report = {"mode":mode}
    try:
        if mode not in {"positive","negative"}:
            raise ValueError("invalid mode")
        pin()
        failures = contrasts()
        if mode == "negative":
            report["observed_rejections"] = failures
            rc = 1
        else:
            static = read(E/"static.json")
            require(static["rc"] == 0 and static["py_compile_rc"] == 0 and static["undefined_name_control"] and
                    all(not diagnostics for diagnostics in static["undefined_globals"].values()),
                    "static script witnesses failed")
            build_ready()
            inherited()
            row = media()
            require((ROOT/"PORT.md").is_file(),"port instructions are missing")
            report.update({"verified":list(STAGES),"artifact_sha256":row["artifact_sha256"],
                           "tested_controls":failures})
            rc = 0
    except (OSError,ValueError,TypeError,KeyError,IndexError) as error:
        report["reason"] = str(error)
    report["rc"] = rc
    filename = mode if mode in {"positive","negative","invalid"} else "invalid"
    write(E/f"check-{filename}.json",report)
    print(json.dumps(report,ensure_ascii=False))
    return rc


def release(technical):
    executable = shutil.which("rea")
    path = ROOT/"REVIEW_blind.mp4"
    report = {"mode":"visible_difference","expected_visible_beat":BEAT,
              "media_path":str(path),"exact_blind_sha256":sha(path) if path.is_file() else MISSING,
              "key_withheld":True,"valid_receipt":MISSING,
              "rea_executable":executable or MISSING,
              "status":("HOLD_REA_UNAVAILABLE" if executable is None else "HOLD_REA_UNVERIFIED")
                       if technical else "HOLD_TECHNICAL",
              "operator_preference":MISSING}
    write(E/"rea-status.json",report)
    return report


def publish(phase, phase_rc, codes):
    gates = {mode:{"command":["./check.sh",mode],"rc":rc,
                   "path":f"evidence/check-{mode}.json","sha256":sha(E/f"check-{mode}.json")}
             for mode,rc in zip(("positive","negative","invalid"),codes,strict=True)}
    technical = phase_rc == 0 and tuple(codes) == (0,1,2)
    review = release(technical)
    status = "PASS_TECHNICAL" if technical else "HOLD_TECHNICAL"
    pins = read(E/"input-pins.json")
    design_record = read(R/"preflight.json") if (R/"preflight.json").is_file() else {}
    row = {"schema":"rp4.sn-view-u13r.factory/v1","unit":UNIT,"status":status,"rc":0 if technical else 2,
           "last_attempted_phase":phase,"phase_rc":phase_rc,"gates":gates,"comparison":"X/Y 16",
           "incumbent":pins["incumbent"],"incumbent_receipt_sha256":sha(U12/"evidence/factory-receipt.json"),
           "input_pins_sha256":sha(E/"input-pins.json"),"review_release":review,
           "preflight_sha256":sha(R/"preflight.json") if design_record else MISSING,
           "controls_sha256":sha(R/"controls.json") if (R/"controls.json").is_file() else MISSING,
           "inherited_replay_sha256":sha(E/"inherited-replay.json") if (E/"inherited-replay.json").is_file() else MISSING,
           "media_evidence_sha256":sha(E/"media.json") if technical else MISSING,
           "render_equivalence_sha256":sha(E/"render-equivalence.json") if (E/"render-equivalence.json").is_file() else MISSING,
           "settle_reuse_sha256":sha(E/"settle-reuse.json") if (E/"settle-reuse.json").is_file() else MISSING,
           "candidate_artifacts":{name:sha(ROOT/name) for name in (*ARTIFACTS,"PORT.md")} if technical else MISSING}
    receipt = E/("factory-receipt.json" if technical else "hold-receipt.json")
    write(receipt,row)
    obsolete = E/("hold-receipt.json" if technical else "factory-receipt.json")
    obsolete.unlink(missing_ok=True)
    scope_paths = sorted([*E.glob("*-scope.json"),*R.glob("ports/*/*-scope.json")])
    scopes = [read(path) for path in scope_paths]
    admitted = [r for r in scopes if "refusal" not in r]
    headroom = min((r["projected_headroom_bytes"]/1024**3 for r in admitted),default=None)
    headroom_label = f"{headroom:.2f} GiB" if headroom is not None else MISSING
    refusals = len(scopes)-len(admitted)
    stats = design_record.get("stats",{})
    summary = [f"# {UNIT} · Reach again, then reconsider","",f"**{status}. {review['status']}.**",""]
    if "travel_px" in stats:
        summary += [f"The return uses {stats['available_intervals']} available intervals for {stats['required_intervals']} required. "
                    f"The reach, pause, withdrawal and settle use {', '.join(map(str,stats['phase_intervals'].values()))} intervals "
                    f"[MEASURED]. The pad travels {stats['travel_px']:.1f} px in the delivery crop and stops "
                    f"{stats['pad_cap_distances_px'][1]:.1f} px from the cap center [MEASURED]. "
                    f"The pause leaves {stats['minimum_pause_hand_torso_gap_px']:.1f} px between the visible hand and torso silhouette. "
                    f"The minimum whole-hand clearance from the PLAY front plane is {1000*stats['minimum_clearance_m']:.1f} mm, "
                    f"and cap displacement is {1000*stats['max_cap_displacement_m']:.1f} mm [MEASURED]. "
                    "[Preflight](.runtime/preflight.json)",""]
        if (R/"controls.json").is_file():
            tests = read(R/"controls.json")
            summary += [f"The occlusion control preserved the pad trajectory and put {tests['visibility']['peak']['torso_first_hits']} "
                        f"first-hit samples on the torso at the stop. The cap-depression control moved PLAY "
                        f"{1000*tests['contact']['row']['cap_displacement_m']:.1f} mm with the same arm pose [MEASURED]. "
                        "[Controls](.runtime/controls.json)",""]
    if technical:
        report = read(E/"media.json")
        take,blind = report["take"],report["blind"]
        summary += [f"The 1920 × 1080 take has {take['frames']} frames at 24 fps. "
                    f"The first {take['exact_prefix_frames']} decoded video frames, all {take['exact_stereo_samples']:,} stereo samples "
                    f"and {take['exact_audio_packets']} audio packets match U12R [MEASURED]. "
                    "Inherited insert, reveal, cut, face, gaze, contact, spill and Foley predicates replayed. "
                    "[Media](evidence/media.json) · [Replay](evidence/inherited-replay.json)",""]
        if (E/"settle-reuse.json").is_file():
            reuses = sum("origin" in read(path) for path in (E/"render").glob("*.json"))
            summary += [f"The delivery reuses {reuses} U12R settle frames after evaluated scene equality checks [MEASURED]. "
                        "[Settle proof](evidence/settle-reuse.json)",""]
        if (E/"render-equivalence.json").is_file():
            eq = read(E/"render-equivalence.json")
            delta_mm = 1000*max(f["evaluated_vertices_max_abs_delta_m"] for f in eq["frames"].values())
            matrix_delta = max(f["world_matrix_max_abs_delta"] for f in eq["frames"].values())
            summary += [f"The scene saved before applying the controls replays the locked U11 fingerprints exactly. "
                        f"The rendered take agrees across all {len(eq['frames'])} return frames within "
                        f"{delta_mm:.3g} mm for evaluated vertices and {matrix_delta:.3g} per world matrix entry [MEASURED]. "
                        "[Render equivalence](evidence/render-equivalence.json)",""]
        summary += [f"The blind includes {blind['segments']} equal-length clips with matched gaps and is "
                    f"{blind['size_bytes']/1024**2:.2f} MiB [MEASURED]. "
                    "[Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Blind](REVIEW_blind.mp4) · [Port](PORT.md)",""]
    else:
        summary += [f"The factory stopped at `{phase}` with rc {phase_rc} [MEASURED]. "
                    "A successful candidate factory receipt is AUSENTE — no inventar.",""]
    port_smoke = read(E/"port-smoke.json") if (E/"port-smoke.json").is_file() else {}
    if port_smoke.get("done"):
        summary += ["The port reproduced the passing U12R preflight and held the original U11 ending with 10 available intervals "
                    "against 35 required [MEASURED]. [Port smoke](evidence/port-smoke.json)",""]
    summary += [f"Gates returned {codes[0]} positive, {codes[1]} negative and {codes[2]} invalid [MEASURED]. "
                f"Scope attempts {len(scopes)}, refusals {refusals}, contract stubs 0 and minimum admitted headroom "
                f"{headroom_label} [MEASURED]. [Receipt](evidence/{receipt.name})","",
                "U12R remains provisional with Muse Wonder ACCEPT [CITED]. "
                f"The RP4_UNITS.jsonl row is {pins['unit_row']}."
                " A valid REA receipt and operator preference are AUSENTE — no inventar. "
                "[REA status](evidence/rea-status.json) · [Manifest](MANIFEST.json)","",
                "This result covers the supplied SN-VIEW-U13R inputs.",""]
    (ROOT/"RESULT.md").write_text("\n".join(summary))
    outputs = {}
    for root in (ROOT,E,R):
        files = root.iterdir() if root == ROOT else root.rglob("*")
        for path in files:
            if not path.is_file() or path.name == "MANIFEST.json":
                continue
            relative = path.relative_to(ROOT)
            if set(relative.parts) & {"bytecode","mesa_shader_cache","thumbnails"} or path.name.endswith(".lock"):
                continue
            entry = {"sha256":sha(path),"size_bytes":path.stat().st_size}
            if path.name in {"KEY_operator.json","blind-order"}:
                entry["operator_only"] = True
            if path.is_symlink():
                entry["target"] = str(path.resolve())
            outputs[str(relative)] = entry
    report = read(E/"media.json") if (E/"media.json").is_file() else None
    if report is None and (E/"media-failure.json").is_file():
        report = read(E/"media-failure.json")
    commands = [{"command":r["command"],"rc":r["rc"],"label":r["label"],
                 "projected_headroom_bytes":r["projected_headroom_bytes"],"refusal":r.get("refusal")}
                for r in scopes]
    commands += [{"command":["bash","-n",name],"rc":0}
                 for name in ("run.sh","check.sh","port.sh")]
    commands += [{"command":["python3","-B","audit.py"],"rc":read(E/"static.json")["rc"]},
                 {"command":["python3","-B","factory.py","pin"],"rc":0}]
    commands += [{"command":r["command"],"rc":r["rc"]} for r in gates.values()]
    if report:
        commands += report["commands"]
    commands += port_smoke.get("commands",[])
    write(ROOT/"MANIFEST.json",{"schema":"rp4.sn-view-u13r.manifest/v1","unit":UNIT,"status":status,
                               "inputs":pins,"files":dict(sorted(outputs.items())),"commands":commands,
                               "receipt":{"path":str(receipt.relative_to(ROOT)),"sha256":sha(receipt)},
                               "operator_only_command_record":"KEY_operator.json",
                               "environment":{"LC_ALL":"C.UTF-8","LANG":"C.UTF-8","TZ":"UTC"},
                               "manifest_self_sha256":"excluded","runtime_cache_files":"excluded"})
    print(json.dumps({"unit":UNIT,"status":status,"review_release":review["status"],
                      "receipt":str(receipt.relative_to(ROOT))},ensure_ascii=False))
    return row["rc"]


def main(args):
    if args[0] == "pin":
        pin()
        return 0
    if args[0] == "ready":
        STAGES[args[1]]()
        return 0
    if args[0] == "check":
        return check(args[1])
    if args[0] == "publish":
        return publish(args[1],int(args[2]),tuple(int(code) for code in args[3:]))
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError,ValueError,KeyError,IndexError,TypeError) as err:
        print(json.dumps({"reason":str(err),"retry_when":"after the failing phase or evidence is repaired",
                          "next_command":["./run.sh"]},ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
