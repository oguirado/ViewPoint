"""Verify stage seals, replay controls, and bind the review to the factory receipt."""
import json
import sys

from contract import (ARTIFACTS, BASE, CUES, CUTS, EVIDENCE, FRAMES, INCUMBENTS, LANES,
                      PACK_PINS, REACTION, ROOT, RP4, RUNTIME, SOURCE, STRATEGY, TAKE,
                      read, sha, verified_incumbent, write)
from metrics import score_shot

UNIT = "SN-VIEW-U10"
PHASES = ("build", "render", "media")
SCRIPTS = {
    "build": ("camera.py", "build_scene.py", "witness.py"),
    "render": ("render.py", "camera.py"),
    "media": ("media.py", "metrics.py"),
}
INHERITED = {
    "view-u1b": ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
    "view-u2": ("view.py", "VIEW.md"),
    "view-u3": ("shot_geometry.py", "measure.py"),
    "view-u4": ("scene.py", "cut_rules.py"),
    "view-u5": ("contact.py", "geometry_gate.py", "overlap.py", "LAYERS.json"),
    "view-u6": ("evidence/scene-check.json",),
    "view-u8b": ("evidence/lighting.json", "evidence/calibration.json"),
    "view-u9": ("evidence/pose-gate.json",),
    "sound": ("evidence/sole-trace.json",),
}
EXPECTED = {"restored_incumbent": ["shot_scale"], "crossed_eyeline": ["screen_direction"]}


def input_pins():
    for path, digest in PACK_PINS.items():
        if sha(path) != digest:
            raise ValueError(f"source pack pin mismatch: {path}")
    plan = RP4 / "out/RP4"
    paths = [*PACK_PINS, STRATEGY, CUTS, CUES, RP4 / "CONTEXT_RP4.md",
             RP4 / "RP4_LANE_RULES.md", plan / "RP4_PLAN.md", plan / "RP4_UNITS.jsonl",
             RP4 / "tools/unit_chain2.sh"]
    for lane in INCUMBENTS:
        directory = verified_incumbent(lane)
        paths.extend(directory / name for name in ("take.blend", "take.mp4", "RESULT.md",
                                                   "evidence/factory-receipt.json"))
    paths.extend(LANES / lane / path for lane, names in INHERITED.items() for path in names)
    return {str(path): sha(path) for path in sorted(set(paths))}


def scopes():
    return [(path, read(path)) for path in sorted(EVIDENCE.glob("*-scope.json"),
                                               key=lambda file: file.stat().st_mtime_ns)]


def seal_path(phase):
    return EVIDENCE / f"{phase}-seal.json"


def baseline_and_controls():
    base_path, cross_path = (EVIDENCE / f"{name}.json" for name in ("baseline", "crossed"))
    base, cross = read(base_path), read(cross_path)
    cross_blend = RUNTIME / f"{BASE.name}-crossed.blend"
    cal_path = EVIDENCE / "calibration.json"
    calibration = read(cal_path)
    if (calibration["rc"] != 0 or calibration["baseline_sha256"] != sha(base_path)
            or calibration["crossed_sha256"] != sha(cross_path)
            or base["scene_sha256"] != sha(BASE / "take.blend") or cross["scene_sha256"] != sha(cross_blend)):
        raise ValueError("the incumbent and reflected camera controls are unsealed")
    if any(set(record["rows"]) != set(map(str, FRAMES)) for record in (base, cross)):
        raise ValueError("control does not cover the full Reaction shot")
    policy = calibration["policy"]
    actual = {name: score_shot(record["rows"], base["rows"], policy)
              for name, record in (("restored_incumbent", base), ("crossed_eyeline", cross))}
    if (actual != calibration["controls"] or calibration["expected"] != EXPECTED
            or {key: record["failures"] for key, record in actual.items()} != EXPECTED):
        raise ValueError("camera controls did not fail independently")
    return base, calibration, actual


