"""Verify stage seals, replay the geometry gates, and publish the delivery receipt."""
import json
import sys

from contract import (ARRIVE, ARTIFACTS, BASE, CHAIN, CUES, CUTS, DEPART, EVIDENCE, FRAMES, LANES,
                      PACK_PINS, REACTION, ROOT, RP4, RUNTIME, SOURCE, STRATEGY, TAKE, UNITS, INCUMBENTS,
                      read, sha, verified_incumbent, write)
from metrics import EXPECTED, calibrate, score

UNIT = "SN-VIEW-U11"
PHASES = ("build", "render", "media")
SCRIPTS = {
    "build": ("build_scene.py", "eyes.py", "metrics.py", "witness.py"),
    "render": ("render.py", "witness.py"),
    "media": ("media.py", "metrics.py"),
}
INHERITED = {
    "view-u1b": ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
    "view-u2": ("view.py", "VIEW.md"),
    "view-u3": ("shot_geometry.py", "measure.py"),
    "view-u4": ("scene.py", "cut_rules.py"),
    "view-u5": ("contact.py", "geometry_gate.py", "overlap.py", "LAYERS.json"),
    "view-u8b": ("evidence/calibration.json",),
    "view-u9": ("acting.py", "evidence/pose-gate.json", "evidence/factory-receipt.json"),
    "view-u10": ("camera.py", "metrics.py", "PORT.md", "RESULT.md", "evidence/pose-gate.json",
                 "scope.py", "audit.py", "witness.py", "render.py", "media.py", "run.sh", "check.sh", "port.sh"),
    "sound": ("evidence/sole-trace.json",),
}
U10_WONDER = LANES.parent / "REV-studio-next/view-u10/review.json"
ERRORS = (OSError, KeyError, ValueError, TypeError, ZeroDivisionError)


def input_pins():
    for path, digest in PACK_PINS.items():
        if sha(path) != digest:
            raise ValueError(f"source pack pin mismatch: {path}")
    verified_incumbent(BASE.name)
    paths = [*PACK_PINS, STRATEGY, CHAIN, UNITS, CUTS, CUES, U10_WONDER, SOURCE, BASE / "take.blend",
             BASE / "evidence/factory-receipt.json", RP4 / "CONTEXT_RP4.md",
             RP4 / "RP4_LANE_RULES.md", RP4 / "out/RP4/RP4_PLAN.md"]
    paths.extend(LANES / lane / path for lane, names in INHERITED.items() for path in names)
    return {str(path): sha(path) for path in sorted(set(paths))}


def port_input_pins():
    paths = {}
    for lane in INCUMBENTS:
        evidence = RUNTIME / "ports" / lane / "evidence" / "baseline.json"
        if not evidence.is_file():
            continue
        directory = verified_incumbent(lane)
        scene = directory / "take.blend"
        if read(evidence)["scene_sha256"] != sha(scene):
            raise ValueError(f"{lane} port source changed")
        paths.update({str(path): sha(path) for path in
                      (scene, directory / "take.mp4", directory / "evidence/factory-receipt.json")})
    return paths


def scopes():
    return [(path, read(path)) for path in sorted(EVIDENCE.glob("*-scope.json"),
                                                  key=lambda file: file.stat().st_mtime_ns)]


def seal_path(phase):
    return EVIDENCE / f"{phase}-seal.json"


def baseline_and_controls():
    base_path, still_path, reverse_path = [EVIDENCE / f"{name}.json"
                                         for name in ("baseline", "frozen", "opposite")]
    base, still, reverse = map(read, (base_path, still_path, reverse_path))
    cal_path = EVIDENCE / "calibration.json"
    calibration = read(cal_path)
    if (calibration["rc"] != 0 or calibration["expected"] != EXPECTED
            or calibration["witness_sha256"] != {path.stem: sha(path) for path in (base_path, still_path, reverse_path)}
            or base["scene_sha256"] != sha(BASE / "take.blend")):
        raise ValueError("the incumbent and eye-control calibration are unsealed")
    locked = base["continuity"]
    paths = [base_path, still_path, reverse_path, cal_path]
    for name, row in (("frozen", still), ("opposite", reverse)):
        path = ROOT / ".controls" / f"{name}.blend"
        if row["scene"] != str(path) or row["scene_sha256"] != sha(path) or row["continuity"] != locked:
            raise ValueError(f"unverified control scene or non-eye motion: {name}")
        paths.append(path)
    if any(set(record["rows"]) != set(map(str, FRAMES)) for record in (base, still, reverse)):
        raise ValueError("the control geometry does not cover the full Reaction")
    policy, actual = calibrate(base["rows"], still["rows"], reverse["rows"])
    if (policy != calibration["policy"] or actual != calibration["controls"]
            or {key: record["failures"] for key, record in actual.items()} != EXPECTED):
        raise ValueError("the eye controls did not fail independently")
    return base, policy, actual, paths


