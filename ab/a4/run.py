#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Capture and qualify one retained EEVEE shot on Mesa and NVIDIA EGL."""
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
AB = HERE.parent
RUN = HERE / "runs" / "reaction"
RETAINED_CPU = AB / "runs" / "reaction" / "gate-det"
CPU_REPLAY = RUN / "cpu-replay"


def blender_worker(job_file, runtime):
    import bpy

    sys.path.insert(0, runtime)
    from viewpoint.episode_local import episode_shot as retained

    job = json.loads(Path(job_file).read_bytes())
    shot, frames = job["shot"], job["frames"]
    check = retained.C.require
    started = time.monotonic()
    check(bpy.app.background and bpy.app.version == (4, 0, 2)
          and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
          and os.getenv("EGL_PLATFORM") == "surfaceless", "HOLD_PAIR", "headless Blender 4.0.2")
    source = Path(job["scene"])
    check(retained.C.sha_file(source) == shot["source"]["scene_sha256"], "HOLD_PAIR", "scene digest")
    scene = retained.open_scene(source)
    render = scene.render
    load_s = time.monotonic() - started
    check(scene.name == shot["scene_name"]
          and [render.resolution_x, render.resolution_y, render.resolution_percentage] == [*shot["resolution"], 100]
          and [render.fps, render.fps_base] == [shot["fps"], 1]
          and [scene.frame_start, scene.frame_end] == shot["take_frames"]
          and render.engine == shot["reference"]["engine"] == "BLENDER_EEVEE"
          and not render.use_border and not render.use_motion_blur
          and all(name in bpy.data.actions for name in shot["actions"]), "HOLD_PAIR", "scene readback")
    # Match the retained gate-det path, preserving other settings from the bound scene.
    scene.eevee.taa_render_samples = shot["reference"]["samples"]
    render.threads_mode, render.threads = "FIXED", shot["threads"]
    render.use_sequencer = False
    image = render.image_settings
    image.file_format, image.color_mode, image.color_depth, image.compression = "PNG", "RGB", "8", 12
    pending = [scene.node_tree] if scene.node_tree is not None else []
    seen = set()
    while pending:
        tree = pending.pop()
        if tree in seen:
            continue
        seen.add(tree)
        for node in tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True
            elif node.type == "GROUP" and node.node_tree is not None:
                pending.append(node.node_tree)
    for name in retained.STAMPS:
        if hasattr(render, name):
            setattr(render, name, False)

    def settings():
        eevee = scene.eevee
        values = {prop.identifier: list(value) if getattr(prop, "is_array", False) else value
                  for prop in eevee.bl_rna.properties
                  if prop.type in {"BOOLEAN", "INT", "FLOAT", "ENUM", "STRING"}
                  for value in [getattr(eevee, prop.identifier)]}
        return {
            "engine": render.engine, "eevee": values, "denoiser": "OFF",
            "display": retained.display_settings(scene), "resolution": [render.resolution_x, render.resolution_y],
            "resolution_percentage": render.resolution_percentage, "fps": render.fps, "fps_base": render.fps_base,
            "threads_mode": render.threads_mode, "threads": render.threads,
            "persistent": render.use_persistent_data, "border": render.use_border,
            "motion_blur": render.use_motion_blur, "sequencer": render.use_sequencer,
            "compositing": render.use_compositing, "film_transparent": render.film_transparent,
            "image": [image.file_format, image.color_mode, image.color_depth, image.compression],
            "pixel_aspect": [render.pixel_aspect_x, render.pixel_aspect_y],
        }

    def device_readback(frame):
        nodes = set()
        for fd in Path("/proc/self/fd").iterdir():
            try:
                node = os.readlink(fd)
            except FileNotFoundError:
                continue
            if node.startswith(("/dev/nvidia", "/dev/dri/renderD")):
                nodes.add(node)
        import gpu
        device = {"vendor": gpu.platform.vendor_get(), "renderer": gpu.platform.renderer_get(),
                  "backend": gpu.platform.backend_type_get(), "nodes": sorted(nodes)}
        if job["device"] == "gpu":
            check("nvidia" in device["vendor"].lower() and "gb10" in device["renderer"].lower()
                  and "/dev/nvidiactl" in nodes and any(node.startswith("/dev/dri/renderD") for node in nodes),
                  "HOLD_DEVICE", f"GB10 EGL context at {frame}: {device}")
        else:
            check("llvmpipe" in device["renderer"].lower() and not nodes,
                  "HOLD_DEVICE", f"llvmpipe EGL context at {frame}: {device}")
        check(device["backend"] == "OPENGL", "HOLD_DEVICE", f"OpenGL at {frame}")
        return device

    output = Path(job["output"])
    pngs = output / "frames"
    pngs.mkdir()
    rows = []
    frozen = None
    for frame in frames:
        scene.frame_set(frame)
        camera = next(name for first, name in reversed(shot["camera_cuts"]) if first <= frame)
        check(scene.camera and scene.camera.name == camera, "HOLD_PAIR", f"camera at {frame}")
        observed = settings()
        if frozen is None:
            frozen = observed
        check(observed == frozen and observed["display"] == shot["display"], "HOLD_PAIR", f"settings at {frame}")
        target = pngs / f"{frame:04d}.png"
        render.filepath = str(target)
        print(f"A4_BEGIN {frame}", flush=True)
        started = time.monotonic()
        status = bpy.ops.render.render()
        rendered = time.monotonic()
        check(status == {"FINISHED"}, "HOLD_DEVICE", f"incomplete render at {frame}")
        device = device_readback(frame)
        print("A4_DEVICE " + json.dumps({"frame": frame, **device}, sort_keys=True), flush=True)
        bpy.data.images["Render Result"].save_render(str(target), scene=scene)
        written = time.monotonic()
        rows.append({"frame": frame, "camera": camera, "render_s": rendered - started,
                     "write_s": written - rendered, "sha256": retained.C.sha_file(target), "device": device})
        print(f"A4_END {frame}", flush=True)
    contexts = []
    for frame in job.get("probe_frames", []):
        scene.frame_set(frame)
        check(settings() == frozen, "HOLD_PAIR", f"settings at probe frame {frame}")
        row = {"frame": frame, **device_readback(frame)}
        contexts.append(row)
        print("A4_CONTEXT " + json.dumps(row, sort_keys=True), flush=True)
    retained.C.write(output / "blender.json", {
        "settings": frozen, "scene_sha256": shot["source"]["scene_sha256"], "scene_name": scene.name,
        "actions": [name for name in shot["actions"] if name in bpy.data.actions],
        "blender": bpy.app.version_string, "frames": rows, "load_s": load_s, "context_probe": contexts,
    })


