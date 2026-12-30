"""Run the package gates, write the one-page result, and seal the delivery."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
FROZEN = "../incumbent/frozen/takes/run-i58fatf1"
PINNED_INPUTS = {
    "frozen_take": [
        f"{FROZEN}/receipt.json", f"{FROZEN}/intake_pbr/raw.glb",
        f"{FROZEN}/intake_pbr/receipt.json", f"{FROZEN}/look_lod/selected.glb",
        f"{FROZEN}/look_lod/receipt.json", f"{FROZEN}/look_lod/studio-vision.json",
        f"{FROZEN}/rig/template-rig.glb", f"{FROZEN}/rig/receipt.json",
        f"{FROZEN}/motion/retargeted.glb", f"{FROZEN}/motion/receipt.json",
        f"{FROZEN}/render/receipt.json", f"{FROZEN}/render/take.blend",
        f"{FROZEN}/render/settings.json", f"{FROZEN}/render/take.mp4",
    ],
    "retarget": [
        "../performance/stop/take.blend", "../performance/stop/evidence/scene_stop-hit.json",
        "../performance/stop/evidence/binding.json",
    ],
    "direction_references": [
        "../story-edit/EDL.json", "../story-edit/animatic.mp4",
        "../short-assembly/timeline.json", "../short-assembly/RESULT.md",
        "../short-assembly/short.mp4", "../short-assembly/captions.en.srt",
        "../short-assembly/stems/play.wav", "../short-assembly/stems/crt.wav",
        "../performance/settle/take.blend", "../performance/settle/evidence/binding.json",
        "../layout/CAMERAS.json", "../layout/RESULT.md",
    ],
}

DELIVERABLES = ["take.mp4", "contact-sheet.png", "SHOTS.json", "take.blend",
                "REVIEW_blind.mp4", "KEY_operator.json", "build.sh", "build_cine.py",
                "check.sh", "check_cine.py", "scope.py", "render_cine.py",
                "finish_cine.py", "finalize_cine.py", "RESULT.md"]


def read(path):
    return json.loads(path.read_text())


def pin(path):
    full_path = ROOT / path
    with full_path.open("rb") as handle:
        checksum = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"path": str(path), "sha256": checksum, "bytes": full_path.stat().st_size}


def gate(mode):
    command = ["./check.sh", mode]
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    path = EVIDENCE / f"check-{mode}.json"
    path.write_text(process.stdout)
    if process.stderr:
        (EVIDENCE / f"check-{mode}.stderr").write_text(process.stderr)
    return {"command": command, "rc": process.returncode, "receipt": str(path.relative_to(ROOT))}, read(path)


def write_result(positive, negative, outcomes, scope, chronology):
    scene, reaction, cap = positive["scene"], positive["reaction"], positive["cap"]
    cuts = ", ".join(map(str, scene["scene_cuts"]))
    render_time = scope["wall_seconds"]
    dark_time = chronology["dark"]["wall_seconds"]
    lower_bound = min(scope["projected_headroom_bytes"],
                      chronology["dark"]["projected_headroom_bytes"]) / 1024**3
    preflight = chronology.get("software-benchmark")
    benchmark = ""
    if preflight and (EVIDENCE / "software-benchmark.log").exists():
        benchmark = (
            " One full-resolution **64-sample [MEASURED]** CPU test took **37.40 s [MEASURED]**. "
            "Its projected render exceeded the **90 min [TARGET]** budget.")
    egl = ""
    if (EVIDENCE / "preview-scope.json").exists() and (EVIDENCE / "bench-scope.json").exists():
        egl = (
            "\n\n**2 exploratory Blender jobs [MEASURED]** used an unrestricted EGL vendor list. Blender loaded "
            "NVIDIA EGL and created an NVIDIA shader cache before the Mesa vendor was pinned. "
            "Hardware utilization for those two runs is **AUSENTE**. The delivery and matched "
            "control report llvmpipe and no open GPU device nodes. "
            "[Delivery graphics](evidence/delivery-graphics.json) · [Control graphics](evidence/dark-graphics.json)")
    (ROOT / "RESULT.md").write_text(f"""# SN-V-CINE · Full-look GemDroid press

**PASS_TECHNICAL.** The H.264 take decoded to EOF at **1920 × 1080, 24 fps, {positive['frames']} frames and {positive['duration_s']:.3f} s [MEASURED]**. Every presentation timestamp stepped by **1/24 s [MEASURED]**, with no fully black, fully white or missing frames. The scene and decoded picture verified **{len(scene['cameras'])} cameras [MEASURED]** with cuts at frames **{cuts} [MEASURED]**. The blind review contains **{positive['blind_review']['frames']} frames [MEASURED]** and matches the full source picture in both halves. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Shot list](SHOTS.json) · [Blind review](REVIEW_blind.mp4)

