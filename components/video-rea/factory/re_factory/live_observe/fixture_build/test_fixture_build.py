# SPDX-License-Identifier: AGPL-3.0-only
"""Check a retained RFJ spec, independent builds, and actual isolated pixel streams."""

import base64
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import zlib

from demo.owned_workflow import capture, verifier
from re_factory.live_observe.fixture_spec import (
    RECEIPT_SCHEMA as SPEC_RECEIPT_SCHEMA,
    SPEC_NAME, JournalPin, ReceiptPin, publish_spec, reopen_spec,
)
from re_factory.kernel import canonical_s

from . import isolated


HERE = Path(__file__).resolve().parent
BASE_TRIAL = verifier.Trial(b".1b2b2b", ("Start", "Start", "Details", "Start",
                                        "Options", "Start", "Options", "Start"))
MUTANT_TRIAL = verifier.Trial(b".2b1b1b", BASE_TRIAL.panels)
PUBLIC_KEYS = b"2b1b.1b"
PUBLIC_PANELS = ("Start", "Options", "Start", "Details", "Start", "Start", "Details", "Start")
SOURCE_MEMBERS = ("__main__.py", "font.py", "model.py")


def digest(raw):
    return sha256(raw).hexdigest()


def record(path):
    return json.loads(path.read_bytes())


def sandbox(*args, readonly=(), stdin=b""):
    with isolated.verified_runtime() as runtime:
        argv = isolated.command(args, runtime=runtime, readonly=readonly)
        return subprocess.run(argv, input=stdin, capture_output=True, timeout=30, check=False)


