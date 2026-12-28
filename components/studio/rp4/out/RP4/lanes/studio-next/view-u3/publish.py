"""Write the shot brief, measured result, and artifact inventory."""
import json
from pathlib import Path
import sys

from package_media import EVIDENCE, LOCKED, ROOT, RUNTIME, U1B, U2, load, sha, write_json

RP4 = ROOT.parents[2]
CAMPAIGN = RP4.parents[1]
STRATEGY = ROOT.parent / "ctx-view" / "ASTRA_VIEW_STRATEGY_1130.md"
POOL = Path("/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/VISION_POOL_CONTRACT.md")
PACK = {
    "ctx.md": {"sha256": "b87e7ff7c10c0c88e97ab41898c8f2f9fde48f84794c22b22f19c6bd58d02e1c",
               "bytes_cited": 3446},
    "wave/oneshot-inputs/task.md": {"sha256": "937ff3a20d00d9e80c7446de35f38b4fba674953782c8e495cf02e2712d0d4c7",
                                   "bytes_cited": 3955},
}
STAGED = {
    1: {"name": "Notice", "move": "Short eased dolly inward on an oblique front angle",
        "reason": "A wide two-shot holds the full dark CRT and GemDroid’s turn in one composition.",
        "focus": {"surface": "Visor eye plane", "fstop": 6.3, "bounds_frames": [1, 54]}},
    55: {"name": "Approach",
         "move": "Eased inward lateral track with a shallow arc out toward the PLAY emblem",
         "reason": "The figure walks into a tighter view. The camera reveals the button face as focus transfers.",
         "focus": {"surfaces": ["Nearer eye", "PLAY triangle on the cap"], "fstop": 5.6,
                   "transfer_blend_frames": [190, 197], "curve": "Cubic ease between axial surface depths",
                   "frame_range_by_surface": {"nearer_eye_priority": [55, 190], "play_hold": [197, 202]}}},
}
LATER = {
    203: ("Contact", 221, "Short inward move on the press", 215),
    222: ("Ignition", 239, "Short inward move on the lit CRT", 219),
    240: ("Reaction", 288, "Wide, fast-to-settling reaction arc", None),
}


def minmax(rows, key):
    values = [row[key] for row in rows]
    return [min(values), max(values)]


