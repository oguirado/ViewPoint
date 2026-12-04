"""Public guest operations over the running B5 owner's verified desk custody."""

import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

import b5_desk_driver as driver

MAX_REQUEST_BYTES = 16_384
MAX_FRAME_BYTES = 1280 * 900 * 3
MAX_DOCUMENT_BYTES = 4096
MAX_CAPTURES = 16
TMPFS_MAGIC = 0x01021994
GUEST_DOCUMENT = "note.txt"
DESK_OPERATIONS = {"input", "focus", "guest_frame"}
TARGET_FIELDS = {"op", "capsule_id", "incarnation"}
MAX_INVOCATION_CHARS = 4096
ACTION_MARGIN_SECONDS = 12.0
MIN_ACTION_WINDOW_SECONDS = 5.0
INPUT_LEAF = "guest-input"
FRAME_PREFIX = "guest-frame-"
TEMP_PREFIX = ".g02-frame-"
STALE_TEMP_SECONDS = 60.0


class Refusal(Exception):
    pass


def require(condition, code):
    if not condition:
        raise Refusal(code)


def guest_action(args):
    """Use one native input unit. The qualified Notepad profile types ASCII."""
    if args["op"] == "focus":
        return {"type": "focus"}
    if "text" in args:
        text = args["text"]
        require(isinstance(text, str) and re.fullmatch(r"[ -~]{1,2000}", text) is not None, "policy_denied")
        return {"type": "type", "text": text}
    keys = args["keys"]
    require(isinstance(keys, list) and 1 <= len(keys) <= 8
            and all(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_]+", key) for key in keys)
            and len("+".join(keys)) <= 32, "policy_denied")
    return {"type": "key", "keys": keys}


def active_slot(adapter, attempt, inventory, persisted, launch_receipt, expires):
    """Check the active incarnation under the caller's slot delivery fence."""
    if any(os.path.lexists(attempt / leaf) for leaf in
           ("stop-request.json", "desk-stop-fenced.json", "terminal-stop.json")):
        raise Refusal("DESK_STOPPED")
    require(time.monotonic_ns() < expires, "DESK_EXPIRED")
    claim = inventory["claim"]
    logical = adapter._resolve_logical_desk_id(attempt, claim)
    slot_path = attempt.parent / f"active-desk-incarnation-{logical}.json"
    require(persisted.get("active_incarnation_path") == str(slot_path), "DESK_CUSTODY_UNPROVED")
    active = driver.read_record(slot_path)
    expected = {
        "schema": "vp.active_desk_incarnation/v1",
        "slot_id": claim["slot_id"], "logical_desk_id": logical,
        "attempt_id": claim["attempt_id"], "boot_id": persisted["boot_id"],
        "incarnation": inventory["incarnation"],
        "launch_receipt_sha256": driver.digest(launch_receipt),
    }
    require(active == expected, "DESK_REPLACED")


def current_frame(adapter, cap):
    """Observe the desk's own authenticated Core surface."""
    sid = cap["surface_id"]
    sock, reader, sequence = adapter._core_connect_role(
        cap["core_socket_path"], cap["core_session_id"],
        cap["core_regs"]["agent"], cap["core_regs"]["core"], timeout_s=3.0,
    )
    try:
        request_prefix = f"b5-{sequence}-"
        adapter._core_send_envelope(
            sock, cap["core_session_id"], cap["core_regs"]["agent"]["endpoint"],
            cap["core_regs"]["core"]["endpoint"], sequence,
            {"schema": "mv_tool_call/v0.2", "request_id": request_prefix + "capture",
             "op": "observe", "args": {"surface_id": sid}},
        )
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            sock.settimeout(max(0.001, deadline - time.monotonic()))
            line = reader.readline((1 << 20) + 1)
            require(line.endswith(b"\n") and len(line) <= 1 << 20, "DESK_CAPTURE_UNAVAILABLE")
            body = driver.decode(line)["body"]
            if (body.get("schema") != "mv_tool_result/v0.2" or body.get("op") != "observe"
                    or not isinstance(body.get("request_id"), str)
                    or re.fullmatch(re.escape(request_prefix) + r"[0-9a-f]{12}", body["request_id"]) is None):
                continue
            require(body.get("status") == "ok", "DESK_CAPTURE_UNAVAILABLE")
            frame = (body.get("observation") or adapter.obs_res_fallback(body))["frame_ref"]
            require(frame["surface_id"] == sid and frame["format"] == "rgb24", "DESK_CAPTURE_UNAVAILABLE")
            return frame
        raise Refusal("DESK_CAPTURE_UNAVAILABLE")
    finally:
        reader.close()
        sock.close()


