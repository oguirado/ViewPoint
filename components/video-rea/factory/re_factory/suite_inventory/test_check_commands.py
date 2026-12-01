# SPDX-License-Identifier: AGPL-3.0-only
"""Fixture tests for check_commands.py over throwaway Git repositories.

Every positive oracle is paired with the negative contrast that a local Python
reconstruction of the accepted branch-check pipeline's rules exhibits:
index-only enumeration, silent removal of a whitespace-only tests_cmd and no
prefix validation. The staging fixtures publish over a throwaway destination
beside a foreign ``destination.tmp`` held open by descriptor, a decoy
sibling-shaped name and the real Git legs of the fixture. The temporary
repositories hold synthetic receipts only, and no test executes that pipeline or
a recorded command. TestReceiptClaims reads the active receipt of this surface
and never writes it.
"""

import contextlib
import copy
import errno
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_commands  # noqa: E402


REPO_ROOT = Path(__file__).resolve().parents[5]
PATHSPEC = "components/video-rea/**/UNIT_RESULT.json"
TOP_LEVEL = "components/video-rea/UNIT_RESULT.json"
SELF = check_commands.SELF_RECEIPT
CONTROL = re.compile(r"byte 0x([0-9a-f]{2}) at offset (\d+)")
# One helper serving both halves of the shell pipeline: decode one receipt, or
# sort and terminate a stream. It repeats the rules without the module.
HELPER = r'''
import json
import sys

if sys.argv[1] == "--sort":
    records = sorted({record for record in sys.stdin.buffer.read().split(b"\0") if record})
    sys.stdout.buffer.write(b"".join(record + b"\0" for record in records))
else:
    value = json.load(open(sys.argv[1], encoding="utf-8"))["tests_cmd"]
    if not isinstance(value, str) or not value.startswith("systemd-run "):
        raise SystemExit("invalid owner")
    raw = value.encode("utf-8")
    if [byte for byte in raw if byte < 0x20 or byte == 0x7F]:
        raise SystemExit("control byte")
    sys.stdout.buffer.write(raw + b"\0")
'''

RECEIPT = REPO_ROOT / SELF
UNIT = "STAGE_OWNER_READ_UMASK_B26"
B25_STAGING_UNIT = "SUITE_STAGE_SIBLING_OWNERSHIP_B25"
B25_STAGING_REVISION = "255d16fb51ddf891328478db8f5b611f7955bd15"
B25_STAGING_SHA256 = "0038dd2781ed102ff2f9fbfdac66184276b245688e4812811f961f4651d02c41"
PREDECESSOR_UNIT = "SUITE_GIT_OWNER_ORACLE_B25"
PREDECESSOR_REVISION = "f1b012ce4b4e7d6fdd51e4a76642d3e351c654cf"
PREDECESSOR_SHA256 = "52c3a9b1baebdb5f91c4c082535bd43479099eb30ede630a40e652ffcc7e455f"
SUCCESSOR_UNIT = "SUITE_SUCCESSOR_PHRASE_CONTROL_B25"
SUCCESSOR_REVISION = "47a874a409469b050eb3e07eb43f178b92a42e03"
SUCCESSOR_SHA256 = "7882d737caae1df86a3705fe3708bfc2aa441fa602676aedce0b83860137c953"
# B22 carries the legacy wording. B23 contains the exact B22 receipt and
# accounts for the corrections against it.
B22_UNIT = "SUITE_ACTIVE_COMMAND_SCHEMA_B22"
B22_SHA256 = "d6e8b9761c2d656116997e1542d35a1917d9d5aa8b3f0a8534f0be01c86ca7c8"
B23_UNIT = "SUITE_RECEIPT_CLAIMS_B23"
B23_REVISION = "cf0c78f9ffd52f4e2df29ac0c09050774861edee"
B23_SHA256 = "cd15a21ef76ae2a23094bd3d79e700f31f39d0da73075418fd16d2b7b092ab89"
B24_UNIT = "SUITE_ACTIVE_CLAIMS_AT_ANY_DEPTH_B24"
B24_REVISION = "83a8fc000252c18908308d0471913804bae8b111"
B24_SHA256 = "78404119c04fd9932667320b9dd0ba6d049f30c96c881b9ed3f0ef014fa2a70d"


def canonical(document):
    """Serialize a parsed receipt the way the receipt files are written."""
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def parsed_receipt(raw):
    """Parse one receipt as the checker does: unique members, JSON constants only."""
    def unique(pairs):
        document = dict(pairs)
        if len(document) != len(pairs):
            raise ValueError("repeated JSON member")
        return document

    def constant(name):
        raise ValueError("non-JSON constant %s" % name)

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=constant)


def strings(document, path=()):
    """Yield the path and text of every string in a parsed document."""
    if isinstance(document, str):
        yield path, document
    elif isinstance(document, dict):
        for key, value in document.items():
            yield from strings(value, path + (key,))
    elif isinstance(document, list):
        for index, item in enumerate(document):
            yield from strings(item, path + (index,))


def documents(document, path=()):
    """Yield the path and every object of a parsed document, at every depth."""
    if isinstance(document, dict):
        yield path, document
        for key, value in document.items():
            yield from documents(value, path + (key,))
    elif isinstance(document, list):
        for index, item in enumerate(document):
            yield from documents(item, path + (index,))


def at(document, path):
    """Read the value a path points to."""
    for key in path:
        document = document[key]
    return document


def with_field(document, path, value):
    """A deep copy of a document whose value at path is replaced."""
    rewritten = copy.deepcopy(document)
    holder = rewritten
    for key in path[:-1]:
        holder = holder[key]
    holder[path[-1]] = value
    return rewritten


def differing_sentences(before, after):
    """Indices of the sentences, as a receipt splits them, that two passages do not share."""
    was, is_ = before.split(". "), after.split(". ")
    padded = was + [None] * len(is_)
    return [index for index, sentence in enumerate(is_ + [None] * len(was))
            if sentence != padded[index]]


def git(root, *arguments):
    """Run git at root, failing the test on any error."""
    done = subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, check=False)
    if done.returncode != 0:
        raise AssertionError("git %s failed: %s" % (
            arguments, done.stderr.decode("utf-8", "replace")))
    return done.stdout


def closed_receipt(command):
    return json.dumps({"unit": "FIXTURE", "tests_cmd": command}).encode("utf-8")


class RepoCase(unittest.TestCase):
    """Shared construction of throwaway repositories holding synthetic receipts."""

    def make_repo(self, receipts, *, self_receipt=True, stage=(), gitignore=None):
        root = Path(tempfile.mkdtemp(prefix="cmdscase-"))
        self.addCleanup(shutil.rmtree, root, True)
        git(root, "-c", "init.defaultBranch=main", "init", "-q")
        if gitignore is not None:
            (root / ".gitignore").write_text(gitignore, encoding="utf-8")
        if self_receipt:
            receipts = dict(receipts, **{SELF: closed_receipt(check_commands.SELF_TESTS_CMD)})
        for name, payload in receipts.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload if isinstance(payload, bytes) else closed_receipt(payload))
        for name in stage:
            git(root, "add", "--", name)
        return root

    def expected_stream(self, receipts, *, self_receipt=True):
        """Decode the stream from the fixture here, without the module's help."""
        commands = {value.encode("utf-8") for value in receipts.values()}
        if self_receipt:
            commands.add(check_commands.SELF_TESTS_CMD.encode("utf-8"))
        return b"".join(command + b"\0" for command in sorted(commands))

    def git_legs(self, root):
        """Read literal Git paths relative to root, splitting bytes before decoding."""
        cached = git(root, "ls-files", "-z", "--cached", "--", PATHSPEC)
        others = git(root, "ls-files", "-z", "--others", "--exclude-standard", "--", PATHSPEC)
        return ({path.decode("utf-8") for path in cached.split(b"\0") if path},
                {path.decode("utf-8") for path in others.split(b"\0") if path})

    def independent_paths(self, root):
        """Merge the two NUL-decoded Git legs in UTF-8 byte order."""
        tracked, untracked = self.git_legs(root)
        return sorted(tracked | untracked, key=lambda name: name.encode("utf-8"))

    def independent_stream(self, root):
        """Re-decode the stream with a validator written in this file."""
        commands = set()
        for name in self.independent_paths(root):
            value = json.loads((root / name).read_bytes().decode("utf-8"))["tests_cmd"]
            self.assertIsInstance(value, str)
            raw = value.encode("utf-8")
            self.assertEqual([], [byte for byte in raw if byte < 0x20 or byte == 0x7F])
            self.assertTrue(value.startswith("systemd-run "))
            commands.add(raw)
        return b"".join(command + b"\0" for command in sorted(commands))

    def shell_stream(self, root):
        """Re-decode through bash and two isolated python3 processes."""
        helper = Path(tempfile.mkdtemp(prefix="cmdshelper-", dir=tempfile.gettempdir()))
        self.addCleanup(shutil.rmtree, helper, True)
        (helper / "decode.py").write_text(HELPER, encoding="utf-8")
        script = (
            "{ git ls-files -z --cached -- \"$P\";"
            "  git ls-files -z --others --exclude-standard -- \"$P\"; }"
            " | while IFS= read -r -d '' f; do python3 -I \"$H/decode.py\" \"$R/$f\"; done"
            " | python3 -I \"$H/decode.py\" --sort"
        )
        done = subprocess.run(
            ["bash", "-c", script], cwd=str(root), capture_output=True, check=False,
            env=dict(os.environ, P=PATHSPEC, H=str(helper), R=str(root)))
        self.assertEqual(0, done.returncode, done.stderr.decode("utf-8", "replace")[-400:])
        return done.stdout

    def run_main(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_commands.main([str(argument) for argument in arguments])
        return code, out.getvalue(), err.getvalue()


class TestUniverse(RepoCase):
    """Which receipts the two enumeration legs admit."""

    def test_tracked_and_untracked_nested_receipts_included_and_top_level_excluded(self):
        receipts = {
            TOP_LEVEL: "systemd-run top-level",
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
            "components/video-rea/a/b/c/UNIT_RESULT.json": "systemd-run deep",
            "components/video-rea/ignored/UNIT_RESULT.json": "systemd-run ignored",
        }
        root = self.make_repo(receipts, stage=(TOP_LEVEL, "components/video-rea/a/UNIT_RESULT.json"),
                              gitignore="ignored/\n")
        self.assertTrue((root / TOP_LEVEL).is_file())
        self.assertIn(TOP_LEVEL, git(root, "ls-files", "--cached").decode())
        paths, legs = check_commands.receipt_paths(root)
        self.assertEqual(
            sorted([SELF, "components/video-rea/a/UNIT_RESULT.json",
                    "components/video-rea/a/b/c/UNIT_RESULT.json"],
                   key=lambda name: name.encode("utf-8")),
            list(paths))
        # Both legs are populated here, where this test controls staging.
        self.assertEqual({"tracked", "untracked"}, set(legs.values()))
        self.assertEqual("tracked", legs["components/video-rea/a/UNIT_RESULT.json"])
        self.assertEqual("untracked", legs[SELF])
        self.assertEqual("untracked", legs["components/video-rea/a/b/c/UNIT_RESULT.json"])
        self.assertEqual(len(paths), len(legs))

    def test_nested_receipt_history_covers_every_depth(self):
        nested = {"components/video-rea/" + "n/" * depth + "UNIT_RESULT.json":
                  "systemd-run d%d" % depth for depth in range(1, 6)}
        root = self.make_repo(dict(nested, **{
            "components/other/UNIT_RESULT.json": "systemd-run sibling",
            "components/video-rea-other/deep/UNIT_RESULT.json": "systemd-run prefix",
        }))
        paths = list(check_commands.receipt_paths(root)[0])
        self.assertEqual(paths, sorted(paths, key=lambda name: name.encode("utf-8")))
        self.assertEqual(sorted(list(nested) + [SELF], key=lambda name: name.encode("utf-8")),
                         paths)
        self.assertEqual([], [name for name in paths if name.startswith("components/video-rea-other")])

    def test_ignored_receipt_stays_out_of_the_universe(self):
        root = self.make_repo({"components/video-rea/scratch/UNIT_RESULT.json": "systemd-run scratch"},
                              gitignore="scratch/\n")
        unignored = git(root, "ls-files", "-z", "--others", "--", PATHSPEC).split(b"\0")
        self.assertIn(b"components/video-rea/scratch/UNIT_RESULT.json", unignored)
        self.assertEqual([SELF], list(check_commands.receipt_paths(root)[0]))

    def test_ambient_git_overrides_do_not_change_the_universe(self):
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"})
        clean = check_commands.receipt_paths(root)[0]
        literal = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--", PATHSPEC],
            capture_output=True, check=False,
            env=dict(os.environ, GIT_LITERAL_PATHSPECS="1"))
        self.assertEqual((0, b""), (literal.returncode, literal.stdout))
        displaced = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--", PATHSPEC],
            capture_output=True, check=False,
            env=dict(os.environ, GIT_DIR=str(root / "missing")))
        self.assertNotEqual(0, displaced.returncode)
        with mock.patch.dict(os.environ, {"GIT_LITERAL_PATHSPECS": "1",
                                          "GIT_DIR": str(root / "missing"),
                                          "GIT_INDEX_FILE": str(root / "missing")}):
            self.assertEqual(clean, check_commands.receipt_paths(root)[0])

    def test_non_canonical_receipt_path_is_refused(self):
        root = self.make_repo({"components/video-rea/bad\x01name/UNIT_RESULT.json": "systemd-run x"})
        with self.assertRaises(check_commands.Refused) as raised:
            check_commands.receipt_paths(root)
        self.assertEqual("NON_CANONICAL_PATH", raised.exception.code)


