"""Write a standalone VE measurer identity receipt for Medición.

Run from the VE source tree with python3 -m eval.identity_probe --out FILE.
Use the same interpreter, PATH and tessdata configuration as the measurer.
"""
import argparse
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from visioncore import canon, params
from visioncore.errors import VqaError

_ROOT = Path(os.path.abspath(__file__)).parents[1]
_ABSENT = "absent"
_COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_BUILD_SCHEMA = "vqa.build-metadata/v1"
_BUILD_FILE = "ve_build_metadata.json"
_PACKAGES = ("visioncore", "vmem", "vadapt", "vnative")
_INSTALLER_FILES = {"RECORD", "INSTALLER", "direct_url.json"}


def __getattr__(name):
    # Keep the backend accessible to probe callers. Tree hashing alone needs no NumPy.
    if name == "backend":
        from vnative import backend
        return backend
    raise AttributeError(name)


def _checkout_identity(root):
    root = Path(root)
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    git = ["git", "--no-optional-locks", "-C", str(root)]
    try:
        if not stat.S_ISDIR(root.lstat().st_mode) or not (root / ".git").exists():
            return _ABSENT, _ABSENT
        result = subprocess.run(
            [*git, "rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}"], env=env,
            capture_output=True, text=True, timeout=5, check=True,
        )
        checkout, commit = result.stdout.splitlines()
        if Path(checkout).resolve() == root.resolve() and _COMMIT.fullmatch(commit):
            status = subprocess.run(
                [*git, "status", "--porcelain", "--untracked-files=normal"], env=env,
                capture_output=True, text=True, timeout=5, check=True,
            )
            return commit, "dirty" if status.stdout else "clean"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        pass
    return _ABSENT, _ABSENT


def _excluded_file(parts):
    return (
        parts in {(_BUILD_FILE,), ("eval", "identity_probe.py")}
        or (len(parts) == 2 and parts[0].endswith(".dist-info") and parts[1] in _INSTALLER_FILES)
    )


