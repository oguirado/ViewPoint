"""Validate stage receipts, replay the contrasts, and bind the factory outputs."""
import json
from pathlib import Path
import sys
import time

from contract import (ARTIFACTS, BASE, CALIBRATION_FRAMES, DECISION, EARLY_FRAMES, EVIDENCE, EVENT,
                      FRAMES, LAST, PACK, REVERSE_FRAMES, ROOT, SOURCE, TAKE, U6, U8, VIDEO,
                      WITNESS_FRAMES, input_pins, read, sha, verify_inherited, write)
from measurements import REASON, rows_for, score_direction, score_onset, score_surfaces

UNIT = "SN-VIEW-U8B"
SCRIPTS = {"probe": ("probe.py",), "build": ("scene.py", "contract.py"),
           "controls": ("render.py", "scene.py", "contract.py"), "calibration": ("measurements.py",),
           "render": ("render.py", "scene.py", "contract.py"), "media": ("media.py", "measurements.py")}
FILES = {"probe": "incumbent-probe.json", "build": "build.json", "controls": "controls.json",
         "calibration": "calibration.json", "render": "delivery.json", "media": "media.json"}
POSITIONS = tuple(FILES)
CONTEXT = {"ctx.md": "81e7d3174c206748449c83150f81ea88514ef9f610fd6ed30b06d4732648d812",
           "wave/oneshot-inputs/task.md": "68a472c19dceaa9f3c8dead1e5182616c332f0f020e4a80f163867ed83011757"}


def hashes(paths):
    return {str(path.relative_to(ROOT)): sha(path) for path in paths}


def pin():
    verify_inherited()
    path = EVIDENCE / "input-pins.json"
    current = input_pins()
    if any(current[str(PACK / name)] != digest for name, digest in CONTEXT.items()):
        raise ValueError("pack inputs disagree with the supplied digests")
    if path.exists() and read(path) != current:
        raise ValueError("input pins changed since this factory attempt began")
    if not path.exists():
        write(path, current)
    return current


def scopes():
    return [read(path) | {"receipt": str(path.relative_to(ROOT))} for path in
            sorted(EVIDENCE.glob("*-scope.json"), key=lambda p: p.stat().st_mtime_ns)]


def stage_output(stage):
    primary = EVIDENCE / FILES[stage]
    row = read(primary)
    outputs = [primary]
    if stage == "probe":
        if row["render"] != ["BLENDER_EEVEE", 24, True] or str(EVENT) not in row["frames"]:
            raise ValueError("incumbent probe incomplete")
        return outputs
    if row["rc"] != 0:
        raise ValueError(f"{stage} receipt did not pass")
    if stage == "build":
        if row["source_sha256"] != sha(BASE) or row.get("build_script_sha256") != sha(ROOT / "scene.py"):
            raise ValueError("the scene or build script changed since the saved build")
        for record in row["scenes"].values():
            path = ROOT / record["path"]
            if sha(path) != record["sha256"]:
                raise ValueError("scene changed after build")
            outputs.append(path)
    if stage in ("controls", "render"):
        if row["build_sha256"] != sha(EVIDENCE / "build.json"):
            raise ValueError("render does not bind build")
        wanted = ({"incumbent": CALIBRATION_FRAMES, "early": EARLY_FRAMES,
                   "reverse": REVERSE_FRAMES, "budget": WITNESS_FRAMES} if stage == "controls"
                  else {"candidate": tuple(f for f in FRAMES if f not in WITNESS_FRAMES)})
        scenes = read(EVIDENCE / "build.json")["scenes"]
        for label, frames in wanted.items():
            records = rows_for(row, label)
            if set(records) != set(frames):
                raise ValueError(f"{label} render frame set changed")
            sequence = "candidate" if label == "budget" else label
            scene_hash = sha(BASE) if label == "incumbent" else scenes[sequence]["sha256"]
            code = hashes(ROOT / name for name in SCRIPTS[stage])
            for frame, record in records.items():
                if record["scene_sha256"] != scene_hash or record["code"] != code:
                    raise ValueError(f"{label} frame {frame} render provenance changed")
                outputs.append(ROOT / row["rows"][label][str(frame)])
    if stage == "calibration":
        if row["controls_sha256"] != sha(EVIDENCE / "controls.json") or row["build_sha256"] != sha(EVIDENCE / "build.json"):
            raise ValueError("calibration does not bind measured controls")
        preflight = EVIDENCE / "lighting-before-delivery.json"
        report = read(preflight)
        if report["calibration_sha256"] != sha(primary):
            raise ValueError("candidate preflight used different thresholds")
        outputs.append(preflight)
        for witness in row["exposure_mean_match"].values():
            path = ROOT / witness["image"]
            if sha(path) != witness["sha256"]:
                raise ValueError("exposure control image changed")
            outputs.append(path)
    if stage == "media":
        checks = {"take.mp4": "candidate_sha256", "take.blend": "candidate_blend_sha256",
                  "REVIEW_blind.mp4": "review_sha256", "KEY_operator.json": "key_sha256",
                  "contact-sheet.png": "sheet_sha256", "evidence/lighting.json": "lighting_sha256"}
        for label, field in checks.items():
            if sha(ROOT / label) != row[field]:
                raise ValueError(f"media hash mismatch for {label}")
            outputs.append(ROOT / label)
        take = row["take"]
        if (row["lighting_rc"] != 0 or not take["audio_stream_identical"]
                or take["format"]["nb_read_frames"] != str(LAST) or take["copied_prefix_frames"] != EVENT-1):
            raise ValueError("delivery media receipt lacks passing lighting, format, audio or picture verification")
    return outputs