class TestValidation(RepoCase):
    """Owner-level validation of the top-level tests_cmd."""

    def test_valid_command_is_accepted(self):
        self.assertEqual(("systemd-run --user x", None, None),
                         check_commands.validate_command("systemd-run --user x"))

    def test_missing_key_is_reported_for_the_owner(self):
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json":
                               json.dumps({"unit": "OWNER"}).encode("utf-8")})
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual([{"owner": "components/video-rea/a/UNIT_RESULT.json",
                           "code": "MISSING_KEY", "detail": "receipt has no tests_cmd"}],
                         report["problems"])

    def test_bad_type_reports_the_type_name(self):
        for value, name in ((7, "int"), (None, "NoneType"), (["a"], "list"),
                            ({"a": 1}, "dict"), (True, "bool"), (1.5, "float")):
            with self.subTest(value=value):
                command, code, detail = check_commands.validate_command(value)
                self.assertIsNone(command)
                self.assertEqual("BAD_TYPE", code)
                self.assertIn(name, detail)

    def test_every_bad_type_is_reported_with_its_owner(self):
        """Each bad type names its own owner, beside owners that share a good command."""
        values = {"bool": (True, "bool"), "dict": ({"a": 1}, "dict"), "float": (1.5, "float"),
                  "int": (7, "int"), "list": (["a"], "list"), "none": (None, "NoneType")}
        receipts = {"components/video-rea/%s/UNIT_RESULT.json" % name:
                    json.dumps({"tests_cmd": value}).encode("utf-8")
                    for name, (value, _) in values.items()}
        receipts.update({"components/video-rea/same-a/UNIT_RESULT.json": "systemd-run same",
                         "components/video-rea/same-b/UNIT_RESULT.json": "systemd-run same"})
        root = self.make_repo(receipts, stage=tuple(receipts))
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual(
            [("components/video-rea/%s/UNIT_RESULT.json" % name, "BAD_TYPE",
              "tests_cmd is %s" % values[name][1]) for name in sorted(values)],
            [(problem["owner"], problem["code"], problem["detail"])
             for problem in report["problems"]])
        self.assertIsNone(report["stream"])

    def test_control_byte_offsets_are_byte_offsets(self):
        prefix = "systemd-run a\u20acb"
        # The prefix is 17 UTF-8 bytes and only 15 characters, so the euro in
        # front of the fault separates a byte offset from a character index.
        self.assertEqual((17, 15), (len(prefix.encode("utf-8")), len(prefix)))
        for byte in (0x00, 0x01, 0x09, 0x0A, 0x0D, 0x1F, 0x7F):
            with self.subTest(byte=byte):
                value = prefix + chr(byte) + "c"
                command, code, detail = check_commands.validate_command(value)
                self.assertIsNone(command)
                self.assertEqual("CONTROL_BYTE", code)
                reported, offset = CONTROL.fullmatch(detail).groups()
                self.assertEqual(17, int(offset))
                self.assertEqual(15, value.index(chr(byte)))
                self.assertEqual(int(reported, 16), byte)

    def test_bad_prefix_variants_are_refused(self):
        for value in ("stemd-run --user x", "systemd-run", " systemd-run x", "Systemd-run x",
                      "systemd-runner x", ""):
            with self.subTest(value=value):
                command, code, _ = check_commands.validate_command(value)
                self.assertIsNone(command)
                self.assertEqual("BAD_PREFIX", code)

    def test_duplicate_json_member_is_refused(self):
        self.assertEqual(
            (None, "DUPLICATE_KEY", "receipt repeats a JSON member"),
            check_commands.validate_receipt(
                b'{"tests_cmd": "systemd-run a", "tests_cmd": "systemd-run b"}'))

    def test_invalid_json_and_non_object_receipts_are_refused(self):
        for raw in (b"{", b"[]", b'"text"', b"null", b"\xff\xfe"):
            with self.subTest(raw=raw):
                command, code, _ = check_commands.validate_receipt(raw)
                self.assertIsNone(command)
                self.assertIn(code, ("INVALID_JSON", "NOT_UTF8_RECEIPT"))
        self.assertEqual("NOT_UTF8_RECEIPT", check_commands.validate_receipt(b"\xff\xfe")[1])

    def test_non_json_constants_are_refused_beside_a_valid_command(self):
        """``json.loads`` admits NaN and the infinities; a receipt does not."""
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant):
                raw = ('{"tests_cmd": "systemd-run sample", "metadata": %s}'
                       % constant).encode("utf-8")
                self.assertEqual(("INVALID_JSON", "receipt carries a non-JSON constant"),
                                 check_commands.validate_receipt(raw)[1:])

    def test_non_json_constant_owner_is_named_and_contributes_no_command(self):
        same = "systemd-run same"
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": same,
            "components/video-rea/b/UNIT_RESULT.json": same,
            "components/video-rea/nan/UNIT_RESULT.json":
                b'{"tests_cmd": "systemd-run same", "metadata": NaN}',
        }
        root = self.make_repo(receipts, stage=tuple(receipts))
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual([{"owner": "components/video-rea/nan/UNIT_RESULT.json",
                           "code": "INVALID_JSON",
                           "detail": "receipt carries a non-JSON constant"}],
                         report["problems"])
        self.assertIsNone(report["stream"])
        self.assertEqual(0, report["commands"])
        target = root / "cmds.bin"
        self.assertEqual(2, self.run_main("--root", root, "--write", target)[0])
        self.assertFalse(target.exists())

    def test_history_command_never_stands_in_for_a_missing_top_level(self):
        """Only the top-level tests_cmd counts, whatever the history carries."""
        modern = "systemd-run --user --scope -- top-level"
        historical = "systemd-run --user --scope -- historical"
        owner = "components/video-rea/h/UNIT_RESULT.json"
        root = self.make_repo({owner: json.dumps({
            "unit": "OWNER", "tests_cmd": modern,
            "history": [{"tests_cmd": historical}],
        }).encode("utf-8")})
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertIn(modern.encode("utf-8") + b"\0", report["stream"])
        self.assertNotIn(historical.encode("utf-8"), report["stream"])
        self.assertEqual(self.independent_stream(root), report["stream"])

        # The historical command stays valid; only the missing key is refused.
        (root / owner).write_text(json.dumps({
            "unit": "OWNER", "history": [{"tests_cmd": historical}]}), encoding="utf-8")
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual([{"owner": owner, "code": "MISSING_KEY",
                           "detail": "receipt has no tests_cmd"}], report["problems"])
        self.assertIsNone(report["stream"])

    def test_unpaired_surrogate_is_not_a_command(self):
        command, code, detail = check_commands.validate_receipt(
            b'{"tests_cmd": "systemd-run \\ud800"}')
        self.assertIsNone(command)
        self.assertEqual("NOT_UTF8_COMMAND", code)
        self.assertIn("surrogate", detail)

    def test_symlinked_receipt_is_refused(self):
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
                               "components/video-rea/a/elsewhere.json": b"{}"},
                              stage=("components/video-rea/a/UNIT_RESULT.json",))
        (root / "components/video-rea/a/UNIT_RESULT.json").unlink()
        (root / "components/video-rea/a/UNIT_RESULT.json").symlink_to(
            root / "components/video-rea/a/elsewhere.json")
        git(root, "add", "--", "components/video-rea/a/UNIT_RESULT.json")
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual("SYMLINK_RECEIPT", report["problems"][0]["code"])


