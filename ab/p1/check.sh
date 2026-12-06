#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

usage() {
    echo 'Usage: check.sh positive | [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}' >&2
    exit 2
}

if [[ ${1:-} == negative ]]; then
    [[ $# == 2 && $2 != positive ]] || usage
    shift
fi
[[ $# == 1 ]] || usage
case "$1" in
    positive|cpu-substitution|broken-reopen|wrong-transform|size-leak) ;;
    *) usage ;;
esac

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
if [[ ! $available =~ ^[0-9]+$ ]] || (( available < 20 * 1024 * 1024 )); then
    echo HOLD_ADMISSION
    exit 1
fi
exec systemd-run --user --scope --quiet --collect --expand-environment=no \
    -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
    taskset -c 0-15 /usr/bin/python3 -I -B - "$here" "$1" <<'PY'
import hashlib
import itertools
import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


HERE = Path(sys.argv[1])
RUNS = HERE / "runs"
REPO = HERE.parents[1]
LAUNCHER = REPO / "components/studio/production/bin/viewpoint-studio"
PRODUCT = LAUNCHER.parent.parent
PAYLOAD = PRODUCT / "lib/viewpoint-studio"
SEAL = PAYLOAD / "release-seal.json"
REA_COMMIT = "faacc4959d83f88d1e58c45f1ac8501ed88b2312"
STAGES = ("blender-render", "encode", "blender-reopen", "decode")
NVIDIA_NODE = re.compile(r"/dev/nvidia\d+")
HEX = re.compile(r"[0-9a-f]{64}")
PAIR, COLOR, DEVICE, LABEL = "HOLD_PAIR", "HOLD_COLOR", "HOLD_DEVICE", "HOLD_LABEL_EXPOSED"
DISPATCH = "HOLD_PRODUCT_DISPATCH"


class Hold(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Hold(reason)


def read(path):
    return json.loads(path.read_text())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def studio_surface():
    head = subprocess.check_output(["git", "-C", REPO, "rev-parse", "--verify", "HEAD"], text=True).strip()
    require(not LAUNCHER.is_symlink() and os.access(LAUNCHER, os.X_OK), PAIR)
    files = []
    for path in sorted(PAYLOAD.rglob("*")):
        require(not path.is_symlink() and (path.is_dir() or path.is_file()), PAIR)
        if path.is_file():
            files.append([path.relative_to(PAYLOAD).as_posix(), digest(path)])
    return {"head": head, "launcher_sha256": digest(LAUNCHER), "release_seal_sha256": digest(SEAL),
            "payload_sha256": hashlib.sha256(json.dumps(files, separators=(",", ":")).encode()).hexdigest()}


def binding(root, pin, reason):
    path = (root / pin["path"]).resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file() and digest(path) == pin["sha256"], reason)
    return path


def roster(shot):
    return list(range(shot["excerpt_frames"][0], shot["excerpt_frames"][1] + 1))


def hashes(values):
    return all(isinstance(value, str) and HEX.fullmatch(value) for value in values)


def check_device(row, preview):
    device = row["device"]
    require("/dev/nvidiactl" in device["nodes"]
            and any(NVIDIA_NODE.fullmatch(name) for name in device["nodes"]), DEVICE)
    if preview:
        require(device["backend"] == "EGL" and "NVIDIA" in device["vendor"]
                and "NVIDIA" in device["name"] and "oidn" not in row, DEVICE)
    else:
        require(device["backend"] == "CUDA" and "NVIDIA" in device["name"]
                and row["oidn"]["backend"].casefold() == "cuda"
                and "NVIDIA" in row["oidn"]["name"], DEVICE)


def check_display(observed, expected):
    require(observed == expected, COLOR)


def check_reopen(row, original_hash):
    witness = row["comparison"]
    limits = witness["limits"]
    require(witness["method"] == "decoded-pixel-ssim-mae"
            and witness["reference_sha256"] == original_hash
            and witness["reopen_sha256"] == row["sha256"]
            and 0 <= limits["ssim_min"] <= witness["ssim"] <= 1
            and 0 <= witness["rgb8_mae"] <= limits["rgb8_mae_max"]
            and limits["ssim_min"] >= 0.865249
            and limits["rgb8_mae_max"] <= 3.3667250192901235, PAIR)


def check_bitrate(rates):
    require(len(rates) == 2 and all(rate > 0 for rate in rates)
            and 100 * max(rates) <= 102 * min(rates), LABEL)


def check_prod_scope(scope):
    environment = scope["environment"]
    require(scope["profile"] == environment.get("VP_RENDER_PROFILE") == "prod-gpu"
            and scope["cgroup"].endswith(".scope")
            and scope["cpu_affinity"] == list(range(16))
            and scope["limits_bytes"] == {"memory.high": 14 << 30, "memory.max": 16 << 30,
                                          "memory.swap.max": 0}
            and scope["admission"]["available_bytes"] >= 20 << 30, DEVICE)
    require(environment.get("EGL_PLATFORM") == "surfaceless"
            and environment.get("OMP_NUM_THREADS") != "1"
            and environment.get("LIBGL_ALWAYS_SOFTWARE") != "1"
            and not environment.get("DISPLAY") and not environment.get("WAYLAND_DISPLAY")
            and not any("llvmpipe" in environment.get(name, "").casefold()
                        for name in ("GALLIUM_DRIVER", "MESA_LOADER_DRIVER_OVERRIDE")), DEVICE)


def check_envelope(shot, record, frozen_ns):
    frames = roster(shot)
    paths = [binding(RUNS, pin, PAIR) for pin in record["replays"]]
    replays = [read(path) for path in paths]
    require(len(replays) >= 5 and len({row["started_ns"] for row in replays}) == len(replays), PAIR)
    source_sha = shot["source"]["scene_sha256"]
    require(replays[0]["frames"] == frames and len(set(paths)) == len(replays), PAIR)
    for path, row in zip(paths, replays, strict=True):
        require(row["samples"] == replays[0]["samples"] >= 256 and row["scene_sha256"] == source_sha
                and set(row["frames"]) <= set(frames)
                and 0 < row["started_ns"] < row["finished_ns"] < frozen_ns
                and digest(path.parent / "take.mp4") == row["files"]["take.mp4"], PAIR)
        handles = row["native_cuda"]["frame_device_handles"]
        require([entry["frame"] for entry in handles] == row["frames"] and all(
            "/dev/nvidiactl" in entry["nodes"]
            and any(NVIDIA_NODE.fullmatch(name) for name in entry["nodes"]) for entry in handles
        ), DEVICE)
    common = sorted(set.intersection(*(set(row["frames"]) for row in replays)))
    require(len(common) >= 2 and common == list(range(common[0], common[-1] + 1))
            and common == record["common_frames"], PAIR)
    pairs = list(itertools.combinations(range(len(replays)), 2))
    comparisons = record["comparisons"]
    require([tuple(row["replays"]) for row in comparisons] == pairs, PAIR)
    for row in comparisons:
        require(row["frames"] == common and len(row["ssim"]) == len(common)
                and all(0 <= score <= 1 for score in row["ssim"]), PAIR)
    minimum = min(score for row in comparisons for score in row["ssim"])
    require(record["observed_ssim_min"] == minimum
            and math.isclose(record["ssim_min"], max(0, minimum - 0.12), abs_tol=1e-12), COLOR)


def check_run(work, shot_path, shot, preview, phase, prereg_sha, prereg, frozen_ns):
    dispatch = read(work / "dispatch.json")
    require(dispatch["rc"] == 0 and dispatch["argv"][0] == str(LAUNCHER)
            and dispatch["argv"][1] in ("--episode", "--run")
            and dispatch["shot_sha256"] == digest(shot_path)
            and dispatch["started_ns"] > frozen_ns, "HOLD_PRODUCT_DISPATCH")
    receipt = read(binding(work, dispatch["receipt"], PAIR))
    frames = roster(shot)
    render = receipt["render"]
    require(receipt["schema"] == "viewpoint.retained-shot/v1" and receipt["status"] == "PASS"
            and receipt["profile"] == "prod-gpu" and render["shot_sha256"] == digest(shot_path)
            and render["scene_sha256"] == shot["source"]["scene_sha256"], PAIR)
    check_display(render["display"], shot["display"])
    require(render["engine"] == ("BLENDER_EEVEE" if preview else "CYCLES")
            and render["samples"] == (shot["reference"]["samples"] if preview else 8), DEVICE)
    rows = render["iterations"][0]["frames"]
    require([row["frame"] for row in rows] == frames, PAIR)
    for row in rows:
        check_device(row, preview)
        frame = row["frame"]
        expected = next(name for start, name in reversed(shot["camera_cuts"]) if start <= frame)
        require(row["camera"] == expected and row["render_s"] > 0, PAIR)
        require((preview and not row.get("denoise_s")) or (not preview and row["denoise_s"] > 0), DEVICE)
        require(digest(work / "frames" / f"{frame:04d}.png") == row["sha256"], PAIR)
    original = {row["frame"]: row for row in rows}

    reopened = receipt["reopen"]["frames"]
    require(reopened and len({row["frame"] for row in reopened}) == len(reopened), PAIR)
    for row in reopened:
        check_device(row, preview)
        frame = row["frame"]
        check_reopen(row, original[frame]["sha256"])
        require(digest(work / "reopen" / "frames" / f"{frame:04d}.png") == row["sha256"], PAIR)
    scopes = [receipt["scope"], receipt["reopen_scope"]]
    for scope in scopes:
        check_prod_scope(scope)
    commands = [command for scope in scopes for command in scope["commands"]]
    require(tuple(command["name"] for command in commands) == STAGES
            and all(command["rc"] == 0 and command["elapsed_s"] > 0 for command in commands)
            and all("-b" in commands[index]["argv"] for index in (0, 2)), PAIR)
    cache = receipt["gpu_cache"]
    initial = cache["initial_kernels"]
    cache_path = Path(cache["path"]).resolve()
    require(cache_path.is_relative_to(RUNS)
            and Path(scopes[0]["environment"]["CUDA_CACHE_PATH"]).resolve() == cache_path, DEVICE)
    if phase == "cold":
        require(not initial, DEVICE)
    elif not preview:
        require(initial and hashes(initial.values()), DEVICE)
    encode = receipt["encode"]
    require(encode["encoder"] == "h264_nvenc" and encode["probe_rc"] == 0
            and digest(work / "take.mp4") == encode["movie_sha256"], PAIR)
    decoded = receipt["decoded"]
    require(len(decoded["frame_digests"]) == len(frames) == len(decoded["pts"])
            and hashes(decoded["frame_digests"] + [decoded["audio_sha256"]]), PAIR)
    time_base = decoded["time_base"]
    require(all(pts * time_base[0] * shot["fps"] == index * time_base[1]
                for index, pts in enumerate(decoded["pts"])), PAIR)
    timing = receipt["timing"]
    footage = len(frames) / shot["fps"]
    require(timing["wall_s"] > 0 and timing["footage_s"] == footage
            and math.isclose(timing["wall_s_per_footage_s"], timing["wall_s"] / footage), PAIR)

    screen = read(binding(work, dispatch["screen"], COLOR))
    require(screen["prereg_sha256"] == prereg_sha and screen["movie_sha256"] == encode["movie_sha256"]
            and screen["started_ns"] > frozen_ns and [row["frame"] for row in screen["frames"]] == frames, COLOR)
    for row in screen["frames"]:
        require(row["finite"] is True and not row["black"] and not row["fireflies"]
                and prereg["ssim_min"] <= row["ssim"] <= 1, COLOR)
    return encode["movie_sha256"], cache_path, scopes[0]["cgroup"]


def check_blind(shot, final_sha, preview_sha, reference_sha):
    directory = RUNS / "blind"
    audit = read(directory / "audit.json")
    key = Path(audit["key_path"])
    require(key.is_absolute() and not key.resolve(strict=True).is_relative_to(REPO), LABEL)
    key_stat = key.lstat()
    require(stat.S_ISREG(key_stat.st_mode) and key_stat.st_uid == os.getuid()
            and stat.S_IMODE(key_stat.st_mode) == 0o600 and key_stat.st_nlink == 1
            and audit["status"] == "PENDING_OPERATOR_BLIND", LABEL)
    pairs = audit["pairs"]
    require(len(pairs) == 2 and {tuple(sorted(pair["source_sha256"])) for pair in pairs}
            == {tuple(sorted((final_sha, preview_sha))), tuple(sorted((final_sha, reference_sha)))}, PAIR)
    for pair in pairs:
        require(re.fullmatch(r"[a-f0-9]{16}", pair["id"]) is not None, LABEL)
        folder = directory / pair["id"]
        clips = pair["clips"]
        require([Path(clip["file"]["path"]).name for clip in clips] == ["A.mp4", "B.mp4"]
                and pair["fixed_bitrate"] > 0, LABEL)
        paths = [binding(folder, clip["file"], LABEL) for clip in clips]
        check_bitrate([clip["video_bitrate"] for clip in clips])
        require(paths[0].stat().st_size == paths[1].stat().st_size
                and all(clip["target_bitrate"] == pair["fixed_bitrate"] for clip in clips)
                and clips[0]["metadata"] == clips[1]["metadata"]
                and set(clips[0]["metadata"]) <= {"container", "codec", "resolution", "fps", "audio_codec"}, LABEL)
        rea = read(binding(folder, pair["rea"], PAIR))
        request = rea["receipt"]["request"]
        require(pair["rea_commit"] == REA_COMMIT and rea["schema"] == "rea.review.pair.result.v1"
                and rea["rc"] == 3 and rea["verdict"] == "incomplete"
                and request["input_sha256"] == [clip["file"]["sha256"] for clip in clips]
                and request["frames"] == shot["excerpt_frames"] and request["crop"] == [0, 0, *shot["resolution"]]
                and request["speed"] == [1, 1] and request["audio"] == "on"
                and rea["pixel_screen"]["frame_count"] == len(roster(shot))
                and any(row["kind"] == "visible_difference" and row["verdict"] == "unknown"
                        and row["reason"] == "full_required" for row in rea["results"]), PAIR)


def check_studio_dispatch(prereg):
    status = prereg["status"]
    require(status in (DISPATCH, "READY"), PAIR)
    surface = studio_surface()
    if status == DISPATCH:
        pinned = prereg["dispatch_surface"]
        s1 = prereg["accepted_s1_commit"]
        require(surface == pinned, PAIR)
        require(subprocess.run(["git", "-C", REPO, "diff", "--quiet", s1, surface["head"], "--",
                                PRODUCT.relative_to(REPO)], check=False).returncode == 0, PAIR)

    commands = [("--list-capabilities",), ("--episode", "--list-capabilities")]
    live = [subprocess.run([LAUNCHER, *args], capture_output=True, timeout=30) for args in commands]
    require(studio_surface() == surface, PAIR)
    if all(run.returncode == 0 for run in live):
        require(status == "READY", PAIR)
        return

    require(status == DISPATCH, DISPATCH)
    probe = read(binding(RUNS, prereg["dispatch_probe"], PAIR))
    require(probe["surface"] == surface and probe["accepted_s1_commit"] == s1
            and probe["default_rc"] == probe["episode_rc"] == 1
            and probe["cgroup"].endswith(".scope") and probe["cpu_affinity"] == "0-15"
            and probe["memory_high_bytes"] == 14 << 30 and probe["memory_max_bytes"] == 16 << 30
            and probe["swap_max_bytes"] == 0 and probe["mem_available_kib"] >= 20 << 20, PAIR)
    ref = [binding(RUNS, pin, PAIR).read_bytes() for pin in prereg["dispatch_refusals"]]
    require([json.loads(raw) for raw in ref] == [probe["default_result"], probe["episode_result"]]
            and all(row["reason"] == "registry_stale" for row in (probe["default_result"], probe["episode_result"]))
            and [(run.returncode, run.stdout, run.stderr) for run in live]
            == [(1, raw, b"") for raw in ref], PAIR)
    raise Hold(DISPATCH)


def positive():
    prereg_path = HERE / "prereg.json"
    prereg = read(prereg_path)
    check_studio_dispatch(prereg)
    frozen_ns = prereg["frozen_ns"]
    require(type(frozen_ns) is int and frozen_ns > 0 and prereg["candidate_metrics_started"] is True, PAIR)
    prereg_sha = digest(prereg_path)
    shots = {"reaction": HERE.parent / "shot.json", "fast": HERE / "shot_fast.json"}
    for name, path in shots.items():
        shot = read(path)
        record = prereg["shots"][name]
        require(record["shot_sha256"] == digest(path), PAIR)
        check_envelope(shot, record, frozen_ns)
        runs = {}
        for mode, phase in itertools.product(("final", "preview"), ("cold", "warm")):
            work = RUNS / name / mode / phase
            runs[mode, phase] = check_run(work, path, shot, mode == "preview", phase,
                                         prereg_sha, record, frozen_ns)
        for mode in ("final", "preview"):
            _, cold_cache, cold_scope = runs[mode, "cold"]
            _, warm_cache, warm_scope = runs[mode, "warm"]
            require(cold_cache == warm_cache and cold_scope != warm_scope, DEVICE)
        if name == "fast":
            reference = read(binding(RUNS, record["replays"][0], PAIR))
            check_blind(shot, runs["final", "warm"][0], runs["preview", "warm"][0], reference["files"]["take.mp4"])
    print("PASS_P1_INTEGRATED_PLAYBACK")


def synthetic_rates(bitrates):
    with tempfile.TemporaryDirectory(prefix=".rate-control-", dir=HERE) as scratch:
        rates = []
        for index, bitrate in enumerate(bitrates):
            output = str(Path(scratch) / f"{index}.mp4")
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=4",
                 "-an", "-threads", "1", "-c:v", "libx264", "-b:v", bitrate, "-minrate", bitrate,
                 "-maxrate", bitrate, "-bufsize", bitrate, "-x264-params", "nal-hrd=cbr", output],
                check=True, capture_output=True,
            )
            rate = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=bit_rate",
                 "-of", "csv=p=0", output], text=True,
            )
            rates.append(int(rate))
        return rates


