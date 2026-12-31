"""Assemble a contact sheet from the untouched U11 delivery for the hold record."""
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

from gate import EVIDENCE, ROOT, SOURCE, VISIBILITY, observation, read, sha, write

SHEET = EVIDENCE / "contact-sheet.png"
COMMAND = EVIDENCE / "contact-sheet-command.json"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def ready():
    try:
        record = read(COMMAND)
        return (record["rc"] == 0 and record["source_sha256"] == sha(SOURCE)
                and record["visibility_sha256"] == sha(VISIBILITY)
                and record["diagnostic_sha256"] == sha(Path(__file__))
                and record["image_sha256"] == sha(SHEET))
    except (OSError, KeyError, ValueError):
        return False


def main():
    report, rows = observation()
    events = report["events"]
    cut, reaction = events["ignition_shot"], events["reaction_shot"]
    frames = (events["ignition"] - 1, events["ignition"], cut, reaction - 1,
              reaction, report["frames_inclusive"][1])
    width, height = 640, 360
    cell_height = height + 40
    selection = "+".join(f"eq(n\\,{frame-1})" for frame in frames)
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-threads", "2",
            "-i", str(SOURCE), "-map", "0:v:0", "-an", "-filter_threads", "2",
            "-vf", f"select={selection},scale={width}:{height}:flags=lanczos",
            "-fps_mode", "vfr", "-threads:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    record = {"command": args, "rc": result.returncode, "frames": frames, "source_sha256": sha(SOURCE)}
    if result.returncode or len(result.stdout) != len(frames) * width * height * 3:
        raise ValueError(f"U11 contact sheet decode failed: {result.stderr.decode(errors='replace')}")
    sheet = Image.new("RGB", (width * 3, cell_height * 2 + 56), (19, 21, 25))
    draw = ImageDraw.Draw(sheet)
    title = ImageFont.truetype(str(FONT), 28)
    label = ImageFont.truetype(str(FONT), 17)
    draw.text((18, 12), "SN-VIEW-U12 visibility hold | incumbent U11 frames", font=title, fill="#ffffff")
    captions = ("Contact before ignition", "Contact on ignition", "Ignition opens on the face",
                "Ignition ends on the face", "Reaction exposes only the curved rim", "Reaction ends")
    size = width * height * 3
    for i, (frame, caption) in enumerate(zip(frames, captions, strict=True)):
        x, y = (i % 3) * width, (i // 3) * cell_height + 56
        image = Image.frombytes("RGB", (width, height), result.stdout[i * size:(i + 1) * size])
        sheet.paste(image, (x, y))
        bounds = rows[frame]["visible_bounds_px"]
        box = tuple(round(v / 3) + (y if j % 2 else x) for j, v in enumerate(bounds))
        draw.rectangle(box, outline="#ffcc58", width=2)
        draw.text((x + 12, y + height + 9), f"{frame}  {caption}", font=label, fill="#ffffff")
    pending = EVIDENCE / "contact-sheet.pending.png"
    sheet.save(pending)
    pending.replace(SHEET)
    record.update(visibility_sha256=sha(VISIBILITY), diagnostic_sha256=sha(Path(__file__)),
                  image_sha256=sha(SHEET))
    write(COMMAND, record)


if __name__ == "__main__":
    if sys.argv[1:] == ["--ready"]:
        sys.exit(0 if ready() else 1)
    main()