if "--a4-blender" in sys.argv:
    marker = sys.argv.index("--a4-blender")
    blender_worker(*sys.argv[marker + 1:])
    sys.exit(0)

import subprocess
from tempfile import TemporaryDirectory

sys.path.insert(0, str(AB))
import measure as M
import render as R

PHASES = ("cold", "warm")
DEVICES = ("cpu", "gpu")
LIMITS = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
SHOT_PIN = "653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f"
PREREG = HERE / "prereg.json"
PROBE = RUN / "context"
CPU_PINS = {
    "cold": "f8a64b99b7bb0248b075e980e8dfbaec02e5c24a046b5a3a7e92d20af2043598",
    "warm": "30a275289936c07248e1d8d2c528b5cd46651f51636d6851ff951e5f357b01bd",
}


def binding():
    shot = M.read(R.SHOT)
    M.require(M.digest(R.SHOT) == SHOT_PIN, "HOLD_PAIR", "A2 shot digest")
    start, end = shot["excerpt_frames"]
    return shot, list(range(start, end + 1))


def output_root():
    parent = RUN.parent
    M.require(CPU_REPLAY.resolve() == CPU_REPLAY and RUN.resolve() == RUN and parent.resolve() == parent,
              "HOLD_PAIR", "symlinked output")
    parent.mkdir(exist_ok=True, mode=0o700)
    RUN.mkdir(exist_ok=True, mode=0o700)


def scope_ok(scope):
    before, after = scope["memory_events_before"], scope["memory_events_after"]
    M.require(scope["cgroup"].endswith(".scope") and scope["limits_bytes"] == LIMITS
              and scope["cpus"] == list(range(16)) and scope["mem_available_bytes"] >= 20 << 30
              and 0 < scope["peak_cgroup_bytes"] < LIMITS["memory.max"]
              and all(after[key] == before[key] for key in ("max", "oom", "oom_kill")),
              "HOLD_SCOPE", "scope limits, CPU affinity, memory admission or OOM")


def scoped_render(plan_path):
    plan = M.read(plan_path)
    phase = plan_path.parent.parent
    group, scope = R.launch.studio_media_scope()
    env = R.host.profile_environment(R.host.RUNTIME, "gate-det")
    cache = phase.parent / "shader-cache"
    env.update(HOME=str(phase), XDG_CACHE_HOME=str(cache), PYTHONHASHSEED="0", LP_NUM_THREADS="16")
    prefix = R.host.sandbox(phase, plan["reads"])
    mounts = ["--bind", str(cache), str(cache)]
    if plan["device"] == "gpu":
        for key in ("LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER", "MESA_SHADER_CACHE_DISABLE"):
            env.pop(key)
        vendor = "/usr/share/glvnd/egl_vendor.d/10_nvidia.json"
        M.require(Path(vendor).is_file(), "HOLD_DEVICE", "NVIDIA EGL vendor unavailable")
        env.update(__EGL_VENDOR_LIBRARY_FILENAMES=vendor, __GL_SHADER_DISK_CACHE="1",
                   __GL_SHADER_DISK_CACHE_PATH=str(cache))
        mounts += ["--ro-bind", "/sys", "/sys"]
        for path in ("/dev/dri", "/dev/nvidia-modeset", *R.host.cuda_devices()):
            if Path(path).exists():
                mounts += ["--dev-bind", path, path]
    else:
        env["MESA_LOADER_DRIVER_OVERRIDE"] = "llvmpipe"
    prefix[-1:-1] = mounts
    rss = plan_path.with_name("rss")
    before = R.memory_events(group)
    result = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(rss), *prefix, *plan["argv"]],
                            env=env, stdin=subprocess.DEVNULL, check=False)
    scope |= {"peak_cgroup_bytes": int((group / "memory.peak").read_text()),
              "memory_events_before": before, "memory_events_after": R.memory_events(group)}
    rss_rows = rss.read_text().splitlines() if rss.exists() else []
    M.write(plan_path.with_name("execution.json"),
            {"scope": scope, "rc": result.returncode, "rss": int(rss_rows[-1]) if rss_rows else None})