def guest_document(adapter, persisted, ram_dir, deadline):
    """Export the editor's saved note through the native, read-only download path."""
    cap = persisted["capsule"]
    helper = Path(cap["srf_surface_path"])
    require(helper == Path(cap["capsule_root"]) / "srf-bin" / "srf-identity-surface", "DESK_CUSTODY_UNPROVED")
    _, _, sha, fd, _ = adapter._open_verified_file(
        helper, "desk document exporter", None, executable=True, private=True, keep_fd=True,
    )
    try:
        require(sha == persisted["vm_holders"]["srf_surface_binary"]["sha256"], "DESK_CUSTODY_UNPROVED")
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": cap["capsule_root"],
            "SRF_IDENTITY_STORE_ROOT": cap["store_root"],
            "SRF_PROXY_REGISTRY": str(Path(cap["store_root"]) / "proxies.json"),
            "SRF_CAPSULE_REGISTRY": str(Path(cap["capsule_root"]) / "registry"),
            "SRF_VM_RESOLVED_PLAN": cap["plan_path"],
        }
        argv = [f"/proc/self/fd/{fd}", "downloads", "--container", cap["container_name"],
                "--state-dir", cap["srf_state_dir"], "--timeout", "4s"]
        with tempfile.TemporaryFile(dir=ram_dir) as output:
            result = subprocess.run(
                argv, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                env=env, pass_fds=(fd,), timeout=max(0.001, deadline - time.monotonic()),
            )
            require(result.returncode == 0, "DESK_CAPTURE_UNAVAILABLE")
            output.seek(0)
            raw = output.read(MAX_REQUEST_BYTES + 1)
        # The listing only decides whether a document exists: an oversized or
        # truncated one leaves the verified frame capturable and the text absent.
        if len(raw) > MAX_REQUEST_BYTES:
            return None
        try:
            rows = json.loads(raw) or []
        except (ValueError, UnicodeError):
            return None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return None
        note = next((row for row in rows if row.get("name") == GUEST_DOCUMENT), None)
        if note is None:
            return None
        require(type(note.get("bytes")) is int and 0 <= note["bytes"] <= MAX_DOCUMENT_BYTES,
                "DESK_DOCUMENT_TOO_LARGE")
        with tempfile.TemporaryDirectory(prefix="g02-note-", dir=ram_dir) as exported:
            result = subprocess.run(
                [*argv, "--export", GUEST_DOCUMENT, "--to", exported],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=env, pass_fds=(fd,), timeout=max(0.001, deadline - time.monotonic()),
            )
            require(result.returncode == 0, "DESK_CAPTURE_UNAVAILABLE")
            path = Path(exported) / GUEST_DOCUMENT
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as note_file:
                info = os.fstat(note_file.fileno())
                require(stat.S_ISREG(info.st_mode) and info.st_size == note["bytes"], "DESK_CAPTURE_UNAVAILABLE")
                raw = note_file.read(MAX_DOCUMENT_BYTES + 1)
                require(len(raw) == note["bytes"], "DESK_CAPTURE_UNAVAILABLE")
                return raw.decode("utf-8")
    finally:
        os.close(fd)


def sweep_stale_frames(ram_dir):
    """Keep the frame ring bounded under the caller's slot delivery fence."""
    now = time.time()
    frames = []
    with os.scandir(ram_dir) as files:
        for entry in files:
            if entry.name.startswith(TEMP_PREFIX):
                # A killed capture leaks its dot temp; never count or keep it.
                try:
                    if now - entry.stat(follow_symlinks=False).st_mtime > STALE_TEMP_SECONDS:
                        os.unlink(entry.path)
                except OSError:
                    pass
            elif entry.name.startswith(FRAME_PREFIX):
                try:
                    frames.append((entry.stat(follow_symlinks=False).st_mtime, entry.path))
                except OSError:
                    pass
    while len(frames) >= MAX_CAPTURES:
        _, oldest = min(frames)
        os.unlink(oldest)
        frames.remove((_, oldest))


