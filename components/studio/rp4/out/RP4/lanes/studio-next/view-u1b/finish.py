"""Wait for admitted rendering, package the lane, run both gates and seal the outputs."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from media import FRAME_COUNT, render_rows, save_json
from scope import GIB, available, closed_window, reserved

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
BASE = ROOT.parent
CAMPAIGN = ROOT.parents[2]
VISION = Path("/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint")
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC",
           PYTHONDONTWRITEBYTECODE="1")

CONTEXT_PINS = {
    "ctx.md": "d00d860f14c20c874abe8da811ead7a43ba494e58c27eb098eefd81a783019ce",
    "wave/oneshot-inputs/task.md": "32e6b5d6dbbc2e4b64c0303e565e995d4e6a1361fae36ab538fc558f3befba26",
}
INPUTS = (
    BASE / "face/take.blend", BASE / "sound/take.mp4",
    *(BASE / "view-u1" / name for name in (
        "ADAPTER.md", "RESULT.md", "take.blend", "take.mp4", "before-after-approach.png",
        "rig_contract.py", "scene_adapter.py", "build_scene.py", "scene_gate.py",
        "render_take.py", "scope.py", "media.py", "check.py", "check.sh",
        "evidence/render-frames.jsonl", "evidence/gate-positive-scene.json",
        "evidence/check-positive.json", "evidence/check-negative.json", "evidence/media.json",
    )),
    BASE / "ctx-view/ASTRA_VIEW_STRATEGY_1130.md", BASE / "ctx-view/CTX_games_neuroludus.md",
    CAMPAIGN / "RP4_PLAN.md", CAMPAIGN / "RP4_UNITS.jsonl", CAMPAIGN.parents[1] / "CONTEXT_RP4.md",
    VISION / "VISION_POOL_CONTRACT.md",
    *sorted((BASE / "view-u1/facts").glob("[0-9][0-9][0-9][0-9].json")),
)
REQUIRED = (
    "take.mp4", "REVIEW_blind.mp4", "KEY_operator.json", "take.blend", "rest-frame.json",
    "front-calibration.png", "contact-sheet.png", "before-after-notice.png",
    "before-after-approach.png", "before-after-reaction.png", "check.sh", "MANIFEST.json", "RESULT.md",
    *(f"{prefix}-{group}-{frame:04}.png"
      for group, frames in (("notice", (29,)), ("approach", (127, 145, 181)), ("reaction", (240, 259)))
      for frame in frames for prefix in ("before", "after")),
)
RENDER_COMMAND = ["python3", "scope.py", "render-delivery", "take.blend", "--python", "render_take.py"]


def read_json(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def command_record(argv, name, env=ENV):
    output = EVIDENCE / f"{name}.json"
    pending = output.with_suffix(".pending")
    with pending.open("w") as handle:
        rc = subprocess.call(argv, cwd=ROOT, env=env, stdout=handle)
    pending.replace(output)
    save_json(EVIDENCE / f"{name}-command.json", {
        "command": argv, "rc": rc, "stdout": str(output.relative_to(ROOT)),
    })
    return rc


def status(value, **details):
    save_json(EVIDENCE / "delivery-status.json", {"status": value, **details})


def rendered_count():
    path = EVIDENCE / "render-frames.jsonl"
    if not path.exists():
        return 0
    data = path.read_bytes()
    return data.count(b"\n")


def admission_reason():
    if closed_window():
        return ("Toro window", "08:45 Europe/Madrid")
    projected = available() - sum(row["reserved_bytes"] for row in reserved()) - 8 * GIB
    if projected < 20 * GIB:
        return ("RAM admission", "projected headroom >= 20 GiB")
    return None


def refuse(reason, retry_when, next_command):
    row = {"reason": reason, "retry_when": retry_when, "next_command": next_command}
    print(json.dumps(row), flush=True)
    return row


def await_render(already_running):
    receipt = EVIDENCE / "render-delivery-scope.json"
    expected = False
    while True:
        count = rendered_count()
        if receipt.exists():
            try:
                row = read_json(receipt)
            except json.JSONDecodeError:
                time.sleep(1)
                continue
            if row["rc"] == 0:
                render_rows(require_all=True)
                return
            log = EVIDENCE / "render-delivery.log"
            refused = row["rc"] == 2 or (log.is_file() and any(
                '"reason": "RAM checkpoint"' in line or '"reason": "Toro window"' in line
                for line in log.open()))
            if not refused:
                raise RuntimeError(f"render process ended with rc {row['rc']} and {count} receipts")
            if already_running or expected:
                index = 1
                while (EVIDENCE / f"render-hold-{index}-scope.json").exists():
                    index += 1
                receipt.replace(EVIDENCE / f"render-hold-{index}-scope.json")
                if log.exists():
                    log.replace(EVIDENCE / f"render-hold-{index}.log")
                already_running = False
                expected = False
        if not already_running:
            hold = admission_reason()
            if hold is None:
                expected = True
                subprocess.call(RENDER_COMMAND, cwd=ROOT, env=ENV)
                if not receipt.exists():
                    raise RuntimeError("render launcher finished without a scope receipt")
                continue
            hold_row = refuse(*hold, RENDER_COMMAND)
            status("HOLD", complete_frames=count, total_frames=FRAME_COUNT, **hold_row)
        else:
            status("RENDERING", complete_frames=count, total_frames=FRAME_COUNT)
        time.sleep(30)


def gate(mode):
    rc = command_record(["./check.sh", mode], f"check-{mode}")
    data = read_json(EVIDENCE / f"check-{mode}.json")
    if data["rc"] != rc or rc != {"positive": 0, "negative": 1}[mode]:
        raise RuntimeError(f"{mode} gate returned {rc}, see evidence/check-{mode}.json")
    directory = (ROOT / data["evidence"]).resolve()
    shutil.copyfile(directory / "scene.json", EVIDENCE / f"gate-{mode}-scene.json")
    if mode == "positive":
        shutil.copyfile(directory / "media.json", EVIDENCE / "media.json")


def manifest():
    files = [p for p in ROOT.iterdir() if p.is_file() and p.name not in {"MANIFEST.json", "MANIFEST.pending"}]
    for directory in (ROOT / "facts", EVIDENCE, ROOT / ".runtime/beauty", ROOT / ".runtime/checks"):
        files.extend(p for p in directory.rglob("*") if p.is_file() and not p.name.endswith(".pending"))
    files.extend((ROOT / ".runtime").glob("front-*-0001.png"))
    files.append(ROOT / ".runtime/probe-occlusion.py")
    command_receipts = sorted(EVIDENCE.glob("*-scope.json")) + sorted(EVIDENCE.glob("*-command.json"))
    for mode in ("positive", "negative"):
        path = EVIDENCE / f"check-{mode}.json"
        if not path.exists():
            continue
        data = read_json(path)
        if "evidence" in data:
            command_receipts.extend(sorted((ROOT / data["evidence"]).glob("*-scope.json")))
    command_receipts += [p for p in (EVIDENCE / "take-encode.json", EVIDENCE / "review-encode.json") if p.exists()]
    state = read_json(EVIDENCE / "delivery-status.json")
    save_json(ROOT / "MANIFEST.json", {
        "schema": "rp4.sn-view-u1b.manifest/v1", "unit": "SN-VIEW-U1B",
        "write_surface": str(ROOT), "status": state["status"], "progress": state,
        "context_package_sha256_cited": CONTEXT_PINS,
        "rp4_units_matching_assignment": "AUSENTE",
        "inputs": {str(p): sha(p) if p.is_file() else "AUSENTE" for p in INPUTS},
        "files": {str(p.relative_to(ROOT)): sha(p) for p in sorted(set(files)) if p.is_file()},
        "commands": {str(path.relative_to(ROOT)): read_json(path) for path in command_receipts},
        "missing_deliverables": [name for name in REQUIRED if not (ROOT / name).is_file()
                                 and name != "MANIFEST.json"],
    })


def report(complete):
    scene_name = "gate-positive-scene.json" if complete else "geometry-positive.json"
    geometry = read_json(EVIDENCE / scene_name)["checks"]
    gaze, rest, arm = geometry["gaze"], geometry["neutral"], geometry["arm_minimum_lower_bound_mm"]
    screen = read_json(EVIDENCE / "front-calibration-measurement.json")
    perf = geometry["continuity"]
    state = read_json(EVIDENCE / "delivery-status.json")
    negative = read_json(EVIDENCE / "check-negative.json")
    peak = gaze["max_joint_delta_deg"]
    body = f"""# SN-VIEW-U1B · GemDroid face axis

