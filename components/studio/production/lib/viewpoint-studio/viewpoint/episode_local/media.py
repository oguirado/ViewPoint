# SPDX-License-Identifier: AGPL-3.0-only
"""Encode and decode retained-shot delivery in the admitted media scope."""
import hashlib
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import common as C

FFMPEG = ["/usr/bin/ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror"]


def capture(argv, *, check=True, env=None):
    return subprocess.run(argv, capture_output=True, check=check, timeout=600, env=env)


def video_encoder(profile, preset, crf, pixels=(1920, 1080), fps=24, *, env=None):
    software = ["libx264", "-preset", preset, "-crf", str(crf)]
    if profile == "prod-gpu":
        listing = capture(FFMPEG + ["-encoders"], check=False, env=env)
        if listing.returncode != 0:
            return software, {"encoder": "libx264", "listed": False, "listing_rc": listing.returncode,
                              "fallback_reason": "FFmpeg encoder listing failed"}
        listed = listing.stdout.decode()
        if re.search(r"^\s*V\S*\s+h264_nvenc\s", listed, re.MULTILINE):
            width, height = pixels
            options = ["h264_nvenc", "-preset", "p4", "-rc", "constqp", "-qp", str(crf)]
            probe_argv = FFMPEG + ["-f", "lavfi", "-i", f"color=s={width}x{height}:r={fps}", "-frames:v", "1",
                                   "-c:v", *options, "-pix_fmt", "yuv420p", "-f", "null", "-"]
            probe = capture(probe_argv, check=False, env=env)
            if probe.returncode == 0:
                return options, {
                    "encoder": "h264_nvenc", "listed": True, "probe_rc": 0, "probe_argv": probe_argv}
            return software, {
                "encoder": "libx264", "listed": True, "probe_rc": probe.returncode, "probe_argv": probe_argv,
                "fallback_reason": probe.stderr.decode(errors="replace").strip() or "NVENC probe failed"}
        return software, {"encoder": "libx264", "listed": False,
                          "fallback_reason": "NVENC unavailable in FFmpeg encoder list"}
    return software, {"encoder": "libx264"}


def encode_retained(job):
    work = Path(job["output"])
    shot, frames, phase = job["shot"], job["frames"], work / "frames"
    fps, codec = shot["fps"], shot["codec"]
    start, duration = (frames[0] - 1) / fps, len(frames) / fps
    encoder, evidence = video_encoder(job["profile"], codec["preset"], codec["crf"], shot["resolution"], fps)
    movie = work / "take.mp4"
    argv = FFMPEG + ["-framerate", str(fps), "-start_number", str(frames[0]), "-threads", "2",
                     "-i", str(phase / "%04d.png"), "-ss", f"{start:.10f}", "-i", job["audio"],
                     "-map", "0:v:0", "-map", "1:a:0", "-t", f"{duration:.10f}",
                     "-map_metadata", "-1", "-map_chapters", "-1", "-bitexact",
                     "-metadata", "encoder=", "-metadata:s:v:0", "encoder=",
                     "-filter_threads", "2", "-vf",
                     f'scale=out_color_matrix={codec["color"]}:out_range={codec["range"]},format={codec["pix_fmt"]}',
                     "-c:v", encoder[0], "-threads:v", "4", *encoder[1:],
                     "-colorspace", codec["color"], "-color_primaries", codec["color"], "-color_trc", codec["color"],
                     "-color_range", codec["range"], "-movflags", "+faststart",
                     "-c:a", codec["audio"], "-b:a", codec["audio_bitrate"], "-ar", str(codec["sample_rate"]),
                     str(movie)]
    capture(argv)
    C.write(work / "encode.json", evidence | {"argv": argv, "movie_sha256": C.sha_file(movie)})


def decode_retained(job):
    work = Path(job["output"])
    shot, frames, movie = job["shot"], job["frames"], work / "take.mp4"
    fps, codec = shot["fps"], shot["codec"]
    C.require(C.sha_file(movie) == C.load(work / "encode.json")["movie_sha256"], "HOLD_REOPEN", "movie changed")
    probe = C.decode(capture(["/usr/bin/ffprobe", "-v", "error", "-show_streams", "-show_frames", "-of", "json",
                              str(movie)]).stdout)
    video, audio = probe["streams"]
    C.require(video["codec_type"] == "video" and audio["codec_type"] == "audio"
              and [video["width"], video["height"]] == shot["resolution"]
              and video["avg_frame_rate"] == f"{fps}/1" and video["codec_name"] == codec["decoded_video"]
              and video["pix_fmt"] == codec["pix_fmt"] and audio["codec_name"] == codec["audio"]
              and int(audio["sample_rate"]) == codec["sample_rate"]
              and all(video.get(field) == codec["color"] for field in ("color_space", "color_transfer", "color_primaries"))
              and video["color_range"] == codec["range"], "HOLD_REOPEN", "delivery stream format")
    pts = [int(row["best_effort_timestamp"]) for row in probe["frames"] if row["media_type"] == "video"]
    num, den = map(int, video["time_base"].split("/"))
    C.require(len(pts) == len(frames) and all(pts_i * num * fps == i * den for i, pts_i in enumerate(pts)),
              "HOLD_REOPEN", "delivery frame cadence")
    size = 3 * math.prod(shot["resolution"])
    with tempfile.TemporaryDirectory(prefix=".decode-", dir=Path(job.get("decode_output", work))) as folder:
        raw = Path(folder) / "picture.rgb"
        capture(FFMPEG + ["-i", str(movie), "-map", "0:v:0", "-fps_mode", "passthrough",
                          "-threads:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw)])
        C.require(raw.stat().st_size == len(frames) * size, "HOLD_REOPEN", "incomplete movie decode")
        with raw.open("rb") as stream:
            digests = [hashlib.sha256(stream.read(size)).hexdigest() for _ in frames]
    waveform = capture(FFMPEG + ["-i", str(movie), "-map", "0:a:0", "-c:a", "pcm_s16le",
                                 "-f", "hash", "-hash", "sha256", "-"]).stdout.decode().strip()
    C.require(re.fullmatch(r"SHA256=[0-9a-f]{64}", waveform), "HOLD_REOPEN", "incomplete audio decode")
    C.write(Path(job.get("decode_output", work)) / "decode.json", {"frame_digests": digests, "pts": pts, "time_base": [num, den],
                                 "audio_sha256": waveform.split("=")[1]})


def encode_conform(job):
    argv = job["argv"]
    before, after = argv.index("-c:v") + 1, argv.index("-pix_fmt")
    encoder, evidence = video_encoder("prod-gpu", "medium", 16, job["pixels"], job["fps"])
    capture([*argv[:before], *encoder, *argv[after:]])
    C.write(Path(job["output"]) / "encoder.json", evidence)


if __name__ == "__main__":
    mode, path = sys.argv[1:]
    try:
        {"encode": encode_retained, "decode": decode_retained, "conform": encode_conform}[mode](C.load(path))
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.stderr.decode(errors="replace"))
