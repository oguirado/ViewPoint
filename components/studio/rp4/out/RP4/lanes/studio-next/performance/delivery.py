"""Encode, pin, package and independently verify the SN-C-PERF deliverables."""
import fcntl
import json
import secrets
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import LAYOUT_PINS, LAYOUT_SIDECARS, OUTPUT, ROOT, digest, layout_config, retained_review_receipt
from qualified import Hold, verify_proof
import stance

REVIEW = OUTPUT / "review"
RUNNER = ROOT / "panel_adapter.py"
WIDTH, HEIGHT, FPS = 640, 360, 24
TAKE = OUTPUT / "take.mp4"
MISS = OUTPUT / "miss-control.mp4"
FULL_MISS = OUTPUT / "matched-miss.mp4"
TECHNICAL = OUTPUT / "technical.json"
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
    ENV.pop(name, None)
REPORT = OUTPUT / "evidence"
ARTIFACTS = [
    "blocking.blend", "take.blend", "miss.blend", TAKE.name, MISS.name, "evidence/scene_blocking.json", "evidence/scene_final.json",
    "evidence/scene_miss.json", "evidence/scene_tipped.json", "evidence/scene_false_crt.json",
    "evidence/scene_narrow.json", "evidence/scene_occluded.json",
    "evidence/scope_build.json", "evidence/scope_oracle.json",
    "evidence/scope_render.json", "evidence/admission_render.json",
    "evidence/render_final.log", "evidence/render_miss.log",
    "evidence/render_priority.log", "evidence/scope_priority.json", "evidence/admission_priority.json",
]
QUALIFIED_ARTIFACTS = (
    TAKE.name, MISS.name, FULL_MISS.name, "take.blend", "miss.blend", "binding.json",
    "evidence/qualified_final.json", "evidence/qualified_miss.json", "evidence/qualified_covered.json",
)
COMMANDS = []


class Refused(Exception):
    pass


def require(predicate, reason):
    if not predicate:
        raise Refused(reason)


def read(path):
    return json.loads(path.read_text())


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")


def command(argv, *, binary=False, expected=0):
    argv = [str(item) for item in argv]
    done = subprocess.run(argv, cwd=ROOT, env=ENV, capture_output=True)
    COMMANDS.append({"argv": argv, "rc": done.returncode})
    if done.returncode != expected:
        if done.returncode == 1:
            raise Refused(f"command_refused: {done.stdout.decode(errors='replace').strip()}")
        raise RuntimeError(f"expected rc {expected}, got {done.returncode}: {' '.join(argv)}\n"
                           f"{done.stderr.decode(errors='replace')[-3000:]}\n"
                           f"{done.stdout.decode(errors='replace')[-1000:]}")
    return done.stdout if binary else done.stdout.decode()


def runner(verb, *options, expected=0):
    return json.loads(command(["/usr/bin/python3", "-IB", RUNNER, verb, *options], expected=expected))


def encode_frames(frames, start, count, dest):
    for frame in range(start, start+count):
        if not (frames / f"{frame:03d}.png").is_file():
            raise RuntimeError(f"missing render frame {frame} in {frames}")
    temp = dest.with_suffix(".pending.mp4")
    command(["/usr/bin/ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-framerate", FPS,
             "-start_number", start, "-i", frames / "%03d.png", "-frames:v", count, "-map_metadata", "-1",
             "-an", "-c:v", "libx264", "-preset", "medium", "-crf", 16, "-pix_fmt", "yuv420p",
             "-threads", 4, "-video_track_timescale", 24000, "-movflags", "+faststart", temp])
    temp.replace(dest)


def encode():
    runtime = OUTPUT / ".runtime"
    encode_frames(runtime / "frames_final", 1, 288, TAKE)
    if OUTPUT.name == "qualified-replay":
        frames = runtime / "frames_miss_full"
        encode_frames(frames, 1, 288, FULL_MISS)
    else:
        frames = runtime / "frames_miss"
    encode_frames(frames, 175, 48, MISS)
    write(REPORT / "encode.json", {"commands": COMMANDS, "video_sha256": digest(TAKE),
                                  "miss_control_sha256": digest(MISS)})


