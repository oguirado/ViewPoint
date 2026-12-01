#!/usr/bin/env python3
"""Reproducible wheel: build from `git archive <rev>` with SOURCE_DATE_EPOCH = commit time of <rev>; prints the sha256.
Usage: python3 tools/build_wheel.py [<rev>=HEAD] [--out <dir>=build/wheels] [--native]
Prints "<sha256>  <wheel path>". The default builds the portable wheel offline.
--native adds the offline Rust build on Linux AArch64 (CPython 3.12+)."""
import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], check=True, capture_output=True).stdout


def _platform_wheel(pure, src, dst, env):
    native_dir = Path(dst) / "native"
    subprocess.run([sys.executable, "-B", "tools/build_native.py", "--out", str(native_dir)],
                   check=True, cwd=src, env=env, stdout=sys.stderr)
    unpacked = Path(dst) / "unpacked"
    subprocess.run([sys.executable, "-m", "wheel", "unpack", "-d", str(unpacked), str(pure)],
                   check=True, env=env, stdout=sys.stderr)
    contents, = unpacked.iterdir()
    # Preserve the sealed backend lookup relative to the installed site-packages.
    library = contents / "build" / "native" / "visioncore_native.abi3.so"
    library.parent.mkdir(parents=True)
    shutil.copyfile(native_dir / library.name, library)
    metadata, = contents.glob("*.dist-info/WHEEL")
    wheel_text = metadata.read_text()
    for old, new in (
        ("Root-Is-Purelib: true", "Root-Is-Purelib: false"),
        ("Tag: py3-none-any", "Tag: cp312-abi3-linux_aarch64"),
    ):
        if old not in wheel_text.splitlines():
            raise ValueError("unexpected wheel metadata: missing " + old)
        wheel_text = wheel_text.replace(old, new)
    metadata.write_text(wheel_text)
    subprocess.run([sys.executable, "-m", "wheel", "pack", "-d", dst, str(contents)],
                   check=True, env=env, stdout=sys.stderr)
    wheel, = Path(dst).glob("*-cp312-abi3-linux_aarch64.whl")
    return wheel


def build(rev="HEAD", out=None, root=ROOT, *, native=False):
    if native and (sys.platform != "linux" or platform.machine() != "aarch64"
                   or platform.python_implementation() != "CPython" or sys.version_info < (3, 12)):
        raise ValueError("--native requires Linux AArch64 and CPython 3.12 or later")
    root = Path(root)
    out = Path(out) if out else root / "build" / "wheels"
    out.mkdir(parents=True, exist_ok=True)
    epoch = subprocess.run(["git", "-C", str(root), "show", "-s", "--format=%ct", rev + "^{commit}"], check=True,
                           capture_output=True, text=True).stdout.strip()
    tar = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", rev], check=True, capture_output=True).stdout
    with tempfile.TemporaryDirectory(prefix="vewheel_src_") as src, tempfile.TemporaryDirectory(prefix="vewheel_out_") as dst:
        with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
            tf.extractall(src, filter="data")
        env = dict(os.environ, SOURCE_DATE_EPOCH=epoch, PYTHONDONTWRITEBYTECODE="1", PIP_NO_INDEX="1",
                   PIP_DISABLE_PIP_VERSION_CHECK="1")
        subprocess.run([sys.executable, "-B", "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-q", "-w", dst, src],
                       check=True, env=env, cwd=src)
        wheels = sorted(Path(dst).glob("*.whl"))
        if len(wheels) != 1:
            raise SystemExit("expected one wheel, got %r" % [w.name for w in wheels])
        wheel = _platform_wheel(wheels[0], src, dst, env) if native else wheels[0]
        target = out / wheel.name
        data = wheel.read_bytes()
        target.write_bytes(data)
    return target, hashlib.sha256(data).hexdigest()


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    out = None
    if "--out" in a:
        k = a.index("--out")
        out = a[k + 1]
        del a[k:k + 2]
    native = "--native" in a
    if native:
        a.remove("--native")
    rev = a[0] if a else "HEAD"
    path, sha = build(rev, out, native=native)
    print("%s  %s" % (sha, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
