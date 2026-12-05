# SPDX-License-Identifier: AGPL-3.0-only
"""Package neutral ordinal-aligned pairs and run offline REA quick review."""
import json
from pathlib import Path
import re
import secrets
import site
import stat
import subprocess
from tempfile import TemporaryDirectory
import time

from evaluate import AB, HERE, M, PREREG, R, RUN, a4, active_records, arm_path, prior, receipt_pin

BLIND = HERE / "blind"
KEY = RUN / "pair-key.json"
PIN = RUN / "blind-receipts.json"
QUESTIONS = HERE / "questions.json"
REA = (Path.home() / "Documentos/publish/rf-night-1125")
REA_COMMIT = "faacc4959d83f88d1e58c45f1ac8501ed88b2312"
LAUNCHER = REA / "components/video-rea/review/kinds/rea"
LABELS = ("A.mp4", "B.mp4")
CROP = [0, 0, 1920, 1080]
RNG = secrets.SystemRandom()


def audit_inventory(extra=()):
    files = set(subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "ab/a5b"],
        cwd=R.REPO).decode().rstrip("\0").split("\0")) | set(extra)
    allowed = {"ab/a5b/" + name for name in (
        ".gitignore", "RESULT.md", "blind.py", "check.sh", "color_diagnosis.py", "evaluate.py",
        "ocio.py", "prereg.json", "questions.json", "scoped.sh",
    )}
    neutral = re.compile(r"ab/a5b/blind/pair-[12]/[AB]\.mp4\Z")
    ignored_key = subprocess.run(["git", "check-ignore", "-q", "--", str(KEY)], cwd=R.REPO, check=False)
    M.require(ignored_key.returncode == 0 and all(path in allowed or neutral.fullmatch(path) for path in files),
              "HOLD_LABEL_EXPOSED", "private key or labelled file is Git-eligible")


def eev_pair(shot, frames):
    cpu = a4.phase_path("cpu", "cold", a4.CPU_REPLAY)
    gpu = a4.phase_path("gpu", "cold")
    records = [a4.read_arm(cpu, "cpu", "cold", shot, frames), a4.read_arm(gpu, "gpu", "cold", shot, frames)]
    a4.same_settings(records)
    M.require(records[0]["decoded"] == records[1]["decoded"] and
              receipt_pin(cpu) == M.read(a4.REPLAY)["captures"]["cold"]["sha256"] and
              receipt_pin(gpu) == "fe66a39517d033f955c284c678c4b2770c5a0b4e4766e2d3680c83addd2b7b18",
              "HOLD_PAIR", "retained A4 pair receipt, timing or audio")
    return list(zip((cpu, gpu), records, strict=True))


def source_pairs(shot, frames, baseline, screen):
    pairs = [eev_pair(shot, frames)]
    if screen and screen["cheapest_warm_samples"] is not None:
        arm = str(screen["cheapest_warm_samples"])
        score = screen["arms"][arm]
        from ocio import REPAIR

        chosen = REPAIR / f"arm-{arm}" if "display_receipt_sha256" in score else arm_path(arm, "warm")
        M.require(receipt_pin(chosen) == score.get("display_receipt_sha256",
                                                  score["trials"]["warm"]["receipt_sha256"]),
                  "HOLD_PAIR", "screened arm receipt")
        pairs.append([(prior.REFERENCE, baseline), (chosen, M.read(chosen / "receipt.json"))])
    return pairs


def ffmpeg(*args):
    return M.MEDIA + list(map(str, args))


def stage_media(source, target, lead_frames, fps, scratch):
    """Use a common black/silent leader so the source excerpt keeps its original ordinals."""
    seconds = lead_frames // fps
    M.require(lead_frames == seconds * fps, "HOLD_PAIR", "integral lead-in time")
    argv = ffmpeg("-threads", 2, "-i", source, "-map", "0:v:0", "-map", "0:a:0",
                  "-vf", f"tpad=start={lead_frames}:start_mode=add:color=black",
                  "-af", f"adelay={seconds * 1000}:all=1",
                  "-c:v", "libx264", "-qp", 0, "-preset", "ultrafast", "-threads:v", 4,
                  "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                  "-color_trc", "bt709", "-color_range", "tv", "-c:a", "alac",
                  "-map_metadata", -1, "-map_chapters", -1, "-bitexact",
                  "-metadata", "encoder=", "-metadata:s:v:0", "encoder=",
                  "-movflags", "+faststart", target)
    R.capture(argv, scratch, [source.parent])
    target.chmod(0o600)


