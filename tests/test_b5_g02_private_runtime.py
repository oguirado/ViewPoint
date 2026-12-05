"""Private G02 entry point and bootstrap pin controls."""

import builtins
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import select
from pathlib import Path
import shutil
import stat
import subprocess
import symtable
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from b5_host_fixtures import (
    require_private_stack,
    require_user_invocation,
    require_user_runtime,
)


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "docs/b5/G02_RUN.sh"
TOOLS = REPO / "daemon-adapter/tools"
SPEC = importlib.util.spec_from_file_location("g02_private_runtime", SCRIPT.with_name("g02_private_runtime.py"))

SCOPED_CUSTODY_CONTROL = r"""
import os
from pathlib import Path
import select
import subprocess
import sys
from tools.vp_fc_custody import HostDeskFence, host_pid_visibility

source, runtime, unit = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(source.parent))
import g02_private_runtime as bootstrap

desks = bootstrap.delegated_desks(unit)
state = runtime / "fences"
state.mkdir(mode=0o700)
factory = getattr(bootstrap, "scoped_desk_fence", None)
fence = factory(HostDeskFence, state, desks, runtime) if factory else HostDeskFence(state, desks, runtime)
bootstrap.require_host_custody(fence, host_pid_visibility, runtime, runtime)

holder = '''
import ctypes
import os
from pathlib import Path
import sys

scope, probe, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
(scope / "cgroup.procs").write_text(str(os.getpid()))
fd = os.open(probe, os.O_RDONLY | os.O_CLOEXEC)
libc = ctypes.CDLL(None, use_errno=True)
if mode == "maps":
    libc.mmap.restype = ctypes.c_void_p
    address = libc.mmap(None, 1, 1, 2, fd, 0)
    if address == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_errno(), "mmap")
    os.close(fd)
elif mode == "denied":
    assert libc.prctl(4, 0, 0, 0, 0) == 0
os.write(1, b"1")
os.read(0, 1)
if mode == "maps":
    assert libc.munmap(ctypes.c_void_p(address), 1) == 0
else:
    os.close(fd)
'''
root = desks / "probe.scope"
root.mkdir()
nested = root / "nested"
nested.mkdir()
runner = desks.parent / "runner"
try:
    # `runner` is the neighbouring leaf the custodian itself lives in, so a
    # holder there is still inside the custody domain: a live descriptor or
    # mapping must be observed, unreadable access must stay unproved, and only
    # a process that holds something else may report clear.
    cases = [("fd", nested, True, "fd"), ("maps", nested, True, "maps"),
             ("denied", nested, True, "unknown"),
             ("fd", runner, False, "clear"),
             ("fd", runner, True, "fd"), ("maps", runner, True, "maps"),
             ("denied", runner, True, "unknown")]
    for mode, scope, holds, expected in cases:
        probe = runtime / "overlay"
        probe.write_bytes(b"x")
        info = probe.stat()
        targets = {(info.st_dev, info.st_ino)}
        holder_path = probe if holds else runtime / "unrelated"
        holder_path.touch()
        with subprocess.Popen([sys.executable, "-B", "-c", holder, str(scope), str(holder_path), mode],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                assert select.select([child.stdout], [], [], 5)[0] and child.stdout.read(1) == b"1"
                probe.unlink()
                observed = fence.observer.inspect(targets)
                if expected in ("fd", "maps"):
                    assert observed == {"state": "held", "pid": child.pid, "source": expected,
                                        "device": info.st_dev, "inode": info.st_ino}, observed
                elif expected == "unknown":
                    assert observed == {"state": "unknown", "errno": 13}, observed
                    assert fence._inodes_referenced(targets)
                else:
                    assert observed == {"state": "clear"}, observed
            finally:
                child.communicate(b"1", timeout=10)
            assert child.returncode == 0
        assert fence.observer.inspect(targets) == {"state": "clear"}
finally:
    nested.rmdir()
    root.rmdir()

probe = runtime / "custodian-overlay"
with probe.open("xb") as stream:
    info = os.fstat(stream.fileno())
    targets = {(info.st_dev, info.st_ino)}
    probe.unlink()
    observed = fence.observer.inspect(targets)
    assert observed == {"state": "held", "pid": os.getpid(), "source": "fd",
                        "device": info.st_dev, "inode": info.st_ino}, observed
assert fence.observer.inspect(targets) == {"state": "clear"}

namespace = r'''
from pathlib import Path
from tools.vp_fc_custody import host_pid_visibility
from g02_private_runtime import Refusal, require_host_custody

class Fence:
    proc = Path("/proc")

    def __getattr__(self, name):
        raise AssertionError("namespace validation must precede the scan")

directory = Path(__import__("sys").argv[1])
directory.mkdir()
try:
    require_host_custody(Fence(), host_pid_visibility, directory, directory)
except Refusal as error:
    assert error.code == "G02_CUSTODY_VISIBILITY_UNPROVED"
else:
    raise AssertionError("PID-isolated procfs passed the host namespace gate")
'''
subprocess.run(["unshare", "-Urpf", "--mount-proc", sys.executable, "-B", "-c", namespace,
                str(runtime / "namespace-negative")],
               env={**os.environ, "PYTHONPATH": str(source.parent) + ":" + os.environ["PYTHONPATH"]},
               timeout=10, check=True)
"""


