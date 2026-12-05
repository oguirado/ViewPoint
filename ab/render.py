#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Dispatch a digest-bound Studio A/B under the declared local scope."""
import argparse
import ast
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import measure as M

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RUNS = HERE / "runs"
SHOT = HERE / "shot.json"
STUDIO_RUNTIME = REPO / "components/studio/production/lib/viewpoint-studio"
QA = REPO / "components/blender-visual-qa"
WORKER = STUDIO_RUNTIME / "viewpoint/episode_local/episode_shot.py"
STUDIO = REPO / "components/studio"
sys.path[:0] = [str(STUDIO_RUNTIME), str(QA)]
from viewpoint.episode_local import host
from viewpoint.episode_local.common import Refusal
from blender_visual_qa.drive import launch


def source(shot, pilot):
    pins = shot["source"]
    for relative, expected in pins["worktree_pins"].items():
        M.require(M.digest(REPO / relative) == expected, "HOLD_PAIR", relative)
    local_pin = M.read(REPO / next(key for key in pins["worktree_pins"] if key.endswith("/receipt.json")))
    take_pin = M.read(REPO / next(key for key in pins["worktree_pins"] if key.endswith("/takes.json")))
    base = pilot.resolve() / pins["root"]
    for name in ("receipt", "scene", "verified", "audio_take"):
        path = base / (pins[name] if name != "receipt" else "receipt.json")
        M.require(path.is_file() and M.digest(path) == pins[name + "_sha256"], "HOLD_PAIR", f"source {name}")
    receipt, bake = M.read(base / "receipt.json"), M.read(base / pins["verified"])
    M.require(local_pin["sha256"] == pins["receipt_sha256"]
              and take_pin["baseline_spring"]["sha256"] == pins["audio_take_sha256"]
              and receipt["takes"]["baseline_spring"]["sha256"] == pins["audio_take_sha256"]
              and any(str(row["path"]).endswith("/" + pins["verified"]) and row["sha256"] == pins["verified_sha256"]
                      for row in receipt["evidence"])
              and bake["blend_sha256"] == pins["scene_sha256"]
              and bake["artifact_sha256"] == pins["curve_artifact_sha256"],
              "HOLD_PAIR", "U3 source lineage")
    return base / pins["scene"], base / pins["audio_take"]


def memory_events(group):
    return {key: int(value) for key, value in (line.split() for line in (group / "memory.events").read_text().splitlines())}


def scoped_command(plan_path):
    plan = M.read(plan_path)
    work = Path(plan["work"])
    profile, argv = plan["profile"], plan["argv"]
    group, scope = launch.studio_media_scope()
    profile_env = host.profile_environment(host.RUNTIME, profile)
    profile_env |= {"HOME": str(work), "XDG_CACHE_HOME": str(work), "PYTHONHASHSEED": "0"}
    prefix = host.sandbox(work, plan["reads"], profile)
    if profile == "prod-gpu":
        cache = str(work.parent / "cuda-cache")
        profile_env.update(CUDA_CACHE_PATH=cache, XDG_CACHE_HOME=cache)
        prefix[-1:-1] = ["--bind", str(cache), str(cache)]
    else:
        profile_env.update(MESA_LOADER_DRIVER_OVERRIDE="llvmpipe", LP_NUM_THREADS="16")
    rss = plan_path.with_name("rss")
    before = memory_events(group)
    observed = {}
    error = None
    rc = 1
    if profile == "prod-gpu":
        probe_code = (
            f"import sys, json; sys.path.insert(0, {str(STUDIO_RUNTIME)!r}); "
            "from viewpoint.episode_local.host import cuda_memory_readback; "
            "print(json.dumps(cuda_memory_readback()))"
        )
        try:
            probe = subprocess.run([*prefix, "/usr/bin/python3", "-B", "-c", probe_code],
                                   env=profile_env, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=30, check=False)
            if probe.returncode == 0:
                observed["cuda_preflight"] = json.loads(probe.stdout)
            else:
                observed["cuda_preflight"] = {"error": probe.stderr.decode(errors="replace").strip()}
        except (subprocess.TimeoutExpired, ValueError) as exc:
            observed["cuda_preflight"] = {"error": str(exc)}
        preflight = observed["cuda_preflight"]
        if not (0 < preflight.get("free_bytes", 0) <= preflight.get("total_bytes", 0)):
            error = "HOLD_DEVICE", f"CUDA sandbox preflight: {preflight}"
            observed["driver_cause"] = "AUSENTE"
    try:
        if error is None:
            rc = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(rss), *prefix, *argv],
                                env=profile_env, stdin=subprocess.DEVNULL,
                                timeout=plan["timeout"], check=False).returncode
    except subprocess.TimeoutExpired:
        error = "HOLD_TIMEOUT", f"{Path(argv[0]).name} timed out"
    after = memory_events(group)
    peak = int((group / "memory.peak").read_text())
    scope |= {"peak_cgroup_bytes": peak, "memory_events_before": before, "memory_events_after": after}
    raw_rss = rss.read_text().splitlines() if rss.exists() else []
    peak_rss = int(raw_rss[-1]) if raw_rss and raw_rss[-1].isdigit() else None
    if (peak >= scope["limits_bytes"]["memory.max"]
            or any(after[key] > before[key] for key in ("max", "oom", "oom_kill"))):
        error = "HOLD_SCOPE", f"cgroup memory ceiling reached, peak {peak} bytes, peak RSS {peak_rss} KiB"
    M.write(plan_path.with_name("execution.json"),
            {"scope": scope, "peak_rss_kib": peak_rss, "error": error, **observed})
    return rc if rc >= 0 else 128 - rc


