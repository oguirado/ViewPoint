"""Encode the delivery, isolated negative controls and randomized blind review."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
EVIDENCE = ROOT / "evidence"
INCUMBENT = ROOT / "../incumbent/frozen/takes/run-i58fatf1/render/take.mp4"
TYPEFACE = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC")
BASE = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
CODEC = ["-an", "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
         "-threads", "8", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p",
         "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-movflags", "+faststart", "-video_track_timescale", "24000"]
TRANSFER = "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos,format=yuv420p"


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def run(label, command, commands):
    process = subprocess.run(command, cwd=ROOT, env=ENV, check=False)
    public_command = list(map(str, command))
    if label == "blind-comparison":
        inputs = [index + 1 for index, arg in enumerate(public_command) if arg == "-i"]
        for index, slot in zip(inputs, ("X", "Y")):
            public_command[index] = f"<source for {slot} in KEY_operator.json>"
    commands.append({"label": label, "command": public_command, "rc": process.returncode})
    (EVIDENCE / "encode-commands.json").write_text(json.dumps(commands, indent=2) + "\n")
    if process.returncode:
        raise RuntimeError(f"{label} failed with rc {process.returncode}")


def input_sequence(folder):
    return ["-framerate", "24", "-start_number", "1", "-i", str(folder / "%04d.png")]


def make_sheet(spec, directory):
    shot_width, shot_height, gap = 576, 324, 14
    width = 3 * shot_width + 4 * gap
    sheet = Image.new("RGB", (width, 2 * (shot_height + 34) + 3 * gap), (13, 17, 22))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(TYPEFACE), 16)
    for index, shot in enumerate(spec["shots"]):
        frame = shot["representative"]
        with Image.open(directory / f"{frame:04d}.png") as source:
            still = source.convert("RGB").resize((shot_width, shot_height), Image.Resampling.LANCZOS)
        x = gap + (index % 3) * (shot_width + gap)
        y = gap + (index // 3) * (shot_height + 34 + gap)
        if index >= 3:
            x += (shot_width + gap) // 2
        sheet.paste(still, (x, y))
        draw.text((x, y + shot_height + 9), f'{shot["id"].capitalize()}   ·   {shot["focal_mm"]} mm',
                  fill=(220, 227, 234), font=font)
    sheet.save(ROOT / "contact-sheet.png")


def blind(commands):
    sources = [INCUMBENT, ROOT / "take.mp4"]
    if secrets.randbelow(2):
        sources.reverse()
    filter_parts = []
    for index, label in enumerate(("X", "Y")):
        filter_parts.append(
            f"[{index}:v]setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
            f"drawtext=fontfile={TYPEFACE}:text={label}:fontcolor=white:fontsize=40:"
            f"x=52:y=42:box=1:boxcolor=black@0.50:boxborderw=12[v{index}]")
    filter_parts.append("[v0][v1]concat=n=2:v=1:a=0[blind]")
    run("blind-comparison", BASE + ["-i", str(sources[0]), "-i", str(sources[1]),
        "-filter_complex", ";".join(filter_parts), "-map", "[blind]", "-r", "24",
        *CODEC, "REVIEW_blind.mp4"], commands)
    records = {}
    for label, path in zip(("X", "Y"), sources):
        relative = os.path.relpath(path.absolute(), ROOT)
        records[label] = {"take": "SN-V-CINE" if path == ROOT / "take.mp4" else "run-i58fatf1",
                          "path": relative, "sha256": sha(path)}
    key = ROOT / "KEY_operator.json"
    pending = key.with_suffix(".pending")
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump({"schema": "rp4.sn-v-cine.operator-key/v1", "assignments": records}, handle, indent=2)
        handle.write("\n")
    pending.replace(key)


def finish():
    spec = json.loads((ROOT / "SHOTS.json").read_text())
    commands = []
    directory = RUNTIME / "delivery"
    dark = RUNTIME / "dark"
    controls = EVIDENCE / "controls"
    controls.mkdir(exist_ok=True)
    sequence = controls / "flat-reaction-sequence"
    sequence.mkdir(exist_ok=True)
    first, last = spec["shots"][-1]["frames"]
    for frame in range(1, spec["frame_count"] + 1):
        clean = directory / f"{frame:04d}.png"
        matched = dark / clean.name if first <= frame <= last else clean
        if not clean.is_file() or not matched.is_file():
            raise FileNotFoundError(str(clean if not clean.is_file() else matched))
        target = sequence / clean.name
        if target.exists():
            target.unlink()
        os.link(matched, target)
    run("take", BASE + input_sequence(directory) + ["-vf", TRANSFER, *CODEC, "take.mp4"], commands)
    run("flat-reaction-control", BASE + input_sequence(sequence) + [
        "-vf", TRANSFER, *CODEC, str(controls / "flat-reaction.mp4")], commands)
    shutil.rmtree(sequence)

    # Keep only picture rendered on one camera and fit it to the same delivery clock.
    first, last = spec["shots"][1]["frames"]
    factor = spec["frame_count"] / (last - first + 1)
    filter_ = (f"trim=start_frame={first - 1}:end_frame={last},"
               f"setpts={factor:.12f}*(PTS-STARTPTS),fps=24,tpad=stop_mode=clone:stop_duration=0.2")
    run("single-camera-control", BASE + ["-i", "take.mp4", "-vf", filter_,
        "-frames:v", str(spec["frame_count"]), *CODEC, str(controls / "single-camera.mp4")], commands)
    run("dropped-frame-control", BASE + ["-i", "take.mp4", "-vf",
        r"select=not(eq(n\,116)),setpts=N/(24*TB)", "-r", "24", *CODEC,
        str(controls / "dropped-frame.mp4")], commands)
    make_sheet(spec, directory)
    blind(commands)


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("usage: python3 finish_cine.py")
    finish()
