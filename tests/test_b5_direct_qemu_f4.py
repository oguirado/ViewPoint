#!/usr/bin/env python3
"""B5 direct-QEMU desk: round-4 regression controls.

Every control fails on the pinned parent 2df1ca2b4ee193e65f1ae4033104c9c71e0060cd and
passes on the candidate. The file resolves its target from its own location, so one
command measures each tree and differs only in the tree it is started from:

    python3 -B tests/test_b5_direct_qemu_f4.py -v

Set VP_B5_TARGET_TREE=. from each target root to run an external byte-identical copy.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from b5_host_fixtures import (
    MAX_CLOSURE_MANIFEST_BYTES,
    require_closure_manifest,
    require_docker_endpoint,
    require_held_image,
    require_notepad_enrollment,
)

ROOT = Path(os.environ["VP_B5_TARGET_TREE"]).resolve(strict=True) if "VP_B5_TARGET_TREE" in os.environ else Path(__file__).resolve().parents[1]
HEADLESS_DIR = ROOT / "daemon-adapter/internal/headless"
TOOLS_DIR = ROOT / "daemon-adapter/tools"
AGENTS_DIR = ROOT / "agents"
MCP_DIR = ROOT / "hackathon/mcp"
CONTROL_DIR = ROOT / "components/vp-direct"
for _entry in (str(HEADLESS_DIR), str(TOOLS_DIR), str(AGENTS_DIR), str(MCP_DIR), str(CONTROL_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

PARENT_COMMIT = "2df1ca2b4ee193e65f1ae4033104c9c71e0060cd"
F4_CLOSURE_COMMIT = "35ca7c1e41c943effc5a1295a8a342b63f7f2a5d"
ENROLLED_IMAGE_ID = "sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37"
SUPERSEDED_IMAGE_ID = "sha256:76ef9a796bbd9a3a2773120d8ecac848553e80a1729abafafcd8796f7b949cf8"
DESK_PROFILE_PIN = "7b424ed18ddd7aadd4444f770587f730c0be71662ed81fda20600788a331abc8"
GO_TESTS = (
    "TestNativeAuthorityRejectsWhitespaceReceiptAndMismatchedCustodyJoin",
    "TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT",
    "TestSpawnGateLateExpiryAfterPreBirthPersistence",
    "TestSpawnGateZeroBirthsOnStopOrExpiryAndPostPrepHold",
    "TestGuestInputGateHandoffLockCoreStateAndAuthorizedVsDelivered",
    "TestStagedInputWaitsForCommit",
)
TARGET_FILES = (
    "components/OpenSuperficies/cmd/srf-vm-entry/runtime.go",
    "components/OpenSuperficies/cmd/srf-vm-entry/mux.go",
    "components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go",
    "daemon-adapter/tools/b5_desk_driver.py",
    "daemon-adapter/internal/headless/qemu_desk_launch.py",
    "components/vp-direct/schemas/adapter_ops.json",
)


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _run(argv, *, cwd=None, env=None, timeout=240):
    return subprocess.run(
        [str(a) for a in argv], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=timeout, check=False,
    )


def _remove_scratch_tree(path: Path) -> None:
    # Go's module cache leaves read-only directories; reopen them before removal.
    for parent, _dirs, _files in os.walk(path):
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass
    shutil.rmtree(path, ignore_errors=True)


class B5DirectQemuF4RegressionTests(unittest.TestCase):
    _go_output: str | None = None

    @classmethod
    def _go(cls) -> str:
        """One Go run per class: the per-binding refusals and the three runtime fence controls."""
        if cls._go_output is not None:
            return cls._go_output
        local_go = Path.home() / ".local/go/bin/go"
        go_bin = shutil.which("go") or (str(local_go) if local_go.is_file() else None)
        if go_bin is None:
            raise unittest.SkipTest("go toolchain absent; the Go gate leg covers these controls")
        scratch = Path(tempfile.mkdtemp(prefix="b5-f4-go-"))
        env = {
            **{k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")},
            "GOCACHE": str(scratch / "cache"), "GOPATH": str(scratch / "gopath"),
            "GOPROXY": "file://" + str(Path.home() / "go/pkg/mod/cache/download"),
            "GOSUMDB": "off", "GOFLAGS": "-mod=mod", "CGO_ENABLED": "0",
        }
        try:
            proc = _run(
                [go_bin, "test", "-v", "-count=1", "-run", "|".join(GO_TESTS),
                 "./cmd/srf-vm-entry/", "./cmd/srf-guest-agent/", "./src/vmsurface/resolvedplan/"],
                cwd=str(ROOT / "components/OpenSuperficies"), env=env,
            )
        finally:
            _remove_scratch_tree(scratch)
        if scratch.exists():
            raise AssertionError("Go scratch tree leaked after the round-4 controls")
        cls._go_output = proc.stdout + "\n" + proc.stderr + f"\nGO_RC={proc.returncode}"
        return cls._go_output

    def run(self, result=None):
        if result is None:
            return super().run(result)
        before = len(result.failures) + len(result.errors)
        super().run(result)
        type(self)._failed = getattr(type(self), "_failed", 0) + (len(result.failures) + len(result.errors)) - before

    _failed = 0

    @classmethod
    def tearDownClass(cls):
        # Provenance of this run: the executable is recorded apart from the tree it measured.
        head = _run(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).stdout.strip() or "AUSENTE"
        print(f"F4_EXECUTABLE_SHA256={_sha256(Path(__file__).resolve())}")
        print(f"F4_TARGET_COMMIT={head}")
        print("F4_TARGET_TREE_DIGESTS=" + json.dumps({rel: _sha256(ROOT / rel) for rel in TARGET_FILES}, sort_keys=True))
        row = next(line for line in _read("docs/DIRECT_QEMU_DESK_CLOSURE.md").splitlines()
                   if line.startswith("| QEMU system binary & machine flags |"))
        print("ARCHITECTURE_ACCEPTANCE_ROW: " + row)

    def test_h1_delivery_boundary_reserves_and_commits_the_full_input_under_the_slot_fence(self) -> None:
        output = self._go()
        self.assertIn("GO_RC=0", output)
        self.assertIn("--- PASS: TestGuestInputGateHandoffLockCoreStateAndAuthorizedVsDelivered", output)
        self.assertIn("--- PASS: TestStagedInputWaitsForCommit", output)

    def test_h2_birth_and_retirement_require_the_production_header_and_exact_bindings(self) -> None:
        """HIGH: the attempt header, a nonempty Tools InvocationID and the three intent bindings are required at birth and before retirement, each removed on its own."""
        runtime = _read("components/OpenSuperficies/cmd/srf-vm-entry/runtime.go")
        for needle in (
            'return refused(6, "attempt.json missing")',
            "cust.IntentTransactionID == \"\" || cust.IntentTransactionID != sg.IntentTransactionID",
            "cust.IntentReceiptSHA256 == \"\" || !strings.EqualFold(cust.IntentReceiptSHA256, sg.IntentReceiptSHA256)",
            "cust.LaunchToken == \"\" || cust.LaunchToken != sg.LaunchToken",
            "attHdr.ToolsInvocationID == \"\" || cust.ToolsInvocationID == \"\" || cust.ToolsInvocationID != attHdr.ToolsInvocationID",
        ):
            self.assertIn(needle, runtime)
        self.assertNotIn('attHdr.ToolsInvocationID != "" && cust.ToolsInvocationID != "" &&', runtime)
        guard = _read("components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go")
        for needle in (
            "attempt.json missing during scope retirement",
            "cust.IntentTransactionID == \"\" || cust.IntentTransactionID != plan.SpawnGate.IntentTransactionID",
            "cust.IntentReceiptSHA256 == \"\" || !strings.EqualFold(cust.IntentReceiptSHA256, plan.SpawnGate.IntentReceiptSHA256)",
            "cust.LaunchToken == \"\" || cust.LaunchToken != plan.SpawnGate.LaunchToken",
            "attHdr.ToolsInvocationID == \"\" || cust.ToolsInvocationID == \"\" || cust.ToolsInvocationID != attHdr.ToolsInvocationID",
        ):
            self.assertIn(needle, guard)
        self.assertNotIn('cust.IntentTransactionID != "" && plan.SpawnGate.IntentTransactionID != ""', guard)
        out = self._go()
        self.assertIn("GO_RC=0", out, out[-4000:])
        for name in GO_TESTS:
            self.assertIn(f"--- PASS: {name} ", out)
        for case in (
            "missing_production_attempt_header", "attempt_header_without_tools_invocation_id",
            "custody_without_tools_invocation_id", "custody_disagrees_with_attempt_header_tools_invocation_id",
            "custody_without_intent_receipt_sha256", "custody_without_intent_transaction_id",
            "custody_without_launch_token",
        ):
            self.assertIn(f"--- PASS: TestNativeAuthorityRejectsWhitespaceReceiptAndMismatchedCustodyJoin/{case} ", out)

    def test_h3_runtime_fences_after_prebirth_persistence_leave_authenticated_zero_birth_evidence(self) -> None:
        """HIGH: independent runtime timing controls; each winning fence leaves an authenticated gate outcome with zero QEMU births."""
        out = self._go()
        self.assertIn("GO_RC=0", out, out[-4000:])
        for fence in ("stop_fence", "grant_expired", "intent_expired"):
            self.assertRegex(
                out,
                rf"F4_FENCE_CONTROL fence={fence} authenticated=true spawned=false gate_closed=true qemu_births=0",
            )
        # grant and intent expiry are won after the pre-birth fsync by the dedicated late-expiry control.
        late_at = out.index("--- PASS: TestSpawnGateLateExpiryAfterPreBirthPersistence")
        for fence in ("grant_expired", "intent_expired"):
            self.assertIn(
                f"F4_FENCE_CONTROL fence={fence} authenticated=true spawned=false gate_closed=true qemu_births=0",
                out[:late_at],
            )

    def test_h4_recovery_options_follow_the_emitted_mode_and_the_cli_settles_the_same_run(self) -> None:
        """HIGH: a recovery carries the options of the mode it emits; the owner document is typed before it is read by key."""
        import b5_desk_driver as driver
        ledger_tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="b5-f4-ledger-"))
        ledger = Path(ledger_tmp) / "ledger.jsonl"
        namespace = argparse.Namespace(live_lines=ledger, desk_transaction=None, replaces_run="b" * 32,
                                       open=True, stop=False, replay=False)
        self.assertEqual(driver.options(namespace, "--stop"), ["--live-lines", str(ledger)])
        self.assertEqual(driver.options(namespace, "--open"), ["--live-lines", str(ledger), "--replaces-run", "b" * 32])
        replay = argparse.Namespace(live_lines=ledger, desk_transaction="c" * 32, replaces_run=None,
                                    open=False, stop=False, replay=True)
        self.assertEqual(driver.options(replay, "--stop"), ["--live-lines", str(ledger)])
        self.assertEqual(driver.options(replay, "--replay"),
                         ["--live-lines", str(ledger), "--desk-transaction", "c" * 32])

        with tempfile.TemporaryDirectory(prefix="b5-f4-r34-") as tmp:
            base = Path(tmp).resolve()
            journal = base / "journal"
            journal.mkdir(mode=0o700)
            run_id, incumbent = "4" * 32, "1" * 32
            attempt = journal / f"desk-{run_id}"
            attempt.mkdir(mode=0o700)
            (attempt / "grant.json").write_text("{}\n", encoding="utf-8")
            config = base / "owner.json"
            config.write_text(json.dumps({"mode": driver.TOOLS_SOCKET, "journal_root": str(journal)}), encoding="utf-8")
            os.chmod(config, 0o600)
            ledger_path = base / "LIVE_LINES.jsonl"
            ledger_path.write_text("", encoding="utf-8")
            os.chmod(ledger_path, 0o600)
            driver_path = TOOLS_DIR / "b5_desk_driver.py"

            def call(argv):
                proc = _run([sys.executable, "-B", str(driver_path), *argv])
                lines = [line for line in proc.stdout.splitlines() if line.strip()]
                return proc.returncode, (json.loads(lines[-1]) if lines else None), proc.stderr

            # A replacement open that reaches the generic boundary handler with grant.json present.
            rc, reply, stderr = call(["--inside-owner", "--config", str(config), "--run-id", run_id,
                                      "--open", "--replaces-run", incumbent, "--live-lines", str(ledger_path)])
            self.assertEqual(rc, 3, (rc, reply, stderr))
            self.assertEqual(reply["code"], "DESK_CUSTODY_UNPROVED")
            argv = reply["next_command"]["argv"]
            self.assertIn("--stop", argv)
            self.assertNotIn("--replaces-run", argv, "the parser refuses --replaces-run without --open")
            self.assertEqual(argv[argv.index("--run-id") + 1], run_id)
            # The emitted recovery is executed: the parser accepts it and it answers for the same run.
            rc_rec, settled, _ = (lambda proc: (proc.returncode, json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else None, proc.stderr))(_run(argv))
            self.assertNotEqual(rc_rec, 2, settled)
            self.assertNotEqual(settled.get("code"), "INVALID_ARGUMENTS", settled)
            self.assertEqual(settled["run"], run_id)

            import fc_boot_owner
            array = base / "array.json"
            array.write_text("[]\n", encoding="utf-8")
            os.chmod(array, 0o600)
            out_io, err_io = io.StringIO(), io.StringIO()
            with redirect_stdout(out_io), redirect_stderr(err_io):
                rc_owner = fc_boot_owner.main(["fcbootl", "--config", str(array), "--socket", "/run/b5-f4/tools.sock",
                                               "--replay-desk", "--inside-owner"])
            self.assertEqual(rc_owner, 3)
            self.assertNotIn("Traceback", err_io.getvalue())

    def test_h5_adapter_cli_and_mcp_bind_the_recovery_to_the_original_run(self) -> None:
        """HIGH: reason, retry_after, retry_on and next_command are validated against the original run at the adapter, CLI and MCP boundaries."""
        from control.adapters_core import recovery_targets_run, valid_recovery_envelope
        import metaviewer_agents.mvctl as mvctl
        import vp_mcp.vp_mcp as vp_mcp

        run_id, other = "5" * 32, "6" * 32
        stop = [sys.executable, "-B", str(TOOLS_DIR / "b5_desk_driver.py"), "--config", "/run/b/owner.json", "--run-id", run_id,
                "--stop", "--live-lines", "/run/b/LIVE_LINES.jsonl"]

        def envelope(argv, **changes):
            doc = {"outcome": "refused", "run": run_id, "code": "DESK_CUSTODY_UNPROVED", "reason": "redacted",
                   "retry_after": None, "retry_on": "owner_or_tools_evidence_changed",
                   "next_command": {"argv": argv, "scope": "after_required_evidence"}}
            doc.update(changes)
            return doc

        self.assertTrue(recovery_targets_run(stop, run_id))
        self.assertTrue(recovery_targets_run(stop[:7] + ["--open", "--replaces-run", other] + stop[8:], run_id))
        for foreign in (
            stop[:6] + [other, *stop[7:]],                       # another run
            stop[:7] + ["--replaces-run", other, *stop[7:]],     # --stop with --replaces-run
            stop + ["--desk-transaction", other],                # --stop with --desk-transaction
            ["/usr/bin/env", *stop[1:]],                        # another executable
            stop[:5] + stop[7:],                                 # no run id
            stop[:7] + ["--open", *stop[7:]],                    # two modes
            [],
        ):
            self.assertFalse(recovery_targets_run(foreign, run_id), foreign)
        self.assertTrue(valid_recovery_envelope(envelope(stop), run_id))
        for bad in (
            envelope(stop, run=other), envelope(stop, retry_after="5"), envelope(stop, retry_after=-1),
            envelope(stop, reason=""), envelope(stop, retry_on=7), envelope(stop, next_command={"argv": stop}),
        ):
            self.assertFalse(valid_recovery_envelope(bad, run_id), bad)
        self.assertTrue(mvctl._is_valid_capsule_r34_doc(envelope(stop), expected_run=run_id))
        self.assertFalse(mvctl._is_valid_capsule_r34_doc(envelope(stop[:7] + ["--replaces-run", other, *stop[7:]]),
                                                        expected_run=run_id))
        self.assertFalse(mvctl._is_valid_capsule_r34_doc(envelope(stop + ["--desk-transaction", other]),
                                                        expected_run=run_id))
        self.assertTrue(vp_mcp.ViewpointServer._is_valid_r34_doc(envelope(stop), expected_run=run_id))
        self.assertFalse(vp_mcp.ViewpointServer._is_valid_r34_doc(envelope(stop[:6] + [other, *stop[7:]]),
                                                                 expected_run=run_id))
        self.assertFalse(vp_mcp.ViewpointServer._is_valid_r34_doc(envelope(stop + ["--desk-transaction", other]),
                                                                 expected_run=run_id))

    def test_h7_closure_repin_names_an_image_the_host_holds(self) -> None:
        """Prove the F4 report and reject the stale relay against the current source."""
        doc = _read("docs/b5/VM_CLOSURE_REPIN.md")
        self.assertIn(ENROLLED_IMAGE_ID, doc)
        self.assertIn(SUPERSEDED_IMAGE_ID, doc)
        self.assertIn("re-pin", doc)
        self.assertIn("ABSENT — do not invent", doc)
        require_docker_endpoint(self)
        docker = shutil.which("docker")
        self.assertIsNotNone(docker, "Docker is required to inspect the enrolled B5 image")
        require_held_image(self, docker, ENROLLED_IMAGE_ID)
        import b5_qualification as qualification
        import qemu_desk_launch as qdl

        require_notepad_enrollment(self, qdl, qualification.qualification_setup_path())
        closure_dir = Path.home() / ".cache/viewpoint-b5-vm-closure" / ENROLLED_IMAGE_ID.split(":")[1][:16]
        manifest = require_closure_manifest(self, closure_dir / "closure-manifest.json")
        self.assertEqual(manifest["image_id"], ENROLLED_IMAGE_ID)
        for leaf, digest in manifest["files"].items():
            self.assertEqual(_sha256(closure_dir / leaf), digest, leaf)
        for needle in (manifest["files"]["bin/srf-vm-entry"], manifest["files"]["bin/srf-identity-surface"]):
            self.assertIn(needle, doc)
        historical = _run(["git", "show", f"{F4_CLOSURE_COMMIT}:daemon-adapter/tools/b5_desk_preflight.py"], cwd=ROOT)
        self.assertEqual(historical.returncode, 0, historical.stderr)
        self.assertIn(f'DESK_PROFILE_SHA256 = "{DESK_PROFILE_PIN}"', historical.stdout.splitlines())
        self.assertIn(DESK_PROFILE_PIN, doc)

        with tempfile.TemporaryDirectory(prefix="b5-f4-profile-") as tmp:
            fail_bin = Path(tmp) / "unexpected-tool"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            fail_bin.chmod(0o700)
            current = qualification.measure_profile(docker_path=fail_bin, go_path=fail_bin)
            stale = qdl.measure_notepad_vm_profile(
                env=qdl.LaunchEnv(closure_dir=closure_dir, docker_path=fail_bin, go_path=fail_bin),
            )
        self.assertEqual(stale["image_id"], ENROLLED_IMAGE_ID)
        self.assertEqual(Path(stale["closure_dir"]), closure_dir)
        qualification.verify_source_closure(ROOT, current, profile_sha256=qualification.PRIVATE_BASELINE_SHA256)
        with self.assertRaises(qdl.LaunchRefusal) as refused:
            qualification.verify_source_closure(ROOT, stale)
        self.assertEqual(refused.exception.reply["code"], "DESK_RUNTIME_UNVERIFIED")
        self.assertIn("srf_vm_entry differs from the qualified host artifact", refused.exception.reply["reason"])
        self.assertEqual(current["candidate_profile_jcs_sha256"], qualification.PRIVATE_BASELINE_SHA256)

    def test_h7_docker_gate_skips_unheld_images_and_fails_held_mismatch(self) -> None:
        """Only explicit absence of this image is a skip."""
        missing = f"No such image: {ENROLLED_IMAGE_ID}"
        other = "sha256:" + "a" * 64
        cases = (
            (0, ENROLLED_IMAGE_ID, "", None),
            (1, "", f"Error response from daemon: {missing}", unittest.SkipTest),
            (1, "", f"Error: {missing}", unittest.SkipTest),
            (1, other, missing, AssertionError),
            (1, "", f"No such image: {other}", AssertionError),
            (1, "", f"{missing}0", AssertionError),
            (125, "", missing, AssertionError),
            (1, "", "permission denied while trying to connect to the Docker API", AssertionError),
            (1, "", "Cannot connect to the Docker daemon", AssertionError),
            (1, "", "", AssertionError),
            (0, other, "", AssertionError),
        )
        with tempfile.TemporaryDirectory() as scratch:
            docker = Path(scratch) / "docker"
            with self.assertRaises(FileNotFoundError):
                require_held_image(self, docker, ENROLLED_IMAGE_ID)
            for rc, stdout, stderr, expected in cases:
                with self.subTest(rc=rc, stdout=stdout, stderr=stderr):
                    docker.write_text(
                        f"#!/bin/sh\nprintf '%s\\n' {shlex.quote(stdout)}\n"
                        f"printf '%s\\n' {shlex.quote(stderr)} >&2\nexit {rc}\n",
                        encoding="ascii",
                    )
                    docker.chmod(0o700)
                    if expected is None:
                        require_held_image(self, docker, ENROLLED_IMAGE_ID)
                    else:
                        with self.assertRaises(expected):
                            require_held_image(self, docker, ENROLLED_IMAGE_ID)

    def test_h7_rejects_malformed_closure_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "closure-manifest.json"
            with self.assertRaises(unittest.SkipTest):
                require_closure_manifest(self, path)
            try:
                for content in (b"", b"{", b"\xff", b"{}\x00", b"null"):
                    path.write_bytes(content)
                    self.assertRaises(AssertionError, require_closure_manifest, self, path)
                with path.open("wb") as stream:
                    stream.truncate(MAX_CLOSURE_MANIFEST_BYTES + 1)
                self.assertRaises(AssertionError, require_closure_manifest, self, path)
                path.unlink()
                path.mkdir()
                self.assertRaises(AssertionError, require_closure_manifest, self, path)
                path.rmdir()
                os.mkfifo(path)
                self.assertRaises(AssertionError, require_closure_manifest, self, path)
                path.unlink()
                target = Path(scratch) / "target.json"
                target.write_text('{"files": {}}', encoding="utf-8")
                path.symlink_to(target)
                self.assertRaises(AssertionError, require_closure_manifest, self, path)
                path.unlink()
                target.unlink()
            except unittest.SkipTest:
                self.fail("An existing invalid closure manifest was skipped")
            path.write_text('{"files": {}}', encoding="utf-8")
            self.assertEqual(require_closure_manifest(self, path), {"files": {}})

    def test_qualification_headroom_waits_for_margin_and_refuses_at_deadline(self) -> None:
        import b5_qualification as qualification
        import qemu_desk_launch as qdl

        threshold = qdl.MEM_AVAILABLE_FLOOR_BYTES + qualification.HEADROOM_MARGIN_BYTES
        with tempfile.TemporaryDirectory(prefix="b5-headroom-") as tmp:
            meminfo = Path(tmp) / "meminfo"
            meminfo.write_text(f"MemAvailable: {threshold // 1024} kB\n", encoding="ascii")

            def recover(_seconds):
                meminfo.write_text(f"MemAvailable: {threshold // 1024 + 1} kB\n", encoding="ascii")

            ledger = io.StringIO()
            with (redirect_stderr(ledger), patch.object(qualification.time, "monotonic", side_effect=(0, 0)),
                  patch.object(qualification.time, "sleep", side_effect=recover) as wait):
                self.assertEqual(qualification.wait_for_headroom(meminfo), threshold + 1024)
            wait.assert_called_once_with(qualification.HEADROOM_RECHECK_SECONDS)
            self.assertIn(f"stage=start available_bytes={threshold + 1024}", ledger.getvalue())

            meminfo.write_text(f"MemAvailable: {threshold // 1024} kB\n", encoding="ascii")
            with (patch.object(qualification.time, "monotonic", side_effect=(0, qualification.HEADROOM_WAIT_SECONDS)),
                  patch.object(qualification.time, "sleep") as wait,
                  self.assertRaises(qdl.LaunchRefusal) as refused):
                qualification.wait_for_headroom(meminfo)
            wait.assert_not_called()
            self.assertEqual(refused.exception.reply["code"], "DESK_HEADROOM_INSUFFICIENT")

    def test_h8_unit_gate_disposition_is_recorded(self) -> None:
        """HIGH: every failing unit identity is fixed here or listed with its area and parent evidence."""
        doc = _read("docs/b5/UNIT_GATE_DISPOSITION.md")
        self.assertIn(PARENT_COMMIT, doc)
        self.assertIn("ABSENT — do not invent", doc)
        for module in ("test_mw_browser_goal", "test_mw_stale_race", "test_mw_rebind_caret", "test_v027_mw_triage",
                       "test_meta_site", "test_arm64_multi_launch", "test_vp_gate_plan", "test_hygiene",
                       "test_b5_direct_qemu_f2"):
            self.assertIn(f"`{module}`", doc)
        match = re.search(r"\| \*\*(\d+)\*\* \| \| \| \*\*(\d+) listed, (\d+) in scope and open, (\d+) fixed\*\* \|", doc)
        self.assertIsNotNone(match)
        self.assertEqual(tuple(int(group) for group in match.groups()), (53, 51, 2, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
