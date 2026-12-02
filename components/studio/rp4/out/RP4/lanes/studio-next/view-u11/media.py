"""Splice the locked U10 prefix and soundtrack, then assemble and verify the review."""
import hashlib
import json
import math
import os
import secrets
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from contract import (ARRIVE, DEPART, CONTACT, EVIDENCE, FPS, FRAMES, HEIGHT, IGNITION, KEY, LANES, LAST, REACTION, REVIEW,
                      ROOT, RUNTIME, SHEET, SHEET_FRAMES, SOURCE, TAKE, VIDEO, WIDTH, read, sha, write)

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
REVIEW_START = CONTACT
REVIEW_LENGTH = LAST - REVIEW_START + 1
REVIEW_LIMIT = 25 * 1024**2
LABELS = ("Pair 1 - A", "Pair 1 - B", "Pair 2 - A", "Pair 2 - B")
ANCHORS = (CONTACT, IGNITION, REACTION-1, REACTION, DEPART, DEPART+4, ARRIVE, 256, 266, 274, 282, LAST)
COMMANDS = []
PRIVATE_COMMANDS = []
LUMA = np.array([.2126, .7152, .0722], dtype=np.float32)
EYE_CALIBRATION = LANES / "view-u8b/evidence/calibration.json"
EYE_CONTRAST_MIN = round(read(EYE_CALIBRATION)["thresholds"]["visor_eye_luma_separation_codes_min"], 1)


def command(args, *, blind=False):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if blind:
        digest = hashlib.sha256(json.dumps(args, separators=(",", ":")).encode()).hexdigest()
        PRIVATE_COMMANDS.append({"argv": args, "argv_sha256": digest, "rc": result.returncode})
        COMMANDS.append({"command": ["ffmpeg", "<operator-only blind filter graph>"],
                         "argv_sha256": digest, "rc": result.returncode})
    else:
        COMMANDS.append({"command": args, "rc": result.returncode})
    if result.returncode:
        reason = "operator-only blind encode failed" if blind else result.stderr.decode(errors="replace")[-1600:]
        raise ValueError(f"{args[0]} rc {result.returncode}: {reason}")
    return result.stdout


def probe(path, *args):
    return json.loads(command(FFPROBE + [*args, "-of", "json", str(path)]))


def take_facts(path):
    stream, = probe(path, "-count_frames", "-select_streams", "v:0", "-show_streams")["streams"]
    return {key: stream[key] for key in ("width", "height", "avg_frame_rate", "nb_read_frames")}


def expected_format(length):
    return {"width": WIDTH, "height": HEIGHT, "avg_frame_rate": f"{FPS}/1", "nb_read_frames": str(length)}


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
    command(FFMPEG + ["-threads", "2", "-i", str(path), "-map", "0:v:0", "-an", "-filter_threads", "2",
                     "-vf", f"select={filters},scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=accurate_rnd+full_chroma_int",
                     "-fps_mode", "vfr", "-pix_fmt", "rgb24", "-threads:v", "2", str(out / "%04d.png")])
    return {frame: out / f"{i:04d}.png" for i, frame in enumerate(frames, 1)}


def render_rows():
    saved = read(EVIDENCE / "render.json")
    scene_hash = sha(TAKE)
    if saved["rc"] != 0 or saved["scene_sha256"] != scene_hash or set(map(int, saved["frames"])) != set(FRAMES):
        raise ValueError("the candidate render frame set is unsealed")
    pngs = {}
    for frame in FRAMES:
        path = EVIDENCE / "render" / f"{frame:04d}.json"
        row = read(path)
        png = ROOT / row["png"]
        if (saved["frames"][str(frame)] != sha(path) or row["scene_sha256"] != scene_hash
                or row["frame"] != frame or row["png_sha256"] != sha(png)):
            raise ValueError(f"unverified rendered frame {frame}")
        pngs[frame] = png
    return pngs