def full_clay_miss():
    proof = read(REPORT / "prefix.json")
    tech = read(TECHNICAL)
    require(proof["status"] == "PASS" and proof["frames"] == [1, 174] and
            proof["scene_sha256"] == {"final": tech["artifacts"]["take.blend"], "miss": tech["artifacts"]["miss.blend"]},
            "unverified_clay_prefix")
    require(read(REPORT / "admission_miss-tail.json")["rc"] == 0, "unverified_clay_miss_tail")
    runtime = OUTPUT / ".runtime"
    frames = runtime / "frames_miss_combined"
    frames.mkdir(exist_ok=True)
    # Confirm the raw inputs still reproduce both sealed technical encodes.
    roster = (("final", 1, 288, TAKE), ("miss", 175, 48, MISS))
    for mode, start, count, existing in roster:
        proof_movie = runtime / f"{mode}-encode-recheck.mp4"
        encode_frames(runtime / ("frames_" + mode), start, count, proof_movie)
        require(digest(proof_movie) == tech["artifacts"][existing.name], "clay_render_source_drift")
    for mode, start, stop in (("final", 1, 174), ("miss", 175, 222), ("miss_tail", 223, 288)):
        for frame in range(start, stop+1):
            name = f"{frame:03d}.png"
            source = runtime / ("frames_" + mode) / name
            target = frames / name
            target.unlink(missing_ok=True)
            target.hardlink_to(source)
    encode_frames(frames, 1, 288, FULL_MISS)
    return {"status": "PASS", "prefix_proof_sha256": digest(REPORT / "prefix.json"),
            "matched_miss_sha256": digest(FULL_MISS), "commands": COMMANDS}


def clock(movie, nframes):
    document = json.loads(command(["/usr/bin/ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                                   "-show_streams", "-show_frames", "-show_entries",
                                   "stream=codec_name,width,height,avg_frame_rate,time_base,start_pts,duration_ts,nb_read_frames:"
                                   "frame=best_effort_timestamp", "-of", "json", movie]))
    stream, = document["streams"]
    expected = {"width": WIDTH, "height": HEIGHT, "avg_frame_rate": f"{FPS}/1",
                "time_base": "1/24000", "start_pts": 0, "duration_ts": nframes*1000,
                "nb_read_frames": str(nframes), "codec_name": "h264"}
    require(all(stream.get(k) == v for k, v in expected.items()), "video_stream_mismatch")
    points = [int(frame["best_effort_timestamp"]) for frame in document["frames"]]
    require(points == list(range(0, nframes*1000, 1000)), "video_pts_mismatch")
    require(not command(["/usr/bin/ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", 4,
                         "-i", movie, "-map", "0:v:0", "-f", "null", "-"]), "video_decode_mismatch")
    return {**expected, "first_pts": points[0], "last_pts": points[-1], "decoded_frames": len(points),
            "duration_s": nframes/FPS}


def screen_luma(movie, nframes, screen_uv):
    x = (int(screen_uv[0]*WIDTH) - 12) // 2 * 2
    y = (int((1-screen_uv[1])*HEIGHT) - 10) // 2 * 2
    area = 24*20
    raw = command(["/usr/bin/ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", 4, "-i", movie,
                   "-an", "-vf", f"crop=24:20:{x}:{y}", "-pix_fmt", "gray", "-threads", 1, "-f", "rawvideo",
                   "pipe:1"], binary=True)
    require(len(raw) == nframes*area, "screen_pixels_frame_count_mismatch")
    return [round(sum(raw[start:start+area])/area, 5) for start in range(0, len(raw), area)], [x, y, 24, 20]


def optical_transition(values, baseline, start, index):
    lit = [start+offset for offset, v in enumerate(values) if v > baseline+55]
    require(bool(lit), "screen_unlit_at_contact")
    require(lit == list(range(index, start + len(values))), "screen_transition_outside_contact_or_unstable")
    return lit[0]


