#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Measure and verify a frozen Reaction GPU sweep and stage a local blind."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import statistics
import subprocess
import sys
import time
from tempfile import TemporaryDirectory, mkdtemp

HERE = Path(__file__).resolve().parent
AB = HERE.parent
RUN = HERE / "runs" / "reaction"
PREREG = HERE / "prereg.json"
REFERENCE = AB / "runs" / "reaction" / "prod-gpu" / "cold"
PHASES = ("cold", "warm")
CONTROLS = {
    "prereg-after": "HOLD_PREREG",
    "cpu-arm": "HOLD_DEVICE",
    "partial-metrics": "HOLD_COVERAGE",
    "label-leak": "HOLD_LABEL_EXPOSED",
}


def blender_worker(job_file, runtime):
    import bpy
    sys.path.insert(0, runtime)
    from viewpoint.episode_local import episode_shot as retained
    from viewpoint.episode_local import host

    job = json.loads(Path(job_file).read_bytes())
    arm, shot = job["arm"], job["shot"]
    check = retained.C.require
    started = time.monotonic()
    check(bpy.app.background and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")),
          "HOLD_SCOPE_SETUP", "headless Blender required")
    source = Path(job["scene"])
    check(retained.C.sha_file(source) == shot["source"]["scene_sha256"], "HOLD_PAIR", "scene digest")
    scene = retained.open_scene(source)
    render = scene.render
    load_s = time.monotonic() - started
    check(scene.name == shot["scene_name"]
          and [render.resolution_x, render.resolution_y, render.resolution_percentage] == [*shot["resolution"], 100]
          and [render.fps, render.fps_base] == [shot["fps"], 1]
          and [scene.frame_start, scene.frame_end] == shot["take_frames"]
          and render.engine == shot["reference"]["engine"]
          and not render.use_border and not render.use_motion_blur
          and all(name in bpy.data.actions for name in shot["actions"]), "HOLD_PAIR", "scene readback")
    cycles = arm["engine"] == "CYCLES"
    device = None
    if cycles:
        device = host.select_cuda(bpy, scene, denoise=False)
        if arm["denoiser"] == "OPENIMAGEDENOISE_CPU":
            check(device["oidn_available"], "HOLD_DENOISER",
                  "HOLD_DENOISER Blender RNA does not expose OpenImageDenoise in this build")
            scene.cycles.use_denoising = True
            if hasattr(scene.cycles, "denoising_use_gpu"):
                scene.cycles.denoising_use_gpu = False
            device["denoiser"] = "OPENIMAGEDENOISE_CPU"
        else:
            scene.cycles.use_denoising = False
        scene.cycles.samples = arm["samples"]
        scene.cycles.use_animated_seed = False
        scene.cycles.use_adaptive_sampling = arm["adaptive_threshold"] is not None
        if scene.cycles.use_adaptive_sampling:
            scene.cycles.adaptive_threshold = arm["adaptive_threshold"]
            scene.cycles.adaptive_min_samples = arm["adaptive_min_samples"]
        device["animated_seed"] = scene.cycles.use_animated_seed
        device["denoise_gpu_requested"] = (scene.cycles.use_denoising
                                           and bool(getattr(scene.cycles, "denoising_use_gpu", False)))
        device["adaptive_threshold"] = (scene.cycles.adaptive_threshold
                                        if scene.cycles.use_adaptive_sampling else None)
        device["adaptive_min_samples"] = (scene.cycles.adaptive_min_samples
                                          if scene.cycles.use_adaptive_sampling else None)
        samples = scene.cycles.samples
        print("VP_DEVICE " + json.dumps(device, sort_keys=True), flush=True)
    else:
        scene.eevee.taa_render_samples = arm["samples"]
        samples = scene.eevee.taa_render_samples
    render.use_persistent_data = arm["persistent"]
    render.threads_mode, render.threads = "FIXED", shot["threads"]
    render.use_sequencer = False
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    render.image_settings.compression = 12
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
    out = Path(job["output"])
    pngs = out / "frames"
    pngs.mkdir()
    rows = []
    for frame in job["frames"]:
        scene.frame_set(frame)
        camera = next(name for first, name in reversed(shot["camera_cuts"]) if first <= frame)
        check(scene.camera and scene.camera.name == camera, "HOLD_PAIR", f"camera at {frame}")
        check(retained.display_settings(scene) == shot["display"], "HOLD_COLOR", f"display at {frame}")
        target = pngs / f"{frame:04d}.png"
        render.filepath = str(target)
        print(f"VP_FRAME_BEGIN frames {frame}", flush=True)
        started = time.monotonic()
        result = bpy.ops.render.render()
        rendered = time.monotonic()
        check(result == {"FINISHED"}, "HOLD_DEVICE", f"incomplete render at {frame}")
        if cycles:
            print("VP_CUDA_FRAME " + json.dumps({"frame": frame, "nodes": retained.open_cuda_nodes()}),
                  flush=True)
        else:
            import gpu
            vendor, renderer = gpu.platform.vendor_get(), gpu.platform.renderer_get()
            backend = gpu.platform.backend_type_get() if hasattr(gpu.platform, "backend_type_get") else "OPENGL"
            nodes = []
            for entry in Path("/proc/self/fd").iterdir():
                try:
                    node = os.readlink(entry)
                except FileNotFoundError:
                    continue
                if node.startswith(("/dev/nvidia", "/dev/dri/renderD")):
                    nodes.append(node)
            device = {"vendor": vendor, "renderer": renderer, "backend": backend, "denoiser": "OFF",
                      "compute_device": "GPU" if "NVIDIA" in vendor.upper() and "GB10" in renderer.upper() else "CPU"}
            check(device["compute_device"] == "GPU" and nodes, "HOLD_EEVEE_GPU",
                  "render context is not NVIDIA GB10: " + json.dumps(device | {"nodes": sorted(set(nodes))}))
            print("VP_EEVEE_FRAME " + json.dumps({"frame": frame, "device": device, "nodes": sorted(set(nodes))}),
                  flush=True)
        bpy.data.images["Render Result"].save_render(str(target), scene=scene)
        written = time.monotonic()
        print(f"VP_FRAME_END frames {frame}", flush=True)
        rows.append({"frame": frame, "camera": camera, "render_s": rendered - started,
                     "write_s": written - rendered, "sha256": retained.C.sha_file(target)})
    retained.C.write(out / "blender.json", {
        "engine": render.engine, "samples": samples, "persistent": render.use_persistent_data,
        "display": retained.display_settings(scene), "device": device, "resolution": shot["resolution"],
        "fps": shot["fps"], "scene_sha256": shot["source"]["scene_sha256"], "scene_name": scene.name,
        "blender": bpy.app.version_string, "frames": rows, "load_s": load_s,
    })


