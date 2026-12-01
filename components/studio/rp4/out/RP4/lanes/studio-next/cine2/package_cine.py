"""Publish matched crops, the shot sheet and the operator-blind picture comparison."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "cine"
RUNTIME = ROOT / ".runtime"
EVIDENCE = ROOT / "evidence"
TYPEFACE = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
BASE = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
CODEC = ["-an", "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
         "-threads", "8", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p",
         "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-movflags", "+faststart", "-video_track_timescale", "24000"]
TRANSFER = "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos,format=yuv420p"
CROPS = (
    ("before-after-gap.png", 251, (225, 727, 1500, 1080)),
    ("before-after-contact.png", 219, (40, 252, 1560, 1064)),
    ("before-after-visor-tips.png", 251, (252, 44, 1460, 756)),
    ("before-after-wall.png", 251, (1580, 788, 1750, 1015)),
)


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def run(label, args, commands):
    command = BASE + list(map(str, args))
    trace = command.copy()
    if label == "blind-comparison":
        inputs = [index + 1 for index, item in enumerate(trace) if item == "-i"]
        for pos, code in zip(inputs, "XY"):
            trace[pos] = f"<source for {code} in KEY_operator.json>"
    proc = subprocess.run(command, cwd=ROOT, env=ENV, capture_output=True, text=True)
    commands.append({"label": label, "command": trace, "rc": proc.returncode})
    (EVIDENCE / "encode-commands.json").write_text(json.dumps(commands, indent=2) + "\n")
    if proc.returncode:
        detail = "" if label == "blind-comparison" else f"\n{proc.stderr}"
        raise RuntimeError(f"{label} failed with rc {proc.returncode}{detail}")


def make_sheet(spec, directory):
    shot_width, shot_height, gap = 576, 324, 14
    width = 3 * shot_width + 4 * gap
    sheet = Image.new("RGB", (width, 2 * (shot_height + 34) + 3 * gap), (13, 17, 22))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(TYPEFACE), 16)
    for index, shot in enumerate(spec["shots"]):
        with Image.open(directory / f'{shot["representative"]:04d}.png') as source:
            still = source.convert("RGB").resize((shot_width, shot_height), Image.Resampling.LANCZOS)
        x = gap + (index % 3) * (shot_width + gap)
        y = gap + (index // 3) * (shot_height + 34 + gap)
        if index >= 3:
            x += (shot_width + gap) // 2
        sheet.paste(still, (x, y))
        draw.text((x, y + shot_height + 9), f'{shot["id"].capitalize()}   ·   {shot["focal_mm"]} mm',
                  fill=(220, 227, 234), font=font)
    sheet.save(ROOT / "contact-sheet.png")


def decode_stills(video, frames, folder, commands):
    folder.mkdir(parents=True, exist_ok=True)
    select = "+".join(f"eq(n\\,{frame - 1})" for frame in frames)
    run(f"stills-{folder.name}", ["-threads", "4", "-i", video,
                                 "-vf", f"select={select}", "-fps_mode", "vfr",
                                 "-threads", "4", folder / "%04d.png"], commands)
    decoded = sorted(folder.glob("[0-9][0-9][0-9][0-9].png"))
    if len(decoded) != len(frames):
        raise RuntimeError(f"Expected {len(frames)} selected frames in {folder.name}")
    return dict(zip(frames, decoded))


def make_crops(before, after):
    font = ImageFont.truetype(str(TYPEFACE), 21)
    for name, frame, box in CROPS:
        images = []
        for selected in (before, after):
            with Image.open(selected[frame]) as source:
                crop = source.convert("RGB").crop(box)
            if name == "before-after-wall.png":
                crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.NEAREST)
            elif crop.width > 1050:
                crop.thumbnail((1050, crop.height), Image.Resampling.LANCZOS)
            images.append(crop)
        gap = 12
        width, height = images[0].size
        panel = Image.new("RGB", (2 * width + 3 * gap, height + 56), (13, 17, 22))
        draw = ImageDraw.Draw(panel)
        for i, label in enumerate(("Before", "After")):
            x = gap + i * (width + gap)
            draw.text((x, 9), f"{label}   ·   Frame {frame}", fill=(220, 227, 234), font=font)
            panel.paste(images[i], (x, 43))
        panel.save(ROOT / name)


def blind(commands):
    sources = [("SN-V-CINE", SOURCE / "take.mp4"), ("SN-V-CINE2", ROOT / "take.mp4")]
    key = ROOT / "KEY_operator.json"
    if key.exists():
        previous = json.loads(key.read_text())["assignments"]
        if previous["X"]["take"] != sources[0][0]:
            sources.reverse()
    elif secrets.randbelow(2):
        sources.reverse()
    filters = [
        f"[{index}:v]setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
        f"drawtext=fontfile={TYPEFACE}:text={code}:fontcolor=white:fontsize=40:"
        f"x=52:y=42:box=1:boxcolor=black@0.55:boxborderw=12[v{index}]"
        for index, code in enumerate("XY")
    ]
    filters.append("[v0][v1]concat=n=2:v=1:a=0[blind]")
    run("blind-comparison", ["-i", sources[0][1], "-i", sources[1][1],
                            "-filter_complex", ";".join(filters), "-map", "[blind]", "-r", "24",
                            *CODEC, "REVIEW_blind.pending.mp4"], commands)
    assignments = {code: {"take": label, "path": os.path.relpath(path, ROOT), "sha256": sha(path)}
                   for code, (label, path) in zip("XY", sources)}
    pending = key.with_suffix(".pending")
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump({"schema": "rp4.sn-v-cine2.operator-key/v1", "assignments": assignments}, stream, indent=2)
        stream.write("\n")
    pending.replace(key)
    (ROOT / "REVIEW_blind.pending.mp4").replace(ROOT / "REVIEW_blind.mp4")


def main():
    spec = json.loads((SOURCE / "SHOTS.json").read_text())
    directory = RUNTIME / "delivery"
    commands = []
    if not all((directory / f"{frame:04d}.png").is_file() for frame in range(1, spec["frame_count"] + 1)):
        raise FileNotFoundError("Full delivery sequence is required")
    run("take", ["-framerate", "24", "-start_number", "1", "-i", directory / "%04d.png",
                 "-vf", TRANSFER, *CODEC, "take.pending.mp4"], commands)
    (ROOT / "take.pending.mp4").replace(ROOT / "take.mp4")
    requested = sorted({frame for _, frame, _ in CROPS} | {shot["representative"] for shot in spec["shots"]})
    before = decode_stills(SOURCE / "take.mp4", requested, RUNTIME / "crop-before", commands)
    after = decode_stills(ROOT / "take.mp4", requested, RUNTIME / "crop-after", commands)
    contact_frames = {shot["representative"]: after[shot["representative"]] for shot in spec["shots"]}
    sheet_frames = RUNTIME / "sheet"
    sheet_frames.mkdir(exist_ok=True)
    for frame, path in contact_frames.items():
        target = sheet_frames / f"{frame:04d}.png"
        if target.exists():
            target.unlink()
        os.link(path, target)
    make_sheet(spec, sheet_frames)
    make_crops(before, after)
    blind(commands)


if __name__ == "__main__":
    main()
