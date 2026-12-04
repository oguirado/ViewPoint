"""Closed command client for MetaViewer core admission.

[TARGET, unit decision] Default CLI verbs use v0.2 and trusted MV_CORE_CONFIG
(or --config) registration. --v02 is a compatibility spelling of that path.
Proposal files contain action_proposal/v0.2 bodies, never legacy envelopes.
[TARGET, unit decision] List exposes the existing single-page tool protocol:
--limit is required and --cursor is optional; no implicit page size is chosen.
[TARGET, unit decision] record-start and record-stop take --json-arg holding a
record_request/v0.2 body and preflight-validate disk destination fields locally.
In a headless-only launch, headless takes a scoped vp.control.req/v1 file.

This module is an untrusted caller: it validates every flag, input byte and
core reply, and leaves admission, ownership and replay decisions to the core.

The core owns admission and verification. Missing focus/input evidence remains
a verification refusal; receiving a receipt alone never fabricates that proof.
"""

import argparse
from functools import cache
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
from collections.abc import Callable, Sequence

from .obsstamps import ENABLED as _OBS_STAMPS_ENABLED

_ENVELOPE_SCHEMA = "envelope/v0.1"
_PROPOSAL_SCHEMA = "action_proposal/v0.1"
_VERDICT_SCHEMA = "action_verdict/v0.1"
_PROPOSAL_FAMILY = "action_proposal/"
_VERDICT_FAMILY = "action_verdict/"
_RUNTIME_PARTS = ("metaviewer", "core.sock")
_INT_PATTERN = re.compile(r"[1-9][0-9]*")
_MAX_INT_DIGITS = 10
_HEADLESS_TOOL = "vp_headless_call"
_HEADLESS_VERB = "headless"
_CAPSULE_TOOL = "vp_capsule_call"
_CAPSULE_VERB = "capsule"
_DESK_VERBS = {"capsule": _CAPSULE_TOOL, "guest": "vp_guest_call", "capture": "vp_capture_call"}
_DESK_EXISTING_RUN_OPS = {"stop", "focus", "input", "guest_frame", "role_switch"}
_HEADLESS_REGISTRY = "0529f9d7f46b70c103f45a8f141df84dfa8a61e950be43ac2edff9c13b166b1c"
_REFUSAL_TEXT = {
    "usage_error": "invalid command line",
    "input_error": "invalid input file",
    "schema_error": "schema validation failed",
    "unknown_version": "unknown contract version",
    "endpoint_error": "invalid endpoint",
    "transport_unavailable": "transport unavailable",
    "transport_error": "transport error",
    "timeout": "request timed out",
    "unexpected_reply": "unexpected reply",
    "unsupported_operation": "unsupported operation",
}


class _UsageParser(argparse.ArgumentParser):
    """Parser whose diagnostics never echo caller input."""

    def error(self, message):
        if getattr(self, "desk_command", False):
            self.exit(_capsule_r34_refuse("usage_error"))
        _refuse("usage_error")
        self.exit(2)


class _OnceAction(argparse.Action):
    """Reject a repeated flag instead of letting the last value win."""

    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_flags", None)
        if seen is None:
            seen = set()
            setattr(namespace, "_seen_flags", seen)
        if self.dest in seen:
            parser.error("duplicate option")
        seen.add(self.dest)
        setattr(namespace, self.dest, values)


def _positive_int(text):
    """Parse a canonical positive base-ten CLI integer with a length rail."""
    if (not isinstance(text, str) or len(text) > _MAX_INT_DIGITS
            or _INT_PATTERN.fullmatch(text) is None):
        raise ValueError("not a canonical positive integer")
    return int(text)


def _build_legacy_parser() -> argparse.ArgumentParser:
    """Build the closed mvctl parser (propose plus reserved observe)."""
    parser = _UsageParser(
        prog="mvctl",
        description="Submit one v0.1 envelope to the core and print its verdict.",
        allow_abbrev=False,
        exit_on_error=True,
    )
    commands = parser.add_subparsers(dest="command", required=True,
                                     metavar="command")
    propose = commands.add_parser(
        "propose",
        help="send the envelope stored in a file",
        allow_abbrev=False,
        exit_on_error=True,
    )
    propose.add_argument("--json-arg", required=True, action=_OnceAction,
                         default=None, metavar="FILE",
                         help="file holding exactly one envelope/v0.1")
    propose.add_argument("--timeout-ms", required=True, action=_OnceAction,
                         type=_positive_int, default=None, metavar="N",
                         help="deadline in milliseconds")
    propose.add_argument("--max-line-bytes", required=True, action=_OnceAction,
                         type=_positive_int, default=None, metavar="N",
                         help="cap for the outbound frame in bytes")
    propose.add_argument("--max-reply-bytes", required=True, action=_OnceAction,
                         type=_positive_int, default=None, metavar="N",
                         help="cap for the inbound frame in bytes")
    propose.add_argument("--socket", required=False, action=_OnceAction,
                         default=None, metavar="PATH",
                         help="absolute core socket path")
    commands.add_parser(
        "observe",
        help="reserved skeleton entry",
        allow_abbrev=False,
        exit_on_error=True,
    )
    return parser


def _refuse(code):
    """Write one fixed refusal record to stderr; stdout stays empty."""
    # The v0.2 hello pin failure has no legacy command equivalent.
    text = ("trusted component pins do not match" if code == "version"
            else _REFUSAL_TEXT[code])
    record = {"verdict": "refuse", "code": code, "error": text}
    print(json.dumps(record, separators=(",", ":"), allow_nan=False),
          file=sys.stderr)