def seal_path(stage):
    return EVIDENCE / f"{stage}-seal.json"


def stage_data(stage):
    dependency = POSITIONS.index(stage)-1
    source_seal = seal_path(POSITIONS[dependency]) if dependency >= 0 else None
    if source_seal is not None and not source_seal.is_file():
        raise FileNotFoundError(source_seal)
    files = stage_output(stage)
    accepted_scopes = []
    if stage != "calibration":
        accepted_scopes = [row for row in scopes() if row["label"].startswith(stage + "-") and row["rc"] == 0]
        if not accepted_scopes:
            raise ValueError(f"no admitted successful {stage} scope")
    stamp = {"stage": stage, "rc": 0, "outputs": hashes(files),
             "code": hashes(ROOT / filename for filename in SCRIPTS[stage]),
             "inputs_sha256": sha(EVIDENCE / "input-pins.json"),
             "dependency_sha256": sha(source_seal) if source_seal is not None else None,
             "scope": hashes([ROOT / accepted_scopes[-1]["receipt"]]) if accepted_scopes else {}}
    return stamp


def ready(stage):
    path = seal_path(stage)
    if not path.is_file():
        return False
    return read(path) == stage_data(stage)


def seal(stage):
    value = stage_data(stage)
    write(seal_path(stage), value)


def controls_check():
    data = read(EVIDENCE / "calibration.json")
    evaluated = read(EVIDENCE / "build.json")["evaluated"]
    thresholds = data["thresholds"]
    rejections = {
        "exposure": score_surfaces(data["whole_frame"], thresholds)["failures"],
        "reverse": score_direction(evaluated["reverse"], thresholds)["failures"],
        "early": score_onset(data["early"], evaluated["early"], thresholds)["failures"]
    }
    if rejections != {name: [reason] for name, reason in REASON.items()}:
        raise ValueError(f"named controls did not fail cleanly: {rejections}")
    return rejections


def run_check(mode):
    checks = EVIDENCE / f"check-{mode}.json"
    cmd = ["./check.sh", mode]
    if mode == "invalid":
        write(checks, {"command": cmd, "rc": 2, "message": "invalid mode"})
        return 2
    try:
        if mode not in ("positive", "negative"):
            return 2
        if input_pins() != read(EVIDENCE / "input-pins.json"):
            raise ValueError("incumbent inputs changed")
        through = "media" if mode == "positive" else "calibration"
        for stage in POSITIONS[:POSITIONS.index(through)+1]:
            if not ready(stage):
                raise ValueError(f"{stage} is unsealed or stale")
        controls = controls_check()
        if mode == "negative":
            write(checks, {"command": cmd, "rc": 1, "negative_violations": controls})
            print(json.dumps(controls))
            return 1
        evidence = read(EVIDENCE / "lighting.json")
        if evidence["rc"] != 0 or evidence["candidate_violations"]:
            raise ValueError(f"candidate gate failed: {evidence['candidate_violations']}")
        if evidence["calibration_sha256"] != sha(EVIDENCE / "calibration.json"):
            raise ValueError("candidate used a different calibration")
        write(checks, {"command": cmd, "rc": 0, "negative_violations": controls,
                       "candidate_sha256": sha(VIDEO), "candidate_blend_sha256": sha(TAKE),
                       "lighting_sha256": sha(EVIDENCE / "lighting.json")})
        return 0
    except (OSError, ValueError, KeyError) as error:
        write(checks, {"command": cmd, "rc": 2, "message": str(error)})
        print(str(error), file=sys.stderr)
        return 2


