"""Regression coverage for wheel stamping and the optional P6 receipt."""
import hashlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from eval import identity_probe
from tools import build_wheel
from visioncore import canon


ROOT = Path(__file__).resolve().parents[1]


class BuildMetadataTests(unittest.TestCase):
    def test_receipt_binds_probe_and_unchanged_roster_bytes(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)
            default_roster = path / "default.json"
            roster = path / "roster.json"
            receipt = path / "receipt.json"
            probe = [sys.executable, "-B", "-m", "eval.identity_probe"]
            for args in (["--out", default_roster], ["--out", roster, "--receipt", receipt]):
                result = subprocess.run([*probe, *args], cwd=ROOT, check=True, capture_output=True)
                self.assertEqual((result.stdout, result.stderr), (b"", b""))

            self.assertEqual(roster.read_bytes(), default_roster.read_bytes())
            text = receipt.read_bytes().decode("utf-8")
            self.assertTrue(canon.is_canonical(text))
            self.assertEqual(canon.loads(text), {
                "schema": "vqa.measurer-identity-receipt/v1",
                "probe_sha256": hashlib.sha256(Path(identity_probe.__file__).read_bytes()).hexdigest(),
                "roster_sha256": hashlib.sha256(roster.read_bytes()).hexdigest(),
            })

    def test_wheel_stamp_binds_archived_files_and_reports_checkout_dirt(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)
            checkout = path / "checkout"
            subprocess.run(
                ["git", "clone", "--quiet", "--shared", "--no-tags", str(ROOT), str(checkout)],
                check=True, capture_output=True,
            )
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
            probe = checkout / "eval" / "identity_probe.py"
            archived = probe.read_bytes()

            for state in ("clean", "dirty"):
                with self.subTest(state=state):
                    if state == "dirty":
                        probe.write_bytes(archived + b"\n# Uncommitted change\n")
                    wheel, digest = build_wheel.build(out=path / state, root=checkout)
                    self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(), digest)
                    with zipfile.ZipFile(wheel) as archive:
                        self.assertEqual(archive.read("eval/identity_probe.py"), archived)
                        self.assertIn("eval/__init__.py", archive.namelist())

                    prefix = path / f"installed-{state}"
                    subprocess.run(
                        [sys.executable, "-B", "-m", "pip", "--isolated", "install", "--ignore-installed",
                         "--no-index", "--no-deps", "--no-compile", "--no-cache-dir", "--prefix", prefix, wheel],
                        check=True, capture_output=True,
                    )
                    stamp, = prefix.rglob("ve_build_metadata.json")
                    installed = stamp.parent
                    text = stamp.read_bytes().decode("utf-8")
                    self.assertTrue(canon.is_canonical(text))
                    tree_digest = identity_probe.compute_tree_sha256(installed)
                    self.assertIsNotNone(tree_digest)
                    self.assertEqual(canon.loads(text), {
                        "schema": "vqa.build-metadata/v1",
                        "tree_sha256": tree_digest,
                        "ve_commit": commit,
                        "ve_worktree_state": state,
                    })
                    self.assertEqual(identity_probe._installation_identity(installed), (commit, state))

                    requested, = installed.glob("*.dist-info/REQUESTED")
                    self.assertEqual(requested.read_bytes(), b"")
                    requested.write_bytes(b"tampered")
                    self.assertEqual(identity_probe._installation_identity(installed), ("absent", "absent"))


if __name__ == "__main__":
    unittest.main()