if "--a3-blender" in sys.argv:
    marker = sys.argv.index("--a3-blender")
    blender_worker(*sys.argv[marker + 1:marker + 3])
    sys.exit(0)

sys.path.insert(0, str(AB))
import render as R
import measure as M


def start_record(prereg=PREREG):
    return {"prereg_sha256": M.digest(prereg), "prereg_mtime_ns": prereg.stat().st_mtime_ns,
            "started_ns": time.time_ns(), "load_averages_start": list(os.getloadavg())}


def verify_prereg(record, prereg=PREREG):
    M.require(record["prereg_sha256"] == M.digest(prereg)
              and record["prereg_mtime_ns"] == prereg.stat().st_mtime_ns < record["started_ns"],
              "HOLD_PREREG", "preregistration must predate the recorded launch and retain its original bytes")


def verify_device(arm, receipt, frames, log):
    device = receipt["device"]
    M.require(device["compute_device"] == "GPU", "HOLD_DEVICE", "render readback reports CPU")
    M.require(receipt["engine"] == arm["engine"] and receipt["samples"] == arm["samples"]
              and receipt["persistent"] == arm["persistent"] and device["denoiser"] == arm["denoiser"],
              "HOLD_DEVICE", "render settings differ from preregistration")
    data = log.read_text(errors="replace")
    ends = [int(raw) for raw in re.findall(r"^VP_FRAME_END frames (\d+)$", data, re.M)]
    M.require(ends == frames, "HOLD_DEVICE", "missing render-end witnesses")
    if arm["engine"] == "BLENDER_EEVEE":
        rows = [json.loads(line.removeprefix("VP_EEVEE_FRAME ")) for line in data.splitlines()
                if line.startswith("VP_EEVEE_FRAME ")]
        M.require([row["frame"] for row in rows] == frames and "NVIDIA" in device["vendor"].upper()
                  and "GB10" in device["renderer"].upper()
                  and all(row["device"] == device and row["nodes"] for row in rows),
                  "HOLD_EEVEE_GPU", "missing NVIDIA graphics context readback")
        return {"frame_device_handles": rows}
    choices = [item for item in device["devices"] if item["enabled"]]
    threshold = arm["adaptive_threshold"]
    expected = device["adaptive_threshold"]
    M.require(device["backend"] == "CUDA" and len(choices) == 1 and choices[0]["type"] == "CUDA"
              and "GB10" in choices[0]["name"] and not device["animated_seed"]
              and not device["denoise_gpu_requested"]
              and device["adaptive_min_samples"] == arm["adaptive_min_samples"]
              and ((expected is None and threshold is None) or
                   (expected is not None and threshold is not None and math.isclose(expected, threshold, abs_tol=1e-7))),
              "HOLD_DEVICE", "CUDA selection or adaptive sampling readback")
    if threshold is None:
        return M.device_log(log, "prod-gpu", device, frames, arm["samples"])
    headers = [json.loads(line.removeprefix("VP_DEVICE ")) for line in data.splitlines()
               if line.startswith("VP_DEVICE ")]
    handles = [json.loads(line.removeprefix("VP_CUDA_FRAME ")) for line in data.splitlines()
               if line.startswith("VP_CUDA_FRAME ")]
    rendered = re.findall(r"^VP_FRAME_BEGIN frames (\d+)\n(.*?)^VP_FRAME_END frames \1$", data, re.M | re.S)
    M.require(headers == [device] and [row["frame"] for row in handles] == frames
              and [int(frame) for frame, _ in rendered] == frames and not M.CUDA_FAILURE.search(data)
              and all({"/dev/nvidiactl", "/dev/nvidia-uvm"} <= set(row["nodes"])
                      and any(re.fullmatch(r"/dev/nvidia\d+", node) for node in row["nodes"])
                      for row in handles)
              and all(re.search(rf"Fra:{frame}\b[^\n]*\| Sample [1-9]\d*/{arm['samples']}\b", block)
                      and any(float(value) > 0 for value in M.CUDA_OCCUPANCY.findall(block))
                      for frame, block in rendered), "HOLD_DEVICE", "missing CUDA runtime evidence")
    return {"frame_device_handles": handles}


