"""Check the frozen bytes and verify a software-rendered SET replay."""
from datetime import datetime, time
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
TAKE = Path("frozen/takes/run-mck55gvf/render")
BLEND = TAKE / "take.blend"
GIB = 1024 ** 3
CGROUP = Path("/sys/fs/cgroup")
FIRST, COUNT = 156, 24
FRAMES = tuple(range(FIRST, FIRST + COUNT))
SIZE = (640, 360)
MIN_SSIM = 0.90
PROOF_MOVIE = "proof/proxy.mp4"
PROOF_RECEIPT = "evidence/check-positive.json"
SCOPE_RECEIPT = "proof/scope.stdout"
TOOLS = {"capture.py", "check.sh", "render_proxy.py", "verify.py"}
SEALED_OUTPUTS = {"FAILURE_INDEX.json", "RESULT.md"}
SCOPE = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
         "--expand-environment=no", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
         "-p", "MemorySwapMax=0", "--", "/usr/bin/taskset", "-c", "0-15"]
SOFTWARE_ENV = {
    "CUDA_VISIBLE_DEVICES": "", "NVIDIA_VISIBLE_DEVICES": "none",
    "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe",
    "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
    "MESA_SHADER_CACHE_DISABLE": "true", "LP_NUM_THREADS": "4",
    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
}
ENV = {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC",
       "PYTHONDONTWRITEBYTECODE": "1"}


class DigestMismatch(ValueError):
    pass


class ReplayMismatch(ValueError):
    pass


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_file(path, pin):
    if not path.is_file():
        raise ValueError(f"input_missing:{path}")
    observed = sha(path)
    if observed != pin["sha256"] or path.stat().st_size != pin["bytes"]:
        raise DigestMismatch(f"input_sha256_mismatch:{path.name}")


def frame_pin(frame):
    return f"proof/frames/{frame:03d}.png"


def frame_identity(path):
    from PIL import Image

    with Image.open(path) as image:
        if image.format != "PNG" or image.size != SIZE or image.mode != "RGB":
            raise ValueError(f"proxy_frame_format:{path.name}")
        stamp = image.info.get("Frame")
        if not isinstance(stamp, str) or not stamp.isascii() or not stamp.isdecimal():
            raise ValueError(f"proxy_frame_stamp_missing:{path.name}")
        digest = hashlib.sha256(stamp.encode("ascii") + b"\0")
        digest.update(image.tobytes())
        return digest.hexdigest()


def validate_pins(manifest, *, sealed):
    if manifest["schema"] != "rp4.studio-incumbent.v1" or manifest["unit"] != "SN-A-INCUMBENT":
        raise ValueError("manifest_identity")
    required = TOOLS | {str(BLEND)}
    subtrees = ["frozen"]
    if sealed:
        if manifest.get("status") != "PASS_INCUMBENT_FREEZE":
            raise ValueError("manifest_incomplete")
        required.update(SEALED_OUTPUTS | {PROOF_MOVIE, PROOF_RECEIPT, SCOPE_RECEIPT,
                                           "proof/ssim.txt", "proof/set-reopen.json"})
        required.update(frame_pin(frame) for frame in FRAMES)
        required.update(command["receipt"] for command in manifest["commands"] if "receipt" in command)
        subtrees += ["proof", "evidence"]
    roster = required | {str(path.relative_to(ROOT)) for name in subtrees
                         for path in (ROOT / name).rglob("*")
                         if path.is_file() or path.is_symlink()}
    pins = manifest["files"]
    if missing := roster - pins.keys():
        raise ValueError(f"manifest_pin_missing:{min(missing)}")
    if extra := pins.keys() - roster:
        raise ValueError(f"manifest_file_missing:{min(extra)}")
    for path, pin in pins.items():
        local = ROOT / path
        if not local.is_relative_to(ROOT) or local.resolve() != local:
            raise ValueError(f"manifest_path_not_canonical:{path}")
        check_file(local, pin)


def verify_replay_identity(observed, expected, *, digest_key="frame_identity_sha256"):
    if observed["movie_frames_zero_based"] != list(FRAMES):
        raise ReplayMismatch("proxy_frame_clock_mismatch")
    digests = observed[digest_key]
    if digests.keys() != expected[digest_key].keys():
        raise ReplayMismatch("proxy_frame_roster_mismatch")
    for frame in FRAMES:
        if digests[str(frame)] != expected[digest_key][str(frame)]:
            raise ReplayMismatch(f"proxy_frame_order_mismatch:{frame}")
    if observed["movie_sha256"] != expected["movie_sha256"]:
        raise ReplayMismatch("proxy_movie_sha256_mismatch")