def invoke(argv, work, reads, profile="gate-det", log=None, timeout=600):
    M.require(host.available() >= 20 * (1 << 30), "HOLD_ADMISSION", "host MemAvailable below the 20 GiB floor")
    started = time.monotonic()
    with TemporaryDirectory(prefix=".invoke-", dir=work) as temporary:
        plan = Path(temporary) / "plan.json"
        M.write(plan, {"work": str(work), "reads": [str(directory) for directory in reads],
                       "profile": profile, "argv": argv, "timeout": timeout})
        command = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
                   "--expand-environment=no", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                   "-p", "MemorySwapMax=0", "--", "/usr/bin/taskset", "-c", "0-15",
                   sys.executable, "-B", __file__, "_scoped-command", str(plan)]
        if log is None:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, check=False)
        else:
            with log.open("wb") as stream:
                result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stream,
                                        stderr=subprocess.STDOUT, check=False)
        record = plan.with_name("execution.json")
        if not record.is_file():
            output = failure_output(result, log)
            code = "HOLD_ADMISSION" if "HOLD_ADMISSION" in output else "HOLD_SCOPE_SETUP"
            raise M.Hold(code, f"scope did not return counters: {output}")
        observed = M.read(record)
    scope = observed["scope"]
    peak_rss = observed["peak_rss_kib"]
    if "cuda_preflight" in observed:
        scope["cuda_preflight"] = observed["cuda_preflight"]
    evidence = {"execution_scope": scope, "scope_peak_bytes": scope["peak_cgroup_bytes"],
                "peak_rss_kib": peak_rss, "memory_events": scope["memory_events_after"]}
    if observed["error"] is not None:
        code, detail = observed["error"]
        if "driver_cause" in observed:
            evidence["driver_cause"] = observed["driver_cause"]
        raise M.Hold(code, detail, **evidence)
    if result.returncode:
        output = failure_output(result, log)
        if profile == "prod-gpu" and re.search(r"out of memory|CUDA_ERROR_OUT_OF_MEMORY", output, re.I):
            raise M.Hold("HOLD_DEVICE", f"CUDA allocation failed: {output}", driver_cause="AUSENTE", **evidence)
        code = next((name for name in ("HOLD_PAIR", "HOLD_COLOR", "HOLD_GATE_DET_DRIFT")
                     if name in output), "HOLD_DEVICE" if profile == "prod-gpu" else "HOLD_PAIR")
        raise M.Hold(code, f"{Path(argv[0]).name} rc={result.returncode} {output}", **evidence)
    if peak_rss is None:
        raise M.Hold("HOLD_TIMING", "missing command RSS", **evidence)
    return result.stdout, time.monotonic() - started, peak_rss, scope


def failure_output(result, log):
    if log is None:
        return result.stderr.decode(errors="replace").strip()[-2000:]
    with log.open("rb") as stream:
        stream.seek(max(0, log.stat().st_size - 4000))
        return " ".join(stream.read().decode(errors="replace").splitlines()[-12:])


def capture(argv, work, reads):
    return invoke(argv, work, reads)[0]


