from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import w5_local_gate as gate


BASE = "a" * 40
A = "b" * 40
B = "c" * 40
TREE = "d" * 40
OWNER = "e" * 64
ARCHIVE = "f" * 64
CORE = "0" * 64


def owner_index():
    return {
        "scope": gate.SCOPE, "base": BASE, "gitleaks_sha256": CORE,
        "legs": {label: {"head": head, "range": f"{BASE}..{head}", "rea_tree": TREE,
                         "archive_sha256": ARCHIVE, "core_sha256": CORE}
                 for label, head in (("w5a", A), ("w5b", B))},
    }


class LocalGateTests(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sandbox = SimpleNamespace(scratch=self.scratch)

    def stop(self, status, reason, operation, *args):
        with self.assertRaises(gate.GateStop) as raised:
            operation(*args)
        self.assertEqual((raised.exception.status, raised.exception.reason), (status, reason))

    def mock_history(self, head=A, parent=BASE):
        self.enterContext(patch.object(gate, "parents", return_value=[parent]))
        self.enterContext(patch.object(gate, "has_ancestor", return_value=True))
        self.enterContext(patch.object(gate, "tree", return_value=TREE))
        return self.enterContext(patch.object(gate, "git", side_effect=lambda repo, cmd, *args: {
            ("rev-parse", "HEAD"): head,
            ("rev-parse", "--is-shallow-repository"): "false",
            ("status", "--porcelain", "--untracked-files=normal"): "",
        }[(cmd, *args)]))

    def fixture_commit(self, repo, parent=None):
        gate.git(repo, "add", "-A")
        tree = gate.git(repo, "write-tree")
        ancestry = ("-p", parent) if parent else ()
        head = gate.git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
                        "commit-tree", tree, *ancestry, "-m", "Fixture")
        gate.git(repo, "update-ref", "HEAD", head)
        return head

    def replay_history(self, args):
        # Use the shared object store as the history source when the suite's
        # temp parent is inside this worktree. The replay still checks that
        # its scratch files are outside each selected candidate checkout.
        git_dir = gate.git(gate.ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir")
        with patch.object(gate, "ROOT", Path(git_dir)):
            return gate.replay(args)

    def test_pins_w67_readback_and_real_rc2_barrier(self):
        result = self.replay_history(gate.parse_args([]))
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["w67"]["status"], "REOPENED")
        self.assertEqual(set(result["w67"]["files"].values()), set(gate.W67_PINS.values()))
        self.assertEqual(result["w67"]["main_owner"], "MAIN")
        self.assertEqual(result["w67"]["hosted_wire_frame"], "AUSENTE")
        self.assertEqual(result["pins"]["w5a"]["head"], gate.W5A)
        self.assertEqual(result["pins"]["w5b"]["head"], gate.W5B)
        self.assertEqual(result["pins"]["w5b"]["parents"], [gate.W5A])
        self.assertFalse(result["pins"]["w5a"]["main_fix_is_ancestor"])
        self.assertFalse(result["pins"]["w5b"]["main_fix_is_ancestor"])
        rc2 = result["rc2"]
        self.assertEqual(rc2["scope"], "rc2_comparison")
        self.assertEqual(rc2["head"], gate.RC2)
        self.assertEqual(rc2["main_fix"], gate.MAIN_FIX)
        self.assertTrue(rc2["main_fix_is_ancestor"])
        self.assertEqual(rc2["barrier"]["test"], gate.RECEIVE_TEST)
        self.assertEqual(rc2["barrier"]["status"], "PASS")
        self.assertEqual(rc2["barrier"]["tests"], 3)
        self.assertEqual(rc2["barrier"]["skipped"], 0)
        self.assertEqual(rc2["barrier"]["controls"], [
            "test_keepalive_cannot_complete_barrier", "test_foreign_proposal_cannot_complete_barrier",
        ])
        self.assertEqual(rc2["entry_parity"], {"status": "HOLD", "reason": "RC2_CORE_BINARY_ABSENT",
                                                "missing_pin": "RC2_CORE_BINARY"})
        self.assertEqual(result["candidate"], {"status": "HOLD", "reason": "ASSEMBLY_ABSENT",
                                               "missing_pin": "w5a", "scope": gate.SCOPE,
                                               "legs": dict.fromkeys(gate.LEG_NAMES, {"status": "UNSTARTED"})})
        self.assertEqual(result["hosted_ci"], "AUSENTE")

    def test_replay_with_read_only_here_leaves_candidate_clean(self):
        repo = self.scratch / "candidate"
        here = repo / gate.REA / "tests"
        here.mkdir(parents=True)
        (here / "seed").touch()
        gate.git(repo, "init", "--quiet", "--template=")
        self.fixture_commit(repo)
        original = here.stat().st_mode
        here.chmod(0o555)
        self.addCleanup(here.chmod, original)

        def qualify(sandbox, args):
            self.assertFalse(sandbox.scratch.is_relative_to(repo))
            self.assertEqual(gate.git(repo, "status", "--porcelain"), "")
            return {"status": "PASS"}

        args = gate.parse_args(["--w5a", str(repo), "--w5b", str(repo)])
        with patch.object(gate, "HERE", here), patch.object(gate, "qualify", side_effect=qualify):
            result = self.replay_history(args)
        self.assertEqual(result["rc2"]["barrier"]["status"], "PASS")
        self.assertEqual(result["candidate"]["status"], "PASS")
        self.assertEqual(gate.git(repo, "status", "--porcelain"), "")
        with patch.object(gate.tempfile, "gettempdir", return_value=str(here)):
            result = self.replay_history(args)
        self.assertEqual((result["status"], result["reason"]), ("HOLD", "SCRATCH_INSIDE_CHECKOUT"))

    def test_w67_edited_excerpt_fails_pin(self):
        for name in gate.W67_PINS:
            shutil.copyfile(gate.W67 / name, self.scratch / name)
        (self.scratch / "CI_FAILURE.txt").write_text("substituted")
        self.stop("FAIL", "W67_EVIDENCE_CHANGED", gate.reopen_w67, self.scratch)

    def test_live_refusal_precedes_every_read(self):
        with patch.object(gate, "reopen_w67") as read:
            result = gate.replay(gate.parse_args(["--mode", "live"]))
        read.assert_not_called()
        self.assertEqual((result["status"], result["reason"]), ("HOLD", "LIVE_EXECUTION_PARKED"))
        self.assertEqual(result["full_w5_pass"], "AUSENTE")

    def test_rc2_refuses_recomposed_head_before_executing(self):
        with patch.object(gate, "archive") as archive:
            self.stop("FAIL", "RC2_HEAD_MISMATCH", gate.historical_replay, self.sandbox, gate.ROOT, A)
        archive.assert_not_called()

    def test_missing_assembly_leg(self):
        args = gate.parse_args(["--w5b", str(self.scratch)])
        self.stop("HOLD", "ASSEMBLY_MISSING_LEG", gate.qualify, self.sandbox, args)

    def test_missing_owner_index_for_both_legs(self):
        args = gate.parse_args(["--w5a", str(self.scratch), "--w5b", str(self.scratch)])
        self.stop("HOLD", "OWNER_INDEX_ABSENT", gate.qualify, self.sandbox, args)

    def test_owner_index_requires_both_legs_and_exact_digest(self):
        index = owner_index()
        disk = self.scratch / "owner.json"
        disk.write_text(json.dumps(index))
        self.assertEqual(gate.load_owner_index(disk, gate.sha256(disk)), index)
        self.stop("FAIL", "OWNER_INDEX_CHANGED", gate.load_owner_index, disk, OWNER)
        del index["legs"]["w5b"]
        disk.write_text(json.dumps(index))
        loaded = gate.load_owner_index(disk, gate.sha256(disk))
        self.stop("HOLD", "OWNER_INDEX_MISSING_LEG", gate.candidate_topology, self.scratch,
                  "w5b", loaded, gate.sha256(disk))

    def test_stale_range_refuses_before_candidate_commands(self):
        self.mock_history()
        index = owner_index()
        index["legs"]["w5a"]["range"] = f"{gate.DRAFT_BASE}..{A}"
        self.stop("FAIL", "STALE_LAWS_RANGE", gate.candidate_topology, self.scratch, "w5a", index, OWNER)

    def test_wrong_w5b_parent_refuses(self):
        self.mock_history(head=B, parent=BASE)
        self.stop("FAIL", "W5B_PARENT_MISMATCH", gate.candidate_topology, self.scratch,
                  "w5b", owner_index(), OWNER)

    def test_candidate_requires_subtree_identity(self):
        self.mock_history()
        index = owner_index()
        index["legs"]["w5a"]["rea_tree"] = "1" * 40
        self.stop("FAIL", "REA_SUBTREE_MISMATCH", gate.candidate_topology, self.scratch,
                  "w5a", index, OWNER)

    def test_candidate_binding_contains_exact_base_parent_tree_archive_and_range(self):
        self.mock_history()
        index = {**owner_index(), "retention_archive_sha256": ARCHIVE}
        binding = gate.candidate_topology(self.scratch, "w5a", index, OWNER)
        self.assertEqual(binding, {
            "scope": gate.SCOPE, "leg": "w5a", "owner_index_sha256": OWNER,
            "draft_head": gate.W5A,
            "base": BASE, "head": A, "parents": [BASE], "range": f"{BASE}..{A}",
            "rea_tree": TREE, "archive_sha256": ARCHIVE, "core_sha256": CORE,
            "gitleaks_sha256": CORE, "retention_archive_sha256": ARCHIVE,
            "main_fix": gate.MAIN_FIX, "main_fix_is_ancestor": True,
        })

    def test_candidate_reopens_git_archive_before_running_any_check(self):
        pin = self.scratch / "owner.json"
        pin.write_text(json.dumps(owner_index()))
        args = gate.parse_args(["--w5a", str(self.scratch), "--w5b", str(self.scratch),
                                "--owner-index", str(pin), "--owner-index-sha256", gate.sha256(pin),
                                "--retention-archive", str(self.scratch)])
        with patch.object(gate, "candidate_topology", return_value={
            "head": A, "archive_sha256": ARCHIVE, "core_sha256": CORE,
        }), patch.object(gate, "stage_executable"), patch.object(gate, "stage_retention"), \
                patch.object(gate, "archive", return_value=OWNER), \
                patch.object(gate, "candidate_checks") as checks:
            result = gate.qualify(self.sandbox, args)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["legs"]["w5a"]["reason"], "CANDIDATE_ARCHIVE_MISMATCH")
        checks.assert_not_called()

    def test_missing_candidate_core_and_modified_pin_refuse(self):
        binary = self.scratch / "binary"
        output = self.scratch / "copy"
        self.stop("HOLD", "W5A_CORE_BINARY_ABSENT", gate.stage_executable, binary, CORE, output,
                  "W5A_CORE_BINARY")
        binary.write_bytes(b"fixture bytes")
        binary.chmod(0o500)
        self.stop("HOLD", "W5A_CORE_BINARY_PIN_ABSENT", gate.stage_executable, binary, None, output,
                  "W5A_CORE_BINARY")
        self.stop("FAIL", "W5A_CORE_BINARY_DIGEST_MISMATCH", gate.stage_executable, binary, CORE, output,
                  "W5A_CORE_BINARY")
        self.assertEqual(gate.stage_executable(binary, gate.sha256(binary), output, "W5A_CORE_BINARY"), output)
        self.assertEqual(output.read_bytes(), binary.read_bytes())

    def receipts(self):
        index = {**owner_index(), "retention_archive_sha256": ARCHIVE}
        bindings = {label: gate.owner_binding(label, index, OWNER) for label in gate.LEG_NAMES}
        receipts = {label: {"binding": dict(binding),
                            "checks": {name: {"status": "PASS", "returncode": 0}
                                       for name in gate.REQUIRED_CHECKS}}
                    for label, binding in bindings.items()}
        for label, binding in bindings.items():
            for name in gate.RETAINED_COMMANDS:
                receipts[label]["checks"][name] = self.command_result(binding, name)
            receipts[label]["checks"]["entry_parity"] = gate.retain_parity_result(binding, {
                "argv": list(gate.PARITY_ARGV), "test": gate.PARITY_TEST, "core_sha256": binding["core_sha256"],
                "tests": 1, "skipped": 0, "test_outcome": "ok", "returncode": 0, "output_sha256": CORE,
            })
        receipts["w5b"]["checks"][gate.QUALIFICATION_CHECK] = {
            "status": "PASS", "returncode": 0, "scope": gate.SCOPE,
            "binding": gate.qualification_binding(bindings["w5b"], receipts["w5a"], OWNER),
        }
        return bindings, receipts

    def command_result(self, binding, name, rc=0):
        return gate.retain_command_result(binding, name, {
            "status": "FAIL" if rc else "PASS", "returncode": rc,
            "argv": list(gate.command_argv(name, binding)), "output_sha256": CORE,
        })

    def test_complete_checks_required_for_both_legs(self):
        bindings, receipts = self.receipts()
        self.assertEqual(gate.receipt_set(bindings, receipts)["status"], "PASS")
        receipts["w5b"]["checks"]["contracts"] = self.command_result(bindings["w5b"], "contracts", 2)
        self.assertEqual(gate.receipt_set(bindings, receipts)["status"], "FAIL")
        for name in ("contracts", "rea_component", "rea_contracts", gate.QUALIFICATION_CHECK):
            with self.subTest(name=name):
                check = receipts["w5b"]["checks"].pop(name)
                self.stop("HOLD", "CANDIDATE_RECEIPT_MISSING_CHECK", gate.receipt_set, bindings, receipts)
                receipts["w5b"]["checks"][name] = check
        del receipts["w5b"]
        self.stop("HOLD", "ASSEMBLY_MISSING_LEG", gate.receipt_set, bindings, receipts)

    def test_transplanted_w5a_receipt_refuses_other_head_and_archive(self):
        bindings, receipts = self.receipts()
        for field, value in (("head", B), ("archive_sha256", CORE), ("owner_index_sha256", CORE),
                             ("scope", "rc2_comparison"), ("gitleaks_sha256", OWNER),
                             ("retention_archive_sha256", OWNER)):
            with self.subTest(field=field):
                other_assembly = {**bindings, "w5a": {**bindings["w5a"], field: value}}
                self.stop("FAIL", "CANDIDATE_RECEIPT_BINDING_MISMATCH",
                          gate.receipt_set, other_assembly, receipts)

    def fixture_train(self, *, wrong_parent=False, output="fresh"):
        source = self.scratch / "source"
        source.mkdir()
        gate.git(source, "init", "--quiet", "--template=")
        component = source / gate.REA
        lock = source / ".github/workflows/vendored_assembly.py"
        direct = source / gate.VP_DIRECT / "fixture"
        for path in (lock, direct, component / "fixture"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n")
        (source / "deps.lock").touch()
        base = self.fixture_commit(source)
        (component / "fixture").write_text("w5a\n")
        w5a = self.fixture_commit(source, base)
        parent = base if wrong_parent else w5a
        profile = component / "contracts/evidence/rea.slot_evidence_profile_v1.schema.json"
        profile.parent.mkdir(parents=True)
        profile.write_text("{}\n")
        module = component / "slot_host/qualify/__main__.py"
        module.parent.mkdir(parents=True)
        config = {"profile": {"id": "rea.slot_evidence_profile/v1", "sha256": gate.sha256(profile)},
                  "tools_revision": "fixture", "successor_route": {"provider": "fixture"},
                  "witness_module": "fixture"}
        (module.parents[1] / "retention.local-open.v1.json").write_text(json.dumps(config))
        module.write_text('''\
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(os.environ["REA_RETENTION_SRC"])
assert sys.argv[1] == "--out" and len(sys.argv) == 3
assert subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"],
                               env={"PATH": os.defpath}).decode().strip() == (root / "head").read_text()
scope = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
assert (scope / "memory.max").read_text().strip() == str(8 << 30)
mode = (root / "mode").read_text()
target = Path(sys.argv[2])
assert not target.exists()
assert not (Path("/tmp") / target.name).exists()
if mode == "stale":
    shutil.copy2(root / "receipt.json", target)
elif mode != "missing":
    shutil.copyfile(root / "receipt.json", target)
''')
        w5b = self.fixture_commit(source, parent)
        w5a_repo = self.scratch / "input-a"
        shutil.copytree(source, w5a_repo)
        gate.git(w5a_repo, "reset", "--hard", w5a)

        retention = self.scratch / "tools-fixture"
        server = retention / "retention_service/server/test_e2e.py"
        server.parent.mkdir(parents=True)
        server.touch()
        frozen = retention / "retention_service/contracts/frozen"
        frozen.mkdir(parents=True)
        names = ("attempt_evidence_record.v0.2.schema.json", gate.FROZEN_RECORD, gate.FROZEN_INDEX)
        for name in names:
            (frozen / name).write_text(name)
        (frozen / "FROZEN_SHA256SUMS").write_text("".join(
            f"{gate.sha256(frozen / name)}  {name}\n" for name in names))
        revisions, pins = gate.qualification_inputs(gate.Checkout(source, None), retention)
        revisions["rea"] = w5a if output == "copied_w5a" else w5b
        refs = [f"rcp_{number:032x}" for number in range(4)]
        controls = {name: {"verdict": "pass", "evidence": {"fixture": True}}
                    for name in gate.QUALIFICATION_CONTROLS}
        controls["recovery"]["evidence"]["inspector_receipts"] = refs
        payload = {"schema": "rea.retention.qualification/v1", "scope": gate.QUALIFICATION_SCOPE,
                   "revisions": revisions, "pins": pins, "controls": controls,
                   "live_receipts": [{"receipt_ref": ref} for ref in refs],
                   "unresolved_claim": {"state": "unknown", "launch_claimed": True}}
        target = retention / "receipt.json"
        target.write_bytes((json.dumps(payload, sort_keys=True) + "\n\n").encode())
        if output == "stale":
            os.utime(target, (1, 1))
        (retention / "head").write_text(w5b)
        (retention / "mode").write_text(output)
        executable = self.scratch / "executable"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o500)
        digest = gate.sha256(executable)
        legs = {label: {"head": head, "range": f"{base}..{head}",
                        "rea_tree": gate.tree(source, head, gate.REA), "core_sha256": digest,
                        "archive_sha256": gate.archive(source, head, self.scratch / f"{label}-pin.tar")}
                for label, head in (("w5a", w5a), ("w5b", w5b))}
        return SimpleNamespace(
            index={"scope": gate.SCOPE, "base": base, "gitleaks_sha256": digest, "legs": legs,
                   "retention_archive_sha256": gate.retention_tree_sha256(retention)},
            args=SimpleNamespace(w5a=w5a_repo, w5b=source, w5a_core=executable, w5b_core=executable,
                                 gitleaks=executable, retention_archive=retention,
                                 owner_index=self.scratch / "fixture-index.json"),
            receipt_sha256=gate.sha256(target), events=[],
        )

    def run_train(self, train, *, w5a_status="PASS", w5b_status="PASS"):
        train.args.owner_index.write_text(json.dumps(train.index))
        train.args.owner_index_sha256 = gate.sha256(train.args.owner_index)
        root = self.scratch / "train-scratch"
        root.mkdir()
        sandbox = gate.Sandbox(root)
        (sandbox.tmp / gate.QUALIFICATION_RECEIPT).write_text("stale output from an earlier check")
        real_run = sandbox.run

        def run(argv, *, checkout, **kwargs):
            label = checkout.repo.name
            train.events.append((label, argv))
            if argv[2:4] == ("-m", "slot_host.qualify"):
                return real_run(argv, checkout=checkout, **kwargs)
            disposition = {"w5a": w5a_status, "w5b": w5b_status}[label]
            status = "PASS"
            if disposition == "FAIL" and argv[2] == "tools/check_contracts.py":
                status = "FAIL"
            if disposition == "HOLD" and argv[2] == ".github/workflows/vendored_assembly.py":
                status = "HOLD"
            return {"status": status, "returncode": 5 if status == "FAIL" else 0, "argv": list(argv),
                    "tests": 1, "skipped": 0, "test_outcome": "ok", "output_sha256": CORE}

        with patch.object(gate, "has_ancestor", return_value=True), \
                patch.object(gate, "privacy_scan", return_value=(Counter(), {"status": "COMPLETE"})), \
                patch.object(sandbox, "run", side_effect=run):
            result = gate.qualify(sandbox, train.args)
        train.scratch = root
        return result

    def test_fixture_train_qualifies_w5b_after_its_own_checks_and_binds_readback(self):
        train = self.fixture_train()
        result = self.run_train(train)
        legs = result["legs"]
        check = legs["w5b"]["checks"][gate.QUALIFICATION_CHECK]
        self.assertEqual((result["status"], result["scope"], check["scope"]), ("PASS", gate.SCOPE, gate.SCOPE),
                         (train.scratch / "gate.log").read_text())
        self.assertEqual([label for label, _ in train.events], sorted(label for label, _ in train.events))
        for label in gate.LEG_NAMES:
            self.assertIn((label, ("python3", "-B", "tools/check_laws.py", "--range",
                                  train.index["legs"][label]["range"])), train.events)
            self.assertIn((label, ("python3", "-B", "tools/check_contracts.py")), train.events)
        self.assertEqual(train.events[-1], ("w5b", ("python3", "-B", "-m", "slot_host.qualify", "--out",
                                                   "/qualification/QUALIFICATION_RECEIPT.json")))
        parent_bytes = (json.dumps(legs["w5a"], sort_keys=True) + "\n").encode()
        self.assertEqual(check["binding"], {
            **legs["w5b"]["binding"], "accepted_w5a_head": train.index["legs"]["w5a"]["head"],
            "accepted_w5a_receipt_sha256": hashlib.sha256(parent_bytes).hexdigest(),
            "qualification_receipt_sha256": train.receipt_sha256,
        })

    def assert_w5a_stopped_train(self, status):
        train = self.fixture_train(wrong_parent=True)
        result = self.run_train(train, w5a_status=status)
        self.assertEqual(result["status"], status)
        check = "contracts" if status == "FAIL" else "assembly"
        self.assertEqual(result["legs"]["w5a"]["checks"][check]["status"], status)
        self.assertEqual(result["legs"]["w5b"], {"status": "UNSTARTED"})
        self.assertTrue(train.events)
        self.assertTrue(all(label == "w5a" for label, _ in train.events))
        self.assertFalse((train.scratch / "w5b.tar").exists())
        self.assertFalse((train.scratch / "w5b-core").exists())

    def test_red_w5a_starts_no_w5b_check(self):
        self.assert_w5a_stopped_train("FAIL")

    def test_held_w5a_starts_no_w5b_check(self):
        self.assert_w5a_stopped_train("HOLD")

    def test_wrong_w5b_parent_preserves_w5a_and_starts_no_w5b_check(self):
        train = self.fixture_train(wrong_parent=True)
        result = self.run_train(train)
        self.assertEqual((result["status"], result["legs"]["w5b"]["reason"]), ("FAIL", "W5B_PARENT_MISMATCH"))
        self.assertEqual(result["legs"]["w5a"]["status"], "PASS")
        self.assertTrue(all(label == "w5a" for label, _ in train.events))

    def test_changed_w5b_archive_preserves_w5a_and_starts_no_w5b_check(self):
        train = self.fixture_train()
        train.index["legs"]["w5b"]["archive_sha256"] = ARCHIVE
        result = self.run_train(train)
        self.assertEqual((result["status"], result["legs"]["w5b"]["reason"]), ("FAIL", "CANDIDATE_ARCHIVE_MISMATCH"))
        self.assertEqual(result["legs"]["w5a"]["status"], "PASS")
        self.assertTrue(all(label == "w5a" for label, _ in train.events))

    def test_failed_w5b_checks_do_not_start_qualification(self):
        train = self.fixture_train()
        result = self.run_train(train, w5b_status="FAIL")
        self.assertEqual(result["status"], "FAIL")
        w5b = result["legs"]["w5b"]["checks"]
        self.assertEqual(w5b["contracts"]["status"], "FAIL")
        self.assertNotIn(gate.QUALIFICATION_CHECK, w5b)
        self.assertTrue(all(argv[2:4] != ("-m", "slot_host.qualify") for _, argv in train.events))

    def assert_qualification_refused(self, output, reason):
        train = self.fixture_train(output=output)
        result = self.run_train(train)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["legs"]["w5a"]["status"], "PASS")
        check = result["legs"]["w5b"]["checks"][gate.QUALIFICATION_CHECK]
        self.assertEqual((check["status"], check["returncode"], check["reason"]),
                         ("FAIL", 0, reason), (train.scratch / "gate.log").read_text())
        self.assertNotIn("binding", check)

    def test_rejects_w5a_receipt_copied_into_w5b_output(self):
        self.assert_qualification_refused("copied_w5a", "QUALIFICATION_COMPONENT_PIN_MISMATCH")

    def test_rejects_exit_zero_without_qualification_output(self):
        self.assert_qualification_refused("missing", "QUALIFICATION_OUTPUT_ABSENT")

    def test_rejects_exit_zero_with_stale_output(self):
        self.assert_qualification_refused("stale", "QUALIFICATION_OUTPUT_STALE")

    def test_missing_w5b_assembly_holds_after_accepted_w5a(self):
        train = self.fixture_train()
        train.args.w5b = None
        result = self.run_train(train)
        self.assertEqual(result["legs"]["w5a"]["status"], "PASS")
        self.assertEqual(result["legs"]["w5b"], {"status": "HOLD", "reason": "ASSEMBLY_MISSING_LEG",
                                                  "missing_pin": "w5b"})

    def test_missing_w5b_binary_holds_with_pin(self):
        train = self.fixture_train()
        train.args.w5b_core = None
        result = self.run_train(train)
        self.assertEqual(result["legs"]["w5a"]["status"], "PASS")
        w5b = result["legs"]["w5b"]
        self.assertEqual((result["status"], w5b["reason"], w5b["missing_pin"]),
                         ("HOLD", "W5B_CORE_BINARY_ABSENT", "W5B_CORE_BINARY"))
        self.assertTrue(all(label == "w5a" for label, _ in train.events))

    def test_missing_tools_export_holds_with_pin(self):
        train = self.fixture_train()
        train.args.retention_archive = None
        with self.assertRaises(gate.GateStop) as caught:
            self.run_train(train)
        self.assertEqual(caught.exception.report(), {"status": "HOLD", "reason": "RETENTION_FIXTURE_ABSENT",
                                                     "missing_pin": "retention_archive"})
        self.assertEqual(train.events, [])

    def test_actual_returncode_and_zero_test_count_in_offline_sandbox(self):
        sb = gate.Sandbox(self.scratch)
        proc = sb.run(("python3", "-B", "-c", "import socket; "
                       "assert [name for _, name in socket.if_nameindex()] == ['lo']; "
                       "raise SystemExit(7)"))
        self.assertEqual((proc["status"], proc["returncode"]), ("FAIL", 7))
        self.assertEqual(proc["output_sha256"], hashlib.sha256(b"").hexdigest())
        empty = sb.run(("python3", "-B", "-c", "import unittest; "
                        "unittest.TextTestRunner().run(unittest.TestSuite())"), tests=True)
        self.assertEqual((empty["status"], empty["reason"]), ("FAIL", "NO_TESTS_EXECUTED"))

    def test_retention_skip_cannot_pass_with_or_without_fixture(self):
        sb = gate.Sandbox(self.scratch)
        program = r"""
import os
from pathlib import Path
import unittest

class Cases(unittest.TestCase):
    def test_retention(self):
        source = os.environ.get('REA_RETENTION_SRC')
        if source:
            self.assertTrue((Path(source) / 'witness').is_file())
            self.skipTest('owner-pending: T01')
        self.skipTest('owner-pending: T01 (REA_RETENTION_SRC is unset)')

    def test_other(self):
        pass

unittest.main(verbosity=2)
"""
        fixture = self.scratch / "retention-input"
        fixture.mkdir()
        (fixture / "witness").touch()
        for retention, reason in ((None, "RETENTION_FIXTURE_ABSENT"), (fixture, "RETENTION_TESTS_SKIPPED")):
            with self.subTest(retention=retention):
                result = sb.run(("python3", "-B", "-c", program), retention=retention, tests=True)
                self.assertEqual((result["status"], result["reason"], result["returncode"], result["skipped"]),
                                 ("HOLD", reason, 0, 1))

    def test_owner_pinned_retention_cannot_be_omitted(self):
        pin = self.scratch / "owner.json"
        pin.write_text(json.dumps({**owner_index(), "retention_archive_sha256": ARCHIVE}))
        args = gate.parse_args(["--w5a", str(self.scratch), "--w5b", str(self.scratch),
                                "--owner-index", str(pin), "--owner-index-sha256", gate.sha256(pin)])
        with patch.object(gate, "candidate_topology") as topology:
            self.stop("HOLD", "RETENTION_FIXTURE_ABSENT", gate.qualify, self.sandbox, args)
        topology.assert_not_called()

    def test_pinned_retention_directory_and_tar_are_staged(self):
        source = self.scratch / "source"
        witness = source / "retention_service/server/test_e2e.py"
        witness.parent.mkdir(parents=True)
        witness.write_text("# pinned fixture\n")
        link = source / "local-link"
        link.symlink_to("retention_service/server/test_e2e.py")

        def stage_input(label):
            scratch = self.scratch / label
            scratch.mkdir()
            return scratch

        digest = gate.retention_tree_sha256(source)
        staged = gate.stage_retention(source, digest, stage_input("directory"))
        self.assertTrue((staged / "local-link").is_symlink())
        self.assertEqual((staged / "local-link").read_bytes(), witness.read_bytes())
        witness.touch()
        self.assertEqual(gate.retention_tree_sha256(source), digest)
        witness.write_text("# different fixture\n")
        self.stop("FAIL", "RETENTION_FIXTURE_DIGEST_MISMATCH", gate.stage_retention,
                  source, digest, stage_input("changed"))

        bundle = self.scratch / "source.tar"
        with tarfile.open(bundle, "w") as archive:
            archive.add(source / "retention_service", arcname="retention_service")
        staged = gate.stage_retention(bundle, gate.sha256(bundle), stage_input("archive"))
        self.assertEqual((staged / witness.relative_to(source)).read_bytes(), witness.read_bytes())

        link.unlink()
        link.symlink_to("../outside")
        self.stop("FAIL", "RETENTION_FIXTURE_INVALID_ENTRY", gate.stage_retention,
                  source, digest, stage_input("escaping"))

    def test_real_rea_discovery_in_read_only_sandbox(self):
        sb = gate.Sandbox(self.scratch)
        tar = self.scratch / "w5a.tar"
        gate.archive(gate.ROOT, gate.W5A, tar, gate.REA, gate.VP_DIRECT)
        repo = self.scratch / "w5a"
        gate.extract(tar, repo)
        checkout = gate.Checkout(repo, None)
        discovered = (
            ("rea_expose", "test_*.py"),
            ("rea_runtime", "test_binding_policy.py"),
            ("rea_runtime", "test_policy_activation.py"),
            ("rea_runtime", "test_retfix_regressions.py"),
            ("rea_component", "test_*.py"),
            ("rea_contracts", "test_*.py"),
        )
        for name, pattern in discovered:
            with self.subTest(name=name):
                suite = gate.REA_SUITES[name]
                argv = tuple(pattern if arg == "test_*.py" else arg for arg in gate.rea_suite_command(suite))
                result = sb.run(argv, checkout=checkout, cwd="/repo/" + gate.REA,
                                pythonpath="/repo/" + gate.REA, tests=True, pid_witness=name == "rea_expose")
                self.assertEqual(result["status"], "PASS", (sb.scratch / "gate.log").read_text()[-6000:])
                self.assertGreater(result["tests"], 0)

    def test_candidate_check_commands_use_bound_range_and_actual_gate_results(self):
        binding = gate.owner_binding("w5a", owner_index(), OWNER)
        checkout = gate.Checkout(self.scratch, self.scratch)
        def command(argv, **kwargs):
            rc = 19 if argv[2:3] == ("tools/check_contracts.py",) else 0
            return {"status": "FAIL" if rc else "PASS", "returncode": rc,
                    "argv": list(argv), "tests": 1, "skipped": 0, "test_outcome": "ok", "output_sha256": CORE}

        scan = (Counter({("one",): 1}), {"returncode": 1, "output_sha256": CORE})
        baseline = (Counter(), {"returncode": 0, "output_sha256": OWNER})
        with patch.object(gate, "privacy_scan", return_value=scan), \
                patch.object(gate, "tree", side_effect=(BASE, A)):
            checks = gate.candidate_checks(SimpleNamespace(run=command, scratch=self.scratch), checkout, binding,
                                           "core", "gitleaks", baseline)
        self.assertEqual(set(checks), gate.REQUIRED_CHECKS)
        self.assertEqual(checks["laws_range"]["argv"], ["python3", "-B", "tools/check_laws.py",
                                                       "--range", f"{BASE}..{A}"])
        self.assertEqual(checks["contracts"]["returncode"], 19)
        self.assertEqual(tuple(checks["rea_component"]["argv"]),
                         ("python3", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"))
        self.assertEqual(tuple(checks["rea_contracts"]["argv"]),
                         ("python3", "-B", "-m", "unittest", "discover", "-s", "contracts/tests",
                          "-t", ".", "-p", "test_*.py", "-v"))
        self.assertEqual((checks["assembly"]["status"], checks["assembly"]["reason"]),
                         ("HOLD", "ASSEMBLY_INPUT_ABSENT"))
        self.assertEqual(checks["privacy_delta"]["status"], "FAIL")
        self.assertEqual(checks["privacy_delta"]["new_findings"], 1)
        self.assertEqual(checks["vp_direct_identity"]["status"], "FAIL")

        with patch.object(gate, "privacy_scan", return_value=scan), \
                patch.object(gate, "tree", return_value=TREE):
            checks = gate.candidate_checks(SimpleNamespace(run=command, scratch=self.scratch), checkout, binding,
                                           "core", "gitleaks", scan)
        self.assertEqual((checks["privacy_delta"]["status"], checks["privacy_delta"]["new_findings"]),
                         ("PASS", 0))
        self.assertEqual(checks["vp_direct_identity"],
                         {"status": "PASS", "base_tree": TREE, "head_tree": TREE})

    def test_privacy_scan_reopens_history_summary_and_finding(self):
        sb = gate.Sandbox(self.scratch)
        repo = self.scratch / "repo"
        (repo / "tools").mkdir(parents=True)
        (repo / "fixture.md").write_text("existing fixture finding\n")
        scanner = repo / "tools/check_public.sh"
        scanner.write_text("printf 'PATH\\tfixture.md:1\\tfixture\\n'\n"
                           "echo 'check_public: 1 finding(s) PATH=1; private roots 0, history on' >&2\n"
                           "exit 1\n")
        checkout = gate.Checkout(repo, None)
        findings, result = gate.privacy_scan(sb, checkout, "fixture")
        self.assertEqual(result["returncode"], 1)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(findings, Counter({("PATH", "fixture.md", "existing fixture finding", "fixture"): 1}))
        scanner.write_text("exit 0\n")
        self.stop("FAIL", "PRIVACY_SCAN_INCOMPLETE", gate.privacy_scan, sb, checkout, "fixture")

    def test_privacy_delta_ignores_existing_blob_and_flags_worktree_and_history_leaks(self):
        sb = gate.Sandbox(self.scratch)
        repo = self.scratch / "repo"
        (repo / "tools").mkdir(parents=True)
        gate.git(repo, "init", "--quiet", "--template=")
        shutil.copyfile(gate.ROOT / "tools/check_public.sh", repo / "tools/check_public.sh")
        file = repo / "fixture.md"
        inherited = "/" + "home/prior-fixture/\n"
        novel = "/" + "home/new-fixture/\n"
        file.write_text(inherited + "original text\n")
        base = self.fixture_commit(repo)
        baseline, _ = gate.privacy_scan(sb, gate.Checkout(repo, None), "base")
        self.assertEqual(sum(baseline.values()), 1)

        harmless = "edited text\n" + inherited
        file.write_text(harmless)
        head = self.fixture_commit(repo, base)
        inherited_blob = gate.git(repo, "rev-parse", f"{base}:fixture.md")[:10]
        checkout = gate.Checkout(repo, None)
        findings, _ = gate.privacy_scan(sb, checkout, "harmless", base=base)
        self.assertIn(f"history:fixture.md@{inherited_blob}", (self.scratch / "harmless.tsv").read_text())
        self.assertEqual(findings - baseline, Counter())

        file.write_text(harmless + novel)
        head = self.fixture_commit(repo, head)
        findings, _ = gate.privacy_scan(sb, checkout, "worktree-leak", base=base)
        self.assertEqual([(line, count) for (_, path, line, _), count in (findings - baseline).items()
                          if path == "fixture.md"], [(novel.rstrip(), 1)])

        file.write_text(harmless)
        self.fixture_commit(repo, head)
        introduced_blob = gate.git(repo, "rev-parse", f"{head}:fixture.md")[:10]
        findings, _ = gate.privacy_scan(sb, checkout, "history-leak", base=base)
        leaks = findings - baseline
        self.assertEqual(sum(n for (_, path, _, detail), n in leaks.items()
                             if path == f"history:fixture.md@{introduced_blob}" and "new-fixture" in detail), 1)
        self.assertFalse(any(path == "fixture.md" for _, path, _, _ in leaks))

    def test_parity_gate_records_pinned_binary_and_rejects_a_skip(self):
        core = self.scratch / "core"
        checkout = gate.Checkout(self.scratch, None)
        with patch.object(gate.Sandbox, "run", autospec=True) as command:
            sb = object.__new__(gate.Sandbox)
            command.return_value = {"status": "PASS", "returncode": 0, "tests": 1, "skipped": 0}
            parity = gate.entry_parity(sb, checkout, core, CORE)
            self.assertEqual(parity["status"], "PASS")
            self.assertEqual(parity["core_sha256"], CORE)
            self.assertEqual(command.call_args.kwargs["core"], core)
            self.assertEqual(command.call_args.args[1][-1], gate.PARITY_TEST)
            command.return_value = {"status": "PASS", "returncode": 0, "tests": 1, "skipped": 1}
            self.assertEqual(gate.entry_parity(sb, checkout, core, CORE)["reason"], "INCOMPLETE_ENTRY_PARITY")
