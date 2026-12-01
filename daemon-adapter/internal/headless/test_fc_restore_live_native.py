"""Real Firecracker, KVM and sandbox for the C7 sealed point.

The approved rewind artifact set is not an input of this test. The pinned R7 cell answers the
guest greeting in its place, so the rewind reset handshake and fence are the only NativeC7 steps
substituted. Launch, Mark, sealing, unsealing, snapshot load and custody are NativeC7's own code.
Run with the Q2 recipe: an isolated PID namespace and disposable delegated cgroups.
"""

import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import fc_restore_live_native as native
from fc_boot import IsolationUnverified, canonical, decode, digest, hash_bytes, selected, write_record
from fc_boot_owner import OWNER, read_record, signing_key
from fc_boot_tier1 import NativeTier1, directory, identity, read_pin, status
from fc_restore_live import Episode
from fc_restore_live_native import NativeC7, point_nonce, sealed_size
from fc_restore_owner import BINDING
import test_fc_boot_tier1 as base

INVENTORY = {"api.sock", "vsock.sock", "console"}


def qualified(runtime):
    """The test namespace owns a disposable delegation. Only the host identity and unit-layout
    preflight is substituted: NativeTier1.before_boot runs unmodified before every launch."""
    runtime.groups = set(os.getgroups())
    runtime.baseline = int(status(Path("/proc/self/status"))["Seccomp_filters"][0])
    runtime.harness.check_kvm()
    runtime.cgroup_root_id = identity(runtime.root)
    runtime.runtime_root_id = directory(runtime.runtime_root, private=True)


class SealedCell(NativeC7):
    """NativeC7 with the R7 guest greeting where the rewind guest resets its command stream."""

    def quiesced(self, deadline):
        # The R7 guest serves one request per connection, so a closed stream is its fence.
        self.close_stream()

    def attach_guest(self, generation, deadline):
        self.harness.wait_socket(self.vsock, self.process, deadline)
        self.vsock_seen = True
        while True:
            try:
                # NativeTier1.guest proves the guest token before any other exchange.
                with self.guest(min(deadline, time.monotonic() + 0.5)):
                    break
            except (ConnectionError, FileNotFoundError, TimeoutError, RuntimeError):
                time.sleep(min(0.02, self.harness.remaining(deadline)))
        self.epoch = generation


class NativeC7Grant(unittest.TestCase):
    def test_grant_expiring_during_restore_never_resumes_a_guest(self):
        identifier = "c7-" + "a" * 32
        manifest = {"sealed": True}
        point = {"id": identifier, "sha256": digest(manifest)}
        seed = "b" * 64
        for expiry_step, expected_api in (("spawn", []), ("load", ["/snapshot/load"])):
            with self.subTest(expiry_step=expiry_step):
                cell = Mock(workspace=Path("."), evidence=Path("."), journal=Path("."),
                            grant={"expires_mono_ns": "2", "admission_request_id": "c7-old"})
                clock = Mock(return_value=1)

                def expire():
                    clock.return_value = 2

                if expiry_step == "spawn":
                    cell.harness.wait_socket.side_effect = lambda *_: expire()
                else:
                    cell.configure.side_effect = lambda *_, **__: expire()
                with patch.object(native, "read_record", return_value=manifest), \
                        patch.object(native, "unpack_point"), patch.object(native, "record_once"), \
                        patch.object(native.time, "monotonic_ns", clock):
                    with self.assertRaises(IsolationUnverified) as failed:
                        NativeC7.launch(cell, point, seed)
                self.assertIn("grant expired", failed.exception.reason)
                self.assertEqual([call.args[0] for call in cell.configure.call_args_list], expected_api)
                cell.attach_guest.assert_not_called()
                cell.remove_point_files.assert_called_once()


