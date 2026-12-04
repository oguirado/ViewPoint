#!/usr/bin/env python3
"""Build a reproducible wheel from a Git revision and stamp its installed-tree identity.
Usage: python3 tools/build_wheel.py [<rev>=HEAD] [--out <dir>=build/wheels] [--native]
Prints "<sha256>  <wheel path>". The default builds the portable wheel offline.
--native adds the offline Rust build on Linux AArch64 (CPython 3.12+)."""
import ast
import hashlib
import io
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Import the same probe that will be packaged in the wheel.
_STAMP_SCRIPT = """\
from pathlib import Path
import sys

root, commit, state = sys.argv[1:]
sys.path.insert(0, root)
from eval import identity_probe
from visioncore import canon

if Path(identity_probe.__file__) != Path(root) / "eval" / "identity_probe.py":
    raise SystemExit("identity probe did not resolve to the wheel staging tree")
digest = identity_probe.compute_tree_sha256(root)
if digest is None:
    raise SystemExit("wheel staging tree rejected by vqa.tree-digest/v1")
sys.stdout.buffer.write(canon.dumps({
    "schema": "vqa.build-metadata/v1",
    "tree_sha256": digest,
    "ve_commit": commit,
    "ve_worktree_state": state,
}).encode("utf-8"))
"""


def _git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        check=True, capture_output=True, env=env,
    ).stdout


def _add_native(contents, src, dst, env):
    native_dir = Path(dst) / "native"
    subprocess.run([sys.executable, "-B", "tools/build_native.py", "--out", str(native_dir)],
                   check=True, cwd=src, env=env, stdout=sys.stderr, umask=0o022)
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
    metadata.write_text(wheel_text, encoding="utf-8")


def _stage_wheel(wheel, src, dst, env, *, native):
    unpacked = Path(dst) / "unpacked"
    subprocess.run([sys.executable, "-m", "wheel", "unpack", "-d", str(unpacked), str(wheel)],
                   check=True, env=env, stdout=sys.stderr, umask=0o022)
    contents, = unpacked.iterdir()
    if native:
        _add_native(contents, src, dst, env)

    # Carry the exact probe from the archived revision alongside the existing eval modules.
    probe = Path(src) / "eval" / "identity_probe.py"
    if probe.is_symlink():
        raise ValueError("the archived identity probe must be a regular file")
    if probe.is_file():
        (contents / "eval").mkdir(exist_ok=True)
        shutil.copyfile(probe, contents / "eval" / probe.name)
    return contents


def _stamp_wheel(contents, env, commit, state):
    probe = contents / "eval" / "identity_probe.py"
    if not probe.is_file():
        return
    # Detect older checkout-only probes without importing their runtime dependencies.
    definitions = ast.parse(probe.read_bytes(), filename=str(probe)).body
    if not any(isinstance(node, ast.FunctionDef) and node.name == "compute_tree_sha256"
               for node in definitions):
        return

    dist_info, = contents.glob("*.dist-info")
    # pip creates this empty marker on direct installs. Ship the same bytes so
    # it can remain covered by the tree digest.
    (dist_info / "REQUESTED").write_bytes(b"")
    metadata = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _STAMP_SCRIPT, str(contents), commit, state],
        env=env, check=True, stdout=subprocess.PIPE,
    ).stdout
    (contents / "ve_build_metadata.json").write_bytes(metadata)


def _pack_wheel(contents, dst, env):
    # wheel pack records these modes in the archive's Unix external attributes.
    contents.chmod(0o755)
    for member in contents.rglob("*"):
        mode = member.lstat().st_mode
        member.chmod(0o755 if stat.S_ISDIR(mode) or mode & 0o111 else 0o644)

    stamped = Path(dst) / "stamped"
    stamped.mkdir()
    subprocess.run([sys.executable, "-m", "wheel", "pack", "-d", str(stamped), str(contents)],
                   check=True, env=env, stdout=sys.stderr, umask=0o022)
    wheel, = stamped.glob("*.whl")
    return wheel


def build(rev="HEAD", out=None, root=ROOT, *, native=False):
    if native and (sys.platform != "linux" or platform.machine() != "aarch64"
                   or platform.python_implementation() != "CPython" or sys.version_info < (3, 12)):
        raise ValueError("--native requires Linux AArch64 and CPython 3.12 or later")
    root = Path(root).resolve()
    if not (root / ".git").exists():
        raise ValueError(f"expected a Git checkout root: {root}")
    toplevel = os.fsdecode(_git(root, "rev-parse", "--show-toplevel").removesuffix(b"\n"))
    if Path(toplevel).resolve() != root:
        raise ValueError(f"expected a Git checkout root: {root}")
    out = Path(out) if out else root / "build" / "wheels"
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}").decode("ascii").strip()
    dirty = _git(root, "status", "--porcelain", "--untracked-files=normal")
    epoch = _git(root, "show", "-s", "--format=%ct", commit).decode("ascii").strip()
    tar = _git(root, "archive", "--format=tar", commit)
    with tempfile.TemporaryDirectory(prefix="vewheel_src_") as src, tempfile.TemporaryDirectory(prefix="vewheel_out_") as dst:
        with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
            tf.extractall(src, filter="data")
        env = dict(os.environ, SOURCE_DATE_EPOCH=epoch, PYTHONDONTWRITEBYTECODE="1", PIP_NO_INDEX="1",
                   PIP_DISABLE_PIP_VERSION_CHECK="1")
        subprocess.run([sys.executable, "-B", "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-q", "-w", dst, src],
                       check=True, env=env, cwd=src, umask=0o022)
        wheels = sorted(Path(dst).glob("*.whl"))
        if len(wheels) != 1:
            raise SystemExit("expected one wheel, got %r" % [w.name for w in wheels])
        wheel = wheels[0]
        # Older portable revisions predate both the required vnative package
        # and the probe. Retain their original unstamped wheel.
        source = Path(src)
        if native or os.path.lexists(source / "vnative") or os.path.lexists(source / "eval" / "identity_probe.py"):
            contents = _stage_wheel(wheel, source, dst, env, native=native)
            dirty = dirty or _git(root, "status", "--porcelain", "--untracked-files=normal")
            state = "dirty" if dirty else "clean"
            _stamp_wheel(contents, env, commit, state)
            wheel = _pack_wheel(contents, dst, env)
        target = out / wheel.name
        data = wheel.read_bytes()
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".vewheel_publish_", dir=out) as publication:
            staged = Path(publication) / wheel.name
            staged.write_bytes(data)
            os.replace(staged, target)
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