def capture_trial(root, device, iteration, shot, frames, probe_frames=()):
    parent = root / device
    M.require(parent.resolve() == parent, "HOLD_PAIR", "symlinked device directory")
    parent.mkdir(exist_ok=True, mode=0o700)
    phase = parent / iteration
    phase.mkdir(mode=0o700)
    cache = parent / "shader-cache"
    cache.mkdir(exist_ok=True, mode=0o700)
    M.require(not cache.is_symlink() and (iteration != "cold" or not list(cache.iterdir())),
              "HOLD_PAIR", "cold cache must start empty")
    scene, audio = R.source(shot, Path.home() / shot["source"]["pilot_relative_to_home"])
    job = phase / "job.json"
    M.write(job, {"shot": shot, "frames": frames, "scene": str(scene), "output": str(phase),
                  "device": device, "probe_frames": list(probe_frames)})
    argv = R.launch.studio_retained_shot_argv(Path(__file__), job, "gate-det", shot["threads"])
    argv[-2:] = ["--a4-blender", str(job), str(R.STUDIO_RUNTIME)]
    log = phase / "blender.log"
    started = time.monotonic()
    load_start = list(os.getloadavg())
    M.require(R.host.available() >= 20 << 30, "HOLD_ADMISSION", "before render")
    with TemporaryDirectory(prefix=".invoke-", dir=phase) as temporary:
        plan = Path(temporary) / "plan.json"
        M.write(plan, {"argv": argv, "device": device,
                       "reads": list(map(str, (Path(__file__), R.STUDIO_RUNTIME, scene.parent)))})
        cmd = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no",
               "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0", "--", "taskset", "-c", "0-15",
               "timeout", "--kill-after=5s", "2400s", sys.executable, "-B", __file__, "_render", str(plan)]
        with log.open("wb") as stream:
            result = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    check=False)
        outcome = plan.with_name("execution.json")
        M.require(result.returncode == 0 and outcome.is_file(), "HOLD_SCOPE", R.failure_output(result, log))
        execution = M.read(outcome)
    render_wall = time.monotonic() - started
    scope_ok(execution["scope"])
    if execution["rc"] != 0:
        details = R.failure_output(result, log)
        code = "HOLD_DEVICE" if "HOLD_DEVICE" in details else "HOLD_PAIR"
        raise M.Hold(code, details)
    M.require(type(execution["rss"]) is int and execution["rss"] > 0, "HOLD_TIMING", "render peak RSS")
    observed = M.read(phase / "blender.json")
    movie = phase / "take.mp4"
    encode = R.encode(shot, frames, phase / "frames", audio)
    encode[-1] = str(movie)
    _, encode_s, mux_rss, encode_scope = R.invoke(encode, phase, [audio.parent], log=phase / "encode.log")
    wall_s = time.monotonic() - started
    load_end = list(os.getloadavg())
    decoded, hashes, _ = M.decode(movie, phase, shot, frames, R.capture)
    duration = decoded["count"] / shot["fps"]
    timing = {"load_s": observed.pop("load_s"), "render_s": sum(row["render_s"] for row in observed["frames"]),
              "denoise_s": 0.0, "writes_s": sum(row["write_s"] for row in observed["frames"]),
              "blender_wall_s": render_wall, "encode_s": encode_s, "wall_s": wall_s,
              "decoded_seconds": duration, "wall_s_per_decoded_s": wall_s / duration,
              "peak_rss_kib": max(execution["rss"], mux_rss),
              "load_averages_start": load_start, "load_averages_end": load_end}
    record = observed | {"schema": "vp3d.a4-arm/v1", "shot_sha256": SHOT_PIN, "device": device,
                         "iteration": iteration, "argv": argv, "encode_argv": encode, "codec": shot["codec"],
                         "decoded": decoded, "frame_digests": hashes, "timing": timing,
                         "render_scope": execution["scope"], "encode_scope": encode_scope,
                         "files": {name: M.digest(phase / name) for name in ("take.mp4", "blender.log")}}
    M.write(phase / "receipt.json", record)
    print(f"PASS_A4_CAPTURE {device} {iteration} {len(frames)} frames", flush=True)


def capture_main():
    R.launch.studio_media_scope()
    mode = sys.argv[1]
    if mode == "_render":
        scoped_render(Path(sys.argv[2]))
    else:
        device, iteration = sys.argv[2:]
        M.require(device in DEVICES and iteration in PHASES, "HOLD_PAIR", "capture device or phase")
        shot, frames = binding()
        output_root()
        root = CPU_REPLAY if device == "cpu" else RUN
        root.mkdir(exist_ok=True, mode=0o700)
        capture_trial(root, device, iteration, shot, frames)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in {"capture", "_render"}:
    capture_main()
    sys.exit(0)

import argparse
from copy import deepcopy
import fcntl
import math
import re
import secrets
import stat
import statistics

LABELS = tuple(f"clip-{suffix}.mp4" for suffix in "ab")
KEY_NAME = "pair.key"
FLOOR = RUN / "aa-floor.json"
START = RUN / "comparison-start.json"
COMPARISON = RUN / "comparison.json"
REPLAY = CPU_REPLAY / "replay.json"
CONTROLS = {
    "prereg-after": "HOLD_PREREG",
    "cpu-labelled-gpu": "HOLD_DEVICE",
    "settings-drift": "HOLD_PAIR",
    "label-leak": "HOLD_LABEL_EXPOSED",
}


def phase_path(device, iteration, root=RUN):
    if device == "cpu" and root == RUN:
        return RETAINED_CPU / iteration
    return root / device / iteration


def validate_device(device, readback):
    M.require(isinstance(readback, dict)
              and all(isinstance(readback.get(field), str) for field in ("renderer", "vendor", "backend"))
              and isinstance(readback.get("nodes"), list)
              and all(isinstance(node, str) for node in readback["nodes"]),
              "HOLD_DEVICE", f"missing or malformed {device} renderer readback")
    renderer, vendor, nodes = readback["renderer"].lower(), readback["vendor"].lower(), readback["nodes"]
    matched = ("nvidia" in vendor and "gb10" in renderer and "/dev/nvidiactl" in nodes
               and any(re.fullmatch(r"/dev/nvidia\d+", node) for node in nodes)
               and any(node.startswith("/dev/dri/renderD") for node in nodes)) if device == "gpu" else (
                   "llvmpipe" in renderer and "nvidia" not in vendor and not nodes)
    M.require(readback["backend"] == "OPENGL" and matched, "HOLD_DEVICE", f"{device} renderer readback")