class C7Q2Fixture:
    boot = base.Tier1.boot
    cell_type = SealedCell

    def setUp(self):
        base.Tier1.setUp(self)
        self.assertNotEqual(os.readlink("/proc/self/ns/pid"), "pid:[4026531836]")
        cgroup = Path(os.environ["FC_BOOT_Q2_CGROUP"])
        self.assertIn(cgroup, (base.tier1.CGROUP / Path("/proc/self/cgroup").read_text().strip()[4:]).parents)
        for path in (self.root / "runtime", self.root / "outside"):
            path.mkdir(mode=0o700)
        caps = {"memory.high": str(384 << 20), "memory.max": str(512 << 20),
                "memory.swap.max": "0", "pids.max": "64", "cpu.max": "100000 100000",
                "cpuset.cpus": (cgroup / "cpuset.cpus.effective").read_text().strip()}
        self.policy.value.update(cgroup_root=str(cgroup), leaf_caps=caps)
        self.evidence = self.root / "outside"

    def cell(self, role):
        grant = {**self.tools.create()["grant"], "attempt_id": "c7-" + role + "-" + secrets.token_hex(8),
                 "lease_id": "lease-" + role, "admission_request_id": "c7-" + role}
        cell = self.cell_type(self.policy, grant, self.root / role)
        cell.journal.mkdir(mode=0o700)
        self.addCleanup(self.settle, cell)
        return cell

    @staticmethod
    def settle(cell):
        try:
            cell.retire()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass

    def launch(self, cell, point, seed):
        started = time.monotonic()
        with patch.object(NativeTier1, "preflight", qualified):
            cell.launch(point, seed)
        ready = time.monotonic() - started
        # before_boot kept the point-derived token, and no decrypted byte stays beside the VMM.
        self.assertEqual(cell.nonce, point_nonce(bytes.fromhex(seed)))
        self.assertEqual({item.name for item in cell.workspace.iterdir()}, INVENTORY)
        with cell.guest(time.monotonic() + 5) as channel:
            self.assertEqual(cell.harness.exchange(channel, f"PING {cell.nonce}", time.monotonic() + 5),
                             f"PONG {cell.nonce}")
        return ready

    def mark(self, cell, seed, clock):
        seal = native.pack_point

        def timed(*args, **options):
            started = time.monotonic()
            try:
                return seal(*args, **options)
            finally:
                clock["seal"] = time.monotonic() - started

        started = time.monotonic()
        with patch.object(native, "pack_point", timed):
            cell.mark(self.evidence / (self.point + ".disk"))
        clock["mark"] = time.monotonic() - started
        self.assertEqual({item.name for item in cell.workspace.iterdir()}, INVENTORY)

    def manifest(self, path, identifier):
        """The checkpoint manifest Tools publishes for a sealed point."""
        data = path.read_bytes()
        record = {"schema": "vp.restore_checkpoint/v1", "disk_bytes": len(data), "disk_sha256": hash_bytes(data)}
        write_record(self.evidence / (identifier + ".json"), record, mode=0o400)
        return {"id": identifier, "sha256": digest(record)}

    def parent_point(self, seed, clock):
        """Boot a parent, Mark it and return the sealed point with its manifest."""
        parent = self.cell("parent")
        clock.setdefault("cold", []).append(self.launch(parent, None, seed))
        self.mark(parent, seed, clock)
        return parent, self.manifest(self.evidence / (self.point + ".disk"), self.point)


@unittest.skipUnless("FC_BOOT_Q2_CGROUP" in os.environ and "FC_BOOT_TEST_ASSETS" in os.environ,
                     "the native C7 gate needs the isolated PID namespace and cgroups of the Q2 recipe")
