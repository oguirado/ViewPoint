"""Offline regressions for the B9 installation entry point."""

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import os
from pathlib import Path
import shlex
import socket
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

ENTRY = Path(__file__).resolve().parents[2] / "tools/fcbootl-b9.py"
SPEC = spec_from_file_location("fcbootl_b9", ENTRY)
B9 = module_from_spec(SPEC)
SPEC.loader.exec_module(B9)


class B9Install(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(TemporaryDirectory(prefix="b9-")))
        self.journal = self.state / "journal"
        self.journal.mkdir(mode=0o700)
        self.socket = self.state / "tools.sock"
        listener = self.enterContext(socket.socket(socket.AF_UNIX))
        listener.bind(str(self.socket))
        self.socket.chmod(0o600)
        (self.state / "LIVE_LINES.jsonl").touch()
        (self.journal / "evidence").mkdir(mode=0o700)
        self.profile = {
            "profile_id": "batch", "image": {"image_sha256": "fixture"},
            "credential_provenance": {"id": "provenance.json", "sha256": B9.digest({})},
        }
        policy = {"cgroup_root": "/fixture/cgroups", "runtime_root": "/fixture/runtime",
                  "evidence_root": str(self.journal / "evidence")}
        psi = {"mode": "enforce"}
        self.site = {
            "owner": {"socket_path": str(self.socket), "journal_root": str(self.journal),
                      "contract_root": str(self.state), "host_id": "fixture",
                      "tier1_policy": {"path": "policy.json", "sha256": B9.digest(policy)},
                      "psi_policy_path": "psi.json", "psi_policy_sha256": B9.digest(psi),
                      "accepted_grant_ttl_ns": [1000]},
            "uid": os.getuid(), "gid": os.getgid(), "profile": "profile.json",
            "initramfs": "initrd", "provenance": "provenance.json", "service": "service.json",
            "registration": {"tier": 1}, "requested_ram_bytes": 512, "r7_release_id": "fixture",
        }
        self.service = {"auth_mode": "same_user", "socket_path": str(self.socket), "host_id": "fixture",
                        "cgroup_root": policy["cgroup_root"], "runtime_root": policy["runtime_root"],
                        "ledger_root": str(self.journal), "profiles": {}}
        self.records = {self.state / "site.json": self.site, "profile.json": self.profile,
                        "policy.json": policy, "psi.json": psi, "provenance.json": {},
                        "service.json": self.service}

    def invoke(self, *flags):
        stdout, stderr = StringIO(), StringIO()
        with (patch.object(sys, "argv", [str(ENTRY), "--state", str(self.state), "--inside-scope", *flags]),
              redirect_stdout(stdout), redirect_stderr(stderr)):
            rc = B9.entry()
        return rc, stdout.getvalue(), stderr.getvalue()

    def stub_boundaries(self):
        self.enterContext(patch.object(B9, "read_record", side_effect=self.records.__getitem__))
        self.enterContext(patch.object(os, "getgroups", return_value=[]))
        self.enterContext(patch.object(B9, "BATCH_PROFILE_SHA256", B9.digest(self.profile)))
        self.contract = self.enterContext(patch.object(B9, "Contract")).return_value
        self.enterContext(patch.object(B9, "provisioned_witness", return_value=(("main", "kid"), Mock())))
        for boundary in ("read_pin", "authorize_job", "before_reservation"):
            self.enterContext(patch.object(B9, boundary))
        self.settlement = self.enterContext(patch.object(B9, "verify_settlement"))
        self.owner = self.enterContext(patch.object(B9, "owner_main", side_effect=AssertionError("owner invoked")))

    def test_pending_transaction_emits_replay_action(self):
        self.stub_boundaries()
        self.service["profiles"][B9.BATCH_PROFILE_SHA256] = self.site["registration"]
        pending = self.journal / "pending-tools.json"
        pending.touch()

        for flags in ((), ("--run-id", "new-qualification")):
            rc, stdout, stderr = self.invoke(*flags)
            self.assertEqual((rc, stdout), (1, ""))
            refusal = B9.decode(stderr.encode())
            self.assertNotIn("--run-id", shlex.split(refusal["next_command"]))
        self.assertEqual(refusal["status"], "B9_REFUSED")
        self.assertIn("pending", refusal["reason"])
        self.assertEqual(refusal["retry_after"], 0)
        self.assertEqual(shlex.split(refusal["next_command"])[-3:],
                         ["--state", str(self.state), "--replay-pending"])
        self.assertTrue(pending.exists())
        self.assertFalse((self.state / "owner.json").exists())
        self.owner.assert_not_called()

    def test_consecutive_qualifications_provision_private_owner_state(self):
        self.stub_boundaries()
        self.service["profiles"][B9.BATCH_PROFILE_SHA256] = self.site["registration"]
        configs = {}

        def capture(argv, **kwargs):
            path = Path(argv[argv.index("--config") + 1])
            configs[path] = B9.decode(path.read_bytes())
            return 0

        self.owner.side_effect = capture
        for _ in range(2):
            rc, _, stderr = self.invoke()
            self.assertEqual(rc, 0, stderr)
        self.assertEqual(len(configs), 2)
        self.assertFalse((self.state / "owner.json").exists())
        journals = [Path(config["journal_root"]) for config in configs.values()]
        self.assertEqual(len(set(journals)), 2)
        for path, journal in zip(configs, journals, strict=True):
            self.assertEqual(journal.parent, path.parent)
            self.assertEqual(journal.stat().st_mode & 0o777, 0o700)
        pairs = [config["pair"]["reservation"] for config in configs.values()]
        self.assertNotEqual(pairs[0]["reservation_id"], pairs[1]["reservation_id"])
        self.assertLessEqual(int(pairs[0]["opens_mono_ns"]), int(pairs[1]["opens_mono_ns"]))
        (journals[0] / "reservation-active.json").touch()
        rc, stdout, stderr = self.invoke()
        self.assertEqual((rc, stdout), (1, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual((refusal["reason"], refusal["retry_after"]), ("TOOLS_TRANSACTION_PENDING", 0))
        self.assertEqual(shlex.split(refusal["next_command"])[-3:],
                         ["--run-id", journals[0].parent.name, "--replay-pending"])
        self.assertEqual(len(configs), 2)

    def test_preflight_requires_matching_registration(self):
        self.stub_boundaries()
        pin = B9.BATCH_PROFILE_SHA256
        preflight = self.state / "preflight.json"

        for profiles in ({}, {pin: {"tier": 0}}):
            with self.subTest(profiles=profiles):
                self.service["profiles"] = profiles
                preflight.touch()
                rc, stdout, stderr = self.invoke("--check")
                self.assertEqual((rc, stdout), (1, ""))
                refusal = B9.decode(stderr.encode())
                self.assertEqual(refusal["status"], "B9_PREFLIGHT_REFUSED")
                self.assertIn("registered", refusal["reason"])
                self.assertIsNone(refusal["retry_after"])
                self.assertEqual(shlex.split(refusal["next_command"])[-1], "--check")
                self.assertFalse(preflight.exists())
        self.settlement.assert_not_called()

        self.service["profiles"] = {pin: self.site["registration"]}
        self.assertEqual(self.invoke("--check"), (0, "B9_PREFLIGHT_OK\n", ""))
        self.assertEqual(B9.decode(preflight.read_bytes())["registration"], "verified_offline")
        self.settlement.assert_called_once()
        self.owner.assert_not_called()

    def test_preflight_refuses_invalid_single_reservation(self):
        self.stub_boundaries()
        self.service["profiles"][B9.BATCH_PROFILE_SHA256] = self.site["registration"]

        def validate(descriptor):
            if descriptor["reservation_id"].endswith("-single"):
                raise B9.Refusal("fixture rejected the single reservation")

        self.contract.validate_pair.side_effect = validate
        rc, stdout, stderr = self.invoke("--check")
        self.assertEqual((rc, stdout), (1, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual(refusal["status"], "B9_PREFLIGHT_REFUSED")
        self.assertTrue(refusal["reason"])
        self.assertIsNone(refusal["retry_after"])
        self.assertEqual(shlex.split(refusal["next_command"])[-1], "--check")
        self.settlement.assert_not_called()
        self.owner.assert_not_called()

    def test_describe_refuses_unbound_tools_peer(self):
        self.stub_boundaries()
        self.service["profiles"][B9.BATCH_PROFILE_SHA256] = self.site["registration"]
        with patch.object(B9, "run_identity", side_effect=B9.Refusal(B9.TOOLS_IDENTITY_UNAVAILABLE)):
            rc, stdout, stderr = self.invoke("--describe")
        self.assertEqual((rc, stdout), (1, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual(refusal["status"], "B9_PREFLIGHT_REFUSED")
        self.assertEqual(refusal["reason"], B9.TOOLS_IDENTITY_UNAVAILABLE)
        self.assertIsNone(refusal["retry_after"])
        self.assertEqual(shlex.split(refusal["next_command"])[-1], "--describe")
        self.settlement.assert_not_called()
        self.owner.assert_not_called()

    def test_preserves_supplied_recovery(self):
        action = {"reason": "Wait for a replacement reservation", "retry_after": 20,
                  "next_command": "fixture-diagnose"}
        error = B9.Refusal("FIXTURE_REFUSAL")
        error.action = action
        with patch.object(B9, "run", side_effect=error):
            rc, stdout, stderr = self.invoke("--check")
        self.assertEqual((rc, stdout), (1, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual({key: refusal[key] for key in action}, action)

    def test_delegated_unknown_outcome_emits_replay_action(self):
        config_path = self.state / "owner.json"
        self.records[config_path] = self.site["owner"]
        B9.write_record(config_path, self.site["owner"])
        with (patch.object(B9, "read_record", side_effect=self.records.__getitem__),
              patch.object(os, "getgroups", return_value=[]),
              patch.object(B9, "Contract"),
              patch.object(B9, "provisioned_witness", return_value=(("main", "kid"), Mock())),
              patch("fc_boot_owner.run_config", side_effect=B9.OutcomeUnknown("fixture-transaction"))):
            rc, stdout, stderr = self.invoke("--replay-pending")
        self.assertEqual((rc, stdout), (4, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual((refusal["status"], refusal["code"], refusal["transaction_id"]),
                         ("B9_REFUSED", "OUTCOME_UNKNOWN", "fixture-transaction"))
        self.assertTrue(refusal["reason"])
        self.assertIsNone(refusal["retry_after"])
        self.assertEqual(shlex.split(refusal["next_command"])[-1], "--replay-pending")

    def test_unexpected_exception_omits_raw_diagnostic(self):
        with patch.object(B9, "run", side_effect=ValueError("fixture-private-input")):
            rc, stdout, stderr = self.invoke("--check")
        self.assertEqual((rc, stdout), (1, ""))
        refusal = B9.decode(stderr.encode())
        self.assertEqual(refusal["status"], "B9_PREFLIGHT_REFUSED")
        self.assertTrue(refusal["reason"])
        self.assertNotIn("fixture-private-input", stderr)

    def test_historical_receipt_pin_binds_signature(self):
        key = Ed25519PrivateKey.generate()
        kid = B9.hash_bytes(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
        _, sign = B9.signing_key(B9.OWNER, kid, key)
        key_path = self.state / "main.pem"
        key_path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
        key_path.chmod(0o600)
        binding = dict.fromkeys(B9.WITNESS_BINDING, "fixture")
        witness = sign({**binding, "witness_id": "fixture-witness"})
        release = {**binding, "receipt_id": "fixture-release", "disposition": "released",
                   "proof_ref": {"id": witness["witness_id"], "sha256": B9.digest(witness)}}
        _, sign_release = B9.signing_key("tools-fixture", "kid", Ed25519PrivateKey.generate())
        receipt = sign_release(release)
        B9.write_record(self.state / "witness.json", witness)
        B9.write_record(self.state / "release.json", receipt)
        site = {"owner": {"main_signer": {"key_path": str(key_path), "iss": B9.OWNER, "kid": kid}},
                "r7_accepted_attempt": str(self.state), "r7_release_id": release["receipt_id"]}
        contract = Mock()
        contract.validate.side_effect = lambda _, record: record

        with patch.object(B9, "R7_RELEASE_SHA256", B9.digest(receipt), create=True):
            B9.provisioned_witness(site, contract)
            historical = self.state / "r7.pub"
            historical.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
            rotated = Ed25519PrivateKey.generate()
            rotated_id = B9.hash_bytes(rotated.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
            key_path.write_bytes(rotated.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
            site["r7_main_signer"] = {**site["owner"]["main_signer"], "key_path": str(historical)}
            site["owner"]["main_signer"]["kid"] = rotated_id
            active_key, active_sign = B9.provisioned_witness(site, contract)
            self.assertEqual(active_key[:2], (B9.OWNER, rotated_id))
            B9.verify_signature(active_sign({"fixture": "current"}), *active_key)
            _, sign_other = B9.signing_key("tools-fixture", "kid", Ed25519PrivateKey.generate())
            B9.write_record(self.state / "release.json", sign_other(release), replace=True)
            with self.assertRaisesRegex(ValueError, "R7 release digest"):
                B9.provisioned_witness(site, contract)