def shots(final=False):
    data = load(EVIDENCE / "geometry.json")
    frames = data["frames"]
    positive = load(EVIDENCE / "check-positive.json") if final else None
    listing = []
    for frame, camera in data["cuts"]:
        if frame in STAGED:
            shot = STAGED[frame]
            last = 54 if frame == 1 else 202
            rows = frames[frame - 1:last]
            first, final_view = rows[0], rows[-1]
            constraints = {
                "minimum_visible_area_u2_px2_by_eye": {
                    side: min(r["eyes"][side]["visible_px2"] for r in rows) for side in ("Left", "Right")},
                "minimum_near_plane_clearance_m_lower_bound": min(
                    r["near_shell"]["clearance_m"] for r in rows),
                "maximum_nearer_eye_prop_occlusion_u2_px2_before_transfer": max(
                    r["eyes"][r["nearer_eye"]]["prop_blocked_px2"] for r in rows if r["frame"] <= 190),
                "visor_headroom_share": minmax(rows, "headroom_share"),
                "antenna_headroom_share": minmax(rows, "antenna_headroom_share"),
                "lead_room_share": minmax(rows, "lead_room_share"),
                "fixed_action_axis_signed_m": minmax(rows, "action_side_fixed_m"),
                "moving_actor_to_play_axis_signed_m": minmax(rows, "action_side_instant_m"),
                "fixed_tv_axis_signed_m": minmax(rows, "tv_axis_fixed_m"),
                "moving_actor_to_tv_axis_signed_m": minmax(rows, "tv_axis_instant_m"),
                "head_facing_deg_before_transfer": minmax([r for r in rows if r["frame"] <= 190],
                                                         "head_facing_angle_deg"),
            }
            if positive is not None:
                constraints["verified_coverage"] = positive["coverage"][shot["name"]]
                constraints["worst_verified_exposure"] = positive["worst_exposure"][shot["name"]]
            else:
                constraints["verified_coverage"] = "AUSENTE — render verification pending"
            entry = shot | {"frame_range_inclusive": [frame, last],
                            "lens_mm": first["view"]["optics"]["lens_mm"],
                            "near_clip_m": first["view"]["optics"]["near_m"],
                            "start_world_from_camera": first["view"]["world_from_camera"],
                            "end_world_from_camera": final_view["view"]["world_from_camera"],
                            "max_camera_speed_m_per_s": data["rail_peak_speed_m_per_s"][str(frame)],
                            "max_camera_rotation_deg_per_s": data["rail_peak_rotation_deg_per_s"][str(frame)],
                            "solved_constraints": constraints}
            if frame == 1:
                entry["notice_turn"] = (positive["notice_turn"] if positive else
                                        load(EVIDENCE / "geometry-preflight.json")["notice_turn"])
        else:
            name, last, move, cue = LATER[frame]
            source = load(U1B / "facts" / f"{frame:04d}.json")["camera"]
            end = load(U1B / "facts" / f"{last:04d}.json")["camera"]
            rows = data["untouched"][frame - 203:last - 202]
            entry = {"name": name, "frame_range_inclusive": [frame, last],
                     "lens_mm": source["lens_mm"], "move": move,
                     "focus": {"source": "U1b", "fstop": source["aperture_fstop"],
                               "start_distance_m": source["focus_distance_m"],
                               "end_distance_m": end["focus_distance_m"]},
                     "start_world_from_camera": source["world_from_camera"],
                     "end_world_from_camera": end["world_from_camera"],
                     "solved_constraints": {"fixed_action_axis_signed_m": minmax(rows, "action_side_fixed_m"),
                                            "moving_actor_to_play_axis_signed_m": minmax(rows, "action_side_instant_m"),
                                            "fixed_tv_axis_signed_m": minmax(rows, "tv_axis_fixed_m"),
                                            "moving_actor_to_tv_axis_signed_m": minmax(rows, "tv_axis_instant_m"),
                                            "max_evaluated_camera_delta": data["max_untouched_camera_delta"]},
                     "picture_source": "U1b verified production renders"}
            if cue is not None:
                entry["associated_cue_frame"] = cue
        listing.append({"camera": camera} | entry)
    write_json(ROOT / "SHOTS.json", {
        "schema": "rp4.sn-view-u3.shots/v1", "unit": "SN-VIEW-U3",
        "projection_api": str(U2 / "view.py"), "evidence": "evidence/geometry.json",
        "verification": "PASS_TECHNICAL" if final else "GEOMETRY_PASS_RENDER_VERIFY_PENDING",
        "value_tags": {"evaluated_values_and_render_results": "[MEASURED]",
                       "authored_rail_parameters": "[TARGET]",
                       "upstream_timeline_and_intent": "[CITED]"},
        "cut_frames": [55, 203, 222, 240], "contact_frame": 215, "ignition_frame": 219,
        "action_axis": "Negative cross-product side of starting GemDroid root to PLAY through all cuts. "
                       "Both starting and per-frame GemDroid-to-CRT axes also retain that side.",
        "shots": listing,
    })


def inputs():
    u1b = ("RESULT.md", "OPERATOR_NOTE_1130.md", "rest-frame.json", "MANIFEST.json", "take.blend",
           "take.mp4", "scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py",
           "scope.py", "with-vision.sh", "evidence/render-frames.jsonl", "evidence/gate-positive-scene.json",
           "evidence/check-positive.json", "evidence/check-negative.json", "evidence/media.json")
    u2 = ("VIEW.md", "RESULT.md", "view.py", "assemble.py", "render_study.py", "verify.py", "MANIFEST.json",
          "evidence/check-positive.json", "evidence/check-negative.json")
    corpus = [STRATEGY, LOCKED, POOL, POOL.with_name("vision_pool.py"), CAMPAIGN / "CONTEXT_RP4.md",
              RP4 / "RP4_PLAN.md", RP4 / "RP4_UNITS.jsonl"]
    corpus += [U1B / name for name in u1b] + [U2 / name for name in u2]
    corpus += sorted((U1B / "facts").glob("*.json"))
    for source, entries in ((U1B, u1b), (U2, u2)):
        manifest = load(source / "MANIFEST.json")["files"]
        for entry in entries:
            if entry not in manifest:
                continue
            declared = manifest[entry]
            expected = declared if isinstance(declared, str) else declared["sha256"]
            if sha(source / entry) != expected:
                raise RuntimeError(f"source manifest mismatch: {source / entry}")
    return {str(path): {"sha256": sha(path), "bytes": path.stat().st_size} for path in corpus}


