"""Package and verify the regular take, comparison images and operator-only blind review."""
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
EVIDENCE = ROOT / "evidence"
BEAUTY = RUNTIME / "beauty"
COVERAGE = EVIDENCE / "coverage"
BEFORE = ROOT.parent / "view-u1" / "take.mp4"
SOUND = ROOT.parent / "sound" / "take.mp4"
TAKE = ROOT / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
KEY = ROOT / "KEY_operator.json"
FRAME_COUNT = 288
SIZE = (1920, 1080)
FPS = 24
SOURCE_SECONDS = FRAME_COUNT / FPS
SOUND_SAMPLES = 576000
GROUPS = ("head", "visor", "eye-right", "eye-left", "dome-aov")
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror"]
COLOR = ["-colorspace", "bt709", "-color_primaries", "bt709",
         "-color_trc", "bt709", "-color_range", "tv"]
ENCODE = ["-c:v", "libx264", "-threads", "4", "-preset", "fast", "-crf", "12",
          "-pix_fmt", "yuv420p", *COLOR, "-video_track_timescale", "24000"]
CUTS = (55, 203, 222, 240)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, obj):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    pending.replace(path)


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def shot_camera(frame):
    names = ("CINE A · Notice", "CINE B · Approach", "CINE C · Contact",
             "CINE D · Ignition", "CINE E · Reaction")
    return names[sum(frame >= cut for cut in CUTS)]


def render_rows(require_all):
    rows = {}
    scene_sha = digest(ROOT / "take.blend")
    for line in (EVIDENCE / "render-frames.jsonl").read_text().splitlines():
        row = json.loads(line)
        frame = row["frame"]
        if not 1 <= frame <= FRAME_COUNT or frame in rows:
            raise ValueError(f"unexpected or repeated render frame {frame}")
        nominal = {str(rendered.relative_to(ROOT)) for rendered in frame_sources(frame)}
        if (set(row["files"]) != nominal or row["scene_sha256"] != scene_sha
                or row["camera"] != shot_camera(frame) or row["samples"] != 24
                or "llvmpipe" not in row["renderer"] or not row["motion_blur"]
                or abs(row["shutter_frames"] - .30) > 1e-5):
            raise ValueError(f"unexpected render provenance for frame {frame}")
        for file, hash_value in row["files"].items():
            if digest(ROOT / file) != hash_value:
                raise ValueError(f"render hash mismatch for {file}")
        rows[frame] = row
    if require_all and set(rows) != set(range(1, FRAME_COUNT + 1)):
        raise ValueError(f"only {len(rows)} of {FRAME_COUNT} render receipts")
    return rows


def frame_sources(frame):
    return [BEAUTY / f"{frame:04d}.png", *(COVERAGE / f"{group}-{frame:04d}.png" for group in GROUPS)]


def package_take():
    render_rows(require_all=True)
    pending = RUNTIME / "take.pending.mp4"
    at_cut = ",".join(f"{(f - 1) / FPS:.9f}" for f in CUTS)
    command = FFMPEG + [
        "-y", "-threads", "2", "-framerate", str(FPS), "-start_number", "1",
        "-i", str(BEAUTY / "%04d.png"), "-i", str(SOUND), "-filter_threads", "2",
        "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        *ENCODE, "-force_key_frames", at_cut, "-c:a", "copy", "-movflags", "+faststart", str(pending),
    ]
    run(command)
    pending.replace(TAKE)
    save_json(EVIDENCE / "take-encode.json", {"command": command, "rc": 0,
                                               "take_sha256": digest(TAKE)})


def decode_audio(path):
    return run(FFMPEG + ["-i", str(path), "-map", "0:a:0", "-vn",
                         "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"],
               stdout=subprocess.PIPE).stdout


def native_audio():
    audio = decode_audio(SOUND)
    samples = SOUND_SAMPLES * 4
    if len(audio) < samples or len(audio) - samples > 4096:
        raise ValueError(f"unexpected duration of decoded locked audio: {len(audio)} bytes")
    return audio[:samples]


