# SPDX-License-Identifier: AGPL-3.0-only
"""Rehearse private-file admission with an owner-approved synthetic OBS-style export."""
import argparse
from contextlib import ExitStack, contextmanager, redirect_stderr
import fcntl
from hashlib import sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

RECEIPT = "clip_receipt.json"
PREFLIGHT_RECEIPT = "private_clip_preflight.json"
SCRATCH_BYTES = 64 << 20
TRANSFER_BYTES = SCRATCH_BYTES + (2 << 20)
SANDBOX_TIMEOUT = 240
NAMESPACES = ("mnt", "pid", "net")
SANDBOX_ENV = {"LANG": "C", "PATH": "/usr/bin"}
WORKER_ENV = {"PWD", "LANG", "PATH", "LC_CTYPE", "PYTHONPATH", "TMPDIR", "SHLVL",
              "AF_PROC_BACKEND", "AF_PROC_PIDNS_PROC"}
SOURCE = Path(__file__).resolve().parent
SCHEMA = SOURCE / "obs_clip_receipt.schema.json"
COMPONENT = SOURCE.parent
VISION = COMPONENT.parent / "vision-engine" / "visioncore"
VISION_FILES = {
    "vision_init": VISION / "__init__.py",
    "vision_canon": VISION / "canon.py",
    "vision_errors": VISION / "errors.py",
    "vision_frame": VISION / "frame.py",
    "vision_layout": VISION / "layout.py",
    "vision_params": VISION / "params.py",
    "vision_schema": VISION / "schemas/vqa.frame.v1.schema.json",
}
DEPENDENCY_FILES = {
    "ffmpeg": Path("/usr/bin/ffmpeg"),
    "ffprobe": Path("/usr/bin/ffprobe"),
    "contracts": COMPONENT / "contracts/PINS.json",
    **VISION_FILES,
}
PACKAGES = ("jsonschema", "jsonschema_specifications", "referencing", "attr", "attrs",
            "rpds", "typing_extensions", "PIL")
UNAVAILABLE = {"redacted_regions", "omitted_hold_intervals"}
STATUS = {0: "OK", 3: "LIVE_EXECUTION_PARKED", 10: "PRIVATE_INPUT_REFUSED",
          11: "DEPENDENCY_PREFLIGHT_REFUSED", 12: "SOURCE_DIGEST_MISMATCH",
           13: "CLIP_MEDIA_REFUSED", 14: "CLIP_WITNESS_MISMATCH",
           15: "PRIVACY_EPOCH_STALE", 16: "CONFINEMENT_UNPROVED",
           17: "PRIVACY_WITNESS_MISMATCH"}
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate admission field")
    return result


def _absolute(path):
    value = Path(path)
    if not value.is_absolute() or str(value) != path or value.anchor != "/" or ".." in value.parts:
        raise ValueError("expected an exact absolute local path")
    return value


