# SPDX-License-Identifier: AGPL-3.0-only
"""Launch the component's CLI and MCP entry points under PID namespace supervision."""

import os
from pathlib import Path
import subprocess
import sys
from unittest import SkipTest

from source.proc import ChildError, require_namespace


SCOPED_COMMAND = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 "
    "-- bash components/video-rea/video_rea/expose/tests/run_scoped.sh"
)


def require_fixture_namespace():
    if "AF_PROC_BACKEND" not in os.environ and "AF_PROC_PIDNS_PROC" not in os.environ:
        raise SkipTest(f"PID namespace required. From the repo root run `{SCOPED_COMMAND}`.")
    require_namespace()


def run_module(name, *args, stdin=""):
    if name not in {"cli", "mcp"}:
        raise ValueError("unexpected exposure module")
    try:
        require_namespace()
    except ChildError as exc:
        raise RuntimeError(f"{exc}; run video_rea/expose/tests/run_scoped.sh under the declared scope") from exc
    return subprocess.run(
        [sys.executable, "-B", "-m", f"video_rea.expose.{name}", *args],
        cwd=Path(__file__).resolve().parents[3], input=stdin,
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )
