"""Run the G09 regression against the pinned, published release archive."""

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import textwrap
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/shipped_inventory.py"
CANDIDATE = "4ebcabab490c345a1ad725fc34ce86164c4635a9"
ARCHIVE_SHA256 = "f7a37a4edd2e547728c40174eabea05e8c7e8cd1380d2e78a2b41d0177c61c70"
PREFIX = "ViewPoint-v0.3.4-rc.1"
NOTICE = PREFIX + "/components/OpenSuperficies/THIRD_PARTY_NOTICES.md"
EXCEPTION_FILE = PREFIX + "/components/blender-visual-qa/bpy_side/canon.py"
PROMPT_LOG = PREFIX + "/prompts.jsonl"
ALLOWLIST = PREFIX + "/docs/PUBLIC_PRIVACY_ALLOWLIST.md"
WORKFLOW = ROOT / ".github/workflows/secrets.yml"
RELEASE_RECEIPT = Path(__file__).with_name("shipped_inventory_release.json")
ARCHIVE = None
GITLEAKS = None


def sha256(path):
    with path.open("rb") as archive:
        return hashlib.file_digest(archive, "sha256").hexdigest()


def mutate(path, *, omit=None, add=None, replace=None):
    with (tarfile.open(ARCHIVE, "r|gz") as original,
          gzip.open(path, "wb", compresslevel=1) as compressed):
        root = original.next()
        with tarfile.open(fileobj=compressed, mode="w|", pax_headers=original.pax_headers) as copy:
            copy.addfile(root)
            for member in original:
                if replace is not None and member.name == replace[0]:
                    member.size = len(replace[1])
                    copy.addfile(member, io.BytesIO(replace[1]))
                elif member.name not in (root.name, omit):
                    copy.addfile(member, original.extractfile(member) if member.isfile() else None)
            if add is not None:
                name, data = add
                member = tarfile.TarInfo(name)
                member.size = len(data)
                copy.addfile(member, io.BytesIO(data))


