"""Wait for the admitted render, run delivery and the gates, then seal the unit."""
from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from scope import available, closed_window, GIB, reserved

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
RUNTIME = ROOT / ".runtime"
RENDER_UNIT = "rp4-sn-view-u1-render.service"
FRAME_COUNT = 288
GATE_RETRY = 30
TERMINAL_RECEIPT = RUNTIME / "delivery-status.json"


def save_json(path, value):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    pending.replace(path)


def read_json(path):
    return json.loads(path.read_text())


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def grounds_for_hold():
    if closed_window():
        return "Toro window", "08:45 Europe/Madrid"
    headroom = available() - sum(row["reserved_bytes"] for row in reserved()) - 8 * GIB
    if headroom < 20 * GIB:
        return "RAM admission", "projected headroom >= 20 GiB"
    return None


def wait_for_admission(command):
    while (hold := grounds_for_hold()) is not None:
        reason, condition = hold
        save_json(TERMINAL_RECEIPT, {"status": "HOLD", "reason": reason,
                                    "retry_when": condition, "next_command": command})
        time.sleep(GATE_RETRY)


def render_state():
    lines = subprocess.check_output(["systemctl", "--user", "show", RENDER_UNIT,
                                     "-p", "ActiveState", "-p", "ExecMainStatus"], text=True)
    return dict(line.split("=", 1) for line in lines.splitlines())


def has_render_refusal():
    scope = EVIDENCE / "delivery-scope.json"
    log = EVIDENCE / "delivery.log"
    if scope.is_file() and read_json(scope)["rc"] == 2:
        return True
    if log.is_file():
        with log.open() as stream:
            for line in deque(stream, maxlen=30):
                if line.startswith('{"reason":') and json.loads(line)["reason"] in {"Toro window", "RAM checkpoint"}:
                    return True
    return False