def metrics():
    layout_config()
    final_clock, miss_clock = clock(TAKE, 288), clock(MISS, 48)
    final, miss = (read(REPORT / f"scene_{mode}.json") for mode in ("final", "miss"))
    evidence = read(REPORT / "scene_blocking.json")
    require(evidence["interpolation"] == ["CONSTANT"] and final["interpolation"] == ["BEZIER"],
            "blocking_to_spline_missing")
    require(final["visible_boot_probe_count_min"] >= 2 and final["min_support_margin_m"] > .050,
            "stop_does_not_show_both_sole_supports")
    require(final["first_powered_frame_1_based"] == 195 and miss["powered_frame_count"] == 0
            and miss["min_pad_gap_m_at_intended_press"] > .125, "invalid_miss_scene_or_contact_order")
    scope = read(REPORT / "scope_render.json")
    require(scope["parent_niceness"] == scope["child_niceness"]
            and scope["parent_niceness"] == read(REPORT / "admission_render.json")["parent_niceness"],
            "render_niceness_mismatch")
    require(final["layout_sha256"] == miss["layout_sha256"] == LAYOUT_PINS["layout_pkg.blend"],
            "layout_evidence_mismatch")
    require("llvmpipe" in scope["renderer"].lower()
            and {Path(c["log"]).stem: c["rc"] for c in scope["commands"]} ==
            {"egl_render": 0, "render_final": 0, "render_miss": 0}, "cpu_render_receipt_missing")
    probe, = [json.loads(line) for line in (REPORT / "render_priority.log").read_text().splitlines()
              if line.startswith('{"after_render_niceness"')]
    require(probe["entry_niceness"] == scope["parent_niceness"], "blender_launch_niceness_mismatch")
    render_niceness = {"parent": scope["parent_niceness"], "scope_child": scope["child_niceness"],
                       "blender_entry_probe": probe["entry_niceness"], "blender_after_frame_probe": probe["after_render_niceness"]}
    for mode in ("final", "miss"):
        lines = (REPORT / f"render_{mode}.log").read_text().splitlines()
        result, = [json.loads(line) for line in lines if line.startswith('{"engine":')]
        render_niceness[f"{mode}_after_render"] = result["niceness"]
    event = final["events_1_based"]["195"]
    require(final["cap_displacement_pixels"] > 3 and event["cap_clear_samples"] > 1,
            "cap_occluded_or_travel_too_small")
    values, window = screen_luma(TAKE, 288, event["screen_uv"])
    miss_luma, _ = screen_luma(MISS, 48, event["screen_uv"])
    baseline = sum(values[170:185])/15
    require(max(miss_luma) - baseline < 12, "false_crt_on_miss")
    first = optical_transition(values, baseline, 1, 195)
    return {"movie": final_clock, "miss_control": {**miss_clock, "scene_frames_inclusive": [175, 222]},
            "renderer": scope["renderer"], "camera": final["active_camera"], "niceness": render_niceness,
            "screen": {"roi_top_left_xywh": window, "off_mean_8bit": round(baseline, 5),
                       "before_transition_mean_8bit": values[193], "at_transition_mean_8bit": values[194],
                       "max_miss_mean_8bit": max(miss_luma), "first_lit_scene_frame": first}}


def clay_technical():
    measurements = metrics()
    movie_sha = digest(TAKE)
    tech = {"unit": "SN-C-PERF", "status": "PASS", "scope": "clay animatic technical only",
            "video_sha256": movie_sha, "outputs": {"movie": {"path": TAKE.name, "sha256": movie_sha}},
            "artifacts": {name: digest(OUTPUT / name) for name in ARTIFACTS}, "metrics": measurements}
    write(REPORT / "measure.json", {"commands": list(COMMANDS), "measurement_tag": "[MEASURED]"})
    return tech


def layout_receipt_inputs():
    return {"set_registration": {"sha256": LAYOUT_SIDECARS["LAYOUT.json"]},
            "layout_pins": LAYOUT_PINS, "layout_sidecars": LAYOUT_SIDECARS,
            "authored_sampling_sha256": digest(ROOT / "contact_plan.json")}


def publish_review(receipt):
    temporary = REVIEW / ".receipt.tmp"
    write(temporary, receipt)
    temporary.replace(REVIEW / "receipt.json")