def capture(adapter, attempt, inventory, persisted, launch_receipt, expires, fence):
    cap = persisted["capsule"]
    ram_dir = Path(persisted["shm"]["path"])
    ram_info = ram_dir.lstat()
    require(stat.S_ISDIR(ram_info.st_mode) and ram_info.st_uid == os.getuid()
            and stat.S_IMODE(ram_info.st_mode) == 0o700 and ram_dir.resolve(strict=True) == ram_dir
            and (str(ram_info.st_dev), str(ram_info.st_ino)) ==
                (persisted["shm"]["device"], persisted["shm"]["inode"])
            and adapter._fs_magic(ram_dir) == TMPFS_MAGIC, "DESK_CUSTODY_UNPROVED")
    ref = current_frame(adapter, cap)
    source = Path(ref["ramws_path"])
    initial = Path(cap["initial_frame"]["ramws_path"])
    require(source.parent == initial.parent and source.is_absolute()
            and source.resolve(strict=True) == source, "DESK_CAPTURE_UNAVAILABLE")
    width, height = ref["width"], ref["height"]
    require(type(width) is int and type(height) is int
            and 1 <= width <= 1280 and 1 <= height <= 900, "DESK_CAPTURE_UNAVAILABLE")
    _, pixels, sha, fd, _ = adapter._open_verified_file(
        source, "desk frame", None, private=True, max_bytes=MAX_FRAME_BYTES,
        keep_fd=True, code="DESK_CAPTURE_UNAVAILABLE",
    )
    try:
        require(os.fstat(fd).st_mode & 0o077 == 0 and len(pixels) == width * height * 3
                and sha == ref["sha256"], "DESK_CAPTURE_UNAVAILABLE")
    finally:
        os.close(fd)
    document = guest_document(adapter, persisted, ram_dir, time.monotonic() + 9.0)
    target = ram_dir / f"{FRAME_PREFIX}{sha}.rgb"
    # The frame name is content addressed and the bytes never change, so only
    # publication takes the slot fence: a 3.4 MB write must not block guest input.
    with tempfile.NamedTemporaryFile(dir=ram_dir, prefix=TEMP_PREFIX) as output:
        output.write(pixels)
        output.flush()
        os.fsync(output.fileno())
        with adapter._exclusive_file_lock(fence):
            active_slot(adapter, attempt, inventory, persisted, launch_receipt, expires)
            current_ram = ram_dir.lstat()
            require((current_ram.st_dev, current_ram.st_ino) == (ram_info.st_dev, ram_info.st_ino)
                    and current_ram.st_uid == os.getuid()
                    and stat.S_IMODE(current_ram.st_mode) == 0o700,
                    "DESK_CUSTODY_UNPROVED")
            # A published frame is content addressed: returning it must not
            # count as a new capture or compete with the ring for a slot.
            if os.path.lexists(target):
                require(driver.private_read(target, limit=MAX_FRAME_BYTES) == pixels, "DESK_CAPTURE_UNAVAILABLE")
            elif not os.path.lexists(output.name):
                raise Refusal("DESK_CAPTURE_UNAVAILABLE")
            else:
                sweep_stale_frames(ram_dir)
                require(not os.path.lexists(target), "DESK_CAPTURE_UNAVAILABLE")
                os.link(output.name, target, follow_symlinks=False)
                driver.sync_directory(ram_dir)
    result = {"frame": {"path": str(target), "sha256": sha, "format": "rgb24", "width": width, "height": height}}
    if document is not None:
        result["document"] = document
    return result


def input_record(attempt, invocation):
    """Key a guest delivery by the caller's request id."""
    return attempt / INPUT_LEAF / f"{driver.digest(invocation)}.json"