def compute_tree_sha256(install_root):
    """Hash the installed tree per vqa.tree-digest/v1, or return None on rejection."""
    root = Path(install_root)
    files = {}
    try:
        if not stat.S_ISDIR(root.lstat().st_mode):
            return None
        if any(not stat.S_ISDIR((root / name).lstat().st_mode) for name in _PACKAGES):
            return None

        directories = [root]
        while directories:
            for entry in directories.pop().iterdir():
                relative = entry.relative_to(root)
                mode = entry.lstat().st_mode
                if stat.S_ISLNK(mode) or entry.name == "__pycache__" or entry.name.endswith((".pyc", ".pyo")):
                    return None
                if _excluded_file(relative.parts):
                    if not stat.S_ISREG(mode):
                        return None
                elif stat.S_ISDIR(mode):
                    directories.append(entry)
                elif not stat.S_ISREG(mode) or (
                    len(relative.parts) == 1 and (entry.name == "eval" or entry.name.endswith(".dist-info"))
                ):
                    return None
                else:
                    with entry.open("rb") as stream:
                        files[relative.as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()

        if files:
            return canon.sha256_obj({"files": files, "schema": "vqa.tree-digest/v1"})
    except (OSError, UnicodeError):
        pass
    return None


def _packaged_identity(root):
    path = root / _BUILD_FILE
    if not stat.S_ISREG(path.lstat().st_mode):
        return _ABSENT, _ABSENT
    text = path.read_bytes().decode("utf-8")
    metadata = canon.loads(text)
    if (
        not isinstance(metadata, dict)
        or metadata.keys() != {"schema", "tree_sha256", "ve_commit", "ve_worktree_state"}
        or not all(isinstance(value, str) for value in metadata.values())
        or metadata["schema"] != _BUILD_SCHEMA
        or not _SHA256.fullmatch(metadata["tree_sha256"])
        or not _COMMIT.fullmatch(metadata["ve_commit"])
        or metadata["ve_worktree_state"] not in ("clean", "dirty")
        or canon.dumps(metadata) != text
        or compute_tree_sha256(root) != metadata["tree_sha256"]
    ):
        return _ABSENT, _ABSENT
    return metadata["ve_commit"], metadata["ve_worktree_state"]


def _installation_identity(root):
    try:
        if stat.S_ISDIR(root.lstat().st_mode):
            if (root / ".git").exists():
                return _checkout_identity(root)
            return _packaged_identity(root)
    except (OSError, UnicodeError, VqaError, RecursionError):
        pass
    return _ABSENT, _ABSENT


def _file_sha256(path, *, allow_empty=False):
    try:
        if path.is_file():
            with path.open("rb") as stream:
                if allow_empty or os.fstat(stream.fileno()).st_size:
                    return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        pass
    return _ABSENT


def _binary_path(binary):
    # Match the lookup and executable check in vadapt.cu_ocr.preflight.
    candidate = binary if binary is not None else shutil.which("tesseract")
    if candidate is None:
        return None
    try:
        path = Path(candidate).resolve()
        if path.is_file() and os.access(path, os.X_OK):
            return path
    except (OSError, RuntimeError):
        pass
    return None


def collect_identity(*, binary=None, tessdata_dir=None):
    """Verify checkout or packaged identity and hash the live native and OCR assets."""
    from vnative import backend

    binary_path = _binary_path(binary)
    binary_sha = _file_sha256(binary_path) if binary_path is not None else _ABSENT
    if tessdata_dir is None:
        tessdata_dir = os.environ.get("TESSDATA_PREFIX", "").strip() or "/usr/share/tesseract-ocr/5/tessdata"
    # vserve calls OCR with the default English language.
    td = Path(tessdata_dir)
    english = _ABSENT
    if td.is_dir() and os.access(td, os.R_OK | os.X_OK):
        english = _file_sha256(td / "eng.traineddata")

    commit, tree = _installation_identity(_ROOT)
    return {
        "schema": "vqa.measurer-identity/v1",
        "producer_id": "lv-ve-vserve",
        "ve_commit": commit,
        "ve_worktree_state": tree,
        "params_sha256": params.params_sha256(),
        "native_lib_sha256": _file_sha256(backend.NATIVE_LIB, allow_empty=True),
        "ocr_binary_path": str(binary_path) if binary_sha != _ABSENT else _ABSENT,
        "ocr_binary_sha256": binary_sha,
        "tessdata_eng_sha256": english,
        "python_version": ".".join(map(str, sys.version_info[:3])),
    }


def _write_outputs(out, roster, receipt_path, receipt):
    with ExitStack() as stack:
        # Close staged files before publishing, and keep the original roster
        # reachable until both replacements have succeeded.
        out_stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=out.parent)))
        staged_roster = out_stage / "roster"
        staged_roster.write_bytes(roster)
        staged_roster.chmod(0o600)
        if receipt_path is None:
            os.replace(staged_roster, out)
            return

        receipt_stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=receipt_path.parent)))
        staged_receipt = receipt_stage / "receipt"
        staged_receipt.write_bytes(receipt)
        staged_receipt.chmod(0o600)
        previous = out_stage / "previous"
        try:
            os.link(out, previous, follow_symlinks=False)
        except FileNotFoundError:
            pass

        os.replace(staged_roster, out)
        try:
            os.replace(staged_receipt, receipt_path)
        except OSError:
            if os.path.lexists(previous):
                os.replace(previous, out)
            else:
                out.unlink()
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="identity JSON file")
    parser.add_argument("--receipt", type=Path, help="optional JSON file binding the probe and roster SHA-256")
    parser.add_argument("--ocr-binary", type=Path, help="explicit Tesseract path")
    parser.add_argument("--tessdata-dir", type=Path, help="explicit tessdata directory")
    args = parser.parse_args(argv)
    try:
        roster = canon.dumps(collect_identity(binary=args.ocr_binary, tessdata_dir=args.tessdata_dir)).encode("utf-8")
        receipt = None
        if args.receipt is not None:
            if args.receipt.resolve() == args.out.resolve():
                parser.error("--receipt and --out require different paths")
            with Path(__file__).open("rb") as stream:
                probe_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
            receipt = canon.dumps({
                "schema": "vqa.measurer-identity-receipt/v1",
                "probe_sha256": probe_sha256,
                "roster_sha256": canon.sha256_bytes(roster),
            }).encode("utf-8")
        _write_outputs(args.out, roster, args.receipt, receipt)
    except (OSError, RuntimeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
