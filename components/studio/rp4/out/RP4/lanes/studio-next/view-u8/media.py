"""Splice the factory renders into the locked delivery and package a blind comparison."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from contract import (CONTACT, EVIDENCE, EVENT, FPS, FRAMES, HEIGHT, LAST, REVIEW_START,
                      ROOT, RUNTIME, SOURCE, TAKE, VIDEO, WIDTH, WITNESS_FRAMES, read, sha, write)
from measurements import compare_delivery, rows_for

REVIEW = ROOT / "REVIEW_blind.mp4"
SHEET = ROOT / "contact-sheet.png"
KEY = ROOT / "KEY_operator.json"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
REVIEW_COUNT = LAST - REVIEW_START + 1
LIMIT = 25 * 1024**2
PCM_BYTES_PER_FRAME = 8000
SHEET_FRAMES = (54, 218, 219, 221, 222, 239, 240, 250, 263)
LABELS = ("Pair 1 - A", "Pair 1 - B", "Pair 2 - A", "Pair 2 - B")


def command(args, record=None, *, blind=False):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if record:
        write(EVIDENCE / "media" / f"{record}.json", {
            "command": ["python3", "-B", "media.py"] if blind else args,
            "rc": result.returncode
        })
    if result.returncode:
        raise ValueError(f"{record or args[0]} rc {result.returncode}: {result.stderr.decode(errors='replace')[-1600:]}")
    return result.stdout


def probe(path, *args):
    return json.loads(command(FFPROBE + [*args, "-of", "json", str(path)]))


def take_facts(path):
    stream, = probe(path, "-count_frames", "-select_streams", "v:0", "-show_streams")["streams"]
    return {key: stream[key] for key in ("width", "height", "avg_frame_rate", "nb_read_frames")}


def packets(path):
    rows = probe(path, "-select_streams", "a:0", "-show_packets", "-show_data_hash", "sha256")["packets"]
    return [tuple(row[k] for k in ("pts", "dts", "duration", "data_hash")) + (row.get("side_data_list", []),)
            for row in rows]


def pcm(path):
    return command(FFMPEG + ["-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", "48000",
                             "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"])


def frame_hashes(path):
    data = command(FFMPEG + ["-threads", "2", "-i", str(path), "-map", "0:v:0", "-an",
                             "-threads:v", "1", "-f", "framemd5", "pipe:1"])
    return [line.rsplit(b", ", 1)[-1].decode() for line in data.splitlines() if not line.startswith(b"#")]


def decode(path, frames, name):
    out = RUNTIME / "decoded" / name
    out.mkdir(parents=True, exist_ok=True)
    frames = sorted(set(frames))
    filters = "+".join(f"eq(n\\,{frame-1})" for frame in frames)
    args = FFMPEG + ["-threads", "2", "-i", str(path), "-map", "0:v:0", "-an", "-filter_threads", "2",
                     "-vf", f"select={filters},scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=accurate_rnd+full_chroma_int",
                     "-fps_mode", "vfr", "-pix_fmt", "rgb24", "-threads:v", "2", str(out / "%04d.png")]
    command(args, f"decode-{name}")
    return {frame: out / f"{i:04d}.png" for i, frame in enumerate(frames, 1)}


def beauty_rows():
    controls = read(EVIDENCE / "controls.json")
    delivery = read(EVIDENCE / "delivery.json")
    budget = rows_for(controls, "budget")
    new = rows_for(delivery, "candidate")
    rows = {f: row for f, row in (budget | new).items() if f in FRAMES}
    if set(rows) != set(FRAMES) or any(row["scene_sha256"] != sha(TAKE) for row in rows.values()):
        raise ValueError("render frame manifest differs from candidate scene")
    return rows


def encode_take(base_frames, rows):
    work = RUNTIME / "splice"
    work.mkdir(parents=True, exist_ok=True)
    start = (CONTACT-1)/FPS
    command(FFMPEG + ["-i", str(SOURCE), "-an", "-map", "0:v:0", "-c", "copy", "-f", "segment",
                     "-segment_times", f"{start:.10f}", "-segment_format", "mp4", "-reset_timestamps", "1",
                     str(work / "u7-%d.mp4")], "splice-source")
    part = work / "contact-to-end.mp4"
    args = FFMPEG + ["-f", "image2pipe", "-vcodec", "png", "-framerate", str(FPS), "-threads", "2",
                     "-i", "pipe:0", "-an", "-filter_threads", "2", "-vf",
                     "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p",
                     *CODEC, "-crf", "10", "-x264-params", "repeat-headers=1",
                     "-force_key_frames", "0.791666667,1.541666667",
                     "-video_track_timescale", "12288", str(part)]
    with (EVIDENCE / "media" / "render-encode.log").open("wb") as error, subprocess.Popen(
            args, cwd=ROOT, stdin=subprocess.PIPE, stderr=error) as process:
        try:
            with process.stdin as target:
                for f in range(CONTACT, LAST+1):
                    image = base_frames[f] if f < EVENT else ROOT / rows[f]["beauty"]
                    target.write(image.read_bytes())
        except BrokenPipeError:
            pass
        status = process.wait()
    write(EVIDENCE / "media" / "render-encode.json", {"command": args, "rc": status})
    if status:
        raise ValueError(f"U8 render encode rc {status}")
    ffconcat = work / "take.ffconcat"
    ffconcat.write_text(f"ffconcat version 1.0\nfile u7-0.mp4\nduration {start:.10f}\nfile {part.name}\n")
    output = RUNTIME / "take.pending.mp4"
    command(FFMPEG + ["-f", "concat", "-safe", "1", "-i", str(ffconcat), "-i", str(SOURCE),
                     "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-map_metadata", "-1",
                     "-movflags", "+faststart", str(output)], "take-mux")
    output.replace(VIDEO)


def encode_review():
    pair = ("U8", "U7") if bytes.fromhex(sha(TAKE))[0] & 1 else ("U7", "U8")
    order = (*pair, *reversed(pair))
    begin = REVIEW_START - 1
    common = f"trim=start_frame={begin}:end_frame={LAST},setpts=N/({FPS}*TB)"
    filters = [f"[{i}:v]{common},split=2[{name}a][{name}b]" for i, name in enumerate(("U7", "U8"))]
    used = {"U7": 0, "U8": 0}
    for i, (name, label) in enumerate(zip(order, LABELS, strict=True)):
        lane = "ab"[used[name]]
        used[name] += 1
        filters.append(f"[{name}{lane}]drawtext=fontfile={FONT}:text={label}:fontcolor=white:"
                       f"fontsize=32:x=32:y=30:box=1:boxcolor=black@0.72:boxborderw=9[v{i}]")
    filters += ["[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]",
                f"[0:a]atrim=start_sample={begin*2000}:end_sample={LAST*2000},"
                "asetpts=N/SR/TB,aformat=sample_fmts=s16,asplit=4[a0][a1][a2][a3]",
                "[a0][a1][a2][a3]concat=n=4:v=0:a=1[a]"]
    output = RUNTIME / "review.pending.mp4"
    for crf in (17, 20, 23, 26):
        command(FFMPEG + ["-threads", "2", "-i", str(SOURCE), "-threads", "2", "-i", str(VIDEO),
                          "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                          "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", *CODEC, "-crf", str(crf),
                          "-force_key_frames", ",".join(f"{n*REVIEW_COUNT/FPS:.9f}" for n in (1, 2, 3)),
                          "-c:a", "alac", "-sample_fmt", "s16p", "-movflags", "+faststart", str(output)],
                f"review-encode-{crf}", blind=True)
        if output.stat().st_size <= LIMIT:
            output.replace(REVIEW)
            break
    else:
        raise ValueError("blind comparison exceeds 25 MiB")
    record = {"schema": "rp4.sn-view-u8.review-key/v1", "operator_only": True, "comparison": "X/Y 11",
              "source_frames_inclusive": [REVIEW_START, LAST],
              "segments": [{"segment": label, "take": name, "start_frame": i*REVIEW_COUNT+1}
                           for i, (label, name) in enumerate(zip(LABELS, order, strict=True))],
              "review_question": "Which version makes it clear that this screen has lit this character?",
              "response_fields": ["preferred label or tie", "deciding beat", "first visible defect"],
              "source_take_sha256": sha(SOURCE), "candidate_take_sha256": sha(VIDEO),
              "review_sha256": sha(REVIEW)}
    pending = RUNTIME / "key.pending.json"
    fd = os.open(pending, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    pending.chmod(0o600)
    pending.replace(KEY)
    return order


def review_picture_check(order, incumbent, candidate):
    anchors = (219, 221, 240, 250, 263)
    frames = [i*REVIEW_COUNT + f-REVIEW_START+1 for i in range(len(order)) for f in anchors]
    presented = decode(REVIEW, frames, "review")
    # Compare outside the label and use large-scale image structure to discount
    # a second compression pass. Every presentation is independently tested.
    def thumbnail(path):
        with Image.open(path) as image:
            return np.asarray(image.crop((0, 100, WIDTH, HEIGHT)).resize((192, 98)),
                              dtype=np.float32)
    reference = {name: {f: thumbnail(source[f]) for f in anchors}
                 for name, source in (("U7", incumbent), ("U8", candidate))}
    wins = []
    for i, correct in enumerate(order):
        alternate = "U8" if correct == "U7" else "U7"
        errors = []
        for f in anchors:
            frame = i*REVIEW_COUNT + f-REVIEW_START+1
            actual = thumbnail(presented[frame])
            errors.append((np.mean(np.abs(actual-reference[correct][f])),
                           np.mean(np.abs(actual-reference[alternate][f]))))
        expected, other = np.mean(errors, axis=0)
        if expected >= other:
            raise ValueError(f"blind presentation {i+1} is not the expected delivery excerpt")
        wins.append(round(float(other-expected), 5))
    return {"verified_frames_per_segment": len(anchors), "minimum_picture_match_margin_codes": min(wins)}


def verify_review(order, baseline_pcm, incumbent, candidate):
    facts = take_facts(REVIEW)
    if facts != {"width": WIDTH, "height": HEIGHT, "avg_frame_rate": f"{FPS}/1",
                 "nb_read_frames": str(REVIEW_COUNT * 4)}:
        raise ValueError("blind cut, image size, or speed changed")
    clip = baseline_pcm[(REVIEW_START-1)*PCM_BYTES_PER_FRAME:LAST*PCM_BYTES_PER_FRAME]
    if pcm(REVIEW) != clip*4:
        raise ValueError("blind sound is not byte-identical across excerpts")
    if order != (*order[:2], *reversed(order[:2])) or set(order[:2]) != {"U7", "U8"}:
        raise ValueError("blind ordering is not counterbalanced")
    return {"excerpt_frames": [REVIEW_START, LAST], "presentation_count": 4,
            "size_bytes": REVIEW.stat().st_size, "audio_segment_pcm_sha256": hashlib.sha256(clip).hexdigest(),
            "format": facts} | review_picture_check(order, incumbent, candidate)


def sheet(frames):
    font = ImageFont.truetype(str(FONT), 18)
    image = Image.new("RGB", (1920, 3*388), (18, 19, 23))
    artist = ImageDraw.Draw(image)
    for i, frame in enumerate(SHEET_FRAMES):
        x, y = (i % 3)*640, (i // 3)*388
        with Image.open(frames[frame]) as full:
            image.paste(full.resize((640, 360), Image.Resampling.LANCZOS), (x, y))
        label = "Notice" if frame < CONTACT else (
            "Contact" if frame < 222 else ("Ignition" if frame < 240 else "Reaction"))
        note = {54: " · CRT dark", EVENT - 1: " · before ignition", EVENT: " · first spill"}.get(frame, "")
        artist.text((x+12, y+363), f"{frame} · {label}{note}", fill=(236, 238, 242), font=font)
    pending = RUNTIME / "contact-sheet.pending.png"
    image.save(pending)
    pending.replace(SHEET)


def validate_take():
    facts = take_facts(VIDEO)
    if facts != {"width": WIDTH, "height": HEIGHT, "avg_frame_rate": f"{FPS}/1", "nb_read_frames": str(LAST)}:
        raise ValueError("delivery frame count, crop, or speed changed")
    incumbent, candidate = packets(SOURCE), packets(VIDEO)
    old_pcm, new_pcm = pcm(SOURCE), pcm(VIDEO)
    if not incumbent or incumbent != candidate or old_pcm != new_pcm:
        raise ValueError("U7 audio packet bytes, timing, or decoded samples changed")
    src_frames, out_frames = frame_hashes(SOURCE), frame_hashes(VIDEO)
    same = sum(a == b for a, b in zip(src_frames[:CONTACT-1], out_frames[:CONTACT-1], strict=True))
    if same != CONTACT-1 or not any(src_frames[f-1] != out_frames[f-1] for f in FRAMES):
        raise ValueError("locked prefix or edited pictures have invalid provenance")
    return old_pcm, {"format": facts, "copied_prefix_frames": same,
                     "aac_packets": len(incumbent), "pcm_sha256": hashlib.sha256(old_pcm).hexdigest(),
                     "audio_stream_identical": True}


def main():
    rows = beauty_rows()
    measured_frames = (*WITNESS_FRAMES, *SHEET_FRAMES)
    base_frames = decode(SOURCE, (*range(CONTACT, EVENT), *measured_frames), "incumbent")
    encode_take(base_frames, rows)
    audio, result = validate_take()
    candidate = decode(VIDEO, measured_frames, "delivery")
    sheet(candidate)
    lighting_rc = compare_delivery(base_frames, candidate)
    order = encode_review()
    review = verify_review(order, audio, base_frames, candidate)
    write(EVIDENCE / "media.json", {
        "rc": 0, "lighting_rc": lighting_rc, "take": result, "review": review,
        "decoded_input_frames": {f: sha(base_frames[f]) for f in WITNESS_FRAMES},
        "decoded_output_frames": {f: sha(candidate[f]) for f in WITNESS_FRAMES},
        "candidate_sha256": sha(VIDEO), "candidate_blend_sha256": sha(TAKE),
        "review_sha256": sha(REVIEW), "key_sha256": sha(KEY), "sheet_sha256": sha(SHEET),
        "lighting_sha256": sha(EVIDENCE / "lighting.json")
    })


if __name__ == "__main__":
    main()