class NativeC7Q2(C7Q2Fixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        assets = Path(os.environ["FC_BOOT_TEST_ASSETS"])
        engine = read_pin(assets / "firecracker", base.CELL_IMAGE["runtime_sha256"])
        kernel = read_pin(assets / "vmlinux-6.1.188", base.CELL_IMAGE["kernel_sha256"])
        init = read_pin(assets / "init-aarch64", base.CELL_IMAGE["guest_init_sha256"])
        initrd = self.policy.harness.initramfs(init)
        self.assertEqual(hash_bytes(initrd), base.CELL_IMAGE["image_sha256"])
        self.policy.held = self.approved, Path("/usr/bin/bwrap").read_bytes(), {
            "firecracker": engine, "Image": kernel, "initrd": initrd}

    def test_sealed_point_round_trips_through_a_real_snapshot(self):
        self.point = "c7-" + secrets.token_hex(16)
        seed = secrets.token_hex(32)
        clock = {}
        parent, point = self.parent_point(seed, clock)
        artifact = self.evidence / (self.point + ".disk")
        data = artifact.read_bytes()
        # A whole guest RAM image is sealed, with neither the point secret nor the guest token.
        self.assertGreater(len(data), 256 << 20)
        self.assertLessEqual(len(data), sealed_size(native.LIMITS))
        self.assertNotIn(bytes.fromhex(seed), data)
        self.assertNotIn(bytes.fromhex(parent.nonce), data)
        self.assertEqual(oct(artifact.stat().st_mode & 0o777), "0o400")
        # Sealing a real image takes seconds at most, far inside any grant the driver admits.
        self.assertLess(clock["seal"], 10)

        # A fresh VMM resumes from the sealed point and proves the token of the parent's first boot.
        restored = []
        for index in range(3):
            cell = self.cell(f"old{index}")
            clock.setdefault("restore", []).append(self.launch(cell, point, seed))
            restored.append(cell)
        for index in range(2):
            clock["cold"].append(self.launch(self.cell(f"cold{index}"), None, seed))
        with parent.guest(time.monotonic() + 5) as channel:
            self.assertEqual(parent.harness.exchange(channel, f"PING {parent.nonce}", time.monotonic() + 5),
                             f"PONG {parent.nonce}")
        # Every VM closes behind a custody witness and its published evidence.
        for cell in (parent, *restored):
            proof, observations = cell.retire()
            self.assertEqual((proof["kind"], observations), ("reaped", {"scope_gone": True, "surviving_pids": []}))
            reference = cell.observe({"attempt_id": cell.grant["attempt_id"]}, proof, str(time.monotonic_ns()))
            # Custody evidence is published for Tools, so it is world-readable and hash-pinned.
            custody = decode((self.evidence / (reference["id"] + ".json")).read_bytes())
            self.assertEqual((custody["schema"], hash_bytes(canonical(custody))), ("vp.fc_custody/v1", reference["sha256"]))
        self.assertFalse(any(cell.scope.exists() or cell.workspace.exists() for cell in (parent, *restored)))
        cold, restore = (sum(clock[key]) / len(clock[key]) for key in ("cold", "restore"))
        print("C7_NATIVE_TIMING " + json.dumps({
            "cold_boots": len(clock["cold"]), "restores": len(clock["restore"]),
            "cold_ready_s": round(cold, 4), "restored_ready_s": round(restore, 4),
            "cold_ready_per_s": round(1 / cold, 3), "restored_ready_per_s": round(1 / restore, 3),
            "restored_over_cold": round(cold / restore, 3), "seal_s": round(clock["seal"], 4),
            "mark_s": round(clock["mark"], 4), "sealed_bytes": len(data)}), flush=True)

    def test_tampered_seal_never_reaches_the_vmm_workspace(self):
        self.point = "c7-" + secrets.token_hex(16)
        seed = secrets.token_hex(32)
        parent, _ = self.parent_point(seed, {})
        sealed = (self.evidence / (self.point + ".disk")).read_bytes()
        self.assertEqual({item.name for item in parent.workspace.iterdir()}, INVENTORY)
        # One flipped byte sits in the tag of guest RAM: the first section still verifies.
        identifier = "c7-" + secrets.token_hex(16)
        tampered = self.evidence / (identifier + ".disk")
        tampered.write_bytes(sealed[:-1] + bytes([sealed[-1] ^ 1]))
        tampered.chmod(0o400)
        point = self.manifest(tampered, identifier)
        old = self.cell("old")
        with self.assertRaisesRegex(ValueError, "ISOLATION_UNVERIFIED"):
            self.launch(old, point, seed)
        # The section that had verified is gone with the one that failed.
        self.assertLessEqual({item.name for item in old.workspace.iterdir()}, INVENTORY)
        self.assertFalse(old.boot_requested)
        # The seal is proved before a VMM exists: nothing was spawned and no decrypted byte reached
        # a VMM. The attempt closes as one that never started, which needs no socket inventory.
        self.assertFalse(old.spawn_attempted)
        self.assertIsNone(old.process)
        main_key, sign = signing_key("main", "fixture-main", self.tools.keys["main"])
        episode = Episode(self.root / "attempts", self.evidence, self.point.removeprefix("c7-"),
                          SimpleNamespace(contract=self.contract), main_key, sign, {}, None)
        episode.root.mkdir(mode=0o700)
        episode.instances["old"] = old
        claim = {**selected(old.grant, BINDING), "boot_owner": OWNER, "create_request_sha256": "a" * 64}
        witness = episode.reap("old", old.grant, claim)
        self.assertEqual(witness["proof"]["kind"], "never_started")
        self.assertFalse(old.scope.exists() or old.workspace.exists())
        attempt = episode.attempt(old.grant)
        self.assertEqual(read_record(attempt / "retirement-intent.json"), claim)
        self.assertEqual(read_record(attempt / "terminal.json"),
                         {"outcome": "never_started", "witness_sha256": digest(witness)})
        reference = witness["evidence_ref"]
        custody = (self.evidence / (reference["id"] + ".json")).read_bytes()
        self.assertEqual(hash_bytes(custody), reference["sha256"])
        self.assertEqual(decode(custody), {
            "schema": "vp.fc_custody/v1", "claim": claim, "proof": witness["proof"],
            "observed_mono_ns": witness["observed_mono_ns"], "scope_path": str(old.scope),
            "runtime_dir": str(old.workspace),
        })
        self.assertEqual(episode.reap("old", old.grant, claim), witness)
        # The parent that owns the point was never disturbed.
        with parent.guest(time.monotonic() + 5) as channel:
            self.assertEqual(parent.harness.exchange(channel, f"PING {parent.nonce}", time.monotonic() + 5),
                             f"PONG {parent.nonce}")


if __name__ == "__main__":
    unittest.main()
