# SPDX-License-Identifier: AGPL-3.0-only
"""Observe fixture child I/O independently of the CLI and MCP responses."""

import json
import os
import sys


def install(fd):
    def record(kind, **fields):
        os.write(fd, (json.dumps({"kind": kind, **fields}) + "\n").encode())

    def observe(event, args):
        if event == "builtins.input":
            record("prompt", text=str(args[0])[:256])
            record("wait", source="stdin")
        if (event in {"open", "os.open"} and
                args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            record("unexpected_effect", operation=event)
            raise PermissionError("fixture child attempted a file write")
        if event.startswith("socket.") or event in {
            "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty",
            "os.mkdir", "os.rmdir", "os.remove", "os.rename", "os.link", "os.symlink",
            "os.chmod", "os.chown", "os.truncate", "os.utime", "os.kill", "os.killpg",
        }:
            record("unexpected_effect", operation=event)
            raise PermissionError("fixture child attempted an external effect")

    sys.addaudithook(observe)
    record("probe_ready")


if "REA_R34_OBSERVER_FD" in os.environ:
    install(int(os.environ.pop("REA_R34_OBSERVER_FD")))