def verify_encode(phase, shot, frames, record):
    source_audio = Path.home() / shot["source"]["pilot_relative_to_home"] / shot["source"]["root"]
    source_audio /= shot["source"]["audio_take"]
    expected = R.encode(shot, frames, phase / "frames", source_audio)
    expected[-1] = str(phase / "take.mp4")
    M.require(record["encode_argv"] == expected, "HOLD_PAIR", "fixed encode invocation")


def read_arm(phase, device, iteration, shot, frames, probe_frames=()):
    receipt = phase / "receipt.json"
    M.require(receipt.is_file() and not receipt.is_symlink(), "HOLD_PAIR", f"missing receipt {phase.relative_to(HERE)}")
    record = M.read(receipt)
    M.require(record["device"] == device and record["iteration"] == iteration,
              "HOLD_DEVICE", "arm label and device receipt")
    M.require(record["schema"] == "vp3d.a4-arm/v1" and record["shot_sha256"] == SHOT_PIN
              and record["scene_sha256"] == shot["source"]["scene_sha256"] and record["scene_name"] == shot["scene_name"]
              and record["actions"] == shot["actions"] and record["blender"] == "4.0.2"
              and record["codec"] == shot["codec"], "HOLD_PAIR", "frozen shot or codec binding")
    settings = record["settings"]
    M.require(settings["engine"] == shot["reference"]["engine"] and settings["display"] == shot["display"]
              and settings["eevee"]["taa_render_samples"] == shot["reference"]["samples"]
              and {"use_gtao", "shadow_cube_size", "shadow_cascade_size"} <= settings["eevee"].keys()
              and settings["denoiser"] == shot["reference"]["denoiser"]
              and settings["fps"] == shot["fps"] and settings["fps_base"] == 1
              and settings["resolution"] == shot["resolution"] and settings["resolution_percentage"] == 100
              and settings["threads"] == shot["threads"] and settings["threads_mode"] == "FIXED"
              and settings["image"] == ["PNG", "RGB", "8", 12]
              and not any(settings[name] for name in ("border", "motion_blur", "sequencer")),
              "HOLD_PAIR", "EEVEE, display, timebase or PNG settings")
    M.require(record["argv"] == R.launch.studio_retained_shot_argv(Path(__file__), phase / "job.json",
                                                                  "gate-det", shot["threads"])[:-2]
              + ["--a4-blender", str(phase / "job.json"), str(R.STUDIO_RUNTIME)],
              "HOLD_PAIR", "headless Blender invocation")
    verify_encode(phase, shot, frames, record)
    M.require(set(record["files"]) == {"take.mp4", "blender.log"}
              and all(M.digest(phase / file) == digest for file, digest in record["files"].items()),
              "HOLD_PAIR", "movie or device log digest")
    rows = record["frames"]
    M.require([row["frame"] for row in rows] == frames
              and record["decoded"]["count"] == record["decoded"]["frames"] == len(frames)
              and len(record["frame_digests"]) == len(frames), "HOLD_COVERAGE", "ordered frame roster")
    expected_log = []
    for row in rows:
        number = row["frame"]
        camera = next(name for first, name in reversed(shot["camera_cuts"]) if first <= number)
        M.require(row["camera"] == camera and row["sha256"] == M.digest(phase / "frames" / f"{number:04d}.png"),
                  "HOLD_PAIR", f"camera or PNG bytes at {number}")
        validate_device(device, row.get("device"))
        expected_log.extend((f"A4_BEGIN {number}", "A4_DEVICE " + json.dumps(
            {"frame": number, **row["device"]}, sort_keys=True), f"A4_END {number}"))
    contexts = record.get("context_probe", [])
    M.require([row["frame"] for row in contexts] == list(probe_frames),
              "HOLD_DEVICE", "context probe roster")
    for row in contexts:
        validate_device(device, row)
        expected_log.append("A4_CONTEXT " + json.dumps(row, sort_keys=True))
    with (phase / "blender.log").open() as stream:
        readback_log = [line.rstrip("\n") for line in stream if line.startswith("A4_")]
    M.require(readback_log == expected_log, "HOLD_DEVICE", "device log does not resolve to every rendered frame")
    for scope in ("render_scope", "encode_scope"):
        scope_ok(record[scope])
    timing = record.get("timing", {})
    keys = ("load_s", "render_s", "writes_s", "blender_wall_s", "encode_s", "wall_s",
            "decoded_seconds", "wall_s_per_decoded_s", "peak_rss_kib")
    loads = (timing.get("load_averages_start"), timing.get("load_averages_end"))
    M.require(all(type(timing.get(key)) in (int, float) and math.isfinite(timing[key]) and timing[key] > 0
                  for key in keys)
              and timing.get("denoise_s") == 0
              and all(isinstance(load, list) and len(load) == 3
                      and all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in load)
                      for load in loads)
              and math.isclose(timing["decoded_seconds"], len(frames) / shot["fps"])
              and math.isclose(timing["wall_s_per_decoded_s"], timing["wall_s"] / timing["decoded_seconds"]),
              "HOLD_TIMING", "incomplete A2-format cost")
    return record


def same_settings(records):
    first, *rest = records
    M.require(all(record["settings"] == first["settings"] for record in rest),
              "HOLD_PAIR", "EEVEE or delivery settings drift")