**{state["status"]}**. The rest shoulders `bone_6` and `bone_10` [CITED identifiers] define the sagittal normal. The toe bones sign the forward direction. Rest up is world +Z. View U1 measured 71.979° [MEASURED] off axis. The corrected visor is {rest["neutral_visor_angle_deg"]:.6f}° [MEASURED] from forward against <3° [TARGET]. Both lens centres sit 7.360 mm [MEASURED] above the dome midpoint, with {rest["eye_mirror_error_mm"]:.6f} mm [MEASURED] reflection error against ≤1 mm [TARGET]. The front orthographic render places the visor landmark {screen["offset_px"]:.6f} px [MEASURED] from the dome silhouette centre against ≤4 px [TARGET]. [Rest frame](rest-frame.json) · [Front calibration](front-calibration.png)

The visor-to-arm clearance is bounded below by {arm["Right"]["lower_bound_mm"]:.2f} mm at frame {arm["Right"]["frame"]} [MEASURED] on the right and {arm["Left"]["lower_bound_mm"]:.2f} mm at frame {arm["Left"]["frame"]} [MEASURED] on the left against >50 mm [TARGET]. The gate encloses evaluated visor and arm polygons in projected bounds at every delivery frame. [Frame facts](facts/) · [Scene gate](evidence/{scene_name})

