"""Encode camera deliveries from verified frame sources and the locked audio."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
U1B = ROOT.parent / "view-u1b"
U2 = ROOT.parent / "view-u2"
LOCKED = ROOT.parent / "sound" / "take.mp4"
RUNTIME = ROOT / ".runtime"
STUDY = RUNTIME / "study"
EVIDENCE = ROOT / "evidence"
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
VIDEO_CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-crf", "12",
               "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
               "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "24000"]
EDIT_KEYFRAMES = ",".join(f"{(frame - 1) / 24:.9f}" for frame in (55, 203, 222, 240))
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
STUDY_FIRST, STUDY_LAST = 140, 200
STILLS = {"notice": [1, 29, 48, 54], "approach": [55, 145, 156, 181, 190, 197, 202]}
_CONTACT = ((1, "Notice"), (29, "Notice"), (48, "Notice"), (55, "Approach"),
            (127, "Approach"), (150, "Approach"), (181, "Approach"), (193, "Focus transfer"),
            (202, "PLAY"), (215, "Contact"), (219, "Ignition cue"), (259, "Reaction"))


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path, data):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def load(path):
    return json.loads(path.read_text())


@contextmanager
def source_pipe(command, name):
    """Keep FFmpeg command receipts reproducible without disclosing the blind key."""
    output = RUNTIME / f"{name}.pending.mp4"
    if command[-1] != str(output):
        raise ValueError("encoder writes outside its pending path")
    path = EVIDENCE / f"{name}-encode.json"
    with (EVIDENCE / f"{name}-encode.log").open("w") as log:
        proc = subprocess.Popen(command, env=ENV, cwd=ROOT, stdin=subprocess.PIPE, stderr=log)
        try:
            yield proc.stdin
        finally:
            proc.stdin.close()
            rc = proc.wait()
            published_command = command if name != "REVIEW_blind" else [
                "python3", "package_media.py", "review"]
            write_json(path, {"command": published_command, "rc": rc})
    if rc:
        raise RuntimeError(f"ffmpeg {name} exited {rc}")
    output.replace(ROOT / f"{name}.mp4")


def production_frame(frame, scene_sha, original, baseline_scene):
    relative = f".runtime/beauty/{frame:04d}.png"
    if frame <= 202:
        receipt = load(RUNTIME / "delivery" / f"{frame:04d}.json")
        base = ROOT
        expected = scene_sha
    else:
        receipt = original[frame]
        base = U1B
        expected = baseline_scene
    path = base / relative
    if receipt["scene_sha256"] != expected or receipt["frame"] != frame:
        raise RuntimeError(f"unbound render receipt at frame {frame}")
    if sha(path) != receipt["files"][relative]:
        raise RuntimeError(f"render digest mismatch {path}")
    return path


def sources():
    original = {r["frame"]: r for r in map(json.loads, (U1B / "evidence/render-frames.jsonl").open())}
    baseline_scene = sha(U1B / "take.blend")
    current = sha(ROOT / "take.blend")
    return [production_frame(f, current, original, baseline_scene) for f in range(1, 289)]


def encode_take(paths):
    command = FFMPEG + ["-f", "image2pipe", "-vcodec", "png", "-framerate", "24", "-threads", "2",
                        "-i", "pipe:0", "-i", str(LOCKED),
                        "-filter_threads", "2", "-map", "0:v:0", "-map", "1:a:0",
                        "-map_metadata", "-1", "-map_chapters", "-1",
                        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                        *VIDEO_CODEC, "-force_key_frames", EDIT_KEYFRAMES, "-c:a", "copy",
                        "-movflags", "+faststart", str(RUNTIME / "take.pending.mp4")]
    with source_pipe(command, "take") as handle:
        for path in paths:
            handle.write(path.read_bytes())


def study_layout():
    spec = importlib.util.spec_from_file_location("u2_layout", U2 / "assemble.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Layout()


def encode_study(paths):
    start, stop = (STUDY_FIRST - 1) * 2000, STUDY_LAST * 2000
    digest = sha(ROOT / "take.blend")
    layout = study_layout()
    command = FFMPEG + ["-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "1920x1080",
                        "-framerate", "24", "-i", "pipe:0", "-i", str(LOCKED),
                        "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
                        "-filter_threads", "2",
                        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                        "-af", f"atrim=start_sample={start}:end_sample={stop},asetpts=N/SR/TB",
                        *VIDEO_CODEC, "-c:a", "aac", "-b:a", "256k",
                        "-movflags", "+faststart", str(RUNTIME / "VIEWS_study.pending.mp4")]
    with source_pipe(command, "VIEWS_study") as handle:
        for frame in range(STUDY_FIRST, STUDY_LAST + 1):
            row = load(STUDY / f"frame-{frame:04d}.json")
            if row["scene_sha256"] != digest or row["frame"] != frame:
                raise RuntimeError(f"invalid study render receipt at frame {frame}")
            for name, value in row["files"].items():
                if sha(ROOT / name) != value:
                    raise RuntimeError(f"invalid study image at frame {frame}: {name}")
            panel = layout.frame(frame, paths[frame - 1], STUDY)
            handle.write(panel.tobytes())


def review():
    baseline = str(U1B / "take.mp4")
    candidate = str(ROOT / "take.mp4")
    key_path = ROOT / "KEY_operator.json"
    if key_path.exists():
        key = load(key_path)
    else:
        first = secrets.randbelow(2)
        key = {"X": ["view-u1b", "view-u3"][first],
               "Y": ["view-u1b", "view-u3"][1 - first],
               "nonce": secrets.token_hex(16)}
        fd = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(key, f, indent=2)
            f.write("\n")
    if set((key["X"], key["Y"])) != {"view-u1b", "view-u3"}:
        raise RuntimeError("blind key is invalid")
    mapping = {"view-u1b": 0, "view-u3": 1}
    font = str(FONT_DIR / "DejaVuSans-Bold.ttf")
    clips = []
    for label in ("X", "Y"):
        source = mapping[key[label]]
        clips.append(f"[{source}:v]trim=end_frame=288,setpts=N/(24*TB),"
                     f"drawtext=fontfile={font}:text={label}:fontcolor=white:fontsize=42:"
                     f"x=38:y=h-74:box=1:boxcolor=black@0.68:boxborderw=12[{label}]")
    filters = ";".join(clips + ["[X][Y]concat=n=2:v=1:a=0[v]",
                               "[2:a]aformat=sample_fmts=s16,atrim=end_sample=576000,asetpts=N/SR/TB,asplit=2[a1][a2]",
                               "[a1][a2]concat=n=2:v=0:a=1[a]"])
    command = FFMPEG + ["-threads", "2", "-i", baseline, "-threads", "2", "-i", candidate,
                        "-threads", "2", "-i", str(LOCKED), "-filter_complex_threads", "2",
                        "-filter_complex", filters, "-map", "[v]", "-map", "[a]",
                        "-map_metadata", "-1", "-map_chapters", "-1", *VIDEO_CODEC,
                        "-force_key_frames", "12", "-c:a", "alac", "-sample_fmt", "s16p", "-movflags", "+faststart",
                        str(RUNTIME / "REVIEW_blind.pending.mp4")]
    with source_pipe(command, "REVIEW_blind"):
        pass


def paste_frame(target, path, x, y, width, height):
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        if rgb.size != (1920, 1080):
            raise ValueError(f"production frame has wrong dimensions: {path}")
        target.paste(rgb.resize((width, height), Image.Resampling.LANCZOS), (x, y))


def contact_sheet(paths, frames=_CONTACT, heading_text="GemDroid · Camera staging"):
    cell_w, cell_h, gap = 464, 261, 16
    width = cell_w * 4 + gap * 5
    height = 72 + 3 * (cell_h + 40 + gap)
    image = Image.new("RGB", (width, height), "#101a20")
    draw = ImageDraw.Draw(image)
    heading = ImageFont.truetype(str(FONT_DIR / "DejaVuSans-Bold.ttf"), 32)
    caption = ImageFont.truetype(str(FONT_DIR / "DejaVuSans.ttf"), 18)
    draw.text((gap, 18), heading_text, fill="#f3f6f7", font=heading)
    for i, (frame, label) in enumerate(frames):
        x = gap + (i % 4) * (cell_w + gap)
        y = 72 + (i // 4) * (cell_h + 40 + gap)
        paste_frame(image, paths[frame - 1], x, y, cell_w, cell_h)
        draw.text((x, y + cell_h + 8), f"{frame:03}  {label}", fill="#e1ebee", font=caption)
    pending = RUNTIME / "contact-sheet.pending.png"
    image.save(pending)
    pending.replace(ROOT / "contact-sheet.png")


def comparisons(paths, shots=STILLS):
    width, height, margin = 864, 486, 16
    font = ImageFont.truetype(str(FONT_DIR / "DejaVuSans.ttf"), 24)
    original = {r["frame"]: r for r in map(json.loads, (U1B / "evidence/render-frames.jsonl").open())}
    for shot, frames in shots.items():
        image = Image.new("RGB", (width * 2 + margin * 3, 54 + len(frames) * (height + 44)), "#101a20")
        draw = ImageDraw.Draw(image)
        for column, label in enumerate(("View U1b", "View U3")):
            draw.text((margin + column * (width + margin), 13), label, fill="#ffffff", font=font)
        for i, frame in enumerate(frames):
            y = 50 + i * (height + 44)
            relative = f".runtime/beauty/{frame:04d}.png"
            if sha(U1B / relative) != original[frame]["files"][relative]:
                raise RuntimeError(f"before frame failed original digest at {frame}")
            paste_frame(image, U1B / relative, margin, y, width, height)
            paste_frame(image, paths[frame - 1], width + 2 * margin, y, width, height)
            draw.text((margin, y + height + 6), f"{shot.title()} · {frame:03d}",
                      fill="#e1ebee", font=font)
        image.save(ROOT / f"before-after-{shot}.png")


def main():
    mode, = sys.argv[1:]
    if mode == "review":
        review()
    else:
        paths = sources()
        if mode == "take":
            encode_take(paths)
        elif mode == "study":
            encode_study(paths)
        elif mode == "stills":
            contact_sheet(paths)
            comparisons(paths)
        else:
            raise ValueError(f"unknown command {mode}")


if __name__ == "__main__":
    main()
