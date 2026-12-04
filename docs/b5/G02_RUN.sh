#!/usr/bin/env bash
# Run only from a qualified Atalaya attach environment and a capped owner scope.
set -euo pipefail
unset DISPLAY WAYLAND_DISPLAY
if [[ ${1-} == --private ]]; then
    shift
    exec python3 -B "$(dirname -- "$0")/g02_private_runtime.py" "$@"
fi
exec python3 -B - "$0" "$@" <<'PY'
from contextlib import closing
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time


# A published frame is one RGB24 capture on the desk's shared-memory tmpfs. The
# runner opens that frame once and verifies the descriptor, never the name twice.
FRAME_ROOT = Path("/dev/shm")
FRAME_BYTES = 1280 * 900 * 3
# The desk publishes frames content addressed into one ring per attempt, so a
# frame's name is the digest of its bytes and an identical observation reuses
# the file it was first published as. The attempt directory, not that file's
# modification time, is what binds a capture to the active incarnation.
CAPTURE_PREFIX = "guest-frame-"
DELIVERY_SETTLE_S = 20.0


def refusal_document(reason, code):
    lane = globals().get("lane")
    current_run = globals().get("run_id")
    if (current_run and not globals().get("retired", False)
            and globals().get("owner_path") and globals().get("ledger_path")):
        argv = [sys.executable, "-B", str(root / "daemon-adapter/tools/b5_desk_driver.py"),
                "--config", str(owner_path), "--run-id", current_run, "--stop",
                "--live-lines", str(ledger_path)]
    else:
        argv = ["bash", sys.argv[1] if lane in {"cli", "mcp"} else "docs/b5/G02_RUN.sh",
                lane if lane in {"cli", "mcp"} else "cli"]
    scope = "current_lane" if "--stop" in argv else "after_required_evidence"
    return {"outcome": "refused", "code": code, "reason": reason, "run": current_run,
            "retry_after": None, "retry_on": "qualified_evidence_changed",
            "next_command": {"argv": argv, "scope": scope}}


class DeferredRefusal:
    def __init__(self, message, code):
        self.message, self.code, self.cleanup = message, code, None

    def __str__(self):
        document = (self.message if isinstance(self.message, dict)
                    else refusal_document(self.message, self.code))
        if self.cleanup is not None:
            document = {**document, "cleanup_refusal": self.cleanup}
        return json.dumps(document, sort_keys=True, ensure_ascii=True)


class StepRefusal:
    """Promote a public-entry refusal into the runner's boundary document.

    The document is rendered only after the cleanup stack has unwound, so the
    emitted command reflects the run's final retirement state.
    """

    def __init__(self, step, refusal):
        self.step, self.refusal, self.cleanup = step, refusal, None

    def __str__(self):
        document = refusal_document(str(self.refusal.get("reason") or "The public entry refused the step."),
                                    str(self.refusal.get("code") or "G02_EVIDENCE_REFUSED"))
        for field in ("retry_after", "retry_on"):
            if field in self.refusal:
                document[field] = self.refusal[field]
        document.update({"step": self.step, "refusal": self.refusal})
        if self.cleanup is not None:
            document["cleanup_refusal"] = self.cleanup
        return json.dumps(document, sort_keys=True, ensure_ascii=True)


def fail(message, code="G02_EVIDENCE_REFUSED"):
    # Python renders the exit value only after the cleanup stack has unwound.
    raise SystemExit(DeferredRefusal(message, code))


def require(value, message):
    if not value:
        fail(message)
    return value


def run(argv, *, env=None, data=None, timeout=70):
    try:
        return subprocess.run(argv, env=env, input=data, capture_output=True,
                              text=True, timeout=timeout, check=False)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        fail("The runner could not execute a required command within its deadline.")


def json_record(raw):
    try:
        record = json.loads(raw)
    except (ValueError, RecursionError):
        fail("The runner received an invalid JSON record.")
    return require(record if isinstance(record, dict) else None,
                   "The runner expected a JSON object.")


def decode(result):
    if result.stderr:
        diagnostic = json_record(result.stderr)
        require(diagnostic.get("schema") == "vp.desk_refusal/v1",
                "The public entry emitted an unexpected diagnostic.")
        if not result.stdout:
            return diagnostic
    return json_record(result.stdout)


def invoke(tool, args, request_id, lane, *, overrides=None):
    verb = {"vp_capsule_call": "capsule", "vp_guest_call": "guest", "vp_capture_call": "capture"}[tool]
    env = {**os.environ, **(overrides or {})}
    if lane == "mcp":
        rpc = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
               "params": {"name": tool, "arguments": {
                   **args, "session_id": session_id,
                   "request_id": request_id, "dry_run": False,
               }}}
        reply = decode(run([sys.executable, "-B", str(mcp_path)], env=env, data=json.dumps(rpc) + "\n"))
        result = reply["result"]
        doc = result.get("_meta", {}).get("viewpoint/r34_refusal") if result["isError"] else None
        return not result["isError"], doc or json_record(result["content"][0]["text"])
    envelope = {"schema": "vp.control.req/v1", "request_id": request_id, "op": tool,
                "context": {"session_id": session_id, "caller": "agent", "agent_instance": agent},
                "args": args, "dry_run": False}
    request_path = scratch / "request.json"
    request_path.write_text(json.dumps(envelope), encoding="utf-8")
    reply = run([sys.executable, "-B", "-m", "metaviewer_agents.mvctl", verb,
                 "--config", os.environ["MV_CORE_CONFIG"], "--socket", os.environ["MV_CORE_SOCKET"],
                 "--session-id", session_id, "--agent-instance", agent,
                 "--core-instance", os.environ["MV_CORE_INSTANCE"], "--timeout-ms", "60000",
                 "--max-line-bytes", "65536", "--max-reply-bytes", "65536", "--json-arg", str(request_path)],
                env=env)
    doc = decode(reply)
    if reply.returncode != 0 and doc.get("schema") == "vp.control.reply/v1" and doc.get("evidence"):
        evidence = doc["evidence"][0]
        raw = read_owned(evidence["path"])
        require(hashlib.sha256(raw).hexdigest() == evidence["sha256"],
                "The CLI r34 evidence digest did not verify.")
        doc = json_record(raw)
    return reply.returncode == 0, doc