class ShippedInventory(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="g09-")
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def verify(self, archive, digest=None, *, policy=None, receipt=None):
        command = [
            sys.executable, "-I", str(TOOL), str(archive),
            "--gitleaks", str(GITLEAKS),
            "--cache-dir", str(self.work / "cache"),
        ]
        if receipt is None:
            command.extend(("--candidate", CANDIDATE, "--sha256", digest))
        else:
            command.extend(("--release-receipt", str(receipt)))
        if policy is not None:
            command.extend(("--policy", str(policy)))
        return subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                              check=False, timeout=540)

    def expect_rejection(self, result, reason):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertEqual(result.stdout, "")
        refusal = json.loads(result.stderr)
        self.assertEqual(refusal["reason"], reason)
        self.assertIn("retry_after", refusal)
        self.assertTrue(refusal["next_command"])

    def test_published_archive_reuses_clean_inventory_by_digest(self):
        first = self.verify(ARCHIVE, receipt=RELEASE_RECEIPT)
        self.assertEqual(first.returncode, 0, first.stderr)
        inventory = json.loads(first.stdout)
        receipt = json.loads(RELEASE_RECEIPT.read_text())
        self.assertEqual(inventory["cache"], "miss")
        self.assertEqual(inventory["candidate"], receipt["head"])
        self.assertEqual(inventory["tree"], receipt["tree"])
        self.assertEqual(inventory["archive_sha256"], ARCHIVE_SHA256)
        self.assertEqual(inventory["release"], receipt["release"])
        self.assertEqual(inventory["tag_object"], receipt["tag_object"])
        relocated = self.work / "relocated.tar.gz"
        shutil.copyfile(ARCHIVE, relocated)
        second = self.verify(relocated, receipt=RELEASE_RECEIPT)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout), dict(json.loads(first.stdout), cache="hit"))
        with relocated.open("ab") as output:
            output.write(b"changed")
        self.expect_rejection(self.verify(relocated, receipt=RELEASE_RECEIPT),
                              "ARCHIVE_DIGEST_MISMATCH")
        self.expect_rejection(self.verify(self.work / "missing.tar.gz", receipt=RELEASE_RECEIPT),
                              "INVENTORY_INPUT_INVALID")

    def test_release_receipt_requires_the_signed_tag_and_tree(self):
        receipt = json.loads(RELEASE_RECEIPT.read_text())
        altered = self.work / "altered-release.json"
        for field, value, reason in (
            ("tag_object", CANDIDATE, "RELEASE_TAG_OBJECT_MISMATCH"),
            ("tree", CANDIDATE, "RELEASE_TREE_MISMATCH"),
        ):
            with self.subTest(field=field):
                altered.write_text(json.dumps(dict(receipt, **{field: value})))
                result = self.verify(ARCHIVE, receipt=altered)
                self.expect_rejection(result, reason)

    def test_oversized_allowlist_refused_before_blob_validation(self):
        archive = self.work / "oversized-allowlist.tar.gz"
        mutate(archive, replace=(ALLOWLIST, b"x" * (64 * 1024 + 1)))
        self.expect_rejection(self.verify(archive, sha256(archive)),
                              "PRIVACY_ALLOWLIST_TOO_LARGE")

    def test_ci_source_archive_step_blocks_rejected_archive(self):
        workflow = WORKFLOW.read_text()
        step_label = "      - name: Verify source release archive (G09)\n"
        self.assertIn(step_label, workflow, "Secrets CI has no G09 source archive gate")
        step = workflow.split(step_label, 1)[1].split("      - name:", 1)[0]
        self.assertNotIn("continue-on-error", step)
        command = textwrap.dedent(step.split("        run: |\n", 1)[1]).strip()
        archive = self.work / "ViewPoint-source.tar.gz"
        env = dict(os.environ, RUNNER_TEMP=str(self.work), GITHUB_SHA=CANDIDATE)
        (self.work / "gitleaks").symlink_to(GITLEAKS)
        mutate(archive, omit=NOTICE)
        result = subprocess.run(["bash", "-c", command], cwd=ROOT, env=env, text=True,
                                capture_output=True, check=False, timeout=540)
        self.expect_rejection(result, "NOTICE_MISSING")

    def test_missing_notice_on_archive(self):
        archive = self.work / "missing-notice.tar.gz"
        mutate(archive, omit=NOTICE)
        self.expect_rejection(self.verify(archive, sha256(archive)), "NOTICE_MISSING")

    def test_swapped_exception_digest_on_published_archive(self):
        policy = json.loads((ROOT / "tools/shipped_inventory_policy.json").read_text())
        exceptions = policy["privacy_exceptions"]
        first = "PATH:" + EXCEPTION_FILE.removeprefix(PREFIX + "/") + ":26"
        second = "PRIVATE:components/vp-direct/native/capture/build.rs:1"
        self.assertNotEqual(exceptions[first], exceptions[second])
        exceptions[first], exceptions[second] = exceptions[second], exceptions[first]
        altered = self.work / "swapped-policy.json"
        altered.write_text(json.dumps(policy))
        self.expect_rejection(self.verify(ARCHIVE, ARCHIVE_SHA256, policy=altered),
                              "EXCEPTION_DIGEST_MISMATCH")

    def test_unexpected_prompt_persisted_in_archive(self):
        archive = self.work / "persisted-prompt.tar.gz"
        mutate(archive, add=(PROMPT_LOG, b'{"role":"user","content":"Synthetic G09 control"}\n'))
        result = self.verify(archive, sha256(archive))
        self.expect_rejection(result, "PERSISTED_PROMPT")
        self.assertNotIn(PROMPT_LOG.rsplit("/", 1)[-1], result.stderr)
        self.assertEqual(json.loads(result.stderr)["path_sha256"],
                         hashlib.sha256(b"prompts.jsonl").hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--gitleaks", required=True, type=Path)
    parser.add_argument("tests", nargs="*", help="optional unittest names")
    args = parser.parse_args()
    ARCHIVE = args.archive.resolve()
    GITLEAKS = args.gitleaks.resolve()
    if sha256(ARCHIVE) != ARCHIVE_SHA256:
        parser.error("archive bytes differ from the published release receipt")
    unittest.main(argv=[sys.argv[0], *args.tests], verbosity=2)
