# P1 reviewer handoff

Attach this material after the runner's cache breakpoint. The runner owns envelope admission and Carbon dispatch.

## STRATEGY row and deltas

Assignment source [CITED] is the P1 writer brief in the shared pack. P1 is INTEGRATED_PLAYBACK, ViewPoint 3D production GPU strategy v3 §4 wave A “Integrated playback”, after S1 ACCEPT. Scope covers the public Studio path on Reaction and Approach, final and preview, cold and warm, using prior reference and envelope evidence followed by playback and REA quick staging. The actual strategy document row and SEATS.md are AUSENTE from the assigned input. The builder must bind both before Carbon dispatch.

## Unit files

`ab/p1/.gitignore` was removed per F5. The source bytes below are verbatim.

### `ab/p1/check.sh`

SHA-256 `2fb40dde1029c57e1cb8cd6ba69dcf11dd0c7f83172c64463753de0624d1cf3a` [MEASURED].

````bash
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
````

### `ab/p1/RESULT.md`

SHA-256 `f9e8c015a9983d4b9581c0dfbd8724c8d21142decd0bd83a8503552a12d23c6e` [MEASURED].

````markdown
# P1 · Integrated playback

**HOLD_PRODUCT_DISPATCH.** Both public Studio launch modes returned `registry_stale`, rc **1 [MEASURED]**, at release admission. The exact detail was “installed payload file set does not match the release seal.” Dispatch stopped before a shot request or Blender worker could run. The observed `prodgpu/a2-ab` HEAD is `4d040c2fd6ae32814ff91637ed0376134024970b` [MEASURED]. Its Studio production tree matches the accepted S1 commit `d735024240a1c3e32e6024953aa94f980eb6cab7` [MEASURED]. [Scoped readback](runs/dispatch-probe.json) · [Default launcher result](runs/studio-default.json) · [Episode launcher result](runs/studio-release.json)

`components/studio/production/bin/viewpoint-studio --list-capabilities` and `components/studio/production/bin/viewpoint-studio --episode --list-capabilities` reproduced the same refusal bytes in the scoped probe and the checker [MEASURED]. The probe records **14 GiB MemoryHigh**, **16 GiB MemoryMax**, **0 swap**, CPU affinity **0–15**, and admission above **20 GiB MemAvailable** [MEASURED]. Its SHA-256 is `b5cb30003a6737f48113a4a153cefdc73b48f5a994ab5438b45b9e9bcce4dacb` [MEASURED]. The previous probe, SHA-256 `7febeea23c2e48ba815aac871e5755c9c4179766a7cc09cb3ba12baa4e1cb74c` [MEASURED], records **55,301,592 KiB MemAvailable [MEASURED]**. [Prior probe](runs/dispatch-probe.round1.json) · [Default repeat](runs/studio-default-replay.json) · [Episode repeat](runs/studio-release-replay.json)

The tracked payload contains these files outside the seal inventory [MEASURED]. This alone is sufficient to trigger the file-set check.

- `viewpoint/episode_local/drive_gpu.py`
- `viewpoint/episode_local/gpu.py`
- `viewpoint/episode_local/media.py`
- `viewpoint/episode_local/oidn.py`
- `viewpoint/episode_local/reopen.py`