def call(tool, args, label, lane):
    global run_id
    ok, doc = invoke(tool, args, f"{tag}-{label}", lane)
    if not ok or doc.get("ok") is not True:
        fields = ("code", "reason", "retry_after", "retry_on", "next_command", "run")
        refusal = {field: doc[field] for field in fields if field in doc}
        missing = [field for field in fields[:5] if field not in refusal]
        require(not missing,
                f"The {label} refusal is missing required fields: {', '.join(missing)}.")
        refused_run = refusal.get("run")
        if isinstance(refused_run, str) and re.fullmatch(r"[a-f0-9]{32}", refused_run):
            # Bind the refused run so the deferred document settles it after cleanup.
            require(globals().get("run_id") in (None, refused_run),
                    "The public refusal named a run other than the open desk.")
            run_id = refused_run
        if refusal.get("code") == "DESK_CAPSULE_START_FAILED" and isinstance(refused_run, str) and re.fullmatch(
                r"[a-f0-9]{32}", refused_run):
            from qemu_desk_launch import read_custodian_refusal_evidence

            refusal.update(read_custodian_refusal_evidence(Path(owner_doc["journal_root"]) / f"desk-{refused_run}"))
        raise SystemExit(StepRefusal(label, refusal))
    return doc


def wait_for_operator(prompt):
    """The program itself arrives on stdin, so the operator confirms on the terminal."""
    print(prompt, flush=True)
    try:
        with open("/dev/tty", "r", encoding="utf-8") as terminal:
            line = terminal.readline()
    except OSError:
        line = ""
    require(line != "", "The operator did not confirm the ViewPoint action (no controlling terminal).")


def read_owned(path, limit=262_144, *, source_file=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            forbidden_mode = 0o002 if source_file else 0o022
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and info.st_nlink == 1 and not info.st_mode & forbidden_mode,
                    "Desk evidence is not an owned, single-link regular file.")
            require(info.st_size <= limit, "Oversized desk evidence.")
            raw = stream.read(limit + 1)
            require(len(raw) == info.st_size and os.fstat(stream.fileno()).st_ctime_ns == info.st_ctime_ns,
                    "Desk evidence changed during the read.")
    except OSError as error:
        if error.errno == errno.ELOOP:
            fail("Desk evidence is a symbolic link the runner refuses to follow.")
        fail("The runner could not open or read owned desk evidence.")
    require(len(raw) <= limit, "Oversized desk evidence.")
    return raw


def read_private(path, limit=262_144):
    return json_record(read_owned(path, limit))


