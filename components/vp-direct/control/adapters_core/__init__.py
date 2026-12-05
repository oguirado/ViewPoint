"""Core adapter handlers for the C1 dispatcher."""

import base64
from collections import defaultdict
from copy import deepcopy
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryFile
import time
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from jsonschema import ValidationError

from ..core import control


_TOOLS = (
    "vp_capsule_call",
    "vp_capture_call",
    "vp_guest_call",
    "vp_saved_data_call",
    "vp_guest_command_call",
    "vp_headless_call",
)
_CORE_COMPONENT = "agent"
_DESK_ROUTE = "qemu-desk"
_DESK_PROFILE = "notepad-vm"
_DESK_GUEST_OPS = {
    ("vp_guest_call", "input"), ("vp_guest_call", "focus"), ("vp_capture_call", "guest_frame"),
}
_HEADLESS_TERMINAL = {
    "create": ("state_changed", "ready", "held"),
    "run": ("completed", "completed", "held"),
    "stop": ("state_changed", "stopped", "released"),
}
_UI_ONLY = {
    ("vp_capsule_call", "role_switch"),
    ("vp_capture_call", "screenshot"),
    ("vp_capture_call", "ram_export"),
    ("vp_capture_call", "ram_list"),
}


class CoreTransport(Protocol):
    """Provisioned Core peer and its normalized control exchange.

    The transport authenticates the peer and reports its bound component.
    Both methods return terminal vp.control.reply/v1 readback. Preview must
    use a non-mutating path.
    """

    @property
    def component(self) -> str: ...

    def execute(self, route: str, request: dict) -> dict: ...

    def preview(self, route: str, request: dict) -> dict: ...


def recovery_targets_run(argv, run_id):
    """Validate the driver command and its binding to the original run."""
    driver = Path(__file__).resolve().parents[4] / "daemon-adapter" / "tools" / "b5_desk_driver.py"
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


def valid_recovery_envelope(body, run_id):
    """True when a driver refusal carries every r34 field bound to the original run."""
    if (not isinstance(body, dict)
            or body.get("outcome") not in (None, "refused")
            or not isinstance(body.get("code"), str) or not body["code"]
            or not isinstance(body.get("reason"), str) or not body["reason"]
            or "retry_after" not in body
            or not (body["retry_after"] is None
                    or (type(body["retry_after"]) is int and body["retry_after"] >= 0))
            or "retry_on" not in body
            or not (body.get("retry_on") is None
                    or (isinstance(body.get("retry_on"), str) and bool(body["retry_on"])))
            or body.get("run") not in (None, run_id)):
        return False
    recovery = body.get("next_command")
    return (isinstance(recovery, dict)
            and isinstance(recovery.get("scope"), str) and bool(recovery["scope"])
            and recovery_targets_run(recovery.get("argv"), run_id))