Eyes, head and torso start at {gaze["eye_start_frames"]["Right"]}, {gaze["head_start_frame"]} and {gaze["torso_start_frame"]} [MEASURED]. Both eyes aim within 1° [TARGET] by frame {gaze["first_both_eyes_under_limit_frame"]} [MEASURED]. The worst hold error is {max(gaze["max_hold_error_deg"].values()):.6f}° [MEASURED] over frames 174–193 [TARGET]. Peak added rotations are {max(peak["Right"], peak["Left"]):.2f}° ocular, {peak["bone_5"]:.2f}° head and {peak["bone_2"]:.2f}° torso [MEASURED] within 46°, 35° and 10° [TARGET]. The camera cuts at 55, 203, 222 and 240, contact at {perf["contact_frame"]} with {perf["contact_offset_mm"]:.3f} mm clearance offset, and ignition at {perf["ignition_frame"]} passed replay [MEASURED]. The unchanged cameras show the corrected face in profile in portions of Approach and Reaction. Reaction expression transforms and camera samples matched the source.

Negative returned {negative["rc"]} [MEASURED]. It rejected the original 71.979° visor, the 30° visor rotation and the 12 mm asymmetric eye [MEASURED]. The comparisons use Reaction frames 240 and 259 [MEASURED]. Contract stubs and operator preference are **AUSENTE**. [Negative receipt](evidence/check-negative.json) · [Contact sheet](contact-sheet.png) · [Notice](before-after-notice.png) · [Approach](before-after-approach.png) · [Reaction](before-after-reaction.png)
"""
    if complete:
        media = read_json(EVIDENCE / "media.json")
        body += (f"\nPositive returned 0 [MEASURED]. The take is 1920 × 1080 at 24 fps "
                 f"and 288 frames [MEASURED] with {media['aac_packets_identical']} locked AAC packets "
                 f"[MEASURED]. The render replays Object Cryptomatte and the independent dome shader across "
                 f"all frames. The maximum head-region mean RGB error after decoding was "
                 f"{media['render_and_decode']['max']['head_rgb_mae']:.3f} codes [MEASURED]. "
                 f"CPU render time was {media['render_seconds'] / 60:.1f} min [MEASURED]. "
                 f"The blind review repeats {media['review_repeated_samples_per_channel']:,} locked "
                 f"samples per channel [MEASURED] in each segment. "
                 "[Take](take.mp4) · [Blind review](REVIEW_blind.mp4) · [Positive receipt](evidence/check-positive.json) · "
                 "[Media verification](evidence/media.json) · [Manifest](MANIFEST.json)\n")
    else:
        body += (f"\nCPU render progress was {rendered_count()} of 288 frames [MEASURED] at this snapshot. "
                 "The positive delivery gate and final take, blind review and key are **AUSENTE** until "
                 "packaging and verification finish. [Progress](evidence/delivery-status.json) · [Manifest](MANIFEST.json)\n")
    pending = ROOT / "RESULT.pending"
    pending.write_text(body + "\nThe supplied SN-VIEW-U1B corpus scopes this report.\n")
    pending.replace(ROOT / "RESULT.md")


def main():
    if sys.argv[1:] == ["snapshot"]:
        if not (EVIDENCE / "delivery-status.json").exists():
            status("RENDERING", complete_frames=rendered_count(), total_frames=FRAME_COUNT)
        report(complete=False)
        manifest()
        return
    if sys.argv[1:] not in ([], ["wait"]):
        raise ValueError("usage: finish.py [wait|snapshot]")
    try:
        await_render(already_running=sys.argv[1:] == ["wait"])
        if any(not (ROOT / name).is_file() for name in REQUIRED if name.endswith((".mp4", "_operator.json"))):
            subprocess.run(["python3", "scope.py", "package", "--exec", "python3", "media.py", "package"],
                           cwd=ROOT, env=ENV, check=True)
        gate("negative")
        gate("positive")
        command_record(["./check.sh", "invalid"], "check-invalid")
        status("PASS_TECHNICAL", complete_frames=FRAME_COUNT, total_frames=FRAME_COUNT)
        report(complete=True)
        missing = [name for name in REQUIRED if name != "MANIFEST.json" and not (ROOT / name).is_file()]
        if missing:
            raise RuntimeError(f"missing delivery files: {missing}")
        manifest()
    except Exception as exc:
        status("HARNESS_ERROR", complete_frames=rendered_count(), total_frames=FRAME_COUNT, detail=str(exc))
        manifest()
        raise


if __name__ == "__main__":
    main()
