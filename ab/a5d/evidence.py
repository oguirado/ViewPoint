# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the frozen shot, native CUDA readbacks, and locally retained comparison inputs."""
from pathlib import Path
import sys

from reference import AB, M, R, RUN, REPLAY, SAMPLES, prior

sys.path.insert(0, str(AB / "a5b"))
import ocio

a4 = prior.metrics
A5_RUN = AB / "a5" / "runs" / "reaction"
ARMS = (4, 8, 16)
A5_TIMING_SHA = "8aea6e0d39b0212dd0c22d27ff0928eb7bed9e3e4469b9ebd2e9efdfbb190ec9"
A2_WARM_SHA = "23580fd1851fd0bb3e6287dd1203c4f2a7195b6a9ed7ba604a5e0630db1ba25a"
REPAIRED_SHA = {
    4: "2cd7441e24a4933f261d7e9e1d8d1670648e401e1c3a52e86c75a3f8f9eb550c",
    8: "d9be470ebd762515984653ba5f80e3f615d088fe6b5c355a7cb7a41df0078795",
    16: "be0a7a18cf3fe639042bd62a38dc7e3b491644bcfebb7a2624f8195f79fa5ed6",
}


def pinned(path, digest, code="HOLD_EVIDENCE"):
    M.require(M.digest(path) == digest, code, path.name)
    return M.read(path)


def gpu(passes):
    M.valid_device("prod-gpu", passes)
    device = passes["device"]
    M.require(device["denoiser"] == "OFF"
              and [row["name"] for row in device["devices"] if row["enabled"]] == ["NVIDIA GB10"],
              "HOLD_DEVICE", "raw Cycles must use the GB10 CUDA device")


def references(shot, frames, scene, audio):
    result = []
    for index, roster in enumerate((frames, REPLAY, REPLAY), 1):
        folder = RUN / "reference" / f"{index:02d}" / "cold"
        pin = folder / "receipt.json"
        record = M.read(pin)
        job = folder / "job.json"
        argv = R.launch.studio_retained_shot_argv(Path(prior.__file__), job, "prod-gpu", shot["threads"])
        argv[argv.index("--retained-shot")] = "passes"
        names = {"job.json", "passes.json", "blender.log", "take.mp4", "cycles-gb10-config.h"}
        names.update(f"{frame:04d}.png" for frame in roster)
        M.require(record["schema"] == "vp3d.a5d-reference/v1" and record["samples"] == SAMPLES
                  and record["frames"] == roster and record["shot_sha256"] == prior.SHOT_SHA
                  and record["scene_sha256"] == shot["source"]["scene_sha256"]
                  and record["worker_sha256"] == M.digest(Path(prior.__file__))
                  and record["cold_cache"] == str(folder.parent / "cuda-cache")
                  and record["started_ns"] < record["finished_ns"] <= pin.stat().st_mtime_ns
                  and record["argv"] == argv and "-b" in argv and argv[-3:] ==
                  ["--cycles-device", "CUDA", "--cycles-print-stats"]
                  and record["encode_argv"] == R.encode(shot, roster, folder, audio)
                  and set(record["files"]) == names
                  and all(M.digest(folder / name) == digest for name, digest in record["files"].items())
                  and M.read(job) == {"shot": shot, "scene": str(scene), "frames": roster,
                                      "samples": SAMPLES, "oidn": False},
                  "HOLD_FLOOR", "reference render input, encode, clock or bytes")
        a4.scope_ok(record["scope"])
        a4.scope_ok(record["encode_scope"])
        passes = M.read(folder / "passes.json")
        gpu(passes)
        log = folder / "blender.log"
        native = M.device_log(log, "prod-gpu", passes["device"], roster, SAMPLES)
        M.require("Compiling CUDA kernel" in log.read_text(errors="replace") and native == record["native_cuda"]
                  and passes["samples"] == SAMPLES and passes["persistent"] is True
                  and [(row["frame"], row["camera"]) for row in passes["frames"]] ==
                  [(frame, next(name for first, name in reversed(shot["camera_cuts"]) if first <= frame))
                   for frame in roster],
                  "HOLD_DEVICE", "reference native CUDA, cold kernel, sample or camera readback")
        witness = {"path": str(pin.relative_to(R.REPO)), "receipt_sha256": M.digest(pin), "frames": roster,
                   "scope": record["scope"]["cgroup"], "cache": record["cold_cache"],
                   "movie_sha256": record["files"]["take.mp4"],
                   "kernel_config_sha256": record["files"]["cycles-gb10-config.h"],
                   "recorded_ns": pin.stat().st_mtime_ns}
        result.append((folder, record, witness))
    return result