def read_retained_cpu(iteration, shot, frames, probe):
    phase = phase_path("cpu", iteration)
    receipt = phase / "receipt.json"
    M.require(M.digest(receipt) == CPU_PINS[iteration], "HOLD_PAIR", "accepted A2 CPU receipt")
    record = M.read(receipt)
    M.validate_arm(record, shot, SHOT_PIN, "gate-det", frames)
    verify_encode(phase, shot, frames, record)
    M.require(record["iteration"] == iteration and record["blender"] == "4.0.2"
              and all(M.digest(phase / name) == digest for name, digest in record["files"].items()),
              "HOLD_PAIR", "retained CPU movie and log binding")
    for row in record["frames"]:
        png = phase / "frames" / f'{row["frame"]:04d}.png'
        M.require(M.digest(png) == row["sha256"], "HOLD_PAIR", "retained CPU PNG binding")
    for scope in ("render_scope", "encode_scope"):
        scope_ok(record[scope])
    log = phase / "blender.log"
    M.device_log(log, "gate-det", record["device"], frames, shot["reference"]["samples"])
    with log.open() as stream:
        milestones = [line.rstrip("\n") for line in stream if line.startswith(("VP_FRAME_BEGIN ", "VP_FRAME_END "))]
    M.require(milestones == [f"VP_FRAME_{event} frames {frame}" for frame in frames for event in ("BEGIN", "END")],
              "HOLD_DEVICE", "retained CPU frame boundaries in its verified llvmpipe session")
    M.require(all(row["renderer"] == record["device"]["renderer"] for row in probe["context_probe"]),
              "HOLD_DEVICE", "fresh context renderer disagrees with retained CPU readback")
    M.require([row["sha256"] for row in record["frames"][:len(probe["frames"])]]
              == [row["sha256"] for row in probe["frames"]], "HOLD_PAIR", "fresh CPU profile differs from A2")
    return record | {"settings": probe["settings"]}


def collect_arms(shot, frames, probe):
    arms = {("cpu", phase): read_retained_cpu(phase, shot, frames, probe) for phase in PHASES}
    arms.update({("gpu", phase): read_arm(phase_path("gpu", phase), "gpu", phase, shot, frames)
                 for phase in PHASES})
    same_settings(list(arms.values()))
    first, *rest = arms.values()
    M.require(all(record["decoded"] == first["decoded"] for record in rest),
              "HOLD_PAIR", "decode timing or audio differs between arms")
    return arms


def verify_cpu_replay(shot, frames, arms):
    """Bind the full llvmpipe replay to the original preregistered media."""
    captures = {}
    for iteration in PHASES:
        phase = phase_path("cpu", iteration, CPU_REPLAY)
        receipt = phase / "receipt.json"
        M.require(phase.resolve() == phase and receipt.is_file() and not receipt.is_symlink(),
                  "HOLD_DEVICE", f"full CPU {iteration} receipt with in-render readbacks required")
        observed = read_arm(phase, "cpu", iteration, shot, frames)
        retained = arms["cpu", iteration]
        same_settings([observed, retained, arms["gpu", iteration]])
        M.require(
            [row["sha256"] for row in observed["frames"]] == [row["sha256"] for row in retained["frames"]]
            and observed["files"]["take.mp4"] == retained["files"]["take.mp4"]
            and observed["decoded"] == retained["decoded"] and observed["frame_digests"] == retained["frame_digests"],
            "HOLD_PAIR", f"full CPU {iteration} replay differs from the frozen operand",
        )
        captures[iteration] = {"receipt": str(receipt.relative_to(HERE)), "sha256": M.digest(receipt),
                               "retained_receipt_sha256": CPU_PINS[iteration],
                               "movie_sha256": observed["files"]["take.mp4"],
                               "post_render_readback_count": len(observed["frames"]),
                               "timing": observed["timing"]}
    return {"schema": "vp3d.a4-cpu-replay/v1", "shot_sha256": SHOT_PIN, "captures": captures}


def verify_replay_receipt(replay, *, publish=False):
    bound = replay | {"prereg_sha256": M.digest(PREREG), "comparison_sha256": M.digest(COMPARISON)}
    if publish and not REPLAY.exists():
        atomic_once(REPLAY, bound)
    M.require(REPLAY.is_file() and not REPLAY.is_symlink() and M.read(REPLAY) == bound,
              "HOLD_PAIR", "CPU replay receipt")


def ssim_rows(reference, candidate, scratch):
    stats = scratch / "ssim.log"
    command = M.MEDIA + ["-threads", "2", "-i", str(reference), "-threads", "2", "-i", str(candidate),
                          "-filter_complex_threads", "2", "-filter_complex",
                          f"[0:v][1:v]ssim=stats_file={stats}:shortest=1:repeatlast=0",
                          "-an", "-f", "null", "-"]
    R.capture(command, scratch, [reference.parent, candidate.parent])
    scores = []
    with stats.open() as stream:
        for line in stream:
            fields = dict(part.split(":", 1) for part in line.split() if ":" in part)
            M.require(int(fields["n"]) == len(scores) + 1 and -1 <= float(fields["All"]) <= 1,
                      "HOLD_COVERAGE", "SSIM score sequence")
            scores.append(float(fields["All"]))
    return scores


def hot_regions(absolute):
    height, width, channels = absolute.shape
    # Equal-sized delivery-pixel rectangles at the frozen resolution.
    tile_width, tile_height = width // 8, height // 6
    tiles = absolute.reshape(6, tile_height, 8, tile_width, channels).mean(axis=(1, 3, 4))
    ranked = sorted(((float(tiles[y, x]), x, y) for y in range(6) for x in range(8)), reverse=True)
    return [{"xyxy": [x * tile_width, y * tile_height, (x + 1) * tile_width, (y + 1) * tile_height], "mae": mae}
            for mae, x, y in ranked[:3] if mae > 0]


