# SPDX-License-Identifier: AGPL-3.0-only
"""A copyright notice ends at its first explicit sentence, which is one whole declaration."""

import copy
import errno
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .. import PackageRefusal, test_package
from . import license_clause

# The four clauses of the row. In each of the last three a semicolon or a later sentence cuts
# what the reviewed reader took for the declaration that follows a notice.
CUT_DECLARATIONS = (
    b"Licensed under MIT; support team",
    b"Copyright A. Example. Licensed under MIT; support team",
    b"Copyright A. Example. Licensed under the foo; MIT",
    b"Copyright A. Example. Licensed under MIT; support team. Licensed under MIT.",
)
# The two clauses of the row that stay facts. The first cites the text after the semicolon of an
# active notice, the second the declaration that the next notice bounds.
ACCEPTED_CLAUSES = (b"Copyright A. Example; MIT", b"Copyright A. Example. Licensed under MIT. Copyright B.")
# The two clauses of the word boundary that stay facts. A phrase that only starts like the explicit
# sentence, Licensed underneath, stands before the semicolon of the active notice or before the
# genuine declaration.
UNDERNEATH_ACCEPTED = (
    b"Copyright A. Example. Licensed underneath a canopy; MIT",
    b"Copyright A. Example. Licensed underneath a canopy. Licensed under MIT.",
)
# Four near forms that name none: the notice runs to its end, the text after its semicolon is a
# whole clause, and the first genuine declaration is the whole remainder.
UNDERNEATH_REJECTED = (
    b"Copyright A. Example. Licensed underneath a canopy",
    b"Copyright A. Example. Licensed underneath a canopy; MIT support team",
    b"Copyright A. Example. Licensed underneath a canopy. Licensed under the foo; MIT",
    b"Copyright A. Example. Licensed underneath a canopy. Licensed under MIT. Licensed under Apache-2.0.",
)
# One pipe clause replaces the clause in the untagged banner and in the @license header.
HEADER_KINDS = ("banner", "license_header")
PAGE, MEMBER = "ui/notice.js", test_package.SDK_MEMBER
PACKAGE_TAG = b"/** @package fixture-ui */"


def headers(clauses):
    """Return each clause in the untagged banner and in the @license header, with its fact kind."""
    return [(form % clause, kind) for clause in clauses
            for form, kind in zip(test_package.CLAUSE_HEADERS, HEADER_KINDS)]


def identities(receipt):
    """Return the identity of each package fact of a receipt."""
    return [(row["source"]["member_id"], row["role"], row["name"], row["version"], row["kind"],
             row["version_conflict"]) for row in receipt.get("package_facts", [])]


def environment_with(tmpdir):
    """Return the environment of this process under one TMPDIR, or under none."""
    environment = {name: value for name, value in os.environ.items() if name != "TMPDIR"}
    if tmpdir is not None:
        environment["TMPDIR"] = str(tmpdir)
    return environment