class PrivateEntryTests(unittest.TestCase):
    def load_bootstrap(self):
        module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(module)
        return module

    def receipt_checkout(self, outer):
        scripts = outer / "checkout/docs/b5"
        scripts.mkdir(parents=True)
        runner = Path(shutil.copyfile(SCRIPT, scripts / SCRIPT.name))
        shutil.copyfile(SCRIPT.with_name("g02_private_runtime.py"), scripts / "g02_private_runtime.py")
        stack = outer / "b5-private-stack"
        pins = stack / "layer-proof-1202-head"
        pins.mkdir(parents=True)
        (pins / "setup.json").write_text("{}", encoding="utf-8")
        (stack / "receipts").mkdir()
        return runner, stack

    def test_runner_dispatches_private_mode_and_refuses_duplicate_lanes(self):
        result = subprocess.run(["bash", str(SCRIPT), "--private", "cli", "cli"],
                                capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(result.returncode, 1)
        refusal = json.loads(result.stderr)
        self.assertEqual(refusal["code"], "G02_ATTACHMENT_INCOMPLETE")
        self.assertIsNone(refusal["retry_after"])
        self.assertEqual(refusal["next_command"]["argv"], ["bash", str(SCRIPT), "--private", "cli"])

    def test_private_help_and_unknown_lanes_stay_inside_the_refusal_boundary(self):
        for argv in (["--help"], ["--bogus"], ["cli", "--help"], ["bogus"]):
            with self.subTest(argv=argv):
                result = subprocess.run(["bash", str(SCRIPT), "--private", *argv],
                                        capture_output=True, text=True, timeout=15, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("usage:", result.stderr)
                refusal = json.loads(result.stderr)
                self.assertEqual(refusal["code"], "G02_ATTACHMENT_INCOMPLETE")
                self.assertIsNone(refusal["retry_after"])
                self.assertEqual(refusal["next_command"]["argv"], ["bash", str(SCRIPT), "--private", "cli"])

    def test_private_preflight_binds_the_owned_unit_revision_and_profile(self):
        bootstrap = self.load_bootstrap()
        unit = "b5-g02-01234567.service"
        enrollment = bootstrap.memory_enrollment()
        private = bootstrap.preflight_for(unit, enrollment["profile_sha256"]).decode()
        original = bootstrap.PREFLIGHT.read_text(encoding="utf-8")
        changes = [(old, new) for old, new in zip(original.splitlines(), private.splitlines(), strict=True)
                   if old != new]
        self.assertEqual(changes, [
            ('UNIT = "vp-fcbootl-next.service"', f"UNIT = {unit!r}"),
            ("TOOLS_REVISION = REL3_REVISION", f"TOOLS_REVISION = {bootstrap.TOOLS_REVISION!r}"),
            ('DESK_PROFILE_SHA256 = "3e89a2776149e955d5395a3beb635917c2b04256598750b7420ec2a054db5895"',
             f"DESK_PROFILE_SHA256 = {enrollment['profile_sha256']!r}"),
        ])

    def test_tools_archive_mismatch_is_refused_before_extraction(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            archive = directory / "tools.tar"
            archive.write_bytes(b"Unqualified Tools bytes")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.tools_export(archive, directory)
            self.assertEqual(failure.exception.code, "TOOLS_NEXT_PIN_MISMATCH")
            self.assertFalse(any((directory / "tools-export").iterdir()))

    def test_authority_persists_archive_refusal_before_bind(self):
        with tempfile.TemporaryDirectory() as scratch:
            runner, stack = self.receipt_checkout(Path(scratch))
            receipt, runtime = stack / "receipts/g02-abcdefgh", stack / "runtime"
            receipt.mkdir(mode=0o700)
            runtime.mkdir()
            (stack / "tools-8a00cea.tar").write_bytes(b"Unqualified Tools bytes")
            result = subprocess.run(
                [sys.executable, "-B", str(runner.with_name("g02_private_runtime.py")),
                 "authority", str(stack), str(receipt), "b5-g02-01234567.service", "cli"],
                env={**os.environ, "G02_RUNTIME_ROOT": str(runtime)}, capture_output=True,
                text=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 1)
            refused = json.loads(result.stderr)
            recorded = json.loads((receipt / "preflight-refusal.json").read_bytes())
            self.assertEqual(refused["code"], "TOOLS_NEXT_PIN_MISMATCH")
            self.assertEqual(recorded["code"], refused["code"])
            self.assertEqual(recorded["next_command"], refused["next_command"])
            diagnostic = receipt / "authority-failure-verify_tools_archive.json"
            self.assertEqual(json.loads(diagnostic.read_bytes()), refused)
            self.assertEqual(stat.S_IMODE(diagnostic.stat().st_mode), 0o600)
            self.assertEqual(refused["failure_stage"], "verify_tools_archive")
            self.assertNotIn("Unqualified Tools bytes", result.stderr)
            self.assertIn("reason", refused)
            self.assertIn("retry_after", refused)
            self.assertIsNone(recorded["run"])
            self.assertEqual([path.name for path in runtime.iterdir()], ["tools-export"])
            status = subprocess.run(refused["next_command"]["argv"], capture_output=True,
                                    text=True, timeout=15, check=False)
            self.assertEqual(status.returncode, 0, status.stderr)
            settled = json.loads(status.stdout)
            self.assertEqual((settled["receipts"], settled["custody"], settled["settled"]),
                             (str(receipt), "none", True))

    def test_private_attach_record_is_bound_to_the_emitted_session(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            env = dict.fromkeys(bootstrap.ATTACH_KEYS, "private value")

            class Wire:
                @staticmethod
                def canonical(data):
                    return json.dumps(data).encode()

            previous = os.umask(0o000)
            try:
                bootstrap.publish_attach(directory, env, Wire)
            finally:
                os.umask(previous)
            session = json.loads(Path(env["VP_MCP_SESSION"]).read_text(encoding="utf-8"))
            attach = Path(session["attach_env"])
            self.assertEqual(stat.S_IMODE(attach.stat().st_mode), 0o600)
            self.assertIn("MV_AGENT='private value'", attach.read_text(encoding="utf-8"))
            self.assertEqual(session["repo"], str(REPO))

    def test_the_private_unit_discovers_ocr_without_an_operator_value(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            ocr = Path(scratch) / "tesseract"
            ocr.write_text("#!/bin/sh\n", encoding="utf-8")
            commands = []

            def capture(command, unit, *, timeout):
                commands.append(command)
                return 0

            with patch.dict(os.environ):
                os.environ.pop("G02_OCR", None)
                with patch.object(bootstrap.shutil, "which", return_value=str(ocr)):
                    bootstrap.wait_unit = capture
                    rc = bootstrap.transient("b5-g02-01234567-cli.service", Path("/stack"), Path("/receipt"),
                                             Path("/run/user/1000/b5-g02-01234567"), "core",
                                             ["b5-g02-01234567.service", "cli"],
                                             log=Path("/receipt/private-stack.log"))
                    bootstrap.transient("b5-g02-01234567.service", Path("/stack"), Path("/receipt"),
                                        Path("/run/user/1000/b5-g02-01234567"), "authority",
                                        ["b5-g02-01234567.service", "cli"],
                                        log=Path("/receipt/private-stack.log"))
        self.assertEqual(rc, 0)
        self.assertIn(f"--setenv=G02_OCR={ocr}", commands[0])
        self.assertIn("PrivateTmp=yes", commands[0])
        self.assertIn("TemporaryFileSystem=/dev/shm:size=12G,mode=1777", commands[0])
        self.assertIn("Delegate=yes", commands[1])
        for command in commands:
            self.assertIn("StandardError=journal", command)
        for prefix in ("PrivatePIDs=", "ProtectProc=", "ProcSubset=", "PrivateUsers=", "PrivateTmp=", "TemporaryFileSystem="):
            self.assertFalse(any(arg.startswith(prefix) for arg in commands[1]), prefix)

    def test_a_missing_ocr_refuses_before_a_unit_starts(self):
        bootstrap = self.load_bootstrap()
        commands = []
        bootstrap.wait_unit = lambda *args, **kwargs: commands.append(args) or 0
        with patch.dict(os.environ):
            os.environ.pop("G02_OCR", None)
            with patch.object(bootstrap.shutil, "which", return_value=None):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.transient("b5-g02-01234567.service", Path("/stack"), Path("/receipt"),
                                        Path("/run/user/1000/b5-g02-01234567"), "authority",
                                        ["b5-g02-01234567.service", "cli"],
                                        log=Path("/receipt/private-stack.log"))
        self.assertEqual(failure.exception.code, "G02_ATTACHMENT_INCOMPLETE")
        self.assertEqual(commands, [])

    def test_the_outer_refusal_preserves_lane_facts_without_exporting_dead_authority(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            receipt = Path(scratch)
            run_id = "a" * 32
            record = {"lane": "cli", "run": run_id, "lane_code": "CAPACITY_BELOW_FLOOR",
                      "next_command": {"argv": ["driver", "--stop"], "scope": "current_lane"}}
            (receipt / "terminal-refusal.json").write_text(json.dumps(record), encoding="utf-8")
            facts = bootstrap.terminal_refusal(receipt)
            self.assertEqual(facts, {"lane": "cli", "run": run_id, "lane_code": "CAPACITY_BELOW_FLOOR"})
            error = bootstrap.Refusal("G02_AUTHORITY_UNSETTLED", "refused", receipts=str(receipt),
                                      settled=False, **facts)
            document = bootstrap.refusal_document(error, ["cli"])
            self.assertEqual(document["run"], run_id)
            self.assertEqual(document["retry_on"], "original_custody_evidence_changed")
            self.assertEqual(document["next_command"]["argv"], [
                "bash", str(bootstrap.RUNNER), "--private", "--status", str(receipt),
            ])
            qualified = bootstrap.refusal_document(bootstrap.Refusal("G02_ATTACHMENT_INCOMPLETE", "no attach"), ["cli"])
            self.assertEqual(qualified["retry_on"], "qualified_evidence_changed")
            self.assertEqual(qualified["next_command"]["argv"], ["bash", str(bootstrap.RUNNER), "--private", "cli"])

    def test_the_profile_pins_are_the_measured_seed_and_candidate(self):
        bootstrap = self.load_bootstrap()
        self.assertEqual(bootstrap.PROFILE_SEED_SHA256,
                         "942363a2ecc10ae2a5b97c5fca7fd430df97e166cbcf2b0dc559fc8e735f8145")
        spec = importlib.util.spec_from_file_location("preflight_pin", TOOLS / "b5_desk_preflight.py")
        preflight = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(preflight)
        self.assertEqual(preflight.DESK_PROFILE_SHA256,
                         "3e89a2776149e955d5395a3beb635917c2b04256598750b7420ec2a054db5895")

    def test_a_profile_that_differs_from_its_pin_is_refused(self):
        bootstrap = self.load_bootstrap()
        seed, candidate = "1" * 64, "2" * 64
        measured = {"baseline_profile_jcs_sha256": seed, "candidate_profile_jcs_sha256": candidate}
        self.assertIsNone(bootstrap.require_profile_pins(measured, seed, candidate))
        for field in ("baseline_profile_jcs_sha256", "candidate_profile_jcs_sha256"):
            with self.subTest(field=field):
                changed = {**measured, field: "3" * 64}
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.require_profile_pins(changed, seed, candidate)
                self.assertEqual(failure.exception.code, "DESK_PROFILE_UNQUALIFIED")

    def test_measured_memory_couples_the_guest_profile_and_guardian(self):
        bootstrap = self.load_bootstrap()
        enrollment = bootstrap.memory_enrollment()
        guard = {"memory_high": 6 * bootstrap.GIB, "memory_max": 8 * bootstrap.GIB, "memory_swap_max": 0}
        profile = {"resources": {"vcpu": 4}}
        candidate, guardian = bootstrap.memory_profile(profile, guard, enrollment)
        cap = candidate["resources"]["memory_max_bytes"]
        self.assertEqual(cap, bootstrap.memory_reservation(enrollment))
        self.assertEqual(cap, guardian["memory_max"])
        self.assertEqual(candidate["resources"]["guest_memory_mib"], enrollment["guest_memory_mib"])
        self.assertEqual(candidate["resources"]["vcpu"], 4)
        self.assertEqual(guardian["memory_swap_max"], 0)
        self.assertGreaterEqual(cap, enrollment["peak_bytes"] + enrollment["margin_bytes"])
        self.assertLess(cap, guard["memory_max"])
        self.assertGreater(guardian["memory_high"], 0)
        self.assertLess(guardian["memory_high"], guardian["memory_max"])
        changed = {**enrollment, "peak_bytes": guard["memory_max"]}
        with self.assertRaises(bootstrap.Refusal) as failure:
            bootstrap.memory_profile(profile, guard, changed)
        self.assertEqual(failure.exception.code, "DESK_PROFILE_UNQUALIFIED")

    def test_capacity_refuses_below_the_floor_plus_reservation(self):
        bootstrap = self.load_bootstrap()
        reserve = bootstrap.memory_reservation(bootstrap.memory_enrollment())
        boundary = (bootstrap.FLOOR + reserve) // 1024
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            sample = directory / "meminfo"
            sample.write_text(f"MemAvailable: {boundary} kB\n", encoding="ascii")
            self.assertEqual(bootstrap.capacity(reservation=reserve, meminfo=sample),
                             boundary * 1024)
            sample.write_text(f"MemAvailable: {boundary - 1} kB\n", encoding="ascii")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.capacity(reservation=reserve, meminfo=sample)
            self.assertEqual(failure.exception.code, "CAPACITY_BELOW_FLOOR")
            self.assertEqual(failure.exception.facts["reservation_bytes"], reserve)

    def test_capacity_stops_at_the_host_safety_limit(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            sample = directory / "meminfo"
            boundary = 25 * bootstrap.GIB // 1024
            sample.write_text(f"MemAvailable: {boundary} kB\n", encoding="ascii")
            self.assertEqual(bootstrap.capacity(meminfo=sample), boundary * 1024)
            sample.write_text(f"MemAvailable: {boundary - 1} kB\n", encoding="ascii")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.capacity(meminfo=sample)
            self.assertEqual(failure.exception.code, "G02_HOST_LIMIT")

    def test_capacity_refuses_a_sample_without_a_memavailable_line(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            meminfo = Path(scratch) / "meminfo"
            for name, text in (("empty", ""), ("other-keys", "MemTotal: 1024 kB\nMemFree: 512 kB\n"),
                               ("unparsable", "MemAvailable: plenty kB\n")):
                with self.subTest(case=name):
                    meminfo.write_text(text, encoding="ascii")
                    with self.assertRaises(bootstrap.Refusal) as failure:
                        bootstrap.capacity(meminfo=meminfo)
                    self.assertEqual(failure.exception.code, "G02_HOST_LIMIT")
            meminfo.unlink()
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.capacity(meminfo=meminfo)
        self.assertEqual(failure.exception.code, "G02_HOST_LIMIT")

    def test_the_qualification_gate_accepts_the_pinned_memory_enrollment(self):
        bootstrap = self.load_bootstrap()
        with patch.object(sys, "path", list(sys.path)):
            sys.path[:0] = bootstrap.pythonpath(Path("/nonexistent")).split(os.pathsep)
            import b5_qualification as qualification
            import qemu_desk_launch as qdl
        enrollment = bootstrap.memory_enrollment()
        seed = qualification.preflight.DESK_PROFILE_SHA256
        self.assertEqual(qualification.qualified_profiles(),
                         frozenset({seed, enrollment["profile_sha256"]}))
        self.assertNotEqual(seed, enrollment["profile_sha256"])
        with tempfile.TemporaryDirectory() as scratch:
            stale = Path(scratch) / "notepad-vm-memory.json"
            original = bootstrap.PROFILE_MEMORY.read_bytes()
            old_pin = enrollment["profile_sha256"].encode("ascii")
            stale.write_bytes(original.replace(old_pin, b"0" * len(old_pin), 1))
            with patch.object(qualification, "MEMORY_ENROLLMENT_PATH", stale):
                with self.assertRaises(qdl.LaunchRefusal) as failure:
                    qualification.qualified_profiles()
        self.assertEqual(failure.exception.reply["code"], "DESK_IMAGE_UNVERIFIED")

    def test_capacity_refuses_a_filesystem_without_allocatable_blocks(self):
        bootstrap = self.load_bootstrap()
        proc = Path("/proc")
        self.assertEqual(os.statvfs(proc).f_blocks, 0)
        with tempfile.TemporaryDirectory() as scratch:
            meminfo = Path(scratch) / "meminfo"
            meminfo.write_text("MemAvailable: 52428800 kB\n", encoding="ascii")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.capacity(meminfo=meminfo, shm=proc)
        self.assertEqual(failure.exception.code, "G02_HOST_LIMIT")

    def test_read_and_hash_refuse_a_fifo_without_consuming_it(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            fifo = Path(scratch) / "fifo"
            os.mkfifo(fifo)
            for reader in (bootstrap.read_bounded, bootstrap.sha):
                with self.subTest(reader=reader.__name__), self.assertRaises(bootstrap.Refusal) as failure:
                    reader(fifo)
                self.assertEqual(failure.exception.code, "G02_PREFLIGHT_UNVERIFIED")

    def test_enrolled_contract_path_requires_matching_worktree_bytes(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            enrolled, worktree = (Path(scratch).resolve() / name for name in ("enrolled", "worktree"))
            for root in (enrolled, worktree):
                directory = root / "contracts/v0.2"
                directory.mkdir(parents=True)
                (directory / "sample.schema.json").write_bytes(b"{}\n")
            setup = {"source_root": str(enrolled)}
            self.assertEqual(bootstrap.qualified_contracts(setup, worktree), enrolled / "contracts/v0.2")
            (worktree / "contracts/v0.2/sample.schema.json").write_bytes(b"{}")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.qualified_contracts(setup, worktree)
            self.assertEqual(failure.exception.code, "DESK_RUNTIME_UNVERIFIED")

    def test_computer_use_preflight_binds_xdg_runtime_and_refuses_a_shared_replacement(self):
        bootstrap = self.load_bootstrap()
        with (tempfile.TemporaryDirectory() as launcher,
              tempfile.TemporaryDirectory() as shared,
              tempfile.TemporaryDirectory(dir=REPO) as evidence,
              patch.object(sys, "path", list(sys.path))):
            planner = Path("/bin/sh").resolve(strict=True)
            settings = {"G02_CU_VM_GOAL": "write the word ALFA in the editor and save",
                        "G02_CU_VM_EVIDENCE": evidence, "G02_CU_VM_MUSE": str(planner),
                        "XDG_RUNTIME_DIR": launcher}
            with patch.dict(os.environ, settings):
                self.assertEqual(bootstrap.computer_use_config()["launcher"], launcher)
                Path(shared).chmod(0o770)
                with patch.dict(os.environ, {"XDG_RUNTIME_DIR": shared}):
                    with self.assertRaises(bootstrap.Refusal) as failure:
                        bootstrap.computer_use_config()
            self.assertEqual(failure.exception.code, "CU_VM_PREFLIGHT_UNVERIFIED")

    def test_prepare_verifies_the_durable_package_and_rejects_a_different_image(self):
        bootstrap = self.load_bootstrap()
        stack = require_private_stack(self, bootstrap, REPO)
        with (tempfile.TemporaryDirectory() as scratch,
              patch.object(sys, "path", list(sys.path)),
              contextlib.redirect_stdout(io.StringIO())):
            receipt = Path(scratch)
            reservation = bootstrap.prepare(stack, receipt)
            import b5_qualification as qualification
            import qemu_desk_launch as qdl

            setup_path = receipt / "setup.json"
            setup = qdl.decode(bootstrap.read_bounded(setup_path))
            contracts = Path(setup["source_root"]) / "contracts/v0.2"
            env = qdl.LaunchEnv(setup_path=setup_path, contracts_dir=contracts)
            measured = qdl.measure_notepad_vm_profile(env=env, guardian_path=receipt / "guardian.json",
                                                      profile_path=receipt / "profile.json")
            pin = bootstrap.memory_enrollment()["profile_sha256"]
            qualification.verify_package_closure(measured, profile_sha256=pin)
            self.assertEqual(measured["candidate_profile"]["resources"]["memory_max_bytes"], reservation)
            replacement = "sha256:" + "a" * 64
            with self.assertRaises(qdl.LaunchRefusal) as failure:
                qualification.verify_package_closure({**measured, "image_id": replacement}, profile_sha256=pin)
            self.assertEqual(failure.exception.reply["code"], "DESK_IMAGE_UNVERIFIED")

    def test_active_invocation_rejects_a_stale_id_for_the_live_user_scope(self):
        bootstrap = self.load_bootstrap()
        spec = importlib.util.spec_from_file_location("scope_preflight", TOOLS / "b5_desk_preflight.py")
        preflight = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(preflight)
        unit = Path(Path("/proc/self/cgroup").read_text(encoding="ascii").strip()).name
        if not unit.endswith(".scope") or preflight.active_invocation(unit) is None:
            self.skipTest("An active systemd user scope is required")
        invocation, _ = preflight.active_invocation(unit)
        bootstrap.require_invocation(unit, invocation, preflight.active_invocation)
        stale = ("b" if invocation[0] == "a" else "a") + invocation[1:]
        with self.assertRaises(bootstrap.Refusal) as failure:
            bootstrap.require_invocation(unit, stale, preflight.active_invocation)
        self.assertEqual(failure.exception.code, "TOOLS_NEXT_INVOCATION_CHANGED")

    def test_the_reconciliation_checks_actual_systemd_unit_state(self):
        require_user_invocation(self)
        bootstrap = self.load_bootstrap()
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        argv = ["systemd-run", "--user", "--wait", "--collect", "--pipe", "--quiet",
                f"--unit={unit}", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                "sh", "-c", "echo ready; read -r done"]
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as owner:
            try:
                self.assertTrue(select.select([owner.stdout], [], [], 5)[0])
                self.assertEqual(owner.stdout.readline(), b"ready\n")
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.quiescent_unit(unit)
            finally:
                _, stderr = owner.communicate(b"\n", timeout=5)
        self.assertEqual(owner.returncode, 0, stderr)
        self.assertEqual(failure.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
        self.assertEqual(failure.exception.facts["unit"], unit)
        self.assertEqual(failure.exception.facts["state"], "loaded/active")
        self.assertTrue(bootstrap.wait_for_quiescent_unit(unit))
        self.assertEqual(bootstrap.quiescent_unit(f"b5-g02-{os.urandom(4).hex()}.service"), "not-found/inactive")

    def test_a_stopped_loaded_service_with_an_invocation_is_quiescent(self):
        require_user_invocation(self)
        bootstrap = self.load_bootstrap()
        for unit in ("ssh-agent.service", "session-migration.service"):
            result = subprocess.run(
                ["systemctl", "--user", "show", "-p", "LoadState", "-p", "ActiveState",
                 "-p", "InvocationID", unit], capture_output=True, text=True, timeout=5, check=True)
            fields = dict(line.split("=", 1) for line in result.stdout.splitlines())
            if fields["LoadState"] == "loaded" and fields["ActiveState"] == "inactive" and fields["InvocationID"]:
                self.assertEqual(bootstrap.quiescent_unit(unit), "loaded/inactive")
                return
        self.skipTest("No stopped loaded user service with a historical invocation")

    def test_collection_wait_observes_a_live_unit_then_its_exit(self):
        require_user_invocation(self)
        bootstrap = self.load_bootstrap()
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        argv = ["systemd-run", "--user", "--wait", "--collect", "--pipe", "--quiet",
                f"--unit={unit}", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                "sh", "-c", "echo ready; read -r done"]
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as owner:
            try:
                self.assertTrue(select.select([owner.stdout], [], [], 5)[0])
                self.assertEqual(owner.stdout.readline(), b"ready\n")
                self.assertFalse(bootstrap.wait_for_quiescent_unit(unit, timeout=0.1))
                release = threading.Timer(0.25, owner.stdin.close)
                release.start()
                try:
                    self.assertTrue(bootstrap.wait_for_quiescent_unit(unit))
                finally:
                    release.join()
                self.assertEqual(owner.wait(timeout=5), 1)
            finally:
                owner.stdin.close()
                owner.wait(timeout=5)

    def test_an_absent_runtime_does_not_create_a_cleanup_witness(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            receipt = Path(scratch)
            self.assertFalse(bootstrap.clean_runtime(receipt, receipt / "runtime", {
                "unit": "b5-g02-abcdef12.service"}))
            self.assertFalse((receipt / "runtime-cleaned.json").exists())

    def test_an_incumbent_socket_is_not_a_candidate_endpoint(self):
        bootstrap = self.load_bootstrap()
        root = Path("/run/user") / str(os.getuid()) / "viewpoint-tools"
        for name in ("fcbootl.sock", "fcbootl-next.sock"):
            with self.subTest(name=name), self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.reconcile_incumbent(root / name)
            self.assertEqual(failure.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
            self.assertEqual(failure.exception.facts["socket"], str(root / name))

    def test_candidate_claim_fences_live_and_collected_unsettled_authorities(self):
        bootstrap = self.load_bootstrap()
        require_private_stack(self, bootstrap, REPO)
        require_user_invocation(self)
        bootstrap.capacity(reservation=0)
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        absent = f"b5-g02-{os.urandom(4).hex()}.service"
        control = """
import json
import os
from pathlib import Path
import sys
import g02_private_runtime as bootstrap

receipt, unit, absent = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
bootstrap.INCUMBENT_UNITS = (absent,)
invocation = os.environ["INVOCATION_ID"]
start = {"unit": unit}
bootstrap.write(receipt / "authority-start.json", json.dumps(start).encode())
bootstrap.candidate_admission(receipt.parent, receipt, unit, invocation,
                              reservation=0, endpoint=receipt / "candidate.sock")
bootstrap.write(receipt / "authority-serving.json", json.dumps({**start, "invocation_id": invocation}).encode())
print(invocation, flush=True)
sys.stdin.buffer.read(1)
os._exit(9)
"""
        with tempfile.TemporaryDirectory() as scratch:
            receipts = Path(scratch)
            first, second = receipts / "g02-aaaaaaaa", receipts / "g02-bbbbbbbb"
            first.mkdir(mode=0o700)
            second.mkdir(mode=0o700)
            bootstrap.INCUMBENT_UNITS = (absent,)
            argv = ["systemd-run", "--user", "--wait", "--collect", "--pipe", f"--unit={unit}",
                    "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
                    f"--setenv=PYTHONPATH={Path(SPEC.origin).parent}",
                    sys.executable, "-B", "-c", control, str(first), unit, absent]
            args = (receipts, second, "b5-g02-abcdef12.service", "b" * 32)
            kwargs = {"reservation": 0, "endpoint": second / "candidate.sock"}
            with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as owner:
                try:
                    self.assertTrue(select.select([owner.stdout], [], [], 10)[0])
                    invocation = owner.stdout.readline().decode().strip()
                    self.assertRegex(invocation, r"^[a-f0-9]{32}$")
                    with self.assertRaises(bootstrap.Refusal) as live:
                        bootstrap.candidate_admission(*args, **kwargs)
                    self.assertEqual(live.exception.facts["unit"], unit)
                    self.assertEqual(live.exception.facts["holder_receipt"], str(first))
                    self.assertEqual(live.exception.facts["invocation_id"], invocation)
                finally:
                    owner.communicate(b"x", timeout=10)
            self.assertEqual(owner.returncode, 9)
            deadline = time.monotonic() + 5
            while True:
                try:
                    bootstrap.quiescent_unit(unit)
                    break
                except bootstrap.Refusal:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            with self.assertRaises(bootstrap.Refusal) as retained:
                bootstrap.candidate_admission(*args, **kwargs)
            self.assertEqual(retained.exception.facts, live.exception.facts)
            claim = receipts / ".g02-admission/active.json"
            self.assertEqual(json.loads(claim.read_bytes())["receipt"], first.name)

            binding = {"unit": unit, "invocation_id": invocation}
            (first / "authority-outcome.json").write_text(json.dumps({
                **binding, "settled": True, "open_runs": 0, "reserved_kib": 0, "reservations": 0}))
            (first / "runtime-cleaned.json").write_text(json.dumps({"unit": unit}))
            with self.assertRaises(bootstrap.Refusal):
                bootstrap.candidate_admission(*args, **kwargs)
            (first / "admission-desks-empty.json").write_text(json.dumps({**binding, "populated": 1}))
            with self.assertRaises(bootstrap.Refusal):
                bootstrap.candidate_admission(*args, **kwargs)
            (first / "admission-desks-empty.json").write_text(json.dumps({**binding, "populated": 0}))
            bootstrap.candidate_admission(*args, **kwargs)
            self.assertEqual(json.loads(claim.read_bytes())["receipt"], second.name)
            takeover = json.loads((second / "admission-takeover.json").read_bytes())
            self.assertEqual((takeover["unit"], takeover["invocation_id"], takeover["receipt"]),
                             (unit, invocation, first.name))

    def test_a_prior_claim_with_a_retained_runtime_is_not_closed(self):
        bootstrap = self.load_bootstrap()
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        absent = f"b5-g02-{os.urandom(4).hex()}.service"
        invocation = "a" * 32
        binding = {"unit": unit, "invocation_id": invocation}
        with tempfile.TemporaryDirectory() as scratch:
            receipts = Path(scratch)
            first, second = receipts / "g02-aaaaaaaa", receipts / "g02-bbbbbbbb"
            for directory in (first, second):
                directory.mkdir(mode=0o700)
            bootstrap.INCUMBENT_UNITS = (absent,)
            bootstrap.write(first / "authority-start.json", json.dumps({"unit": unit}).encode())
            bootstrap.write(first / "authority-serving.json", json.dumps(binding).encode())
            bootstrap.write(first / "authority-outcome.json", json.dumps(
                {**binding, "settled": True, "reservations": 0, "reserved_kib": 0, "open_runs": 0}).encode())
            bootstrap.write(first / "runtime-cleaned.json", json.dumps({"unit": unit}).encode())
            bootstrap.write(first / "admission-desks-empty.json", json.dumps({**binding, "populated": 0}).encode())
            bootstrap.write(first / "cleanup-incomplete.json", json.dumps({"runtime": "/run/user/x"}).encode())
            (receipts / ".g02-admission").mkdir(mode=0o700)
            bootstrap.write(receipts / ".g02-admission/active.json",
                            json.dumps({**binding, "receipt": first.name}).encode())
            with self.assertRaises(bootstrap.Refusal) as retained:
                bootstrap.candidate_admission(receipts, second, "b5-g02-abcdef12.service", "b" * 32,
                                              reservation=0, endpoint=second / "candidate.sock")
            self.assertEqual(retained.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
            self.assertEqual(retained.exception.facts["holder_receipt"], str(first))
            claim = json.loads((receipts / ".g02-admission/active.json").read_bytes())
            self.assertEqual(claim["receipt"], first.name)

    def test_a_served_authority_closes_only_after_its_launcher_cleaned_up(self):
        bootstrap = self.load_bootstrap()
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        invocation = "a" * 32
        owner = {"unit": unit, "invocation_id": invocation, "receipt": "g02-aaaaaaaa"}
        with tempfile.TemporaryDirectory() as scratch:
            receipt = Path(scratch) / "g02-aaaaaaaa"
            receipt.mkdir(mode=0o700)
            bootstrap.write(receipt / "authority-start.json", json.dumps({"unit": unit}).encode())
            bootstrap.write(receipt / "authority-serving.json",
                            json.dumps({"unit": unit, "invocation_id": invocation}).encode())
            bootstrap.write(receipt / "authority-outcome.json", json.dumps(
                {"unit": unit, "invocation_id": invocation, "settled": False,
                 "reservations": None, "reserved_kib": None, "open_runs": None}).encode())
            self.assertFalse(bootstrap.prior_claim_closed(receipt, owner))
            bootstrap.write(receipt / "runtime-cleaned.json", json.dumps({"unit": unit}).encode())
            self.assertFalse(bootstrap.prior_claim_closed(receipt, owner))
            (receipt / "authority-outcome.json").unlink()
            self.assertFalse(bootstrap.prior_claim_closed(receipt, owner))
            bootstrap.write(receipt / "authority-outcome.json", json.dumps(
                {"unit": unit, "invocation_id": "b" * 32, "settled": False,
                 "reservations": None, "reserved_kib": None, "open_runs": None}).encode())
            self.assertFalse(bootstrap.prior_claim_closed(receipt, owner))
            (receipt / "authority-outcome.json").unlink()
            bootstrap.write(receipt / "authority-outcome.json", json.dumps(
                {"unit": unit, "invocation_id": invocation, "settled": False,
                 "reservations": None, "reserved_kib": None, "open_runs": None}).encode())
            bootstrap.write(receipt / "cleanup-incomplete.json",
                            json.dumps({"runtime": "/run/user/x"}).encode())
            self.assertFalse(bootstrap.prior_claim_closed(receipt, owner))

    def test_a_launcher_releases_only_its_own_closed_admission_claim(self):
        require_user_invocation(self)
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        binding = {"unit": unit}
        with tempfile.TemporaryDirectory() as scratch:
            receipts = Path(scratch)
            mine, other = receipts / "g02-aaaaaaaa", receipts / "g02-bbbbbbbb"
            for directory in (mine, other):
                directory.mkdir(mode=0o700)
            (receipts / ".g02-admission").mkdir(mode=0o700)
            claim = receipts / ".g02-admission/active.json"
            bootstrap.write(claim, json.dumps(
                {**binding, "invocation_id": "a" * 32, "receipt": other.name}).encode())
            self.assertFalse(bootstrap.release_claim(receipts, mine, binding))
            self.assertTrue(claim.exists())
            self.assertFalse(bootstrap.release_claim(receipts, other, {"unit": "b5-g02-ffffffff.service"}))
            self.assertTrue(claim.exists())
            # The launcher applies the same closure rule as the next candidate.
            self.assertFalse(bootstrap.release_claim(receipts, other, binding))
            self.assertTrue(claim.exists())
            bootstrap.write(other / "authority-start.json", json.dumps(binding).encode())
            self.assertFalse(bootstrap.release_claim(receipts, other, binding))
            bootstrap.record_preflight_refusal(other, ["cli"], bootstrap.Refusal(
                "CAPACITY_BELOW_FLOOR", "The private cycle refused before serving."))
            bootstrap.write(other / "runtime-cleaned.json", json.dumps(binding).encode())
            runtime = Path("/run/user") / str(os.getuid()) / unit.removesuffix(".service")
            runtime.mkdir(mode=0o700)
            self.addCleanup(shutil.rmtree, runtime, True)
            self.assertFalse(bootstrap.release_claim(receipts, other, binding))
            runtime.rmdir()
            self.assertTrue(bootstrap.release_claim(receipts, other, binding))
            self.assertFalse(claim.exists())
            self.assertFalse(bootstrap.release_claim(receipts, other, binding))

    def test_a_delegation_with_unreadable_controller_evidence_is_refused(self):
        bootstrap = self.load_bootstrap()
        relative = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
        with tempfile.TemporaryDirectory() as scratch:
            bootstrap.CGROUP_ROOT = Path(scratch)
            (bootstrap.CGROUP_ROOT / relative).mkdir(parents=True)
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.delegated_desks(Path(relative).name)
        self.assertEqual(failure.exception.code, "G02_CUSTODY_UNPROVED")

    def test_an_unreadable_or_traversing_claim_refuses_admission(self):
        bootstrap = self.load_bootstrap()
        cases = {
            "not-json": b"not a claim\n",
            "traversing-receipt": json.dumps({"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32,
                                              "receipt": "../escape"}).encode(),
            "foreign-unit": json.dumps({"unit": "vp-fcbootl.service", "invocation_id": "a" * 32,
                                        "receipt": "g02-aaaaaaaa"}).encode(),
            "unbounded": b"x" * 8_192,
        }
        for name, payload in cases.items():
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as scratch:
                    receipts = Path(scratch)
                    directory = receipts / ".g02-admission"
                    directory.mkdir(mode=0o700)
                    (directory / "active.json").write_bytes(payload)
                    receipt = receipts / "g02-bbbbbbbb"
                    receipt.mkdir()
                    with self.assertRaises(bootstrap.Refusal) as failure:
                        bootstrap.candidate_admission(receipts, receipt, "b5-g02-abcdef12.service",
                                                      "a" * 32, reservation=0, endpoint=receipt / "candidate.sock")
                self.assertEqual(failure.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
                self.assertIn("claim", failure.exception.facts)

    def test_a_claim_directory_outside_owner_control_is_refused(self):
        bootstrap = self.load_bootstrap()
        for mode, expected in ((0o750, bootstrap.Refusal), (0o775, PermissionError)):
            with self.subTest(mode=oct(mode)):
                with tempfile.TemporaryDirectory() as scratch:
                    receipts = Path(scratch)
                    directory = receipts / ".g02-admission"
                    directory.mkdir(mode=0o700)
                    directory.chmod(mode)
                    receipt = receipts / "g02-bbbbbbbb"
                    receipt.mkdir()
                    with self.assertRaises(expected) as failure:
                        bootstrap.candidate_admission(receipts, receipt, "b5-g02-abcdef12.service",
                                                      "a" * 32, reservation=0, endpoint=receipt / "candidate.sock")
                if expected is bootstrap.Refusal:
                    self.assertEqual(failure.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
                    self.assertEqual(failure.exception.facts["mode"], oct(mode))
                else:
                    self.assertEqual(bootstrap.boundary_refusal(
                        failure.exception, "G02_PRIVATE_RUNTIME_REFUSED", "bounded").code,
                        "G02_PRIVATE_RUNTIME_REFUSED")

    def test_the_scope_lock_admits_one_holder_and_refuses_a_second(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            with bootstrap.locked_directory(directory):
                with self.assertRaises(bootstrap.Refusal) as busy:
                    with bootstrap.locked_directory(directory):
                        self.fail("A second holder acquired the scope lock")
            self.assertEqual(busy.exception.code, "G02_AUTHORITY_UNSETTLED")
            with bootstrap.locked_directory(directory, busy_code="G02_ADMISSION_ACCOUNTING_UNPROVED"):
                with self.assertRaises(bootstrap.Refusal) as claimed:
                    with bootstrap.locked_directory(directory, busy_code="G02_ADMISSION_ACCOUNTING_UNPROVED"):
                        self.fail("A second admission acquired the scope lock")
            self.assertEqual(claimed.exception.code, "G02_ADMISSION_ACCOUNTING_UNPROVED")
            with bootstrap.locked_directory(directory):
                pass

    def test_memory_enrollment_refuses_a_changed_peak_below_the_guest_lower_bound(self):
        bootstrap = self.load_bootstrap()
        enrollment = bootstrap.memory_enrollment()
        changed = {**enrollment, "peak_bytes": enrollment["peak_bytes"] - 1}
        self.assertEqual(bootstrap.memory_reservation(changed), bootstrap.memory_reservation(enrollment))
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / bootstrap.PROFILE_MEMORY.name
            path.write_text(json.dumps(changed, indent=2) + "\n", encoding="utf-8")
            bootstrap.PROFILE_MEMORY = path
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.memory_enrollment()
        self.assertEqual(failure.exception.code, "DESK_PROFILE_UNQUALIFIED")

    def test_read_bounded_keeps_its_limit(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            record = Path(scratch) / "record.bin"
            record.write_bytes(b"a" * 9)
            self.assertEqual(bootstrap.read_bounded(record, 9), b"a" * 9)
            self.assertEqual(bootstrap.read_bounded(record, 10), b"a" * 9)
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.read_bounded(record, 8)
            self.assertEqual(failure.exception.code, "G02_EVIDENCE_OVERSIZED")

    def test_terminal_refusal_only_accepts_the_two_private_lanes(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            receipt = Path(scratch)
            for lane, expected in ((None, None), ("desk", None), ("cli", "cli"), ("mcp", "mcp")):
                with self.subTest(lane=lane):
                    record = {"run": "a" * 32, "lane_code": "CORE_LANE_CLOSED"}
                    if lane is not None:
                        record["lane"] = lane
                    (receipt / "terminal-refusal.json").write_text(json.dumps(record), encoding="utf-8")
                    facts = bootstrap.terminal_refusal(receipt)
                    self.assertEqual(facts and facts["lane"], expected)

    def test_a_settlement_reply_must_be_one_bounded_json_object(self):
        bootstrap = self.load_bootstrap()
        cases = (
            (b"", 0, None), (b"{}\n{}", 0, None), (b"x" * 65_537, 0, None),
            (b'{"run": "a"}', 0, {"run": "a"}), (b'["list"]', 0, None), (b"", None, None),
        )
        for stdout, rc, expected in cases:
            with self.subTest(stdout=stdout[:12], rc=rc):
                with patch.object(bootstrap.subprocess, "run",
                                  return_value=subprocess.CompletedProcess(["driver"], rc, stdout, b"")):
                    self.assertEqual(bootstrap.run_settlement(["driver"], {}), (expected, rc))
        with patch.object(bootstrap.subprocess, "run",
                          side_effect=subprocess.TimeoutExpired(["driver"], 70)):
            self.assertEqual(bootstrap.run_settlement(["driver"], {}), (None, None))

    def test_export_evidence_publishes_all_or_nothing(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            source, target = directory / "evidence", directory / "receipt"
            source.mkdir()
            for index in range(130):
                (source / f"{index:03d}.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.export_evidence(source, target)
            self.assertEqual(failure.exception.code, "G02_EVIDENCE_OVERSIZED")
            self.assertEqual([path.name for path in directory.iterdir()], ["evidence"])
            for name in ("127.json", "128.json", "129.json"):
                (source / name).unlink()
            (source / "b.json").write_text("{}", encoding="utf-8")
            bootstrap.export_evidence(source, target)
            self.assertEqual(sorted(path.name for path in target.iterdir())[:2], ["000.json", "001.json"])
            self.assertFalse((directory / "receipt.partial").exists())

    def test_a_masked_proc_refuses_before_scanning_inodes(self):
        bootstrap = self.load_bootstrap()

        class Fence:
            proc = Path("/proc")

            def __getattr__(self, name):
                raise AssertionError("namespace validation must precede the scan")

        def masked(proc):
            raise ValueError("custody requires a full, unmasked host procfs")

        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.require_host_custody(Fence(), masked, directory, directory)
            record = json.loads((directory / "custody-visibility.json").read_bytes())
            self.assertIs(record["host_pid_namespace"], False)
        self.assertEqual(failure.exception.code, "G02_CUSTODY_VISIBILITY_UNPROVED")

    def test_the_custody_boundary_refuses_an_unmatched_or_uncleared_probe(self):
        bootstrap = self.load_bootstrap()

        class Fence:
            proc = Path("/proc")

        observations = (
            ({"inode_matched": False, "clear_after_release": True}, True),
            ({"inode_matched": True, "clear_after_release": False}, True),
            ({"inode_matched": False, "clear_after_release": False}, True),
            ({"inode_matched": True, "clear_after_release": True}, False),
        )
        for visibility, refuses in observations:
            with self.subTest(**visibility), tempfile.TemporaryDirectory() as scratch:
                directory = Path(scratch)
                observed = {"device": 1, "inode": 2, "held_observation": {"state": "held"},
                            "released_observation": {"state": "clear"}, **visibility}
                with patch.object(bootstrap, "require_custody_visibility", return_value=observed):
                    if refuses:
                        with self.assertRaises(bootstrap.Refusal) as failure:
                            bootstrap.require_host_custody(Fence(), lambda proc: None, directory, directory)
                        self.assertEqual(failure.exception.code, "G02_CUSTODY_VISIBILITY_UNPROVED")
                    else:
                        bootstrap.require_host_custody(Fence(), lambda proc: None, directory, directory)
                record = json.loads((directory / "custody-visibility.json").read_bytes())
                self.assertEqual((record["inode_matched"], record["clear_after_release"]),
                                 (visibility["inode_matched"], visibility["clear_after_release"]))

    def test_no_module_function_reads_an_unbound_global(self):
        bootstrap = self.load_bootstrap()
        source = Path(SPEC.origin)
        table = symtable.symtable(source.read_text(encoding="utf-8"), source.name, "exec")
        allowed = set(vars(bootstrap)) | set(dir(builtins))
        unbound = []

        def walk(table, path=""):
            name = f"{path}.{table.get_name()}" if path else table.get_name()
            if table.get_type() == "function":
                unbound.extend(f"{name} -> {symbol.get_name()}" for symbol in table.get_symbols()
                               if symbol.is_global() and symbol.is_referenced()
                               and not symbol.is_assigned() and symbol.get_name() not in allowed)
            for child in table.get_children():
                walk(child, name)

        walk(table)
        self.assertEqual(unbound, [])

    def test_an_internal_action_without_a_lane_is_refused(self):
        bootstrap = self.load_bootstrap()
        output = io.StringIO()
        with patch.object(bootstrap.sys, "argv", ["g02_private_runtime.py", "authority"]), \
                contextlib.redirect_stderr(output):
            self.assertEqual(bootstrap.main(), 1)
        document = json.loads(output.getvalue())
        self.assertEqual(document["code"], "G02_ATTACHMENT_INCOMPLETE")
        self.assertIsNone(document["run"])
        self.assertIn("retry_after", document)
        self.assertEqual(document["next_command"]["scope"], "after_required_evidence")

    def test_pinned_custody_scan_sees_a_child_retain_an_unlinked_inode(self):
        bootstrap = self.load_bootstrap()
        stack = require_private_stack(self, bootstrap, REPO)
        probe = """
import os
from pathlib import Path
import subprocess
import sys
from tools.vp_fc_custody import HostDeskFence

root = Path(sys.argv[1])
state, proc = root / "fences", root / "proc"
state.mkdir(mode=0o700)
proc.mkdir()
fence = HostDeskFence(state, root, root, proc=proc)
overlay = root / "overlay"
with overlay.open("xb") as stream:
    info = os.fstat(stream.fileno())
    target = {(info.st_dev, info.st_ino)}
    with subprocess.Popen(["/usr/bin/cat"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          pass_fds=(stream.fileno(),)) as child:
        stream.close()
        try:
            overlay.unlink()
            (proc / str(child.pid)).symlink_to(Path("/proc") / str(child.pid), target_is_directory=True)
            held = fence._inodes_referenced(target)
        finally:
            child.communicate(timeout=10)
assert held and not fence._inodes_referenced(target)
"""
        with tempfile.TemporaryDirectory() as scratch:
            runtime = Path(scratch)
            bootstrap.tools_export(stack / "tools-8a00cea.tar", runtime)
            result = subprocess.run(
                [sys.executable, "-B", "-c", probe, str(runtime)],
                env={**os.environ, "PYTHONPATH": bootstrap.pythonpath(stack, runtime)},
                capture_output=True, text=True, timeout=30, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_scoped_custody_verifier_on_a_delegated_host_unit(self):
        bootstrap = self.load_bootstrap()
        stack = require_private_stack(self, bootstrap, REPO)
        require_user_invocation(self)
        unit = f"b5-g02-{os.urandom(4).hex()}.service"
        with tempfile.TemporaryDirectory(dir=require_user_runtime(self)) as scratch:
            runtime = Path(scratch)
            bootstrap.tools_export(stack / "tools-8a00cea.tar", runtime)
            result = subprocess.run(
                ["systemd-run", "--user", "--wait", "--collect", "--pipe", f"--unit={unit}",
                 "-p", "Delegate=yes", *bootstrap.MEMORY,
                 f"--setenv=PYTHONPATH={bootstrap.pythonpath(stack, runtime)}",
                 sys.executable, "-B", "-c", SCOPED_CUSTODY_CONTROL, str(SPEC.origin), str(runtime), unit],
                capture_output=True, text=True, timeout=60, check=False,
            )
            path = runtime / "custody-visibility.json"
            receipt = path.read_text() if path.exists() else ""
            self.assertEqual(result.returncode, 0, result.stderr + receipt)
            self.assertTrue(json.loads(receipt)["clear_after_release"])

    def test_the_desk_provider_binds_its_executables_outside_the_lane_receipt(self):
        bootstrap = self.load_bootstrap()
        package = Path("/stack/qualified-packages") / ("c" * 64)
        receipt = Path("/stack/receipts/g02-abcdefgh")
        contracts = Path("/qualified-source/contracts/v0.2")
        source = bootstrap.provider_source(package, receipt, contracts).decode()
        compile(source, "desk-provider.py", "exec")
        self.assertIn(f"setup_path=Path({str(receipt / 'setup.json')!r})", source)
        self.assertIn(f"contracts_dir=Path({str(contracts)!r})", source)
        self.assertIn(f"core_bin_path=Path({str(package / 'resources/bin/metaviewer-core')!r})", source)
        self.assertIn(f"daemon_adapter_bin_path=Path({str(package / 'resources/bin/mv-daemon-adapter')!r})",
                      source)

    def test_the_private_provider_exports_the_live_frame_helpers(self):
        bootstrap = self.load_bootstrap()
        stack = require_private_stack(self, bootstrap, REPO)
        with tempfile.TemporaryDirectory() as scratch:
            runtime = Path(scratch)
            bootstrap.tools_export(stack / "tools-8a00cea.tar", runtime)
            provider = runtime / "desk-provider.py"
            provider.write_bytes(bootstrap.provider_source(runtime, runtime, REPO / "contracts/v0.2"))
            verify = """
import runpy
import sys
import qemu_desk_launch

provider = runpy.run_path(sys.argv[1])
for helper in ("_fs_magic", "_core_connect_role", "_core_send_envelope", "_open_verified_file"):
    assert provider[helper] is getattr(qemu_desk_launch, helper), helper
"""
            result = subprocess.run(
                [sys.executable, "-B", "-c", verify, str(provider)],
                env={**os.environ, "PYTHONPATH": bootstrap.pythonpath(stack, runtime)},
                capture_output=True, text=True, timeout=30, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_core_outside_the_qualified_digest_is_refused(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            package = Path(scratch) / "package"
            binary = package / "resources/bin/metaviewer-core"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"qualified")
            setup = {"package": {"app": {"path": str(package / "metaviewer")}}}
            self.assertEqual(bootstrap.qualified_core(setup, bootstrap.sha(binary)), binary)
            with self.assertRaises(bootstrap.Refusal) as failure:
                bootstrap.qualified_core(setup, "0" * 64)
        self.assertEqual(failure.exception.code, "DESK_RUNTIME_UNVERIFIED")

    def test_launch_surfaces_an_authority_preflight_refusal(self):
        require_user_invocation(self)
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            (stack / "receipts").mkdir()

            def refuse(unit, stack_path, receipt, runtime, action, parts, *, log):
                runtime.mkdir(mode=0o700)
                bootstrap.record_preflight_refusal(receipt, ["cli"], bootstrap.Refusal(
                    "G02_CUSTODY_VISIBILITY_UNPROVED", "The scan cannot see a held inode."))
                return 1

            output = io.StringIO()
            # The launcher checks that the OCR path exists before dispatch. This fixture never runs it.
            with patch.object(bootstrap, "stack_root", return_value=stack), \
                    patch.object(bootstrap, "capacity", return_value=0), \
                    patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB), \
                    patch.dict(os.environ, {"G02_OCR": sys.executable}), \
                    patch.object(bootstrap, "runtime_path", return_value=stack / "runtime"), \
                    patch.object(bootstrap, "transient", side_effect=refuse) as transient, \
                    contextlib.redirect_stdout(output):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
                transient.assert_called_once()
        self.assertEqual(failure.exception.code, "G02_CUSTODY_VISIBILITY_UNPROVED")

    def test_launch_preserves_the_admission_claim_holder_in_the_refusal(self):
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            (stack / "receipts").mkdir()
            holder = {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32,
                      "holder_receipt": str(stack / "receipts/g02-aaaaaaaa"),
                      "claim": str(stack / "receipts/.g02-admission/active.json")}

            def refuse(unit, stack_path, receipt, runtime, action, parts, *, log):
                runtime.mkdir(mode=0o700)
                self.addCleanup(shutil.rmtree, runtime, True)
                bootstrap.record_preflight_refusal(receipt, ["cli"], bootstrap.Refusal(
                    "G02_ADMISSION_ACCOUNTING_UNPROVED", "The previous authority still holds its claim.", **holder))
                return 1

            with patch.object(bootstrap, "stack_root", return_value=stack), \
                    patch.object(bootstrap, "capacity", return_value=0), \
                    patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB), \
                    patch.dict(os.environ, {"G02_OCR": sys.executable}), \
                    patch.object(bootstrap, "transient", side_effect=refuse), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
            document = bootstrap.refusal_document(failure.exception, ["cli"])
            self.assertEqual({key: document[key] for key in holder}, holder)
            self.assertEqual(document["next_command"]["argv"][-1], document["receipts"])

    def test_startup_refusal_status_settles_without_starting_an_authority(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            runner, stack = self.receipt_checkout(Path(scratch))
            with (patch.object(bootstrap, "RUNNER", runner),
                  patch.object(bootstrap, "stack_root", return_value=stack),
                  patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB),
                  patch.object(bootstrap, "capacity", return_value=50 * bootstrap.GIB),
                  patch.dict(os.environ, {"G02_OCR": str(stack / "missing-ocr")}),
                  contextlib.redirect_stdout(io.StringIO())):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
                refused = bootstrap.refusal_document(failure.exception, ["cli"])
            self.assertEqual(refused["code"], "G02_ATTACHMENT_INCOMPLETE")
            receipt = Path(refused["receipts"])
            self.assertFalse((receipt / "authority-serving.json").exists())
            result = subprocess.run(refused["next_command"]["argv"], capture_output=True,
                                    text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads((receipt / "preflight-refusal.json").read_bytes())["code"],
                             refused["code"])
            settled = json.loads(result.stdout)
            self.assertEqual((settled["receipts"], settled["custody"], settled["settled"]),
                             (str(receipt), "none", True))

    def test_lane_refusal_keeps_unsettled_as_the_code_and_preserves_run(self):
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        run = "b" * 32
        with tempfile.TemporaryDirectory() as scratch:
            runner, stack = self.receipt_checkout(Path(scratch))

            def refuse(unit, stack_path, receipt, runtime, action, parts, *, log):
                binding = {"unit": unit, "invocation_id": "a" * 32}
                runtime.mkdir(mode=0o700)
                self.addCleanup(shutil.rmtree, runtime, True)
                (runtime / "evidence").mkdir()
                (runtime / "evidence/held.json").write_bytes(b"held")
                bootstrap.write(receipt / "authority-serving.json", json.dumps(binding).encode())
                bootstrap.write(receipt / "authority-outcome.json", json.dumps(
                    {**binding, "settled": False, "reservations": 1, "reserved_kib": 1, "open_runs": 1}).encode())
                bootstrap.write(receipt / "terminal-refusal.json", json.dumps(
                    {"lane": "cli", "run": run, "lane_code": "CAPACITY_BELOW_FLOOR"}).encode())
                return 1

            with (patch.object(bootstrap, "RUNNER", runner),
                  patch.object(bootstrap, "stack_root", return_value=stack),
                  patch.object(bootstrap, "capacity", return_value=50 * bootstrap.GIB),
                  patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB),
                  patch.dict(os.environ, {"G02_OCR": sys.executable}),
                  patch.object(bootstrap, "transient", side_effect=refuse),
                  contextlib.redirect_stdout(io.StringIO())):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
                refused = bootstrap.refusal_document(failure.exception, ["cli"])
            self.assertEqual((refused["code"], refused.get("cause_code"), refused["run"], refused["settled"]),
                             ("G02_AUTHORITY_UNSETTLED", "CAPACITY_BELOW_FLOOR", run, False))
            self.assertEqual((Path(refused["runtime"]) / "evidence/held.json").read_bytes(), b"held")
            # Retained custody names the supported recovery. This fabricated runtime
            # holds no adoptable authority state, so the recovery refuses before any
            # unit starts and hands over the read-only status of the same receipt.
            self.assertEqual(refused["next_command"]["argv"][-2:], ["--recover", refused["receipts"]])
            result = subprocess.run(refused["next_command"]["argv"], capture_output=True,
                                    text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 1, result.stdout)
            recovery = json.loads(result.stderr)
            self.assertEqual((recovery["code"], recovery["next_command"]["argv"][-2:]),
                             ("G02_RECOVERY_EVIDENCE_INCONSISTENT", ["--status", refused["receipts"]]))
            result = subprocess.run(recovery["next_command"]["argv"], capture_output=True,
                                    text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 1, result.stdout)
            observed = json.loads(result.stderr)
            self.assertEqual((observed["code"], observed["run"], observed["reserved_kib"]),
                             ("G02_AUTHORITY_UNSETTLED", run, 1))

    def test_launch_refuses_a_settled_cycle_when_the_runtime_survives_cleanup(self):
        require_user_invocation(self)
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            (stack / "receipts").mkdir()

            def settle(unit, stack_path, receipt, runtime, action, parts, *, log):
                runtime.mkdir(mode=0o700)
                # The cleanup fault injection is active until launch returns.
                self.addCleanup(remove_runtime, runtime, True)
                binding = {"unit": unit, "invocation_id": "a" * 32, "reservations": 0,
                           "settled": True, "reserved_kib": 0, "open_runs": 0}
                (receipt / "authority-serving.json").write_text(json.dumps(
                    {key: binding[key] for key in ("unit", "invocation_id")}), encoding="utf-8")
                (receipt / "authority-outcome.json").write_text(json.dumps(binding), encoding="utf-8")
                (receipt / "admission-desks-empty.json").write_text(json.dumps(
                    {"unit": unit, "invocation_id": "a" * 32, "populated": 0}), encoding="utf-8")
                (receipt / "authority-settled.json").write_text(
                    json.dumps({key: binding[key] for key in ("unit", "invocation_id", "reservations")}),
                    encoding="utf-8")
                return 0

            remove_runtime = shutil.rmtree
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), \
                    patch.object(bootstrap, "capacity", return_value=0), \
                    patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB), \
                    patch.dict(os.environ, {"G02_OCR": sys.executable}), \
                    patch.object(bootstrap, "transient", side_effect=settle) as transient, \
                    patch.object(bootstrap.shutil, "rmtree", side_effect=OSError(5)) as cleanup, \
                    contextlib.redirect_stdout(output):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
            transient.assert_called_once()
            unit, _, receipt, runtime, action, parts = transient.call_args.args
            self.assertEqual((action, parts), ("authority", [unit, "cli"]))
            cleanup.assert_called_once_with(runtime)
            self.assertTrue(runtime.is_dir())
            self.assertEqual(failure.exception.code, "G02_AUTHORITY_UNSETTLED")
            self.assertEqual(failure.exception.facts["service_rc"], 0)
            self.assertIs(failure.exception.facts["settled"], False)
            self.assertTrue(failure.exception.facts["runtime"].startswith("/run/user/"))
            self.assertEqual(failure.exception.facts["runtime"], str(runtime))
            retained = json.loads((receipt / "cleanup-incomplete.json").read_text(encoding="utf-8"))
            self.assertEqual(retained["runtime"], str(runtime))

    def test_launch_retains_the_runtime_after_a_refused_evidence_export(self):
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        runtime = []

        def refuse(unit, stack_path, receipt, runtime_path, action, parts, *, log):
            binding = {"unit": unit, "invocation_id": "a" * 32}
            bootstrap.write(receipt / "authority-serving.json", json.dumps(binding).encode())
            bootstrap.write(receipt / "authority-outcome.json", json.dumps(
                {**binding, "settled": True, "reservations": 0, "reserved_kib": 0, "open_runs": 0}).encode())
            bootstrap.write(receipt / "admission-desks-empty.json", json.dumps(
                {**binding, "populated": 0}).encode())
            bootstrap.write(receipt / "export-refusal.json", json.dumps(
                {"code": "G02_EVIDENCE_OVERSIZED", "reason": "bounded"}).encode())
            (runtime_path / "authority").mkdir(parents=True)
            self.addCleanup(shutil.rmtree, runtime_path, True)
            (runtime_path / "authority" / "tools-signer.pem").write_text("private", encoding="utf-8")
            (runtime_path / "evidence").mkdir()
            (runtime_path / "evidence/witness.json").write_bytes(b"retained evidence")
            runtime.append(runtime_path)
            return 1

        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            (stack / "receipts").mkdir()
            with patch.object(bootstrap, "stack_root", return_value=stack), \
                    patch.object(bootstrap, "capacity", return_value=0), \
                    patch.object(bootstrap, "prepare", return_value=3 * bootstrap.GIB), \
                    patch.dict(os.environ, {"G02_OCR": sys.executable}), \
                    patch.object(bootstrap, "reconcile_incumbent", return_value={}), \
                    patch.object(bootstrap, "transient", side_effect=refuse), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(bootstrap.Refusal) as failure:
                    bootstrap.launch(["cli"])
                refused = bootstrap.refusal_document(failure.exception, ["cli"])
            receipt = next((stack / "receipts").iterdir())
            self.assertEqual((refused["code"], refused["settled"]), ("G02_AUTHORITY_UNSETTLED", False))
            self.assertEqual(refused["cause_code"], "G02_EVIDENCE_OVERSIZED")
            self.assertEqual(refused["runtime"], str(runtime[0]))
            self.assertFalse((receipt / "runtime-cleaned.json").exists())
            self.assertEqual((runtime[0] / "evidence/witness.json").read_bytes(), b"retained evidence")
            settled = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stderr(settled):
                self.assertEqual(bootstrap.status(str(receipt)), 1)
            self.assertEqual(json.loads(settled.getvalue())["custody"], "retained")

    def test_status_reports_retained_custody_after_an_incomplete_cleanup(self):
        require_user_runtime(self, use_xdg=False)
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            bootstrap.record_preflight_refusal(receipt, ["cli"], bootstrap.Refusal(
                "CAPACITY_BELOW_FLOOR", "Host MemAvailable is below the admission floor."))
            unit = f"b5-g02-{os.urandom(4).hex()}.service"
            runtime = Path("/run/user") / str(os.getuid()) / unit.removesuffix(".service")
            runtime.mkdir(mode=0o700)
            self.addCleanup(shutil.rmtree, runtime, True)
            bootstrap.write(receipt / "authority-start.json", json.dumps({"unit": unit}).encode())
            bootstrap.write(receipt / "cleanup-incomplete.json", json.dumps({"runtime": str(runtime)}).encode())
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stderr(output):
                self.assertEqual(bootstrap.status(str(receipt)), 1)
            document = json.loads(output.getvalue())
            self.assertEqual((document["code"], document["custody"], document["runtime"]),
                             ("G02_AUTHORITY_UNSETTLED", "retained", str(runtime)))
            self.assertIs(document["settled"], False)

    def test_only_a_well_formed_preflight_record_reports_absent_custody(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            bootstrap.record_preflight_refusal(receipt, ["cli"], bootstrap.Refusal(
                "CAPACITY_BELOW_FLOOR", "Host MemAvailable is below the admission floor."))
            document = json.loads((receipt / "preflight-refusal.json").read_text(encoding="utf-8"))
            self.assertEqual(bootstrap.preflight_record(receipt), document)
            cases = {
                "empty-object": {},
                "not-refused": {**document, "outcome": "settled"},
                "bad-code": {**document, "code": "not a code"},
                "missing-run": {key: value for key, value in document.items() if key != "run"},
                "bound-run": {**document, "run": "a" * 32},
                "null-reason": {**document, "reason": None},
                "missing-retry": {key: value for key, value in document.items() if key != "retry_after"},
                "command-not-an-object": {**document, "next_command": "--private cli"},
            }
            for name, case in cases.items():
                with self.subTest(case=name):
                    (receipt / "preflight-refusal.json").write_text(json.dumps(case), encoding="utf-8")
                    self.assertIsNone(bootstrap.preflight_record(receipt))
                    output = io.StringIO()
                    with patch.object(bootstrap, "stack_root", return_value=stack), \
                            contextlib.redirect_stderr(output):
                        self.assertEqual(bootstrap.status(str(receipt)), 1)
                    self.assertEqual(json.loads(output.getvalue())["code"], "G02_AUTHORITY_UNSETTLED")

    def test_only_a_bound_and_zeroed_outcome_reports_settled_custody(self):
        bootstrap = self.load_bootstrap()
        good = {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32, "reservations": 0,
                "settled": True, "reserved_kib": 0, "open_runs": 0}
        self.assertEqual(bootstrap.settled_outcome(good), good)
        cases = {
            "unsettled": {**good, "settled": False},
            "foreign-unit": {**good, "unit": "b5-other.service"},
            "unit-path": {**good, "unit": "../../etc/passwd"},
            "bad-invocation": {**good, "invocation_id": "z" * 32},
            "reserved": {**good, "reservations": 1},
            "reserved-kib": {**good, "reserved_kib": 1},
            "open-runs": {**good, "open_runs": 1},
            "string-counter": {**good, "reserved_kib": "0"},
            "missing-counter": {key: value for key, value in good.items() if key != "open_runs"},
        }
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            for name, case in cases.items():
                with self.subTest(case=name):
                    self.assertIsNone(bootstrap.settled_outcome(case))
                    (receipt / "authority-outcome.json").write_text(json.dumps(case), encoding="utf-8")
                    output = io.StringIO()
                    with patch.object(bootstrap, "stack_root", return_value=stack), \
                            contextlib.redirect_stderr(output):
                        self.assertEqual(bootstrap.status(str(receipt)), 1)
                    self.assertEqual(json.loads(output.getvalue())["code"], "G02_AUTHORITY_UNSETTLED")

    def test_status_reports_a_settled_receipt_without_a_refusal(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            binding = {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32, "reservations": 0}
            (receipt / "authority-outcome.json").write_text(json.dumps(
                {**binding, "settled": True, "reserved_kib": 0, "open_runs": 0}), encoding="utf-8")
            (receipt / "authority-settled.json").write_text(json.dumps(binding), encoding="utf-8")
            (receipt / "authority-start.json").write_text(
                json.dumps({"unit": binding["unit"]}), encoding="utf-8")
            (receipt / "authority-serving.json").write_text(json.dumps(
                {"unit": binding["unit"], "invocation_id": binding["invocation_id"]}), encoding="utf-8")
            (receipt / "admission-desks-empty.json").write_text(json.dumps(
                {"unit": binding["unit"], "invocation_id": binding["invocation_id"], "populated": 0}))
            (receipt / "runtime-cleaned.json").write_text(
                json.dumps({"unit": binding["unit"]}), encoding="utf-8")
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stdout(output):
                self.assertEqual(bootstrap.status(str(receipt)), 0)
            document = json.loads(output.getvalue())
            self.assertEqual((document["stage"], document["settled"], document["unit"], document["reservations"],
                              document["evidence"]),
                             ("settlement_status", True, "b5-g02-abcdef12.service", 0, True))

    def test_status_reports_settled_custody_even_when_the_export_is_incomplete(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            (receipt / "authority-outcome.json").write_text(json.dumps(
                {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32, "reservations": 0,
                 "settled": True, "reserved_kib": 0, "open_runs": 0}), encoding="utf-8")
            (receipt / "export-refusal.json").write_text(json.dumps(
                {"code": "G02_EVIDENCE_OVERSIZED", "reason": "bounded"}), encoding="utf-8")
            (receipt / "authority-start.json").write_text(
                json.dumps({"unit": "b5-g02-abcdef12.service"}), encoding="utf-8")
            (receipt / "authority-serving.json").write_text(json.dumps(
                {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32}), encoding="utf-8")
            (receipt / "admission-desks-empty.json").write_text(json.dumps(
                {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32, "populated": 0}))
            (receipt / "runtime-cleaned.json").write_text(
                json.dumps({"unit": "b5-g02-abcdef12.service"}), encoding="utf-8")
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stdout(output):
                self.assertEqual(bootstrap.status(str(receipt)), 0)
            document = json.loads(output.getvalue())
            self.assertEqual((document["settled"], document["evidence"]), (True, False))
            (receipt / "runtime-cleaned.json").unlink()
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stderr(output):
                self.assertEqual(bootstrap.status(str(receipt)), 1)
            self.assertEqual(json.loads(output.getvalue())["code"], "G02_AUTHORITY_UNSETTLED")

    def test_status_refuses_a_settled_outcome_without_its_serving_record(self):
        bootstrap = self.load_bootstrap()
        unit, invocation = "b5-g02-abcdef12.service", "a" * 32
        cases = {
            "serving-absent": None,
            "serving-foreign-invocation": {"unit": unit, "invocation_id": "b" * 32},
            "start-foreign-unit": {"unit": "b5-g02-ffffffff.service"},
        }
        for name, serving in cases.items():
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as scratch:
                    stack = Path(scratch)
                    receipt = stack / "receipts/g02-abcdefgh"
                    receipt.mkdir(parents=True)
                    start = cases[name] if name == "start-foreign-unit" else {"unit": unit}
                    (receipt / "authority-start.json").write_text(json.dumps(start), encoding="utf-8")
                    (receipt / "runtime-cleaned.json").write_text(json.dumps(start), encoding="utf-8")
                    (receipt / "authority-outcome.json").write_text(json.dumps(
                        {"unit": unit, "invocation_id": invocation, "reservations": 0, "settled": True,
                         "reserved_kib": 0, "open_runs": 0}), encoding="utf-8")
                    if serving is not None:
                        (receipt / "authority-serving.json").write_text(json.dumps(serving), encoding="utf-8")
                    output = io.StringIO()
                    with patch.object(bootstrap, "stack_root", return_value=stack), \
                            contextlib.redirect_stderr(output):
                        self.assertEqual(bootstrap.status(str(receipt)), 1)
                    self.assertEqual(json.loads(output.getvalue())["code"], "G02_AUTHORITY_UNSETTLED")

    def test_status_requires_the_cleaning_record_to_match_the_start_binding(self):
        bootstrap = self.load_bootstrap()
        unit, invocation = "b5-g02-abcdef12.service", "a" * 32
        cases = {"absent": None, "foreign": {"unit": "b5-g02-ffffffff.service"}, "bound": {"unit": unit}}
        for name, cleaning in cases.items():
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as scratch:
                    stack = Path(scratch)
                    receipt = stack / "receipts/g02-abcdefgh"
                    receipt.mkdir(parents=True)
                    binding = {"unit": unit, "invocation_id": invocation, "reservations": 0}
                    (receipt / "authority-start.json").write_text(json.dumps({"unit": unit}), encoding="utf-8")
                    (receipt / "authority-serving.json").write_text(json.dumps(
                        {"unit": unit, "invocation_id": invocation}), encoding="utf-8")
                    (receipt / "admission-desks-empty.json").write_text(json.dumps(
                        {"unit": unit, "invocation_id": invocation, "populated": 0}))
                    (receipt / "authority-outcome.json").write_text(json.dumps(
                        {**binding, "settled": True, "reserved_kib": 0, "open_runs": 0}), encoding="utf-8")
                    (receipt / "authority-settled.json").write_text(json.dumps(binding), encoding="utf-8")
                    if cleaning is not None:
                        (receipt / "runtime-cleaned.json").write_text(json.dumps(cleaning), encoding="utf-8")
                    stream = io.StringIO()
                    with patch.object(bootstrap, "stack_root", return_value=stack), \
                            contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                        code = bootstrap.status(str(receipt))
                    document = json.loads(stream.getvalue())
                self.assertEqual(code, 0 if name == "bound" else 1)
                self.assertEqual(document["settled"], name == "bound")

    def test_status_reports_a_preflight_refusal_without_custody(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            bootstrap.record_preflight_refusal(receipt, ["cli"], bootstrap.Refusal(
                "CAPACITY_BELOW_FLOOR", "Host MemAvailable is below the admission floor."))
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stdout(output):
                self.assertEqual(bootstrap.status(str(receipt)), 0)
            document = json.loads(output.getvalue())
            self.assertEqual((document["settled"], document["custody"]), (True, "none"))

    def test_status_refuses_an_unsettled_receipt_at_the_boundary(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            stack = Path(scratch)
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            (receipt / "terminal-refusal.json").write_text(json.dumps(
                {"lane": "cli", "run": "b" * 32, "lane_code": "CAPACITY_BELOW_FLOOR"}), encoding="utf-8")
            output = io.StringIO()
            with patch.object(bootstrap, "stack_root", return_value=stack), contextlib.redirect_stderr(output):
                self.assertEqual(bootstrap.status(str(receipt)), 1)
            document = json.loads(output.getvalue())
            self.assertEqual((document["outcome"], document["code"]), ("refused", "G02_AUTHORITY_UNSETTLED"))
            self.assertEqual(document["run"], "b" * 32)
            self.assertEqual(document["lane_code"], "CAPACITY_BELOW_FLOOR")
            self.assertIsNone(document["retry_after"])
            self.assertEqual(document["retry_on"], "original_custody_evidence_changed")
            self.assertEqual(document["next_command"], {
                "argv": ["bash", str(bootstrap.RUNNER), "--private", "--status", str(receipt)],
                "scope": "after_required_evidence",
            })

    def test_existing_preflight_file_does_not_establish_settlement(self):
        with tempfile.TemporaryDirectory() as scratch:
            outer = Path(scratch)
            scripts = outer / "checkout/docs/b5"
            scripts.mkdir(parents=True)
            runner = Path(shutil.copyfile(SCRIPT, scripts / SCRIPT.name))
            shutil.copyfile(SCRIPT.with_name("g02_private_runtime.py"), scripts / "g02_private_runtime.py")
            stack = outer / "b5-private-stack"
            pins = stack / "layer-proof-1202-head"
            pins.mkdir(parents=True)
            (pins / "setup.json").write_text("{}", encoding="utf-8")
            receipt = stack / "receipts/g02-abcdefgh"
            receipt.mkdir(parents=True)
            command = ["bash", str(runner), "--private", "--status", str(receipt)]
            binding = {"unit": "b5-g02-abcdef12.service", "invocation_id": "a" * 32,
                       "reservations": 0, "reserved_kib": 0, "open_runs": 0, "settled": True}
            (receipt / "preflight-refusal.json").write_text(json.dumps(
                {"outcome": "refused", "code": "CAPACITY_BELOW_FLOOR"}), encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertEqual(json.loads(result.stderr)["code"], "G02_AUTHORITY_UNSETTLED")
            (receipt / "authority-outcome.json").write_text(json.dumps(binding), encoding="utf-8")
            (receipt / "authority-start.json").write_text(
                json.dumps({"unit": binding["unit"]}), encoding="utf-8")
            (receipt / "authority-serving.json").write_text(json.dumps(
                {"unit": binding["unit"], "invocation_id": binding["invocation_id"]}), encoding="utf-8")
            (receipt / "admission-desks-empty.json").write_text(json.dumps(
                {"unit": binding["unit"], "invocation_id": binding["invocation_id"], "populated": 0}))
            (receipt / "runtime-cleaned.json").write_text(
                json.dumps({"unit": binding["unit"]}), encoding="utf-8")
            export = receipt / "authority-settled.json"
            export.write_text(json.dumps({**binding, "invocation_id": "b" * 32}), encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(json.loads(result.stdout)["evidence"])
            export.write_text(json.dumps(binding), encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["evidence"])

    def test_status_binds_the_path_before_reading_any_receipt(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("g02_private_runtime.py")),
                                 "--status", "/nonexistent-g02-receipt"],
                                capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.count("\n"), 1)
        refusal = json.loads(result.stderr)
        self.assertEqual(refusal["code"], "G02_RECOVERY_UNBOUND")
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("function", refusal)

    def test_the_lane_records_a_typed_refusal_without_synthesizing_a_command(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            (directory / "cycle.log").write_text(
                json.dumps({"outcome": "refused", "run": "a" * 32, "code": "CORE_LANE_CLOSED"}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(bootstrap.terminal_facts(directory), {"run": "a" * 32, "lane_code": "CORE_LANE_CLOSED"})

    def test_an_unclosed_start_keeps_the_lane_unsettled(self):
        bootstrap = self.load_bootstrap()
        with tempfile.TemporaryDirectory() as scratch:
            ledger = Path(scratch) / "LIVE_LINES.jsonl"
            ledger.write_text(
                '{"front": "Tools", "what": "fcbootl-next", "event": "READY"}\n'
                '{"front": "viewpoint", "what": "qemu-desk", "event": "START", "run": "' + "a" * 32 + '"}\n',
                encoding="utf-8")
            open_runs = bootstrap.ledger_open_runs(ledger)
            self.assertEqual(len(open_runs), 1)
            with ledger.open("a", encoding="utf-8") as stream:
                stream.write('{"front": "viewpoint", "what": "qemu-desk", "event": "END", "run": "'
                             + "a" * 32 + '", "rc": 0}\n')
            self.assertEqual(bootstrap.ledger_open_runs(ledger), set())
            ledger.write_text("x" * 1_048_577, encoding="utf-8")
            self.assertIsNone(bootstrap.ledger_open_runs(ledger))


class StoppedAuthorityRecoveryTests(unittest.TestCase):
    """g02-zwko6cci: a PSI-refused guardian open left one never-born run open when its authority stopped."""

    adopted, run_id = "a" * 32, "b" * 32

    def setUp(self):
        require_user_runtime(self, use_xdg=False)
        module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(module)
        self.bootstrap = module
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.stack = Path(scratch)
        self.receipts = self.stack / "receipts"
        self.receipt = self.receipts / "g02-abcdefgh"
        self.receipt.mkdir(mode=0o700, parents=True)
        self.unit = f"b5-g02-{os.urandom(4).hex()}.service"
        self.host = self.unit.removesuffix(".service")
        self.run_idtime = Path("/run/user") / str(os.getuid()) / self.host
        self.addCleanup(shutil.rmtree, self.run_idtime, True)
        self.enterContext(patch.object(module, "stack_root", return_value=self.stack))
        self.stopped_authority()

    def record(self, path, value):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n", encoding="utf-8")

    def stopped_authority(self):
        receipt, unit, adopted = self.receipt, self.unit, self.adopted
        self.record(receipt / "authority-start.json", {"unit": unit})
        self.record(receipt / "authority-serving.json", {"unit": unit, "invocation_id": adopted})
        self.record(receipt / "authority-outcome.json", {"unit": unit, "invocation_id": adopted, "settled": False,
                                                         "reservations": 0, "reserved_kib": 0, "open_runs": 1})
        self.record(receipt / "terminal-refusal.json", {"lane": "cli", "run": self.run_id,
                                                        "lane_code": "PSI_PRESSURE_EXCEEDED",
                                                        "runner_step": "guardian-recovery-open"})
        lane = receipt / "cli"
        self.ledger = lane / "LIVE_LINES.jsonl"
        lane.mkdir(mode=0o700)
        self.ledger.write_text("".join(json.dumps(row) + "\n" for row in (
            {"front": "Tools", "what": "fcbootl-next", "event": "READY", "unit": self.host, "invocation_id": adopted},
            {"front": "MAIN", "what": "SCALER-B5", "event": "START", "run": self.run_id,
             "resource": "vm-desk:notepad-vm"},
        )), encoding="utf-8")
        self.record(lane / "owner.json", {"live_lines": str(self.ledger), "host_id": self.host,
                                          "journal_root": str(lane / "journal")})
        info = self.ledger.stat()
        self.record(lane / "journal" / f"desk-{self.run_id}" / "attempt.json", {
            "run": self.run_id, "tools_invocation_id": adopted,
            "ledger": {"device": str(info.st_dev), "inode": str(info.st_ino), "path": str(self.ledger)}})
        for name in ("authority", "evidence", "rt"):
            (self.run_idtime / name).mkdir(mode=0o700, parents=True)
        self.run_idtime.chmod(0o700)
        (self.run_idtime / "authority/fcbootl.sqlite3").write_bytes(b"")
        (self.run_idtime / "cutover.json").write_text("{}", encoding="utf-8")
        self.record(self.run_idtime / "tools-config.json", {
            "host_id": self.host, "ledger_root": str(self.run_idtime / "authority"),
            "socket_path": str(self.run_idtime / "tools.sock"), "cutover_path": str(self.run_idtime / "cutover.json"),
            "cutover_sha256": hashlib.sha256(b"{}").hexdigest()})
        self.claim = self.receipts / ".g02-admission/active.json"
        self.record(self.claim, {"unit": unit, "invocation_id": adopted, "receipt": receipt.name})

    def refused(self):
        with self.assertRaises(self.bootstrap.Refusal) as refusal:
            self.bootstrap.recover(str(self.receipt))
        return refusal.exception

    def adopted_authority(self, unit, stack, receipt, runtime, action, parts, *, log):
        """Stand in only for systemd: publish what the adopted authority records after settling."""
        self.assertEqual((action, parts, runtime), ("recover", [self.unit, "cli"], self.run_idtime))
        binding = json.loads((receipt / "recovery-start.json").read_text())
        self.assertEqual(binding, {"unit": self.unit, "adopts_invocation_id": self.adopted, "lanes": ["cli"],
                                   "runs": {self.run_id: "cli"}})
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"front": "MAIN", "what": "SCALER-B5", "event": "END", "run": self.run_id,
                                     "rc": 1, "status": "refused", "code": "PSI_PRESSURE_EXCEEDED"}) + "\n")
        invocation = "c" * 32
        self.record(receipt / "recovery-serving.json",
                    {"unit": self.unit, "invocation_id": invocation, "adopts_invocation_id": self.adopted})
        self.record(receipt / "recovery-desks-empty.json",
                    {"unit": self.unit, "invocation_id": invocation, "populated": 0})
        self.record(receipt / "recovery-outcome.json", {
            "unit": self.unit, "invocation_id": invocation, "adopts_invocation_id": self.adopted, "settled": True,
            "reservations": 0, "reserved_kib": 0, "open_runs": 0, "runs": binding["runs"]})
        self.record(receipt / "recovery-settled.json", {"unit": self.unit, "invocation_id": invocation,
                                                        "adopts_invocation_id": self.adopted, "reservations": 0})
        return 0

    def recover(self):
        output = io.StringIO()
        with patch.object(self.bootstrap, "transient", side_effect=self.adopted_authority) as unit, \
                patch.object(self.bootstrap, "quiescent_unit", return_value="not-found/inactive"), \
                patch.object(self.bootstrap, "wait_for_quiescent_unit", return_value=True), \
                patch.object(self.bootstrap, "capacity", return_value=64 << 30), \
                contextlib.redirect_stdout(output):
            rc = self.bootstrap.recover(str(self.receipt))
        lines = [json.loads(line) for line in output.getvalue().splitlines()]
        return rc, unit.call_count, lines

    def test_a_stopped_authority_with_an_open_never_born_run_is_adopted_and_settled(self):
        rc, starts, lines = self.recover()
        self.assertEqual((rc, starts), (0, 1))
        status = lines[-1]
        self.assertEqual((status["stage"], status["settled"], status["reservations"], status["open_runs"],
                          status["invocation_id"], status["recovered"], status["evidence"]),
                         ("settlement_status", True, 0, 0, self.adopted, True, True))
        self.assertFalse(self.claim.exists())
        self.assertFalse(self.run_idtime.exists())
        # The original records stay as the stopped authority wrote them.
        self.assertFalse(json.loads((self.receipt / "authority-outcome.json").read_text())["settled"])
        self.assertEqual(self.bootstrap.ledger_open_runs(self.ledger), set())

    def test_re_recovering_a_settled_receipt_starts_nothing(self):
        self.recover()
        before = {path.name: path.read_bytes() for path in self.receipt.iterdir() if path.is_file()}
        rc, starts, lines = self.recover()
        self.assertEqual((rc, starts, lines[-1]["settled"]), (0, 0, True))
        self.assertEqual({path.name: path.read_bytes() for path in self.receipt.iterdir() if path.is_file()},
                         before)
        self.assertFalse(self.claim.exists())

    def test_inconsistent_evidence_is_refused_before_any_unit_starts(self):
        info = self.ledger.stat()
        attempt = self.receipt / "cli/journal" / f"desk-{self.run_id}" / "attempt.json"
        cases = {
            "claim-names-another-receipt": (self.claim, {"unit": self.unit, "invocation_id": self.adopted,
                                                         "receipt": "g02-zzzzzzzz"}),
            "outcome-of-another-invocation": (self.receipt / "authority-outcome.json", {
                "unit": self.unit, "invocation_id": "d" * 32, "settled": False, "reservations": 0,
                "reserved_kib": 0, "open_runs": 1}),
            "attempt-bound-to-another-ledger": (attempt, {
                "run": self.run_id, "tools_invocation_id": self.adopted,
                "ledger": {"device": str(info.st_dev), "inode": str(info.st_ino + 1), "path": str(self.ledger)}}),
            "attempt-of-another-authority": (attempt, {
                "run": self.run_id, "tools_invocation_id": "e" * 32,
                "ledger": {"device": str(info.st_dev), "inode": str(info.st_ino), "path": str(self.ledger)}}),
            "fewer-open-runs-than-recorded": (self.receipt / "authority-outcome.json", {
                "unit": self.unit, "invocation_id": self.adopted, "settled": False, "reservations": 0,
                "reserved_kib": 0, "open_runs": 2}),
        }
        for name, (path, value) in cases.items():
            with self.subTest(case=name):
                original = path.read_bytes()
                self.record(path, value)
                try:
                    with patch.object(self.bootstrap, "transient") as unit:
                        self.assertEqual(self.refused().code, "G02_RECOVERY_EVIDENCE_INCONSISTENT")
                        unit.assert_not_called()
                    self.assertFalse((self.receipt / "recovery-start.json").exists())
                    self.assertTrue(self.claim.exists() or name == "claim-names-another-receipt")
                finally:
                    path.write_bytes(original)
        shutil.rmtree(self.run_idtime)
        with patch.object(self.bootstrap, "transient") as unit:
            self.assertEqual(self.refused().code, "G02_RECOVERY_EVIDENCE_INCONSISTENT")
            unit.assert_not_called()

    def test_the_boundary_refusal_names_reason_and_a_status_command(self):
        self.claim.unlink()
        error = io.StringIO()
        with patch.object(sys, "argv", ["g02_private_runtime.py", "--recover", str(self.receipt)]), \
                contextlib.redirect_stderr(error):
            self.assertEqual(self.bootstrap.main(), 1)
        document = json.loads(error.getvalue())
        self.assertEqual((document["code"], document["retry_after"], document["next_command"]["argv"][-2:]),
                         ("G02_RECOVERY_EVIDENCE_INCONSISTENT", None, ["--status", str(self.receipt)]))
        self.assertTrue(document["reason"])

    def test_status_of_retained_custody_names_the_recovery(self):
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(self.bootstrap.status(str(self.receipt)), 1)
        document = json.loads(error.getvalue())
        self.assertEqual((document["custody"], document["next_command"]["argv"][-2:]),
                         ("retained", ["--recover", str(self.receipt)]))

    def test_a_recovery_outcome_must_bind_the_adopted_invocation(self):
        self.recover()
        self.record(self.receipt / "recovery-serving.json",
                    {"unit": self.unit, "invocation_id": "c" * 32, "adopts_invocation_id": "f" * 32})
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.bootstrap.status(str(self.receipt)), 1)

    def test_settlement_follows_only_the_same_runs_own_driver_commands(self):
        owner, ledger = self.receipt / "cli/owner.json", self.ledger
        driver = str(self.bootstrap.REPO / "daemon-adapter/tools/b5_desk_driver.py")
        base = [sys.executable, "-B", driver, "--config", str(owner), "--run-id", self.run_id]
        replay = [*base, "--replay", "--desk-transaction", "1" * 32]
        accept = self.bootstrap.same_run_command
        self.assertEqual(accept({"next_command": {"argv": replay}}, self.run_id, owner, ledger), replay)
        stop = [*base, "--stop", "--live-lines", str(ledger)]
        self.assertEqual(accept({"next_command": {"argv": stop}}, self.run_id, owner, ledger), stop)
        for argv in ([*base[:6], "c" * 32, "--stop"], [*base, "--open"], [*base, "--stop", "--live-lines", "/tmp/x"],
                     [*base[:4], "/tmp/owner.json", *base[5:], "--stop"], ["bash", *base[1:], "--stop"],
                     [*replay, "--desk-transaction", "2" * 32]):
            self.assertIsNone(accept({"next_command": {"argv": argv}}, self.run_id, owner, ledger), argv)

    def test_the_launcher_binds_the_drivers_ledger_owner_without_importing_it(self):
        source = (TOOLS / "b5_desk_driver.py").read_text(encoding="utf-8")
        self.assertIn('FRONT, WHAT = "%s", "%s"\n' % self.bootstrap.DESK_LEDGER_OWNER, source)