def review_media(path, receipt, shot, frames, scratch):
    M.require(path.is_file() and not path.is_symlink() and path.name in LABELS,
              "HOLD_LABEL_EXPOSED", "blind file name or symlink")
    probe = json.loads(R.capture(["/usr/bin/ffprobe", "-v", "error", "-show_format", "-show_streams",
                                  "-show_chapters", "-of", "json", str(path)], scratch, [path.parent]))
    M.require(len(probe["streams"]) == 2 and not probe["chapters"] and
              probe["format"].get("tags", {}).keys() <= {"major_brand", "minor_version", "compatible_brands"},
              "HOLD_LABEL_EXPOSED", "container metadata or unexpected stream")
    video, audio = probe["streams"]
    for row, handler in ((video, "VideoHandler"), (audio, "SoundHandler")):
        allowed = {"language": "und", "handler_name": handler, "vendor_id": "[0][0][0][0]",
                   "encoder": "Lavc libx264"} if row is video else {
                       "language": "und", "handler_name": handler, "vendor_id": "[0][0][0][0]"}
        M.require(all(allowed.get(key) == value for key, value in row.get("tags", {}).items()),
                  "HOLD_LABEL_EXPOSED", "unexpected stream metadata")
    last = frames[-1]
    lead = frames[0] - 1
    fps = shot["fps"]
    M.require(video["codec_type"] == "video" and audio["codec_type"] == "audio" and
              [video["width"], video["height"]] == shot["resolution"] and
              video["avg_frame_rate"] == f"{fps}/1" and int(video["nb_frames"]) == last and
              float(video["start_time"]) == float(audio["start_time"]) == 0,
              "HOLD_PAIR", "neutral clip clock and delivery frame count")
    result = R.capture(ffmpeg("-threads", 2, "-i", path, "-map", "0:v:0", "-vf", f"trim=start_frame={lead}",
                              "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-threads:v", 1,
                              "-f", "framehash", "-hash", "sha256", "-"), scratch, [path.parent]).decode()
    frame_hashes = [line.rsplit(",", 1)[-1].strip() for line in result.splitlines() if not line.startswith("#")]
    pcm = R.capture(ffmpeg("-i", path, "-map", "0:a:0", "-af", f"atrim=start={lead // fps}",
                           "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256", "-"),
                    scratch, [path.parent]).decode().strip()
    M.require(frame_hashes == receipt["frame_digests"] and pcm == "SHA256=" + receipt["decoded"]["audio_sha256"],
              "HOLD_PAIR", "staged excerpt differs from the original decoded video or PCM")
    return M.digest(path)


def rea_source():
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REA, text=True).strip()
    changed = subprocess.check_output(["git", "status", "--porcelain", "--", "components/video-rea"], cwd=REA)
    M.require(head == REA_COMMIT and not changed, "HOLD_REA_UNAVAILABLE", "accepted REA checkout has drifted")
    return M.digest(LAUNCHER)


def quick_result(output, hashes, frames):
    result = M.read(output)
    request = result["receipt"]["request"]
    pixel = result["pixel_screen"]
    M.require(request["input_sha256"] == hashes == [row["sha256"] for row in result["inputs"]]
              and request["frames"] == [frames[0], frames[-1]] and request["crop"] == CROP
              and request["speed"] == [1, 1] and request["audio"] == "on"
              and pixel["frame_count"] == len(frames)
              and [row["ordinal"] for row in pixel["frames"]] == frames
              and pixel["crop"] == CROP, "HOLD_REA", "REA request or pixel evidence binding")
    M.require(result["rc"] == 3 and result["verdict"] == "incomplete" and len(result["results"]) == 1
              and result["results"][0]["verdict"] == "unknown"
              and result["results"][0]["reason"] == "full_required",
              "HOLD_REA", "unexpected offline quick result")
    return result


