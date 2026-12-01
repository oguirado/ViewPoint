# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture readback after a publication with unknown durability."""

import errno
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory.re_factory import kernel
from factory.re_factory.kernel import KernelError, canonical_s, publication, publish
from test_records import result


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        kernel_root = Path(__file__).resolve().parents[1]
        fixture = self.enterContext(tempfile.TemporaryDirectory(dir=kernel_root))
        self.output = Path(fixture) / "bundle"
        self.artifacts = {"artifact.json": b"{\"x\":7}\n", "aux": b"\x00\xff", "empty": b""}
        self.receipt = result()

    def fail_after_rename(self, after_rename=None):
        sync = publication._sync_dir

        def fail_parent(path):
            if path == self.output.parent:
                self.assertTrue(self.output.is_dir())
                if after_rename is not None:
                    after_rename()
                raise OSError(errno.EIO, "injected parent sync failure")
            sync(path)

        with mock.patch.object(publication, "_sync_dir", side_effect=fail_parent):
            with self.assertRaises(KernelError) as caught:
                publish(self.output, self.artifacts, self.receipt)
        self.assertEqual(caught.exception.code, "publication_durability_unknown")
        return caught.exception

    def snapshot(self):
        members = {
            path.name: (path.lstat().st_ino,
                        path.readlink() if path.is_symlink() else path.read_bytes())
            for path in self.output.iterdir()
        }
        return self.output.stat().st_ino, members

    def assert_refusal(self, failure, code="publication_reconciliation_mismatch", **kwargs):
        expected = {"artifacts": self.artifacts, "receipt": self.receipt, "origin": "fixture"}
        before = self.snapshot()
        with mock.patch.object(os, "fsync") as sync:
            with self.assertRaises(KernelError) as caught:
                kernel.reconcile_fixture_publication(failure, **(expected | kwargs))
            self.assertEqual(caught.exception.code, code)
            sync.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_reopens_same_bundle_and_syncs_parent_without_republishing(self):
        sync = os.fsync

        def check_parent(fd):
            self.assertTrue(os.path.samestat(os.fstat(fd), self.output.parent.stat()))
            sync(fd)

        with mock.patch.object(publication, "_rename_directory", wraps=publication._rename_directory) as rename:
            failure = self.fail_after_rename()
            before = self.snapshot()
            with mock.patch.object(os, "fsync", side_effect=check_parent) as retry:
                recovered = kernel.reconcile_fixture_publication(
                    failure, self.artifacts, self.receipt, origin="fixture")
            retry.assert_called_once()
            with self.assertRaises(KernelError) as conflict:
                publish(self.output, self.artifacts, self.receipt)
            self.assertEqual((conflict.exception.code, conflict.exception.rc), ("publication_conflict", 5))
            rename.assert_called_once()

        self.assertEqual(recovered, self.output)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])
        expected = {**self.artifacts, "receipt.json": canonical_s(self.receipt)}
        self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, expected)

    def test_refuses_missing_receipt(self):
        failure = self.fail_after_rename()
        (self.output / "receipt.json").unlink()
        self.assert_refusal(failure)

    def test_refuses_extra_artifact(self):
        extra = self.output / "extra"
        failure = self.fail_after_rename(lambda: extra.write_bytes(b"unexpected"))
        self.assert_refusal(failure)

    def test_refuses_missing_artifact(self):
        failure = self.fail_after_rename()
        (self.output / "aux").unlink()
        self.assert_refusal(failure)

    def test_refuses_changed_bytes_under_the_same_name(self):
        failure = self.fail_after_rename()
        (self.output / "aux").write_bytes(b"\x00\xfe")
        self.assert_refusal(failure)

    def test_refuses_equivalent_but_noncanonical_receipt_bytes(self):
        failure = self.fail_after_rename()
        reordered = (json.dumps(self.receipt, separators=(",", ":")) + "\n").encode()
        canonical = canonical_s(self.receipt)
        self.assertNotEqual(reordered, canonical)
        self.assertEqual(len(reordered), len(canonical))
        (self.output / "receipt.json").write_bytes(reordered)
        self.assert_refusal(failure)

    def test_refuses_duplicate_keys_in_reopened_receipt(self):
        failure = self.fail_after_rename()
        duplicate = b'{"rc":0,' + canonical_s(self.receipt)[1:]
        (self.output / "receipt.json").write_bytes(duplicate)
        self.assert_refusal(failure)

    def test_refuses_receiptless_ok_as_expected_result(self):
        failure = self.fail_after_rename()
        self.assert_refusal(failure, "ok_without_receipt", receipt={**self.receipt, "receipts": []})

    def test_refuses_substituted_directory_even_with_identical_bytes(self):
        failure = self.fail_after_rename()
        original = self.output.rename(self.output.with_name("original"))
        shutil.copytree(original, self.output)
        self.assert_refusal(failure)
        self.assertEqual((original / "receipt.json").read_bytes(), canonical_s(self.receipt))

    def test_refuses_artifact_symlink_even_with_identical_bytes(self):
        failure = self.fail_after_rename()
        artifact = self.output / "aux"
        original = artifact.rename(self.output.with_name("original-aux"))
        artifact.symlink_to(original)
        self.assert_refusal(failure)

    def test_refuses_expected_inputs_changed_to_match_disk(self):
        failure = self.fail_after_rename()
        (self.output / "aux").write_bytes(b"\x00\xfe")
        self.assert_refusal(failure, artifacts={**self.artifacts, "aux": b"\x00\xfe"})

    def test_failed_resync_keeps_durability_unknown(self):
        failure = self.fail_after_rename()
        before = self.snapshot()
        with mock.patch.object(os, "fsync", side_effect=OSError(errno.EIO, "retry failed")) as retry:
            with self.assertRaises(KernelError) as caught:
                kernel.reconcile_fixture_publication(failure, self.artifacts, self.receipt, origin="fixture")
            self.assertEqual(caught.exception.code, "publication_durability_unknown")
            retry.assert_called_once()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(kernel.reconcile_fixture_publication(
            caught.exception, self.artifacts, self.receipt, origin="fixture"), self.output)
        self.assertEqual(self.snapshot(), before)

    def test_refuses_live_or_undeclared_origin_before_readback(self):
        failure = self.fail_after_rename()
        for origin in ("live", None):
            with self.subTest(origin=origin), mock.patch.object(os, "open") as open_path:
                with self.assertRaises(KernelError) as caught:
                    kernel.reconcile_fixture_publication(failure, self.artifacts, self.receipt, origin=origin)
                self.assertEqual((caught.exception.code, caught.exception.rc), ("LIVE_EXECUTION_PARKED", 3))
                open_path.assert_not_called()

    def test_refuses_unbound_error_even_if_bundle_matches(self):
        self.fail_after_rename()
        failure = KernelError("publication_durability_unknown", str(self.output))
        self.assert_refusal(failure, "publication_reconciliation_unbound")
