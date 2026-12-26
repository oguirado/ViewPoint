#!/usr/bin/env python3
"""SN-C-EPISODE · episode adapter on fixtures. This is the normal entry point.

    python3 -B episode.py resolve  --shot-list fixture/shot-list.json --out fixture/assemble-resolved.json
    python3 -B episode.py bind     --resolved fixture/assemble-resolved.json --intent fixture/edit.json
                                    --out fixture/episode-bound.json
    python3 -B episode.py render   --bound fixture/episode-bound.json --out out
    python3 -B episode.py reopen   --bound fixture/episode-bound.json --out out
    python3 -B episode.py conform  --bound fixture/episode-bound.json --out out
    python3 -B episode.py verify   --bound fixture/episode-bound.json --out out
    python3 -B episode.py package  --bound fixture/episode-bound.json --out out
    python3 -B episode.py pipeline · gate positive · controls · manifest

Exit 0 is accepted, 1 is one refusal as JSON (reason, retry_when, next_command), 2 is a harness error.
Blender only ever runs through scope.py: CPU software GL, 6G/8G/zero swap, CPUs 0-15, read-only outside this lane.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import episode_bind as B  # noqa: E402
import scope as host  # noqa: E402

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parents[1]
ASSET_DB = LANES / "studio-next" / "asset-db"
RUNNER = LANES / "studio-next" / "review-protocol" / "rp_review.py"
FIXTURE, OUT, EVIDENCE, CONTROLS, REVIEW = (ROOT / name for name in ("fixture", "out", "evidence", "controls", "review"))
ACTION_CONTRACT = ROOT / "action-contract.json"
CRT_OFF_REFERENCE = FIXTURE / "calibration" / "crt-off.json"
HISTORICAL_BOUND_SHA = "f87a7c1a8156fa984b252afc9a3d6b6cb53227abc84232b75ccb6c383a58ac2b"
REVIEW_INPUTS = (
    ("historical Astra review", "314e31f3b9722737d1315e813b0cc867d1cd650453310aca3cd76c90245cee13",
     LANES / "REV-studio-next/episode-adapter.1953/review.json"),
    ("current Astra blocking review", "2aa7e241d0fa5432404c69b8a5f48d77fde83406aa424e8245ef97c6603ddfbd",
     LANES / "REV-studio-next/episode-adapter/review.json"),
    ("latest Astra blocking review", "b1645b4abf09a5403e160c1a84ae21a4eb0b968bc51a19ca0977f14665e4e746",
     LANES / "REV-studio-next/episode-adapter/review.json"),
)
BLENDER = ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec", "-noaudio", "--python-exit-code", "2"]
FACTORY_ENTRY = LANES / "GEM-PIPELINE-PREP" / "render_blender.py"
SAMPLES, THREADS = 64, 8
MATCH_MAD, MATCH_FRAME_MAD, MATCH_MARGIN = 5.0, 10.0, 2.0
SCREEN_RISE = 25.0
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
       "PYTHONHASHSEED": "0", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
    os.environ.pop(name, None)
COMMANDS = []


class Refused(Exception):
    def __init__(self, reason, detail="", retry_when="after correcting the recorded inputs",
                 next_command=("check.sh", "positive")):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason, self.detail, self.retry_when, self.next_command = reason, str(detail), retry_when, list(next_command)


def need(condition, reason, detail="", **options):
    if not condition:
        raise Refused(reason, detail, **options)


def document(path):
    return B.document(path)


def writable(path):
    """Reject aliases and paths outside the lane before a caller can mutate them."""
    path = Path(os.path.abspath(path))
    need(path != ROOT and path.is_relative_to(ROOT), "write_surface_escape", path)
    need(path.resolve() == path, "write_surface_alias", path)
    need(not path.is_file() or path.stat().st_nlink == 1, "write_surface_alias", path)
    return path


def writable_tree(path):
    path = writable(path)
    for directory, folders, files in os.walk(path):
        for name in folders + files:
            child = Path(directory) / name
            need(not child.is_symlink(), "write_surface_alias", child)
            need(not child.is_file() or child.stat().st_nlink == 1, "write_surface_alias", child)
    return path


def bound_shots(bound):
    shots = bound["shots"]
    ids = [shot["id"] for shot in shots]
    need(ids and all(isinstance(name, str) and name.strip() and name not in (".", "..")
                     and "/" not in name and "\x00" not in name for name in ids) and len(ids) == len(set(ids)),
         "invalid_shot_id", ids)
    return shots


def write(path, data):
    path = writable(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(B.canonical(data))


def command(argv, expected=0):
    argv = [str(item) for item in argv]
    done = subprocess.run(argv, cwd=ROOT, env=ENV, capture_output=True)
    COMMANDS.append({"argv": argv, "rc": done.returncode})
    if done.returncode != expected:
        tail = (done.stderr + done.stdout).decode(errors="replace")[-1500:]
        if done.returncode == 1 and expected == 0:
            try:
                refusal = json.loads(done.stderr)
                raise Refused(refusal["reason"], refusal.get("detail", ""))
            except (ValueError, KeyError):
                pass
        raise RuntimeError(f"expected rc {expected}, got {done.returncode}: {' '.join(argv[:6])}\n{tail}")
    return done.stdout


def runner(verb, *options, expected=0):
    return json.loads(command(["/usr/bin/python3", "-IB", RUNNER, verb, *options], expected))


def options(argv, *flags):
    need(all(argv.count(flag) == 1 and argv.index(flag) + 1 < len(argv) for flag in flags), "invalid_arguments", flags,
         next_command=("episode.py", *flags))
    return {flag: writable(argv[argv.index(flag) + 1]) if flag == "--out"
            else Path(argv[argv.index(flag) + 1]).resolve() for flag in flags}


def entry_point():
    return {"shot_script": B.pin(ROOT / "episode_shot.py"), "blender": BLENDER,
            "python": "--python episode_shot.py -- <shot>/settings.json", "samples": SAMPLES, "threads": THREADS,
            "scope": {"MemoryHigh": "6G", "MemoryMax": "8G", "MemorySwapMax": "0", "cpus": "0-15", "gl": "llvmpipe"}}


def entry_is_current(bound):
    need(sha_file(ROOT / "episode_shot.py") == bound["entry_point"]["shot_script"]["sha256"], "adapter_changed",
         "episode_shot.py differs from the script the episode was bound to")


# ------------------------------------------------------------------ resolve and bind

def resolve(argv):
    flags = options(argv, "--shot-list", "--out")
    shot_list, target = flags["--shot-list"], flags["--out"]
    catalogue = B.Catalogue(ASSET_DB)
    raw = command(["/usr/bin/python3", "-B", catalogue.script, "assemble", shot_list])
    resolved = json.loads(raw)
    need(resolved.get("schema") == B.RESOLVED, "resolved_schema", target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return {"status": "RESOLVED", "shots": [shot["id"] for shot in resolved["shots"]], "out": str(target),
            "sha256": sha_file(target)}


def bind(argv):
    flags = options(argv, "--resolved", "--intent", "--out")
    bound = B.bind(flags["--resolved"], flags["--intent"], B.Catalogue(ASSET_DB), entry_point())
    write(flags["--out"], bound)
    return {"status": "BOUND", "shots": [shot["id"] for shot in bound["shots"]], "total_edit_frames": bound["total_edit_frames"],
            "recorded_frames": sum(shot["source"]["record_out"] - shot["source"]["record_in"] + 1 for shot in bound["shots"]),
            "cues": len(bound["cues"]), "out": str(flags["--out"]), "sha256": sha_file(flags["--out"])}


# ------------------------------------------------------------------ scoped Blender

def scope_preflight(phase):
    writable_tree(EVIDENCE)
    writable_tree(ROOT / ".runtime" / phase)


def check_admission():
    next_command = ("./check.sh", "positive", "--rebuild")
    need(not host.night(), "toro_window", retry_when="at or after 08:45 Europe/Madrid", next_command=next_command)
    admission = host.admission()
    headroom = admission["post_reservation_headroom_bytes"]
    need(headroom >= admission["minimum_headroom_bytes"], "ram_admission_hold", f"{headroom} bytes after reservations",
         retry_when="when post-reservation headroom is at least 20 GiB", next_command=next_command)


def scope(phase, plan):
    scope_preflight(phase)
    path = EVIDENCE / "plans" / f"{phase}.json"
    write(path, plan)
    argv = ["/usr/bin/python3", "-B", ROOT / "scope.py", phase, path]
    # The scope launcher needs the user bus; the minimal environment above is for the commands inside it.
    done = subprocess.run([str(item) for item in argv], cwd=ROOT, env=dict(os.environ, **ENV), capture_output=True)
    COMMANDS.append({"argv": [str(item) for item in argv], "rc": done.returncode})
    if done.returncode:
        try:
            answer = json.loads(done.stdout)
        except ValueError:
            answer = {"reason": "harness_error", "detail": done.stderr.decode(errors="replace")[-800:]}
        if done.returncode == 1 and answer.get("reason") != "harness_error":
            raise Refused(answer["reason"], answer.get("detail", ""), answer.get("retry_when", "after 08:45 Europe/Madrid and RAM admission"),
                          tuple(answer.get("next_command", ())))
        raise RuntimeError(f"scope {phase} returned {done.returncode}: {answer}")
    return document(EVIDENCE / f"scope_{phase}.json"), document(EVIDENCE / f"admission_{phase}.json")


def shot_settings(bound, bound_sha, shot, work, producer):
    return {"mode": "render", "bound_sha256": bound_sha, "shot": shot, "pixels": bound["pixels"],
            "fps": bound["timebase"]["edit_rate_fps"], "samples": bound["entry_point"]["samples"],
            "threads": bound["entry_point"]["threads"],
            "set_producer": {"path": producer["path"], "sha256": producer["sha256"]},
            "frame_dir": str(work / "frames"), "blend": str(work / "shot.blend"), "receipt": str(work / "shot-receipt.json")}


def producer_of(bound, shot_id):
    row, = [row for row in bound["companions"] if row["role"] == "set_producer" and row["shot"] == shot_id]
    return row


def blender(name, settings, timeout=14400):
    return {"name": name, "timeout_s": timeout,
            "argv": [*BLENDER, "--python", str(ROOT / "episode_shot.py"), "--", str(settings)]}


def render(argv):
    bound_path, out = options(argv, "--bound", "--out").values()
    bound, bound_sha = document(bound_path), sha_file(bound_path)
    shots = bound_shots(bound)
    entry_is_current(bound)
    writable_tree(out / "shots")
    scope_preflight("render")
    check_admission()
    # Cold: the previous shot work of this output is removed, so nothing can be reused.
    if (out / "shots").exists():
        shutil.rmtree(out / "shots")
    plan = {"commands": []}
    for shot in shots:
        work = out / "shots" / shot["id"]
        settings = work / "settings.json"
        write(settings, shot_settings(bound, bound_sha, shot, work, producer_of(bound, shot["id"])))
        plan["commands"].append(blender(f"render_{shot['index']}_{shot['id']}", settings))
    scope_receipt, admission = scope("render", plan)
    refused = []
    for shot in shots:
        receipt = document(out / "shots" / shot["id"] / "shot-receipt.json")
        if receipt["status"] != "PASS":
            refused.append(f"{shot['id']}: {receipt.get('reason')} ({receipt.get('detail', '')})")
    need(not refused, "shot_render_refused", "; ".join(refused))
    return {"status": "RENDERED", "shots": [shot["id"] for shot in bound["shots"]], "renderer": scope_receipt["renderer"],
            "seconds": round(sum(row["seconds"] for row in scope_receipt["commands"]), 3),
            "peak_memory_bytes": max(row["peak_memory_bytes"] for row in scope_receipt["commands"]),
            "headroom_bytes": admission["post_reservation_headroom_bytes"]}


def reopen(argv):
    bound_path, out = options(argv, "--bound", "--out").values()
    bound, bound_sha = document(bound_path), sha_file(bound_path)
    shots = bound_shots(bound)
    entry_is_current(bound)
    writable_tree(out / "shots")
    scope_preflight("reopen")
    plan = {"commands": []}
    for shot in shots:
        settings = out / "shots" / shot["id"] / "reopen-settings.json"
        write(settings, reopen_settings(bound, bound_sha, shot, out / "shots" / shot["id"]))
        plan["commands"].append(blender(f"reopen_{shot['index']}_{shot['id']}", settings, 1800))
    scope("reopen", plan)
    refused = []
    for shot in shots:
        receipt = document(out / "shots" / shot["id"] / "reopen-receipt.json")
        if receipt["status"] != "PASS":
            refused.append(f"{shot['id']}: {receipt.get('reason')} ({receipt.get('detail', '')})")
    need(not refused, "shot_reopen_refused", "; ".join(refused))
    return {"status": "REOPENED", "shots": [shot["id"] for shot in bound["shots"]]}


# ------------------------------------------------------------------ conform

def srt_time(frames, fps):
    millis = round(frames * 1000 / fps)
    return f"{millis // 3600000:02d}:{millis // 60000 % 60:02d}:{millis // 1000 % 60:02d},{millis % 1000:03d}"


def srt(captions, fps):
    return "".join(
        f"{number}\n{srt_time(caption['start'], fps)} --> {srt_time(caption['end'] + 1, fps)}\n{caption['text']}\n\n"
        for number, caption in enumerate(captions, 1))


def editorial_binding(bound_path, bound):
    render_binding = B.pin(bound_path)
    captions = B.caption_plan(bound["cues"], bound["total_edit_frames"])
    supersession = None
    if captions != bound["captions"]:
        need(render_binding["sha256"] == HISTORICAL_BOUND_SHA, "render_binding_caption_mismatch", bound_path)
        supersession = {"field": "captions", "prior_sha256": B.digest(B.canonical(bound["captions"])),
                        "reason": "Each caption starts at its bound cue onset in the edit."}
    return {"schema": "viewpoint.episode-editorial/v1", "render_binding": render_binding,
            "supersession": supersession, "captions": captions}


def cue_document(bound, editorial):
    return {"schema": "viewpoint.episode-cues/v1", "bound_sha256": editorial["render_binding"]["sha256"],
            "editorial_sha256": B.digest(B.canonical(editorial)),
            "fps": bound["timebase"]["edit_rate_fps"], "cues": bound["cues"],
            "captions": editorial["captions"], "cues_omitted": bound["cues_omitted"]}


def encode(frames_dir, count, target, fps, start=0):
    target = writable(target)
    pending = writable(target.with_name(target.stem + ".pending.mp4"))
    command(["/usr/bin/ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-framerate", fps, "-start_number", start,
             "-i", frames_dir / "%04d.png", "-frames:v", count, "-map_metadata", "-1", "-an", "-c:v", "libx264",
             "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-threads", "4", "-video_track_timescale", fps * 1000,
             "-movflags", "+faststart", pending])
    pending.replace(target)


def timeline_shot(shot, edit_start, source_in, hashes):
    frames = [{"edit_frame": edit_start + offset, "source_frame": source_in + offset, "sha256": digest}
              for offset, digest in enumerate(hashes)]
    return {"id": shot["id"], "label": shot["label"], "edit_start": edit_start,
            "edit_end": edit_start + len(frames) - 1, "source_in": source_in,
            "source_out": source_in + len(frames) - 1, "transition_in": shot["transition_in"],
            "camera": shot["camera"]["name"], "frames": frames}


def episode_timeline(bound, bound_sha, editorial_sha, movie_sha, shots):
    total = sum(len(shot["frames"]) for shot in shots)
    recorded = sum(shot["source"]["record_out"] - shot["source"]["record_in"] + 1 for shot in bound["shots"])
    return {"schema": "viewpoint.episode-timeline/v1", "bound_sha256": bound_sha,
            "editorial_sha256": editorial_sha, "movie_sha256": movie_sha,
            "fps": bound["timebase"]["edit_rate_fps"], "pixels": bound["pixels"],
            "total_edit_frames": total, "handle_frames_recorded_not_cut": recorded - total, "shots": shots}


def conform(argv):
    bound_path, out = options(argv, "--bound", "--out").values()
    bound, bound_sha = document(bound_path), sha_file(bound_path)
    shots = bound_shots(bound)
    editorial = editorial_binding(bound_path, bound)
    fps = bound["timebase"]["edit_rate_fps"]
    writable_tree(out / "edit")
    for name in ("episode.mp4", "episode.pending.mp4", "timeline.json", "editorial.json", "cues.json", "captions.srt"):
        writable(out / name)
    if (out / "edit").exists():
        shutil.rmtree(out / "edit")
    frames = out / "edit" / "frames"
    frames.mkdir(parents=True)
    timeline, index = [], 0
    for shot in shots:
        receipt = document(out / "shots" / shot["id"] / "shot-receipt.json")
        need(receipt["status"] == "PASS" and receipt["bound_sha256"] == bound_sha, "shot_receipt_stale", shot["id"])
        hashes = {row["frame"]: row["sha256"] for row in receipt["frames"]}
        edit_start = index
        cut_hashes = []
        for frame in range(shot["source"]["in"], shot["source"]["out"] + 1):
            source = out / "shots" / shot["id"] / "frames" / f"{frame:03d}.png"
            need(sha_file(source) == hashes[frame], "shot_frame_changed", f"{shot['id']}/{frame}")
            shutil.copyfile(source, frames / f"{index:04d}.png")
            cut_hashes.append(hashes[frame])
            index += 1
        timeline.append(timeline_shot(shot, edit_start, shot["source"]["in"], cut_hashes))
    need(index == bound["total_edit_frames"], "edit_length_mismatch", f"{index} of {bound['total_edit_frames']}")
    encode(frames, index, out / "episode.mp4", fps)
    write(out / "editorial.json", editorial)
    movie_sha = sha_file(out / "episode.mp4")
    timeline = episode_timeline(bound, bound_sha, sha_file(out / "editorial.json"), movie_sha, timeline)
    write(out / "timeline.json", timeline)
    cues = cue_document(bound, editorial)
    write(out / "cues.json", cues)
    (out / "captions.srt").write_text(srt(cues["captions"], fps), encoding="utf-8")
    return {"status": "CONFORMED", "total_edit_frames": index, "movie_sha256": movie_sha,
            "handle_frames_recorded_not_cut": timeline["handle_frames_recorded_not_cut"]}


# ------------------------------------------------------------------ verify

def sha_file(path):
    return B.sha_file(path)


def artifacts(bound, out):
    names = [str(ROOT / name) for name in (
        "episode.py", "episode_bind.py", "episode_shot.py", "scope.py", "fixture/shot-list.json", "fixture/edit.json",
        "fixture/assemble-resolved.json", "fixture/episode-bound.json", "fixture/calibration/crt-off.json",
        "fixture/calibration/crt-off.png", "fixture/calibration/crt-off-reopen.json")]
    names += [str(out / name) for name in ("episode.mp4", "timeline.json", "editorial.json", "cues.json", "captions.srt")]
    for shot in bound["shots"]:
        work = out / "shots" / shot["id"]
        names += [str(work / name) for name in ("settings.json", "shot.blend", "shot-receipt.json", "reopen-settings.json",
                                                "reopen-receipt.json")]
        names += [str(path) for path in sorted(work.glob("frames/*.png"))]
        names += [str(path) for path in sorted(work.glob("reopen/*.png"))]
    names = [str(Path(name).relative_to(ROOT)) for name in names]  # every name is absolute here
    return {name: sha_file(ROOT / name) for name in names}


def decode(movie, pixels):
    raw = command(["/usr/bin/ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "2", "-i", movie, "-map", "0:v:0",
                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], expected=0)
    width, height = pixels
    need(len(raw) % (width * height * 3) == 0, "movie_decode_error", "partial frame")
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width, 3)


def clock(movie, fps, pixels, total):
    probe = json.loads(command(["/usr/bin/ffprobe", "-v", "error", "-threads", "2", "-select_streams", "v:0", "-count_frames",
                                "-show_streams", "-show_frames", "-show_entries",
                                "stream=codec_name,width,height,avg_frame_rate,time_base,start_pts,nb_read_frames:"
                                "frame=best_effort_timestamp", "-of", "json", movie]))
    stream, = probe["streams"]
    expected = {"width": pixels[0], "height": pixels[1], "avg_frame_rate": f"{fps}/1", "time_base": f"1/{fps * 1000}",
                "start_pts": 0, "codec_name": "h264"}
    points = [int(frame["best_effort_timestamp"]) for frame in probe["frames"]]
    return {"observed": {key: stream.get(key) for key in expected}, "expected": expected,
            "dimensions_and_rate": all(stream.get(key) == value for key, value in expected.items()),
            "pts_step": sorted({b - a for a, b in zip(points, points[1:])}), "first_pts": points[0] if points else None,
            "decoded_frames": len(points), "expected_frames": total}


def segments_of(bound, out, map_path=None):
    """The cut as zero-based edit ranges over source frames, from the bound episode or a control map."""
    rows, start = [], 0
    for segment in (document(map_path)["segments"] if map_path else bound["shots"]):
        shot_id = segment.get("shot", segment.get("id"))
        shot, = [shot for shot in bound["shots"] if shot["id"] == shot_id]
        first, last = segment.get("source_in", shot["source"]["in"]), segment.get("source_out", shot["source"]["out"])
        need(shot["source"]["record_in"] <= first <= last <= shot["source"]["record_out"], "segment_outside_record", shot["id"])
        receipt = document(out / "shots" / shot["id"] / "shot-receipt.json")
        hashes = {row["frame"]: row["sha256"] for row in receipt["frames"]}
        frames, cut_hashes = [], []
        for frame in range(first, last + 1):
            path = out / "shots" / shot["id"] / "frames" / f"{frame:03d}.png"
            need(sha_file(path) == hashes[frame], "shot_frame_changed", f"{shot['id']}/{frame}")
            frames.append(np.asarray(Image.open(path).convert("RGB")))
            cut_hashes.append(hashes[frame])
        rows.append({"shot": shot["id"], "source_in": first, "source_out": last, "start": start, "frames": frames,
                     "frame_hashes": cut_hashes, "mask": screen_mask(shot, bound["pixels"])})
        start += len(frames)
    return rows, start


def screen_mask(shot, pixels):
    """True outside the registered screen, so a lit or dark CRT does not decide which shot a frame shows."""
    witness = document(shot["assets"]["set"]["path"]).get("camera", {}).get("witness_uv") or {}
    corners = [value for key, value in witness.items() if key.startswith("screen_") and key != "screen_center"]
    if len(corners) != 4:
        return None
    width, height = pixels
    us, vs = [corner[0] for corner in corners], [corner[1] for corner in corners]
    x0, x1 = max(0, int(min(us) * width) - 6), min(width, int(max(us) * width) + 7)
    y0, y1 = max(0, int((1 - max(vs)) * height) - 6), min(height, int((1 - min(vs)) * height) + 7)
    mask = np.ones((height, width), dtype=bool)
    mask[y0:y1, x0:x1] = False
    return mask


def mad(a, b, mask=None):
    """Mean absolute difference over 8-bit RGB, outside the masked region when one is given."""
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return float(delta[mask].mean()) if mask is not None else float(delta.mean())


def align(decoded, segments):
    """Show the decoded movie against the declared shots; each shot may appear zero or more times."""
    showings, position = [], 0
    while position < len(decoded):
        best = None
        for segment in segments:
            length = min(len(segment["frames"]), len(decoded) - position)
            costs = [mad(decoded[position + i], segment["frames"][i], segment["mask"]) for i in range(length)]
            mean = sum(costs) / length
            if best is None or mean < best["mean_mad"]:
                best = {"shot": segment["shot"], "start": position, "frames": length, "mean_mad": mean,
                        "max_mad": max(costs), "full": length == len(segment["frames"])}
        if best["mean_mad"] > MATCH_MAD:
            return showings, position
        showings.append(best)
        position += best["frames"]
    return showings, None


def order_check(decoded, segments, reasons):
    if not len(decoded):
        reasons.append({"reason": "movie_empty"})
        return {}
    showings, unknown = align(decoded, segments)
    declared = [segment["shot"] for segment in segments]
    shown = [showing["shot"] for showing in showings]
    if unknown is not None:
        reasons.append({"reason": "shot_content_mismatch", "detail": f"frame {unknown} matches no declared shot"})
    missing = [shot for shot in declared if shot not in shown]
    if missing:
        reasons.append({"reason": "shot_dropped", "detail": f"{missing} are in the edit and absent from the movie"})
    repeated = sorted({shot for shot in shown if shown.count(shot) > 1})
    if repeated:
        reasons.append({"reason": "shot_duplicated", "detail": f"{repeated} appear more than once"})
    firsts = list(dict.fromkeys(shown))
    if [shot for shot in declared if shot in firsts] != [shot for shot in firsts if shot in declared]:
        reasons.append({"reason": "shot_reordered", "detail": f"the movie plays {firsts} for an edit of {declared}"})
    short = [showing["shot"] for showing in showings if not showing["full"]]
    if short:
        reasons.append({"reason": "edit_frame_count", "detail": f"{short} play fewer frames than cut"})
    if any(showing["max_mad"] > MATCH_FRAME_MAD for showing in showings):
        reasons.append({"reason": "shot_content_mismatch", "detail": "a frame differs from its cut frame"})
    # How far the closest wrong shot is: every other shot compared at each cut, from its own first frame.
    alternatives = []
    for showing in showings:
        for segment in segments:
            if segment["shot"] != showing["shot"]:
                costs = [mad(decoded[showing["start"] + i], segment["frames"][i], segment["mask"]) for i in range(
                    min(showing["frames"], len(segment["frames"])))]
                alternatives.append(sum(costs) / len(costs))
    if alternatives and min(alternatives) < MATCH_MARGIN * MATCH_MAD:
        reasons.append({"reason": "shot_order_ambiguous",
                        "detail": f"the closest wrong shot is {min(alternatives):.3f} from the movie, inside {MATCH_MARGIN * MATCH_MAD}"})
    return {"showings": showings, "max_mad": max((s["max_mad"] for s in showings), default=None),
            "mean_mad": max((s["mean_mad"] for s in showings), default=None),
            "min_alternative_mean_mad": min(alternatives) if alternatives else None}


def screen_roi(camera, pixels):
    u, v = camera["screen_center_uv"]
    width, height = pixels
    x = max(0, (int(u * width) - 12) // 2 * 2)
    y = max(0, (int((1 - v) * height) - 10) // 2 * 2)
    need(x + 24 <= width and y + 20 <= height, "screen_roi_outside_image", [x, y, width, height])
    return x, y, 24, 20


def roi_mean(image, region):
    x, y, width, height = region
    return float(image[y:y + height, x:x + width].mean())


def off_reference(segments, pixels):
    reference = document(CRT_OFF_REFERENCE)
    camera, source_frame = reference["camera"], reference["source_frame"]
    receipt = document(B.verified(reference["reopen_receipt"], "crt_off_reopen"))
    witness = B.verified(reference["witness"], "crt_off_witness")
    need(reference["schema"] == "viewpoint.episode-crt-off-reference/v1"
         and reference["pixels"] == list(pixels)
         and reference["reference_render_binding_sha256"] == receipt["bound_sha256"] == HISTORICAL_BOUND_SHA
         and receipt["shot"] == "approach" and receipt["mode"] == "reopen" and receipt["status"] == "PASS"
         and receipt["replay_delta"] == 0
         and receipt["reopen_frame"] == {"frame": source_frame, "sha256": reference["witness"]["sha256"]}
         and any(row["frame"] == source_frame and row["screen_emission"] == 0 for row in receipt["rows"])
         and all(receipt["camera"][key] == camera[key] for key in B.CAMERA_KEYS[:-1])
         and screen_roi(receipt["camera"], pixels) == screen_roi(camera, pixels),
         "screen_off_reference_invalid", CRT_OFF_REFERENCE)
    for segment in segments:
        shot = segment["_shot"]
        need(shot["camera"] == camera and shot["assets"]["set"]["sha256"] == reference["set_sha256"],
             "screen_off_reference_unbound", shot["id"])
    region = screen_roi(camera, pixels)
    with Image.open(witness) as image:
        need(image.size == tuple(pixels), "screen_off_reference_invalid", witness)
        off = roi_mean(np.asarray(image.convert("RGB")), region)
    return region, off


def screen_check(decoded, segments, reasons):
    """The CRT is dark until the bound power-on frame of its shot and lit from that frame on."""
    pixels = decoded.shape[2], decoded.shape[1]
    region, off = off_reference(segments, pixels)
    readings = {}
    for segment in segments:
        shot = segment["_shot"]
        measured = []
        power_on = shot["prop_state"]["CRT Screen"]["power_on"]
        for i, frame in enumerate(range(segment["source_in"], segment["source_out"] + 1)):
            if segment["start"] + i >= len(decoded):
                break  # the movie ran short; order_check reports the frames that are missing
            index = segment["start"] + i
            measured.append((index, frame >= power_on, roi_mean(segment["frames"][i], region),
                             roi_mean(decoded[index], region)))
        readings[shot["id"]] = screen_levels(measured, off)
    early = sorted(index for row in readings.values() for index in row["early_frames"])
    unlit = sorted(index for row in readings.values() for index in row["unlit_frames"])
    if early:
        reasons.append({"reason": "early_screen_activation", "detail": f"the CRT is lit at edit frames {early}"})
    if unlit:
        reasons.append({"reason": "screen_unlit_after_power_on", "detail": f"the CRT is dark at edit frames {unlit}"})
    lit_frames = [row["first_lit_edit_frame"] for row in readings.values() if row["first_lit_edit_frame"] is not None]
    return {"roi_xywh": [list(region) for _ in segments], "off_reference_sha256": sha_file(CRT_OFF_REFERENCE),
            "off_reference_luma": off, "lit_threshold": off + SCREEN_RISE,
            "shots": readings, "early_frames": early, "unlit_frames": unlit,
            "first_lit_edit_frame": min(lit_frames, default=None)}


def screen_levels(measured, reference_off):
    dark = [row for row in measured if not row[1]]
    bright = [row for row in measured if row[1]]
    off = float(np.median([row[2] for row in dark])) if dark else None
    on = float(np.median([row[2] for row in bright])) if bright else None
    decoded_off = max((row[3] for row in dark), default=None)
    decoded_on = min((row[3] for row in bright), default=None)
    threshold = reference_off + SCREEN_RISE
    lit = [index for index, _, _, luma in measured if luma > threshold]
    return {"source_off_luma": off, "source_on_luma": on, "decoded_off_luma_max": decoded_off,
            "decoded_on_luma_min": decoded_on,
            "source_rise": on - off if on is not None and off is not None else None,
            "decoded_rise": decoded_on - decoded_off if decoded_on is not None and decoded_off is not None else None,
            "early_frames": [index for index, _, source, decoded in dark if max(source, decoded) > threshold],
            "unlit_frames": [index for index, _, source, decoded in bright if min(source, decoded) <= threshold],
            "first_lit_edit_frame": min(lit, default=None)}


def cue_check(bound, screen, reasons):
    """Where the cut holds the power-on, the CRT cue and the first lit frame are the same edit frame."""
    for cue in (row for row in bound["cues"] if row["id"] == "crt_power_on"):
        levels = screen["shots"].get(cue["shot"], {})
        source_rise, decoded_rise = levels.get("source_rise"), levels.get("decoded_rise")
        if any(rise is None or rise < SCREEN_RISE for rise in (source_rise, decoded_rise)):
            reasons.append({"reason": "screen_transition_not_visible",
                            "detail": f"{cue['shot']}: source rise {source_rise}; decoded rise {decoded_rise}"})
        first_lit = levels.get("first_lit_edit_frame")
        if first_lit != cue["edit_frame"]:
            reasons.append({"reason": "crt_cue_misaligned",
                            "detail": f"{cue['shot']}: CRT cue at edit frame {cue['edit_frame']}, first lit frame {first_lit}"})


def check_captions(bound_path, bound, out, reasons):
    editorial = editorial_binding(bound_path, bound)
    path = out / "editorial.json"
    if not path.is_file() or path.read_bytes() != B.canonical(editorial):
        reasons.append({"reason": "editorial_binding_mismatch"})
    cues = cue_document(bound, editorial)
    path = out / "cues.json"
    if not path.is_file() or document(path) != cues:
        reasons.append({"reason": "cue_document_mismatch"})
    path = out / "captions.srt"
    if not path.is_file() or path.read_bytes() != srt(cues["captions"], cues["fps"]).encode("utf-8"):
        reasons.append({"reason": "caption_cue_mismatch"})


def check_timeline(path, expected, reasons):
    actual = document(path) if path.is_file() else None
    if not isinstance(actual, dict):
        reasons.append({"reason": "timeline_missing_or_invalid"})
        return
    different = {key for key, value in expected.items()
                 if json.dumps(actual.get(key), sort_keys=True) != json.dumps(value, sort_keys=True)}
    if different & {"editorial_sha256", "bound_sha256"}:
        reasons.append({"reason": "timeline_editorial_mismatch"})
    if "movie_sha256" in different:
        reasons.append({"reason": "timeline_movie_mismatch"})
    cut_fields = different - {"editorial_sha256", "bound_sha256", "movie_sha256"}
    if cut_fields:
        reasons.append({"reason": "timeline_cut_mismatch", "detail": ", ".join(sorted(cut_fields))})


def verify(argv, movie=None, map_path=None, write_receipt=True):
    bound_path, out = options(argv, "--bound", "--out").values()
    bound, bound_sha, reasons = document(bound_path), sha_file(bound_path), []
    shots = bound_shots(bound)
    entry_is_current(bound)
    for row in bound["companions"]:
        if not Path(row["path"]).is_file() or sha_file(row["path"]) != row["sha256"]:
            reasons.append({"reason": "stale_companion", "detail": f"{row['role']}: {row['path']}"})
    for shot in shots:
        for field, asset in shot["assets"].items():
            if not Path(asset["path"]).is_file() or sha_file(asset["path"]) != asset["sha256"]:
                reasons.append({"reason": "asset_digest_mismatch", "detail": f"{shot['id']}/{field}"})
        work = out / "shots" / shot["id"]
        for name in ("shot-receipt.json", "reopen-receipt.json"):
            path = work / name
            if not path.is_file():
                reasons.append({"reason": "shot_receipt_missing", "detail": f"{shot['id']}/{name}"})
                continue
            receipt = document(path)
            if receipt["status"] != "PASS" or receipt["bound_sha256"] != bound_sha:
                reasons.append({"reason": "shot_receipt_stale", "detail": f"{shot['id']}/{name}: {receipt.get('reason')}"})
            elif (receipt["camera"]["cameras_in_scene"] != 1
                  or any(receipt["camera"][key] != shot["camera"][key] for key in B.CAMERA_KEYS if key != "target_m")):
                reasons.append({"reason": "camera_binding_mismatch", "detail": shot["id"]})
        path = work / "shot-receipt.json"
        if path.is_file():
            receipt = document(path)
            if not receipt["clip"]["name"].startswith(shot["clip"]["name"]):
                reasons.append({"reason": "clip_binding_mismatch", "detail": shot["id"]})
            for row in receipt.get("frames", []):
                frame = work / "frames" / row["file"]
                if not frame.is_file() or sha_file(frame) != row["sha256"]:
                    reasons.append({"reason": "shot_frame_changed", "detail": f"{shot['id']}/{row['file']}"})
    control = movie is not None or map_path is not None
    editorial_sha = None
    if not control:
        check_captions(bound_path, bound, out, reasons)
        editorial_sha = B.digest(B.canonical(editorial_binding(bound_path, bound)))
    movie = movie or out / "episode.mp4"
    movie_sha = sha_file(movie) if Path(movie).is_file() else None
    segments, total = segments_of(bound, out, map_path)
    for segment in segments:
        segment["_shot"], = [shot for shot in bound["shots"] if shot["id"] == segment["shot"]]
    if not control:
        timeline_shots = [timeline_shot(segment["_shot"], segment["start"], segment["source_in"],
                                        segment["frame_hashes"]) for segment in segments]
        expected = episode_timeline(bound, bound_sha, editorial_sha, movie_sha, timeline_shots)
        check_timeline(out / "timeline.json", expected, reasons)
    if not reasons or map_path:
        timing = clock(movie, bound["timebase"]["edit_rate_fps"], bound["pixels"], total)
        if not timing["dimensions_and_rate"] or timing["pts_step"] != [1000] or timing["first_pts"] != 0 \
                or timing["decoded_frames"] != total:
            reasons.append({"reason": "edit_frame_count", "detail": f"decoded {timing['decoded_frames']} frames of {total} at {timing['observed']['avg_frame_rate']}"})
        decoded = decode(movie, bound["pixels"])
        order = order_check(decoded, segments, reasons)
        screen = screen_check(decoded, segments, reasons)
        if not map_path:
            cue_check(bound, screen, reasons)
    else:
        timing = order = screen = None
    technical = {"unit": "SN-C-EPISODE", "status": "REFUSED" if reasons else "PASS", "scope": "episode adapter fixture, technical only",
                 "bound_sha256": bound_sha, "video_sha256": movie_sha,
                 "editorial_sha256": editorial_sha,
                 "outputs": {"movie": {"path": str(Path(movie).relative_to(ROOT)) if Path(movie).is_relative_to(ROOT) else str(movie),
                                       "sha256": movie_sha}},
                 "inputs": {"set_registration": {"sha256": bound["shots"][0]["assets"]["set"]["sha256"]}},
                 "reasons": reasons,
                 "metrics": {"clock": timing, "order": order, "screen": screen, "segments": [
                     {key: segment[key] for key in ("shot", "source_in", "source_out", "start")} for segment in segments]}}
    if write_receipt and not control:
        # Only the episode itself writes its technical receipt; a control movie never replaces it.
        if not reasons:
            technical["artifacts"] = artifacts(bound, out)
        write(out / "technical.json", technical)
    return technical


# ------------------------------------------------------------------ panel package

def areas(out):
    """The control, evidence and review roots that belong to one output directory."""
    return out.parent / "controls", out.parent / "evidence", out.parent / "review"


def review_camera(bound):
    shots = bound_shots(bound)
    camera = shots[0]["camera"]
    for shot in shots:
        registration = shot["assets"]["set"]
        path = B.verified(registration, "panel_set")
        registered = document(path)["camera"]
        need(shot["camera"] == camera and registration["sha256"] == camera["source_sha256"]
             and all(registered[key] == camera[key] for key in B.CAMERA_KEYS), "panel_camera_binding_mismatch", shot["id"])
    return camera


def check_review_camera(bound, technical, review, pack):
    camera = review_camera(bound)
    declared = document(review / "declared.json")
    manifest = document(pack / "manifest.json")
    record = document(review / "panel" / pack.name / "technical.json")
    confirmation = record["camera"]
    need(declared.get("camera") == camera and document(pack / "declared.json") == declared
         and manifest["declared"] == declared
         and declared["video_sha256"] == record["movie_sha256"] == document(technical)["video_sha256"]
         and record["verdict"] == "PASS" and record["receipt_sha256"] == sha_file(technical)
         and confirmation["status"] == "confirmed" and confirmation["set_registration_sha256"] == camera["source_sha256"],
         "panel_camera_binding_mismatch", pack.name)
    return camera


def registered_pack(review, identifier):
    need(isinstance(identifier, str) and re.fullmatch(r"[0-9a-f]{16}", identifier), "invalid_panel_pack_id", identifier)
    return review / "packs" / identifier


def check_panel_brief(review, pack, receipt):
    panel = review / "panel" / pack.name
    brief_path = panel / "brief.json"
    brief = document(brief_path)
    brief_digest = sha_file(brief_path)
    contract_digest = sha_file(ACTION_CONTRACT)
    need(brief.get("contract") == document(ACTION_CONTRACT)
         and brief.get("contract_sha256") == receipt.get("action_contract_sha256") == contract_digest
         and brief.get("movie_sha256") == receipt["verify"]["movie_sha256"]
         and receipt["brief"]["sha256"] == brief_digest,
         "panel_action_contract_unbound", pack.name)
    slots = receipt["register"]["slots"]
    segments = receipt["plan"]["segments"]
    contexts = {(row["slot"], row["segment"]): row["sha256"] for row in receipt["blind_contexts"]}
    need(contexts.keys() == {(slot, segment["segment"]) for slot in slots for segment in segments},
         "panel_context_roster_mismatch", pack.name)
    for (slot, segment), digest in contexts.items():
        ctx = panel / "blind" / f"segment-{segment:02d}" / slot
        meta = document(ctx / "ctx.json")
        need(meta.get("brief_sha256") == brief_digest and meta["ctx_sha256"] == digest == sha_file(ctx / "ctx.md")
             and meta["movie_sha256"] == brief["movie_sha256"]
             and meta["manifest_sha256"] == receipt["verify"]["manifest_sha256"],
             "panel_context_binding_mismatch", f"{slot}/{segment}")
    return contract_digest


def panel_gate(bound_path, out):
    """Check the sealed declaration and technical camera before any depth-zero dispatch."""
    review = writable_tree(areas(out)[2])
    receipt = document(review / "receipt.json")
    pack = registered_pack(review, receipt["pack_id"])
    technical = out / "technical.json"
    manifest_sha = sha_file(pack / "manifest.json")
    need(receipt["status"] == "READY_FOR_DEPTH_0"
         and document(technical)["bound_sha256"] == sha_file(bound_path)
         and receipt["verify"]["manifest_sha256"] == receipt["replay"]["replayed_manifest_sha256"] == manifest_sha
         and receipt["verify"]["movie_sha256"] == sha_file(out / "episode.mp4")
         and receipt["replay"]["status"] == "REPLAY_IDENTICAL",
         "panel_receipt_stale", pack.name, next_command=("./check.sh", "positive"))
    camera = check_review_camera(document(bound_path), technical, review, pack)
    action_contract_sha = check_panel_brief(review, pack, receipt)
    return {"status": "READY_FOR_DEPTH_0", "pack_id": pack.name, "camera": camera,
            "manifest_sha256": manifest_sha, "action_contract_sha256": action_contract_sha}


def package(argv):
    bound_path, out = options(argv, "--bound", "--out").values()
    review = writable_tree(areas(out)[2])
    start = len(COMMANDS)
    bound, tech = document(bound_path), document(out / "technical.json")
    need(tech["status"] == "PASS" and tech["bound_sha256"] == sha_file(bound_path)
         and tech["video_sha256"] == sha_file(out / "episode.mp4"), "technical_verdict_missing",
         "package needs a PASS technical verdict on the current movie")
    camera = review_camera(bound)
    movie, movie_sha = out / "episode.mp4", sha_file(out / "episode.mp4")
    identifier = runner("pack-id", "--sha256", movie_sha)["pack_id"]
    pack = registered_pack(review, identifier)
    panel_record = review / "panel" / identifier / "technical.json"
    brief_record = panel_record.with_name("brief.json")
    stale_technical = panel_record.is_file() and document(panel_record)["receipt_sha256"] != sha_file(out / "technical.json")
    stale_brief = brief_record.is_file() and document(brief_record).get("contract_sha256") != sha_file(ACTION_CONTRACT)
    if stale_technical or stale_brief:
        # The protocol binds the brief and technical receipt once, before viewing.
        archive = writable(ROOT / ".scratch")
        archive.mkdir(exist_ok=True)
        snapshot = Path(tempfile.mkdtemp(prefix=f"review-{identifier}-", dir=archive)) / "review"
        review.rename(snapshot)
    cues = {cue["id"]: cue for cue in bound["cues"]}
    need({"hand_contact", "button_released", "crt_power_on"} <= cues.keys(), "panel_plan_requires_press",
         "the cut holds no press to declare")
    plants = []
    for shot in bound["shots"]:
        first, last = shot["source"]["in"], shot["source"]["out"]
        plants += [{"first_index": shot["edit_start"] + max(stance["source_in"], first) - first,
                    "last_index": shot["edit_start"] + min(stance["source_out"], last) - first,
                    "side": {"left": "L", "right": "R"}.get(stance["side"], stance["side"])}
                   for stance in shot["stances"] if stance["source_out"] >= first and stance["source_in"] <= last]
    contacts = {"schema": "rp4.e2e-vision.v1", "index_origin": 0, "video_sha256": movie_sha, "foot_plant": plants,
                "hand_button": {"first_index": cues["hand_contact"]["edit_frame"],
                                "last_index": cues["button_released"]["edit_frame"]},
                "screen_on_index": cues["crt_power_on"]["edit_frame"],
                "source": "SN-C-EPISODE contact plan mapped from the bound episode into the cut, before blind viewing"}
    write(review / "contacts.json", contacts)
    declared = review / "declared.json"
    receipts = {"declared": runner("declared", "--movie-sha", movie_sha, "--contacts", review / "contacts.json",
                                   "--out", declared)}
    plan = document(declared)
    plan["camera"] = camera
    plan["sources"].append({"name": "set_registration", "sha256": camera["source_sha256"]})
    write(declared, plan)
    receipts["declared"]["sha256"] = sha_file(declared)
    if not pack.exists():
        receipts["build"] = runner("build", "--movie", movie, "--sha256", movie_sha, "--declared", declared, "--pack", pack)
    need(document(pack / "manifest.json")["declared"] == plan, "panel_declaration_stale", pack)
    receipts["verify"] = runner("verify", "--pack", pack, "--movie", movie, "--sha256", movie_sha)
    receipts["replay"] = runner("replay", "--pack", pack)
    receipts["plan"] = runner("plan", "--pack", pack)
    receipts["register"] = runner("register", "--root", review, "--pack", pack)
    receipts["brief"] = runner("brief", "--root", review, "--pack", pack, "--text", ROOT / "intended_action.txt",
                               "--contract", ACTION_CONTRACT, "--source", "SN-C-EPISODE")
    receipts["technical"] = runner("technical", "--root", review, "--pack", pack, "--receipt", out / "technical.json")
    check_review_camera(bound, out / "technical.json", review, pack)
    receipts["blind_contexts"] = []
    for slot in sorted(receipts["register"]["slots"]):
        for segment in receipts["plan"]["segments"]:
            context = runner("blind-ctx", "--root", review, "--pack", pack, "--slot", slot, "--segment", segment["segment"])
            receipts["blind_contexts"].append({"slot": slot, "segment": segment["segment"], "sha256": context["ctx_sha256"]})
    receipts["commands"] = COMMANDS[start:]
    receipts.update(status="READY_FOR_DEPTH_0", review_root=str(review), pack_id=identifier,
                    technical=str(out / "technical.json"), action_contract_sha256=sha_file(ACTION_CONTRACT))
    check_panel_brief(review, pack, receipts)
    write(review / "receipt.json", receipts)
    return {"status": "READY_FOR_DEPTH_0", "pack": str(pack), "pack_id": identifier, "movie_sha256": movie_sha,
            "samples": receipts.get("build", receipts["verify"])["sample_count"]}


# ------------------------------------------------------------------ negative controls

def copy_of(shot, change):
    data = json.loads(json.dumps(shot))
    change(data)
    return data


def reopen_settings(bound, bound_sha, shot, work):
    return {"mode": "reopen", "bound_sha256": bound_sha, "shot": shot, "pixels": bound["pixels"],
            "fps": bound["timebase"]["edit_rate_fps"], "samples": bound["entry_point"]["samples"],
            "threads": bound["entry_point"]["threads"], "blend": str(work / "shot.blend"),
            "receipt": str(work / "shot-receipt.json"), "reopen_receipt": str(work / "reopen-receipt.json"),
            "reopen_frame": shot["source"]["in"], "reopen_frame_png": str(work / "reopen" / f"{shot['source']['in']:03d}.png")}


# name, Blender mode, refusal, tamper of the bound shot
BLENDER_CONTROLS = (
    ("clip_ambiguous", "render", "clip_ambiguous", lambda data: data["clip"].update(name="GemDroid_keyed")),
    ("early_power_on", "render", "early_screen_activation", lambda data: data["prop_state"]["CRT Screen"].update(power_on=150)),
    ("wrong_rig_roster", "render", "rig_binding_mismatch", lambda data: data["rig_binding"]["joints"].reverse()),
    ("warm_cache", "render", "warm_cache_present", None),
    ("other_camera_name", "reopen", "camera_binding_mismatch", lambda data: data["camera"].update(name="Wide establishing")),
    ("other_binding", "reopen", "reopened_scene_binding", None),
)


def control_phase(argv):
    """Heavy controls: a CRT really lit before the cap bottoms, and tampered bindings Blender must refuse."""
    bound_path, out = options(argv, "--bound", "--out").values()
    controls, evidence, _ = areas(out)
    bound, bound_sha = document(bound_path), sha_file(bound_path)
    bound_shots(bound)
    entry_is_current(bound)
    writable_tree(controls)
    writable_tree(evidence)
    scope_preflight("control")
    shot = bound["shots"][-1]
    # The adapter refuses an early power-on itself, so a control script keys the emission directly.
    early = shot["prop_state"]["PLAY Button"]["contact"] - 6
    work = controls / "early-crt"
    if work.exists():
        shutil.rmtree(work)
    settings = work / "settings.json"
    write(settings, {"shot": shot | {"source": shot["source"] | {"record_in": early, "record_out": early + 7}},
                     "pixels": bound["pixels"], "fps": bound["timebase"]["edit_rate_fps"],
                     "samples": bound["entry_point"]["samples"], "threads": bound["entry_point"]["threads"],
                     "set_producer": B.pin(producer_of(bound, shot["id"])["path"]), "early_power_on": early,
                     "frame_dir": str(work / "frames"), "receipt": str(evidence / "control-early-crt.json")})
    write(controls / "early-crt-map.json", {"segments": [{"shot": shot["id"], "source_in": early, "source_out": early + 7}]})
    plan = {"commands": [{"name": "early_crt", "timeout_s": 1800,
                          "argv": [*BLENDER, "--python", str(ROOT / "controls" / "early_crt.py"), "--", str(settings)]}]}
    rows = []
    for name, mode, reason, change in BLENDER_CONTROLS:
        source = bound["shots"][-1]
        if mode == "render":
            # One recorded frame: a control that is not refused renders once and is then reported as accepted.
            data = copy_of(source, lambda data: (data["source"].update(record_in=data["source"]["in"], record_out=data["source"]["in"]),
                                                 change(data) if change else None))
            work = controls / "blender" / name
            if name == "warm_cache":
                (work / "frames").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(out / "shots" / source["id"] / "frames" / f"{source['source']['in']:03d}.png", work / "frames" / "001.png")
            setting = shot_settings(bound, bound_sha, data, work, producer_of(bound, source["id"]))
            receipt = work / "shot-receipt.json"
        else:
            work = out / "shots" / source["id"]
            receipt = controls / "blender" / f"{name}-receipt.json"
            setting = reopen_settings(bound, bound_sha, copy_of(source, change) if change else source, work)
            setting.update(reopen_receipt=str(receipt))
            setting.pop("reopen_frame"), setting.pop("reopen_frame_png")
            if name == "other_binding":
                setting["bound_sha256"] = "0" * 64  # the saved scene was bound to another document
        path = controls / "blender" / f"{name}-settings.json"
        write(path, setting | ({"receipt": str(receipt)} if mode == "render" else {}))
        plan["commands"].append({"name": name, "timeout_s": 1800,
                                 "argv": [*BLENDER, "--python", str(ROOT / "episode_shot.py"), "--", str(path)]})
        rows.append({"name": name, "mode": mode, "reason": reason, "settings": str(path), "receipt": str(receipt)})
    receipt_scope, admission = scope("control", plan)
    write(evidence / "control-blender.json", {"controls": rows, "renderer": receipt_scope["renderer"],
                                              "headroom_bytes": admission["post_reservation_headroom_bytes"]})
    accepted = [row["name"] for row in rows if document(row["receipt"])["status"] != "REFUSED"]
    need(not accepted, "control_was_accepted", accepted)
    return {"status": "CONTROLS_RENDERED", "early_power_on": early, "blender_controls": len(rows),
            "seconds": round(sum(row["seconds"] for row in receipt_scope["commands"]), 3)}


CONTROL_MOVIES = {"reordered": ("shot_reordered", ["press-and-wake", "approach"]),
                  "duplicated": ("shot_duplicated", ["approach", "approach"]),
                  "dropped": ("shot_dropped", ["approach"])}


def control_movie(name, sources, bound, start=0, controls_dir=CONTROLS):
    """A movie cut from recorded shot frames in an order the edit did not declare."""
    frames = controls_dir / "movies" / name
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    for index, source in enumerate(sources):
        shutil.copyfile(source, frames / f"{index + start:04d}.png")
    encode(frames, len(sources), frames.with_suffix(".mp4"), bound["timebase"]["edit_rate_fps"], start)
    shutil.rmtree(frames)  # the movie is the control; the sealed shot frames remain where they were recorded


def cut_frames(order, bound, out):
    for shot_id in order:
        shot, = [shot for shot in bound["shots"] if shot["id"] == shot_id]
        for frame in range(shot["source"]["in"], shot["source"]["out"] + 1):
            yield out / "shots" / shot_id / "frames" / f"{frame:03d}.png"


def observed_refusal(function, *args, **kwargs):
    """Run one control through the real entry and report the refusal it met."""
    try:
        result = function(*args, **kwargs)
    except (Refused, B.Refused) as exc:
        return exc.reason
    return [row["reason"] for row in result["reasons"]] if isinstance(result, dict) and "reasons" in result else None


def observe(control, expected, function, *args, **kwargs):
    observed = observed_refusal(function, *args, **kwargs)
    return {"control": control, "expected": expected, "observed": observed,
            "ok": observed == expected or (isinstance(observed, list) and expected in observed)}


def tampered(source, target, change):
    data = document(source)
    change(data)
    write(target, data)
    return target


def wrong_digest(pack, movie):
    sha = sha_file(movie)
    answer = runner("verify", "--pack", pack, "--movie", movie, "--sha256", ("0" if sha[0] != "0" else "1") + sha[1:], expected=1)
    raise Refused(answer.get("reason", "no_reason"))


def blender_control_results(controls_dir, evidence, bound_sha):
    rows = document(evidence / "control-blender.json")["controls"]
    expected = {name: (mode, reason) for name, mode, reason, _ in BLENDER_CONTROLS}
    need(len(rows) == len(expected) and {row["name"] for row in rows} == expected.keys(),
         "blender_control_roster_invalid", "each named Blender control needs exactly one receipt")
    answers = []
    for row in rows:
        name = row["name"]
        mode, reason = expected[name]
        work = controls_dir / "blender"
        settings = work / f"{name}-settings.json"
        path = work / name / "shot-receipt.json" if mode == "render" else work / f"{name}-receipt.json"
        need((row["mode"], row["reason"], row["settings"], row["receipt"]) == (mode, reason, str(settings), str(path)),
             "blender_control_metadata_invalid", name)
        receipt = document(path)
        expected_binding = "0" * 64 if name == "other_binding" else bound_sha
        need(document(settings)["bound_sha256"] == receipt["bound_sha256"] == expected_binding and receipt["mode"] == mode,
             "blender_control_receipt_stale", name)
        answers.append({"control": f"blender_{name}", "expected": reason, "observed": receipt.get("reason"),
                        "ok": receipt["status"] == "REFUSED" and receipt.get("reason") == reason,
                        "detail": receipt.get("detail")})
    return answers


def flat_crt(bound, level):
    cue = next(cue for cue in bound["cues"] if cue["id"] == "crt_power_on")
    shot = next(shot for shot in bound["shots"] if shot["id"] == cue["shot"])
    width, height = bound["pixels"]
    pixels = np.full((2, height, width, 3), level, dtype=np.uint8)
    segment = {"_shot": shot, "shot": shot["id"], "frames": pixels, "start": 0,
               "source_in": cue["source_frame"] - 1, "source_out": cue["source_frame"]}
    reasons = []
    screen = screen_check(pixels, [segment], reasons)
    cue_check({"cues": [cue | {"edit_frame": 1}]}, screen, reasons)
    return {"reasons": reasons}


def lit_approach(bound, out):
    segments, _ = segments_of(bound, out)
    for shot, segment in zip(bound["shots"], segments):
        segment["_shot"] = shot
    approach, press = segments
    decoded = decode(out / "episode.mp4", bound["pixels"]).copy()
    x, y, width, height = screen_roi(approach["_shot"]["camera"], bound["pixels"])
    region = np.s_[y:y + height, x:x + width]
    # Replace only the establishing shot's samples in both source and decoded pixels.
    first_lit = press["_shot"]["prop_state"]["CRT Screen"]["power_on"] - press["source_in"]
    lit_source = press["frames"][first_lit][region]
    lit_decoded = decoded[press["start"] + first_lit][region].copy()
    approach["frames"] = [frame.copy() for frame in approach["frames"]]
    for index, source in enumerate(approach["frames"]):
        source[region] = lit_source
        decoded[index][region] = lit_decoded
    reasons = []
    screen = screen_check(decoded, segments, reasons)
    cue_check(bound, screen, reasons)
    return {"reasons": reasons}


def early_caption(bound_path, bound, directory, *, corrupt_editorial=False):
    editorial = editorial_binding(bound_path, bound)
    cues = cue_document(bound, editorial)
    write(directory / "cues.json", cues)
    captions = [dict(row, cues=list(row["cues"])) for row in cues["captions"]]
    index = next(index for index, row in enumerate(captions) if "crt_power_on" in row["cues"])
    captions[index - 1]["text"] += " " + captions[index]["text"]
    captions[index - 1]["cues"].extend(captions[index]["cues"])
    captions[index - 1]["end"] = captions.pop(index)["end"]
    write(directory / "editorial.json", editorial | {"captions": captions} if corrupt_editorial else editorial)
    (directory / "captions.srt").write_text(srt(cues["captions"] if corrupt_editorial else captions, cues["fps"]),
                                            encoding="utf-8")
    reasons = []
    check_captions(bound_path, bound, directory, reasons)
    return {"reasons": reasons}


def run_controls(bound_path, out, controls_dir):
    recorded, evidence, review = areas(out)
    bound, bound_sha = document(bound_path), sha_file(bound_path)
    tech = document(out / "technical.json")
    need(tech["status"] == "PASS" and tech["bound_sha256"] == bound_sha
         and tech["video_sha256"] == sha_file(out / "episode.mp4"), "technical_verdict_missing")
    blender_rows = blender_control_results(recorded, evidence, bound_sha)
    resolved, intent, never = FIXTURE / "assemble-resolved.json", FIXTURE / "edit.json", controls_dir / "never.json"
    bound_args = ["--bound", bound_path, "--out", out]
    rows = []
    # The producer refuses a duplicated shot before any adapter sees it.
    twice = tampered(FIXTURE / "shot-list.json", controls_dir / "shot-list-duplicate.json",
                     lambda data: data["shots"].append(dict(data["shots"][1])))
    rows.append(observe("resolve_duplicate_shot", "invalid_shot_id", resolve, ["--shot-list", twice, "--out", never]))
    rows.append(observe("bind_shot_dropped", "edit_shot_dropped", bind, ["--resolved", tampered(
        resolved, controls_dir / "resolved-dropped.json", lambda data: data["shots"].pop()), "--intent", intent, "--out", never]))
    rows.append(observe("bind_shot_reordered", "edit_shot_reordered", bind, ["--resolved", tampered(
        resolved, controls_dir / "resolved-reordered.json", lambda data: data["shots"].reverse()), "--intent", intent,
        "--out", never]))
    rows.append(observe("bind_camera_ambiguous", "camera_ambiguous", bind, ["--resolved", tampered(
        resolved, controls_dir / "resolved-camera.json", lambda data: data["shots"][1].update(
            camera_definition={"container_kind": "set", "camera_name": None, "camera": [
                data["shots"][1]["camera_definition"]["camera"], data["shots"][1]["camera_definition"]["camera"]]})),
        "--intent", intent, "--out", never]))
    stale = controls_dir / "stale-set"
    stale.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(bound["shots"][0]["assets"]["set"]["path"], stale / "SET.json")
    (stale / "set.py").write_text(Path(producer_of(bound, bound["shots"][0]["id"])["path"]).read_text() + "\n# stale companion\n")
    rows.append(observe("bind_stale_companion", "stale_companion", bind, ["--resolved", tampered(
        resolved, controls_dir / "resolved-stale.json", lambda data: [shot["assets"]["set"]["origins"][0].update(
            source_file=str(stale / "SET.json")) for shot in data["shots"]]), "--intent", intent, "--out", never]))
    # An edit that declares an early power-on contradicts the certified contact contract.
    declared = bound["shots"][1]["prop_state"]
    rows.append(observe("bind_declared_early_power_on", "prop_state_override_mismatch", bind, ["--resolved", resolved, "--intent",
        tampered(intent, controls_dir / "edit-early.json", lambda data: data["shots"][1].update(
            prop_state=declared | {"CRT Screen": declared["CRT Screen"] | {"power_on": 150}})), "--out", never]))
    for name, (reason, order) in CONTROL_MOVIES.items():
        control_movie(name, list(cut_frames(order, bound, out)), bound, controls_dir=controls_dir)
        rows.append(observe(f"verify_{name}", reason, verify, bound_args, controls_dir / "movies" / f"{name}.mp4"))
    early = document(evidence / "control-early-crt.json")
    early_map = recorded / "early-crt-map.json"
    segment, = document(early_map)["segments"]
    early_files = [recorded / "early-crt" / "frames" / f"{frame:03d}.png"
                   for frame in range(segment["source_in"], segment["source_out"] + 1)]
    need({str(path): sha_file(path) for path in early_files} == early["frames"], "early_crt_control_stale")
    control_movie("early-crt", early_files, bound, start=segment["source_in"], controls_dir=controls_dir)
    row = observe("verify_early_screen_activation", "early_screen_activation", verify, bound_args,
                  controls_dir / "movies" / "early-crt.mp4", early_map, write_receipt=False)
    rows.append(row)
    rows.extend(blender_rows)
    rows.append(observe("verify_uniform_dark_crt", "screen_transition_not_visible", flat_crt, bound, 24))
    rows.append(observe("verify_uniform_lit_crt", "screen_transition_not_visible", flat_crt, bound, 175))
    rows.append(observe("verify_lit_establishing_shot", "early_screen_activation", lit_approach, bound, out))
    rows.append(observe("verify_caption_early_crt", "caption_cue_mismatch", early_caption, bound_path, bound,
                        controls_dir / "early-caption"))
    rows.append(observe("verify_editorial_early_crt", "editorial_binding_mismatch", early_caption, bound_path, bound,
                        controls_dir / "early-editorial", corrupt_editorial=True))
    # Keep the actual movie, shot receipts and editorial cues. Change only the delivered timeline.
    timeline_out = controls_dir / "stale-timeline"
    timeline_out.mkdir()
    for name in ("shots", "episode.mp4", "editorial.json", "cues.json", "captions.srt"):
        (timeline_out / name).symlink_to(out / name)
    timeline_controls = (
        ("timeline_dropped_shots", "timeline_cut_mismatch", lambda data: data["shots"].clear()),
        ("timeline_reordered_shots", "timeline_cut_mismatch", lambda data: data["shots"].reverse()),
        ("timeline_wrong_frame_map", "timeline_cut_mismatch", lambda data: data["shots"][0]["frames"][0].update(source_frame=2)),
        ("timeline_stale_movie_digest", "timeline_movie_mismatch", lambda data: data.update(movie_sha256="0" * 64)),
    )
    for name, reason, change in timeline_controls:
        tampered(out / "timeline.json", timeline_out / "timeline.json", change)
        rows.append(observe(name, reason, verify, ["--bound", bound_path, "--out", timeline_out], write_receipt=False))
    rows.append(observe("render_outside_lane", "write_surface_escape", render, ["--bound", bound_path, "--out", ROOT.parent]))
    alias = controls_dir / "alias"
    alias.symlink_to(ROOT.parent, target_is_directory=True)
    rows.append(observe("conform_symlink_output", "write_surface_alias", conform, ["--bound", bound_path, "--out", alias]))
    # The verifier on the sealed episode: a companion that changed after binding, and a bound document edited after the render.
    first = bound["shots"][0]["id"]
    doc = next(row for row in bound["companions"] if row["shot"] == first and row["role"] == "motion_document")
    drift = controls_dir / "stale-motion-document.json"
    drift.write_bytes(Path(doc["path"]).read_bytes() + b"\n")
    episode = out / "episode.mp4"
    rows.append(observe("verify_stale_companion", "stale_companion", verify, ["--bound", tampered(
        bound_path, controls_dir / "bound-stale-companion.json", lambda data: [row.update(path=str(drift)) for row in
            data["companions"] if row["role"] == "motion_document"]), "--out", out], episode))
    rows.append(observe("verify_edited_binding", "shot_receipt_stale", verify, ["--bound", tampered(
        bound_path, controls_dir / "bound-edited.json", lambda data: data["shots"][1]["camera"].update(
            name="Wide establishing")), "--out", out], episode))
    panel = document(review / "receipt.json")
    pack = registered_pack(review, panel["pack_id"])
    bad_review = controls_dir / "unbound-review"
    write(bad_review / "panel" / pack.name / "brief.json",
          {key: value for key, value in document(review / "panel" / pack.name / "brief.json").items()
           if key not in ("contract", "contract_sha256", "contract_path")})
    rows.append(observe("panel_action_contract_missing", "panel_action_contract_unbound", check_panel_brief,
                        bad_review, pack, panel))
    rows.append(observe("panel_wrong_movie_digest", "movie_hash_mismatch", wrong_digest,
                        pack, out / "episode.mp4"))
    stale_manifest = tampered(ROOT / "MANIFEST.json", controls_dir / "manifest-stale-review.json",
                              lambda data: next(row for row in data["input_pins"]
                                                if row["role"] == "historical Astra review").update(sha256="0" * 64))
    rows.append(observe("manifest_stale_review_pin", "stale_companion", verify_manifest, stale_manifest))
    review_roles = {record["role"] for record in review_input_pins()}
    missing_reviews = tampered(ROOT / "MANIFEST.json", controls_dir / "manifest-missing-reviews.json",
                               lambda data: data.update(input_pins=[row for row in data["input_pins"]
                                                                    if row["role"] not in review_roles]))
    rows.append(observe("manifest_omitted_review_pins", "manifest_review_pin_missing", verify_manifest, missing_reviews))
    for name in ("check.sh", "RESULT.md"):
        missing_file = tampered(ROOT / "MANIFEST.json", controls_dir / f"manifest-missing-{name}.json",
                                lambda data: data["files"].pop(name))
        rows.append(observe(f"manifest_omitted_{name}", "manifest_deliverables_missing", verify_manifest, missing_file))
    result = {"status": "EXPECTED_REFUSALS", "observed": rows, "commands": COMMANDS}
    if any(not row["ok"] for row in rows):
        result.update(status="CONTROL_WAS_ACCEPTED", reason="control_was_accepted_or_refused_for_the_wrong_reason",
                      retry_when="after every control produces its registered refusal", next_command=["./check.sh", "negative"])
    return result


def controls(argv):
    """Replay the controls in isolated scratch so the sealed receipts stay immutable."""
    bound_path, out = options(argv, "--bound", "--out").values()
    scratch = writable(ROOT / ".scratch")
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="negative-", dir=scratch) as temporary:
        return run_controls(bound_path, out, Path(temporary))


# ------------------------------------------------------------------ pipeline and gate

BOUND_ARGS = ["--bound", FIXTURE / "episode-bound.json", "--out", OUT]


def pipeline():
    """The whole cold path: nothing of an earlier episode is reused."""
    check_admission()
    stages = {"resolve": resolve(["--shot-list", FIXTURE / "shot-list.json", "--out", FIXTURE / "assemble-resolved.json"]),
              "bind": bind(["--resolved", FIXTURE / "assemble-resolved.json", "--intent", FIXTURE / "edit.json",
                            "--out", FIXTURE / "episode-bound.json"])}
    entry_is_current(document(FIXTURE / "episode-bound.json"))
    for name, stage in (("render", render), ("reopen", reopen), ("conform", conform)):
        stages[name] = stage(BOUND_ARGS)
    stages["verify"] = {key: value for key, value in verify(BOUND_ARGS).items() if key != "artifacts"}
    need(stages["verify"]["status"] == "PASS", "technical_refused", json.dumps(stages["verify"]["reasons"]))
    stages["package"] = package(BOUND_ARGS)
    stages["control_phase"] = control_phase(BOUND_ARGS)
    write(EVIDENCE / "pipeline.json", {"stages": stages, "commands": COMMANDS})
    return {"status": "PIPELINE_COMPLETE", "stages": {name: row["status"] for name, row in stages.items()},
            "commands": len(COMMANDS)}


def gate_positive():
    """Replay the sealed episode without rendering: hashes, bind, technical verdict, pack and scope receipts."""
    manifest_result = verify_manifest()
    tech = document(OUT / "technical.json")
    need(tech["status"] == "PASS", "technical_refused", json.dumps(tech["reasons"]))
    for name, sha in tech["artifacts"].items():
        need(sha_file(ROOT / name) == sha, "artifact_digest_mismatch", name)
    bound_path = FIXTURE / "episode-bound.json"
    bound = document(bound_path)
    editorial = editorial_binding(bound_path, bound)
    fresh = B.bind(FIXTURE / "assemble-resolved.json", FIXTURE / "edit.json", B.Catalogue(ASSET_DB), entry_point())
    compare = fresh | {"captions": bound["captions"]} if editorial["supersession"] else fresh
    need(compare == bound and fresh["captions"] == editorial["captions"],
         "bind_replay_diverged", "the render binding and its editorial receipt do not replay")
    again = verify(BOUND_ARGS, write_receipt=False)
    need(again["status"] == "PASS" and again["metrics"] == tech["metrics"]
         and again["editorial_sha256"] == tech["editorial_sha256"], "technical_readback_diverged",
         json.dumps(again["reasons"]))
    panel = panel_gate(FIXTURE / "episode-bound.json", OUT)
    pack = registered_pack(REVIEW, panel["pack_id"])
    verified = runner("verify", "--pack", pack, "--movie", OUT / "episode.mp4", "--sha256", tech["video_sha256"])
    replayed = runner("replay", "--pack", pack)
    scopes = {}
    for phase in ("render", "reopen", "control"):
        receipt, admission = document(EVIDENCE / f"scope_{phase}.json"), document(EVIDENCE / f"admission_{phase}.json")
        need(receipt["status"] == "PASS" and "llvmpipe" in receipt["renderer"].lower()
             and receipt["limits_bytes"] == {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
             and receipt["cpu_affinity"] == list(range(16)) and receipt["child_niceness"] >= 15,
             "scope_receipt_invalid", phase)
        need(admission["post_reservation_headroom_bytes"] >= 20 << 30, "admission_receipt_invalid", phase)
        scopes[phase] = {"renderer": receipt["renderer"], "child_niceness": receipt["child_niceness"],
                         "seconds": round(sum(row["seconds"] for row in receipt["commands"]), 3),
                         "peak_memory_bytes": max(row["peak_memory_bytes"] for row in receipt["commands"]),
                         "headroom_bytes": admission["post_reservation_headroom_bytes"]}
    result = {"status": "PASS", "unit": "SN-C-EPISODE", "factory_integration": "PENDING",
              "panel_status": panel["status"], "camera": panel["camera"], "visual_verdict": "AUSENTE",
              "movie_sha256": tech["video_sha256"], "bound_sha256": tech["bound_sha256"], "pack_id": panel["pack_id"],
              "editorial_sha256": tech["editorial_sha256"], "action_contract_sha256": panel["action_contract_sha256"],
              "manifest_check": manifest_result["status"],
              "pack_manifest_sha256": verified["manifest_sha256"], "pack_samples": verified["sample_count"],
              "pack_replay": replayed["status"], "metrics": tech["metrics"], "scopes": scopes, "commands": COMMANDS}
    return result


# ------------------------------------------------------------------ manifest

EXCLUDED = {".zcode", ".runtime", ".scratch", "__pycache__"}
MANDATORY_DELIVERABLES = {
    "check.sh", "RESULT.md", "PANEL_HANDOFF.md", "run-panel.sh",
    "episode.py", "episode_bind.py", "episode_shot.py", "scope.py",
    "fixture/assemble-resolved.json", "fixture/episode-bound.json", "evidence/pipeline.json",
    "out/episode.mp4", "out/timeline.json", "out/technical.json", "out/editorial.json",
    "out/cues.json", "out/captions.srt", "review/receipt.json",
}


def review_input_pins():
    return [{"role": role, "sha256": digest, "path": str(EVIDENCE / "reviews" / f"{digest}.json"),
             "original_source": str(source)} for role, digest, source in REVIEW_INPUTS]


def manifest_paths():
    paths = {}
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if (any(part in EXCLUDED for part in relative.parts) or not path.is_file() or path.is_symlink()
                or relative.parts[:2] == ("review", "run") or relative.as_posix() == "MANIFEST.json"):
            continue
        paths[relative.as_posix()] = path
    return paths


def manifest():
    bound = document(FIXTURE / "episode-bound.json")
    roles = [("binding wave E row and panel requirement", LANES / "studio-next/ctx-1127c/STRATEGY_1127C.md"),
             ("previous strategy", LANES / "NIGHT-CTX-1127/STRATEGY_1127B.md"),
             ("lane rules", LANES.parents[2] / "RP4_LANE_RULES.md"),
             ("RP4 plan", LANES.parent / "RP4_PLAN.md"),
             ("RP4 campaign context", LANES.parents[2] / "CONTEXT_RP4.md"),
             ("replan context", LANES / "studio-next/ctx-1127c/CONTEXT_1127C.md"),
             ("SET producer pinned through the lane manifest", LANES / "E2E-SET/set.py"),
             ("contact contract script", LANES / "STUDIO-ANIM-POLISH/animation_polish.py"),
             ("episode interface", LANES / "studio-next/asset-db/README.md"),
             ("catalogue entry point", LANES / "studio-next/asset-db/asset_db.py"),
             ("factory render entry pending resolved-shot integration", FACTORY_ENTRY),
             ("review runner", RUNNER)]
    pins = [{"role": role, **B.pin(path)} for role, path in roles]
    for record in review_input_pins():
        archived = B.verified(record, "manifest_review_input")
        pins.append(record | {"bytes": archived.stat().st_size})
    for shot in bound["shots"]:
        for field, asset in shot["assets"].items():
            pins.append({"role": f"shot {shot['id']} {field}", "path": asset["path"], "sha256": asset["sha256"]})
    for row in bound["companions"]:
        pins.append({"role": f"shot {row['shot']} {row['role']}", "path": row["path"], "sha256": row["sha256"]})
    pins.append({"role": "factory invocation reference", **B.pin(LANES / "GEM-PIPELINE-PREP/stages.py")})
    for name in ("rpr_common.py", "rpr_runner.py", "rpr_panel.py", "rpr_host.py", "rpr_action.py", "rpr_receipts.py",
                 "USAGE.md"):
        pins.append({"role": "review runner module", **B.pin(RUNNER.with_name(name))})
    pins.append({"role": "review protocol", **B.pin(RUNNER.parent / "protocol" / "PROTOCOL.json")})
    files = {name: {"sha256": sha_file(path), "bytes": path.stat().st_size} for name, path in manifest_paths().items()}
    commands = []
    for name in ("pipeline.json", "revision.json", "repair.json", "gate-repair.json", "check-positive.json", "check-negative.json"):
        if (EVIDENCE / name).is_file():
            commands += document(EVIDENCE / name).get("commands", [])
    commands += document(REVIEW / "receipt.json")["commands"]
    admissions = {phase: {key: value for key, value in document(EVIDENCE / f"admission_{phase}.json").items() if key != "argv"}
                  for phase in ("render", "reopen", "control") if (EVIDENCE / f"admission_{phase}.json").is_file()}
    scopes = {phase: {key: document(EVIDENCE / f"scope_{phase}.json")[key]
                      for key in ("scope", "limits_bytes", "cpu_affinity", "child_niceness", "renderer", "status")}
              for phase in ("render", "reopen", "control") if (EVIDENCE / f"scope_{phase}.json").is_file()}
    result = {"unit": "SN-C-EPISODE", "status": document(OUT / "technical.json")["status"], "evidence_class": "MEASURED",
              "factory_integration": {"status": "PENDING", "entry_point": str(FACTORY_ENTRY), "invocation_receipt": "AUSENTE"},
              "write_surface": str(ROOT), "files": files, "input_pins": pins, "commands": commands,
              "ram_admission": admissions, "scopes": scopes,
              "execution": {"blender": BLENDER, "engine": "BLENDER_EEVEE on llvmpipe (CPU)", "display": "unset",
                            "network": "none inside the render namespace", "timezone": "UTC", "locale": "C.UTF-8",
                            "cpus": "0-15", "niceness": "inherited, floor 15"}}
    write(ROOT / "MANIFEST.json", result)
    return {"status": "MANIFEST_WRITTEN", "files": len(files), "input_pins": len(pins), "commands": len(commands)}


def verify_manifest(path=ROOT / "MANIFEST.json"):
    sealed = document(path)
    need(sealed["unit"] == "SN-C-EPISODE" and sealed["write_surface"] == str(ROOT)
         and MANDATORY_DELIVERABLES <= sealed["files"].keys(),
         "manifest_deliverables_missing", path)
    paths = manifest_paths()
    need(paths.keys() == sealed["files"].keys(), "manifest_inventory_mismatch",
         sorted(paths.keys() ^ sealed["files"].keys()))
    for name, record in sealed["files"].items():
        file_path = paths[name]
        need(sha_file(file_path) == record["sha256"] and file_path.stat().st_size == record["bytes"],
             "manifest_file_mismatch", name)
    for expected in review_input_pins():
        role = expected["role"]
        matches = [record for record in sealed["input_pins"] if record.get("role") == role]
        need(matches, "manifest_review_pin_missing", role)
        need(len(matches) == 1, "manifest_review_pin_ambiguous", role)
        need(all(matches[0].get(key) == value for key, value in expected.items()), "stale_companion", role)
    for record in sealed["input_pins"]:
        B.verified(record, "manifest_input")
    return {"status": "MANIFEST_VERIFIED", "files": len(sealed["files"]), "input_pins": len(sealed["input_pins"])}


VERBS = {"resolve": resolve, "bind": bind, "render": render, "reopen": reopen, "conform": conform, "verify": verify,
         "package": package, "controls": controls, "control-phase": control_phase}


def main(argv):
    if argv == ["pipeline"]:
        result, rc = pipeline(), 0
    elif argv == ["gate", "positive"]:
        result, rc = gate_positive(), 0
    elif argv == ["manifest"]:
        result, rc = manifest(), 0
    elif argv == ["manifest-check"]:
        result, rc = verify_manifest(), 0
    elif argv == ["panel-check"]:
        result, rc = panel_gate(FIXTURE / "episode-bound.json", OUT), 0
    elif len(argv) >= 4 and argv[0] in VERBS:
        result = VERBS[argv[0]](argv[1:])
        rc = 0
        if argv[0] == "controls":
            rc = 1 if result["status"] == "EXPECTED_REFUSALS" else 2
        elif argv[0] == "verify" and result["status"] == "REFUSED":
            result.update(reason=result["reasons"][0]["reason"], retry_when="after correcting the recorded inputs",
                          next_command=["./check.sh", "positive"])
            rc = 1
    else:
        raise Refused("invalid_arguments", " ".join(argv) or "no verb", "when the verb is one of the documented entry points",
                      ("episode.py", "pipeline"))
    print(json.dumps(result, sort_keys=True, default=str))
    return rc


if __name__ == "__main__":
    verb = sys.argv[1] if len(sys.argv) > 1 else ""
    gate_error = verb in ("gate", "controls")
    try:
        sys.exit(main(sys.argv[1:]))
    except (Refused, B.Refused) as exc:
        reason, detail, retry = exc.reason, exc.detail, getattr(exc, "retry_when", "after correcting the recorded inputs")
        next_command = (["./check.sh", "negative" if verb == "controls" else "positive"] if gate_error
                        else getattr(exc, "next_command", ["./check.sh", "positive"]))
        print(json.dumps({"status": "HARNESS_ERROR" if gate_error else "REFUSED", "reason": reason, "detail": detail,
                          "retry_when": retry, "next_command": next_command,
                          "commands": COMMANDS}, sort_keys=True))
        sys.exit(2 if gate_error else 1)
    except Exception as exc:  # anything else is a defect of this harness, never an intended refusal
        print(json.dumps({"status": "HARNESS_ERROR", "reason": "harness_error", "detail": f"{type(exc).__name__}: {exc}",
                          "retry_when": "after correcting the recorded harness error",
                          "next_command": ["./check.sh", "positive"], "commands": COMMANDS}, sort_keys=True))
        sys.exit(2)
