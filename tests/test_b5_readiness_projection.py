"""Bounded readiness projection of daemon-adapter/internal/headless/fc_boot_owner.py.

The owner module imports the desk's cryptographic stack, so its two readiness
helpers are extracted and driven over real files on a private temporary tree.
The fixtures cover every fail-silent branch: an empty or oversized log, two
refusal lines, an overlong line, a changed directory identity, an unsafe mode, a
hard link, a symlink and a directory in place of the log.
"""

import ast
from contextlib import contextmanager, ExitStack
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "daemon-adapter" / "internal" / "headless" / "fc_boot_owner.py"
KEPT_FUNCTIONS = ("open_guest_readiness_log", "read_guest_readiness_refusal")


def load_helpers():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    kept = [node for node in tree.body
            if (isinstance(node, ast.FunctionDef) and node.name in KEPT_FUNCTIONS)
            or (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "GUEST_READINESS_REASONS")]
    module = ast.fix_missing_locations(ast.Module(body=kept, type_ignores=[]))
    namespace = {"os": os, "stat": stat, "ExitStack": ExitStack, "contextmanager": contextmanager,
                 "hash_bytes": lambda data: hashlib.sha256(data).hexdigest()}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace


class ReadinessCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="b5-readiness-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)
        self.capsule_dir = self.root / ("desk-" + "a" * 32)
        (self.capsule_dir / "vmrt").mkdir(parents=True)
        self.log = self.capsule_dir / "vmrt" / "ready.log"
        self.runtime_fd = os.open(self.log.parent, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.runtime_fd)
        self.namespace = load_helpers()

    def write(self, data, mode=0o600):
        self.log.write_bytes(data)
        self.log.chmod(mode)
        return self.log

    def project(self):
        with self.namespace["open_guest_readiness_log"](self.runtime_fd) as stream:
            return self.namespace["read_guest_readiness_refusal"](stream)


class KnownRefusalTests(ReadinessCase):
    def test_a_known_guest_refusal_is_projected_as_a_reason(self):
        self.write(b"REFUSED: guest program exited\n")
        self.assertEqual(self.project(), {"guest_readiness_reason": "program exited"})

    def test_a_display_refusal_is_projected_as_a_reason(self):
        for line in (b"REFUSED: display unavailable", b"REFUSED: guest display unavailable",
                     b"REFUSED: guest REFUSED: display unavailable"):
            with self.subTest(line=line):
                self.write(line + b"\n")
                self.assertEqual(self.project(), {"guest_readiness_reason": "display unavailable"})

    def test_notepad_readiness_timeout_is_projected_from_the_native_wire(self):
        self.write(b"REFUSED: guest REFUSED: program_readiness_timeout\n")
        self.assertEqual(self.project(), {"guest_readiness_reason": "program_readiness_timeout"})

    def test_an_unknown_refusal_is_projected_as_a_digest(self):
        line = b"REFUSED: guest something unexpected"
        self.write(line + b"\n")
        self.assertEqual(self.project(),
                         {"guest_readiness_sha256": hashlib.sha256(line).hexdigest()})


class BoundedRefusalTests(ReadinessCase):
    def test_two_refusal_lines_are_not_projected(self):
        self.write(b"REFUSED: guest program exited\nREFUSED: guest program exited\n")
        self.assertEqual(self.project(), {})

    def test_an_empty_log_is_not_projected(self):
        self.write(b"")
        self.assertEqual(self.project(), {})

    def test_an_oversized_log_is_not_projected(self):
        self.write(b"x" * (64 * 1024 + 1))
        self.assertEqual(self.project(), {})

    def test_an_overlong_line_is_not_projected(self):
        self.write(b"REFUSED: guest " + b"x" * 250 + b"\n")
        self.assertEqual(self.project(), {})

    def test_a_line_without_a_trailing_newline_is_not_projected(self):
        self.write(b"REFUSED: guest program exited")
        self.assertEqual(self.project(), {})


class OpenedLogTests(ReadinessCase):
    def test_a_replacement_runtime_directory_is_not_used(self):
        self.write(b"REFUSED: guest program exited\n")
        self.log.parent.rename(self.capsule_dir / "retained")
        self.log.parent.mkdir()
        self.write(b"REFUSED: guest agent exited\n")
        self.assertEqual(self.project(), {"guest_readiness_reason": "program exited"})

    def test_an_unsafe_log_mode_is_refused(self):
        self.write(b"REFUSED: guest program exited\n", mode=0o644)
        with self.assertRaisesRegex(PermissionError, "unsafe native readiness log"):
            self.project()

    def test_a_hardlinked_log_is_refused(self):
        self.write(b"REFUSED: guest program exited\n")
        os.link(self.log, self.root / "second-link.log")
        with self.assertRaisesRegex(PermissionError, "unsafe native readiness log"):
            self.project()

    def test_a_directory_in_place_of_the_log_is_refused(self):
        self.log.mkdir()
        with self.assertRaisesRegex(PermissionError, "unsafe native readiness log"):
            self.project()

    def test_a_symlinked_log_is_refused(self):
        target = self.root / "elsewhere.log"
        target.write_bytes(b"REFUSED: guest program exited\n")
        target.chmod(0o600)
        self.log.symlink_to(target)
        with self.assertRaises(OSError) as caught:
            self.project()
        self.assertNotIsInstance(caught.exception, PermissionError)

    def test_the_opened_log_survives_retirement(self):
        self.write(b"REFUSED: guest program exited\n")
        with self.namespace["open_guest_readiness_log"](self.runtime_fd) as stream:
            self.log.unlink()
            self.assertEqual(self.namespace["read_guest_readiness_refusal"](stream),
                             {"guest_readiness_reason": "program exited"})


if __name__ == "__main__":
    unittest.main()