def eevee_command(plan_path):
    plan = M.read(plan_path)
    work = Path(plan["work"])
    group, scope = R.launch.studio_media_scope()
    sandbox = R.host.sandbox(work, plan["reads"])
    graphics = ["/dev/dri", "/dev/nvidia-modeset", *R.host.cuda_devices()]
    mounts = ["--ro-bind", "/sys", "/sys"]
    for path in graphics:
        if Path(path).exists():
            mounts += ["--dev-bind", path, path]
    sandbox[-1:-1] = mounts + ["--bind", str(work.parent / "cuda-cache"), str(work.parent / "cuda-cache")]
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(work), "PYTHONHASHSEED": "0",
           "XDG_CACHE_HOME": str(work.parent / "cuda-cache"), "EGL_PLATFORM": "surfaceless"}
    vendor = Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json")
    if vendor.is_file() and plan["egl_vendor"] == "nvidia":
        env["__EGL_VENDOR_LIBRARY_FILENAMES"] = str(vendor)
    rss = plan_path.with_name("rss")
    before = R.memory_events(group)
    try:
        result = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(rss), *sandbox, *plan["argv"]],
                                env=env, stdin=subprocess.DEVNULL, timeout=plan["timeout"], check=False)
        rc = result.returncode
    except subprocess.TimeoutExpired:
        rc = 124
    after = R.memory_events(group)
    scope |= {"peak_cgroup_bytes": int((group / "memory.peak").read_text()),
              "memory_events_before": before, "memory_events_after": after}
    raw = rss.read_text().splitlines() if rss.exists() else []
    M.write(plan_path.with_name("execution.json"), {"scope": scope, "rc": rc,
            "peak_rss_kib": int(raw[-1]) if raw and raw[-1].isdigit() else None})


def eevee_invoke(argv, work, reads, log, timeout, egl_vendor):
    M.require(R.host.available() >= 20 * (1 << 30), "HOLD_ADMISSION", "host MemAvailable below the 20 GiB floor")
    started = time.monotonic()
    with TemporaryDirectory(prefix=".invoke-", dir=work) as temporary:
        plan = Path(temporary) / "plan.json"
        M.write(plan, {"work": str(work), "argv": argv, "reads": list(map(str, reads)),
                       "timeout": timeout, "egl_vendor": egl_vendor})
        with log.open("wb") as stream:
            result = subprocess.run(["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
                                     "--expand-environment=no", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                                     "-p", "MemorySwapMax=0", "--", "/usr/bin/taskset", "-c", "0-15",
                                     sys.executable, "-B", __file__, "_eevee", str(plan)],
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, check=False)
        execution = plan.with_name("execution.json")
        M.require(execution.is_file(), "HOLD_SCOPE_SETUP", R.failure_output(result, log))
        observed = M.read(execution)
    scope = observed["scope"]
    verify_scope(scope)
    if observed["rc"] != 0:
        raise M.Hold("HOLD_EEVEE_GPU", f"headless EGL ({egl_vendor}), rc={observed['rc']}: "
                     + R.failure_output(result, log), render_scope=scope)
    M.require(observed["peak_rss_kib"] is not None, "HOLD_TIMING", "missing EEVEE RSS")
    return b"", time.monotonic() - started, observed["peak_rss_kib"], scope


def verify_scope(scope):
    limits = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
    M.require(scope["cgroup"].endswith(".scope") and scope["limits_bytes"] == limits
              and scope["cpus"] == list(range(16)) and scope["mem_available_bytes"] >= 20 << 30
              and 0 < scope["peak_cgroup_bytes"] < limits["memory.max"]
              and all(scope["memory_events_before"][key] == scope["memory_events_after"][key]
                      for key in ("max", "oom", "oom_kill")), "HOLD_SCOPE", "invalid media scope readback")


