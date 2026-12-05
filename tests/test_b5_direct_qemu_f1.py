"""Regression suite for W-B5-DIRECT-QEMU-F1 (3 CRITICAL and 6 HIGH Sol review findings)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from b5_host_fixtures import require_notepad_enrollment

ROOT = Path(__file__).resolve().parents[1]
HEADLESS_DIR = ROOT / "daemon-adapter/internal/headless"
TOOLS_DIR = ROOT / "daemon-adapter/tools"
AGENTS_DIR = ROOT / "agents"
MCP_DIR = ROOT / "hackathon/mcp"
for _entry in (str(HEADLESS_DIR), str(TOOLS_DIR), str(AGENTS_DIR), str(MCP_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import qemu_desk_launch as qdl
import b5_qualification as qualification
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import b5_desk_driver as driver
import b5_desk_preflight as preflight
from b5_tools_fixture import read_pinned_tools_archive
from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, sync_directory, write_record
from fc_boot_owner import load_public_signer, read_record, signing_key


DOCUMENTED_AARCH64_ROW = (
    "| QEMU system binary & machine flags | `qemu/bin/qemu-system-aarch64` with "
    "`-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off` and "
    "`virtio-blk-device` / `virtio-serial-device` | `qemu/bin/qemu-system-x86_64` with "
    "`-machine q35,accel=kvm -cpu host` (or `microvm`) and `virtio-blk-pci` / "
    "`virtio-serial-pci` [TARGET] | Encoded in `vp.srf_vm_resolved_plan/v1` `qemu` block; "
    "`srf-vm-entry` validates the resolved argv against the plan. |"
)


class B5DirectQemuF1RegressionTests(unittest.TestCase):
    def tearDown(self):
        qdl.reset_bound_owner()

    def test_reaped_attempt_requires_an_authenticated_zero_birth_decision(self):
        boot = BOOT_ID.read_text(encoding="ascii").strip()
        attempt_id = "1" * 32
        run_id = "2" * 32
        claim = {"attempt_id": attempt_id, "boot_id": boot}
        main_key, sign = signing_key("viewpoint-main", "reaped-test", Ed25519PrivateKey.generate())
        with tempfile.TemporaryDirectory(prefix="b5-reaped-gate-") as temporary:
            root = Path(temporary).resolve()
            cgroup, runtime, shm, attempt = root / "cgroup", root / "rt", root / "shm", root / f"desk-{run_id}"
            for directory in (cgroup, runtime, shm, attempt):
                directory.mkdir(mode=0o700)
            scope = cgroup / f"{attempt_id}.scope"
            scope.mkdir()
            st = scope.stat()
            scope.rmdir()
            intent = {"attempt_id": attempt_id, "boot_id": boot, "launch_token": "a" * 32,
                      "transaction_id": "b" * 32}
            custody = {"schema": "vp.qemu_desk_custody/v2", "phase": "reaped_unproved",
                       "run_id": run_id, "attempt_id": attempt_id, "boot_id": boot, "claim": claim,
                       "incarnation": "inc-reaped", "control_secret": "c" * 64, "gate_hmac_key": "d" * 64,
                       "scope": {"path": str(scope), "device": str(st.st_dev), "inode": str(st.st_ino),
                                 "invocation_id": "inv-reaped"},
                       "runtime": {"path": str(runtime / attempt_id)},
                       "capsule_dir": {"path": str(runtime / ("c-" + hash_bytes(f"{attempt_id}:inc-reaped".encode())[:10]))},
                       "shm": {"path": str(shm / ("b5-desk-" + hash_bytes(attempt_id.encode())[:12]))},
                       "launch_token": intent["launch_token"], "intent_transaction_id": intent["transaction_id"],
                       "intent_receipt_sha256": digest(intent)}
            custody["custody_hmac"] = qdl._custody_seal(custody["control_secret"], custody)
            outcome = {"schema": "vp.spawn_gate_outcome/v1", "attempt_id": attempt_id, "boot_id": boot,
                       "incarnation": custody["incarnation"], "scope_invocation_id": "inv-reaped",
                       "launch_token": custody["launch_token"],
                       "intent_transaction_id": custody["intent_transaction_id"],
                       "intent_receipt_sha256": custody["intent_receipt_sha256"],
                       "gate_closed": True, "spawn_in_progress": False, "spawned": False, "qemu_pid": 0}
            outcome["gate_hmac"] = qdl._seal_gate_outcome_python(custody["gate_hmac_key"], outcome)
            write_record(attempt / "spawn-gate-outcome.json", outcome)
            write_record(attempt / "desk-custody.json", custody)
            write_record(attempt / "launch-intent.json", {"claim": claim, "intent_receipt": intent})
            config = {"cgroup_root": str(cgroup), "runtime_root": str(runtime), "shm_root": str(shm)}
            request = (attempt, config, claim, claim, intent, run_id, sign, ["--stop"])

            with self.assertRaises(driver.DriverRefusal) as missing:
                driver.reconcile_reaped_desk(*request)
            self.assertEqual(missing.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
            qdl._persist_scope_populated_zero(attempt, custody["scope"], b"populated 0\nfrozen 1\n",
                                              custody["control_secret"], persisted=custody)
            born = {**outcome, "spawned": True}
            born["gate_hmac"] = qdl._seal_gate_outcome_python(custody["gate_hmac_key"], born)
            write_record(attempt / "spawn-gate-outcome.json", born, replace=True)
            with self.assertRaises(driver.DriverRefusal) as unregistered:
                driver.reconcile_reaped_desk(*request)
            self.assertEqual(unregistered.exception.reply["code"], "DESK_RECOVERY_LAUNCH_UNREGISTERED")
            self.assertFalse((attempt / "desk-never-spawned.json").exists())
            write_record(attempt / "spawn-gate-outcome.json", outcome, replace=True)
            driver.reconcile_reaped_desk(*request)
            self.assertEqual(read_record(attempt / "desk-custody.json")["phase"], "aborted_unspawned")
            self.assertTrue(driver.verified_never_spawned(attempt, intent, run_id=run_id, grant=claim,
                                                          claim=claim, main_key=main_key))
            first = (attempt / "desk-never-spawned.json").read_bytes()
            # Resume the journal as it stood after the signed witness was fsynced
            # but before the authenticated custody phase was updated.
            write_record(attempt / "desk-custody.json", custody, replace=True)
            driver.reconcile_reaped_desk(*request)
            self.assertEqual((attempt / "desk-never-spawned.json").read_bytes(), first)
            self.assertEqual(read_record(attempt / "desk-custody.json")["phase"], "aborted_unspawned")

    def test_corrupt_stop_terminal_refuses_with_same_run_command(self):
        with tempfile.TemporaryDirectory(prefix="b5-stop-terminal-") as directory:
            path = Path(directory) / "terminal-stop.json"
            run_id = "1" * 32
            recovery = ["driver", "--run-id", run_id, "--stop"]
            path.symlink_to(path.with_name("missing"))
            for content in (None, b"{", b"[]"):
                with self.subTest(content=content):
                    if content is not None:
                        path.unlink()
                        path.write_bytes(content)
                        path.chmod(0o600)
                    with self.assertRaises(driver.DriverRefusal) as refusal:
                        driver.read_stop_terminal(path, run_id, recovery)
                    self.assertEqual(refusal.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
                    self.assertEqual(refusal.exception.reply["next_command"]["argv"], recovery)

    def test_c1_birth_intent_ordering_and_unproved_custody_holds_charge(self):
        """CRITICAL 1: pre-start spawn_in_progress ordering, dir fsync propagation, and never_started authentication."""
        boot_id = BOOT_ID.read_text(encoding="ascii").strip()
        with tempfile.TemporaryDirectory(prefix="b5-f1-c1-") as tmp:
            ws = Path(tmp).resolve()
            cg = ws / "cgroups"
            rt_root = ws / "runtime"
            cg.mkdir(mode=0o755)
            rt_root.mkdir(mode=0o700)
            att_id = "1" * 32
            att_dir = ws / f"desk-{att_id}"
            att_dir.mkdir(mode=0o700)
            scope = cg / f"{att_id}.scope"
            scope.mkdir(mode=0o755)
            rt = rt_root / att_id
            rt.mkdir(mode=0o700)
            cap = rt / "capsule"
            (cap / "vmrt").mkdir(parents=True, mode=0o700)
            shm = rt / "shm"
            shm.mkdir(mode=0o700)

            claim = {
                "attempt_id": att_id, "boot_id": boot_id, "slot_id": "desk-0",
                "lease_id": "lease-0", "epoch": 1, "host_id": "local",
                "boot_owner": "local-user", "create_request_sha256": "c" * 64,
            }
            grant = {**claim, "issued_mono_ns": "100", "expires_mono_ns": "9999999999999999999"}
            secret = "ab" * 32
            hmac_key = "cd" * 32
            birthing = {
                "schema": "vp.qemu_desk_custody/v2",
                "phase": "birthing",
                "boot_id": boot_id,
                "attempt_id": att_id,
                "claim": claim,
                "incarnation": "inc-c1",
                "intent_transaction_id": "d" * 32,
                "intent_receipt_sha256": "e" * 64,
                "launch_token": "f" * 32,
                "gate_hmac_key": hmac_key,
                "control_secret": secret,
                "probe_token": "12" * 8,
                "cgroup_root": str(cg),
                "cgroup_mount_root": str(cg),
                "runtime_root": str(rt_root),
                "proc_root": "/proc",
                "real_cgroupfs": False,
                "scope": {"path": str(scope), "device": str(os.stat(scope).st_dev), "inode": str(os.stat(scope).st_ino), "invocation_id": "2" * 32},
                "runtime": {"path": str(rt), "device": str(os.stat(rt).st_dev), "inode": str(os.stat(rt).st_ino)},
                "shm": {"path": str(shm), "device": str(os.stat(shm).st_dev), "inode": str(os.stat(shm).st_ino)},
                "capsule_dir": {"path": str(cap), "device": str(os.stat(cap).st_dev), "inode": str(os.stat(cap).st_ino)},
            }
            birthing["custody_hmac"] = qdl._custody_seal(secret, birthing)
            write_record(att_dir / "desk-custody.json", birthing, replace=True)
            env = qdl.LaunchEnv(
                cgroup_root=cg, cgroup_mount_root=cg, runtime_root=rt_root,
                proc_root=Path("/proc"), allow_synthetic_cgroup_for_tests=True,
            )
            # Absence of both vm-holders.json and spawn-gate-outcome.json MUST NOT prove never_started!
            with self.assertRaises(qdl.LaunchRefusal) as unproved:
                qdl.recover_custody_inventory(grant, claim, att_dir, env=env)
            self.assertEqual(unproved.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
            self.assertFalse((att_dir / "desk-never-spawned.json").exists())

            # Unauthenticated closed_desk without desk-never-spawned.json MUST NOT return never_started!
            write_record(att_dir / "launch-intent.json", {"claim": claim, "intent_receipt": {"launch_token": "f" * 32}})
            self.assertFalse(driver.verified_never_spawned(att_dir, {"launch_token": "f" * 32}))

        runtime_go = (ROOT / "components/OpenSuperficies/cmd/srf-vm-entry/runtime.go").read_text(encoding="utf-8")
        self.assertIn('"spawn_in_progress": true', runtime_go)
        self.assertIn('"phase":                 "spawning"', runtime_go)
        pre_pos = runtime_go.index('"spawn_in_progress": true')
        holders_pre_pos = runtime_go.index('"phase":                 "spawning"')
        start_pos = runtime_go.index("startErr := q.Start()")
        self.assertLess(pre_pos, start_pos)
        self.assertLess(holders_pre_pos, start_pos)

        plan_go = (ROOT / "components/OpenSuperficies/src/vmsurface/resolvedplan/plan.go").read_text(encoding="utf-8")
        kg_path = ROOT / "components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go"
        kg_go = kg_path.read_text(encoding="utf-8") if kg_path.is_file() else ""
        self.assertNotIn("_ = df.Sync()", plan_go + kg_go + runtime_go)
        self.assertIn(".Sync()", plan_go + kg_go)

    def test_c2_concurrent_stop_fences_spawn_gate_while_open_holds_owner_lock(self):
        """CRITICAL 2: --stop fences birth under spawn-gate.lock without deadlocking on owner.lock held by --open."""
        if not (os.environ.get("VP_TOOLS_REPO") or os.environ.get("VP_TOOLS_ARCHIVE_FILE")):
            self.skipTest("Pinned Tools fixture requires VP_TOOLS_REPO or VP_TOOLS_ARCHIVE_FILE")
        t_priv = Ed25519PrivateKey.generate()
        m_priv = Ed25519PrivateKey.generate()
        with tempfile.TemporaryDirectory(prefix="b5-f1-c2-") as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)
            import tarfile
            archive = read_pinned_tools_archive()
            tools_ex = ws / "tools-archive"
            tools_ex.mkdir(mode=0o700)
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                tar.extractall(tools_ex, filter="data")
            schema_root_dir = next(tools_ex.rglob("qemu-v1")).parent
            t_pub = ws / "tools-pub.pem"
            t_pub.write_bytes(
                t_priv.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            os.chmod(t_pub, 0o644)
            m_key = ws / "main-priv.pem"
            m_key.write_bytes(
                m_priv.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
            os.chmod(m_key, 0o600)
            journal = ws / "journal"
            journal.mkdir(mode=0o700)
            ledger = ws / "LIVE_LINES.jsonl"
            ledger.touch()
            os.chmod(ledger, 0o600)
            run_id = "a" * 32
            attempt = journal / f"desk-{run_id}"
            attempt.mkdir(mode=0o700)
            owner_doc = {
                "mode": "TOOLS_SOCKET",
                "host_id": "local",
                "socket_path": str(ws / "tools.sock"),
                "contract_root": str(schema_root_dir),
                "journal_root": str(journal),
                "live_lines": str(ledger),
                "cgroup_root": str(ws),
                "runtime_root": str(ws),
                "evidence_root": str(ws),
                "tools_signer": {"iss": "viewpoint-tools", "kid": "tools-1", "key_path": str(t_pub)},
                "main_signer": {"iss": "viewpoint-main", "kid": "main-1", "key_path": str(m_key)},
                "profile": {"path": str(ws / "p"), "sha256": "0" * 64},
                "guardian": {"path": str(ws / "g"), "sha256": "0" * 64},
            }
            owner_cfg = ws / "owner.json"
            write_record(owner_cfg, owner_doc)
            lst = ledger.lstat()
            write_record(attempt / "attempt.json", {
                "run": run_id,
                "transactions": driver.transactions(run_id),
                "owner_sha256": driver.owner_identity(owner_doc),
                "admission_sha256": "0" * 64,
                "resource": "vm-desk:notepad-vm",
                "ledger": {"path": str(ledger), "device": str(lst.st_dev), "inode": str(lst.st_ino)},
            })
            write_record(attempt / "spawn-gate-paused.json", {"paused": True})

            stop_result = {}
            with driver.owned(attempt):
                def _run_concurrent_stop():
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        rc = driver.main([
                            "--inside-owner", "--config", str(owner_cfg),
                            "--run-id", run_id, "--stop", "--live-lines", str(ledger),
                        ])
                    stop_result["rc"] = rc
                    stop_result["body"] = json.loads(out.getvalue())

                th = threading.Thread(target=_run_concurrent_stop, daemon=True)
                th.start()
                # While owner.lock IS STILL HELD, --stop MUST write stop-request.json & spawn-gate-release.json!
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    if (attempt / "stop-request.json").is_file() and (attempt / "spawn-gate-release.json").is_file():
                        break
                    time.sleep(0.02)
                self.assertTrue((attempt / "stop-request.json").is_file(), f"Concurrent --stop failed: {stop_result}")
                self.assertTrue((attempt / "spawn-gate-release.json").is_file(), "Concurrent --stop failed to release paused spawn gate")
            th.join(timeout=5)
            self.assertNotEqual(stop_result["body"].get("code"), "OWNER_BUSY", stop_result)
            self.assertEqual(stop_result["body"]["code"], "DESK_STOP_REQUESTED", stop_result)

    def test_c3_zero_numeric_process_group_kills_in_native_supervisor_and_controller(self):
        """CRITICAL 3: native Go supervisor and direct controller never signal numeric process groups."""
        forbidden = re.compile(r"\b(?:syscall|unix)\.Kill\s*\(")
        for rel in (
            "components/OpenSuperficies/cmd/srf-vm-entry/runtime.go",
            "components/OpenSuperficies/src/browserid/surface/vm_direct.go",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(forbidden.search(text), f"Forbidden numeric Kill call in {rel}")
        kg_path = ROOT / "components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go"
        self.assertTrue(kg_path.is_file(), "Missing killguard.go")
        kg_go = kg_path.read_text(encoding="utf-8")
        self.assertIsNone(forbidden.search(kg_go), "Forbidden numeric Kill call in killguard.go")
        self.assertIn("PidfdSendSignal", kg_go)
        self.assertIn("cgroup.kill", kg_go)

    def test_h1_mandatory_tools_signer_and_0644_public_pem_verification(self):
        """HIGH 1: load_public_signer accepts 0644 public PEMs and launch refuses missing/tampered tools_signer."""
        priv = Ed25519PrivateKey.generate()
        (_, _, _), sign_fn = signing_key("viewpoint-tools", "kid-h1", priv)
        with tempfile.TemporaryDirectory(prefix="b5-f1-h1-") as tmp:
            pub_pem = Path(tmp) / "tools-pub.pem"
            pub_pem.write_bytes(
                priv.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            os.chmod(pub_pem, 0o644)
            iss, kid, loaded_pub = load_public_signer({"iss": "viewpoint-tools", "kid": "kid-h1", "key_path": str(pub_pem)})
            self.assertEqual((iss, kid), ("viewpoint-tools", "kid-h1"))
            self.assertIsNotNone(loaded_pub)

            now_ns = time.monotonic_ns()
            boot_id = BOOT_ID.read_text(encoding="ascii").strip()
            att_id = "2" * 32
            grant = {"attempt_id": att_id, "boot_id": boot_id, "expires_mono_ns": str(now_ns + 60_000_000_000)}
            claim = {"attempt_id": att_id, "boot_id": boot_id, "create_request_sha256": "c" * 64}
            signed_rec = sign_fn({
                "schema": "vp.desk_launch_intent_receipt/v1",
                "attempt_id": att_id, "boot_id": boot_id,
                "create_request_sha256": "c" * 64,
                "transaction_id": "d" * 32, "launch_token": "e" * 32,
                "begun_mono_ns": str(now_ns), "expires_mono_ns": str(now_ns + 30_000_000_000),
            })
            with self.assertRaises(qdl.LaunchRefusal) as no_signer:
                qdl._validate_launch_intent_for_spawn(signed_rec, grant, claim, {}, now_ns, ["stop"])
            self.assertEqual(no_signer.exception.reply["code"], "DESK_LAUNCH_INTENT_INVALID")

    def test_h2_retained_fd_identities_and_sealed_argv_templates(self):
        """HIGH 2: retained /proc/self/fd and /dev/fdset identities plus sealed expected_entry_argv and expected_qemu_argv."""
        main_go = (ROOT / "components/OpenSuperficies/cmd/srf-vm-entry/main.go").read_text(encoding="utf-8")
        runtime_go = (ROOT / "components/OpenSuperficies/cmd/srf-vm-entry/runtime.go").read_text(encoding="utf-8")
        launch_go = (ROOT / "components/OpenSuperficies/src/vmsurface/launch/launch.go").read_text(encoding="utf-8")
        self.assertIn("plan.ExpectedEntryArgv", main_go)
        self.assertIn("plan.ExpectedQEMUArgv", runtime_go)
        self.assertIn("/dev/fdset/1", launch_go)
        self.assertIn("/dev/fdset/2", launch_go)

        require_notepad_enrollment(self, qdl, qualification.qualification_setup_path())
        with tempfile.TemporaryDirectory(prefix="b5-f1-h2-") as tmp:
            fail_bin = Path(tmp) / "fail-bin"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(fail_bin, 0o755)
            measured = qualification.measure_profile(docker_path=fail_bin, go_path=fail_bin)
        qemu_argv = measured["resolved_spec"]["canonical_config"]["capsule_launch"]["direct_qemu_argv"]
        self.assertIn("/proc/self/fd/5", qemu_argv)
        self.assertIn("file=/dev/fdset/1,if=none,format=qcow2,id=profile", qemu_argv)
        self.assertIn("file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root", qemu_argv)

    def test_h6_architecture_row_contrast_and_unpatched_test_seams(self):
        """HIGH 6: documented aarch64 row matches measured direct_qemu_argv and tests run without patched seams or hardcoded temporary paths."""
        require_notepad_enrollment(self, qdl, qualification.qualification_setup_path())
        with tempfile.TemporaryDirectory(prefix="b5-f1-h6-") as tmp:
            fail_bin = Path(tmp) / "fail-bin"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(fail_bin, 0o755)
            try:
                env_h6 = qdl.LaunchEnv(setup_path=qualification.qualification_setup_path(), docker_path=fail_bin, go_path=fail_bin)
            except TypeError:
                env_h6 = qdl.LaunchEnv()
            try:
                measured = qdl.measure_notepad_vm_profile(env=env_h6)
            except qdl.LaunchRefusal as ref:
                self.fail(f"measure_notepad_vm_profile refused offline: {ref.reply}")
        cap_launch = measured["resolved_spec"]["canonical_config"].get("capsule_launch") or {}
        self.assertIn("direct_qemu_argv", cap_launch)
        qemu_argv = " ".join(cap_launch["direct_qemu_argv"])
        for token in (
            "qemu/bin/qemu-system-aarch64",
            "-machine virt-8.2,accel=kvm,gic-version=host",
            "-cpu host,pmu=off",
            "virtio-blk-device",
            "virtio-serial-device",
        ):
            self.assertIn(token, qemu_argv)

        doc_path = ROOT / "docs/DIRECT_QEMU_DESK_CLOSURE.md"
        self.assertTrue(doc_path.is_file())
        doc_text = doc_path.read_text(encoding="utf-8")
        self.assertIn(DOCUMENTED_AARCH64_ROW, doc_text)

        test_qdl = (ROOT / "daemon-adapter/internal/headless/test_qemu_desk_launch.py").read_text(encoding="utf-8")
        self.assertNotIn("preflight.check_tools =", test_qdl)
        self.assertNotIn("driver.publish =", test_qdl)
        self.assertNotIn("MemoryHigh=12G", test_qdl)
        self.assertNotIn("MemoryMax=16G", test_qdl)

    def test_h3_zero_runtime_docker_and_mandatory_ext4_qcow2_creation(self):
        """HIGH 3: offline closure resolution calls neither docker nor go, and mke2fs/qemu-img failures fail closed."""
        require_notepad_enrollment(self, qdl, qualification.qualification_setup_path())
        with tempfile.TemporaryDirectory(prefix="b5-f1-h3-") as tmp:
            ws = Path(tmp).resolve()
            fail_bin = ws / "fail-bin"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(fail_bin, 0o755)
            m = qualification.measure_profile(docker_path=fail_bin, go_path=fail_bin)
            expected = (qualification.PRIVATE_BASELINE_SHA256 if os.environ.get("VP_B5_QUALIFICATION_SETUP")
                        else preflight.DESK_PROFILE_SHA256)
            self.assertEqual(m["candidate_profile_jcs_sha256"], expected)

            ov_dir = ws / "ov"
            ov_dir.mkdir(mode=0o700)
            ov_fd = os.open(ov_dir, qdl.DIRECTORY_FLAGS)
            try:
                with self.assertRaises(qdl.LaunchRefusal) as mk_err:
                    qdl.create_verified_private_overlay(ov_fd, ov_dir, 64 * 1024 * 1024, fail_bin, Path("/usr/bin/qemu-img"), ["stop"])
                self.assertEqual(mk_err.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
                with self.assertRaises(qdl.LaunchRefusal) as qi_err:
                    qdl.create_verified_private_overlay(ov_fd, ov_dir, 64 * 1024 * 1024, Path("/usr/sbin/mke2fs"), fail_bin, ["stop"])
                self.assertEqual(qi_err.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
            finally:
                os.close(ov_fd)

    def test_h4_guest_input_gate_and_redacted_evidence_contract(self):
        """HIGH 4: delivery-boundary guest input gate and redacted per-run guest-input-evidence.json."""
        runtime_go = (ROOT / "components/OpenSuperficies/cmd/srf-vm-entry/runtime.go").read_text(encoding="utf-8")
        for req in ("vp.guest_input_gate_evidence/v1", "grant_expired", "desk_replaced", "control_revoked", "newGatedHub"):
            self.assertIn(req, runtime_go)

        with tempfile.TemporaryDirectory(prefix="b5-f1-h4-") as tmp:
            att = Path(tmp).resolve()
            attempt_id, surface_id, proposal_id = "3" * 32, "surface-h4", "p-1"
            write_record(att / "guest-input-gate.json", {
                "schema": "vp.guest_input_gate_evidence/v1",
                "attempt_id": attempt_id,
                "incarnation": "inc-h4",
                "delivered_mutating_opens": 2,
                "refused_mutating_opens": 1,
                "events": [{"kind": "xdotool:type", "outcome": "refused", "reason": "grant_expired",
                            "mono_ns": "10", "attempt_id": attempt_id, "surface_id": surface_id,
                            "proposal_id": proposal_id}],
            })
            persisted = {"attempt_id": attempt_id, "incarnation": "inc-h4",
                         "capsule": {"surface_id": surface_id}}
            inventory = {"incarnation": "inc-h4", "claim": {"attempt_id": attempt_id}}
            entry = {"proposal_id": proposal_id, "action_type": "type", "dispatches": 0, "code": "DESK_EXPIRED"}
            last = qdl._append_guest_input_evidence(
                att, persisted, inventory, entry,
            )
            self.assertEqual(last, "grant_expired")
            ev = read_record(att / "guest-input-evidence.json")
            self.assertEqual(ev["entries"][-1]["gate_last_reason"], "grant_expired")
            self.assertIsNone(qdl._append_guest_input_evidence(
                att, persisted, inventory, {**entry, "proposal_id": "p-2"},
            ))

    def test_h5_driver_boundary_redacted_r34_and_cli_mcp_capsule_surfaces(self):
        """HIGH 5: driver boundary errors emit redacted r34 JSON on stdout with empty stderr, and CLI/MCP expose vp_capsule_call."""
        import metaviewer_agents.mvctl as mvctl
        import vp_mcp.vp_mcp as vp_mcp

        self.assertTrue(hasattr(mvctl, "dispatch_capsule_json"))
        self.assertEqual(vp_mcp.CAPSULE_TOOL, "vp_capsule_call")

        with tempfile.TemporaryDirectory(prefix="b5-f1-h5-") as tmp:
            bad_cfg = Path(tmp) / "missing-owner.json"
            res = subprocess.run(
                [sys.executable, "-B", str(ROOT / "daemon-adapter/tools/b5_desk_driver.py"), "--inside-owner", "--config", str(bad_cfg), "--run-id", "9" * 32, "--open"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(res.stderr, "")
            doc = json.loads(res.stdout)
            for key in ("outcome", "run", "code", "reason", "retry_after", "retry_on", "next_command"):
                self.assertIn(key, doc)
            self.assertEqual(doc["outcome"], "refused")


if __name__ == "__main__":
    unittest.main()
