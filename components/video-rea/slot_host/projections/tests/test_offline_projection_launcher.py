"""Pin the offline projection command and exercise its inherited socket filter."""

import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


PROJECTIONS = Path("components/video-rea/slot_host/projections")
REPO_ROOT = Path(__file__).resolve().parents[5]
RECEIPT = PROJECTIONS / "UNIT_RESULT.json"
HELPER = PROJECTIONS / "run_offline_projection.py"
RUNNER = "components/video-rea/slot_host/retention_fixture/run.py"
PARENT_REVISION = "0962741af8f68628f0466c98a08a525d2d8144bb"
PARENT_SHA256 = "0f9aec31eeed7c889adb00231cdcf718ded85ac451c96650baa90288b51ff47b"
HELPER_SHA256 = "f02843a0d4ff732063de9a7ea9a5c7c661b9c9b7ec94f6ef32b0ca7020e32c88"
MODULES = (
    "slot_host.projections.tests.test_projected_refusal_readback",
    "slot_host.projections.tests.test_fix_code",
)
EXPECTED_ARGV = [
    "systemd-run", "--user", "--scope",
    "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0",
    "env", "-u", "RF_V_PUBLIC_EVIDENCE", "python3", "-IB",
    str(HELPER), RUNNER, "--workspace", "/home/OPERATOR/.local/state/rea-retention",
    *MODULES,
]
SOCKET_PROBE = """\
import errno
import socket
import sys

if sys.argv[1:] != ["probe-argument"] or not sys.flags.isolated or not sys.dont_write_bytecode:
    raise SystemExit("the launcher changed the probe's argv or Python flags")

for family in (socket.AF_INET, socket.AF_INET6):
    try:
        with socket.socket(family):
            raise SystemExit(f"{family.name} unexpectedly opened")
    except OSError as error:
        if error.errno != errno.EAFNOSUPPORT:
            raise

with socket.socket(socket.AF_UNIX):
    print("offline socket probe passed")
"""


class OfflineProjectionLauncherTest(unittest.TestCase):
    def setUp(self):
        self.result = json.loads((REPO_ROOT / RECEIPT).read_text(encoding="utf-8"))

    def assert_pinned_command(self, command):
        self.assertNotIn("\n", command)
        self.assertNotIn("\r", command)
        self.assertEqual(shlex.split(command), EXPECTED_ARGV)

    def run_helper(self, *args):
        return subprocess.run(
            ["python3", "-IB", str(HELPER), *args],
            cwd=REPO_ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_parent_receipt_matches_pinned_git_object(self):
        original = subprocess.check_output(
            ["git", "show", f"{PARENT_REVISION}:{RECEIPT.as_posix()}"],
            cwd=REPO_ROOT,
        )
        self.assertEqual(hashlib.sha256(original).hexdigest(), PARENT_SHA256)
        parent = json.loads(original)
        self.assertEqual(parent["unit"], "SLOT_REFUSAL_READBACK_B2")
        self.assertEqual(self.result["unit"], "PROJECTION_SINGLE_LINE_COMMAND_B22")
        self.assertEqual(self.result["parent"], parent)

    def test_helper_bytes_preserve_the_decoded_inline_script(self):
        helper = (REPO_ROOT / HELPER).read_bytes()
        self.assertEqual(hashlib.sha256(helper).hexdigest(), HELPER_SHA256)
        parent_argv = shlex.split(self.result["parent"]["tests_cmd"])
        self.assertEqual(helper, parent_argv[parent_argv.index("-c") + 1].encode("utf-8"))

    def test_active_command_is_one_line_with_pinned_argv(self):
        self.assert_pinned_command(self.result["tests_cmd"])

    def test_command_rejects_filter_bypass_and_either_missing_module(self):
        command = self.result["tests_cmd"]
        self.assert_pinned_command(command)
        argv = shlex.split(command)
        for required in (str(HELPER), *MODULES):
            with self.subTest(removed=required):
                changed = argv.copy()
                changed.remove(required)
                with self.assertRaises(AssertionError):
                    self.assert_pinned_command(shlex.join(changed))

    def test_exec_probe_denies_internet_sockets_and_allows_unix(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT / PROJECTIONS) as directory:
            probe = Path(directory) / "probe.py"
            probe.write_text(SOCKET_PROBE, encoding="utf-8")
            result = self.run_helper(str(probe), "probe-argument")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "offline socket probe passed\n")

    def test_live_request_holds_with_named_missing_gates(self):
        result = self.run_helper(RUNNER, "--live")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr), {
            "status": "HOLD",
            "reason": "LIVE_EXECUTION_PARKED",
            "missing": dict.fromkeys((
                "production MAIN enrolment",
                "Tools T03/T05/T06",
                "LocalOpenPolicy",
                "rea.live_activation/v2",
                "production v2 exchange schemas and pins",
                "exact-operation retention deployment",
                "fresh ConformanceReceipt",
                "independent retained readback",
                "separate host qualification",
            ), "AUSENTE"),
        })


if __name__ == "__main__":
    unittest.main()
