# SPDX-License-Identifier: AGPL-3.0-only
"""Capture fresh fixed-sample Cycles CUDA reference renders with separate cold caches."""
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
AB = HERE.parent
RUN = HERE / "runs"
sys.path.insert(0, str(AB / "a5"))
import render_passes as prior

M, R = prior.M, prior.R
SAMPLES = 256
REPLAY = list(range(252, 270))


def capture(target, shot, frames, scene, audio):
    started = time.time_ns()
    target.mkdir(mode=0o700, parents=True)
    (target.parent / "cuda-cache").mkdir(mode=0o700)
    job = target / "job.json"
    M.write(job, {"shot": shot, "scene": str(scene), "frames": frames, "samples": SAMPLES, "oidn": False})
    argv = R.launch.studio_retained_shot_argv(Path(prior.__file__), job, "prod-gpu", shot["threads"])
    argv[argv.index("--retained-shot")] = "passes"
    _, seconds, rss, scope = R.invoke(argv, target, [AB, R.STUDIO_RUNTIME, R.QA, scene.parent],
                                     "prod-gpu", target / "blender.log", timeout=1750)
    passes = M.read(target / "passes.json")
    M.require(passes["samples"] == SAMPLES and [row["frame"] for row in passes["frames"]] == frames,
              "HOLD_DEVICE", "sample and frame readback")
    cuda = M.device_log(target / "blender.log", "prod-gpu", passes["device"], frames, SAMPLES)
    for frame in frames:
        (target / f"{frame:04d}.png").hardlink_to(target / "frames" / f"{frame:04d}" / "native.png")
    encode = R.encode(shot, frames, target, audio)
    _, encode_s, _, encode_scope = R.invoke(encode, target, [audio.parent], log=target / "encode.log")
    decoded, hashes, _ = M.decode(target / "take.mp4", target, shot, frames, R.capture)
    names = ["job.json", "passes.json", "blender.log", "take.mp4", "cycles-gb10-config.h"]
    names += [f"{frame:04d}.png" for frame in frames]
    prior.atomic_once(target / "receipt.json", {
        "schema": "vp3d.a5d-reference/v1", "started_ns": started, "finished_ns": time.time_ns(),
        "frames": frames, "samples": SAMPLES, "cold_cache": str(target.parent / "cuda-cache"),
        "worker_sha256": M.digest(Path(prior.__file__)), "shot_sha256": prior.SHOT_SHA,
        "scene_sha256": M.digest(scene), "argv": argv, "encode_argv": encode,
        "render_wall_s": seconds, "encode_wall_s": encode_s, "peak_rss_kib": rss,
        "scope": scope, "encode_scope": encode_scope, "native_cuda": cuda,
        "decoded": decoded, "frame_digests": hashes,
        "files": {name: M.digest(target / name) for name in names},
    }, 0o444)


def main():
    shot, frames, _ = prior.binding()
    scene, audio = R.source(shot, prior.PILOT)
    reference = RUN / "reference"
    for index, roster in enumerate((frames, REPLAY, REPLAY), 1):
        parent = reference / f"{index:02d}"
        target = parent / "cold"
        if target.exists() and not (target / "receipt.json").exists():
            parent.rename(reference / f"incomplete-{index:02d}-{time.time_ns()}")
        if (target / "receipt.json").is_file():
            continue
        print(f"Starting cold reference {index} ({len(roster)} frames)", flush=True)
        capture(target, shot, roster, scene, audio)
        print(f"Sealed cold reference {index}", flush=True)


if __name__ == "__main__":
    main()
