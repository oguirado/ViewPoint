# SPDX-License-Identifier: AGPL-3.0-only
"""Capture the cold high-sample operand using A5's unchanged pass worker."""
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
AB = HERE.parent
REPO = AB.parent
RUN = HERE / "runs"
PREREG = HERE / "prereg.json"
START = RUN / "start.json"
sys.path.insert(0, str(AB / "a5"))
import render_passes as prior

M, R = prior.M, prior.R


def capture():
    doc = M.read(PREREG)
    prior_hash = M.digest(PREREG)
    M.require(PREREG.stat().st_mode & 0o222 == 0 and not START.exists(),
              "HOLD_PREREG", "preregistration must be read-only and the experiment new")
    for path, digest in doc["retained"].items():
        M.require(M.digest(REPO / path) == digest, "HOLD_EVIDENCE", path)
    shot, _, _ = prior.binding()
    scene, _ = R.source(shot, prior.PILOT)
    target = RUN / "high" / "cold"
    start = {"prereg_sha256": prior_hash, "prereg_mtime_ns": PREREG.stat().st_mtime_ns,
             "started_ns": time.time_ns()}
    M.require(start["started_ns"] > start["prereg_mtime_ns"], "HOLD_PREREG", "seal before experiment")
    prior.atomic_once(START, start, 0o444)

    began = time.time_ns()
    frames = list(range(doc["windows"]["event"][0], doc["windows"]["event"][1] + 1))
    samples = doc["cold_reference_samples"]
    target.mkdir(parents=True)
    (target.parent / "cuda-cache").mkdir()
    job = target / "job.json"
    M.write(job, {"shot": shot, "scene": str(scene), "frames": frames, "samples": samples, "oidn": False})
    argv = R.launch.studio_retained_shot_argv(Path(prior.__file__), job, "prod-gpu", shot["threads"])
    argv[argv.index("--retained-shot")] = "passes"
    _, seconds, rss, scope = R.invoke(argv, target, [AB, R.STUDIO_RUNTIME, R.QA, scene.parent],
                                      "prod-gpu", target / "blender.log", timeout=1050)
    passes = M.read(target / "passes.json")
    M.require(passes["samples"] == samples and [row["frame"] for row in passes["frames"]] == frames,
              "HOLD_DEVICE", "sample and frame readback")
    native = M.device_log(target / "blender.log", "prod-gpu", passes["device"], frames, samples)
    paths = ["job.json", "passes.json", "blender.log"]
    paths += [f"frames/{frame:04d}/{name}" for frame in frames
              for name in ("beauty.exr", "albedo.exr", "normal.exr", "native.png")]
    prior.atomic_once(target / "receipt.json", {
        "schema": "vp3d.a5c-cold-reference/v1", "prereg_sha256": prior_hash,
        "start_sha256": M.digest(START), "started_ns": began, "finished_ns": time.time_ns(),
        "frames": frames, "samples": samples, "cold_cache": "fresh directory",
        "worker_sha256": M.digest(Path(prior.__file__)), "scene_sha256": M.digest(scene),
        "argv": argv, "wall_s": seconds, "peak_rss_kib": rss, "scope": scope,
        "native_cuda": native["frame_device_handles"],
        "files": {name: M.digest(target / name) for name in paths},
    }, 0o444)


if __name__ == "__main__":
    capture()
