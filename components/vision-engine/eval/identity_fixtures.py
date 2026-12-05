"""Materialize synthetic P6 installations, exact expected rosters, and judge probes.

Run python3 -m eval.identity_fixtures --out-dir NEW_DIRECTORY from the VE
checkout, using the same interpreter as the probe. Each case gets an
expected.json and fixtures.json records the stable installation digests.
Pass --judge to evaluate eval.identity_probe across all checkout and packaged cases.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

from visioncore import canon, params
from vnative import backend

_ROOT = Path(__file__).resolve().parents[1]
_PROBE_SOURCE = Path(__file__).resolve().with_name("identity_probe.py")

METADATA_FILE = "ve_build_metadata.json"
METADATA_SCHEMA = "vqa.build-metadata/v1"
TREE_DIGEST_SCHEMA = "vqa.tree-digest/v1"
JUDGE_SCHEMA = "vqa.p6-judge/v1"
REQUIRED_TREE_DIRS = ("visioncore", "vmem", "vadapt", "vnative")
DISTINFO_INSTALLER_FILES = frozenset({"RECORD", "INSTALLER", "direct_url.json"})
_COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")

_BINARY = b"P6 synthetic tesseract\n"
_BINARY_SHA = "5a887c5a32a7014e09bd9c68fe58d2161c72399dc1d88743bd9aab5cf475f02a"
_DIRTY_BINARY = b"P6 synthetic tesseract B\n"
_DIRTY_BINARY_SHA = "005e0d3d91c437d5b9163bc1c6c32cf9e8b851fa82117020cdefddb38d3256f7"
_ENG = b"P6 synthetic eng traineddata A\n"
_ENG_SHA = "04ed09d774391d7788525718835d0b435e45ef3cc154d01189afe7daf64cc84e"
_ENG_CHANGED = b"P6 synthetic eng traineddata B\n"
_ENG_CHANGED_SHA = "e82d80a5de1b234c1d792ef0aa6f7c335b6e0755c1fe1ee4eec006b8b37d1199"
_PARAMS_SHA = "1ccdb6e4353e0eaedf2c5884019fb31ec8d73f455f1bdcbe23dc5cec1539458f"

BUILD_COMMIT = "b601f0c4a9e3d2b1087654321fedcba987654321"
FORGED_COMMIT = "f09ed00000000000000000000000000000000004"
FORGED_TREE_SHA = "a4fff90275d990b70a513bbd602113d7847e515904f4541042d0eef2e5a91392"

_PACKAGED_PARAMS_SHA = "a2fa0d78e4877ba7159715826bdcaed425bbcaa4723af06a60c997d0f8c2886a"
_DIRTY_PARAMS_SHA = "8f0f96942f1068dba49c44ff6f4386d777b5174d80dea130c40184cd2a1d24eb"
_PACKAGED_NATIVE = b"P6 synthetic native library A\n"
_PACKAGED_NATIVE_SHA = "a2742880c6b324fed35af7249157c3f9907b22fd8a47cf02ff18d8cad266d1b3"
_DIRTY_NATIVE = b"P6 synthetic native library dirty\n"
_DIRTY_NATIVE_SHA = "fd211d57cfe8d04c8ac93cc7e3c338c25a543338ceddaae430c704885e4dd680"
_INJECTED_PYC = b"P6 synthetic sourceless pyc payload\n"
_OFFROOT_NATIVE = b"P6 synthetic off-root native library\n"
_SYMLINK_REL_TARGET = "../vadapt/vserve.py"
_SYMLINK_ROOT_TARGET = "real-site-packages"
_TAMPERED_EVAL_INIT = b'"""Tampered eval package init."""\nEVAL_INIT_TAMPERED = 1\n'

_DISTINFO_DIR = "vision_engine-0.1.0.dist-info"
_DISTINFO_METADATA = b"Metadata-Version: 2.1\nName: vision-engine\nVersion: 0.1.0\n"
_DISTINFO_WHEEL = b"Wheel-Version: 1.0\nGenerator: p6-synth\nRoot-Is-Purelib: false\nTag: py3-none-any\n"
_DISTINFO_RECORD = b"visioncore/__init__.py,,\nve_build_metadata.json,,\n"
_DISTINFO_INSTALLER = b"pip\n"
_DISTINFO_DIRECT_URL = b'{"archive_info":{},"url":"file:///wheels/vision_engine-0.1.0.whl"}\n'
_DISTINFO_EVIL_HOOK = b"import sys\n"

_NESTED_DISTINFO_REL = "vadapt/nested-0.1.0.dist-info/RECORD"
_NESTED_DISTINFO_RECORD = b"vadapt/vserve.py,,\n"
_NESTED_EVAL_REL = "visioncore/eval/identity_probe.py"
_NESTED_EVAL_PROBE = b'"""Nested visioncore eval helper."""\nNESTED_EVAL = 1\n'
_GIT_IGNORE_PROBE = b"eval/identity_probe.py\n"
_GIT_DIR_POINTER = b"gitdir: ../gitdir\n"

_SYNTH_VC_INIT = b'"""Synthetic packaged visioncore."""\n'
_SYNTH_VC_ERRORS = (
    b'"""Synthetic packaged visioncore errors."""\n'
    b"class VqaError(Exception):\n"
    b"    def __init__(self, code, detail=None):\n"
    b"        self.code = code\n"
    b"        self.detail = dict(detail or {})\n"
    b'        super().__init__(f"{code}: {self.detail}")\n'
)
_SYNTH_VC_CANON = (
    b'"""Synthetic packaged canonical JSON helpers."""\n'
    b"import hashlib\n"
    b"import json\n"
    b"import os\n"
    b"from pathlib import Path\n"
    b"from .errors import VqaError\n\n"
    b"def _check_ints(obj):\n"
    b"    if isinstance(obj, float):\n"
    b'        raise VqaError("E_FLOAT", {"value": repr(obj)})\n'
    b"    if isinstance(obj, dict):\n"
    b"        for key, value in obj.items():\n"
    b"            if not isinstance(key, str):\n"
    b'                raise VqaError("E_SCHEMA", {"key": repr(key)})\n'
    b"            _check_ints(value)\n"
    b"    elif isinstance(obj, (list, tuple)):\n"
    b"        for value in obj:\n"
    b"            _check_ints(value)\n\n"
    b"def dumps(obj):\n"
    b"    _check_ints(obj)\n"
    b'    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\\n"\n\n'
    b"def _no_float(token):\n"
    b'    raise VqaError("E_FLOAT", {"value": token})\n\n'
    b"def loads(text):\n"
    b"    try:\n"
    b"        return json.loads(text, parse_float=_no_float, parse_constant=_no_float)\n"
    b"    except ValueError as exc:\n"
    b'        raise VqaError("E_SCHEMA", {"reason": str(exc)[:120]})\n\n'
    b"def is_canonical(text):\n"
    b"    try:\n"
    b"        return dumps(loads(text)) == text\n"
    b"    except VqaError:\n"
    b"        return False\n\n"
    b"def sha256_bytes(data):\n"
    b"    return hashlib.sha256(data).hexdigest()\n\n"
    b"def sha256_obj(obj):\n"
    b'    return sha256_bytes(dumps(obj).encode("utf-8"))\n\n'
    b"def write_atomic(path, data):\n"
    b"    path = Path(path)\n"
    b'    staged = path.with_name(path.name + ".tmp")\n'
    b"    if isinstance(data, str):\n"
    b'        data = data.encode("utf-8")\n'
    b"    staged.write_bytes(data)\n"
    b"    os.replace(staged, path)\n"
)
_SYNTH_VC_PARAMS_CLEAN = (
    b'"""Synthetic packaged params."""\n'
    b"from . import canon\n\n"
    b'PARAMS = {"P6_PACKAGED_PARAM": 7}\n\n'
    b"def params_sha256():\n"
    b"    return canon.sha256_obj(PARAMS)\n"
)
_SYNTH_VC_PARAMS_DIRTY = (
    b'"""Synthetic packaged dirty params."""\n'
    b"from . import canon\n\n"
    b'PARAMS = {"P6_PACKAGED_PARAM": 11}\n\n'
    b"def params_sha256():\n"
    b"    return canon.sha256_obj(PARAMS)\n"
)
_SYNTH_VM_INIT = b'"""Synthetic packaged vmem."""\n'
_SYNTH_VA_INIT = b'"""Synthetic packaged vadapt."""\n'
_SYNTH_VA_VSERVE_CLEAN = b'"""Synthetic packaged vserve."""\nBUILD_TAG = "p6-packaged-clean"\n'
_SYNTH_VA_VSERVE_TAMPERED = b'"""Synthetic packaged vserve."""\nBUILD_TAG = "p6-packaged-tampered"\n'
_SYNTH_VA_VSERVE_DIRTY = b'"""Synthetic packaged vserve."""\nBUILD_TAG = "p6-packaged-dirty"\n'
_SYNTH_VN_INIT = b'"""Synthetic packaged vnative."""\n'
_SYNTH_VN_BACKEND = (
    b'"""Synthetic packaged vnative backend."""\n'
    b"from pathlib import Path\n\n"
    b'NATIVE_LIB = Path(__file__).resolve().parent.parent / "build" / "native" / "visioncore_native.abi3.so"\n'
)

CHECKOUT_CASES = ("full", "missing", "changed", "binary_only", "tessdata_only")
SYNTHETIC_CHECKOUT_CASES = ("P-git-precedence", "P-git-fallback")
PACKAGED_CASES = (
    "P-full",
    "P-nometa",
    "P-tampered",
    "P-forged",
    "P-dirty-build",
    "P-eval-init",
    "P-distinfo",
    "P-distinfo-tampered",
    "P-nested-distinfo",
    "P-nested-eval",
    "P-pyc",
    "P-offroot-so",
    "P-symlink",
    "P-symlink-root",
    "P-meta-unsorted",
    "P-meta-whitespace",
    "P-meta-dupkey",
    "P-meta-float",
    "P-meta-extrakey",
    "P-meta-missingkey",
    "P-meta-badschema",
    "P-meta-badcommit",
    "P-meta-badstate",
)
STANDALONE_CASES = SYNTHETIC_CHECKOUT_CASES + PACKAGED_CASES
ALL_CASES = CHECKOUT_CASES + STANDALONE_CASES

_CASES = {
    "full": (True, _ENG, _ENG_SHA, "194dfef76de18207942306680370c004cb847beeec725de1dcb2ac15d5b68e5c"),
    "missing": (False, None, "absent", "f69aa872cb6b8a7b87103591cc4c2f031e65176e0da1adeff2b9ac5abc75fd52"),
    "changed": (
        True,
        _ENG_CHANGED,
        _ENG_CHANGED_SHA,
        "0d7fe86b6f8edb369a6202c899e4515024aef562d27ab1386ac4a8a74b67afc7",
    ),
    "binary_only": (True, None, "absent", "93c66513f619715b2c25442196baa470d6082b5a72aabd0ddb394093c1b0f7ea"),
    "tessdata_only": (False, _ENG, _ENG_SHA, "1774f1c561a6ac62a1c900fe9fdbcbcd6608309b65d79c49b8ac0c3289361b91"),
}

GIT_PRECEDENCE_COMMIT = "db581d92756e5a77185181447d602c5a9f6bfa43"
GIT_PRECEDENCE_TREE_SHA = "f2ec8c04ffe9f0c2f37a2f037cee66ba9026444f991a850a868ce16c5726ee64"
CLEAN_TREE_SHA = "7ae8ead986203dd61e567d448a95d7c6c3e3992f94754504d07977dd9dca746d"
TAMPERED_TREE_SHA = "e16ccb21457dfd4faa39416f7eb300b4e002021358be2c4ab78ccd5a4eea56f9"
DIRTY_TREE_SHA = "c906f59c20debfdd9f004b62f43ed1c75787400e337c668223b7739eb383b866"
EVAL_INIT_TREE_SHA = "0154bc210bd28de81a16c4226ebbb643881701077d41c922e274e92c778bc369"
DISTINFO_TREE_SHA = "afe1014d4e47bae8ea5e75000d4660d093e5f64061daa793966fb6a634a3e8d3"
DISTINFO_TAMPERED_TREE_SHA = "b12c65a77eaacf01557b6833fdd2e8c805475d51017db1ca9086a43e3c223029"
NESTED_DISTINFO_TREE_SHA = "e5734d499730cd7c047ffaf8c928dc73040b34b5140e8b8d1dba30bf9ff9eb5b"
NESTED_EVAL_TREE_SHA = "fa8d4d37fdf62c0ec2c29847a7bcb1e07d47062d079d5ecbad4032dfdd55592c"
OFFROOT_SO_TREE_SHA = "bd804c08fcff47bd037f5fee535317ba7fba8434e6bccc69fb953fe0d6b761d1"
SYMLINK_FOLLOWED_TREE_SHA = "8e7f2d331195c4267ed02642bac7c44b2560bb3ae337ebcd6205d66e8dc6fdfe"

_STANDALONE_FIXTURE_SHAS = {
    "P-git-precedence": "39cbdb8d8e9689b990eb91d626ada06f81aef5e5812419a5db528f3b437ddc66",
    "P-git-fallback": "b04b680a890f5e4f8cdc21aeebdfa36406a941559676580c16c8ccaa4aab8cc6",
    "P-full": "aa483c278fe1218f82042c23fc5aa79e4fd5e76c044e59428d486c078aca1db7",
    "P-nometa": "9aa12eb45e9570cf58b9f5ab83201487bb794ecc75e9c555d812256d27cd4fd8",
    "P-tampered": "c90dde40b0dd7d9f8b32970bb5955dee2672a556524ff4a071af6211b451bc67",
    "P-forged": "312e745a73eded38de508e9deec3d3c68cc29c872539ef33be13adea5611fcc3",
    "P-dirty-build": "effef0639ceaeb14f4e4c667dea26de1f56302fce80d6f12585a91a534f628cf",
    "P-eval-init": "3775a84cf9de651e2687ba2f5c377383ff9ff1d0ff2a063e382127ad34ab1947",
    "P-distinfo": "00fa4934b6f521cc485e5779fd5f41a66b634833dfe23f61f55f4412a8b4e378",
    "P-distinfo-tampered": "73d07195da5773fa91455dd53e36b7391c6098e8caa98af7b84e7fae6d67e247",
    "P-nested-distinfo": "8c650c630ee17f570be41662e40bfccf659839d2a0c0e28037985d71f5c96ad3",
    "P-nested-eval": "4975f4bd13a51d9e7a38019d3cd7babe72eb3ed793a8a6cb550a3e17c6555fef",
    "P-pyc": "4283a274de1753bc11bafc1aec3614ef1659189325e78286b2b7729e604c70ac",
    "P-offroot-so": "72649da34ecc61691043daad94d8eeabb0bce10d0355be411fa9c9c7d854b82a",
    "P-symlink": "6f0e0852ae434a6d6a106c829d5fc30f72ea9dc285e8b66a790ff4bf786b49ab",
    "P-symlink-root": "67e6e740e2532a7f4b23a125ac8fec5a9ea2ef644b25776164e10674ed033b1d",
    "P-meta-unsorted": "1534b71a5b471d2e5cd28f6f8ed39b5d65e1a9beb4dc50e54073b25d28c9adc7",
    "P-meta-whitespace": "ec380c77642e3ad3f1d4dab720b3ce7429d1a0faa133b028419c5348012b78b5",
    "P-meta-dupkey": "116a2c9956bc8e09c7fdbf5d506cc1aeb8742b6a7118de7c2184103dbb2b3a5b",
    "P-meta-float": "179ef4d7990ebda5f39c76b8952b0ae9ae7ed44ebb7f90c523d5abdc15e270fa",
    "P-meta-extrakey": "c01ec5fc8f3ed1a158a597e23ad72c52879db0cc4eca23564f1eff90102e0519",
    "P-meta-missingkey": "810d62f435e7afe67fa5a80d471443d32b52bead1782f3b26df1308caef91865",
    "P-meta-badschema": "f6eddbcaea4679d8267d51036d4a715d4c36974fc02535a76690d647b74c03d3",
    "P-meta-badcommit": "57810078b2609e6e91dd80001850531026aa56cd933243a24f04cd203c04f77f",
    "P-meta-badstate": "7c9c036f3c08045a473739489aeddf8f11d7a59acc3043de1535c46adc65230c",
}


def checkout_identity(root):
    """Resolve (ve_commit, ve_worktree_state) directly from Git without calling eval.identity_probe."""
    root = Path(root)
    if root.is_symlink() or not root.is_dir() or not (root / ".git").exists():
        return "absent", "absent"
    resolved_root = root.resolve()
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    git = ["git", "--no-optional-locks", "-C", str(root)]
    try:
        rev = subprocess.run(
            [*git, "rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}"],
            env=env, capture_output=True, text=True, timeout=5, check=True,
        )
        lines = rev.stdout.splitlines()
        if len(lines) != 2:
            return "absent", "absent"
        toplevel, commit = lines
        if Path(toplevel).resolve() != resolved_root or not _COMMIT_RE.fullmatch(commit):
            return "absent", "absent"
        status = subprocess.run(
            [*git, "status", "--porcelain", "--untracked-files=normal"],
            env=env, capture_output=True, text=True, timeout=5, check=True,
        )
        return commit, ("dirty" if status.stdout else "clean")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return "absent", "absent"


def _regular_file_sha256(path, *, allow_empty=False):
    try:
        if path.is_file():
            with path.open("rb") as stream:
                if allow_empty or os.fstat(stream.fileno()).st_size:
                    return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        pass
    return "absent"


def _scan_runtime_files(install_root):
    install_root = Path(install_root)
    if install_root.is_symlink() or not install_root.is_dir():
        return None
    for rel_dir in REQUIRED_TREE_DIRS:
        target = install_root / rel_dir
        if target.is_symlink() or not target.is_dir():
            return None

    top_eval = install_root / "eval"
    files_map = {}
    stack = [install_root]
    while stack:
        current = stack.pop()
        is_top = current == install_root
        in_top_eval = current == top_eval
        in_top_distinfo = current.parent == install_root and current.name.endswith(".dist-info")
        for entry in sorted(current.iterdir(), key=lambda item: item.name):
            if entry.is_symlink():
                return None
            name = entry.name
            if is_top:
                if name == METADATA_FILE:
                    if entry.is_file():
                        continue
                    return None
                if name == "eval" or name.endswith(".dist-info"):
                    if not entry.is_dir():
                        return None
            elif in_top_eval and name == "identity_probe.py":
                if entry.is_file():
                    continue
                return None
            elif in_top_distinfo and name in DISTINFO_INSTALLER_FILES:
                if entry.is_file():
                    continue
                return None

            if name == "__pycache__" or name.endswith((".pyc", ".pyo")):
                return None
            if entry.is_dir():
                stack.append(entry)
            elif entry.is_file():
                rel_posix = entry.relative_to(install_root).as_posix()
                files_map[rel_posix] = hashlib.sha256(entry.read_bytes()).hexdigest()
            else:
                return None
    return files_map if files_map else None


def compute_tree_sha256(install_root):
    """Compute vqa.tree-digest/v1 over <install_root> per docs/spec/p6_build_metadata.md."""
    try:
        files_map = _scan_runtime_files(install_root)
    except OSError:
        return None
    if not files_map:
        return None
    envelope = canon.dumps({"files": files_map, "schema": TREE_DIGEST_SCHEMA}).encode("utf-8")
    return hashlib.sha256(envelope).hexdigest()


def _write_synthetic_tree(site_packages, *, params_bytes, vserve_bytes, native_bytes, probe_bytes):
    files = {
        "visioncore/__init__.py": _SYNTH_VC_INIT,
        "visioncore/errors.py": _SYNTH_VC_ERRORS,
        "visioncore/canon.py": _SYNTH_VC_CANON,
        "visioncore/params.py": params_bytes,
        "vmem/__init__.py": _SYNTH_VM_INIT,
        "vadapt/__init__.py": _SYNTH_VA_INIT,
        "vadapt/vserve.py": vserve_bytes,
        "vnative/__init__.py": _SYNTH_VN_INIT,
        "vnative/backend.py": _SYNTH_VN_BACKEND,
        "build/native/visioncore_native.abi3.so": native_bytes,
        "eval/__init__.py": b"",
        "eval/identity_probe.py": probe_bytes,
    }
    for rel_path, content in files.items():
        target = site_packages / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def _write_distinfo_wheel_files(site_packages):
    dist_info = site_packages / _DISTINFO_DIR
    dist_info.mkdir()
    (dist_info / "METADATA").write_bytes(_DISTINFO_METADATA)
    (dist_info / "WHEEL").write_bytes(_DISTINFO_WHEEL)


def _write_distinfo_installer_files(site_packages):
    dist_info = site_packages / _DISTINFO_DIR
    (dist_info / "RECORD").write_bytes(_DISTINFO_RECORD)
    (dist_info / "INSTALLER").write_bytes(_DISTINFO_INSTALLER)
    (dist_info / "direct_url.json").write_bytes(_DISTINFO_DIRECT_URL)


def _init_synthetic_git_checkout(directory, site_packages):
    gitdir = directory / "gitdir"
    (site_packages / ".gitignore").write_bytes(_GIT_IGNORE_PROBE)
    base_env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    commit_env = {
        **base_env,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "P6 Fixture",
        "GIT_AUTHOR_EMAIL": "p6@example.invalid",
        "GIT_AUTHOR_DATE": "1700000000 +0000",
        "GIT_COMMITTER_NAME": "P6 Fixture",
        "GIT_COMMITTER_EMAIL": "p6@example.invalid",
        "GIT_COMMITTER_DATE": "1700000000 +0000",
    }
    subprocess.run(
        [
            "git", "init", "--quiet", "--template=", "--object-format=sha1",
            f"--separate-git-dir={gitdir}", "--initial-branch=lv/improve-p6-identity",
            str(site_packages),
        ],
        env=commit_env, check=True, timeout=5,
    )
    (site_packages / ".git").write_bytes(_GIT_DIR_POINTER)
    subprocess.run(
        ["git", "-C", str(site_packages), "config", "--unset-all", "core.worktree"],
        env=commit_env, check=False, timeout=5,
    )
    subprocess.run(
        ["git", "-C", str(site_packages), "config", "core.autocrlf", "false"],
        env=commit_env, check=True, timeout=5,
    )
    subprocess.run(
        ["git", "-C", str(site_packages), "config", "core.excludesfile", ""],
        env=commit_env, check=True, timeout=5,
    )
    subprocess.run(
        [
            "git", "-C", str(site_packages), "add",
            ".gitignore", "visioncore", "vmem", "vadapt", "vnative", "build", "eval/__init__.py",
        ],
        env=commit_env, check=True, timeout=5,
    )
    subprocess.run(
        [
            "git", "-C", str(site_packages), "-c", "commit.gpgsign=false",
            "commit", "--quiet", "--no-gpg-sign", "-m", "Synthetic P6 checkout",
        ],
        env=commit_env, check=True, timeout=5,
    )


def _write_metadata(site_packages, *, ve_commit, ve_worktree_state, tree_sha256):
    payload = {
        "schema": METADATA_SCHEMA,
        "tree_sha256": tree_sha256,
        "ve_commit": ve_commit,
        "ve_worktree_state": ve_worktree_state,
    }
    canon.write_atomic(site_packages / METADATA_FILE, canon.dumps(payload))


def _malformed_metadata_text(mode):
    if mode == "meta_unsorted":
        text = (
            f'{{"ve_commit":"{BUILD_COMMIT}","schema":"{METADATA_SCHEMA}",'
            f'"tree_sha256":"{CLEAN_TREE_SHA}","ve_worktree_state":"clean"}}\n'
        )
        if canon.is_canonical(text):
            raise ValueError("meta_unsorted unexpectedly canonical")
        return text
    if mode == "meta_whitespace":
        text = (
            f'{{"schema": "{METADATA_SCHEMA}", "tree_sha256": "{CLEAN_TREE_SHA}", '
            f'"ve_commit": "{BUILD_COMMIT}", "ve_worktree_state": "clean"}}\n\n'
        )
        if canon.is_canonical(text):
            raise ValueError("meta_whitespace unexpectedly canonical")
        return text
    if mode == "meta_dupkey":
        text = (
            f'{{"schema":"{METADATA_SCHEMA}","tree_sha256":"{CLEAN_TREE_SHA}",'
            f'"ve_commit":"{FORGED_COMMIT}","ve_commit":"{BUILD_COMMIT}","ve_worktree_state":"clean"}}\n'
        )
        if canon.is_canonical(text):
            raise ValueError("meta_dupkey unexpectedly canonical")
        return text
    if mode == "meta_float":
        text = (
            f'{{"build_float":0.5,"schema":"{METADATA_SCHEMA}","tree_sha256":"{CLEAN_TREE_SHA}",'
            f'"ve_commit":"{BUILD_COMMIT}","ve_worktree_state":"clean"}}\n'
        )
        if canon.is_canonical(text):
            raise ValueError("meta_float unexpectedly canonical")
        return text
    if mode == "meta_extrakey":
        return canon.dumps({
            "build_epoch": 0,
            "schema": METADATA_SCHEMA,
            "tree_sha256": CLEAN_TREE_SHA,
            "ve_commit": BUILD_COMMIT,
            "ve_worktree_state": "clean",
        })
    if mode == "meta_missingkey":
        return canon.dumps({
            "tree_sha256": CLEAN_TREE_SHA,
            "ve_commit": BUILD_COMMIT,
            "ve_worktree_state": "clean",
        })
    if mode == "meta_badschema":
        return canon.dumps({
            "schema": "vqa.build-metadata/v2",
            "tree_sha256": CLEAN_TREE_SHA,
            "ve_commit": BUILD_COMMIT,
            "ve_worktree_state": "clean",
        })
    if mode == "meta_badcommit":
        return canon.dumps({
            "schema": METADATA_SCHEMA,
            "tree_sha256": CLEAN_TREE_SHA,
            "ve_commit": BUILD_COMMIT.upper(),
            "ve_worktree_state": "clean",
        })
    if mode == "meta_badstate":
        return canon.dumps({
            "schema": METADATA_SCHEMA,
            "tree_sha256": CLEAN_TREE_SHA,
            "ve_commit": BUILD_COMMIT,
            "ve_worktree_state": "absent",
        })
    raise ValueError(f"unknown metadata mode: {mode}")


def _walk_manifest_tree(manifest, root_dir, prefix):
    top_eval = root_dir / "eval"
    stack = [root_dir]
    while stack:
        current = stack.pop()
        in_top_eval = current == top_eval
        for entry in sorted(current.iterdir(), key=lambda item: item.name):
            if in_top_eval and entry.name == "identity_probe.py" and not entry.is_symlink() and entry.is_file():
                continue
            rel_posix = entry.relative_to(root_dir).as_posix()
            key = f"{prefix}/{rel_posix}"
            if entry.is_symlink():
                target_bytes = os.fsencode(os.readlink(entry))
                manifest[key] = f"symlink:{hashlib.sha256(target_bytes).hexdigest()}"
            elif entry.is_dir():
                if not any(entry.iterdir()):
                    manifest[key] = "dir:empty"
                else:
                    stack.append(entry)
            elif entry.is_file():
                manifest[key] = hashlib.sha256(entry.read_bytes()).hexdigest()
            else:
                raise ValueError(f"{root_dir.parent.name}: unsupported fixture entry {rel_posix}")
    manifest.setdefault(f"{prefix}/{METADATA_FILE}", "absent")


def packaged_fixture_manifest(directory):
    """Build the canonical installation asset map hashed into fixture_sha256 (excludes eval/identity_probe.py)."""
    site_packages = directory / "site-packages"
    manifest = {}
    if site_packages.is_symlink():
        target_raw = os.readlink(site_packages)
        manifest["site-packages"] = f"symlink:{hashlib.sha256(os.fsencode(target_raw)).hexdigest()}"
        real_sp = directory / target_raw
        if real_sp.is_symlink() or not real_sp.is_dir():
            raise ValueError(f"{directory.name}: invalid symlink target directory")
        _walk_manifest_tree(manifest, real_sp, real_sp.name)
    elif site_packages.is_dir():
        _walk_manifest_tree(manifest, site_packages, "site-packages")
        if (directory / "gitdir").is_dir():
            git_commit, _ = checkout_identity(site_packages)
            manifest["git_head"] = git_commit
    else:
        raise ValueError(f"{directory.name}: invalid site-packages directory")

    binary = directory / "tesseract"
    manifest["tesseract"] = hashlib.sha256(binary.read_bytes()).hexdigest() if binary.is_file() else "absent"
    tessdata = directory / "tessdata" / "eng.traineddata"
    manifest["tessdata/eng.traineddata"] = (
        hashlib.sha256(tessdata.read_bytes()).hexdigest() if tessdata.is_file() else "absent"
    )
    return manifest


def _materialize_standalone(out_dir, python_version):
    probe_bytes = _PROBE_SOURCE.read_bytes()
    clean_base = (
        _SYNTH_VC_PARAMS_CLEAN, _PACKAGED_PARAMS_SHA,
        _SYNTH_VA_VSERVE_CLEAN,
        _PACKAGED_NATIVE, _PACKAGED_NATIVE_SHA,
        _BINARY, _BINARY_SHA,
    )
    specs = {
        "P-git-precedence": (*clean_base, "git_precedence", None, None, None),
        "P-git-fallback": (*clean_base, "git_fallback", None, None, None),
        "P-full": (*clean_base, "clean_meta", None, BUILD_COMMIT, "clean"),
        "P-nometa": (*clean_base, "no_meta", None, "absent", "absent"),
        "P-tampered": (*clean_base, "clean_meta", "tamper_vserve", "absent", "absent"),
        "P-forged": (*clean_base, "forged_meta", None, "absent", "absent"),
        "P-dirty-build": (
            _SYNTH_VC_PARAMS_DIRTY, _DIRTY_PARAMS_SHA,
            _SYNTH_VA_VSERVE_DIRTY,
            _DIRTY_NATIVE, _DIRTY_NATIVE_SHA,
            _DIRTY_BINARY, _DIRTY_BINARY_SHA,
            "dirty_meta", None, BUILD_COMMIT, "dirty",
        ),
        "P-eval-init": (*clean_base, "clean_meta", "tamper_eval_init", "absent", "absent"),
        "P-distinfo": (*clean_base, "distinfo_meta", "installer_distinfo", BUILD_COMMIT, "clean"),
        "P-distinfo-tampered": (*clean_base, "distinfo_meta", "tamper_distinfo", "absent", "absent"),
        "P-nested-distinfo": (*clean_base, "nested_distinfo_meta", None, BUILD_COMMIT, "clean"),
        "P-nested-eval": (*clean_base, "nested_eval_meta", None, BUILD_COMMIT, "clean"),
        "P-pyc": (*clean_base, "clean_meta", "inject_pyc", "absent", "absent"),
        "P-offroot-so": (*clean_base, "clean_meta", "inject_offroot_so", "absent", "absent"),
        "P-symlink": (*clean_base, "symlink_meta", "inject_symlink", "absent", "absent"),
        "P-symlink-root": (*clean_base, "symlink_root_meta", None, "absent", "absent"),
        "P-meta-unsorted": (*clean_base, "meta_unsorted", None, "absent", "absent"),
        "P-meta-whitespace": (*clean_base, "meta_whitespace", None, "absent", "absent"),
        "P-meta-dupkey": (*clean_base, "meta_dupkey", None, "absent", "absent"),
        "P-meta-float": (*clean_base, "meta_float", None, "absent", "absent"),
        "P-meta-extrakey": (*clean_base, "meta_extrakey", None, "absent", "absent"),
        "P-meta-missingkey": (*clean_base, "meta_missingkey", None, "absent", "absent"),
        "P-meta-badschema": (*clean_base, "meta_badschema", None, "absent", "absent"),
        "P-meta-badcommit": (*clean_base, "meta_badcommit", None, "absent", "absent"),
        "P-meta-badstate": (*clean_base, "meta_badstate", None, "absent", "absent"),
    }

    standalone_index = {}
    for case in STANDALONE_CASES:
        (
            params_bytes, expected_params_sha,
            vserve_bytes,
            native_bytes, expected_native_sha,
            binary_bytes, expected_binary_sha,
            meta_mode, post_mutation,
            expected_commit, expected_worktree,
        ) = specs[case]

        directory = out_dir / case
        directory.mkdir()
        if meta_mode == "symlink_root_meta":
            target_sp = directory / _SYMLINK_ROOT_TARGET
            target_sp.mkdir()
            _write_synthetic_tree(
                target_sp,
                params_bytes=params_bytes,
                vserve_bytes=vserve_bytes,
                native_bytes=native_bytes,
                probe_bytes=probe_bytes,
            )
            built_tree_sha = compute_tree_sha256(target_sp)
            if built_tree_sha != CLEAN_TREE_SHA:
                raise ValueError(f"{case}: clean tree digest mismatch ({built_tree_sha})")
            _write_metadata(
                target_sp, ve_commit=BUILD_COMMIT, ve_worktree_state="clean", tree_sha256=built_tree_sha,
            )
            site_packages = directory / "site-packages"
            site_packages.symlink_to(_SYMLINK_ROOT_TARGET)
            if compute_tree_sha256(site_packages) is not None:
                raise ValueError(f"{case}: symlinked install_root failed to fail closed")
        else:
            site_packages = directory / "site-packages"
            site_packages.mkdir()
            _write_synthetic_tree(
                site_packages,
                params_bytes=params_bytes,
                vserve_bytes=vserve_bytes,
                native_bytes=native_bytes,
                probe_bytes=probe_bytes,
            )
            if meta_mode == "git_precedence":
                _init_synthetic_git_checkout(directory, site_packages)
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != GIT_PRECEDENCE_TREE_SHA:
                    raise ValueError(f"{case}: git_precedence tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages,
                    ve_commit=FORGED_COMMIT,
                    ve_worktree_state="clean",
                    tree_sha256=built_tree_sha,
                )
                expected_commit, expected_worktree = checkout_identity(site_packages)
                if expected_commit != GIT_PRECEDENCE_COMMIT or expected_worktree != "dirty":
                    raise ValueError(f"{case}: unexpected git precedence identity {(expected_commit, expected_worktree)}")
            elif meta_mode == "git_fallback":
                (site_packages / ".git").mkdir()
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA:
                    raise ValueError(f"{case}: git_fallback tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages,
                    ve_commit=BUILD_COMMIT,
                    ve_worktree_state="clean",
                    tree_sha256=built_tree_sha,
                )
                expected_commit, expected_worktree = checkout_identity(site_packages)
                if (expected_commit, expected_worktree) != ("absent", "absent"):
                    raise ValueError(f"{case}: broken .git did not fail closed")
            elif meta_mode == "distinfo_meta":
                _write_distinfo_wheel_files(site_packages)
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != DISTINFO_TREE_SHA:
                    raise ValueError(f"{case}: distinfo tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages, ve_commit=BUILD_COMMIT, ve_worktree_state="clean", tree_sha256=built_tree_sha,
                )
            elif meta_mode == "nested_distinfo_meta":
                nested_rec = site_packages / _NESTED_DISTINFO_REL
                nested_rec.parent.mkdir(parents=True, exist_ok=True)
                nested_rec.write_bytes(_NESTED_DISTINFO_RECORD)
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != NESTED_DISTINFO_TREE_SHA:
                    raise ValueError(f"{case}: nested_distinfo tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages, ve_commit=BUILD_COMMIT, ve_worktree_state="clean", tree_sha256=built_tree_sha,
                )
            elif meta_mode == "nested_eval_meta":
                nested_eval = site_packages / _NESTED_EVAL_REL
                nested_eval.parent.mkdir(parents=True, exist_ok=True)
                nested_eval.write_bytes(_NESTED_EVAL_PROBE)
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != NESTED_EVAL_TREE_SHA:
                    raise ValueError(f"{case}: nested_eval tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages, ve_commit=BUILD_COMMIT, ve_worktree_state="clean", tree_sha256=built_tree_sha,
                )
            elif meta_mode == "clean_meta":
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA:
                    raise ValueError(f"{case}: clean tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages, ve_commit=BUILD_COMMIT, ve_worktree_state="clean", tree_sha256=built_tree_sha,
                )
            elif meta_mode == "no_meta":
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA:
                    raise ValueError(f"{case}: clean tree digest mismatch ({built_tree_sha})")
            elif meta_mode == "forged_meta":
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA or FORGED_TREE_SHA == built_tree_sha:
                    raise ValueError(f"{case}: forged tree digest setup invalid")
                _write_metadata(
                    site_packages, ve_commit=FORGED_COMMIT, ve_worktree_state="clean", tree_sha256=FORGED_TREE_SHA,
                )
            elif meta_mode == "dirty_meta":
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != DIRTY_TREE_SHA:
                    raise ValueError(f"{case}: dirty tree digest mismatch ({built_tree_sha})")
                _write_metadata(
                    site_packages, ve_commit=BUILD_COMMIT, ve_worktree_state="dirty", tree_sha256=built_tree_sha,
                )
            elif meta_mode == "symlink_meta":
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA or SYMLINK_FOLLOWED_TREE_SHA == built_tree_sha:
                    raise ValueError(f"{case}: symlink tree digest setup invalid")
                _write_metadata(
                    site_packages,
                    ve_commit=BUILD_COMMIT,
                    ve_worktree_state="clean",
                    tree_sha256=SYMLINK_FOLLOWED_TREE_SHA,
                )
            elif meta_mode.startswith("meta_"):
                built_tree_sha = compute_tree_sha256(site_packages)
                if built_tree_sha != CLEAN_TREE_SHA:
                    raise ValueError(f"{case}: clean tree digest mismatch ({built_tree_sha})")
                canon.write_atomic(site_packages / METADATA_FILE, _malformed_metadata_text(meta_mode))
            else:
                raise ValueError(f"{case}: unknown metadata mode {meta_mode}")

        if post_mutation == "tamper_vserve":
            (site_packages / "vadapt" / "vserve.py").write_bytes(_SYNTH_VA_VSERVE_TAMPERED)
            tampered_sha = compute_tree_sha256(site_packages)
            if tampered_sha != TAMPERED_TREE_SHA or tampered_sha == built_tree_sha:
                raise ValueError(f"{case}: tampered tree digest mismatch ({tampered_sha})")
        elif post_mutation == "tamper_eval_init":
            (site_packages / "eval" / "__init__.py").write_bytes(_TAMPERED_EVAL_INIT)
            eval_init_sha = compute_tree_sha256(site_packages)
            if eval_init_sha != EVAL_INIT_TREE_SHA or eval_init_sha == built_tree_sha:
                raise ValueError(f"{case}: eval/__init__.py tree digest mismatch ({eval_init_sha})")
        elif post_mutation == "installer_distinfo":
            _write_distinfo_installer_files(site_packages)
            after_installer_sha = compute_tree_sha256(site_packages)
            if after_installer_sha != built_tree_sha:
                raise ValueError(f"{case}: installer dist-info files altered digest ({after_installer_sha})")
        elif post_mutation == "tamper_distinfo":
            _write_distinfo_installer_files(site_packages)
            (site_packages / _DISTINFO_DIR / "evil_hook.pth").write_bytes(_DISTINFO_EVIL_HOOK)
            dist_tampered_sha = compute_tree_sha256(site_packages)
            if dist_tampered_sha != DISTINFO_TAMPERED_TREE_SHA or dist_tampered_sha == built_tree_sha:
                raise ValueError(f"{case}: tampered dist-info digest mismatch ({dist_tampered_sha})")
        elif post_mutation == "inject_pyc":
            (site_packages / "vnative" / "injected.pyc").write_bytes(_INJECTED_PYC)
            if compute_tree_sha256(site_packages) is not None:
                raise ValueError(f"{case}: sourceless .pyc failed to fail closed")
        elif post_mutation == "inject_offroot_so":
            (site_packages / "_native_extra.abi3.so").write_bytes(_OFFROOT_NATIVE)
            offroot_sha = compute_tree_sha256(site_packages)
            if offroot_sha != OFFROOT_SO_TREE_SHA or offroot_sha == built_tree_sha:
                raise ValueError(f"{case}: off-root .so tree digest mismatch ({offroot_sha})")
        elif post_mutation == "inject_symlink":
            (site_packages / "vnative" / "alias.py").symlink_to(_SYMLINK_REL_TARGET)
            if compute_tree_sha256(site_packages) is not None:
                raise ValueError(f"{case}: in-tree symlink failed to fail closed")
        elif post_mutation is not None:
            raise ValueError(f"{case}: unknown post_mutation {post_mutation}")

        binary = directory / "tesseract"
        binary.write_bytes(binary_bytes)
        binary.chmod(0o700)
        tessdata = directory / "tessdata" / "eng.traineddata"
        tessdata.parent.mkdir()
        tessdata.write_bytes(_ENG)

        manifest = packaged_fixture_manifest(directory)
        fixture_sha = canon.sha256_obj(manifest)
        if fixture_sha != _STANDALONE_FIXTURE_SHAS[case]:
            raise ValueError(f"{case}: standalone fixture digest mismatch ({fixture_sha})")

        # Expected values are computed independently of eval.identity_probe.
        expected = {
            "schema": "vqa.measurer-identity/v1",
            "producer_id": "lv-ve-vserve",
            "ve_commit": expected_commit,
            "ve_worktree_state": expected_worktree,
            "params_sha256": expected_params_sha,
            "native_lib_sha256": expected_native_sha,
            "ocr_binary_path": str(binary),
            "ocr_binary_sha256": expected_binary_sha,
            "tessdata_eng_sha256": _ENG_SHA,
            "python_version": python_version,
        }
        canon.write_atomic(directory / "expected.json", canon.dumps(expected))
        standalone_index[case] = {"fixture_sha256": fixture_sha, "expected_roster": expected}
    return standalone_index


def materialize(out_dir):
    """Write all checkout and packaged cases under a fresh directory, returning their fixture index."""
    params_sha = params.params_sha256()
    if params_sha != _PARAMS_SHA:
        raise ValueError("fixture params digest mismatch")
    out_dir = out_dir.resolve()
    out_dir.mkdir()
    for case, (has_binary, seed, tessdata_sha, fixture_sha) in _CASES.items():
        directory = out_dir / case
        directory.mkdir()
        binary = directory / "tesseract"
        data = directory / "tessdata" / "eng.traineddata"
        binary_sha = _BINARY_SHA if has_binary else "absent"
        if has_binary:
            binary.write_bytes(_BINARY)
            binary.chmod(0o700)
        if seed is not None:
            data.parent.mkdir()
            data.write_bytes(seed)

        # The digest binds relative asset names to their byte digests or absence.
        assets = {
            "tesseract": canon.sha256_bytes(binary.read_bytes()) if binary.exists() else "absent",
            "tessdata/eng.traineddata": canon.sha256_bytes(data.read_bytes()) if data.exists() else "absent",
        }
        if assets != {"tesseract": binary_sha, "tessdata/eng.traineddata": tessdata_sha}:
            raise ValueError(f"{case}: synthetic asset digest mismatch")
        if canon.sha256_obj(assets) != fixture_sha:
            raise ValueError(f"{case}: fixture digest mismatch")

    python_version = ".".join(map(str, sys.version_info[:3]))
    standalone_index = _materialize_standalone(out_dir, python_version)

    # An unignored output directory can itself make the checkout dirty; query Git directly.
    commit, tree = checkout_identity(_ROOT)
    native_sha = _regular_file_sha256(backend.NATIVE_LIB, allow_empty=True)
    index = {}
    for case, (has_binary, _, tessdata_sha, fixture_sha) in _CASES.items():
        directory = out_dir / case
        expected = {
            "schema": "vqa.measurer-identity/v1",
            "producer_id": "lv-ve-vserve",
            "ve_commit": commit,
            "ve_worktree_state": tree,
            "params_sha256": params_sha,
            "native_lib_sha256": native_sha,
            "ocr_binary_path": str(directory / "tesseract") if has_binary else "absent",
            "ocr_binary_sha256": _BINARY_SHA if has_binary else "absent",
            "tessdata_eng_sha256": tessdata_sha,
            "python_version": python_version,
        }
        canon.write_atomic(directory / "expected.json", canon.dumps(expected))
        index[case] = {"fixture_sha256": fixture_sha, "expected_roster": expected}
    index.update(standalone_index)
    canon.write_atomic(out_dir / "fixtures.json", canon.dumps(index))
    return index


def _probe_bytes(probe_source):
    if isinstance(probe_source, Path):
        return probe_source.read_bytes()
    if isinstance(probe_source, str):
        return probe_source.encode("utf-8")
    return bytes(probe_source)


def run_probe_case(out_dir, case, *, probe_source=None):
    """Execute the live or synthetic probe on one materialized case; return (rc, stdout, stderr, text)."""
    directory = Path(out_dir).resolve() / case
    observed = directory / "observed.json"
    observed.unlink(missing_ok=True)
    cli_args = [
        "--out", str(observed),
        "--ocr-binary", str(directory / "tesseract"),
        "--tessdata-dir", str(directory / "tessdata"),
    ]
    if case in STANDALONE_CASES:
        site_packages = directory / "site-packages"
        installed_probe = site_packages / "eval" / "identity_probe.py"
        original = installed_probe.read_bytes()
        try:
            if probe_source is not None:
                installed_probe.write_bytes(_probe_bytes(probe_source))
            env = dict(os.environ, PYTHONPATH=str(site_packages), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(
                [sys.executable, "-B", "-P", "-m", "eval.identity_probe", *cli_args],
                cwd=directory, env=env, capture_output=True, text=True, timeout=15, check=False,
            )
        finally:
            if probe_source is not None:
                installed_probe.write_bytes(original)
    elif case in CHECKOUT_CASES:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        if probe_source is None:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "eval.identity_probe", *cli_args],
                cwd=_ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
            )
        else:
            staged_probe = directory / "_fake_probe.py"
            staged_probe.write_bytes(_probe_bytes(probe_source))
            runner = (
                "import pathlib, sys; "
                "src = pathlib.Path(sys.argv[1]).read_bytes(); "
                "f = str(pathlib.Path.cwd() / 'eval' / 'identity_probe.py'); "
                "sys.argv = [f, *sys.argv[2:]]; "
                "g = {'__name__': '__main__', '__file__': f, '__package__': 'eval'}; "
                "exec(compile(src, f, 'exec'), g)"
            )
            try:
                result = subprocess.run(
                    [sys.executable, "-B", "-c", runner, str(staged_probe), *cli_args],
                    cwd=_ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
                )
            finally:
                staged_probe.unlink(missing_ok=True)
    else:
        raise ValueError(f"unknown fixture case: {case}")

    text = observed.read_text(encoding="utf-8") if observed.is_file() else None
    return result.returncode, result.stdout, result.stderr, text


def judge_probe(out_dir, *, probe_source=None, cases=ALL_CASES):
    """Evaluate a probe across materialized fixtures against expected.json byte-for-byte."""
    out_dir = Path(out_dir).resolve()
    passed = []
    failed = []
    details = {}
    for case in cases:
        directory = out_dir / case
        expected_text = (directory / "expected.json").read_text(encoding="utf-8")
        expected_obj = canon.loads(expected_text)
        rc, stdout, stderr, observed_text = run_probe_case(out_dir, case, probe_source=probe_source)
        canonical = observed_text is not None and canon.is_canonical(observed_text)
        observed_obj = canon.loads(observed_text) if canonical else None
        ok = (
            rc == 0
            and stdout == ""
            and stderr == ""
            and canonical
            and observed_text == expected_text
        )
        if ok:
            passed.append(case)
        else:
            failed.append(case)
        details[case] = {
            "ok": ok,
            "rc": rc,
            "expected": expected_obj,
            "observed": observed_obj,
        }
    passed.sort()
    failed.sort()
    return {
        "schema": JUDGE_SCHEMA,
        "verdict": "PASS" if not failed else "FAIL",
        "passed": passed,
        "failed": failed,
        "cases": details,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True, help="new directory for synthetic installations")
    parser.add_argument("--judge", action="store_true", help="evaluate eval.identity_probe on all fixtures")
    args = parser.parse_args(argv)
    materialize(args.out_dir)
    if args.judge:
        report = judge_probe(args.out_dir)
        sys.stdout.write(canon.dumps(report))
        return 0 if report["verdict"] == "PASS" else 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
