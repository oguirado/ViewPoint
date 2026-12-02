#!/usr/bin/env python3
"""Produce the final evidence set from layout_pkg.blend on the CPU (scoped Blender runs via tools/scope.py).

  python3 finalize.py build     rebuild layout_pkg.blend from the model (after any model change)
  python3 finalize.py evidence  info + 1080p Cycles ID masks + clay previews + contact-shadow probes, then JSON
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import gate  # noqa: E402
import sweep  # noqa: E402

WORK = ROOT / "work"
CAMS = ["CAM_M", "CAM_A1", "CAM_A2"]
CLAY_FRAMES = [150, 163, 169, 180, 193]
SHADOW_FRAMES = [121, 169, 193]
BLENDER = ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec", "-noaudio", "-t", "16"]


def scope(label, blend, script, args):
    out = WORK / f"final_{label}.json"
    cmd = ["/usr/bin/python3", "-I", "-B", str(ROOT / "tools" / "scope.py"), label, str(out), "--",
           *BLENDER, str(blend), "--python-exit-code", "4", "--python", str(ROOT / script), "--", *args]
    done = subprocess.run(cmd, capture_output=True, text=True)
    record = json.loads(out.read_text()) if out.exists() else {}
    if done.returncode or record.get("rc"):
        raise SystemExit(f"{label} failed rc={done.returncode}\n{done.stdout[-600:]}\n{done.stderr[-600:]}\n"
                         + (WORK / f"final_{label}.stderr").read_text()[-1500:] if (WORK / f"final_{label}.stderr").exists() else "")
    return record


def fresh(path):
    path = Path(path)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def build():
    record = scope("build", WORK / "layout_pkg.blend", "blend_build.py", [str(WORK / "layout_pkg.blend")])
    shutil.copyfile(WORK / "layout_pkg.blend", ROOT / "layout_pkg.blend")
    return record


def analyze_in_scope(label, directory):
    ram = gate.admit.admit()
    if ram["projected_headroom_bytes"] < gate.admit.FLOOR:
        raise SystemExit("ram_admission_hold")
    result = WORK / f"{label}.json"
    command = [sys.executable, "-IB", str(Path(__file__).resolve()), "analyze", label, str(directory), str(result)]
    receipt = gate.run_in_scope(WORK, label, command, [])
    if receipt["rc"] != 0:
        raise SystemExit(f"{label}_rc_{receipt['rc']}")
    return json.loads(result.read_text()), receipt


def inside_analysis(label, directory, output):
    gate.verify_scope()
    gate.admit.checkpoint()
    motion = gate.frozen_motion()
    if label == "final_mask_analysis":
        analysis = gate.analyze(directory, motion, CAMS)
        result = {"rows": gate.summary(analysis, motion),
                  "checks": {c: analysis[c]["verdict"]["checks"] for c in CAMS}}
    else:
        result = gate.shadow_metrics(directory, motion, SHADOW_FRAMES, gate.sha(gate.BLEND))
    Path(output).write_text(json.dumps(result, sort_keys=True) + "\n")


def evidence():
    blend = ROOT / "layout_pkg.blend"
    motion = gate.frozen_motion()
    records = {}
    # scene facts
    scope("info", blend, "measure.py", ["info"])
    info_line = next(l for l in (WORK / "final_info.stdout").read_text().splitlines() if l.startswith("INFO_JSON "))
    info = json.loads(info_line[len("INFO_JSON "):])
    (ROOT / "metrics" / "package_info.json").write_text(json.dumps(info, indent=1, sort_keys=True) + "\n")
    # 1920x1080 Cycles ID masks for the delivered cameras
    masks = fresh(WORK / "final_masks")
    records["masks"] = scope("masks", blend, "measure.py", ["masks", "--out", str(masks), "--cams", ",".join(CAMS)])
    analysis, records["mask_analysis"] = analyze_in_scope("final_mask_analysis", masks)
    rows = analysis["rows"]
    keep = fresh(ROOT / "preview" / "masks")
    for cam in CAMS:
        for frame in (150, 163, 169, 180):
            shutil.copyfile(masks / cam / f"{frame:03d}_composite.png", keep / f"{cam}_{frame:03d}_composite.png")
    shutil.copyfile(masks / "masks_log.json", ROOT / "metrics" / "masks_log.json")
    (ROOT / "metrics" / "final_measurement.json").write_text(json.dumps({
        "measurement_tag": "[MEASURED]", "source": "layout_pkg.blend reopened; Cycles CPU, 1 sample, emission ID materials",
        "resolution": [1920, 1080], "gpu": info["gpu"], "gates_sha256": gate.sha(ROOT / "GATES.json"),
        "frozen_motion_sha256": sweep.digest(motion), "cameras": rows,
        "checks_per_camera": analysis["checks"],
        "all_pass": all(r["pass"] for r in rows.values())}, indent=1, sort_keys=True) + "\n")
    # clay previews
    clay = fresh(WORK / "final_clay")
    records["clay"] = scope("clay", blend, "measure.py", ["clay", "--out", str(clay), "--cams", ",".join(CAMS),
                                                           "--frames", ",".join(str(f) for f in CLAY_FRAMES), "--pct", "50", "--samples", "256"])
    target = fresh(ROOT / "preview" / "clay")
    for path in sorted(clay.glob("*.png")):
        shutil.copyfile(path, target / path.name)
    shutil.copyfile(clay / "clay_log.json", target / "clay_log.json")
    # contact-shadow probes on the master
    shadow = fresh(WORK / "final_shadow")
    records["shadow"] = scope("shadow", blend, "measure.py", ["shadow", "--out", str(shadow), "--cam", "CAM_M",
                                                              "--frames", ",".join(str(f) for f in SHADOW_FRAMES), "--pct", "50"])
    target = fresh(ROOT / "preview" / "shadow")
    for path in sorted(shadow.glob("*.png")):
        shutil.copyfile(path, target / path.name)
    shutil.copyfile(shadow / "shadow_log.json", target / "shadow_log.json")
    metrics, records["shadow_analysis"] = analyze_in_scope("final_shadow_analysis", target)
    (ROOT / "metrics" / "contact_shadows.json").write_text(json.dumps({
        "measurement_tag": "[MEASURED]", "source": "Cycles CPU clay renders, 256 samples, AgX; frames on CAM_M at 960x540",
        "probe": "floor pixels 5-40 mm outside each boot base / stand foot, visible to CAM_M; darkening = 1 - L(shaded)/L(reference)",
        "frames": metrics}, indent=1, sort_keys=True) + "\n")
    (ROOT / "metrics" / "finalize_records.json").write_text(json.dumps(records, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"all_pass": all(r["pass"] for r in rows.values()),
                      "cameras": {c: {"pass": r["pass"], "failed": r["failed"], "stroke_px": r["stroke_px"]} for c, r in rows.items()},
                      "shadows": metrics}, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "analyze":
        inside_analysis(*sys.argv[2:])
    else:
        {"build": build, "evidence": evidence}[sys.argv[1]]()
