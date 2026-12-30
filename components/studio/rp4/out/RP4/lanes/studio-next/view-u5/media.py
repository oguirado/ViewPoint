"""Assemble the take from pinned Blender pictures and preserve the U4 AAC packets."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from inputs import EVIDENCE, ROOT, RUNTIME, U1B, U3, U4, read, sha, verify_u4, write

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-color_range", "tv", "-movflags", "+faststart"]
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
SOURCE = U4 / "take.mp4"
TAKE = ROOT / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
KEY = ROOT / "KEY_operator.json"
SHEET = ROOT / "contact-sheet.png"
FRAMES = 288
REVIEW_START, REVIEW_END = 193, 288
REVIEW_COUNT = REVIEW_END - REVIEW_START + 1
LIMIT = 25 * 1024**2
LABELS = ("Pair 1 - A", "Pair 1 - B", "Pair 2 - A", "Pair 2 - B")
SCENES = {"U4": SOURCE, "U5": TAKE}
CONTACT_IMAGES = (
    (213, "Approach"), (214, "Approach and align"),
    (215, "Pad seats on PLAY"), (217, "Carry the press"),
    (219, "CRT ignition"), (224, "Follow the cap out"),
    (228, "Last planted frame"), (230, "Peel and withdraw"),
)


def command(args, receipt=None, *, blind=False):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if receipt is not None:
        replay = ["python3", "-B", "media.py", "package"] if blind else args
        write(receipt, {"command": replay, "rc": result.returncode})
    result.check_returncode()
    return result.stdout


def frame_sources():
    expected = render_frames()
    u1b = {row["frame"]: row for line in (U1B/"evidence/render-frames.jsonl").read_text().splitlines()
           for row in [json.loads(line)]}
    hashes = {lane: sha(lane / "take.blend") for lane in (ROOT, U4, U3, U1B)}
    sources = {}
    for frame in range(1, FRAMES+1):
        relative = f".runtime/beauty/{frame:04d}.png"
        if frame in expected:
            lane = ROOT
            row = read(EVIDENCE / "render" / f"{frame:04d}.json")
            digest = row["sha256"]
            if "llvmpipe" not in row["renderer"].lower():
                raise ValueError(f"{frame} lacks CPU render proof")
        elif frame < 203:
            lane = U3
            row = read(lane / ".runtime" / "delivery" / f"{frame:04d}.json")
            digest = row["files"][relative]
        elif frame < 222:
            lane = U4
            row = read(lane / "evidence" / "render" / f"{frame:04d}.json")
            digest = row["sha256"]
        else:
            lane = U1B
            row = u1b[frame]
            digest = row["files"][relative]
        path = lane / relative
        if row["frame"] != frame or row["scene_sha256"] != hashes[lane] or sha(path) != digest:
            raise ValueError(f"{frame}: frame receipt or digest mismatch")
        sources[frame] = {"path": str(path), "sha256": digest, "scene_sha256": hashes[lane]}
    return sources


def render_frames():
    return set(range(209, 235)) | set(range(241, 288))


def encode_take(sources, cuts):
    temp = RUNTIME / "take.pending.mp4"
    positions = [f"{(frame-1)/24:.10f}" for frame, _ in cuts["markers"][1:]]
    args = FFMPEG + ["-f", "image2pipe", "-vcodec", "png", "-framerate", "24", "-threads", "2",
                     "-i", "pipe:0", "-i", str(SOURCE), "-map", "0:v:0", "-map", "1:a:0",
                     "-map_metadata", "-1", "-map_chapters", "-1",
                     "-filter_threads", "2", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                     *CODEC, "-crf", "12", "-force_key_frames", ",".join(positions), "-c:a", "copy", str(temp)]
    with (EVIDENCE/"take-encode.log").open("wb") as error, subprocess.Popen(
            args, cwd=ROOT, stdin=subprocess.PIPE, stderr=error) as process:
        try:
            with process.stdin as target:
                for source in sources.values():
                    target.write(Path(source["path"]).read_bytes())
        except BrokenPipeError:
            pass
        status = process.wait()
    write(EVIDENCE/"take-encode.json", {"command": args, "rc": status})
    if status:
        raise ValueError(f"take encode rc {status}")
    temp.replace(TAKE)


def assignment():
    if KEY.exists():
        key = read(KEY)
    else:
        selector = hashlib.sha256(f"{sha(SOURCE)}:{sha(ROOT/'take.blend')}:SN-VIEW-U5".encode()).digest()
        x, y = ("U4","U5") if selector[0] & 1 else ("U5","U4")
        key = {"schema": "rp4.sn-view-u5.review-key/v1", "operator_only": True,
               "source_frames_inclusive": [REVIEW_START, REVIEW_END],
               "segments": [{"segment": label, "take": name, "start_seconds": i*REVIEW_COUNT//24}
                            for i,(label,name) in enumerate(zip(LABELS,(x,y,y,x),strict=True))],
               "review_question": "Which pair member makes the press, release and antenna reaction easier to read?",
               "response_fields": ["preferred label or tie", "deciding beat", "first visible defect"]}
        fd = os.open(KEY, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(key, stream, indent=2)
            stream.write("\n")
    order = [row["take"] for row in key["segments"]]
    if ([row["segment"] for row in key["segments"]] != list(LABELS)
            or set(order[:2]) != set(SCENES) or order[2:] != order[1::-1]
            or key["source_frames_inclusive"] != [REVIEW_START, REVIEW_END]
            or KEY.stat().st_mode & 0o077):
        raise ValueError("invalid review assignment or key permissions")
    return order


def encode_review():
    order = assignment()
    begin = REVIEW_START - 1
    common = f"trim=start_frame={begin}:end_frame={REVIEW_END},setpts=N/(24*TB),scale=1280:720:flags=lanczos"
    parts = [f"[{i}:v]{common},split=2[{name}a][{name}b]" for i,name in enumerate(SCENES)]
    seen = {name: 0 for name in SCENES}
    for i, (name, label) in enumerate(zip(order, LABELS, strict=True)):
        copy = "ab"[seen[name]]
        seen[name] += 1
        parts.append(f"[{name}{copy}]drawtext=fontfile={FONT}:text={label}:fontcolor=white:"
                     f"fontsize=26:x=28:y=26:box=1:boxcolor=black@0.72:boxborderw=9[v{i}]")
    parts.append("[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]")
    parts.append(f"[0:a]atrim=start_sample={begin*2000}:end_sample={REVIEW_END*2000},"
                 "asetpts=N/SR/TB,aformat=sample_fmts=s16,asplit=4[a0][a1][a2][a3]")
    parts.append("[a0][a1][a2][a3]concat=n=4:v=0:a=1[a]")
    temp = RUNTIME / "review.pending.mp4"
    for crf in (18, 21, 24):
        args = FFMPEG + ["-threads", "2", "-i", str(SOURCE), "-threads", "2", "-i", str(TAKE),
                         "-filter_complex_threads", "2", "-filter_complex", ";".join(parts),
                         "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", "-map_chapters", "-1",
                         *CODEC, "-crf", str(crf), "-force_key_frames", "4,8,12",
                         "-c:a", "alac", "-sample_fmt", "s16p", str(temp)]
        command(args, EVIDENCE/f"review-encode-{crf}.json", blind=True)
        if temp.stat().st_size <= LIMIT:
            temp.replace(REVIEW)
            return
    raise ValueError("blind review exceeds the byte budget")


def contact_sheet(sources):
    card_width, picture_height = 896, 504
    margin, row_height = 28, 552
    canvas = Image.new("RGB", (2*card_width+3*margin, 82+4*row_height), "#11181d")
    draw = ImageDraw.Draw(canvas)
    heading = ImageFont.truetype(str(FONT), 34)
    font = ImageFont.truetype(str(FONT), 22)
    draw.text((margin, 23), "PLAY press", font=heading, fill="#ffffff")
    for idx, (frame, label) in enumerate(CONTACT_IMAGES):
        x = margin + (idx % 2)*(card_width+margin)
        y = 81 + (idx//2)*row_height
        with Image.open(sources[frame]["path"]) as image:
            picture = image.convert("RGB").resize((card_width,picture_height), Image.Resampling.LANCZOS)
        canvas.paste(picture, (x, y))
        draw.text((x, y+picture_height+8), f"{frame}  ·  {label}", font=font, fill="#ffffff")
    temp = RUNTIME / "contact-sheet.pending.png"
    canvas.save(temp, compress_level=6)
    temp.replace(SHEET)


def video_facts(path):
    stream, = json.loads(command(FFPROBE+["-count_frames", "-select_streams", "v:0", "-show_streams",
                                         "-of", "json", str(path)]))["streams"]
    return {key:stream[key] for key in ("width", "height", "avg_frame_rate", "nb_read_frames")}


def packets(path):
    entries = json.loads(command(FFPROBE+["-select_streams", "a:0", "-show_packets",
                                       "-show_data_hash", "sha256", "-of", "json", str(path)]))["packets"]
    return [(v["pts"],v["dts"],v["duration"],v["data_hash"],v.get("side_data_list",[])) for v in entries]


def pcm(path):
    return command(FFMPEG+["-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", "48000",
                            "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"])


def sample_video(path, indices):
    selection = "+".join(f"eq(n\\,{i})" for i in indices)
    raw = command(FFMPEG+["-threads", "2", "-i", str(path), "-an", "-filter_threads", "1",
                         "-vf", f"select={selection},scale=256:144:flags=lanczos",
                         "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-threads:v", "1",
                         "-f", "rawvideo", "pipe:1"])
    return np.frombuffer(raw, dtype=np.uint8).reshape((len(indices),144,256,3))[:, 24:, :, :].astype(np.int16)


def matched_segments(order):
    marks = [215, 230, 255, 261]
    references = {name: sample_video(path, [f-1 for f in marks]) for name,path in SCENES.items()}
    offsets = [i*REVIEW_COUNT + f-REVIEW_START for i in range(len(order)) for f in marks]
    clips = np.split(sample_video(REVIEW, offsets), len(order))
    gaps = []
    for take, pictures in zip(order, clips, strict=True):
        scores = {name: float(np.abs(pictures-ref).mean()) for name,ref in references.items()}
        other, = set(SCENES) - {take}
        gap = scores[other] - scores[take]
        if gap <= .10:
            raise ValueError("review segment does not match the operator assignment")
        gaps.append(round(gap, 4))
    return gaps


def confirm_cut_frames(path):
    raw = command(FFPROBE+["-skip_frame", "nokey", "-select_streams", "v:0", "-show_frames",
                           "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(path)])
    stamps = [float(row["best_effort_timestamp_time"]) for row in json.loads(raw)["frames"]]
    frames = [n for n, _ in verify_u4()["markers"]]
    if any(not any(abs(t-(frame-1)/24) <= .002 for t in stamps) for frame in frames):
        raise ValueError("could not find the inherited cut positions in the encoded take")
    return frames


def picture_changes():
    results = {}
    for frame, lane in ((215, U4), (255, U1B), (257, U1B)):
        relative = f".runtime/beauty/{frame:04d}.png"
        with Image.open(lane/relative) as source, Image.open(ROOT/relative) as final:
            a = np.asarray(source.convert("RGB"), dtype=np.int16)
            b = np.asarray(final.convert("RGB"), dtype=np.int16)
        difference = np.abs(a-b)
        results[str(frame)] = {"mean_abs_rgb_code_delta": float(difference.mean()),
                               "pixel_count_over_32_codes": int((difference.max(axis=2) > 32).sum())}
    return results


def verify():
    a, b = packets(SOURCE), packets(TAKE)
    video, review = video_facts(TAKE), video_facts(REVIEW)
    reference = pcm(SOURCE)[(REVIEW_START-1)*8000:REVIEW_END*8000]
    review_pcm = pcm(REVIEW)
    order = assignment()
    if (video != {"width": 1920, "height": 1080, "avg_frame_rate": "24/1", "nb_read_frames": str(FRAMES)}
            or review != {"width": 1280, "height": 720, "avg_frame_rate": "24/1",
                          "nb_read_frames": str(4*REVIEW_COUNT)}
            or not a or a != b or len(reference) != REVIEW_COUNT*8000
            or review_pcm != reference*4 or REVIEW.stat().st_size > LIMIT):
        raise ValueError("media format, audio equivalence or blind review integrity")
    with Image.open(SHEET) as img:
        img.verify()
    return {"take": video, "unchanged_aac_packets": len(a), "review": review,
            "review_bytes": REVIEW.stat().st_size, "review_audio_samples_per_channel": len(reference)//4,
            "review_segment_match_margins_rgb_codes": matched_segments(order),
            "cut_keyframes_confirmed": confirm_cut_frames(TAKE),
            "picture_changes_from_u4": picture_changes(),
            "phase_receipts": {p.name:sha(p) for p in (TAKE,REVIEW,KEY,SHEET)}}


def package():
    cuts = verify_u4()
    sources = frame_sources()
    write(EVIDENCE/"picture-sources.json", sources)
    encode_take(sources, cuts)
    encode_review()
    contact_sheet(sources)
    write(EVIDENCE/"media.json", {**verify(), "picture_sources_sha256": sha(EVIDENCE/"picture-sources.json")})


if __name__ == "__main__":
    if sys.argv[1:] != ["package"]:
        sys.exit(2)
    package()