def trial(phase, arm, shot, frames, sources, provenance, egl_vendor="nvidia"):
    phase.mkdir(mode=0o700, parents=True)
    (phase.parent / "cuda-cache").mkdir(mode=0o700, exist_ok=True)
    verify_prereg(provenance)
    admitted = start_record()
    M.write(phase / "start.json", admitted)
    scene, audio = sources
    spec = phase / "job.json"
    M.write(spec, {"shot": shot, "arm": arm, "frames": frames, "scene": str(scene), "output": str(phase)})
    cycle = arm["engine"] == "CYCLES"
    profile = "prod-gpu" if cycle else "gate-det"
    argv = R.launch.studio_retained_shot_argv(Path(__file__), spec, profile, shot["threads"])
    marker = argv.index("--retained-shot")
    argv[marker:marker + 2] = ["--a3-blender", str(spec), str(R.STUDIO_RUNTIME)]
    log = phase / "blender.log"
    reads = [Path(__file__), R.STUDIO_RUNTIME, scene.parent]
    blender_timeout = (500 if phase.name == "cold" else 260) if cycle else 240
    scopes = {}
    try:
        started = time.monotonic()
        if cycle:
            _, launch_s, blender_rss, scope = R.invoke(argv, phase, reads, profile, log, timeout=blender_timeout)
        else:
            _, launch_s, blender_rss, scope = eevee_invoke(argv, phase, reads, log, blender_timeout, egl_vendor)
        scopes["render_scope"] = scope
        blender = M.read(phase / "blender.json")
        pngs = phase / "frames"
        for row in blender["frames"]:
            M.require(M.digest(pngs / f'{row["frame"]:04d}.png') == row["sha256"], "HOLD_PAIR", "PNG pin")
        movie = phase / "take.mp4"
        encode = R.encode(shot, frames, pngs, audio)
        encode[-1] = str(movie)
        _, encode_s, mux_rss, scope = R.invoke(encode, phase, [audio.parent], log=phase / "encode.log")
        scopes["encode_scope"] = scope
        wall_s = time.monotonic() - started
        load_end = list(os.getloadavg())
        native = verify_device(arm, blender, frames, log)
        decoded, hashes, _ = M.decode(movie, phase, shot, frames, R.capture)
        duration = decoded["count"] / shot["fps"]
        denoise = blender["device"]["denoiser"]
        timing = {
            "load_s": blender.pop("load_s"), "render_s": sum(row["render_s"] for row in blender["frames"]),
            "denoise_s": M.denoise_timing(log, denoise, frames),
            "writes_s": sum(row["write_s"] for row in blender["frames"]), "blender_wall_s": launch_s,
            "encode_s": encode_s, "wall_s": wall_s, "decoded_seconds": duration,
            "wall_s_per_decoded_s": wall_s / duration, "peak_rss_kib": max(blender_rss, mux_rss),
            "load_averages_start": admitted["load_averages_start"], "load_averages_end": load_end,
        }
        receipt = blender | scopes | {"schema": "vp3d.a3-arm/v1", "shot_sha256": M.digest(R.SHOT),
            "prereg": admitted, "arm": arm, "iteration": phase.name, "argv": argv, "encode_argv": encode,
            "decoded": decoded, "frame_digests": hashes, "timing": timing, "device_log": native,
            "files": {"take.mp4": M.digest(movie), "blender.log": M.digest(log)}}
        if not cycle:
            receipt["egl_vendor"] = egl_vendor
        M.write(phase / "receipt.json", receipt)
        return True
    except (M.Hold, OSError, ValueError, R.launch.DriveError) as error:
        detail = str(error)
        code = getattr(error, "code", "HOLD_PAIR")
        if "HOLD_DENOISER" in detail:
            code = "HOLD_DENOISER"
        M.write(phase / "hold.json", scopes | getattr(error, "observed", {}) |
                {"status": code, "detail": detail, "arm": arm, "prereg": admitted,
                 "shot_sha256": M.digest(R.SHOT), "argv": argv,
                 "log_sha256": M.digest(log) if log.is_file() else None})
        print(arm["id"], phase.name, code, detail, flush=True)
        return False


def render_sweep(prereg, shot, frames, sources, provenance):
    for arm in prereg["arms"]:
        parent = RUN / arm["id"]
        egl_vendor = "nvidia"
        for iteration in PHASES:
            phase = parent / iteration
            if trial(phase, arm, shot, frames, sources, provenance, egl_vendor=egl_vendor):
                print(arm["id"], iteration, "RENDERED", flush=True)
                continue
            hold = M.read(phase / "hold.json")
            if iteration == "cold" and hold["status"] == "HOLD_EEVEE_GPU":
                phase.rename(parent / "cold-nvidia-egl-hold")
                egl_vendor = "auto"
                if trial(phase, arm, shot, frames, sources, provenance, egl_vendor=egl_vendor):
                    print(arm["id"], iteration, "RENDERED", flush=True)
                    continue
            elif hold["status"] == "HOLD_DEVICE" and ("CUDA sandbox preflight" in hold["detail"]
                                                      or "CUDA allocation failed" in hold["detail"]):
                phase.rename(parent / (iteration + "-cuda-retry-hold"))
                if trial(phase, arm, shot, frames, sources, provenance):
                    print(arm["id"], iteration, "RENDERED", flush=True)
                    continue
            break


