# SPDX-License-Identifier: AGPL-3.0-only
"""Run the assigned codefacts fixtures as an ordinary user with sockets limited to AF_UNIX."""

import ctypes as c
import errno
import os
from pathlib import Path
import socket
import subprocess
import sys


class Argument(c.Structure):
    _fields_ = [("index", c.c_uint), ("op", c.c_int), ("value", c.c_uint64), ("unused", c.c_uint64)]


def install_offline_filter():
    # The SLOT_EXACT_BINDING_B2 filter from 96368d184 applies to both children.
    seccomp = c.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.restype = c.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    seccomp.seccomp_rule_add_array.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint, c.POINTER(Argument)]
    seccomp.seccomp_load.argtypes = [c.c_void_p]
    seccomp.seccomp_release.argtypes = [c.c_void_p]
    socket_call = seccomp.seccomp_syscall_resolve_name(b"socket")
    context = seccomp.seccomp_init(0x7FFF0000)
    if not context:
        raise SystemExit("cannot prepare offline socket filter")
    try:
        if socket_call < 0:
            raise SystemExit("cannot resolve socket syscall for offline filter")
        except_unix = Argument(0, 1, socket.AF_UNIX, 0)
        deny = 0x00050000 | errno.EAFNOSUPPORT
        if (seccomp.seccomp_rule_add_array(context, deny, socket_call, 1, c.byref(except_unix))
                or seccomp.seccomp_load(context)):
            raise SystemExit("cannot install offline socket filter")
    finally:
        seccomp.seccomp_release(context)
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            handle = socket.socket(family)
        except OSError as error:
            if error.errno != errno.EAFNOSUPPORT:
                raise
        else:
            handle.close()
            raise SystemExit("offline socket filter did not deny internet sockets")
    socket.socket(socket.AF_UNIX).close()


def main():
    if os.getuid() == 0 or os.getuid() != os.geteuid():
        raise SystemExit("the offline runner requires an ordinary UID")
    install_offline_filter()
    print("Offline socket filter PASS (AF_INET and AF_INET6 denied, AF_UNIX retained)", flush=True)

    checkout = Path(__file__).resolve().parents[5]
    env = os.environ.copy()
    env.pop("RF_V_PUBLIC_EVIDENCE", None)
    stages = (
        ("protected handoff and lineage", [
            sys.executable, "-IB", "components/video-rea/slot_host/retention_fixture/run.py",
            "--workspace", "/home/OPERATOR/.local/state/rea-retention",
            "factory.re_factory.codefacts.test_q1_handoff", "factory.re_factory.codefacts.test_lineage",
        ], env),
        ("codefacts baseline", [
            sys.executable, "-B", "-m", "unittest", "-v", "factory.re_factory.codefacts.test_codefacts",
        ], {**env, "PYTHONPATH": "components/video-rea"}),
    )
    first_failure = 0
    for stage, command, child_env in stages:
        try:
            subprocess.run(command, cwd=checkout, env=child_env, check=True)
        except subprocess.CalledProcessError as error:
            if not first_failure:
                first_failure = error.returncode if error.returncode > 0 else 128 - error.returncode
                print(f"First failed stage: {stage} (exit {first_failure})", file=sys.stderr, flush=True)
    return first_failure


if __name__ == "__main__":
    raise SystemExit(main())
