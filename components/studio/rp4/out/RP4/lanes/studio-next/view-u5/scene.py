"""Build and replay U5 layer checkpoints through Blender background mode."""
import importlib.util
import json
from pathlib import Path
import sys
import time

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import contact
import geometry_gate
import overlap
from inputs import EVIDENCE, RUNTIME, STAGES, U1B, U2, U4, read, sha, verify_u4, write
from scope import GIB, available, closed_window

sys.path.insert(0, str(U1B))
from render_take import software_renderer
import scene_adapter

sys.path.insert(0, str(U2))
from view import Raster, View

# Only frames with changed evaluated pose need a new composite.
ARM_FRAMES = range(contact.START + 1, contact.END)
ANTENNA_FRAMES = range(241, 288)
RENDER_FRAMES = tuple(sorted(set(ARM_FRAMES) | set(ANTENNA_FRAMES)))
FILM = Raster(1920, 1080)


def continuity():
    path = U4 / "scene.py"
    spec = importlib.util.spec_from_file_location("u4_scene", path)
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    if source.capture_performance is not scene_adapter.capture:
        raise ValueError("U4 continuity requires the U1B face-axis adapter")
    cuts = verify_u4()
    observed = source.observations()
    contracted = source.evaluate(observed)
    framing, reach, _, _ = source.measure_contact()
    motion = source.relative_motion(reach)
    failures = [f"cut:{name}" for name, result in contracted["derived"].items()
                if result != cuts["derived"][name]]
    if any(row["failures"] for row in framing):
        failures.append("u4_contact_framing")
    if motion < source.FRAMING["minimum_wrist_travel_px"]:
        failures.append("u4_wrist_progress")
    return {"failures": failures, "cut_table": observed, **contracted,
            "framing": framing, "wrist_motion_px": motion}


def antenna_summary(geo):
    summary = {}
    for side, rows in geo.items():
        peak = max(rows, key=lambda row: row["tip_travel_mm"])
        delta = peak["tip_delta_mm"]
        unit = [x / peak["tip_travel_mm"] for x in delta] if peak["tip_travel_mm"] else [0.] * 3

        def signed(row):
            return sum(a*b for a,b in zip(row["tip_delta_mm"], unit, strict=True))

        after = [row for row in rows if row["frame"] > peak["frame"]]
        recoil = min(after, key=signed)
        summary[side] = {"peak": peak, "rebound_mm": signed(recoil), "rebound_frame": recoil["frame"],
                         "settled_mm": rows[-1]["tip_travel_mm"],
                         "root_max_mm": max(row["base_delta_mm"] for row in rows),
                         "later_max_mm": max(row["tip_travel_mm"] for row in rows if row["frame"] >= 270)}
    return summary


def antenna_pass(summary):
    return all(254 <= v["peak"]["frame"] <= 261 and v["peak"]["tip_travel_mm"] >= 47
               and v["peak"]["shift_px"] is not None and v["peak"]["shift_px"] >= 24
               and v["peak"]["in_frame"] and v["rebound_mm"] <= -18 and v["settled_mm"] < 1
               and v["root_max_mm"] < 1 for v in summary.values())


def record(scene, stage, reference):
    result = geometry_gate.evaluate(scene, reference)
    cuts = verify_u4()
    if sorted(result["markers"]) != sorted(cuts["markers"]):
        result["failures"].append("protected_cut_markers")
    if stage in ("overlap", "polish"):
        result["antenna"] = antenna_summary(geometry_gate.antenna_metrics(scene, View, FILM))
        if not antenna_pass(result["antenna"]):
            result["failures"].append("rigid_or_unsettled_antenna")
    return result


def build():
    scene = bpy.context.scene
    verify_u4()
    reference = geometry_gate.reference(scene)
    write(EVIDENCE / "reference.json", reference)
    steps = list(range(contact.START*4, contact.END*4+1))
    dense = [i/4 for i in steps]
    sparse = sorted({float(row[0]) for row in contact.BASE} |
                    {float(i) for i in range(contact.FIRST, contact.LAST+1)})
    source = contact.source_samples(scene, dense)
    for stage in STAGES:
        checkpoint(["./run.sh"])
        if stage in ("blocking", "spline", "polish"):
            contact.bake(scene, source, sparse if stage == "blocking" else dense, stage)
        else:
            overlap.add(scene)
        row = record(scene, stage, reference)
        report = EVIDENCE / f"{stage}.json"
        write(report, row)
        if row["failures"]:
            raise ValueError(f"{stage} gate: {row['failures']}: {report}")
        path = ROOT / "layers" / f"{stage}.blend" if stage != "polish" else ROOT / "take.blend"
        contact.seek(scene, contact.FIRST)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        row["checkpoint"] = {"path": str(path.relative_to(ROOT)), "sha256": sha(path)}
        write(report, row)
        print(f"checkpoint {stage}: {path}", flush=True)


def checkpoint(next_command):
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": next_command}), flush=True)
        sys.exit(7)


def render():
    scene = bpy.context.scene
    scene.render.use_sequencer = False
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 12
    scene.node_tree.nodes["VIEW | coverage output"].mute = True
    scene_sha = sha(ROOT / "take.blend")
    beauty = RUNTIME / "beauty"
    receipts = EVIDENCE / "render"
    beauty.mkdir(parents=True, exist_ok=True)
    receipts.mkdir(parents=True, exist_ok=True)
    renderer = None
    for frame in RENDER_FRAMES:
        checkpoint(["./run.sh"])
        path = beauty / f"{frame:04d}.png"
        receipt = receipts / f"{frame:04d}.json"
        if path.is_file() and receipt.is_file():
            row = read(receipt)
            if (row["scene_sha256"] == scene_sha and row["sha256"] == sha(path)
                    and row["samples"] == scene.eevee.taa_render_samples):
                continue
        contact.seek(scene, frame)
        started = time.monotonic()
        temporary = path.with_suffix(".pending.png")
        scene.render.filepath = str(temporary)
        bpy.ops.render.render(write_still=True)
        if renderer is None:
            renderer = software_renderer()
        temporary.replace(path)
        write(receipt, {"frame": frame, "sha256": sha(path), "scene_sha256": scene_sha,
                        "renderer": renderer, "samples": scene.eevee.taa_render_samples,
                        "elapsed_s": time.monotonic()-started})
        print(f"rendered {frame} in {time.monotonic()-started:.1f} s", flush=True)


def main():
    mode, = sys.argv[sys.argv.index("--") + 1:]
    {"build": build, "render": render}[mode]()


if __name__ == "__main__":
    main()