def review_pair(pair, hashes, frames, scratch):
    output = RUN / "rea" / (pair.name + ".receipt.json")
    output.parent.mkdir(mode=0o700, exist_ok=True)
    # Keep a clean home for REA and admit the dependencies already installed for this user.
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(scratch),
           "TMPDIR": str(scratch), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
           "PYTHONPATH": site.getusersitepackages(), "REA_VISDIFF_LIVE": "0"}
    # The outer scoped runner already imposes the handoff's limits and CPU affinity.
    M.require(R.host.available() >= 20 << 30, "HOLD_ADMISSION", "REA quick admission")
    launcher = 'exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 "$@" 9</proc'
    command = ["/bin/bash", "-c", launcher, "rea-quick", str(LAUNCHER), "review",
               "--media", str(pair / LABELS[0]), "--compare-to", str(pair / LABELS[1]),
               "--frames", f"{frames[0]}-{frames[-1]}", "--crop", ",".join(map(str, CROP)),
               "--speed", "1/1", "--audio", "on", "--questions", str(QUESTIONS),
               "--level", "quick", "--out", str(output)]
    if not output.exists():
        attempt = output.parent / f"{pair.name}-{time.time_ns()}.log"
        with attempt.open("xb") as log:
            proc = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                  timeout=300, check=False)
        M.require(proc.returncode == 3 and output.is_file(), "HOLD_REA_UNAVAILABLE",
                  f"quick exited {proc.returncode} for {pair.name}")
    result = quick_result(output, hashes, frames)
    return {"receipt_sha256": M.digest(output), "input_sha256": hashes, "rc": result["rc"],
            "request_sha256": result["receipt"]["request"]["sha256"],
            "verdict": result["verdict"], "reason": result["results"][0]["reason"]}


def make_pairs(pairs, shot, frames):
    M.require(not BLIND.exists(), "HOLD_PAIR", "already staged")
    with TemporaryDirectory(prefix=".stage-", dir=RUN) as tmp:
        scratch = Path(tmp)
        stage_root = scratch / "blind"
        stage_root.mkdir(mode=0o700)
        key = {}
        for index, sources in enumerate(pairs, 1):
            RNG.shuffle(sources)
            pair = stage_root / f"pair-{index}"
            pair.mkdir(mode=0o700)
            key[pair.name] = {}
            for name, (phase, receipt) in zip(LABELS, sources, strict=True):
                source = phase / "take.mp4"
                M.require(M.digest(source) == receipt["files"]["take.mp4"], "HOLD_PAIR", "source movie changed")
                target = pair / name
                stage_media(source, target, frames[0] - 1, shot["fps"], scratch)
                key[pair.name][name] = {
                    "source": str(phase.relative_to(AB)),
                    "receipt_sha256": receipt_pin(phase),
                    "sha256": review_media(target, receipt, shot, frames, scratch),
                }
        prior.atomic_once(KEY, {"pairs": key, "prereg_sha256": M.digest(PREREG)}, 0o600)
        stage_root.rename(BLIND)
    return key


def stage(shot, frames, baseline, screen):
    audit_inventory()
    launcher = rea_source()
    pairs = source_pairs(shot, frames, baseline, screen)
    if PIN.exists():
        verify_pairs(shot, frames, baseline, screen)
        print("STAGED_REA_QUICK", len(pairs), "PENDING_REA_FULL PENDING_OPERATOR_BLIND", flush=True)
        return
    key = M.read(KEY)["pairs"] if KEY.exists() else make_pairs(pairs, shot, frames)
    audits = {}
    with TemporaryDirectory(prefix=".review-", dir=RUN) as tmp:
        for folder, entries in key.items():
            hashes = [entries[name]["sha256"] for name in LABELS]
            audits[folder] = review_pair(BLIND / folder, hashes, frames, Path(tmp))
    prior.atomic_once(PIN, {"pairs": audits, "prereg_sha256": M.digest(PREREG), "rea_commit": REA_COMMIT,
                           "launcher_sha256": launcher, "questions_sha256": M.digest(QUESTIONS),
                           "staged_ns": time.time_ns(),
                           "visible_verdict": ["PENDING_REA_FULL", "PENDING_OPERATOR_BLIND"]}, 0o444)
    audit_inventory()
    print("STAGED_REA_QUICK", len(audits), "PENDING_REA_FULL PENDING_OPERATOR_BLIND", flush=True)