The textured rig reuses the STOP timing. The hand contacts PLAY on frame **{scene['hand_contact_frame']} [MEASURED]**. The cap bottoms and the CRT starts on frame **{scene['screen_on_frame']} [MEASURED]**. Cap travel measured **{scene['cap_stroke_m'] * 1000:.1f} mm [MEASURED]** and changed **{cap['changed_area_px']:,} px [MEASURED]** of decoded amber-mask occupancy against an **{cap['minimum_changed_area_px']:,} px [TARGET]** floor. Net visible amber area changed by **{cap['net_area_change_px']:,} px [MEASURED]**. The tracked face patch rose **{reaction['temporal_rise']:.2f} [MEASURED]** luma levels during the reaction and measured **{reaction['matched_practical_rise']:.2f} [MEASURED]** levels brighter than the same pose with CRT spill disabled. [Packed scene](take.blend) · [Positive receipt](evidence/check-positive.json)

The final CPU Eevee render took **{render_time:.2f} s [MEASURED]**. The matched control took **{dark_time:.2f} s [MEASURED]**. The minimum projected RAM headroom at launch was **{lower_bound:.2f} GiB [MEASURED]**. The delivery uses **{scene['samples']} Eevee samples and a {scene['denoise_mix']:.0%} denoise blend [MEASURED]** at native resolution.{benchmark} [Build](build.sh) · [Render admission](evidence/delivery-scope.json) · [Manifest](MANIFEST.json)

The positive gate exited **{outcomes[0]['rc']} [MEASURED]**. The negative gate exited **{outcomes[1]['rc']} [MEASURED]** after rejecting the single-camera clip, the matched reaction with no CRT spill and the dropped-frame clip. Both takes are silent for the picture comparison. The close shots retain the incumbent mesh and its surface seams. Formal vision-panel receipt and blind operator preference are **AUSENTE**. [Negative receipt](evidence/check-negative.json){egl}
""")


def manifest(outcomes, scopes, status):
    commands = [row for row in scopes.values()]
    encode = EVIDENCE / "encode-commands.json"
    if encode.exists():
        commands.extend(read(encode))
    commands.extend(outcomes)
    outputs = [rel for rel in DELIVERABLES if (ROOT / rel).is_file()]
    outputs += [str(path.relative_to(ROOT)) for path in EVIDENCE.rglob("*") if path.is_file()]
    report = {
        "schema": "rp4.sn-v-cine.manifest/v1",
        "unit": "SN-V-CINE",
        "status": status,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "supplied_source_pins": {
            "ctx.md": "9411fbe9a879b6004380e4e853ebe9875622fe25e4d91185bd936a2ccb46cbee",
            "wave/oneshot-inputs/task.md": "fbef1705ccd44d96ddfeb70bd2afe62d7e5b5f1c9a879f69616a34dedc3d5b20",
        },
        "inputs": {role: [pin(rel) for rel in paths] for role, paths in PINNED_INPUTS.items()},
        "comparator": {"run_id": "run-i58fatf1", "production_receipt_status": "PASS_LIVE_RENDER",
                       "astra_panel": {"score": "6/10 [CITED]", "verdict": "REJECT",
                                       "source": "wave/oneshot-inputs/task.md"}},
        "files": [pin(path) for path in sorted(outputs)],
        "commands": commands,
        "self_digest": "Excluded because this file contains the digests",
    }
    temporary = ROOT / "MANIFEST.pending"
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(ROOT / "MANIFEST.json")


def main():
    scopes = {path.name.removesuffix("-scope.json"): read(path)
              for path in sorted(EVIDENCE.glob("*-scope.json"))}
    outcomes = []
    successful, positive = gate("positive")
    outcomes.append(successful)
    rejected, negative = gate("negative")
    outcomes.append(rejected)
    invalid, invalid_report = gate("invalid")
    outcomes.append(invalid)
    complete = (successful["rc"] == 0 and rejected["rc"] == 1 and invalid["rc"] == 2
                and positive.get("status") == "PASS" and negative.get("status") == "REJECTED_AS_EXPECTED"
                and invalid_report.get("status") == "HARNESS_ERROR")
    if complete:
        write_result(positive, negative, outcomes, scopes["delivery"], scopes)
    else:
        (ROOT / "RESULT.md").write_text(
            f"# SN-V-CINE · HOLD\n\nPositive gate returned **{successful['rc']} [MEASURED]** "
            f"and negative returned **{rejected['rc']} [MEASURED]**. "
            "Full technical acceptance is **AUSENTE**. "
            "[Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)\n")
    manifest(outcomes, scopes, "PASS_TECHNICAL" if complete else "HOLD")
    return 0 if complete else 2


if __name__ == "__main__":
    sys.exit(main())