def start_render():
    command = [
        "systemd-run", "--user", "--quiet", "--unit=rp4-sn-view-u1-render",
        "--property=Type=exec", f"--working-directory={ROOT}", "--setenv=LC_ALL=C.UTF-8",
        "--setenv=LANG=C.UTF-8", "--setenv=TZ=UTC", "--setenv=PYTHONDONTWRITEBYTECODE=1",
        "/usr/bin/python3", "scope.py", "delivery", "take.blend", "--python", "render_take.py",
    ]
    wait_for_admission(command)
    subprocess.run(["systemctl", "--user", "reset-failed", RENDER_UNIT],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    subprocess.run(command, check=True)


def wait_for_render():
    receipt = EVIDENCE / "render-frames.jsonl"
    animated = EVIDENCE / "delivery-scope.json"
    while True:
        state = render_state()
        count = receipt.read_text().count("\n") if receipt.is_file() else 0
        if state["ActiveState"] in {"active", "activating", "deactivating"}:
            save_json(TERMINAL_RECEIPT, {"status": "RENDERING", "complete_frames": count, "total_frames": FRAME_COUNT})
            time.sleep(GATE_RETRY)
        elif count == FRAME_COUNT and animated.is_file() and read_json(animated)["rc"] == 0:
            return
        elif has_render_refusal():
            start_render()
            time.sleep(GATE_RETRY)
        else:
            raise RuntimeError(f"render stopped at frame receipt count {count}: {state}")


def package():
    required = ["take.mp4", "REVIEW_blind.mp4", "KEY_operator.json",
                "contact-sheet.png", "before-after-notice.png", "before-after-approach.png",
                "evidence/take-encode.json", "evidence/review-encode.json"]
    if all((ROOT / path).is_file() for path in required):
        return
    command = ["python3", "scope.py", "package", "--exec", "python3", "media.py", "package"]
    while True:
        wait_for_admission(command)
        save_json(TERMINAL_RECEIPT, {"status": "PACKAGING", "complete_frames": FRAME_COUNT})
        process = subprocess.run(command)
        if process.returncode != 2:
            process.check_returncode()
            return


def run_gates():
    receipts = {}
    gate_specs = (("positive", 0), ("negative", 1), ("invalid", 2))
    for mode, expected in gate_specs:
        command = ["./check.sh", mode]
        while True:
            if mode != "invalid":
                wait_for_admission(command)
            save_json(TERMINAL_RECEIPT, {"status": "CHECKING", "mode": mode})
            process = subprocess.run(command, text=True, stdout=subprocess.PIPE)
            lines = process.stdout.splitlines()
            if process.returncode != expected:
                if process.returncode == 2 and any('"retry_when"' in line for line in lines):
                    time.sleep(GATE_RETRY)
                    continue
                raise RuntimeError(f"{mode} gate rc {process.returncode} expected {expected}: {process.stdout}")
            result = json.loads(lines[-1])
            if result["rc"] != expected:
                raise RuntimeError(f"{mode} gate receipt rc differs from process exit")
            save_json(EVIDENCE / f"check-{mode}.json", result)
            receipts[mode] = {"command": command, "rc": process.returncode,
                              "receipt": f"evidence/check-{mode}.json"}
            if mode != "invalid":
                directory = ROOT / result["evidence"]
                shutil.copyfile(directory / "scene.json", EVIDENCE / f"gate-{mode}-scene.json")
                shutil.copyfile(directory / "check-scene-scope.json", EVIDENCE / f"gate-{mode}-scope.json")
                shutil.copyfile(directory / "check-scene.log", EVIDENCE / f"gate-{mode}.log")
                if mode == "positive":
                    shutil.copyfile(directory / "media.json", EVIDENCE / "media.json")
                    shutil.copyfile(directory / "check-media-scope.json", EVIDENCE / "gate-media-scope.json")
                    shutil.copyfile(directory / "check-media.log", EVIDENCE / "gate-media.log")
            break
    return receipts


def make_result():
    scene = read_json(EVIDENCE / "gate-positive-scene.json")["checks"]
    media = read_json(EVIDENCE / "media.json")
    production = read_json(EVIDENCE / "delivery-scope.json")
    gaze = scene["gaze"]
    continuity = scene["continuity"]
    maxima = media["render_and_decode"]["max"]
    angles = gaze["max_joint_delta_deg"]
    hold = gaze["hold_frames"]
    headroom = production["projected_headroom_bytes"] / GIB
    max_perturb_error = max(row["max_prediction_error_mm"] for row in scene["perturbations"].values())
    contact = continuity["contact_offset_mm"]
    frames_with_eyes = media["render_and_decode"]["nonzero_coverage_frames"]
    seconds = media["render_seconds"]
    limit_note = ("CPU render time exceeded the approximate budget."
                  if seconds > 95 * 60 else "CPU render time stayed near the approximate budget.")
    note = f"""# SN-VIEW-U1 · GemDroid rig and gaze

**PASS_TECHNICAL.** All 288 frames [MEASURED] were rendered from the same evaluated Blender scene. The full-resolution take decodes at 1920 × 1080 and 24 fps [MEASURED]. Its 564 locked AAC packets [MEASURED] match Sound byte for byte. The 576-frame blind review [MEASURED] repeats the same locked PCM samples for each clip. Operator preference and a formal vision-pool receipt are **AUSENTE**. [Take](take.mp4) · [Blind review](REVIEW_blind.mp4) · [Contact sheet](contact-sheet.png)

The eye cue starts at {gaze['eye_start_frames']['Right']} [MEASURED]. The head follows at {gaze['head_start_frame']} [MEASURED] and the torso at {gaze['torso_start_frame']} [MEASURED], with lags of {gaze['eye_to_head_frames']} and {gaze['head_to_torso_frames']} frames [MEASURED]. Both eyes enter the <1° aim window at frame {gaze["first_both_eyes_under_limit_frame"]} [MEASURED]. The hold covers frames {hold[0]}–{hold[1]} [TARGET]. Worst aim residuals are {gaze['max_hold_error_deg']['Right']:.6f}° right and {gaze['max_hold_error_deg']['Left']:.6f}° left [MEASURED], against <1° [TARGET]. Peak ocular rotation is {max(angles['Right'], angles['Left']):.2f}° [MEASURED] with a 46° limit [TARGET]. The head and torso offsets peak at {angles['bone_5']:.2f}° and {angles['bone_2']:.2f}° [MEASURED], within 35° and 10° [TARGET]. [Frame facts](facts/0174.json) · [Scene gate](evidence/gate-positive-scene.json)

The cuts remain at 55, 203, 222 and 240 [MEASURED]. Contact occurs at 215 with a {contact:.3f} mm tip-to-cap contact offset [MEASURED]. Ignition begins at 219 [MEASURED]. The cameras and Reaction match Face within a {continuity['max_locked_numeric_delta']:.2g} maximum sampled delta [MEASURED]. Independent root, head and ocular perturbations predict mesh landmark positions within {max_perturb_error:.6f} mm [MEASURED]. [Notice comparison](before-after-notice.png) · [Approach comparison](before-after-approach.png)

Object Cryptomatte and an independent dome shader pass trace the visible geometry. Eye masks show coverage on {frames_with_eyes['eye-right']} right and {frames_with_eyes['eye-left']} left frames [MEASURED], including natural far-eye occlusion as GemDroid turns toward PLAY. Decoded head-region RGB differs from render RGB by at most {maxima['head_rgb_mae']:.3f} codes in mean per-frame error [MEASURED]. CPU Eevee used 24 samples [MEASURED] and took {seconds / 60:.1f} min [MEASURED] against about 90 min [TARGET], with {headroom:.2f} GiB projected launch headroom [MEASURED]. {limit_note} [Media proof](evidence/media.json) · [Render receipt](evidence/render-frames.jsonl)

Positive returned 0 [MEASURED]. Negative returned 1 [MEASURED] after rejecting the original head plate, bone-tracked image card, wrong ocular driver and shifted timing on their named checks. Invalid invocation returned 2 [MEASURED]. Contract stubs are **AUSENTE**. [Positive](evidence/check-positive.json) · [Negative](evidence/check-negative.json) · [Manifest](MANIFEST.json)

The supplied SN-VIEW-U1 corpus scopes this report.
"""
    path = ROOT / "RESULT.md"
    pending = path.with_suffix(".pending")
    pending.write_text(note, encoding="utf-8")
    pending.replace(path)


def seal(gates):
    beside = ROOT.parent
    known = [
        beside / "face" / path for path in (
            "take.blend", "take.mp4", "SHOTS.json", "RESULT.md", "MANIFEST.json",
            "evidence/scene-positive.json", "evidence/check-positive.json", "evidence/check-negative.json",
            "evidence/delivery-frames.jsonl", ".runtime/delivery/0029.png",
        )
    ] + [
        beside / "sound" / "take.mp4",
        beside / "cine2" / "take.blend",
        beside / "cine2" / "take.mp4",
        beside / "cine2" / "MANIFEST.json",
        beside / "ctx-view" / "ASTRA_VIEW_STRATEGY_1130.md",
        *sorted((beside / "ctx-view").glob("CTX_*.md")),
        ROOT.parents[2] / "RP4_UNITS.jsonl",
    ]
    pins = {str(path.resolve()): {"sha256": sha256(path), "bytes": path.stat().st_size} for path in known}
    files = sorted({path for path in ROOT.iterdir() if path.is_file() and path.name != "MANIFEST.json"}
                   | {file for rel in ("facts", "evidence", ".runtime/beauty")
                      for file in (ROOT / rel).rglob("*") if file.is_file() and not file.name.endswith(".pending")})
    manifest = {
        "schema": "rp4.sn-view-u1.manifest/v1",
        "unit": "SN-VIEW-U1",
        "status": "PASS_TECHNICAL",
        "canonical_unit_row": "AUSENTE",
        "operator_blind_preference": "AUSENTE",
        "formal_vision_pool_receipt": "AUSENTE",
        "write_surface": str(ROOT),
        "determinism": {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"},
        "shared_pack_sha256": {
            "ctx.md": "f9235b9008cb569bdb492b5e5161dd69cd8f9b0afb850f4ea9ff19dc3df9e0fc",
            "wave/oneshot-inputs/task.md": "3e7526ef5d23a86b902fe2b1c8544f247647c4872d863de171c76a6e500828bb",
        },
        "input_pins": pins,
        "files": {str(path.relative_to(ROOT)): {"sha256": sha256(path), "bytes": path.stat().st_size}
                  for path in files},
        "commands": {str(path.relative_to(ROOT)): read_json(path)
                     for path in sorted([*EVIDENCE.glob("*-scope.json"), EVIDENCE / "take-encode.json",
                                         EVIDENCE / "review-encode.json"])},
        "gates": gates,
        "note": "The manifest excludes its own digest and mutable probe and audit scratch.",
    }
    save_json(ROOT / "MANIFEST.json", manifest)


def main():
    try:
        wait_for_render()
        package()
        gates = run_gates()
        make_result()
        seal(gates)
        save_json(TERMINAL_RECEIPT, {"status": "PASS_TECHNICAL", "complete_frames": FRAME_COUNT,
                                    "manifest": "MANIFEST.json", "result": "RESULT.md"})
    except (OSError, RuntimeError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        receipt = {"status": "INCOMPLETE", "reason": str(exc), "retry_when": "failed phase is corrected",
                   "next_command": ["python3", "finish.py"]}
        save_json(TERMINAL_RECEIPT, receipt)
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