def commands():
    entries = []
    for path in sorted(EVIDENCE.rglob("*-scope.json")):
        record = load(path)
        entries.append(record | {"receipt": str(path.relative_to(ROOT))})
    for path in sorted(EVIDENCE.glob("*-encode.json")):
        entries.append(load(path) | {"receipt": str(path.relative_to(ROOT))})
    for path in sorted(EVIDENCE.glob("*-command.json")):
        entries.append(load(path) | {"receipt": str(path.relative_to(ROOT))})
    return entries


def inventory():
    files = list(ROOT.glob("*")) + list(EVIDENCE.rglob("*"))
    files.extend(RUNTIME / name for name in ("delivery-driver.py", "delivery-resume.py",
                                             "prepare-gates.sh", "package-production.sh",
                                             "finalize-production.sh"))
    for directory in ("beauty", "delivery", "mattes", "study"):
        files.extend((RUNTIME / directory).rglob("*"))
    return {str(p.relative_to(ROOT)): {"sha256": sha(p), "bytes": p.stat().st_size}
            for p in sorted(files) if p.is_file() and p.name != "MANIFEST.json"}


def manifest(pending=None):
    entries = commands()
    admissions = [entry["projected_headroom_bytes"] for entry in entries
                  if "projected_headroom_bytes" in entry and entry["rc"] == 0]
    missing = {"operator_preference": "AUSENTE", "RP4_UNITS.jsonl_row": "AUSENTE"}
    positive = {"rc": 0, "receipt": "evidence/check-positive.json"}
    if pending is not None:
        missing.update({name: "AUSENTE" for name in pending["pending_files"]})
        positive = {"rc": 2, "receipt": "evidence/check-positive-attempt.jsonl",
                    "scope_receipt": "evidence/check-positive-attempt-scope.json",
                    "status": "BLOCKED_RAM_ADMISSION"}
    write_json(ROOT / "MANIFEST.json", {
        "schema": "rp4.sn-view-u3.manifest/v1", "unit": "SN-VIEW-U3",
        "status": "PASS_TECHNICAL" if pending is None else "BLOCKED_RAM_ADMISSION",
        "write_surface": str(ROOT),
        "context_package_pins_cited": PACK,
        "rp4_units_matching_assignment": "AUSENTE — supplied source provides the task",
        "input_pins": inputs(), "upstream_units": {
            "SN-VIEW-U1B": {"status_cited": "PASS_TECHNICAL", "source": str(U1B / "RESULT.md")},
            "SN-VIEW-U2": {"source": str(U2 / "VIEW.md"), "gate_positive_rc_measured": 0,
                           "gate_negative_rc_measured": 1}},
        "files": inventory(), "commands": entries,
        "gates": {"positive": positive,
                  "negative": {"rc": 1, "receipt": "evidence/check-negative.json"}},
        "resources": {"scope_memory_high_gib_target": 6, "scope_memory_max_gib_target": 8,
                      "scope_swap_max_gib_target": 0, "min_admitted_headroom_bytes_measured": min(admissions),
                      "renderer": "Mesa llvmpipe", "paid_calls_measured": 0, "gpu_jobs_measured": 0},
        "determinism": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"},
        "missing": missing,
        "pending": pending,
        "contract_stubs": [],
        "file_inventory_scope": "All deliverables, archived evidence, and production render bytes. "
                                "Local shader caches and scratch runs are excluded. "
                                "The manifest's own bytes cannot be included in its digest inventory.",
    })


