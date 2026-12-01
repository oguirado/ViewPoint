# SPDX-License-Identifier: AGPL-3.0-only

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).with_name("dispatch_cmds.sh").resolve()

SHELL_LAUNCHER = r"""
sc() { "$@"; }
launch_and_report() {
    local out rc=0
    out=$(sc bash -c "$1" 2>&1) || rc=$?
    printf '%s\0' "$1" "$rc" "$out"
    return "$rc"
}
"""

STAND_INS = r"""
first_command() {
    local consumed=''
    IFS= read -r -N 2 consumed || :
    printf 'read:%s' "$consumed"
}
systemd-run() { printf 'systemd-run'; }
stemd-run() { printf 'stemd-run'; return 127; }
export -f first_command systemd-run stemd-run
"""

# The branch-check/suite.sh read and launch loop, with the stream supplied by
# the test on stdin and the report captured as NUL fields on stdout.
HISTORICAL_LOOP = r"""
W=.
i=0; while IFS= read -r -d '' c; do i=$((i+1)); out=$(cd $W && sc bash -c "$c" 2>&1); rc=$?
    printf '%s\0' "$c" "$rc" "$out"
done
"""

PYTHON_LAUNCHER = r"""
launch_and_report() {
    "$python_executable" -B -c "$1"
}
"""

DESCRIPTOR_PROBE = b"""
import errno
import os
import sys

if os.read(0, 1) != b"":
    sys.exit("stdin was not at EOF")
print("stdin EOF")
try:
    os.fstat(9)
except OSError as error:
    if error.errno != errno.EBADF:
        raise
else:
    sys.exit("FD 9 was open; expected EBADF")
print("FD 9 EBADF")
"""


def run_bash(script, stream, *args):
    return subprocess.run(
        ["bash", "-c", script, "b22-fixture", *args],
        input=stream,
        capture_output=True,
        cwd="/",
        env={"PATH": os.defpath},
        timeout=10,
    )


def run_dispatch(
    stream,
    launcher=SHELL_LAUNCHER,
    *,
    invocation="dispatch_cmds launch_and_report 9<&0",
    source='source "$1"',
    helper=HELPER,
):
    script = f"set -euo pipefail\npython_executable=$2\n{source}\n{launcher}\n{invocation}"
    return run_bash(script, stream, helper, sys.executable)


class SuiteStdinTests(unittest.TestCase):
    def test_historical_stdin_theft_truncates_the_next_launch(self):
        stream = b"first_command\0systemd-run fixture\0"
        launcher = SHELL_LAUNCHER + STAND_INS
        historical = run_bash(launcher + HISTORICAL_LOOP, stream)
        self.assertEqual(historical.returncode, 0, historical.stderr)
        self.assertEqual(
            historical.stdout.split(b"\0"),
            [b"first_command", b"0", b"read:sy", b"stemd-run fixture", b"127", b"stemd-run", b""],
        )

        isolated = run_dispatch(stream, launcher)
        self.assertEqual(isolated.returncode, 0, isolated.stderr)
        self.assertEqual(
            isolated.stdout.split(b"\0"),
            [b"first_command", b"0", b"read:", b"systemd-run fixture", b"0", b"systemd-run", b""],
        )

    def test_preserves_bytes_and_statuses_and_dispatches_the_final_record(self):
        records = (
            b" \tprintf '%s' ' leading\\backslash\xff '; exit 7 \n",
            b"printf '%s' 'second'; exit 23",
            b"",
            b"printf '%s' 'final'\n",
        )
        result = run_dispatch(b"\0".join(records) + b"\0")
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(
            result.stdout.split(b"\0"),
            [
                records[0], b"7", b" leading\\backslash\xff ",
                records[1], b"23", b"second",
                records[2], b"0", b"",
                records[3], b"0", b"final",
                b"",
            ],
        )

    def test_child_requires_stdin_eof_and_ebadf_on_fd_9(self):
        # Unread bytes exist on the caller's stdin when the first child starts.
        stream = DESCRIPTOR_PROBE + b"\0" + DESCRIPTOR_PROBE + b"\0"
        isolated = run_dispatch(stream, PYTHON_LAUNCHER)
        self.assertEqual(isolated.returncode, 0, isolated.stderr)
        self.assertEqual(isolated.stdout, b"stdin EOF\nFD 9 EBADF\n" * 2)

        helper = HELPER.read_bytes()
        self.assertEqual(helper.count(b"9<&-"), 1)
        leaked = run_dispatch(
            stream,
            PYTHON_LAUNCHER,
            source='source <(printf "%s" "$1")',
            helper=helper.replace(b"9<&-", b"", 1),
        )
        self.assertEqual(leaked.returncode, 1, leaked.stderr)
        self.assertEqual(leaked.stdout, b"stdin EOF\n" * 2)
        self.assertEqual(leaked.stderr, b"FD 9 was open; expected EBADF\n" * 2)

    def test_rejects_live_option_and_missing_stream(self):
        launcher = SHELL_LAUNCHER + "\nfunction --live { printf unexpected; }\n"
        cases = (
            ("dispatch_cmds --live 9<&0", b"requires a launcher function"),
            ("dispatch_cmds launch_and_report 9<&-", b"requires the command stream"),
        )
        for invocation, diagnostic in cases:
            with self.subTest(invocation=invocation):
                result = run_dispatch(b"printf unexpected\0", launcher, invocation=invocation)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertIn(diagnostic, result.stderr)

    def test_distinguishes_directory_stream_from_empty_regular_file(self):
        script = r"""
set -euo pipefail
source "$1"
launch_and_report() { printf 'unexpected callback\n'; }
dispatch_cmds launch_and_report 9<"$2"
"""
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            empty = directory / "cmds.bin"
            empty.touch()

            accepted = run_bash(script, b"", HELPER, empty)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertEqual(accepted.stdout, b"")
            self.assertEqual(accepted.stderr, b"")

            rejected = run_bash(script, b"", HELPER, directory)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertEqual(rejected.stdout, b"")
            self.assertIn(b"FD 9 refers to a directory", rejected.stderr)

    def test_rejects_unterminated_record_without_launching_it(self):
        complete = b"printf '%s' complete"
        result = run_dispatch(complete + b"\0printf unexpected")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout.split(b"\0"), [complete, b"0", b"complete", b""])
        self.assertIn(b"without a NUL terminator", result.stderr)