def _open_dir(path):
    """Walk the exact approved path without following any symlink."""
    fd = os.open("/", DIR_FLAGS)
    try:
        for name in path.parts[1:]:
            child = os.open(name, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def _owned_fd(fd):
    try:
        yield fd
    finally:
        os.close(fd)


def _fixture_json(request, *, owned=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(request, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 8192:
            raise ValueError("invalid fixture JSON extent")
        if owned and (info.st_uid != os.geteuid() or info.st_mode & 0o022):
            raise ValueError("fixture approval must be owner-controlled")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or os.fstat(stream.fileno()).st_ctime_ns != info.st_ctime_ns:
            raise ValueError("fixture JSON changed")
    try:
        return json.loads(data, object_pairs_hook=_unique_object)
    except RecursionError as exc:
        raise ValueError("fixture JSON nested too deeply") from exc


def _approval(path, request):
    approval = _fixture_json(request, owned=True)
    if (not isinstance(approval, dict) or set(approval) != {
            "scope", "path", "sha256", "privacy_cleared", "unavailable",
            "window", "mask", "privacy_epoch"} or
            approval["scope"] != "owned_synthetic_fixture" or approval["privacy_cleared"] is not True or
            approval["path"] != str(path) or
            not isinstance(approval["sha256"], str) or
            re.fullmatch(r"[a-f0-9]{64}", approval["sha256"]) is None):
        raise ValueError("fixture admission refused")
    unavailable = approval["unavailable"]
    if (not isinstance(unavailable, list) or
            any(not isinstance(item, str) or item not in UNAVAILABLE for item in unavailable) or
            len(set(unavailable)) != len(unavailable)):
        raise ValueError("invalid unavailable evidence declaration")
    window, mask, epoch = (approval[key] for key in ("window", "mask", "privacy_epoch"))
    if not isinstance(window, dict) or window.keys() != {"start_pts", "end_pts", "time_base"}:
        raise ValueError("invalid approved presentation window")
    start, end, base = (window[key] for key in ("start_pts", "end_pts", "time_base"))
    if (type(start) is not int or type(end) is not int or not -(1 << 63) <= start < end < 1 << 63
            or not isinstance(base, dict) or base.keys() != {"numerator", "denominator"}
            or any(type(value) is not int or not 0 < value < 1 << 31 for value in base.values())):
        raise ValueError("invalid approved presentation window")
    if not isinstance(mask, list) or len(mask) > 32 or bool(mask) != ("redacted_regions" in unavailable):
        raise ValueError("invalid approved mask")
    for region in mask:
        if (not isinstance(region, dict) or region.keys() != {"x", "y", "width", "height"}
                or any(type(value) is not int or not 0 <= value <= 8192 for value in region.values())
                or not region["width"] or not region["height"]):
            raise ValueError("invalid approved mask rectangle")
    if type(epoch) is not int or not 0 <= epoch < 1 << 63:
        raise ValueError("invalid approved privacy epoch")
    return {key: approval[key] for key in ("scope", "sha256", "window", "mask", "privacy_epoch")} | {
        "unavailable": sorted(unavailable)}


def _current_epoch(path):
    state = _fixture_json(path, owned=True)
    if (not isinstance(state, dict) or state.keys() != {"privacy_epoch"}
            or type(state["privacy_epoch"]) is not int or not 0 <= state["privacy_epoch"] < 1 << 63):
        raise ValueError("invalid current fixture privacy epoch")
    return state["privacy_epoch"]


def _dependency_pins(request):
    if request is None:
        raise ValueError("fixture dependency pins required")
    pins = _fixture_json(request)
    if (not isinstance(pins, dict) or pins.keys() != DEPENDENCY_FILES.keys() or
            any(not isinstance(value, str) or re.fullmatch(r"[a-f0-9]{64}", value) is None
                for value in pins.values())):
        raise ValueError("invalid fixture dependency pins")
    return pins


def _require_scope():
    hierarchy, controllers, scope = Path("/proc/self/cgroup").read_text().strip().split(":", 2)
    if hierarchy != "0" or controllers or not scope.endswith(".scope"):
        raise ValueError("missing memory scope")
    cgroup = Path("/sys/fs/cgroup") / scope.lstrip("/")
    limits = {"memory.high": str(6 << 30), "memory.max": str(8 << 30), "memory.swap.max": "0"}
    if any((cgroup / name).read_text().strip() != expected for name, expected in limits.items()):
        raise ValueError("incorrect memory scope")


def _sandbox():
    argv = ["/usr/bin/bwrap", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts",
            "--die-with-parent", "--new-session", "--clearenv", "--setenv", "LANG", "C",
            "--setenv", "PATH", "/usr/bin", "--setenv", "PYTHONPATH", "/deps",
            "--setenv", "TMPDIR", "/scratch",
            "--setenv", "AF_PROC_BACKEND", "pidns",
            "--setenv", "AF_PROC_PIDNS_PROC", "/proc/1/fd/9",
            "--proc", "/proc", "--dev", "/dev"]

    def bind(source, target):
        argv.extend(("--ro-bind", str(source), str(target)))

    for path in ("/usr/lib", "/etc/ld.so.cache", "/etc/alternatives",
                 "/usr/bin/bash", "/usr/bin/unshare", "/usr/bin/ffmpeg", "/usr/bin/ffprobe"):
        bind(path, path)
    for root in ("/lib", "/lib64"):
        if Path(root).is_symlink():
            target = os.readlink(root)
            if target != "usr/lib":
                bind("/" + target, "/" + target)
            argv.extend(("--symlink", target, root))
        elif Path(root).is_dir():
            bind(root, root)
    bind(Path(sys.executable).resolve(strict=True), "/usr/bin/python3")
    for name in PACKAGES:
        spec = find_spec(name)
        if spec is None or spec.origin is None:
            raise ValueError("fixture dependency missing")
        module = Path(spec.origin).resolve(strict=True)
        source = module.parent if spec.submodule_search_locations else module
        bind(source, "/deps/" + (name if spec.submodule_search_locations else source.name))

    component = Path("/tool/video-rea")
    for path in VISION_FILES.values():
        bind(path, component.parent / "vision-engine/visioncore" / path.relative_to(VISION))
    for name in ("__init__.py", "__main__.py", "obs.py", "obs_worker.py", SCHEMA.name,
                 "ingest.py", "media.py", "proc.py", "queue.py", "records.py", "timeline.py"):
        bind(SOURCE / name, component / "source" / name)
    for name in ("PINS.json", "rea.frame_v1.schema.json", "rea.video_source_v1.schema.json",
                 "rea.keyframe_set_v1.schema.json"):
        bind(COMPONENT / "contracts" / name, component / "contracts" / name)
    return argv + ["--chdir", str(component)]


def _nested_command(*command):
    # The witness is opened against Bubblewrap's procfs before the inner remount.
    return ["--", "/usr/bin/bash", "-c",
            'exec 9</proc && exec /usr/bin/unshare --user --map-root-user --pid --fork '
            '--mount-proc --kill-child -- "$@"',
            "obs-fixture", *command]


def _scratch_mount():
    return ["--size", str(SCRATCH_BYTES), "--tmpfs", "/scratch"]


def _namespace_ids():
    return [os.stat(f"/proc/self/ns/{name}").st_ino for name in NAMESPACES]


def _check_confinement(sentinel, outer_pid, outer_namespaces, verify):
    from .proc import require_namespace

    require_namespace()
    if not all(inner != outer for inner, outer in zip(_namespace_ids(), outer_namespaces, strict=True)):
        raise ValueError("host namespace visible")
    # The W1 witness itself must also be a private procfs, outside the inner PID namespace.
    for path in (sentinel, f"/proc/{outer_pid}/status",
                 f'{os.environ["AF_PROC_PIDNS_PROC"]}/{outer_pid}/status'):
        try:
            os.stat(path)
        except FileNotFoundError:
            continue
        raise ValueError("host sentinel or process visible")
    if os.environ.keys() - WORKER_ENV:
        raise ValueError("inherited environment visible")
    interfaces = Path("/proc/net/dev").read_text().splitlines()[2:]
    if [row.split(":", 1)[0].strip() for row in interfaces] != ["lo"]:
        raise ValueError("non-loopback network interface visible")
    mounts = {}
    for row in Path("/proc/self/mountinfo").read_text().splitlines():
        entry, fs = row.split(" - ", 1)
        _, _, _, _, target, flags, *propagation = entry.split()
        if propagation:
            raise ValueError("mount propagation is not private")
        mounts[target] = (fs.split()[0], flags.split(","))
    scratch = os.statvfs("/scratch")
    if (mounts["/scratch"][0] != "tmpfs" or "rw" not in mounts["/scratch"][1]
            or scratch.f_frsize * scratch.f_blocks != SCRATCH_BYTES):
        raise ValueError("missing scratch capacity proof")
    readonly = ("/", "/input/clip", "/dev", "/dev/pts") + (("/retained",) if verify else ())
    if any("ro" not in mounts[path][1] for path in readonly):
        raise ValueError("writable mount outside the scratch boundary")
    if any("rw" in flags for path, (_, flags) in mounts.items()
           if path not in {"/scratch", "/proc", "/dev/null", "/dev/zero", "/dev/full",
                           "/dev/random", "/dev/urandom", "/dev/tty"}):
        raise ValueError("unexpected writable mount")


def _privacy_witness(bundle, policy):
    # The delivered fixture is already cropped and redacted. Refuse any
    # occurrence outside the allowed window or with visible pixels in the mask.
    from PIL import Image

    clip_receipt = (bundle / RECEIPT).read_bytes()
    decoded = json.loads(clip_receipt)
    window = policy["window"]
    stream = decoded["stream"]
    if (stream["time_base"] != window["time_base"] or
            any(not window["start_pts"] <= row["pts"] < window["end_pts"]
                for row in decoded["occurrences"])):
        raise ValueError("occurrence outside the approved window")
    rectangles = [(r["x"], r["y"], r["x"] + r["width"], r["y"] + r["height"])
                  for r in policy["mask"]]
    if any(right > stream["width"] or bottom > stream["height"]
           for _, _, right, bottom in rectangles):
        raise ValueError("mask outside the approved viewport")
    if rectangles:
        for pin in {row["png_sha256"] for row in decoded["occurrences"]}:
            with Image.open(bundle / "recording/artifacts" / f"{pin}.png", formats=["PNG"]) as image:
                if any(image.crop(rectangle).getbbox() is not None for rectangle in rectangles):
                    raise ValueError("approved mask contains visible pixels")
    return json.dumps({
        "profile": "offline_fixture", "promotion": False, "policy": policy,
        "clip_receipt_sha256": sha256(clip_receipt).hexdigest(),
        "confinement": {"private_mounts": True, "private_pid": True, "private_network": True,
                        "host_sentinel_hidden": True, "host_procfs_hidden": True,
                        "environment_allowlisted": True, "scratch_bytes": SCRATCH_BYTES},
    }, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def _isolated_worker(policy, sample_ms, pins, sentinel, outer_pid, outer_namespaces, action):
    verify = action == "verify"
    try:
        _check_confinement(sentinel, int(outer_pid), json.loads(outer_namespaces), verify)
    except (OSError, KeyError, ValueError):
        return 16

    policy = json.loads(policy)
    retained = Path("/retained")
    if verify:
        # Reject a bundle designated for another receiver before replaying the clip.
        # A matching envelope still needs the full receipt and recording comparison.
        try:
            proof = _fixture_json(retained / PREFLIGHT_RECEIPT)
        except (OSError, ValueError):
            return 14
        if (not isinstance(proof, dict) or proof.get("profile") != "offline_fixture" or
                proof.get("promotion") is not False or proof.get("policy") != policy):
            return 14

    from .ingest import compare_resume
    from .obs_worker import _worker

    # The accepted worker checks dependency pins, then snapshots and verifies
    # the designated digest before media probing and W1 decode.
    rc = _worker(policy["sha256"], int(sample_ms), policy["unavailable"], False, json.loads(pins))
    if rc:
        return rc
    bundle = Path("/scratch/bundle")
    try:
        witness = _privacy_witness(bundle, policy)
    except (OSError, KeyError, ValueError):
        return 17
    (bundle / PREFLIGHT_RECEIPT).write_bytes(witness)
    if verify:
        try:
            compare_resume(bundle, retained)
        except (OSError, ValueError):
            return 14
    else:
        # Only regular output files cross the sandbox boundary.
        with tarfile.open(fileobj=sys.stdout.buffer, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    archive.add(path, arcname=str(path.relative_to(bundle)), recursive=False)
    return 0


def _unpack_bundle(transfer, destination, byte_count):
    files = set()
    receipt_files = {"video_source.json", "clock.json", "frames.json", "frames.manifest.json",
                     "keyframes.json", "refs.json"}
    expected = {PREFLIGHT_RECEIPT, RECEIPT} | {f"recording/{name}" for name in receipt_files}
    for directory in (destination, destination / "recording", destination / "recording/artifacts"):
        directory.mkdir(mode=0o700)
    with tarfile.open(fileobj=transfer, mode="r:") as archive:
        for entry in archive:
            name = entry.name
            if (entry.type != tarfile.REGTYPE or name in files or
                    (name not in expected and not re.fullmatch(r"recording/artifacts/[a-f0-9]{64}\.png", name))
                    or not 0 < entry.size <= byte_count - entry.offset_data):
                raise ValueError("invalid sandbox output")
            fd = os.open(destination / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out, archive.extractfile(entry) as member:
                shutil.copyfileobj(member, out, length=65536)
            files.add(name)
    if not expected < files:
        raise ValueError("incomplete sandbox output")


def _run_isolated(clip_fd, work, retained_fd, policy, sample_ms, pins):
    sentinel = work.resolve(strict=True) / "host-sentinel"
    sentinel.write_bytes(b"owned synthetic host sentinel\n")
    if not sentinel.is_file():
        return 16
    argv = _sandbox()
    argv.extend(("--ro-bind-fd", str(clip_fd), "/input/clip", *_scratch_mount()))
    fds = [clip_fd]
    if retained_fd is not None:
        argv.extend(("--ro-bind-fd", str(retained_fd), "/retained"))
        fds.append(retained_fd)
    argv.extend(("--remount-ro", "/dev/pts", "--remount-ro", "/dev", "--remount-ro", "/"))
    argv.extend(_nested_command(
        "/usr/bin/python3", "-BS", "-c",
        "import sys; from source.obs import _isolated_worker; sys.exit(_isolated_worker(*sys.argv[1:]))",
        json.dumps(policy), str(sample_ms), json.dumps(pins), str(sentinel), str(os.getpid()),
        json.dumps(_namespace_ids()), "verify" if retained_fd is not None else "admit"))
    # Fixed-size anonymous output, with no writable host directory in the sandbox.
    fd = os.memfd_create("rea-fixture-output", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    with os.fdopen(fd, "r+b") as transfer:
        os.ftruncate(fd, TRANSFER_BYTES)
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)
        try:
            result = subprocess.run(argv, pass_fds=fds, stdin=subprocess.DEVNULL,
                                    stdout=transfer if retained_fd is None else subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env=SANDBOX_ENV,
                                    check=False, timeout=SANDBOX_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            return 16
        rc = result.returncode
        if rc:
            return rc if rc in STATUS and rc != 3 else 16
        if retained_fd is None:
            fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_WRITE)
            byte_count = transfer.tell()
            if not 0 < byte_count < TRANSFER_BYTES:
                return 14
            transfer.seek(0)
            try:
                _unpack_bundle(transfer, work / "bundle", byte_count)
            except (OSError, ValueError, tarfile.TarError):
                return 14
        return 0


def _run_fixture(file, out, request, sample_ms, verify, pin_file, privacy_state=None):
    try:
        path, destination = _absolute(file), _absolute(out)
        policy = _approval(path, request)
        if Path(privacy_state).samefile(request):
            return 10
        if _current_epoch(privacy_state) != policy["privacy_epoch"]:
            return 15
        if not path.name or not destination.name:
            return 10
        with ExitStack() as stack:
            input_dir = stack.enter_context(_owned_fd(_open_dir(path.parent)))
            clip = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=input_dir)
            clip = stack.enter_context(_owned_fd(clip))
            info = os.fstat(clip)
            # W1 snapshots the input a second time inside the same capped mount.
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size < SCRATCH_BYTES // 2:
                return 10
            output_dir = stack.enter_context(_owned_fd(_open_dir(destination.parent)))
            parent = os.fstat(output_dir)
            if parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
                return 10
            try:
                os.stat(destination.name, dir_fd=output_dir, follow_symlinks=False)
            except FileNotFoundError:
                exists = False
            else:
                exists = True
            if exists != verify:
                return 10
            retained = None
            if verify:
                retained = stack.enter_context(_owned_fd(
                    os.open(destination.name, DIR_FLAGS, dir_fd=output_dir)))
            try:
                _require_scope()
                pins = _dependency_pins(pin_file)
            except (OSError, ValueError):
                return 11
            with tempfile.TemporaryDirectory(prefix=".obs-", dir=f"/proc/self/fd/{output_dir}") as work:
                with _owned_fd(os.open(work, DIR_FLAGS)) as scratch:
                    try:
                        rc = _run_isolated(clip, Path(work), retained, policy, sample_ms, pins)
                    except (OSError, ValueError):
                        return 11
                    if rc:
                        return rc
                    if _current_epoch(privacy_state) != policy["privacy_epoch"]:
                        return 15
                    if not verify:
                        os.rename("bundle", destination.name, src_dir_fd=scratch, dst_dir_fd=output_dir)
                    return 0
    except (OSError, ValueError, TypeError):
        return 10


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog='Approval fields are scope ("owned_synthetic_fixture"), path, sha256, '
               'privacy_cleared (true), unavailable (list of withheld evidence), '
               'window (half-open PTS bounds and time base), mask (black rectangles already '
               'applied to the export), and privacy_epoch. The current epoch comes from a '
               'separate owner-controlled file. '
               'Dependency pins are independently approved SHA-256 values for '
               f'{", ".join(sorted(DEPENDENCY_FILES))}. '
               'Run within the declared systemd user memory scope. The bundle contains '
               'recording/, clip_receipt.json and private_clip_preflight.json.')
    parser.add_argument("file", nargs="?", help="exact approved absolute clip path")
    parser.add_argument("--out", help="absolute bundle path under a private writable parent")
    parser.add_argument("--fixture-admission", help="independent owner approval JSON")
    parser.add_argument("--privacy-state", help="current owner fixture privacy epoch JSON")
    parser.add_argument("--dependency-pins", help="independently approved fixture dependency JSON")
    parser.add_argument("--sample", type=int, default=200, metavar="PERIOD_MS")
    parser.add_argument("--verify", action="store_true", help="replay and reopen an existing bundle")
    parser.add_argument("--live", action="store_true", help="report live execution availability")
    # Use a fixed diagnostic even when argparse rejects an argument containing private data.
    try:
        with open(os.devnull, "w") as devnull:
            with redirect_stderr(devnull):
                args = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        args = None
    rc = 10
    if args is not None:
        if args.live:
            rc = 3
        elif args.file and args.out and args.fixture_admission and args.sample > 0:
            rc = _run_fixture(args.file, args.out, args.fixture_admission, args.sample, args.verify,
                              args.dependency_pins, args.privacy_state)
    print(json.dumps({"status": STATUS[rc], "origin": "private", "promotion": False}))
    return rc


if __name__ == "__main__":
    sys.exit(main())
