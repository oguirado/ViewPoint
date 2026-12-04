"""P6 identity receipt, packaged installation fixtures, and judge mutant controls."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from eval import identity_fixtures, identity_probe
from visioncore import canon

_ROOT = Path(__file__).resolve().parents[1]
_COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_ROSTER_KEYS = {
    "schema", "producer_id", "ve_commit", "ve_worktree_state", "params_sha256",
    "native_lib_sha256", "ocr_binary_path", "ocr_binary_sha256", "tessdata_eng_sha256",
    "python_version",
}
_CHECKOUT_CASES = {"full", "missing", "changed", "binary_only", "tessdata_only"}
_SYNTHETIC_CHECKOUT_CASES = {"P-git-precedence", "P-git-fallback"}
_PACKAGED_POSITIVE_CASES = {
    "P-full",
    "P-dirty-build",
    "P-distinfo",
    "P-nested-distinfo",
    "P-nested-eval",
}
_PACKAGED_NEGATIVE_CASES = {
    "P-nometa",
    "P-tampered",
    "P-forged",
    "P-eval-init",
    "P-distinfo-tampered",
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
}
_PACKAGED_CASES = _PACKAGED_POSITIVE_CASES | _PACKAGED_NEGATIVE_CASES
_STANDALONE_CASES = _SYNTHETIC_CHECKOUT_CASES | _PACKAGED_CASES
_ALL_CASES = _CHECKOUT_CASES | _STANDALONE_CASES

_PINNED_FIXTURE_SHAS = {
    "full": "194dfef76de18207942306680370c004cb847beeec725de1dcb2ac15d5b68e5c",
    "missing": "f69aa872cb6b8a7b87103591cc4c2f031e65176e0da1adeff2b9ac5abc75fd52",
    "changed": "0d7fe86b6f8edb369a6202c899e4515024aef562d27ab1386ac4a8a74b67afc7",
    "binary_only": "93c66513f619715b2c25442196baa470d6082b5a72aabd0ddb394093c1b0f7ea",
    "tessdata_only": "1774f1c561a6ac62a1c900fe9fdbcbcd6608309b65d79c49b8ac0c3289361b91",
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

_PINNED_CHECKOUT_PARAMS_SHA = "1ccdb6e4353e0eaedf2c5884019fb31ec8d73f455f1bdcbe23dc5cec1539458f"
_PINNED_PACKAGED_PARAMS_SHA = "a2fa0d78e4877ba7159715826bdcaed425bbcaa4723af06a60c997d0f8c2886a"
_PINNED_DIRTY_PARAMS_SHA = "8f0f96942f1068dba49c44ff6f4386d777b5174d80dea130c40184cd2a1d24eb"
_PINNED_BINARY_SHA = "5a887c5a32a7014e09bd9c68fe58d2161c72399dc1d88743bd9aab5cf475f02a"
_PINNED_DIRTY_BINARY_SHA = "005e0d3d91c437d5b9163bc1c6c32cf9e8b851fa82117020cdefddb38d3256f7"
_PINNED_ENG_SHA = "04ed09d774391d7788525718835d0b435e45ef3cc154d01189afe7daf64cc84e"
_PINNED_ENG_CHANGED_SHA = "e82d80a5de1b234c1d792ef0aa6f7c335b6e0755c1fe1ee4eec006b8b37d1199"
_PINNED_NATIVE_SHA = "a2742880c6b324fed35af7249157c3f9907b22fd8a47cf02ff18d8cad266d1b3"
_PINNED_DIRTY_NATIVE_SHA = "fd211d57cfe8d04c8ac93cc7e3c338c25a543338ceddaae430c704885e4dd680"
_PINNED_BUILD_COMMIT = "b601f0c4a9e3d2b1087654321fedcba987654321"
_PINNED_GIT_PRECEDENCE_COMMIT = "db581d92756e5a77185181447d602c5a9f6bfa43"
_PINNED_GIT_PRECEDENCE_TREE_SHA = "f2ec8c04ffe9f0c2f37a2f037cee66ba9026444f991a850a868ce16c5726ee64"
_PINNED_CLEAN_TREE_SHA = "7ae8ead986203dd61e567d448a95d7c6c3e3992f94754504d07977dd9dca746d"
_PINNED_TAMPERED_TREE_SHA = "e16ccb21457dfd4faa39416f7eb300b4e002021358be2c4ab78ccd5a4eea56f9"
_PINNED_DIRTY_TREE_SHA = "c906f59c20debfdd9f004b62f43ed1c75787400e337c668223b7739eb383b866"
_PINNED_EVAL_INIT_TREE_SHA = "0154bc210bd28de81a16c4226ebbb643881701077d41c922e274e92c778bc369"
_PINNED_DISTINFO_TREE_SHA = "afe1014d4e47bae8ea5e75000d4660d093e5f64061daa793966fb6a634a3e8d3"
_PINNED_DISTINFO_TAMPERED_TREE_SHA = "b12c65a77eaacf01557b6833fdd2e8c805475d51017db1ca9086a43e3c223029"
_PINNED_NESTED_DISTINFO_TREE_SHA = "e5734d499730cd7c047ffaf8c928dc73040b34b5140e8b8d1dba30bf9ff9eb5b"
_PINNED_NESTED_EVAL_TREE_SHA = "fa8d4d37fdf62c0ec2c29847a7bcb1e07d47062d079d5ecbad4032dfdd55592c"
_PINNED_OFFROOT_SO_TREE_SHA = "bd804c08fcff47bd037f5fee535317ba7fba8434e6bccc69fb953fe0d6b761d1"
_PINNED_SYMLINK_FOLLOWED_TREE_SHA = "8e7f2d331195c4267ed02642bac7c44b2560bb3ae337ebcd6205d66e8dc6fdfe"

# Test-only reference probe implementing docs/spec/p6_build_metadata.md so mutant
# controls are single-defect perturbations of a 30/30 passing baseline (non-vacuous).
_SPEC_PROBE_TEMPLATE = """\"\"\"Test-only synthetic P6 probe for judge verification and mutation controls.\"\"\"
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from visioncore import canon, params
from vnative import backend

_ROOT = Path(os.path.abspath(__file__)).parents[1]
# __ROOT_DERIVE_HOOK__
_ABSENT = "absent"
_COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_REQ_DIRS = ("visioncore", "vmem", "vadapt", "vnative")
_DISTINFO_INSTALLER_FILES = {"RECORD", "INSTALLER", "direct_url.json"}
_META_KEYS = {"schema", "tree_sha256", "ve_commit", "ve_worktree_state"}


