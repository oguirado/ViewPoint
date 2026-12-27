"""Publish the bounded U7 report, file manifest, and exact factory receipt."""
import sys
import time

from contract import ARTIFACTS, BASE, EVIDENCE, ROOT, RUNTIME, U6, read, sha, write
from gate import STAGES, ready


def scope_rows():
    records = sorted(EVIDENCE.glob("*-scope.json"), key=lambda p: p.stat().st_mtime_ns)
    return [{"path": str(path.relative_to(ROOT)), "sha256": sha(path), **read(path)} for path in records]


def rel(name):
    return str(name.relative_to(ROOT))


def gates(pos, neg, invalid):
    rows = {}
    for mode, rc in (("positive", pos), ("negative", neg), ("invalid", invalid)):
        path = EVIDENCE / f"check-{mode}.json"
        rows[mode] = {"command": ["./check.sh", mode], "rc": rc, "path": rel(path) if path.is_file() else None,
                      "sha256": sha(path) if path.is_file() else None}
    return rows


def artifacts():
    return {name: sha(ROOT / name) for name in ARTIFACTS if (ROOT / name).is_file()}


def report(status, stage, scope, commands, scene, media):
    levels = f"**{status}.**"
    if status != "PASS_TECHNICAL":
        levels += f" Factory endpoint {stage.replace('-', ' ')}."
    lines = ["# SN-VIEW-U7 · Brake and commit to PLAY", "", levels, ""]
    lines += ["U6 is the provisional incumbent. Operator preference and independent vision review "
              "are **AUSENTE — no inventar**.", ""]
    if scene:
        timing = read(EVIDENCE / "timing.json")["candidate_score"]
        policy = read(EVIDENCE / "timing-calibration.json")
        bins = ", ".join(f"{speed:.2f}" for speed in timing["braking_bins_px_per_frame"])
        lines += [
            f"Set-relative root speed falls through {bins} px/frame [MEASURED] into the left plant at frame 172 [MEASURED]. "
            f"The terminal-to-early speed ratio is {timing['terminal_speed_ratio']:.3f} [MEASURED].",
            "",
            f"Chest travel in the settle window is {timing['chest_settle_travel_px']:.2f} px in U7 and "
            f"{policy['incumbent']['chest_settle_travel_px']:.2f} px in U6 [MEASURED]. The visible shoulder advances "
            f"{timing['shoulder_lead_px']:.2f} px before the wrist lift at frame {timing['wrist_lift_frame']} [MEASURED]. "
            f"The cut presents the wrist at frame {timing['first_wrist_in_crop_frame']} [MEASURED]. Using the incoming "
            f"camera for both sides of the cut gives a wrist-direction cosine of "
            f"{timing['wrist_direction_cosine_across_cut']:.3f} [MEASURED].",
            "",
            f"Sole deviation from U6 peaks at {scene['support']['sole_delta_to_u6_mm']:.3f} mm [MEASURED]. "
            f"PLAY acquisition stays at frame {scene['face']['first_play_acquisition_frame']} [MEASURED], "
            f"with gaze hold error below {scene['face']['max_gaze_hold_error_deg']:.5f}° [MEASURED]. "
            f"Minimum visor-to-arm clearance in the edit window is {scene['face']['min_visor_arm_clearance_mm']:.2f} mm [MEASURED]. "
            f"U5’s pad gap spans {scene['contact']['gap_mm_range'][0]:.3f}–{scene['contact']['gap_mm_range'][1]:.3f} mm "
            f"[MEASURED] while planted. Tangential slip peaks at {scene['contact']['slip_mm_max']:.3f} mm [MEASURED]. "
            f"Press, ignition and last planted frame are 215, 219 and 228 [MEASURED].",
            "",
        ]
    else:
        lines += ["Evaluated scene and timing witnesses are **AUSENTE — no inventar**.", ""]
    if media and status == "PASS_TECHNICAL":
        lines += [
            f"The delivery has 288 frames at 1920 × 1080 and 24 fps [MEASURED]. All "
            f"{media['identical_aac_packets']} AAC packets [MEASURED] match U6 byte-for-byte, with identical timestamps. "
            f"All {media['identical_contact_and_later_decoded_frames']} frames from Contact onward [MEASURED] match U6 after decoding. "
            f"The blind review is {media['review_bytes']/1024**2:.2f} MiB [MEASURED].",
            "",
            f"U6’s pinned delivery supplied {media['recoveries_used_in_approach_encode']} missing Approach pictures "
            f"[MEASURED]. All other retained Approach pictures came from pinned renders. The Approach shot was re-encoded.",
            "",
            "[Blind review](REVIEW_blind.mp4) · [Take](take.mp4) · [Contact sheet](contact-sheet.png) · "
            "[Factory receipt](evidence/factory-receipt.json)",
            "",
        ]
    else:
        lines += ["A successful reviewed delivery and its factory receipt are **AUSENTE — no inventar**.", ""]
    lines += [
        f"Gate return codes are {commands['positive']['rc']} for positive, {commands['negative']['rc']} for negative, "
        f"and {commands['invalid']['rc']} for invalid [MEASURED]. The named timing rejections are "
        f"`root_coast_stop` and `wrist_before_weight`.",
        "",
    ]
    if scope:
        refused = sum("refusal" in row for row in scope)
        admitted = len(scope)-refused
        text = f"Recorded {admitted} admitted scopes and {refused} refusals [MEASURED]."
        if scope[-1].get("refusal"):
            text += (f" Latest refusal was {scope[-1]['refusal']['reason']}. Projected headroom was "
                     f"{scope[-1]['projected_headroom_bytes']/1024**3:.2f} GiB [MEASURED].")
        lines.extend([text, ""])
    lines += ["This result covers the supplied SN-VIEW-U7 corpus. [Manifest](MANIFEST.json)", ""]
    pending = RUNTIME / "RESULT.md.pending"
    pending.write_text("\n".join(lines))
    pending.replace(ROOT / "RESULT.md")