def build_outputs():
    base, calibration, controls = baseline_and_controls()
    candidate_path = EVIDENCE / "candidate.json"
    candidate = read(candidate_path)
    pose_path = EVIDENCE / "pose-gate.json"
    posed = read(pose_path)
    scene_hash = sha(TAKE)
    if (candidate["scene_sha256"] != scene_hash or posed["scene_sha256"] != scene_hash
            or posed["candidate_sha256"] != sha(candidate_path)
            or posed["calibration_sha256"] != sha(EVIDENCE / "calibration.json")
            or posed["source_scene_sha256"] != base["scene_sha256"]
            or posed["rc"] != 0 or posed["failures"] or posed["continuity"] != base["locked"]
            or set(candidate["rows"]) != set(map(str, FRAMES))):
        raise ValueError("the reopened candidate and camera-only gate are unsealed")
    measured = score_shot(candidate["rows"], base["rows"], calibration["policy"])
    cross_area = controls["crossed_eyeline"]["median_visor_area_px2"]
    delta = abs(cross_area/measured["median_visor_area_px2"]-1)
    if (measured["failures"] or measured != posed["pose"] or delta != posed["control_area_difference_fraction"]
            or delta > calibration["policy"]["matched_control_area_fraction"]):
        raise ValueError("the positive scale, direction, or matched control scale did not replay")
    return (TAKE, candidate_path, pose_path, EVIDENCE / "baseline.json", EVIDENCE / "crossed.json",
            EVIDENCE / "calibration.json", RUNTIME / f"{BASE.name}-crossed.blend")


def render_outputs():
    receipt = EVIDENCE / "render.json"
    result = read(receipt)
    scene_hash = sha(TAKE)
    if (result["rc"] != 0 or result["scene_sha256"] != scene_hash
            or set(map(int, result["frames"])) != set(FRAMES)):
        raise ValueError("Reaction renders are incomplete or belong to a different scene")
    paths = [receipt]
    for frame in FRAMES:
        path = EVIDENCE / "render" / f"{frame:04d}.json"
        row = read(path)
        png = RUNTIME / "renders" / f"{frame:04d}.png"
        if (row["png"] != str(png.relative_to(ROOT)) or row["frame"] != frame
                or result["frames"][str(frame)] != sha(path) or row["scene_sha256"] != scene_hash
                or row["render_sha256"] != sha(ROOT / "render.py")
                or row["png_sha256"] != sha(png) or "llvmpipe" not in row["renderer"]):
            raise ValueError(f"unverified rendered frame {frame}")
        paths.extend((path, png))
    return paths


def media_outputs():
    receipt = EVIDENCE / "media.json"
    result = read(receipt)
    media_artifacts = ARTIFACTS[:-1]
    delivery = result["delivery"]
    eyes = result["eye_readability"]
    if (result["rc"] != 0 or result["render_sha256"] != sha(EVIDENCE / "render.json")
            or result["artifacts"] != {path.name: sha(path) for path in media_artifacts}
            or delivery["copied_prefix_frames"] != REACTION-1
            or delivery["changed_reaction_frames"] != list(FRAMES)
            or not delivery["audio_stream_identical"] or delivery["aac_packets"] <= 0
            or eyes["decoded_reaction_frames"] != len(FRAMES)
            or eyes["minimum_best_eye_contrast_codes"] < eyes["minimum_contrast_target_codes"]
            or not result["review"]["minimum_picture_match_margin_codes"] > 0
            or result["review"]["size_bytes"] > 25*1024**2
            or (ROOT / "KEY_operator.json").stat().st_mode & 0o077):
        raise ValueError("the take, soundtrack, or blind review did not verify")
    return (receipt, EVIDENCE / "media-commands.json", *ARTIFACTS)


def current_seal(phase):
    index = PHASES.index(phase)
    upstream = seal_path(PHASES[index-1]) if index else EVIDENCE / "input-pins.json"
    admitted = [path for path, row in scopes() if row["label"].startswith(phase+"-") and row["rc"] == 0]
    if not admitted:
        raise ValueError(f"{phase} lacks a successful resource scope")
    commands = {"build": build_outputs, "render": render_outputs, "media": media_outputs}
    archived_sources = {}
    archived_paths = []
    if phase == "build" and admitted[-1].name == "build-4-scope.json":
        archived_paths = sorted((RUNTIME / "u9-build-code").glob("*.py"))
        if {path.name for path in archived_paths} != {"build_scene.py", "witness.py"}:
            raise ValueError("the U9 production source snapshot is incomplete")
        archived_sources = {str(path.relative_to(ROOT)): sha(path) for path in archived_paths}
    return {"phase": phase, "upstream_sha256": sha(upstream),
            "initial_build_source_snapshot": archived_sources,
            "scope_receipt": {str(admitted[-1].relative_to(ROOT)): sha(admitted[-1])},
            "scripts": {name: sha(ROOT / name) for name in ("contract.py", "scope.py", *SCRIPTS[phase])},
            "outputs": {str(path.relative_to(ROOT)): sha(path) for path in (*commands[phase](), *archived_paths)}}


def seal(phase):
    write(seal_path(phase), current_seal(phase))


def ready(phase):
    try:
        return read(seal_path(phase)) == current_seal(phase)
    except (OSError, KeyError, ValueError, TypeError):
        return False