def encode(shot, frames, phase, audio):
    fps, codec = shot["fps"], shot["codec"]
    start, duration = (frames[0] - 1) / fps, len(frames) / fps
    return M.MEDIA + ["-framerate", str(fps), "-start_number", str(frames[0]), "-threads", "2",
                      "-i", str(phase / "%04d.png"), "-ss", f"{start:.10f}", "-i", str(audio),
                      "-map", "0:v:0", "-map", "1:a:0", "-t", f"{duration:.10f}",
                      "-map_metadata", "-1", "-map_chapters", "-1", "-bitexact",
                      "-metadata", "encoder=", "-metadata:s:v:0", "encoder=",
                      "-filter_threads", "2", "-vf",
                      f'scale=out_color_matrix={codec["color"]}:out_range={codec["range"]},format={codec["pix_fmt"]}',
                      "-c:v", codec["video"], "-threads:v", "4", "-preset", codec["preset"], "-crf", str(codec["crf"]),
                      "-colorspace", codec["color"], "-color_primaries", codec["color"], "-color_trc", codec["color"],
                      "-color_range", codec["range"], "-movflags", "+faststart",
                      "-c:a", codec["audio"], "-b:a", codec["audio_bitrate"], "-ar", str(codec["sample_rate"]),
                      str(phase / "take.mp4")]


def toolchain():
    paths = (Path(__file__), HERE / "measure.py", WORKER, Path(host.__file__), Path(launch.__file__),
             WORKER.with_name("common.py"))
    revisions = {str(path.relative_to(REPO)): M.digest(path) for path in paths}
    binaries = {name: M.digest(Path("/usr/bin") / name) for name in ("blender", "ffmpeg", "ffprobe")}
    return revisions, binaries


def arm(shot, shot_sha, frames, profile, run, pilot, iterations):
    scene, audio = source(shot, pilot)
    target = run / profile
    target.mkdir(mode=0o700)
    if profile == "prod-gpu":
        (target / "cuda-cache").mkdir(mode=0o700)
    revisions, binaries = toolchain()
    for iteration in iterations:
        phase = target / iteration
        phase.mkdir(mode=0o700)
        job = phase / "job.json"
        M.write(job, {key: shot[key] for key in ("scene_name", "camera_cuts", "take_frames", "actions", "resolution",
                                                "display", "fps", "reference", "candidate", "threads")} |
                {"scene": str(scene), "scene_sha256": shot["source"]["scene_sha256"], "shot_sha256": shot_sha,
                 "frames": frames, "output": str(phase), "profile": profile, "iterations": ["frames"]})
        argv = launch.studio_retained_shot_argv(WORKER, job, profile, shot["threads"])
        log = phase / "blender.log"
        completed_scopes = {}
        try:
            started = time.monotonic()
            _, launch_s, blender_rss, render_scope = invoke(argv, phase, [STUDIO_RUNTIME, scene.parent], profile,
                                                            log, timeout=18000 if len(frames) > 3 else 540)
            completed_scopes["render_scope"] = render_scope
            blender = M.read(phase / "blender.json")
            rows = blender.pop("iterations")[0]["frames"]
            pngs = phase / "frames"
            for row in rows:
                M.require(M.digest(pngs / f'{row["frame"]:04d}.png') == row["sha256"], "HOLD_PAIR", "PNG pin")
            movie = phase / "take.mp4"
            # Encode into the phase root while reading the rendered frame folder.
            encode_argv = encode(shot, frames, pngs, audio)
            encode_argv[-1] = str(movie)
            _, encode_s, mux_rss, encode_scope = invoke(encode_argv, phase, [audio.parent], log=phase / "encode.log")
            completed_scopes["encode_scope"] = encode_scope
            wall_s = time.monotonic() - started
            settings = shot["reference" if profile == "gate-det" else "candidate"]
            native = M.device_log(log, profile, blender["device"], frames, settings["samples"])
            decoded, frame_digests, _ = M.decode(movie, phase, shot, frames, capture)
            duration = decoded["count"] / shot["fps"]
            timing = {"load_s": blender.pop("load_s"), "render_s": sum(row["render_s"] for row in rows),
                       "denoise_s": M.denoise_timing(log, blender["device"]["denoiser"], frames),
                      "writes_s": sum(row["write_s"] for row in rows),
                      "blender_wall_s": launch_s, "encode_s": encode_s, "wall_s": wall_s, "decoded_seconds": duration,
                      "wall_s_per_decoded_s": wall_s / duration, "peak_rss_kib": max(blender_rss, mux_rss)}
            receipt = blender | {"schema": "vp3d.ab-arm/v1", "iteration": iteration, "argv": argv, "encode_argv": encode_argv,
                                 "frames": rows, "frame_digests": frame_digests, "decoded": decoded, "timing": timing,
                                 "code_sha256": revisions, "binary_sha256": binaries,
                                 "native_cuda_log": native, "render_scope": render_scope, "encode_scope": encode_scope,
                                 "files": {"take.mp4": M.digest(movie), "blender.log": M.digest(log)}}
            config = phase / "cycles-gb10-config.h"
            if config.is_file():
                receipt["cycles_cuda_config"] = {"source_sha256": M.digest(host.CUDA_CONFIG),
                                                 "overlay_sha256": M.digest(config),
                                                 "nvcc_sha256": M.digest(Path("/usr/local/cuda/bin/nvcc"))}
            M.validate_arm(receipt, shot, shot_sha, profile, frames)
            M.write(phase / "receipt.json", receipt)
        except (M.Hold, OSError, ValueError, launch.DriveError, Refusal) as exc:
            code = exc.reason if isinstance(exc, Refusal) else getattr(exc, "code", "HOLD_PAIR")
            M.write(phase / "hold.json", {"status": code, "detail": str(exc), "shot_sha256": shot_sha,
                                          "profile": profile, "code_sha256": revisions,
                                          "binary_sha256": binaries}
                    | completed_scopes | getattr(exc, "observed", {}))
            raise


