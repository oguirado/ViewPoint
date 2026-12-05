# SPDX-License-Identifier: AGPL-3.0-only
"""Run the controlled CUDA OIDN ablation and the A5B display conversion."""
import os
import subprocess
import sys
import time

import numpy as np

from capture import AB, M, PREREG, R, RUN, START, prior
from denoise import INSTALL, OIDN, device_readback, is_allocation_failure, read_pfm, valid_device, write_pfm
from inspect_scene import bind, launch

A5 = AB / "a5" / "runs" / "reaction"
COLD = RUN / "high" / "cold"


def windows():
    return {key: list(range(bounds[0], bounds[1] + 1)) for key, bounds in M.read(PREREG)["windows"].items()}


def retained_source(samples, frame):
    phase = A5 / ("control48-cold/cold" if samples == 48 else f"cuda-{samples}/warm")
    receipt = M.read(phase / "receipt.json")
    row = next(row for row in receipt["post"]["frames"] if row["frame"] == frame)
    folder = phase / "frames" / f"{frame:04d}"
    for name in ("beauty", "albedo", "normal"):
        for suffix in ("exr", "pfm"):
            path = folder / f"{name}.{suffix}"
            M.require(M.digest(path) == row["files"][path.name], "HOLD_EVIDENCE", str(path))
    return folder


def run_filter(args, output, log, env):
    command = [str(OIDN), "-d", "cuda", *args, "-o", str(output), "-v", "2"]
    for attempt in range(2):
        with log.open("xb") as stream:
            result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=30, check=False)
        message = log.read_text(errors="replace")
        device = device_readback(message)
        if result.returncode == 0 and valid_device(device):
            break
        M.require(attempt == 0 and not output.exists() and is_allocation_failure(message),
                  "HOLD_DEVICE", f"CUDA filter {log}: {message[-600:]}")
        log.rename(log.with_name(log.stem + "-retry-source.log"))
        time.sleep(0.5)
    read_pfm(output, 1920, 1080, M.require)
    return {"argv": command, "log": log.name, "log_sha256": M.digest(log), "device": device,
            "output": output.name, "output_sha256": M.digest(output)}


def variants(stage, selected, clean_aux):
    rows = (("s16-bare", 16, "bare"), ("s48-bare", 48, "bare"), ("s48-guided", 48, "guided"))
    if stage == "high":
        rows = (("s256-bare", 256, "bare"), ("s256-guided", 256, "guided"))
    if stage == "range":
        return [(f"s{samples}-clamp", "clamp", selected[samples]) for samples in (16, 48, 256)]
    if stage in ("scene-control", "camera-control"):
        return [(label, "bare", folders) for label, folders in selected.items()]
    if clean_aux:
        # RT's guide-only filters create the cleanAux inputs rather than marking
        # noisy guide buffers as clean.
        rows += (("s256-clean", 256, "clean"),) if stage == "high" else (("s16-clean", 16, "clean"),)
    return [(label, mode, selected[samples]) for label, samples, mode in rows]