def check(mode):
    record = {"rc": 2, "mode": mode}
    filename = mode if mode in ("positive", "negative") else "invalid"
    if filename == "invalid":
        record = {"rc": 2, "mode": "invalid", "reason": "expected positive or negative"}
    try:
        if mode == "negative":
            if not ready("build"):
                raise ValueError("build and controls are unsealed")
            _, calibration, controls = baseline_and_controls()
            area_delta = read(EVIDENCE / "pose-gate.json")["control_area_difference_fraction"]
            record.update(rc=1, observed_rejections=EXPECTED, controls=controls,
                          matched_control_area_difference_fraction=area_delta,
                          policy=calibration["policy"])
        elif mode == "positive":
            if input_pins() != read(EVIDENCE / "input-pins.json"):
                raise ValueError("the read-only source pins changed")
            for phase in PHASES:
                if not ready(phase):
                    raise ValueError(f"unsealed phase: {phase}")
            media = read(EVIDENCE / "media.json")
            pose = read(EVIDENCE / "pose-gate.json")
            eye_witness = {key: value for key, value in media["eye_readability"].items()
                           if key != "eye_contrast_codes"}
            record.update(rc=0, delivery=media["delivery"], review=media["review"], decoded_eyes=eye_witness,
                          camera=pose["pose"], composition=pose["composition"],
                          scene_sha256=sha(TAKE), take_sha256=media["artifacts"]["take.mp4"])
    except (OSError, KeyError, ValueError, TypeError, ZeroDivisionError) as error:
        record["reason"] = str(error)
    path = EVIDENCE / f"check-{filename}.json"
    if not path.is_file() or read(path) != record:
        write(path, record)
    print(json.dumps(record, ensure_ascii=False))
    return record["rc"]


def summary(status, phase, attempts, codes):
    lines = [f"# {UNIT} · Reaction close-up", "", f"**{status}.**", ""]
    if ready("build"):
        pose = read(EVIDENCE / "pose-gate.json")
        measured, composition = pose["pose"], pose["composition"]
        lines += [f"The visor is {measured['cut_visor_gain']:.2f}× larger at the cut and "
                  f"{measured['median_visor_gain']:.2f}× in median projected area [MEASURED]. "
                  f"Both eye centers are readable in {composition['frames_with_both_readable_eyes']} "
                  f"Reaction frames, with at least {composition['minimum_visible_shoulder_span_px']:.0f} px "
                  "of visible shoulder span [MEASURED]. "
                  f"The camera clears the CRT eyeline by at least {measured['minimum_axis_m']:.3f} m [MEASURED].",
                  "",
                  "The reopened scene replayed face seating, PLAY gaze, both U4 cuts, contact, "
                  "CRT ignition and the antenna Foley offsets. The scene fingerprint matched U9 "
                  "across the pose, lighting, set, and earlier cameras. [Camera gate](evidence/pose-gate.json)",
                  "",
                  f"The restored camera failed shot scale. The opposite-side camera failed screen direction "
                  f"at a median visor area within {100*pose['control_area_difference_fraction']:.6f}% of the "
                  "candidate [MEASURED]. [Negative gate](evidence/check-negative.json)", ""]
    if status == "PASS_TECHNICAL":
        media = read(EVIDENCE / "media.json")
        delivery, review = media["delivery"], media["review"]
        facts = delivery["format"]
        lines += [f"The take contains {facts['nb_read_frames']} frames at {facts['width']} × {facts['height']} "
                  f"and {facts['avg_frame_rate'].split('/')[0]} fps [MEASURED]. "
                  f"All {delivery['copied_prefix_frames']} frames before Reaction match U9 pixel for pixel. "
                  f"All {delivery['aac_packets']} AAC packets, their timing and decoded PCM match U9 [MEASURED]. "
                  f"The counterbalanced Contact-to-end review is {review['size_bytes']/1024**2:.2f} MiB [MEASURED].",
                  "",
                  f"The weaker frame still has an eye {media['eye_readability']['minimum_best_eye_contrast_codes']:.1f} "
                  "luma codes above the visor median in the decoded take [MEASURED]. [Media gate](evidence/media.json)",
                  "",
                  "[Take](take.mp4) · [Blind review](REVIEW_blind.mp4) · [Reaction contact sheet](contact-sheet.png) · "
                  "[Factory receipt](evidence/factory-receipt.json) · [Port procedure](PORT.md)", ""]
    else:
        lines += ["Successful factory receipt or finished delivery **AUSENTE — no inventar**.", ""]
    headroom = [row["projected_headroom_bytes"]/1024**3 for _, row in attempts if "refusal" not in row]
    admission = f"Minimum admitted headroom was {min(headroom):.2f} GiB [MEASURED]." if headroom else "Admitted headroom **AUSENTE**."
    ports = [lane for lane in INCUMBENTS[1:] if (RUNTIME / "ports" / lane / "evidence/pose-gate.json").is_file()
             and read(RUNTIME / "ports" / lane / "evidence/pose-gate.json")["rc"] == 0]
    port_status = ("Camera-port scene gates passed for " + " and ".join(ports) + ".") if ports else "Measured port scene gates **AUSENTE**."
    lines += [f"Gate return codes are positive {codes['positive']}, negative {codes['negative']}, "
              f"invalid {codes['invalid']} [MEASURED]. Factory ended in {phase}. "
              f"Recorded {len(attempts)} scope attempts and {sum('refusal' in row for _, row in attempts)} refusals "
              f"[MEASURED]. {admission} {port_status}",
              "", "Muse Wonder acceptance and operator preference for U10 are **AUSENTE — no inventar** at handoff.",
              "", "This result covers the supplied SN-VIEW-U10 inputs. [Manifest](MANIFEST.json)"]
    (ROOT / "RESULT.md").write_text("\n".join(lines)+"\n")


