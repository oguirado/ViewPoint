"""Verify stage seals, replay the negative controls, and publish receipts."""
import json
import sys

from contract import (ARTIFACTS, BASE, EVIDENCE, FRAMES, ROOT, RUNTIME, SOURCE, TAKE, VIDEO,
                      read, sha, verify_inputs, write)
from measurements import CONTROLS, load, motion

UNIT = "SN-VIEW-U9"
PHASES = ("controls", "calibration", "build", "pose", "render", "media")
CODE = {
    "controls": ("scene.py", "acting.py", "witness.py"),
    "calibration": ("measurements.py",),
    "build": ("scene.py", "acting.py", "witness.py"),
    "pose": ("measurements.py",),
    "render": ("render.py", "witness.py"),
    "media": ("media.py",),
}


def seal_path(phase):
    return EVIDENCE / f"{phase}-seal.json"


def phase_outputs(phase):
    if phase == "controls":
        paths = [EVIDENCE / f"{name}.json" for name in CONTROLS]
        for variant in CONTROLS:
            scene = BASE / "take.blend" if variant == "incumbent" else RUNTIME / f"{variant}.blend"
            if load(variant)["scene_sha256"] != sha(scene):
                raise ValueError(f"{variant} witness binding changed")
        return (*paths, RUNTIME / "frozen.blend", RUNTIME / "early.blend")
    if phase == "build":
        if load("candidate")["scene_sha256"] != sha(TAKE):
            raise ValueError("the candidate scene and witness differ")
        return TAKE, EVIDENCE / "candidate.json"
    record = EVIDENCE / ("pose-gate.json" if phase == "pose" else f"{phase}.json")
    evidence = read(record)
    if evidence["rc"] != 0:
        raise ValueError(f"{phase} lacks passing evidence")
    if phase == "render":
        if evidence["scene_sha256"] != sha(TAKE) or set(map(int, evidence["frames"])) != set(FRAMES):
            raise ValueError("wrong scene hash or frame range")
        paths = [record]
        for frame in FRAMES:
            path = EVIDENCE / "render" / f"{frame:04d}.json"
            row = read(path)
            png = ROOT / row["png"]
            if (sha(path) != evidence["frames"][str(frame)] or sha(png) != row["png_sha256"]
                    or row["scene_sha256"] != evidence["scene_sha256"]):
                raise ValueError(f"unverified rendered frame {frame}")
            paths.extend((path, png))
        return paths
    if phase == "media":
        if (evidence["render_sha256"] != sha(EVIDENCE / "render.json")
                or evidence["artifacts"] != {path.name: sha(path) for path in ARTIFACTS}):
            raise ValueError("media fails the candidate binding")
        return record, EVIDENCE / "media-commands.json", *ARTIFACTS
    return (record,)


def scopes():
    return [(path, read(path)) for path in sorted(EVIDENCE.glob("*-scope.json"),
                                               key=lambda file: file.stat().st_mtime_ns)]


def interruptions():
    return [read(path) for path in sorted(EVIDENCE.glob("*-interrupted.json"))]


def current_seal(phase):
    index = PHASES.index(phase)
    previous = sha(seal_path(PHASES[index-1])) if index else sha(EVIDENCE / "input-pins.json")
    stage_scope = None
    if phase in ("controls", "build", "render", "media"):
        known = [path for path, row in scopes() if row["label"].startswith(phase+"-") and row["rc"] == 0]
        if not known:
            raise ValueError(f"{phase} has no successful admitted scope")
        stage_scope = {str(known[-1].relative_to(ROOT)): sha(known[-1])}
    return {"phase": phase, "upstream_sha256": previous, "scope_receipt": stage_scope,
            "scripts": {name: sha(ROOT / name) for name in ("contract.py", "scope.py", *CODE[phase])},
            "outputs": {str(path.relative_to(ROOT)): sha(path) for path in phase_outputs(phase)}}


def seal(phase):
    write(seal_path(phase), current_seal(phase))


def ready(phase):
    try:
        return read(seal_path(phase)) == current_seal(phase)
    except (OSError, KeyError, ValueError):
        return False