def deliver(adapter, attempt, inventory, persisted, launch_receipt, expires, fence, args,
            invocation, budget_s):
    """Persist a delivery intent before dispatch and preserve uncertain attempts."""
    action = guest_action(args)
    action_digest = driver.digest(action)
    record = input_record(attempt, invocation)
    require(budget_s - ACTION_MARGIN_SECONDS >= MIN_ACTION_WINDOW_SECONDS, "policy_denied")
    intent = {"schema": "vp.desk_guest_input/v1", "action_sha256": action_digest,
              "capsule_id": args["capsule_id"], "incarnation": args["incarnation"],
              "launch_receipt_sha256": driver.digest(launch_receipt), "result": None}
    with adapter._exclusive_file_lock(fence):
        active_slot(adapter, attempt, inventory, persisted, launch_receipt, expires)
        try:
            record.parent.mkdir(mode=0o700)
        except FileExistsError:
            pass
        leaf = record.parent.lstat()
        require(stat.S_ISDIR(leaf.st_mode) and leaf.st_uid == os.getuid()
                and stat.S_IMODE(leaf.st_mode) == 0o700, "DESK_CUSTODY_UNPROVED")
        if os.path.lexists(record):
            prior = driver.read_record(record)
            require(prior.get("schema") == intent["schema"] and prior.get("capsule_id") == intent["capsule_id"],
                    "DESK_DELIVERY_UNCERTAIN")
            # An earlier writer recorded the action instead of its digest.
            prior_digest = prior.get("action_sha256") if "action_sha256" in prior else driver.digest(prior.get("action"))
            require(prior_digest == action_digest, "REQUEST_ID_CONFLICT")
            # A record written for another incarnation must not answer for this
            # desk; older records carry no binding and stay uncertain.
            if "incarnation" in prior or "launch_receipt_sha256" in prior:
                require(prior.get("incarnation") == intent["incarnation"]
                        and prior.get("launch_receipt_sha256") == intent["launch_receipt_sha256"],
                        "DESK_REPLACED")
            if isinstance(prior.get("result"), dict):
                return prior["result"]
            raise Refusal("DESK_DELIVERY_UNCERTAIN")
        driver.write_record(record, intent)
        driver.sync_directory(attempt)
    receipt = adapter.dispatch(inventory, attempt, inventory["incarnation"], expires, action=action,
                               action_timeout_s=budget_s - ACTION_MARGIN_SECONDS)
    if type(receipt.get("dispatches")) is not int or receipt["dispatches"] != 1 or receipt.get("focus_verified") is not True:
        code = receipt.get("code") or "UNCERTAIN_OUTCOME"
        if code == "SURFACE_NOT_AGENT_CONTROLLED":
            code = "CONTROL_REVOKED"
        if receipt.get("dispatches") == 0 and receipt.get("undelivered") is True:
            with adapter._exclusive_file_lock(fence):
                record.unlink()
                driver.sync_directory(record.parent)
        raise Refusal(code)
    result = {field: receipt[field] for field in ("proposal_id", "surface_id", "focus_verified")}
    with adapter._exclusive_file_lock(fence):
        driver.write_record(record, {**intent, "result": result}, replace=True)
    return result


def validate_request(run_id, args, invocation):
    require(isinstance(args, dict) and isinstance(args.get("op"), str)
            and args["op"] in DESK_OPERATIONS and args.get("capsule_id") == f"desk-{run_id}"
            and isinstance(args.get("incarnation"), str) and bool(args["incarnation"]), "policy_denied")
    if args["op"] == "input":
        require(set(args) in (TARGET_FIELDS | {"text"}, TARGET_FIELDS | {"keys"}), "policy_denied")
    else:
        require(set(args) == TARGET_FIELDS, "policy_denied")
    if args["op"] != "guest_frame":
        require(isinstance(invocation, str) and 0 < len(invocation) <= MAX_INVOCATION_CHARS, "policy_denied")


