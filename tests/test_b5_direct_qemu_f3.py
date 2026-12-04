"""Round-3 regression and negative-control suite for W-B5-DIRECT-QEMU-F3 (1 CRITICAL and 6 HIGH findings from A-B5-DIRECT-QEMU-F2).

Each test targets one finding's defect as present on parent 2df1ca2b4ee193e65f1ae4033104c9c71e0060cd:
run with VP_B5_TARGET_ROOT=<parent tree> for the fail-before pair, and on HEAD for pass-after.
The same command quotes the architecture acceptance row on stderr.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get("VP_B5_TARGET_ROOT", Path(__file__).resolve().parents[1])).resolve()
for _entry in (
    str(ROOT / "daemon-adapter/internal/headless"),
    str(ROOT / "daemon-adapter/tools"),
    str(ROOT / "agents"),
    str(ROOT / "hackathon/mcp"),
    str(ROOT / "components/vp-direct"),
    str(Path.home() / ".local/lib/python3.12/site-packages"),
    os.environ.get("VP_PYDEPS"),
):
    if _entry and os.path.isdir(_entry) and _entry not in sys.path:
        sys.path.insert(0, _entry)

# Pre-review fix (P-RC3-CIFIX-r2 high): heavy headless imports (fc_boot -> rfc8785)
# must not mask the fixture/enrollment-absence skip. When B5 enrollment env is
# unset, a missing headless runtime is a skip, not a collection error. When
# enrollment env is set, a missing runtime remains a hard error. The digest /
# architecture-row test is stdlib-only and must run regardless.
_B5_ENROLLMENT_ENV_PRESENT = bool(
    os.environ.get("VP_B5_QUALIFICATION_SETUP")
    or os.environ.get("VP_B5_PROFILE")
    or os.environ.get("VP_B5_GUARDIAN")
)
try:
    import b5_desk_preflight as preflight
    import b5_qualification as qualification
    from fc_boot import BOOT_ID, write_record
    import qemu_desk_launch as qdl
    _HEAVY_IMPORT_ERROR: ModuleNotFoundError | None = None
except ModuleNotFoundError as _exc:
    if _B5_ENROLLMENT_ENV_PRESENT:
        raise
    _HEAVY_IMPORT_ERROR = _exc
    preflight = None  # type: ignore[assignment]
    qualification = None  # type: ignore[assignment]
    qdl = None  # type: ignore[assignment]
    BOOT_ID = None  # type: ignore[assignment]
    write_record = None  # type: ignore[assignment]

DOCUMENTED_AARCH64_ROW = (
    "| QEMU system binary & machine flags | `qemu/bin/qemu-system-aarch64` with "
    "`-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off` and "
    "`virtio-blk-device` / `virtio-serial-device` | `qemu/bin/qemu-system-x86_64` with "
    "`-machine q35,accel=kvm -cpu host` (or `microvm`) and `virtio-blk-pci` / "
    "`virtio-serial-pci` [TARGET] | Encoded in `vp.srf_vm_resolved_plan/v1` `qemu` block; "
    "`srf-vm-entry` validates the resolved argv against the plan. |"
)
F1_SHA256 = "4aa247febe083f8534c55dfc063c81f23e2cfa93b2cc8cc15927ed83fccf6404"
F2_SHA256 = "af9ef51ace2d8a878deed7fb639d3e564733876f14dc0cca4160f84b0c34d25f"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _func_segment(src: str, header: str) -> str:
    start = src.index(header)
    end = src.index("\nfunc ", start + len(header))
    return src[start:end]


def _py_func_segment(src: str, header: str) -> str:
    start = src.index(header)
    end = src.index("\ndef ", start + len(header))
    return src[start:end]


class B5DirectQemuF3RegressionTests(unittest.TestCase):
    def _require_heavy(self) -> None:
        if _HEAVY_IMPORT_ERROR is not None:
            self.skipTest(f"Headless runtime unavailable (fc_boot/rfc8785): {_HEAVY_IMPORT_ERROR}")

    def _require_enrollment_files(self, paths: dict[str, Path], *, explicitly_configured: bool) -> None:
        unavailable = [name for name, path in paths.items() if not _is_bound_regular_file(path)]
        if unavailable:
            if explicitly_configured:
                self.fail(f"Explicit B5 enrollment requires regular files for: {', '.join(unavailable)}")
            self.skipTest("Offline QEMU measurement requires an enrolled B5 setup, profile, and guardian")

    def test_c1_fixture_no_spawn_never_mints_closure_or_opened_terminal(self) -> None:
        self._require_heavy()
        """CRITICAL: inventory-free authenticated closure must never become terminal-open outcome=opened."""
        with tempfile.TemporaryDirectory(prefix="b5-f3-c1-") as tmp:
            att = Path(tmp).resolve() / ("desk-" + "a" * 32)
            att.mkdir(mode=0o700)
            (att / "fixture-no-spawn").write_text("x\n", encoding="ascii")
            boot = BOOT_ID.read_text(encoding="ascii").strip()
            grant = {"attempt_id": "a" * 32, "boot_id": boot}
            claim = {"attempt_id": "b" * 32, "boot_id": boot, "slot_id": "slot-f3"}
            with self.assertRaises(qdl.LaunchRefusal):
                qdl.launch(grant, claim, att, intent_receipt=None)
            self.assertFalse(os.path.lexists(att / "desk-never-spawned.json"))
            self.assertFalse(os.path.lexists(att / "terminal-open.json"))
        driver_src = _read("daemon-adapter/tools/b5_desk_driver.py")
        # The adapter attestation is only ever a REJECTED never-spawned reason, never a success basis.
        never_seg = _py_func_segment(driver_src, "def verified_never_spawned(")
        self.assertIn('doc.get("reason") in ("fixture_no_spawn", "adapter_attested_no_spawn")', never_seg)
        self.assertEqual(driver_src.count("adapter_attested_no_spawn"), never_seg.count("adapter_attested_no_spawn"))
        self.assertNotIn("fixture-no-spawn", _read("daemon-adapter/internal/headless/qemu_desk_launch.py"))
        # Same-run replay of an inventory-free launch settles as a refusal, never as a terminal open.
        inv_at = driver_src.index('saved_launch.get("inventory") is None')
        closed = driver_src[inv_at:driver_src.index("\n        inventory = checked_launch(", inv_at)]
        self.assertIn("DESK_NEVER_STARTED", closed)
        self.assertNotIn('"outcome": "opened"', closed)
        self.assertNotIn('"launch": launch_ref', closed)
        # A terminal open is reachable only after the Tools-signed launch receipt is registered and recorded.
        fresh = driver_src[driver_src.index("    if inventory is not None:"):]
        open_at = fresh.index('result = {"outcome": "opened"')
        self.assertLess(fresh.index("launch_receipt = custody.register_desk_launch("), open_at)
        self.assertLess(fresh.index('"launch_receipt": launch_receipt'), open_at)
        self.assertIn('record_once(attempt / "terminal-open.json", result)', fresh[open_at:])
        core_src = _read("components/vp-direct/control/adapters_core/__init__.py")
        self.assertIn("vp.desk_launch_receipt/v1", core_src)
        self.assertIn("missing vp.desk_launch_receipt/v1", core_src)

    def test_h1_serialized_enqueue_authorizes_before_emission_and_reads_core_checkpoint(self) -> None:
        """HIGH: one serialized authority check at delivery; authorization persisted before guest emission; Core lease snapshot works across 100,000 records."""
        self._require_heavy()
        controls = "TestGuestInputGateHandoffLockCoreStateAndAuthorizedVsDelivered|TestStagedInputWaitsForCommit"
        result = subprocess.run(
            ["go", "test", "-count=1", "-v", "-run", controls, "./cmd/srf-vm-entry", "./cmd/srf-guest-agent"],
            cwd=ROOT / "components/OpenSuperficies", stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=240, check=False,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        for test in controls.split("|"):
            self.assertIn(f"--- PASS: {test} (", output)
        for case in ("grant-expiry", "handoff-expiry", "replacement", "core-fence", "authorized"):
            self.assertIn(f"/wire-backpressure-{case} (", output)

    def test_h2_active_incarnation_key_is_authenticated_claim_slot_id_only(self) -> None:
        """HIGH: active-incarnation key must be the authenticated claim's slot_id, never desk_id or a LIVE_LINES inode."""
        self._require_heavy()
        with tempfile.TemporaryDirectory(prefix="b5-f3-h2-") as tmp:
            att = Path(tmp).resolve()
            write_record(att / "attempt.json", {"run": "c" * 32, "ledger": {"device": "42", "inode": "9001"}})
            got = qdl._resolve_logical_desk_id(
                att, {"slot_id": "slot-alpha"}, bound_cfg={"desk_id": "desk-primary", "live_lines": str(att / "attempt.json")}
            )
            self.assertEqual(got, "slot-slot-alpha")
            with self.assertRaises(qdl.LaunchRefusal):
                qdl._resolve_logical_desk_id(att, {}, bound_cfg={"desk_id": "desk-primary"})
            src = _read("daemon-adapter/internal/headless/qemu_desk_launch.py")
            self.assertNotIn('return f"desk-{bound_cfg', src)
            self.assertNotIn('return f"ledger-{led', src)

    def test_h3_retire_scope_requires_verified_hmac_custody_not_structural_zero(self) -> None:
        """HIGH: Go --retire-scope and the Python writer must require a verified HMAC custody record, never a structural match alone."""
        self._require_heavy()
        with tempfile.TemporaryDirectory(prefix="b5-f3-h3-") as tmp:
            att = Path(tmp).resolve()
            with self.assertRaises(ValueError):
                # A structurally valid populated-zero reading without authenticated custody bindings must be refused.
                qdl._persist_scope_populated_zero(
                    att, {"path": str(att / "x.scope"), "invocation_id": "b" * 32},
                    b"populated 0\nfrozen 0\n", None,
                )
            self.assertFalse(os.path.lexists(att / "scope-populated-zero.json"))
        killguard = _read("components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go")
        self.assertIn("desk-custody.json missing or unavailable for scope retirement", killguard)
        self.assertIn("desk-custody.json authentication failed during scope retirement", killguard)
        plan_test = _read("components/OpenSuperficies/src/vmsurface/resolvedplan/plan_test.go")
        self.assertIn("TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT", plan_test)
        local_go = Path.home() / ".local/go/bin/go"
        go_bin = shutil.which("go") or (str(local_go) if local_go.is_file() else None)
        if go_bin is None:
            self.skipTest("go toolchain absent; Go leg covers TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT")
        scratch = Path(tempfile.mkdtemp(prefix="b5-f3-go-"))
        env = {**os.environ, "GOCACHE": str(scratch / "cache"), "GOPATH": str(scratch / "gopath"),
               "GOPROXY": "file://" + str(Path.home() / "go/pkg/mod/cache/download"), "GOSUMDB": "off", "CGO_ENABLED": "0"}
        try:
            proc = subprocess.run(
                [go_bin, "test", "-v", "-run", "TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT",
                 "./src/vmsurface/resolvedplan/"],
                cwd=str(ROOT / "components/OpenSuperficies"), env=env,
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240, check=False,
            )
        finally:
            # Release the scratch caches on every path, including Go's read-only module-cache directories.
            _remove_scratch_tree(scratch)
        self.assertFalse(scratch.exists(), "Go scratch tree leaked after the custody control")
        self.assertIn("--- PASS: TestRetireVerifiedPlanScopeRequiresAuthenticatedCustodyOnENOENT", proc.stdout, proc.stdout + proc.stderr)

    def test_h4_birth_revalidates_after_fsync_then_samples_deadlines_after_fence(self) -> None:
        """HIGH: validate durable intent, scope and retained pins at birth AFTER the deadline/stop fence (post-fsync, on the normal path)."""
        self._require_heavy()
        runtime = _read("components/OpenSuperficies/cmd/srf-vm-entry/runtime.go")
        seg = _func_segment(runtime, "func enterSpawnGateAndStartQEMU")
        after_pause = seg.index("pause-after-prebirth.json")
        tail = seg[after_pause:]
        inv_lines = [ln for ln in tail.splitlines() if "verifyGateInvariants()" in ln and ":=" not in ln.split("verifyGateInvariants")[0][-12:]]
        unconditional = [ln for ln in tail.splitlines() if ln.startswith("\tif invCode, invReason := verifyGateInvariants()")]
        self.assertTrue(unconditional, f"no unconditional post-fsync verifyGateInvariants on normal path: {inv_lines}")
        inv_at = tail.index("\tif invCode, invReason := verifyGateInvariants()")
        fence_at = tail.index("stopFencePresent(sg.StopFences)", inv_at)
        final_at = tail.index("finalNowNS := monoNowNS()", inv_at)
        self.assertLess(inv_at, fence_at)
        self.assertLess(fence_at, final_at, "final deadlines must be sampled after the last stop-fence read")

    def test_h5_public_exits_validate_envelopes_and_bound_recovery_reads(self) -> None:
        """HIGH: remaining non-r34 public exits validate envelopes, derive error state from the validated outcome, and bound private reads."""
        self._require_heavy()
        os.environ.pop("MV_DESK_OWNER_CONFIG", None)
        import metaviewer_agents.mvctl as mvctl

        run = "d" * 32
        doc = mvctl._build_capsule_r34_doc(
            "transport_error",
            payload={"args": {"op": "stop", "capsule_id": f"desk-{run}"}},
            desk_owner_config=None,
        )
        self.assertEqual(doc["run"], run)
        self.assertIn("reason", doc)
        self.assertIn("retry_after", doc)
        self.assertIn("retry_on", doc)
        argv = doc["next_command"]["argv"]
        self.assertIn("--run-id", argv)
        self.assertIn(run, argv)
        self.assertTrue(any("b5_desk_driver.py" in tok for tok in argv), argv)
        self.assertNotIn("list", argv)
        import fc_boot_owner

        valid_success = getattr(fc_boot_owner, "_is_valid_owner_success", None)
        self.assertIsNotNone(valid_success, "owner success envelope validator absent")
        self.assertFalse(valid_success({"outcome": "opened", "launch": None, "run": run}, expected_run=run))
        self.assertFalse(valid_success({}, expected_run=run))
        mvctl_src = _read("agents/metaviewer_agents/mvctl.py")
        self.assertIn("_read_bounded_private_bytes", mvctl_src)
        self.assertNotIn('(att_cand / "attempt.json").read_bytes()', mvctl_src)

    def test_h6_regression_file_shas_match_commit_and_arch_row_pair(self) -> None:
        """HIGH: regression files cited by sha must match the commit; complete paired arch-row output."""
        self.assertTrue((ROOT / "tests/test_b5_direct_qemu_f3.py").is_file(), "tracked F3 regression file absent")
        for rel, want in (("tests/test_b5_direct_qemu_f1.py", F1_SHA256), ("tests/test_b5_direct_qemu_f2.py", F2_SHA256)):
            got = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(got, want, rel)
        doc_text = _read("docs/DIRECT_QEMU_DESK_CLOSURE.md")
        self.assertIn(DOCUMENTED_AARCH64_ROW, doc_text)
        self.assertNotIn("51036c62b87e143a57e096d43ccf745e981ba3", doc_text)

    def test_h6_enrolled_profile_matches_arch_row(self) -> None:
        """Verify the documented QEMU argv against an enrolled offline runtime."""
        self._require_heavy()
        defaults = {
            "VP_B5_QUALIFICATION_SETUP": qdl.DEFAULT_SETUP_PATH,
            "VP_B5_PROFILE": qdl.DEFAULT_PROFILE_PATH,
            "VP_B5_GUARDIAN": qdl.DEFAULT_GUARDIAN_PATH,
        }
        overrides = {name: os.environ.get(name) for name in defaults}
        paths = {name: Path(overrides[name] or default) for name, default in defaults.items()}
        explicitly_configured = any(overrides.values())
        self._require_enrollment_files(paths, explicitly_configured=explicitly_configured)

        setup_path = paths["VP_B5_QUALIFICATION_SETUP"]
        with tempfile.TemporaryDirectory(prefix="b5-f3-h6-") as tmp:
            fail_bin = Path(tmp).resolve() / "fail-bin"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(fail_bin, 0o755)
            env = qdl.LaunchEnv(
                setup_path=setup_path,
                docker_path=fail_bin,
                go_path=fail_bin,
            )
            try:
                measured = qdl.measure_notepad_vm_profile(
                    profile_path=paths["VP_B5_PROFILE"],
                    guardian_path=paths["VP_B5_GUARDIAN"],
                    setup_path=setup_path,
                    env=env,
                )
            except qdl.LaunchRefusal as refusal:
                self._require_enrollment_files(paths, explicitly_configured=explicitly_configured)
                self.fail(f"Offline QEMU measurement refused despite enrolled files: {refusal.reply['code']}")
        if overrides["VP_B5_QUALIFICATION_SETUP"]:
            qualification.verify_source_closure(ROOT, measured, profile_sha256=qualification.PRIVATE_BASELINE_SHA256)
            # Tie the verification to an explicit assertion so deleting the
            # verify call cannot stay green (medium).
            self.assertEqual(
                measured["candidate_profile_jcs_sha256"],
                qualification.PRIVATE_BASELINE_SHA256,
            )
        else:
            self.assertEqual(measured["candidate_profile_jcs_sha256"], preflight.DESK_PROFILE_SHA256)
        argv = measured["resolved_spec"]["canonical_config"]["capsule_launch"]["direct_qemu_argv"]
        pairs = list(zip(argv, argv[1:]))
        for flag, value in (("-machine", "virt-8.2,accel=kvm,gic-version=host"), ("-cpu", "host,pmu=off")):
            self.assertEqual(argv.count(flag), 1, flag)
            self.assertIn((flag, value), pairs)
        self.assertTrue(any(Path(arg).parts[-3:] == ("qemu", "bin", "qemu-system-aarch64") for arg in argv))
        devices = [value for flag, value in pairs if flag == "-device"]
        self.assertIn("virtio-blk-device", [device.split(",", 1)[0] for device in devices])
        self.assertIn("virtio-serial-device", devices)

    def _assert_explicit_enrollment_fails(self, paths: dict[str, Path]) -> None:
        """Explicit enrollment must FAIL (not skip): a SkipTest here is a failure,
        so an always-skip mutant of the helper cannot stay green."""
        try:
            self._require_enrollment_files(paths, explicitly_configured=True)
        except unittest.SkipTest as skip:
            self.fail(f"Explicit enrollment skipped instead of failing: {skip}")
        except self.failureException as error:
            self.assertRegex(str(error), "regular files for: VP_B5_GUARDIAN")
        else:
            self.fail("Explicit enrollment with a missing file did not fail")

    def test_h6_explicit_enrollment_rejects_missing_and_nonregular_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="b5-f3-h6-") as tmp:
            paths = {name: Path(tmp) / name for name in (
                "VP_B5_QUALIFICATION_SETUP", "VP_B5_PROFILE", "VP_B5_GUARDIAN",
            )}
            for path in paths.values():
                path.touch()
            self._require_enrollment_files(paths, explicitly_configured=True)

            guardian = paths["VP_B5_GUARDIAN"]
            guardian.unlink()
            with self.assertRaises(unittest.SkipTest):
                self._require_enrollment_files(paths, explicitly_configured=False)
            self._assert_explicit_enrollment_fails(paths)
            os.mkfifo(guardian)
            self._assert_explicit_enrollment_fails(paths)


