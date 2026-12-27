"""Decode the pinned U11 crop for the preflight evidence sheet."""
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from gate import EVIDENCE, PROBE, ROOT, SOURCE, observation, read, require, sha, write

SHEET = ROOT / "contact-sheet.png"
COMMAND = EVIDENCE / "contact-sheet-command.json"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def ready():
    try:
        record = read(COMMAND)
        return (record["rc"] == 0 and record["source_sha256"] == sha(SOURCE)
                and record["probe_sha256"] == sha(PROBE)
                and record["script_sha256"] == sha(Path(__file__))
                and record["image_sha256"] == sha(SHEET))
    except (OSError, KeyError, ValueError):
        return False


def main():
    report, rows = observation()
    contact, _ = report["markers"][-3]
    reaction, _ = report["markers"][-1]
    first, last = report["closing_hold"]
    frames = (contact, reaction - 1, reaction, first, (first + last)//2, last)
    captions = ("Original press approach", "Original hand release", "Reaction cut",
                "Closing hold starts", "Closing hold midpoint", "Closing hold ends")
    width, height = 640, 360
    cell_height = height + 40
    selection = "+".join(f"eq(n\\,{frame-1})" for frame in frames)
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-threads", "2",
            "-i", str(SOURCE), "-map", "0:v:0", "-an", "-filter_threads", "2",
            "-vf", f"select={selection},scale={width}:{height}:flags=lanczos",
            "-fps_mode", "vfr", "-threads:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    require(result.returncode == 0 and len(result.stdout) == len(frames) * width * height * 3,
            f"U11 contact sheet decode failed: {result.stderr.decode(errors='replace')}")
    sheet = Image.new("RGB", (width * 3, cell_height * 2 + 54), (19, 21, 25))
    draw = ImageDraw.Draw(sheet)
    title = ImageFont.truetype(str(FONT), 26)
    label = ImageFont.truetype(str(FONT), 17)
    draw.text((16, 11), "SN-VIEW-U13 preflight | U11 frames | PLAY cap center marked",
              font=title, fill="#ffffff")
    size = width * height * 3
    for i, (frame, caption) in enumerate(zip(frames, captions, strict=True)):
        x, y = (i % 3) * width, (i // 3) * cell_height + 54
        image = Image.frombytes("RGB", (width, height), result.stdout[i * size:(i + 1) * size])
        sheet.paste(image, (x, y))
        projection = rows[frame]["cap_center"]
        if projection["status"] == "in_frame":
            px, py = projection["pixel"]
            cx, cy = x + round(px / 3), y + round(py / 3)
            draw.ellipse((cx-8, cy-8, cx+8, cy+8), outline="#ffcc58", width=2)
        draw.text((x + 12, y + height + 8), f"{frame}  {caption}", font=label, fill="#ffffff")
    pending = ROOT / ".runtime" / "contact-sheet.pending.png"
    sheet.save(pending)
    pending.replace(SHEET)
    write(COMMAND, {"command": args, "rc": result.returncode, "frames": frames,
                    "source_sha256": sha(SOURCE), "probe_sha256": sha(PROBE),
                    "script_sha256": sha(Path(__file__)), "image_sha256": sha(SHEET)})


if __name__ == "__main__":
    if sys.argv[1:] == ["--ready"]:
        sys.exit(0 if ready() else 1)
    main()