class FixtureBuildTest(unittest.TestCase):
    @classmethod
    def stage_builder(cls, path):
        path.mkdir()
        for name in ("build.py", "application.py", "toolchain.json"):
            shutil.copyfile(HERE / name, path / name)
        shutil.copytree(HERE / "assets", path / "assets")
        return path

    @classmethod
    def admit(cls, root, trial, *, source=None, mode="joined"):
        original, custody, admitted = (root / name for name in ("original", "custody", "admitted"))
        archive_builder = capture.build_archive
        if source is not None:
            archive_builder = partial(archive_builder, source=source)
        with patch.object(verifier.Trial, "issue", return_value=trial), patch.object(
            verifier, "build_archive", archive_builder
        ):
            original_receipt = verifier.exercise(original, custody)
        parent = ReceiptPin(original, digest((original / verifier.RECEIPT).read_bytes()))
        journal_path = custody / verifier.JOURNAL
        journal = JournalPin(custody, digest(journal_path.read_bytes()), parent.sha256)
        evidence = {"video": parent}
        if mode == "joined":
            evidence.update(code=parent, journal=journal)
        receipt_pin = publish_spec(admitted, mode, **evidence)
        report = reopen_spec(admitted, receipt_pin, mode, **evidence)
        if report["status"] != "OK":
            raise AssertionError(report["outcomes"])
        raw_receipt = (admitted / "receipt.json").read_bytes()
        if digest(raw_receipt) != receipt_pin:
            raise AssertionError("RFJ receipt changed after reopen")
        receipt = json.loads(raw_receipt)
        if receipt["schema"] != SPEC_RECEIPT_SCHEMA:
            raise AssertionError("unexpected RFJ receipt schema")
        spec_pin, = (row["sha256"] for row in receipt["receipts"] if row["path"] == SPEC_NAME)
        archive_path = capture.archive_path(original, original_receipt["archive_sha256"])
        return admitted / SPEC_NAME, spec_pin, archive_path, journal_path

    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(prefix="fixture-build-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.spec, cls.spec_pin, cls.original_archive, cls.journal = cls.admit(cls.root, BASE_TRIAL)
        parent = record(cls.original_archive.parent / capture.CAPTURE)
        cls.frame_pins = {label: row["bgra_sha256"]
                          for label, row in zip(BASE_TRIAL.panels, parent["frames"], strict=True)}
        cls.recording = cls.original_archive.parent / capture.PARENT
        cls.builder = cls.stage_builder(cls.root / "builder")
        cls.first = cls.root / "first"
        cls.first.mkdir()
        build = cls.invoke(cls.builder, cls.spec, cls.first, pin=cls.spec_pin)
        if build.returncode:
            raise AssertionError(build.stderr.decode())
        cls.bundle = cls.first / "bundle"
        cls.receipt_pin = build.stdout.decode().strip()
        cls.artifact = cls.bundle / "app.pyz"

    @staticmethod
    def invoke(builder, spec, output, *, pin, mode="joined", receipt_pin=None):
        return isolated.compile_bundle(spec, pin, output / "bundle", mode, receipt_pin=receipt_pin,
                                       builder=builder)

    def setUp(self):
        scratch = TemporaryDirectory(dir=self.root, prefix="probe-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def check_run(self, process, panels):
        self.assertEqual(process.returncode, 0, process.stderr.decode())
        self.assertFalse(process.stderr)
        self.assertEqual(len(process.stdout), capture.FRAME_BYTES * len(panels))
        actual = [digest(process.stdout[start:start + capture.FRAME_BYTES])
                  for start in range(0, len(process.stdout), capture.FRAME_BYTES)]
        self.assertEqual(actual, [self.frame_pins[panel] for panel in panels])

    @staticmethod
    def launch(artifact, keys=b"", *options):
        return sandbox("/app.pyz", *options, readonly=((artifact, "/app.pyz"),), stdin=keys)

    def reject(self, process, reason):
        self.assertEqual(process.returncode, 3, process.stderr.decode())
        self.assertEqual(process.stderr.decode().strip(), reason)
        self.assertFalse(process.stdout)

    def test_fresh_rebuild_and_independent_digest_readback(self):
        builder = self.stage_builder(self.scratch / "separate-builder")
        second = self.scratch / "second"
        second.mkdir()
        result = self.invoke(builder, self.spec, second, pin=self.spec_pin)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stdout.decode().strip(), self.receipt_pin)
        other = second / "bundle"
        receipt = record(other / "receipt.json")
        self.assertEqual(receipt["schema"], "re.live_observe.fixture_build_receipt/v1")
        self.assertEqual((receipt["origin"], receipt["profile"], receipt["visibility"], receipt["promotion"]),
                         ("private_fixture", "offline_fixture", "private", False))
        self.assertEqual(receipt["spec_sha256"], self.spec_pin)
        self.assertEqual(receipt["toolchain_sha256"], isolated.TOOLCHAIN_PIN)
        self.assertEqual(digest((other / "receipt.json").read_bytes()), self.receipt_pin)
        self.assertEqual(receipt["source_sha256"], digest(canonical_s(receipt["source"])))
        for name in SOURCE_MEMBERS:
            with self.subTest(member=name):
                data = (other / "source" / name).read_bytes()
                self.assertEqual(data, (self.bundle / "source" / name).read_bytes())
                self.assertEqual(digest(data), receipt["source"][name])
                compile(data, name, "exec")
        self.assertEqual(self.artifact.read_bytes(), (other / "app.pyz").read_bytes())
        self.assertEqual(digest(self.artifact.read_bytes()), receipt["artifact_sha256"])
        with ZipFile(self.artifact) as artifact:
            self.assertEqual(artifact.namelist(), list(SOURCE_MEMBERS))
            for info in artifact.infolist():
                self.assertEqual(info.date_time, (2000, 1, 1, 0, 0, 0))
                self.assertEqual(artifact.read(info), (other / "source" / info.filename).read_bytes())
        verified = self.invoke(builder, self.spec, second, pin=self.spec_pin, receipt_pin=self.receipt_pin)
        self.assertEqual((verified.returncode, verified.stdout), (0, result.stdout), verified.stderr.decode())

        print(f"Reopened fixture build [MEASURED] source_sha256={receipt['source_sha256']} "
              f"artifact_sha256={receipt['artifact_sha256']} receipt_sha256={self.receipt_pin}", flush=True)

    def test_public_branch_reset_and_restart_with_original_inaccessible(self):
        for hidden in (self.original_archive, self.recording, self.journal, self.spec, capture.APPLICATION):
            self.assertTrue(hidden.is_file())
        probe = """
from errno import EROFS
from pathlib import Path
import sys

try:
    with Path('/usr/lib/python3.12/argparse.py').open('r+b'):
        raise SystemExit('runtime is writable')
except OSError as error:
    if error.errno != EROFS:
        raise

for filename in sys.argv[1:]:
    try:
        Path(filename).read_bytes()
    except FileNotFoundError:
        continue
    raise SystemExit('private path is accessible')
"""
        hidden = tuple(map(str, (self.original_archive, self.recording, self.journal, self.spec,
                                 capture.APPLICATION)))
        app = sandbox("-c", probe, *hidden, readonly=((self.artifact, "/app.pyz"),))
        self.assertEqual(app.returncode, 0, app.stderr.decode())
        compiler = sandbox("-c", probe, *hidden, readonly=isolated.compiler_mounts(self.builder, self.spec))
        self.assertEqual(compiler.returncode, 0, compiler.stderr.decode())
        self.check_run(self.launch(self.artifact, PUBLIC_KEYS), PUBLIC_PANELS)
        self.check_run(self.launch(self.artifact, b"1"), ("Start", "Details"))

        cli = subprocess.run((sys.executable, "-B", str(HERE / "isolated.py"), "run", str(self.artifact)),
                             input=b"1", capture_output=True, timeout=30, check=False)
        self.check_run(cli, ("Start", "Details"))

    def test_supported_transition_variant_changes_destination(self):
        original = capture.APPLICATION.read_text()
        mutated = original.replace('("Start", "1"): "Details"', '("Start", "1"): "Options"').replace(
            '("Start", "2"): "Options"', '("Start", "2"): "Details"')
        self.assertNotEqual(original, mutated)
        source = self.scratch / "mutated_owned_application.py"
        source.write_text(mutated)
        variant, variant_pin, _, _ = self.admit(self.scratch, MUTANT_TRIAL, source=source)
        self.assertNotEqual(variant_pin, self.spec_pin)
        disk = self.scratch / "new-build"
        disk.mkdir()
        presented = disk / SPEC_NAME
        shutil.copyfile(self.spec, presented)
        self.assertEqual(digest(presented.read_bytes()), self.spec_pin)
        presented.write_bytes(variant.read_bytes())
        self.reject(self.invoke(self.builder, presented, disk, pin=self.spec_pin), "spec_pin_mismatch")
        self.assertFalse((disk / "bundle").exists())

        build = self.invoke(self.builder, presented, disk, pin=variant_pin)
        self.assertEqual(build.returncode, 0, build.stderr.decode())
        self.assertEqual(record(disk / "bundle" / "receipt.json")["spec_sha256"], variant_pin)
        app = disk / "bundle" / "app.pyz"
        self.assertNotEqual(digest(app.read_bytes()), digest(self.artifact.read_bytes()))
        self.check_run(self.launch(self.artifact, b"1b2b"),
                       ("Start", "Details", "Start", "Options", "Start"))
        self.check_run(self.launch(app, b"1b2b"), ("Start", "Options", "Start", "Details", "Start"))
        baseline = self.launch(self.artifact, b"1").stdout
        changed = self.launch(app, b"1").stdout
        self.assertEqual(baseline[:capture.FRAME_BYTES], changed[:capture.FRAME_BYTES])
        self.assertNotEqual(baseline[capture.FRAME_BYTES:], changed[capture.FRAME_BYTES:])

    def test_unresolved_behavior_is_explicit_and_fails_closed(self):
        describe = self.launch(self.artifact, b"", "--describe")
        self.assertEqual(describe.returncode, 0, describe.stderr.decode())
        self.assertIn(b"unsupported_member_ranges", describe.stdout)
        for key in (b"x", b"b", b"\xff"):
            with self.subTest(key=key):
                attempt = self.launch(self.artifact, key)
                self.assertEqual((attempt.returncode, attempt.stderr), (3, b"UNRESOLVED_ACTION\n"))
                self.assertEqual(len(attempt.stdout), capture.FRAME_BYTES)
                self.assertEqual(digest(attempt.stdout), self.frame_pins["Start"])
        visual_spec, visual_pin, _, _ = self.admit(self.scratch, BASE_TRIAL, mode="video-only")
        output = self.scratch / "visual"
        output.mkdir()
        result = self.invoke(self.builder, visual_spec, output, pin=visual_pin, mode="video-only")
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        app = output / "bundle" / "app.pyz"
        self.assertIn(b"unbound_transition_actions", self.launch(app, b"", "--describe").stdout)
        self.check_run(self.launch(app, b"."), ("Start", "Start"))
        attempt = self.launch(app, b"2")
        self.assertEqual((attempt.returncode, attempt.stderr), (3, b"UNRESOLVED_ACTION\n"))
        self.assertEqual(len(attempt.stdout), capture.FRAME_BYTES)

    def alter_spec(self, change):
        altered = record(self.spec)
        change(altered)
        path = self.scratch / "altered.json"
        path.write_bytes(canonical_s(altered))
        return path

    def test_repinned_invented_action_fails_without_creating_bundle(self):
        path = self.alter_spec(lambda spec: spec["links"][0].update(action="x"))
        self.reject(self.invoke(self.builder, path, self.scratch, pin=digest(path.read_bytes())), "unproved_action")
        self.assertFalse((self.scratch / "bundle").exists())

    def test_undeclared_asset_and_unapproved_replacement_fail(self):
        builder = self.stage_builder(self.scratch / "builder")
        rogue = builder / "assets" / "screen.bgra"
        rogue.write_bytes(b"unapproved")
        self.reject(self.invoke(builder, self.spec, self.scratch, pin=self.spec_pin), "undeclared_asset")
        rogue.unlink()
        path = self.alter_spec(lambda spec: spec["visual"]["states"][0]["layout"]["regions"][0]
                               ["text"][0].update(value="screen.bgra"))
        self.reject(self.invoke(builder, path, self.scratch, pin=digest(path.read_bytes())), "undeclared_text_asset")
        (builder / "assets" / "font.json").write_bytes(b"{}")
        self.reject(self.invoke(builder, self.spec, self.scratch, pin=self.spec_pin), "asset_pin_mismatch")
        self.assertFalse((self.scratch / "bundle").exists())

    def repack(self, source):
        candidate = self.scratch / "bundle"
        shutil.copytree(self.bundle, candidate)
        (candidate / "source" / "__main__.py").write_bytes(source)
        with ZipFile(self.artifact) as original, ZipFile(candidate / "app.pyz", "w") as rebuilt:
            for info in original.infolist():
                rebuilt.writestr(info, (candidate / "source" / info.filename).read_bytes())
        receipt = record(candidate / "receipt.json")
        receipt["source"]["__main__.py"] = digest(source)
        receipt["source_sha256"] = digest(canonical_s(receipt["source"]))
        receipt["artifact_sha256"] = digest((candidate / "app.pyz").read_bytes())
        raw = canonical_s(receipt)
        (candidate / "receipt.json").write_bytes(raw)
        return candidate, digest(raw)

    def test_repinned_original_package_import_fails_generated_source_gate(self):
        source = b"from demo.owned_workflow.application import __main__\n"
        source += (self.bundle / "source" / "__main__.py").read_bytes()
        _, pin = self.repack(source)
        self.reject(self.invoke(self.builder, self.spec, self.scratch, pin=self.spec_pin, receipt_pin=pin),
                    "source_replay_mismatch")
        builder = self.stage_builder(self.scratch / "altered-builder")
        (builder / "application.py").write_bytes(source)
        output = self.scratch / "fresh"
        output.mkdir()
        refused = self.invoke(builder, self.spec, output, pin=self.spec_pin)
        self.reject(refused, "application_template_pin_mismatch")
        self.assertFalse((output / "bundle").exists())

    def test_repinned_canned_public_frames_fail_even_if_the_public_smoke_matches(self):
        expected = capture.launch(self.original_archive.read_bytes(), PUBLIC_KEYS)
        data = base64.b85encode(zlib.compress(expected))
        candidate, pin = self.repack(
            f"import base64, sys, zlib\nsys.stdout.buffer.write(zlib.decompress(base64.b85decode({data!r})))\n"
            .encode()
        )
        self.check_run(self.launch(candidate / "app.pyz", PUBLIC_KEYS), PUBLIC_PANELS)
        self.reject(self.invoke(self.builder, self.spec, self.scratch, pin=self.spec_pin, receipt_pin=pin),
                    "source_replay_mismatch")

    def test_changed_staged_argparse_is_refused_before_python_starts(self):
        stage_original = isolated.stage_runtime

        def stage_changed(root):
            stage_original(root)
            module = root / isolated.STDLIB.lstrip("/") / "argparse.py"
            with module.open("ab") as stream:
                stream.write(b"\n# changed staged dependency\n")

        with patch.object(isolated, "stage_runtime", side_effect=stage_changed), \
             patch.object(isolated.subprocess, "run") as start_python:
            result = self.invoke(self.builder, self.spec, self.scratch, pin=self.spec_pin)
        self.reject(result, "runtime_pin_mismatch")
        start_python.assert_not_called()
        self.assertFalse((self.scratch / "bundle").exists())

    def test_receipt_spec_toolchain_and_archive_pins_are_enforced(self):
        zero = "0" * 64
        self.reject(self.invoke(self.builder, self.spec, self.scratch, pin=zero), "spec_pin_mismatch")
        self.reject(self.invoke(self.builder, self.spec, self.first, pin=self.spec_pin, receipt_pin=zero),
                    "receipt_pin_mismatch")
        builder = self.stage_builder(self.scratch / "builder")
        (builder / "toolchain.json").write_bytes(b"{}")
        self.reject(self.invoke(builder, self.spec, self.scratch, pin=self.spec_pin), "toolchain_pin_mismatch")
        candidate = self.scratch / "bundle"
        shutil.copytree(self.bundle, candidate)
        (candidate / "app.pyz").write_bytes(self.artifact.read_bytes() + b"extra")
        self.reject(self.invoke(self.builder, self.spec, self.scratch, pin=self.spec_pin, receipt_pin=self.receipt_pin),
                    "artifact_replay_mismatch")

    def test_incomplete_join_and_live_are_refused(self):
        incomplete = self.alter_spec(lambda spec: spec.update(status="INCOMPLETE", rc=3, links=[]))
        self.reject(self.invoke(self.builder, incomplete, self.scratch, pin=digest(incomplete.read_bytes())),
                    "spec_not_admitted")

        empty = self.alter_spec(lambda spec: spec["visual"].update(states=[]))
        self.reject(self.invoke(self.builder, empty, self.scratch, pin=digest(empty.read_bytes())),
                    "invalid_visible_states")
        # Mount just the generator itself. There is no spec, asset, or writable output.
        live = sandbox("/build.py", "live", readonly=((HERE / "build.py", "/build.py"),))
        reason = "LIVE_EXECUTION_PARKED: live admission AUSENTE"
        self.reject(live, reason)
        self.reject(self.launch(self.artifact, b"2", "--live"), reason)
        self.assertFalse((self.scratch / "bundle").exists())


if __name__ == "__main__":
    unittest.main()
