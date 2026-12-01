"""Assemble the matched delivery and blind review from sealed render frames."""
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import APPROACH, BASE, BEATS, EDIT_FRAMES, EVIDENCE, ROOT, RUNTIME, TAKE, U3, U5, read, sha, verify_inherited, write

VIDEO = ROOT / "take.mp4"
SOURCE = U5 / "take.mp4"
REVIEW = ROOT / "REVIEW_blind.mp4"
KEY = ROOT / "KEY_operator.json"
SHEET = ROOT / "contact-sheet.png"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
CODEC = ["-c:v", "libx264", "-threads:v", "4", "-preset", "fast", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
REVIEW_START, REVIEW_END = 55, 150
REVIEW_COUNT = REVIEW_END - REVIEW_START + 1
LABELS = ("Pair 1 - A", "Pair 1 - B", "Pair 2 - A", "Pair 2 - B")
SCENES = {"U5": SOURCE, "U6": VIDEO}
LIMIT = 25 * 1024**2
PCM_BYTES_PER_FRAME = 8000


def command(args, receipt=None, *, blind=False):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if receipt is not None:
        replay = ["python3", "-B", "media.py"] if blind else args
        write(EVIDENCE / f"{receipt}.json", {"command": replay, "rc": result.returncode})
    if result.returncode:
        raise ValueError(f"{receipt or args[0]} returned {result.returncode}: {result.stderr.decode(errors='replace')[-1600:]}")
    return result.stdout


def frame_sources():
    base = read(U5 / "evidence" / "picture-sources.json")
    render = read(EVIDENCE / "render.json")
    candidate = {str(row["frame"]): row for row in render["candidate_frames"]}
    if list(map(int, candidate)) != list(EDIT_FRAMES) or render["candidate_scene_sha256"] != sha(TAKE):
        raise ValueError("the candidate render map does not match the edited range")
    final = {}
    for frame in map(str, range(1, 289)):
        old = base[frame]
        if sha(Path(old["path"])) != old["sha256"]:
            raise ValueError(f"U5 frame {frame} failed its pin")
        row = candidate.get(frame)
        if row:
            path = ROOT / row["path"]
            if (row["scene_sha256"] != render["candidate_scene_sha256"] or row["samples"] != 24
                    or "llvmpipe" not in row["renderer"].lower() or not row["motion_blur"]
                    or abs(row["shutter_frames"] - .30) > 1e-6 or sha(path) != row["files"][row["path"]]):
                raise ValueError(f"frame {frame} lacks an eligible CPU render")
            final[frame] = {"path": str(path), "sha256": sha(path), "scene_sha256": row["scene_sha256"]}
        else:
            final[frame] = old
    return base, final, render


def encode_take(sources):
    first, last = APPROACH
    splits = ",".join(f"{frame/24:.10f}" for frame in (first-1, last))
    work = RUNTIME / "splice"
    work.mkdir(exist_ok=True)
    command(FFMPEG + ["-i", str(SOURCE), "-an", "-map", "0:v:0", "-c", "copy", "-f", "segment",
                     "-segment_times", splits, "-segment_format", "mp4", "-reset_timestamps", "1",
                     str(work / "u5-%d.mp4")], "splice-source")
    part = work / "approach.mp4"
    args = FFMPEG + ["-f", "image2pipe", "-vcodec", "png", "-framerate", "24", "-threads", "2",
                     "-i", "pipe:0", "-an", "-filter_threads", "2",
                     "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                     *CODEC, "-crf", "12", "-x264-params", "repeat-headers=1",
                     "-video_track_timescale", "12288", str(part)]
    with (EVIDENCE / "approach-encode.log").open("wb") as error, subprocess.Popen(
            args, cwd=ROOT, stdin=subprocess.PIPE, stderr=error) as process:
        try:
            with process.stdin as target:
                for frame in range(first, last+1):
                    target.write(Path(sources[str(frame)]["path"]).read_bytes())
        except BrokenPipeError:
            pass
        status = process.wait()
    write(EVIDENCE / "approach-encode.json", {"command": args, "rc": status})
    if status:
        raise ValueError("failed to encode Approach")
    ffconcat = work / "take.ffconcat"
    ffconcat.write_text(f"ffconcat version 1.0\nfile u5-0.mp4\nduration {(first-1)/24:.10f}\n"
                        f"file approach.mp4\nduration {(last-first+1)/24:.10f}\nfile u5-2.mp4\n")
    output = RUNTIME / "take.pending.mp4"
    command(FFMPEG + ["-f", "concat", "-safe", "1", "-i", str(ffconcat), "-i", str(SOURCE),
                     "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-map_metadata", "-1",
                     "-movflags", "+faststart", str(output)], "take-mux")
    output.replace(VIDEO)


def assignment():
    seed = bytes.fromhex(sha(TAKE))
    pair = ("U6", "U5") if seed[0] & 1 else ("U5", "U6")
    order = (*pair, *reversed(pair))
    record = {"schema": "rp4.sn-view-u6.review-key/v1", "operator_only": True, "comparison": "X/Y 9",
              "source_frames_inclusive": [REVIEW_START, REVIEW_END],
              "segments": [{"segment": label, "take": name, "start_frame": i*REVIEW_COUNT+1}
                           for i, (label, name) in enumerate(zip(LABELS, order, strict=True))],
              "review_question": "Which GemDroid carries its body over each planted foot?",
              "response_fields": ["preferred label or tie", "deciding beat", "first visible defect"],
              "source_take_sha256": sha(SOURCE), "candidate_take_sha256": sha(VIDEO)}
    temporary = RUNTIME / "key.pending.json"
    fd = os.open(temporary, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    temporary.chmod(0o600)
    temporary.replace(KEY)
    return order


def encode_review(order):
    begin = REVIEW_START - 1
    common = f"trim=start_frame={begin}:end_frame={REVIEW_END},setpts=N/(24*TB)"
    filters = [f"[{i}:v]{common},split=2[{name}a][{name}b]" for i, name in enumerate(SCENES)]
    seen = {name: 0 for name in SCENES}
    for i, (name, label) in enumerate(zip(order, LABELS, strict=True)):
        lane = "ab"[seen[name]]
        seen[name] += 1
        filters.append(f"[{name}{lane}]drawtext=fontfile={FONT}:text={label}:fontcolor=white:"
                       f"fontsize=32:x=32:y=30:box=1:boxcolor=black@0.72:boxborderw=9[v{i}]")
    filters.append("[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]")
    filters += [f"[0:a]atrim=start_sample={begin*2000}:end_sample={REVIEW_END*2000},"
                "asetpts=N/SR/TB,aformat=sample_fmts=s16,asplit=4[a0][a1][a2][a3]",
                "[a0][a1][a2][a3]concat=n=4:v=0:a=1[a]"]
    output = RUNTIME / "review.pending.mp4"
    for crf in (18, 21, 24, 27):
        command(FFMPEG + ["-threads", "2", "-i", str(SOURCE), "-threads", "2", "-i", str(VIDEO),
                          "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                          "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", *CODEC, "-crf", str(crf),
                          "-force_key_frames", "4,8,12", "-c:a", "alac", "-sample_fmt", "s16p",
                          "-movflags", "+faststart", str(output)], f"review-encode-{crf}", blind=True)
        if output.stat().st_size <= LIMIT:
            output.replace(REVIEW)
            return
    raise ValueError("review exceeds 25 MiB")


def contact_sheet(sources):
    marks = (55, 66, 76, 86, 96, 106, 116, 126, 136, 146, 172, 190)
    width, height, margin, header, label = 576, 324, 18, 65, 36
    canvas = Image.new("RGB", (3*width+4*margin, header+4*(height+label)), "#141a1d")
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 16), "GemDroid · Approach", fill="white", font=ImageFont.truetype(str(FONT), 34))
    font = ImageFont.truetype(str(FONT), 19)
    for i, frame in enumerate(marks):
        x, y = margin + (i % 3)*(width+margin), header + (i // 3)*(height+label)
        with Image.open(sources[str(frame)]["path"]) as image:
            canvas.paste(image.convert("RGB").resize((width, height), Image.Resampling.LANCZOS), (x, y))
        captions = {66: "Right plant", 86: "Left plant", 106: "Right plant", 126: "Left plant",
                    146: "Right plant", 172: "Final plant", 190: "PLAY acquisition"}
        draw.text((x, y+height+6), f"{frame}   {captions.get(frame, 'Approach')}", fill="white", font=font)
    output = RUNTIME / "sheet.pending.png"
    canvas.save(output, compress_level=6)
    output.replace(SHEET)


def facts(path):
    stream, = json.loads(command(FFPROBE + ["-count_frames", "-select_streams", "v:0", "-show_streams",
                                         "-of", "json", str(path)]))["streams"]
    return {key: stream[key] for key in ("width", "height", "avg_frame_rate", "nb_read_frames")}


def packets(path):
    data = json.loads(command(FFPROBE + ["-select_streams", "a:0", "-show_packets",
                                       "-show_data_hash", "sha256", "-of", "json", str(path)]))["packets"]
    return [(v["pts"], v["dts"], v["duration"], v["data_hash"], v.get("side_data_list", [])) for v in data]


def pcm(path):
    return command(FFMPEG + ["-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", "48000",
                             "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"])


def frame_hashes(path):
    output = command(FFMPEG + ["-threads", "2", "-i", str(path), "-map", "0:v:0", "-an",
                             "-threads:v", "1", "-f", "framemd5", "pipe:1"])
    return [line.rsplit(b", ", 1)[-1].decode() for line in output.splitlines() if not line.startswith(b"#")]


def video_samples(path, indices):
    selection = "+".join(f"eq(n\\,{index})" for index in indices)
    raw = command(FFMPEG + ["-threads", "2", "-i", str(path), "-an", "-filter_threads", "1",
                          "-vf", f"select={selection},scale=256:144:flags=lanczos", "-fps_mode", "passthrough",
                          "-pix_fmt", "rgb24", "-threads:v", "1", "-f", "rawvideo", "pipe:1"])
    return np.frombuffer(raw, dtype=np.uint8).reshape((len(indices), 144, 256, 3))[:, 19:].astype(np.int16)


def review_images(order):
    options = {name: video_samples(path, [f-1 for f in BEATS]) for name, path in SCENES.items()}
    offsets = [i*REVIEW_COUNT + f-REVIEW_START for i in range(len(order)) for f in BEATS]
    blocks = np.split(video_samples(REVIEW, offsets), len(order))
    gaps = []
    for take, block in zip(order, blocks, strict=True):
        scores = {name: float(np.abs(block-reference).mean()) for name, reference in options.items()}
        other, = set(SCENES) - {take}
        gap = scores[other] - scores[take]
        if gap <= .10:
            raise ValueError("blind segment does not match the assigned decoded take")
        gaps.append(round(gap, 4))
    return sorted(gaps)


def cut_keyframes():
    data = command(FFPROBE + ["-skip_frame", "nokey", "-select_streams", "v:0", "-show_frames",
                             "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(VIDEO)])
    found = {round(float(v["best_effort_timestamp_time"])*24)+1 for v in json.loads(data)["frames"]}
    expected = {frame for frame, _ in verify_inherited()["markers"]}
    if not expected <= found:
        raise ValueError("original delivery cuts changed")
    return sorted(expected)


def rgb(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.int16)


def actor_patch_changes(first, second, earlier, later):
    free = "left" if earlier["support"] == "right" else "right"
    reports = {}
    for name in ("chest", "right_shoulder", "left_shoulder", f"{free}_elbow"):
        x, y = map(round, (np.array(earlier["landmarks_px"][name]) + np.array(later["landmarks_px"][name]))/2)
        patch = (slice(max(0, y-44), max(0, y+44)), slice(max(0, x-44), max(0, x+44)))
        a, b = first[patch], second[patch]
        if not a.size:
            raise ValueError(f"missing visible witness at frame {earlier['frame']} for {name}")
        reports[name] = float(np.abs(a-b).mean())
    return reports


def picture_validations(base, final, render):
    scene = read(EVIDENCE / "scene-check.json")
    witnesses = {row["frame"]: row for row in scene["hero"]["incumbent"]}
    candidate = {row["frame"]: row for row in scene["hero"]["candidate"]}
    controls = {row["frame"]: row for row in render["control_frames"]}
    thresholds, changes = {}, {}
    rendered = {row["frame"]: row for row in render["candidate_frames"]}
    frozen = {row["frame"]: row for row in scene["hero"]["frozen_incumbent"]}
    for frame in BEATS:
        original = rgb(base[str(frame)]["path"])
        control = controls[frame]
        path = ROOT / control["path"]
        if sha(path) != control["files"][control["path"]]:
            raise ValueError(f"frozen control frame {frame} changed")
        differences = actor_patch_changes(original, rgb(path), witnesses[frame], frozen[frame])
        thresholds[frame] = {name: max(.75, min(3., value*.25)) for name, value in differences.items()}
    write(EVIDENCE / "image-calibration.json", {"minimum_patch_mean_rgb_code_delta": thresholds,
                                               "source_scene_sha256": sha(BASE)})
    for frame in BEATS:
        original = rgb(base[str(frame)]["path"])
        changes[frame] = actor_patch_changes(original, rgb(final[str(frame)]["path"]), witnesses[frame], candidate[frame])
    beats = sum(changes[frame]["chest"] >= thresholds[frame]["chest"]
                and max(changes[frame][key] - thresholds[frame][key] for key in changes[frame] if key != "chest") >= 0
                for frame in BEATS)
    if beats < 3:
        raise ValueError(f"render misses the projected chest/arm changes: {changes}")
    eyes = {}
    for shot, bounds, minimum in (("Notice", (1, 54), 300), ("Approach", APPROACH, 850)):
        passing = 0
        for frame in range(bounds[0], bounds[1]+1):
            values = []
            for side in ("left", "right"):
                if frame in rendered:
                    root = ROOT
                    row = rendered[frame]
                else:
                    root = U3
                    row = read(root / ".runtime" / "delivery" / f"{frame:04d}.json")
                relative = f".runtime/mattes/eye-{side}-{frame:04d}.png"
                path = root / relative
                if sha(path) != row["files"][relative]:
                    raise ValueError(f"eye matte digest failure at {frame} {side}")
                with Image.open(path) as image:
                    image_data = np.asarray(image.convert("L"))
                if image_data.shape != (1080, 1920):
                    raise ValueError(f"eye raster mismatch at {frame} {side}")
                values.append(int(np.count_nonzero(image_data >= 128)))
            passing += min(values) >= minimum
        total = bounds[1]-bounds[0]+1
        if passing/total < .95:
            raise ValueError(f"{shot} binocular raster gate: {passing}/{total}")
        eyes[shot] = {"passing": passing, "frames": total}
    return {"upper_body_changed_beats": beats, "patch_changes": changes, "rendered_joint_eye_coverage": eyes}


def verify(order, picture):
    original, candidate = packets(SOURCE), packets(VIDEO)
    take, review = facts(VIDEO), facts(REVIEW)
    excerpt = pcm(SOURCE)[(REVIEW_START-1)*PCM_BYTES_PER_FRAME:REVIEW_END*PCM_BYTES_PER_FRAME]
    if (take != {"width": 1920, "height": 1080, "avg_frame_rate": "24/1", "nb_read_frames": "288"}
            or review != {"width": 1920, "height": 1080, "avg_frame_rate": "24/1", "nb_read_frames": str(4*REVIEW_COUNT)}
            or not original or original != candidate or len(excerpt) != REVIEW_COUNT*PCM_BYTES_PER_FRAME
            or pcm(REVIEW) != excerpt*4 or REVIEW.stat().st_size > LIMIT or KEY.stat().st_mode & 0o077):
        raise ValueError("format, packet or blind-review invariant failed")
    u5, u6 = frame_hashes(SOURCE), frame_hashes(VIDEO)
    a, b = APPROACH
    if len(u5) != 288 or len(u6) != 288 or u5[:a-1] != u6[:a-1] or u5[b:] != u6[b:]:
        raise ValueError("non-Approach decoded pictures changed")
    if any(u5[f-1] == u6[f-1] for f in BEATS):
        raise ValueError("candidate picture uses an unchanged upper-body witness")
    with Image.open(SHEET) as img:
        img.verify()
    return {"rc": 0, "take": take, "review": review, "identical_aac_packets": len(original),
            "identical_non_approach_decoded_frames": (a-1)+(288-b),
            "review_bytes": REVIEW.stat().st_size, "review_sample_count_per_segment": len(excerpt)//4,
            "review_match_margins_rgb_codes_sorted": review_images(order), "cut_keyframes": cut_keyframes(),
            "candidate_scene_sha256": sha(TAKE), "source_take_sha256": sha(SOURCE),
            "files": {p.name: sha(p) for p in (VIDEO, REVIEW, SHEET, KEY)}, **picture}


def main():
    old, new, render = frame_sources()
    write(EVIDENCE / "picture-sources.json", new)
    encode_take(new)
    order = assignment()
    encode_review(order)
    contact_sheet(new)
    write(EVIDENCE / "media.json", verify(order, picture_validations(old, new, render)))


if __name__ == "__main__":
    main()