def metric_summary(rows):
    scores = [row["ssim"] for row in rows]
    spatial = [row["rgb8_mae"] for row in rows]
    temporal = [row["temporal_rgb8_mae"] for row in rows[1:]]
    return {"ssim_min": min(scores), "ssim_mean": statistics.fmean(scores),
            "rgb8_mae_max": max(spatial), "rgb8_mae_mean": statistics.fmean(spatial),
            "temporal_rgb8_mae_max": max(temporal), "temporal_rgb8_mae_mean": statistics.fmean(temporal)}


def measure_pair(root, shot, frames, operands, records, *, locate=False):
    import numpy as np

    phases = [phase_path(*operand, root) for operand in operands]
    with TemporaryDirectory(prefix=".metrics-", dir=root) as temp:
        scratch = Path(temp)
        clips = [phase / "take.mp4" for phase in phases]
        scores = ssim_rows(*clips, scratch)
        M.require(len(scores) == len(frames), "HOLD_COVERAGE", "SSIM must cover every frame")
        raw = []
        for clip, record in zip(clips, records, strict=True):
            decoded, hashes, rgb = M.decode(clip, scratch, shot, frames, R.capture, keep_pixels=True)
            M.require(decoded == record["decoded"] and hashes == record["frame_digests"],
                      "HOLD_PAIR", "reopened clip differs from the arm receipt")
            raw.append(rgb)
        width, height = shot["resolution"]
        size = width * height * 3
        previous = None
        rows = []
        with raw[0].open("rb") as left, raw[1].open("rb") as right:
            for index, (frame, score) in enumerate(zip(frames, scores, strict=True)):
                diff = np.frombuffer(right.read(size), dtype=np.uint8).astype(np.int16)
                diff -= np.frombuffer(left.read(size), dtype=np.uint8)
                spatial = np.abs(diff).reshape(height, width, 3)
                temporal = None if previous is None else np.abs(diff - previous).reshape(height, width, 3)
                row = {"frame": frame, "source_timecode": M.timecode(frame - 1, shot["fps"]),
                       "clip_timecode": M.timecode(index, shot["fps"]), "ssim": score,
                       "rgb8_mae": float(spatial.mean()),
                       "temporal_rgb8_mae": None if temporal is None else float(temporal.mean())}
                if locate:
                    row["regions_rgb8"] = hot_regions(spatial)
                    row["regions_temporal"] = [] if temporal is None else hot_regions(temporal)
                rows.append(row)
                previous = diff
    return {"operands": [{"path": str(phase.relative_to(AB)), "receipt_sha256": M.digest(phase / "receipt.json"),
                          "movie_sha256": records[index]["files"]["take.mp4"]}
                         for index, phase in enumerate(phases)],
            "frames": rows, "summary": metric_summary(rows)}


def atomic_once(path, record, mode=0o600):
    with TemporaryDirectory(prefix=".publish-", dir=path.parent) as temp:
        staged = Path(temp) / path.name
        fd = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        with os.fdopen(fd, "w") as stream:
            json.dump(record, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(staged, path)


def aa_floor(shot, frames, arms):
    return {"schema": "vp3d.a4-aa-floor/v1", "shot_sha256": SHOT_PIN,
            "cpu_context_probe_sha256": M.digest(PROBE / "cpu" / "cold" / "receipt.json"),
            "pairs": {device: measure_pair(RUN, shot, frames, [(device, phase) for phase in PHASES],
                                          [arms[device, phase] for phase in PHASES])
                      for device in DEVICES}}


def prereg_document(floor):
    cpu, gpu = (floor["pairs"][device]["summary"] for device in DEVICES)
    limits = {name: (min if name.startswith("ssim") else max)(cpu[name], gpu[name]) for name in cpu}
    return {
        "schema": "vp3d.a4-prereg/v1", "shot_sha256": SHOT_PIN,
        "floor_receipt": {"path": str(FLOOR.relative_to(HERE)), "sha256": M.digest(FLOOR)},
        "evidence_label": "[TARGET]", "criteria": limits,
        "derivation": "Take the worse of the CPU cold/warm and GPU cold/warm A/A values independently for each metric: "
                      "minimum of the two SSIM summaries, maximum of the two MAE summaries. "
                      "Allow exactly the observed same-profile variation, with no safety margin. "
                      "If both A/A pairs are exact, require exact decoded RGB identity.",
        "metrics": "SSIM is FFmpeg's All score on decoded YUV. Spatial MAE is over decoded RGB8 samples. "
                   "Temporal MAE is over the difference between adjacent-frame RGB8 deltas. "
                   "The initial frame has no predecessor.",
        "decision": "Require all inclusive criteria on both matched cold and matched warm comparisons. "
                    "Lower bounds apply to SSIM and upper bounds to MAE. "
                    "Stage the cold comparison only after both pass.",
    }


def verify_prereg(floor, start):
    M.require(PREREG.is_file() and not PREREG.is_symlink()
              and stat.S_IMODE(PREREG.stat().st_mode) == 0o444
              and START.is_file() and not START.is_symlink(),
              "HOLD_PREREG", "preregistration and comparison start required")
    frozen = PREREG.stat().st_mtime_ns
    newest_operand = max((AB / operand["path"] / "receipt.json").stat().st_mtime_ns
                         for pair in floor["pairs"].values() for operand in pair["operands"])
    M.require(start == {"schema": "vp3d.a4-comparison-start/v1", "shot_sha256": SHOT_PIN,
                        "prereg_sha256": M.digest(PREREG), "prereg_mtime_ns": frozen,
                        "floor_sha256": M.digest(FLOOR), "started_ns": start.get("started_ns")}
              and newest_operand <= FLOOR.stat().st_mtime_ns < frozen
              and type(start["started_ns"]) is int and frozen < min(start["started_ns"], START.stat().st_mtime_ns)
              and M.read(PREREG) == prereg_document(floor),
              "HOLD_PREREG", "floor, frozen criteria and comparison start pin or order")


def compare_devices(shot, frames, arms, floor, start):
    verify_prereg(floor, start)
    criteria = M.read(PREREG)["criteria"]
    pairs = {phase: measure_pair(RUN, shot, frames, [(device, phase) for device in DEVICES],
                                 [arms[device, phase] for device in DEVICES], locate=True) for phase in PHASES}
    violations = {phase: [key for key, target in criteria.items()
                          if (pair["summary"][key] < target if key.startswith("ssim")
                              else pair["summary"][key] > target)] for phase, pair in pairs.items()}
    return {"schema": "vp3d.a4-comparison/v1", "shot_sha256": SHOT_PIN, "prereg_sha256": start["prereg_sha256"],
            "comparison_start_sha256": M.digest(START), "pairs": pairs, "violations": violations,
            "status": "HOLD_QUALITY" if any(violations.values()) else "PASS_QUALITY"}


def audit_publishable(extra=None):
    supported = {HERE / name for name in (".gitignore", "run.py", "check.sh", "prereg.json", "RESULT.md")}
    listing = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                                       "--", HERE.name], cwd=AB)
    eligible = {AB / name for name in filter(None, os.fsdecode(listing).split("\0"))}
    if extra:
        eligible.update(extra)
    M.require(eligible <= supported, "HOLD_LABEL_EXPOSED", "unexpected Git-eligible A4 files")
    ignored = subprocess.run(["git", "check-ignore", "-q", "--", str(RUN / "blind" / KEY_NAME)],
                             cwd=R.REPO, check=False)
    M.require(ignored.returncode == 0, "HOLD_LABEL_EXPOSED", "blind artifacts must be Git-ignored")
    for path in eligible:
        content = extra[path] if extra and path in extra else path.read_text()
        M.require(not re.search(r"\bclip[-_][ab]\b", content, re.I),
                  "HOLD_LABEL_EXPOSED", f"blind label in {path.name}")


