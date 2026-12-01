# SPDX-License-Identifier: AGPL-3.0-only
"""Required members of the frozen timeline must survive resealing."""
from pathlib import Path
import shutil
import tempfile
import unittest

from test_annotation_endpoints import CARRIER, NATIVE, pointer
from test_timeline_annotation import (ANNOTATION, BANK, SURFACE, Refused, canonical, digest, read_json, relink,
                                      reopen, reseat)

DUPLICATE = "duplicate_of"
FIRST_SOURCE = ("frames", 0, "source", DUPLICATE)
AFTER_SOURCE = ("frames", 2, "source", DUPLICATE)
AFTER_BOUNDARY = (*NATIVE, "after", DUPLICATE)


class RequiredMemberTests(unittest.TestCase):
    def assert_missing(self, first, *other_paths):
        """Delete members from a bank copy and check which coordinate refuses first."""
        annotation = read_json(ANNOTATION)
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=SURFACE))) / "bank"
        shutil.copytree(BANK, root)

        def remove_members(report):
            for path in (first, *other_paths):
                record = report
                for member in path[:-1]:
                    record = record[member]
                del record[path[-1]]
            for frame in report["frames"]:
                for element in frame["elements"]:
                    element["sha256"] = digest(canonical(element["record"]))
                frame["screen"]["element_sha256"] = [element["sha256"] for element in frame["elements"]]

        reseat(root, CARRIER, remove_members)
        relink(root)
        pins = {name: digest((root / name).read_bytes()) for name in annotation["sources"]}
        with self.assertRaises(Refused) as caught:
            reopen(root, annotation, pins)
        self.assertEqual(str(caught.exception), f"{pointer(CARRIER, first)}: required member absent")

    def test_screen_provenance_is_required(self):
        self.assert_missing(("frames", 1, "screen", "provenance"))

    def test_element_record_provenance_is_required(self):
        self.assert_missing(("frames", 1, "elements", 0, "record", "provenance"))

    def test_first_frame_requires_explicit_null(self):
        report = read_json(BANK / CARRIER)
        self.assertIsNone(report["frames"][0]["source"][DUPLICATE])
        transition = reopen(BANK, read_json(ANNOTATION))["transitions"][1]
        self.assertEqual((transition["before"], transition["after"]), ("sample-5", "sample-6"))
        self.assert_missing(FIRST_SOURCE)

    def test_frame_source_refuses_before_boundary_copy(self):
        self.assert_missing(AFTER_SOURCE, AFTER_BOUNDARY)

    def test_after_boundary_requires_duplicate_of(self):
        self.assert_missing(AFTER_BOUNDARY)

    def test_before_boundary_requires_duplicate_of(self):
        self.assert_missing((*NATIVE, "before", DUPLICATE))
