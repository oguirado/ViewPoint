"""Regression tests for the P6 wheel and receipt review findings."""
import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from eval import identity_probe
from tools import build_wheel
from visioncore import canon


ROOT = Path(__file__).resolve().parents[1]


class BuildReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.checkout = self.scratch / "checkout"
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--no-tags", ROOT, self.checkout],
            check=True, capture_output=True,
        )

    def test_wheel_archive_is_independent_of_umask(self):
        digests = []
        for mask in (0o002, 0o022, 0o077):
            with self.subTest(umask=oct(mask)):
                previous = os.umask(mask)
                try:
                    wheel, digest = build_wheel.build(out=self.scratch / oct(mask), root=self.checkout)
                finally:
                    os.umask(previous)
                digests.append(digest)
                self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(), digest)
                with zipfile.ZipFile(wheel) as archive:
                    self.assertEqual(
                        archive.getinfo("ve_build_metadata.json").external_attr >> 16,
                        stat.S_IFREG | 0o644,
                    )
        self.assertEqual(len(set(digests)), 1, digests)

    def test_build_uses_digest_from_selected_checkout(self):
        unrelated = self.scratch / "unrelated"
        package = unrelated / "eval"
        package.mkdir(parents=True)
        (package / "__init__.py").touch()
        (package / "identity_probe.py").write_text('raise RuntimeError("wrong checkout")\n')
        with mock.patch.object(build_wheel, "ROOT", unrelated):
            wheel, _ = build_wheel.build(root=self.checkout, out=self.scratch / "wheels")
        with zipfile.ZipFile(wheel) as archive:
            stamp = canon.loads(archive.read("ve_build_metadata.json").decode("utf-8"))
        self.assertEqual(stamp["ve_worktree_state"], "clean")

    def test_build_refuses_a_directory_below_checkout_root(self):
        out = self.scratch / "wheels"
        nested = self.checkout / "tools"
        for with_git_marker in (False, True):
            with self.subTest(with_git_marker=with_git_marker):
                if with_git_marker:
                    (nested / ".git").mkdir()
                with self.assertRaisesRegex(ValueError, "Git checkout root"):
                    build_wheel.build(root=nested, out=out)
                self.assertFalse(out.exists())

    def test_untracked_dirt_is_stamped_and_installed_probe_writes_receipt(self):
        untracked = self.checkout / "untracked.txt"
        untracked.write_bytes(b"untracked dirt\n")
        commit = subprocess.check_output(["git", "-C", self.checkout, "rev-parse", "HEAD"], text=True).strip()
        wheel, _ = build_wheel.build(root=self.checkout, out=self.scratch / "wheels")
        prefix = self.scratch / "install"
        subprocess.run(
            [sys.executable, "-B", "-m", "pip", "--isolated", "install", "--ignore-installed",
             "--no-index", "--no-deps", "--no-compile", "--no-cache-dir", "--prefix", prefix, wheel],
            check=True, capture_output=True,
        )
        stamp, = prefix.rglob("ve_build_metadata.json")
        installed = stamp.parent
        self.assertFalse((installed / untracked.name).exists())
        self.assertEqual(identity_probe._installation_identity(installed), (commit, "dirty"))

        probe = [sys.executable, "-B", "-P", "-m", "eval.identity_probe"]
        env = dict(os.environ, PYTHONPATH=str(installed))
        default_roster = self.scratch / "default.json"
        roster = self.scratch / "roster.json"
        receipt = self.scratch / "receipt.json"
        for args in (["--out", default_roster], ["--out", roster, "--receipt", receipt]):
            result = subprocess.run([*probe, *args], cwd=self.scratch, env=env, check=True, capture_output=True)
            self.assertEqual((result.stdout, result.stderr), (b"", b""))

        roster_data = roster.read_bytes()
        self.assertEqual(roster_data, default_roster.read_bytes())
        installed_roster = canon.loads(roster_data.decode("utf-8"))
        self.assertEqual(installed_roster["ve_commit"], commit)
        self.assertEqual(installed_roster["ve_worktree_state"], "dirty")
        receipt_text = receipt.read_text(encoding="utf-8")
        self.assertTrue(canon.is_canonical(receipt_text))
        self.assertEqual(canon.loads(receipt_text), {
            "schema": "vqa.measurer-identity-receipt/v1",
            "probe_sha256": hashlib.sha256((installed / "eval" / "identity_probe.py").read_bytes()).hexdigest(),
            "roster_sha256": hashlib.sha256(roster_data).hexdigest(),
        })


class ProbeReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.roster = self.scratch / "roster.json"
        self.roster.write_bytes(b"original roster\n")

    def test_checkout_identity_refuses_a_symlink_to_checkout(self):
        alias = self.scratch / "alias"
        alias.symlink_to(ROOT, target_is_directory=True)
        self.assertEqual(identity_probe._checkout_identity(alias), ("absent", "absent"))

    def test_missing_receipt_parent_preserves_roster(self):
        receipt = self.scratch / "missing" / "receipt.json"
        self.assert_receipt_refused(receipt)
        self.assertEqual(list(self.scratch.iterdir()), [self.roster])

    def test_blocked_receipt_destination_preserves_roster(self):
        receipt = self.scratch / "receipt.json"
        receipt.mkdir()
        self.assert_receipt_refused(receipt)
        self.assertTrue(receipt.is_dir())
        self.assertCountEqual(self.scratch.iterdir(), [self.roster, receipt])

    def test_same_or_aliased_receipt_path_preserves_roster(self):
        alias = self.scratch / "alias.json"
        alias.symlink_to(self.roster)
        for receipt in (self.roster, alias):
            with self.subTest(receipt=receipt):
                self.assert_receipt_refused(receipt)
        self.assertTrue(alias.is_symlink())

    def assert_receipt_refused(self, receipt):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "eval.identity_probe", "--out", self.roster, "--receipt", receipt],
            cwd=ROOT, capture_output=True,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.roster.read_bytes(), b"original roster\n")