def stage_pair(arms, compared):
    import shutil

    audit_publishable()
    blind = RUN / "blind"
    M.require(not blind.exists(), "HOLD_PAIR", "blind already staged")
    with TemporaryDirectory(prefix=".blind-", dir=RUN) as temp:
        staged = Path(temp) / "blind"
        staged.mkdir(mode=0o700)
        operands = list(DEVICES)
        if secrets.randbits(1):
            operands.reverse()
        mapping = {}
        for label, device in zip(LABELS, operands, strict=True):
            target = staged / label
            shutil.copyfile(phase_path(device, "cold") / "take.mp4", target)
            target.chmod(0o600)
            digest = M.digest(target)
            M.require(digest == arms[device, "cold"]["files"]["take.mp4"], "HOLD_PAIR", "blind copy")
            mapping[label] = {"device": device, "sha256": digest}
        atomic_once(staged / KEY_NAME, {"pair": mapping, "prereg_sha256": compared["prereg_sha256"],
                                       "comparison_sha256": M.digest(COMPARISON)})
        staged.rename(blind)


def verify_disposition(arms, compared):
    audit_publishable()
    blind = RUN / "blind"
    if compared["status"] == "HOLD_QUALITY":
        M.require(not blind.exists(), "HOLD_LABEL_EXPOSED", "blind staged despite quality hold")
        return
    key = blind / KEY_NAME
    M.require(blind.is_dir() and not blind.is_symlink() and list(sorted(p.name for p in blind.iterdir()))
              == sorted((*LABELS, KEY_NAME)) and key.is_file() and not key.is_symlink()
              and stat.S_IMODE(key.stat().st_mode) == 0o600, "HOLD_LABEL_EXPOSED", "blind custody and key mode")
    seal = M.read(key)
    M.require(seal["prereg_sha256"] == compared["prereg_sha256"]
              and seal["comparison_sha256"] == M.digest(COMPARISON) and set(seal["pair"]) == set(LABELS)
              and {row["device"] for row in seal["pair"].values()} == set(DEVICES),
              "HOLD_PAIR", "sealed key binding")
    for label, row in seal["pair"].items():
        clip = blind / label
        M.require(clip.is_file() and not clip.is_symlink()
                  and M.digest(clip) == row["sha256"] == arms[row["device"], "cold"]["files"]["take.mp4"],
                  "HOLD_PAIR", "blind clip bytes")