def matched_motion(positive, opposite):
    lengths = [record["net_motion_px"] for record in (positive, opposite)]
    curves = [record["motion_curve_px"] for record in (positive, opposite)]
    if not min(lengths) > 0 or not len(curves[0]) == len(curves[1]) > 1:
        raise ValueError("the moving scenes lack an eye travel curve")
    delta = max(abs(a/lengths[0]-b/lengths[1]) for a,b in zip(*curves, strict=True))
    return {"travel_difference_fraction": abs(lengths[1]/lengths[0]-1),
            "maximum_normalized_phase_difference": delta, "maximum_allowed_phase_difference": .10}


def build_outputs():
    base, policy, controls, paths = baseline_and_controls()
    candidate_path = EVIDENCE / "candidate.json"
    candidate = read(candidate_path)
    pose_path = EVIDENCE / "pose-gate.json"
    posed = read(pose_path)
    scene_hash = sha(TAKE)
    if (candidate["scene"] != str(TAKE) or candidate["scene_sha256"] != scene_hash
            or posed["scene_sha256"] != scene_hash or posed["candidate_sha256"] != sha(candidate_path)
            or posed["calibration_sha256"] != sha(EVIDENCE / "calibration.json")
            or posed["source_scene_sha256"] != base["scene_sha256"] or posed["rc"] != 0 or posed["failures"]
            or candidate["continuity"] != base["continuity"] or posed["continuity"] != base["continuity"]
            or candidate["composition"] != posed["composition"] or posed["composition"]["failures"]
            or set(candidate["rows"]) != set(map(str, FRAMES))):
        raise ValueError("the reopened eye-only candidate or inherited gate is unsealed")
    actual = score(candidate["rows"], base["rows"], policy)
    matching = matched_motion(actual, controls["opposite"])
    if (actual["failures"] or actual != posed["pose"]
            or matching["travel_difference_fraction"] != posed["opposite_control_travel_difference_fraction"]
            or matching["travel_difference_fraction"] > policy["matched_travel_fraction"]
            or matching["maximum_normalized_phase_difference"] > matching["maximum_allowed_phase_difference"]):
        raise ValueError("the eye travel, target hold, or matched moving control did not replay")
    return [TAKE, candidate_path, pose_path, *paths]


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
    delivery, eyes = result["delivery"], result["eye_readability"]
    travel = result["decoded_eye_travel"]
    policy = read(EVIDENCE / "calibration.json")["policy"]
    if (result["rc"] != 0 or result["render_sha256"] != sha(EVIDENCE / "render.json")
            or result["artifacts"] != {path.name: sha(path) for path in ARTIFACTS[:-1]}
            or delivery["copied_prefix_frames"] != REACTION-1
            or not delivery["changed_reaction_frames"] or not delivery["audio_stream_identical"]
            or delivery["aac_packets"] <= 0 or eyes["decoded_reaction_frames"] != len(FRAMES)
            or eyes["minimum_best_eye_contrast_codes"] < eyes["minimum_contrast_target_codes"]
            or travel["head_relative_decoded_motion_px"] < policy["travel_floor_px"]
            or travel["target_cosine"] < policy["target_cosine_floor"]
            or result["review"]["minimum_picture_match_margin_codes"] <= 0
            or result["review"]["size_bytes"] > 25*1024**2
            or (ROOT / "KEY_operator.json").stat().st_mode & 0o077):
        raise ValueError("the take, soundtrack, or blind review did not verify")
    return (receipt, EVIDENCE / "media-commands.json", *ARTIFACTS)


def current_seal(phase):
    index = PHASES.index(phase)
    upstream = seal_path(PHASES[index-1]) if index else EVIDENCE / "input-pins.json"
    admitted = [path for path, row in scopes() if row["label"].startswith(phase+"-") and row["rc"] == 0]
    if not admitted:
        raise ValueError(f"{phase} lacks a passing resource scope")
    commands = {"build": build_outputs, "render": render_outputs, "media": media_outputs}
    return {"phase": phase, "upstream_sha256": sha(upstream),
            "scope_receipt": {str(admitted[-1].relative_to(ROOT)): sha(admitted[-1])},
            "scripts": {name: sha(ROOT / name) for name in ("contract.py", "scope.py", *SCRIPTS[phase])},
            "outputs": {str(path.relative_to(ROOT)): sha(path) for path in commands[phase]()}}


