"""Layout and encode the synchronized view study from pinned source frames."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
U1 = ROOT.parent / "view-u1"
EVIDENCE = ROOT / "evidence"
STUDY = EVIDENCE / "study"
FIRST, LAST = 140, 200
FPS = 24
SIZE = (1920, 1080)
PANEL_SIZE = (608, 576)
PANEL_X = (32, 656, 1280)
PANEL_Y = 230
HERO_CROP = (330, 0, 1470, 1080)
RETICLE = (117, 255, 231)
FONT = Path("/usr/share/fonts/truetype/dejavu")
PHASES = ((140, "Before the glance"), (145, "Eyes lead"), (150, "Head follows"),
          (156, "Torso follows"), (166, "PLAY acquired"), (174, "PLAY hold"),
          (194, "Gaze releases"))
SOURCE_AUDIO_RATE = 48000
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def sources():
    return {row["frame"]: row for row in map(json.loads, (U1 / "evidence/render-frames.jsonl").open())}


def hero_path(frame, receipts):
    relative = f".runtime/beauty/{frame:04d}.png"
    path = U1 / relative
    if sha(path) != receipts[frame]["files"][relative]:
        raise ValueError(f"U1 hero frame digest mismatch: {frame}")
    return path


def reticle_xy(row):
    w = row["views"]["U2 | Right eye POV"]["raster"]["width"]
    h = row["views"]["U2 | Right eye POV"]["raster"]["height"]
    x, y = row["gaze"]["reticle_px"]
    return round(PANEL_X[1] + x * PANEL_SIZE[0] / w), round(PANEL_Y + y * PANEL_SIZE[1] / h)


class Layout:
    def __init__(self):
        self.background = Image.new("RGB", SIZE, "#0b1419")
        self.mask = Image.new("L", PANEL_SIZE)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, PANEL_SIZE[0] - 1, PANEL_SIZE[1] - 1),
                                                   radius=12, fill=255)
        self.heading = ImageFont.truetype(str(FONT / "DejaVuSans.ttf"), 56)
        self.label = ImageFont.truetype(str(FONT / "DejaVuSans-Bold.ttf"), 27)
        self.subtitle = ImageFont.truetype(str(FONT / "DejaVuSans.ttf"), 19)
        self.mono = ImageFont.truetype(str(FONT / "DejaVuSansMono.ttf"), 20)
        draw = ImageDraw.Draw(self.background)
        draw.text((32, 54), "Notice → Approach", font=self.heading, fill="#f2f7f8")
        draw.text((1888, 91), "GEMDROID VIEW STUDY", font=self.mono, fill="#a1b7bd", anchor="rs")
        draw.line((32, 145, 1888, 145), fill="#354952", width=1)
        labels = ("Hero camera", "Right eye POV", "Oblique camera")
        for label, x in zip(labels, PANEL_X):
            draw.text((x, 202), label, font=self.label, anchor="ls",
                      fill="#91f7df" if x == PANEL_X[1] else "#f2f7f8")
        draw.text((PANEL_X[1] + PANEL_SIZE[0], 201), "Ocular axis", font=self.subtitle, anchor="rs",
                  fill="#a1b7bd")
        draw.line((32, 848, 1888, 848), fill="#354952", width=1)

    def frame(self, frame, hero, study):
        result = self.background.copy()
        raw = [hero, study / f"eye-{frame:04d}.png", study / f"oblique-{frame:04d}.png"]
        for x, path in zip(PANEL_X, raw):
            with Image.open(path) as image:
                panel = image.convert("RGB")
                if x == PANEL_X[0]:
                    panel = panel.crop(HERO_CROP)
                result.paste(panel.resize(PANEL_SIZE, Image.Resampling.LANCZOS), (x, PANEL_Y), self.mask)
        row = json.loads((study / f"frame-{frame:04d}.json").read_text())
        cx, cy = reticle_xy(row)
        draw = ImageDraw.Draw(result)
        lines = ((cx - 17, cy, cx - 7, cy), (cx + 7, cy, cx + 17, cy),
                 (cx, cy - 17, cx, cy - 7), (cx, cy + 7, cx, cy + 17))
        for width, color in ((7, "#092424"), (3, RETICLE)):
            for line in lines:
                draw.line(line, fill=color, width=width)
        phase = next(name for start, name in reversed(PHASES) if frame >= start)
        draw.text((32, 914), phase, font=self.label, fill="#f2f7f8", anchor="ls")
        draw.text((1888, 913), f"FRAME {frame:03d}   ·   {(frame - 1) / FPS:05.2f} s",
                  font=self.mono, fill="#a1b7bd", anchor="rs")
        start, end = 34, 1886
        def timeline(value):
            return round(start + (end - start) * (value - FIRST) / (LAST - FIRST))
        draw.line((start, 968, end, 968), fill="#354952", width=3)
        draw.line((timeline(174), 968, timeline(193), 968), fill="#366f65", width=3)
        draw.line((start, 968, timeline(frame), 968), fill="#91f7df", width=3)
        for pivot in (145, 150, 156, 166, 174, 194):
            x = timeline(pivot)
            draw.line((x, 960, x, 976), fill="#8aacaa", width=2)
        x = timeline(frame)
        draw.ellipse((x - 7, 961, x + 7, 975), fill="#b9ffed")
        return result


def prepare_study():
    STUDY.mkdir(parents=True, exist_ok=True)
    generated = ROOT / ".runtime" / "study"
    for frame in range(FIRST, LAST + 1):
        record = generated / f"frame-{frame:04d}.json"
        row = json.loads(record.read_text())
        for name, digest in row["files"].items():
            if sha(generated / name) != digest:
                raise ValueError(f"bad study source digest: {name}")
            shutil.copyfile(generated / name, STUDY / name)
        shutil.copyfile(record, STUDY / record.name)


def main():
    prepare_study()
    heroes = sources()
    layout = Layout()
    start = (FIRST - 1) * SOURCE_AUDIO_RATE // FPS
    stop = LAST * SOURCE_AUDIO_RATE // FPS
    pending = ROOT / ".runtime" / "VIEWS_study.mp4"
    pending.unlink(missing_ok=True)
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y",
               "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "1920x1080",
               "-framerate", str(FPS), "-i", "pipe:0", "-i", str(U1 / "take.mp4"),
               "-map", "0:v:0", "-map", "1:a:0",
               "-af", f"atrim=start_sample={start}:end_sample={stop},asetpts=PTS-STARTPTS",
               "-filter_threads", "4", "-vf", "scale=out_color_matrix=bt709",
               "-c:v", "libx264", "-threads:v", "4", "-preset", "medium", "-crf", "15",
               "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
               "-color_trc", "bt709", "-c:a", "aac", "-b:a", "256k",
               "-movflags", "+faststart", str(pending)]
    with (EVIDENCE / "encode.log").open("w") as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log, env=ENV) as job:
            for frame in range(FIRST, LAST + 1):
                image = layout.frame(frame, hero_path(frame, heroes), STUDY)
                if frame == 181:
                    image.save(ROOT / ".runtime" / "poster.png")
                job.stdin.write(image.tobytes())
            job.stdin.close()
            rc = job.wait()
    (EVIDENCE / "encode.json").write_text(json.dumps({
        "command": command, "rc": rc, "first_frame": FIRST, "last_frame": LAST,
        "hero_crop_px": HERO_CROP, "auxiliary_images": str(STUDY),
        "source_audio_sample_range": [start, stop], "source_audio_sample_rate": SOURCE_AUDIO_RATE,
    }, indent=2) + "\n")
    if rc:
        raise RuntimeError(f"ffmpeg exited {rc}")
    pending.replace(ROOT / "VIEWS_study.mp4")


if __name__ == "__main__":
    main()