class NoticeResumptionTests(unittest.TestCase):

    def test_first_explicit_sentence_ends_the_notice(self):
        for clause, named in (
            # A semicolon bounds a notice only. Once the first explicit sentence has resumed, the
            # whole remainder up to the next genuine notice or to the end of the segment is one
            # declaration. A semicolon of its own cuts nothing, and a later sentence restarts
            # nothing.
            (b"Licensed under MIT; support team", False),
            (b"Copyright A. Example. Licensed under MIT; support team", False),
            (b"Copyright A. Example. Licensed under MIT; support team. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under the foo; MIT", False),
            (b"Copyright A. Example. Licensed under the foo. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under MIT; support team; MIT", False),
            (b"Copyright A. Example. SPDX-License-Identifier: MIT; support team", False),
            (b"Copyright A. Example. SPDX-License-Identifier: MIT; support team. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under the MIT license; support team", False),
            (b"Copyright A. Example.  Licensed under MIT;\tsupport team. Licensed under MIT.", False),
            # Only a genuine notice ends the declaration.
            (b"Copyright A. Example. Licensed under MIT; Copyrighted B", False),
            (b"Copyright A. Example. Licensed under MIT; support team. Copyrighted B. Licensed under MIT.", False),
            # The next genuine notice ends the declaration and is a notice in its turn.
            (b"Copyright A. Example. Licensed under MIT; support team. Copyright B. Licensed under MIT.", True),
            (b"Copyright A. Example. Licensed under the foo; MIT. Copyright B. Licensed under MIT.", True),
            (b"Copyright A. Example. Licensed under MIT; support team. (c) B. Licensed under MIT.", True),
            ("\u00a9 A. Example. Licensed under MIT; support team. \u00a9 B. Licensed under MIT.".encode(), True),
            # The end of the segment ends the declaration. The next segment is a clause.
            (b"Copyright A. Example. Licensed under MIT; support team | MIT", True),
            # The accepted clauses of the row.
            (ACCEPTED_CLAUSES[0], True),
            (ACCEPTED_CLAUSES[1], True),
            # A semicolon ends a notice while no explicit sentence has resumed. The text after it
            # stays a clause under the whole-match rule.
            (b"Copyright A. Example; Licensed under MIT", True),
            (b"Copyright A. Example; MIT Corporation", False),
            (b"Copyright X; MIT; All rights reserved", False),
            # An explicit sentence follows sentence punctuation and whitespace.
            (b"Copyright A. Example, Licensed under MIT", False),
            (b"Copyright A. Example. Not Licensed under MIT; support team", False),
        ):
            with self.subTest(clause=clause):
                self.assertIs(license_clause.names_license(b"|" + clause), named)

    def test_declaration_word_ends_at_a_word_boundary(self):
        for clause, named in (
            # Licensed underneath only starts like the explicit sentence, so it ends no notice. The
            # semicolon of the active notice ends it, and the text after it is a clause.
            (UNDERNEATH_ACCEPTED[0], True),
            (b"Copyright A. Example. Licensed underneath a canopy; Licensed under MIT", True),
            # The first genuine declaration ends the notice. Later sentences restart nothing.
            (UNDERNEATH_ACCEPTED[1], True),
            (b"Copyright A. Example. Licensed underneath a canopy.  SPDX-License-Identifier: MIT", True),
            (b"Copyright A. Example. Licensed underneath a canopy. Licensed underneath a tree."
             b" Licensed under MIT.", True),
            (b"Copyright A. Example. Licensed underneath a canopy. Licensed under MIT; support team."
             b" Licensed under Apache-2.0", False),
            # Without a semicolon or a genuine declaration the notice runs to the end of the segment.
            (UNDERNEATH_REJECTED[0], False),
            (b"Copyright A. Example. Licensed underneath a canopy. MIT", False),
            # The text after the semicolon is one whole clause.
            (UNDERNEATH_REJECTED[1], False),
            (b"Copyright A. Example. Licensed underneath a canopy; MIT Corporation", False),
            # The first genuine declaration is the whole remainder. Neither a later sentence nor a
            # semicolon of its own restarts it.
            (UNDERNEATH_REJECTED[2], False),
            (UNDERNEATH_REJECTED[3], False),
            # The boundary is one of a word. under-MIT and a bare under open a sentence that names
            # none, and no later sentence restarts it.
            (b"Copyright A. Example. Licensed under-MIT. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under. Licensed under MIT.", False),
            # A clause without a notice is one text, semicolon or not.
            (b"Licensed underneath a canopy; MIT", False),
            (b"Licensed underneath MIT", False),
            # The next genuine notice bounds the first genuine declaration, as before.
            (b"Copyright A. Example. Licensed underneath a canopy. Copyright B. Licensed under MIT.", True),
            (b"Copyright A. Example. Licensed underneath a canopy. Licensed under MIT; Copyrighted B", False),
        ):
            with self.subTest(clause=clause):
                self.assertIs(license_clause.names_license(b"|" + clause), named)


