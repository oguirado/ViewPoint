# SPDX-License-Identifier: AGPL-3.0-only
"""Production render stage for the existing Visual QA journal contract."""
import hashlib
import sys
from pathlib import Path

import bpy

# The launcher puts the existing journal worker and Studio package on sys.path.
import drive_scene as journal
from viewpoint.episode_local import common as C, gpu


def device_row(row, kind, index):
    return {"kind": kind, "render_index": index, "device": row["device"], "oidn": row["oidn"],
            "retries": row["retries"], "render_ms": round(row["render_s"] * 1000),
            "denoise_ms": round(row["denoise_s"] * 1000), "write_ms": round(row["write_s"] * 1000)}



def entry():
    parser = journal.Parser()
    for key in ("journal", "profile", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--threads", type=int, required=True)
    parser.add_argument("--cycles-device", choices=("CUDA",), required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    spec = journal.load_json(args.journal)
    profile = journal.load_json(args.profile)
    scene = journal.select_scene(bpy, spec)
    journal.assign_indices(bpy)
    journal.apply_profile(scene, spec, profile, args.threads)
    journal.apply_ops(bpy, scene, spec)
    configuration = gpu.configure_with_retry(bpy, scene, "cycles-oidn", profile["samples"])
    roster = spec["frames"]
    frames = roster.get("list") if "list" in roster else range(roster["start"], roster["end"] + 1, roster["step"])
    still = next((op["count"] for op in spec["ops"] if op["op"] == "still"), 0)
    out = args.out
    (out / "raw").mkdir(parents=True)
    if still:
        (out / "still" / "raw").mkdir(parents=True)
    rows, seeds, devices = [], [], []
    renderer = gpu.Renderer(bpy, scene)

    def capture(frame, index, path):
        seed = journal.cycles_seed(0, spec["seed"], 0 if spec["seed_mode"] == "fixed" else index)
        scene.cycles.seed = seed
        return renderer.render(frame, path), seed

    try:
        for frame in frames:
            device, seed = capture(frame, frame, out / "raw" / f"frame_{frame:06d}.png")
            rows.extend(journal.bounds(bpy, scene, frame, *spec["res"]))
            seeds.append({"render_index": frame, "seed": seed})
            devices.append(device_row(device, "frame", frame))
        for index in range(1, still + 1):
            device, _ = capture(frames[0], index, out / "still" / "raw" / f"still_{index:06d}.png")
            devices.append(device_row(device, "still", index))
    finally:
        renderer.close()
    with (out / "bounds.jsonl").open("wb") as stream:
        for row in rows:
            stream.write(journal.canonical(row))
    build_hash = bpy.app.build_hash.decode() if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash)
    backend = {"version_string": bpy.app.version_string, "build_hash": build_hash, "engine": scene.render.engine,
               "device": "CUDA", "name": devices[0]["device"]["name"], "denoiser": "OIDN CUDA"}
    meta = {"blender": {"version": bpy.app.version_string, "build_hash": build_hash},
            "backend_fp": hashlib.sha256(journal.canonical(backend)).hexdigest()[:16], "backend": backend,
            "seeds": seeds, "warnings": journal.warnings(bpy, scene), "device_readbacks": devices,
            "configuration": configuration,
            "view_transform": scene.view_settings.view_transform, "look": scene.view_settings.look}
    journal.write(out / "drive.meta.json", meta)
    return meta


def guarded_entry():
    try:
        return entry()
    except C.Refusal as exc:
        raise journal.DriveError(exc.reason, str(exc), 5) from exc


if __name__ == "__main__":
    journal.run(guarded_entry)