def package_review():
    choices = [BEFORE, TAKE]
    if secrets.randbits(1):
        choices.reverse()
    paths = []
    filter_text = (f"drawtext=fontfile={FONT_PATH}:text={{letter}}:"
                   "fontsize=43:fontcolor=white:box=1:boxcolor=black@0.68:boxborderw=10:"
                   "x=30:y=28:enable='lt(n,24)'")
    for label, source in zip(("X", "Y"), choices):
        target = RUNTIME / f"review-{label}.mp4"
        command = FFMPEG + [
            "-y", "-threads", "2", "-i", str(source), "-filter_threads", "2",
            "-map", "0:v:0", "-an", "-map_metadata", "-1",
            "-vf", filter_text.format(letter=label), *ENCODE, str(target),
        ]
        run(command)
        paths.append(target)
    concat = RUNTIME / "review.ffconcat"
    concat.write_text("ffconcat version 1.0\n" + "".join(f"file {path.name}\n" for path in paths))
    pcm = RUNTIME / "review.pcm"
    repeated = native_audio() * 2
    pcm.write_bytes(repeated)
    pending = RUNTIME / "review.pending.mp4"
    command = FFMPEG + [
        "-y", "-f", "concat", "-safe", "1", "-i", str(concat),
        "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", str(pcm),
        "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
        "-c:v", "copy", "-c:a", "alac", "-movflags", "+faststart", str(pending),
    ]
    run(command)
    if decode_audio(pending) != repeated:
        raise ValueError("blind audio segments do not match the locked source")
    key_pending = RUNTIME / "operator-key.pending"
    descriptor = os.open(key_pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump({"schema": "rp4.sn-view-u1b.blind-key/v1",
                   "assignment": {label: path.parent.name + "/take.mp4"
                                  for label, path in zip(("X", "Y"), choices)},
                   "review_sha256": digest(pending)}, stream, indent=2)
        stream.write("\n")
    pending.replace(REVIEW)
    key_pending.replace(KEY)
    for path in [pcm, concat, *paths]:
        path.unlink()
    save_json(EVIDENCE / "review-encode.json", {
        "encoder": "ffmpeg/libx264", "filter": filter_text, "segment_frames": FRAME_COUNT,
        "source_video_order": "KEY_operator.json", "assembly_command": command, "rc": 0,
        "locked_source_pcm_sha256": hashlib.sha256(repeated[:len(repeated) // 2]).hexdigest(),
    })


def video_frames(path, wanted):
    selections = "+".join(f"eq(n,{frame - 1})" for frame in wanted)
    data = run(FFMPEG + ["-threads", "3", "-i", str(path), "-map", "0:v:0", "-an",
                         "-filter_threads", "2", "-vf", f"select='{selections}'",
                         "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-threads", "2",
                         "-f", "rawvideo", "pipe:1"], stdout=subprocess.PIPE).stdout
    frame_size = math.prod(SIZE) * 3
    if len(data) != frame_size * len(wanted):
        raise ValueError(f"decoded {len(data)} bytes while extracting comparison images")
    return {frame: Image.frombytes("RGB", SIZE, data[index * frame_size:(index + 1) * frame_size])
            for index, frame in enumerate(wanted)}


def sheet(entries, columns, width, path):
    font = ImageFont.truetype(FONT_PATH, max(15, width // 35))
    height = round(width * SIZE[1] / SIZE[0])
    gap, label_height = 12, font.size + 18
    rows = math.ceil(len(entries) / columns)
    image = Image.new("RGB", (gap + columns * (width + gap),
                             gap + rows * (height + label_height + gap)), "#10171d")
    draw = ImageDraw.Draw(image)
    for index, (label, frame) in enumerate(entries):
        row, column = divmod(index, columns)
        x = gap + column * (width + gap)
        y = gap + row * (height + label_height + gap)
        image.paste(frame.resize((width, height), Image.Resampling.LANCZOS), (x, y))
        draw.text((x + 3, y + height + 5), label, "#f3f6f8", font=font)
    image.save(path)


def package_stills():
    selection = {
        29: "Notice", 127: "Approach", 145: "Eyes", 150: "Head", 156: "Torso",
        181: "Gaze hold", 215: "Contact", 219: "CRT on", 232: "Ignition",
        240: "Reaction cut", 259: "Reaction", 288: "Settle",
    }
    folders = {
        "notice": (29,),
        "approach": (127, 145, 181),
        "reaction": (240, 259),
    }
    before = video_frames(BEFORE, sorted({f for frames in folders.values() for f in frames}))
    after = video_frames(TAKE, sorted(selection))
    sheet([(f"{label} · frame {frame}", after[frame]) for frame, label in selection.items()],
          3, 512, ROOT / "contact-sheet.png")
    for shot, frames in folders.items():
        entries = []
        for frame in frames:
            entries.extend([(f"View U1 · frame {frame}", before[frame]),
                            (f"View U1B · frame {frame}", after[frame])])
        sheet(entries, 2, 768, ROOT / f"before-after-{shot}.png")
        for frame in frames:
            before[frame].save(ROOT / f"before-{shot}-{frame:04d}.png")
            after[frame].save(ROOT / f"after-{shot}-{frame:04d}.png")


def probe(path, entries, *extra):
    command = ["ffprobe", "-v", "error", *extra, "-show_entries", entries, "-of", "json", str(path)]
    return json.loads(run(command, stdout=subprocess.PIPE).stdout)


def audio_packets(path):
    return probe(path, "stream=codec_name,time_base,sample_rate,channels,extradata_hash:"
                 "packet=pts,dts,duration,size,data_hash", "-select_streams", "a:0",
                 "-show_packets", "-show_streams", "-show_data_hash", "sha256")


def video_probe(path, frames):
    streams = probe(path, "stream=codec_name,codec_type,width,height,pix_fmt,r_frame_rate,"
                    "avg_frame_rate,start_time,duration,nb_frames,nb_read_frames",
                    "-count_frames")["streams"]
    if [stream["codec_type"] for stream in streams] != ["video", "audio"]:
        raise ValueError(f"unexpected stream layout in {path.name}")
    video, audio = streams
    if ((video["width"], video["height"]) != SIZE
            or (video["avg_frame_rate"], video["r_frame_rate"]) != ("24/1", "24/1")
            or int(video["nb_read_frames"]) != frames or float(video["start_time"]) != 0
            or abs(float(video["duration"]) - frames / FPS) > 1e-6
            or abs(float(audio["duration"]) - frames / FPS) > 1e-6):
        raise ValueError(f"unexpected decode geometry or timing in {path.name}: {streams}")
    return streams


def raw_decode(path, size, start=0):
    command = FFMPEG + ["-threads", "3"]
    if start:
        command += ["-ss", str(start)]
    command += ["-i", str(path), "-map", "0:v:0", "-an", "-filter_threads", "2",
                "-vf", f"scale={size[0]}:{size[1]}:in_color_matrix=bt709,format=rgb24",
                "-pix_fmt", "rgb24", "-threads", "2", "-f", "rawvideo", "pipe:1"]
    return subprocess.Popen(command, stdout=subprocess.PIPE)


def read_rgb(stream, size):
    data = stream.read(math.prod(size) * 3)
    if len(data) != math.prod(size) * 3:
        raise ValueError("incomplete decoded RGB frame")
    return np.frombuffer(data, dtype=np.uint8).reshape(size[1], size[0], 3)


def finish_reader(process):
    extra = process.stdout.read(1)
    process.stdout.close()
    rc = process.wait()
    if extra or rc:
        raise ValueError(f"unexpected decode tail or rc {rc}")


def clear_reader(process):
    if process.poll() is None:
        process.terminate()
    process.stdout.close()
    process.wait()


def verify_take_pixels(release_occlusion):
    decoder = raw_decode(TAKE, SIZE)
    counts = {group: 0 for group in GROUPS}
    worst = {"frame_rgb_mae": 0.0, "head_rgb_mae": 0.0, "dome_uncovered_fraction": 0.0,
             "visible_eye_center_gap_px": 0.0}
    per_frame = []
    eye_occlusion_frames = {}
    try:
        for frame in range(1, FRAME_COUNT + 1):
            pixels = read_rgb(decoder.stdout, SIZE)
            paths = frame_sources(frame)
            with Image.open(paths[0]) as source:
                if source.size != SIZE or source.mode != "RGB":
                    raise ValueError(f"unexpected beauty format in frame {frame}")
                absolute = np.abs(pixels.astype(np.int16) - np.asarray(source))
            mattes = {}
            for group, path in zip(GROUPS, paths[1:]):
                with Image.open(path) as mask:
                    if mask.size != SIZE or mask.mode != "L":
                        raise ValueError(f"unexpected mask format for {path.name}")
                    mattes[group] = np.asarray(mask) > 10
            areas = {group: int(mask.sum()) for group, mask in mattes.items()}
            for group, area in areas.items():
                counts[group] += area > 0
            if frame < 203 or frame >= 240:
                if min(areas["head"], areas["visor"], areas["dome-aov"]) < 100:
                    raise ValueError(f"missing character coverage in frame {frame}: {areas}")
                if areas["eye-right"] + areas["eye-left"] < 60:
                    witness = release_occlusion.get(str(frame), {}).get("eyes", {})
                    blocked = {f"eye-{side.lower()}" for side, eye in witness.items()
                               if eye["all_samples_blocked"]}
                    if not blocked or any(not areas[group] and group not in blocked
                                          for group in ("eye-right", "eye-left")):
                        raise ValueError(f"missing eye coverage in frame {frame}: {areas}")
                    eye_occlusion_frames[frame] = sorted(blocked)
            union = np.logical_or.reduce([mattes[group] for group in GROUPS[:-1]])
            whole = float(absolute.mean())
            group_error = float(absolute[union].mean()) if union.any() else 0.0
            if whole > 4.0 or group_error > 7.0:
                raise ValueError(f"decoded frame {frame} does not match beauty RGB ({whole}, {group_error})")
            uncovered = 0.0
            if areas["dome-aov"] >= 100:
                bitmap = Image.fromarray(mattes["head"].astype(np.uint8) * 255)
                neighborhood = np.asarray(bitmap.filter(ImageFilter.MaxFilter(5))) > 0
                uncovered = float((mattes["dome-aov"] & ~neighborhood).sum() / areas["dome-aov"])
                if uncovered > .12:
                    raise ValueError(f"dome and head coverage disagree in frame {frame}: {uncovered}")
            facts = json.loads((ROOT / "facts" / f"{frame:04d}.json").read_text())
            gaps = []
            for side in ("Right", "Left"):
                group = f"eye-{side.lower()}"
                x, y = facts["eyes"][side]["lens_center_image_xy"]
                if areas[group] >= 40 and 0 <= x <= 1 and 0 <= y <= 1:
                    rows, columns = np.nonzero(mattes[group])
                    distance = float(np.hypot(columns + .5 - x * SIZE[0],
                                              rows + .5 - y * SIZE[1]).min())
                    if distance > 60:
                        raise ValueError(f"projected {side} eye misses rendered mask at frame {frame}")
                    gaps.append(distance)
            values = {"frame_rgb_mae": whole, "head_rgb_mae": group_error,
                      "dome_uncovered_fraction": uncovered,
                      "visible_eye_center_gap_px": max(gaps, default=0.0)}
            for key, value in values.items():
                worst[key] = max(worst[key], value)
            per_frame.append({"frame": frame, "matte_pixels": areas, **values})
        finish_reader(decoder)
    finally:
        clear_reader(decoder)
    return {"nonzero_coverage_frames": counts, "verified_eye_occlusion_frames": eye_occlusion_frames,
            "max": worst, "frames": per_frame}


def verify_blind_pixels():
    if KEY.stat().st_mode & 0o077:
        raise ValueError("operator key permission is not private")
    key = json.loads(KEY.read_text())
    choices = key["assignment"]
    available = {"view-u1/take.mp4": BEFORE, "view-u1b/take.mp4": TAKE}
    if set(choices) != {"X", "Y"} or set(choices.values()) != set(available) or digest(REVIEW) != key["review_sha256"]:
        raise ValueError("review and operator key do not match")
    size = (480, 270)
    review = raw_decode(REVIEW, size)
    worst = 0.0
    try:
        for slot in ("X", "Y"):
            source = raw_decode(available[choices[slot]], size)
            try:
                for index in range(FRAME_COUNT):
                    origin = read_rgb(source.stdout, size)
                    copy = read_rgb(review.stdout, size)
                    if index < 24:
                        # Exclude only the corner that contains the review label.
                        origin, copy = origin[30:, :, :], copy[30:, :, :]
                    error = float(np.abs(origin.astype(np.int16) - copy).mean())
                    if error > 3.0:
                        raise ValueError("review segment differs from a keyed source frame")
                    worst = max(worst, error)
                finish_reader(source)
            finally:
                clear_reader(source)
        finish_reader(review)
    finally:
        clear_reader(review)
    return worst


def verify_calibration(evidence):
    report = json.loads((EVIDENCE / "front-render.json").read_text())
    scene = json.loads((evidence / "scene.json").read_text())
    neutral = scene["checks"]["neutral"]
    size = 768
    scale = 1.05
    paths = ["front-calibration.png", *(f".runtime/front-{group}-0001.png" for group in GROUPS)]
    if (report["scene_sha256"] != digest(ROOT / "take.blend")
            or "llvmpipe" not in report["renderer"]
            or report["size_px"] != [size, size] or report["ortho_scale_m"] != scale
            or report["rest_head_yaw_deg"] != 0 or set(report["files"]) != set(paths)):
        raise ValueError("front render receipt has invalid provenance")
    for path in paths:
        if report["files"][path] != digest(ROOT / path):
            raise ValueError(f"front render file differs from receipt: {path}")
    center = np.array(neutral["center_m"])
    delta = np.array(neutral["visor_center_m"]) - center
    x = size / 2 + size / scale * float(delta @ np.array(neutral["sagittal_normal_world"]))
    y = size / 2 - size / scale * float(delta @ np.array(neutral["up_world"]))
    if np.hypot(x - report["visor_xy_px"][0], y - report["visor_xy_px"][1]) > .01:
        raise ValueError("front render and independently replayed visor projection disagree")

    def mask(group):
        with Image.open(ROOT / f".runtime/front-{group}-0001.png") as image:
            if image.size != (size, size) or image.mode != "L":
                raise ValueError(f"front calibration {group} has invalid format")
            return np.asarray(image) > 10

    with Image.open(ROOT / "front-calibration.png") as image:
        if image.size != (size, size):
            raise ValueError("front calibration image has invalid size")
        image.verify()
    rows, columns = np.nonzero(mask("dome-aov"))
    if len(rows) < 10000:
        raise ValueError("front calibration dome silhouette missing")
    silhouette_center = [(float(columns.min()) + float(columns.max()) + 1) / 2,
                         (float(rows.min()) + float(rows.max()) + 1) / 2]
    distance = math.dist(silhouette_center, (x, y))
    eye_areas = {side: int(mask(f"eye-{side}").sum()) for side in ("right", "left")}
    if distance > 4.0 or not mask("visor")[int(y), int(x)] or min(eye_areas.values()) < 100:
        raise ValueError(f"front face calibration rejected at {distance:.4f} px; eye pixels {eye_areas}")
    return {"visor_xy_px": [x, y], "silhouette_center_xy_px": silhouette_center,
            "offset_px": distance, "limit_px": 4.0, "eye_mask_pixels": eye_areas}


def verify(target):
    calibration = verify_calibration(target.parent)
    scene = json.loads((target.parent / "scene.json").read_text())
    release_occlusion = scene["checks"]["gaze_release_eye_occlusion"]["release_frames"]
    frame_rows = render_rows(require_all=True)
    take_streams = video_probe(TAKE, FRAME_COUNT)
    review_streams = video_probe(REVIEW, FRAME_COUNT * 2)
    sound_packets = audio_packets(SOUND)
    if audio_packets(TAKE) != sound_packets:
        raise ValueError("take AAC packet data or timestamps differ from locked sound")
    if decode_audio(TAKE) != decode_audio(SOUND):
        raise ValueError("take audio differs from the locked sound after decoding")
    repeated = native_audio() * 2
    if decode_audio(REVIEW) != repeated:
        raise ValueError("review audio is not an exact repetition of the locked source")
    keyframe_rows = probe(TAKE, "frame=key_frame", "-select_streams", "v:0", "-show_frames")["frames"]
    keyframes = {index for index, row in enumerate(keyframe_rows, start=1) if row["key_frame"]}
    if not set(CUTS) <= keyframes:
        raise ValueError("locked cuts are missing from take keyframes")
    take_receipt = json.loads((EVIDENCE / "take-encode.json").read_text())
    if take_receipt["take_sha256"] != digest(TAKE):
        raise ValueError("encode receipt points to another take")
    for path in [ROOT / "contact-sheet.png", *(ROOT / f"before-after-{shot}.png" for shot in ("notice", "approach", "reaction"))]:
        with Image.open(path) as image:
            image.verify()
    save_json(target, {
        "status": "PASS", "take_streams": take_streams, "review_streams": review_streams,
        "front_calibration": calibration,
        "aac_packets_identical": len(sound_packets["packets"]), "cut_keyframes": list(CUTS),
        "review_repeated_samples_per_channel": SOUND_SAMPLES,
        "review_max_rgb_mae": verify_blind_pixels(),
        "render_and_decode": verify_take_pixels(release_occlusion),
        "render_seconds": round(sum(row["seconds"] for row in frame_rows.values()), 3),
        "renderer": sorted({row["renderer"] for row in frame_rows.values()}),
    })


def main():
    command, = sys.argv[1:]
    if command == "package":
        package_take()
        package_review()
        package_stills()
    elif command == "verify":
        evidence = Path(os.environ.get("RP4_CHECK_EVIDENCE", EVIDENCE)).resolve()
        if evidence != EVIDENCE and RUNTIME not in evidence.parents:
            raise ValueError("media verification receipt must stay inside the unit")
        target = evidence / "media.json"
        try:
            verify(target)
        except (ValueError, subprocess.CalledProcessError) as exc:
            save_json(target, {"status": "REJECT", "check": "media.provenance_or_decode",
                               "detail": str(exc)})
            sys.exit(1)
    else:
        raise ValueError("usage: media.py package|verify")


if __name__ == "__main__":
    main()
