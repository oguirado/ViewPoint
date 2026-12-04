#!/usr/bin/python3
"""Read-only preflight for the pinned Scaler B5 deployment."""

import argparse
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import time


def _real_user_home():
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:
        return Path.home()


UNIT = "vp-fcbootl-next.service"
# Tools names the running revision and the enrolled JCS profile in the publication.
LEGACY_REL3_REVISION = "1a821c2bd168743859cfa44d6f25758748b7f865"
REL3_REVISION = "6b84c9f3f4f11b7234b4c911d5ffa8d6efb349b0"
TOOLS_REVISION = REL3_REVISION
LEGACY_RAW_DESK_PROFILE_SHA256 = "eddbcd50f956b0c243bfe43f31b8ae851cc69dd282be56c0d2f72f920c04fbdf"
DESK_PROFILE_SHA256 = "3e89a2776149e955d5395a3beb635917c2b04256598750b7420ec2a054db5895"
LEDGER_LIMIT = 64 * 1024 * 1024
LEDGER_CHUNK = 64 * 1024
LEDGER_DELIMITER = re.compile(rb"[\r\n]")
FALLBACK_MAIN_REVISION = "d8108ccc63606fb6057a9b958e86f5f1e0889286"
MAIN_REGISTRY = _real_user_home() / ".local/share/metaviewer/capsules/arm64/setup.json"
ADAPTER_MAP = "components/vp-direct/schemas/adapter_ops.json"
OPERATIONS = ("add", "stop")
INVOCATION_ID = re.compile(r"[0-9a-f]{32}")
# Qualified Tools revisions exporting begin_desk_launch and register_desk_launch on the socket.
LAUNCH_FENCE_REVISIONS = frozenset({
    "6b84c9f3f4f11b7234b4c911d5ffa8d6efb349b0",
    "8a00cea74ce8bdd4032d0bc30b86c0c076221208",
})
# A starting service, an unpublished READY or a restart race clears by itself.
TRANSIENT = {"TOOLS_NEXT_NOT_READY", "TOOLS_NEXT_READY_RECORD_ABSENT", "TOOLS_NEXT_INVOCATION_CHANGED"}
RETRY_AFTER = 5

REQUIRED_EVIDENCE = {
    "TOOLS_NEXT_NOT_READY": ("Tools", "Start the next service and publish its private socket."),
    "TOOLS_NEXT_SOCKET_UNSAFE": ("Tools", "Publish a same-user socket in mode 0600."),
    "TOOLS_NEXT_READY_RECORD_ABSENT": (
        "Tools", "Publish desk READY for the active invocation, pinned revision and registered profile."
    ),
    "TOOLS_NEXT_PIN_MISMATCH": ("MAIN", "Refresh the pinned Tools revision after Tools publishes a new one."),
    "TOOLS_NEXT_INVOCATION_CHANGED": ("Tools", "Publish READY for the replacement service and socket."),
    "LIVE_LINES_INVALID": ("ledger owner", "Provide a valid LIVE_LINES ledger from the owning front."),
    "MAIN_REGISTRATION_UNVERIFIED": ("MAIN", "Provide the registered ARM64 revision and its adapter operation map."),
    "op_unbound": ("MAIN", "Register a successor with bound vp_capsule_call.add and vp_capsule_call.stop."),
    "TOOLS_DESK_AUTHORITY_UNAVAILABLE": ("Tools", "Publish a qualified service revision with desk capacity, QEMU cutover and an independent lifecycle fence."),
}


def default_socket():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "viewpoint-tools/fcbootl-next.sock"


def regular_file(path, encoding="utf-8"):
    def open_readonly(name, flags):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError("Expected a regular file")
        return fd

    # No encoding reads bytes: a row no text codec accepts belongs to another front too.
    return open(path, "r" if encoding else "rb", encoding=encoding, opener=open_readonly)


def main_revision():
    root = Path(__file__).resolve().parents[2]
    for candidate in (root / "runtime.manifest.json", root.parent / "runtime.manifest.json"):
        try:
            with regular_file(candidate) as source:
                value = json.load(source)
            revision = value["source_commit"]
            if value.get("schema") == "metaviewer.operator-runtime/v1" and re.fullmatch(r"[0-9a-f]{40}", revision):
                return revision
        except FileNotFoundError:
            continue
        except (OSError, KeyError, ValueError, TypeError):
            return None
    try:
        out = subprocess.run(
            ["/usr/bin/git", "-C", str(root), "rev-parse", "HEAD"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False,
        )
        head = out.stdout.strip()
        if out.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", head):
            return head
    except OSError:
        pass
    return FALLBACK_MAIN_REVISION


MAIN_REVISION = main_revision()


def active_invocation(unit=None):
    """Return the active InvocationID and the wall time in ns at which its unit became active."""
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "--user", "show", "--property=ActiveState",
             "--property=InvocationID", "--property=ActiveEnterTimestampMonotonic", unit or UNIT],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return None
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    invocation = fields.get("InvocationID", "")
    if (result.returncode or fields.get("ActiveState") != "active"
            or not INVOCATION_ID.fullmatch(invocation) or invocation == "0" * 32):
        return None
    try:
        # systemd reports this clock in microseconds since boot.
        entered = (int(fields["ActiveEnterTimestampMonotonic"]) * 1000
                   + time.clock_gettime_ns(time.CLOCK_REALTIME) - time.clock_gettime_ns(time.CLOCK_MONOTONIC))
    except (KeyError, ValueError):
        return None
    return invocation, entered