class NativeCoreTransport:
    """Use an entered Agent ToolClient and its authenticated Core mailbox."""

    def __init__(self, client, *, timeout_ms, desk_owner_config=None):
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 60_000:
            raise ValueError("invalid Core request timeout")
        if desk_owner_config is not None and (not isinstance(desk_owner_config, str) or not os.path.isabs(desk_owner_config)):
            raise ValueError("invalid desk owner configuration path")
        self._client = client
        self._timeout_ms = timeout_ms
        self._desk_owner_config = desk_owner_config

    @property
    def component(self):
        return self._client.local["endpoint"]["component"]

    def preview(self, route, request):
        return self._reply(request, control.Outcome(False, "HOLD"))

    def execute(self, route, request):
        tool, args = request["op"], request["args"]
        if (self.component != _CORE_COMPONENT or tool == "vp_saved_data_call"
                or (tool, args["op"]) in _UI_ONLY):
            outcome = control.Outcome(False, "policy_denied")
        elif route == _DESK_ROUTE and (tool == "vp_capsule_call" or (tool, args["op"]) in _DESK_GUEST_OPS):
            if self._desk_owner_config is None:
                # The native mailbox has no qualified Tools launch-fence endpoint for a desk.
                outcome = control.Outcome(False, "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            elif (tool, args["op"]) in _DESK_GUEST_OPS:
                outcome = self._desk_guest(request)
            else:
                outcome = self._qemu_desk(request)
        elif tool == "vp_headless_call" and args["op"] in _HEADLESS_TERMINAL:
            outcome = self._headless(request)
        elif tool == "vp_guest_command_call" and args["op"] == "create":
            outcome = self._guest_create(args)
        else:
            outcome = control.Outcome(False, "HOLD")
        return self._reply(request, outcome)

    @staticmethod
    def _read_bounded_bytes(path: Path, limit: int = 262_144, *, public: bool = False) -> bytes:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            mode_mask = 0o022 if public else 0o077
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or (st.st_mode & mode_mask) != 0 or st.st_size > limit):
                raise OSError("unsafe or oversized desk journal artifact")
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
                raise OSError("desk journal artifact mutated or exceeded bound during read")
            return raw
        finally:
            os.close(fd)

    @classmethod
    def _read_bounded_json(cls, path: Path, limit: int = 262_144, *, public: bool = False) -> tuple[dict, bytes]:
        raw = cls._read_bounded_bytes(path, limit=limit, public=public)
        doc = json.loads(raw.decode("utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("desk journal artifact must decode to a JSON object")
        return doc, raw

    @classmethod
    def _verify_tools_signature(cls, record: dict, tools_signer_cfg: dict) -> None:
        if (not isinstance(tools_signer_cfg, dict)
                or not isinstance(tools_signer_cfg.get("iss"), str) or not tools_signer_cfg["iss"]
                or not isinstance(tools_signer_cfg.get("kid"), str) or not tools_signer_cfg["kid"]
                or not isinstance(tools_signer_cfg.get("key_path"), str) or not os.path.isabs(tools_signer_cfg["key_path"])):
            raise ValueError("invalid tools_signer configuration")
        pem_raw = cls._read_bounded_bytes(Path(tools_signer_cfg["key_path"]), limit=16_384, public=True)
        if not pem_raw.startswith(b"-----BEGIN PUBLIC KEY-----"):
            raise ValueError("Tools signer key must be SubjectPublicKeyInfo PEM")
        pub_key = load_pem_public_key(pem_raw)
        if not isinstance(pub_key, Ed25519PublicKey):
            raise ValueError("Tools signer key must be Ed25519")
        signer = record.get("signer")
        if (not isinstance(signer, dict)
                or (signer.get("iss"), signer.get("kid"), signer.get("alg"))
                != (tools_signer_cfg["iss"], tools_signer_cfg["kid"], "Ed25519")
                or not isinstance(signer.get("sig"), str) or not signer["sig"]):
            raise ValueError("untrusted or malformed receipt signer")
        encoded = signer["sig"].encode("ascii")
        signature = base64.b64decode(encoded + b"==", altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(signature).rstrip(b"=") != encoded:
            raise ValueError("non-canonical base64url signature")
        signer_clean = {k: v for k, v in signer.items() if k != "sig"}
        signing_payload = b"viewpoint.fc.v1\n" + control.canonical_bytes({**record, "signer": signer_clean}).rstrip(b"\n")
        pub_key.verify(signature, signing_payload)

    @staticmethod
    def _read_desk_scope_pids(scope_fd: int) -> set[int]:
        procs_fd = os.open("cgroup.procs", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=scope_fd)
        try:
            procs_st = os.fstat(procs_fd)
            if not stat.S_ISREG(procs_st.st_mode) or (procs_st.st_mode & 0o002) != 0:
                raise ValueError("unsafe cgroup.procs node")
            chunks = []
            remaining = 65_537
            while remaining > 0:
                chunk = os.read(procs_fd, min(16_384, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
        finally:
            os.close(procs_fd)
        if remaining == 0:
            raise ValueError("cgroup.procs exceeded bound")
        return {int(tok, 10) for tok in b"".join(chunks).decode("ascii").split()}

    @classmethod
    def _verify_live_desk_inventory(cls, attempt: Path, owner_cfg: dict, grant: dict, claim: dict, inventory: dict) -> dict:
        if (not isinstance(inventory, dict)
                or inventory.get("schema") != "vp.qemu_desk_launch/v1"
                or inventory.get("claim") != claim
                or claim.get("attempt_id") != grant.get("attempt_id")
                or not isinstance(inventory.get("incarnation"), str) or not inventory["incarnation"]):
            raise ValueError("desk launch inventory missing required claim or incarnation bindings")
        scope_info = inventory.get("scope")
        if (not isinstance(scope_info, dict)
                or not isinstance(scope_info.get("path"), str) or not os.path.isabs(scope_info["path"])):
            raise ValueError("desk launch inventory missing scope metadata")
        scope_path = Path(scope_info["path"])
        members = inventory.get("members")
        if not isinstance(members, list) or not members:
            raise ValueError("desk launch inventory has no live scoped members")
        rt_members = [m for m in members if isinstance(m, dict) and m.get("role") == "runtime"]
        if len(rt_members) != 1:
            raise ValueError("desk launch inventory requires exactly one runtime VM member")
        expected_pids = set()
        for member in members:
            if (not isinstance(member, dict)
                    or type(member.get("pid")) is not int or member["pid"] <= 1
                    or not isinstance(member.get("start_ticks"), str) or not member["start_ticks"].isdigit()):
                raise ValueError("desk launch member metadata invalid")
            expected_pids.add(member["pid"])

        runtime_dir = Path(owner_cfg["runtime_root"]) / grant["attempt_id"]
        rt_st = runtime_dir.lstat()
        if not stat.S_ISDIR(rt_st.st_mode) or rt_st.st_uid != os.getuid() or stat.S_IMODE(rt_st.st_mode) != 0o700:
            raise ValueError("desk runtime directory missing or unsafe")
        overlay_rel = inventory.get("overlay_path")
        if not isinstance(overlay_rel, str) or not overlay_rel or "/" in overlay_rel:
            raise ValueError("desk overlay_path invalid")
        ov_st = (runtime_dir / overlay_rel).lstat()
        if not stat.S_ISREG(ov_st.st_mode) or ov_st.st_uid != os.getuid():
            raise ValueError("desk overlay image missing")
        sockets_cfg = inventory.get("sockets")
        if not isinstance(sockets_cfg, dict):
            raise ValueError("desk sockets metadata invalid")
        sock_leaves = [sockets_cfg.get(k) for k in ("control", "guest_ready", "xpra")]
        helpers = sockets_cfg.get("helpers") or []
        if not isinstance(helpers, list):
            raise ValueError("desk helper sockets invalid")
        sock_leaves.extend(helpers)
        for leaf in sock_leaves:
            if not isinstance(leaf, str) or not leaf or "/" in leaf:
                raise ValueError("desk socket leaf invalid")
            s_st = (runtime_dir / leaf).lstat()
            if not stat.S_ISSOCK(s_st.st_mode) or s_st.st_uid != os.getuid():
                raise ValueError("desk runtime socket missing")

        proc_cand = None
        if os.path.lexists(attempt / "desk-custody.json"):
            cust_doc, _ = cls._read_bounded_json(attempt / "desk-custody.json")
            if isinstance(cust_doc.get("proc_root"), str) and os.path.isabs(cust_doc["proc_root"]):
                proc_cand = Path(cust_doc["proc_root"])
        if proc_cand is None and isinstance(owner_cfg.get("proc_root"), str) and os.path.isabs(owner_cfg["proc_root"]):
            proc_cand = Path(owner_cfg["proc_root"])
        if proc_cand is None:
            sibling_proc = Path(owner_cfg["cgroup_root"]).parent / "proc"
            proc_cand = sibling_proc if sibling_proc.is_dir() else Path("/proc")

        def verify_member_start_ticks():
            for member in members:
                stat_path = proc_cand / str(member["pid"]) / "stat"
                fd = os.open(stat_path, os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    stat_raw = os.read(fd, 8192).decode("ascii")
                finally:
                    os.close(fd)
                fields = stat_raw[stat_raw.rindex(")") + 2:].split()
                if len(fields) <= 19:
                    raise ValueError("desk member stat is missing start_ticks")
                if fields[19] != member["start_ticks"]:
                    raise ValueError("desk member start_ticks changed")

        scope_fd = os.open(scope_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            scope_st = os.fstat(scope_fd)
            if (str(scope_st.st_dev) != str(scope_info.get("device"))
                    or str(scope_st.st_ino) != str(scope_info.get("inode"))):
                raise ValueError("desk cgroup scope directory missing or identity changed")
            # A registered member can still be retiring a short-lived helper.
            # Match the driver's open readback window and require an exact census.
            settle_deadline = time.monotonic() + 0.5
            while True:
                scoped_pids = cls._read_desk_scope_pids(scope_fd)
                if scoped_pids == expected_pids:
                    break
                remaining = settle_deadline - time.monotonic()
                if not expected_pids.issubset(scoped_pids) or remaining <= 0:
                    raise ValueError("desk cgroup membership disagrees with inventory")
                time.sleep(min(0.02, remaining))

            verify_member_start_ticks()
            if cls._read_desk_scope_pids(scope_fd) != expected_pids:
                raise ValueError("desk cgroup membership changed during member readback")
            # A recycled PID can leave the final census unchanged.
            verify_member_start_ticks()
            return rt_members[0]
        finally:
            os.close(scope_fd)

    @staticmethod
    def _write_private_evidence(directory: Path, leaf: str, doc: dict) -> tuple[str, str]:
        directory.mkdir(mode=0o700, exist_ok=True)
        dir_st = directory.lstat()
        if not stat.S_ISDIR(dir_st.st_mode) or dir_st.st_uid != os.getuid() or stat.S_IMODE(dir_st.st_mode) != 0o700:
            raise OSError("unsafe desk refusal evidence directory")
        payload = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
        dest = directory / leaf
        with NamedTemporaryFile(dir=directory, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            try:
                os.chmod(tmp_path, 0o600)
                tmp.write(payload)
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp_path.replace(dest)
            finally:
                tmp_path.unlink(missing_ok=True)
        dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        return str(dest), sha256(payload).hexdigest()

    def _desk_guest(self, request):
        args = request["args"]
        capsule = args["capsule_id"]
        if re.fullmatch(r"desk-[0-9a-f]{32}", capsule) is None:
            return control.Outcome(False, "DESK_NOT_OPEN")
        tool = Path(__file__).resolve().parents[4] / "daemon-adapter" / "tools" / "b5_desk_public.py"
        # The child's action window must close before this timeout kills it, and
        # the request id is what makes a replayed delivery idempotent.
        timeout_s = self._timeout_ms / 1000
        budget_s = max(0.001, timeout_s - 1.5)
        cmd = [sys.executable, "-B", str(tool), self._desk_owner_config, capsule[5:],
               "--invocation", request["request_id"], "--budget-seconds", f"{budget_s:.3f}"]
        env = {key: value for key, value in os.environ.items() if key not in {"DISPLAY", "WAYLAND_DISPLAY"}}
        try:
            with TemporaryFile() as output:
                completed = subprocess.run(
                    cmd, input=control.canonical_bytes(args), stdout=output, stderr=subprocess.DEVNULL,
                    env=env, timeout=timeout_s, check=False,
                )
                output.seek(0)
                data = output.read(65_537)
            if len(data) > 65_536:
                raise ValueError("desk reply exceeded its bound")
            body = json.loads(data)
            if completed.returncode == 0 and set(body) == {"result"}:
                result = body["result"]
                if result["capsule_id"] != capsule or result["incarnation"] != args["incarnation"]:
                    raise ValueError("desk readback changed target")
                return control.Outcome(True, "OK", result)
            if completed.returncode == 3 and set(body) == {"code"}:
                code = body["code"]
                if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_]{1,96}", code):
                    return control.Outcome(False, code)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            pass
        return control.Outcome(False, "UNCERTAIN_OUTCOME")

    def _qemu_desk(self, request):
        args = request["args"]
        selector = args["op"]
        if selector not in ("add", "stop"):
            return control.Outcome(False, "HOLD")

        req_id = request["request_id"]
        if selector == "add":
            run_id = sha256(f"qemu-desk-add:{req_id}".encode("utf-8")).hexdigest()[:32]
            mode_flag = "--open"
        else:
            cap_id = str(args.get("capsule_id", ""))
            if not cap_id.startswith("desk-") or not re.fullmatch(r"[0-9a-f]{32}", cap_id[5:]):
                return control.Outcome(False, "DESK_NOT_OPEN")
            run_id = cap_id[5:]
            mode_flag = "--stop"

        try:
            owner_cfg, _ = self._read_bounded_json(Path(self._desk_owner_config), limit=262_144)
            journal_root = Path(owner_cfg["journal_root"])
            j_st = journal_root.lstat()
            if (journal_root.resolve(strict=True) != journal_root or not stat.S_ISDIR(j_st.st_mode)
                    or j_st.st_uid != os.getuid() or stat.S_IMODE(j_st.st_mode) != 0o700):
                raise OSError("unsafe desk journal_root")
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return control.Outcome(False, "TOOLS_DESK_AUTHORITY_UNAVAILABLE")

        repo_root = Path(__file__).resolve().parents[4]
        driver_script = repo_root / "daemon-adapter" / "tools" / "b5_desk_driver.py"
        cfg_resolved = str(Path(self._desk_owner_config).resolve())
        cmd = [sys.executable, "-B", str(driver_script), "--config", cfg_resolved, "--run-id", run_id]
        if os.environ.get("MV_DESK_INSIDE_OWNER") == "1":
            cmd.append("--inside-owner")
        cmd.append(mode_flag)

        refusal_leaf = f"{sha256(req_id.encode('utf-8')).hexdigest()}.json"
        refusals_dir = journal_root / "driver-refusals"
        attempt_cand = journal_root / f"desk-{run_id}"

        def _recovery_argv_for_attempt():
            has_attempt_state = any(
                os.path.lexists(attempt_cand / leaf)
                for leaf in ("grant.json", "grant-intent.json", "launch-intent.json", "desk-custody.json", "attempt.json")
            )
            rec_mode = "--stop" if (selector == "stop" or has_attempt_state) else "--open"
            rec_argv = [sys.executable, "-B", str(driver_script), "--config", cfg_resolved, "--run-id", run_id, rec_mode]
            ll_path = owner_cfg.get("live_lines")
            if os.path.lexists(attempt_cand / "attempt.json"):
                try:
                    att_hdr, _ = self._read_bounded_json(attempt_cand / "attempt.json", limit=65_536)
                    if isinstance(att_hdr.get("ledger"), dict):
                        ll_path = att_hdr["ledger"].get("path") or ll_path
                except (OSError, ValueError, RecursionError):
                    pass
            if isinstance(ll_path, str) and os.path.isabs(ll_path):
                rec_argv.extend(["--live-lines", ll_path])
            return rec_argv

        def _emit_normalized_r34(code_val, reason_val, *, retry_after_val=None, retry_on_val="owner_or_tools_evidence_changed", scope_val="after_required_evidence"):
            doc = {
                "outcome": "refused",
                "run": run_id,
                "code": code_val,
                "reason": reason_val,
                "retry_after": retry_after_val,
                "retry_on": retry_on_val,
                "next_command": {
                    "argv": _recovery_argv_for_attempt(),
                    "scope": scope_val,
                },
            }
            ev_path, ev_sha = self._write_private_evidence(refusals_dir, refusal_leaf, doc)
            return control.Outcome(False, code_val, evidence=({"path": ev_path, "sha256": ev_sha},))

        timeout_s = max(5.0, self._timeout_ms / 1000.0)
        max_driver_io = 262_144
        with TemporaryFile(dir=journal_root) as out_stream, TemporaryFile(dir=journal_root) as err_stream:
            try:
                proc = subprocess.run(
                    cmd, stdin=subprocess.DEVNULL, stdout=out_stream, stderr=err_stream,
                    timeout=timeout_s, check=False,
                )
            except subprocess.TimeoutExpired:
                return _emit_normalized_r34(
                    "DESK_STOP_TIMEOUT" if selector == "stop" else "DESK_LAUNCH_TIMEOUT",
                    f"Redacted desk {selector} driver timeout; verify custody evidence before retry.",
                    retry_after_val=5,
                    retry_on_val="owner_or_tools_evidence_changed",
                    scope_val="current_lane",
                )
            except OSError:
                return _emit_normalized_r34(
                    "UNCERTAIN_OUTCOME",
                    f"Redacted desk {selector} driver invocation failed before returning a structured reply.",
                    retry_after_val=None,
                    retry_on_val="owner_or_tools_evidence_changed",
                    scope_val="after_required_evidence",
                )
            out_size = os.fstat(out_stream.fileno()).st_size
            if out_size > max_driver_io:
                return _emit_normalized_r34(
                    "UNCERTAIN_OUTCOME",
                    f"Redacted desk {selector} driver output exceeded protocol bound.",
                    retry_after_val=None,
                    retry_on_val="owner_or_tools_evidence_changed",
                    scope_val="after_required_evidence",
                )
            out_stream.seek(0)
            stdout_raw = out_stream.read(max_driver_io + 1)
        if len(stdout_raw) > max_driver_io:
            return _emit_normalized_r34(
                "UNCERTAIN_OUTCOME",
                f"Redacted desk {selector} driver output exceeded protocol bound.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )
        try:
            stdout_text = stdout_raw.decode("utf-8")
        except UnicodeDecodeError:
            return _emit_normalized_r34(
                "UNCERTAIN_OUTCOME",
                f"Redacted desk {selector} driver emitted non-UTF-8 output.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )

        lines = [ln.strip() for ln in stdout_text.split("\n") if ln.strip()]
        if len(lines) != 1:
            return _emit_normalized_r34(
                "UNCERTAIN_OUTCOME",
                f"Redacted desk {selector} driver exited without a single structured JSON reply.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )
        try:
            body = json.loads(lines[0])
        except (ValueError, RecursionError):
            return _emit_normalized_r34(
                "UNCERTAIN_OUTCOME",
                f"Redacted desk {selector} driver emitted malformed JSON output.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )
        if not isinstance(body, dict):
            return _emit_normalized_r34(
                "UNCERTAIN_OUTCOME",
                f"Redacted desk {selector} driver reply was not a JSON object.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )

        if proc.returncode != 0 or body.get("outcome") == "refused" or body.get("code") is not None:
            code = body.get("code")
            if not valid_recovery_envelope(body, run_id):
                return _emit_normalized_r34(
                    code if isinstance(code, str) and code and body.get("outcome") == "refused" else "UNCERTAIN_OUTCOME",
                    f"Redacted desk {selector} driver refusal omitted required r34 recovery fields, named another run, or disagreed with exit status.",
                    retry_after_val=None,
                    retry_on_val="owner_or_tools_evidence_changed",
                    scope_val="after_required_evidence",
                )
            normalized_body = {
                **body,
                "outcome": body.get("outcome") or "refused",
                "run": run_id,
                "retry_on": body["retry_on"] if "retry_on" in body else (
                    "owner_or_tools_evidence_changed" if body.get("retry_after") is None else None
                ),
            }
            ev_path, ev_sha = self._write_private_evidence(refusals_dir, refusal_leaf, normalized_body)
            return control.Outcome(False, code, evidence=({"path": ev_path, "sha256": ev_sha},))

        attempt = journal_root / f"desk-{run_id}"
        try:
            if selector == "add":
                launch_ref = body.get("launch")
                if (body.get("outcome") != "opened"
                        or body.get("run") != run_id
                        or not isinstance(launch_ref, dict)
                        or not isinstance(launch_ref.get("id"), str) or not launch_ref["id"] or "/" in launch_ref["id"]
                        or not isinstance(launch_ref.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", launch_ref["sha256"])):
                    raise ValueError("driver add reply did not report an opened desk with launch reference")
                for forbidden in ("terminal-stop.json", "release.json", "desk-never-spawned.json",
                                  "withdrawn-grant.json", "pregrant-refusal.json"):
                    if os.path.lexists(attempt / forbidden):
                        raise ValueError(f"closed or refused artifact {forbidden} present on add")
                term_open, _ = self._read_bounded_json(attempt / "terminal-open.json")
                if (term_open.get("outcome") != "opened"
                        or term_open.get("run") != run_id
                        or term_open.get("launch") != launch_ref):
                    raise ValueError("terminal-open.json disagrees with driver add reply")
                grant_path = attempt / "grant.json"
                grant, grant_raw = self._read_bounded_json(grant_path)
                self._verify_tools_signature(grant, owner_cfg.get("tools_signer"))
                claim, _ = self._read_bounded_json(attempt / "claim.json")
                launch_path = attempt / "launch.json"
                launch_doc, _ = self._read_bounded_json(launch_path)
                if launch_doc.get("evidence_ref") != launch_ref:
                    raise ValueError("launch.json evidence_ref disagrees with driver reply")
                inventory = launch_doc.get("inventory")
                rt_member = self._verify_live_desk_inventory(attempt, owner_cfg, grant, claim, inventory)
                pub_ev_path = Path(owner_cfg["evidence_root"]) / f"{launch_ref['id']}.json"
                pub_ev_raw = self._read_bounded_bytes(pub_ev_path, public=True)
                if sha256(pub_ev_raw).hexdigest() != launch_ref["sha256"] or json.loads(pub_ev_raw.decode("utf-8")) != inventory:
                    raise ValueError("published launch evidence does not match live inventory")
                launch_receipt = launch_doc.get("launch_receipt")
                if (not isinstance(launch_receipt, dict)
                        or launch_receipt.get("schema") != "vp.desk_launch_receipt/v1"):
                    raise ValueError("missing vp.desk_launch_receipt/v1")
                self._verify_tools_signature(launch_receipt, owner_cfg.get("tools_signer"))
                for key in ("host_id", "boot_id", "attempt_id", "slot_id", "principal_id",
                            "profile_sha256", "ram_reservation_bytes", "receipt_ref"):
                    if launch_receipt.get(key) != grant.get(key):
                        raise ValueError(f"launch_receipt {key} disagrees with grant")
                if (launch_receipt.get("launch_token") != launch_doc.get("launch_token")
                        or launch_receipt.get("launch_ref") != launch_ref
                        or ("incarnation" in launch_receipt and launch_receipt.get("incarnation") != inventory["incarnation"])
                        or ("scope" in launch_receipt and launch_receipt.get("scope") != inventory["scope"])
                        or ("vm_pid" in launch_receipt and launch_receipt.get("vm_pid") != rt_member["pid"])
                        or ("vm_start_ticks" in launch_receipt and launch_receipt.get("vm_start_ticks") != rt_member["start_ticks"])):
                    raise ValueError("launch_receipt inventory bindings disagree with launched desk")
                return control.Outcome(
                    True,
                    "OK",
                    {
                        "capsule_id": f"desk-{run_id}",
                        "surface_id": launch_ref["id"],
                        "incarnation": inventory["incarnation"],
                    },
                    evidence=({"path": str(grant_path), "sha256": sha256(grant_raw).hexdigest()},),
                )

            if body.get("outcome") != "stopped" or body.get("run") != run_id:
                raise ValueError("driver stop reply did not report a stopped desk")
            term_stop, _ = self._read_bounded_json(attempt / "terminal-stop.json")
            if term_stop.get("outcome") != "stopped" or term_stop.get("run") != run_id:
                raise ValueError("terminal-stop.json disagrees with driver stop reply")
            rel_path = attempt / "release.json"
            rel_doc, rel_raw = self._read_bounded_json(rel_path)
            if rel_doc.get("schema") != "vp.slot_release_receipt/v1" or rel_doc.get("disposition") != "released":
                raise ValueError("release.json is not a released vp.slot_release_receipt/v1")
            self._verify_tools_signature(rel_doc, owner_cfg.get("tools_signer"))
            return control.Outcome(
                True,
                "OK",
                {"removed_verified": True},
                evidence=({"path": str(rel_path), "sha256": sha256(rel_raw).hexdigest()},),
            )
        except (OSError, ValueError, KeyError, TypeError, RecursionError, InvalidSignature):
            return _emit_normalized_r34(
                "DESK_CUSTODY_UNPROVED",
                f"Redacted desk {selector} driver reported success without verified custody and receipt evidence.",
                retry_after_val=None,
                retry_on_val="owner_or_tools_evidence_changed",
                scope_val="after_required_evidence",
            )

    def _owner_id(self):
        instance = self._client.local["endpoint"]["instance"]
        return "actor-" + sha256(f"agent:{instance}".encode()).hexdigest()

    @staticmethod
    def _reply(request, outcome):
        return control._reply(request, control.digest(request), outcome)

    def _headless(self, request):
        params = dict(request["args"])
        op = params.pop("op")
        native_id = "request-" + sha256(request["request_id"].encode()).hexdigest()
        body = {"schema": "headless_request/v0.2", "request_id": native_id, "op": op, "params": params}
        expected_schema = "headless_event/v0.2"
        event = self._client.request(body, expected_schema, timeout_ms=self._timeout_ms)
        if event["schema"] != expected_schema or event["request_id"] != native_id:
            raise ValidationError("Core event does not identify the request")
        data = event["data"]
        if event["event"] == "refused" and data["effect"] == "not_dispatched":
            code = data["code"]
            return control.Outcome(False, {"OWNER_MISMATCH": "OWNER", "POLICY": "policy_denied"}.get(code, code))
        if event["event"] == "outcome_unknown":
            return control.Outcome(False, "UNCERTAIN_OUTCOME")
        session = data["session"]
        if ((event["event"], session["phase"], session["ownership"]) != _HEADLESS_TERMINAL[op]
                or session["owner_id"] != self._owner_id()):
            raise ValidationError("Core headless event is not a terminal event for this owner")
        identity = {key: session[key] for key in ("workload_id", "generation")}
        if op != "create" and any(params[key] != value for key, value in identity.items()):
            raise ValidationError("Core headless event names a different workload")
        if op == "run":
            job = session["job"]
            n = params["n"]
            expected_value = n * (n + 1) * (2 * n + 1) // 6
            if (job["job_id"], job["n"], job["value"]) != (params["job_id"], n, expected_value):
                raise ValidationError("Core headless job result is unverified")
        return control.Outcome(True, "OK", identity)

    def _guest_create(self, args):
        # The guest session helper reserves and correlates the native create
        # and validates the event sequence before returning the ready session.
        session = self._client.guest_commands.create(timeout_ms=self._timeout_ms)
        if (session["phase"] != "ready" or session["ownership"] != "held"
                or session["owner_id"] != self._owner_id() or session["profile_id"] != args["profile_id"]):
            raise ValidationError("Core guest session is not ready for this owner and profile")
        return control.Outcome(True, "OK", {key: session[key] for key in ("workload_id", "generation")})


def build_bindings(registry: control.CapabilityRegistry, transport: CoreTransport):
    """Build the binding map for C1 from its frozen capability projection.

    C1 claims the request durably before invoking a handler. The transport gets
    one attempt per claim, including when the reply is missing or unverifiable.
    """
    operations_by_route = defaultdict(set)
    for tool in _TOOLS:
        for row in registry.get(tool)["op_table"]:
            binding = row["binding"]
            if row["supported"] and binding["kind"] == "core_route":
                operations_by_route[binding["name"]].add((tool, row["op"]))

    bindings = {}
    for route, operations in operations_by_route.items():
        run = partial(_dispatch, transport, route, frozenset(operations))
        bindings["core_route", route] = control.Handler(
            execute=partial(run, False), preview=partial(run, True),
        )
    return bindings


def _dispatch(transport, route, operations, dry_run, request):
    selector = request["args"]["op"]
    if (request["op"], selector) not in operations or request["dry_run"] is not dry_run:
        return control.Outcome(False, "policy_denied")
    if getattr(transport, "component", None) != _CORE_COMPONENT:
        return control.Outcome(False, "policy_denied")

    if route == _DESK_ROUTE and selector == "add":
        args = request["args"]
        if ("program" in args
                or (args.get("kind"), args.get("mode"), args.get("profile_id")) != ("vm", "agent", _DESK_PROFILE)):
            return control.Outcome(False, "policy_denied")

    send = transport.preview if dry_run else transport.execute
    try:
        return _readback(request, send(route, deepcopy(request)))
    except (OSError, ValidationError):
        return control.Outcome(False, "UNCERTAIN_OUTCOME")


def _readback(request, reply):
    control._validation.validate_adapter_exchange(request, reply)
    if reply["effective_request_sha256"] != control.digest(request):
        raise ValidationError("Core readback has a different effective request digest")
    return control.Outcome(
        ok=reply["ok"],
        code=reply["code"],
        result=reply["result"] if reply["ok"] else {},
        evidence=tuple(reply["evidence"]),
        not_verified=tuple(reply["not_verified"]),
    )