def negative():
    if not all(ready(phase) for phase in ("controls", "calibration")):
        raise ValueError("negative controls are unsealed")
    incumbent, frozen, early = map(load, CONTROLS)
    calibration = read(EVIDENCE / "calibration.json")
    actual = {variant: motion(row, incumbent, calibration["limits"])["failures"]
              for variant, row in (("frozen", frozen), ("early", early))}
    expected = {"frozen": ["missing_body_action"], "early": ["reversed_cause_response"]}
    if actual != expected or calibration["control_failures"] != expected:
        raise ValueError(f"control rejection mismatch: {actual}")
    return {"rc": 1, "observed_rejections": actual,
            "controls_seal_sha256": sha(seal_path("controls")), "lively_antenna": calibration["frozen_antenna"],
            "frozen_torso_basis_span": calibration["frozen_local_span"],
            "early_recoil_onset": calibration["controls"]["early"]["recoil_onset"]}


def check(mode):
    record = {"rc": 2, "mode": mode}
    try:
        if mode == "positive":
            pins = verify_inputs()
            if pins != read(EVIDENCE / "input-pins.json"):
                raise ValueError("source pins drifted")
            for phase in PHASES:
                if not ready(phase):
                    raise ValueError(f"unsealed phase: {phase}")
            media = read(EVIDENCE / "media.json")
            if not media["delivery"]["audio_stream_identical"] or not media["review"]["minimum_picture_match_margin_codes"] > 0:
                raise ValueError("picture or soundtrack comparison failed")
            record.update(rc=0, delivery=media["delivery"], review=media["review"],
                          scene_sha256=sha(TAKE), take_sha256=sha(VIDEO))
        elif mode == "negative":
            record.update(negative())
        else:
            record["reason"] = "expected positive or negative"
    except (OSError, KeyError, ValueError, TypeError) as error:
        record["reason"] = str(error)
    path = EVIDENCE / f"check-{mode if mode in ('positive', 'negative') else 'invalid'}.json"
    if not path.exists() or read(path) != record:
        write(path, record)
    print(json.dumps(record, ensure_ascii=False))
    return record["rc"]


def summary(status, phase, attempts, codes):
    lines = [f"# {UNIT} · A reaction worth holding on", "", f"**{status}.**", ""]
    pose = EVIDENCE / "pose-gate.json"
    if pose.is_file() and ready("pose"):
        row = read(pose)
        m = row["motion"]
        lines += [f"Ignition, recoil onset, recoil peak, landing and recovery onset occur at frames "
                  f"{load('candidate')['ignition']}, {m['recoil_onset']}, {m['recoil_peak']}, "
                  f"{row['landing_frame']} and {m['recovery_onset']} [MEASURED]. "
                  f"Shoulder displacement peaks at {m['recoil_px']:.1f} px away from the set anchor "
                  f"({m['recoil_world_mm']:.1f} mm toward the rear) and holds at least "
                  f"{m['minimum_curiosity_px']:.1f} px toward it in the final hold [MEASURED]. "
                  f"Evaluated body silhouette changes {m['recoil_silhouette_difference']:.1%} at recoil "
                  f"and at least {m['end_silhouette_difference']:.1%} in the final hold [MEASURED].", "",
                  f"At least one eye center is directly visible in {len(row['face']['visible_frames'])} "
                  f"Reaction frames [MEASURED]. Antenna rebounds match the Foley at frames "
                  f"{row['antenna']['Right']['rebound']} and {row['antenna']['Left']['rebound']} [MEASURED]. "
                  "The Reaction camera, release, legs, CRT light and set fingerprint match U8B. "
                  "[Pose gate](evidence/pose-gate.json)", ""]
    if status == "PASS_TECHNICAL":
        media = read(EVIDENCE / "media.json")
        d, review = media["delivery"], media["review"]
        fmt = d["format"]
        lines += [f"The delivery has {fmt['nb_read_frames']} frames at {fmt['width']} × {fmt['height']} "
                  f"and {fmt['avg_frame_rate'].split('/')[0]} fps [MEASURED]. All {d['aac_packets']} AAC packets "
                  f"and decoded PCM match U8B. All {d['copied_prefix_frames']} frames before Reaction, "
                  f"including {d['pre_ignition_match']} before ignition, match U8B [MEASURED]. "
                  f"The counterbalanced review is {review['size_bytes']/1024**2:.2f} MiB [MEASURED].", "",
                  "[Blind review](REVIEW_blind.mp4) · [Take](take.mp4) · [Contact sheet](contact-sheet.png) · "
                  "[Factory receipt](evidence/factory-receipt.json)", ""]
    else:
        lines += ["Successful factory receipt or finished delivery **AUSENTE — no inventar**.", ""]
    peak = min((row["projected_headroom_bytes"]/1024**3 for _, row in attempts if "refusal" not in row), default=None)
    headroom = f"Minimum projected headroom of admitted scopes was {peak:.2f} GiB [MEASURED]." if peak else "Admitted headroom **AUSENTE**."
    lines += [f"Gate return codes are positive {codes['positive']}, negative {codes['negative']} and "
              f"invalid {codes['invalid']} [MEASURED]. The factory ended in {phase} and recorded "
              f"{len(attempts) + len(interruptions())} scope attempts and "
              f"{sum('refusal' in row for _, row in attempts)} refusals [MEASURED]. {headroom}", "",
              "The frozen torso control failed for missing body action. The early recoil control "
              "failed for reversing cause and response. [Negative receipt](evidence/check-negative.json)", "",
              "Independent Muse Wonder vision review and operator preference are **AUSENTE — no inventar**.", "",
              "This result covers the supplied SN-VIEW-U9 sources. [Manifest](MANIFEST.json)"]
    (ROOT / "RESULT.md").write_text("\n".join(lines) + "\n")