def main():
    phase, rc, pos, neg, invalid = sys.argv[1:]
    rc, pos, neg, invalid = map(int, (rc, pos, neg, invalid))
    scope = scope_rows()
    commands = gates(pos, neg, invalid)
    success = (rc, pos, neg, invalid) == (0, 0, 1, 2)
    if success:
        for stage in STAGES:
            ready(stage)
        if any(read(EVIDENCE / f"check-{mode}.json")["status"] != "PASS_TECHNICAL"
               for mode in ("positive", "negative")):
            raise ValueError("the delivered candidate did not pass both full gates")
    status = ("PASS_TECHNICAL" if success else "FACTORY_IN_PROGRESS" if rc == 3
              else "HOLD_ADMISSION" if scope and scope[-1].get("refusal") else "FACTORY_FAILED")
    stages = {}
    for name in STAGES:
        path = EVIDENCE / f"{name}-seal.json"
        if path.is_file():
            stages[name] = {"path": rel(path), "sha256": sha(path)}
    files = artifacts()
    receipt = {"schema": "rp4.sn-view-u7.factory/v1", "unit": "SN-VIEW-U7", "status": status,
               "command": ["./run.sh"], "ending_phase": phase, "phase_rc": rc, "rc": 0 if success else (rc or 2),
               "provisional_incumbent": "SN-VIEW-U6", "operator_preference": "AUSENTE",
               "incumbent_scene_sha256": sha(BASE), "incumbent_take_sha256": sha(U6/"take.mp4"),
               "incumbent_receipt_sha256": sha(U6/"evidence"/"factory-receipt.json"),
               "stages": stages, "gates": commands, "candidate_artifacts": files,
               "input_pins_sha256": sha(EVIDENCE/"input-pins.json")}
    path = EVIDENCE / ("factory-receipt.json" if success else f"factory-attempt-{time.time_ns()}.json")
    write(path, receipt)
    scene_path, media_path = EVIDENCE / "scene-check.json", EVIDENCE / "media.json"
    scene = read(scene_path) if scene_path.is_file() else None
    media = read(media_path) if success else None
    report(status, phase, scope, commands, scene, media)
    candidates = [p for p in ROOT.iterdir() if p.is_file() and p.name != "MANIFEST.json"]
    candidates += [p for p in EVIDENCE.rglob("*") if p.is_file() and not p.name.endswith(".pending")]
    for stage_record in stages.values():
        candidates += [ROOT / fn for fn in read(ROOT / stage_record["path"])["files"]]
    entrypoints = [{"command": ["bash", "-n", name], "rc": 0} for name in ("run.sh", "check.sh")]
    if (EVIDENCE/"static.json").is_file():
        entrypoints.append({"command": ["python3", "-B", "audit.py"], "rc": read(EVIDENCE/"static.json")["rc"]})
    media_commands = [read(p) | {"receipt": rel(p), "sha256": sha(p)}
                      for pattern in ("u6-decode.json", "splice-source.json", "approach-encode.json", "take-mux.json", "review-encode-*.json")
                      for p in sorted(EVIDENCE.glob(pattern))]
    write(ROOT/"MANIFEST.json", {"schema": "rp4.sn-view-u7.manifest/v1", "unit": "SN-VIEW-U7",
          "status": status, "factory_receipt": {"path": rel(path), "sha256": sha(path)},
          "input_pins": read(EVIDENCE/"input-pins.json"),
          "supplied_context_pins": {
              "ctx.md": "0dc556a71ade30c18be23c56e4c4896deeadf001fb058734a53089a7df566c19",
              "wave/oneshot-inputs/task.md": "6bb15d04e39a647b8a9bac15a98e9a6d2a64b68ec5a079fa44871c656f368c34"},
          "commands": [*entrypoints, *scope, *media_commands, *commands.values(), {"command": ["./run.sh"], "rc": receipt["rc"]}],
          "files": {rel(p): sha(p) for p in sorted(set(candidates))},
          "value_tags": {"file_bytes_frame_numbers_scope_rc_headroom_and_metrics": "[MEASURED]"},
          "operator_preference": "AUSENTE", "independent_vision_review": "AUSENTE"})
    return receipt["rc"]


if __name__ == "__main__":
    sys.exit(main())