def validate_seal(manifest):
    validate_pins(manifest, sealed=True)
    pins = manifest["files"]
    receipt = load(ROOT / PROOF_RECEIPT)
    if (manifest["failure_index"] != "FAILURE_INDEX.json"
            or manifest["replay"]["proof_receipt"] != PROOF_RECEIPT
            or manifest["replay"]["proof_movie"] != PROOF_MOVIE
            or manifest["replay"]["scope_receipt"] != SCOPE_RECEIPT
            or manifest["replay"]["scene"] != str(BLEND)
            or manifest["replay"]["result"] != receipt
            or receipt["source_scene_sha256"] != pins[str(BLEND)]["sha256"]):
        raise ValueError("frozen_replay_receipt_binding")
    archived = {"movie_frames_zero_based": list(FRAMES),
                "movie_sha256": pins[PROOF_MOVIE]["sha256"],
                "frame_sha256": {str(frame): pins[frame_pin(frame)]["sha256"] for frame in FRAMES}}
    verify_replay_identity(receipt, archived, digest_key="frame_sha256")
    verify_replay_identity(load(ROOT / SCOPE_RECEIPT), archived, digest_key="frame_sha256")
    return dict(receipt, frame_identity_sha256={str(frame): frame_identity(ROOT / frame_pin(frame))
                                               for frame in FRAMES})


def fail(reason, retry_when, mode):
    print(json.dumps({"reason": reason, "retry_when": retry_when,
                      "next_command": ["./check.sh", mode]}, sort_keys=True))


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            _, count, unit = line.split()
            if unit == "kB":
                return int(count) * 1024
    raise ValueError("mem_available_unverified")