def profile_defaults():
    # Execute the profile selectors without importing bpy into the test runner.
    selector = "VP_RENDER_PROFILE"
    trees = {path: ast.parse(path.read_bytes(), filename=str(path)) for path in
             (Path(__file__), Path(host.__file__), STUDIO / "motion_scene/scope.py",
              STUDIO / "production/adapter/episode_shot.py", STUDIO / "look/render.py",
              STUDIO / "look/pose_capture.py")}
    previous = os.environ.pop(selector, None)
    try:
        for value in (None, "", "prod-gpu"):
            if value is not None:
                os.environ[selector] = value
            expected = value or "gate-det"
            M.require(host.render_profile() == expected, "HOLD_GATE_DET_DRIFT", "episode profile selector")
            for path, tree in trees.items():
                expressions = [node for node in ast.walk(tree) if isinstance(node, ast.BoolOp)
                               and isinstance(node.values[0], ast.Call)
                               and node.values[0].args
                               and isinstance(node.values[0].args[0], ast.Constant)
                               and node.values[0].args[0].value == selector]
                M.require(len(expressions) == 1
                          and eval(compile(ast.Expression(expressions[0]), str(path), "eval"), {"os": os}) == expected,
                          "HOLD_GATE_DET_DRIFT", f"{path.name} profile selector")
    finally:
        if previous is None:
            os.environ.pop(selector, None)
        else:
            os.environ[selector] = previous
    gate = host.profile_environment(host.RUNTIME, "gate-det")
    motion = ast.literal_eval(next(node.value for node in trees[STUDIO / "motion_scene/scope.py"].body
                                   if isinstance(node, ast.Assign)
                                   and any(isinstance(target, ast.Name) and target.id == "ENVIRONMENT"
                                           for target in node.targets)))
    M.require(launch.profile_load("gate-det")["id"] == "cycles-cpu-det"
              and all(env["OMP_NUM_THREADS"] == "1" and env["CUDA_VISIBLE_DEVICES"] == ""
                      for env in (gate, motion))
              and gate["LIBGL_ALWAYS_SOFTWARE"] == "1" and gate["GALLIUM_DRIVER"] == "llvmpipe",
              "HOLD_GATE_DET_DRIFT", "default CPU runtime settings")