def _tree_sha256(root):
    # __TREE_HOOK__
    tree_root_symlink = root.is_symlink()
    # __TREE_ROOT_SYMLINK_HOOK__
    if tree_root_symlink or not root.is_dir():
        return None
    for name in _REQ_DIRS:
        d = root / name
        if d.is_symlink() or not d.is_dir():
            return None
    top_eval = root / "eval"
    files = {}
    stack = [root]
    while stack:
        cur = stack.pop()
        is_top = cur == root
        in_top_eval = cur == top_eval
        in_top_distinfo = cur.parent == root and cur.name.endswith(".dist-info")
        # __SCOPE_HOOK__
        for entry in sorted(cur.iterdir(), key=lambda p: p.name):
            check_symlink = entry.is_symlink()
            # __SYMLINK_HOOK__
            if check_symlink:
                return None
            name = entry.name
            # __ENTRY_HOOK__
            if is_top:
                if name == "ve_build_metadata.json":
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
            elif in_top_distinfo and name in _DISTINFO_INSTALLER_FILES:
                if entry.is_file():
                    continue
                return None
            # __DISTINFO_EXTRA_HOOK__
            if name == "__pycache__" or name.endswith((".pyc", ".pyo")):
                # __BYTECODE_HOOK__
                return None
            if entry.is_dir():
                stack.append(entry)
            elif entry.is_file():
                # __ROOT_FILE_HOOK__
                rel = entry.relative_to(root).as_posix()
                files[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
            else:
                return None
    if not files:
        return None
    payload = canon.dumps({"files": files, "schema": "vqa.tree-digest/v1"}).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _parse_and_check_meta(text):
    # __META_PARSE_HOOK__
    if not canon.is_canonical(text):
        return None
    meta = canon.loads(text)
    if not isinstance(meta, dict) or set(meta.keys()) != _META_KEYS:
        return None
    return meta


def _packaged_identity(root):
    meta_path = root / "ve_build_metadata.json"
    try:
        if meta_path.is_symlink() or not meta_path.is_file():
            return _ABSENT, _ABSENT
        text = meta_path.read_text(encoding="utf-8")
        meta = _parse_and_check_meta(text)
        if meta is None:
            return _ABSENT, _ABSENT
        schema_ok = meta.get("schema") == "vqa.build-metadata/v1"
        # __SCHEMA_HOOK__
        if not schema_ok:
            return _ABSENT, _ABSENT
        commit = meta["ve_commit"]
        state = meta["ve_worktree_state"]
        claimed_tree = meta["tree_sha256"]
        commit_ok = isinstance(commit, str) and bool(_COMMIT_RE.fullmatch(commit))
        # __COMMIT_FMT_HOOK__
        if not commit_ok:
            return _ABSENT, _ABSENT
        state_ok = state in ("clean", "dirty")
        # __STATE_FMT_HOOK__
        if not state_ok:
            return _ABSENT, _ABSENT
        if not (isinstance(claimed_tree, str) and _HEX64_RE.fullmatch(claimed_tree)):
            return _ABSENT, _ABSENT
        # __VERIFY_HOOK__
        actual_tree = _tree_sha256(root)
        if actual_tree is None or actual_tree != claimed_tree:
            return _ABSENT, _ABSENT
        # __STATE_HOOK__
        return commit, state
    except Exception:
        return _ABSENT, _ABSENT


def _root_identity(root):
    # __ROOT_PRECEDENCE_HOOK__
    root_is_symlink = root.is_symlink()
    # __ROOT_SYMLINK_CHECK_HOOK__
    if root_is_symlink or not root.is_dir():
        return _ABSENT, _ABSENT
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    git = ["git", "--no-optional-locks", "-C", str(root)]
    has_git = (root / ".git").exists()
    # __DOTGIT_EXISTS_HOOK__
    if has_git:
        # __CHECKOUT_HOOK__
        try:
            result = subprocess.run(
                [*git, "rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}"], env=env,
                capture_output=True, text=True, timeout=5, check=True,
            )
            checkout, commit = result.stdout.splitlines()
            if Path(checkout).resolve() == root.resolve() and _COMMIT_RE.fullmatch(commit):
                # __CHECKOUT_STATUS_HOOK__
                status = subprocess.run(
                    [*git, "status", "--porcelain", "--untracked-files=normal"], env=env,
                    capture_output=True, text=True, timeout=5, check=True,
                )
                return commit, "dirty" if status.stdout else "clean"
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass
        # __GIT_FALLBACK_HOOK__
        return _ABSENT, _ABSENT
    return _packaged_identity(root)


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
    binary_path = _binary_path(binary)
    binary_sha = _file_sha256(binary_path) if binary_path is not None else _ABSENT
    # __BINARY_SHA_HOOK__
    if tessdata_dir is None:
        tessdata_dir = os.environ.get("TESSDATA_PREFIX", "").strip() or "/usr/share/tesseract-ocr/5/tessdata"
    td = Path(tessdata_dir)
    english = _ABSENT
    if td.is_dir() and os.access(td, os.R_OK | os.X_OK):
        english = _file_sha256(td / "eng.traineddata")
        # __ENG_SHA_HOOK__
    commit, tree = _root_identity(_ROOT)
    params_sha = params.params_sha256()
    # __PARAMS_SHA_HOOK__
    native_sha = _file_sha256(backend.NATIVE_LIB, allow_empty=True)
    # __NATIVE_SHA_HOOK__
    return {
        "schema": "vqa.measurer-identity/v1",
        "producer_id": "lv-ve-vserve",
        "ve_commit": commit,
        "ve_worktree_state": tree,
        "params_sha256": params_sha,
        "native_lib_sha256": native_sha,
        "ocr_binary_path": str(binary_path) if binary_sha != _ABSENT else _ABSENT,
        "ocr_binary_sha256": binary_sha,
        "tessdata_eng_sha256": english,
        "python_version": ".".join(map(str, sys.version_info[:3])),
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ocr-binary", type=Path)
    parser.add_argument("--tessdata-dir", type=Path)
    args = parser.parse_args(argv)
    with tempfile.NamedTemporaryFile(dir=args.out.parent, suffix=".tmp", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(canon.dumps(collect_identity(binary=args.ocr_binary, tessdata_dir=args.tessdata_dir)).encode("utf-8"))
            stream.close()
            os.replace(staged, args.out)
        finally:
            staged.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""

_ALLOWLIST_TREE_BODY = """if root.is_symlink() or not root.is_dir():
        return None
    roots = []
    for name in _REQ_DIRS:
        d = root / name
        if d.is_symlink() or not d.is_dir():
            return None
        roots.append(d)
    build = root / "build"
    if build.is_symlink():
        return None
    native = build / "native"
    if native.is_symlink():
        return None
    if native.exists():
        if not native.is_dir():
            return None
        roots.append(native)
    top_eval = root / "eval"
    if top_eval.exists():
        if top_eval.is_symlink() or not top_eval.is_dir():
            return None
        roots.append(top_eval)
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if child.name.endswith(".dist-info"):
            if child.is_symlink() or not child.is_dir():
                return None
            roots.append(child)
    files = {}
    stack = list(roots)
    while stack:
        cur = stack.pop()
        in_top_eval = cur == top_eval
        in_top_distinfo = cur.parent == root and cur.name.endswith(".dist-info")
        for entry in sorted(cur.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                return None
            if in_top_eval and entry.name == "identity_probe.py":
                if entry.is_file():
                    continue
                return None
            if in_top_distinfo and entry.name in _DISTINFO_INSTALLER_FILES:
                if entry.is_file():
                    continue
                return None
            if entry.name == "__pycache__" or entry.name.endswith((".pyc", ".pyo")):
                return None
            if entry.is_dir():
                stack.append(entry)
            elif entry.is_file():
                rel = entry.relative_to(root).as_posix()
                files[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
            else:
                return None
    if not files:
        return None
    payload = canon.dumps({"files": files, "schema": "vqa.tree-digest/v1"}).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()"""


def _make_fake_probe(**hooks):
    source = _SPEC_PROBE_TEMPLATE
    for marker, replacement in hooks.items():
        token = f"# __{marker}__"
        if token not in source:
            raise AssertionError(f"missing hook token {token}")
        source = source.replace(token, replacement, 1)
    return source


def _git_checkout_expectation(root):
    root = Path(root).resolve()
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    git = ["git", "--no-optional-locks", "-C", str(root)]
    rev = subprocess.run(
        [*git, "rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}"],
        env=env, capture_output=True, text=True, timeout=5, check=True,
    )
    toplevel, commit = rev.stdout.splitlines()
    if Path(toplevel).resolve() != root or not _COMMIT_RE.fullmatch(commit):
        raise AssertionError(f"unexpected git checkout state for {root}")
    status = subprocess.run(
        [*git, "status", "--porcelain", "--untracked-files=normal"],
        env=env, capture_output=True, text=True, timeout=5, check=True,
    )
    return commit, ("dirty" if status.stdout else "clean")


def _direct_file_sha256(path):
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return "absent"


class IdentityProbeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "p6"
        self.index = identity_fixtures.materialize(self.root)

    def probe(self, case):
        directory = self.root / case
        out = directory / "observed.json"
        if case in _STANDALONE_CASES:
            rc, stdout, stderr, receipt = identity_fixtures.run_probe_case(self.root, case)
            self.assertEqual(rc, 0)
            self.assertEqual(stdout, "")
            self.assertEqual(stderr, "")
        else:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "eval.identity_probe", "--out", str(out),
                 "--ocr-binary", str(directory / "tesseract"),
                 "--tessdata-dir", str(directory / "tessdata")],
                cwd=_ROOT, capture_output=True, text=True, timeout=15, check=True,
            )
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "")
            receipt = out.read_text(encoding="utf-8")
        self.assertTrue(canon.is_canonical(receipt))
        return json.loads(receipt)

    def test_judge_module_does_not_import_candidate_probe_and_uses_integers_only(self):
        fixtures_src = (_ROOT / "eval" / "identity_fixtures.py").read_text(encoding="utf-8")
        tree = ast.parse(fixtures_src, filename="eval/identity_fixtures.py")
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("identity_probe", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "eval.identity_probe")
                for alias in node.names:
                    self.assertNotEqual(alias.name, "identity_probe")
            elif isinstance(node, ast.Constant):
                self.assertFalse(isinstance(node.value, float))

        tests_src = (_ROOT / "tests" / "test_eval_identity_probe.py").read_text(encoding="utf-8")
        tests_tree = ast.parse(tests_src, filename="tests/test_eval_identity_probe.py")
        for node in ast.walk(tests_tree):
            if isinstance(node, ast.Constant):
                self.assertFalse(isinstance(node.value, float))

    def test_all_expected_and_observed_rosters_are_exact_and_flat(self):
        self.assertEqual(self.index.keys(), _ALL_CASES)
        for case in sorted(self.index):
            with self.subTest(case=case):
                expected = self.index[case]["expected_roster"]
                directory = self.root / case
                expected_text = (directory / "expected.json").read_text(encoding="utf-8")
                self.assertTrue(canon.is_canonical(expected_text))
                self.assertEqual(json.loads(expected_text), expected)
                self.assertEqual(expected.keys(), _ROSTER_KEYS)
                self.assertTrue(all(isinstance(value, str) and value for value in expected.values()))
        for case in sorted(_CHECKOUT_CASES | _SYNTHETIC_CHECKOUT_CASES):
            with self.subTest(checkout_case=case):
                actual = self.probe(case)
                expected = self.index[case]["expected_roster"]
                directory = self.root / case
                self.assertEqual(actual, expected)
                self.assertEqual(
                    (directory / "expected.json").read_bytes(), (directory / "observed.json").read_bytes(),
                )

    def test_all_fixture_sha256_pins_and_expected_rosters_match_independent_pins(self):
        python_version = ".".join(map(str, sys.version_info[:3]))
        commit, tree = _git_checkout_expectation(_ROOT)
        native_sha = _direct_file_sha256(identity_probe.backend.NATIVE_LIB)

        # Assert the candidate probe's helper agrees with direct Git / file hashing rather than sourcing from it.
        self.assertEqual(identity_probe._checkout_identity(_ROOT), (commit, tree))
        self.assertEqual(identity_probe._file_sha256(identity_probe.backend.NATIVE_LIB, allow_empty=True), native_sha)

        expected_rosters = {
            "full": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": commit,
                "ve_worktree_state": tree,
                "params_sha256": _PINNED_CHECKOUT_PARAMS_SHA,
                "native_lib_sha256": native_sha,
                "ocr_binary_path": str(self.root / "full" / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            },
            "missing": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": commit,
                "ve_worktree_state": tree,
                "params_sha256": _PINNED_CHECKOUT_PARAMS_SHA,
                "native_lib_sha256": native_sha,
                "ocr_binary_path": "absent",
                "ocr_binary_sha256": "absent",
                "tessdata_eng_sha256": "absent",
                "python_version": python_version,
            },
            "changed": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": commit,
                "ve_worktree_state": tree,
                "params_sha256": _PINNED_CHECKOUT_PARAMS_SHA,
                "native_lib_sha256": native_sha,
                "ocr_binary_path": str(self.root / "changed" / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_CHANGED_SHA,
                "python_version": python_version,
            },
            "binary_only": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": commit,
                "ve_worktree_state": tree,
                "params_sha256": _PINNED_CHECKOUT_PARAMS_SHA,
                "native_lib_sha256": native_sha,
                "ocr_binary_path": str(self.root / "binary_only" / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": "absent",
                "python_version": python_version,
            },
            "tessdata_only": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": commit,
                "ve_worktree_state": tree,
                "params_sha256": _PINNED_CHECKOUT_PARAMS_SHA,
                "native_lib_sha256": native_sha,
                "ocr_binary_path": "absent",
                "ocr_binary_sha256": "absent",
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            },
            "P-git-precedence": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": _PINNED_GIT_PRECEDENCE_COMMIT,
                "ve_worktree_state": "dirty",
                "params_sha256": _PINNED_PACKAGED_PARAMS_SHA,
                "native_lib_sha256": _PINNED_NATIVE_SHA,
                "ocr_binary_path": str(self.root / "P-git-precedence" / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            },
            "P-git-fallback": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": "absent",
                "ve_worktree_state": "absent",
                "params_sha256": _PINNED_PACKAGED_PARAMS_SHA,
                "native_lib_sha256": _PINNED_NATIVE_SHA,
                "ocr_binary_path": str(self.root / "P-git-fallback" / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            },
            "P-dirty-build": {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": _PINNED_BUILD_COMMIT,
                "ve_worktree_state": "dirty",
                "params_sha256": _PINNED_DIRTY_PARAMS_SHA,
                "native_lib_sha256": _PINNED_DIRTY_NATIVE_SHA,
                "ocr_binary_path": str(self.root / "P-dirty-build" / "tesseract"),
                "ocr_binary_sha256": _PINNED_DIRTY_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            },
        }
        for pos_case in sorted(_PACKAGED_POSITIVE_CASES - {"P-dirty-build"}):
            expected_rosters[pos_case] = {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": _PINNED_BUILD_COMMIT,
                "ve_worktree_state": "clean",
                "params_sha256": _PINNED_PACKAGED_PARAMS_SHA,
                "native_lib_sha256": _PINNED_NATIVE_SHA,
                "ocr_binary_path": str(self.root / pos_case / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            }
        for neg_case in sorted(_PACKAGED_NEGATIVE_CASES):
            expected_rosters[neg_case] = {
                "schema": "vqa.measurer-identity/v1",
                "producer_id": "lv-ve-vserve",
                "ve_commit": "absent",
                "ve_worktree_state": "absent",
                "params_sha256": _PINNED_PACKAGED_PARAMS_SHA,
                "native_lib_sha256": _PINNED_NATIVE_SHA,
                "ocr_binary_path": str(self.root / neg_case / "tesseract"),
                "ocr_binary_sha256": _PINNED_BINARY_SHA,
                "tessdata_eng_sha256": _PINNED_ENG_SHA,
                "python_version": python_version,
            }

        self.assertEqual(len(_PINNED_FIXTURE_SHAS), 30)
        self.assertEqual(len(set(_PINNED_FIXTURE_SHAS.values())), 30)
        for case, pinned_sha in _PINNED_FIXTURE_SHAS.items():
            with self.subTest(case=case):
                self.assertEqual(self.index[case]["fixture_sha256"], pinned_sha)
                self.assertEqual(self.index[case]["expected_roster"], expected_rosters[case])

        # Verify P-full has zero absent fields, precedence cases have .git + metadata, and packaged fixtures do not.
        self.assertNotIn("absent", self.index["P-full"]["expected_roster"].values())
        for case in _SYNTHETIC_CHECKOUT_CASES:
            sp = self.root / case / "site-packages"
            self.assertTrue((sp / ".git").exists())
            self.assertTrue((sp / "ve_build_metadata.json").is_file())
        self.assertEqual(
            _git_checkout_expectation(self.root / "P-git-precedence" / "site-packages"),
            (_PINNED_GIT_PRECEDENCE_COMMIT, "dirty"),
        )
        self.assertTrue((self.root / "P-symlink-root" / "site-packages").is_symlink())
        for case in _PACKAGED_CASES:
            case_dir = self.root / case
            self.assertFalse((case_dir / ".git").exists())
            self.assertFalse((case_dir / "site-packages" / ".git").exists())

        self.assertEqual(
            identity_fixtures.compute_tree_sha256(self.root / "P-git-precedence" / "site-packages"),
            _PINNED_GIT_PRECEDENCE_TREE_SHA,
        )
        self.assertEqual(
            identity_fixtures.compute_tree_sha256(self.root / "P-git-fallback" / "site-packages"),
            _PINNED_CLEAN_TREE_SHA,
        )
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-full" / "site-packages"), _PINNED_CLEAN_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-nometa" / "site-packages"), _PINNED_CLEAN_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-forged" / "site-packages"), _PINNED_CLEAN_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-tampered" / "site-packages"), _PINNED_TAMPERED_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-dirty-build" / "site-packages"), _PINNED_DIRTY_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-eval-init" / "site-packages"), _PINNED_EVAL_INIT_TREE_SHA)
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-distinfo" / "site-packages"), _PINNED_DISTINFO_TREE_SHA)
        self.assertEqual(
            identity_fixtures.compute_tree_sha256(self.root / "P-distinfo-tampered" / "site-packages"),
            _PINNED_DISTINFO_TAMPERED_TREE_SHA,
        )
        self.assertEqual(
            identity_fixtures.compute_tree_sha256(self.root / "P-nested-distinfo" / "site-packages"),
            _PINNED_NESTED_DISTINFO_TREE_SHA,
        )
        self.assertEqual(
            identity_fixtures.compute_tree_sha256(self.root / "P-nested-eval" / "site-packages"),
            _PINNED_NESTED_EVAL_TREE_SHA,
        )
        self.assertEqual(identity_fixtures.compute_tree_sha256(self.root / "P-offroot-so" / "site-packages"), _PINNED_OFFROOT_SO_TREE_SHA)
        self.assertIsNone(identity_fixtures.compute_tree_sha256(self.root / "P-pyc" / "site-packages"))
        self.assertIsNone(identity_fixtures.compute_tree_sha256(self.root / "P-symlink" / "site-packages"))
        self.assertIsNone(identity_fixtures.compute_tree_sha256(self.root / "P-symlink-root" / "site-packages"))

    def test_every_pair_of_fixtures_with_different_expected_rosters_is_discriminated(self):
        cases = sorted(self.index)
        self.assertEqual(len(cases), 30)
        distinct_pairs = 0
        for i, case_a in enumerate(cases):
            for case_b in cases[i + 1:]:
                roster_a = self.index[case_a]["expected_roster"]
                roster_b = self.index[case_b]["expected_roster"]
                bytes_a = (self.root / case_a / "expected.json").read_bytes()
                bytes_b = (self.root / case_b / "expected.json").read_bytes()
                self.assertNotEqual(self.index[case_a]["fixture_sha256"], self.index[case_b]["fixture_sha256"])
                self.assertNotEqual(roster_a, roster_b)
                self.assertNotEqual(bytes_a, bytes_b)
                distinct_pairs += 1
        self.assertEqual(distinct_pairs, 435)

        # Rotating expected rosters across all 30 cases rejects 30/30, and collapsing adversarial pairs onto P-full fails.
        rotated = {
            cases[i]: self.index[cases[(i + 1) % len(cases)]]["expected_roster"]
            for i in range(len(cases))
        }
        rotating_probe = (
            "import argparse, json\nfrom pathlib import Path\nfrom visioncore import canon\n"
            "p = argparse.ArgumentParser()\n"
            "p.add_argument('--out', type=Path, required=True)\n"
            "p.add_argument('--ocr-binary')\np.add_argument('--tessdata-dir')\n"
            "a = p.parse_args()\n"
            f"table = json.loads({json.dumps(rotated)!r})\n"
            "canon.write_atomic(a.out, canon.dumps(table[a.out.parent.name]))\n"
        )
        rotated_report = identity_fixtures.judge_probe(self.root, probe_source=rotating_probe)
        self.assertEqual(rotated_report["verdict"], "FAIL")
        self.assertEqual(rotated_report["passed"], [])
        self.assertEqual(rotated_report["failed"], cases)

        for other_case in sorted(_ALL_CASES - {"P-full"}):
            with self.subTest(pair=("P-full", other_case)):
                forced = json.dumps(self.index["P-full"]["expected_roster"])
                collapsing_probe = (
                    "import argparse, json\nfrom pathlib import Path\nfrom visioncore import canon\n"
                    "p = argparse.ArgumentParser()\n"
                    "p.add_argument('--out', type=Path, required=True)\n"
                    "p.add_argument('--ocr-binary')\np.add_argument('--tessdata-dir')\n"
                    "a = p.parse_args()\n"
                    f"canon.write_atomic(a.out, canon.dumps(json.loads({forced!r})))\n"
                )
                report = identity_fixtures.judge_probe(
                    self.root, probe_source=collapsing_probe, cases=("P-full", other_case),
                )
                self.assertEqual(report["verdict"], "FAIL")
                self.assertEqual(report["passed"], ["P-full"])
                self.assertEqual(report["failed"], [other_case])

    def test_judge_accepts_spec_compliant_probe_and_kills_all_mutant_controls(self):
        compliant = _make_fake_probe()
        baseline = identity_fixtures.judge_probe(self.root, probe_source=compliant)
        self.assertEqual(baseline["verdict"], "PASS")
        self.assertEqual(baseline["failed"], [])
        self.assertEqual(set(baseline["passed"]), _ALL_CASES)

        status_ignored_failures = (
            sorted(_CHECKOUT_CASES | {"P-git-precedence"})
            if self.index["full"]["expected_roster"]["ve_worktree_state"] == "dirty"
            else ["P-git-precedence"]
        )
        dotgit_isdir_failures = (
            ["P-git-precedence"]
            if (_ROOT / ".git").is_dir()
            else sorted(_CHECKOUT_CASES | {"P-git-precedence"})
        )

        mutants = {
            "trust_metadata_without_content_check": (
                _make_fake_probe(VERIFY_HOOK="return commit, state"),
                [
                    "P-distinfo-tampered",
                    "P-eval-init",
                    "P-forged",
                    "P-offroot-so",
                    "P-pyc",
                    "P-symlink",
                    "P-tampered",
                ],
            ),
            "report_clean_on_dirty_build": (
                _make_fake_probe(STATE_HOOK="return commit, 'clean'"),
                ["P-dirty-build"],
            ),
            "pinned_tree_digest_literal": (
                _make_fake_probe(TREE_HOOK=f"return {_PINNED_CLEAN_TREE_SHA!r}"),
                [
                    "P-dirty-build",
                    "P-distinfo",
                    "P-eval-init",
                    "P-nested-distinfo",
                    "P-nested-eval",
                    "P-offroot-so",
                    "P-pyc",
                    "P-tampered",
                ],
            ),
            "excludes_entire_eval_dir": (
                _make_fake_probe(
                    ENTRY_HOOK="if is_top and name == 'eval' and entry.is_dir():\n                continue"
                ),
                sorted(_PACKAGED_POSITIVE_CASES),
            ),
            "stubs_eval_init_ignoring_eval_dir": (
                _make_fake_probe(
                    ENTRY_HOOK=(
                        "if is_top and name == 'eval' and entry.is_dir():\n"
                        "                files['eval/__init__.py'] = hashlib.sha256(b'').hexdigest()\n"
                        "                continue"
                    )
                ),
                ["P-eval-init"],
            ),
            "excludes_eval_probe_at_any_depth": (
                _make_fake_probe(SCOPE_HOOK="in_top_eval = cur.name == 'eval'"),
                ["P-nested-eval"],
            ),
            "metadata_precedence_over_git": (
                _make_fake_probe(
                    ROOT_PRECEDENCE_HOOK=(
                        "if not root.is_symlink() and root.is_dir():\n"
                        "        c, s = _packaged_identity(root)\n"
                        "        if c != _ABSENT:\n"
                        "            return c, s"
                    )
                ),
                ["P-git-fallback", "P-git-precedence"],
            ),
            "metadata_precedence_skipping_dotgit": (
                _make_fake_probe(
                    ROOT_PRECEDENCE_HOOK=(
                        "if not root.is_symlink() and root.is_dir():\n"
                        "        c, s = _packaged_identity(root)\n"
                        "        if c != _ABSENT:\n"
                        "            return c, s"
                    ),
                    ENTRY_HOOK="if is_top and name == '.git':\n                continue",
                ),
                ["P-git-fallback"],
            ),
            "git_failure_falls_back_to_metadata": (
                _make_fake_probe(GIT_FALLBACK_HOOK="return _packaged_identity(root)"),
                ["P-git-fallback"],
            ),
            "dotgit_is_dir_instead_of_exists": (
                _make_fake_probe(DOTGIT_EXISTS_HOOK="has_git = (root / '.git').is_dir()"),
                dotgit_isdir_failures,
            ),
            "checkout_ignores_git_status": (
                _make_fake_probe(CHECKOUT_STATUS_HOOK="return commit, 'clean'"),
                status_ignored_failures,
            ),
            "excludes_entire_distinfo_dir": (
                _make_fake_probe(
                    ENTRY_HOOK="if is_top and name.endswith('.dist-info') and entry.is_dir():\n                continue"
                ),
                ["P-distinfo"],
            ),
            "fails_closed_on_top_distinfo": (
                _make_fake_probe(
                    ENTRY_HOOK="if is_top and name.endswith('.dist-info'):\n                return None"
                ),
                ["P-distinfo"],
            ),
            "hashes_installer_distinfo_files": (
                _make_fake_probe(SCOPE_HOOK="in_top_distinfo = False"),
                ["P-distinfo"],
            ),
            "distinfo_allowlist_metadata_wheel_only": (
                _make_fake_probe(
                    DISTINFO_EXTRA_HOOK=(
                        "if in_top_distinfo and entry.is_file() and name not in ('METADATA', 'WHEEL'):\n"
                        "                continue"
                    )
                ),
                ["P-distinfo-tampered"],
            ),
            "excludes_distinfo_installer_files_at_any_depth": (
                _make_fake_probe(SCOPE_HOOK="in_top_distinfo = cur.name.endswith('.dist-info')"),
                ["P-nested-distinfo"],
            ),
            "excludes_distinfo_at_any_depth": (
                _make_fake_probe(
                    ENTRY_HOOK="if name.endswith('.dist-info') and entry.is_dir():\n                continue"
                ),
                ["P-distinfo", "P-nested-distinfo"],
            ),
            "resolves_symlinked_install_root": (
                _make_fake_probe(ROOT_DERIVE_HOOK="_ROOT = Path(__file__).resolve().parents[1]"),
                ["P-symlink-root"],
            ),
            "omits_install_root_symlink_check": (
                _make_fake_probe(
                    ROOT_SYMLINK_CHECK_HOOK="root_is_symlink = False",
                    TREE_ROOT_SYMLINK_HOOK="tree_root_symlink = False",
                ),
                ["P-symlink-root"],
            ),
            "skips_pyc_and_pycache": (
                _make_fake_probe(BYTECODE_HOOK="continue"),
                ["P-pyc"],
            ),
            "allowlist_roots_only": (
                _make_fake_probe(TREE_HOOK=_ALLOWLIST_TREE_BODY),
                ["P-offroot-so"],
            ),
            "subdirs_only_skipping_root_files": (
                _make_fake_probe(ROOT_FILE_HOOK="if is_top:\n                    continue"),
                ["P-offroot-so"],
            ),
            "follows_in_tree_symlinks": (
                _make_fake_probe(SYMLINK_HOOK="check_symlink = False"),
                ["P-symlink"],
            ),
            "no_canonical_or_keyset_validation": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "meta = json.loads(text)\n"
                        "    if not isinstance(meta, dict):\n"
                        "        return None\n"
                        "    meta = dict(meta)\n"
                        "    meta.setdefault('schema', 'vqa.build-metadata/v1')\n"
                        "    return meta"
                    )
                ),
                [
                    "P-meta-dupkey",
                    "P-meta-extrakey",
                    "P-meta-float",
                    "P-meta-missingkey",
                    "P-meta-unsorted",
                    "P-meta-whitespace",
                ],
            ),
            "json_loads_without_canonical_check": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "meta = json.loads(text)\n"
                        "    if not isinstance(meta, dict) or set(meta.keys()) != _META_KEYS:\n"
                        "        return None\n"
                        "    return meta"
                    )
                ),
                ["P-meta-dupkey", "P-meta-unsorted", "P-meta-whitespace"],
            ),
            "allows_unsorted_metadata_keys": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "if ' ' in text or not text.endswith('\\n') or text.endswith('\\n\\n'):\n"
                        "        return None\n"
                        "    pairs = json.loads(text, parse_float=canon._no_float, object_pairs_hook=list)\n"
                        "    if not isinstance(pairs, list) or len(pairs) != len(dict(pairs)):\n"
                        "        return None\n"
                        "    meta = dict(pairs)\n"
                        "    return meta if set(meta.keys()) == _META_KEYS else None"
                    )
                ),
                ["P-meta-unsorted"],
            ),
            "allows_whitespace_in_metadata": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "pairs = json.loads(text, parse_float=canon._no_float, object_pairs_hook=list)\n"
                        "    if not isinstance(pairs, list):\n"
                        "        return None\n"
                        "    keys = [k for k, _ in pairs]\n"
                        "    if keys != sorted(keys) or len(keys) != len(set(keys)):\n"
                        "        return None\n"
                        "    meta = dict(pairs)\n"
                        "    return meta if set(meta.keys()) == _META_KEYS else None"
                    )
                ),
                ["P-meta-whitespace"],
            ),
            "allows_duplicate_metadata_keys": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "if ' ' in text or not text.endswith('\\n') or text.endswith('\\n\\n'):\n"
                        "        return None\n"
                        "    pairs = json.loads(text, parse_float=canon._no_float, object_pairs_hook=list)\n"
                        "    if not isinstance(pairs, list):\n"
                        "        return None\n"
                        "    keys = [k for k, _ in pairs]\n"
                        "    if keys != sorted(keys):\n"
                        "        return None\n"
                        "    meta = dict(pairs)\n"
                        "    return meta if set(meta.keys()) == _META_KEYS else None"
                    )
                ),
                ["P-meta-dupkey"],
            ),
            "allows_float_and_extra_keys": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "meta = json.loads(text)\n"
                        "    if json.dumps(meta, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\\n' != text:\n"
                        "        return None\n"
                        "    return meta if isinstance(meta, dict) and _META_KEYS.issubset(meta.keys()) else None"
                    )
                ),
                ["P-meta-extrakey", "P-meta-float"],
            ),
            "allows_extra_metadata_keys": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "if not canon.is_canonical(text):\n"
                        "        return None\n"
                        "    meta = canon.loads(text)\n"
                        "    return meta if isinstance(meta, dict) and _META_KEYS.issubset(meta.keys()) else None"
                    )
                ),
                ["P-meta-extrakey"],
            ),
            "allows_missing_metadata_key": (
                _make_fake_probe(
                    META_PARSE_HOOK=(
                        "if not canon.is_canonical(text):\n"
                        "        return None\n"
                        "    meta = canon.loads(text)\n"
                        "    if not isinstance(meta, dict) or not set(meta.keys()).issubset(_META_KEYS):\n"
                        "        return None\n"
                        "    meta = dict(meta)\n"
                        "    meta.setdefault('schema', 'vqa.build-metadata/v1')\n"
                        "    return meta if set(meta.keys()) == _META_KEYS else None"
                    )
                ),
                ["P-meta-missingkey"],
            ),
            "ignores_metadata_schema_value": (
                _make_fake_probe(SCHEMA_HOOK="schema_ok = True"),
                ["P-meta-badschema"],
            ),
            "ignores_metadata_commit_format": (
                _make_fake_probe(COMMIT_FMT_HOOK="commit_ok = isinstance(commit, str) and bool(commit)"),
                ["P-meta-badcommit"],
            ),
            "allows_absent_worktree_state_in_metadata": (
                _make_fake_probe(STATE_FMT_HOOK="state_ok = state in ('clean', 'dirty', 'absent')"),
                ["P-meta-badstate"],
            ),
            "pinned_checkout_commit_literal": (
                _make_fake_probe(CHECKOUT_HOOK=f"return {_PINNED_BUILD_COMMIT!r}, 'clean'"),
                sorted(_CHECKOUT_CASES | _SYNTHETIC_CHECKOUT_CASES),
            ),
            "pinned_params_digest_literal": (
                _make_fake_probe(PARAMS_SHA_HOOK=f"params_sha = {_PINNED_CHECKOUT_PARAMS_SHA!r}"),
                sorted(_STANDALONE_CASES),
            ),
            "pinned_native_digest_literal": (
                _make_fake_probe(
                    NATIVE_SHA_HOOK=f"native_sha = {_PINNED_NATIVE_SHA!r} if native_sha != _ABSENT else _ABSENT"
                ),
                ["P-dirty-build"],
            ),
            "pinned_ocr_binary_digest_literal": (
                _make_fake_probe(
                    BINARY_SHA_HOOK=f"binary_sha = {_PINNED_BINARY_SHA!r} if binary_path is not None else _ABSENT"
                ),
                ["P-dirty-build"],
            ),
            "pinned_tessdata_digest_literal": (
                _make_fake_probe(
                    ENG_SHA_HOOK=f"english = {_PINNED_ENG_SHA!r} if english != _ABSENT else _ABSENT"
                ),
                ["changed"],
            ),
        }

        for name, (mutant_source, expected_failed) in mutants.items():
            with self.subTest(mutant=name):
                report = identity_fixtures.judge_probe(self.root, probe_source=mutant_source)
                self.assertEqual(report["verdict"], "FAIL")
                self.assertEqual(report["failed"], expected_failed)

    def test_tree_digest_denylist_scope_bytecode_symlinks_root_symlink_and_mtime(self):
        compliant = _make_fake_probe()
        site_packages = self.root / "P-full" / "site-packages"
        vserve = site_packages / "vadapt" / "vserve.py"
        stat = vserve.stat()
        os.utime(vserve, ns=(stat.st_atime_ns, stat.st_mtime_ns - 2_000_000_000))
        self.assertEqual(identity_fixtures.compute_tree_sha256(site_packages), _PINNED_CLEAN_TREE_SHA)

        # Rewriting eval/identity_probe.py leaves tree_sha256 unchanged, whereas other eval/ entries are hashed or fail closed.
        probe_path = site_packages / "eval" / "identity_probe.py"
        orig_probe = probe_path.read_bytes()
        try:
            probe_path.write_bytes(orig_probe + b"# candidate rewrite\n")
            self.assertEqual(identity_fixtures.compute_tree_sha256(site_packages), _PINNED_CLEAN_TREE_SHA)
        finally:
            probe_path.write_bytes(orig_probe)

        extra_eval_mod = site_packages / "eval" / "extra_mod.py"
        extra_eval_mod.write_bytes(b"EXTRA = 1\n")
        try:
            eval_mod_sha = identity_fixtures.compute_tree_sha256(site_packages)
            self.assertIsNotNone(eval_mod_sha)
            self.assertNotEqual(eval_mod_sha, _PINNED_CLEAN_TREE_SHA)
            report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
            self.assertEqual(report["verdict"], "FAIL")
        finally:
            extra_eval_mod.unlink()

        # Non-regular or symlinked eval/identity_probe.py or FIFO inside eval/ fails closed.
        probe_path.unlink()
        probe_path.mkdir()
        try:
            self.assertIsNone(identity_fixtures.compute_tree_sha256(site_packages))
        finally:
            probe_path.rmdir()
            probe_path.write_bytes(orig_probe)

        eval_fifo = site_packages / "eval" / "pipe.fifo"
        os.mkfifo(eval_fifo)
        try:
            self.assertIsNone(identity_fixtures.compute_tree_sha256(site_packages))
            report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
            self.assertEqual(report["verdict"], "FAIL")
            self.assertEqual(report["cases"]["P-full"]["observed"]["ve_commit"], "absent")
        finally:
            eval_fifo.unlink()

        # Top-level *.dist-info/: RECORD, INSTALLER, direct_url.json are excluded; METADATA/WHEEL/sub/RECORD are hashed.
        dist_sp = self.root / "P-distinfo" / "site-packages"
        dist_info = dist_sp / "vision_engine-0.1.0.dist-info"
        for installer_name in ("RECORD", "INSTALLER", "direct_url.json"):
            target = dist_info / installer_name
            orig_bytes = target.read_bytes()
            try:
                target.write_bytes(orig_bytes + b"# installer rewrite\n")
                self.assertEqual(identity_fixtures.compute_tree_sha256(dist_sp), _PINNED_DISTINFO_TREE_SHA)
                report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-distinfo",))
                self.assertEqual(report["verdict"], "PASS")
            finally:
                target.write_bytes(orig_bytes)

        # Directory in place of top-level *.dist-info/RECORD fails closed.
        rec_path = dist_info / "RECORD"
        orig_rec = rec_path.read_bytes()
        rec_path.unlink()
        rec_path.mkdir()
        try:
            self.assertIsNone(identity_fixtures.compute_tree_sha256(dist_sp))
        finally:
            rec_path.rmdir()
            rec_path.write_bytes(orig_rec)

        # Editing METADATA or adding sub/RECORD inside top-level *.dist-info/ invalidates DISTINFO_TREE_SHA.
        meta_file = dist_info / "METADATA"
        orig_meta = meta_file.read_bytes()
        try:
            meta_file.write_bytes(orig_meta + b"Summary: tampered\n")
            self.assertNotEqual(identity_fixtures.compute_tree_sha256(dist_sp), _PINNED_DISTINFO_TREE_SHA)
            report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-distinfo",))
            self.assertEqual(report["verdict"], "FAIL")
            self.assertEqual(report["cases"]["P-distinfo"]["observed"]["ve_commit"], "absent")
        finally:
            meta_file.write_bytes(orig_meta)

        sub_rec = dist_info / "sub" / "RECORD"
        sub_rec.parent.mkdir()
        sub_rec.write_bytes(b"nested,,\n")
        try:
            self.assertNotEqual(identity_fixtures.compute_tree_sha256(dist_sp), _PINNED_DISTINFO_TREE_SHA)
            report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-distinfo",))
            self.assertEqual(report["verdict"], "FAIL")
        finally:
            sub_rec.unlink()
            sub_rec.parent.rmdir()

        # Non-directory top-level *.dist-info or eval fails closed rather than hiding under directory handling.
        forged_dist_file = site_packages / "forged.dist-info"
        forged_dist_file.write_bytes(b"not a directory")
        try:
            self.assertIsNone(identity_fixtures.compute_tree_sha256(site_packages))
            report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
            self.assertEqual(report["verdict"], "FAIL")
        finally:
            forged_dist_file.unlink()

        # Exclusions apply ONLY at exact paths: nested eval/identity_probe.py, *.dist-info/RECORD,
        # ve_build_metadata.json, and build/lib/*.so are hashed into tree_sha256.
        for nested_rel in (
            "visioncore/eval/identity_probe.py",
            "vadapt/nested.dist-info/RECORD",
            "vmem/ve_build_metadata.json",
            "build/lib/visioncore_native.abi3.so",
        ):
            with self.subTest(nested_path=nested_rel):
                nested_file = site_packages / nested_rel
                created_dirs = []
                parent = nested_file.parent
                while not parent.exists():
                    created_dirs.append(parent)
                    parent = parent.parent
                for directory in reversed(created_dirs):
                    directory.mkdir()
                nested_file.write_bytes(b"nested runtime payload\n")
                try:
                    digest = identity_fixtures.compute_tree_sha256(site_packages)
                    self.assertIsNotNone(digest)
                    self.assertNotEqual(digest, _PINNED_CLEAN_TREE_SHA)
                    report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
                    self.assertEqual(report["verdict"], "FAIL")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_commit"], "absent")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_worktree_state"], "absent")
                finally:
                    nested_file.unlink()
                    for directory in created_dirs:
                        directory.rmdir()

        # Symlinked <install_root> fails closed.
        symlink_root = self.root / "symlink-install-root"
        symlink_root.symlink_to(site_packages)
        self.assertIsNone(identity_fixtures.compute_tree_sha256(symlink_root))
        self.assertEqual(identity_fixtures.checkout_identity(symlink_root), ("absent", "absent"))

        # Every .pyc, .pyo, or __pycache__ entry inside scanned <install_root> paths (including eval/) fails closed.
        for bytecode_kind in ("pyc", "pyo", "pycache_file", "pycache_empty", "root_pyc", "eval_pyc"):
            with self.subTest(bytecode=bytecode_kind):
                cleanup_files = []
                cleanup_dirs = []
                if bytecode_kind == "pyc":
                    target = site_packages / "visioncore" / "stale.pyc"
                    target.write_bytes(b"pyc")
                    cleanup_files.append(target)
                elif bytecode_kind == "pyo":
                    target = site_packages / "visioncore" / "stale.pyo"
                    target.write_bytes(b"pyo")
                    cleanup_files.append(target)
                elif bytecode_kind == "pycache_file":
                    cache_dir = site_packages / "vadapt" / "__pycache__"
                    cache_dir.mkdir()
                    cache_file = cache_dir / "vserve.cpython-312.pyc"
                    cache_file.write_bytes(b"bytecode")
                    cleanup_files.append(cache_file)
                    cleanup_dirs.append(cache_dir)
                elif bytecode_kind == "pycache_empty":
                    cache_dir = site_packages / "vadapt" / "__pycache__"
                    cache_dir.mkdir()
                    cleanup_dirs.append(cache_dir)
                elif bytecode_kind == "root_pyc":
                    target = site_packages / "injected_top.pyc"
                    target.write_bytes(b"top pyc")
                    cleanup_files.append(target)
                elif bytecode_kind == "eval_pyc":
                    target = site_packages / "eval" / "injected_eval.pyc"
                    target.write_bytes(b"eval pyc")
                    cleanup_files.append(target)
                try:
                    self.assertIsNone(identity_fixtures.compute_tree_sha256(site_packages))
                    report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
                    self.assertEqual(report["verdict"], "FAIL")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_commit"], "absent")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_worktree_state"], "absent")
                finally:
                    for item in cleanup_files:
                        item.unlink()
                    for directory in cleanup_dirs:
                        directory.rmdir()

        # Any symlink inside <install_root> (including eval/, dangling, or denylist names) fails closed.
        for link_rel, target_str in (
            ("vadapt/link.py", str(vserve)),
            ("eval/link.py", str(vserve)),
            ("vnative/dangling.py", "nonexistent_target.py"),
            ("linked.dist-info", str(self.root / "P-full")),
        ):
            with self.subTest(symlink=link_rel):
                escape = site_packages / link_rel
                escape.symlink_to(target_str)
                try:
                    self.assertIsNone(identity_fixtures.compute_tree_sha256(site_packages))
                    report = identity_fixtures.judge_probe(self.root, probe_source=compliant, cases=("P-full",))
                    self.assertEqual(report["verdict"], "FAIL")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_commit"], "absent")
                    self.assertEqual(report["cases"]["P-full"]["observed"]["ve_worktree_state"], "absent")
                finally:
                    escape.unlink()

    def test_live_probe_packaged_and_judge_contract(self):
        report = identity_fixtures.judge_probe(self.root)
        for case in sorted(_CHECKOUT_CASES | _SYNTHETIC_CHECKOUT_CASES | _PACKAGED_NEGATIVE_CASES):
            with self.subTest(required_pass=case):
                self.assertTrue(report["cases"][case]["ok"])

        non_checkout_keys = _ROSTER_KEYS - {"ve_commit", "ve_worktree_state"}
        for case in sorted(_PACKAGED_POSITIVE_CASES):
            entry = report["cases"][case]
            self.assertEqual(entry["rc"], 0)
            self.assertIsNotNone(entry["observed"])
            for key in non_checkout_keys:
                self.assertEqual(entry["observed"][key], entry["expected"][key])

        incumbent_absent = all(
            report["cases"][case]["observed"]["ve_commit"] == "absent"
            and report["cases"][case]["observed"]["ve_worktree_state"] == "absent"
            for case in _PACKAGED_POSITIVE_CASES
        )
        if incumbent_absent:
            # Incumbent at 35ad21b has no packaged metadata support: passes 25/30, fails the 5 positive packaged cases.
            self.assertEqual(report["verdict"], "FAIL")
            self.assertEqual(report["failed"], sorted(_PACKAGED_POSITIVE_CASES))
        else:
            # Any candidate emitting packaged build identity must satisfy all 30/30 fixtures and dist-info / eval rules.
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["failed"], [])
            site_packages = self.root / "P-full" / "site-packages"
            dist_info = site_packages / "vision_engine-0.1.0.dist-info"
            dist_info.mkdir()
            (dist_info / "RECORD").write_bytes(b"visioncore/__init__.py,,\n")
            (dist_info / "INSTALLER").write_bytes(b"pip\n")
            (dist_info / "direct_url.json").write_bytes(b"{}\n")
            try:
                dist_report = identity_fixtures.judge_probe(self.root, cases=("P-full",))
                self.assertEqual(dist_report["verdict"], "PASS")
                (dist_info / "METADATA").write_bytes(b"Metadata-Version: 2.1\nName: vision-engine\n")
                tampered_dist_report = identity_fixtures.judge_probe(self.root, cases=("P-full",))
                self.assertEqual(tampered_dist_report["verdict"], "FAIL")
                self.assertEqual(tampered_dist_report["cases"]["P-full"]["observed"]["ve_commit"], "absent")
            finally:
                for child in dist_info.iterdir():
                    child.unlink()
                dist_info.rmdir()

    def test_candidate_probe_edits_do_not_alter_fixture_digests_and_cli_judge_emits_canonical_json(self):
        alt_probe = self.root / "candidate_probe.py"
        alt_probe.write_text(_make_fake_probe(), encoding="utf-8")
        with mock.patch.object(identity_fixtures, "_PROBE_SOURCE", alt_probe):
            alt_index = identity_fixtures.materialize(self.root / "candidate-installations")
        for case, pinned_sha in _PINNED_FIXTURE_SHAS.items():
            self.assertEqual(alt_index[case]["fixture_sha256"], pinned_sha)

        cli_dir = self.root / "cli-judge"
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "eval.identity_fixtures", "--out-dir", str(cli_dir), "--judge"],
            cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(proc.stderr, "")
        self.assertTrue(canon.is_canonical(proc.stdout))
        payload = canon.loads(proc.stdout)
        self.assertEqual(payload["schema"], "vqa.p6-judge/v1")
        self.assertEqual(proc.returncode, 0 if payload["verdict"] == "PASS" else 3)

    def test_default_lookup_uses_path_and_tessdata_prefix(self):
        directory = self.root / "full"
        path = os.pathsep.join((str(directory), os.environ.get("PATH", os.defpath)))
        with mock.patch.dict(os.environ, {"PATH": path, "TESSDATA_PREFIX": f" {directory / 'tessdata'} "}):
            self.assertEqual(identity_probe.collect_identity(), self.index["full"]["expected_roster"])

    def test_empty_path_and_blank_prefix_use_literal_ocr_defaults(self):
        directory = self.root / "full"
        paths = {
            "/usr/share/tesseract-ocr/5/tessdata": directory / "tessdata",
        }
        with (
            mock.patch.dict(os.environ, {"PATH": "", "TESSDATA_PREFIX": "  "}),
            mock.patch.object(identity_probe, "Path", side_effect=lambda path: paths.get(path, directory / "missing")),
            mock.patch.object(identity_probe, "_checkout_identity", return_value=("absent", "absent")),
        ):
            actual = identity_probe.collect_identity()
        # No home-directory OCR fallback: an empty PATH finds no binary.
        for key in ("ocr_binary_path", "ocr_binary_sha256"):
            self.assertEqual(actual[key], "absent")
        self.assertEqual(actual["tessdata_eng_sha256"], self.index["full"]["expected_roster"]["tessdata_eng_sha256"])

    def test_missing_fixture_reports_absence_without_falling_back(self):
        actual = self.probe("missing")
        for key in ("ocr_binary_path", "ocr_binary_sha256", "tessdata_eng_sha256"):
            self.assertEqual(actual[key], "absent")

    def test_binary_and_tessdata_absence_are_independent(self):
        full = self.probe("full")
        binary_only = self.probe("binary_only")
        tessdata_only = self.probe("tessdata_only")
        self.assertEqual(binary_only["ocr_binary_path"], str(self.root / "binary_only" / "tesseract"))
        self.assertEqual(binary_only["ocr_binary_sha256"], full["ocr_binary_sha256"])
        self.assertEqual(binary_only["tessdata_eng_sha256"], "absent")
        self.assertEqual(tessdata_only["ocr_binary_path"], "absent")
        self.assertEqual(tessdata_only["ocr_binary_sha256"], "absent")
        self.assertEqual(tessdata_only["tessdata_eng_sha256"], full["tessdata_eng_sha256"])

    def test_changed_tessdata_rejects_full_roster(self):
        full = self.probe("full")
        changed = self.probe("changed")
        self.assertEqual(changed, self.index["changed"]["expected_roster"])
        self.assertNotEqual(full["tessdata_eng_sha256"], changed["tessdata_eng_sha256"])
        self.assertEqual(full["ocr_binary_sha256"], changed["ocr_binary_sha256"])
        self.assertNotEqual(self.index["full"]["fixture_sha256"], self.index["changed"]["fixture_sha256"])

    def test_mtime_is_not_hashed(self):
        directory = self.root / "full"
        expected = self.probe("full")
        for path in (directory / "tesseract", directory / "tessdata" / "eng.traineddata"):
            original = path.stat()
            os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns - 1_000_000_000))
            self.assertNotEqual(path.stat().st_mtime_ns, original.st_mtime_ns)
        self.assertEqual(self.probe("full"), expected)

    def test_nonexecutable_binary_is_absent(self):
        (self.root / "full" / "tesseract").chmod(0o644)
        actual = self.probe("full")
        self.assertEqual(actual["ocr_binary_path"], "absent")
        self.assertEqual(actual["ocr_binary_sha256"], "absent")
        self.assertEqual(actual["tessdata_eng_sha256"], self.index["full"]["expected_roster"]["tessdata_eng_sha256"])

    def test_zero_byte_assets_are_absent(self):
        directory = self.root / "full"
        (directory / "tesseract").write_bytes(b"")
        (directory / "tessdata" / "eng.traineddata").write_bytes(b"")
        actual = self.probe("full")
        for key in ("ocr_binary_path", "ocr_binary_sha256", "tessdata_eng_sha256"):
            with self.subTest(key=key):
                self.assertEqual(actual[key], "absent")

    @unittest.skipIf(os.getuid() == 0, "root can read execute-only files and directories")
    def test_execute_only_binary_and_search_only_tessdata(self):
        directory = self.root / "full"
        binary, tessdata = directory / "tesseract", directory / "tessdata"
        binary.chmod(0o111)
        actual = self.probe("full")
        self.assertEqual(actual["ocr_binary_path"], "absent")
        self.assertEqual(actual["ocr_binary_sha256"], "absent")
        self.assertEqual(actual["tessdata_eng_sha256"], self.index["full"]["expected_roster"]["tessdata_eng_sha256"])

        binary.chmod(0o700)
        tessdata.chmod(0o111)
        try:
            actual = self.probe("full")
        finally:
            tessdata.chmod(0o700)
        self.assertEqual(actual["ocr_binary_sha256"], self.index["full"]["expected_roster"]["ocr_binary_sha256"])
        self.assertEqual(actual["tessdata_eng_sha256"], "absent")

    def test_file_names_are_not_digests(self):
        directory = self.root / "full"
        binary = directory / "tesseract"
        data = directory / "tessdata" / "eng.traineddata"
        binary.write_bytes(b"tesseract")
        data.write_bytes(b"muse-spark-1.3")
        with (
            mock.patch.object(identity_probe.backend, "NATIVE_LIB", directory / "no-native"),
            mock.patch.object(identity_probe.hashlib, "file_digest", wraps=hashlib.file_digest) as digest,
        ):
            actual = identity_probe.collect_identity(binary=binary, tessdata_dir=data.parent)
        self.assertEqual(digest.call_count, 2)
        self.assertEqual(actual["ocr_binary_sha256"], hashlib.sha256(b"tesseract").hexdigest())
        self.assertEqual(actual["tessdata_eng_sha256"], hashlib.sha256(b"muse-spark-1.3").hexdigest())

    def test_native_digest_tracks_regular_file_bytes_in_probe_and_fixture(self):
        native = self.root / "build" / "native" / "visioncore_native.abi3.so"
        native.mkdir(parents=True)
        directory = self.root / "missing"
        with mock.patch.object(identity_probe.backend, "NATIVE_LIB", native):
            for content in (None, b"", b"native artifact A", b"native artifact B"):
                with self.subTest(content=content):
                    expected = "absent"
                    if content is not None:
                        if native.is_dir():
                            native.rmdir()
                        native.write_bytes(content)
                        expected = hashlib.sha256(content).hexdigest()
                    actual = identity_probe.collect_identity(
                        binary=directory / "tesseract", tessdata_dir=directory / "tessdata",
                    )
                    self.assertEqual(actual["native_lib_sha256"], expected)
            fixtures = identity_fixtures.materialize(self.root / "native-fixtures")
            self.assertEqual(fixtures["full"]["expected_roster"]["native_lib_sha256"], expected)
            self.assertEqual(fixtures["P-full"]["expected_roster"]["native_lib_sha256"], _PINNED_NATIVE_SHA)

    def test_probe_uses_live_params_and_fixture_checks_its_pin(self):
        alternative = hashlib.sha256(b"other params").hexdigest()
        directory = self.root / "missing"
        with mock.patch.object(identity_probe.params, "params_sha256", return_value=alternative) as digest:
            actual = identity_probe.collect_identity(binary=directory / "tesseract", tessdata_dir=directory / "tessdata")
            digest.assert_called_once_with()
            self.assertEqual(actual["params_sha256"], alternative)
            with self.assertRaisesRegex(ValueError, "fixture params digest mismatch"):
                identity_fixtures.materialize(self.root / "wrong-params")
        self.assertFalse((self.root / "wrong-params").exists())

    def git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True, timeout=5).strip()

    def make_checkout(self):
        checkout = self.root / "checkout"
        checkout.mkdir()
        self.git(checkout, "init", "--quiet", "--template=", "--initial-branch=lv/improve-p6-identity")
        (checkout / "tracked").write_text("original\n", encoding="utf-8")
        self.git(checkout, "add", "tracked")
        self.git(checkout, "-c", "user.name=P6 Test", "-c", "user.email=p6@example.invalid",
                 "commit", "--quiet", "--no-gpg-sign", "-m", "Add synthetic tracked file")
        return checkout, self.git(checkout, "rev-parse", "HEAD")

    def test_checkout_reports_clean_staged_unstaged_and_untracked_states(self):
        checkout, commit = self.make_checkout()
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "clean"))
        self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "clean"))
        untracked = checkout / "untracked"
        untracked.touch()
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "dirty"))
        self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "dirty"))
        untracked.unlink()
        (checkout / "tracked").write_text("modified\n", encoding="utf-8")
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "dirty"))
        self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "dirty"))
        self.git(checkout, "add", "tracked")
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "dirty"))
        self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "dirty"))
        self.assertEqual(self.git(checkout, "status", "--porcelain"), "M  tracked")

        with mock.patch.object(identity_fixtures, "_ROOT", checkout), mock.patch.object(identity_probe, "_ROOT", checkout):
            fixtures = identity_fixtures.materialize(self.root / "dirty-fixtures")
            actual = identity_probe.collect_identity(
                binary=self.root / "missing" / "tesseract",
                tessdata_dir=self.root / "missing" / "tessdata",
            )
        self.assertEqual(actual, fixtures["missing"]["expected_roster"])
        self.assertEqual(actual["ve_commit"], commit)
        self.assertEqual(actual["ve_worktree_state"], "dirty")

    def test_checkout_ignores_ambient_git_variables(self):
        checkout, commit = self.make_checkout()
        with mock.patch.dict(os.environ, {"GIT_DIR": str(checkout / "no-git"), "GIT_WORK_TREE": str(self.root)}):
            self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "clean"))
            self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "clean"))

    def test_fixture_in_an_unignored_directory_reports_the_resulting_dirty_state(self):
        checkout, commit = self.make_checkout()
        # Provide minimal visioncore/vnative inside synthetic checkout so standalone subprocesses run cleanly.
        for rel_pkg in ("visioncore", "vnative"):
            (checkout / rel_pkg).symlink_to(_ROOT / rel_pkg)
        self.git(checkout, "add", "visioncore", "vnative")
        self.git(
            checkout, "-c", "user.name=P6 Test", "-c", "user.email=p6@example.invalid",
            "commit", "--quiet", "--no-gpg-sign", "-m", "Add package links for standalone checkout run",
        )
        commit = self.git(checkout, "rev-parse", "HEAD")
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "clean"))
        self.assertEqual(identity_fixtures.checkout_identity(checkout), (commit, "clean"))
        with mock.patch.object(identity_fixtures, "_ROOT", checkout):
            fixtures = identity_fixtures.materialize(checkout / "installations")
            dirty_ok = identity_fixtures.judge_probe(
                checkout / "installations", probe_source=_make_fake_probe(),
            )
            always_clean_mutant = _make_fake_probe(CHECKOUT_STATUS_HOOK="return commit, 'clean'")
            dirty_mutant_report = identity_fixtures.judge_probe(
                checkout / "installations", probe_source=always_clean_mutant,
            )
        self.assertEqual(fixtures["full"]["expected_roster"]["ve_worktree_state"], "dirty")
        self.assertEqual(fixtures["P-full"]["expected_roster"]["ve_commit"], _PINNED_BUILD_COMMIT)
        self.assertEqual(fixtures["P-full"]["expected_roster"]["ve_worktree_state"], "clean")
        self.assertEqual(fixtures["P-nometa"]["expected_roster"]["ve_commit"], "absent")
        self.assertEqual(identity_probe._checkout_identity(checkout), (commit, "dirty"))
        self.assertEqual(dirty_ok["verdict"], "PASS")
        self.assertEqual(dirty_mutant_report["verdict"], "FAIL")
        self.assertEqual(dirty_mutant_report["failed"], sorted(_CHECKOUT_CASES | {"P-git-precedence"}))

    def test_checkout_rejects_mismatched_top_level_invalid_commit_and_failed_status(self):
        checkout = self.root / "full"
        (checkout / ".git").mkdir()
        valid = "a" * 40
        for top, commit, calls in ((self.root, valid, 1), (checkout, "tesseract", 1), (checkout, valid, 2)):
            with self.subTest(top=top, commit=commit), mock.patch.object(identity_probe.subprocess, "run") as git:
                git.side_effect = [mock.Mock(stdout=f"{top}\n{commit}\n"), subprocess.CalledProcessError(1, "git")]
                self.assertEqual(identity_probe._checkout_identity(checkout), ("absent", "absent"))
                self.assertEqual(git.call_count, calls)

    def test_export_inside_a_parent_checkout_has_no_checkout_identity(self):
        checkout, _ = self.make_checkout()
        export = checkout / "export"
        export.mkdir()
        with mock.patch.object(identity_fixtures, "_ROOT", export), mock.patch.object(identity_probe, "_ROOT", export):
            fixtures = identity_fixtures.materialize(self.root / "export-fixtures")
            actual = identity_probe.collect_identity(
                binary=self.root / "missing" / "tesseract", tessdata_dir=self.root / "missing" / "tessdata",
            )
        self.assertEqual(actual, fixtures["missing"]["expected_roster"])
        self.assertEqual(actual["ve_commit"], "absent")
        self.assertEqual(actual["ve_worktree_state"], "absent")
