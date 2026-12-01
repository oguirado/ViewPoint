# SPDX-License-Identifier: AGPL-3.0-only
"""Actionable diagnostics for the local CLI and MCP transports."""

from base64 import b64encode
from hashlib import sha256
import sys

from .catalog import ROOT
from .wire import MAX_LINE_BYTES, digest, encode


FRAME_SAMPLE_BYTES = 1024
RETRY_TIMEOUT_MS = 5000


def frame_request(raw, *, complete):
    """Identify the bytes actually read, including non-UTF-8 input."""
    return {
        "frame_prefix_base64": b64encode(raw[:FRAME_SAMPLE_BYTES]).decode("ascii"),
        "observed_bytes": len(raw),
        "observed_sha256": sha256(raw).hexdigest(),
        "complete_frame": complete,
    }


def refusal(catalog, transport, request, predicate, code, *, selector=None, frame=None):
    evidence = {"code": code, "original_request_sha256": digest(request),
                "catalog_sha256": digest(catalog.table)}
    action = {"argv": [sys.executable, "-B", "-m", "video_rea.expose.cli", "list"],
              "cwd": str(ROOT)}
    condition = "catalog_lists_available_selectors"
    if isinstance(selector, str) and selector in catalog.rows:
        row = catalog.rows[selector]
        evidence.update(selector=selector, args_schema=row["args_schema"],
                        args_schema_sha256=row["args_schema_sha256"])
        action["argv"][-1:] = ["describe", "--", selector]
        condition = "catalog_describes_requested_selector"
    if frame is not None:
        evidence.update(max_frame_bytes=MAX_LINE_BYTES, newline_required=True,
                        session_closed=frame == "closed")
        action["argv"][-2:] = ["video_rea.expose.mcp"]
        action["stdin"] = encode({"jsonrpc": "2.0", "id": "r34-reopen",
                                  "method": "tools/list"}).decode("ascii")
        condition = "fresh_stdio_session_lists_tools"
    return {
        "producer": f"video_rea.expose.{transport}",
        "failed_predicate": predicate,
        "original_request": request,
        "evidence": evidence,
        "retry_condition": {"predicate": condition, "timeout_ms": RETRY_TIMEOUT_MS,
                            "max_attempts": 1},
        "next_action": action,
    }