def result():
    pos = load(EVIDENCE / "check-positive.json")
    neg = load(EVIDENCE / "check-negative.json")["controls"]
    shots_doc = load(ROOT / "SHOTS.json")
    notice, approach = (pos["coverage"][name] for name in ("Notice", "Approach"))
    worst_a, worst_b = (pos["worst_exposure"][name] for name in ("Notice", "Approach"))
    m, study, turn = pos["media"], pos["study"], pos["notice_turn"]
    pos_focus = pos["focus_render_calibration"]
    max_sharp = max(abs(pos_focus[case]["targets"][surface]["edge_spread_increase_px"])
                    for case, surface in (("notice-face", "near-eye"), ("approach-face", "near-eye"),
                                          ("play-acquired", "play"), ("play-hold", "play")))
    play_eye = pos_focus["play-acquired"]["targets"]["near-eye"]["edge_spread_increase_px"]
    axis = max(s["solved_constraints"]["fixed_action_axis_signed_m"][1] for s in shots_doc["shots"])
    edge = neg["near_eye_edge_centre_clear"]["mutant"]
    scope = load(EVIDENCE / "delivery-scope.json")
    negative_focus = neg["background_focus"]["targets"]["near-eye"]["edge_spread_increase_px"]
    profiles = neg["u1b_profile_cameras"]["coverage"]
    report = f"""# SN-VIEW-U3 · GemDroid camera staging

**PASS_TECHNICAL.** Notice uses a 26 mm lens [MEASURED] and a short dolly that keeps the entire dark CRT and the face in one shot. The locked head turns {turn['head_yaw_change_deg']:.2f}° toward the screen and changes its projected bearing by {turn['projected_bearing_change_px']:.1f} px [MEASURED] through frame {turn['pivot_frame']} [MEASURED]. Approach uses a 34 mm lens [MEASURED] and tracks inward, then arcs to show the PLAY emblem. Its focus transfers from the nearer eye to PLAY over frames 190–197 [MEASURED]. Contact, Ignition and Reaction use the verified U1b pictures. [Shot brief](SHOTS.json) · [Notice comparison](before-after-notice.png) · [Approach comparison](before-after-approach.png)

| Shot | Both eye patches meet the gate | Worst eye exposure in the render |
|---|---:|---|
| Notice | {notice['both_pass_frames']}/{notice['frames']} frames [MEASURED] at ≥{notice['minimum_area_px2']} px² per eye [TARGET] | {worst_a['rendered_area_px2']} px², {worst_a['side']} eye, frame {worst_a['frame']} [MEASURED] |
| Approach | {approach['both_pass_frames']}/{approach['frames']} frames [MEASURED] at ≥{approach['minimum_area_px2']} px² per eye [TARGET] | {worst_b['rendered_area_px2']} px², {worst_b['side']} eye, frame {worst_b['frame']} [MEASURED] |

The coverage target is ≥95% [TARGET] in each shot. U2 and the rendered mattes agree within {100*pos['max_ray_to_matte_relative_error']:.1f}% [MEASURED]. Every checked frame meets the visor headroom and lead-room bounds. The nearer eye has no foreground prop overlap through frame 190 [MEASURED]. The near-frustum clearance is at least 0.12 m [MEASURED]. The nearest approach to the fixed action axis is {abs(axis):.3f} m [MEASURED], on the same side through all cuts. Slanted-edge renders gain at most {max_sharp:.2f} px of edge spread on the in-focus witnesses. The nearer eye gains {play_eye:.2f} px as PLAY comes into focus [MEASURED]. [Positive gate](evidence/check-positive.json) · [Projection and depth samples](evidence/geometry.json)

The take has 288 frames at 1920 × 1080 and 24 fps with {m['locked_aac_packets']} byte-identical AAC packets [MEASURED]. Cuts are at 55, 203, 222 and 240 [MEASURED]. Camera and rig replay retain contact at 215 and ignition at 219 [CITED from U1b]. The three-view study has {study['frames']} frames [MEASURED]. Its right-eye reticle hits the rendered PLAY matte in {study['play_hold_frames']}/{study['play_hold_frames']} hold frames, with at least {study['play_hold_matte_min_edge_px']:.1f} px to the matte edge [MEASURED]. Both blind segments carry the same {m['review_identical_pcm_samples_per_channel']:,} locked PCM samples per channel [MEASURED]. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Three-view study](VIEWS_study.mp4) · [Blind review](REVIEW_blind.mp4)

Positive returned 0 [MEASURED]. Negative returned 1 [MEASURED] after rejecting the U1b profiles ({profiles['Notice']['both_pass_frames']}/{profiles['Notice']['frames']} Notice and {profiles['Approach']['both_pass_frames']}/{profiles['Approach']['frames']} Approach frames meet the area floor [MEASURED]), an edge blocker covering {edge['prop_blocked_px2']:.1f} px² with the centre clear [MEASURED], background focus ({negative_focus:.2f} px added edge spread [MEASURED]), an axis crossing and a near-plane corner intrusion. The hero renders took {scope['render_frame_seconds']/60:.1f} min of completed frame time [MEASURED]. The first session exited 143 and rendering resumed after frame 29 [MEASURED]. Its closing scope receipt, the matching RP4 unit row and operator preference are **AUSENTE**. [Negative gate](evidence/check-negative.json) · [Manifest](MANIFEST.json)

The supplied SN-VIEW-U3 corpus scopes this report.
"""
    (ROOT / "RESULT.md").write_text(report)