def report(status, stage, attempts, gate_codes):
    source = read(U6 / "evidence/factory-receipt.json")
    port = read(U8 / "evidence/factory-receipt.json")
    try:
        built = ready("build")
    except (OSError, ValueError, KeyError):
        built = False
    lines = ["# SN-VIEW-U8B · CRT ignition light on U6", "", f"**{status}.**",
             "", "The operator tied U6 and U7 in X/Y 10 [CITED]. U6 remains the incumbent for X/Y 11 [TARGET].",
             "", ("The build mounted the source on the CRT glass and verified the animated phosphor socket turns it on at "
                  f"frame {EVENT} [MEASURED]. The evaluated rig, optics, PLAY contact, antenna motion and room lights matched U6."
                  if built else "The verified U8B scene is **AUSENTE — no inventar**."),
             "", f"U6 factory receipt is {source['status']} with rc {source['rc']} [MEASURED]. "
             f"U8 factory receipt is {port['status']} with rc {port['rc']} [MEASURED]."]
    if built:
        source_power = read(EVIDENCE / "build.json")["authored_source"]["power_watts"]
        lines += ["", f"The verified candidate scene uses {source_power:g} W [MEASURED] for the CRT spill."]
    lighting_path = EVIDENCE / "lighting.json"
    witness_path = EVIDENCE / "lighting-before-delivery.json"
    if not lighting_path.is_file():
        lighting_path = witness_path
    if lighting_path.is_file():
        lighting = read(lighting_path)
        thresholds = read(EVIDENCE / "calibration.json")["thresholds"]
        separation = min(lighting["readability"]["eye_visor_luma_separation_codes"].values())
        peaks = lighting["surfaces"]["peaks"]
        lines += ["", "Peak median luminance lifts were "
                  + ", ".join(f"{name} {row['delta_luma_codes']:.2f}" for name, row in peaks.items())
                  + f" codes [MEASURED]. Peak reference-room drift was "
                  f"{lighting['surfaces']['room_peak_abs_delta_luma_codes']:.2f} codes [MEASURED]. "
                  f"Minimum eye-to-visor separation was {separation:.2f} codes [MEASURED] against a "
                  f"{thresholds['visor_eye_luma_separation_codes_min']:.2f}-code calibrated floor [MEASURED]. "
                  f"Minimum CRT and cut direction cosines were {lighting['direction']['minimum_crt_cosine']:.5f} "
                  f"and {lighting['direction']['minimum_cut_cosine']:.5f} [MEASURED]. "
                  f"Visible hand onset was frame {lighting['onset']['first_visible_hand_frame']} [MEASURED]. "
                  f"[Lighting evidence]({lighting_path.relative_to(ROOT)})"]
        if lighting["candidate_violations"]:
            lines += ["", "Candidate lighting violations were " + ", ".join(lighting["candidate_violations"]) + "."]
    if (EVIDENCE / "media.json").is_file():
        media = read(EVIDENCE / "media.json")
        lines += ["", f"The delivery is {LAST} frames at 1920 × 1080 and 24 fps [MEASURED]. "
                  f"All {media['take']['aac_packets']} AAC packets [MEASURED] and decoded PCM match U6. "
                  f"All {media['take']['copied_prefix_frames']} pre-ignition decoded pictures [MEASURED] match U6. "
                  f"The blind comparison is {media['review']['size_bytes']/1024**2:.2f} MiB [MEASURED].",
                  "", "[Blind review](REVIEW_blind.mp4) · [Take](take.mp4) · "
                  "[Contact sheet](contact-sheet.png) · [Factory receipt](evidence/factory-receipt.json)"]
    else:
        lines += ["", "Verified delivery, contact sheet, blind comparison, and operator key are **AUSENTE — no inventar**."]
    refusals = [row for row in attempts if "refusal" in row]
    hosts = [row for row in attempts if "refusal" not in row]
    lines += ["", f"Gate return codes are positive {gate_codes['positive']}, negative {gate_codes['negative']}, "
              f"invalid {gate_codes['invalid']} [MEASURED]. Ended at `{stage}` with {len(hosts)} admitted "
              f"scope attempts and {len(refusals)} refusals [MEASURED]."]
    if gate_codes["negative"] == 1:
        lines += ["", "The whole-frame lift, opposite-side Reaction light and early ignition were rejected by "
                  "surface, direction and onset respectively. [Negative receipt](evidence/check-negative.json)"]
    if status != "PASS_TECHNICAL" and attempts and attempts[-1].get("refusal"):
        last = attempts[-1]
        gib = last["projected_headroom_bytes"]/1024**3
        lines += ["", f"The last scope refused with `{last['refusal']['reason']}`. "
                  f"Projected headroom was {gib:.2f} GiB [MEASURED] and admission requires "
                  f"20 GiB [TARGET]. [Scope receipt]({last['receipt']})"]
    lines += ["", "Independent vision review and operator preference for U8B are **AUSENTE — no inventar**.",
              "", "This result covers the supplied SN-VIEW-U8B sources. [Manifest](MANIFEST.json)", ""]
    (ROOT / "RESULT.md").write_text("\n".join(lines))