class TestStream(RepoCase):
    """De-duplication, ordering, preservation and comparison of the stream."""

    def test_duplicate_commands_collapse_once_in_byte_sorted_order(self):
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run z",
            "components/video-rea/b/UNIT_RESULT.json": "systemd-run a",
            "components/video-rea/c/UNIT_RESULT.json": "systemd-run z",
        }
        root = self.make_repo(receipts)
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertEqual((4, 3), (report["receipts"], report["commands"]))
        self.assertEqual(self.expected_stream(receipts), report["stream"])
        self.assertEqual(report["stream"], self.independent_stream(root))
        self.assertEqual(report["stream"], self.shell_stream(root))

    def test_quoted_compound_command_survives_byte_for_byte(self):
        command = ("systemd-run --user --scope -p MemoryHigh=6G -- bash -ec 'd=dir; "
                   'a="x  y" ; python3 -B "$d/x.py" && echo *done* \'')
        receipts = {"components/video-rea/q/UNIT_RESULT.json": command}
        root = self.make_repo(receipts)
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertIn(command.encode("utf-8") + b"\0", report["stream"])
        self.assertEqual(self.expected_stream(receipts), report["stream"])
        self.assertEqual(report["stream"], self.shell_stream(root))

    def test_double_quote_owner_keeps_identity_in_both_git_legs(self):
        owner = 'components/video-rea/owner"quoted/UNIT_RESULT.json'
        checker = "components/video-rea/factory/re_factory/suite_inventory/UNIT_RESULT.json"
        command = b'systemd-run -- echo "two  words"'
        self_command = (
            b"systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0"
            b" -- bash -ec 'd=components/video-rea/factory/re_factory/suite_inventory;"
            b' python3 -B -m unittest discover -s "$d" -p test_check_commands.py'
            b' && python3 -B "$d/check_commands.py"\''
        )
        payload = closed_receipt(command.decode("utf-8"))
        root = self.make_repo({owner: payload, checker: self_command.decode("utf-8")},
                              self_receipt=False, stage=(checker, owner))
        expected_stream = command + b"\0" + self_command + b"\0"

        for leg in ("tracked", "untracked"):
            with self.subTest(leg=leg):
                if leg == "untracked":
                    git(root, "rm", "--cached", "--", owner)
                self.assertEqual(payload, (root / owner).read_bytes())
                tracked, untracked = self.git_legs(root)
                self.assertFalse(tracked & untracked)
                expected_legs = {checker: "tracked", owner: leg}
                self.assertEqual(expected_legs, dict.fromkeys(tracked, "tracked")
                                 | dict.fromkeys(untracked, "untracked"))
                self.assertEqual(expected_stream, self.independent_stream(root))

                report = check_commands.build_stream(root)
                self.assertEqual("PASS", report["status"], report["problems"])
                self.assertEqual(expected_legs, report["legs"])
                self.assertEqual(expected_stream, report["stream"])

                flags = ("--cached",) if leg == "tracked" else ("--others", "--exclude-standard")
                displayed = git(root, "ls-files", *flags, "--", PATHSPEC).decode("utf-8").splitlines()
                self.assertIn(r'"components/video-rea/owner\"quoted/UNIT_RESULT.json"', displayed)
                self.assertNotIn(owner, displayed)

    def test_source_order_does_not_change_the_stream(self):
        first = {"components/video-rea/%s/UNIT_RESULT.json" % name: "systemd-run %s" % name
                 for name in ("b", "a", "c")}
        second = dict(reversed(list(first.items())))
        self.assertEqual(check_commands.build_stream(self.make_repo(first))["stream"],
                         check_commands.build_stream(self.make_repo(second))["stream"])

    def test_stream_matches_independently_decoded_expected_on_the_real_tree(self):
        report = check_commands.build_stream(REPO_ROOT)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertGreaterEqual(report["receipts"], 40)
        self.assertEqual(self.independent_paths(REPO_ROOT), report["paths"])
        self.assertEqual(self.independent_stream(REPO_ROOT), report["stream"])
        self.assertEqual(self.shell_stream(REPO_ROOT), report["stream"])
        records = report["stream"].split(b"\0")
        self.assertEqual(b"", records[-1])
        self.assertEqual(len(records) - 1, report["commands"])
        self.assertEqual(len(set(records[:-1])), report["commands"])
        self.assertEqual(hashlib.sha256(report["stream"]).hexdigest(), report["stream_sha256"])

    def test_real_tree_report_lists_every_owner_receipt(self):
        report = check_commands.build_stream(REPO_ROOT)
        self.assertIn(SELF, report["paths"])
        self.assertNotIn(TOP_LEVEL, report["paths"])
        self.assertEqual(len(report["paths"]), len(set(report["paths"])))
        self.assertEqual(len(report["paths"]), len(report["legs"]))
        self.assertEqual(sorted(report["paths"], key=lambda name: name.encode("utf-8")),
                         report["paths"])

    def test_real_tree_legs_match_the_git_results(self):
        """A committed tree stages every receipt, so only one leg may be populated.

        Both legs are asserted in the throwaway repository, where this test
        controls staging. Here the leg of each owner is compared with the Git
        call that actually selected it, and an empty untracked leg is correct.
        """
        report = check_commands.build_stream(REPO_ROOT)
        self.assertEqual("PASS", report["status"], report["problems"])
        tracked, untracked = self.git_legs(REPO_ROOT)
        self.assertEqual(tracked | untracked, set(report["paths"]))
        self.assertEqual(set(report["paths"]), set(report["legs"]))
        for owner, leg in report["legs"].items():
            self.assertIn(leg, ("tracked", "untracked"), owner)
            present, absent = ((tracked, untracked) if leg == "tracked"
                               else (untracked, tracked))
            self.assertIn(owner, present)
            self.assertNotIn(owner, absent)

    def test_root_below_the_top_level_is_named(self):
        receipts = {"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"}
        root = self.make_repo(receipts)
        report = check_commands.build_stream(root / "components")
        self.assertEqual(("REFUSED", "ROOT_NOT_TOP_LEVEL"),
                         (report["status"], report["reason"]))
        self.assertIn("components", report["detail"])

    def test_subdirectory_holding_a_matching_tree_stages_nothing(self):
        """Every receipt the checker wants exists below sub, so only the root refuses.

        Without a prefix check this subdirectory is a complete-looking pass over
        half the tree: it holds nested owner receipts and the pinned self receipt.
        """
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
            "sub/components/video-rea/a/UNIT_RESULT.json": "systemd-run sub-a",
            "sub/components/video-rea/b/c/UNIT_RESULT.json": "systemd-run sub-b",
        }
        root = self.make_repo(receipts)
        (root / "sub" / SELF).parent.mkdir(parents=True, exist_ok=True)
        (root / "sub" / SELF).write_bytes(closed_receipt(check_commands.SELF_TESTS_CMD))
        self.assertEqual(
            (set(),
             {"components/video-rea/a/UNIT_RESULT.json",
              "components/video-rea/b/c/UNIT_RESULT.json", SELF}),
            self.git_legs(root / "sub"))
        self.assertEqual("PASS", check_commands.build_stream(root)["status"])

        report = check_commands.build_stream(root / "sub")
        self.assertEqual(("REFUSED", "ROOT_NOT_TOP_LEVEL"),
                         (report["status"], report["reason"]))
        self.assertEqual("sub is below the repository root at 'sub/'", report["detail"])
        self.assertEqual((0, [], {}),
                         (report["receipts"], report["paths"], report["legs"]))
        target = root / "sub" / "cmds.bin"
        code, out, err = self.run_main("--root", root / "sub", "--write", target)
        self.assertEqual(2, code)
        self.assertIn("REFUSED reason=ROOT_NOT_TOP_LEVEL", out)
        self.assertIn("ROOT_NOT_TOP_LEVEL", err)
        self.assertEqual([], list((root / "sub").glob("cmds.bin*")))

    def test_empty_universe_is_refused_and_writes_nothing(self):
        root = self.make_repo({}, self_receipt=False)
        target = root / "cmds.bin"
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "NO_RECEIPTS"), (report["status"], report["reason"]))
        code, out, _ = self.run_main("--root", root, "--write", target)
        self.assertEqual((2, "REFUSED reason=NO_RECEIPTS receipts=0 problems=0\n"), (code, out))
        self.assertFalse(target.exists())

    def test_owner_receipt_is_required_before_staging(self):
        receipts = {"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"}
        root = self.make_repo(receipts, self_receipt=False)
        target = root / "cmds.bin"
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "OWN_RECEIPT_ABSENT"), (report["status"], report["reason"]))
        self.assertEqual(2, self.run_main("--root", root, "--write", target)[0])
        self.assertFalse(target.exists())

        # The owner receipt is enough while it stays untracked: nothing is staged.
        (root / SELF).parent.mkdir(parents=True, exist_ok=True)
        (root / SELF).write_bytes(closed_receipt(check_commands.SELF_TESTS_CMD))
        self.assertEqual(b"", git(root, "ls-files", "--cached", "--", SELF))
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertEqual("untracked", report["legs"][SELF])
        self.assertIn(check_commands.SELF_TESTS_CMD.encode("utf-8") + b"\0", report["stream"])
        code, _, _ = self.run_main("--root", root, "--write", target)
        self.assertEqual(0, code)
        self.assertEqual(report["stream"], target.read_bytes())

    def test_self_receipt_command_must_equal_the_owner_pin(self):
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"},
                              self_receipt=False)
        (root / SELF).parent.mkdir(parents=True, exist_ok=True)
        (root / SELF).write_bytes(closed_receipt("systemd-run --user substituted"))
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "OWN_COMMAND_MISMATCH"), (report["status"], report["reason"]))
        self.assertEqual(SELF, report["problems"][0]["owner"])

    def test_validation_precedes_deduplication(self):
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run same",
            "components/video-rea/b/UNIT_RESULT.json": "systemd-run same",
            "components/video-rea/bad/UNIT_RESULT.json": "   ",
            "components/video-rea/stem/UNIT_RESULT.json": "stemd-run same",
        }
        root = self.make_repo(receipts, stage=tuple(receipts))
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual(
            [("components/video-rea/bad/UNIT_RESULT.json", "BAD_PREFIX"),
             ("components/video-rea/stem/UNIT_RESULT.json", "BAD_PREFIX")],
            [(problem["owner"], problem["code"]) for problem in report["problems"]])
        self.assertIsNone(report["stream"])

        # A local Python reconstruction of the accepted pipeline's rules drops
        # the whitespace owner, keeps the truncated prefix and cannot see the
        # untracked owner receipt at all. The accepted script itself does not run.
        commands = set()
        for name in git(root, "ls-files", "--", PATHSPEC).decode("utf-8").splitlines():
            value = json.loads((root / name).read_bytes().decode("utf-8")).get("tests_cmd")
            if isinstance(value, str) and value.strip():
                commands.add(value.encode("utf-8"))
        joined = b"".join(commands)
        self.assertIn(b"stemd-run same", joined)
        self.assertNotIn(b"   ", joined)
        self.assertNotIn(check_commands.SELF_TESTS_CMD.encode("utf-8"), joined)
        self.assertEqual(2, len(commands))

    def test_expected_stream_is_compared_byte_for_byte(self):
        receipts = {"components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
                    "components/video-rea/b/UNIT_RESULT.json": "systemd-run b"}
        root = self.make_repo(receipts)
        expected = self.expected_stream(receipts)
        target = root / "cmds.bin"
        (root / "cmds_frozen.bin").write_bytes(expected)
        code, out, _ = self.run_main("--root", root, "--expected", root / "cmds_frozen.bin",
                                     "--write", target)
        self.assertEqual((0, True), (code, target.exists()))
        self.assertEqual(expected, target.read_bytes())
        target.unlink()

        entries = expected.split(b"\0")[:-1]
        self.assertEqual(3, len(entries))
        reordered = entries[0] + b"\0" + entries[2] + b"\0" + entries[1] + b"\0"
        self.assertNotEqual(expected, reordered)
        for name, payload, reason in (
                ("reorder", reordered, "STREAM_MISMATCH"),
                ("extra", expected + b"systemd-run z\0", "STREAM_MISMATCH"),
                ("cut", expected[:-1], "STREAM_TERMINATOR_MISSING"),
                ("gap", b"\0" + expected, "STREAM_EMPTY_ENTRY"),
                ("hollow", entries[0] + b"\0\0" + entries[1] + b"\0" + entries[2] + b"\0",
                 "STREAM_EMPTY_ENTRY")):
            with self.subTest(name=name):
                (root / (name + ".bin")).write_bytes(payload)
                code, out, err = self.run_main("--root", root, "--expected",
                                               root / (name + ".bin"), "--write", target)
                self.assertEqual(2, code)
                self.assertIn("reason=" + reason, out)
                self.assertIn("check_commands: " + reason + ":", err)
                self.assertIn("offset " + str(self.first_difference(payload, expected)), err)
                self.assertFalse(target.exists())

    def first_difference(self, left, right):
        """Derive the first differing offset here, without the module's helper."""
        limit = min(len(left), len(right))
        return next((index for index in range(limit) if left[index] != right[index]), limit)

    def test_every_stream_refusal_names_the_offset_and_the_entry(self):
        """Each malformed stream is described by where it breaks and which entry."""
        expected = b"systemd-run a\0systemd-run b\0systemd-run c\0"
        reordered = b"systemd-run c\0systemd-run a\0systemd-run b\0"
        cases = (
            ("reorder", reordered, "STREAM_MISMATCH"),
            ("extra", expected + b"systemd-run z\0", "STREAM_MISMATCH"),
            ("short", b"systemd-run a\0", "STREAM_MISMATCH"),
            ("cut", expected[:-1], "STREAM_TERMINATOR_MISSING"),
            ("gap", b"\0" + expected, "STREAM_EMPTY_ENTRY"),
            ("hollow", b"systemd-run a\0\0systemd-run b\0systemd-run c\0", "STREAM_EMPTY_ENTRY"),
        )
        for name, payload, reason in cases:
            with self.subTest(name=name):
                code, detail = check_commands.compare_stream(payload, expected)
                self.assertEqual(reason, code)
                offset = self.first_difference(payload, expected)
                self.assertIn("offset %d" % offset, detail)
                self.assertIn("entry %d" % (payload.count(b"\0", 0, offset) + 1), detail)
        # The reversed roles must name the expected side, not the stream.
        side, detail = check_commands.compare_stream(expected, b"\0" + expected)
        self.assertEqual("STREAM_EMPTY_ENTRY", side)
        self.assertIn("expected holds an empty entry 1 at offset 0", detail)
        side, detail = check_commands.compare_stream(expected, expected[:-1])
        self.assertEqual("STREAM_TERMINATOR_MISSING", side)
        self.assertIn("expected stream ends at offset %d in entry 3" % (len(expected) - 1), detail)
        self.assertIsNone(check_commands.compare_stream(expected, expected))

    def test_stream_mismatch_reports_the_offset_and_entry(self):
        stream = b"systemd-run a\0systemd-run b\0"
        problem = check_commands.compare_stream(stream, b"systemd-run a\0systemd-run c\0")
        self.assertEqual("STREAM_MISMATCH", problem[0])
        self.assertEqual(26, int(re.search(r"offset (\d+)", problem[1]).group(1)))
        self.assertIn("entry 2", problem[1])
        self.assertIsNone(check_commands.compare_stream(stream, stream))

    def test_write_produces_exactly_the_independent_bytes(self):
        receipts = {"components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
                    "components/video-rea/b/UNIT_RESULT.json": "systemd-run a"}
        root = self.make_repo(receipts)
        target = root / "cmds.bin"
        code, out, _ = self.run_main("--root", root, "--write", target)
        self.assertEqual(0, code)
        self.assertEqual(self.independent_stream(root), target.read_bytes())
        self.assertIn("sha256=" + hashlib.sha256(target.read_bytes()).hexdigest(), out)

    def staged_fixture(self):
        """A published destination, a foreign destination.tmp and a decoy sibling."""
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"})
        target = root / "cmds.bin"
        target.write_bytes(b"old destination bytes\0")
        (root / "cmds.bin.tmp").write_bytes(b"another owner\0")
        (root / "cmds.bin.leftover.stage.tmp").write_bytes(b"not this call\0")
        return root, target

    def hold_sentinel(self, root):
        """Hold the foreign destination.tmp open and remember the inode behind it."""
        foreign = root / "cmds.bin.tmp"
        held = os.open(foreign, os.O_RDONLY)
        self.addCleanup(os.close, held)
        return foreign, held, os.fstat(held)

    def open_names(self):
        """Every path this process holds open, read from its descriptor table."""
        names = set()
        for entry in os.scandir("/proc/self/fd"):
            try:
                names.add(Path(os.readlink(entry.path)))
            except OSError:
                continue
        return names

    def assert_custody(self, root, foreign, held, original, listing):
        """The foreign sentinel, the decoy and the listing are exactly as they were."""
        for opened in (os.stat(foreign), os.fstat(held)):
            self.assertEqual((original.st_dev, original.st_ino), (opened.st_dev, opened.st_ino))
        self.assertEqual(b"another owner\0", os.pread(held, 64, 0))
        self.assertEqual(b"another owner\0", foreign.read_bytes())
        self.assertEqual(b"not this call\0", (root / "cmds.bin.leftover.stage.tmp").read_bytes())
        self.assertEqual(listing, sorted(os.listdir(root)))

    def test_stage_replaces_the_destination_through_an_exclusive_sibling(self):
        """Only the destination changes; the foreign destination.tmp keeps custody."""
        root, target = self.staged_fixture()
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old_inode = os.stat(target).st_ino
        old_mode = os.stat(target).st_mode & 0o777
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        seen = {}
        replace = os.replace

        def recorded(source, destination):
            seen["source"], seen["target"] = Path(source), Path(destination)
            present = os.stat(source)
            seen["inode"] = (present.st_dev, present.st_ino)
            seen["bytes"] = Path(source).read_bytes()
            seen["open"] = self.open_names()
            replace(source, destination)

        with mock.patch.object(check_commands.os, "replace", recorded):
            self.assertEqual(target, check_commands.stage(report, target))
        self.assertEqual(report["stream"], target.read_bytes())
        self.assertEqual(target.parent, seen["source"].parent)
        self.assertNotEqual(target, seen["source"])
        self.assertNotEqual(foreign, seen["source"])
        self.assertNotEqual(old_inode, seen["inode"][1])
        self.assertNotEqual(old_inode, os.stat(target).st_ino)
        self.assertEqual(old_mode, os.stat(target).st_mode & 0o777)
        self.assertEqual(report["stream"], seen["bytes"])
        self.assertNotIn(seen["source"], seen["open"])
        self.assert_custody(root, foreign, held, original, listing)

    def test_write_failure_removes_only_the_sibling_this_call_created(self):
        """An OSError during the write returns WRITE_FAILED with the tree as it was."""
        root, target = self.staged_fixture()
        target.chmod(0o640)
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old = target.read_bytes()
        seen = {}

        def broken(descriptor, stream):
            seen["listing"] = sorted(os.listdir(root))
            seen["mode"] = os.fstat(descriptor).st_mode & 0o777
            raise OSError(28, "No space left on device")

        with mock.patch.object(check_commands, "_write_sibling", broken):
            code, out, err = self.run_main("--root", root, "--write", target)
        self.assertEqual(2, code)
        self.assertIn("reason=WRITE_FAILED", out)
        self.assertIn("WRITE_FAILED", err)
        self.assertNotIn("sibling kept", err)
        self.assertEqual(0o600, seen["mode"])
        self.assertEqual(0o640, os.stat(target).st_mode & 0o777)
        self.assertEqual(old, target.read_bytes())
        self.assert_custody(root, foreign, held, original, listing)
        created = [name for name in seen["listing"] if name not in listing]
        self.assertEqual(1, len(created))
        self.assertTrue(created[0].startswith("cmds.bin."))
        self.assertNotIn(created[0], ("cmds.bin", "cmds.bin.tmp", "cmds.bin.leftover.stage.tmp"))

    def test_replace_failure_after_close_returns_write_failed(self):
        """The descriptor is closed and the sibling exact when the replace refuses."""
        root, target = self.staged_fixture()
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old = target.read_bytes()
        seen = {}

        def broken(source, destination):
            seen["source"] = Path(source)
            seen["listing"] = sorted(os.listdir(root))
            seen["bytes"] = Path(source).read_bytes()
            seen["open"] = self.open_names()
            seen["mode"] = os.stat(source).st_mode & 0o777
            seen["published"], seen["published_inode"] = Path(destination), Path(destination).stat()
            source_identity = (os.stat(source).st_dev, os.stat(source).st_ino)
            target_identity = (os.stat(destination).st_dev, os.stat(destination).st_ino)
            seen["identities"] = (source_identity, target_identity)
            seen["distinct"] = source_identity != target_identity
            raise OSError(13, "Permission denied")

        before = (os.stat(target).st_dev, os.stat(target).st_ino)
        old_mode = os.stat(target).st_mode & 0o777
        with mock.patch.object(check_commands.os, "replace", broken):
            code, out, err = self.run_main("--root", root, "--write", target)
        self.assertEqual(2, code)
        self.assertIn("reason=WRITE_FAILED", out)
        self.assertIn("WRITE_FAILED", err)
        self.assertEqual(self.independent_stream(root), seen["bytes"])
        self.assertNotIn(seen["source"], seen["open"])
        self.assertIn(seen["source"].name, seen["listing"])
        # At the refused replace the source and the destination are two inodes.
        self.assertEqual(target, seen["published"])
        self.assertEqual(before, (seen["published_inode"].st_dev, seen["published_inode"].st_ino))
        self.assertEqual(old_mode, seen["mode"])
        self.assertTrue(seen["distinct"])
        self.assertEqual(before, seen["identities"][1])
        self.assertEqual(old, target.read_bytes())
        self.assertEqual(before, (os.stat(target).st_dev, os.stat(target).st_ino))
        self.assert_custody(root, foreign, held, original, listing)

    def test_closed_sibling_verification_refuses_each_mutation(self):
        """A sibling renamed, rewritten, swapped, linked or not a file is refused.

        This is the helper alone: each case calls ``_require_closed_sibling``
        directly and asserts only the refusal, never a destination or a listing.
        The stage-level outcome of the same mutations is a separate fixture.
        """
        def rewrite(source, destination):
            source.write_bytes(b"tampered stream\0")

        def swap(source, destination):
            """The same bytes under a different inode: both names exist at once."""
            other = source.with_name(source.name + ".other")
            other.write_bytes(source.read_bytes())
            os.replace(other, source)

        def link(source, destination):
            os.unlink(destination)
            os.link(source, destination)

        def relink(source, destination):
            """The name becomes a symlink to a hard link of the very same inode."""
            alias = source.with_name(source.name + ".alias")
            os.link(source, alias)
            source.unlink()
            os.symlink(alias.name, source)

        cases = (("rewritten", rewrite), ("swapped", swap), ("linked", link),
                 ("relinked", relink))
        for name, mutate in cases:
            with self.subTest(verification=name):
                root, target = self.staged_fixture()
                stream = self.independent_stream(root)
                probe = root / "cmds.bin.probe.stage.tmp"
                probe.write_bytes(stream)
                identity = (os.stat(probe).st_dev, os.stat(probe).st_ino)
                self.assertIsNone(check_commands._require_closed_sibling(
                    probe, target, stream, identity))
                mutate(probe, target)
                with self.assertRaises(OSError):
                    check_commands._require_closed_sibling(probe, target, stream, identity)
                for leftover in probe.parent.glob(probe.name + "*"):
                    leftover.unlink()

        # A name that is not a regular file carries the identity it was handed and
        # is refused before anything reads it.
        root, target = self.staged_fixture()
        stream = self.independent_stream(root)
        pipe = root / "cmds.bin.pipe.stage.tmp"
        os.mkfifo(pipe, 0o644)
        self.addCleanup(pipe.unlink)
        present = os.lstat(pipe)
        with mock.patch.object(check_commands, "_read_sibling",
                               side_effect=AssertionError("a non-regular sibling was read")):
            with self.assertRaises(OSError) as refused:
                check_commands._require_closed_sibling(pipe, target, stream,
                                                       (present.st_dev, present.st_ino))
        self.assertIn("not a regular file", str(refused.exception))

    def test_each_tampered_sibling_refuses_through_the_stage(self):
        """The same mutations through `stage`: each refuses with its own custody.

        The destination keeps its older bytes in every case. The listing is
        restored only where the mutation left the name holding this call's inode,
        because a name another owner now holds is never removed.
        """
        def rewrite(source, destination):
            source.write_bytes(b"tampered stream\0")

        def swap(source, destination):
            other = source.with_name(source.name + ".other")
            other.write_bytes(source.read_bytes())
            os.replace(other, source)

        def relink(source, destination):
            alias = source.with_name(source.name + ".alias")
            os.link(source, alias)
            source.unlink()
            os.symlink(alias.name, source)

        cases = (("rewritten", rewrite, True), ("swapped", swap, False),
                 ("relinked", relink, False))
        for name, mutate, restored in cases:
            with self.subTest(verification=name):
                root, target = self.staged_fixture()
                foreign, held, original = self.hold_sentinel(root)
                listing = sorted(os.listdir(root))
                old = target.read_bytes()
                verify = check_commands._require_closed_sibling
                seen = {}

                def tampered(sibling, destination, stream, identity):
                    seen["sibling"] = sibling
                    mutate(sibling, destination)
                    seen["listing"] = sorted(os.listdir(root))
                    verify(sibling, destination, stream, identity)

                with mock.patch.object(check_commands, "_require_closed_sibling", tampered):
                    code, out, err = self.run_main("--root", root, "--write", target)
                self.assertEqual(2, code)
                self.assertIn("reason=WRITE_FAILED", out)
                self.assertIn("WRITE_FAILED", err)
                self.assertEqual(old, target.read_bytes())
                if restored:
                    self.assertNotIn("sibling kept", err)
                    self.assertEqual(listing, sorted(os.listdir(root)))
                    self.assert_custody(root, foreign, held, original, listing)
                else:
                    self.assertIn("sibling kept: the name is no longer the file this"
                                  " call created", err)
                    self.assertNotEqual(listing, sorted(os.listdir(root)))
                    self.assert_custody(root, foreign, held, original, seen["listing"])
                for leftover in root.glob(seen["sibling"].name + "*"):
                    leftover.unlink()

    def test_publication_mode_follows_the_byte_comparison(self):
        """The sibling is private while it is verified and published afterwards."""
        root, target = self.staged_fixture()
        os.chmod(target, 0o640)
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        seen = {}
        verify = check_commands._require_closed_sibling
        publish = check_commands._publish_mode
        replace = os.replace

        def checked(sibling, destination, stream, identity):
            seen["verification"] = os.stat(sibling).st_mode & 0o777
            verify(sibling, destination, stream, identity)

        def applied(sibling, identity, mode):
            seen["before_publish"] = os.stat(sibling).st_mode & 0o777
            publish(sibling, identity, mode)
            seen["after_publish"] = os.stat(sibling).st_mode & 0o777

        def published(source, destination):
            seen["source_mode"] = os.stat(source).st_mode & 0o777
            seen["open"] = self.open_names()
            seen["source_path"] = Path(source)
            replace(source, destination)

        with mock.patch.object(check_commands, "_require_closed_sibling", checked):
            with mock.patch.object(check_commands, "_publish_mode", applied):
                with mock.patch.object(check_commands.os, "replace", published):
                    self.assertEqual(target, check_commands.stage(report, target))
        self.assertEqual(0o600, seen["verification"])
        self.assertEqual(0o600, seen["before_publish"])
        self.assertEqual(0o640, seen["after_publish"])
        self.assertEqual(0o640, seen["source_mode"])
        self.assertNotIn(seen["source_path"], seen["open"])
        self.assertEqual(0o640, os.stat(target).st_mode & 0o777)
        self.assertEqual(report["stream"], target.read_bytes())

    def test_owner_write_only_destination_keeps_its_mode(self):
        """A destination only its owner may write is published, not refused on read."""
        self.assertNotEqual(0, os.geteuid(), "the fixture needs an unprivileged owner")
        root, target = self.staged_fixture()
        os.chmod(target, 0o200)
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old_inode = os.stat(target).st_ino
        stream = self.independent_stream(root)
        code, out, err = self.run_main("--root", root, "--write", target)
        self.assertEqual(0, code, err)
        self.assertNotIn("WRITE_FAILED", err)
        self.assertNotEqual(old_inode, os.stat(target).st_ino)
        self.assertEqual(0o200, os.stat(target).st_mode & 0o777)
        self.assertEqual(len(stream), os.stat(target).st_size)
        self.assert_custody(root, foreign, held, original, listing)
        # The owner may widen the mode; then the published bytes are readable.
        os.chmod(target, 0o600)
        self.assertEqual(stream, target.read_bytes())

    def staging_mode_fixture(self):
        """Prepare a readable destination and both sentinels before changing umask."""
        self.assertNotEqual(0, os.geteuid(), "the fixture needs an unprivileged owner")
        root, target = self.staged_fixture()
        target.chmod(0o640)
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        custody = (root, *self.hold_sentinel(root), sorted(os.listdir(root)))
        return target, report, custody

    def identified_sibling(self, descriptor, target):
        """Find the exclusive sibling by its descriptor and confirm its identity."""
        sibling = Path(os.readlink(f"/proc/self/fd/{descriptor}"))
        self.assertEqual(target.parent, sibling.parent)
        self.assertRegex(sibling.name, r"^cmds\.bin\..+\.stage\.tmp$")
        self.assertNotEqual("cmds.bin.leftover.stage.tmp", sibling.name)
        opened, named = os.fstat(descriptor), sibling.lstat()
        self.assertEqual((opened.st_dev, opened.st_ino), (named.st_dev, named.st_ino))
        return sibling

    def assert_mode_failure_custody(self, target, old, sibling, custody):
        self.assertEqual(old, target.read_bytes())
        self.assertEqual(0o640, target.stat().st_mode & 0o7777)
        self.assertFalse(os.path.lexists(sibling), sibling)
        self.assert_custody(*custody)

    def test_enospc_under_umask_077_after_private_fchmod(self):
        target, report, custody = self.staging_mode_fixture()
        old = target.read_bytes()
        siblings = []

        def full(descriptor, _stream):
            siblings.append(self.identified_sibling(descriptor, target))
            normalize.assert_called_once_with(descriptor, 0o600)
            self.assertEqual(0o600, os.fstat(descriptor).st_mode & 0o7777)
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        mask = os.umask(0o077)
        try:
            with mock.patch.object(check_commands.os, "fchmod", wraps=os.fchmod) as normalize:
                with mock.patch.object(check_commands, "_write_sibling", full):
                    with self.assertRaises(check_commands.Refused) as failure:
                        check_commands.stage(report, target)
        finally:
            os.umask(mask)

        self.assertEqual("WRITE_FAILED", failure.exception.code)
        self.assertIn(os.strerror(errno.ENOSPC), failure.exception.detail)
        sibling, = siblings
        self.assert_mode_failure_custody(target, old, sibling, custody)

    def test_owner_read_is_restored_under_umask_0400(self):
        target, report, custody = self.staging_mode_fixture()
        expected = self.independent_stream(target.parent)
        changes = []
        fchmod = os.fchmod

        def observe(descriptor, mode):
            before = os.fstat(descriptor).st_mode & 0o7777
            fchmod(descriptor, mode)
            changes.append((before, os.fstat(descriptor).st_mode & 0o7777))

        mask = os.umask(0o400)
        try:
            with mock.patch.object(check_commands.os, "fchmod", observe):
                self.assertEqual(target, check_commands.stage(report, target))
        finally:
            os.umask(mask)

        self.assertEqual([(0o200, 0o600), (0o600, 0o640)], changes)
        self.assertEqual(0o640, target.stat().st_mode & 0o7777)
        self.assertEqual(expected, target.read_bytes())
        self.assert_custody(*custody)

    def test_bypassing_private_fchmod_leaves_readback_denied(self):
        target, report, custody = self.staging_mode_fixture()
        old = target.read_bytes()
        siblings = []
        read_errors = []
        fchmod = os.fchmod
        read_sibling = check_commands._read_sibling

        def bypass(descriptor, mode):
            if mode == 0o600 and not siblings:
                siblings.append(self.identified_sibling(descriptor, target))
                self.assertEqual(0o200, os.fstat(descriptor).st_mode & 0o7777)
                return
            fchmod(descriptor, mode)

        def record_read(sibling, identity):
            try:
                return read_sibling(sibling, identity)
            except OSError as exc:
                read_errors.append((sibling, exc.errno))
                raise

        mask = os.umask(0o400)
        try:
            with mock.patch.object(check_commands.os, "fchmod", bypass):
                with mock.patch.object(check_commands, "_read_sibling", record_read):
                    with self.assertRaises(check_commands.Refused) as failure:
                        check_commands.stage(report, target)
        finally:
            os.umask(mask)

        self.assertEqual("WRITE_FAILED", failure.exception.code)
        self.assertEqual(1, len(siblings), "the private mode change must reach the bypass")
        sibling, = siblings
        self.assertEqual([(sibling, errno.EACCES)], read_errors)
        self.assert_mode_failure_custody(target, old, sibling, custody)

    def test_private_fchmod_error_refuses_before_any_write(self):
        target, report, custody = self.staging_mode_fixture()
        old = target.read_bytes()
        siblings = []
        fchmod = os.fchmod
        write_sibling = check_commands._write_sibling

        def reject(descriptor, mode):
            if mode == 0o600 and not siblings:
                siblings.append(self.identified_sibling(descriptor, target))
                raise OSError(errno.EIO, "could not set the private sibling mode")
            fchmod(descriptor, mode)

        mask = os.umask(0o400)
        try:
            with mock.patch.object(check_commands.os, "fchmod", reject):
                with mock.patch.object(check_commands, "_write_sibling", wraps=write_sibling) as write:
                    with self.assertRaises(check_commands.Refused) as failure:
                        check_commands.stage(report, target)
        finally:
            os.umask(mask)

        write.assert_not_called()
        self.assertEqual("WRITE_FAILED", failure.exception.code)
        self.assertIn("could not set the private sibling mode", failure.exception.detail)
        sibling, = siblings
        self.assert_mode_failure_custody(target, old, sibling, custody)

    def test_cleanup_failure_is_reported_with_its_reason(self):
        """A sibling that cannot be removed is kept, and the refusal says why."""
        root, target = self.staged_fixture()
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old = target.read_bytes()
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        unlink = Path.unlink

        def broken(descriptor, stream):
            raise OSError(28, "No space left on device")

        def refused(self_, *arguments, **keywords):
            raise OSError(30, "Read-only file system")

        with mock.patch.object(check_commands, "_write_sibling", broken):
            with mock.patch.object(Path, "unlink", refused):
                with self.assertRaises(check_commands.Refused) as raised:
                    check_commands.stage(report, target)
        self.assertEqual("WRITE_FAILED", raised.exception.code)
        self.assertIn("No space left on device", raised.exception.detail)
        self.assertIn("sibling kept: ", raised.exception.detail)
        self.assertIn("Read-only file system", raised.exception.detail)
        self.assertEqual(old, target.read_bytes())
        kept = [name for name in sorted(os.listdir(root)) if name not in listing]
        self.assertEqual(1, len(kept))
        self.assertTrue(kept[0].startswith("cmds.bin."))
        self.assert_custody(root, foreign, held, original, sorted(listing + kept))
        unlink(root / kept[0])
        self.assert_custody(root, foreign, held, original, listing)

    def test_a_non_oserror_escape_removes_only_this_calls_sibling(self):
        """A BaseException past the stage removes this call's sibling, then raises."""
        root, target = self.staged_fixture()
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        old = target.read_bytes()
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        seen = {}

        def interrupted(sibling, destination, stream, identity):
            seen["sibling"] = sibling
            seen["listing"] = sorted(os.listdir(root))
            raise KeyboardInterrupt("operator interrupt")

        with mock.patch.object(check_commands, "_require_closed_sibling", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                check_commands.stage(report, target)
        self.assertEqual(old, target.read_bytes())
        self.assertNotIn(seen["sibling"].name, sorted(os.listdir(root)))
        self.assertEqual(1, len([name for name in seen["listing"] if name not in listing]))
        self.assert_custody(root, foreign, held, original, listing)

    def test_stage_leaves_a_substituted_sibling_to_its_other_owner(self):
        """A name another owner now holds is not removed, and the report says so."""
        root, target = self.staged_fixture()
        foreign, held, original = self.hold_sentinel(root)
        listing = sorted(os.listdir(root))
        verify = check_commands._require_closed_sibling
        seen = {}

        def substituted(sibling, destination, stream, identity):
            moved = sibling.with_name(sibling.name + ".moved")
            os.replace(sibling, moved)
            sibling.write_bytes(b"another owner now\0")
            seen["moved"], seen["substitute"] = moved, sibling
            verify(sibling, destination, stream, identity)

        with mock.patch.object(check_commands, "_require_closed_sibling", substituted):
            code, out, err = self.run_main("--root", root, "--write", target)
        self.assertEqual(2, code)
        self.assertIn("reason=WRITE_FAILED", out)
        self.assertIn("sibling kept: the name is no longer the file this call created", err)
        self.assertEqual(b"old destination bytes\0", target.read_bytes())
        self.assertEqual(b"another owner now\0", seen["substitute"].read_bytes())
        self.assertEqual(self.independent_stream(root), seen["moved"].read_bytes())
        # The substitute stays where its owner put it; only our own file moved.
        expected = sorted(listing + [seen["moved"].name, seen["substitute"].name])
        self.assertEqual(expected, sorted(os.listdir(root)))
        self.assert_custody(root, foreign, held, original, expected)

    def test_a_write_that_makes_no_progress_is_refused(self):
        """A descriptor that accepts nothing is an error, not a loop."""
        descriptor = os.open(os.devnull, os.O_WRONLY)
        self.addCleanup(os.close, descriptor)
        calls = []

        def stall(unused, chunk):
            calls.append(len(chunk))
            if len(calls) > 3:
                raise AssertionError("the write loop kept going")
            return 0

        with mock.patch.object(check_commands.os, "write", stall):
            with self.assertRaises(OSError):
                check_commands._write_sibling(descriptor, b"systemd-run a")
        self.assertEqual(1, len(calls))

    def test_invalid_report_refuses_before_a_sibling_is_created(self):
        """A refused report never reaches the filesystem; a valid one does, once."""
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run a",
            "components/video-rea/bad/UNIT_RESULT.json": "   ",
        }
        root = self.make_repo(receipts, stage=tuple(receipts))
        target = root / "cmds.bin"
        listing = sorted(os.listdir(root))
        created = []
        mkstemp = tempfile.mkstemp

        def recorded(*arguments, **keywords):
            created.append(arguments)
            return mkstemp(*arguments, **keywords)

        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        with mock.patch.object(check_commands.tempfile, "mkstemp", recorded):
            with self.assertRaises(check_commands.Refused) as raised:
                check_commands.stage(report, target)
            self.assertEqual("NOT_STAGED", raised.exception.code)
            self.assertEqual([], created)
            for stream in ("systemd-run a", None, bytearray(b"systemd-run a")):
                with self.assertRaises(check_commands.Refused) as refused:
                    check_commands.stage({"status": "PASS", "stream": stream}, target)
                self.assertEqual("NOT_STAGED", refused.exception.code)
                self.assertEqual([], created)
            for report_ in ({}, {"status": "PASS"}, {"stream": b"systemd-run a"}):
                with self.assertRaises(check_commands.Refused) as hollow:
                    check_commands.stage(report_, target)
                self.assertEqual("NOT_STAGED", hollow.exception.code)
                self.assertEqual([], created)
            code, out, _ = self.run_main("--root", root, "--write", target)
            self.assertEqual(2, code)
            self.assertIn("reason=INVALID_OWNER", out)
            self.assertEqual([], created)
            self.assertFalse(target.exists())
            valid = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"})
            self.assertEqual(0, self.run_main("--root", valid, "--write", valid / "cmds.bin")[0])
            self.assertEqual(1, len(created))
        self.assertEqual(listing, sorted(os.listdir(root)))
        self.assertFalse(target.exists())

    def test_dispatch_refuses_and_executes_nothing(self):
        sentinel = Path(tempfile.mkdtemp(prefix="cmdsentinel-"))
        self.addCleanup(shutil.rmtree, sentinel, True)
        marker = sentinel / "ran"
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json":
                               "systemd-run --user --scope -- bash -ec 'touch %s'" % marker})
        code, out, err = self.run_main("--root", root, "--dispatch")
        self.assertEqual(2, code)
        self.assertIn("reason=LIVE_EXECUTION_PARKED", out)
        self.assertIn("LIVE_EXECUTION_PARKED", err)
        self.assertFalse(marker.exists())
        self.assertEqual(0, self.run_main("--root", root)[0])
        self.assertFalse(marker.exists())

    def test_cli_exit_codes_and_json_report(self):
        receipts = {"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"}
        root = self.make_repo(receipts)
        code, out, _ = self.run_main("--root", root, "--json")
        report = json.loads(out)
        self.assertEqual(0, code)
        self.assertEqual(("PASS", "OK"), (report["status"], report["reason"]))
        self.assertEqual(check_commands.SCHEMA, report["schema"])
        self.assertNotIn("stream", report)
        self.assertEqual(self.expected_stream(receipts), self.independent_stream(root))

        broken = self.make_repo({"components/video-rea/b/UNIT_RESULT.json": 7})
        code, out, err = self.run_main("--root", broken)
        self.assertEqual(2, code)
        self.assertIn("REFUSED reason=INVALID_OWNER", out)
        self.assertIn("components/video-rea/b/UNIT_RESULT.json BAD_TYPE", err)
        self.assertIn("int", err)


    def test_cli_refuses_unreadable_expected_unwritable_target_and_non_repo_root(self):
        root = self.make_repo({"components/video-rea/a/UNIT_RESULT.json": "systemd-run a"})
        code, out, err = self.run_main("--root", root, "--expected", root / "absent.bin")
        self.assertEqual((2, "REFUSED reason=EXPECTED_UNREADABLE receipts=0 problems=1\n"),
                         (code, out))
        self.assertIn("EXPECTED_UNREADABLE", err)

        code, out, err = self.run_main("--root", root, "--write", root / "missing" / "cmds.bin")
        self.assertEqual(2, code)
        self.assertIn("reason=WRITE_FAILED", out)
        self.assertIn("WRITE_FAILED", err)
        self.assertFalse((root / "missing").exists())

        bare = Path(tempfile.mkdtemp(prefix="cmdsbare-"))
        self.addCleanup(shutil.rmtree, bare, True)
        code, out, _ = self.run_main("--root", bare, "--json")
        self.assertEqual((2, "GIT_FAILED"), (code, json.loads(out)["reason"]))