def package_review(tech=None, *, measure_clay=False):
    REVIEW.mkdir(parents=True, exist_ok=True)
    with (REVIEW / ".package.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refused("blind_pair_packaging_in_progress") from error
        receipt = REVIEW / "receipt.json"
        staged = read(receipt) if receipt.is_file() else {}
        previous = staged.get("blind_pair") or staged.get("previous_pair")
        publish_review({"status": "HOLD", "reason": "blind_pair_unverified", "previous_pair": previous})
        require(FULL_MISS.is_file(), "matched_miss_ausente")
        if measure_clay:
            tech = clay_technical()
        elif tech is None:
            tech = read(TECHNICAL)
        tech["inputs"] = {**tech.get("inputs", {}), **layout_receipt_inputs()}
        tech["independent_stance"] = "AUSENTE"
        validate_artifacts(tech, OUTPUT, qualified_proof())
        require(tech["status"] == "PASS", "technical_gate_unverified")
        write(TECHNICAL, tech)
        hit = stage_view(TAKE, TECHNICAL, ROOT / "intended_action.txt", ROOT / "action-contract.json")
        return stage_pair(tech, hit, previous or {})


def stage_view(movie, technical, text, contract, *, contact_plan=None):
    movie_sha = digest(movie)
    contacts = {**read(contact_plan or ROOT / "contact_plan.json"), "video_sha256": movie_sha}
    if movie == FULL_MISS:
        contacts["screen_on_index"] = None
    layout, motion_contract = layout_config()
    camera = layout["cameras"][motion_contract["frozen_camera"]]
    declared_camera = {"name": camera["blend_object"], "lens_mm": camera["lens_mm"],
                       "sensor_width_mm": camera["sensor_width_mm"], "location_m": camera["location_m"],
                       "rotation_euler_rad": camera["rotation_euler_xyz_rad"], "target_m": camera["target_m"],
                       "source_sha256": LAYOUT_SIDECARS["LAYOUT.json"]}
    first_cmd = len(COMMANDS)
    identifier = runner("pack-id", "--sha256", movie_sha)["pack_id"]
    pack = REVIEW / "packs" / identifier
    roster = REVIEW if movie == TAKE else REVIEW / "handoff" / identifier
    contacts_path, declared = roster / "contacts.json", roster / "declared.json"
    write(contacts_path, contacts)
    receipts = {"declared": runner("declared", "--movie-sha", movie_sha, "--contacts", contacts_path, "--out", declared)}
    plan = read(declared)
    plan["camera"] = declared_camera
    write(declared, plan)
    receipts["declared"]["sha256"] = digest(declared)
    if not pack.exists():
        receipts["build"] = runner("build", "--movie", movie, "--sha256", movie_sha, "--declared", declared, "--pack", pack)
    receipts["verify"] = runner("verify", "--pack", pack, "--movie", movie, "--sha256", movie_sha)
    require(read(pack / "declared.json") == plan, "pack_declared_plan_mismatch")
    receipts["replay"] = runner("replay", "--pack", pack)
    require(receipts["verify"]["status"] == "VERIFIED" and receipts["replay"]["status"] == "REPLAY_IDENTICAL"
            and receipts["verify"]["manifest_sha256"] == receipts["replay"]["replayed_manifest_sha256"],
            "blind_pack_unverified")
    receipts["plan"] = runner("plan", "--pack", pack)
    receipts["register"] = runner("register", "--root", REVIEW, "--pack", pack)
    receipts["brief"] = runner("brief", "--root", REVIEW, "--pack", pack, "--text", text, "--source", "SN-C-PERF",
                               "--contract", contract)
    receipts["technical"] = runner("technical", "--root", REVIEW, "--pack", pack, "--receipt", technical)
    receipts["blind_contexts"] = []
    for slot in sorted(receipts["register"]["slots"]):
        for segment in receipts["plan"]["segments"]:
            ix = segment["segment"]
            context = runner("blind-ctx", "--root", REVIEW, "--pack", pack, "--slot", slot, "--segment", ix)
            receipts["blind_contexts"].append({"slot": slot, "segment": ix, "sha256": context["ctx_sha256"], "task_sha256": context["task_sha256"]})
    receipts["commands"] = COMMANDS[first_cmd:]
    receipts["pack_id"] = identifier
    return receipts


def stage_pair(tech, hit, previous):
    clock_hit = clock(TAKE, 288)
    clock_miss = clock(FULL_MISS, 288)
    require(clock_hit == clock_miss, "blind_pair_clock_mismatch")
    if OUTPUT.name == "qualified-replay":
        uv = read(REPORT / "qualified_miss.json")["screen_uv"]
        baseline = tech["screen_off_mean_8bit"]
    else:
        require(read(REPORT / "full_miss_encode.json")["matched_miss_sha256"] == digest(FULL_MISS),
                "unverified_clay_matched_miss_encode")
        uv = read(REPORT / "scene_miss.json")["events_1_based"]["195"]["screen_uv"]
        baseline = tech["metrics"]["screen"]["off_mean_8bit"]
    dark, roi = screen_luma(FULL_MISS, 288, uv)
    crop, _ = screen_luma(MISS, 48, uv)
    require(max(dark) < baseline+12, "full_matched_miss_screen_lit")
    require(max(abs(a-b) for a, b in zip(dark[174:222], crop)) < 4, "full_miss_diverges_from_technical_crop")
    sha = digest(FULL_MISS)
    identifier = runner("pack-id", "--sha256", sha)["pack_id"]
    control_technical = REVIEW / "handoff" / identifier / "technical.json"
    write(control_technical, {"status": "PASS", "unit": "SN-C-PERF", "video_sha256": sha,
                              "inputs": tech["inputs"], "screen_roi": roi, "screen_max_8bit": max(dark),
                              "clock": clock_miss, "technical_crop_sha256": digest(MISS)})
    miss = stage_view(FULL_MISS, control_technical, ROOT / "miss-action.txt", ROOT / "miss-action-contract.json")
    require(hit["pack_id"] != identifier, "blind_pair_movies_identical")
    require(hit["plan"]["segments"] == miss["plan"]["segments"], "blind_pair_segment_boundaries_differ")
    chosen = [{"pack_id": hit["pack_id"], "movie_sha256": tech["video_sha256"]},
              {"pack_id": identifier, "movie_sha256": sha}]
    # A saved seed makes the opaque presentation reproducible on resume.
    members = sorted(chosen, key=lambda item: item["pack_id"])
    seed = previous["seed"] if previous.get("members") == members else secrets.token_hex(16)
    check_blind_contexts(hit)
    check_blind_contexts(miss)
    hit.update(matched_miss={"path": str(FULL_MISS), "sha256": sha, "stage": "paired blind",
                             "pack_id": identifier, "clock": clock_miss, "screen_max_8bit": max(dark),
                             "technical_crop": {"path": str(MISS), "sha256": digest(MISS)}, "receipt": miss},
               blind_pair={"seed": seed, "members": members,
                           "same_native_clock": True},
               status="READY_FOR_DEPTH_0", independent_stance="AUSENTE", review_root=str(REVIEW))
    publish_review(hit)
    return {"status": hit["status"], "pack": hit["pack_id"], "movie_sha256": tech["video_sha256"],
            "control_pack": identifier, "matched_miss_sha256": sha, "commands": COMMANDS}


def validate_artifacts(tech, root, proof=None):
    roster = QUALIFIED_ARTIFACTS if proof is not None else ARTIFACTS
    require(set(tech["artifacts"]) == set(roster), "artifact_roster_mismatch")
    if proof is not None:
        require(proof.get("status") == "ADMITTED_FOR_REPLAY" and
                tech["inputs"] == {**proof, **layout_receipt_inputs()}, "qualified_receipt_binding_mismatch")
    for name, sha in tech["artifacts"].items():
        path = root / name
        require(path.is_file() and path.resolve().is_relative_to(root) and digest(path) == sha,
                f"artifact_digest_mismatch: {name}")
    require(tech["outputs"]["movie"] == {"path": TAKE.name, "sha256": tech["video_sha256"]} and
            tech["artifacts"][TAKE.name] == tech["video_sha256"], "technical_movie_binding_mismatch")


def check_blind_contexts(receipt):
    expected = {(slot, row["segment"]) for slot in receipt["register"]["slots"] for row in receipt["plan"]["segments"]}
    observed = [(context["slot"], context["segment"]) for context in receipt["blind_contexts"]]
    require(len(observed) == len(expected) and set(observed) == expected and expected,
            "blind_context_roster_mismatch")
    for context in receipt["blind_contexts"]:
        directory = REVIEW / "panel" / receipt["pack_id"] / "blind" / f'segment-{context["segment"]:02d}' / context["slot"]
        require(digest(directory / "ctx.md") == context["sha256"] and
                digest(directory / "task.md") == context["task_sha256"], "sealed_blind_context_drift")


def qualified_proof():
    if OUTPUT.name != "qualified-replay":
        return None
    proof = read(OUTPUT / "binding.json")
    try:
        verify_proof(proof)
    except Hold as error:
        raise Refused(str(error)) from error
    return proof


def load_binding():
    tech = read(TECHNICAL)
    proof = qualified_proof()
    validate_artifacts(tech, OUTPUT, proof)
    review = read(retained_review_receipt(REVIEW))
    require(tech["status"] == "PASS" and review["status"] == "READY_FOR_DEPTH_0",
            "technical_or_panel_binding_unverified")
    pair = review["blind_pair"]
    miss = review["matched_miss"]
    require(miss["stage"] == "paired blind" and pair["same_native_clock"] and
            miss["path"] == str(FULL_MISS) and digest(FULL_MISS) == miss["sha256"] and
            miss["technical_crop"] == {"path": str(MISS), "sha256": digest(MISS)} and
            set((member["pack_id"], member["movie_sha256"]) for member in pair["members"]) ==
            {(review["pack_id"], tech["video_sha256"]), (miss["pack_id"], miss["sha256"])},
            "unverified_blind_pair")
    require(miss["receipt"]["pack_id"] == miss["pack_id"], "matched_miss_pack_mismatch")
    require(review["plan"]["segments"] == miss["receipt"]["plan"]["segments"], "blind_pair_segment_boundaries_differ")
    miss_contacts = REVIEW / "handoff" / miss["pack_id"] / "contacts.json"
    miss_manifest = read(REVIEW / "packs" / miss["pack_id"] / "manifest.json")
    require(read(miss_contacts).get("screen_on_index", "AUSENTE") is None and
            {"name": "contacts", "sha256": digest(miss_contacts)} in miss_manifest["declared"]["sources"],
            "matched_miss_contact_history_unverified")
    if proof is None:
        require(read(REPORT / "full_miss_encode.json")["matched_miss_sha256"] == miss["sha256"],
                "unverified_clay_matched_miss_encode")
    check_blind_contexts(review)
    check_blind_contexts(miss["receipt"])
    return tech, REVIEW / "packs" / review["pack_id"]


def positive():
    tech, pack = load_binding()
    review = read(retained_review_receipt(REVIEW))
    miss = review["matched_miss"]
    require(clock(FULL_MISS, 288) == clock(TAKE, 288) == miss["clock"], "blind_pair_clock_mismatch")
    control_pack = runner("verify", "--pack", REVIEW / "packs" / miss["pack_id"],
                          "--movie", FULL_MISS, "--sha256", miss["sha256"])
    receipt = runner("verify", "--pack", pack, "--movie", TAKE, "--sha256", tech["video_sha256"])
    require(control_pack["manifest_sha256"] == miss["receipt"]["verify"]["manifest_sha256"]
            and receipt["manifest_sha256"] == review["verify"]["manifest_sha256"],
            "blind_pair_manifest_changed")
    if OUTPUT.name == "qualified-replay":
        return {"status": "PASS", "panel": receipt,
                "control_panel": control_pack, "commands": COMMANDS}
    current = metrics()
    require(current == tech["metrics"], "technical_readback_diverged")
    return {"status": "PASS", "unit": "SN-C-PERF", "panel_status": "READY_FOR_DEPTH_0",
            "visual_verdict": "AUSENTE", "movie_sha256": tech["video_sha256"],
            "pack_manifest_sha256": receipt["manifest_sha256"], "control_panel": control_pack,
            "metrics": current, "commands": COMMANDS}


def observe_refusal(action, expected):
    try:
        action()
    except Refused as error:
        if str(error) == expected:
            return expected
        raise RuntimeError(f"unexpected rejection: {error}") from error
    raise RuntimeError(f"negative control accepted: {expected}")


def negative():
    tech, pack = load_binding()
    if OUTPUT.name == "qualified-replay":
        proof = read(OUTPUT / "binding.json")
        omitted = {name: sha for name, sha in tech["artifacts"].items() if name != FULL_MISS.name}
        observe_refusal(lambda: validate_artifacts({**tech, "artifacts": omitted}, OUTPUT, proof),
                        "artifact_roster_mismatch")
        covered = read(REPORT / "qualified_covered.json")
        require(covered["reason"] == "qualified_press_occluded" and covered["first_lit_scene_frame"] == 195,
                "qualified_negative_visibility_control_missing")
        return {"status": "REFUSED", "reason": "negative_controls_observed",
                "observed": ["artifact_roster_mismatch", covered["reason"]],
                "retry_when": "use the complete qualified binding", "next_command": ["./check.sh", "positive"]}
    controls = {mode: read(REPORT / f"scene_{mode}.json")
                for mode in ("tipped", "narrow", "false_crt", "occluded")}
    reasons = [record.get("reason") for record in controls.values()]
    if reasons != ["stance_error_over_1cm", "support_area_below_minimum", "false_crt_or_contact_on_miss", "master_hides_entire_cap"] or any(
            rec.get("status") != "REFUSED" for rec in controls.values()):
        raise RuntimeError("contrast_was_not_observed")
    narrow = controls["narrow"]["observed"]
    if not (narrow["max_stance_floor_error_m"] <= .010 and narrow["max_stance_slide_m"] <= .010
            and narrow["min_support_area_each_m2"] < .015):
        raise RuntimeError("narrow_control_did_not_isolate_support_area")
    sha = tech["video_sha256"]
    stance_contrasts = stance.controls(sha, read(REPORT / "scene_final.json"))
    wrong = ("0" if sha[0] != "0" else "1") + sha[1:]
    refusal = runner("verify", "--pack", pack, "--movie", TAKE, "--sha256", wrong, expected=1)
    if refusal.get("reason") != "movie_hash_mismatch":
        raise RuntimeError("wrong_movie_negative_was_not_observed")
    scene = read(REPORT / "scene_miss.json")
    luma, _ = screen_luma(MISS, 48, scene["events_1_based"]["195"]["screen_uv"])
    try:
        optical_transition(luma, tech["metrics"]["screen"]["off_mean_8bit"], 175, 195)
    except Refused as exc:
        if str(exc) == "screen_unlit_at_contact":
            return {"status": "REFUSED", "reason": "negative_controls_observed",
                    "observed": [*reasons, *stance_contrasts, "movie_hash_mismatch", str(exc)], "retry_when": "use the pinned contacting take",
                    "next_command": ["./check.sh", "positive"], "commands": COMMANDS}
        raise RuntimeError("miss_control_failed_for_unintended_reason") from exc
    raise RuntimeError("miss_control_was_accepted_as_contact")


def independent_stance(annotation_path, annotation_sha):
    tech, _ = load_binding()
    require(Path(annotation_path).is_file(), "independent_stance_annotation_ausente")
    path = Path(annotation_path).resolve(strict=True)
    require(not path.is_relative_to(ROOT), "stance_annotation_must_come_from_independent_surface")
    require(digest(path) == annotation_sha, "stance_annotation_digest_mismatch")
    annotation = read(path)
    require(annotation["annotator"].strip() and annotation["annotator"] != "SN-C-PERF",
            "independent_stance_annotator_missing")
    try:
        geometry = "qualified_final.json" if OUTPUT.name == "qualified-replay" else "scene_final.json"
        summary = stance.audit(annotation, tech["video_sha256"], read(REPORT / geometry))
    except stance.StanceRefusal as exc:
        raise Refused(str(exc)) from exc
    return {"status": "PASS", "video_sha256": tech["video_sha256"], "annotation_sha256": annotation_sha,
            "annotator": annotation["annotator"], "feet": summary}


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "stance":
        print(json.dumps(independent_stance(*sys.argv[2:]), sort_keys=True))
        return 0
    if len(sys.argv) != 2 or sys.argv[1] not in ("encode", "package", "positive", "negative", "full-miss", "pair"):
        raise RuntimeError("expected encode, package, positive, negative, full-miss, pair or stance")
    mode = sys.argv[1]
    if mode == "encode":
        encode()
        doc = read(REPORT / "encode.json")
    elif mode == "package":
        doc = package_review(measure_clay=True)
    elif mode == "full-miss":
        doc = full_clay_miss()
    elif mode == "pair":
        doc = package_review()
    elif mode == "positive":
        doc = positive()
    else:
        doc = negative()
    print(json.dumps(doc, sort_keys=True))
    return int(mode == "negative")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as exc:
        mode = sys.argv[1] if len(sys.argv) == 2 else "positive"
        print(json.dumps({"reason": str(exc), "retry_when": "after correcting the recorded evidence",
                          "next_command": ["./check.sh", mode], "commands": COMMANDS}, sort_keys=True))
        sys.exit(2 if mode == "negative" else 1)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        print(json.dumps({"reason": str(exc), "retry_when": "after correcting the recorded harness error",
                          "next_command": ["./check.sh", "positive"], "commands": COMMANDS}, sort_keys=True))
        sys.exit(2)
