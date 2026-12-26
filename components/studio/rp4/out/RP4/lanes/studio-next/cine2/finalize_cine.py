"""Seal the lane files and write the measured one-page result."""
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import sys

from package_cine import sha

ROOT = Path(__file__).resolve().parent
E = ROOT / "evidence"
GIB = 1024 ** 3


def data(name):
    return json.loads((E / name).read_text())


def fmt(value, unit, digits=1):
    separator = "" if unit == "%" else " "
    return f"{value:,.{digits}f}{separator}{unit} [MEASURED]"


def result(positive, negative, scopes):
    if positive["rc"] != 0 or negative["rc"] != 1:
        raise RuntimeError("Both required gate returns must be observed before sealing")
    frames = [json.loads(line) for line in (E / "delivery-frames.jsonl").read_text().splitlines()]
    gap_rows = positive["gap"]["frames"]
    before = sum(r["before_pixels"] for r in gap_rows.values())
    after = sum(r["after_pixels"] for r in gap_rows.values())
    min_reduction = min(r["reduction"] for r in gap_rows.values())
    max_dark = max(r["after_pixels"] for r in gap_rows.values())
    min_edge_reduction = min(r["reduction"] for r in positive["edge"]["frames"].values())
    noise = positive["wall_noise"]
    control = negative["single_sample_control_on_noise_check"]["tested_rms"]
    geometry = data("geometry.json")
    graphics = data("delivery-graphics.json")
    shot = positive["timeline"]["candidate"]
    runtime = next(r["wall_seconds"] for r in scopes if r["label"] == "delivery")
    headroom = min(r["projected_headroom_bytes"] / GIB for r in scopes if r.get("rc") == 0)
    cuts = ", ".join(str(x) for x in positive["timeline"]["candidate_cuts"]["cut_frames"])
    return f"""# SN-V-CINE2 · Studio cinematic revision

**PASS_TECHNICAL.** The take decoded at **{shot["resolution"][0]} × {shot["resolution"][1]}, {shot["fps"].split("/")[0]} fps and {shot["frames"]} frames [MEASURED]**. All decoded timestamps matched the edit clock. Cuts remained at **{cuts} [MEASURED]**. Camera, focus, lighting and bone-pose signatures matched the source at every frame. The rebuilt hand reaches the original press plane within **{fmt(geometry["press_plane_error_mm"], "mm", 5)}**. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Motion receipt](evidence/motion-identity.json)

The articulated neck seat closes the dome opening. The four Reaction masks counted **{before:,} → {after:,} dark pixels [MEASURED]**, with at least **{fmt(min_reduction*100, "%")}** removed in each frame and a worst frame of **{max_dark:,} px [MEASURED]**. The gate requires **80% [TARGET]** and fewer than **8,000 px [TARGET]** per frame. The continuous forearm, hand cuff and rounded PLAY bezel reduced the torn-edge score by at least **{fmt(min_edge_reduction*100, "%")}** across the Contact crops, against **20% [TARGET]**. The rebuilt dome, beveled visor and rounded antenna stars remove the ragged highlights and tips. [Gap](before-after-gap.png) · [Contact](before-after-contact.png) · [Visor and tips](before-after-visor-tips.png)

Decoded flat-wall luma residual fell from **{noise["baseline_rms"]:.3f} to {noise["tested_rms"]:.3f} RMS [MEASURED]**. The native single-sample control measured **{control:.3f} RMS [MEASURED]** with denoise disabled. The positive gate returned **0 [MEASURED]**. The negative gate returned **1 [MEASURED]** after rejecting the source on gap and the single-sample control on noise. The invalid invocation returned **2 [MEASURED]**. [Wall patch](before-after-wall.png) · [Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)

The worker's CPU-only restriction selected Blender Eevee on **{graphics["renderer"]}**. Delivery used **{frames[0]["eevee_samples"]} samples, {frames[0]["denoise_mix"]*100:.0f}% denoise blend and a {frames[0]["shutter_frames"]:.2f}-frame motion-blur shutter [MEASURED]** with the original lens depth of field. The render took **{fmt(runtime/60, "min")}** against **90 min [TARGET]**. Median frame time was **{fmt(statistics.median(row["seconds"] for row in frames), "s")}**. Minimum projected RAM headroom was **{fmt(headroom, "GiB", 2)}**. [Delivery admission](evidence/delivery-scope.json) · [Graphics receipt](evidence/delivery-graphics.json)

The blind review contains **{positive["blind"]["frames"]} frames [MEASURED]** and keeps the X/Y assignment in the operator key. Operator preference and a formal vision-panel receipt are **AUSENTE**. The supplied assignment scoped the lane. The canonical RP4 unit row for SN-V-CINE2 is **AUSENTE** and required no stub. [Blind review](REVIEW_blind.mp4) · [Manifest](MANIFEST.json)
"""