def publish(stage, phase_rc, positive, negative, invalid):
    attempts = scopes()
    success = (phase_rc, positive, negative, invalid) == (0, 0, 1, 2)
    status = "PASS_TECHNICAL" if success else "INCOMPLETE"
    gate_codes = {"positive": positive, "negative": negative, "invalid": invalid}
    proof = {"schema": "rp4.sn-view-u8b.factory/v1", "unit": UNIT, "status": status,
             "command": ["./run.sh"], "ending_phase": stage, "phase_rc": phase_rc, "rc": 0 if success else 2,
             "incumbent": "SN-VIEW-U6", "incumbent_comparison": {"name": "X/Y 10", "result": "tie",
                                                               "source_sha256": sha(DECISION)},
             "operator_preference": "AUSENTE", "incumbent_scene_sha256": sha(BASE),
             "incumbent_take_sha256": sha(SOURCE),
             "incumbent_receipt_sha256": sha(U6 / "evidence/factory-receipt.json"),
             "ported_method_receipt_sha256": sha(U8 / "evidence/factory-receipt.json"),
             "input_pins_sha256": sha(EVIDENCE / "input-pins.json"),
             "candidate_artifacts": hashes(ROOT / p for p in ARTIFACTS if (ROOT / p).is_file()),
             "stages": hashes(p for s in POSITIONS if (p := seal_path(s)).is_file()), "gates": {}}
    for mode, rc in gate_codes.items():
        path = EVIDENCE / f"check-{mode}.json"
        proof["gates"][mode] = {"command": ["./check.sh", mode], "rc": rc,
                                "path": str(path.relative_to(ROOT)), "sha256": sha(path) if path.is_file() else None}
    write(EVIDENCE / f"factory-attempt-{time.time_ns()}.json", proof)
    write(EVIDENCE / "factory-receipt.json", proof)
    report(status, stage, attempts, gate_codes)
    files = [p for p in ROOT.iterdir() if p.is_file() and p.name != "MANIFEST.json"]
    files += [p for p in EVIDENCE.rglob("*") if p.is_file()]
    for folder in ("renders", "decoded", "splice"):
        files += [p for p in (ROOT / ".runtime" / folder).rglob("*") if p.is_file()]
    files += [p for p in (ROOT / ".runtime").glob("*.blend") if p.is_file()]
    commands = [{k: row[k] for k in ("receipt", "command", "rc", "mem_available_bytes",
                                    "projected_headroom_bytes", "reservations")} for row in attempts]
    commands += list(proof["gates"].values())
    for path in sorted((EVIDENCE / "media").glob("*.json")):
        row = read(path)
        commands.append({"receipt": str(path.relative_to(ROOT)), **row})
    commands.append({"command": proof["command"], "rc": proof["rc"]})
    manifest = {"schema": "rp4.sn-view-u8b.manifest/v1", "unit": UNIT, "status": status,
                "value_tags": {"runtime_facts": "MEASURED", "required_limits": "TARGET"},
                "independent_vision_review": "AUSENTE", "operator_preference": "AUSENTE",
                "factory_receipt": {"path": "evidence/factory-receipt.json",
                                    "sha256": sha(EVIDENCE / "factory-receipt.json")},
                "input_pins": read(EVIDENCE / "input-pins.json"), "supplied_context_pins": CONTEXT,
                "commands": commands, "files": hashes(sorted(files))}
    write(ROOT / "MANIFEST.json", manifest)
    return proof["rc"]


def main():
    command, *args = sys.argv[1:]
    if command == "check":
        return run_check(args[0]) if len(args) == 1 else 2
    if command == "pin" and not args:
        pin()
        return 0
    if command in ("ready", "seal") and len(args) == 1 and args[0] in POSITIONS:
        try:
            if command == "ready":
                return 0 if ready(args[0]) else 1
            seal(args[0])
            return 0
        except (OSError, ValueError, KeyError):
            return 1
    if command == "publish" and len(args) == 5:
        return publish(args[0], *map(int, args[1:]))
    return 2


if __name__ == "__main__":
    sys.exit(main())