def write_private(path, data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def last_core_record(events):
    latest = 0
    with os.scandir(events) as entries:
        for count, entry in enumerate(entries, 1):
            require(count <= 100_000, "The desk's Core journal exceeded its record ceiling.")
            if entry.name.endswith(".json") and entry.name[:-5].isascii() and entry.name[:-5].isdigit():
                latest = max(latest, int(entry.name[:-5]))
    return latest


def emulate_ui_switch(binding, role, request_id):
    from qemu_desk_launch import _core_connect_role, _core_send_envelope

    session = binding["core_session_id"]
    ui, core = (binding["core_regs"][name] for name in ("ui", "core"))
    sock, reader, sequence = _core_connect_role(binding["core_socket_path"], session, ui, core)
    with closing(sock), closing(reader):
        _core_send_envelope(sock, session, ui["endpoint"], core["endpoint"], sequence, {
            "schema": "metaviewer.role_switch/v0.3", "request_id": request_id,
            "role": role, "surface_id": binding["surface_id"],
        })


def operator_switch(capsule, human):
    from qemu_desk_launch import _verify_custody_record

    attempt = Path(owner_doc["journal_root"]) / capsule
    custody = read_private(attempt / "desk-custody.json")
    grant = read_private(attempt / "grant.json")
    require(_verify_custody_record(custody, expected_attempt_id=grant["attempt_id"],
                                   expected_boot_id=grant["boot_id"]),
            "The desk's UI attachment has no verified custody record.")
    binding = custody["capsule"]
    surface, session = binding["surface_id"], binding["core_session_id"]
    require(isinstance(session, str) and session.startswith("b5-") and Path(session).name == session,
            "The desk has no bound Core session.")
    events = attempt / "core-state" / "metaviewer" / "sessions" / session / "events"
    after = last_core_record(events)
    role = "human" if human else "agent"
    request_id = None
    if private_mode:
        request_id = f"{tag}-ui-{role}"
        emulate_ui_switch(binding, role, request_id)
    else:
        action = "Take control" if human else "Release control"
        wait_for_operator(f"Operator: click {action} on desk {surface} in the ViewPoint app, then press Enter: ")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        receipt = role_switch_receipt(events, after, surface, binding["core_regs"]["ui"]["endpoint"], human,
                                      request_id)
        if receipt:
            receipt = {"run": capsule.removeprefix("desk-"), "session_id": session, "surface_id": surface,
                       "role": role, "ui_sender": "emulated" if private_mode else "human", **receipt}
            print(json.dumps({"operator_switch": receipt}, sort_keys=True), flush=True)
            return receipt
        time.sleep(0.1)
    fail("The desk's Core journal has no correlated UI role-switch receipt.")


def role_switch_receipt(events, after, surface, endpoint, human, request_id):
    latest = last_core_record(events)
    require(0 <= latest - after <= 1024, "Unable to bound the new operator action in the Core journal.")
    begins = {}
    for sequence in range(after + 1, latest + 1):
        event = read_private(events / f"{sequence}.json", limit=4 * 1024 * 1024)
        entry = event["input"]
        if (event["schema"] != "metaviewer.event/v1" or entry.get("surface_id") != surface
                or event["outcome"]["reason"] is not None):
            continue
        request = entry.get("request_id")
        if not isinstance(request, str) or (request_id is not None and request != request_id):
            continue
        if (entry["event"] == "BeginRoleSwitch" and entry.get("human") is human
                and entry.get("fenced") is True and entry.get("sender") == endpoint):
            begins[request] = sequence
        if entry["event"] == "FinishRoleSwitch" and entry.get("success") is True and request in begins:
            return {"request_id": request, "begin_record": begins[request], "finish_record": sequence}
    return None


def capture_directory(custody):
    """Return the desk's own capture directory record from its custody."""
    shm = custody.get("shm")
    require(isinstance(shm, dict) and isinstance(shm.get("path"), str) and shm["path"]
            and isinstance(shm.get("device"), str) and isinstance(shm.get("inode"), str),
            "The desk custody record names no capture directory.")
    return shm


def capture_ring(directory):
    """Name the frames already published in the desk's own capture ring."""
    try:
        entries = os.scandir(directory)
    except OSError:
        fail("The active desk capture directory is missing from its shared-memory tmpfs.")
    published = set()
    with entries:
        for entry in entries:
            if entry.name.startswith(CAPTURE_PREFIX) and entry.name.endswith(".rgb"):
                published.add(entry.name)
    return published


def publication_mode(ring, name):
    """Answer how a capture was published; the desk ring is content addressed."""
    return "content_addressed" if name in ring else "published"


def frame_payload(result, *, desk_shm=None):
    frame = result["frame"]
    declared = Path(frame["path"])
    try:
        canonical = declared.resolve(strict=False)
    except (OSError, RuntimeError):
        fail("The guest frame path could not be resolved inside its capture directory.")
    require(declared.is_relative_to(FRAME_ROOT) and canonical == declared,
            "The guest frame is outside its shared-memory capture directory.")
    require(declared != FRAME_ROOT,
            "The guest frame must name one file inside its shared-memory capture directory.")
    if desk_shm is not None:
        home = Path(desk_shm["path"])
        try:
            mount = home.lstat()
        except OSError:
            fail("The active desk capture directory is missing from its shared-memory tmpfs.")
        require(home.is_absolute() and declared.parent == home
                and stat.S_ISDIR(mount.st_mode) and mount.st_uid == os.getuid()
                and stat.S_IMODE(mount.st_mode) == 0o700
                and (str(mount.st_dev), str(mount.st_ino)) == (desk_shm["device"], desk_shm["inode"]),
                "The guest frame is not one capture of the active desk directory.")
        require(declared.name == f"{CAPTURE_PREFIX}{frame['sha256']}.rgb",
                "The guest frame is not the content-addressed capture its digest names.")
    try:
        descriptor = os.open(declared, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        fail("The guest frame is missing from its shared-memory capture directory.")
    except OSError:
        fail("The guest frame could not be opened inside its shared-memory capture directory.")
    stream = None
    try:
        try:
            info = os.fstat(descriptor)
        except OSError:
            fail("The guest frame could not be inspected inside its shared-memory capture directory.")
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_dev == FRAME_ROOT.stat().st_dev
                and not info.st_mode & 0o022,
                "The guest frame is not a private file on the capture tmpfs.")
        require(info.st_nlink == 1, "The guest frame is not a single-link private capture.")
        require(info.st_size == FRAME_BYTES, "The guest frame is not one full RGB24 frame.")
        stream = os.fdopen(descriptor, "rb")
        descriptor = -1
        try:
            pixels = stream.read(FRAME_BYTES + 1)
        except OSError:
            fail("The guest frame could not be read inside its shared-memory capture directory.")
    finally:
        if stream is not None:
            stream.close()
        if descriptor >= 0:
            os.close(descriptor)
    require(frame["format"] == "rgb24" and (frame["width"], frame["height"]) == (1280, 900)
            and len(pixels) == FRAME_BYTES
            and hashlib.sha256(pixels).hexdigest() == frame["sha256"], "Guest frame digest did not verify.")
    return frame, pixels


def read_notepad_region(pixels, top, bottom, *, filename=False):
    # The qualified Notepad fills the framebuffer. The file entry and the
    # first editor line are in separate horizontal bands.
    width = 512
    image = f"P6\n{width} {bottom - top}\n255\n".encode() + b"".join(
        pixels[row * 1280 * 3:(row * 1280 + width) * 3] for row in range(top, bottom)
    )
    characters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz "
    if filename:
        characters += "."
    try:
        ocr = subprocess.run(
            [os.environ.get("G02_OCR", "tesseract"), "stdin", "stdout", "--psm", "7",
             "-c", f"tessedit_char_whitelist={characters}"],
            input=image, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=15,
        )
        return ocr.stdout.decode("utf-8").strip().upper()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        fail("The runner could not read the frame region (OCR unavailable).")


def note_observation(result, marker, previous_sha):
    """Answer whether this one capture already shows the saved marker in both fields."""
    frame, pixels = frame_payload(result)
    return verified_note(frame, pixels, result.get("document"), marker, previous_sha)


def verified_note(frame, pixels, document, marker, previous_sha):
    if not isinstance(document, str) or document.strip() != marker:
        return None
    if frame["sha256"] == previous_sha:
        return None
    if read_notepad_region(pixels, 0, 34, filename=True) != "NOTE.TXT":
        return None
    if read_notepad_region(pixels, 35, 65) != marker:
        return None
    return {"frame": frame, "document_sha256": hashlib.sha256(document.encode("utf-8")).hexdigest()}


def saved_note(target, lane, label, marker, previous_sha, deadline_s=45.0, *, retain=None):
    """Poll the guest until the save is observable.

    The public delivery returns at the injection boundary, so one capture cannot
    tell "not painted yet" from "not saved". Each attempt takes its own request
    id and the settle stops at a fixed deadline.
    """
    deadline = time.monotonic() + deadline_s
    for attempt in range(1, 1000):
        capture_label = f"{label}-{attempt}"
        result = call("vp_capture_call", {"op": "guest_frame", **target}, capture_label, lane)["result"]
        if retain is not None:
            require(all(result.get(key) == value for key, value in target.items()),
                    "The saved capture does not bind the open incarnation.")
        frame, pixels = frame_payload(result)
        note = verified_note(frame, pixels, result.get("document"), marker, previous_sha)
        if note is not None:
            if retain is not None:
                retain_note(retain, "after-restored-save", pixels, result["document"],
                            {**note, **target, "request_id": f"{tag}-{capture_label}"})
            return note
        require(time.monotonic() < deadline,
                f"The guest did not show {marker!r} in note.txt within {deadline_s} s.")
        time.sleep(0.25)
    fail("The guest capture settle exceeded its attempt ceiling.")


def retain_note(directory, label, pixels, document, evidence):
    write_private(directory / f"{label}.rgb", pixels)
    write_private(directory / f"{label}.txt", document)
    write_private(directory / f"{label}.json", json.dumps(evidence, sort_keys=True) + "\n")


def released_note(target, lane, marker, refused_note, role_receipt):
    label = "capture-before-restored-input"
    attempt = Path(owner_doc["journal_root"]) / target["capsule_id"]
    custody = read_private(attempt / "desk-custody.json")
    grant = read_private(attempt / "grant.json")
    desk_shm = capture_directory(custody)
    active_path = Path(custody["active_incarnation_path"])
    require(active_path.parent == attempt.parent and active_path.name.startswith("active-desk-incarnation-")
            and role_receipt.get("run") == target["capsule_id"].removeprefix("desk-")
            and role_receipt.get("role") == "agent"
            and role_receipt.get("surface_id") == custody["capsule"]["surface_id"]
            and role_receipt.get("ui_sender") in {"human", "emulated"}
            and isinstance(role_receipt.get("request_id"), str) and role_receipt["request_id"]
            and isinstance(role_receipt.get("begin_record"), int)
            and isinstance(role_receipt.get("finish_record"), int)
            and 0 < role_receipt["begin_record"] < role_receipt["finish_record"],
            "The post-release UI receipt is not the journal-bound release of this desk.")
    active_raw = read_owned(active_path)
    active = json_record(active_raw)
    require(active.get("schema") == "vp.active_desk_incarnation/v1"
            and active.get("incarnation") == target["incarnation"]
            and active.get("attempt_id") == grant["attempt_id"] and active.get("boot_id") == grant["boot_id"],
            "The post-release capture does not bind the active incarnation record.")
    ring = capture_ring(Path(desk_shm["path"]))
    reply = call("vp_capture_call", {"op": "guest_frame", **target}, label, lane)
    request_id = f"{tag}-{label}"
    require(reply.get("schema") == "vp.control.reply/v1" and reply.get("op") == "vp_capture_call"
            and reply.get("request_id") == request_id, "The post-release capture reply is uncorrelated.")
    result = reply.get("result")
    require(isinstance(result, dict) and all(result.get(key) == value for key, value in target.items()),
            "The post-release capture does not bind the open incarnation.")
    frame, pixels = frame_payload(result, desk_shm=desk_shm)
    document = result.get("document")
    note = verified_note(frame, pixels, document, marker, None)
    require(note is not None and note["document_sha256"] == refused_note["document_sha256"],
            "The verified post-release frame and export did not show the unchanged saved note.")
    require(read_owned(active_path) == active_raw,
            "The desk rebound its active incarnation during the post-release capture.")
    directory = Path(os.environ["G02_STATE"]) / f"{tag}-restoration"
    directory.mkdir(mode=0o700)
    evidence = {**note, **target, "request_id": request_id, "operator_switch": role_receipt,
                "active_incarnation": active, "desk_capture_directory": desk_shm,
                "frame_publication": publication_mode(ring, Path(frame["path"]).name)}
    retain_note(directory, "before-restored-input", pixels, document, evidence)
    print(json.dumps({"capture_before_restored_input": evidence, "evidence_directory": str(directory)},
                     sort_keys=True), flush=True)
    return note, directory


def restored_handoff(attempt, target, surface, proposals, *, focus=False):
    """Return the receiver's durable evidence pair once every handoff is in it.

    ``None`` means the receiver has not written its newest append yet, so the
    caller polls. A contradiction refuses instead of waiting for the deadline.
    """
    names = ("guest-input-gate.json", "guest-input-evidence.json")
    if not all(os.path.lexists(attempt / name) for name in names):
        return None
    gate_raw, delivery_raw = (read_owned(attempt / name) for name in names)
    gate, delivery = json_record(gate_raw), json_record(delivery_raw)
    attempt_id = gate.get("attempt_id")
    require(gate.get("schema") == "vp.guest_input_gate_evidence/v1"
            and delivery.get("schema") == "vp.qemu_desk_guest_input_evidence/v1"
            and isinstance(attempt_id, str) and attempt_id
            and delivery.get("attempt_id") == attempt_id and delivery.get("surface_id") == surface
            and gate.get("incarnation") == delivery.get("incarnation") == target["incarnation"],
            "Restored input evidence does not bind the active desk.")
    events, entries, settling = gate.get("events"), delivery.get("entries"), False
    require(isinstance(events, list) and isinstance(entries, list)
            and all(isinstance(event, dict) for event in events)
            and all(isinstance(entry, dict) for entry in entries),
            "Restored input evidence carries no readable delivery record.")
    expected = ["prepared"] if focus else ["authorized", "delivered"]
    for proposal in proposals:
        outcomes = [event["outcome"] for event in events if event.get("proposal_id") == proposal
                    and event.get("surface_id") == surface and event.get("attempt_id") == attempt_id
                    and (event.get("outcome") in {"authorized", "delivered", "undelivered", "withdrawn"}
                         or (focus and event.get("outcome") == "prepared"))]
        if outcomes != expected:
            require(outcomes == expected[:len(outcomes)],
                    "Restored input did not hand every proposal off in one ordered delivery.")
            settling = True
            continue
        delivered = sum(entry.get("proposal_id") == proposal and entry.get("observed_delivered") is True
                        and (not focus or (entry.get("action_type") == "focus"
                                          and entry.get("verdict_decision") == "admitted"
                                          and entry.get("focus_verified") is True
                                          and type(entry.get("dispatches")) is int and entry["dispatches"] == 1))
                        for entry in entries)
        require(delivered <= 1, "Restored input reported one proposal delivered more than once.")
        settling = settling or delivered == 0
    return None if settling else (gate_raw, delivery_raw)


def retain_restored_delivery(target, role_receipt, directory, replies):
    attempt = Path(owner_doc["journal_root"]) / target["capsule_id"]
    surface = role_receipt["surface_id"]
    labels = ("select-saved-note", "type-restored", "save-restored")
    require(len(replies) == len(labels), "The restored input did not report one reply per delivery.")
    proposals = {}
    for label, reply in zip(labels, replies):
        request_id = f"{tag}-{label}"
        result = reply.get("result") if isinstance(reply, dict) else None
        require(isinstance(result, dict) and reply.get("schema") == "vp.control.reply/v1"
                and reply.get("op") == "vp_guest_call" and reply.get("request_id") == request_id,
                "A restored input reply is not the correlated answer to its own request.")
        require(all(result.get(key) == value for key, value in target.items())
                and result.get("surface_id") == surface and result.get("focus_verified") is True,
                "Restored input did not bind one proposal to the active desk.")
        proposals[label] = result.get("proposal_id")
    require(all(isinstance(proposal, str) and proposal for proposal in proposals.values())
            and len(set(proposals.values())) == len(labels),
            "Restored input did not name one distinct proposal per delivery.")
    deadline = time.monotonic() + DELIVERY_SETTLE_S
    while True:
        joined = restored_handoff(attempt, target, surface, list(proposals.values()))
        if joined is not None:
            break
        require(time.monotonic() < deadline,
                "The restored input evidence did not settle before its deadline.")
        time.sleep(0.25)
    for name, raw in zip(("guest-input-gate.json", "guest-input-evidence.json"), joined):
        write_private(directory / name, raw)
    print(json.dumps({"restored_input_proposals": proposals, "evidence_directory": str(directory)},
                     sort_keys=True), flush=True)


def prepare_editor(target, lane, record_frame):
    call("vp_guest_call", {"op": "focus", **target}, "focus", lane)
    call("vp_guest_call", {"op": "input", "keys": ["ctrl", "a"], **target}, "select-filename", lane)
    call("vp_guest_call", {"op": "input", "text": "note.txt", **target}, "name", lane)
    # Tab walks Open, Save, New, then Document in the Notepad widget order.
    for step in range(1, 5):
        call("vp_guest_call", {"op": "input", "keys": ["Tab"], **target}, f"tab-{step}", lane)
    call("vp_guest_call", {"op": "input", "text": "FOCUS", **target}, "probe-editor", lane)
    deadline = time.monotonic() + 45.0
    for attempt in range(1, 1000):
        result = call("vp_capture_call", {"op": "guest_frame", **target},
                      f"editor-focus-{attempt}", lane)["result"]
        frame, pixels = frame_payload(result)
        if (read_notepad_region(pixels, 0, 34, filename=True) == "NOTE.TXT"
                and read_notepad_region(pixels, 35, 65) == "FOCUS"):
            break
        require(time.monotonic() < deadline,
                "The verified frame did not show note.txt in the filename and FOCUS in the editor.")
        time.sleep(0.25)
    else:
        fail("The editor focus settle exceeded its attempt ceiling.")
    record_frame(frame, pixels)
    call("vp_guest_call", {"op": "input", "keys": ["ctrl", "a"], **target}, "select-editor-probe", lane)
    return frame


def cu_vm_discover(lane):
    if lane == "mcp":
        request = {"jsonrpc": "2.0", "id": f"{tag}-discover", "method": "tools/list"}
        answer = run([sys.executable, "-B", str(mcp_path)], data=json.dumps(request) + "\n")
        reply = decode(answer)
        tools = reply.get("result", {}).get("tools", [])
        require(answer.returncode == 0 and reply.get("id") == request["id"] and
                {"vp_capsule_call", "vp_guest_call", "vp_capture_call"} <= {tool["name"] for tool in tools},
                "The authenticated MCP attachment does not advertise the complete desk surface.")


def run_cu_vm(config, target, lane):
    attempt = Path(owner_doc["journal_root"]) / target["capsule_id"]
    proposal_ids = set()

    def correlated(tool, args, label):
        reply = call(tool, {**args, **target}, label, lane)
        result = reply.get("result")
        require(reply.get("schema") == "vp.control.reply/v1" and reply.get("op") == tool
                and reply.get("request_id") == f"{tag}-{label}" and isinstance(result, dict)
                and all(result.get(key) == value for key, value in target.items()),
                "The CU-VM reply did not bind the request and its desk incarnation.")
        return result

    def capture(step):
        result = correlated("vp_capture_call", {"op": "guest_frame"}, f"cu-observe-{step}")
        frame, pixels = frame_payload(result, desk_shm=capture_directory(read_private(attempt / "desk-custody.json")))
        return frame, pixels, result.get("document")

    def deliver(step, args):
        result = correlated("vp_guest_call", args, f"cu-act-{step}")
        proposal, surface = result.get("proposal_id"), result.get("surface_id")
        require(isinstance(proposal, str) and proposal and proposal not in proposal_ids
                and isinstance(surface, str) and surface and result.get("focus_verified") is True,
                "The CU-VM action has no distinct acknowledged Core proposal.")
        deadline = time.monotonic() + DELIVERY_SETTLE_S
        while restored_handoff(attempt, target, surface, [proposal], focus=args["op"] == "focus") is None:
            require(time.monotonic() < deadline, "The CU-VM action has no ordered receiver delivery.")
            time.sleep(0.1)
        proposal_ids.add(proposal)
        return proposal

    try:
        sys.path.insert(0, str(root / "agents"))
        from metaviewer_agents.perception.desk_computer_use import DeskComputerUseRefused, run_notepad

        try:
            result = run_notepad(config, Path(os.environ["G02_STATE"]) / "cu-vm.jsonl",
                                 Path(config["evidence"]) / f"{lane}-{target['capsule_id']}.png",
                                 capture, deliver)
        except DeskComputerUseRefused as error:
            fail(str(error), error.code)
    except Exception:
        fail("The hosted Notepad cycle could not complete its evidence check.", "CU_VM_RUNTIME_REFUSED")
    print(json.dumps({"cu_vm_checked": result}, sort_keys=True), flush=True)


def require_cu_vm_custody(attempt, grant, claim, scope):
    from fc_boot import selected
    from qemu_desk_launch import _verify_bound_populated_zero, _verify_custody_record

    try:
        custody = read_private(attempt / "desk-custody.json")
    except (OSError, ValueError):
        custody = None
    require(_verify_custody_record(custody, expected_attempt_id=grant["attempt_id"],
                                   expected_boot_id=grant["boot_id"], expected_claim=claim)
            and selected(scope, custody["scope"]) == custody["scope"]
            and _verify_bound_populated_zero(attempt, custody),
            "The released CU-VM desk has no authenticated empty-scope record.")


def joined_release(capsule, stop):
    run_id = capsule.removeprefix("desk-")
    evidence = stop["evidence"]
    require(len(evidence) == 1, "The public stop did not return a signed release receipt.")
    attempt = Path(owner_doc["journal_root"]) / capsule
    receipt_path = attempt / "release.json"
    require(Path(evidence[0]["path"]) == receipt_path, "Release evidence names a different run.")
    raw = read_owned(receipt_path)
    require(hashlib.sha256(raw).hexdigest() == evidence[0]["sha256"],
            "Release receipt digest did not verify.")
    sys.path[:0] = [str(root / "daemon-adapter" / "tools"), str(root / "daemon-adapter" / "internal" / "headless")]
    from b5_desk_driver import Ledger
    from fc_boot import WITNESS_BINDING, selected, verify_release
    from qemu_desk import DeskContract
    from fc_boot_owner import load_public_signer
    release = json_record(raw)
    grant, witness = (read_private(attempt / leaf) for leaf in ("grant.json", "witness.json"))
    verify_release(DeskContract(owner_doc["contract_root"]), release, grant, witness,
                   load_public_signer(owner_doc["tools_signer"]))
    attempt_id = grant.get("attempt_id")
    require(isinstance(attempt_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", attempt_id),
            "The grant has no valid custody attempt.")
    close_id = f"close-{attempt_id}"
    close_path = Path(owner_doc["evidence_root"]) / f"{close_id}.json"
    close_raw = read_owned(close_path)
    close_ref = {"id": close_id, "sha256": hashlib.sha256(close_raw).hexdigest()}
    close = json_record(close_raw)
    claim = read_private(attempt / "claim.json")
    require(witness.get("schema") == "vp.reap_witness/v1"
            and selected(witness, WITNESS_BINDING) == selected(grant, WITNESS_BINDING)
            and release.get("release_basis") == "reaped"
            and witness.get("evidence_ref") == close_ref
            and close.get("schema") == "vp.fc_custody/v2"
            and close.get("claim") == claim
            and close["claim"].get("attempt_id") == attempt_id
            and close.get("proof") == witness.get("proof")
            and str(close.get("observed_mono_ns")) == str(witness.get("observed_mono_ns")),
            "The signed release does not join the same-run QEMU custody evidence.")
    if globals().get("cu_vm") is not None:
        require_cu_vm_custody(attempt, grant, claim, close["proof"]["scope"])
    header = read_private(attempt / "attempt.json")
    require(header["ledger"]["path"] == str(ledger_path) and header["run"] == run_id,
            "The released desk does not bind the owning ledger.")
    ledger = Ledger(ledger_path, run_id, identity={key: header["ledger"][key] for key in ("device", "inode")})
    with closing(ledger.attempt_rows()) as rows:
        relevant = [row for row in rows if row["event"] in {"START", "END"}]
    require(len(relevant) == 2 and [row["event"] for row in relevant] == ["START", "END"]
            and all(row["resource"] == "vm-desk:notepad-vm" for row in relevant)
            and relevant[-1]["rc"] == 0 and relevant[-1].get("release_receipt") == release["receipt_id"]
            and relevant[-1].get("ram_released_bytes") == grant["ram_reservation_bytes"],
            "Desk release has no unique START/END chain for the original grant.")
    replay_argv = [sys.executable, "-B", str(root / "daemon-adapter/tools/b5_desk_driver.py"),
                   "--config", str(owner_path), "--run-id", run_id, "--replay",
                   "--desk-transaction", header["transactions"]["release"], "--live-lines", str(ledger_path)]
    replayed = run(replay_argv)
    require(replayed.returncode == 0 and decode(replayed) == release,
            "The same-run release replay did not reproduce the signed receipt.")
    with closing(ledger.attempt_rows()) as rows:
        require([row for row in rows if row["event"] in {"START", "END"}] == relevant,
                "The same-run release replay changed the START/END chain.")
    return {"start": relevant[0], "end": relevant[1], "release": evidence[0], "custody": close_ref,
            "ram_reservation_bytes": grant["ram_reservation_bytes"]}


def settle_unopened(*, stop_argv=None):
    """Close a refused open's bracket through the original owner's driver."""
    from b5_desk_driver import Ledger

    attempt = Path(owner_doc["journal_root"]) / f"desk-{run_id}"
    header = read_private(attempt / "attempt.json")
    bind = header["ledger"]
    require(header["run"] == run_id and bind["path"] == str(ledger_path),
            "The refused open does not bind the owning ledger.")
    ledger = Ledger(ledger_path, run_id, identity={key: bind[key] for key in ("device", "inode")})
    argv = stop_argv if stop_argv is not None else [
        sys.executable, "-B", str(root / "daemon-adapter/tools/b5_desk_driver.py"),
        "--config", str(owner_path), "--run-id", run_id, "--stop", "--live-lines", str(ledger_path),
    ]
    result = run(argv)
    document = decode(result)
    require(document.get("run") == run_id, "Refused-open settlement named a different run.")
    with closing(ledger.attempt_rows()) as rows:
        last = None
        active = False
        for row in rows:
            if row["event"] == "START":
                require(not active, "The refused open has overlapping START rows.")
                active = True
            else:
                require(active, "The refused open has an END without a START.")
                active = False
            last = row
    require(last and not active and last["event"] == "END" and last["resource"] == header["resource"],
            "The refused open has no closing END.")
    if result.returncode == 0:
        require(document.get("outcome") == "stopped" and last.get("rc") == 0
                and last.get("release_receipt") == document.get("release_receipt"),
                "The stopped desk has no matching release receipt.")
    else:
        require(last.get("status") == "refused" and last.get("rc") == result.returncode
                and last.get("code") == document.get("code"),
                "The refused driver code does not match the closing END.")
    return {"run": run_id, "driver_rc": result.returncode, "end": last}


def cleanup_cycle(capsule, lane, primary, *, stop_argv=None):
    """Settle the bound run and attach a cleanup refusal to the primary cause."""
    global retired
    if not capsule and not globals().get("run_id"):
        return
    try:
        if capsule:
            stopped = call("vp_capsule_call", {"op": "stop", "capsule_id": capsule}, "stop", lane)
            print(json.dumps(joined_release(capsule, stopped), sort_keys=True))
        else:
            settlement = settle_unopened() if stop_argv is None else settle_unopened(stop_argv=stop_argv)
            print(json.dumps({"refused_open_settlement": settlement}, sort_keys=True))
        retired = True
    except SystemExit as cleanup:
        # A bounded cleanup refusal must not replace the cause it was cleaning up.
        if primary is None or not isinstance(getattr(primary, "code", None), (DeferredRefusal, StepRefusal)):
            raise
        primary.code.cleanup = json.loads(str(cleanup))


def guardian_recovery(lane):
    from fc_boot import write_record

    global run_id, retired
    run_id, retired = None, True
    bad_guardian = scratch / "invalid-guardian.json"
    private_owner = scratch / "owner.json"
    write_private(bad_guardian, '{"memory_high":9007199254740993}')
    config = {**owner_doc, "guardian": {**owner_doc["guardian"], "path": str(bad_guardian)}}
    write_private(private_owner, json.dumps(config))
    overrides = {"MV_DESK_OWNER_CONFIG": str(private_owner)}
    if lane == "mcp":
        session = read_private(Path(os.environ["VP_MCP_SESSION"]))
        attachment = scratch / "guardian-attach.env"
        attach_text = read_owned(session["attach_env"], limit=65_536).decode("utf-8")
        write_private(attachment, attach_text + "\nMV_DESK_OWNER_CONFIG="
                      + shlex.quote(str(private_owner)) + "\n")
        session_path = scratch / "guardian-mcp.json"
        write_private(session_path, json.dumps({**session, "attach_env": str(attachment)}))
        overrides["VP_MCP_SESSION"] = str(session_path)
    request_id = f"{tag}-guard-{lane}"
    expected_run = hashlib.sha256(f"qemu-desk-add:{request_id}".encode()).hexdigest()[:32]
    run_id, retired = expected_run, False
    ok, refusal = invoke("vp_capsule_call", {"op": "add", "kind": "vm", "mode": "agent",
                                             "profile_id": "notepad-vm"}, request_id, lane, overrides=overrides)
    require(not ok and refusal["code"] == "DESK_GUARDIAN_POLICY_MISMATCH" and refusal["run"] == expected_run,
            "Guardian negative control did not return the same-run refusal.")
    argv = refusal["next_command"]["argv"]
    driver = str((root / "daemon-adapter/tools/b5_desk_driver.py").resolve())
    target = [sys.executable, "-B", driver, "--config", str(private_owner.resolve()), "--run-id", expected_run]
    ledger_args = ["--live-lines", str(ledger_path)]
    require(argv == [*target, "--open", *ledger_args],
            "Guardian recovery named a different driver, owner, run, or ledger.")
    write_record(private_owner, owner_doc, replace=True)
    stop_argv = [*target, "--stop", *ledger_args]
    opened = False
    try:
        recovered = run(argv)
        document = decode(recovered)
        if (recovered.returncode and document.get("run") == expected_run
                and document.get("outcome") == "refused" and isinstance(document.get("code"), str)):
            # The restored copy is valid only for this control. Bind a follow-up
            # from that driver to the same lane's owner after scratch cleanup.
            # Semantic match: same driver file, same run-id, config present.
            # Handles --config PATH and --config=PATH, resolved/symlinked
            # spellings, and interpreter variants. Foreign or malformed
            # commands pass through unchanged (no rewrite, no ValueError);
            # the outer StepRefusal still supplies the boundary next_command.
            command = document.get("next_command")
            args = command.get("argv") if isinstance(command, dict) else None
            if isinstance(args, list) and all(isinstance(item, str) for item in args):
                config_idx, config_value, config_equals = None, None, False
                run_value = None
                for index, element in enumerate(args):
                    if element == "--config" and index + 1 < len(args):
                        config_idx, config_value = index, args[index + 1]
                    elif element.startswith("--config="):
                        config_idx, config_value = index, element[len("--config="):]
                        config_equals = True
                    elif element == "--run-id" and index + 1 < len(args):
                        run_value = args[index + 1]
                driver_ok = False
                for element in args:
                    if element.startswith("-"):
                        continue
                    try:
                        if Path(element).resolve() == Path(driver).resolve():
                            driver_ok = True
                            break
                    except (OSError, RuntimeError):
                        continue
                scratch_ok = False
                if config_value is not None:
                    try:
                        scratch_ok = Path(config_value).resolve() == Path(str(private_owner.resolve())).resolve()
                    except (OSError, RuntimeError):
                        scratch_ok = config_value == str(private_owner.resolve())
                if driver_ok and run_value == expected_run and config_idx is not None and scratch_ok:
                    args = args.copy()
                    if config_equals:
                        args[config_idx] = f"--config={owner_path}"
                    else:
                        args[config_idx + 1] = str(owner_path)
                    document["next_command"] = {
                        **command, "argv": args,
                    }
            raise SystemExit(StepRefusal("guardian-recovery-open", document))
        require(recovered.returncode == 0 and document.get("run") == expected_run
                and document.get("outcome") == "opened",
                "The emitted guardian recovery did not open the original run.")
        opened = True
    finally:
        if opened:
            cleaned = run(stop_argv)
            document = decode(cleaned)
            require(cleaned.returncode == 0 and document.get("run") == expected_run
                    and document.get("outcome") == "stopped",
                    "Guardian recovery did not settle the original run.")
            retired = True
        else:
            cleanup_cycle(None, lane, sys.exc_info()[1], stop_argv=stop_argv)
    print(json.dumps({"guardian_recovery": {"run": expected_run, "refusal": refusal["code"],
                                            "recovered": "opened", "settled": "stopped"}}, sort_keys=True))


def private_preflight(setup_path):
    import b5_desk_driver as driver
    import b5_desk_preflight as preflight
    import b5_qualification as qualification
    from qemu_desk_launch import LaunchEnv, LaunchRefusal, measure_notepad_vm_profile
    sys.path.insert(0, str(root / "docs/b5"))
    from g02_private_runtime import Refusal, qualified_contracts

    try:
        profile, pin = driver.load_profile(owner_doc["profile"])
        driver.load_guardian_policy(owner_doc, profile, None)
        require(pin == preflight.DESK_PROFILE_SHA256, "DESK_PROFILE_UNQUALIFIED")
        contracts_dir = qualified_contracts(read_private(setup_path), root)
        env = LaunchEnv(setup_path=setup_path, contracts_dir=contracts_dir)
        measured = measure_notepad_vm_profile(env=env,
            profile_path=owner_doc["profile"]["path"], guardian_path=owner_doc["guardian"]["path"])
        qualification.verify_package_closure(measured, profile_sha256=pin)
    except (driver.DriverRefusal, LaunchRefusal) as error:
        fail("The private B5 preflight refused.", error.reply["code"])
    except Refusal as error:
        fail(str(error), error.code)
    endpoint = Path(owner_doc["socket_path"])
    default_endpoint = Path(preflight.default_socket())
    same_socket = endpoint.resolve(strict=False) == default_endpoint.resolve(strict=False)
    if not same_socket:
        try:
            same_socket = (os.stat(endpoint).st_dev, os.stat(endpoint).st_ino) == (
                os.stat(default_endpoint).st_dev, os.stat(default_endpoint).st_ino)
        except OSError:
            same_socket = False
    require(not same_socket, "Private G02 requires its own Tools socket.")
    problem = preflight.check_tools(ledger_path, endpoint)
    if problem:
        fail("The private B5 preflight refused.", problem[0])
    print(json.dumps({"mode": "private", "image_id": measured["image_id"],
                      "closure_manifest_sha256": measured["closure_manifest_sha256"],
                      "profile_jcs_sha256": measured["candidate_profile_jcs_sha256"]}, sort_keys=True), flush=True)


def runner_error(error_type, error, traceback):
    # This boundary serves the live runner, where malformed or vanished records
    # must leave a failed run and a bounded diagnostic without printing input.
    document = refusal_document(
        f"G02 runner could not complete its evidence check ({error_type.__name__}).", "G02_INTERNAL_REFUSAL",
    )
    print(json.dumps(document, sort_keys=True, ensure_ascii=True), file=sys.stderr)


sys.excepthook = runner_error
signal.signal(signal.SIGTERM, lambda *_: fail("The owned runner was interrupted.", "G02_RUNTIME_INTERRUPTED"))
lane = sys.argv[2] if len(sys.argv) == 3 else ""
require(lane in {"cli", "mcp"}, "Usage: G02_RUN.sh cli|mcp")
mode = os.environ.get("G02_MODE", "installed")
require(mode in {"installed", "private"}, "G02_MODE must be installed or private.")
private_mode = mode == "private"
required = ("G02_ROOT", "G02_STATE", "G02_LIVE_LINES",
            "MV_DESK_OWNER_CONFIG", "MV_SESSION", "MV_AGENT")
required += ("G02_PRIVATE_SETUP",) if private_mode else ("G02_INSTALL_PINS",)
required += ("VP_MCP_SESSION",) if lane == "mcp" else (
    "MV_CORE_CONFIG", "MV_CORE_SOCKET", "MV_CORE_INSTANCE",
)
missing = [name for name in required if not os.environ.get(name)]
if missing:
    fail({**refusal_document("Missing settings " + ", ".join(missing) + ".", "G02_ATTACHMENT_INCOMPLETE"),
          "mode": mode, "retry_on": "qualified_attachment_available"})
root = Path(os.environ["G02_ROOT"]).resolve(strict=True)
sys.path[:0] = [str(root / "daemon-adapter" / "tools"), str(root / "daemon-adapter" / "internal" / "headless")]
schema_path = root / "components" / "vp-direct" / "schemas" / "adapter_ops.json"
policy = json_record(read_owned(schema_path, source_file=True))
for tool, op in (("vp_capsule_call", "add"), ("vp_guest_call", "focus"),
                 ("vp_guest_call", "input"), ("vp_capture_call", "guest_frame"),
                 ("vp_capsule_call", "stop")):
    row = policy[tool]["ops"][op]
    require(row["supported"] and row["binding"]["kind"] == "core_route",
            f"{tool}.{op} is ABSENT — do not invent. No desk was opened.")
# Takeover is the operator's, in the app: the agent lanes must keep it unbound.
role = policy["vp_capsule_call"]["ops"]["role_switch"]
require(role["supported"] is False and role["binding"]["kind"] == "none" and role["operator_only"],
        "vp_capsule_call.role_switch is not the operator-only unbound row this script expects.")

owner_path = Path(os.environ["MV_DESK_OWNER_CONFIG"]).resolve(strict=True)
owner_doc = read_private(owner_path)
ledger_path = Path(os.environ["G02_LIVE_LINES"]).resolve(strict=True)
require(owner_doc["live_lines"] == str(ledger_path), "Attach and owner select different LIVE_LINES ledgers.")
session_id, agent = os.environ["MV_SESSION"], os.environ["MV_AGENT"]
mcp_path = root / "hackathon" / "mcp" / "vp_mcp" / "vp_mcp.py"
if private_mode:
    private_preflight(os.environ["G02_PRIVATE_SETUP"])
else:
    preflight = run([sys.executable, "-B", str(root / "daemon-adapter/tools/b5_r3_install_preflight.py"),
                     "--pins", os.environ["G02_INSTALL_PINS"], "--live-lines", str(ledger_path),
                     "--socket", owner_doc["socket_path"]])
    result = decode(preflight)
    if preflight.returncode != 0 or result.get("outcome") != "ready":
        blockers = [row["code"] for row in result.get("blockers", [])
                    if re.fullmatch(r"[A-Za-z0-9_]{1,64}", row.get("code", ""))]
        fail("The installed B5 preflight refused (" + ", ".join(blockers) + ").")
tag = "g02-" + secrets.token_hex(8)
marker = "ATALAYA " + "".join(secrets.choice("ACDEFGHKLMNPRTUVWXY") for _ in range(8))
cu_vm = None
if private_mode and os.environ.get("G02_CU_VM") == "1":
    cu_vm = read_private(Path(os.environ["G02_STATE"]).parent / "cu-vm.json")
if cu_vm is not None:
    cu_vm_discover(lane)
capsule = None
run_id = None
retired = False
with tempfile.TemporaryDirectory(prefix="g02-", dir=os.environ["G02_STATE"]) as directory:
    scratch = Path(directory)
    try:
        opened = call("vp_capsule_call", {"op": "add", "kind": "vm", "mode": "agent",
                                         "profile_id": "notepad-vm"}, "add", lane)["result"]
        capsule = opened["capsule_id"]
        run_id = capsule.removeprefix("desk-")
        target = {"capsule_id": capsule, "incarnation": opened["incarnation"]}
        if cu_vm is not None:
            run_cu_vm(cu_vm, target, lane)
        else:
            focus = prepare_editor(
                target, lane, lambda frame, _: print(json.dumps({"editor_focus": frame}, sort_keys=True)),
            )
            call("vp_guest_call", {"op": "input", "text": marker, **target}, "type", lane)
            call("vp_guest_call", {"op": "input", "keys": ["ctrl", "s"], **target}, "save", lane)
            print(json.dumps({"saved_note": saved_note(target, lane, "capture-saved", marker, focus["sha256"])},
                             sort_keys=True))
            operator_switch(capsule, human=True)
            held = call("vp_capture_call", {"op": "guest_frame", **target}, "capture-held", lane)["result"]
            held_note = note_observation(held, marker, focus["sha256"])
            require(held_note is not None, "The operator capture no longer showed the saved note and marker.")
            print(json.dumps({"capture_under_operator_control": held_note}, sort_keys=True))
            refusal_marker = "BLOCK " + marker
            refused, refusal = invoke("vp_guest_call", {"op": "input", "text": refusal_marker, **target},
                                      f"{tag}-refused", lane)
            require(not refused, "The desk accepted agent input under operator control.")
            require(refusal.get("code") == "CONTROL_REVOKED",
                    f"Post-takeover input refused with {refusal.get('code')} instead of CONTROL_REVOKED.")
            require(all(key in refusal for key in ("reason", "retry_after", "retry_on", "next_command")),
                    "The CONTROL_REVOKED refusal is missing a retry field.")
            require(refusal.get("run") == run_id and run_id in refusal["next_command"]["argv"],
                    "The CONTROL_REVOKED refusal does not name the open run.")
            refused_capture = call("vp_capture_call", {"op": "guest_frame", **target}, "capture-refused", lane)["result"]
            # The frame is not byte-compared: the guest repaints its own caret, and a
            # repaint is not a delivery. The exported document and the refusal itself
            # carry the non-delivery evidence, and both OCR bands must still read the
            # saved marker exactly, so a delivered "BLOCK " prefix fails here.
            refused_note = note_observation(refused_capture, marker, focus["sha256"])
            require(refused_note is not None,
                    "The capture after the refusal did not show the saved note and marker unchanged.")
            require(refused_note["document_sha256"] == held_note["document_sha256"],
                    "The guest document changed under refusal.")
            print(json.dumps({"capture_after_refusal": refused_note,
                              "refusal": refusal}, sort_keys=True))

            role_receipt = operator_switch(capsule, human=False)
            before_restore, restoration_dir = released_note(target, lane, marker, refused_note, role_receipt)
            restored = marker + " AFTER"
            replies = [
                call("vp_guest_call", {"op": "input", "keys": ["ctrl", "a"], **target}, "select-saved-note", lane),
                call("vp_guest_call", {"op": "input", "text": restored, **target}, "type-restored", lane),
                call("vp_guest_call", {"op": "input", "keys": ["ctrl", "s"], **target}, "save-restored", lane),
            ]
            retain_restored_delivery(target, role_receipt, restoration_dir, replies)
            print(json.dumps({"capture_after_release": saved_note(
                target, lane, "capture-released", restored, before_restore["frame"]["sha256"],
                retain=restoration_dir)}, sort_keys=True))
    finally:
        cleanup_cycle(capsule, lane, sys.exc_info()[1])
    if cu_vm is None:
        guardian_recovery(lane)
PY