def main():
    positive = data("check-positive.json")
    negative = data("check-negative.json")
    invalid = data("check-invalid.json")
    if invalid["rc"] != 2:
        raise RuntimeError("Invalid-input contrast did not issue rc 2")
    scope_paths = sorted(path for path in E.glob("*-scope.json"))
    scopes = [json.loads(path.read_text()) for path in scope_paths]
    (ROOT / "RESULT.md").write_text(result(positive, negative, scopes))
    waived = {"MANIFEST.json", "MANIFEST.pending"}
    files = {}
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if not path.is_file() or relative.parts[0] in (".runtime", "__pycache__") or relative.as_posix() in waived:
            continue
        files[relative.as_posix()] = {"bytes": path.stat().st_size, "sha256": sha(path)}

    gate_commands = [
        {"command": ["./check.sh", name], "rc": receipt["rc"], "receipt": f"evidence/check-{name}.json"}
        for name, receipt in (("positive", positive), ("negative", negative), ("invalid", invalid))
    ]
    scope_commands = [{"command": row["command"], "rc": row["rc"],
                       "receipt": str(path.relative_to(ROOT)), "label": row["label"]}
                      for path, row in zip(scope_paths, scopes)]
    commands = scope_commands + [
        {"command": ["python3", "scope.py", "scout", "take.blend", "--python", "render_cine.py", "--", "scout"],
         "rc": 143, "receipt": "evidence/scout-frames.jsonl",
         "observation": "All seven scout renders and their frame receipts completed before the command returned 143."},
        *data("encode-commands.json"), *data("finish-commands.json"), *gate_commands,
    ]
    manifest = {
        "schema": "rp4.sn-v-cine2.manifest/v1",
        "unit": "SN-V-CINE2",
        "status": "PASS_TECHNICAL",
        "context_package": {
            "ctx.md": {"sha256": "bbf7276f07d9e49b246be13d26e235a83c378c8aeca02a1962a2cc8a5e8425f8", "bytes": 3446},
            "wave/oneshot-inputs/task.md": {"sha256": "5cf4c8311b9da3500fba3c3a14bc2f01fee017b96e50eef1415a69c81e0a1036", "bytes": 4040},
        },
        "inputs": data("input-pins.json"),
        "source_statuses": {"SN-V-CINE": {"technical": "PASS_TECHNICAL", "carbon": "ACCEPT [CITED]"},
                            "run-i58fatf1": "PASS_LIVE_RENDER",
                            "RP4_UNITS.jsonl/SN-V-CINE2": "AUSENTE"},
        "operator_preference": "AUSENTE",
        "formal_vision_receipt": "AUSENTE",
        "gpu_trial": {"status": "AUSENTE", "reason": "The final task paragraph specifies no GPU by the worker."},
        "files": files,
        "commands": commands,
        "gates": {"positive": positive["rc"], "negative": negative["rc"], "invalid": invalid["rc"]},
        "sealed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    pending = ROOT / "MANIFEST.pending"
    pending.write_text(json.dumps(manifest, indent=2) + "\n")
    pending.replace(ROOT / "MANIFEST.json")
    print(json.dumps({"files": len(files), "gates": manifest["gates"]}))


if __name__ == "__main__":
    sys.exit(main())
