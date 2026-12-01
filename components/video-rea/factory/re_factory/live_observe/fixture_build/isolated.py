# SPDX-License-Identifier: AGPL-3.0-only
"""Run the fixture compiler or zipapp with explicit filesystem mounts and no network."""

import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
PYTHON = "/usr/bin/python3.12"
STDLIB = "/usr/lib/python3.12"
TOOLCHAIN_PIN = "0040ab12a45412c1285288dea4ce6622a7fd5add90138ccdb116fe36f73b7569"
LOADER = "/lib/ld-linux-aarch64.so.1"
LIBS = (
    LOADER,
    *(f"/lib/aarch64-linux-gnu/{name}" for name in (
        "libm.so.6", "libz.so.1", "libexpat.so.1", "libc.so.6", "libcrypto.so.3",
        "libbz2.so.1.0", "liblzma.so.5",
    )),
)


class RuntimeRefusal(ValueError):
    pass


def ignore_host_entries(directory, names):
    return {name for name in names if name == "__pycache__" or name.endswith(".pyc")
            or (Path(directory) / name).is_symlink()}


def stage_runtime(root):
    stdlib = root / STDLIB.lstrip("/")
    stdlib.parent.mkdir(parents=True)
    shutil.copytree(STDLIB, stdlib, ignore=ignore_host_entries, copy_function=shutil.copyfile)
    for path in (PYTHON, *LIBS):
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    for path in (PYTHON, LOADER):
        (root / path.lstrip("/")).chmod(0o755)


def runtime_digest(root):
    """Hash every staged directory name and regular file name and content."""
    tree = sha256()
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            contents = None
        elif stat.S_ISREG(mode):
            with path.open("rb") as stream:
                contents = file_digest(stream, "sha256").hexdigest()
        else:
            raise RuntimeRefusal("invalid_runtime_entry")
        entry = [path.relative_to(root).as_posix(), contents]
        tree.update(json.dumps(entry, separators=(",", ":")).encode("ascii") + b"\n")
    return tree.hexdigest()


@contextmanager
def verified_runtime():
    raw = (HERE / "toolchain.json").read_bytes()
    if sha256(raw).hexdigest() != TOOLCHAIN_PIN:
        raise RuntimeRefusal("toolchain_pin_mismatch")
    with TemporaryDirectory(prefix=".runtime-", dir=HERE) as temporary:
        root = Path(temporary)
        stage_runtime(root)
        if runtime_digest(root) != json.loads(raw)["runtime_sha256"]:
            raise RuntimeRefusal("runtime_pin_mismatch")
        yield root


def command(args, *, runtime, readonly=(), writable=()):
    argv = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--clearenv", "--chdir", "/"]
    for name in ("usr", "lib"):
        argv.extend(("--ro-bind", str(runtime / name), f"/{name}"))
    for origin, target in readonly:
        argv.extend(("--ro-bind", str(origin), target))
    for origin, target in writable:
        argv.extend(("--bind", str(origin), target))
    argv.extend(("--", PYTHON, "-I", "-B", "-S", "-X", "pycache_prefix=/.absent", *args))
    return argv


def compiler_mounts(builder, spec):
    return (
        *((builder / name, f"/builder/{name}") for name in ("application.py", "build.py", "toolchain.json")),
        (builder / "assets", "/builder/assets"),
        (spec, "/admitted.json"),
    )


def compile_bundle(spec, pin, destination, mode, *, receipt_pin=None, builder=HERE):
    readonly = compiler_mounts(builder, spec)
    args = ("/builder/build.py", "build" if receipt_pin is None else "verify",
            "--mode", mode, "--spec", "/admitted.json", "--spec-sha256", pin)
    try:
        with verified_runtime() as runtime:
            if receipt_pin is not None:
                args = (*args, "--out", "/bundle", "--receipt-sha256", receipt_pin)
                argv = command(args, runtime=runtime, readonly=(*readonly, (destination, "/bundle")))
                return subprocess.run(argv, capture_output=True, timeout=30, check=False)

            # Only fresh output scratch is writable inside the namespace.
            destination.mkdir(mode=0o700)
            try:
                with TemporaryDirectory(prefix=".build-", dir=destination) as temporary:
                    scratch = Path(temporary)
                    argv = command((*args, "--out", "/scratch/bundle"), runtime=runtime,
                                   readonly=readonly, writable=((scratch, "/scratch"),))
                    result = subprocess.run(argv, capture_output=True, timeout=30, check=False)
                    if result.returncode == 0:
                        for name in ("source", "app.pyz", "receipt.json"):
                            (scratch / "bundle" / name).rename(destination / name)
            finally:
                if not any(destination.iterdir()):
                    destination.rmdir()
    except RuntimeRefusal as error:
        return subprocess.CompletedProcess(args, 3, b"", f"{error}\n".encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    modes.add_parser("live")
    run = modes.add_parser("run")
    run.add_argument("artifact", type=Path)
    run.add_argument("--describe", action="store_true")
    for name in ("build", "verify"):
        sub = modes.add_parser(name)
        sub.add_argument("--mode", choices=("joined", "video-only"), required=True)
        sub.add_argument("--spec", type=Path, required=True)
        sub.add_argument("--spec-sha256", required=True)
        sub.add_argument("--out", type=Path, required=True)
        if name == "verify":
            sub.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    if args.command == "live":
        print("LIVE_EXECUTION_PARKED: live admission AUSENTE", file=sys.stderr)
        return 3
    try:
        if args.command == "run":
            app_args = ("/app.pyz", "--describe") if args.describe else ("/app.pyz",)
            with verified_runtime() as runtime:
                argv = command(app_args, runtime=runtime, readonly=((args.artifact, "/app.pyz"),))
                return subprocess.run(argv, check=False).returncode
        result = compile_bundle(args.spec, args.spec_sha256, args.out, args.mode,
                                receipt_pin=getattr(args, "receipt_sha256", None))
    except RuntimeRefusal as error:
        print(error, file=sys.stderr)
        return 3
    except (OSError, subprocess.TimeoutExpired):
        print("fixture_namespace_or_output_unavailable", file=sys.stderr)
        return 3
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
