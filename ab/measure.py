# SPDX-License-Identifier: AGPL-3.0-only
"""Decode and verify the retained-shot A/B, then seal its neutral media pair."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory


class Hold(RuntimeError):
    def __init__(self, code, detail, **observed):
        super().__init__(detail)
        self.code = code
        self.observed = observed


def require(condition, code, detail):
    if not condition:
        raise Hold(code, detail)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")


MEDIA = ["/usr/bin/ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror"]
ITERATIONS = ("cold", "warm")
PROFILES = ("gate-det", "prod-gpu")
CUDA_NATIVE = re.compile(r"(?:device/cuda/[^: ]+\.cpp|cuda/[^: ]+\.cpp|Found precompiled CUDA kernel)", re.I)
CUDA_FAILURE = re.compile(r"fall(?:ing)? back to CPU|no Cycles device|failed to (?:create CUDA|load CUDA)|CUDA error", re.I)
CUDA_OCCUPANCY = re.compile(r"path_trace\.cpp:\d+\].*?occupancy:\s*(\d+(?:\.\d+)?)")


def device_log(path, profile, reported, frames, samples):
    log = path.read_text(errors="replace")
    witnesses = [json.loads(line.removeprefix("VP_DEVICE ")) for line in log.splitlines()
                 if line.startswith("VP_DEVICE ")]
    gate = "HOLD_DEVICE" if profile == "prod-gpu" else "HOLD_GATE_DET_DRIFT"
    require(witnesses == [reported] and log.count("VP_FRAME_END ") == len(frames), gate,
            "render log does not match device and frame readback")
    if profile == "prod-gpu":
        # Cycles can initialize CPU helper kernels during GPU renders. Use the
        # active path tracer's occupancy, samples, handles and device selection.
        native = [line for line in log.splitlines() if CUDA_NATIVE.search(line) or CUDA_OCCUPANCY.search(line)]
        rendered = re.findall(r"^VP_FRAME_BEGIN \S+ (\d+)\n(.*?)^VP_FRAME_END \S+ \1$",
                              log, re.MULTILINE | re.DOTALL)
        handles = [json.loads(line.removeprefix("VP_CUDA_FRAME ")) for line in log.splitlines()
                   if line.startswith("VP_CUDA_FRAME ")]
        require([entry["frame"] for entry in handles] == frames
                and all("/dev/nvidiactl" in entry["nodes"]
                         and "/dev/nvidia-uvm" in entry["nodes"]
                        and any(re.fullmatch(r"/dev/nvidia\d+", node) for node in entry["nodes"])
                        for entry in handles)
                 and [int(frame) for frame, _ in rendered] == frames
                 and all(re.search(rf"Fra:{frame}\b[^\n]*\| Sample {samples}/{samples}\b", segment)
                         and any(float(value) > 0 for value in CUDA_OCCUPANCY.findall(segment))
                         for frame, segment in rendered)
                 and not CUDA_FAILURE.search(log),
                 "HOLD_DEVICE", "CUDA runtime evidence missing")
        return {"native_lines": native, "frame_device_handles": handles}
    return {}


def denoise_timing(log_path, declared, frames):
    if declared == "OFF":
        return 0.0
    seconds = []
    frame = None
    began = None
    completed = set()
    pattern = re.compile(r"Time:\s*(\d+):(\d+\.\d+)")
    for line in log_path.read_text(errors="replace").splitlines():
        if line.startswith("VP_FRAME_BEGIN "):
            frame = int(line.rsplit(" ", 1)[1])
            began = None
        elif line.startswith("VP_FRAME_END "):
            frame = None
        if frame is None:
            continue
        match = pattern.search(line)
        if not match:
            continue
        blender_frame = re.match(r"Fra:(\d+)\b", line)
        if blender_frame and int(blender_frame[1]) != frame:
            continue
        clock = int(match[1]) * 60 + float(match[2])
        denoising = line.rsplit("|", 1)[-1].strip().lower().startswith("denoising")
        if denoising and began is None:
            began = clock
        elif began is not None and not denoising and clock >= began:
            seconds.append(clock - began)
            completed.add(frame)
            began = None
    require(completed == set(frames), "HOLD_DEVICE", "enabled denoiser lacks completed frame timing")
    return sum(seconds)


def valid_device(profile, receipt):
    device = receipt["device"]
    if profile == "prod-gpu":
        active = [row for row in device.get("devices", []) if row["enabled"]]
        oidn_available = device.get("oidn_available")
        require(receipt["engine"] == "CYCLES" and device["compute_device"] == "GPU"
                and device["backend"] == "CUDA" and len(active) == 1 and active[0]["type"] == "CUDA"
                and type(oidn_available) is bool
                and device["denoiser"] == ("OPENIMAGEDENOISE" if oidn_available else "OFF"),
                "HOLD_DEVICE", "CUDA and OIDN selection")
    else:
        require(receipt["engine"] == "BLENDER_EEVEE" and device["compute_device"] == "CPU"
                and device["backend"] == "llvmpipe" and "llvmpipe" in device.get("renderer", "").lower()
                and device.get("software_gl") is True and device.get("omp_num_threads") == "1"
                and device["denoiser"] == "OFF", "HOLD_GATE_DET_DRIFT", "CPU reference settings")


def validate_arm(receipt, shot, shot_sha, profile, frames):
    settings = shot["reference" if profile == "gate-det" else "candidate"]
    require(receipt["shot_sha256"] == shot_sha and receipt["profile"] == profile
            and receipt["scene_sha256"] == shot["source"]["scene_sha256"]
            and receipt["scene_name"] == shot["scene_name"] and receipt["actions"] == shot["actions"]
            and receipt["resolution"] == shot["resolution"] and receipt["fps"] == shot["fps"],
            "HOLD_PAIR", "frozen shot binding")
    require(receipt["display"] == shot["display"], "HOLD_COLOR", "display transform")
    valid_device(profile, receipt)
    if profile == "prod-gpu":
        require(receipt["argv"][-3:] == ["--cycles-device", "CUDA", "--cycles-print-stats"],
                "HOLD_DEVICE", "CUDA-only invocation")
    cameras = [next(name for first, name in reversed(shot["camera_cuts"]) if first <= frame) for frame in frames]
    require(receipt["engine"] == settings["engine"] and receipt["samples"] == settings["samples"]
            and [row["frame"] for row in receipt["frames"]] == frames
            and [row["camera"] for row in receipt["frames"]] == cameras
            and receipt["decoded"]["count"] == len(frames)
            and receipt["decoded"]["frames"] == len(receipt["frame_digests"]) == len(frames),
            "HOLD_PAIR", "render settings, camera roster or decoded frame count")
    timing = receipt["timing"]
    keys = ("load_s", "render_s", "denoise_s", "writes_s", "encode_s", "wall_s",
            "decoded_seconds", "wall_s_per_decoded_s", "peak_rss_kib")
    require(all(type(timing.get(key)) in (int, float) and math.isfinite(timing[key]) and timing[key] >= 0
                for key in keys) and all(timing[key] > 0 for key in keys if key != "denoise_s")
            and math.isclose(timing["decoded_seconds"], len(frames) / shot["fps"])
            and math.isclose(timing["wall_s_per_decoded_s"], timing["wall_s"] / timing["decoded_seconds"]),
            "HOLD_TIMING", "incomplete or inconsistent timing")


def decode(path, run, shot, frames, capture, keep_pixels=False):
    """Read the entire clip and retain pixel bytes only while comparing the two arms."""
    size = 3 * math.prod(shot["resolution"])
    codec = shot["codec"]
    ffprobe = ["/usr/bin/ffprobe", "-v", "error", "-show_streams", "-show_frames", "-show_format",
               "-of", "json", str(path)]
    probe = json.loads(capture(ffprobe, run, [path.parent]))
    video = [row for row in probe["streams"] if row["codec_type"] == "video"]
    audio = [row for row in probe["streams"] if row["codec_type"] == "audio"]
    require(len(probe["streams"]) == 2 and len(video) == len(audio) == 1, "HOLD_PAIR", "stream roster")
    require(probe["format"].get("tags", {}).keys() <= {"major_brand", "minor_version", "compatible_brands"},
            "HOLD_PAIR", "delivery container metadata is not scrubbed")
    for row, handler in ((video[0], "VideoHandler"), (audio[0], "SoundHandler")):
        allowed = {"language": "und", "handler_name": handler, "vendor_id": "[0][0][0][0]"}
        if row["codec_type"] == "video":
            # MP4 exposes the fixed compressor name as an encoder tag.
            allowed["encoder"] = 'Lavc ' + codec["video"]
        require(all(allowed.get(key) == value for key, value in row.get("tags", {}).items()),
                "HOLD_PAIR", "delivery stream metadata is not scrubbed")
    stream = video[0]
    require([stream["width"], stream["height"]] == shot["resolution"]
            and stream["avg_frame_rate"] == f'{shot["fps"]}/1'
            and stream["codec_name"] == codec["decoded_video"] and stream["pix_fmt"] == codec["pix_fmt"]
            and audio[0]["codec_name"] == codec["audio"] and int(audio[0]["sample_rate"]) == codec["sample_rate"],
            "HOLD_PAIR", "decoded format or cadence")
    require(all(stream.get(field) == codec["color"] for field in ("color_space", "color_transfer", "color_primaries"))
            and stream.get("color_range") == codec["range"], "HOLD_COLOR", "decoded color tags")
    timestamps = [int(row["best_effort_timestamp"]) for row in probe["frames"] if row["media_type"] == "video"]
    base_num, base_den = map(int, stream["time_base"].split("/"))
    require(len(timestamps) == len(frames)
            and all(pts * base_num * shot["fps"] == index * base_den for index, pts in enumerate(timestamps)),
            "HOLD_PAIR", "missing, shifted or reordered decoded frame")
    raw = run / f".decode-{secrets.token_hex(8)}.rgb"
    try:
        capture(MEDIA + ["-i", str(path), "-map", "0:v:0", "-fps_mode", "passthrough",
                         "-threads:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw)], run, [path.parent])
        require(raw.stat().st_size == len(frames) * size, "HOLD_PAIR", "complete RGB decode")
        result = []
        with raw.open("rb") as stream:
            for _ in frames:
                result.append(hashlib.sha256(stream.read(size)).hexdigest())
        audio_sha = capture(MEDIA + ["-i", str(path), "-map", "0:a:0", "-c:a", "pcm_s16le",
                                     "-f", "hash", "-hash", "sha256", "-"], run, [path.parent]).decode().strip()
        require(bool(re.fullmatch(r"SHA256=[0-9a-f]{64}", audio_sha)), "HOLD_PAIR", "audio decode")
        evidence = {"count": len(timestamps), "frames": len(result), "pts": timestamps,
                    "time_base": [base_num, base_den], "audio_sha256": audio_sha.split("=")[1]}
    except BaseException:
        raw.unlink(missing_ok=True)
        raise
    if not keep_pixels:
        raw.unlink()
    return evidence, result, raw


def verify_run(run, shot, shot_sha, frames, toolchain, iterations=ITERATIONS):
    for iteration in iterations:
        for profile in PROFILES:
            folder = run / profile / iteration
            hold_path = folder / "hold.json"
            if hold_path.is_file() and not (folder / "receipt.json").is_file():
                hold = read(hold_path)
                require(hold["shot_sha256"] == shot_sha and hold["profile"] == profile,
                        "HOLD_PAIR", "recorded hold binding")
                raise Hold(hold["status"], f"{profile} {iteration}: {hold['detail']}")
    phases = {}
    scopes = set()
    for iteration in iterations:
        rows = {}
        for profile in PROFILES:
            folder = run / profile / iteration
            require((folder / "receipt.json").is_file(), "HOLD_PAIR", f"missing {profile} {iteration} receipt")
            receipt = read(folder / "receipt.json")
            observed = (receipt["code_sha256"], receipt["binary_sha256"])
            require(observed == toolchain, "HOLD_PAIR", "receipt does not bind the current toolchain")
            validate_arm(receipt, shot, shot_sha, profile, frames)
            require(receipt["iteration"] == iteration, "HOLD_PAIR", "iteration binding")
            rows[profile] = receipt
        require(rows["gate-det"]["decoded"] == rows["prod-gpu"]["decoded"], "HOLD_PAIR", "audio or timing mismatch")
        for profile, receipt in rows.items():
            folder = run / profile / iteration
            for label in ("render_scope", "encode_scope"):
                scope = receipt[label]
                limits = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
                require(scope["cgroup"].endswith(".scope") and scope["cgroup"] not in scopes
                        and scope["limits_bytes"] == limits and scope["cpus"] == list(range(16))
                        and scope["mem_available_bytes"] >= 20 << 30
                        and 0 < scope["peak_cgroup_bytes"] < limits["memory.max"]
                        and all(scope["memory_events_before"][event] == scope["memory_events_after"][event]
                                for event in ("max", "oom", "oom_kill")),
                        "HOLD_SCOPE_SETUP", "missing independent media scope witness")
                scopes.add(scope["cgroup"])
            if profile == "prod-gpu":
                preflight = receipt["render_scope"]["cuda_preflight"]
                require(0 < preflight["free_bytes"] <= preflight["total_bytes"]
                        and {"/dev/nvidia-uvm", "/dev/nvidia-uvm-tools"} <= set(preflight["nodes"]),
                        "HOLD_DEVICE", "CUDA preflight readback")
            for name in ("blender.log", "take.mp4"):
                require(digest(folder / name) == receipt["files"][name], "HOLD_PAIR", name)
            if "cycles_cuda_config" in receipt:
                require(digest(folder / "cycles-gb10-config.h") == receipt["cycles_cuda_config"]["overlay_sha256"],
                        "HOLD_DEVICE", "GB10 kernel configuration changed")
            require(device_log(folder / "blender.log", profile, receipt["device"], frames, receipt["samples"])
                    == receipt["native_cuda_log"], "HOLD_DEVICE", "render evidence changed")
        phases[iteration] = rows
    return phases


def compare(run, shot, frames, phases, capture):
    import numpy as np

    size = 3 * math.prod(shot["resolution"])
    evidence = {}
    for iteration, receipts in phases.items():
        with TemporaryDirectory(prefix=".compare-", dir=run) as temporary:
            folder = Path(temporary)
            decoded = []
            for profile in PROFILES:
                fields, hashes, raw = decode(run / profile / iteration / "take.mp4", folder, shot, frames,
                                            capture, keep_pixels=True)
                require(fields == receipts[profile]["decoded"] and hashes == receipts[profile]["frame_digests"],
                        "HOLD_PAIR", "reopened media differs")
                decoded.append(raw)
            rows = []
            previous = [None, None]
            with decoded[0].open("rb") as cpu, decoded[1].open("rb") as gpu:
                for index, frame in enumerate(frames):
                    a, b = [np.frombuffer(src.read(size), dtype=np.uint8).astype(np.int16) for src in (cpu, gpu)]
                    delta = np.abs(a - b).reshape(-1, 3)
                    motion = [] if index == 0 else [current - prior for current, prior in
                                                     zip((a, b), previous, strict=True)]
                    transition = [float(np.abs(arm).mean()) for arm in motion] if motion else [None, None]
                    previous = [a, b]
                    rows.append({"frame": frame, "source_timecode": timecode(frame - 1, shot["fps"]),
                                 "clip_timecode": timecode(index, shot["fps"]),
                                 "changed_pixels": int(np.count_nonzero(delta.any(axis=1))),
                                 "mean_absolute_rgb8": float(delta.mean()), "max_absolute_rgb8": int(delta.max()),
                                 "temporal_mae_rgb8": dict(zip(PROFILES, transition, strict=True)),
                                 "temporal_mae_delta_rgb8": None if index == 0 else transition[1] - transition[0],
                                 "temporal_difference_rgb8": float(np.abs(motion[1] - motion[0]).mean())
                                 if motion else None})
            evidence[iteration] = rows
    return evidence


def timecode(index, fps):
    seconds, frame = divmod(index, fps)
    minutes, second = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}:{second:02}:{frame:02}"


def analysis_record(run, shot_sha, phases, differences):
    return {"shot_sha256": shot_sha,
            "receipt_sha256": {iteration: {profile: digest(run / profile / iteration / "receipt.json")
                                           for profile in PROFILES} for iteration in phases},
            "frames": differences}


def verify_package(run, shot, shot_sha, frames, phases, differences, capture):
    target = run / "blind"
    analysis = run / "pixel-differences.json"
    prep = target / "offline-preparation.json"
    key = target / "labels.json"
    require(all(path.is_file() and not path.is_symlink() for path in (analysis, prep, key)),
            "HOLD_PAIR", "missing analysis or blind binding")
    require(read(analysis) == analysis_record(run, shot_sha, phases, differences),
            "HOLD_PAIR", "pixel and temporal analysis differs from decoded media")
    key_stat = key.lstat()
    require(stat.S_IMODE(key_stat.st_mode) == 0o600, "HOLD_PAIR", "blind label key mode")
    public = read(prep)
    labels = read(key)
    names = ("clip-a.mp4", "clip-b.mp4")
    require(public["schema"] == "vp3d.ab-offline-preparation/v1" and public["shot_sha256"] == shot_sha
            and public["camera"] == shot["camera_cuts"][-1][1] and public["frames"] == shot["excerpt_frames"]
            and public["fps"] == shot["fps"] and public["crop"] == [0, 0, *shot["resolution"]]
            and public["analysis_sha256"] == digest(analysis)
            and public["rea_visible_difference"] == public["operator_preference"] == "AUSENTE"
            and [row["file"] for row in public["media"]] == list(names)
            and labels["binding_sha256"] == digest(prep)
            and set(labels["labels"]) == set(names) and set(labels["labels"].values()) == set(PROFILES),
            "HOLD_PAIR", "blind preparation binding")
    for row in public["media"]:
        name = row["file"]
        clip = target / name
        receipt = phases["cold"][labels["labels"][name]]
        require(clip.is_file() and not clip.is_symlink()
                and digest(clip) == row["sha256"] == receipt["files"]["take.mp4"],
                "HOLD_PAIR", "blind media binding")
        decoded, hashes, _ = decode(clip, run, shot, frames, capture)
        require(decoded == receipt["decoded"] and hashes == receipt["frame_digests"],
                "HOLD_PAIR", "blind media decode")


def package(run, shot, shot_sha, phases, differences):
    target = run / "blind"
    analysis = run / "pixel-differences.json"
    if target.exists():
        return
    with TemporaryDirectory(prefix=".blind-", dir=run) as temporary:
        staging = Path(temporary) / "blind"
        staging.mkdir(mode=0o700)
        order = list(PROFILES)
        secrets.SystemRandom().shuffle(order)
        media, labels = [], {}
        for name, profile in zip(("clip-a.mp4", "clip-b.mp4"), order, strict=True):
            shutil.copyfile(run / profile / "cold/take.mp4", staging / name)
            value = digest(staging / name)
            require(value == phases["cold"][profile]["files"]["take.mp4"], "HOLD_PAIR", "blind media copy")
            media.append({"file": name, "sha256": value})
            labels[name] = profile
        # Keep labeled evidence outside the blind directory.
        write(analysis, analysis_record(run, shot_sha, phases, differences))
        public = {"schema": "vp3d.ab-offline-preparation/v1", "shot_sha256": shot_sha,
                  "camera": shot["camera_cuts"][-1][1], "frames": shot["excerpt_frames"],
                  "fps": shot["fps"], "crop": [0, 0, *shot["resolution"]],
                  "media": media, "analysis_sha256": digest(analysis),
                  "rea_visible_difference": "AUSENTE", "operator_preference": "AUSENTE"}
        write(staging / "offline-preparation.json", public)
        fd = os.open(staging / "labels.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump({"binding_sha256": digest(staging / "offline-preparation.json"), "labels": labels}, stream)
        staging.rename(target)
