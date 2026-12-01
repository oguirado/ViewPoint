"""Assemble the U4 take and counterbalanced U3/U4 review from pinned pictures."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
U3, U1B = ROOT.parent / "view-u3", ROOT.parent / "view-u1b"
RUNTIME, EVIDENCE = ROOT / ".runtime", ROOT / "evidence"
FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
FONT = Path("/usr/share/fonts/truetype/dejavu")
EDIT = range(203, 222)
FRAMES = 288
REVIEW_START, REVIEW_COUNT = 33, 192
CLIP_LABELS = ("Pair 1 - A", "Pair 1 - B", "Pair 2 - A", "Pair 2 - B")
REVIEW_SIZE_LIMIT = 25 * 1024**2
CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-color_range", "tv", "-movflags", "+faststart"]
REVIEW_SOURCES = {"U3": U3 / "take.mp4", "U4": ROOT / "take.mp4"}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def receipt_paths():
    paths = []
    baseline = {row["frame"]: row for row in map(
        json.loads, (U1B / "evidence/render-frames.jsonl").read_text().splitlines())}
    scenes = {lane: sha(lane / "take.blend") for lane in (ROOT, U3, U1B)}
    for frame in range(1, FRAMES + 1):
        relative = f".runtime/beauty/{frame:04d}.png"
        if frame in EDIT:
            row = read(EVIDENCE / "render" / f"{frame:04d}.json")
            lane, expected = ROOT, row["sha256"]
        elif frame < EDIT.start:
            row = read(U3 / f".runtime/delivery/{frame:04d}.json")
            lane, expected = U3, row["files"][relative]
        else:
            row = baseline[frame]
            lane, expected = U1B, row["files"][relative]
        path = lane / relative
        if row["frame"] != frame or row["scene_sha256"] != scenes[lane] or sha(path) != expected:
            raise ValueError(f"picture or scene receipt mismatch at frame {frame}")
        paths.append(path)
    return paths


def run(command, receipt=None, private=False):
    result = subprocess.run(command, cwd=ROOT, env=ENV, capture_output=True)
    if receipt is not None:
        replay = ["python3", "media.py", "package"] if private else command
        write(receipt, {"command": replay, "rc": result.returncode})
    if result.returncode:
        raise RuntimeError(f"media command rc {result.returncode}: {result.stderr.decode(errors='replace')}")
    return result.stdout


def encode_take(paths):
    temporary = RUNTIME / "take.pending.mp4"
    source = U3 / "take.mp4"
    forced = ",".join(f"{(frame - 1) / 24:.9f}" for frame in (55, 203, 222, 240))
    command = FFMPEG + [
        "-f", "image2pipe", "-vcodec", "png", "-framerate", "24", "-threads", "2", "-i", "pipe:0",
        "-i", str(source), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
        "-filter_threads", "2", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        *CODEC, "-crf", "12", "-force_key_frames", forced, "-c:a", "copy", str(temporary),
    ]
    error_log = EVIDENCE / "take-encode.log"
    with error_log.open("wb") as error, subprocess.Popen(
            command, cwd=ROOT, env=ENV, stdin=subprocess.PIPE, stderr=error) as process:
        try:
            with process.stdin as target:
                for path in paths:
                    target.write(path.read_bytes())
        except BrokenPipeError:
            pass
        status = process.wait()
    write(EVIDENCE / "take-encode.json", {"command": command, "rc": status})
    if status:
        raise RuntimeError(f"take encode rc {status}")
    temporary.replace(ROOT / "take.mp4")


def pcm(path):
    return run(FFMPEG + ["-i", str(path), "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"])


def stream_properties(path):
    return json.loads(run(FFPROBE + ["-show_streams", "-of", "json", str(path)]))["streams"]


def audio_packets(path):
    return json.loads(run(FFPROBE + ["-select_streams", "a:0", "-show_packets",
                                    "-show_data_hash", "sha256", "-of", "json", str(path)]))["packets"]


def audio_signature(path):
    packets = audio_packets(path)
    return [(p["pts"], p["dts"], p["duration"], p["data_hash"],
             tuple((side["side_data_type"], side.get("skip_samples"), side.get("discard_padding"))
                   for side in p.get("side_data_list", ()))) for p in packets]


def review_key():
    path = ROOT / "KEY_operator.json"
    if path.exists():
        key = read(path)
    else:
        first = secrets.choice(("U3", "U4"))
        second = "U3" if first == "U4" else "U4"
        key = {
            "schema": "rp4.sn-view-u4.review-key/v1", "operator_only": True,
            "source_frames_inclusive": [REVIEW_START, REVIEW_START + REVIEW_COUNT - 1],
            "segments": [{"label": label, "take": shot, "start_seconds": i * REVIEW_COUNT // 24}
                         for i, (label, shot) in enumerate(zip(CLIP_LABELS, (first, second, second, first), strict=True))],
            "review_question": "Which view makes the intended control and the right hand’s entry easier to anticipate?",
            "response_fields": ["preferred label or tie", "deciding beat", "first visible defect"],
        }
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(key, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    rows = key["segments"]
    order = [row["take"] for row in rows]
    if (len(rows) != len(CLIP_LABELS) or [row["label"] for row in rows] != list(CLIP_LABELS)
            or set(order[:2]) != set(REVIEW_SOURCES) or order[2:] != order[1::-1]):
        raise ValueError("review key is not counterbalanced")
    return key


def encode_review():
    key = review_key()
    temporary = RUNTIME / "REVIEW_blind.pending.mp4"
    begin, end = REVIEW_START - 1, REVIEW_START + REVIEW_COUNT - 1
    common = f"trim=start_frame={begin}:end_frame={end},setpts=N/(24*TB),scale=1280:720:flags=lanczos"
    parts = [f"[{i}:v]{common},split=2[{name}a][{name}b]" for i, name in enumerate(REVIEW_SOURCES)]
    seen = {name: 0 for name in REVIEW_SOURCES}
    font = FONT / "DejaVuSans-Bold.ttf"
    for i, row in enumerate(key["segments"]):
        source = row["take"]
        copy = "ab"[seen[source]]
        seen[source] += 1
        parts.append(f"[{source}{copy}]drawtext=fontfile={font}:text={row['label']}:fontcolor=white:"
                     f"fontsize=26:x=28:y=26:box=1:boxcolor=black@0.72:boxborderw=9[v{i}]")
    parts.append("[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]")
    parts.append(f"[0:a]atrim=start_sample={begin*2000}:end_sample={end*2000},"
                 "asetpts=N/SR/TB,aformat=sample_fmts=s16,asplit=4[a0][a1][a2][a3]")
    parts.append("[a0][a1][a2][a3]concat=n=4:v=0:a=1[a]")
    for quality in (18, 21, 24):
        command = FFMPEG + [
            "-threads", "2", "-i", str(REVIEW_SOURCES["U3"]),
            "-threads", "2", "-i", str(REVIEW_SOURCES["U4"]),
            "-filter_complex_threads", "2", "-filter_complex", ";".join(parts),
            "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", "-map_chapters", "-1",
            *CODEC, "-crf", str(quality), "-force_key_frames", "8,16,24",
            "-c:a", "alac", "-sample_fmt", "s16p", str(temporary),
        ]
        run(command, EVIDENCE / f"review-encode-crf-{quality}.json", private=True)
        if temporary.stat().st_size <= REVIEW_SIZE_LIMIT:
            temporary.replace(ROOT / "REVIEW_blind.mp4")
            return
    raise RuntimeError("blind review exceeds byte budget")


def extract_image(path, frame):
    import io
    pixels = run(FFMPEG + ["-threads", "2", "-i", str(path), "-vf", f"select=eq(n\\,{frame-1})",
                           "-frames:v", "1", "-threads:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"])
    with Image.open(io.BytesIO(pixels)) as image:
        return image.convert("RGB")


def contact_sheet(pictures):
    width, panel = 1920, 900
    height = panel * 9 // 16
    canvas = Image.new("RGB", (width, 1830), "#12161c")
    draw = ImageDraw.Draw(canvas)
    heading = ImageFont.truetype(str(FONT / "DejaVuSans-Bold.ttf"), 43)
    title = ImageFont.truetype(str(FONT / "DejaVuSans-Bold.ttf"), 25)
    label = ImageFont.truetype(str(FONT / "DejaVuSans.ttf"), 22)
    draw.text((40, 29), "GemDroid cut continuity", font=heading, fill="#ffffff")
    rows = (
        ("Notice → Approach", ((54, "Notice · 054"), (55, "Approach · 055"))),
        ("Approach → Contact", ((202, "Approach · 202"), (203, "Contact · 203"))),
        ("Contact entry and press", ((207, "Contact · 207"), (215, "Press · 215"))),
    )
    for index, (caption, shots) in enumerate(rows):
        top = 96 + 568 * index
        draw.text((40, top), caption, font=title, fill="#93d8e6")
        for column, (frame, text) in enumerate(shots):
            x = 40 + column * 940
            with Image.open(pictures[frame - 1]) as picture:
                image = picture.convert("RGB").resize((panel, height), Image.Resampling.LANCZOS)
            canvas.paste(image, (x, top + 36))
            draw.rectangle((x + 10, top + 46, x + 215, top + 84), fill="#12161c")
            draw.text((x + 19, top + 50), text, font=label, fill="white")
    temporary = RUNTIME / "contact-sheet.pending.png"
    canvas.save(temporary)
    temporary.replace(ROOT / "contact-sheet.png")


def main():
    args = sys.argv[1:]
    if args not in (["contact-sheet"], ["package"]):
        raise ValueError("usage: media.py contact-sheet | package")
    pictures = receipt_paths()
    contact_sheet(pictures)
    if args == ["contact-sheet"]:
        return
    encode_take(pictures)
    encode_review()


if __name__ == "__main__":
    main()