def encode_take(rows):
    output = RUNTIME / "take.pending.mp4"
    filters = (f"[0:v]trim=end_frame={REACTION-1},setpts=PTS-STARTPTS[base];"
               "[1:v]scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,"
               "format=yuv420p,setpts=PTS-STARTPTS[reaction];[base][reaction]concat=n=2:v=1:a=0[v]")
    args = FFMPEG + ["-threads", "2", "-i", str(SOURCE), "-f", "image2pipe", "-vcodec", "png",
                     "-framerate", str(FPS), "-threads", "2", "-i", "pipe:0",
                     "-filter_complex_threads", "2", "-filter_complex", filters, "-map", "[v]",
                     "-map", "0:a:0", "-r", str(FPS), *CODEC, "-qp", "0", "-c:a", "copy",
                     "-force_key_frames", f"{(REACTION-1)/FPS:.10f}", "-video_track_timescale", "12288",
                     "-map_metadata", "-1", "-movflags", "+faststart", str(output)]
    with (EVIDENCE / "lossless-encode.log").open("wb") as error, subprocess.Popen(
            args, cwd=ROOT, stdin=subprocess.PIPE, stderr=error) as process:
        try:
            with process.stdin as target:
                for frame in FRAMES:
                    target.write(rows[frame].read_bytes())
        except BrokenPipeError:
            pass
        rc = process.wait()
    COMMANDS.append({"command": args, "rc": rc})
    if rc:
        raise ValueError(f"candidate lossless encode rc {rc}")
    output.replace(VIDEO)


def encode_review():
    decision = RUNTIME / "blind-order"
    if not decision.exists():
        fd = os.open(decision, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(str(secrets.randbits(1)) + "\n")
    choice = decision.read_text().strip()
    if choice not in ("0", "1") or decision.stat().st_mode & 0o077:
        raise ValueError("the private blind order is invalid or publicly readable")
    pair = ("U11", "U10") if choice == "1" else ("U10", "U11")
    order = (*pair, *reversed(pair))
    begin = REVIEW_START - 1
    common = f"trim=start_frame={begin}:end_frame={LAST},setpts=N/({FPS}*TB)"
    filters = [f"[{i}:v]{common},split=2[{name}a][{name}b]" for i, name in enumerate(("U10", "U11"))]
    used = {"U10": 0, "U11": 0}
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
                          "-force_key_frames", ",".join(f"{n*REVIEW_LENGTH/FPS:.9f}" for n in (1, 2, 3)),
                          "-c:a", "alac", "-sample_fmt", "s16p", "-movflags", "+faststart", str(output)],
                blind=True)
        if 0 < output.stat().st_size <= REVIEW_LIMIT:
            output.replace(REVIEW)
            break
    else:
        raise ValueError("blind comparison exceeds 25 MiB")
    return order