def retry_cuda(prereg, shot, frames, sources, provenance):
    """Retry only transient context failures, with an empty cold cache."""
    for arm in prereg["arms"]:
        if arm["engine"] != "CYCLES" or arm["denoiser"] != "OFF":
            continue
        parent = RUN / arm["id"]
        for iteration in PHASES:
            phase = parent / iteration
            if (phase / "receipt.json").is_file():
                continue
            if (phase / "hold.json").is_file():
                hold = M.read(phase / "hold.json")
                transient = hold["status"] == "HOLD_DEVICE" and any(
                    marker in hold["detail"] for marker in ("CUDA sandbox preflight", "CUDA allocation failed"))
                archive = parent / (iteration + "-context-recovery-hold")
                if not transient or archive.exists():
                    break
                phase.rename(archive)
                cache = parent / "cuda-cache"
                if iteration == "cold" and cache.exists():
                    cache.rename(archive / "cuda-cache")
            elif iteration == "cold" or phase.exists():
                break
            if not trial(phase, arm, shot, frames, sources, provenance):
                break
            print(arm["id"], iteration, "RENDERED_AFTER_CONTEXT_RETRY", flush=True)


def reference(prereg, shot, frames):
    M.require(M.digest(R.SHOT) == prereg["shot_sha256"]
              and M.digest(REFERENCE / "receipt.json") == prereg["reference_receipt_sha256"],
              "HOLD_PAIR", "frozen shot or A2 reference receipt")
    receipt = M.read(REFERENCE / "receipt.json")
    M.validate_arm(receipt, shot, prereg["shot_sha256"], "prod-gpu", frames)
    media = REFERENCE / "take.mp4"
    M.require(M.digest(media) == receipt["files"]["take.mp4"], "HOLD_PAIR", "A2 reference movie digest")
    return media, receipt


def ssim_rows(reference_clip, test_clip, temporary):
    stats = temporary / "ssim.log"
    command = M.MEDIA + ["-threads", "2", "-i", str(reference_clip), "-threads", "2", "-i", str(test_clip),
                         "-filter_complex_threads", "2", "-filter_complex",
                         f"[0:v][1:v]ssim=stats_file={stats}:shortest=1:repeatlast=0",
                         "-an", "-f", "null", "-"]
    R.capture(command, temporary, [reference_clip.parent, test_clip.parent])
    rows = []
    for line in stats.read_text().splitlines():
        fields = dict(field.split(":", 1) for field in line.split() if ":" in field)
        M.require(int(fields["n"]) == len(rows) + 1, "HOLD_COVERAGE", "nonconsecutive SSIM stats")
        rows.append(float(fields["All"]))
    return rows


def summary(rows):
    return {name: {"min": min(values), "mean": statistics.fmean(values), "max": max(values)}
            for name in ("ssim", "rgb8_mae", "temporal_rgb8_mae")
            if (values := [row[name] for row in rows if row[name] is not None])}


def verify_metrics(metrics, frames):
    rows = metrics["frames"]
    M.require([row["frame"] for row in rows] == frames, "HOLD_COVERAGE", "missing decoded metrics frames")
    for index, row in enumerate(rows):
        temporal = row["temporal_rgb8_mae"]
        M.require(-1 <= row["ssim"] <= 1 and 0 <= row["rgb8_mae"] <= 255
                  and ((temporal is None) if index == 0 else (temporal is not None and 0 <= temporal <= 510)),
                  "HOLD_COVERAGE", "invalid spatial or adjacent-frame metric")
    M.require(metrics["summary"] == summary(rows), "HOLD_COVERAGE", "metric summary differs from frame evidence")


def metrics_for(phase, frames, shot, reference_clip, ref_record, prereg):
    import numpy as np

    receipt_file = phase / "receipt.json"
    rec = M.read(receipt_file)
    with TemporaryDirectory(prefix=".metrics-", dir=RUN) as scratch:
        temporary = Path(scratch)
        test = phase / "take.mp4"
        scores = ssim_rows(reference_clip, test, temporary)
        M.require(len(scores) == len(frames), "HOLD_COVERAGE", "SSIM frame count")
        operands = []
        for clip, record in ((reference_clip, ref_record), (test, rec)):
            decoded, hashes, raw = M.decode(clip, temporary, shot, frames, R.capture, keep_pixels=True)
            M.require(decoded == record["decoded"] == ref_record["decoded"] and hashes == record["frame_digests"],
                      "HOLD_PAIR", "decoded audio, cadence or RGB does not match the retained receipt")
            operands.append(raw)
        size = 3 * math.prod(shot["resolution"])
        rows = []
        previous = None
        with operands[0].open("rb") as a, operands[1].open("rb") as b:
            for index, (frame, score) in enumerate(zip(frames, scores, strict=True)):
                diff = np.frombuffer(b.read(size), dtype=np.uint8).astype(np.int16)
                diff -= np.frombuffer(a.read(size), dtype=np.uint8)
                spatial = float(np.abs(diff).mean())
                temporal = None if previous is None else float(np.abs(diff - previous).mean())
                previous = diff
                rows.append({"frame": frame, "source_timecode": M.timecode(frame - 1, shot["fps"]),
                             "clip_timecode": M.timecode(index, shot["fps"]), "ssim": score,
                             "rgb8_mae": spatial, "temporal_rgb8_mae": temporal})
    metrics = {"schema": "vp3d.a3-quality/v1", "frames": rows, "summary": summary(rows),
               "receipt_sha256": M.digest(receipt_file), "reference_receipt_sha256": prereg["reference_receipt_sha256"]}
    verify_metrics(metrics, frames)
    return metrics