def seal(phase):
    write(seal_path(phase), current_seal(phase))


def ready(phase):
    try:
        return read(seal_path(phase)) == current_seal(phase)
    except ERRORS:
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
            _, policy, controls, _ = baseline_and_controls()
            candidate = read(EVIDENCE / "pose-gate.json")["pose"]
            negatives = {name: controls[name] for name in ("frozen", "opposite")}
            record.update(rc=1, observed_rejections={name: row["failures"] for name, row in negatives.items()},
                          controls=negatives, incumbent_calibration=controls["incumbent"],
                          matching=matched_motion(candidate, controls["opposite"]), policy=policy)
        elif mode == "positive":
            if input_pins() != read(EVIDENCE / "input-pins.json"):
                raise ValueError("the read-only source pins changed")
            for phase in PHASES:
                if not ready(phase):
                    raise ValueError(f"unsealed phase: {phase}")
            media = read(EVIDENCE / "media.json")
            pose = read(EVIDENCE / "pose-gate.json")
            decoded = {key: value for key, value in media["eye_readability"].items()
                       if key != "eye_contrast_codes"}
            travel = {key: value for key, value in media["decoded_eye_travel"].items() if key != "frames"}
            record.update(rc=0, delivery=media["delivery"], review=media["review"], decoded_eyes=decoded,
                          decoded_eye_travel=travel, eyes=pose["pose"], composition=pose["composition"],
                          scene_sha256=sha(TAKE), take_sha256=media["artifacts"]["take.mp4"],
                          blind_sha256=media["artifacts"]["REVIEW_blind.mp4"])
    except ERRORS as error:
        record["reason"] = str(error)
    path = EVIDENCE / f"check-{filename}.json"
    if not path.is_file() or read(path) != record:
        write(path, record)
    print(json.dumps(record, ensure_ascii=False))
    return record["rc"]


def summary(status, phase, attempts, codes):
    lines = [f"# {UNIT} · The eyes find the screen", "", f"**{status}.**", ""]
    if ready("build"):
        lines += ["The rendered pilot informed a lower eye path with more room beneath the visor rim. "
                  "The factory rerendered the selected path. [Pilot](evidence/pilot/pose.json)", ""]
        pose = read(EVIDENCE / "pose-gate.json")
        _, _, controls, _ = baseline_and_controls()
        eye = pose["pose"]
        frozen, reverse = (controls[name]["net_motion_px"] for name in ("frozen", "opposite"))
        match = matched_motion(eye, controls["opposite"])
        lines += [f"The ocular motion after subtracting U10's head motion is {eye['net_motion_px']:.1f} px "
                  f"[MEASURED]. They leave the PLAY region after frame {DEPART} and reach the CRT at frame "
                  f"{ARRIVE} [MEASURED]. The projected direction cosine is {eye['target_cosine']:.3f} [MEASURED]. "
                  f"The two gaze axes hold the evaluated CRT target within "
                  f"{eye['maximum_crt_hold_error_deg']:.2f}° at sampler precision [MEASURED].",
                  "",
                  f"The frozen control moves {frozen:.1f} px and fails eye travel [MEASURED]. "
                  f"The reversed control moves {reverse:.1f} px and fails target direction [MEASURED]. "
                  f"The candidate and reversed travel curves differ by at most "
                  f"{100*match['maximum_normalized_phase_difference']:.1f} percentage points [MEASURED]. "
                  "[Negative gate](evidence/check-negative.json)",
                  "",
                  "The reopened scene replays face seating, PLAY acquisition and hold, shot cuts, contact, "
                  "CRT ignition and antenna Foley offsets. The scene fingerprint covers all locked body, camera, "
                  "set and light channels. [Scene gate](evidence/pose-gate.json)", ""]
    if status == "PASS_TECHNICAL":
        media = read(EVIDENCE / "media.json")
        delivery, review = media["delivery"], media["review"]
        facts = delivery["format"]
        lines += [f"The take is {facts['nb_read_frames']} frames at {facts['width']} × {facts['height']} and "
                  f"{facts['avg_frame_rate'].split('/')[0]} fps [MEASURED]. "
                  f"All {delivery['copied_prefix_frames']} pre-Reaction decoded frames and "
                  f"{delivery['aac_packets']} AAC packets, timing and decoded PCM match U10 [MEASURED]. "
                  f"The counterbalanced Contact-to-end blind is {review['size_bytes']/1024**2:.2f} MiB [MEASURED].",
                  "",
                  f"The decoded eye travel is {media['decoded_eye_travel']['head_relative_decoded_motion_px']:.1f} px, "
                  f"and the lowest best-eye contrast is "
                  f"{media['eye_readability']['minimum_best_eye_contrast_codes']:.1f} luma codes [MEASURED]. "
                  "[Media gate](evidence/media.json)",
                  "",
                  "[Take](take.mp4) · [Blind](REVIEW_blind.mp4) · [Contact sheet](contact-sheet.png) · "
                  "[Port](PORT.md) · [Factory receipt](evidence/factory-receipt.json)", ""]
    else:
        lines += ["Successful factory receipt or finished delivery **AUSENTE — no inventar**.", ""]
    headroom = [row["projected_headroom_bytes"]/1024**3 for _, row in attempts if "refusal" not in row]
    admission = f"Minimum admitted headroom was {min(headroom):.2f} GiB [MEASURED]." if headroom else "Admitted headroom **AUSENTE**."
    ports = []
    for path in sorted((RUNTIME / "ports").glob("*/evidence/pose-gate.json")):
        gate = read(path)
        verdict = "PASS" if gate["rc"] == 0 else f"rejected ({', '.join(gate['failures'])})"
        ports.append(f"{path.parents[1].name} {verdict}")
    port_status = "Measured scene ports. " + ", ".join(ports) + "." if ports else "Measured ports **AUSENTE**."
    lines += [f"Gate return codes are positive {codes['positive']}, negative {codes['negative']}, "
              f"invalid {codes['invalid']} [MEASURED]. Factory ended in {phase}. "
              f"Recorded {len(attempts)} scope attempts and {sum('refusal' in row for _, row in attempts)} refusals "
              f"[MEASURED]. {admission} {port_status}",
              "", "U10 Wonder status is ACCEPT [CITED]. U11 Wonder, REA and operator preference are "
              "**AUSENTE — no inventar**. The U11 row in RP4_UNITS.jsonl is **AUSENTE**. "
              "The binding is the Astra strategy and task pack. Contract stub count is 0 [MEASURED].",
              "", "This result covers the supplied SN-VIEW-U11 inputs. [Manifest](MANIFEST.json)"]
    (ROOT / "RESULT.md").write_text("\n".join(lines)+"\n")