def verify_pairs(shot, frames, baseline, screen, *, independent_only=False):
    audit_inventory()
    M.require(not BLIND.is_symlink() and not KEY.is_symlink() and
              stat.S_IMODE(KEY.stat().st_mode) == 0o600,
              "HOLD_LABEL_EXPOSED", "private key custody")
    key, pin = M.read(KEY), M.read(PIN)
    pairs = source_pairs(shot, frames, baseline, screen)
    expected_names = {f"pair-{index}" for index in range(1, len(pairs) + 1)}
    inventories = ({path.name for path in BLIND.iterdir()}, set(key["pairs"]), set(pin["pairs"]))
    M.require(all(expected_names <= names if independent_only else expected_names == names
                  for names in inventories), "HOLD_PAIR", "eligible blind pairs")
    M.require(key["prereg_sha256"] == pin["prereg_sha256"] == M.digest(PREREG)
              and PREREG.stat().st_mtime_ns <= KEY.stat().st_mtime_ns
              <= pin["staged_ns"] <= PIN.stat().st_mtime_ns,
              "HOLD_PREREG", "blind staging precedes preregistration")
    if "pair-2" in expected_names:
        control, screen_record = active_records()
        M.require(control.stat().st_mtime_ns <= screen_record.stat().st_mtime_ns <= KEY.stat().st_mtime_ns,
                  "HOLD_PREREG", "candidate blind staging precedes screen")
    M.require(pin["rea_commit"] == REA_COMMIT and pin["launcher_sha256"] == rea_source()
              and pin["questions_sha256"] == M.digest(QUESTIONS)
              and pin["visible_verdict"] == ["PENDING_REA_FULL", "PENDING_OPERATOR_BLIND"],
              "HOLD_REA", "offline review source and pending verdicts")
    eligible = {frozenset(str(phase.relative_to(AB)) for phase, _ in pair) for pair in pairs}
    receipts = {str(phase.relative_to(AB)): (phase, record) for pair in pairs for phase, record in pair}

    with TemporaryDirectory(prefix=".verify-blind-", dir=RUN) as tmp:
        for folder in sorted(expected_names):
            entries = key["pairs"][folder]
            pair = BLIND / folder
            M.require(not pair.is_symlink() and set(entries) == {path.name for path in pair.iterdir()} == set(LABELS),
                      "HOLD_LABEL_EXPOSED", "neutral media inventory")
            sources = frozenset(entry["source"] for entry in entries.values())
            M.require(sources in eligible, "HOLD_PAIR", "approved pair operands")
            eligible.remove(sources)
            hashes = []
            for name in LABELS:
                entry = entries[name]
                phase, record = receipts[entry["source"]]
                M.require(entry["receipt_sha256"] == receipt_pin(phase), "HOLD_PAIR", "source receipt changed")
                hashes.append(review_media(pair / name, record, shot, frames, Path(tmp)))
                M.require(hashes[-1] == entry["sha256"], "HOLD_PAIR", "staged movie changed")
            output = RUN / "rea" / (folder + ".receipt.json")
            audit = pin["pairs"][folder]
            result = quick_result(output, hashes, frames)
            M.require(KEY.stat().st_mtime_ns <= output.stat().st_mtime_ns <= pin["staged_ns"]
                      and audit["input_sha256"] == hashes and audit["receipt_sha256"] == M.digest(output)
                      and audit["request_sha256"] == result["receipt"]["request"]["sha256"]
                      and audit["rc"] == result["rc"] and audit["verdict"] == result["verdict"]
                      and audit["reason"] == result["results"][0]["reason"],
                      "HOLD_REA", "pinned REA verdict, inputs or chronology")
    M.require(not eligible, "HOLD_PAIR", "missing eligible blind pair")
