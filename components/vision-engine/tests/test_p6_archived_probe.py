"""Wheel stamps use the archived probe across checkout changes and revisions."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools import build_wheel
from visioncore import canon


ROOT = Path(__file__).resolve().parents[1]
PROBE = "eval/identity_probe.py"
PRE_P6 = "547c69324298ccfd7395f3c03aec64d9dae0f9e5"


class ArchivedProbeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.checkout = self.scratch / "checkout"
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--no-tags", ROOT, self.checkout],
            check=True, capture_output=True,
        )
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.checkout, *args])

    def assert_installed_identity(self, wheel, state, archived_probe):
        prefix = self.scratch / "install"
        subprocess.run(
            [sys.executable, "-B", "-m", "pip", "--isolated", "install", "--ignore-installed",
             "--no-index", "--no-deps", "--no-compile", "--no-cache-dir", "--prefix", prefix, wheel],
            check=True, capture_output=True,
        )
        stamp, = prefix.rglob("ve_build_metadata.json")
        installed = stamp.parent
        self.assertEqual((installed / PROBE).read_bytes(), archived_probe)
        roster = self.scratch / "roster.json"
        receipt = self.scratch / "receipt.json"
        subprocess.run(
            [sys.executable, "-B", "-P", "-m", "eval.identity_probe",
             "--out", roster, "--receipt", receipt],
            cwd=self.scratch, env=dict(os.environ, PYTHONPATH=str(installed)),
            check=True, capture_output=True,
        )
        identity = canon.loads(roster.read_text(encoding="utf-8"))
        self.assertEqual((identity["ve_commit"], identity["ve_worktree_state"]), (self.commit, state))
        self.assertEqual(canon.loads(receipt.read_text(encoding="utf-8")), {
            "schema": "vqa.measurer-identity-receipt/v1",
            "probe_sha256": hashlib.sha256(archived_probe).hexdigest(),
            "roster_sha256": hashlib.sha256(roster.read_bytes()).hexdigest(),
        })

    def test_functional_change_to_live_probe_cannot_change_stamp_digest(self):
        archived_probe = self.git("show", f"{self.commit}:{PROBE}")
        # Exclude REQUESTED from the live probe's digest, changing its result.
        live_probe = archived_probe + b'\n_INSTALLER_FILES.add("REQUESTED")\n'
        (self.checkout / PROBE).write_bytes(live_probe)
        wheel, _ = build_wheel.build(root=self.checkout, out=self.scratch / "dirty")
        self.assert_installed_identity(wheel, "dirty", archived_probe)

    def test_stamp_capability_follows_the_archived_revision(self):
        with self.subTest(archived_revision="pre-P6", checkout="P6"):
            wheel, _ = build_wheel.build(PRE_P6, root=self.checkout, out=self.scratch / "older")
            with zipfile.ZipFile(wheel) as archive:
                self.assertEqual(archive.read(PROBE), self.git("show", f"{PRE_P6}:{PROBE}"))
                names = archive.namelist()
                self.assertNotIn("ve_build_metadata.json", names)
                self.assertFalse(any(name.endswith(".dist-info/REQUESTED") for name in names))

        with self.subTest(archived_revision="P6", checkout="pre-P6"):
            self.git("checkout", "--quiet", "--detach", PRE_P6)
            archived_probe = self.git("show", f"{self.commit}:{PROBE}")
            wheel, _ = build_wheel.build(self.commit, root=self.checkout, out=self.scratch / "newer")
            self.assert_installed_identity(wheel, "clean", archived_probe)