def quality_pass(metrics, criteria):
    values = metrics["summary"]
    return (values["ssim"]["min"] >= criteria["ssim_min"] and values["ssim"]["mean"] >= criteria["ssim_mean_min"]
            and values["rgb8_mae"]["max"] <= criteria["rgb8_mae_max"]
            and values["rgb8_mae"]["mean"] <= criteria["rgb8_mae_mean_max"]
            and values["temporal_rgb8_mae"]["max"] <= criteria["temporal_rgb8_mae_max"]
            and values["temporal_rgb8_mae"]["mean"] <= criteria["temporal_rgb8_mae_mean_max"])


def verify_receipt(phase, arm, shot, frames, provenance):
    receipt = M.read(phase / "receipt.json")
    launch = receipt["prereg"]
    verify_prereg(launch)
    M.require(provenance["started_ns"] <= launch["started_ns"]
              <= (phase / "start.json").stat().st_mtime_ns <= (phase / "blender.log").stat().st_mtime_ns
              and launch == M.read(phase / "start.json"), "HOLD_PREREG", "phase launch time or provenance")
    M.require(receipt["shot_sha256"] == M.digest(R.SHOT) and receipt["scene_sha256"] == shot["source"]["scene_sha256"]
              and receipt["scene_name"] == shot["scene_name"] and receipt["arm"] == arm
              and receipt["display"] == shot["display"] and receipt["resolution"] == shot["resolution"]
              and receipt["fps"] == shot["fps"] and receipt["iteration"] == phase.name
              and [row["frame"] for row in receipt["frames"]] == frames
              and all(row["camera"] == next(name for first, name in reversed(shot["camera_cuts"])
                                           if first <= row["frame"]) for row in receipt["frames"]),
              "HOLD_PAIR", "phase scene, camera, codec operands or frame binding")
    for label in ("render_scope", "encode_scope"):
        verify_scope(receipt[label])
    M.require(receipt["render_scope"]["cgroup"] != receipt["encode_scope"]["cgroup"],
              "HOLD_SCOPE", "independent media scopes required")
    for filename in ("take.mp4", "blender.log"):
        M.require(M.digest(phase / filename) == receipt["files"][filename], "HOLD_PAIR", filename)
    log = phase / "blender.log"
    M.require(verify_device(arm, receipt, frames, log) == receipt["device_log"],
              "HOLD_DEVICE", "device log differs")
    timing = receipt["timing"]
    duration = len(frames) / shot["fps"]
    M.require(timing["peak_rss_kib"] > 0 and timing["wall_s"] > 0 and timing["decoded_seconds"] == duration
              and math.isclose(timing["wall_s_per_decoded_s"], timing["wall_s"] / duration)
              and all(len(timing[key]) == 3 and all(math.isfinite(x) and x >= 0 for x in timing[key])
                      for key in ("load_averages_start", "load_averages_end")),
              "HOLD_TIMING", "cost measurement or load averages")
    return receipt


def collect(prereg, shot, frames, provenance, media, ref_record, *, measure):
    results = {}
    for arm in prereg["arms"]:
        arm_id = arm["id"]
        results[arm_id] = {}
        for iteration in PHASES:
            phase = RUN / arm_id / iteration
            if (phase / "hold.json").is_file():
                hold = M.read(phase / "hold.json")
                verify_prereg(hold["prereg"])
                M.require(hold["arm"] == arm and hold["shot_sha256"] == prereg["shot_sha256"]
                          and hold["prereg"] == M.read(phase / "start.json")
                          and provenance["started_ns"] <= hold["prereg"]["started_ns"]
                          and hold["log_sha256"] == M.digest(phase / "blender.log"), "HOLD_PAIR", "held arm binding")
                if arm["engine"] == "BLENDER_EEVEE" or arm["denoiser"] != "OFF":
                    expected = "HOLD_EEVEE_GPU" if arm["engine"] == "BLENDER_EEVEE" else "HOLD_DENOISER"
                    M.require(hold["status"] == expected, hold["status"], f"{arm_id} {iteration}: {hold['detail']}")
                results[arm_id][iteration] = {"status": hold["status"]}
                break
            M.require((phase / "receipt.json").is_file(), "HOLD_COVERAGE", f"missing {arm_id} {iteration} receipt")
            receipt = verify_receipt(phase, arm, shot, frames, provenance)
            target = phase / "metrics.json"
            if measure:
                M.write(target, metrics_for(phase, frames, shot, media, ref_record, prereg))
            metrics = M.read(target)
            verify_metrics(metrics, frames)
            M.require(metrics["reference_receipt_sha256"] == prereg["reference_receipt_sha256"]
                      and metrics["receipt_sha256"] == M.digest(phase / "receipt.json"),
                      "HOLD_PAIR", "metrics bind different operands")
            results[arm_id][iteration] = {
                "status": "QUALITY_PASS" if quality_pass(metrics, prereg["quality"]) else "QUALITY_HOLD",
                "wall_s_per_decoded_s": receipt["timing"]["wall_s_per_decoded_s"],
                "metrics_sha256": M.digest(target),
            }
    return results