def check_socket(path):
    try:
        info = path.lstat()
    except OSError:
        return None, ("TOOLS_NEXT_NOT_READY", "The Tools next socket is unavailable.")
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600):
        return None, ("TOOLS_NEXT_SOCKET_UNSAFE", "The Tools next socket must be owned by this user in mode 0600.")
    return (info.st_dev, info.st_ino, info.st_ctime_ns), None


def succeeded(record):
    """Tools publishes rc as a number or as the string "0"."""
    rc = record.get("rc")
    if type(rc) is int:
        return rc == 0
    return type(rc) is str and rc == "0"


def _ledger_records(source, end, *, include_tail, skip_oversized, limit=None):
    """Frame CR, LF and CRLF records without buffering an oversized record."""
    bound = LEDGER_LIMIT if limit is None else limit
    remaining = end - source.tell()
    pending = bytearray()
    while remaining > 0:
        size = min(remaining, LEDGER_CHUNK)
        chunk = source.read(size)
        if len(chunk) != size:
            raise ValueError("LIVE_LINES was truncated during the scan.")
        remaining -= size
        parts = LEDGER_DELIMITER.split(chunk)
        tail = parts.pop()
        for part in parts:
            if pending is not None:
                # Count the delimiter against the bound. The second byte of CRLF frames an empty row.
                if len(pending) + len(part) < bound:
                    pending.extend(part)
                    if pending:
                        yield pending
                elif not skip_oversized:
                    raise ValueError("A LIVE_LINES record exceeds the read bound.")
            pending = bytearray()
        if pending is not None:
            if len(pending) + len(tail) <= bound:
                pending.extend(tail)
            elif skip_oversized:
                pending = None
            else:
                raise ValueError("A LIVE_LINES record exceeds the read bound.")
    if include_tail and pending:
        yield pending


def ledger_rows(source, decode_record=json.loads, *, include_tail=False, skip_oversized=False, end=None, limit=None):
    """Read complete rows from a ledger snapshot. Authority reads reject oversized rows."""
    if end is None:
        end = os.fstat(source.fileno()).st_size
    for line in _ledger_records(source, end, include_tail=include_tail, skip_oversized=skip_oversized, limit=limit):
        try:
            row = decode_record(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict):
            yield row


def ledger_publication(path, endpoint):
    """Read the latest complete Tools publication for this socket."""
    latest = None
    try:
        with regular_file(path, encoding=None) as source:
            for row in ledger_rows(source):
                if (row.get("front") == "Tools" and row.get("what") == "fcbootl-next"
                        and row.get("socket") == str(endpoint) and row.get("event") in ("READY", "HOLD")):
                    latest = row
    except (OSError, ValueError):
        return None, ("LIVE_LINES_INVALID", "Cannot verify LIVE_LINES.")
    return latest, None


def check_ledger(path, endpoint, invocation):
    """Require the current desk publication to bind this socket, invocation and profile."""
    latest, problem = ledger_publication(path, endpoint)
    if problem:
        return problem
    if latest and latest["event"] == "HOLD":
        return "TOOLS_DESK_AUTHORITY_UNAVAILABLE", "Tools has placed this desk service on HOLD."
    if latest and isinstance(latest.get("revision"), str) and latest["revision"] != TOOLS_REVISION:
        return ("TOOLS_NEXT_PIN_MISMATCH",
                f"The latest Tools publication does not name pinned revision {TOOLS_REVISION[:8]}.")
    if (not latest or latest.get("revision") != TOOLS_REVISION
            or latest.get("unit") != UNIT.removesuffix(".service") or latest.get("desk") is not True
            or not invocation or latest.get("invocation_id") != invocation
            or not isinstance(latest.get("profiles"), list) or DESK_PROFILE_SHA256 not in latest["profiles"]
            or ("rc" in latest and not succeeded(latest))):
        return ("TOOLS_NEXT_READY_RECORD_ABSENT",
                "LIVE_LINES has no desk READY for the active Tools invocation and registered profile.")
    return None


def early_release_advertised(live_lines, endpoint):
    """Check whether the active REL3 service advertises desk-release."""
    if TOOLS_REVISION != REL3_REVISION and TOOLS_REVISION not in LAUNCH_FENCE_REVISIONS:
        return False
    identity, problem = check_socket(endpoint)
    service = active_invocation() if not problem else None
    if not service:
        return False
    latest, problem = ledger_publication(live_lines, endpoint)
    if (problem or not latest or latest.get("desk_unclaimed_early_release") is not True
            or latest.get("revision") != TOOLS_REVISION or latest.get("invocation_id") != service[0]
            or latest.get("unit") != UNIT.removesuffix(".service")):
        return False
    current = active_invocation()
    return bool(current and current[0] == service[0] and check_socket(endpoint)[0] == identity
                and ledger_publication(live_lines, endpoint) == (latest, None))