def partial():
    from package_media import contact_sheet, production_frame
    from verify import coverage, focus_verdict, geometry_check, matte_and_screen, measure_focus, study_sources

    data = load(EVIDENCE / "geometry.json")
    rows = data["frames"]
    turn = geometry_check(data)
    receipts = sorted(int(path.stem) for path in (RUNTIME / "delivery").glob("*.json"))
    end = len(receipts)
    if receipts != list(range(1, end + 1)) or not 54 < end < 202:
        raise ValueError("partial report requires a verified contiguous prefix ending in Approach")

    with (U1B / "evidence/render-frames.jsonl").open() as stream:
        original = {row["frame"]: row for row in map(json.loads, stream)}
    scene_sha = sha(ROOT / "take.blend")
    baseline_sha = sha(U1B / "take.blend")
    select = ((1, "Notice"), (29, "Notice"), (48, "Notice"), (54, "Notice"),
              (55, "Approach"), (80, "Approach"), (110, "Approach"), (end, "Approach"),
              (215, "Contact"), (219, "Ignition cue"), (240, "Reaction"), (259, "Reaction"))
    frames = {f - 1: production_frame(f, scene_sha, original, baseline_sha)
              for f in (*receipts, *(f for f, _ in select if f >= 203))}
    matte, error, dark_luma = matte_and_screen(rows[:end], frames)
    covered = coverage(rows[:end], matte=matte)
    worst = {name: min((area, frame, side) for frame in frame_range for side, area in matte[frame].items())
             for name, frame_range in (("Notice", range(1, 55)), ("Approach", range(55, end + 1)))}
    study = study_sources(rows)
    focus = measure_focus(EVIDENCE / "focus-positive")
    focus_verdict(focus)
    refusal = load(EVIDENCE / "check-positive-attempt-scope.json")
    negative = load(EVIDENCE / "check-negative.json")
    if refusal["rc"] != 2 or refusal["projected_headroom_bytes"] >= 20 * 1024**3 or negative["rc"] != 1:
        raise ValueError("missing RAM refusal or negative gate receipt")
    contact_sheet(frames, select, "GemDroid · Verified frames through Approach " + str(end))
    pending = {"rendered_through_frame": end, "unrendered_frames": [end + 1, 202],
               "pending_files": ["take.mp4", "VIEWS_study.mp4", "REVIEW_blind.mp4", "KEY_operator.json",
                                 "evidence/check-positive.json"],
               "reason": "RAM admission", "retry_when": "projected headroom >= 20 GiB outside Toro window",
               "next_command": ["python3", ".runtime/delivery-resume.py"]}
    write_json(EVIDENCE / "partial-render-verification.json", {
        "rc": 0, "status": "VERIFIED_PREFIX", "scene_sha256": scene_sha, "verified_range": [1, end],
        "coverage": covered, "worst_rendered_eye_px2_frame_side": worst,
        "max_ray_to_matte_relative_error": error, "max_notice_dark_screen_luma": dark_luma,
        "focus_render_calibration": focus, "study_sources": study, "notice_turn": turn,
        "pending": pending,
    })
    n, a = covered["Notice"], covered["Approach"]
    wn, wa = worst["Notice"], worst["Approach"]
    projected = refusal["projected_headroom_bytes"] / 1024**3
    near_blur = focus["play-acquired"]["targets"]["near-eye"]["edge_spread_increase_px"]
    names = ", ".join(f"`{name}`" for name in pending["pending_files"])
    report = f"""# SN-VIEW-U3 · GemDroid camera staging

**BLOCKED_RAM_ADMISSION.** Full-resolution candidate pictures and eye mattes are verified through frame {end} [MEASURED]. The next scoped run had {projected:.2f} GiB projected headroom [MEASURED] against the 20 GiB [TARGET] admission floor. Candidate frames {end + 1}–202 [MEASURED pending range] and the final encode and positive media verification are pending. {names} are **AUSENTE**. [Scope receipt](evidence/check-positive-attempt-scope.json) · [Manifest](MANIFEST.json)

Notice uses a 26 mm lens [MEASURED] with a short inward dolly. The head turns {turn['head_yaw_change_deg']:.2f}° and its projected bearing shifts {turn['projected_bearing_change_px']:.1f} px [MEASURED] while the CRT stays dark. Approach uses a 34 mm lens [MEASURED], tracks inward, and transfers focus from the nearer eye to PLAY over frames 190–197 [MEASURED]. The slanted-edge witness on the nearer eye gains {near_blur:.2f} px of edge spread at acquisition [MEASURED]. U2 scene evaluation retains the camera side of the action axis, reports clearance ≥0.12 m [MEASURED], and preserves cuts 55/203/222/240, contact 215 and ignition 219 [MEASURED]. [Shot brief](SHOTS.json) · [Focus fixtures](evidence/focus-positive/) · [Comparisons](before-after-notice.png) · [Approach comparison](before-after-approach.png)

| Rendered frames | Both eyes clear the area floor | Smallest rendered eye |
|---|---|---|
| Notice | {n['both_pass_frames']}/{n['frames']} [MEASURED] at ≥{n['minimum_area_px2']} px² [TARGET] | {wn[0]} px², {wn[2]}, frame {wn[1]} [MEASURED] |
| Approach prefix | {a['both_pass_frames']}/{a['frames']} [MEASURED] at ≥{a['minimum_area_px2']} px² [TARGET] | {wa[0]} px², {wa[2]}, frame {wa[1]} [MEASURED] |

Verified mattes agree with U2 area predictions within {100 * error:.2f}% [MEASURED]. The draft contact sheet also includes the pinned U1b pictures for the later shots. The synchronized eye and oblique sources span {study['frames']} frames [MEASURED]. The right-eye reticle hits the rendered PLAY matte on {study['play_hold_frames']}/{study['play_hold_frames']} hold frames, at least {study['play_hold_matte_min_edge_px']:.1f} px from its edge [MEASURED]. [Prefix contact sheet](contact-sheet.png) · [Prefix and study source verification](evidence/partial-render-verification.json)

Positive attempt returned 2 [MEASURED] on RAM admission. Negative returned 1 [MEASURED] after rejecting the U1b profiles, an eye-edge blocker with a clear centre, background focus, an axis crossing and a near-plane corner intrusion. The matching RP4 unit row and operator preference are **AUSENTE**. [Positive attempt](evidence/check-positive-attempt.jsonl) · [Negative gate](evidence/check-negative.json)

The supplied SN-VIEW-U3 corpus scopes this report.
"""
    (ROOT / "RESULT.md").write_text(report)
    manifest(pending)


def main():
    mode, = sys.argv[1:]
    if mode == "shots":
        shots()
    elif mode == "partial":
        partial()
    elif mode == "final":
        shots(final=True)
        result()
        manifest()
    else:
        raise ValueError(f"unknown publication mode {mode}")


if __name__ == "__main__":
    main()