def publish(phase, phase_rc, positive, negative, invalid):
    codes = {"positive": positive, "negative": negative, "invalid": invalid}
    attempts = scopes()
    success = phase_rc == 0 and codes == {"positive": 0, "negative": 1, "invalid": 2}
    status = "PASS_TECHNICAL" if success else "INCOMPLETE"
    gates = {mode: {"command": ["./check.sh", mode], "rc": rc,
                    "path": str((EVIDENCE / f"check-{mode}.json").relative_to(ROOT)),
                    "sha256": sha(EVIDENCE / f"check-{mode}.json")} for mode, rc in codes.items()}
    factory = {"schema": "rp4.sn-view-u10.factory/v1", "unit": UNIT, "status": status,
               "command": ["./run.sh"], "ending_phase": phase, "rc": 0 if success else 2,
               "phase_rc": phase_rc, "incumbent": "SN-VIEW-U9", "comparison": "X/Y 13",
               "orchestrator": str(RP4 / "tools/unit_chain2.sh"),
               "incumbent_take_sha256": sha(SOURCE),
               "incumbent_receipt_sha256": sha(BASE / "evidence/factory-receipt.json"),
               "candidate_artifacts": {path.name: sha(path) for path in ARTIFACTS if path.exists()},
               "stages": {str(seal_path(stage).relative_to(ROOT)): sha(seal_path(stage))
                          for stage in PHASES if ready(stage)}, "gates": gates}
    receipt = EVIDENCE / ("factory-receipt.json" if success else "factory-incomplete.json")
    write(receipt, factory)
    summary(status, phase, attempts, codes)
    files = [path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json"]
    files += [path for path in EVIDENCE.rglob("*") if path.is_file()]
    files += [path for path in (RUNTIME / "ports").rglob("*") if path.is_file()]
    files += [path for path in RUNTIME.glob("view-*-crossed.blend") if path.is_file()]
    for stage in PHASES:
        if ready(stage):
            files += [ROOT / key for key in read(seal_path(stage))["outputs"]]
    commands = [{"command": ["./run.sh"], "rc": factory["rc"]}, *[row for _, row in attempts], *gates.values()]
    static = EVIDENCE / "static.json"
    if static.is_file():
        commands.append({"command": ["python3", "-B", "audit.py"], "rc": read(static)["rc"],
                         "path": str(static.relative_to(ROOT))})
    media_commands = EVIDENCE / "media-commands.json"
    if media_commands.is_file():
        commands += read(media_commands)
    write(ROOT / "MANIFEST.json", {"schema": "rp4.sn-view-u10.manifest/v1", "unit": UNIT,
          "status": status, "input_pins": read(EVIDENCE / "input-pins.json"), "commands": commands,
          "files": {str(path.relative_to(ROOT)): sha(path) for path in sorted(set(files))},
          "factory_receipt": str(receipt.relative_to(ROOT))})
    print(json.dumps({"status": status, "rc": factory["rc"], "ending_phase": phase}))
    return factory["rc"]


def main(args):
    match args:
        case ["pin"]:
            path = EVIDENCE / "input-pins.json"
            pins = input_pins()
            if path.is_file() and read(path) != pins:
                raise ValueError("read-only inputs changed across factory runs")
            if not path.is_file():
                write(path, pins)
        case ["seal", phase] if phase in PHASES:
            seal(phase)
        case ["ready", phase] if phase in PHASES:
            return 0 if ready(phase) else 1
        case ["check", mode]:
            return check(mode)
        case ["publish", phase, *codes] if len(codes) == 4:
            return publish(phase, *map(int, codes))
        case _:
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