def publish_key(order):
    record = {"schema": "rp4.sn-view-u11.review-key/v1", "operator_only": True, "comparison": "X/Y 14",
              "source_frames_inclusive": [REVIEW_START, LAST],
              "segments": [{"segment": label, "take": name, "start_frame": i*REVIEW_LENGTH+1}
                           for i, (label, name) in enumerate(zip(LABELS, order, strict=True))],
              "review_question": "Which GemDroid visibly finds the lit screen and holds its gaze there?",
              "response_fields": ["preferred label or tie", "deciding beat", "first visible defect"],
              "source_take_sha256": sha(SOURCE), "candidate_take_sha256": sha(VIDEO),
              "review_sha256": sha(REVIEW), "blind_encoder_commands": PRIVATE_COMMANDS}
    pending = RUNTIME / "key.pending.json"
    fd = os.open(pending, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    pending.chmod(0o600)
    pending.replace(KEY)


def verify_review(order, baseline_pcm, incumbent, candidate):
    facts = take_facts(REVIEW)
    clip = baseline_pcm[(REVIEW_START-1)*8000:LAST*8000]
    if (facts != expected_format(REVIEW_LENGTH * 4) or pcm(REVIEW) != clip*4
            or order != (*order[:2], *reversed(order[:2])) or set(order[:2]) != {"U10", "U11"}):
        raise ValueError("blind review format, order, or common soundtrack changed")
    frames = [i*REVIEW_LENGTH + f-REVIEW_START+1 for i in range(len(order)) for f in ANCHORS]
    presented = decode(REVIEW, frames, "review")

    geometry = [read(EVIDENCE / f"{name}.json")["rows"] for name in ("baseline", "candidate")]

    def thumbnail(path, frame):
        with Image.open(path) as image:
            if frame < REACTION:
                return np.asarray(image.crop((0, 100, WIDTH, HEIGHT)).resize((192, 98)), dtype=np.float32)
            boxes = [row[str(frame)]["visor_box_px"] for row in geometry]
            bounds = tuple(round(extreme(box[i] for box in boxes))
                           for i, extreme in enumerate((min, min, max, max)))
            return np.asarray(image.crop(bounds), dtype=np.float32)

    reference = {name: {f: thumbnail(source[f], f) for f in ANCHORS}
                 for name, source in (("U10", incumbent), ("U11", candidate))}
    margins = []
    for i, correct in enumerate(order):
        alternate = "U11" if correct == "U10" else "U10"
        errors = []
        for f in ANCHORS:
            frame = i*REVIEW_LENGTH + f-REVIEW_START+1
            actual = thumbnail(presented[frame], f)
            errors.append((np.mean(np.abs(actual-reference[correct][f])),
                           np.mean(np.abs(actual-reference[alternate][f]))))
        expected, other = np.mean(errors, axis=0)
        if expected >= other:
            raise ValueError(f"blind presentation {i+1} is not the expected delivery excerpt")
        margins.append(float(other-expected))
    return {"excerpt_frames": [REVIEW_START, LAST], "presentation_count": 4,
            "size_bytes": REVIEW.stat().st_size, "audio_segment_pcm_sha256": hashlib.sha256(clip).hexdigest(),
            "format": facts, "verified_frames_per_segment": len(ANCHORS),
            "minimum_picture_match_margin_codes": min(margins)}


def sheet(frames):
    font = ImageFont.truetype(str(FONT), 18)
    cell_w, cell_h, columns = 480, 300, 4
    image = Image.new("RGB", (columns * cell_w, math.ceil(len(frames) / columns) * cell_h), (18, 19, 23))
    artist = ImageDraw.Draw(image)
    for i, frame in enumerate(SHEET_FRAMES):
        x, y = (i % columns)*cell_w, (i // columns)*cell_h
        with Image.open(frames[frame]) as full:
            image.paste(full.resize((480, 270), Image.Resampling.LANCZOS), (x, y))
        artist.text((x+12, y+274), f"Frame {frame}", fill=(236, 238, 242), font=font)
    pending = RUNTIME / "contact-sheet.pending.png"
    image.save(pending)
    pending.replace(SHEET)


def delivered_eyes(decoded):
    geometry = read(EVIDENCE / "candidate.json")
    if geometry["scene_sha256"] != sha(TAKE):
        raise ValueError("the delivered eye sample is not from the measured scene")
    contrast = {}
    for frame in FRAMES:
        shot = geometry["rows"][str(frame)]
        with Image.open(decoded[frame]) as image:
            rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
        x0, y0, x1, y1 = map(round, shot["visor_box_px"])
        visor = float(np.median(rgb[y0:y1, x0:x1] @ LUMA))
        values = {}
        for label, eye in shot["eyes"].items():
            if eye["visible"] and eye["blur_px"] <= 3.5:
                x, y = map(round, eye["xy"])
                values[label] = float(np.median(rgb[y-4:y+5, x-4:x+5] @ LUMA) - visor)
        if not values or max(values.values()) < EYE_CONTRAST_MIN:
            raise ValueError(f"decoded frame {frame} has no readable eye against the visor")
        contrast[frame] = values
    return {"minimum_best_eye_contrast_codes": min(max(row.values()) for row in contrast.values()),
            "minimum_contrast_target_codes": EYE_CONTRAST_MIN,
            "frames_with_two_eyes_above_target": sum(sum(v >= EYE_CONTRAST_MIN for v in row.values()) >= 2
                                                     for row in contrast.values()),
            "sample": "9x9 lens-center median Y709 minus projected-visor-box median Y709",
            "threshold_source_sha256": sha(EYE_CALIBRATION),
            "decoded_reaction_frames": len(contrast), "eye_contrast_codes": contrast}


def film_travel(incumbent, candidate):
    old_rows, new_rows = (read(EVIDENCE / f"{name}.json")["rows"] for name in ("baseline", "candidate"))
    policy = read(EVIDENCE / "calibration.json")["policy"]
    observations = {}
    for frame in range(DEPART, ARRIVE+1):
        key = str(frame)
        old, new = old_rows[key], new_rows[key]
        images = []
        for source in (incumbent, candidate):
            with Image.open(source[frame]) as image:
                images.append(np.asarray(image, dtype=np.float32))
        x0, y0, x1, y1 = map(round, old["visor_box_px"])
        observations[key] = {}
        for side in old["ocular"]:
            if any(row["ocular"][side]["center_first_hit"] is None for row in (old, new)):
                raise ValueError(f"{side} eye is unmeasurable in the transfer frame {frame}")
            a = old["ocular"][side]["bounds_px"]
            b = new["ocular"][side]["bounds_px"]
            x, y = math.floor(min(a[0], b[0])), math.floor(min(a[1], b[1]))
            w, h = math.ceil(max(a[2], b[2])), math.ceil(max(a[3], b[3]))
            centers = []
            for rgb in images:
                patch = rgb[y:h, x:w]
                red, green, blue = (patch[:, :, channel] for channel in range(3))
                floor = float(np.median(rgb[y0:y1, x0:x1] @ LUMA)) + EYE_CONTRAST_MIN
                mask = ((patch @ LUMA) >= floor) & (blue-red > 14) & (green-red > 8)
                yy, xx = np.nonzero(mask)
                if len(xx) < 80:
                    raise ValueError(f"{side} eye lacks cyan pixels in the decoded frame {frame}")
                centers.append([x + float(xx.mean()), y + float(yy.mean())])
            observations[key][side] = {"incumbent_center_px": centers[0], "candidate_center_px": centers[1],
                                       "relative_px": [q-p for p,q in zip(*centers)]}

    def offset(frame):
        return np.mean([eye["relative_px"] for eye in observations[str(frame)].values()], axis=0)

    start = offset(DEPART)
    delta = offset(ARRIVE) - start
    distance = float(np.linalg.norm(delta))
    target = np.array(new_rows[str(ARRIVE)]["target_picture_direction"])
    cosine = float(delta @ target / (distance*np.linalg.norm(target))) if distance else None
    if distance < policy["travel_floor_px"] or cosine < policy["target_cosine_floor"]:
        raise ValueError(f"decoded eye travel is insufficient: {distance:.2f} px, direction cosine {cosine}")
    return {"head_relative_decoded_motion_px": distance, "target_cosine": cosine,
            "motion_curve_px": [float(np.linalg.norm(offset(f)-start)) for f in range(DEPART, ARRIVE+1)],
            "frames": observations}


def validate_take():
    facts = take_facts(VIDEO)
    if facts != expected_format(LAST):
        raise ValueError("delivery frame count, crop, or speed changed")
    incumbent, candidate = packets(SOURCE), packets(VIDEO)
    old_pcm, new_pcm = pcm(SOURCE), pcm(VIDEO)
    if not incumbent or incumbent != candidate or not old_pcm or old_pcm != new_pcm:
        raise ValueError("U10 audio packet bytes, timing, or decoded samples changed")
    src_frames, out_frames = frame_hashes(SOURCE), frame_hashes(VIDEO)
    if len(src_frames) != LAST or len(out_frames) != LAST:
        raise ValueError("frame hash sequence is incomplete")
    prefix = sum(a == b for a, b in zip(src_frames[:REACTION-1], out_frames[:REACTION-1], strict=True))
    changed = [frame for frame in FRAMES if src_frames[frame-1] != out_frames[frame-1]]
    if prefix != REACTION-1 or changed != list(FRAMES):
        raise ValueError("locked prefix or edited pictures have invalid provenance")
    return old_pcm, {"format": facts, "copied_prefix_frames": prefix,
                     "pre_ignition_match": IGNITION-1,
                     "aac_packets": len(incumbent), "pcm_sha256": hashlib.sha256(old_pcm).hexdigest(),
                     "audio_stream_identical": True, "changed_reaction_frames": changed}


def main():
    try:
        encode_take(render_rows())
        audio, delivery = validate_take()
        incumbent = decode(SOURCE, (*range(DEPART, ARRIVE+1), *ANCHORS), "incumbent")
        candidate = decode(VIDEO, (*FRAMES, *ANCHORS), "candidate")
        eye_witness = delivered_eyes(candidate)
        travel = film_travel(incumbent, candidate)
        sheet({frame: candidate[frame] for frame in SHEET_FRAMES})
        order = encode_review()
        review = verify_review(order, audio, incumbent, candidate)
        publish_key(order)
        write(EVIDENCE / "media.json", {"rc": 0, "delivery": delivery, "review": review,
              "contact_sheet_frames": SHEET_FRAMES, "eye_readability": eye_witness, "decoded_eye_travel": travel, "render_sha256": sha(EVIDENCE / "render.json"),
              "artifacts": {path.name: sha(path) for path in (TAKE, VIDEO, SHEET, REVIEW, KEY)}})
    finally:
        write(EVIDENCE / "media-commands.json", COMMANDS)


if __name__ == "__main__":
    main()