The paths are relative to `components/studio/production/lib/viewpoint-studio`. The preregistration pins the launcher SHA-256 `f8e1b3fe2e62af52994f413965a86708595e021702efc3ef9ff7bbeecfccd067`, release seal SHA-256 `c9c8e1d307c8c7126991e0acb77d3815e29e1f3172520fbdb01907a9391245d3`, and payload inventory SHA-256 `9801f1e604b81f939e17dcfc785d3d7e76ef17b78be5049b5eddf2fccd719b48` [MEASURED]. The inventory encodes sorted relative file paths and their byte digests as JSON. The checker verifies the enrolled surface before launch, rechecks it afterward, and requires exact matching refusal bytes and all pinned receipts. Changed surface pins or missing receipts yield `HOLD_PAIR`. [Preregistration](prereg.json) · [Launcher](../../components/studio/production/bin/viewpoint-studio) · [Release seal](../../components/studio/production/lib/viewpoint-studio/release-seal.json) · [Seal gate](../../components/studio/production/lib/viewpoint-studio/studio.py#L37)

F1 requires an upstream Studio unit to refresh the release registry and seal. S1 used the retained-shot module for its source-product proof. The public episode request binds a `viewpoint.episode-recipe/v1` with separate clip and static-camera descriptors. The retained-shot module consumes `vp3d.ab-shot/v1`. Public dispatch of the retained source binding is AUSENTE and needs a witness after admission succeeds. [Episode binding](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/episode.py) · [S1 result](../s1/RESULT.md)

## Frozen shots

| Shot | Source frames | Binding SHA-256 [MEASURED] |
|---|---|---|
| `CINE E · Reaction` | **241–278 [CITED]** | `653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f` · [ab/shot.json](../shot.json) |
| `CINE B · Approach` | **171–201 [MEASURED]** | `ce4163423af9bf56f9a0c9e6959b83da5e4b88f0b50a8d98c11bd2ac8211caa2` · [shot_fast.json](shot_fast.json) |

Both bind `E2E-SET` in `pilot/evidence/u3/out/replay-1202b/cold-a/baseline.blend`, SHA-256 `1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68` [MEASURED]. The fast selection searched **3,300 eligible windows [MEASURED]** spanning **24–48 frames [TARGET]**. It excluded Reaction overlap and camera cuts. At each transition it projected evaluated Armature joint heads through the previous and current cameras. A projected anchor had to be on-screen in all **3 projections [TARGET]**, with at least **3 anchors [TARGET]** per transition. The score was the greater of the mean camera-only and subject-only RMS screen travel. Ties used earliest start, then earliest end. Approach won with **14.8546 px/frame** of subject motion and **4.4486 px/frame** of camera motion [MEASURED]. The selection replay produced the frozen bytes again [MEASURED]. [Selection script](runs/select_fast.py) · [Selection replay](runs/shot_fast.replay.json)

## Evidence at the hold

| Obligation | Result |
|---|---|
| Cold and warm final and preview for both shots | AUSENTE — product launcher held before render, denoise, encode, reopen and decode. Device and child-environment readbacks are AUSENTE for P1. |
| R6a–d and preregistration | The derivation and tile rules are recorded. Fresh P1 references, replay envelopes and numerical SSIM floors are AUSENTE. The preregistration holds both floors as null and records that candidate metrics have not started. [prereg.json](prereg.json) |
| Per-stage timing and A5 comparison | P1 timings and in-process gain are AUSENTE. A5 reported **41.21 wall s / footage s** at **4 samples [CITED]** with CLI OIDN. For context, S1 separately reported **34.85** at **4 samples** and **51.32** at its default **8 samples [CITED]** with in-process OIDN, on its retained-shot path. [A5 receipt](../a5/runs/reaction/cuda-4/warm/receipt.json) · [S1 matched-sample receipt](../s1/runs/round2/optimized-warm-4-retry/receipt.json) · [S1 default receipt](../s1/runs/round2/optimized-warm/receipt.json) |
| Fast final/reference and fast final/preview blinds | Both pairs and their keys are AUSENTE. Their visual verdicts are `PENDING_OPERATOR_BLIND`. |
| REA quick | P1 receipts are AUSENTE. The handoff pins `RV_FB3D_VISDIFF_CLI` at `faacc4959d83f88d1e58c45f1ac8501ed88b2312` [MEASURED]. Quick returns pixel evidence with `incomplete` / `unknown` / `full_required`, rc **3 [CITED]**. The current REA worktree differs within the review subtree from that commit [MEASURED]. [HANDOFF_3D_CLI.md](~/Documentos/construct-rescate/build/rea/out/fb3d-cli-smoke-1205/HANDOFF_3D_CLI.md) |

The earlier A5D Reaction envelope `f4437c81d503b10208be16805219c344465e3347e86987ed77852b0aa73ab4f0` [MEASURED] binds **3 independent 256-sample replays [CITED]** on their common frames **252–269 [CITED]**. Its receipts are `24902f301bce7ea34f3c5a02dbacfd3d3532909863bb8a3d2e4e0f71a4289236`, `d6ef0f5b691e083972e793317c3b330ec8234f9d2bee66ec002febaf5111f02d`, and `669c43e94259051c43a6dca78eb5624eab3f921334b1eddd993083c0d4136595` [MEASURED]. It supplies historical Reaction evidence and the P1 screening method. P1 requires **5 replays per short shot [TARGET]**. [A5D result](../a5d/RESULT.md) · [A5D envelope](../a5d/runs/envelope.json)

## Check results

| Invocation | rc [MEASURED] | Output |
|---|---:|---|
| `check.sh positive` | 1 | `HOLD_PRODUCT_DISPATCH` |
| `check.sh [negative] cpu-substitution` | 1 | `HOLD_DEVICE` |
| `check.sh [negative] broken-reopen` | 1 | `HOLD_PAIR` |
| `check.sh [negative] wrong-transform` | 1 | `HOLD_COLOR` |
| `check.sh [negative] size-leak` | 1 | `HOLD_LABEL_EXPOSED` |
| Bare `check.sh`, invalid mode, missing negative or `negative positive` | 2 | Usage |
| Forced rejection of the equal-bitrate control | 2 | `INTERNAL_EQUAL_BITRATE_REJECTED` |
| Changed HEAD, launcher, seal or payload pin, or missing probe | 1 | `HOLD_PAIR` |

Both negative invocation forms returned the expected tokens. The bitrate control uses synthetic FFmpeg clips and FFprobe stream bitrates. Only the valid skewed pair above the **2% threshold [TARGET]** yields `HOLD_LABEL_EXPOSED` in the fixture. The mutated `HOLD_PAIR` cases exercised the Python gate directly. A simulated `READY` run with both live capability responses successful also passed the dispatch gate without archived hold receipts. Positive acceptance with real Studio media and the independently dispatched fixture seat remain AUSENTE. The local fixture runs are recorded in the verification receipt, SHA-256 `f1959d1ff8b3bbd0f926624008a981e721535e455084e876e37cd0475ba76c3a` [MEASURED]. [Checker](check.sh) · [Fix verification](runs/fix-verification.json)

The positive branch checks **at least 5** independent replays per shot at **256 samples or above [TARGET]**, freeze chronology, prod-gpu scope and environment, per-frame device readbacks, reopen tolerances, paired media hashes and the REA commit. Its evidence layout is `runs/{reaction,fast}/{final,preview}/{cold,warm}/dispatch.json`. Pair files use neutral identifiers and `A.mp4` / `B.mp4`. `runs/blind/audit.json` records an absolute `key_path` outside the checkout for the private key with mode `0600` [TARGET].

The documented repository-root ignore entry is `ab/p1/runs/`. The unlisted unit `.gitignore` was removed. The current repository has no active matching ignore rule, so `ab/p1/runs/` appears as untracked. The held runs directory contains no generated blind media or keys.

## Carbon review input

F2 requires the `pilot_unit.sh` owner to regenerate `r_ctx.md`. The previous pack SHA-256 was `20f08bd1a00996ff2e618fe914b13739bc4e862cab16c1cc4009c2b0e18bf513` [CITED]. The replacement input includes the owned files and dispatch witnesses with byte digests. The authoritative `SEATS.md` and `vp3d-prodgpu` strategy v3 §4 wave A row are AUSENTE from the assigned source files. The handoff identifies the `INTEGRATED_PLAYBACK` assignment from the writer brief. Carbon dispatch and envelope clearance remain AUSENTE. [Review input](runs/review-unit-files.md)

| Frozen PapersFast rule [CITED] | Application in this round |
|---|---|
| FA-0030 C2 | Live public launcher results and exact payload evidence bind the refusal to the checkout. |
| FA-0001 C1 | Keep integrated playback as the acceptance obligation and report the current hold. |
| FA-0034 | Preserve the prior probe and record command and fixture outputs. |
| FA-0006 C3, C8 | Bind findings and replay evidence to the exact candidate and keep F1 open. |
| FA-0019 C1 | Continue independent checker fixes under the product dispatch hold. |
| FA-0035 C8 | Identify the pack inputs that require regeneration and Carbon envelope preflight. |
| FA-0003 C2 | Include actual unit sources in the review input and flag missing authoritative sources. |
| FA-0037 C13, C15 | Record each cited production rule against the implementation or test that applies it. |

The repository route check returned `E_STALE_INDEX` for pre-existing A/B reports. This round used the direct, pinned Studio and P1 sources to verify the hold.
````

### `ab/p1/shot_fast.json`

SHA-256 `ce4163423af9bf56f9a0c9e6959b83da5e4b88f0b50a8d98c11bd2ac8211caa2` [MEASURED].

````json
{
  "schema": "vp3d.ab-shot/v1",
  "source": {
    "pilot_relative_to_home": "Documentos/vp3d-pilot",
    "worktree_pins": {
      "components/studio/pilot/pilot/evidence/u3/receipt.json": "aaee7661eb54482590b709531848d384494b4768cc05615ab8bb262b8d08992f",
      "components/studio/pilot/pilot/evidence/u3/takes.json": "733295a579ec8fcdac5987d2436761fff3b997c837aff5aba1f03ae6f4793873"
    },
    "root": "pilot/evidence/u3/out/replay-1202b",
    "receipt_sha256": "47f40d9e09a51b65461c500299619b1fa9b62d5feacb6fa0a55b97e9e4680888",
    "scene": "cold-a/baseline.blend",
    "scene_sha256": "1ebf7cd2ecdf48a2718f1ed2170b9d817802920e9617dbdae7222bb5015f8d68",
    "verified": "cold-a/baseline-verified.json",
    "verified_sha256": "29f9bcf5cc4cd8f3248845f7948e1de3d5a608b96f30b7b2532b98c6d18a510e",
    "curve_artifact_sha256": "9c6f64a261e487de8d5eb2161e4db75d1c6735a495440ad0d66bb1b77cbf4f74",
    "audio_take": "cold-a/take.mp4",
    "audio_take_sha256": "8a160f71a872c4e30aa3fb555cc47518d7bc4818594be942214f1a26ce13bf94"
  },
  "scene_name": "E2E-SET",
  "actions": [
    "ArmatureAction",
    "Key.002Action",
    "Key.003Action",
    "Key.004Action",
    "Key.005Action",
    "CINE E \u00b7 ReactionAction.002",
    "CINE E \u00b7 ReactionAction.003"
  ],
  "camera_cuts": [
    [
      1,
      "CINE A \u00b7 Notice"
    ],
    [
      55,
      "CINE B \u00b7 Approach"
    ],
    [
      203,
      "CINE C \u00b7 Contact"
    ],
    [
      222,
      "CINE D \u00b7 Ignition"
    ],
    [
      240,
      "CINE E \u00b7 Reaction"
    ]
  ],
  "excerpt_frames": [
    171,
    201
  ],
  "take_frames": [
    1,
    288
  ],
  "resolution": [
    1920,
    1080
  ],
  "fps": 24,
  "threads": 16,
  "display": {
    "device": "sRGB",
    "view": "AgX",
    "look": "None",
    "exposure": 0.0,
    "gamma": 1.0,
    "curve_mapping": false,
    "image_color_management": "FOLLOW_SCENE"
  },
  "codec": {
    "video": "libx264",
    "decoded_video": "h264",
    "preset": "fast",
    "crf": 12,
    "pix_fmt": "yuv420p",
    "color": "bt709",
    "range": "tv",
    "audio": "aac",
    "audio_bitrate": "192k",
    "sample_rate": 48000
  },
  "reference": {
    "engine": "BLENDER_EEVEE",
    "samples": 24,
    "denoiser": "OFF"
  },
  "candidate": {
    "engine": "CYCLES",
    "backend": "CUDA",
    "samples": 48,
    "denoiser": "OPENIMAGEDENOISE_IF_AVAILABLE"
  },
  "selection": {
    "rule": "Search every 24\u201348 frame inclusive window outside Reaction, within a single camera cut. Rank by the larger of mean camera-only and mean subject-only per-transition RMS screen displacement of Armature joint heads. Compare only anchors on screen in all three projections, with at least three eligible anchors per transition. Break ties by earliest start, then earliest end.",
    "camera": "CINE B \u00b7 Approach",
    "windows_ranked": 3300,
    "camera_mean_px_per_frame": 4.448586939439138,
    "subject_mean_px_per_frame": 14.854581417339382,
    "winning_score_px_per_frame": 14.854581417339382,
    "armature_joint_count": 24,
    "reaction_shot_sha256": "653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f"
  }
}
````

### `ab/p1/prereg.json`

SHA-256 `70c987dcd89a2a15d22a5173728a7669579077e737815adb5f5482ba1cc05c1a` [MEASURED].

````json
{
  "schema": "vp3d.p1-prereg/v1",
  "status": "HOLD_PRODUCT_DISPATCH",
  "candidate_metrics_started": false,
  "frozen_ns": null,
  "accepted_s1_commit": "d735024240a1c3e32e6024953aa94f980eb6cab7",
  "dispatch_surface": {
    "head": "4d040c2fd6ae32814ff91637ed0376134024970b",
    "launcher_sha256": "f8e1b3fe2e62af52994f413965a86708595e021702efc3ef9ff7bbeecfccd067",
    "release_seal_sha256": "c9c8e1d307c8c7126991e0acb77d3815e29e1f3172520fbdb01907a9391245d3",
    "payload_sha256": "9801f1e604b81f939e17dcfc785d3d7e76ef17b78be5049b5eddf2fccd719b48"
  },
  "dispatch_probe": {
    "path": "dispatch-probe.json",
    "sha256": "b5cb30003a6737f48113a4a153cefdc73b48f5a994ab5438b45b9e9bcce4dacb"
  },
  "dispatch_refusals": [
    {
      "path": "studio-default.json",
      "sha256": "a80ad74a3daf55a8639980c55c4fdea12b164d4a255abda3f73ff12a3720ed10"
    },
    {
      "path": "studio-release.json",
      "sha256": "90efb2599f5842f522110ec9eb521b3bc9f7e4b7f03f76a2028ab2b0342f715f"
    }
  ],
  "derivation": "Require an independently rendered, undenoised Cycles CUDA reference at 256 samples or above, covering the whole shot. At the same sample count, use five independent replays per short shot and compare all replay pairs on a shared contiguous roster. Take the smallest decoded per-frame SSIM over those pairs. The gross-defect floor is that minimum minus the A5D margin, bounded below by zero. Pin replay receipts and operands and freeze the derived limits before any candidate metric.",
  "ssim_absolute_margin": 0.12,
  "margin_source": "../a5d/prereg.json",
  "tile_rules": {
    "grid": [8, 6],
    "black_rgb8": 2,
    "black_fraction": 0.99,
    "black_reference_mean_rgb8": 16,
    "firefly_level_rgb8": 240,
    "firefly_reference_jump_rgb8": 96,
    "firefly_surround_jump_rgb8": 96,
    "firefly_fraction": 0.001
  },
  "tile_source": "../a5d/prereg.json",
  "screen_use": "Gross defects only. Require finite float inputs and filtered outputs wherever exposed, valid decoded RGB8, and no unexpected black or firefly tiles. REA quick supplies pixel evidence. The visual verdict remains PENDING_OPERATOR_BLIND.",
  "shots": {
    "reaction": {
      "shot_sha256": "653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f",
      "observed_ssim_min": null,
      "ssim_min": null
    },
    "fast": {
      "shot_sha256": "ce4163423af9bf56f9a0c9e6959b83da5e4b88f0b50a8d98c11bd2ac8211caa2",
      "observed_ssim_min": null,
      "ssim_min": null
    }
  }
}
````

### `ab/p1/runs/dispatch-probe.json`

SHA-256 `b5cb30003a6737f48113a4a153cefdc73b48f5a994ab5438b45b9e9bcce4dacb` [MEASURED].

````json
{
  "accepted_s1_commit": "d735024240a1c3e32e6024953aa94f980eb6cab7",
  "surface": {
    "head": "4d040c2fd6ae32814ff91637ed0376134024970b",
    "launcher_sha256": "f8e1b3fe2e62af52994f413965a86708595e021702efc3ef9ff7bbeecfccd067",
    "release_seal_sha256": "c9c8e1d307c8c7126991e0acb77d3815e29e1f3172520fbdb01907a9391245d3",
    "payload_sha256": "9801f1e604b81f939e17dcfc785d3d7e76ef17b78be5049b5eddf2fccd719b48"
  },
  "mem_available_kib": 55315272,
  "cgroup": "/user.slice/user-1000.slice/user@1000.service/app.slice/run-r4e097383f0b043b28c1fbb214c78c522.scope",
  "cpu_affinity": "0-15",
  "memory_high_bytes": 15032385536,
  "memory_max_bytes": 17179869184,
  "swap_max_bytes": 0,
  "default_rc": 1,
  "default_result": {
    "detail": "installed payload file set does not match the release seal",
    "next_command": [
      "viewpoint-studio",
      "--list-capabilities"
    ],
    "reason": "registry_stale",
    "retry_when": "the complete pinned contract release is reinstalled"
  },
  "episode_rc": 1,
  "episode_result": {
    "detail": "installed payload file set does not match the release seal",
    "next_command": [
      "viewpoint-studio",
      "--episode",
      "--list-capabilities"
    ],
    "reason": "registry_stale",
    "retry_when": "after reinstalling the complete pinned release"
  }
}
````

### `ab/p1/runs/dispatch-probe.round1.json`

SHA-256 `7febeea23c2e48ba815aac871e5755c9c4179766a7cc09cb3ba12baa4e1cb74c` [MEASURED].

````json
{
  "mem_available_kib": 55301592,
  "cgroup": "/user.slice/user-1000.slice/user@1000.service/app.slice/run-rcaf253e694cb45e0bbb873a248e26d54.scope",
  "cpu_affinity": "0-15",
  "memory_high_bytes": 15032385536,
  "memory_max_bytes": 17179869184,
  "swap_max_bytes": 0,
  "default_rc": 1,
  "episode_rc": 1,
  "default_result": {
    "detail": "installed payload file set does not match the release seal",
    "next_command": [
      "viewpoint-studio",
      "--list-capabilities"
    ],
    "reason": "registry_stale",
    "retry_when": "the complete pinned contract release is reinstalled"
  },
  "episode_result": {
    "detail": "installed payload file set does not match the release seal",
    "next_command": [
      "viewpoint-studio",
      "--episode",
      "--list-capabilities"
    ],
    "reason": "registry_stale",
    "retry_when": "after reinstalling the complete pinned release"
  }
}
````

### `ab/p1/runs/studio-default.json`

SHA-256 `a80ad74a3daf55a8639980c55c4fdea12b164d4a255abda3f73ff12a3720ed10` [MEASURED].

````json
{"detail":"installed payload file set does not match the release seal","next_command":["viewpoint-studio","--list-capabilities"],"reason":"registry_stale","retry_when":"the complete pinned contract release is reinstalled"}
````

### `ab/p1/runs/studio-release.json`

SHA-256 `90efb2599f5842f522110ec9eb521b3bc9f7e4b7f03f76a2028ab2b0342f715f` [MEASURED].

````json
{"detail":"installed payload file set does not match the release seal","next_command":["viewpoint-studio","--episode","--list-capabilities"],"reason":"registry_stale","retry_when":"after reinstalling the complete pinned release"}
````

### `ab/p1/runs/fix-verification.json`

SHA-256 `f1959d1ff8b3bbd0f926624008a981e721535e455084e876e37cd0475ba76c3a` [MEASURED].

````json
{
  "checker_sha256": "2fb40dde1029c57e1cb8cd6ba69dcf11dd0c7f83172c64463753de0624d1cf3a",
  "prereg_sha256": "70c987dcd89a2a15d22a5173728a7669579077e737815adb5f5482ba1cc05c1a",
  "commands": [
    {
      "argv": [
        "ab/p1/check.sh",
        "positive"
      ],
      "rc": 1,
      "stdout": "HOLD_PRODUCT_DISPATCH",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative",
        "cpu-substitution"
      ],
      "rc": 1,
      "stdout": "HOLD_DEVICE",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "cpu-substitution"
      ],
      "rc": 1,
      "stdout": "HOLD_DEVICE",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative",
        "broken-reopen"
      ],
      "rc": 1,
      "stdout": "HOLD_PAIR",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "broken-reopen"
      ],
      "rc": 1,
      "stdout": "HOLD_PAIR",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative",
        "wrong-transform"
      ],
      "rc": 1,
      "stdout": "HOLD_COLOR",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "wrong-transform"
      ],
      "rc": 1,
      "stdout": "HOLD_COLOR",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative",
        "size-leak"
      ],
      "rc": 1,
      "stdout": "HOLD_LABEL_EXPOSED",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "size-leak"
      ],
      "rc": 1,
      "stdout": "HOLD_LABEL_EXPOSED",
      "stderr": "",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh"
      ],
      "rc": 2,
      "stdout": "",
      "stderr": "Usage: check.sh positive | [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative"
      ],
      "rc": 2,
      "stdout": "",
      "stderr": "Usage: check.sh positive | [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "negative",
        "positive"
      ],
      "rc": 2,
      "stdout": "",
      "stderr": "Usage: check.sh positive | [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}",
      "passed": true
    },
    {
      "argv": [
        "ab/p1/check.sh",
        "bogus"
      ],
      "rc": 2,
      "stdout": "",
      "stderr": "Usage: check.sh positive | [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}",
      "passed": true
    }
  ],
  "injected_controls": [
    {
      "control": "changed head",
      "output": "HOLD_PAIR",
      "expected": "HOLD_PAIR",
      "passed": true
    },
    {
      "control": "changed launcher_sha256",
      "output": "HOLD_PAIR",
      "expected": "HOLD_PAIR",
      "passed": true
    },
    {
      "control": "changed release_seal_sha256",
      "output": "HOLD_PAIR",
      "expected": "HOLD_PAIR",
      "passed": true
    },
    {
      "control": "changed payload_sha256",
      "output": "HOLD_PAIR",
      "expected": "HOLD_PAIR",
      "passed": true
    },
    {
      "control": "missing probe",
      "output": "HOLD_PAIR",
      "expected": "HOLD_PAIR",
      "passed": true
    },
    {
      "control": "admitted READY dispatch ignores archived hold",
      "output": "PASS",
      "expected": "PASS",
      "passed": true
    },
    {
      "control": "equal-bitrate control rejects",
      "output": "INTERNAL_EQUAL_BITRATE_REJECTED",
      "expected": "INTERNAL_EQUAL_BITRATE_REJECTED",
      "rc": 2,
      "expected_rc": 2,
      "passed": true
    }
  ]
}
````