class TestReceiptClaims(RepoCase):
    """Check the active passages and the pins on the complete receipt chain."""

    # One link per unit, nearest first: the unit, the revision that last wrote
    # its receipt and the canonical digest of that receipt. B22 has no revision
    # recorded here, so it is pinned by its digest alone.
    CHAIN = (
        (B25_STAGING_UNIT, B25_STAGING_REVISION, B25_STAGING_SHA256),
        (PREDECESSOR_UNIT, PREDECESSOR_REVISION, PREDECESSOR_SHA256),
        (SUCCESSOR_UNIT, SUCCESSOR_REVISION, SUCCESSOR_SHA256),
        (B24_UNIT, B24_REVISION, B24_SHA256),
        (B23_UNIT, B23_REVISION, B23_SHA256),
        (B22_UNIT, None, B22_SHA256),
    )
    # The four corrected passages, by the path the unit names.
    CORRECTED = (
        ("oracles.validation_before_deduplication", ("oracles", "validation_before_deduplication")),
        ("negatives.stream_refusal_diagnostics", ("negatives", "stream_refusal_diagnostics")),
        ("notes[2]", ("notes", 2)),
        ("notes[4]", ("notes", 4)),
    )
    # Wording the B22 receipt carried and the code contradicts.
    LEGACY = (
        "entries 1 and 3 exchanged",
        "offset and entry for every refusal",
        "against the accepted pipeline",
        "The accepted pipeline over the same staged tree",
        "and zero commands",
        "Two of those gaps",
        "An unstaged receipt is therefore invisible",
    )
    # One corrected claim at a time, turned back into the legacy wording or
    # into a false statement: (name, path, corrected words, mutated words).
    MUTATIONS = (
        ("suite.sh executed, in the oracle",
         ("oracles", "validation_before_deduplication"),
         "suite.sh itself was not executed",
         "suite.sh itself was executed"),
        ("suite.sh executed, the oracle's contrast",
         ("oracles", "validation_before_deduplication"),
         "The contrast is a local Python reconstruction of the accepted pipeline's rules,"
         " written inside the test: over the same staged tree that reconstruction"
         " returns two commands,",
         "The accepted pipeline over the same staged tree returns two commands,"),
        ("suite.sh executed, the notes[4] contrast",
         ("notes", 4),
         "against a local Python reconstruction of those rules inside test_check_commands.py,"
         " not against suite.sh",
         "against the accepted pipeline"),
        ("suite.sh executed, by the tests",
         ("notes", 4),
         "no test executes suite.sh",
         "the tests executed suite.sh"),
        ("unstaged for untracked, in notes[4]",
         ("notes", 4),
         "An untracked receipt is therefore invisible",
         "An unstaged receipt is therefore invisible"),
        ("MISSING_KEY has a position, in the diagnostics",
         ("negatives", "stream_refusal_diagnostics"),
         "and only those three stream refusals, report the byte offset and the entry;"
         " no owner refusal does, so MISSING_KEY has no position",
         "and every refusal with them, report the byte offset and the entry;"
         " an owner refusal does too, so MISSING_KEY has a position"),
        ("MISSING_KEY has a position, in notes[2]",
         ("notes", 2),
         "reports offset and entry for three refusals only, STREAM_MISMATCH,"
         " STREAM_TERMINATOR_MISSING and STREAM_EMPTY_ENTRY, and for no owner refusal:"
         " MISSING_KEY reports a bare `receipt has no tests_cmd`",
         "reports offset and entry for every refusal, and MISSING_KEY reports its position"),
        ("first and last exchanged, by the CLI fixture",
         ("negatives", "stream_refusal_diagnostics"),
         "exchanges entries 2 and 3",
         "exchanges entries 1 and 3"),
        ("first and last exchanged, by the comparator",
         ("negatives", "stream_refusal_diagnostics"),
         "rotates a, b, c to c, a, b",
         "rotates a, b, c to c, b, a"),
        ("first and last exchanged, by either fixture",
         ("negatives", "stream_refusal_diagnostics"),
         "Neither fixture exchanges the first and last entry.",
         "Each fixture exchanges the first and last entry."),
    )
    # The contrast lines of the reconstruction test, one per gap it asserts.
    GAP_CONTRASTS = (
        'self.assertIn(b"stemd-run same", joined)',
        'self.assertNotIn(b"   ", joined)',
        'self.assertNotIn(check_commands.SELF_TESTS_CMD.encode("utf-8"), joined)',
    )

    def active_receipt(self):
        return parsed_receipt(RECEIPT.read_bytes())

    def positioned_codes(self):
        """Codes whose refusal detail carries both an offset and an entry."""
        expected = b"systemd-run a\0systemd-run b\0systemd-run c\0"
        malformed = (b"systemd-run a\0", b"systemd-run c\0systemd-run a\0systemd-run b\0",
                     expected[:-1], b"\0" + expected, expected + b"systemd-run z\0",
                     b"systemd-run a\0\0systemd-run b\0systemd-run c\0")
        positioned = set()
        for stream in malformed + (expected,):
            for side in malformed + (expected,):
                problem = check_commands.compare_stream(stream, side)
                if problem is not None and "offset" in problem[1] and "entry" in problem[1]:
                    positioned.add(problem[0])
        return positioned

    def cli_exchange(self):
        """The entries the CLI fixture moves, counted from 1, read off its reorder line."""
        source = inspect.getsource(TestStream.test_expected_stream_is_compared_byte_for_byte)
        line = next(row for row in source.splitlines() if row.strip().startswith("reordered ="))
        order = [int(digit) for digit in re.findall(r"entries\[(\d)\]", line)]
        self.assertEqual(list(range(3)), sorted(order))
        return tuple(sorted(position for position, entry in enumerate(order, start=1)
                            if entry != position - 1))

    def comparator_rotation(self):
        """The comparator fixture as letters: the expected a, b, c, then the reordered."""
        method = TestStream.test_every_stream_refusal_names_the_offset_and_the_entry
        source = inspect.getsource(method)

        def letters(name):
            line = next(row for row in source.splitlines() if row.strip().startswith(name + " ="))
            fields = re.search(r'b"([^"]*)"', line).group(1).split(r"\0")
            self.assertEqual("", fields[-1])
            return tuple(field[-1] for field in fields[:-1])

        return letters("expected") + letters("reordered")

    def assert_corrected_claims(self, receipt):
        """Assert the four corrected passages; nothing is read from history."""
        checks = (self.assert_validation_claim, self.assert_stream_diagnostics_claim,
                  self.assert_offset_note, self.assert_pipeline_note)
        for (field, path), check in zip(self.CORRECTED, checks, strict=True):
            try:
                check(at(receipt, path))
            except (AssertionError, KeyError, IndexError, TypeError) as error:
                raise self.failureException(f"{field}: {error}") from error

    def assert_validation_claim(self, oracle):
        """Check the refusal and its contrast with the local reconstruction."""
        self.assertRegex(oracle,
                         r"^PASS \[MEASURED]\. .*refuse with INVALID_OWNER naming both bad owners")
        self.assertIn("and the report carries no stream.", oracle)
        self.assertIn("a local Python reconstruction of the accepted pipeline's rules,"
                      " written inside the test", oracle)
        executed = re.search(r"suite\.sh itself was (not )?executed", oracle)
        self.assertIsNotNone(executed, oracle)
        self.assertEqual("not ", executed.group(1), oracle)

    def assert_stream_diagnostics_claim(self, diagnostics):
        """Check which refusals have a position and how the fixtures reorder."""
        listed = re.search(r"^PASS \[MEASURED]\. (STREAM_[A-Z_]+(?:, | and )"
                           r"STREAM_[A-Z_]+(?:, | and )STREAM_[A-Z_]+)"
                           r", and only those three stream refusals, report the byte offset"
                           r" and the entry; no owner refusal does", diagnostics)
        self.assertIsNotNone(listed, diagnostics)
        self.assertEqual(self.positioned_codes(), set(re.findall(r"STREAM_[A-Z_]+", listed.group(1))))
        position = re.search(r"MISSING_KEY has (no|a) position", diagnostics)
        self.assertIsNotNone(position, diagnostics)
        self.assertEqual("no", position.group(1), diagnostics)
        exchange = re.search(r"\(SELF_TESTS_CMD, `systemd-run a`, `systemd-run b`\)"
                             r" exchanges entries (\d+) and (\d+)", diagnostics)
        self.assertIsNotNone(exchange, diagnostics)
        self.assertEqual(self.cli_exchange(), (int(exchange.group(1)), int(exchange.group(2))))
        rotation = re.search(r"rotates ([a-z]), ([a-z]), ([a-z]) to ([a-z]), ([a-z]), ([a-z])",
                             diagnostics)
        self.assertIsNotNone(rotation, diagnostics)
        self.assertEqual(self.comparator_rotation(), rotation.groups())
        self.assertIn("Neither fixture exchanges the first and last entry.", diagnostics)

    def assert_offset_note(self, offset_note):
        """Check the scope of positioned refusals and the bare MISSING_KEY detail."""
        scope = re.search(r"reports offset and entry for (three refusals only|every refusal)"
                          r", (STREAM_[A-Z_]+(?:, | and )STREAM_[A-Z_]+(?:, | and )STREAM_[A-Z_]+)"
                          r", and for no owner refusal", offset_note)
        self.assertIsNotNone(scope, offset_note)
        self.assertEqual(("three refusals only", self.positioned_codes()),
                         (scope.group(1), set(re.findall(r"STREAM_[A-Z_]+", scope.group(2)))))
        bare = re.search(r"MISSING_KEY reports a bare `([^`]+)`", offset_note)
        self.assertIsNotNone(bare, offset_note)
        self.assertEqual(check_commands.validate_receipt(b'{"unit": "OWNER"}')[2], bare.group(1))

    def assert_pipeline_note(self, pipeline_note):
        """Check the contrasts against the local reconstruction."""
        local = "a local Python reconstruction of those rules inside test_check_commands.py"
        faced = re.search(r"asserted as contrasts against (" + re.escape(local)
                          + r"|the accepted pipeline)", pipeline_note)
        self.assertIsNotNone(faced, pipeline_note)
        self.assertEqual(local, faced.group(1), pipeline_note)
        self.assertIn("not against suite.sh: no test executes suite.sh", pipeline_note)
        source = inspect.getsource(TestStream.test_validation_precedes_deduplication)
        for contrast in self.GAP_CONTRASTS:
            self.assertIn(contrast, source)
        gaps = re.search(r"(One|Two|Three|Four) of those gaps are asserted", pipeline_note)
        self.assertIsNotNone(gaps, pipeline_note)
        counted = ("One", "Two", "Three", "Four").index(gaps.group(1)) + 1
        self.assertEqual(len(self.GAP_CONTRASTS), counted)
        # Index-only enumeration hides an untracked receipt, not an unstaged edit.
        hidden = re.search(r"An (untracked|unstaged) receipt is therefore invisible", pipeline_note)
        self.assertIsNotNone(hidden, pipeline_note)
        self.assertEqual("untracked", hidden.group(1), pipeline_note)
        self.assertIn("Unstaged is not untracked", pipeline_note)

    def assert_pinned(self, record, unit, digest):
        """One record is pinned by its unit and by its written-back bytes."""
        self.assertEqual(unit, record["unit"], f"{unit} identity")
        self.assertEqual(digest, hashlib.sha256(canonical(record)).hexdigest(),
                         f"{unit} canonical SHA-256 pin")

    def legacy_receipt(self, document):
        """Find B22 and verify its immediate relationship to the pinned B23."""
        path, legacy = self.pinned_receipt(document, B22_UNIT, B22_SHA256)
        b23_path, b23 = self.pinned_receipt(document, B23_UNIT, B23_SHA256)
        self.assertEqual(b23_path + ("history", 0), path, B22_UNIT)
        self.assertEqual([legacy], b23["history"], B23_UNIT)
        return path, legacy

    def unit_record(self, document, unit=UNIT):
        """Locate a unique receipt by unit at any depth."""
        found = [(path, node) for path, node in documents(document)
                 if node.get("unit") == unit]
        self.assertEqual(1, len(found), f"{unit} paths: {[path for path, _ in found]}")
        return found[0]

    def pinned_receipt(self, document, unit, digest):
        path, record = self.unit_record(document, unit)
        self.assert_pinned(record, unit, digest)
        return path, record

    def successor(self, active):
        """Wrap the complete receipt under a new active unit ID."""
        return dict(copy.deepcopy(active), unit=active["unit"] + "_SUCCESSOR",
                    history=[copy.deepcopy(active)])

    def receipt_generations(self, active):
        successor = self.successor(active)
        return active, successor, self.successor(successor)

    def assert_claim_checks(self, receipt):
        """The claim checks over one document, the active receipt or a successor.

        The four passages are asserted from the top-level fields alone, with
        history absent, empty or foreign. Each is then replaced by the passage
        the pinned B22 receipt holds at the same path. The replacement must
        change the active value before the assertion is asked to refuse it.
        """
        self.assert_corrected_claims(receipt)
        without = dict(receipt)
        del without["history"]
        for history in (None, [], [{"unit": "NOT_A_PARENT"}]):
            with self.subTest(history=history):
                self.assert_corrected_claims(dict(receipt, history=history))
        self.assert_corrected_claims(without)

        _, legacy = self.legacy_receipt(receipt)
        for name, path in self.CORRECTED:
            with self.subTest(field=name, source="the pinned B22 receipt"):
                false = copy.deepcopy(at(legacy, path))
                reverted = with_field(receipt, path, false)
                self.assertEqual(false, at(reverted, path))
                self.assertNotEqual(at(receipt, path), at(reverted, path), name)
                with self.assertRaisesRegex(AssertionError, "^" + re.escape(name) + ":"):
                    self.assert_corrected_claims(reverted)

    def assert_each_mutation_fails(self, receipt, rejections):
        """Record a phrase mutation only when its changed active field is refused."""
        legacy_path, _ = self.legacy_receipt(receipt)
        history_step = ("history", 0)
        depth = len(legacy_path) // len(history_step)
        self.assertEqual(history_step * depth, legacy_path)
        fields = {path: field for field, path in self.CORRECTED}
        for name, path, corrected, mutated in self.MUTATIONS:
            with self.subTest(mutation=name, history_depth=depth):
                before = at(receipt, path)
                self.assertIn(corrected, before)
                after = before.replace(corrected, mutated)
                self.assertIn(mutated, after)
                self.assertNotEqual(before, after)
                with self.assertRaisesRegex(AssertionError, "^" + re.escape(fields[path]) + ":"):
                    self.assert_corrected_claims(with_field(receipt, path, after))
                rejections.add((name, depth))

    def test_active_receipt_states_the_four_corrected_claims(self):
        """The four passages the unit names are corrected in the active receipt."""
        self.assert_corrected_claims(self.active_receipt())

    def test_no_predecessor_claim_is_dropped(self):
        """A passage the immediate parent states is restated, not silently retired."""
        active = self.active_receipt()
        for section in ("oracles", "negatives"):
            dropped = [name for name in active["history"][0][section]
                       if name not in active[section]]
            self.assertEqual([], dropped, section)

    def test_corrected_claims_are_read_from_the_active_fields_alone(self):
        """Validate the active fields independently at successive history depths."""
        for receipt in self.receipt_generations(self.active_receipt()):
            self.assert_claim_checks(receipt)

    def test_successor_with_this_unit_in_history_keeps_the_claim_checks(self):
        """Each successor has its own ID and keeps the complete prior receipt."""
        active = self.active_receipt()
        unit_start_path, unit_start = self.unit_record(active)
        unit_bytes = canonical(unit_start)
        generations = self.receipt_generations(active)
        self.assertEqual(len(generations), len({record["unit"] for record in generations}))
        for depth, document in enumerate(generations):
            with self.subTest(depth=depth, unit=document["unit"]):
                unit_path, record = self.unit_record(document)
                self.assertEqual(("history", 0) * depth + unit_start_path, unit_path)
                self.assertEqual(unit_bytes, canonical(record))
                if depth:
                    self.assertEqual([generations[depth - 1]], document["history"])
                _, b23 = self.pinned_receipt(document, B23_UNIT, B23_SHA256)
                for name, path in self.CORRECTED:
                    self.assertEqual(at(b23, path), at(document, path), name)

    def test_each_mutated_claim_fails(self, rejections=None):
        """One claim at a time reverts to the legacy wording or turns false: each fails."""
        if rejections is None:
            rejections = set()
        for receipt in self.receipt_generations(self.active_receipt()):
            self.assert_corrected_claims(receipt)
            self.assert_each_mutation_fails(receipt, rejections)

    def test_no_legacy_claim_survives_outside_history(self):
        """Every legacy sentence stays inside history and is refused elsewhere."""
        active = self.active_receipt()
        outside = dict(active)
        del outside["history"]
        for path, text in strings(outside):
            for legacy in self.LEGACY:
                self.assertNotIn(legacy, text, path)
        # The ban is not vacuous: each sentence is what the pinned B22 receipt carries.
        _, legacy_receipt = self.legacy_receipt(active)
        for legacy in self.LEGACY:
            self.assertTrue(any(legacy in text for _, text in strings(legacy_receipt)), legacy)

    def test_history_is_the_complete_parsed_b23_parent(self):
        """The complete pinned receipts link this unit to B22 through each predecessor."""
        raw = RECEIPT.read_bytes()
        active = parsed_receipt(raw)
        self.assertEqual(canonical(active), raw)
        unit_path, record = self.unit_record(active)
        path, held = unit_path, record
        for unit, revision, digest in self.CHAIN:
            with self.subTest(parent=unit):
                path = path + ("history", 0)
                parent_path, parent = self.pinned_receipt(active, unit, digest)
                self.assertEqual(path, parent_path, unit)
                self.assertEqual([parent], held["history"], unit)
                if revision is not None:
                    self.assertEqual(git(REPO_ROOT, "show", f"{revision}:{SELF}"),
                                     canonical(parent), unit)
                held = parent
        self.assertEqual(["files", "negatives", "notes", "oracles", "tests_cmd", "unit"],
                         sorted(held))

        command = check_commands.SELF_TESTS_CMD
        literal = b'"tests_cmd": ' + json.dumps(command).encode("utf-8")
        history_step = ("history", 0)
        for document in self.receipt_generations(active):
            legacy_path, _ = self.legacy_receipt(document)
            history_depth = len(legacy_path) // len(history_step)
            with self.subTest(unit=document["unit"], history_depth=history_depth):
                self.assertEqual(history_step * history_depth, legacy_path)
                for depth in range(1 + history_depth):
                    record = at(document, history_step * depth)
                    self.assertEqual(command, record["tests_cmd"], record["unit"])
                serialized = canonical(document)
                self.assertEqual((command, None, None), check_commands.validate_receipt(serialized))
                self.assertEqual(1 + history_depth, serialized.count(literal))

        _, legacy = self.legacy_receipt(active)
        # B22 keeps its shape and its original wording inside B23.
        self.assertEqual(["files", "negatives", "notes", "oracles", "tests_cmd", "unit"],
                         sorted(legacy))
        self.assertIn("entries 1 and 3 exchanged",
                      legacy["negatives"]["stream_refusal_diagnostics"])
        self.assertNotIn("entries 1 and 3 exchanged",
                         active["negatives"]["stream_refusal_diagnostics"])

    def test_nested_parent_mutation_fails(self):
        """A change anywhere inside a pinned record fails the pin, at every depth."""

        def reword(parent):
            parent["negatives"]["stream_refusal_diagnostics"] = "corrected in place"

        def renumber(parent):
            parent["notes"][2] = parent["notes"][2].replace("14 instead of 15", "15 instead of 14")

        def drop(parent):
            del parent["oracles"]["validation_before_deduplication"]

        def append(parent):
            parent["notes"].append("a note the parent never had")

        def rename(parent):
            parent["unit"] = "RENAMED " + parent["unit"]

        def nest(parent):
            parent["history"] = []

        def reorder(parent):
            parent["files"].reverse()

        def retype(parent):
            parent["negatives"]["stream_refusal_diagnostics"] = {"status": "PASS"}

        active = self.active_receipt()
        _, record = self.unit_record(active)
        unit_digest = hashlib.sha256(canonical(record)).hexdigest()
        pins = [(unit, digest) for unit, _, digest in self.CHAIN]
        pins.append((UNIT, unit_digest))
        mutations = (("reword", reword), ("renumber", renumber), ("drop", drop),
                     ("append", append), ("rename", rename), ("nest", nest),
                     ("reorder", reorder), ("retype", retype))
        for document in self.receipt_generations(active):
            for unit, digest in pins:
                if unit == document["unit"]:
                    continue
                path, original = self.pinned_receipt(document, unit, digest)
                self.assertTrue(path, unit)
                for name, mutate in mutations:
                    with self.subTest(active=document["unit"], parent=unit, mutation=name):
                        mutated = copy.deepcopy(document)
                        mutate(at(mutated, path))
                        self.assertNotEqual(original, at(mutated, path))
                        self.assert_corrected_claims(mutated)
                        reason = "paths:" if name == "rename" else "canonical SHA-256 pin"
                        with self.assertRaisesRegex(AssertionError, f"{unit} {reason}"):
                            self.pinned_receipt(mutated, unit, digest)
                with self.subTest(active=document["unit"], parent=unit, mutation="duplicate"):
                    # One byte-exact copy and one altered copy still make the unit ambiguous.
                    duplicate = dict(document, duplicate=dict(original, history=[]))
                    self.assertNotEqual(original, duplicate["duplicate"])
                    with self.assertRaisesRegex(AssertionError, f"{unit} paths:"):
                        self.pinned_receipt(duplicate, unit, digest)

    def assert_successor_checks(self, successor, checks):
        """Exercise the wrapped read boundary and require phrase coverage at its deepest case."""
        # Walk the input and its two additional wrappers independently of the
        # paths reported by the mutation runs.
        ancestor = self.successor(self.successor(successor))
        max_depth = 0
        while ancestor["unit"] != B22_UNIT:
            ancestor, = ancestor["history"]
            max_depth += 1
        names = {name for name, _, _, _ in self.MUTATIONS}
        self.assertEqual(10, len(names))
        expected = {(name, max_depth) for name in names}
        rejections = set()
        with mock.patch.object(sys.modules[__name__], "RECEIPT", spec=Path) as receipt:
            receipt.read_bytes.return_value = canonical(successor)
            for check in checks:
                with self.subTest(check=check.__name__):
                    if check == self.test_each_mutated_claim_fails:
                        check(rejections=rejections)
                    else:
                        check()
        missing = sorted(expected - rejections)
        self.assertFalse(missing, f"Missing phrase mutation/depth pairs: {missing}")

    def test_successor_is_accepted_as_active_receipt(self):
        """Require phrase rejections through the successor entry point and replay B24's omission."""
        successor = self.successor(self.active_receipt())
        checks = (
            self.test_corrected_claims_are_read_from_the_active_fields_alone,
            self.test_successor_with_this_unit_in_history_keeps_the_claim_checks,
            self.test_history_is_the_complete_parsed_b23_parent,
            self.test_nested_parent_mutation_fails,
            self.test_change_account_names_every_difference,
            self.test_each_mutated_claim_fails,
        )
        self.assert_successor_checks(successor, checks)
        old_checks = tuple(check for check in checks if check != self.test_each_mutated_claim_fails)
        with self.assertRaisesRegex(AssertionError, "Missing phrase mutation/depth pairs:"):
            self.assert_successor_checks(successor, old_checks)

    def test_only_stream_refusals_carry_an_offset_and_an_entry(self):
        """Three stream refusals name a position; no owner refusal does."""
        self.assertEqual({"STREAM_MISMATCH", "STREAM_TERMINATOR_MISSING", "STREAM_EMPTY_ENTRY"},
                         self.positioned_codes())
        owners = {
            "MISSING_KEY": b'{"unit": "OWNER"}',
            "BAD_TYPE": b'{"tests_cmd": 7}',
            "BAD_PREFIX": b'{"tests_cmd": "stemd-run same"}',
            "CONTROL_BYTE": '{"tests_cmd": "systemd-run a\\u20acb\\tc"}'.encode("utf-8"),
            "NOT_UTF8_COMMAND": b'{"tests_cmd": "systemd-run \\ud800"}',
            "NOT_UTF8_RECEIPT": b"\xff\xfe",
            "DUPLICATE_KEY": b'{"tests_cmd": "systemd-run a", "tests_cmd": "systemd-run b"}',
            "INVALID_JSON": b"{",
        }
        for code, raw in owners.items():
            with self.subTest(code=code):
                command, refused, detail = check_commands.validate_receipt(raw)
                self.assertEqual((None, code), (command, refused))
                self.assertNotIn("entry", detail)
                if code != "CONTROL_BYTE":
                    self.assertNotIn("offset", detail)
        self.assertEqual((None, "MISSING_KEY", "receipt has no tests_cmd"),
                         check_commands.validate_receipt(b'{"unit": "OWNER"}'))
        self.assertIn("MISSING_KEY has no position",
                      self.active_receipt()["negatives"]["stream_refusal_diagnostics"])

    def test_fixture_permutations_match_the_corrected_claims(self):
        """Both reorder fixtures are read off the existing tests, then off the receipt."""
        exchange, rotation = self.cli_exchange(), self.comparator_rotation()
        self.assertEqual((2, 3), exchange)
        self.assertEqual(("a", "b", "c", "c", "a", "b"), rotation)
        # Exchanging the first and last entry would read differently in both.
        self.assertNotEqual((1, 3), exchange)
        self.assertNotEqual(("a", "b", "c", "c", "b", "a"), rotation)
        diagnostics = self.active_receipt()["negatives"]["stream_refusal_diagnostics"]
        self.assertRegex(diagnostics, r"\(SELF_TESTS_CMD, `systemd-run a`, `systemd-run b`\)"
                         r" exchanges entries 2 and 3\.")
        self.assertIn("rotates a, b, c to c, a, b.", diagnostics)
        self.assertIn("Neither fixture exchanges the first and last entry.", diagnostics)

    def test_validation_contrast_is_a_local_reconstruction(self):
        """The checker refuses with no stream; the contrast is Python inside this file."""
        receipts = {
            "components/video-rea/a/UNIT_RESULT.json": "systemd-run same",
            "components/video-rea/b/UNIT_RESULT.json": "systemd-run same",
            "components/video-rea/bad/UNIT_RESULT.json": "   ",
            "components/video-rea/stem/UNIT_RESULT.json": "stemd-run same",
        }
        root = self.make_repo(receipts, stage=tuple(receipts))
        report = check_commands.build_stream(root)
        self.assertEqual(("REFUSED", "INVALID_OWNER"), (report["status"], report["reason"]))
        self.assertEqual({("components/video-rea/bad/UNIT_RESULT.json", "BAD_PREFIX"),
                          ("components/video-rea/stem/UNIT_RESULT.json", "BAD_PREFIX")},
                         {(problem["owner"], problem["code"]) for problem in report["problems"]})
        self.assertIsNone(report["stream"])

        source = inspect.getsource(TestStream.test_validation_precedes_deduplication)
        for marker in ('git(root, "ls-files", "--", PATHSPEC)', '.get("tests_cmd")',
                       "value.strip()"):
            self.assertIn(marker, source)
        for case in (TestUniverse, TestValidation, TestStream):
            self.assertNotIn("suite.sh", case.__doc__ or "", case.__name__)
            for name in unittest.TestLoader().getTestCaseNames(case):
                with self.subTest(test="%s.%s" % (case.__name__, name)):
                    self.assertNotIn("suite.sh", inspect.getsource(getattr(case, name)))

        oracle = self.active_receipt()["oracles"]["validation_before_deduplication"]
        self.assertIn("refuse with INVALID_OWNER naming both bad owners,"
                      " and the report carries no stream.", oracle)
        self.assertIn("suite.sh itself was not executed", oracle)

    def index_only_commands(self, root):
        """The branch-check rules rebuilt here: index-only enumeration, working-tree
        bytes and a whitespace-only tests_cmd dropped."""
        commands = set()
        for name in git(root, "ls-files", "--", PATHSPEC).decode("utf-8").splitlines():
            value = json.loads((root / name).read_bytes().decode("utf-8")).get("tests_cmd")
            if isinstance(value, str) and value.strip():
                commands.add(value.encode("utf-8"))
        return commands

    def test_unstaged_is_not_untracked(self):
        """Only an untracked receipt is invisible to the index-only rules."""
        tracked = "components/video-rea/tracked/UNIT_RESULT.json"
        untracked = "components/video-rea/untracked/UNIT_RESULT.json"
        root = self.make_repo({tracked: "systemd-run staged",
                               untracked: "systemd-run untracked"}, stage=(tracked,))
        (root / tracked).write_bytes(closed_receipt("systemd-run edited"))
        self.assertEqual(closed_receipt("systemd-run staged"), git(root, "show", f":{tracked}"))
        self.assertEqual(tracked.encode("utf-8") + b"\0",
                         git(root, "diff-files", "--name-only", "-z", "--", PATHSPEC))

        # The tracked receipt is enumerated with its edits unstaged and read
        # edited. The untracked receipt and the checker receipt are not seen.
        self.assertEqual([tracked], git(root, "ls-files", "--", PATHSPEC)
                         .decode("utf-8").splitlines())
        self.assertEqual({b"systemd-run edited"}, self.index_only_commands(root))

        # The checker reads both legs.
        self.assertEqual(({tracked}, {untracked, SELF}), self.git_legs(root))
        report = check_commands.build_stream(root)
        self.assertEqual("PASS", report["status"], report["problems"])
        self.assertEqual(self.expected_stream({tracked: "systemd-run edited",
                                               untracked: "systemd-run untracked"}),
                         report["stream"])

        note = self.active_receipt()["notes"][4]
        self.assertIn("An untracked receipt is therefore invisible", note)
        self.assertIn("Unstaged is not untracked", note)

    WORDS = ("zero one two three four five six seven eight nine ten eleven twelve"
             " thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()

    def test_change_account_names_every_difference(self):
        """Audit B23's account against B22 wherever the two receipts are nested."""
        for document in self.receipt_generations(self.active_receipt()):
            with self.subTest(active=document["unit"]):
                _, record = self.pinned_receipt(document, B23_UNIT, B23_SHA256)
                _, b22 = self.legacy_receipt(document)
                account, = [note for note in record["notes"] if note.startswith("Against ")]
                self.assertIn("differs in these places and no others", account)

                # Top level: unit and files differ, history is the only key added.
                self.assertNotEqual(b22["unit"], record["unit"])
                self.assertEqual(b22["tests_cmd"], record["tests_cmd"])
                self.assertEqual(("history",), tuple(sorted(set(record) - set(b22))))
                self.assertEqual(set(), set(b22) - set(record))
                self.assertEqual([str(Path(SELF).parent / "check_commands.py")],
                                 [name for name in b22["files"] if name not in record["files"]])
                self.assertEqual([], [name for name in record["files"] if name not in b22["files"]])

                # Oracles and negatives: each entry that differs is named and no
                # other is, nothing is dropped, and the added counts are right.
                added = {}
                for section in ("oracles", "negatives"):
                    before, after = b22[section], record[section]
                    self.assertEqual([], [name for name in before if name not in after], section)
                    changed = {name for name in before if before[name] != after[name]}
                    added[section] = {name for name in after if name not in before}
                    named = {name for name in set(before) | set(after)
                             if re.search(r"(?<![a-z_])%s(?![a-z_])" % re.escape(name), account)}
                    self.assertTrue(changed <= named, section)
                    self.assertEqual(set(), named - changed - added[section], section)
                counts = re.search(r"(\w+) oracles and (\w+) negatives, added", account)
                self.assertIsNotNone(counts, account)
                self.assertEqual((len(added["oracles"]), len(added["negatives"])),
                                 tuple(self.WORDS.index(word) for word in counts.groups()))

                # What the account says of each entry is what the two texts say.
                oracles, former_oracles = record["oracles"], b22["oracles"]
                was, is_ = (former_oracles["active_command_stream"].split(". "),
                            oracles["active_command_stream"].split(". "))
                moved = re.search(r"whose test count moves from (\d+) to (\d+)", account)
                self.assertEqual((re.search(r"runs (\d+) tests", was[1]).group(1),
                                  re.search(r"runs (\d+) tests", is_[1]).group(1)), moved.groups())
                self.assertIn("the review measured", was[2])
                self.assertNotIn("the review measured", is_[2])
                self.assertIn("history[0] records", is_[2])
                self.assertIn("independent reviewer", was[3])
                self.assertNotIn("independent reviewer", " ".join(is_))
                self.assertIn("whose digest is now compared with the one history[0] records"
                              " rather than the one the B22 review measured", account)
                self.assertIn("drops the B22 claim that an independent reviewer reproduced it",
                              account)
                self.assertEqual(moved.groups(), (
                    re.search(r"reports (\d+) tests", former_oracles["scoped_tests"]).group(1),
                    re.search(r"reports (\d+) tests", oracles["scoped_tests"]).group(1)))
                # With its count masked, scoped_tests is its parent's text.
                masked = [re.sub(r"\d+", "#", text) for text in
                          (former_oracles["scoped_tests"], oracles["scoped_tests"])]
                self.assertEqual(masked[0], masked[1])
                # Its state sentence, the second after the PASS tag.
                self.assertEqual([2], differing_sentences(former_oracles["frozen_tree_legs"],
                                                          oracles["frozen_tree_legs"]))
                self.assertEqual(2, len(differing_sentences(b22["negatives"]["non_json_constants"],
                                                            record["negatives"]["non_json_constants"])))
                self.assertIn("Nine module mutations", record["negatives"]["mutation_controls"])

                # Notes: the lists are disjoint, cover every note and hold.
                notes, former = record["notes"], b22["notes"]

                def indices(clause):
                    """The note indices of the account clause ending with these words."""
                    found = re.search(r"[^;:.]*" + re.escape(clause), account)
                    self.assertIsNotNone(found, clause)
                    return [int(index) for index in re.findall(r"notes?\[(\d+)\]", found.group(0))]

                corrected = [path[1] for _, path in self.CORRECTED if path[0] == "notes"]
                self.assertEqual(corrected, indices("the other two corrected passages"))
                restated = indices("restated for this unit")
                for index in restated:
                    self.assertNotEqual(former[index], notes[index])
                new = indices("onward, which are new")
                self.assertEqual(1, len(new))
                for index in range(new[0], len(notes)):
                    self.assertNotIn(notes[index], former)
                carried = indices("the combined-gate note, unchanged")
                self.assertEqual(2, len(carried))
                self.assertEqual(former[carried[1]], notes[carried[0]])
                # A parent note is carried forward when it is restated or corrected
                # at its own index, or carried unchanged; the rest are dropped.
                kept = set(restated) | set(corrected) | {carried[1]}
                self.assertEqual([index for index in range(len(former)) if index not in kept],
                                 indices("are not carried forward"))
                groups = (set(restated), set(corrected), carried[:1], set(range(new[0], len(notes))))
                self.assertEqual(len(notes), sum(len(group) for group in groups))
                self.assertEqual(set(range(len(notes))), set().union(*groups))


if __name__ == "__main__":
    unittest.main()