def select(prereg, results):
    baseline = prereg["baseline"]
    required = [arm["id"] for arm in prereg["arms"]
                if arm["engine"] == "CYCLES" and arm["denoiser"] == "OFF"]
    for arm in required:
        for phase in PHASES:
            status = results[arm].get(phase, {}).get("status")
            if status not in {"QUALITY_PASS", "QUALITY_HOLD"}:
                return None, status or "HOLD_COVERAGE"
    warm_floor = results[baseline]["warm"]["wall_s_per_decoded_s"]
    eligible = [arm for arm, phases in results.items() if arm != baseline
                and all(phases.get(phase, {}).get("status") == "QUALITY_PASS" for phase in PHASES)
                and phases["warm"]["wall_s_per_decoded_s"] < warm_floor]
    ordered = sorted(eligible, key=lambda arm: (results[arm]["warm"]["wall_s_per_decoded_s"],
                                                results[arm]["cold"]["wall_s_per_decoded_s"], arm))
    return (ordered[0], "PASS_A3_CANDIDATE") if ordered else (None, "HOLD_QUALITY")


def audit_publishable():
    supported = {".gitignore", "sweep.py", "check.sh", "prereg.json", "RESULT.md"}
    listing = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                                       "--", "ab/a3"], cwd=R.REPO)
    for name in filter(None, os.fsdecode(listing).split("\0")):
        path = R.REPO / name
        M.require(path.parent == HERE and path.name in supported, "HOLD_LABEL_EXPOSED", f"Git-eligible {name}")
        if path.suffix not in {".json", ".md"} or not path.is_file():
            continue
        content = path.read_text()
        M.require(not re.search(r"\bclip[-_][ab](?:\.mp4)?\b|\blabels\.json\b", content, re.I),
                  "HOLD_LABEL_EXPOSED", f"blind label in {name}")
    ignored = subprocess.run(["git", "check-ignore", "-q", "--", "ab/a3/runs/reaction/blind/key.json"],
                             cwd=R.REPO, check=False)
    M.require(ignored.returncode == 0, "HOLD_LABEL_EXPOSED", "blind custody is Git-eligible")


def ensure_runs():
    M.require(not RUN.parent.is_symlink(), "HOLD_PAIR", "symlinked runs directory")
    RUN.parent.mkdir(mode=0o700, exist_ok=True)


