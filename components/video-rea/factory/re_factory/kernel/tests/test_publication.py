# SPDX-License-Identifier: AGPL-3.0-only
"""Publication is visible only at the single directory rename."""

import hashlib
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory.re_factory.kernel import KernelError, canonical_s, load_json, publication, publish
from test_profiles import load_reference
from test_records import result

KERNEL_ROOT = Path(__file__).resolve().parents[1]


def reference_case(vector):
    row, = (row for row in load_reference()["vectors"] if row["id"] == vector)
    return row


_KILL_WRITER = """
import signal
import sys
from pathlib import Path
from factory.re_factory.kernel import publication
from test_records import result

write_file = publication._write_file

def stop_after_artifact(path, data):
    write_file(path, data)
    if path.name == "artifact":
        print("artifact-staged", flush=True)
        signal.pause()

publication._write_file = stop_after_artifact
publication.publish(Path(sys.argv[1]), {"artifact": b"payload"}, result())
"""


class PublicationTests(unittest.TestCase):
    def test_one_rename_publishes_complete_bundle_and_receipt_is_written_last(self):
        reference = reference_case("K1-C-07")
        self.assertIs(reference["accepted"], True)
        artifact = canonical_s({"payload": 7})
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            output = Path(directory) / "bundle"
            writes = []
            write = publication._write_file
            rename = publication._rename_directory

            def note_write(path, data):
                self.assertFalse(output.exists())
                writes.append(path.name)
                return write(path, data)

            def check_rename(source, target):
                self.assertFalse(output.exists())
                self.assertEqual(target, output)
                self.assertEqual({p.name for p in source.iterdir()}, {"artifact.json", "aux", "receipt.json"})
                return rename(source, target)

            with mock.patch.object(publication, "_write_file", side_effect=note_write), \
                 mock.patch.object(publication, "_rename_directory", side_effect=check_rename) as call:
                self.assertEqual(publish(output, {"aux": b"aux", "artifact.json": artifact}, result()), output)
                call.assert_called_once()
            self.assertEqual(writes, ["artifact.json", "aux", "receipt.json"])
            self.assertEqual((output / "artifact.json").read_bytes(), artifact)
            self.assertEqual(hashlib.sha256(artifact).hexdigest(), reference["digest_or_reason"]["artifact_sha256"])
            self.assertEqual((output / "aux").read_bytes(), b"aux")
            self.assertEqual(load_json(output / "receipt.json", profile="S"), result())

    def test_rename_does_not_replace_a_destination_created_during_staging(self):
        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            output = Path(directory) / "bundle"
            rename = publication._rename_directory

            def destination_appears(source, target):
                target.mkdir()
                return rename(source, target)

            with mock.patch.object(publication, "_rename_directory", side_effect=destination_appears):
                with self.assertRaisesRegex(KernelError, "publication_conflict"):
                    publish(output, {"artifact": b"payload"}, result())
            self.assertEqual(list(output.iterdir()), [])
            self.assertEqual(list(Path(directory).iterdir()), [output])

    def test_kill_mid_publish_leaves_no_partial_artifact_at_destination(self):
        # This is a hard assertion so a plain host run never executes the kill control.
        uid_map = Path("/proc/self/uid_map").read_text().split()
        self.assertEqual(os.getuid(), 0)
        self.assertEqual(len(uid_map), 3)
        self.assertEqual((uid_map[0], uid_map[2]), ("0", "1"))
        self.assertEqual(os.getpid(), 1)
        reference = reference_case("K1-C-08")
        self.assertIs(reference["accepted"], False)
        self.assertEqual(reference["digest_or_reason"], "interrupted_before_rename")

        with tempfile.TemporaryDirectory(dir=KERNEL_ROOT) as directory:
            output = Path(directory) / "bundle"
            env = {**os.environ, "PYTHONPATH": os.pathsep.join(
                (os.environ["PYTHONPATH"], str(Path(__file__).parent)))}
            with subprocess.Popen([sys.executable, "-B", "-c", _KILL_WRITER, str(output)],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as writer:
                try:
                    with selectors.DefaultSelector() as events:
                        events.register(writer.stdout, selectors.EVENT_READ)
                        self.assertTrue(events.select(timeout=10), "writer did not stage an artifact")
                    checkpoint = writer.stdout.readline()
                    if not checkpoint:
                        self.fail(writer.stderr.read().decode(errors="replace"))
                    self.assertEqual(checkpoint, b"artifact-staged\n")
                    self.assertFalse(output.exists())
                    staged, = Path(directory).glob(".re-publish-*")
                    self.assertEqual((staged / "artifact").read_bytes(), b"payload")
                    self.assertFalse((staged / "receipt.json").exists())
                    writer.kill()
                    killed = writer.wait(timeout=10)
                    self.assertEqual(killed, -signal.SIGKILL)
                    self.assertEqual(128 - killed, reference["observed"]["namespace_exit_status"])
                    self.assertFalse(output.exists())
                    committed = sorted(path.name for path in output.parent.iterdir()
                                       if not path.name.startswith("."))
                    self.assertEqual(committed, reference["observed"]["committed"])
                    publish(output, {"artifact": b"retry"}, result())
                    self.assertEqual((output / "artifact").read_bytes(), b"retry")
                finally:
                    if writer.poll() is None:
                        writer.kill()