def negative(case):
    if case == "cpu-substitution":
        row = {"device": {"backend": "CUDA", "name": "NVIDIA GB10", "nodes": ["/dev/nvidia0", "/dev/nvidiactl"]},
               "oidn": {"backend": "CUDA", "name": "NVIDIA GB10"}}
        check_device(row, False)
        row["oidn"] = {"backend": "CPU", "name": "CPU"}
        check_device(row, False)
    elif case == "broken-reopen":
        row = {"sha256": "b" * 64, "comparison": {
            "method": "decoded-pixel-ssim-mae", "reference_sha256": "a" * 64, "reopen_sha256": "b" * 64,
            "ssim": 0.9997, "rgb8_mae": 0.02, "limits": {"ssim_min": 0.865249, "rgb8_mae_max": 3.3667250192901235}}}
        check_reopen(row, "a" * 64)
        check_reopen(row, "c" * 64)
    elif case == "wrong-transform":
        expected = read(HERE.parent / "shot.json")["display"]
        check_display(dict(expected), expected)
        check_display(dict(expected, view="Standard"), expected)
    else:
        try:
            check_bitrate(synthetic_rates(("120k", "120k")))
        except Exception as exc:
            print(f"Equal-bitrate control failed: {exc}", file=sys.stderr)
            print("INTERNAL_EQUAL_BITRATE_REJECTED")
            sys.exit(2)
        rates = synthetic_rates(("120k", "480k"))
        if len(rates) != 2 or min(rates) <= 0:
            print("INTERNAL_INVALID_SKEW_BITRATE")
            sys.exit(2)
        check_bitrate(rates)
    print("CONTROL_NOT_REJECTED", file=sys.stderr)
    sys.exit(3)


try:
    if sys.argv[2] == "positive":
        positive()
    else:
        negative(sys.argv[2])
except Hold as exc:
    print(exc)
    sys.exit(1)
except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, subprocess.SubprocessError) as exc:
    print(f"Evidence unavailable: {exc}", file=sys.stderr)
    print(PAIR)
    sys.exit(1)
PY