def perform(config_path, run_id, args, invocation=None, budget_s=55.0):
    validate_request(run_id, args, invocation)
    config, journal_root = driver.owner_config(config_path)
    attempt = driver.prepare_attempt(journal_root, run_id, create=False)
    require(attempt is not None, "DESK_NOT_OPEN")
    recovery = driver.command(config_path, run_id, "--stop")
    with driver.owned(attempt):
        require(not any(os.path.lexists(attempt / leaf) for leaf in
                        ("stop-request.json", "desk-stop-fenced.json", "terminal-stop.json")), "DESK_STOPPED")
        opened = driver.read_record(attempt / "terminal-open.json")
        require(opened.get("outcome") == "opened" and opened.get("run") == run_id, "DESK_NOT_OPEN")
        header = driver.read_record(attempt / "attempt.json")
        require(header.get("owner_sha256") == driver.owner_identity(config), "DESK_TRANSACTION_MISMATCH")
        tools_key, main_key, _ = driver.load_signers(config)
        custody = driver.DeskCustody(
            driver.DeskContract(config["contract_root"]), config["socket_path"], host_id=config["host_id"],
            tools_key=tools_key, main_key=main_key, journal_root=journal_root, clock=time.monotonic_ns,
            recovery=recovery,
        )
        ledger_path, identity = driver.established_ledger(attempt, config, run_id, custody)
        require(ledger_path is not None and identity is not None, "LIVE_LINES_REQUIRED")
        ledger = driver.Ledger(ledger_path, run_id, identity=identity)
        require(ledger.events() == {"START"}, "DESK_NOT_OPEN")
        grant, _ = driver.load_grant(attempt, custody, recovery)
        require(grant.get("admission_request_id") == driver.transactions(run_id)["grant"],
                "DESK_TRANSACTION_MISMATCH")
        invocation_id = driver._existing_grant_invocation(ledger, custody, grant, recovery)
        require(invocation_id == header.get("tools_invocation_id"), "TOOLS_NEXT_INVOCATION_CHANGED")
        adapter = driver.load_desk_adapter(config["adapter"])
        driver.verify_live_opened_desk(attempt, custody, config, adapter, opened, recovery, recovery,
                                       config_path=config_path)
        launch = driver.read_record(attempt / "launch.json")
        inventory = launch["inventory"]
        persisted = driver.read_record(attempt / "desk-custody.json")
        require(args["incarnation"] == inventory["incarnation"], "DESK_REPLACED")
        claim = inventory["claim"]
        require(adapter._verify_custody_record(persisted, expected_attempt_id=claim["attempt_id"],
                expected_boot_id=grant["boot_id"], expected_claim=claim)
                and persisted.get("tools_invocation_id") == invocation_id, "DESK_CUSTODY_UNPROVED")
        expiry = int(opened["expires_mono_ns"])
        slot_path = attempt.parent / f"active-desk-incarnation-{adapter._resolve_logical_desk_id(attempt, inventory['claim'])}.json"
        fence = adapter._desk_delivery_fence(slot_path)
        if args["op"] == "guest_frame":
            with adapter._exclusive_file_lock(fence):
                active_slot(adapter, attempt, inventory, persisted, launch["launch_receipt"], expiry)
            result = capture(adapter, attempt, inventory, persisted, launch["launch_receipt"], expiry, fence)
        else:
            result = deliver(adapter, attempt, inventory, persisted, launch["launch_receipt"], expiry,
                             fence, args, invocation, budget_s)
        return {**result, "capsule_id": f"desk-{run_id}", "incarnation": args["incarnation"]}


def options(argv):
    """Read the invocation key and the caller's remaining budget."""
    invocation, budget_s, rest = None, 55.0, list(argv)
    require(len(rest) >= 2 and driver.RUN_ID.fullmatch(rest[1]) is not None, "policy_denied")
    index = 2
    while index < len(rest):
        require(index + 1 < len(rest), "policy_denied")
        flag, value = rest[index], rest[index + 1]
        if flag == "--invocation":
            # Any contract-valid request id is legal: the delivery record is
            # keyed by its digest, never by the raw token.
            require(invocation is None and 0 < len(value) <= MAX_INVOCATION_CHARS, "policy_denied")
            invocation = value
        elif flag == "--budget-seconds":
            try:
                budget_s = float(value)
            except (TypeError, ValueError):
                raise Refusal("policy_denied") from None
            require(0.001 <= budget_s <= 120.0, "policy_denied")
        else:
            raise Refusal("policy_denied")
        index += 2
    return invocation, budget_s


def emit(payload):
    """Write one JSON line; a closed pipe must not leak a traceback or change rc."""
    try:
        sys.stdout.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass


def main(argv):
    try:
        invocation, budget_s = options(argv)
        require(driver.MISSING_RUNTIME is None, "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
        try:
            raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
        except AttributeError:
            raise Refusal("policy_denied") from None
        require(0 < len(raw) <= MAX_REQUEST_BYTES, "policy_denied")
        try:
            args = driver.decode(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise Refusal("policy_denied") from None
        result = perform(argv[0], argv[1], args, invocation, budget_s)
    except Refusal as error:
        code = str(error)
    except driver.DriverRefusal as error:
        code = error.reply["code"]
    except Exception as error:
        if driver.MISSING_RUNTIME is None and isinstance(error, driver.DeskRefusal):
            code = error.reply["code"]
        elif isinstance(error, FileNotFoundError):
            code = "DESK_NOT_OPEN"
        elif isinstance(error, BlockingIOError):
            code = "OWNER_BUSY"
        else:
            code = "DESK_CUSTODY_UNPROVED"
    else:
        emit({"result": result})
        return 0
    emit({"code": code})
    return 3


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
