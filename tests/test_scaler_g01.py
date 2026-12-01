"""G01 release archive lifecycle, with an optional real packaged boot."""

import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools.build_release_assets import build_app_asset  # noqa: E402


ARCH = {"aarch64": "arm64", "x86_64": "x64"}[platform.machine()]
BUNDLE = f"MetaViewer-linux-{ARCH}"
OTHER_ARCH = "x64" if ARCH == "arm64" else "arm64"
# [TARGET, unit decision] Bound each read of the package boot witnesses.
WITNESS_CHUNK = 64 * 1024
READY = b"METAVIEWER_MAIN_READY"
SMOKE_OK = b"METAVIEWER_MAIN_SMOKE_OK"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def scratch_env(scratch):
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(scratch),
        "XDG_RUNTIME_DIR": str(scratch / "runtime"),
        "TMPDIR": str(scratch),
        "LANG": "C.UTF-8",
    }


def contains(path, token, *, whole_line=False):
    if whole_line:
        token = b"\n" + token + b"\n"
    with path.open("rb") as stream:
        window = b"\n" if whole_line else b""
        while chunk := stream.read(WITNESS_CHUNK):
            window += chunk
            if token in window:
                return True
            window = window[-(len(token) - 1):]
    return whole_line and token in window + b"\n"


def qualification(archive, expected):
    machine = platform.machine()
    distro = platform.freedesktop_os_release()
    expected = expected or archive.name.removeprefix("metaviewer-linux-").removesuffix(".tar.gz")
    if archive.name != f"metaviewer-linux-{expected}.tar.gz" or expected != ARCH:
        raise ValueError(f"G01 platform/archive mismatch: {machine} cannot qualify {archive.name} for {expected}")
    if distro.get("ID") != "ubuntu" or distro.get("VERSION_ID") != "24.04":
        raise ValueError("G01 qualification requires native Ubuntu 24.04")
    return {"arch": ARCH, "machine": machine, "os": distro["ID"], "os_version": distro["VERSION_ID"]}