class ResumptionPackageTests(unittest.TestCase):
    """Each test runs on the owned ASAR fixture of the parent module."""

    def setUp(self):
        # The parent fixture sets up through its own setUp, so its scratch follows an explicit
        # writable TMPDIR. The subtests of its helpers report under the running test.
        self.host = test_package.PackageTests()
        self.host.subTest = self.subTest
        self.addCleanup(self.host.doCleanups)
        self.host.setUp()

    def archive_with(self, comments):
        """Pack leading comments of one page before the tagged comment, beside the helper header."""
        host = self.host
        host.files[PAGE] = b"\n".join((*comments, PACKAGE_TAG, b"\nconst notice = true;\n"))
        host.files[MEMBER] = test_package.HELPER_LICENSE + b"\n" + test_package.SDK_SOURCE
        host.raw = test_package.pack(host.files)
        host.replace(host.raw)
        return test_package.SCOPE + (PAGE, MEMBER)

    def reopened(self, scope):
        """Inspect the archive and reopen its receipt through verify_package_receipt."""
        receipt = self.host.inspect(workflow_members=scope)
        reopened = self.host.readback(receipt, workflow_members=scope)
        self.assertEqual(reopened, receipt)
        return receipt

    def fact_at(self, receipt, comment):
        return next(row for row in receipt["package_facts"]
                    if row["source"]["member_id"] == PAGE
                    and row["source"]["member_offset"] == self.host.files[PAGE].index(comment))

    def test_cut_declaration_names_no_license_on_both_headers(self):
        for clause in CUT_DECLARATIONS:
            with self.subTest(clause=clause):
                self.host.assert_clause_names_license(clause, False)

    def test_reopened_facts_cite_the_exact_bytes_of_the_accepted_headers(self):
        accepted = [comment for comment, _ in headers(ACCEPTED_CLAUSES)]
        rejected = [comment for comment, _ in headers(CUT_DECLARATIONS)]
        # A cut declaration stands before, between and after the accepted comments.
        comments = (*rejected[:4], accepted[0], *rejected[4:6], *accepted[1:3], *rejected[6:], accepted[3])
        receipt = self.reopened(self.archive_with(comments))
        self.assertCountEqual(identities(receipt), [
            *((PAGE, "ui", "fixture-ui", "1.2.4", kind, False) for _, kind in headers(ACCEPTED_CLAUSES)),
            (PAGE, "ui", "fixture-ui", "AUSENTE", "banner", False),
            (MEMBER, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False),
        ])
        # Each fact cites the exact bytes of its own comment.
        for comment in (*accepted, PACKAGE_TAG):
            with self.subTest(comment=comment):
                self.host.assert_location(self.fact_at(receipt, comment), PAGE, comment)

    def test_readback_refuses_resealed_fact_of_a_cut_declaration(self):
        comments = headers(CUT_DECLARATIONS)
        # The explicit @package tag and the helper's own header stay the only facts.
        scope = self.archive_with(comment for comment, _ in comments)
        receipt = self.reopened(scope)
        self.assertCountEqual(identities(receipt), [
            (PAGE, "ui", "fixture-ui", "AUSENTE", "banner", False),
            (MEMBER, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False),
        ])
        tagged = self.fact_at(receipt, PACKAGE_TAG)
        self.host.assert_location(tagged, PAGE, PACKAGE_TAG)
        helper = next(row for row in receipt["package_facts"] if row["name"] == "fixture-sdk-helper")
        self.host.assert_location(helper, MEMBER, test_package.HELPER_LICENSE)
        # Each invented fact cites its own comment bytes, as the reviewed reader did for the three
        # clauses that follow a notice.
        invented = [{**self.host.cited(tagged, PAGE, comment), "version": "1.2.4", "kind": kind}
                    for comment, kind in comments]
        first = receipt["package_facts"].index(tagged)
        for label, rows in (
            [(f"alone_{index}", [fact]) for index, fact in enumerate(invented)]
            + [("together_in_source_order", invented)]
        ):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"][first:first] = rows
            with self.subTest(invented=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.host.readback(resealed, workflow_members=scope)

    def test_near_declaration_on_both_headers(self):
        for clause, named in (
            *((clause, True) for clause in UNDERNEATH_ACCEPTED),
            *((clause, False) for clause in UNDERNEATH_REJECTED),
        ):
            with self.subTest(clause=clause):
                self.host.assert_clause_names_license(clause, named)

    def test_readback_refuses_resealed_receipt_of_a_near_declaration(self):
        accepted = [comment for comment, _ in headers(UNDERNEATH_ACCEPTED)]
        rejected = [comment for comment, _ in headers(UNDERNEATH_REJECTED)]
        # A rejected comment stands before, between and after the accepted ones.
        middle = len(rejected) // 2
        comments = (*accepted[:1], *rejected[:middle], *accepted[1:-1], *rejected[middle:], *accepted[-1:])
        scope = self.archive_with(comments)
        receipt = self.reopened(scope)
        self.assertCountEqual(identities(receipt), [
            *((PAGE, "ui", "fixture-ui", "1.2.4", kind, False) for _, kind in headers(UNDERNEATH_ACCEPTED)),
            (PAGE, "ui", "fixture-ui", "AUSENTE", "banner", False),
            (MEMBER, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False),
        ])
        # Each fact cites the exact bytes of its own comment.
        for comment in (*accepted, PACKAGE_TAG):
            with self.subTest(comment=comment):
                self.host.assert_location(self.fact_at(receipt, comment), PAGE, comment)
        # The readback rebuilds each fact. A receipt that omits one does not reopen.
        for index, (comment, kind) in enumerate(headers(UNDERNEATH_ACCEPTED)):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"].remove(self.fact_at(resealed, comment))
            with self.subTest(omitted=(index, kind)), \
                    self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.host.readback(resealed, workflow_members=scope)
        # Each rejected comment would cite its own bytes as fixture-ui 1.2.4. No such fact reopens,
        # alone or together.
        tagged = self.fact_at(receipt, PACKAGE_TAG)
        invented = [{**self.host.cited(tagged, PAGE, comment), "version": "1.2.4", "kind": kind}
                    for comment, kind in headers(UNDERNEATH_REJECTED)]
        first = receipt["package_facts"].index(tagged)
        for label, rows in (
            [(f"alone_{index}", [fact]) for index, fact in enumerate(invented)]
            + [("together_in_source_order", invented)]
        ):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"][first:first] = rows
            with self.subTest(invented=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.host.readback(resealed, workflow_members=scope)


class ScratchDirectoryTests(unittest.TestCase):

    def test_explicit_writable_tmpdir_holds_the_scratch(self):
        here = Path(test_package.__file__).resolve().parent
        real = tempfile.TemporaryDirectory
        # The fixture directory lies under TMPDIR. The module directory can sit under a protected
        # mount: a scratch that setUp requests beside the module is recorded, and is allocated in
        # the fixture directory instead of being written there.
        with real() as outer:
            explicit, missing = Path(outer) / "scratch", Path(outer) / "missing"
            explicit.mkdir()
            for label, tmpdir, requested, allocated in (
                # An explicit writable TMPDIR holds the scratch, as a real write.
                ("explicit_writable", explicit, [explicit], explicit),
                # An explicit TMPDIR that is no writable directory, and no TMPDIR, request the
                # scratch beside the module.
                ("explicit_missing", missing, [missing, here], outer),
                ("unset", None, [here], outer),
            ):
                with self.subTest(tmpdir=label):
                    asked = []

                    def allocate(suffix=None, prefix=None, dir=None, ignore_cleanup_errors=False):
                        asked.append(dir)
                        if dir is not None and Path(dir) == here:
                            dir = outer
                        return real(suffix=suffix, prefix=prefix, dir=dir,
                                    ignore_cleanup_errors=ignore_cleanup_errors)

                    case = test_package.PackageTests()
                    self.addCleanup(case.doCleanups)
                    with patch.dict(os.environ, environment_with(tmpdir), clear=True), \
                            patch.object(tempfile, "TemporaryDirectory", allocate):
                        case.setUp()
                    self.assertEqual([None if dir is None else Path(dir) for dir in asked], requested)
                    self.assertTrue(case.root.parent.samefile(allocated))
                    self.assertEqual(case.archive, case.root / "owned.asar")
                    self.assertEqual(test_package.sha(case.archive.read_bytes()), case.pin)

    def test_scratch_needs_no_writable_module_directory(self):
        here = Path(test_package.__file__).resolve().parent
        real = tempfile.TemporaryDirectory

        def read_only_module_directory(suffix=None, prefix=None, dir=None, ignore_cleanup_errors=False):
            if dir is not None and Path(dir) == here:
                raise OSError(errno.EROFS, "Read-only file system")
            return real(suffix=suffix, prefix=prefix, dir=dir, ignore_cleanup_errors=ignore_cleanup_errors)

        with real() as outer:
            case = test_package.PackageTests()
            self.addCleanup(case.doCleanups)
            # The module directory refuses every write. The explicit TMPDIR admits the scratch.
            with patch.dict(os.environ, environment_with(outer), clear=True), \
                    patch.object(tempfile, "TemporaryDirectory", read_only_module_directory):
                case.setUp()
            self.assertTrue(case.root.parent.samefile(outer))
            self.assertEqual(case.archive, case.root / "owned.asar")