def admit():
    if time(0, 10) <= datetime.now(ZoneInfo("Europe/Madrid")).time() < time(8, 45):
        raise ValueError("toro_window_before_0845_europe_madrid")
    scopes = {}
    for scope in CGROUP.rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() == str(8 * GIB):
                scopes[str(scope)] = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            if scope.exists() and (scope / "memory.max").exists():
                raise
    mem = available()
    reserved = sum(8 * GIB - used for used in scopes.values() if GIB // 4 <= used < 8 * GIB)
    return {"measurement_tag": "[MEASURED]", "available_bytes": mem,
            "outstanding_bytes": reserved, "new_scope_bytes": 8 * GIB,
            "projected_headroom_bytes": mem - reserved - 8 * GIB, "live_8g_bytes": scopes}


def invoke(argv, work, environment, name, commands):
    out, err = work / f"{name}.stdout", work / f"{name}.stderr"
    with out.open("wb") as stdout, err.open("wb") as stderr:
        result = subprocess.run(argv, cwd=work, env=environment, stdout=stdout,
                                stderr=stderr, timeout=900, check=False)
    commands.append({"argv": argv, "rc": result.returncode,
                     "stdout": out.name, "stderr": err.name})
    if result.returncode:
        diagnostic = err.read_text(errors="replace")[-1400:]
        if name == "scope":
            diagnostic = out.read_text(errors="replace").strip() + " " + diagnostic
        raise ValueError(f"{name}_rc_{result.returncode}:{diagnostic}")


def render(work, scene_file, parent_nice):
    """Run all media work inside the admitted scope."""
    group = CGROUP / Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
    limits = {name: int((group / name).read_text()) for name in
              ("memory.high", "memory.max", "memory.swap.max")}
    cpus = sorted(os.sched_getaffinity(0))
    child_nice = os.nice(0)
    if child_nice != parent_nice:
        raise ValueError(f"effective_niceness_mismatch:{parent_nice}:{child_nice}")
    if (group.suffix != ".scope" or cpus != list(range(16))
            or limits != {"memory.high": 6 * GIB, "memory.max": 8 * GIB, "memory.swap.max": 0}):
        raise ValueError("effective_scope_mismatch")
    if available() < 20 * GIB:
        raise ValueError("ram_checkpoint_before_render_hold")
    (work / "frames").mkdir()
    env = dict(ENV, **SOFTWARE_ENV, PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work),
               XDG_CACHE_HOME=str(work), XDG_CONFIG_HOME=str(work), BLENDER_USER_CONFIG=str(work))
    commands = []
    isolated = ["/usr/bin/bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net",
                "--bind", str(work), str(work), "--chdir", str(work), "--"]
    invoke(isolated + ["/usr/bin/eglinfo", "-B", "-p", "surfaceless"], work, env, "egl", commands)
    renderer_lines = [line for line in (work / "egl.stdout").read_text().splitlines()
                      if "profile renderer:" in line]
    if not renderer_lines or any("llvmpipe" not in line.lower() for line in renderer_lines):
        raise ValueError("software_egl_renderer_unverified")
    renderer = renderer_lines[0].split("renderer:", 1)[1].strip()
    invoke(isolated + ["/usr/bin/blender", "-b", "--factory-startup", "--disable-autoexec",
            "-noaudio", "-t", "4", str(scene_file), "--python-exit-code", "2",
            "--python", str(ROOT / "render_proxy.py"), "--", str(work)],
           work, env, "blender", commands)
    if available() < 20 * GIB:
        raise ValueError("ram_checkpoint_after_render_hold")
    if sorted(path.name for path in (work / "frames").glob("*.png")) != [
            f"{frame:03d}.png" for frame in FRAMES]:
        raise ValueError("proxy_frame_roster")
    frame_sha, ordered_sha = {}, {}
    for frame in FRAMES:
        path = work / "frames" / f"{frame:03d}.png"
        ordered_sha[str(frame)] = frame_identity(path)
        frame_sha[str(frame)] = sha(path)
    if len(set(ordered_sha.values())) != COUNT:
        raise ValueError("proxy_duplicate_frames")

    proxy_pattern = str(work / "frames" / "%03d.png")
    source_pattern = str(ROOT / TAKE / "frames" / "%03d.png")
    ffmpeg = ["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-filter_threads", "1",
              "-filter_complex_threads", "1"]
    png_args = ["-threads", "2", "-framerate", "24", "-start_number", str(FIRST)]
    invoke(ffmpeg + png_args + ["-i", proxy_pattern] + png_args + ["-i", source_pattern,
            "-filter_complex", "[0:v]format=yuv420p[p];[1:v]scale=640:360:flags=area,"
            "format=yuv420p[s];[p][s]ssim=stats_file=ssim.txt:shortest=1",
            "-frames:v", str(COUNT), "-f", "null", "-"], work, env, "compare", commands)
    ssim = [float(line.split(" All:", 1)[1].split()[0])
            for line in (work / "ssim.txt").read_text().splitlines()]
    if len(ssim) != COUNT or any(not MIN_SSIM <= value <= 1 for value in ssim):
        raise ValueError(f"proxy_ssim_below_threshold:{ssim}")

    movie = work / "proxy.mp4"
    invoke(ffmpeg + png_args + ["-i", proxy_pattern, "-frames:v", str(COUNT), "-an",
            "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(movie)], work, env, "encode", commands)
    invoke(["/usr/bin/ffprobe", "-v", "error", "-threads", "2", "-count_frames",
            "-select_streams", "v:0", "-show_entries",
            "stream=width,height,r_frame_rate,nb_read_frames", "-of", "json", str(movie)],
           work, env, "decode", commands)
    if load(work / "decode.stdout")["streams"] != [
            {"width": SIZE[0], "height": SIZE[1], "r_frame_rate": "24/1",
             "nb_read_frames": str(COUNT)}]:
        raise ValueError("proxy_decode_clock")
    return {"measurement_tag": "[MEASURED]", "movie_frames_zero_based": list(FRAMES),
            "set_frames_one_based": [frame + 1 for frame in FRAMES],
            "pixels": list(SIZE), "fps": 24, "movie_sha256": sha(movie),
            "frame_sha256": frame_sha, "frame_identity_sha256": ordered_sha,
            "ssim": ssim, "min_ssim": min(ssim),
            "mean_ssim": sum(ssim) / COUNT,
            "ssim_gate": {"tag": "[TARGET]", "minimum_per_frame": MIN_SSIM},
            "scene": {**load(work / "set-reopen.json"), "renderer": renderer},
            "commands": commands,
            "scope": {"cgroup": str(group), "limits_bytes": limits, "cpus": cpus,
                      "nice": child_nice, "parent_nice": parent_nice}}


def order_contrasts(expected):
    original = [frame_identity(ROOT / frame_pin(frame)) for frame in FRAMES]
    swapped = original.copy()
    swapped[0], swapped[1] = swapped[1], swapped[0]
    identical = original.copy()
    a, b = FRAMES.index(168), FRAMES.index(169)
    identical[a], identical[b] = identical[b], identical[a]
    rejected = {}
    contrasts = (("reverse", list(reversed(original)), FIRST),
                 ("swap_adjacent", swapped, FIRST), ("swap_identical_pixels", identical, FRAMES[a]))
    for name, digests, first_change in contrasts:
        observed = dict(expected, frame_identity_sha256=dict(zip(map(str, FRAMES), digests)))
        try:
            verify_replay_identity(observed, expected)
        except ReplayMismatch as error:
            if str(error) != f"proxy_frame_order_mismatch:{first_change}":
                raise
            rejected[name] = str(error)
        else:
            raise ValueError(f"frame_order_contrast_accepted:{name}")
    print(json.dumps({"reason": f"proxy_frame_order_mismatch:{FIRST}", "contrasts": rejected,
                      "retry_when": "restore the frozen frame order", "next_command": ["./check.sh", "positive"]},
                     sort_keys=True))
    return 1


def main(mode):
    manifest = load(ROOT / "MANIFEST.json")
    pins = manifest["files"]
    check_file(ROOT / BLEND, pins[str(BLEND)])
    if mode == "negative":
        with tempfile.TemporaryDirectory(prefix=".contrast-", dir=ROOT) as tmp:
            mutated = Path(tmp) / BLEND.name
            shutil.copyfile(ROOT / BLEND, mutated)
            with mutated.open("r+b") as stream:
                first = stream.read(1)
                stream.seek(0)
                stream.write(bytes([first[0] ^ 1]))
            try:
                check_file(mutated, pins[str(BLEND)])
            except DigestMismatch as error:
                fail(str(error), "restore the frozen take.blend SHA-256", "positive")
                return 1
        raise ValueError("tamper_was_accepted")

    expected = validate_seal(manifest)
    if mode == "negative-order":
        return order_contrasts(expected)
    ram = admit()
    if ram["projected_headroom_bytes"] < 20 * GIB:
        raise ValueError("ram_admission_hold")
    with tempfile.TemporaryDirectory(prefix=".replay-", dir=ROOT) as tmp:
        work = Path(tmp)
        parent_nice = os.nice(0)
        scope_cmd = SCOPE + ["/usr/bin/python3", "-I", "-B", str(ROOT / "verify.py"),
                             "--inside-scope", str(work), str(parent_nice)]
        outer_env = {"PATH": "/usr/bin:/bin", **ENV}
        for key in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
            if key in os.environ:
                outer_env[key] = os.environ[key]
        commands = []
        invoke(scope_cmd, work, outer_env, "scope", commands)
        result = load(work / "scope.stdout")
        verify_replay_identity(result, expected)
        if result["scope"]["nice"] != parent_nice:
            raise ValueError("scope_receipt_niceness_mismatch")
        result["commands"] = commands + result["commands"]
        result["ram_admission"] = ram
        result["source_scene_sha256"] = pins[str(BLEND)]["sha256"]
        print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) == 2 else "invalid"
    try:
        if len(sys.argv) == 4 and sys.argv[1] == "--inside-scope":
            work = Path(sys.argv[2]).resolve(strict=True)
            if work.parent != ROOT or not work.name.startswith(".replay-"):
                raise ValueError("unrecognized_scope_work_directory")
            check_file(ROOT / BLEND, load(ROOT / "MANIFEST.json")["files"][str(BLEND)])
            print(json.dumps(render(work, ROOT / BLEND, int(sys.argv[3])), sort_keys=True))
            sys.exit(0)
        if mode not in {"positive", "negative", "negative-order"}:
            raise ValueError("usage: ./check.sh positive|negative|negative-order")
        sys.exit(main(mode))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError,
            subprocess.TimeoutExpired) as error:
        fail(str(error), "correct the reported precondition and rerun", "positive")
        sys.exit(2)