def cost(pin, receipt):
    return {"receipt": str(pin.relative_to(R.REPO)), "receipt_sha256": M.digest(pin),
            "wall_s_per_footage_s": receipt["timing"]["wall_s_per_decoded_s"]}


def a2_operand(shot, frames):
    phases = {}
    baseline = None
    for name, expected in (("cold", prior.REFERENCE_SHA), ("warm", A2_WARM_SHA)):
        folder = prior.REFERENCE.with_name(name)
        pin = folder / "receipt.json"
        record = pinned(pin, expected)
        M.validate_arm(record, shot, prior.SHOT_SHA, "prod-gpu", frames)
        gpu(record)
        for key in ("render_scope", "encode_scope"):
            a4.scope_ok(record[key])
        M.require(all(M.digest(folder / f) == digest for f, digest in record["files"].items()),
                  "HOLD_PAIR", "A2 retained clip and log digests")
        native = M.device_log(folder / "blender.log", "prod-gpu", record["device"], frames, 48)
        M.require(native == record["native_cuda_log"], "HOLD_DEVICE", "A2 CUDA device readback")
        phases[name] = cost(pin, record)
        if name == "cold":
            baseline = record
    return {"folder": prior.REFERENCE, "record": baseline, "pfms": None, "cost": phases}


def oidn_operand(samples, shot, frames, scene, audio, timings):
    phases = {}
    for name in ("cold", "warm"):
        folder = A5_RUN / f"cuda-{samples}" / name
        pin = folder / "receipt.json"
        timing = timings[str(samples)][name]
        original = pinned(pin, timing["receipt_sha256"])
        prior.verify_trial(folder, original, shot, frames, samples, True, files=False)
        gpu(original["passes"])
        for scope in original["scopes"]:
            a4.scope_ok(scope)
        job = pinned(folder / "job.json", original["files"]["job.json"])
        M.require(job == {"scene": str(scene), "frames": frames, "samples": samples,
                          "oidn": True, "shot": shot}
                  and original["timing"] == timing["timing"], "HOLD_PAIR", "retained pass settings or timing")
        M.require(M.digest(folder / "blender.log") == original["files"]["blender.log"],
                  "HOLD_DEVICE", "retained native log digest")
        native = M.device_log(folder / "blender.log", "prod-gpu", original["passes"]["device"], frames, samples)
        M.require(native["frame_device_handles"] == original["native_cuda"]
                  and all(M.digest(folder / "frames" / f'{row["frame"]:04d}' / "oidn.log") ==
                          row["files"]["oidn.log"] for row in original["post"]["frames"]),
                  "HOLD_DEVICE", "retained native Cycles and OIDN log binding")
        phases[name] = cost(pin, original)
    # The last verified source is the warm arm used by the retained A5B repair.
    for row in original["post"]["frames"]:
        path = folder / "frames" / f'{row["frame"]:04d}' / "filtered.pfm"
        M.require(M.digest(path) == row["files"]["filtered.pfm"], "HOLD_PAIR", "retained filtered PFM")
    displayed = ocio.REPAIR / f"arm-{samples}"
    M.require(M.digest(displayed / "receipt.json") == REPAIRED_SHA[samples],
              "HOLD_PAIR", "retained repaired A5B execution identity")
    record = ocio.verified_display(displayed, folder, shot, frames, original)
    return {"folder": displayed, "record": record, "pfms": folder / "frames", "cost": phases,
            "display_wall_s": record["display_s"], "encode_wall_s": record["encode_s"]}


def candidates(shot, frames, scene, audio):
    timing = pinned(A5_RUN / "timing-diagnostic.json", A5_TIMING_SHA)["arms"]
    arms = {str(samples): oidn_operand(samples, shot, frames, scene, audio, timing) for samples in ARMS}
    arms["48"] = a2_operand(shot, frames)
    return arms