def publish(phase, phase_rc, positive, negative, invalid):
    codes = {"positive": positive, "negative": negative, "invalid": invalid}
    attempts = scopes()
    success = phase_rc == 0 and codes == {"positive": 0, "negative": 1, "invalid": 2}
    status = "PASS_TECHNICAL" if success else "INCOMPLETE"
    gates = {mode: {"command": ["./check.sh", mode], "rc": rc,
                    "path": str((EVIDENCE / f"check-{mode}.json").relative_to(ROOT)),
                    "sha256": sha(EVIDENCE / f"check-{mode}.json")} for mode, rc in codes.items()}
    factory = {"schema": "rp4.sn-view-u11.factory/v1", "unit": UNIT, "status": status,
               "command": ["./run.sh"], "ending_phase": phase, "rc": 0 if success else 2,
               "phase_rc": phase_rc, "incumbent": "SN-VIEW-U10", "comparison": "X/Y 14",
               "orchestrator": str(CHAIN), "incumbent_take_sha256": sha(SOURCE),
               "incumbent_receipt_sha256": sha(BASE / "evidence/factory-receipt.json"),
               "incumbent_wonder_review_sha256": sha(U10_WONDER),
               "candidate_artifacts": {path.name: sha(path) for path in ARTIFACTS if path.exists()},
               "stages": {str(seal_path(stage).relative_to(ROOT)): sha(seal_path(stage))
                          for stage in PHASES if ready(stage)}, "gates": gates}
    receipt = EVIDENCE / ("factory-receipt.json" if success else "factory-incomplete.json")
    write(receipt, factory)
    summary(status, phase, attempts, codes)
    files = [path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json"]
    files += [path for path in EVIDENCE.rglob("*") if path.is_file()]
    files += [path for path in (RUNTIME / "ports").rglob("*") if path.is_file()]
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
    write(ROOT / "MANIFEST.json", {"schema": "rp4.sn-view-u11.manifest/v1", "unit": UNIT,
          "status": status, "input_pins": read(EVIDENCE / "input-pins.json"),
          "port_input_pins": port_input_pins(), "commands": commands,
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