def check_binding(registry):
    try:
        with regular_file(registry) as source:
            registration = json.load(source)
        root = Path(registration["source_root"])
        if MAIN_REVISION is None or registration["source_commit"] != MAIN_REVISION or not root.is_absolute():
            raise ValueError("Source registration differs from the pin")
        with regular_file(root / ADAPTER_MAP) as source:
            operations = json.load(source)["vp_capsule_call"]["ops"]
        unbound = [f"vp_capsule_call.{op}" for op in OPERATIONS
                   if operations[op]["supported"] is not True or operations[op]["binding"]["kind"] == "none"]
    except (OSError, KeyError, TypeError, ValueError):
        return "MAIN_REGISTRATION_UNVERIFIED", "Cannot verify the registered successor's desk bindings."
    if unbound:
        return "op_unbound", f"The registered successor leaves {', '.join(unbound)} unbound."
    return None


def check_tools(live_lines, endpoint):
    if TOOLS_REVISION not in LAUNCH_FENCE_REVISIONS:
        return ("TOOLS_DESK_AUTHORITY_UNAVAILABLE",
                "The pinned Tools revision lacks a replayable desk launch fence on its socket.")
    identity, socket_problem = check_socket(endpoint)
    if socket_problem:
        return socket_problem
    service = active_invocation()
    if not service:
        return "TOOLS_NEXT_NOT_READY", "The Tools next service has no verifiable active invocation."
    ledger_problem = check_ledger(live_lines, endpoint, service[0])
    if ledger_problem:
        return ledger_problem
    current = active_invocation()
    if not current or current[0] != service[0] or check_socket(endpoint)[0] != identity:
        return "TOOLS_NEXT_INVOCATION_CHANGED", "The Tools invocation or socket changed during preflight."
    return None


def blockers(live_lines, registry=None, endpoint=None):
    endpoint = default_socket() if endpoint is None else Path(endpoint)
    registry = MAIN_REGISTRY if registry is None else registry
    tools_problem = check_tools(live_lines, endpoint)
    if tools_problem:
        yield tools_problem
    binding_problem = check_binding(registry)
    if binding_problem:
        yield binding_problem


def scoped(*arguments):
    return ["systemd-run", "--user", "--scope", "--slice=newton-ia.slice",
            "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G",
            "env", "-u", "DISPLAY", "-u", "WAYLAND_DISPLAY", "taskset", "-c", "0-15",
            str(Path(__file__).resolve()), *arguments]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check the pinned deployment without sending Tools requests.")
    mode.add_argument("--handoff", action="store_true", help="Refuse with the evidence each owning front must publish.")
    parser.add_argument("--live-lines", required=True, type=Path)
    parser.add_argument("--socket", type=Path, help="Tools next socket; default: this user's runtime directory")
    args = parser.parse_args()
    live_lines = args.live_lines.absolute()
    endpoint = default_socket() if args.socket is None else args.socket.absolute()
    arguments = ["--live-lines", str(live_lines)]
    if args.socket is not None:
        arguments += ["--socket", str(endpoint)]
    checks = [{"code": code, "reason": reason} for code, reason in blockers(live_lines, endpoint=endpoint)]
    result = {
        "unit": "LIVEDRV-B5",
        "tools_revision": TOOLS_REVISION, "main_revision": MAIN_REVISION,
        "tools_socket": str(endpoint), "live_lines": str(live_lines),
    }
    durable = [check for check in checks if check["code"] not in TRANSIENT]
    if args.handoff:
        if not durable:
            # Nothing needs another front: resume the lane, now or after a retry.
            argv, scope = scoped("--check", *arguments), "current_lane"
            retry_after = RETRY_AFTER if checks else None
        else:
            argv, scope, retry_after = scoped("--check", *arguments), "after_required_evidence", None
        required_changes = [{**check, "owner": REQUIRED_EVIDENCE[check["code"]][0],
                             "required_evidence": REQUIRED_EVIDENCE[check["code"]][1]} for check in checks]
        print(json.dumps({
            **result, "outcome": "ready" if not checks else "refused", **(durable or checks or [{"code": None, "reason": None}])[0],
            "status": "unblocked" if not checks else "blocked", "required_changes": required_changes,
            "retry_after": retry_after, "next_command": {"argv": argv, "scope": scope},
        }))
        return int(bool(checks))
    if not checks:
        print(json.dumps({**result, "outcome": "ready", "blockers": []}))
        return 0
    argv = scoped("--handoff" if durable else "--check", *arguments)
    print(json.dumps({
        **result, "outcome": "refused", **(durable or checks)[0], "blockers": checks,
        "retry_after": None if durable else RETRY_AFTER,
        "next_command": {"argv": argv, "scope": "current_lane"},
    }))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