class G01(unittest.TestCase):
    archive = None
    archive_handshake = None

    def fixture(self, root, arch=ARCH, *, wrong_elf=False):
        source = root / f"MetaViewer-linux-{arch}"
        output = root / "out"
        output.mkdir(parents=True)
        (source / "resources/bin").mkdir(parents=True)
        asar = source / "resources/app.asar"
        asar.write_bytes(b"packaging interface fixture\n")
        asar.chmod(0o644)
        for name in ("metaviewer", "resources/bin/metaviewer-core", "resources/bin/mv-daemon-adapter"):
            shutil.copy2(sys.executable, source / name)
        if wrong_elf:
            with (source / "metaviewer").open("r+b") as binary:
                binary.seek(18)
                binary.write((62 if ARCH == "arm64" else 183).to_bytes(2, "little"))
        return build_app_asset(source, output, arch)

    def installer(self, archive, scratch):
        tar_options = {}
        source = REPO / "scripts/judge/viewpoint-install.py"
        if self.archive == archive:
            release = self.release(source)
            tar_options["tarinfo"] = release.ReleaseTarInfo
        with tarfile.open(archive, "r|gz", **tar_options) as tar:
            for count, info in enumerate(tar, 1):
                self.assertLessEqual(count, 4096, "G01: installer lookup exceeded the member limit")
                if info.name == f"{BUNDLE}/viewpoint-install.py":
                    self.assertTrue(info.isfile())
                    self.assertLessEqual(info.size, WITNESS_CHUNK, "G01: installer exceeds the bootstrap limit")
                    installer = scratch / "viewpoint-install.py"
                    payload = tar.extractfile(info).read(WITNESS_CHUNK)
                    self.assertEqual(len(payload), info.size)
                    if self.archive == archive:
                        self.assertEqual(hashlib.sha256(payload).hexdigest(), sha256(source),
                                         "G01: archive installer differs from the qualification revision")
                    installer.write_bytes(payload)
                    return installer
        self.fail("G01: the release archive does not ship its installer")

    @staticmethod
    def release(installer):
        spec = importlib.util.spec_from_file_location("viewpoint_installer", installer)
        release = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(release)
        return release

    def invoke(self, installer, prefix, command, archive=None, expect=None, *, via_stdin=False):
        argv = [sys.executable, "-I", "-" if via_stdin else str(installer),
                command, "--prefix", str(prefix)]
        if archive is not None:
            argv.append(str(archive))
        result = subprocess.run(
            argv, cwd=installer.parent, env=scratch_env(installer.parent),
            input=installer.read_text() if via_stdin else None,
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0 if expect is None else 1, result.stdout + result.stderr)
        status = json.loads(result.stdout)
        if expect is not None:
            self.assertEqual(status["code"], expect, status)
            self.assertTrue(status["reason"])
            self.assertIn("retry_after", status)
            self.assertTrue(status["next_command"])
        else:
            self.assertTrue(status["ok"], status)
        return status

    def inventory(self, prefix):
        bundle = prefix / BUNDLE
        with (prefix / f"{BUNDLE}.sha256").open() as manifest:
            result = subprocess.run(
                ["/usr/bin/sha256sum", "--strict", "--check", "--quiet"], stdin=manifest,
                cwd=bundle, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(bundle.rglob(".git")))

    def boot(self, prefix, scratch):
        env = scratch_env(scratch)
        Path(env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700)
        env["MV_PACKAGE_SMOKE"] = "1"
        trace = scratch / "files.trace"
        output = scratch / "boot.log"
        errors = scratch / "boot.stderr"
        with output.open("wb") as log, errors.open("wb") as stderr:
            result = subprocess.run(
                ["xvfb-run", "-a", "strace", "-f", "-e", "trace=file", "-o", str(trace),
                 str(prefix / BUNDLE / "metaviewer"), f"--user-data-dir={scratch / 'profile'}"],
                cwd=scratch, env=env, stdout=log, stderr=stderr, timeout=120,
            )
        if result.returncode:
            self.fail(f"Packaged boot rc {result.returncode}")
        for marker in (READY, SMOKE_OK):
            self.assertTrue(contains(output, marker, whole_line=True), marker)
        self.assertFalse(contains(trace, os.fsencode(REPO)))
        self.assertFalse(any(Path(env["XDG_RUNTIME_DIR"]).rglob("*.sock")))
        return SMOKE_OK.decode("ascii")

    def test_archive_lifecycle(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.archive or self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            self.assertEqual(list(scratch.glob(".git")), [])
            status = self.invoke(installer, prefix, "install", archive, via_stdin=True)
            self.assertEqual(status["code"], "INSTALLED")
            self.inventory(prefix)
            original = (prefix / BUNDLE).stat().st_ino
            status = self.invoke(installer, prefix, "install", archive)
            self.assertEqual(status["code"], "REINSTALLED")
            self.assertNotEqual((prefix / BUNDLE).stat().st_ino, original)
            self.assertEqual(self.invoke(installer, prefix, "doctor")["code"], "VERIFIED")
            self.inventory(prefix)
            handshake = self.boot(prefix, scratch) if self.archive else None

            # A cooperative subprocess models installed service residue. Its
            # own /proc entry witnesses both refusal and eventual retirement.
            with subprocess.Popen(["/usr/bin/cat"], cwd=prefix / BUNDLE, stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL) as holder:
                witness = Path(f"/proc/{holder.pid}/cwd")
                self.assertEqual(witness.resolve(strict=True), prefix / BUNDLE)
                self.invoke(installer, prefix, "install", archive, expect="RESIDUAL_SERVICE")
                self.invoke(installer, prefix, "uninstall", expect="RESIDUAL_SERVICE")
                self.assertIsNone(holder.poll())
                self.inventory(prefix)
                holder.stdin.close()
                self.assertEqual(holder.wait(timeout=10), 0)
            self.assertFalse(witness.exists())
            for _ in range(2):
                self.assertEqual(self.invoke(installer, prefix, "uninstall")["code"], "UNINSTALLED")
            self.assertFalse(prefix.exists())
            self.assertFalse(list(scratch.glob(".installed.viewpoint-*")))
        type(self).archive_handshake = handshake

    def test_archive_negative_controls(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            foreign = self.fixture(scratch / "foreign", OTHER_ARCH)
            self.invoke(installer, prefix, "install", foreign, expect="WRONG_ARCHITECTURE")
            mislabeled = self.fixture(scratch / "mislabeled", wrong_elf=True)
            self.invoke(installer, prefix, "install", mislabeled, expect="WRONG_ARCHITECTURE")
            self.assertFalse(prefix.exists())
            self.invoke(installer, prefix, "install", archive)
            original = (prefix / BUNDLE).stat().st_ino
            for mutation, code in (
                ("corrupt", "MANIFEST_MISMATCH"),
                ("missing", "MISSING_ASSET"),
                ("traversal", "INVALID_ARCHIVE"),
            ):
                with self.subTest(mutation=mutation):
                    target = f"{BUNDLE}/resources/app.asar"
                    broken = scratch / f"{mutation}.tar.gz"
                    with tarfile.open(archive) as source, tarfile.open(broken, "w:gz") as dest:
                        for member in source:
                            if mutation == "missing" and member.name == target:
                                continue
                            if mutation == "traversal" and member.name == target:
                                member.name = f"{BUNDLE}/../escape"
                            stream = source.extractfile(member)
                            if mutation == "corrupt" and member.name == target:
                                stream = io.BytesIO(b"!" * member.size)
                            dest.addfile(member, stream)
                    self.invoke(installer, prefix, "install", broken, expect=code)
                    self.assertEqual((prefix / BUNDLE).stat().st_ino, original)
                    self.inventory(prefix)
            self.assertFalse((scratch / "escape").exists())
            (prefix / "unowned").touch()
            self.invoke(installer, prefix, "uninstall", expect="UNOWNED_PREFIX")
            self.assertTrue((prefix / "unowned").is_file())
            (prefix / "unowned").unlink()
            self.invoke(installer, prefix, "uninstall")

    def test_interrupted_reinstall_keeps_existing_assembly(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            self.invoke(installer, prefix, "install", archive)
            original = (prefix / BUNDLE).stat().st_ino
            release = self.release(installer)

            # Inject an interruption inside staging without signaling a host process.
            output = io.StringIO()
            with patch.object(sys, "argv", [str(installer), "install", str(archive), "--prefix", str(prefix)]), \
                 patch.object(release, "extract", side_effect=KeyboardInterrupt), \
                 patch.object(release.signal, "signal"), patch.object(sys, "stdout", output):
                self.assertEqual(release.main(), 1)
            self.assertEqual(json.loads(output.getvalue())["code"], "INSTALL_INTERRUPTED")
            self.assertFalse(list(scratch.glob(".installed.viewpoint-*")))
            self.assertEqual((prefix / BUNDLE).stat().st_ino, original)
            self.inventory(prefix)
            self.invoke(installer, prefix, "install", archive)
            self.invoke(installer, prefix, "uninstall")

    def test_post_exchange_interrupt_rolls_back(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            self.invoke(installer, prefix, "install", archive)
            original = prefix.stat().st_ino
            release = self.release(installer)
            exchange = release.exchange

            def interrupt_after_exchange(first, second):
                exchange(first, second)
                if first == prefix:
                    raise KeyboardInterrupt

            output = io.StringIO()
            with patch.object(sys, "argv", [str(installer), "install", str(archive), "--prefix", str(prefix)]), \
                 patch.object(release, "exchange", side_effect=interrupt_after_exchange), \
                 patch.object(release.signal, "signal"), patch.object(sys, "stdout", output):
                self.assertEqual(release.main(), 1)
            self.assertEqual(json.loads(output.getvalue())["code"], "INSTALL_INTERRUPTED")
            self.assertEqual(prefix.stat().st_ino, original)
            self.assertFalse(list(scratch.glob(".installed.viewpoint-*")))
            self.inventory(prefix)
            self.invoke(installer, prefix, "uninstall")

    def test_failed_rollback_preserves_original_when_owner_cannot_be_written(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            stage = scratch / ".installed.viewpoint-stage"
            self.invoke(installer, prefix, "install", archive)
            original = prefix.stat().st_ino
            release = self.release(installer)
            exchange = release.exchange
            write_text = Path.write_text

            def interrupt_and_fail_reverse(first, second):
                if first == prefix:
                    exchange(first, second)
                    raise KeyboardInterrupt
                raise PermissionError("injected reverse exchange failure")

            def refuse_owner_overwrite(path, *args, **kwargs):
                if path == stage / "owner":
                    raise PermissionError("injected owner marker write failure")
                return write_text(path, *args, **kwargs)

            output = io.StringIO()
            with patch.object(sys, "argv", [str(installer), "install", str(archive), "--prefix", str(prefix)]), \
                 patch.object(release, "exchange", side_effect=interrupt_and_fail_reverse), \
                 patch.object(Path, "write_text", refuse_owner_overwrite), \
                 patch.object(release.signal, "signal"), patch.object(sys, "stdout", output):
                self.assertEqual(release.main(), 1)
            self.assertTrue((stage / "payload").is_dir(), "rollback discarded the original")
            self.assertEqual((stage / "payload").stat().st_ino, original)
            self.assertEqual(json.loads(output.getvalue())["code"], "INSTALL_STATE_UNCERTAIN")
            self.inventory(stage / "payload")
            self.inventory(prefix)
            for command, asset in (("uninstall", None), ("install", archive)):
                self.invoke(installer, prefix, command, asset, expect="INSTALL_STATE_UNCERTAIN")
                self.assertEqual((stage / "payload").stat().st_ino, original)

    def test_unreadable_live_process_refuses_mutation(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            release = self.release(installer)
            readlink = os.readlink
            for error in (PermissionError, FileNotFoundError):
                with self.subTest(error=error):
                    prefix = scratch / error.__name__
                    self.invoke(installer, prefix, "install", archive)
                    original = prefix.stat().st_ino
                    with subprocess.Popen(["/usr/bin/cat"], cwd=prefix / BUNDLE, stdin=subprocess.PIPE,
                                          stdout=subprocess.DEVNULL) as holder:
                        witness = Path(f"/proc/{holder.pid}/cwd")
                        self.assertEqual(witness.resolve(strict=True), prefix / BUNDLE)
                        def unreadable(path, **kwargs):
                            if Path(path) == witness:
                                raise error("injected unreadable live process link")
                            return readlink(path, **kwargs)

                        with patch.object(release.os, "readlink", side_effect=unreadable):
                            with self.assertRaises(release.Refusal) as refused:
                                release.lifecycle("uninstall", prefix, None, BUNDLE,
                                                  183 if ARCH == "arm64" else 62)
                        self.assertEqual(refused.exception.code, "PROCESS_CHECK_INCONCLUSIVE")
                        self.assertEqual(prefix.stat().st_ino, original)
                        self.assertIsNone(holder.poll())
                    self.invoke(installer, prefix, "uninstall")

    def test_archive_metadata_bounds(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            excessive = scratch / "excessive.tar.gz"
            with tarfile.open(excessive, "w:gz", format=tarfile.GNU_FORMAT) as tar:
                for index in range(4097):
                    member = tarfile.TarInfo(f"{BUNDLE}/directory-{index}")
                    member.type = tarfile.DIRTYPE
                    tar.addfile(member)
            self.invoke(installer, prefix, "install", excessive, expect="ARCHIVE_LIMIT")

            with tarfile.open(excessive, "w:gz", format=tarfile.GNU_FORMAT) as tar:
                member = tarfile.TarInfo(f"{BUNDLE}/" + "a" * 2048)
                member.mode = 0o644
                tar.addfile(member, io.BytesIO(b""))
            self.invoke(installer, prefix, "install", excessive, expect="ARCHIVE_LIMIT")

            with tarfile.open(archive) as source, tarfile.open(excessive, "w:gz") as tar:
                for member in source:
                    data = source.extractfile(member)
                    if member.name == f"{BUNDLE}.sha256":
                        payload = b"0" * 64 + b"  " + b"a" * 2048 + b"\n"
                        member.size = len(payload)
                        data = io.BytesIO(payload)
                    tar.addfile(member, data)
            self.invoke(installer, prefix, "install", excessive, expect="MANIFEST_LIMIT")
            self.assertFalse(prefix.exists())
            self.assertFalse(list(scratch.glob(".installed.viewpoint-*")))

    def test_boot_witness_is_read_in_chunks(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            markers = b"METAVIEWER_MAIN_READY\nMETAVIEWER_MAIN_SMOKE_OK\n"
            trace = scratch / "files.trace"

            def fake_boot(argv, **kwargs):
                trace.write_bytes(b"a" * (WITNESS_CHUNK - 1) + checkout_path)
                if "stdout" in kwargs:
                    kwargs["stdout"].write(markers)
                return subprocess.CompletedProcess(argv, 0, markers.decode(), "")

            def reject_whole_trace(path, *args, **kwargs):
                self.assertNotEqual(path, trace, "G01 must not read the entire trace")
                return read_text(path, *args, **kwargs)

            read_text = Path.read_text
            checkout_path = b"/clean"
            with patch.object(subprocess, "run", side_effect=fake_boot), \
                 patch.object(Path, "read_text", reject_whole_trace):
                self.boot(scratch / "installed", scratch)
                (scratch / "runtime").rmdir()
                checkout_path = os.fsencode(REPO)
                with self.assertRaises(AssertionError):
                    self.boot(scratch / "installed", scratch)

    def test_boot_failure_does_not_echo_application_output(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            sentinel = b"G01_SYNTHETIC_PRIVATE_OUTPUT"

            def failed_boot(argv, **kwargs):
                kwargs["stdout"].write(sentinel)
                kwargs["stderr"].write(sentinel)
                return subprocess.CompletedProcess(argv, 7)

            with patch.object(subprocess, "run", side_effect=failed_boot):
                with self.assertRaisesRegex(AssertionError, "Packaged boot rc 7") as failure:
                    self.boot(scratch / "installed", scratch)
            self.assertNotIn(sentinel.decode(), str(failure.exception))

    def test_native_qualification_rejects_foreign_label(self):
        native = Path(f"metaviewer-linux-{ARCH}.tar.gz")
        foreign = Path(f"metaviewer-linux-{OTHER_ARCH}.tar.gz")
        with self.assertRaisesRegex(ValueError, "platform/archive mismatch"):
            qualification(native, OTHER_ARCH)
        with self.assertRaisesRegex(ValueError, "platform/archive mismatch"):
            qualification(foreign, None)

    def test_native_receipt_requires_completed_lifecycle(self):
        skipped_suite = """
import runpy
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

class SkippedLifecycle(unittest.TestCase):
    @unittest.skip("G01 negative control omitted the installed boot")
    def test_archive_lifecycle(self):
        pass

with patch.object(unittest, "main", return_value=SimpleNamespace(
    result=unittest.TextTestRunner().run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SkippedLifecycle)
    )
)):
    runpy.run_path(sys.argv.pop(1), run_name="__main__")
"""
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            receipt = scratch / f"g01-{ARCH}.json"
            result = subprocess.run(
                [sys.executable, "-I", "-c", skipped_suite, __file__, "--archive", str(archive),
                 "--platform", ARCH, "--receipt", str(receipt)],
                cwd=scratch, capture_output=True, text=True, timeout=30,
            )
            self.assertFalse(receipt.exists(), "G01 issued a receipt without an installed boot")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("incomplete native lifecycle evidence", result.stderr)

    def test_unmarked_stage_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            stage = scratch / ".installed.viewpoint-stage"
            stage.mkdir(mode=0o700)
            original = stage.stat().st_ino
            self.invoke(installer, prefix, "uninstall", expect="UNOWNED_PREFIX")
            self.invoke(installer, prefix, "install", archive, expect="UNOWNED_PREFIX")
            self.assertEqual(stage.stat().st_ino, original)
            self.assertFalse(prefix.exists())

    def test_live_marked_stage_without_payload_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            release = self.release(installer)
            prefix = scratch / "installed"
            stage = scratch / ".installed.viewpoint-stage"
            stage.mkdir(mode=0o700)
            marker = stage / "owner"
            marker.write_text(release.STAGING_MARKER, encoding="ascii")
            original = stage.stat().st_ino

            with subprocess.Popen(["/usr/bin/cat"], cwd=stage, stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL) as holder:
                self.assertEqual(Path(f"/proc/{holder.pid}/cwd").resolve(strict=True), stage)
                for command, asset in (("uninstall", None), ("install", archive)):
                    self.invoke(installer, prefix, command, asset, expect="RESIDUAL_SERVICE")
                    self.assertEqual(stage.stat().st_ino, original)
                    self.assertTrue(marker.is_file())
                    self.assertIsNone(holder.poll())
                holder.stdin.close()
                self.assertEqual(holder.wait(timeout=10), 0)
            self.invoke(installer, prefix, "uninstall")
            self.assertFalse(stage.exists())
            self.assertFalse(prefix.exists())

    def test_refusals_offer_executable_recovery(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            foreign = self.fixture(scratch / "foreign", OTHER_ARCH)
            installer = self.installer(archive, scratch)
            prefix = scratch / "prefix with spaces"
            env = {**scratch_env(scratch), "VIEWPOINT_ARCHIVE": str(archive)}

            def recover(status):
                result = subprocess.run(
                    ["/bin/sh", "-c", status["next_command"]], cwd=scratch, env=env,
                    capture_output=True, text=True, timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)["code"], "INSTALLED")
                self.inventory(prefix)
                self.invoke(installer, prefix, "uninstall")

            recover(self.invoke(installer, prefix, "install", expect="ARCHIVE_REQUIRED"))
            recover(self.invoke(installer, prefix, "install", foreign,
                                expect="WRONG_ARCHITECTURE", via_stdin=True))
            recover(self.invoke(installer, prefix, "doctor", expect="NOT_INSTALLED"))
            release = self.release(installer)
            output = io.StringIO()
            with patch.object(sys, "argv", [str(installer), "install", "--prefix", str(prefix), str(archive)]), \
                 patch.object(release.os, "geteuid", return_value=0), \
                 patch.object(release.signal, "signal"), patch.object(sys, "stdout", output):
                self.assertEqual(release.main(), 1)
            root = json.loads(output.getvalue())
            self.assertEqual(root["code"], "ROOT_FORBIDDEN")
            self.assertTrue(root["retry_after"])
            self.assertTrue(root["next_command"].startswith('test "$(id -u)" -ne 0 && '))
            recover(root)

    def test_stdin_recovery_refuses_unusable_archive(self):
        with tempfile.TemporaryDirectory(prefix="vp-g01-") as directory:
            scratch = Path(directory)
            archive = self.fixture(scratch / "fixture")
            installer = self.installer(archive, scratch)
            prefix = scratch / "installed"
            status = self.invoke(installer, prefix, "install", expect="ARCHIVE_REQUIRED",
                                 via_stdin=True)
            missing_member = scratch / "missing installer.tar.gz"
            with tarfile.open(missing_member, "w:gz") as tar:
                tar.addfile(tarfile.TarInfo("unrelated"))
            missing_entry_point = scratch / "missing entry point.tar.gz"
            installer_body, entry_point, _ = installer.read_bytes().partition(
                b'\nif __name__ == "__main__":'
            )
            self.assertTrue(entry_point)
            with tarfile.open(missing_entry_point, "w:gz") as tar:
                member = tarfile.TarInfo(f"{BUNDLE}/viewpoint-install.py")
                member.size = len(installer_body)
                tar.addfile(member, io.BytesIO(installer_body))

            def recover(command, asset):
                return subprocess.run(
                    ["/bin/sh", "-c", command], cwd=scratch,
                    env={**scratch_env(scratch), "VIEWPOINT_ARCHIVE": str(asset)},
                    capture_output=True, text=True, timeout=30,
                )

            for asset in (scratch / "absent.tar.gz", missing_member, missing_entry_point):
                with self.subTest(archive=asset.name):
                    result = recover(status["next_command"], asset)
                    self.assertEqual(result.returncode, 1)
                    refusal = json.loads(result.stdout)
                    self.assertEqual(refusal["code"], "RECOVERY_BOOTSTRAP_FAILED")
                    self.assertTrue(refusal["reason"])
                    self.assertTrue(refusal["retry_after"])
                    self.assertFalse(prefix.exists())
                    retried = recover(refusal["next_command"], archive)
                    self.assertEqual(retried.returncode, 0)
                    self.assertEqual(json.loads(retried.stdout)["code"], "INSTALLED")
                    self.inventory(prefix)
                    self.invoke(installer, prefix, "uninstall")

            prefix.mkdir()
            unowned = prefix / "unowned"
            unowned.touch()
            result = recover(status["next_command"], archive)
            self.assertEqual(result.returncode, 1)
            refusal = json.loads(result.stdout)
            self.assertEqual(refusal["code"], "UNOWNED_PREFIX")
            self.assertTrue(refusal["reason"])
            self.assertTrue(refusal["retry_after"])
            self.assertTrue(refusal["next_command"])
            self.assertTrue(unowned.is_file())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--platform", choices=("x64", "arm64"))
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("-v", "--verbose", action="store_true")
    options = parser.parse_args()
    if options.archive:
        try:
            G01.archive = options.archive.resolve(strict=True)
            native = qualification(G01.archive, options.platform)
            digest = sha256(G01.archive)
        except (OSError, ValueError) as error:
            print(str(error), file=sys.stderr)
            sys.exit(1)
    elif options.platform or options.receipt:
        parser.error("--platform and --receipt require --archive")
    program = unittest.main(argv=[sys.argv[0]], verbosity=2 if options.verbose else 1, exit=False)
    if not program.result.wasSuccessful():
        sys.exit(1)
    if options.archive:
        if program.result.skipped or G01.archive_handshake != SMOKE_OK.decode("ascii"):
            print("G01: incomplete native lifecycle evidence", file=sys.stderr)
            sys.exit(1)
        if sha256(G01.archive) != digest:
            print("G01: archive changed during native qualification", file=sys.stderr)
            sys.exit(1)
        receipt = json.dumps({
            "gate": "G01", **native, "sha256": digest,
            "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
            "tree": subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=REPO, text=True).strip(),
            "handshake": G01.archive_handshake, "cleanup": "verified",
            "negative_controls": "PASS", "tests": program.result.testsRun,
        })
        if options.receipt:
            with options.receipt.open("x", encoding="utf-8") as output:
                output.write(receipt + "\n")
        print(receipt)
    sys.exit(0)