def _reject_duplicate_key(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate object key")
        obj[key] = value
    return obj


def _reject_constant(text):
    raise ValueError("non-finite constant")


def _checked_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def _read_request(path, cap):
    """Read exactly one strict JSON object bounded by cap bytes."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(cap + 1)
    except OSError:
        raise ValueError("unreadable input") from None
    if len(data) > cap:
        raise ValueError("input over cap") from None
    try:
        text = data.decode("utf-8")
    except (ValueError, UnicodeError):
        raise ValueError("input is not strict UTF-8") from None
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_key,
            parse_constant=_reject_constant,
            parse_float=_checked_float,
        )
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("input is not one JSON object") from None
    if not isinstance(value, dict):
        raise ValueError("input is not one JSON object")
    return value


def _resolve_endpoint(explicit):
    """Return the socket path, or (None, refusal code) when unusable."""
    if explicit is not None:
        if not os.path.isabs(explicit):
            return None, "usage_error"
        return explicit, None
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not runtime:
        return None, "endpoint_error"
    return os.path.join(runtime, *_RUNTIME_PARTS), None


def _client_refusal(error, phase):
    """Map a transport failure to a refusal code without echoing detail."""
    code = getattr(error, "code", None)
    if code == "timeout" or isinstance(error, TimeoutError):
        return "timeout"
    if code == "unknown_version":
        return "unknown_version"
    if code == "version":
        return "version"
    if code in ("schema", "bad_shape"):
        return "schema_error"
    if code == "UNAVAILABLE":
        return "transport_unavailable"
    if code == "NOT_FOUND":
        return "endpoint_error"
    if code in ("length", "PROTOCOL"):
        return "transport_error"
    if isinstance(error, (AttributeError, TypeError)):
        return "transport_unavailable"
    if isinstance(error, (FileNotFoundError, NotADirectoryError,
                           PermissionError)):
        return "endpoint_error"
    if code == "socket" or isinstance(
            error, (ConnectionError, OSError, EOFError, ValueError,
                    UnicodeError)):
        if isinstance(error, (ValueError, UnicodeError)) and code != "socket":
            # Connect-phase value failures describe the endpoint, while
            # call-phase value failures describe the received frame.
            return "endpoint_error" if phase == "connect" else "schema_error"
        return "endpoint_error" if phase == "connect" else "transport_error"
    return "transport_error"


def _check_request_head(request):
    """Route the request by discriminator before full validation."""
    schema = request.get("schema")
    if schema == _ENVELOPE_SCHEMA:
        body = request.get("body")
        nested = body.get("schema") if isinstance(body, dict) else None
        if (isinstance(nested, str) and nested != _PROPOSAL_SCHEMA
                and nested.startswith(_PROPOSAL_FAMILY)):
            return "unknown_version"
        return None
    if schema == _PROPOSAL_SCHEMA:
        return "input_error"
    if isinstance(schema, str):
        return "unknown_version"
    return "schema_error"


def _is_proposal_request(validated):
    """Check the validated request shape propose is allowed to send."""
    body = validated.get("body")
    frm = validated.get("from")
    to = validated.get("to")
    return (
        isinstance(body, dict)
        and body.get("schema") == _PROPOSAL_SCHEMA
        and isinstance(frm, dict)
        and isinstance(to, dict)
        and frm.get("component") == "agent"
        and to.get("component") == "core"
    )


def _matches_request(checked_reply, verdict, checked_request):
    """Check the reply answers this request (no retry or consume loop)."""
    want_from = checked_request.get("from")
    want_to = checked_request.get("to")
    want_body = checked_request.get("body")
    got_from = checked_reply.get("from")
    got_to = checked_reply.get("to")
    return (
        isinstance(got_from, dict)
        and isinstance(got_to, dict)
        and isinstance(want_from, dict)
        and isinstance(want_to, dict)
        and isinstance(want_body, dict)
        and got_from.get("component") == "core"
        and got_to.get("component") == "agent"
        and got_from.get("instance") == want_to.get("instance")
        and got_to.get("instance") == want_from.get("instance")
        and checked_reply.get("session_id") == checked_request.get("session_id")
        and verdict.get("proposal_id") == want_body.get("proposal_id")
    )


def _run_legacy(argv: Sequence[str] | None = None,
        send: Callable[[dict], dict] | None = None) -> int:
    """Parse argv, send one envelope, print one verdict; return 0, 1 or 2."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "observe":
        _refuse("unsupported_operation")
        return 2
    parser = _build_legacy_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as done:
        return done.code if isinstance(done.code, int) else 2
    if args.command == "observe":
        _refuse("unsupported_operation")
        return 2
    try:
        from .client import ClientError, CoreClient
        from .envelope import EnvelopeError, validate_envelope
    except ImportError:
        _refuse("transport_unavailable")
        return 2
    endpoint, failure = _resolve_endpoint(args.socket)
    if failure is not None:
        _refuse(failure)
        return 2
    try:
        request = _read_request(args.json_arg, args.max_line_bytes)
    except (ValueError, UnicodeError, RecursionError):
        _refuse("input_error")
        return 2
    failure = _check_request_head(request)
    if failure is not None:
        _refuse(failure)
        return 2
    try:
        checked_request = validate_envelope(request)
    except EnvelopeError as err:
        _refuse("unknown_version"
                if err.code == "unknown_version" else "schema_error")
        return 2
    except (ValueError, TypeError):
        _refuse("schema_error")
        return 2
    if not isinstance(checked_request, dict) or not _is_proposal_request(
            checked_request):
        _refuse("schema_error")
        return 2
    if send is not None:
        try:
            reply = send(checked_request)
        except (ClientError, TimeoutError, ConnectionError, OSError, EOFError,
                ValueError, UnicodeError, AttributeError, TypeError,
                RuntimeError) as err:
            _refuse(_client_refusal(err, "call"))
            return 2
    else:
        try:
            client = CoreClient(
                endpoint,
                timeout_s=args.timeout_ms / 1000,
                max_line_bytes=args.max_line_bytes,
                max_reply_bytes=args.max_reply_bytes,
            )
        except (ClientError, TimeoutError, ConnectionError, OSError, EOFError,
                ValueError, UnicodeError, AttributeError, TypeError) as err:
            _refuse(_client_refusal(err, "connect"))
            return 2
        try:
            with client as active:
                if checked_request.get("seq") != active.next_seq:
                    _refuse("input_error")
                    return 2
                try:
                    reply = active.call(checked_request)
                except (ClientError, TimeoutError, ConnectionError, OSError,
                        EOFError, ValueError, UnicodeError, AttributeError,
                        TypeError) as err:
                    _refuse(_client_refusal(err, "call"))
                    return 2
        except (ClientError, TimeoutError, ConnectionError, OSError, EOFError,
                ValueError, UnicodeError, AttributeError, TypeError) as err:
            _refuse(_client_refusal(err, "connect"))
            return 2
    if not isinstance(reply, dict):
        _refuse("schema_error")
        return 2
    schema = reply.get("schema")
    if schema != _ENVELOPE_SCHEMA:
        _refuse("unknown_version"
                if isinstance(schema, str) else "schema_error")
        return 2
    body = reply.get("body")
    nested = body.get("schema") if isinstance(body, dict) else None
    if (isinstance(nested, str) and nested != _VERDICT_SCHEMA
            and nested.startswith(_VERDICT_FAMILY)):
        _refuse("unknown_version")
        return 2
    try:
        checked_reply = validate_envelope(reply)
    except EnvelopeError as err:
        _refuse("unknown_version"
                if err.code == "unknown_version" else "schema_error")
        return 2
    except (ValueError, TypeError):
        _refuse("schema_error")
        return 2
    if not isinstance(checked_reply, dict):
        _refuse("schema_error")
        return 2
    verdict = checked_reply.get("body")
    if (not isinstance(verdict, dict)
            or verdict.get("schema") != _VERDICT_SCHEMA):
        _refuse("unexpected_reply")
        return 2
    if not _matches_request(checked_reply, verdict, checked_request):
        _refuse("unexpected_reply")
        return 2
    try:
        payload = json.dumps(checked_reply, separators=(",", ":"),
                             allow_nan=False)
    except (ValueError, TypeError):
        _refuse("schema_error")
        return 2
    if verdict.get("decision") == "admitted":
        print(payload, file=sys.stdout)
        return 0
    if verdict.get("decision") == "refused":
        print(payload, file=sys.stdout)
        return 1
    _refuse("schema_error")
    return 2


def build_parser() -> argparse.ArgumentParser:
    """Build the default closed v0.2 tool parser."""
    parser = _UsageParser(prog="mvctl", allow_abbrev=False)
    parser.add_argument("--config", action=_OnceAction, default=os.environ.get("MV_CORE_CONFIG"))
    parser.add_argument("command", choices=("observe", "list", "propose", "wait-verify",
                                            "record-start", "record-stop", _HEADLESS_VERB, *_DESK_VERBS))
    for flag in ("socket", "session-id", "agent-instance", "core-instance"):
        parser.add_argument("--" + flag, required=True, action=_OnceAction)
    for flag in ("timeout-ms", "max-line-bytes", "max-reply-bytes"):
        parser.add_argument("--" + flag, required=True, action=_OnceAction,
                            type=_positive_int)
    for flag in ("surface-id", "proposal-id", "json-arg", "cursor"):
        parser.add_argument("--" + flag, action=_OnceAction)
    parser.add_argument("--limit", action=_OnceAction, type=_positive_int)
    parser.add_argument("--dry-run", action=_OnceAction, nargs=0)
    return parser


def _headless_refuse(code):
    print(json.dumps({"code": code}, separators=(",", ":")))
    return 2


def _headless_scope(args, endpoint, payload):
    """Verify the explicit caller scope against host-provisioned launch inputs."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    config = os.environ.get("MV_CORE_CONFIG")
    if (os.environ.get("MV_HEADLESS_ONLY") != "1" or not runtime or not config
            or not os.path.isabs(runtime) or not os.path.isabs(config)):
        return "SCOPE_REQUIRED"
    if endpoint != os.path.join(runtime, *_RUNTIME_PARTS) or args.config != config:
        return "ENDPOINT_MISMATCH"
    if not 1 <= args.timeout_ms <= 60_000:
        return "usage_error"
    return _headless_identity(payload.get("context"), args.session_id, args.agent_instance)


def _headless_identity(context, session_id, agent_instance):
    if not isinstance(context, dict) or not context.get("session_id"):
        return "SCOPE_REQUIRED"
    if context["session_id"] != session_id:
        return "SESSION_MISMATCH"
    if context.get("caller") != "agent" or context.get("agent_instance") != agent_instance:
        return "OWNER"
    if set(context) != {"session_id", "caller", "agent_instance"}:
        return "unsupported_scope"
    return None


@cache
def _import_headless_control():
    """Load the frozen ViewPoint control contracts from the source checkout."""
    component = Path(__file__).resolve().parents[2] / "components" / "vp-direct"
    sys.path.insert(0, str(component))
    try:
        from control.adapters_core import NativeCoreTransport
        from control.core import control
    finally:
        sys.path.pop(0)
    return control, NativeCoreTransport


@cache
def _import_capsule_control():
    """Load the frozen ViewPoint capsule dispatcher, transport, and desk refusal projection."""
    component = Path(__file__).resolve().parents[2] / "components" / "vp-direct"
    sys.path.insert(0, str(component))
    try:
        from control.adapters_core import NativeCoreTransport, build_bindings
        from control.core import control
        from expose.cli import TransportBinding
        from expose.desk_refusal import desk_refusal
    finally:
        sys.path.pop(0)
    return control, NativeCoreTransport, build_bindings, TransportBinding, desk_refusal


def _capsule_scope(args, endpoint, payload):
    """Verify the explicit caller scope and desk owner configuration for capsule calls."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    config = os.environ.get("MV_CORE_CONFIG")
    owner_cfg = os.environ.get("MV_DESK_OWNER_CONFIG")
    if (not runtime or not config or not owner_cfg
            or not os.path.isabs(runtime) or not os.path.isabs(config) or not os.path.isabs(owner_cfg)):
        return "SCOPE_REQUIRED"
    if endpoint != os.path.join(runtime, *_RUNTIME_PARTS) or args.config != config:
        return "ENDPOINT_MISMATCH"
    if not 1 <= args.timeout_ms <= 60_000:
        return "usage_error"
    return _headless_identity(payload.get("context"), args.session_id, args.agent_instance)


class _CapsuleBoundaryRefusal(Exception):
    def __init__(self, code, reason=None):
        super().__init__(str(code))
        self.code = code
        self.reason = reason


def _read_bounded_private_bytes(path_obj: Path, limit: int = 262_144) -> bytes:
    fd = os.open(path_obj, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                or (st.st_mode & 0o077) != 0 or st.st_size <= 0 or st.st_size > limit):
            raise OSError("unsafe or oversized private desk artifact")
        chunks = []
        remaining = limit + 1
        while remaining > 0:
            chunk = os.read(fd, min(65_536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        st_after = os.fstat(fd)
        if len(raw) > limit or len(raw) != st.st_size or st_after.st_ctime_ns != st.st_ctime_ns:
            raise OSError("private desk artifact mutated or exceeded bound during read")
        return raw
    finally:
        os.close(fd)


def _recovery_argv_targets_run(argv, run_id):
    """Validate the driver command and its binding to the original run."""
    driver = Path(__file__).resolve().parents[2] / "daemon-adapter" / "tools" / "b5_desk_driver.py"
    if (not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{32}", run_id)
            or not isinstance(argv, list) or len(argv) < 8
            or not all(isinstance(item, str) and item and "\0" not in item for item in argv)
            or not os.path.isabs(argv[0]) or os.path.realpath(argv[0]) != os.path.realpath(sys.executable)
            or argv[1] != "-B" or argv[2] != str(driver)):
        return False

    options = {}
    mode = None
    index = 3
    while index < len(argv):
        token = argv[index]
        index += 1
        if token in ("--open", "--stop", "--replay"):
            if mode is not None:
                return False
            mode = token
            continue
        if (token not in ("--config", "--run-id", "--live-lines", "--desk-transaction", "--replaces-run")
                or token in options or index == len(argv) or argv[index].startswith("--")):
            return False
        options[token] = argv[index]
        index += 1

    if (mode is None or options.get("--run-id") != run_id or not os.path.isabs(options.get("--config", ""))
            or ("--live-lines" in options and not os.path.isabs(options["--live-lines"]))):
        return False
    if "--desk-transaction" in options and (mode != "--replay" or not re.fullmatch(r"[0-9a-f]{32}", options["--desk-transaction"])):
        return False
    replacement = options.get("--replaces-run")
    return replacement is None or (
        mode == "--open" and replacement != run_id and re.fullmatch(r"[0-9a-f]{32}", replacement) is not None
    )


def _is_valid_capsule_r34_doc(doc, expected_run=None) -> bool:
    if (not isinstance(doc, dict)
            or doc.get("outcome") != "refused"
            or not isinstance(doc.get("code"), str) or not doc["code"]
            or not isinstance(doc.get("reason"), str) or not doc["reason"]
            or "retry_after" not in doc
            or not (doc["retry_after"] is None or (type(doc["retry_after"]) is int and doc["retry_after"] >= 0))
            or "retry_on" not in doc
            or not (doc["retry_on"] is None or (isinstance(doc["retry_on"], str) and bool(doc["retry_on"])))):
        return False
    nc = doc.get("next_command")
    if (not isinstance(nc, dict)
            or not isinstance(nc.get("argv"), list) or not nc["argv"]
            or not all(isinstance(tok, str) and bool(tok) for tok in nc["argv"])
            or not isinstance(nc.get("scope"), str) or not nc["scope"]):
        return False
    if expected_run is not None and doc.get("run") != expected_run:
        return False
    if expected_run is not None and not _recovery_argv_targets_run(nc["argv"], expected_run):
        return False
    return True


def _capsule_run_id_from_payload(payload):
    import hashlib

    req_args = payload.get("args") if isinstance(payload, dict) and isinstance(payload.get("args"), dict) else {}
    selector = req_args.get("op")
    req_id = payload.get("request_id") if isinstance(payload, dict) else None
    if selector == "add" and isinstance(req_id, str) and req_id:
        return hashlib.sha256(f"qemu-desk-add:{req_id}".encode("utf-8")).hexdigest()[:32], selector
    if selector in _DESK_EXISTING_RUN_OPS:
        cap_id = str(req_args.get("capsule_id", ""))
        if cap_id.startswith("desk-") and re.fullmatch(r"[0-9a-f]{32}", cap_id[5:]):
            return cap_id[5:], selector
    return None, selector


def _build_capsule_r34_doc(code, *, payload=None, args=None, desk_owner_config=None, reason=None):
    run_id, selector = _capsule_run_id_from_payload(payload)
    owner_cfg_path = desk_owner_config or os.environ.get("MV_DESK_OWNER_CONFIG")
    repo_root = Path(__file__).resolve().parents[2]
    driver_script = repo_root / "daemon-adapter" / "tools" / "b5_desk_driver.py"
    default_owner_cfg = str((Path.home() / ".local" / "state" / "viewpoint-main" / "livedrv-B5" / "owner.json").resolve())

    next_argv = None
    next_scope = "after_required_evidence"
    if run_id is not None:
        cfg_resolved = (
            str(Path(owner_cfg_path).resolve())
            if (isinstance(owner_cfg_path, str) and os.path.isabs(owner_cfg_path))
            else default_owner_cfg
        )
        rec_mode = "--stop" if selector in _DESK_EXISTING_RUN_OPS else "--open"
        ll_path = None
        try:
            owner_doc = json.loads(_read_bounded_private_bytes(Path(cfg_resolved), limit=262_144).decode("utf-8"))
            if isinstance(owner_doc, dict):
                ll_path = owner_doc.get("live_lines")
                j_root = Path(owner_doc["journal_root"])
                att_cand = j_root / f"desk-{run_id}"
                if any(
                    os.path.lexists(att_cand / leaf)
                    for leaf in ("grant.json", "grant-intent.json", "launch-intent.json", "desk-custody.json", "attempt.json")
                ):
                    rec_mode = "--stop"
                if os.path.lexists(att_cand / "attempt.json"):
                    att_hdr = json.loads(_read_bounded_private_bytes(att_cand / "attempt.json", limit=65_536).decode("utf-8"))
                    if isinstance(att_hdr, dict) and isinstance(att_hdr.get("ledger"), dict):
                        ll_path = att_hdr["ledger"].get("path") or ll_path
        except (OSError, ValueError, KeyError, TypeError):
            pass
        next_argv = [sys.executable, "-B", str(driver_script), "--config", cfg_resolved, "--run-id", run_id, rec_mode]
        if isinstance(ll_path, str) and os.path.isabs(ll_path):
            next_argv.extend(["--live-lines", ll_path])
        if str(code) in {"endpoint_error", "transport_error", "timeout", "connect_timeout", "call_timeout"}:
            next_scope = "current_lane"

    if next_argv is None:
        next_argv = ["python3", "-m", "metaviewer_agents.mvctl", "list", "--limit", "25"]
        if args is not None:
            for flag_name, attr_name in (
                ("--config", "config"),
                ("--socket", "socket"),
                ("--session-id", "session_id"),
                ("--agent-instance", "agent_instance"),
                ("--core-instance", "core_instance"),
                ("--timeout-ms", "timeout_ms"),
                ("--max-line-bytes", "max_line_bytes"),
                ("--max-reply-bytes", "max_reply_bytes"),
            ):
                val = getattr(args, attr_name, None)
                if val is not None:
                    next_argv.extend([flag_name, str(val)])

    code_str = str(code)
    transient = code_str in {"endpoint_error", "transport_error", "timeout", "connect_timeout", "call_timeout"}
    retry_after = 5 if transient else None
    retry_on = "operator_release_and_fresh_frame" if code_str == "CONTROL_REVOKED" else "owner_or_tools_evidence_changed"
    if code_str in {"CONTROL_REVOKED", "policy_denied"} and selector in {"focus", "input", "role_switch"}:
        next_scope = "after_operator_authorizes_retirement"
    if code_str == "policy_denied" and selector == "role_switch":
        reason = "The desk role switch requires operator authority."
    effective_reason = reason or f"Redacted CLI capsule boundary refusal ({code_str}); inspect desk custody state before retry."
    return {
        "outcome": "refused",
        "code": code_str,
        "run": run_id,
        "reason": effective_reason,
        "retry_after": retry_after,
        "retry_on": retry_on,
        "next_command": {
            "argv": next_argv,
            "scope": next_scope,
        },
    }


def _capsule_r34_refuse(code, *, payload=None, args=None, desk_owner_config=None, rc=2, reason=None):
    doc = _build_capsule_r34_doc(
        code, payload=payload, args=args, desk_owner_config=desk_owner_config, reason=reason,
    )
    print(json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return rc


def dispatch_capsule_json(payload, *, client, timeout_ms, desk_owner_config, binding, verb=_CAPSULE_VERB):
    """Execute a scoped vp_capsule_call envelope through the authenticated Core + B5 desk owner."""
    from hashlib import sha256

    from .client import ClientError

    control, transport_cls, build_bindings, _, desk_refusal = _import_capsule_control()
    identity = control.LaneIdentity("agent", client.local["endpoint"]["instance"])
    if payload.get("op") != _DESK_VERBS[verb]:
        raise control.InvalidRequest("unsupported_operation")
    refusal = _headless_identity(payload.get("context"), client.session_id, identity.agent_instance)
    if refusal:
        raise control.InvalidRequest(refusal)
    if type(payload.get("dry_run")) is not bool:
        raise control.InvalidRequest(-32602)
    manifest = Path(__file__).resolve().parents[2] / "components/vp-direct/expose/cli/registration_manifest.json"
    try:
        with manifest.open("rb") as source:
            manifest_digest = sha256(source.read(1_048_577)).hexdigest()
    except OSError:
        raise control.InvalidRequest("HOLD") from None
    if manifest_digest != "e4dd722616f7e2fb4bb555571edfe71ca44c6472d919bca220aa089d2a7c4870":
        raise control.InvalidRequest("HOLD")
    registry = control.CapabilityRegistry()
    if control.digest(registry.entries()) != _HEADLESS_REGISTRY:
        raise control.InvalidRequest("HOLD")

    endpoint_dir = Path(binding.socket).parent
    store_path = Path(client.sequence_path + ".capsule.sqlite3")
    if store_path.parent != endpoint_dir:
        raise control.InvalidRequest("ENDPOINT_MISMATCH")
    directory = endpoint_dir.lstat()
    if (not stat.S_ISDIR(directory.st_mode) or stat.S_IMODE(directory.st_mode) != 0o700
            or directory.st_uid != os.getuid()):
        raise _CapsuleBoundaryRefusal(
            "endpoint_error",
            "Redacted Core endpoint directory failed private ownership or mode verification.",
        )
    try:
        ledger = store_path.lstat()
    except FileNotFoundError:
        pass
    else:
        if (not stat.S_ISREG(ledger.st_mode) or stat.S_IMODE(ledger.st_mode) != 0o600
                or ledger.st_uid != os.getuid() or ledger.st_nlink != 1):
            raise _CapsuleBoundaryRefusal(
                "endpoint_error",
                "Redacted capsule request store failed private ownership or mode verification.",
            )

    store = control.RequestStore(store_path)
    peer = transport_cls(client, timeout_ms=timeout_ms, desk_owner_config=desk_owner_config)
    dispatcher = control.Dispatcher(
        registry, store, pace_risk=lambda *_: True, lease_epoch=lambda *_: True,
        bindings=build_bindings(registry, peer),
    )
    try:
        if verb == _CAPSULE_VERB:
            with client:
                reply = dispatcher.dispatch_cli(verb, payload, identity)
        else:
            # Release the attachment before the custody sender joins the desk's
            # Core. The two registrations can address the same agent endpoint.
            with client:
                pass
            reply = dispatcher.dispatch_cli(verb, payload, identity)
    except control.InvalidRequest:
        raise
    except (ClientError, TimeoutError, ConnectionError, OSError, EOFError) as err:
        mapped = _client_refusal(err, "call")
        raise _CapsuleBoundaryRefusal(
            mapped,
            f"Redacted Core transport failure ({mapped}) during capsule dispatch; verify custody state for this run.",
        ) from None
    except (ValueError, KeyError, TypeError):
        raise _CapsuleBoundaryRefusal(
            "UNCERTAIN_OUTCOME",
            "Redacted Core reply decoding failure during capsule dispatch; verify custody state for this run.",
        ) from None
    recovery = desk_refusal(registry, payload.get("args", {}), reply, binding)
    return reply, recovery


def dispatch_headless_json(payload, *, client, timeout_ms):
    """Execute a scoped control envelope through the authenticated headless mailbox."""
    from .client import ClientError
    from jsonschema import ValidationError

    control, transport = _import_headless_control()
    identity = control.LaneIdentity("agent", client.local["endpoint"]["instance"])
    if payload.get("op") != _HEADLESS_TOOL:
        raise control.InvalidRequest("unsupported_operation")
    refusal = _headless_identity(payload.get("context"), client.session_id, identity.agent_instance)
    if refusal:
        raise control.InvalidRequest(refusal)
    request = control._normalize(payload, identity)
    sha256 = control.digest(request)
    registry = control.CapabilityRegistry()
    selector = request["args"]["op"]
    policy = registry._policy(_HEADLESS_TOOL, selector)
    if (control.digest(registry.entries()) != _HEADLESS_REGISTRY
            or not control._has_schema_pair(_HEADLESS_TOOL, selector, policy)
            or policy["operator_only"] or policy.get("refusal_only")
            or policy["supported"] or policy["binding"]["kind"] != "none"):
        raise control.InvalidRequest("HOLD")

    # The ledger sits beside the authenticated lane's sequence file. Open it
    # only under the same owner-only socket directory, before claiming work.
    endpoint_dir = Path(client.active._socket_path).parent
    store_path = Path(client.sequence_path + ".headless.sqlite3")
    if store_path.parent != endpoint_dir:
        raise control.InvalidRequest("ENDPOINT_MISMATCH")
    directory = endpoint_dir.lstat()
    if (not stat.S_ISDIR(directory.st_mode) or stat.S_IMODE(directory.st_mode) != 0o700
            or directory.st_uid != os.getuid()):
        raise control.InvalidRequest("endpoint_error")
    try:
        ledger = store_path.lstat()
    except FileNotFoundError:
        pass
    else:
        if (not stat.S_ISREG(ledger.st_mode) or stat.S_IMODE(ledger.st_mode) != 0o600
                or ledger.st_uid != os.getuid() or ledger.st_nlink != 1):
            raise control.InvalidRequest("endpoint_error")
    store = control.RequestStore(store_path)
    prior = store.claim(request["request_id"], sha256)
    if isinstance(prior, dict):
        return prior
    if prior is not None:
        return control._reply(request, sha256, control.Outcome(False, prior))
    if request["dry_run"]:
        reply = control._reply(request, sha256, control.Outcome(False, "HOLD"))
    else:
        # A missing or unverified reply never authorizes a second native send.
        # If the process dies, the durable pending claim yields the same refusal.
        try:
            with client:
                reply = transport(client, timeout_ms=timeout_ms).execute("headless", request)
                control._validation.validate_adapter_exchange(request, reply)
                if reply["effective_request_sha256"] != sha256:
                    raise ValidationError("Headless reply has a different request digest")
        except (ClientError, ValidationError, OSError, ValueError, KeyError, TypeError):
            reply = control._reply(request, sha256, control.Outcome(False, "UNCERTAIN_OUTCOME"))
    store.complete(request["request_id"], sha256, reply)
    return reply


# [TARGET, unit decision] Identity and caps are mandatory. Trusted startup
# registration supplies hello pins; persistent sequences survive CLI reconnects.
def _run_v02(argv):
    from . import obsstamps, tools

    parser = build_parser()
    # Report parser refusals on the same JSON channel as other desk refusals.
    words = iter(argv)
    for word in words:
        if word in ("--dry-run", "--help", "-h"):
            continue
        if word.startswith("--"):
            if "=" not in word:
                next(words, None)
            continue
        parser.desk_command = word in _DESK_VERBS
        break
    try:
        args = parser.parse_args(argv)
    except SystemExit as done:
        return done.code
    if _OBS_STAMPS_ENABLED and args.command == "observe":
        with obsstamps.scoped(tools._new_request_id(), args.surface_id, args.session_id) as trace:
            trace.mark("observe_begin")
            status = None
            try:
                status = _run_v02_parsed(args)
                return status
            except KeyboardInterrupt:
                trace.failure = "cancelled", "interrupted"
                raise
            finally:
                trace.returned(status == 0)
    return _run_v02_parsed(args)


def _run_v02_parsed(args):
    from . import tools
    from .client import ClientError, ToolClient
    from .envelope import EnvelopeError, make_envelope

    expected = {"observe": (True, False, False),
                "list": (False, False, False),
                "propose": (False, False, True),
                "wait-verify": (False, True, True),
                "record-start": (False, False, True),
                "record-stop": (False, False, True),
                _HEADLESS_VERB: (False, False, True),
                **dict.fromkeys(_DESK_VERBS, (False, False, True))}[args.command]
    headless = args.command == _HEADLESS_VERB
    desk_tool = _DESK_VERBS.get(args.command)
    capsule = desk_tool is not None
    dry_run = "dry_run" in getattr(args, "_seen_flags", ())
    if tuple(value is not None for value in
             (args.surface_id, args.proposal_id, args.json_arg)) != expected:
        if capsule:
            return _capsule_r34_refuse("usage_error", args=args)
        _refuse("usage_error")
        return 2
    # [TARGET, unit decision] List maps to the existing single-page tool API:
    # --limit is explicit, --cursor is optional, and neither belongs to other verbs.
    if ((args.command == "list" and args.limit is None)
            or (args.command != "list" and (args.limit is not None or args.cursor is not None))
            or (dry_run and not (headless or capsule))):
        if capsule:
            return _capsule_r34_refuse("usage_error", args=args)
        _refuse("usage_error")
        return 2
    endpoint, failure = _resolve_endpoint(args.socket)
    if failure:
        if capsule:
            raw_pay = None
            if args.json_arg:
                try:
                    raw_pay = _read_request(args.json_arg, args.max_line_bytes)
                except Exception:
                    raw_pay = None
            return _capsule_r34_refuse(failure, payload=raw_pay, args=args)
        _refuse(failure)
        return 2

    payload = None
    try:
        payload = (_read_request(args.json_arg, args.max_line_bytes)
                   if args.json_arg else None)
        if headless:
            refusal = _headless_scope(args, endpoint, payload)
            if refusal:
                return _headless_refuse(refusal)
            if dry_run and type(payload.get("dry_run")) is bool:
                payload["dry_run"] = True
        if capsule:
            scope_args = payload.get("args") if isinstance(payload, dict) else None
            if (desk_tool == _CAPSULE_TOOL and isinstance(scope_args, dict)
                    and payload.get("op") == desk_tool and scope_args.get("op") == "role_switch"):
                return _capsule_r34_refuse("policy_denied", payload=payload, args=args, rc=3)
            refusal = _capsule_scope(args, endpoint, payload)
            if refusal is None and not os.path.isfile(os.environ["MV_DESK_OWNER_CONFIG"]):
                refusal = "SCOPE_REQUIRED"
            if refusal:
                return _capsule_r34_refuse(refusal, payload=payload, args=args)
            if dry_run and type(payload.get("dry_run")) is bool:
                payload["dry_run"] = True
        if payload is not None and args.command == "propose":
            if payload.get("schema") != "action_proposal/v0.2":
                _refuse("unknown_version")
                return 2
            tools._check_proposal(payload)
            # Apply the closed wire contract (including numeric rails) before
            # opening a connection. This validation envelope is never sent.
            make_envelope(msg_id="proposal-preflight", from_component="agent",
                          from_instance=args.agent_instance, to_component="core",
                          to_instance=args.core_instance, session_id=args.session_id,
                          seq=1, ts_ns=0, body=payload)
        if payload is not None and args.command in ("record-start", "record-stop"):
            if payload.get("schema") != "record_request/v0.2":
                _refuse("unknown_version" if isinstance(payload.get("schema"), str) else "schema_error")
                return 2
            allowed_ops = (("ram_start", "disk_start") if args.command == "record-start"
                           else ("ram_stop", "disk_stop"))
            if payload.get("op") not in allowed_ops:
                _refuse("schema_error")
                return 2
            tools._check_record_request(payload, expected_op=payload["op"])
            make_envelope(msg_id="record-preflight", from_component="agent",
                          from_instance=args.agent_instance, to_component="core",
                          to_instance=args.core_instance, session_id=args.session_id,
                          seq=1, ts_ns=0, body=payload)
        if args.command == "wait-verify":
            tools._check_expectation(payload)
        if not args.config:
            if capsule:
                return _capsule_r34_refuse("usage_error", payload=payload, args=args)
            _refuse("usage_error")
            return 2
        try:
            config = _read_request(args.config, args.max_line_bytes)
            peers = config["peers"]
            if not isinstance(peers, list):
                raise TypeError("invalid peers")
            local = next(
                peer for peer in peers
                if isinstance(peer, dict)
                and peer.get("endpoint") == {"component": "agent", "instance": args.agent_instance}
            )
            core_reg = config["core"]
            local_hello = local["hello"]
            core_hello = core_reg["hello"] if isinstance(core_reg, dict) else None
            if (not isinstance(core_reg, dict)
                    or not isinstance(local_hello, dict)
                    or not isinstance(core_hello, dict)
                    or config["session_id"] != args.session_id
                    or local_hello.get("component") != "agent"
                    or core_hello.get("component") != "core"
                    or core_reg.get("endpoint") != {"component": "core", "instance": args.core_instance}):
                raise ValueError("registration mismatch")
            dependency_pins = local_hello["dependencies"]
            if not isinstance(dependency_pins, list):
                raise TypeError("invalid dependencies")
        except (ValueError, OSError, UnicodeError, RecursionError, KeyError, TypeError, StopIteration):
            if capsule:
                return _capsule_r34_refuse("REGISTRATION_MISMATCH", payload=payload, args=args)
            if headless:
                return _headless_refuse("REGISTRATION_MISMATCH")
            _refuse("usage_error")
            return 2
        import hashlib
        scope = json.dumps([args.session_id, local["endpoint"], core_reg["endpoint"]],
                           sort_keys=True).encode()
        sequence_path = os.path.join(os.path.dirname(endpoint),
                                     ".mvctl-" + hashlib.sha256(scope).hexdigest() + ".seq")
        client = ToolClient(endpoint, session_id=args.session_id, local=local,
                            core=core_reg, dependency_pins=dependency_pins,
                            sequence_path=sequence_path, timeout_s=args.timeout_ms / 1000,
                            max_line_bytes=args.max_line_bytes, max_reply_bytes=args.max_reply_bytes)
        if headless:
            try:
                control, _ = _import_headless_control()
            except ImportError:
                return _headless_refuse("transport_unavailable")
            try:
                result = dispatch_headless_json(payload, client=client, timeout_ms=args.timeout_ms)
            except control.InvalidRequest as err:
                return _headless_refuse(err.code)
            except (OSError, sqlite3.Error):
                return _headless_refuse("UNCERTAIN_OUTCOME")
            data = control.canonical_bytes(result)
            if len(data) > args.max_reply_bytes:
                return _headless_refuse("reply_too_large")
            sys.stdout.write(data.decode("utf-8"))
            return 0 if result["ok"] else 3
        if capsule:
            owner_cfg_env = os.environ.get("MV_DESK_OWNER_CONFIG")
            if not owner_cfg_env:
                return _capsule_r34_refuse(
                    "TOOLS_DESK_AUTHORITY_UNAVAILABLE", payload=payload, args=args,
                )
            try:
                control, _, _, binding_cls, _ = _import_capsule_control()
            except ImportError:
                return _capsule_r34_refuse("transport_unavailable", payload=payload, args=args, desk_owner_config=owner_cfg_env)
            binding = binding_cls(
                endpoint,
                args.session_id,
                args.core_instance,
                control.LaneIdentity("agent", args.agent_instance),
                args.timeout_ms,
                args.max_line_bytes,
                args.max_reply_bytes,
                config=args.config,
            )
            try:
                result, recovery = dispatch_capsule_json(
                    payload,
                    client=client,
                    timeout_ms=args.timeout_ms,
                    desk_owner_config=owner_cfg_env,
                    binding=binding,
                    verb=args.command,
                )
            except _CapsuleBoundaryRefusal as err:
                return _capsule_r34_refuse(
                    err.code, payload=payload, args=args, desk_owner_config=owner_cfg_env, reason=err.reason,
                )
            except control.InvalidRequest as err:
                return _capsule_r34_refuse(
                    err.code, payload=payload, args=args, desk_owner_config=owner_cfg_env,
                )
            except (OSError, sqlite3.Error):
                return _capsule_r34_refuse(
                    "UNCERTAIN_OUTCOME", payload=payload, args=args, desk_owner_config=owner_cfg_env,
                )
            data = control.canonical_bytes(result)
            if len(data) > args.max_reply_bytes:
                return _capsule_r34_refuse(
                    "reply_too_large", payload=payload, args=args, desk_owner_config=owner_cfg_env,
                )
            exp_run, _ = _capsule_run_id_from_payload(payload)
            if (isinstance(result, dict)
                    and result.get("schema") == "vp.control.reply/v1"
                    and result.get("op") == desk_tool
                    and result.get("ok") is True
                    and result.get("code") == "OK"
                    and isinstance(result.get("result"), dict)):
                sys.stdout.write(data.decode("utf-8"))
                return 0
            has_verified_r34_ev = False
            if (isinstance(result, dict)
                    and result.get("schema") == "vp.control.reply/v1"
                    and result.get("op") == desk_tool
                    and result.get("ok") is False
                    and isinstance(result.get("code"), str) and result["code"]
                    and isinstance(result.get("evidence"), list) and result["evidence"]):
                ev0 = result["evidence"][0]
                ev_path = ev0.get("path") if isinstance(ev0, dict) else None
                ev_sha = ev0.get("sha256") if isinstance(ev0, dict) else None
                if isinstance(ev_path, str) and os.path.isabs(ev_path) and isinstance(ev_sha, str):
                    try:
                        raw_ev = _read_bounded_private_bytes(Path(ev_path), limit=262_144)
                        if hashlib.sha256(raw_ev).hexdigest() == ev_sha:
                            ev_doc = json.loads(raw_ev.decode("utf-8"))
                            if _is_valid_capsule_r34_doc(ev_doc, expected_run=exp_run) and ev_doc["code"] == result["code"]:
                                has_verified_r34_ev = True
                    except (OSError, ValueError):
                        has_verified_r34_ev = False
            if recovery is not None:
                sys.stderr.write(control.canonical_bytes(recovery).decode("utf-8"))
            if has_verified_r34_ev:
                sys.stdout.write(data.decode("utf-8"))
                return 3
            fallback_code = (
                result["code"]
                if (isinstance(result, dict) and result.get("ok") is False and isinstance(result.get("code"), str) and result["code"])
                else "UNCERTAIN_OUTCOME"
            )
            return _capsule_r34_refuse(
                fallback_code, payload=payload, args=args, desk_owner_config=owner_cfg_env, rc=3,
            )
        with client as active:
            if args.command == "list":
                result = tools.list_surfaces(cursor=args.cursor, limit=args.limit,
                                             client=active, timeout_ms=args.timeout_ms)
            elif args.command == "observe":
                result = tools.observe(args.surface_id, client=active,
                                       timeout_ms=args.timeout_ms)
            elif args.command == "propose":
                result = tools.propose(payload, client=active,
                                       timeout_ms=args.timeout_ms)
            elif args.command == "record-start":
                params = payload["params"]
                mode = "ram" if payload["op"] == "ram_start" else "disk"
                result = tools.record_start(
                    params["surface_id"], params["recording_id"], mode=mode,
                    ring_bytes=params.get("ring_bytes"),
                    max_fps=params["max_fps"],
                    destination_capability_id=params.get("destination_capability_id"),
                    destination_path=params.get("destination_path"),
                    client=active, timeout_ms=args.timeout_ms)
            elif args.command == "record-stop":
                params = payload["params"]
                mode = "ram" if payload["op"] == "ram_stop" else "disk"
                result = tools.record_stop(
                    params["surface_id"], params["recording_id"], mode=mode,
                    client=active, timeout_ms=args.timeout_ms)
            else:
                result = tools.wait_verify(args.proposal_id, payload,
                                           args.timeout_ms, client=active)
    except tools.ToolRefusal as err:
        print(json.dumps({"verdict": "refuse", "reason_code": err.reason_code},
                         separators=(",", ":")), file=sys.stdout)
        return 1
    except tools.VerificationFailed as err:
        print(json.dumps(err.receipt, separators=(",", ":")), file=sys.stdout)
        return 1
    except (ClientError, EnvelopeError, tools.ToolOperationalError) as err:
        mapped = ("unknown_version" if err.code == "unknown_version"
                  else _client_refusal(err, "call"))
        if capsule:
            return _capsule_r34_refuse(mapped, payload=payload, args=args)
        _refuse(mapped)
        return 2
    except (ValueError, OSError, TimeoutError, TypeError, KeyError, StopIteration) as err:
        code = ("unknown_version" if isinstance(err, tools.ToolValidationError)
                and ("unknown result version" in err.detail
                     or "unknown record_event version" in err.detail
                     or "unknown record_request version" in err.detail)
                else _client_refusal(err, "call"))
        if capsule:
            return _capsule_r34_refuse(code, payload=payload, args=args)
        _refuse(code)
        return 2
    print(json.dumps(result, separators=(",", ":"), allow_nan=False))
    return 0


def run(argv: Sequence[str] | None = None,
        send: Callable[[dict], dict] | None = None) -> int:
    """Run v0.2; the explicit injected v0.1 harness remains test-only."""
    if send is not None:
        return _run_legacy(argv, send)
    raw = list(sys.argv[1:] if argv is None else argv)
    return _run_v02(raw[1:] if raw[:1] == ["--v02"] else raw)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point returning the process exit code."""
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