def render_stage(stage):
    scope = R.launch.studio_media_scope()[1]
    shot, scene, _ = bind()
    roster = windows()
    started = time.time_ns()
    M.require(M.read(START)["started_ns"] < started and M.read(START)["prereg_sha256"] == M.digest(PREREG),
              "HOLD_PREREG", "sealed experiment")
    if stage == "high":
        receipt = M.read(COLD / "receipt.json")
        for name, digest in receipt["files"].items():
            M.require(M.digest(COLD / name) == digest, "HOLD_EVIDENCE", name)
        selected = {256: {f: RUN / "passes-high" / f"{f:04d}" for f in roster["event"]}}
        entries = [{"frame": f, "label": "s256", "convert": True, "folder": str(folder),
                    "source": str(COLD / "frames" / f"{f:04d}")} for f, folder in selected[256].items()]
    elif stage not in ("range", "scene-control", "camera-control"):
        selected = {samples: {f: retained_source(samples, f) for fs in roster.values() for f in fs}
                    for samples in (16, 48)}
        entries = [{"frame": frame, "label": f"s{samples}", "convert": False, "folder": str(folder),
                    "source": str(folder)} for samples, sources in selected.items() for frame, folder in sources.items()]
    if stage == "range":
        selected = {samples: {f: retained_source(samples, f) for fs in roster.values() for f in fs}
                    for samples in (16, 48)}
        selected[256] = {f: RUN / "passes-high" / f"{f:04d}" for f in roster["event"]}
        M.require((RUN / "passes-high" / "receipt.json").is_file(), "HOLD_EVIDENCE", "high pass conversion")
    elif stage in ("scene-control", "camera-control"):
        root = RUN / stage
        receipt = M.read(root / "receipt.json")
        selected = {label: {f: RUN / f"passes-{stage}" / f"{label}-{f:04d}"
                            for f in receipt["frames"]} for label in receipt["arms"]}
        entries = [{"frame": f, "label": label, "convert": True, "folder": str(folder),
                    "source": str(root / label / "frames" / f"{f:04d}")}
                   for label, rows in selected.items() for f, folder in rows.items()]
        launch(f"passes-{stage}", entries)
    else:
        launch(f"passes-{stage}", entries)

    target = RUN / f"filter-{stage}"
    target.mkdir()
    env = {"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": str(INSTALL / "lib"),
           "XDG_CACHE_HOME": str(target), "CUDA_CACHE_PATH": str(target)}
    help_run = subprocess.run([str(OIDN), "--help"], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False, timeout=15)
    help_path = target / "oidn-help.txt"
    help_path.write_bytes(help_run.stdout)
    clean_aux = b"[--clean_aux]" in help_run.stdout
    report = {}
    for label, mode, sources in variants(stage, selected, clean_aux):
        dest = target / label
        dest.mkdir()
        (dest / "frames").mkdir()
        record, inputs = [], []
        for frame, source in sources.items():
            pfm = dest / f"{frame:04d}.pfm"
            args = ["--hdr", str(source / "beauty.pfm")]
            runs = []
            if mode != "bare":
                for option, name in (("--alb", "albedo"), ("--nrm", "normal")):
                    guide = source / f"{name}.pfm"
                    if mode == "clean":
                        cleaned = dest / f"{frame:04d}-{name}.pfm"
                        runs.append(run_filter([option, str(guide)], cleaned,
                                               dest / f"{frame:04d}-{name}.log", env))
                        guide = cleaned
                    if mode == "clamp" and name == "albedo":
                        corrected = dest / f"{frame:04d}-unit-albedo.pfm"
                        original = read_pfm(guide, 1920, 1080, M.require)
                        write_pfm(corrected, np.clip(original, 0, 1))
                        correction = {"name": corrected.name, "sha256": M.digest(corrected),
                                      "changed_values": int(np.count_nonzero((original < 0) | (original > 1))),
                                      "original_sha256": M.digest(guide), "source": str(guide)}
                        guide = corrected
                    args.extend((option, str(guide)))
            if mode == "clean":
                args.append("--clean_aux")
            runs.append(run_filter(args, pfm, dest / f"{frame:04d}.log", env))
            inputs.append({"frame": frame, "path": str(pfm), "sha256": M.digest(pfm)})
            record.append({"frame": frame, "source": str(source), "filter_runs": runs,
                           "correction": correction if mode == "clamp" else None})
        job = dest / "job.json"
        M.write(job, {"scene": str(scene), "shot": shot, "inputs": inputs})
        argv = R.launch.studio_retained_shot_argv(AB / "a5b" / "ocio.py", job, "gate-det", shot["threads"])
        _, seconds, rss, display_scope = R.invoke(argv, dest, [AB, R.STUDIO_RUNTIME, R.QA, scene.parent],
                                                 log=dest / "post.log")
        report[label] = {"mode": mode, "frames": record, "display_scope": display_scope,
                         "display_wall_s": seconds, "display_rss_kib": rss,
                         "files": {name: M.digest(dest / name) for name in ("job.json", "post.json", "post.log")}}
    prior.atomic_once(target / "receipt.json", {
        "schema": "vp3d.a5c-oidn-ablation/v1", "prereg_sha256": M.digest(PREREG),
        "start_sha256": M.digest(START), "started_ns": started, "finished_ns": time.time_ns(),
        "binary_sha256": M.digest(OIDN), "display_worker_sha256": M.digest(AB / "a5b" / "ocio.py"),
        "help_sha256": M.digest(help_path), "clean_aux_supported": clean_aux, "cuda_scope": scope,
        "arms": report,
    }, 0o444)


if __name__ == "__main__":
    if sys.argv[1:] not in (["retained"], ["high"], ["range"]):
        raise SystemExit(2)
    render_stage(sys.argv[1])