def qualify(shot, frames, arms):
    audit_publishable()
    replay = verify_cpu_replay(shot, frames, arms)
    if not FLOOR.exists():
        M.require(not PREREG.exists() and not START.exists() and not COMPARISON.exists(),
                  "HOLD_PREREG", "A/A measurements must come first")
        atomic_once(FLOOR, aa_floor(shot, frames, arms))
    floor = M.read(FLOOR)
    M.require(floor == aa_floor(shot, frames, arms), "HOLD_PREREG", "A/A floor no longer resolves to captures")
    if not PREREG.exists():
        M.require(not START.exists() and not COMPARISON.exists(), "HOLD_PREREG", "comparison already started")
        atomic_once(PREREG, prereg_document(floor), mode=0o444)
    M.require(M.read(PREREG) == prereg_document(floor), "HOLD_PREREG", "frozen criteria")
    if not START.exists():
        M.require(not COMPARISON.exists(), "HOLD_PREREG", "comparison without a start receipt")
        atomic_once(START, {"schema": "vp3d.a4-comparison-start/v1", "shot_sha256": SHOT_PIN,
                            "prereg_sha256": M.digest(PREREG), "prereg_mtime_ns": PREREG.stat().st_mtime_ns,
                            "floor_sha256": M.digest(FLOOR), "started_ns": time.time_ns()})
    start = M.read(START)
    compared = compare_devices(shot, frames, arms, floor, start)
    if not COMPARISON.exists():
        atomic_once(COMPARISON, compared)
    M.require(M.read(COMPARISON) == compared, "HOLD_PAIR", "existing cross-device metrics differ")
    verify_prereg(floor, start)
    M.require(max(START.stat().st_mtime_ns, start["started_ns"]) < COMPARISON.stat().st_mtime_ns
              and compared["prereg_sha256"] == M.digest(PREREG)
              and compared["comparison_start_sha256"] == M.digest(START),
              "HOLD_PREREG", "comparison receipt pin or order")
    verify_replay_receipt(replay, publish=True)
    if compared["status"] == "PASS_QUALITY" and not (RUN / "blind").exists():
        stage_pair(arms, compared)
    verify_disposition(arms, compared)
    print(compared["status"], flush=True)


def verify(shot, frames, arms):
    replay = verify_cpu_replay(shot, frames, arms)
    M.require(all(path.is_file() and not path.is_symlink() for path in (FLOOR, START, COMPARISON)),
              "HOLD_PREREG", "completed A/A and comparison receipts required")
    floor, start, compared = map(M.read, (FLOOR, START, COMPARISON))
    verify_prereg(floor, start)
    M.require(max(START.stat().st_mtime_ns, start["started_ns"]) < COMPARISON.stat().st_mtime_ns,
              "HOLD_PREREG", "comparison receipt predates start")
    M.require(floor == aa_floor(shot, frames, arms),
              "HOLD_PREREG", "A/A floor differs from reopened media")
    M.require(compared == compare_devices(shot, frames, arms, floor, start),
              "HOLD_PAIR", "cross-device metrics differ from reopened media")
    verify_replay_receipt(replay)
    verify_disposition(arms, compared)
    return compared["status"]


def cpu_context(shot, frames, capture=False):
    phase = phase_path("cpu", "cold", PROBE)
    if capture and not (phase / "receipt.json").exists():
        PROBE.mkdir(mode=0o700, exist_ok=True)
        capture_trial(PROBE, "cpu", "cold", shot, frames[:1], probe_frames=frames)
    return read_arm(phase, "cpu", "cold", shot, frames[:1], probe_frames=frames)


def smoke(shot, frames):
    smoke_frames = frames[:3]
    with TemporaryDirectory(prefix="smoke-", dir=RUN.parent) as temporary:
        root = Path(temporary)
        records = []
        for device in DEVICES:
            capture_trial(root, device, "cold", shot, smoke_frames, probe_frames=frames)
            records.append(read_arm(phase_path(device, "cold", root), device, "cold", shot,
                                    smoke_frames, probe_frames=frames))
        same_settings(records)
        M.require(records[0]["decoded"] == records[1]["decoded"],
                  "HOLD_PAIR", "smoke decode timing or audio")
        for phase in PHASES:
            read_retained_cpu(phase, shot, frames, records[0])
    print("PASS_A4_SMOKE", flush=True)


def negative(case, arms, probe):
    bad = deepcopy(arms["gpu", "cold"])
    floor, start = map(M.read, (FLOOR, START))
    # Verify the original before injecting the targeted defect.
    verify_prereg(floor, start)
    validate_device("gpu", bad["frames"][0]["device"])
    same_settings(list(arms.values()))
    audit_publishable()
    try:
        if case == "prereg-after":
            verify_prereg(floor, start | {"started_ns": start["prereg_mtime_ns"] - 1})
        elif case == "cpu-labelled-gpu":
            bad["frames"][0]["device"] = probe["frames"][0]["device"]
            validate_device("gpu", bad["frames"][0]["device"])
        elif case == "settings-drift":
            bad["settings"]["eevee"]["use_gtao"] = not bad["settings"]["eevee"]["use_gtao"]
            same_settings([arms["cpu", "cold"], bad])
        else:
            audit_publishable({HERE / "RESULT.md": f"{LABELS[0]} = GPU\n"})
    except M.Hold as hold:
        if hold.code == CONTROLS[case]:
            print(hold.code, file=sys.stderr)
            return 1
        raise
    raise M.Hold("HOLD_CONTROL", f"{case} was accepted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("qualify", "positive", "smoke"):
        modes.add_parser(mode)
    control = modes.add_parser("negative")
    control.add_argument("case", choices=CONTROLS)
    args = parser.parse_args()
    R.launch.studio_media_scope()
    shot, frames = binding()
    output_root()
    if args.mode == "smoke":
        smoke(shot, frames)
        return 0
    lock_path = RUN / ".evidence.lock"
    with os.fdopen(os.open(lock_path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDONLY, 0o600), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if args.mode == "qualify" else fcntl.LOCK_SH)
        probe = cpu_context(shot, frames, capture=args.mode == "qualify")
        arms = collect_arms(shot, frames, probe)
        if args.mode == "negative":
            return negative(args.case, arms, probe)
        if args.mode == "qualify":
            qualify(shot, frames, arms)
        else:
            status = verify(shot, frames, arms)
            smoke(shot, frames)
            print(f"PASS_A4_CHECK {status}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (M.Hold, OSError, ValueError, KeyError, R.launch.DriveError) as error:
        print(f'{getattr(error, "code", "HOLD_PAIR")} {error}', file=sys.stderr)
        sys.exit(1)
