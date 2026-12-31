"""Shared media commands, picture lock and measurements."""

import hashlib
import json
import re
import subprocess

import numpy as np

from scope import ENV, ROOT


FACE = ROOT.parent / "face"
PICTURE = FACE / "take.mp4"
FPS = 24
RATE = 48000
FRAMES = 288
SPF = RATE // FPS
SAMPLES = FRAMES * SPF
COMMANDS = []


def run(*args):
    argv = list(map(str, args))
    completed = subprocess.run(argv, cwd=ROOT, env=ENV, capture_output=True, check=False)
    COMMANDS.append(dict(argv=argv, rc=completed.returncode))
    if completed.returncode:
        raise RuntimeError(f"{argv[0]} rc {completed.returncode}: {completed.stderr.decode(errors='replace')[-1800:]}")
    return completed


def ffmpeg(*args):
    return run("ffmpeg", "-hide_banner", "-nostdin", "-y", *args)


def streams(path):
    return json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_format",
                          "-show_data_hash", "sha256", "-of", "json", path).stdout)["streams"]


def video_hash(path):
    return ffmpeg("-v", "error", "-i", path, "-map", "0:v:0", "-c:v", "copy",
                  "-f", "streamhash", "-hash", "sha256", "-").stdout.decode().strip().split("=", 1)[1]


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def loudness(path, samples=SAMPLES):
    result = ffmpeg("-nostats", "-i", path, "-map", "0:a:0", "-af",
                    f"atrim=end_sample={samples},loudnorm=I=-16:TP=-1:LRA=11:print_format=json",
                    "-f", "null", "-")
    report = json.loads(re.findall(r"\{[^{}]*\}", result.stderr.decode())[-1])
    return dict(integrated_lufs=float(report["input_i"]), true_peak_dbtp=float(report["input_tp"]),
                loudness_range_lu=float(report["input_lra"]))


def decode(path, samples=SAMPLES):
    trim = ("-af", f"atrim=end_sample={samples}") if samples is not None else ()
    data = ffmpeg("-v", "error", "-i", path, "-map", "0:a:0", *trim,
                  "-c:a", "pcm_f32le", "-f", "f32le", "-").stdout
    return np.frombuffer(data, dtype="<f4").reshape(-1, 2)


def mux(wav, path):
    ffmpeg("-v", "error", "-i", PICTURE, "-i", wav, "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-ar", RATE, "-ac", "2",
           "-movflags", "+faststart", "-map_metadata", "-1", path)