def negative(case, shot, shot_sha):
    profile_defaults()
    chain = toolchain()
    low, high = shot["excerpt_frames"]
    run = RUNS / "reaction"
    frames, iterations = list(range(low, high + 1)), M.ITERATIONS
    smoke = RUNS / "qualification-smoke"
    if not all((run / profile / iteration / "receipt.json").is_file()
               for profile in M.PROFILES for iteration in iterations):
        run, frames, iterations = smoke, list(range(low, low + 3)), ("cold",)
    try:
        phases = M.verify_run(run, shot, shot_sha, frames, chain, iterations)
    except (M.Hold, OSError, KeyError, ValueError) as exc:
        raise M.Hold("HOLD_CONTROL_INPUT", f"no verified current pair for {case}: {exc}") from exc
    profile = "prod-gpu" if case == "cpu-fallback" else "gate-det"
    expected = {"cpu-fallback": "HOLD_DEVICE", "pair-divergence": "HOLD_PAIR",
                "color-substitution": "HOLD_COLOR", "default-changed": "HOLD_GATE_DET_DRIFT"}[case]
    with TemporaryDirectory(prefix=".negative-", dir=RUNS) as temporary:
        copy = Path(temporary)
        for iteration in iterations:
            for arm_profile in M.PROFILES:
                folder = run / arm_profile / iteration
                dest = copy / arm_profile / iteration
                dest.mkdir(parents=True)
                shutil.copyfile(folder / "receipt.json", dest / "receipt.json")
                for name in ("take.mp4", "blender.log", "cycles-gb10-config.h"):
                    if (folder / name).is_file():
                        os.link(folder / name, dest / name)
        M.verify_run(copy, shot, shot_sha, frames, chain, iterations)
        path = copy / profile / "cold/receipt.json"
        detail = []
        for mutation in (("camera", "frame-count") if case == "pair-divergence" else (case,)):
            changed = M.read(path)
            if mutation == "cpu-fallback":
                changed["device"]["compute_device"] = "CPU"
            elif mutation == "camera":
                changed["frames"][0]["camera"] = "wrong camera"
            elif mutation == "frame-count":
                changed["decoded"]["count"] -= 1
            elif mutation == "color-substitution":
                changed["display"]["view"] = "Standard"
            else:
                changed["device"]["omp_num_threads"] = "2"
            M.write(path, changed)
            try:
                M.verify_run(copy, shot, shot_sha, frames, chain, iterations)
            except M.Hold as exc:
                M.require(exc.code == expected, "HOLD_CONTROL_INPUT", f"{mutation} failed with {exc.code}")
                detail.append(f"{mutation}: {exc}")
            else:
                raise M.Hold("HOLD_CONTROL_INPUT", f"{mutation} escaped {expected}")
            M.write(path, phases["cold"][profile])
    raise M.Hold(expected, ", ".join(detail))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-root", type=Path)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "verify", "package"):
        command = modes.add_parser(mode)
        command.add_argument("run")
        command.add_argument("--full", action="store_true")
        if mode != "package":
            command.add_argument("--smoke", action="store_true")
        if mode == "run":
            command.add_argument("--profile", choices=M.PROFILES,
                                 default=os.environ.get("VP_RENDER_PROFILE") or "gate-det")
    modes.add_parser("defaults")
    controls = modes.add_parser("negative")
    controls.add_argument("case", choices=("cpu-fallback", "pair-divergence", "color-substitution", "default-changed"))
    args = parser.parse_args()
    shot, shot_sha = M.read(SHOT), M.digest(SHOT)
    if args.mode == "defaults":
        profile_defaults()
        print("PASS_PROFILE_DEFAULTS")
        return
    if args.mode == "negative":
        negative(args.case, shot, shot_sha)
        return
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args.run):
        parser.error("invalid run name")
    if args.mode == "package" and args.full:
        parser.error("the blind is bound to the Reaction excerpt")
    run = RUNS / args.run
    if run.is_symlink() or RUNS.resolve() != RUNS:
        raise M.Hold("HOLD_PAIR", "symlinked output")
    low, high = shot["take_frames" if args.full else "excerpt_frames"]
    smoke = getattr(args, "smoke", False)
    if smoke:
        if args.full:
            parser.error("--smoke and --full are mutually exclusive")
        high = low + 2
    frames = list(range(low, high + 1))
    if args.mode == "run":
        pilot = args.pilot_root or Path.home() / shot["source"]["pilot_relative_to_home"]
        run.mkdir(mode=0o700, exist_ok=True)
    else:
        M.require(run.is_dir(), "HOLD_PAIR", f"missing run {args.run}")
    fd = os.open(run / ".lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(fd, "rb") as lock:
        # Each render exclusively creates its own profile directory.
        access = fcntl.LOCK_SH if args.mode == "run" else fcntl.LOCK_EX
        fcntl.flock(lock.fileno(), access | fcntl.LOCK_NB)
        if args.mode == "run":
            arm(shot, shot_sha, frames, args.profile, run, pilot, ("cold",) if smoke else M.ITERATIONS)
        else:
            phases = M.verify_run(run, shot, shot_sha, frames, toolchain(), ("cold",) if smoke else M.ITERATIONS)
            differences = M.compare(run, shot, frames, phases, capture)
            if not (smoke or args.full):
                if args.mode == "package":
                    M.package(run, shot, shot_sha, phases, differences)
                M.verify_package(run, shot, shot_sha, frames, phases, differences, capture)
    print(f"PASS_AB_{args.mode.upper()} {args.run}")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "_scoped-command":
            sys.exit(scoped_command(Path(sys.argv[2])))
        main()
    except (M.Hold, launch.DriveError, Refusal) as error:
        code = error.reason if isinstance(error, Refusal) else error.code
        print(f"{code} {error}", file=sys.stderr)
        sys.exit(1)
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(f"HOLD_PAIR {error}", file=sys.stderr)
        sys.exit(1)