def _is_bound_regular_file(path: Path) -> bool:
    """O_NONBLOCK open + fstat check: a FIFO swapped in after a prior
    stat cannot block this call; it fails fast as non-regular."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        return stat.S_ISREG(os.fstat(fd).st_mode)
    except OSError:
        return False
    finally:
        os.close(fd)


def _remove_scratch_tree(path: Path) -> None:
    """Remove a scratch tree completely; Go stores module sources in read-only directories."""
    def _retry_writable(function, target, _info):
        try:
            os.chmod(os.path.dirname(target), 0o700)
            function(target)
        except OSError:
            pass
    shutil.rmtree(path, onexc=_retry_writable)


def _sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "AUSENTE"


def _quote_architecture_acceptance_row() -> None:
    """Quote the architecture acceptance row unconditionally, so fail-before and pass-after output both carry it."""
    sys.stderr.write(f"ARCHITECTURE_ACCEPTANCE_ROW: {DOCUMENTED_AARCH64_ROW}\n")
    sys.stderr.write(
        f"VP_B5_TARGET_ROOT: {ROOT}\n"
        "regression_sha256: "
        f"tests/test_b5_direct_qemu_f1.py={_sha256(ROOT / 'tests/test_b5_direct_qemu_f1.py')} "
        f"tests/test_b5_direct_qemu_f2.py={_sha256(ROOT / 'tests/test_b5_direct_qemu_f2.py')} "
        f"tests/test_b5_direct_qemu_f3.py={_sha256(ROOT / 'tests/test_b5_direct_qemu_f3.py')}\n"
    )
    sys.stderr.flush()


if __name__ == "__main__":
    _quote_architecture_acceptance_row()
    unittest.main()