def publish(phase, phase_rc, positive, negative_rc, invalid):
    codes = {"positive": positive, "negative": negative_rc, "invalid": invalid}
    attempts = scopes()
    success = phase_rc == 0 and codes == {"positive": 0, "negative": 1, "invalid": 2}
    status = "PASS_TECHNICAL" if success else "INCOMPLETE"
    gates = {mode: {"command": ["./check.sh", mode], "rc": rc,
                    "path": str((EVIDENCE / f"check-{mode}.json").relative_to(ROOT)),
                    "sha256": sha(EVIDENCE / f"check-{mode}.json")} for mode, rc in codes.items()}
    factory = {"schema": "rp4.sn-view-u9.factory/v1", "unit": UNIT, "status": status,
               "command": ["./run.sh"], "ending_phase": phase, "rc": 0 if success else 2,
               "phase_rc": phase_rc, "incumbent": "SN-VIEW-U8B", "comparison": "X/Y 12",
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
    for stage in PHASES:
        if ready(stage):
            files += [ROOT / key for key in read(seal_path(stage))["outputs"]]
    commands = [{"command": ["./run.sh"], "rc": factory["rc"]},
                *[row for _, row in attempts], *interruptions(), *gates.values()]
    for script, argument, filename in (("audit.py", None, "static.json"),
                                       ("measurements.py", "calibrate", "calibration.json"),
                                       ("measurements.py", "check", "pose-gate.json")):
        evidence = EVIDENCE / filename
        if evidence.is_file():
            argv = ["python3", "-B", script]
            if argument:
                argv.append(argument)
            commands.append({"command": argv, "rc": read(evidence)["rc"],
                             "receipt": str(evidence.relative_to(ROOT))})
    if (EVIDENCE / "media-commands.json").is_file():
        commands += read(EVIDENCE / "media-commands.json")
    write(ROOT / "MANIFEST.json", {"schema": "rp4.sn-view-u9.manifest/v1", "unit": UNIT, "status": status,
          "input_pins": read(EVIDENCE / "input-pins.json"), "commands": commands,
          "files": {str(path.relative_to(ROOT)): sha(path) for path in sorted(set(files))},
          "factory_receipt": str(receipt.relative_to(ROOT))})
    print(json.dumps({"status": status, "rc": factory["rc"], "ending_phase": phase}))
    return factory["rc"]


def main(args):
    mode, *values = args
    if mode == "pin":
        path = EVIDENCE / "input-pins.json"
        pins = verify_inputs()
        if path.is_file() and read(path) != pins:
            raise ValueError("read-only inputs changed across factory runs")
        write(path, pins)
    elif mode == "seal":
        seal(*values)
    elif mode == "ready":
        return 0 if ready(*values) else 1
    elif mode == "check":
        return check(*values)
    elif mode == "publish":
        phase, *codes = values
        return publish(phase, *map(int, codes))
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