def seal_pair(winner, reference_clip):
    audit_publishable()
    blind = RUN / "blind"
    M.require(not blind.exists(), "HOLD_PAIR", "blind already staged")
    with TemporaryDirectory(prefix=".blind-", dir=RUN) as temporary:
        package = Path(temporary) / "blind"
        package.mkdir(mode=0o700)
        operands = [("a2-prod-gpu-cold", reference_clip), (winner, RUN / winner / "warm" / "take.mp4")]
        if secrets.randbits(1):
            operands.reverse()
        mapping = {}
        for name, (arm, source) in zip(("clip-a.mp4", "clip-b.mp4"), operands, strict=True):
            target = package / name
            shutil.copyfile(source, target)
            target.chmod(0o600)
            mapping[name] = {"arm": arm, "sha256": M.digest(target)}
        fd = os.open(package / "key.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as key:
            json.dump({"pair": mapping, "prereg_sha256": M.digest(PREREG)}, key, sort_keys=True)
            key.write("\n")
        package.rename(blind)


def verify_pair(winner, reference_clip):
    audit_publishable()
    blind = RUN / "blind"
    key = blind / "key.json"
    M.require(not key.is_symlink() and stat.S_IMODE(key.stat().st_mode) == 0o600,
              "HOLD_LABEL_EXPOSED", "key custody mode")
    sealed = M.read(key)
    pair = sealed["pair"]
    M.require(set(pair) == {"clip-a.mp4", "clip-b.mp4"} and sealed["prereg_sha256"] == M.digest(PREREG),
              "HOLD_PAIR", "sealed key binding")
    expected = {"a2-prod-gpu-cold": M.digest(reference_clip), winner: M.digest(RUN / winner / "warm" / "take.mp4")}
    actual = {}
    for label, row in pair.items():
        path = blind / label
        M.require(not path.is_symlink() and M.digest(path) == row["sha256"], "HOLD_PAIR", "blind bytes")
        actual[row["arm"]] = row["sha256"]
    M.require(actual == expected, "HOLD_PAIR", "blind operands differ")


def negative(case):
    try:
        if case == "prereg-after":
            verify_prereg(start_record())
            ensure_runs()
            with TemporaryDirectory(prefix="prereg-control-", dir=HERE / "runs") as temporary:
                late = Path(temporary) / "prereg.json"
                started = time.time_ns()
                late.write_bytes(PREREG.read_bytes())
                stamp = started + 1_000_000_000
                os.utime(late, ns=(stamp, stamp))
                verify_prereg(start_record(late) | {"started_ns": started}, late)
        elif case == "cpu-arm":
            verify_device({}, {"device": {"compute_device": "CPU"}}, [], None)
        elif case == "partial-metrics":
            lo, hi = M.read(R.SHOT)["excerpt_frames"]
            frames = list(range(lo, hi + 1))
            rows = [{"frame": frame, "ssim": 1.0, "rgb8_mae": 0.0, "temporal_rgb8_mae": 0.0 if i else None}
                    for i, frame in enumerate(frames)]
            metrics = {"frames": rows, "summary": summary(rows)}
            verify_metrics(metrics, frames)
            verify_metrics(metrics | {"frames": rows[:-1]}, frames)
        else:
            audit_publishable()
            with TemporaryDirectory(prefix=".label-control-", dir=HERE) as temporary:
                M.write(Path(temporary) / "revealed.json", {"clip-a.mp4": "cuda-24-adaptive"})
                audit_publishable()
    except M.Hold as error:
        if error.code == CONTROLS[case]:
            print(error.code, file=sys.stderr)
            return 1
        print(f"HOLD_CONTROL {case} produced {error.code}", file=sys.stderr)
        return 3
    print(f"HOLD_CONTROL {case} passed unexpectedly", file=sys.stderr)
    return 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "retry-cuda", "finish", "positive", "negative", "_eevee"))
    parser.add_argument("case", nargs="?")
    args = parser.parse_args()
    R.launch.studio_media_scope()
    if args.mode == "_eevee" and args.case:
        eevee_command(Path(args.case))
        return 0
    if args.mode == "negative" and args.case in CONTROLS:
        return negative(args.case)
    if args.case is not None or args.mode in {"negative", "_eevee"}:
        parser.error("invalid control or extra argument")
    audit_publishable()
    shot, prereg = M.read(R.SHOT), M.read(PREREG)
    first, last = shot["excerpt_frames"]
    frames = list(range(first, last + 1))
    media, ref_record = reference(prereg, shot, frames)
    sources = R.source(shot, Path.home() / shot["source"]["pilot_relative_to_home"])
    if args.mode == "run":
        ensure_runs()
        RUN.mkdir(mode=0o700)
        M.write(RUN / "start.json", start_record())
    M.require(RUN.is_dir() and not RUN.is_symlink() and (RUN / "start.json").is_file(),
              "HOLD_PREREG", "missing sweep start receipt")
    with (RUN / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        provenance = M.read(RUN / "start.json")
        verify_prereg(provenance)
        M.require(provenance["started_ns"] <= (RUN / "start.json").stat().st_mtime_ns,
                  "HOLD_PREREG", "record precedes its observed launch")
        if args.mode == "run":
            render_sweep(prereg, shot, frames, sources, provenance)
        if args.mode == "retry-cuda":
            retry_cuda(prereg, shot, frames, sources, provenance)
        measure = args.mode != "positive"
        results = collect(prereg, shot, frames, provenance, media, ref_record, measure=measure)
        winner, status = select(prereg, results)
        selection = {"results": results, "chosen": winner, "status": status, "prereg_sha256": M.digest(PREREG)}
        if measure:
            M.write(RUN / "selection.json", selection)
        M.require(winner is not None, status, "no complete, faster candidate passed both quality comparisons")
        if measure and not (RUN / "blind").exists():
            seal_pair(winner, media)
        M.require(selection == M.read(RUN / "selection.json"), "HOLD_PAIR", "selection evidence")
        verify_pair(winner, media)
        if args.mode == "positive":
            phase = RUN / winner / "warm"
            M.require(metrics_for(phase, frames, shot, media, ref_record, prereg) == M.read(phase / "metrics.json"),
                      "HOLD_COVERAGE", "chosen quality metrics did not replay")
            arm = next(arm for arm in prereg["arms"] if arm["id"] == winner)
            smoke = Path(mkdtemp(prefix="smoke-", dir=RUN)) / "warm"
            shutil.copytree(phase.parent / "cuda-cache", smoke.parent / "cuda-cache")
            egl_vendor = M.read(phase / "receipt.json").get("egl_vendor", "nvidia")
            if not trial(smoke, arm, shot, frames[:3], sources, provenance, egl_vendor=egl_vendor):
                hold = M.read(smoke / "hold.json")
                raise M.Hold(hold["status"], hold["detail"])
            verify_receipt(smoke, arm, shot, frames[:3], provenance)
        print(status)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (M.Hold, OSError, ValueError, KeyError, R.launch.DriveError, R.Refusal) as error:
        token = error.reason if isinstance(error, R.Refusal) else getattr(error, "code", "HOLD_SWEEP")
        print(token, error, file=sys.stderr)
        sys.exit(1)
